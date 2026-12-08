"""Count crystal-violet-stained objects in transmitted-light Transwell fields."""
from __future__ import annotations

from math import ceil, pi
from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtGui import QImageReader

from core.plotting.histology_display import qimage_rgb

DEFAULT_TRANSWELL_SENSITIVITY = 50
DEFAULT_TRANSWELL_MIN_AREA_PX = 24
MAX_TRANSWELL_WORKING_EDGE = 1360
CELLCOUNTER_WORKING_EDGE = 1280
DEFAULT_TRANSWELL_ALGORITHM = "sciefig"
TRANSWELL_ALGORITHMS = (DEFAULT_TRANSWELL_ALGORITHM, "cellcounter", "iabacus")


def measure_transwell_image(path: str | Path, *, sensitivity: int, min_area_px: int,
                            algorithm: str = DEFAULT_TRANSWELL_ALGORITHM) -> dict:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError(f"{Path(path).name}: {reader.errorString()}")
    return measure_transwell(qimage_rgb(image), sensitivity=sensitivity, min_area_px=min_area_px,
                             algorithm=algorithm)


def measure_transwell(rgb: np.ndarray, *, sensitivity: int = DEFAULT_TRANSWELL_SENSITIVITY,
                      min_area_px: int = DEFAULT_TRANSWELL_MIN_AREA_PX,
                      algorithm: str = DEFAULT_TRANSWELL_ALGORITHM) -> dict:
    """Return cell markers and estimated stained area in the original image's pixel units."""
    image = np.asarray(rgb)
    if image.ndim != 3 or image.shape[2] != 3 or not image.size or image.dtype != np.uint8:
        raise ValueError("Transwell requires a non-empty 8-bit RGB image.")
    if not 1 <= sensitivity <= 100 or min_area_px < 1:
        raise ValueError("Transwell sensitivity or minimum cell area is outside the supported range.")

    if algorithm not in TRANSWELL_ALGORITHMS:
        raise ValueError(f"Unsupported Transwell algorithm: {algorithm}")

    height, width = image.shape[:2]
    edge = CELLCOUNTER_WORKING_EDGE if algorithm == "cellcounter" else MAX_TRANSWELL_WORKING_EDGE
    scale = min(1.0, edge / max(height, width))
    if scale < 1:
        image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                           interpolation=cv2.INTER_AREA)
    scale_y = height / image.shape[0]
    scale_x = width / image.shape[1]
    area_per_pixel = scale_x * scale_y
    minimum_area = ceil(min_area_px / area_per_pixel)
    if algorithm == "cellcounter":
        positions, sizes = _cellcounter_regions(image, sensitivity, minimum_area)
    else:
        gradient = algorithm == "iabacus"
        positions, sizes = _stain_regions(image, sensitivity, gradient=gradient)
        if not np.any(sizes >= minimum_area):
            positions, sizes = _stain_regions(image, sensitivity, gradient=gradient, blue_violet=True)
    keep = sizes >= minimum_area
    stained_area = round(int(sizes[keep].sum()) * area_per_pixel)
    centers = [[min(width - 1, int((column + 0.5) * scale_x)),
                min(height - 1, int((row + 0.5) * scale_y))]
               for row, column in positions[keep]]

    field_area = height * width
    return {
        "cell_count": len(centers),
        "stained_area_px": stained_area,
        "field_area_px": field_area,
        "stained_area_percent": 100 * stained_area / field_area,
        "centers": centers,
        "sensitivity": sensitivity,
        "min_area_px": min_area_px,
        "algorithm": algorithm,
    }


