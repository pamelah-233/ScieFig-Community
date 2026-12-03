"""Western Blot densitometry: integrated density measurement and normalization."""

from __future__ import annotations

from math import isnan
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QTransform


SATURATION_PIXEL_VALUE = 255
SATURATION_FRACTION_THRESHOLD = 0.35
LOW_SIGNAL_DENSITY_THRESHOLD = 20.0
NEGATIVE_DENSITY_TOLERANCE = -100.0
MIN_LANE_COVERAGE = 0.62


class InvalidLaneGeometry(ValueError):
    """Lane anchors cannot safely partition the cropped strip."""


def lane_centers_fit_strip(centers: list[float], width: int) -> bool:
    if not centers or width < len(centers):
        return False
    positions = np.asarray(centers, dtype=float)
    gaps = np.diff(positions)
    if not np.isfinite(positions).all() or positions[0] < 0 or positions[-1] >= width or np.any(gaps < 1):
        return False
    return len(centers) < 3 or float(np.mean(gaps)) >= MIN_LANE_COVERAGE * (width / len(centers))


def density_result_has_collapsed_lanes(result: dict) -> bool:
    """Recognize old measurements whose first and last ROIs absorbed the edges."""
    if result.get("lane_boundary_method") == "interband_minimum":
        return False
    for measurement in result.get("measurements", []):
        widths = [lane.get("roi", {}).get("w", 0) for lane in measurement.get("lanes", [])]
        if len(widths) >= 3 and all(widths):
            if np.mean(widths[1:-1]) + 1 < MIN_LANE_COVERAGE * np.mean(widths):
                return True
    return False


def wb_measurement_strips(panel_data: dict) -> list[dict]:
    """The same ordered, cropped sources for measurement and canvas review."""
    crops = panel_data.get('crops', [])
    if crops:
        return [dict(strip_id=crop["crop_id"], protein_name=crop.get("protein", ""),
                     image_path=crop.get("image_path") or panel_data.get("image_path"),
                     crop_roi=crop["roi"],
                     adjustments=crop.get("adjustments", panel_data.get("adjustments", {})),
                     density_lane_edges=crop.get("density_lane_edges")) for crop in crops]
    strips = list(panel_data.get('band_strips', []))
    placed = panel_data.get('placed_strip_ids', [])
    if placed:
        by_id = {str(strip['strip_id']): strip for strip in strips}
        strips = [by_id[identifier] for identifier in placed if identifier in by_id]
    return strips


def _strip_geometry(strip: dict) -> dict:
    adjustments = strip.get("adjustments", {})
    return {key: adjustments.get(key, default) for key, default in
            (("rotation", 0), ("flip_horizontal", False), ("flip_vertical", False))}


def _lane_edge_context(panel_data: dict, strip: dict) -> dict:
    annotations = panel_data.get("annotations", {})
    return dict(crop_roi=strip.get("crop_roi", {}), geometry=_strip_geometry(strip),
                lane_count=len(annotations.get("lane_labels", [])),
                lane_anchors=annotations.get("lane_anchors", []),
                lane_anchor_width=annotations.get("lane_anchor_width"))


def _manual_lane_edges(panel_data: dict, strip: dict) -> list[int]:
    saved = strip.get("density_lane_edges") or {}
    return saved["edges"] if saved.get("context") == _lane_edge_context(panel_data, strip) else []


def set_wb_density_lane_edges(panel_data: dict, strip_id: str, edges: list[int]) -> None:
    from copy import deepcopy

    strip = next(strip for strip in wb_measurement_strips(panel_data) if str(strip["strip_id"]) == strip_id)
    crops = panel_data.get("crops", [])
    id_key = "crop_id" if crops else "strip_id"
    source = next(item for item in (crops or panel_data.get("band_strips", [])) if str(item[id_key]) == strip_id)
    source["density_lane_edges"] = dict(edges=list(edges), context=deepcopy(_lane_edge_context(panel_data, strip)))


