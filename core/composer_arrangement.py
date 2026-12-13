"""Physical-millimeter layout commands for Composer panel references."""
from dataclasses import dataclass
from statistics import mean

from core.models.composer import PanelReference


PAGE_PRESETS = (
    ("nature_full", "Nature 双栏整页 · 竖", "Nature Full · Portrait", 183, 230),
    ("nature_single", "Nature 单栏长图 · 竖", "Nature Single · Portrait", 89, 160),
    ("cell_full", "Cell 双栏整页 · 竖", "Cell Full · Portrait", 174, 230),
    ("a4_portrait", "A4 纵向整页 · 竖", "A4 Portrait", 210, 297),
    ("nature_half", "Nature 双栏半页 · 横", "Nature Half · Landscape", 183, 135),
    ("cell_half", "Cell 双栏半页 · 横", "Cell Half · Landscape", 174, 125),
    ("a4_landscape", "A4 横向 · 横", "A4 Landscape", 297, 210),
)
TEMPLATES = (
    ("row2", "1×2 横排", "1×2 row"),
    ("row3", "1×3 横排", "1×3 row"),
    ("grid22", "2×2 四宫格", "2×2 grid"),
    ("top2bot1", "2+1 宽图", "2+1 wide"),
    ("left1right2", "1+2 左大", "1+2 left"),
    ("top3bot2", "3+2 组合", "3+2 panels"),
    ("portrait3r", "2+2+1 竖页", "2+2+1 tall"),
    ("singleCol", "单栏竖排", "1 column"),
)
DEFAULT_TEMPLATE = "top3bot2"
DEFAULT_LABEL_PRESET = "outside-top"
LABEL_PRESETS = {
    "outside-top": (0.0, -4.8, "#111111", "none", 3.5, 7.5),
    "outside-left": (-4.6, 0.0, "#111111", "none", 7.5, 3.5),
    "inside": (1.4, 1.2, "auto", "auto", 3.0, 3.0),
}


@dataclass(frozen=True)
class LayoutArea:
    x: float
    y: float
    width: float
    height: float
    column_gap: float
    row_gap: float


def layout_area(canvas):
    margin = float(canvas.get("margin_mm", 4.0))
    preset = canvas.get("label_preset", DEFAULT_LABEL_PRESET)
    left = margin + (5.0 if preset == "outside-left" else 0.0)
    top = margin + (5.0 if preset == "outside-top" else 0.0)
    return LayoutArea(
        left, top,
        max(1.0, float(canvas["width_mm"]) - margin - left),
        max(1.0, float(canvas["height_mm"]) - margin - top),
        float(canvas.get("column_gap_mm", 3.5)), float(canvas.get("row_gap_mm", 7.5)),
    )


def panel_rows(references):
    ordered = sorted(references, key=lambda ref: (ref.y_mm, ref.layer_index))
    if not ordered:
        return []
    tolerance = max(8.0, mean(ref.height_mm for ref in ordered) * 0.38)
    rows: list[list[PanelReference]] = []
    for ref in ordered:
        row = next((row for row in rows if abs(ref.y_mm - row[0].y_mm) <= tolerance), None)
        if row is None:
            rows.append([ref])
        else:
            row.append(ref)
    return [sorted(row, key=lambda ref: (ref.x_mm, ref.layer_index)) for row in rows]


def aspect(ref):
    if not ref.aspect_locked:
        return max(0.01, ref.width_mm / max(0.01, ref.height_mm))
    return max(0.01, ref.original_aspect_ratio)


def _set_geometry(ref, x, y, width, height):
    ref.x_mm, ref.y_mm, ref.width_mm, ref.height_mm = (
        round(x, 3), round(y, 3), round(width, 3), round(height, 3)
    )


def _gap(gap, space, count):
    return min(gap, space / (2 * (count - 1))) if count > 1 else gap


def _row_height(refs, width, gap):
    return (width - gap * (len(refs) - 1)) / sum(aspect(ref) for ref in refs)


def arrange_row(refs, x, y, gap, *, width=None, max_height=None):
    if not refs:
        return 0.0
    if width is not None:
        gap = _gap(gap, width, len(refs))
        height = _row_height(refs, width, gap)
    else:
        height = mean(ref.height_mm for ref in refs)
    if max_height is not None:
        height = min(height, max_height)
    for ref in refs:
        panel_width = height * aspect(ref)
        _set_geometry(ref, x, y, panel_width, height)
        x += panel_width + gap
    return height


def arrange_column(refs, x, y, gap, width):
    for ref in refs:
        height = width / aspect(ref)
        _set_geometry(ref, x, y, width, height)
        y += height + gap


def _portrait_rows(refs):
    if len(refs) <= 3:
        return [[ref] for ref in refs]
    if len(refs) == 4:
        return [refs[:2], refs[2:3], refs[3:]]
    if len(refs) == 5:
        return [refs[:2], refs[2:4], refs[4:]]
    return [refs[:2], refs[2:5], refs[5:]]


