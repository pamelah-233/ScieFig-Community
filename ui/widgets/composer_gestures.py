"""Composer-only geometry and feedback for the shared canvas gesture loop."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPen

from core.composer_arrangement import layout_area
from ui.widgets.canvas_object_interaction import ALT, SHIFT, alive


class ComposerGestures:
    custom_selection_paint = True

    def __init__(self, canvas, controller, units_per_mm):
        self.canvas = canvas
        self.controller = controller
        self.interaction = canvas.view.object_interaction
        self.view = canvas.view
        self.units = units_per_mm
        self.group_start = None
        self.handle = None
        self.swap_target = None
        self.gap_marks = []
        self.hud = ''

    def _panels(self):
        return [item for item in self.interaction.selected()
                if item.data(0) == 'panel_ref' and not item.ref.locked]

    def select_all(self):
        if self.canvas.project is None or 'label_preset' not in self.canvas.current_figure().canvas:
            return False
        for item in self.interaction.items():
            item.setSelected(item.data(0) == 'panel_ref' and not item.ref.locked)
        return True

    def nudge_step(self, selected, modifiers, default):
        if all(self._label(item) for item in selected):
            return (1.0 if modifiers & SHIFT else 0.2) * self.units
        if all(item.data(0) == 'panel_ref' for item in selected):
            return (2.0 if modifiers & SHIFT else 0.5) * self.units
        return default

    @staticmethod
    def _corners(rect):
        return [rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()]

    @staticmethod
    def _label(item):
        annotation = getattr(item, 'annotation', None)
        return annotation is not None and annotation.properties.get('role') == 'panel_label'

    def begin(self, viewport_point):
        panels = self._panels()
        if len(panels) < 2:
            return False
        bounds = self.interaction.bounds(panels)
        for index, corner in enumerate(self._corners(bounds)):
            if (self.view.mapFromScene(corner) - viewport_point).manhattanLength() <= 11:
                self.handle = index
                self.group_start = bounds, [(item, item.current_geometry()) for item in panels]
                return True
        return False

    def resize_group(self, point, modifiers):
        bounds, originals = self.group_start
        handle, anchor = self._corners(bounds)[self.handle], self._corners(bounds)[3 - self.handle]
        projected = QPointF(point)
        self.interaction.guides = []
        if self.interaction.snap_enabled and not modifiers & ALT:
            projected = self._snap_point(projected, {item for item, _ in originals})
        dx, dy = handle.x() - anchor.x(), handle.y() - anchor.y()
        factor = ((projected.x() - anchor.x()) * dx + (projected.y() - anchor.y()) * dy) / (dx * dx + dy * dy)
        minimum = max(0.1, max(2 / min(w, h) for _, (_, _, w, h) in originals))
        factor = max(minimum, factor)
        for item, (x, y, width, height) in originals:
            if not alive(item):
                continue
            x = anchor.x() / self.units + (x - anchor.x() / self.units) * factor
            y = anchor.y() / self.units + (y - anchor.y() / self.units) * factor
            item.apply_geometry(x, y, width * factor, height * factor, repaint=False, notify=False)
        self.canvas.reference_changed()
        self.hud = f'{bounds.width() * factor / self.units:.1f} × {bounds.height() * factor / self.units:.1f} mm'

    def _targets(self, moving, labels=False):
        figure = self.canvas.current_figure()
        area = layout_area(figure.canvas)
        paper = self.canvas.paper_rect
        if labels:
            targets = {'x': [0.0, area.x * self.units], 'y': [0.0, area.y * self.units]}
        else:
            targets = {'x': [paper.left(), paper.center().x(), paper.right(), area.x * self.units,
                             (area.x + area.width) * self.units],
                       'y': [paper.top(), paper.center().y(), paper.bottom(), area.y * self.units,
                             (area.y + area.height) * self.units]}
        others = []
        for item in self.interaction.items():
            if item in moving:
                continue
            if labels and self._label(item):
                targets['x'].append(item.scenePos().x())
                targets['y'].append(item.scenePos().y())
            elif not labels and item.data(0) == 'panel_ref':
                rect = item.sceneBoundingRect()
                others.append((item, rect))
                for axis in ('x', 'y'):
                    targets[axis].extend(self._coordinates(rect, axis))
        return targets, others

    @staticmethod
    def _coordinates(rect, axis):
        return ((rect.left(), rect.center().x(), rect.right()) if axis == 'x'
                else (rect.top(), rect.center().y(), rect.bottom()))

    def _snap_point(self, point, moving):
        targets, _ = self._targets(moving)
        tolerance = 8 / max(0.1, self.view.transform().m11())
        point = QPointF(point)
        for axis in ('x', 'y'):
            position = getattr(point, axis)()
            guide = min(targets[axis], key=lambda value: abs(value - position))
            if abs(guide - position) <= tolerance:
                getattr(point, 'set' + axis.upper())(guide)
                self.interaction.guides.append((axis, guide))
        return point

    def snap_resize(self, ref, rect, role, modifiers, keep_aspect):
        self.interaction.guides = []
        self.hud = f'{rect.width() / self.units:.1f} × {rect.height() / self.units:.1f} mm'
        if not self.interaction.snap_enabled or modifiers & ALT:
            return rect
        movable = {item for item in self.interaction.items() if getattr(item, 'ref', None) is ref}
        x = rect.left() if 'w' in role else rect.right()
        y = rect.top() if 'n' in role else rect.bottom()
        snapped = self._snap_point(QPointF(x, y), movable)
        ratio = rect.width() / max(0.01, rect.height())
        all_guides = dict(self.interaction.guides)
        horizontal = bool({'w', 'e'} & set(role))
        vertical = bool({'n', 's'} & set(role))
        if keep_aspect and horizontal and vertical and len(all_guides) == 2:
            if abs(snapped.x() - x) <= abs(snapped.y() - y):
                del all_guides['y']
            else:
                del all_guides['x']
        result = QRectF(rect)
        if horizontal and 'x' in all_guides:
            (result.setLeft if 'w' in role else result.setRight)(snapped.x())
            if keep_aspect:
                height = result.width() / ratio
                if 'n' in role:
                    result.setTop(rect.bottom() - height)
                elif 's' in role:
                    result.setBottom(rect.top() + height)
                else:
                    result.setTop(rect.center().y() - height / 2)
                    result.setHeight(height)
        if vertical and 'y' in all_guides:
            (result.setTop if 'n' in role else result.setBottom)(snapped.y())
            if keep_aspect:
                width = result.height() * ratio
                if 'w' in role:
                    result.setLeft(rect.right() - width)
                elif 'e' in role:
                    result.setRight(rect.left() + width)
                else:
                    result.setLeft(rect.center().x() - width / 2)
                    result.setWidth(width)
        self.interaction.guides = [(axis, guide) for axis, guide in all_guides.items()
                                   if (horizontal if axis == 'x' else vertical)]
        if min(result.width(), result.height()) < 4 * self.units:
            return rect
        self.hud = f'{result.width() / self.units:.1f} × {result.height() / self.units:.1f} mm'
        return result

    def move_delta(self, delta, locked_axis, modifiers):
        self.gap_marks.clear()
        self.swap_target = None
        moving = self.interaction.starts
        if not moving:
            return delta
        is_label_move = all(self._label(item) for item in moving)
        is_panel_move = all(item.data(0) == 'panel_ref' for item in moving)
        if not (is_label_move or is_panel_move):
            return self.interaction._snap(delta, locked_axis) if self.interaction.snap_enabled and not modifiers & ALT else delta
        bounds = self.interaction.start_bounds.translated(delta)
        targets, other_panels = self._targets(moving, labels=is_label_move)
        if is_panel_move and len(moving) == 1 and not modifiers & ALT:
            hit = self.view.mapToScene(self.interaction.last_view)
            self.swap_target = next((item for item, rect in other_panels if not item.ref.locked and
                                     rect.adjusted(rect.width() * .22, rect.height() * .22,
                                                   -rect.width() * .22, -rect.height() * .22).contains(hit)), None)
        tolerance = (6 if is_label_move else 8) / max(0.1, self.view.transform().m11())
        area = layout_area(self.canvas.current_figure().canvas)
        if self.interaction.snap_enabled and not modifiers & ALT:
            for axis in ('x', 'y'):
                if locked_axis and axis != locked_axis:
                    continue
                values = [getattr(start + delta, axis)() for start in moving.values()] if is_label_move else self._coordinates(bounds, axis)
                candidates = [(target - value, target, None) for target in targets[axis] for value in values]
                if is_panel_move:
                    for _, rect in other_panels:
                        self._gap_candidates(candidates, bounds, rect, axis, area)
                offset, guide, mark = min(candidates, key=lambda candidate: abs(candidate[0]))
                if abs(offset) <= tolerance:
                    delta += QPointF(offset, 0) if axis == 'x' else QPointF(0, offset)
                    self.interaction.guides.append((axis, guide))
                    if mark:
                        self.gap_marks.append(mark)
        first = next(iter(moving.values())) + delta
        if is_label_move:
            annotation = next(iter(moving)).annotation
            ref = next((r for r in self.canvas.current_figure().panel_refs
                        if r.ref_uid == annotation.properties.get('panel_ref_uid')), None)
            self.hud = f'{annotation.properties.get("content", "")} · Y {first.y() / self.units:.1f} mm'
            if ref is not None:
                self.hud += f' · Δ({first.x() / self.units - ref.x_mm:+.1f}, {first.y() / self.units - ref.y_mm:+.1f}) mm'
        else:
            self.hud = (f'X {first.x() / self.units:.1f} · Y {first.y() / self.units:.1f} mm'
                        if self.swap_target is None else '⇄')
        return delta

    def _gap_candidates(self, candidates, bounds, rect, axis, area):
        if axis == 'x' and bounds.top() < rect.bottom() and bounds.bottom() > rect.top():
            gap = area.column_gap * self.units
            y = max(rect.top(), bounds.top()) + 14
            candidates.extend([
                (rect.right() + gap - bounds.left(), rect.right() + gap,
                 (QPointF(rect.right(), y), QPointF(rect.right() + gap, y), area.column_gap)),
                (rect.left() - gap - bounds.right(), rect.left() - gap,
                 (QPointF(rect.left() - gap, y), QPointF(rect.left(), y), area.column_gap)),
            ])
        if axis == 'y' and bounds.left() < rect.right() and bounds.right() > rect.left():
            gap = area.row_gap * self.units
            x = max(rect.left(), bounds.left()) + 14
            candidates.extend([
                (rect.bottom() + gap - bounds.top(), rect.bottom() + gap,
                 (QPointF(x, rect.bottom()), QPointF(x, rect.bottom() + gap), area.row_gap)),
                (rect.top() - gap - bounds.bottom(), rect.top() - gap,
                 (QPointF(x, rect.top() - gap), QPointF(x, rect.top()), area.row_gap)),
            ])

    def finish(self, mode, cancelled):
        interaction = self.interaction
        if not cancelled and mode == 'move' and interaction.dragged and alive(self.swap_target) and interaction.starts:
            item, original = next(iter(interaction.starts.items()))
            if alive(item):
                item.setPos(original)
                self.controller.arrange_panels('swap', ids={item.ref.ref_uid, self.swap_target.ref.ref_uid})
        elif not cancelled and mode == 'move' and interaction.dragged and interaction.starts:
            if any(item.data(0) == 'panel_ref' for item in interaction.starts if alive(item)):
                self.canvas.current_figure().canvas['layout_template'] = ''
                self.canvas._renumber_auto_labels()
                self.canvas.reference_changed()
            self.canvas.render()
        if not cancelled and mode == 'adapter_resize' and interaction.dragged:
            self.canvas.current_figure().canvas['layout_template'] = ''
            self.canvas.reference_changed()
            self.canvas.render()
        self.group_start = self.handle = self.swap_target = None
        self.gap_marks.clear()
        self.hud = ''

    def paint(self, painter):
        from PyQt6.QtGui import QFont
        from core.utils.i18n import get_language

        interaction = self.interaction
        selected = interaction.selected()
        panels = self._panels()
        labels = [item for item in selected if self._label(item)]
        others = [item for item in selected if item not in panels and item not in labels]

        # 1. Selected panels: crisp #2f7dff outline
        painter.setBrush(Qt.BrushStyle.NoBrush)
        panel_pen = QPen(QColor('#2f7dff'), 1.8)
        painter.setPen(panel_pen)
        for item in panels:
            rect = self.view.mapFromScene(item.sceneBoundingRect()).boundingRect()
            painter.drawRect(rect)

        # 2. Selected non-label annotations (text/shapes/lines/arrows)
        other_pen = QPen(QColor('#2f7dff'), 1.4)
        painter.setPen(other_pen)
        for item in others:
            painter.drawPolygon(self.view.mapFromScene(item.mapToScene(item.boundingRect())))

        # 3. Selected panel labels: refined copper dashed rounded ring OUTSIDE the letter!
        if labels:
            for item in labels:
                local = self.canvas.label_background_rect(item.annotation, item.document())
                scene_rect = item.mapRectToScene(local)
                vr = QRectF(self.view.mapFromScene(scene_rect).boundingRect()).adjusted(-3.0, -2.5, 3.0, 2.5)
                painter.setBrush(QColor(217, 119, 87, 30))
                painter.setPen(QPen(QColor('#d97757'), 1.6, Qt.PenStyle.DashLine))
                painter.drawRoundedRect(vr, 4.0, 4.0)

        # 4. Multi-panel group bounding box + blue corner handles + live mm size badge!
        if len(panels) > 1:
            scene_bounds = interaction.bounds(panels)
            group_rect = QRectF(self.view.mapFromScene(scene_bounds).boundingRect()).adjusted(-3.0, -3.0, 3.0, 3.0)
            painter.setBrush(QColor(47, 125, 255, 11))
            painter.setPen(QPen(QColor('#2f7dff'), 1.5, Qt.PenStyle.DashLine))
            painter.drawRect(group_rect)

            painter.setBrush(QColor('#2f7dff'))
            painter.setPen(QPen(QColor('#ffffff'), 1.8))
            for corner in self._corners(scene_bounds):
                pt = self.view.mapFromScene(corner)
                painter.drawRoundedRect(QRectF(pt.x() - 5.0, pt.y() - 5.0, 10.0, 10.0), 2.5, 2.5)

            size_text = f'{scene_bounds.width() / self.units:.1f} × {scene_bounds.height() / self.units:.1f} mm'
            tag_font = QFont(painter.font())
            tag_font.setPointSizeF(8.5)
            tag_font.setBold(True)
            painter.setFont(tag_font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(size_text) + 12
            th = 19
            tag_rect = QRectF(group_rect.right() - tw, group_rect.bottom() + 4.0, tw, th)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor('#2f7dff'))
            painter.drawRoundedRect(tag_rect, 4.0, 4.0)
            painter.setPen(QColor('#ffffff'))
            painter.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, size_text)

        # 5. Marquee rubber-band selection
        if interaction.marquee is not None:
            mrect = self.view.mapFromScene(interaction.marquee).boundingRect()
            painter.setBrush(QColor(47, 125, 255, 36))
            painter.setPen(QPen(QColor('#2f7dff'), 1.5))
            painter.drawRect(mrect)

        # 6. Smart snap guides (cyan dashed lines)
        if interaction.guides:
            guide_pen = QPen(QColor('#2ad0e8'), 1.3, Qt.PenStyle.DashLine)
            painter.setPen(guide_pen)
            vp = self.view.viewport()
            for axis, coordinate in interaction.guides:
                pt = self.view.mapFromScene(QPointF(coordinate, coordinate))
                if axis == 'x':
                    painter.drawLine(pt.x(), 0, pt.x(), vp.height())
                else:
                    painter.drawLine(0, pt.y(), vp.width(), pt.y())

        # 7. Drag-to-Swap target overlay
        if alive(self.swap_target):
            srect = QRectF(self.view.mapFromScene(self.swap_target.sceneBoundingRect()).boundingRect())
            painter.setBrush(QColor(217, 119, 87, 78))
            painter.setPen(QPen(QColor('#d97757'), 2.8))
            painter.drawRect(srect)
            swap_txt = '⇄ 松手互换位置' if get_language() != 'en' else '⇄ Release to swap'
            sfont = QFont(painter.font())
            sfont.setPointSizeF(9.5)
            sfont.setBold(True)
            painter.setFont(sfont)
            fm = painter.fontMetrics()
            pw = fm.horizontalAdvance(swap_txt) + 18
            pill = QRectF(srect.center().x() - pw / 2, srect.center().y() - 13, pw, 26)
            painter.setBrush(QColor(24, 18, 14, 215))
            painter.setPen(QPen(QColor('#f0cab3'), 1.2))
            painter.drawRoundedRect(pill, 6.0, 6.0)
            painter.setPen(QColor('#ffffff'))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, swap_txt)

        # 8. Equal-gap terracotta callout marks
        if self.gap_marks:
            gfont = QFont(painter.font())
            gfont.setPointSizeF(8.0)
            gfont.setBold(True)
            painter.setFont(gfont)
            fm = painter.fontMetrics()
            for start, end, gap in self.gap_marks:
                p1, p2 = self.view.mapFromScene(start), self.view.mapFromScene(end)
                painter.setPen(QPen(QColor('#d97757'), 2.0))
                painter.drawLine(p1, p2)
                if abs(p1.y() - p2.y()) <= 2:
                    painter.drawLine(p1.x(), p1.y() - 6, p1.x(), p1.y() + 6)
                    painter.drawLine(p2.x(), p2.y() - 6, p2.x(), p2.y() + 6)
                else:
                    painter.drawLine(p1.x() - 6, p1.y(), p1.x() + 6, p1.y())
                    painter.drawLine(p2.x() - 6, p2.y(), p2.x() + 6, p2.y())
                gtxt = f'{gap:.1f}mm'
                gw = fm.horizontalAdvance(gtxt) + 10
                mid = (p1 + p2) / 2
                pill = QRectF(mid.x() - gw / 2, mid.y() - 22, gw, 16)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor('#d97757'))
                painter.drawRoundedRect(pill, 4.0, 4.0)
                painter.setPen(QColor('#1d120c'))
                painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, gtxt)

        # 9. Live drag/resize HUD pill
        if self.hud:
            hfont = QFont(painter.font())
            hfont.setPointSizeF(8.5)
            hfont.setBold(True)
            painter.setFont(hfont)
            point = interaction.last_view
            width = painter.fontMetrics().horizontalAdvance(self.hud) + 18
            x = min(point.x() + 14, self.view.viewport().width() - width - 6)
            y = max(6, point.y() - 30)
            hud_rect = QRectF(x, y, width, 23)
            painter.setBrush(QColor(22, 18, 15, 235))
            painter.setPen(QPen(QColor('#d97757'), 1.1))
            painter.drawRoundedRect(hud_rect, 5.0, 5.0)
            painter.setPen(QColor('#f0cab3'))
            painter.drawText(hud_rect, Qt.AlignmentFlag.AlignCenter, self.hud)
