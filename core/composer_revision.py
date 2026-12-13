"""Source-pixel geometry for Composer image placements."""

from math import ceil, floor, isfinite


FULL_FRAME = (0.0, 0.0, 1.0, 1.0)
TYPOGRAPHY_DEFAULTS = {'label_pt': 8.0, 'axis_pt': 7.0, 'tick_pt': 6.0, 'legend_pt': 6.0}


def read_crop(value):
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        return None
    try:
        x, y, width, height = map(float, value)
    except (TypeError, ValueError):
        return None
    if not all(map(isfinite, (x, y, width, height))):
        return None
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > 1.000000001 or y + height > 1.000000001:
        return None
    return x, y, min(width, 1 - x), min(height, 1 - y)


def crop_to_aspect(crop, pixel_aspect, frame_aspect):
    x, y, width, height = crop
    required = frame_aspect / pixel_aspect
    if width > height * required:
        result = height * required
        return x + (width - result) / 2, y, result, height
    result = width / required
    return x, y + (height - result) / 2, width, result


def pixel_bounds(crop, width, height):
    x, y, w, h = crop
    left, top = floor(x * width + 1e-8), floor(y * height + 1e-8)
    right = min(width, ceil((x + w) * width - 1e-8))
    bottom = min(height, ceil((y + h) * height - 1e-8))
    return left, top, max(1, right - left), max(1, bottom - top)


def within_frame(crop, frame):
    x, y, width, height = crop
    left, top, span_x, span_y = frame
    width, height = min(width, span_x), min(height, span_y)
    return (max(left, min(x, left + span_x - width)),
            max(top, min(y, top + span_y - height)), width, height)


def centered_physical_crop(target_um, frame_aspect, width_px, height_px, um_per_px, center, um_per_px_y=None):
    width = target_um / (width_px * um_per_px)
    height = target_um / frame_aspect / (height_px * (um_per_px_y or um_per_px))
    if not 0 < width <= 1 or not 0 < height <= 1:
        return None
    return within_frame((center[0] - width / 2, center[1] - height / 2, width, height), FULL_FRAME)


def scale_length_um(field_width_um):
    sizes = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 2000, 5000)
    ideal = field_width_um / 4
    return min((value for value in sizes if value <= field_width_um / 2),
               key=lambda value: abs(value - ideal), default=ideal)
