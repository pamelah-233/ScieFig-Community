"""Composer commands for in-place revision and calibrated panel crops."""

from dataclasses import replace
from math import isfinite
from uuid import uuid4

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPen
from PyQt6.QtWidgets import QGraphicsRectItem, QGraphicsSimpleTextItem

from core.composer_revision import FULL_FRAME, centered_physical_crop, within_frame
# Share the same local collision rule for reflow after replacement.
from core.composer_revision import affected_below

# Lightweight UI translation
from ui.labels import label

from ui.widgets.composer_canvas import MM_TO_PX


def local_plot_appearance(updated, baseline):
    from ui.controllers.composer_intake import local_plot_appearance as shared
    return shared(updated,baseline)


def refreshed_plot_revision(window, ref, old, fresh, item):
    from copy import deepcopy
    from core.chart_payload import attach_plot_payload, kind_availability, panel_plot_payload
    from core.models import ExternalImagePanel
    from core.plotting.layout_result import PLACEMENT_STYLE, apply_visual, render_layout_svg
    from ui.panels.result_workspace import write_result

    delta = old.data.get('placement_plot_appearance')
    if delta is None and old.data.get('layout_parent'):
        parent = window.project.get_panel(old.data['layout_parent'])
        old_plot, parent_plot = panel_plot_payload(old), panel_plot_payload(parent) if parent else None
        if old_plot and parent_plot:
            delta = local_plot_appearance(old_plot, parent_plot)
    if not isinstance(delta, dict) or not (delta.get('style') or delta.get('kind') or delta.get('style_removals')):
        return None
    plot = panel_plot_payload(fresh)
    if not plot:
        raise ValueError(label('当前来源不是可编辑图表，原图未变。', 'This source is not an editable chart. The old panel is unchanged.'))
    plot = deepcopy(plot)
    from ui.controllers.composer_intake import _apply_placement_style
    style = deepcopy(delta.get('style', {}))
    previous_plot=panel_plot_payload(old) or {}
    if previous_plot.get('assay_fields') and plot.get('assay_fields'):
        from core.analysis.assay_field_layout import field_appearance
        from core.plotting.layout_result import groups
        previous=previous_plot
        style=field_appearance(previous['statistics_result']['plot_data'],{
            'layout_field_uid_keys':previous.get('style',{}).get('layout_field_uid_keys',False),**style})
        present=set(groups(plot))
        for prop in ('layout_colors','layout_series_styles'):
            if prop in style:style[prop]={k:v for k,v in style[prop].items() if k in present}
        if 'layout_local_color_groups' in style:
            style['layout_local_color_groups']=[k for k in style['layout_local_color_groups'] if k in present]
    _apply_placement_style(plot,style,delta.get('style_removals'))
    kind = ref.chart_kind or delta.get('kind')
    if kind:
        options, unavailable = kind_availability(plot)
        if kind not in options or kind in unavailable:
            raise ValueError(label('本图图型不适用于新数据，原图未变。', 'The current chart type does not fit the new data. The old panel is unchanged.'))
        plot['chart_kind'] = kind
    folder = window._generated_asset_dir() / 'composer_refresh'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (uuid4().hex + '.svg')
    write_result(target, render_layout_svg(plot, dpi=item.source_dpi))
    revision = ExternalImagePanel(panel_id=old.panel_id)
    revision.data.update(deepcopy(fresh.data))
    revision.import_image(target)
    baseline = panel_plot_payload(fresh)
    revision.data.update(layout_parent=old.panel_uuid,
                         layout_revision=int(old.data.get('layout_revision', 0))+1,
                         layout_replace_in_shelf=False,
                         composer_name=old.data.get('composer_name') or old.panel_id,
                         chart_kind=plot['chart_kind'],
                         placement_plot_appearance=local_plot_appearance(plot, baseline))
    attach_plot_payload(revision, plot)
    return revision