def _stain_regions(image: np.ndarray, sensitivity: int, *, gradient: bool,
                   blue_violet: bool = False) -> tuple[np.ndarray, np.ndarray]:
    from skimage.feature import peak_local_max
    from skimage.segmentation import watershed

    red, green, blue = np.moveaxis(image.astype(np.float32), -1, 0)
    violet = np.minimum(red, blue)
    if blue_violet:
        # Strong blue shifts can suppress the red signal and leave the primary
        # pass empty. Recover that stain while keeping red-only regions excluded.
        violet = np.where(blue > red, (red + blue) / 2, violet)
    stain = 100 * np.log((violet + 16) / (green + 16))
    field_scale = max(image.shape[:2]) / MAX_TRANSWELL_WORKING_EDGE
    smoothed = cv2.GaussianBlur(stain, (0, 0), max(1.2, 3.5 * field_scale))
    background, strong_stain = np.percentile(smoothed[::4, ::4], (20, 99))
    stain_floor = min(18, max(12, 0.8 * strong_stain))
    threshold = max(7, background + 3, stain_floor + 0.5 * max(0, background)
                    + 0.2 * (DEFAULT_TRANSWELL_SENSITIVITY - sensitivity))
    foreground = smoothed > threshold

    distance = cv2.distanceTransform(foreground.astype(np.uint8), cv2.DIST_L2, 5)
    distance = cv2.GaussianBlur(distance, (0, 0), max(0.6, 1.2 * field_scale))
    # One interior peak per stain lobe. Small pores and stain flecks have
    # shallow peaks, while touching cells can have multiple deep peaks.
    coverage = float(foreground.mean())
    # Strong stain throughout a confluent field can obscure the space between cells.
    # In moderately stained fields, require deeper peaks to limit duplicate markers.
    confluence = np.clip((coverage - 0.42) / 0.22, 0.0, 1.0)
    dense_stain = 1.8 * confluence * np.clip((background - 8.0) / 12.0, 0.0, 1.0)
    moderate_coverage = np.clip(1.0 - abs(coverage - 0.38) / 0.22, 0.0, 1.0)
    moderate_stain = moderate_coverage * np.clip((5.0 - background) / 9.0, 0.0, 1.0)
    spacing = max(2, round((8.0 - dense_stain + 0.7 * moderate_stain) * field_scale))
    depth = max(2.0, (6.3 - dense_stain + 0.8 * moderate_stain) * field_scale)
    positions = peak_local_max(distance, min_distance=spacing, threshold_abs=depth,
                               exclude_border=False, p_norm=2)
    if not positions.size:
        return positions, np.empty(0, dtype=np.intp)
    markers = np.zeros(foreground.shape, dtype=np.int32)
    markers[tuple(positions.T)] = np.arange(1, len(positions) + 1)
    elevation = -distance
    if gradient:
        # I-AbACUS (Cortesi et al., 2018) uses a gradient watershed. Here the
        # markers and foreground still come from the ScieFig stain detector.
        sat = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)[:, :, 1].astype(np.float32)
        sat = cv2.GaussianBlur(sat, (0, 0), 1.0)
        dx = cv2.Sobel(sat, cv2.CV_32F, 1, 0, ksize=3)
        dy = cv2.Sobel(sat, cv2.CV_32F, 0, 1, ksize=3)
        magnitude = np.hypot(dx, dy)
        depth_max = float(distance.max()) or 1.0
        elevation = magnitude / (float(magnitude.max()) or 1.0) + 0.12 * (depth_max - distance) / depth_max
    labels = watershed(elevation, markers, mask=foreground)
    return positions, np.bincount(labels.ravel(), minlength=len(positions) + 1)[1:]