def arrange_template(refs, template, area):
    if not refs:
        return
    x, y, width, height = area.x, area.y, area.width, area.height
    column_gap, row_gap = area.column_gap, area.row_gap
    if template == "singleCol":
        row_gap = _gap(row_gap, height, len(refs))
        fit_width = (height - row_gap * (len(refs) - 1)) / sum(1 / aspect(ref) for ref in refs)
        arrange_column(refs, x, y, row_gap, min(width, fit_width))
        return
    if template == "left1right2" and len(refs) > 1:
        left, right, remainder = refs[0], refs[1:3], refs[3:]
        top_height = height * 0.64 if remainder else height
        row_gap = _gap(row_gap, top_height, len(right) + bool(remainder))
        inverse_aspects = sum(1 / aspect(ref) for ref in right)
        stack_gap = row_gap * (len(right) - 1)
        right_width = min(width * 0.58, (width - column_gap - stack_gap * aspect(left))
                          / (1 + aspect(left) * inverse_aspects),
                          (top_height - stack_gap) / inverse_aspects)
        if right_width > 0:
            used_height = right_width * inverse_aspects + stack_gap
            left_width = used_height * aspect(left)
            _set_geometry(left, x, y, left_width, used_height)
            arrange_column(right, x + left_width + column_gap, y, row_gap, right_width)
            arrange_row(remainder, x, y + used_height + row_gap, column_gap, width=width,
                        max_height=max(0.001, height - used_height - row_gap))
            return
    if template in {"row2", "row3", "grid22"}:
        columns = 3 if template == "row3" else 2
        rows = [refs[i:i + columns] for i in range(0, len(refs), columns)]
        row_gap = _gap(row_gap, height, len(rows))
        limits = [(height - row_gap * (len(rows) - 1)) / len(rows)] * len(rows)
    elif template == "portrait3r":
        rows = _portrait_rows(refs)
        row_gap = _gap(row_gap, height, len(rows))
        natural = [_row_height(row, width, _gap(column_gap, width, len(row))) for row in rows]
        scale = min(1.0, (height - row_gap * (len(rows) - 1)) / sum(natural))
        limits = [value * scale for value in natural]
    else:
        columns = 2 if template == "top2bot1" else 3
        rows = [refs[:columns], refs[columns:]]
        if template == "top2bot1" and len(rows[-1]) > 1:
            rows[-1:] = [refs[2:3], refs[3:]]
        rows = [row for row in rows if row]
        row_gap = _gap(row_gap, height, len(rows))
        limits = [height * (0.54 if columns == 2 else 0.48)]
        if len(rows) > 1:
            limits.extend([None] * (len(rows) - 1))
    bottom = y + height
    for index, (row, limit) in enumerate(zip(rows, limits)):
        remaining = max(0.001, bottom - y)
        if limit is None:
            limit = (remaining - row_gap) * 0.56 if index < len(rows) - 1 else remaining
        used = arrange_row(row, x, y, column_gap, width=width, max_height=max(0.001, min(limit, remaining)))
        y += used + row_gap


def arrange_selection(refs, action, area, page_width):
    if action in {"fill_row", "equal_row"}:
        refs.sort(key=lambda ref: ref.x_mm)
        arrange_row(refs, area.x if action == "fill_row" else refs[0].x_mm,
                    min(ref.y_mm for ref in refs), area.column_gap,
                    width=area.width if action == "fill_row" else None)
    elif action == "equal_column":
        refs.sort(key=lambda ref: ref.y_mm)
        arrange_column(refs, min(ref.x_mm for ref in refs), refs[0].y_mm,
                       area.row_gap, mean(ref.width_mm for ref in refs))
    elif action in {"horizontal_gap", "vertical_gap"}:
        coordinate, dimension, gap = ("x_mm", "width_mm", area.column_gap) if action == "horizontal_gap" else (
            "y_mm", "height_mm", area.row_gap)
        refs.sort(key=lambda ref: getattr(ref, coordinate))
        position = getattr(refs[0], coordinate)
        for ref in refs:
            setattr(ref, coordinate, position)
            position += getattr(ref, dimension) + gap
    elif action == "center_page":
        left = min(ref.x_mm for ref in refs)
        right = max(ref.x_mm + ref.width_mm for ref in refs)
        offset = (page_width - right - left) / 2
        for ref in refs:
            ref.x_mm += offset
    elif action == "swap":
        first, second = refs
        x, y, height = first.x_mm, first.y_mm, first.height_mm
        _set_geometry(first, second.x_mm, second.y_mm, second.height_mm * aspect(first), second.height_mm)
        _set_geometry(second, x, y, height * aspect(second), height)
