"""One physical layout and painter for isolated editing and Figure output."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from math import isclose

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPen

from core.composer_panel_layout import FLUORESCENCE_CHANNELS, POINT_MM
from core.composer_revision import FULL_FRAME, centered_physical_crop, crop_to_aspect, scale_length_um
from core.image_analysis.io_engine import resolve_channel_display_colors


FONT_RESOLUTION = 8
CORNERS = ('top-left', 'top-right', 'bottom-left', 'bottom-right')


@dataclass
class TextBox:
    rect: QRectF
    content: str
    style: dict
    key: tuple
    angle: int = 0


def font_for(model, style, units):
    font = QFont(style.get('font', model.font))
    font.setPixelSize(max(1, round(float(style.get('pt', model.pt)) * POINT_MM * units * FONT_RESOLUTION)))
    font.setBold(style.get('bold', model.bold))
    return font


def text_size(model, content, style, units):
    metrics = QFontMetricsF(font_for(model, style, units))
    return metrics.horizontalAdvance(content) / FONT_RESOLUTION, metrics.height() / FONT_RESOLUTION


def text_anchor_box(entry, cells):
    if entry['cell'] is not None:
        return cells[tuple(entry['cell'])]
    return next(iter(cells.values())).united(next(reversed(cells.values())))


def text_anchor(entry, cells):
    cell = text_anchor_box(entry, cells)
    return QPointF(cell.x() + entry['rx'] * cell.width(), cell.y() + entry['ry'] * cell.height())


def conflicting_headers(m, cells):
    if not m.free_boxes:
        return False
    if m.feature_merge:
        return bool(m.groups or m.matrix)
    for axis,idx in [('rows',0),('columns',1)]:
        headers=getattr(m,axis)
        if not (any(h.get('text') or h.get('mass') for h in headers)
                or any(item['axis']==axis for item in m.groups+m.matrix)):
            continue
        bands=[[] for _ in headers]
        for key,box in cells.items():
            bands[key[idx]].append((box.top(),box.bottom()) if idx==0 else (box.left(),box.right()))
        previous=None
        for band in bands:
            centers=[(a+b)/2 for a,b in band]
            if (previous is not None and min(centers)<=previous) or max(a for a,b in band)>=min(b for a,b in band):
                return True
            previous=max(centers)
    return False


def panel_geometry(model, width, units):
    gap_x = min(model.gap_x * units, width / max(1, 3 * len(model.columns)))
    gap_y = model.gap_y * units
    horizontal_wb = model.mode=='wb' and model.lane_axis=='columns'
    if horizontal_wb:
        gap_x=0.0
    # Group intervals can split when the user reorders their members.
    group_levels = defaultdict(list)
    for index, group in enumerate(model.groups):
        group_levels[group['axis']].append((index, group))
    matrix_levels = defaultdict(list)
    for index, entry in enumerate(model.matrix):
        matrix_levels[entry['axis']].append((index, entry))
    line = max([text_size(model, 'Mg', style, units)[1] for style in
                [{}, *model.rows, *model.columns, *model.groups, *model.matrix]]) + units * .7
    effective = lambda entry: ' '.join(filter(None, (entry['text'], entry.get('mass'))))
    row_width = max([text_size(model, effective(style), style, units)[int(bool(style.get('vertical')))]
                     for style in model.rows] +
                    [text_size(model, entry['name'], entry, units)[0] for _, entry in matrix_levels['columns']] + [0])
    row_width += units if row_width else 0
    column_height = max([text_size(model,effective(style),style,units)[0] if style.get('vertical') else line
                         for style in model.columns if effective(style)] + [0])
    left = row_width + line * (len(group_levels['rows']) + len(matrix_levels['rows']))
    top = column_height + line * (len(group_levels['columns']) + len(matrix_levels['columns']))
    if top and row_width and left == row_width:
        top = max(top, line)
    left = min(left, width * .75)
    w = (width - left - gap_x * (len(model.columns) - 1)) / len(model.columns)
    if w <= 0:
        gap_x = 0
        w = (width - left) / len(model.columns)
    h = w / model.ratio if model.mode == 'grid' else max(4 * units, min(w / model.ratio, 10 * units))
    cells = {}
    y = top
    for r,row in enumerate(model.cells):
        aspect = next((cell.strip_aspect for cell in row if cell.asset and cell.strip_aspect>0),0.)
        height = w * len(model.columns) / aspect if horizontal_wb and aspect else h
        for c in range(len(row)):
            cells[r,c]=QRectF(left+c*(w+gap_x),y,w,height)
        y+=height+gap_y
    height=y-gap_y
    if model.free_boxes:
        height=model.free_height*width
        for r,c in cells:
            values=model.free_boxes.get(f'{r},{c}')
            if values:
                cells[r,c]=QRectF(*(value*width for value in values))
        if model.mode=='wb':
            w=cells[0,0].width()
            h=cells[0,0].height()
    texts, lines = [], []
    for r, style in enumerate(model.rows):
        if model.channel_axis == 'rows' and model.expected_channel((r,0)) in FLUORESCENCE_CHANNELS:
            color = resolve_channel_display_colors([model.expected_channel((r,0))])[0]
            style = {**style, 'color':QColor(color).darker(175).name()}
        texts.append(TextBox(QRectF(left - row_width, cells[r, 0].y(), max(0., row_width - units * .45), cells[r,0].height()),
                             effective(style), style, ('rows', r), -90 if style.get('vertical') else 0))
    for c, style in enumerate(model.columns):
        if model.channel_axis == 'columns' and model.expected_channel((0, c)) in FLUORESCENCE_CHANNELS:
            color = resolve_channel_display_colors([model.expected_channel((0, c))])[0]
            style = {**style, 'color': QColor(color).darker(175).name()}
        texts.append(TextBox(QRectF(cells[0, c].x(), top - column_height, w, column_height),
                             effective(style), style, ('columns', c), -90 if style.get('vertical') else 0))
    for index, entry in enumerate(model.matrix):
        axis = entry['axis']
        level = [i for i, _ in matrix_levels[axis]].index(index) + 1
        position = (top - column_height if axis == 'columns' else left - row_width) - level * line
        if axis == 'columns':
            texts.append(TextBox(QRectF(0, position, left, line), entry['name'], entry, ('matrix_name', index)))
        for i, value in enumerate(entry['values']):
            if axis == 'columns':
                rect = QRectF(cells[0, i].x(), position, w, line)
            else:
                rect = QRectF(position, cells[i, 0].y(), line, cells[i,0].height())
            texts.append(TextBox(rect, value, entry, ('matrix', index, i)))
    for index, group in enumerate(model.groups):
        axis = group['axis']
        level = len(matrix_levels[axis]) + [i for i, _ in group_levels[axis]].index(index) + 1
        position = (top - column_height if axis == 'columns' else left - row_width) - level * line
        for _, members in groupby(enumerate(group['members']), key=lambda pair: pair[1] - pair[0]):
            members = [member for _, member in members]
            if axis == 'columns':
                start, end = cells[0, members[0]].left(), cells[0, members[-1]].right()
                rect = QRectF(start, position, end - start, line - units * 1.25)
                inset = min(units * .35, (end - start) / 4)
                y = rect.bottom() + units * .2
                lines.extend((QLineF(start + inset, y, end - inset, y),
                              QLineF(start + inset, y, start + inset, y + units * .75),
                              QLineF(end - inset, y, end - inset, y + units * .75)))
            else:
                start, end = cells[members[0], 0].top(), cells[members[-1], 0].bottom()
                rect = QRectF(position, start, line - units * 1.25, end - start)
                inset = min(units * .35, (end - start) / 4)
                x = rect.right() + units * .2
                lines.extend((QLineF(x, start + inset, x, end - inset),
                              QLineF(x, start + inset, x + units * .75, start + inset),
                              QLineF(x, end - inset, x + units * .75, end - inset)))
            texts.append(TextBox(rect, group['text'], group, ('group', index), -90 if axis == 'rows' else 0))
    if model.free_boxes:
        if model.feature_merge:
            texts.clear()
            for (r,c),rect in cells.items():
                for axis,i,align in [('rows',r,'start'),('columns',c,'end')]:
                    style=getattr(model,axis)[i]
                    area=QRectF(rect.x(),rect.y()-line,rect.width(),line)
                    texts.append(TextBox(area,style['text'],dict(style,align=align),(axis,i)))
    for index, entry in enumerate(model.texts):
        anchor = text_anchor(entry, cells)
        width, height_text = text_size(model, entry['text'] or ' ', entry, units)
        angle = -90 if entry.get('vertical') else 0
        if not entry.get('point_anchor'):
            rect = QRectF(anchor.x(), anchor.y(), width + units, height_text + units * .45)
        else:
            rect = QRectF(anchor.x(), anchor.y(), max(4 * units, width + 2 * units), height_text + units)
            align = entry.get('align', 'center')
            offset = units if align == 'start' else rect.width() - units if align == 'end' else rect.width() / 2
            if angle:
                rect = QRectF(anchor.x() - rect.height() / 2, anchor.y() - offset, rect.height(), rect.width())
            else:
                rect.translate(-offset, -rect.height() / 2)
        texts.append(TextBox(rect, entry['text'], entry, ('free', index), angle))
    return cells, texts, lines, height


def paint_text(painter, model, box, units, *, factor=1.0):
    if not box.content:
        return
    style = box.style
    painter.save()
    rect = box.rect.translated(style.get('dx', 0) * units, style.get('dy', 0) * units)
    painter.translate(rect.center())
    painter.rotate(box.angle)
    width, height = (rect.height(), rect.width()) if box.angle else (rect.width(), rect.height())
    # Work with integer font sizes at eight times scene resolution.
    painter.scale(1 / FONT_RESOLUTION, 1 / FONT_RESOLUTION)
    painter.setFont(font_for(model, {**style, 'pt': style.get('pt', model.pt) * factor}, units))
    flags = {'start': Qt.AlignmentFlag.AlignLeft, 'end': Qt.AlignmentFlag.AlignRight}.get(
        style.get('align'), Qt.AlignmentFlag.AlignHCenter)
    if box.angle:
        flags = {'start': Qt.AlignmentFlag.AlignRight, 'end': Qt.AlignmentFlag.AlignLeft}.get(
            style.get('align'), Qt.AlignmentFlag.AlignHCenter)
    target = QRectF(-width * FONT_RESOLUTION / 2, -height * FONT_RESOLUTION / 2,
                    width * FONT_RESOLUTION, height * FONT_RESOLUTION)
    if style.get('background') in {'white', 'dark'}:
        painter.fillRect(target, QColor('#ffffff' if style['background'] == 'white' else '#222222'))
    painter.setPen(QColor(style.get('color') or ('#ffffff' if style.get('background') == 'dark' else '#191919')))
    if style.get('point_anchor'):
        target.adjust(units * FONT_RESOLUTION, 0, -units * FONT_RESOLUTION, 0)
    painter.drawText(target, int(flags | Qt.AlignmentFlag.AlignVCenter) | int(Qt.TextFlag.TextDontClip), box.content)
    painter.restore()


def cell_crop(cell, pixel_width, pixel_height, rect, calibration):
    base = cell.lane_bounds if cell.lane >= 0 else cell.crop
    if cell.field_um and calibration:
        x, y, w, h = base
        fit = centered_physical_crop(cell.field_um, rect.width() / rect.height(), pixel_width,
                                     pixel_height, calibration[0], (x + w / 2, y + h / 2), calibration[1])
        if fit is not None:
            return fit
    return crop_to_aspect(base, pixel_width / pixel_height, rect.width() / rect.height()) if cell.lane < 0 else base


def scale_category(cell, calibration):
    return cell.scale_group if any(cell.scale_group) else (f'{calibration[2]:.4g} µm/px', '')


def lane_runs(model, cells):
    vertical = model.mode=='wb' and model.lane_axis=='rows'
    for outside in range(len(model.columns) if vertical else len(model.rows)):
        positions = [(inside,outside) if vertical else (outside,inside)
                     for inside in range(len(model.rows) if vertical else len(model.columns))]
        row = [model.cells[r][c] for r,c in positions]
        start = 0
        while start < len(row):
            cell = row[start]
            end = start + 1
            while end < len(row) and cell.lane >= 0 and row[end].asset == cell.asset and row[end].strip == cell.strip and \
                    row[end].lane == cell.lane + end - start and isclose(
                        row[end-1].lane_bounds[0] + row[end-1].lane_bounds[2],row[end].lane_bounds[0],abs_tol=1e-6):
                end += 1
            rect = cells[positions[start]].united(cells[positions[end-1]])
            bounds = cell.lane_bounds
            if end > start + 1:
                final = row[end - 1].lane_bounds
                bounds = (bounds[0], bounds[1], final[0] + final[2] - bounds[0], bounds[3])
            yield positions[start], cell, rect, bounds, positions[end] if end < len(positions) else None
            start = end


def draw_scale(painter, model, rect, field_width, settings, units):
    length_um = float(settings.get('length', 0)) or scale_length_um(field_width)
    if not 0 < length_um <= field_width:
        return QRectF()
    length = rect.width() * length_um / field_width
    corner = settings.get('corner', 'bottom-right')
    margin = min(float(settings.get('margin', 1)) * units, rect.width() * .15, rect.height() * .15)
    label = f'{length_um:g} µm' if settings.get('number', True) else ''
    label_height = text_size(model, label, settings, units)[1] if label else 0
    x = rect.left() + margin if corner.endswith('left') else rect.right() - margin - length
    y = rect.top() + margin + label_height if corner.startswith('top') else rect.bottom() - margin
    color = settings.get('color', '#ffffff')
    pen = QPen(QColor(color))
    pen.setWidthF(float(settings.get('weight', .7)) * POINT_MM * units)
    painter.setPen(pen)
    painter.drawLine(QLineF(x, y, x + length, y))
    text_width = max(length, text_size(model, label, settings, units)[0] + units)
    box = QRectF(max(rect.left(), min(x + (length - text_width) / 2, rect.right() - text_width)),
                 y - label_height, text_width, label_height)
    paint_text(painter, model, TextBox(box, label, {**settings, 'color': color}, ()), units)
    return box.united(QRectF(x, y - units * .4, length, units * .8))


def paint_panel(painter, model, width, units, source, *, editing=False, selected=(), scale_selected=(),
                selected_elements=(), frame=None, paint_content=None):
    cells, texts, lines, height = panel_geometry(model, width, units)
    if frame is not None:
        painter.save()
        painter.setClipRect(frame)
    scale_categories = {}
    images = {}
    vertical = model.mode=='wb' and model.lane_axis=='rows'
    for position, cell, rect, bounds, next_position in lane_runs(model, cells):
        if cell.asset:
            pixmap, calibration = source(cell)
            if pixmap is not None and not pixmap.isNull():
                crop = bounds if cell.lane >= 0 else cell_crop(cell, pixmap.width(), pixmap.height(), rect, calibration)
                source_rect = QRectF(*(value * [pixmap.width(), pixmap.height()][i % 2] for i, value in enumerate(crop)))
                target = QRectF(rect)
                if cell.lane >= 0:
                    size = source_rect.size()
                    if vertical:
                        size.transpose()
                    fitted = size.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatio)
                    target.setSize(fitted)
                    target.moveCenter(rect.center())
                if paint_content is None or not paint_content(cell, rect, crop):
                    if vertical and cell.lane>=0:
                        painter.save()
                        painter.translate(target.center())
                        painter.rotate(90)
                        rotated = QRectF(-target.height()/2,-target.width()/2,target.height(),target.width())
                        painter.drawPixmap(rotated,pixmap,source_rect)
                        painter.restore()
                    else:
                        painter.drawPixmap(target, pixmap, source_rect)
                if calibration and model.mode != 'wb':
                    field = source_rect.width() * calibration[0]
                    scale_categories[position] = (scale_category(cell, calibration),float(f'{field/target.width():.4g}'))
                    images[position] = (pixmap, source_rect, target, field)
            elif paint_content is not None:
                paint_content(cell, rect, FULL_FRAME)
        elif editing:
            painter.fillRect(rect, QColor('#efece8'))
        if model.mode == 'wb' and next_position is not None:
            r,c=next_position
            following = model.cells[r][c]
            if cell.asset and following.asset and (cell.lane >= 0 or following.lane >= 0 or cell.asset != following.asset):
                painter.setPen(QPen(QColor('#272727'), .35 * units, Qt.PenStyle.DashLine))
                if vertical:
                    y=(rect.bottom()+cells[next_position].top())/2
                    painter.drawLine(QLineF(rect.left(),y,rect.right(),y))
                else:
                    x=(rect.right()+cells[next_position].left())/2
                    painter.drawLine(QLineF(x,rect.top(),x,rect.bottom()))
    scale_hits = {}
    for position in model.scale_positions(scale_categories):
        r, c = position
        pixmap, source_rect, rect, field = images[position]
        style = {**model.scale, **model.cells[r][c].scale}
        if style.get('color', 'auto') == 'auto':
            img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB32)
            corner = style.get('corner', 'bottom-right')
            x = source_rect.left() + source_rect.width() * (.14 if corner.endswith('left') else .86)
            y = source_rect.top() + source_rect.height() * (.14 if corner.startswith('top') else .86)
            color = img.pixelColor(min(img.width()-1, max(0, int(x))), min(img.height()-1, max(0, int(y))))
            style['color'] = '#181818' if color.lightness() > 152 else '#ffffff'
        scale_hits[position] = draw_scale(painter, model, rect, field, style, units)
        if editing and position in scale_selected and scale_hits[position].isValid():
            painter.setPen(QPen(QColor('#cb7038'), 1))
            painter.drawRect(scale_hits[position].adjusted(-2, -2, 2, 2))
    painter.setPen(QPen(QColor('#252525'), .18 * units))
    for line in lines:
        painter.drawLine(line)
    for box in texts:
        paint_text(painter, model, box, units)
        if editing and box.key in selected_elements:
            painter.setPen(QPen(QColor('#cb7038'), 1, Qt.PenStyle.DashLine))
            painter.drawRect(box.rect.translated(box.style.get('dx', 0) * units, box.style.get('dy', 0) * units))
    if editing:
        for position, rect in cells.items():
            r, c = position
            cell = model.cells[r][c]
            if position in selected:
                painter.setPen(QPen(QColor('#cb7038'), 1.6))
                painter.drawRect(rect)
            expected = model.expected_channel(position)
            if cell.channel and expected and cell.channel != expected:
                painter.fillRect(QRectF(rect.x(), rect.y(), rect.width(), units * 3.3), QColor('#ffe8b1'))
                paint_text(painter, model, TextBox(QRectF(rect.x(), rect.y(), rect.width(), units * 3.3),
                           f'⚠ {cell.channel}≠{expected}', {'pt': 6}, ()), units)
    if frame is not None:
        painter.restore()
    return scale_hits
