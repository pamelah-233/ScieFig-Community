"""Preview scratch measurement with a small pixel forest and native geometry."""
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import binary_fill_holes, median_filter
from PyQt6.QtGui import QImageReader
from core.plotting.histology_display import qimage_rgb

WORKING_EDGE = 768
MODEL_PATH = Path(__file__).resolve().parents[2] / 'resources/models/scratch_gap_forest_v1.npz'
VERIFICATION_MODEL_PATH = Path(__file__).resolve().parents[2] / 'resources/models/scratch_gap_verifier_v1.npz'
_MODEL = None
_VERIFICATION_MODEL = None


def measure_scratch_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError(f'{Path(path).name}: {reader.errorString()}')
    return measure_scratch(qimage_rgb(image))


def measure_scratch(rgb):
    image = np.asarray(rgb)
    if image.ndim != 3 or image.shape[2] != 3 or not image.size or image.dtype != np.uint8:
        raise ValueError('Scratch measurement requires a non-empty RGB image.')
    height, width = image.shape[:2]
    result = dict(status='uncertain', orientation=None, boundaries=[], mean_width_px=None,
                  width_sd_px=None, width_slope=0.0, wound_area_px=None, wound_area_pct=None,
                  width_px=width, height_px=height, field_area_px=height*width,
                  method='scratch_pixel_forest_v2', area_definition='outer_boundaries')
    if min(height, width) < 32:
        return result
    factor = min(1.0, WORKING_EDGE / max(height, width))
    work = image if factor == 1.0 else cv2.resize(
        image, (round(width*factor), round(height*factor)), interpolation=cv2.INTER_AREA)
    features = feature_stack(work)
    probability = _forest_votes(features.reshape(-1, features.shape[-1]), _model()).reshape(features.shape[:2])
    mask = cv2.medianBlur((probability >= .5).astype(np.uint8), 5)
    region = _select_region(mask, probability)
    if region is None:
        return result
    if _gap_core_cell_fraction(features, region) > .10:
        return result
    del features
    geometry = _measure_region(region, width/region.shape[1], height/region.shape[0], width, height)
    if geometry is not None:
        result.update(geometry)
    return result


def feature_stack(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    background = cv2.GaussianBlur(gray, (0, 0), max(2.0, .05*min(gray.shape)))
    flat = gray / np.maximum(background, 3.0)

    def std(k):
        mean = cv2.blur(flat, (k, k))
        return np.sqrt(np.maximum(cv2.blur(flat*flat, (k, k))-mean*mean, 0))

    fine, mid, coarse = std(7), std(17), std(41)
    gx = cv2.Sobel(flat, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(flat, cv2.CV_32F, 0, 1, ksize=3)
    magnitude = np.sqrt(gx*gx+gy*gy)
    level = float(np.percentile(fine[::4, ::4], 75))
    occupied = (fine >= max(.45*level, 1e-4)).astype(np.float32)
    ixx, iyy, ixy = [cv2.blur(v, (17, 17)) for v in (gx*gx, gy*gy, gx*gy)]
    coherence = np.sqrt((ixx-iyy)**2+4*ixy*ixy)/(ixx+iyy+1e-3)
    return np.stack((flat-1, np.abs(flat-cv2.blur(flat, (31, 31))), fine, mid, coarse,
                     magnitude, cv2.blur(magnitude, (17, 17)), cv2.blur(occupied, (41, 41)),
                     cv2.blur(occupied, (81, 81)),
                     cv2.blur(np.abs(cv2.Laplacian(flat, cv2.CV_32F, ksize=3)), (9, 9)),
                     fine/(coarse+1e-3), coherence), axis=-1).astype(np.float32)


def _model():
    global _MODEL
    if _MODEL is None:
        with np.load(MODEL_PATH, allow_pickle=False) as arrays:
            _MODEL = {key: arrays[key] for key in arrays.files}
    return _MODEL


def _verification_model():
    global _VERIFICATION_MODEL
    if _VERIFICATION_MODEL is None:
        with np.load(VERIFICATION_MODEL_PATH, allow_pickle=False) as arrays:
            _VERIFICATION_MODEL = {key: arrays[key] for key in arrays.files}
    return _VERIFICATION_MODEL


def _forest_votes(samples, model):
    votes = np.zeros(len(samples), np.int16)
    rows = np.arange(len(samples))
    trees = int(model['n_trees'])
    for tree in range(trees):
        node = np.zeros(len(samples), np.int32)
        indices, threshold = model['feat'][tree], model['thr'][tree]
        left, right = model['left'][tree], model['right'][tree]
        active = rows
        for _ in range(int(model['max_depth'])):
            current = node[active]
            unfinished = left[current] >= 0
            active = active[unfinished]
            if active.size == 0:
                break
            current = current[unfinished]
            branch = samples[active, indices[current]] <= threshold[current]
            node[active] = np.where(branch, left[current], right[current])
        votes += model['value'][tree][node] > 0
    # This is voting agreement, not a calibrated biological probability.
    return (votes/trees).astype(np.float32)


def _gap_core_cell_fraction(features, region):
    # Check cell coverage away from noisy margins using the hard-example-
    # weighted forest. Keeping segmentation separate preserves accepted edges.
    inside = region.astype(bool)
    distance = cv2.distanceTransform(region, cv2.DIST_L2, 5)
    core = np.flatnonzero((inside & (distance >= np.median(distance[inside]))).ravel())
    if core.size == 0:
        return 1.0
    indexes = core[np.linspace(0, core.size-1, min(2048, core.size)).astype(int)]
    votes = _forest_votes(features.reshape(-1, features.shape[-1])[indexes], _verification_model())
    return float((votes < .5).mean())


def _select_region(mask, agreement):
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count < 2:
        return None
    order = np.argsort(stats[1:, cv2.CC_STAT_AREA])[::-1]+1
    chosen = int(order[0])
    area = int(stats[chosen, cv2.CC_STAT_AREA])
    if area < .008*mask.size or area > .85*mask.size:
        return None
    if len(order) > 1 and stats[order[1], cv2.CC_STAT_AREA] >= .5*area:
        return None
    region = labels == chosen
    predicted = region & (agreement >= .5)
    if not predicted.any() or float(agreement[predicted].mean()) < .95:
        return None
    filled = binary_fill_holes(region)
    if area < .90*np.count_nonzero(filled):
        return None
    return filled.astype(np.uint8)


def _longest(flags):
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False].astype(np.int8)))
    return int(np.max(edges[1::2]-edges[::2])) if edges.size else 0