def wb_measurement_inputs(panel_data: dict) -> dict:
    from copy import deepcopy

    strips = []
    for strip in wb_measurement_strips(panel_data):
        entry = dict(strip_id=strip["strip_id"], image_path=str(strip.get("image_path", "")),
                     crop_roi=strip.get("crop_roi", {}), protein_name=strip.get("protein_name", ""),
                     geometry=_strip_geometry(strip))
        manual = _manual_lane_edges(panel_data, strip)
        if manual:
            entry["density_lane_edges"] = manual
        strips.append(entry)
    annotations = panel_data.get("annotations", {})
    return deepcopy(dict(strips=strips, lanes={key: annotations.get(key) for key in
                    ("lane_labels", "lane_anchors", "lane_anchor_width")}))


def qimage_to_gray_numpy(image: QImage) -> np.ndarray:
    """Convert a QImage to a 2D uint8 grayscale array."""
    gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
    height = gray.height()
    width = gray.width()
    ptr = gray.bits()
    ptr.setsize(gray.bytesPerLine() * height)
    array = np.frombuffer(ptr, dtype=np.uint8).reshape((height, gray.bytesPerLine()))
    return array[:, :width].copy()


def _gray_numpy_to_qimage(gray: np.ndarray) -> QImage:
    contiguous = np.ascontiguousarray(gray.astype(np.uint8))
    image = QImage(contiguous.data, contiguous.shape[1], contiguous.shape[0], contiguous.strides[0], QImage.Format.Format_Grayscale8)
    return image.copy()


def apply_geometric_transforms(
    gray: np.ndarray,
    crop_roi: dict,
    rotation: float,
    flip_h: bool,
    flip_v: bool,
) -> np.ndarray:
    """Apply crop, rotation, and flips without brightness/contrast changes."""
    h, w = gray.shape
    x = max(0, min(int(crop_roi.get("x", 0)), max(w - 1, 0)))
    y = max(0, min(int(crop_roi.get("y", 0)), max(h - 1, 0)))
    width = max(1, min(int(crop_roi.get("w", w)), max(w - x, 1)))
    height = max(1, min(int(crop_roi.get("h", h)), max(h - y, 1)))
    cropped = gray[y : y + height, x : x + width].copy()

    if flip_h:
        cropped = np.fliplr(cropped)
    if flip_v:
        cropped = np.flipud(cropped)
    if float(rotation):
        transform = QTransform()
        transform.rotate(float(rotation))
        cropped = qimage_to_gray_numpy(_gray_numpy_to_qimage(cropped).transformed(transform, Qt.TransformationMode.SmoothTransformation))
    return cropped