def _cellcounter_regions(image: np.ndarray, sensitivity: int, minimum_area: int) -> tuple[np.ndarray, np.ndarray]:
    """Localize stained regions using the CELLCOUNTER thresholding approach (Li et al., 2014)."""
    from scipy import ndimage as ndi
    from skimage.feature import peak_local_max
    from skimage.filters import threshold_otsu
    from skimage.segmentation import watershed

    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    if float(gray.std()) < 1.5 or int(gray.max()) - int(gray.min()) < 6:
        return np.empty((0, 2), dtype=np.intp), np.empty(0, dtype=np.intp)
    field_scale = max(gray.shape) / CELLCOUNTER_WORKING_EDGE
    smooth = cv2.GaussianBlur(gray, (0, 0), 1.0)
    inverted = 255 - smooth
    threshold = _maximum_entropy_threshold(inverted)
    spread = np.ptp(np.percentile(inverted, (5, 95)))
    threshold = np.clip(threshold + (50 - sensitivity) * 0.006 * max(spread, 1.0), 0, 254)
    foreground = inverted > threshold

    if np.count_nonzero(foreground) >= 16:
        stain_levels = smooth[foreground]
        dark = foreground & (smooth <= threshold_otsu(stain_levels))
        fraction = np.count_nonzero(dark) / stain_levels.size
        if 0.01 <= fraction <= 0.75:
            _, dark_labels, dark_stats, _ = cv2.connectedComponentsWithStats(dark.astype(np.uint8))
            for idx, (x, y, w, h, area) in enumerate(dark_stats[1:], 1):
                if area < 3:
                    continue
                region = dark_labels[y:y + h, x:x + w] == idx
                binary = region.astype(np.uint8)
                radius = cv2.distanceTransform(np.pad(binary, 1), cv2.DIST_L2, 3).max()
                if not 2.2 * field_scale <= radius <= 5.8 * field_scale:
                    continue
                contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                perimeter = cv2.arcLength(max(contours, key=cv2.contourArea), True)
                if perimeter > 0 and 4 * pi * area / perimeter**2 >= 0.62:
                    local_foreground = foreground[y:y + h, x:x + w]
                    local_foreground[region] = False

    mask = foreground.astype(np.uint8)
    if min(gray.shape) >= 8:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    _, components, stats, _ = cv2.connectedComponentsWithStats(mask)
    positions, sizes = [], []
    noise_radius, single_radius = 4 * field_scale, 6 * field_scale
    for idx, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if area < minimum_area:
            continue
        region = components[y:y + h, x:x + w] == idx
        padded = np.pad(region.astype(np.uint8), 1)
        distance = cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]
        radius = float(distance.max())
        if radius < noise_radius:
            continue
        smooth_distance = ndi.gaussian_filter(distance, 0.6) if min(w, h) >= 3 else distance
        peaks = np.empty((0, 2), dtype=np.intp)
        if radius >= single_radius:
            peaks = peak_local_max(smooth_distance, min_distance=max(1, round(8 * field_scale)),
                                   threshold_abs=max(0.75, 0.4 * single_radius),
                                   labels=region.astype(np.uint8), exclude_border=False)
        if not peaks.size:
            peaks = np.array([np.unravel_index(np.where(region, smooth_distance, -1).argmax(), region.shape)])
        positions.extend(peaks + (y, x))
        if len(peaks) == 1:
            sizes.append(area)
        else:
            # Use observed lobes as markers. The paper's bounding-rectangle
            # estimate has no corresponding cell locations to show.
            markers = np.zeros(region.shape, dtype=np.int32)
            markers[tuple(peaks.T)] = np.arange(1, len(peaks) + 1)
            basins = watershed(-distance, markers, mask=region)
            sizes.extend(np.bincount(basins.ravel(), minlength=len(peaks) + 1)[1:])
    return np.asarray(positions, dtype=np.intp).reshape(-1, 2), np.asarray(sizes, dtype=np.intp)


def _maximum_entropy_threshold(image: np.ndarray) -> int:
    hist = np.bincount(image.ravel(), minlength=256)
    prob = hist / hist.sum()
    partial = np.cumsum(prob)[:-1]
    valid = (partial > 1e-12) & (partial < 1 - 1e-12)
    if not np.any(valid):
        return int(image.flat[0])
    mass_log_mass = prob * np.log(np.where(prob > 0, prob, 1.0))
    subtotal = np.cumsum(mass_log_mass)[:-1][valid]
    left = partial[valid]
    right = 1 - left
    entropy = np.log(left * right) - subtotal / left - (mass_log_mass.sum() - subtotal) / right
    return int(np.flatnonzero(valid)[entropy.argmax()])