def _boundary_axes(result):
    slope = result["width_slope"]
    along = np.array([slope, 1.0] if result["orientation"] == "vertical" else [1.0, slope])
    if along[1] < 0:
        along = -along
    along /= np.linalg.norm(along)
    return along, np.array([along[1], -along[0]])


def move_scratch_boundary(result, segment, side, dx, dy, endpoint=None):
    """Move one traced edge across the scratch, or taper the move to one end."""
    pair = result["boundaries"][segment]
    near, far = (np.asarray(edge, dtype=float) for edge in pair)
    edge = (near, far)[side]
    along, across = _boundary_axes(result)
    offset = np.dot([dx, dy], across) * across
    if endpoint is not None:
        positions = edge @ along
        extent = positions[-1] - positions[0]
        weights = np.clip((positions - positions[0]) / extent, 0, 1) if extent else np.linspace(0, 1, len(edge))
        offset = (weights if endpoint else 1 - weights)[:, None] * offset
    moved = np.clip(edge + offset, 0, [result["width_px"], result["height_px"]])
    original_width = (far - near) @ across
    width = ((far - moved) if side == 0 else (moved - near)) @ across
    if np.any(width + 1e-6 < np.minimum(original_width, 1.0)):
        return None
    updated = list(result["boundaries"])
    updated[segment] = list(pair)
    updated[segment][side] = moved.tolist()
    return updated


def measure_adjusted_scratch(result, boundaries):
    along, across = _boundary_axes(result)
    widths, weights = [], []
    area = 0.0
    for near, far in boundaries:
        near, far = np.asarray(near), np.asarray(far)
        width = (far - near) @ across
        intervals = np.abs(np.diff((near + far) @ along / 2))
        widths.extend(width)
        weights.extend((np.r_[0, intervals] + np.r_[intervals, 0]) / 2)
        polygon = np.concatenate((near, far[::-1]))
        area += abs(np.sum(polygon[:, 0] * np.roll(polygon[:, 1], -1)
                           - polygon[:, 1] * np.roll(polygon[:, 0], -1))) / 2
    if not sum(weights) or area <= 0:
        return result
    mean_width = float(np.average(widths, weights=weights))
    spread = float(np.sqrt(np.average((np.asarray(widths) - mean_width) ** 2, weights=weights)))
    return dict(result, boundaries=boundaries, method="manual_boundary_adjustment",
                mean_width_px=mean_width, width_sd_px=spread, wound_area_px=round(area),
                wound_area_pct=100 * round(area) / result["field_area_px"],
                automatic_result=result.get("automatic_result", result))