class _PanelBadge(QGraphicsRectItem):
    def __init__(self, item, text, color, offset, callback):
        super().__init__(item)
        self.callback = callback
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton if callback else Qt.MouseButton.NoButton)
        self.setPen(QPen(Qt.PenStyle.NoPen))
        self.setBrush(QBrush(QColor(color)))
        self.setPos(3, 3 + offset)
        self.setZValue(12)
        caption = QGraphicsSimpleTextItem(text, self)
        font = QFont()
        font.setPixelSize(11)
        caption.setFont(font)
        caption.setBrush(QBrush(QColor('#18130f')))
        caption.setPos(4, 1)
        caption.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setRect(0, 0, caption.boundingRect().width() + 8, caption.boundingRect().height() + 2)
        if callback:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if self.callback:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        callback = self.callback
        if callback and self.contains(event.pos()):
            event.accept()
            callback()


class ComposerRevisionController(QObject):
    crop_mode_changed = pyqtSignal()

    def __init__(self, workspace):
        super().__init__(workspace)
        self.workspace = workspace
        self.canvas = workspace.canvas
        self.edit = workspace.controller
        self.crop_uid = ''
        self.crop_pending = None
        self.crop_drag = None
        self._crop_source_cache = None
        self.drag = None
        self.targets = []
        self.crop_preview = None
        self.canvas.view.revision_overlay = self
        self.canvas.view.viewport().installEventFilter(self)
        self.canvas.view.installEventFilter(self)
        self.canvas.pages_changed.connect(self.clear_crop)
        self.canvas.scene_rendered.connect(self.sync_outlines)
        self.canvas.document_changed.connect(self.sync_outlines)
        self.canvas.scene_rendered.connect(self._show_revision_badges)

    @staticmethod
    def add_panel_badge(item, text, color, *, offset=0, callback=None):
        return _PanelBadge(item, text, color, offset, callback)

    def source_is_stale(self, panel):
        uid = panel.data.get('source_panel_uuid')
        if not uid or self.canvas.project is None:
            return False
        source = self.canvas.project.get_panel(str(uid))
        path = self.canvas._external_source_path(panel)
        return source is not None and self.canvas._external_panel_is_stale(panel, source, path)

    def _show_revision_badges(self):
        if self.canvas.project is None:
            return
        pending = {a.properties.get('panel_ref_uid') for a in self.canvas.current_figure().annotations
                   if a.visible and a.properties.get('needs_review')}
        for item in self.canvas.scene.items():
            if item.data(0) != 'panel_ref':
                continue
            ref = item.ref
            stale = self.source_is_stale(item.panel)
            if stale:
                self.add_panel_badge(item, label('↻ 源图已更新', '↻ Source changed'), '#e8a084',
                                     callback=lambda uid=ref.ref_uid: self.workspace.refresh_asset_requested.emit(uid))
            if ref.ref_uid in pending:
                self.add_panel_badge(item, label('箭头待复核', 'Review arrows'), '#f5b942', offset=19 if stale else 0,
                                     callback=lambda candidate=ref: self.review_arrows(candidate))

    def selected(self):
        return [item.ref for item in self.canvas.scene.selectedItems()
                if item.data(0) == 'panel_ref' and not item.ref.locked]

    def selected_one(self):
        refs = self.selected()
        return refs[0] if len(refs) == 1 else None

    def image(self, ref):
        return self.canvas.project.get_panel(ref.panel_uid)

    def say(self, zh, en):
        self.workspace.status_changed.emit(label(zh, en))

    def replace_panel(self, ref, asset, mode, *, refresh=False, new_asset=False):
        if ref.locked or (not refresh and ref.panel_uid == asset.panel_uuid):
            return False
        if mode not in {'cover', 'contain', 'reflow'}:
            return False

        def change():
            if new_asset:
                self.canvas.project.add_panel(asset)
            aspect = self.canvas.panel_aspect(asset)
            figure = self.canvas.current_figure()
            old_bounds = self._scene_box(ref)
            # Keep the original geometry for local avoidance.
            original = (ref.x_mm,ref.y_mm,ref.width_mm,ref.height_mm)
            
            ref.panel_uid = asset.panel_uuid
            ref.source_module = self.canvas._panel_source_module(asset)
            if not refresh:
                ref.chart_kind = ''
                ref.chart_text_overrides.clear()
                ref.inset_parent_uid = ''
                ref.crop_rect = None
                ref.fit_mode = 'cover' if mode == 'cover' else 'contain'
                if mode == 'reflow':
                    ref.height_mm = ref.width_mm / aspect
                    # Move only panels newly intersected below this placement.
                    affected_below(ref,original,figure.panel_refs,row_gap=float(figure.canvas.get('row_gap_mm',7.5)))
                    
                ref.original_aspect_ratio = ref.width_mm / ref.height_mm
            review = {ref.ref_uid}
            calibration = self.canvas.calibrated_image(asset)
            ref.auto_scale_bar = calibration is not None
            for child in figure.panel_refs:
                if child.inset_parent_uid != ref.ref_uid:
                    continue
                if calibration is None:
                    child.inset_parent_uid = ''
                    continue
                child.panel_uid = asset.panel_uuid
                child.source_module = ref.source_module
                child.crop_rect = within_frame(child.crop_rect or FULL_FRAME, self.canvas.visible_crop(ref, aspect))
                review.add(child.ref_uid)
            for annotation in figure.annotations:
                props = annotation.properties
                if props.get('shape_type') != 'arrow':
                    continue
                endpoint = QPointF((annotation.x_mm + float(props.get('x2', props.get('width_mm', 0)))) * MM_TO_PX,
                                   (annotation.y_mm + float(props.get('y2', props.get('height_mm', 0)))) * MM_TO_PX)
                if not props.get('panel_ref_uid') and old_bounds.contains(endpoint):
                    props['panel_ref_uid'] = ref.ref_uid
                if props.get('panel_ref_uid') in review:
                    props['needs_review'] = True
            self._changed()

        self.edit.perform(label('原位刷新素材', 'Refresh panel in place') if refresh else
                          label('原位换图', 'Replace panel in place'), change,
                          revision_uid=asset.panel_uuid if new_asset and asset.data.get('layout_parent') else None)
        self.say('已更新子图。请复核标黄的箭头。', 'Panel updated. Review any highlighted arrows.')
        return True

    def review_arrows(self, ref):
        def change():
            for annotation in self.canvas.current_figure().annotations:
                if annotation.properties.get('panel_ref_uid') == ref.ref_uid:
                    annotation.properties.pop('needs_review', None)
            self._changed()
        self.edit.perform(label('确认箭头已复核', 'Confirm arrow review'), change)

    def reset_crop(self, ref):
        def change():
            ref.fit_mode, ref.crop_rect = 'contain', None
            ref.inset_parent_uid = ''
            self._changed()
        self.edit.perform(label('重置裁切', 'Reset crop'), change)

    def match_fov(self, target_um):
        if not isfinite(target_um) or target_um <= 0:
            return []
        ready, skipped = [], []
        for ref in self.selected():
            calibration = self.canvas.calibrated_image(self.image(ref))
            # Composite crops are edited in their respective cells.
            if calibration is None or ref.inset_parent_uid:
                skipped.append(ref.figure_label)
                continue
            width, height, scale_x, scale_y = calibration
            x, y, w, h = self.canvas.visible_crop(ref, width / height)
            rect = self.canvas._panel_content_rect(QRectF(0, 0, ref.width_mm * MM_TO_PX, ref.height_mm * MM_TO_PX))
            crop = centered_physical_crop(target_um, rect.width() / rect.height(), width, height,
                                          scale_x, (x + w / 2, y + h / 2), scale_y)
            if crop is None:
                skipped.append(ref.figure_label)
            else:
                ready.append((ref, crop))

        if ready:
            def change():
                for ref, crop in ready:
                    ref.fit_mode, ref.crop_rect = 'contain', crop
                    self._keep_insets_inside(ref)
                self._changed()
            self.edit.perform(label('统一物理视野', 'Match physical field of view'), change)

        zh = f'{len(ready)} 张子图已裁为 {target_um:g} µm 宽。'
        en = f'{len(ready)} panels cropped to {target_um:g} µm wide.'
        if skipped:
            names = ', '.join(skipped)
            zh += f' 无法裁齐的子图：{names}。'
            en += f' Could not match: {names}.'
        self.say(zh, en)
        return skipped

    def add_inset(self, parent):
        cal = self.canvas.calibrated_image(self.image(parent))
        if parent.locked or parent.inset_parent_uid or cal is None:
            return None
        x, y, w, h = self.canvas.visible_crop(parent, cal[0] / cal[1])
        figure = self.canvas.current_figure()
        width = min(parent.width_mm * .82, float(figure.canvas['width_mm']) - 8)
        height = width * parent.height_mm / parent.width_mm
        after = parent.x_mm + parent.width_mm + 4
        left = min(after, float(figure.canvas['width_mm']) - width - 4)
        child = replace(parent, ref_uid=str(uuid4()), x_mm=max(0, left), width_mm=width,
                        height_mm=height, layer_index=self.canvas._next_layer_index(), fit_mode='contain',
                        crop_rect=(x + w * .34, y + h * .28, w * .34, h * .34), inset_parent_uid=parent.ref_uid,
                        figure_label=parent.figure_label + '′', label_auto=False, label_locked=False,
                        chart_text_overrides={})

        def change():
            figure.panel_refs.append(child)
            self._changed()
            self.edit._select([child.ref_uid])
        self.edit.perform(label('联动局部放大', 'Create linked inset'), change)
        self.say('拖动父图上的黄色框可调整放大区域。', 'Drag the yellow ROI on the parent panel to adjust the inset.')
        return child

    def toggle_crop(self, ref):
        if self.crop_uid == ref.ref_uid:
            return self.apply_crop()
        if ref.locked or not self.canvas.can_crop_image(self.image(ref)):
            return False
        self.clear_crop()
        panel=self.image(ref)
        rect=self._scene_box(ref)
        try:
            preview=self.canvas.crop_source_preview(panel,ref,rect)
            if preview is None or preview.isNull():
                raise ValueError('No crop preview')
            aspect=self.canvas.crop_source_aspect(panel,preview)
        except (OSError,ValueError,RuntimeError,IndexError):
            self.say('原图无法预览，未开始裁切。','The source cannot be previewed; no crop was started.')
            return False
        # Keep one source snapshot while dragging or zooming, avoiding a fresh
        # decode on every pointer event for large TIFF/PDF/slide exports.
        self._crop_source_cache=(preview,aspect)
        self.crop_uid = ref.ref_uid
        self.crop_pending = None
        self.canvas.view.setFocus()
        self.sync_outlines()
        self.crop_mode_changed.emit()
        self.say('在原图上拖出裁切框；Enter 应用，Esc 取消。', 'Drag a box on the original. Enter applies; Esc cancels.')
        return True

    def clear_crop(self):
        was_editing = bool(self.crop_uid)
        self.crop_uid = ''
        self.crop_pending = None
        self.crop_drag = None
        self._crop_source_cache = None
        self.sync_outlines()
        if was_editing:
            self.crop_mode_changed.emit()

    def apply_crop(self):
        ref = self.canvas.panel_reference(self.crop_uid) if self.crop_uid else None
        pending = self.crop_pending
        self.clear_crop()
        if ref is None or ref.locked or pending is None:
            return False
        def change():
            ref.fit_mode = 'contain'
            ref.crop_rect = None if pending == FULL_FRAME else pending
            self._keep_insets_inside(ref)
            self._changed()
        self.edit.perform(label('应用裁切','Apply crop'),change)
        return True

    def _changed(self):
        self.canvas.reference_changed()
        self.canvas.render()
        self.sync_outlines()

    def _keep_insets_inside(self, parent):
        panel = self.image(parent)
        aspect = self.canvas.panel_aspect(panel)
        visible = self.canvas.visible_crop(parent, aspect)
        for child in self.canvas.current_figure().panel_refs:
            if child.inset_parent_uid == parent.ref_uid and child.crop_rect is not None:
                cx, cy, cw, ch = child.crop_rect
                factor = min(1.0, visible[2] / cw, visible[3] / ch)
                child.crop_rect = within_frame((cx, cy, cw * factor, ch * factor), visible)

    def _scene_box(self, ref):
        return self.canvas._reference_rect(ref)

    def _crop_frame(self, ref, crop, container):
        x, y, w, h = crop
        rect = QRectF(container.x() + x * container.width(), container.y() + y * container.height(),
                      w * container.width(), h * container.height())
        extent = 5 / max(.01, self.canvas.view.transform().m11())
        corner = QRectF(rect.bottomRight() - QPointF(extent, extent), rect.bottomRight() + QPointF(extent, extent))
        return ref, rect, corner, container

    @staticmethod
    def _opposite_crop_handle(rect, corner):
        return corner.translated(rect.topLeft() - rect.bottomRight())

    def sync_outlines(self):
        self.targets = []
        self.crop_preview = None
        self.canvas.view.viewport().update()
        if self.canvas.project is None or self.canvas.updating_scene:
            return
        figure = self.canvas.current_figure()
        edit_ref = self.canvas.panel_reference(self.crop_uid) if self.crop_uid else None
        if edit_ref and edit_ref.visible and self._crop_source_cache:
            rect = self._scene_box(edit_ref)
            preview,aspect=self._crop_source_cache
            container = self.canvas.image_target(rect,FULL_FRAME,aspect)
            if preview is not None and not preview.isNull():
                self.crop_preview = (rect,container,preview)
            crop = self.crop_pending or self.canvas.visible_crop(edit_ref,aspect)
            self.targets.append((*self._crop_frame(edit_ref,crop,container),FULL_FRAME))
        for child in figure.panel_refs:
            if child.locked or not child.visible or not child.inset_parent_uid or not child.crop_rect:
                continue
            parent = self.canvas.panel_reference(child.inset_parent_uid)
            if parent is None or parent.locked or not parent.visible or parent is edit_ref:
                continue
            aspect = self.canvas.panel_aspect(self.image(parent))
            x, y, w, h = parent_crop = self.canvas.visible_crop(parent, aspect)
            box = self.canvas.image_target(self._scene_box(parent), parent_crop, aspect)
            source = QRectF(box.x() - x * box.width() / w, box.y() - y * box.height() / h,
                            box.width() / w, box.height() / h)
            self.targets.append((*self._crop_frame(child, child.crop_rect, source), parent_crop))

    def paint_outlines(self, painter):
        painter.save()
        if self.crop_preview is not None:
            from PyQt6.QtGui import QPainterPath
            rect, box, preview = self.crop_preview
            painter.fillRect(rect,QColor('white'))
            painter.drawPixmap(box,preview,QRectF(preview.rect()))
            selected = next((shape for ref,shape,_,_,_ in self.targets if ref.ref_uid==self.crop_uid),box)
            outside=QPainterPath(); outside.addRect(box); outside.addRect(selected)
            outside.setFillRule(Qt.FillRule.OddEvenFill)
            painter.fillPath(outside,QColor(0,0,0,110))
        for ref, rect, corner, _, _ in self.targets:
            color = QColor('#45d8e8' if ref.ref_uid == self.crop_uid else '#f5b942')
            pen = QPen(color, 1.4)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
            painter.fillRect(corner, color)
            if ref.ref_uid == self.crop_uid:
                painter.fillRect(self._opposite_crop_handle(rect, corner), color)
        painter.restore()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress and self.crop_uid and event.key() in (Qt.Key.Key_Escape,Qt.Key.Key_Return,Qt.Key.Key_Enter):
            if event.key()==Qt.Key.Key_Escape:
                self.clear_crop()
            else:
                self.apply_crop()
            return True
        if watched is not self.canvas.view.viewport() or self.canvas.project is None:
            return False
        if self.crop_uid:
            from core.composer_revision import crop_between_points
            kind=event.type()
            if kind==QEvent.Type.MouseButtonPress and event.button()==Qt.MouseButton.LeftButton:
                self.sync_outlines()
                source=next((box for ref,_,_,box,_ in self.targets if ref.ref_uid==self.crop_uid),None)
                point=self.canvas.view.viewportTransform().inverted()[0].map(event.position())
                if source is not None and source.contains(point):
                    self.crop_drag=(source,point,QPointF(event.position()))
                return True
            if self.crop_drag and kind in (QEvent.Type.MouseMove,QEvent.Type.MouseButtonRelease):
                source, start, start_view=self.crop_drag
                point=self.canvas.view.viewportTransform().inverted()[0].map(event.position())
                if (event.position()-start_view).manhattanLength()>=3:
                    xx=lambda p:(p.x()-source.x())/source.width()
                    yy=lambda p:(p.y()-source.y())/source.height()
                    self.crop_pending=crop_between_points(xx(start),yy(start),xx(point),yy(point))
                    self.sync_outlines()
                if kind==QEvent.Type.MouseButtonRelease:
                    self.crop_drag=None
                return True
            if kind==QEvent.Type.MouseButtonRelease and event.button()==Qt.MouseButton.LeftButton:
                return True
            return False
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.sync_outlines()
            point = self.canvas.view.mapToScene(event.position().toPoint())
            for ref, rect, corner, source, bounds in reversed(self.targets):
                northwest = ref.ref_uid == self.crop_uid and self._opposite_crop_handle(rect, corner).contains(point)
                southeast = corner.contains(point)
                if northwest or southeast or rect.contains(point):
                    self.edit.begin(label('调整裁切范围', 'Adjust crop range'))
                    start = self.canvas.visible_crop(ref, self.canvas.panel_aspect(self.image(ref)))
                    self.drag = (ref, start, point, source, bounds, -1 if northwest else 1 if southeast else 0)
                    return True
        if event.type() == QEvent.Type.MouseMove and self.drag:
            ref, (x, y, w, h), initial, source, bounds, sizing = self.drag
            point = self.canvas.view.mapToScene(event.position().toPoint()) - initial
            dx, dy = point.x() / source.width(), point.y() / source.height()
            if sizing:
                change = dx / w if abs(dx / w) >= abs(dy / h) else dy / h
                if sizing < 0:
                    limit = min((x + w - bounds[0]) / w, (y + h - bounds[1]) / h)
                else:
                    limit = min((bounds[0] + bounds[2] - x) / w, (bounds[1] + bounds[3] - y) / h)
                step = min(limit, max(.02, 1 + change * sizing))
                ref.crop_rect = (x + w * (1 - step) if sizing < 0 else x,
                                 y + h * (1 - step) if sizing < 0 else y, w * step, h * step)
            else:
                ref.crop_rect = within_frame((x + dx, y + dy, w, h), bounds)
            ref.fit_mode = 'contain'
            self._keep_insets_inside(ref)
            self.canvas.render()
            self.sync_outlines()
            return True
        if event.type() == QEvent.Type.MouseButtonRelease and self.drag:
            self.drag = None
            self.canvas.reference_changed()
            self.edit.end()
            return True
        return False