def detect_polarity(gray: np.ndarray) -> str:
    """Return "dark_on_light" or "bright_on_dark" using center-vs-edge means."""
    if gray.size == 0:
        return "dark_on_light"
    center_h = max(1, gray.shape[0] // 4)
    center_w = max(1, gray.shape[1] // 4)
    center_region = gray[center_h:-center_h or None, center_w:-center_w or None]
    if center_region.size == 0:
        center_region = gray
    edge_h = max(1, gray.shape[0] // 10)
    edge_top = gray[:edge_h, :]
    edge_bottom = gray[-edge_h:, :]
    center_mean = float(np.mean(center_region))
    edge_mean = float(np.mean(np.concatenate([edge_top.ravel(), edge_bottom.ravel()])))
    return "bright_on_dark" if center_mean > edge_mean else "dark_on_light"


def local_edge_background(lane_roi: np.ndarray, edge_fraction: float = 0.1) -> float:
    """Use top and bottom lane ROI edges as local background."""
    if lane_roi.size == 0:
        return 0.0
    h = lane_roi.shape[0]
    edge_h = max(1, int(h * edge_fraction))
    edge_pixels = np.concatenate([lane_roi[:edge_h].ravel(), lane_roi[-edge_h:].ravel()])
    return float(np.mean(edge_pixels))


def detect_strip_lane_centers(gray: np.ndarray, lane_count: int, polarity: str = "auto") -> list[float]:
    """Find distinct bands of the requested count on a cropped WB strip."""
    if not gray.size or lane_count < 1 or gray.shape[1] < 4 * lane_count:
        return []
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks

    width = gray.shape[1]
    pitch = width / lane_count
    if polarity == "auto":
        polarity = detect_polarity(gray)
    projection = gray.mean(axis=0)
    if polarity == "dark_on_light":
        projection = -projection
    profile = gaussian_filter1d(projection, max(1.0, 0.13 * pitch))
    # Smooth over texture within a band and require peaks to be separated on the
    # scale of a lane. Prominence allows weak bands beside strong ones.
    peaks, _ = find_peaks(
        profile,
        distance=max(1.0, 0.55 * pitch),
        prominence=max(0.18, 0.025 * float(np.ptp(profile))),
        width=max(1.0, 0.16 * pitch),
    )
    centers = peaks.astype(float).tolist()
    if len(centers) != lane_count or not lane_centers_fit_strip(centers, width):
        return []
    gaps = np.diff(peaks)
    if gaps.size and np.max(gaps) > 1.65 * np.median(gaps):
        return []
    return centers


def rolling_ball_background(gray: np.ndarray, radius: int = 50) -> np.ndarray:
    """Approximate rolling-ball background with a numpy box filter."""
    radius = max(1, int(radius))
    kernel = 2 * radius + 1
    padded = np.pad(gray.astype(np.float64), ((radius, radius), (radius, radius)), mode="edge")
    integral = np.pad(np.cumsum(np.cumsum(padded, axis=0), axis=1), ((1, 0), (1, 0)), mode="constant")
    h, w = gray.shape
    y0 = np.arange(h)
    x0 = np.arange(w)
    y1 = y0 + kernel
    x1 = x0 + kernel
    background = (
        integral[y1[:, None], x1[None, :]]
        - integral[y0[:, None], x1[None, :]]
        - integral[y1[:, None], x0[None, :]]
        + integral[y0[:, None], x0[None, :]]
    ) / float(kernel * kernel)
    return background


def compute_lane_boundaries(lane_centers_x: list[float], strip_width: int) -> list[tuple[int, int]]:
    """Compute (x_start, x_end) lane boundaries from center positions."""
    if strip_width <= 0:
        return []
    centers = sorted(float(center) for center in lane_centers_x)
    if not centers:
        return [(0, int(strip_width))]
    if len(centers) == 1:
        return [(0, int(strip_width))]
    edges = [0.0]
    for left, right in zip(centers, centers[1:]):
        edges.append((left + right) / 2.0)
    edges.append(float(strip_width))
    boundaries = []
    for left, right in zip(edges, edges[1:]):
        x0 = max(0, min(int(round(left)), int(strip_width) - 1))
        x1 = max(x0 + 1, min(int(round(right)), int(strip_width)))
        boundaries.append((x0, x1))
    return boundaries


def _refine_lane_boundaries(pixels: np.ndarray, centers: list[float]) -> list[tuple[int, int]]:
    width = pixels.shape[1]
    bounds = compute_lane_boundaries(centers, width)
    if len(bounds) < 2:
        return bounds
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks

    pitch = float(np.median(np.diff(centers)))
    profile = gaussian_filter1d(pixels.mean(axis=0), max(1.0, 0.055 * pitch))
    low, high = np.percentile(profile, (10, 95))
    contrast = max(0.2, 0.035 * (high - low))
    valleys, _ = find_peaks(-profile, prominence=contrast)
    nominal = [bounds[0][0]] + [right for _, right in bounds]
    edges = nominal.copy()
    for index in range(1, len(nominal) - 1):
        edge = nominal[index]
        # Keep each search window between its neighbors to preserve lane order.
        lane_spacing = centers[index] - centers[index - 1]
        radius = 0.46 * min(edge - nominal[index - 1], nominal[index + 1] - edge, lane_spacing, pitch)
        candidates = valleys[np.abs(valleys - edge) <= radius]
        if candidates.size:
            # Prefer a nearby valley when several have nearly the same signal.
            costs = profile[candidates] + (contrast / max(radius, 1)) * np.abs(candidates - edge)
            best = int(candidates[np.argmin(costs)])
            if profile[edge] - profile[best] > contrast:
                edges[index] = best
    return list(zip(edges, edges[1:]))


def measure_densitometry(
    panel_data: dict,
    loading_control_strip_id: str,
    reference_lane_index: int,
    background_method: str = "local_edge",
    polarity_mode: str = "auto",
    rolling_ball_radius: int = 50,
) -> dict:
    """Measure all placed WB strips and normalize to a loading-control strip."""
    strips = wb_measurement_strips(panel_data)
    if not strips:
        raise ValueError("No Western Blot strips are available for densitometry.")

    lane_labels = list(panel_data.get("annotations", {}).get("lane_labels", []))
    lane_centers = [float(value) for value in panel_data.get("annotations", {}).get("lane_anchors", [])]
    if not lane_labels:
        lane_count = len(lane_centers) if lane_centers else 1
        lane_labels = [f"Lane {index + 1}" for index in range(lane_count)]
    if lane_centers and len(lane_centers) != len(lane_labels):
        raise InvalidLaneGeometry("Lane anchor count does not match the labels.")
    measurements = []
    loading_measurement = None
    for strip in strips:
        strip_id = str(strip.get("strip_id", ""))
        image = QImage(str(strip.get("image_path", "")))
        if image.isNull():
            raise ValueError(f"Could not read Western Blot strip image: {strip.get('image_path', '')}")
        adjustments = dict(strip.get("adjustments", {}))
        gray = apply_geometric_transforms(
            qimage_to_gray_numpy(image),
            dict(strip.get("crop_roi", {})),
            float(adjustments.get("rotation", 0.0)),
            bool(adjustments.get("flip_horizontal", False)),
            bool(adjustments.get("flip_vertical", False)),
        )
        detected = detect_polarity(gray) if polarity_mode == "auto" else polarity_mode
        inverted = detected == "dark_on_light"
        pixels = (255 - gray if inverted else gray).astype(np.float64)
        effective_lane_centers = lane_centers or [
            (index + 0.5) * pixels.shape[1] / max(len(lane_labels), 1)
            for index in range(len(lane_labels))
        ]
        anchor_width = panel_data.get('annotations', {}).get('lane_anchor_width')
        if lane_centers and anchor_width:
            effective_lane_centers = [center*pixels.shape[1]/float(anchor_width) for center in lane_centers]
        elif lane_centers and panel_data.get('crops'):
            effective_lane_centers = [center-float(strip['crop_roi'].get('x', 0)) for center in lane_centers]
        if not lane_centers_fit_strip(effective_lane_centers, pixels.shape[1]):
            raise InvalidLaneGeometry("Lane centers are outside the cropped strip or cover too little of it.")
        manual = _manual_lane_edges(panel_data, strip)
        if manual and len(manual) == len(lane_labels) + 1 and all(
            0 <= left < right <= pixels.shape[1] for left, right in zip(manual, manual[1:])
        ):
            boundaries = list(zip(manual, manual[1:]))
        else:
            boundaries = _refine_lane_boundaries(pixels, effective_lane_centers)
        background_image = rolling_ball_background(pixels, rolling_ball_radius) if background_method == "rolling_ball" else None
        strip_qc_flags = []

        lanes = []
        for lane_index, (x0, x1) in enumerate(boundaries[: len(lane_labels)]):
            lane_roi = pixels[:, x0:x1]
            raw_intensity = float(np.sum(lane_roi))
            if background_method == "local_edge":
                background_value = local_edge_background(lane_roi)
                corrected_values = lane_roi - background_value
            elif background_method == "rolling_ball" and background_image is not None:
                background_slice = background_image[:, x0:x1]
                background_value = float(np.mean(background_slice))
                corrected_values = lane_roi - background_slice
            else:
                background_value = 0.0
                corrected_values = lane_roi
            signed_density = float(np.sum(corrected_values))
            bg_subtracted = float(np.sum(np.maximum(corrected_values, 0)))
            saturation_fraction = float(np.count_nonzero(lane_roi >= SATURATION_PIXEL_VALUE) / lane_roi.size) if lane_roi.size else 0.0
            qc_flags = []
            if lane_roi.size < 100:
                qc_flags.append("roi_too_small")
            if saturation_fraction > SATURATION_FRACTION_THRESHOLD:
                qc_flags.append("saturated")
            if bg_subtracted < LOW_SIGNAL_DENSITY_THRESHOLD:
                qc_flags.append("low_signal")
            if signed_density < NEGATIVE_DENSITY_TOLERANCE:
                qc_flags.append("negative_density")
            lanes.append(
                {
                    "lane_index": lane_index,
                    "lane_label": lane_labels[lane_index],
                    "raw_intensity": _round4(raw_intensity),
                    "background_value": _round4(background_value),
                    "bg_subtracted": _round4(bg_subtracted),
                    "saturation_fraction": _round4(saturation_fraction),
                    "normalized": None,
                    "fold": None,
                    "qc_flags": qc_flags,
                    "roi": {"x": int(x0), "y": 0, "w": int(x1 - x0), "h": int(pixels.shape[0])},
                }
            )

        measurement = {
            "strip_id": strip_id,
            "strip_label": str(strip.get("protein_name") or strip_id),
            "strip_qc_flags": strip_qc_flags,
            "polarity_detected": detected,
            "inverted": inverted,
            "lanes": lanes,
        }
        if strip_id == str(loading_control_strip_id):
            loading_measurement = measurement
        measurements.append(measurement)

    if loading_measurement is None:
        raise ValueError(f"Loading control strip not found: {loading_control_strip_id}")
    if reference_lane_index < 0 or reference_lane_index >= len(lane_labels):
        raise ValueError(f"Reference lane index out of range: {reference_lane_index}")

    loading_lanes = loading_measurement["lanes"]
    for measurement in measurements:
        for lane in measurement["lanes"]:
            lane_index = int(lane["lane_index"])
            loading_density = float(loading_lanes[lane_index]["bg_subtracted"]) if lane_index < len(loading_lanes) else 0.0
            if loading_density <= 0:
                lane["normalized"] = float("nan")
                lane["qc_flags"].append("loading_control_zero")
            else:
                lane["normalized"] = _round4(float(lane["bg_subtracted"]) / loading_density)
        reference_value = measurement["lanes"][reference_lane_index]["normalized"]
        if reference_value is None or (isinstance(reference_value, float) and (isnan(reference_value) or reference_value <= 0)):
            for lane in measurement["lanes"]:
                lane["fold"] = float("nan")
                lane["qc_flags"].append("reference_zero")
        else:
            for lane in measurement["lanes"]:
                normalized = lane["normalized"]
                lane["fold"] = _round4(float(normalized) / float(reference_value)) if normalized == normalized else float("nan")

    return {
        "loading_control_strip_id": str(loading_control_strip_id),
        "loading_control_strip_label": loading_measurement["strip_label"],
        "reference_lane_index": int(reference_lane_index),
        "reference_lane_label": lane_labels[int(reference_lane_index)],
        "background_method": background_method,
        "polarity_mode": polarity_mode,
        "measurement_basis": "raw_cropped",
        "lane_boundary_method": "interband_minimum",
        "source_snapshot": wb_measurement_inputs(panel_data),
        "global_qc_flags": [],
        "measurements": measurements,
    }


def _round4(value: float) -> float:
    return round(float(value), 4)