def _measure_region(region, sx, sy, native_width, native_height):
    yy, xx = np.nonzero(region)
    points = np.column_stack((xx, yy)).astype(np.float64)
    centered_x = points[:, 0]-points[:, 0].mean()
    centered_y = points[:, 1]-points[:, 1].mean()
    cross = np.mean(centered_x*centered_y)
    covariance = np.array([[np.mean(centered_x**2), cross], [cross, np.mean(centered_y**2)]])
    values, vectors = np.linalg.eigh(covariance)
    if values[0] <= 0 or values[1] < 2.0*values[0]:
        return None
    along = vectors[:, 1]
    if along[1] < 0 or (along[1] == 0 and along[0] < 0):
        along = -along
    across = np.array([along[1], -along[0]])
    along_positions = xx*along[0]+yy*along[1]
    across_positions = xx*across[0]+yy*across[1]
    rotation = np.stack((across, along))
    h, w = region.shape
    corners = np.array([[0, 0], [w, 0], [0, h], [w, h]], np.float64)
    projected = corners @ rotation.T
    offset = projected.min(axis=0)
    extent = np.ceil(projected.max(axis=0)-offset).astype(int)+1
    transform = np.column_stack((rotation, -offset))
    size = tuple(int(value) for value in extent)
    rotated = cv2.warpAffine(region, transform, size, flags=cv2.INTER_NEAREST)
    field = cv2.warpAffine(np.ones(region.shape, np.uint8), transform, size, flags=cv2.INTER_NEAREST)
    active = rotated.any(axis=1)
    scans = np.flatnonzero(active)
    if scans.size < 12:
        return None
    span = rotated.shape[1]
    near = rotated.argmax(axis=1).astype(float)
    far = (span-rotated[:, ::-1].argmax(axis=1)).astype(float)
    field_near = field.argmax(axis=1)
    field_far = span-field[:, ::-1].argmax(axis=1)
    valid = active & (near > field_near) & (far < field_far) & (far-near >= 3)
    widths = (far-near)[valid]
    if widths.size < max(12, .30*scans.size):
        return None
    median = float(np.median(widths))
    outline_pixels = float(np.sum((far-near)[active]))
    if np.count_nonzero(rotated) < .90*outline_pixels:
        return None
    # A side arm reaches the field boundary in the middle of the primary
    # direction. A diagonal single scratch meets boundaries at its ends.
    contacts = []
    for edge, fixed, horizontal in ((region[0], 0, True), (region[-1], h-1, True),
                                     (region[:, 0], 0, False), (region[:, -1], w-1, False)):
        locations = np.flatnonzero(edge)
        if locations.size >= max(3, .03*edge.size):
            middle = float(np.median(locations))
            contacts.append((middle, fixed) if horizontal else (fixed, middle))
    if len(contacts) >= 3:
        contact_points = np.asarray(contacts)
        positions = contact_points @ along
        lo, hi = along_positions.min(), along_positions.max()
        middle = (positions > lo+.3*(hi-lo)) & (positions < lo+.7*(hi-lo))
        side_positions = contact_points @ across
        if np.count_nonzero(middle) >= 2 and np.ptp(side_positions[middle]) > 1.5*median:
            return None
        center_across = float(np.median(across_positions))
        if np.any(middle & (abs(side_positions-center_across) > median)):
            return None
    if _longest(active & (far-near > 2.2*median)) > .10*scans.size:
        return None

    boundaries = []
    area = 0.0
    for segment in np.split(scans, np.flatnonzero(np.diff(scans) > 1)+1):
        if len(segment) < 2:
            continue
        left = median_filter(near[segment], 5, mode='nearest')
        right = median_filter(far[segment], 5, mode='nearest')
        step = max(1, round(len(segment)/220))
        indexes = np.unique(np.r_[np.arange(0, len(segment), step), len(segment)-1])
        y = np.r_[segment[0], segment[indexes]+.5, segment[-1]+1]
        a = np.r_[left[0], left[indexes], left[-1]]
        b = np.r_[right[0], right[indexes], right[-1]]
        pair = []
        for edge in (a, b):
            work_points = (np.column_stack((edge, y))+offset) @ rotation
            native = work_points * np.array([sx, sy])
            native[:, 0] = np.clip(native[:, 0], 0, native_width)
            native[:, 1] = np.clip(native[:, 1], 0, native_height)
            pair.append(native.round(3).tolist())
        polygon = np.concatenate((pair[0], pair[1][::-1]))
        area += .5*abs(np.dot(polygon[:, 0], np.roll(polygon[:, 1], 1))
                       -np.dot(polygon[:, 1], np.roll(polygon[:, 0], 1)))
        boundaries.append(pair)
    if not boundaries or area <= 0:
        return None
    native_along = along*np.array([sx, sy])
    perpendicular_scale = sx*sy/np.linalg.norm(native_along)
    widths *= perpendicular_scale
    vertical = abs(native_along[1]) >= abs(native_along[0])
    slope = native_along[0]/native_along[1] if vertical else native_along[1]/native_along[0]
    area_px = round(area)
    return dict(status='measured', orientation='vertical' if vertical else 'horizontal',
                boundaries=boundaries, mean_width_px=float(widths.mean()), width_sd_px=float(widths.std()),
                width_slope=float(slope), wound_area_px=area_px,
                wound_area_pct=100*area_px/(native_width*native_height))
