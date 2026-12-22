# 1.3.0 PyQt6 compatibility and Figure editing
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


def crop_between_points(x0, y0, x1, y1):
    """Intersect either drag direction with the original normalized source."""
    values = tuple(max(0., min(1., float(v))) for v in (x0, y0, x1, y1))
    x0, y0, x1, y1 = values
    left, right = sorted((x0,x1))
    top, bottom = sorted((y0,y1))
    return read_crop((left, top, right-left, bottom-top))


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

def affected_below(ref, old_rect, refs, *, row_gap=0.0):
    """Push the newly affected vertical chain, with the Figure's row spacing."""
    if ref.y_mm + ref.height_mm <= old_rect[1] + old_rect[3] and ref.width_mm <= old_rect[2]:
        return
    # Work in original top-to-bottom order so branches of the chain cannot
    # skip or overtake each other after one item has already moved.
    moved = [(ref,old_rect)]
    for other in sorted(refs,key=lambda item:item.y_mm):
        if other is ref or not other.visible or other.locked:
            continue
        x,y,w,h = original = (other.x_mm,other.y_mm,other.width_mm,other.height_mm)
        destination=y
        for changed,old in moved:
            old_x,old_y,old_w,old_h = old
            if y <= old_y or x >= changed.x_mm+changed.width_mm-1e-6 or x+w <= changed.x_mm+1e-6:
                continue
            bottom=changed.y_mm+changed.height_mm
            # Trigger on new physical overlap. Apply the gap only when
            # the resized item or a displaced neighbor needs to move it.
            if y >= bottom-1e-6:
                continue
            already_overlapped = old_x < x+w-1e-6 and x < old_x+old_w-1e-6 and y < old_y+old_h-1e-6
            if already_overlapped and bottom <= old_y+old_h+1e-6:
                continue
            destination=max(destination,bottom+max(0.,row_gap))
        if destination > y:
            other.y_mm=destination
            moved.append((other,original))

