from __future__ import annotations

import json
from shutil import copy2
from pathlib import Path
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, UTC
from tempfile import TemporaryDirectory

import numpy as np
from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QLineF, QMarginsF, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtCore import QSizeF
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QImageReader, QImageWriter, QPageLayout, QPageSize, QPainter, QPainterPath, QPdfWriter, QPen, QPixmap
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtSvg import QSvgGenerator, QSvgRenderer
from PyQt6.QtWidgets import (
    QGraphicsItem,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import ExternalImagePanel, Project, QPCRPanel
from core.models.composer import AnnotationObject, ComposerFigure, ComposerLayout, ComposerCell, PanelReference, default_panel_label
from core.composer_labels import sync_panel_labels, label_for_reference, label_is_visible
from core.composer_arrangement import DEFAULT_LABEL_PRESET, DEFAULT_TEMPLATE, layout_area, panel_rows
from core.composer_revision import FULL_FRAME, crop_to_aspect, pixel_bounds, scale_length_um
from core.composer_panel_layout import PanelLayout, affected_below
from ui.widgets.composer_panel_painter import cell_crop, paint_panel, panel_geometry
from ui.layout_adapters.composer_layout_adapter import annotation_layout_object, update_annotation_from_layout
from ui.widgets.shared_layout_text import SharedTextItem, SharedTextLayout
from ui.widgets.shared_layout_shapes import SharedShapeItem, _paint_arrow_head, shape_geometry_from_object
from core.chart_payload import (
    effective_composer_chart_kind,
    hydrate_legacy_plot_payload,
    is_statistical_composer_candidate,
    is_image_like_composer_panel,
    panel_plot_payload,
    plot_payload_cache_key,
    qpcr_live_plot_payload,
    render_plot_payload_bytes,
)
from core.plotting.chart_kinds import normalize_chart_kind
from core.utils.svg_text import apply_svg_text_overrides, build_svg_text_override, normalize_svg_text_overrides, svg_text_entries, strip_svg_text_layers
from core.utils.i18n import get_language, tr
from core.utils.image_formats import (
    COMMON_RASTER_SUFFIXES, COMPOSER_IMAGE_SUFFIXES, FLUORESCENCE_MICROSCOPY_SUFFIXES,
    compound_suffix, dropped_image_paths,
)
from core.utils.time import utc_now_iso
from ui.widgets.canvas_presentation import configure_canvas_layout
from ui.widgets.canvas_graphics_adapter import (
    CanvasGraphicsView,
    canvas_owner_of,
    handle_canvas_pan_move,
    handle_canvas_pan_press,
    handle_canvas_pan_release,
    handle_canvas_space_press,
    handle_canvas_space_release,
    handle_canvas_wheel,
    handle_canvas_zoom_shortcut,
    is_canvas_text_editing,
)
from ui.widgets.canvas_view_controller import SceneCanvasOwnerMixin, attach_scene_canvas_controller
from ui.widgets.canvas_zoom import CanvasZoomControls
from ui.widgets.layout_editing import (
    EditableLayoutRecord,
    RESIZE_HANDLE_ROLES,
    RESIZE_HANDLE_SIZE_PX,
    align_records,
    distribute_records,
    make_records_same_size,
)
from ui.widgets.text_digit_transform import add_digit_transform_actions, apply_digit_transform_action
from ui.widgets.svg_text_editor import prompt_svg_text_edit, prompt_svg_text_position_edit


MM_TO_PX = 4.0
MM_PER_INCH = 25.4
SVG_DPI = 72.0
COMPOSER_PREVIEW_DPI = 600
COMPOSER_MAX_PREVIEW_DPI = 1200
OME_RASTER_SUFFIXES = {".ome.tif", ".ome.tiff"}
COMPOSER_NATIVE_RASTER_SUFFIXES = COMMON_RASTER_SUFFIXES | OME_RASTER_SUFFIXES
PANEL_UUID_MIME = "application/x-sciefig-panel-uuid"
HANDLE_SIZE_PX = RESIZE_HANDLE_SIZE_PX
RESIZE_HANDLES = RESIZE_HANDLE_ROLES


class ComposerResizeHandle(QGraphicsRectItem):
    def __init__(self, parent_item, role: str) -> None:
        half = HANDLE_SIZE_PX / 2
        super().__init__(-half, -half, HANDLE_SIZE_PX, HANDLE_SIZE_PX, parent_item)
        self.parent_item = parent_item
        self.role = role
        self.start_scene_pos = QPointF()
        self.start_geometry = (0.0, 0.0, 0.0, 0.0)
        self.setData(0, "resize_handle")
        self.setBrush(QBrush(QColor("#ffffff")))
        self.setPen(QPen(QColor("#2f7dff"), 1.5))
        self.setZValue(50)
        self.setVisible(False)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)

    def mousePressEvent(self, event) -> None:
        self.start_scene_pos = event.scenePos()
        self.start_geometry = self.parent_item.current_geometry()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        dx_mm = (event.scenePos().x() - self.start_scene_pos.x()) / MM_TO_PX
        dy_mm = (event.scenePos().y() - self.start_scene_pos.y()) / MM_TO_PX
        x, y, width, height = self.start_geometry
        new_x, new_y, new_width, new_height = x, y, width, height
        min_size = 5.0

        if "e" in self.role:
            new_width = max(min_size, width + dx_mm)
        if "s" in self.role:
            new_height = max(min_size, height + dy_mm)
        if "w" in self.role:
            new_width = max(min_size, width - dx_mm)
            new_x = x + (width - new_width)
        if "n" in self.role:
            new_height = max(min_size, height - dy_mm)
            new_y = y + (height - new_height)

        centered=bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        keep_aspect=bool(self.parent_item.ref.internal_layout) or (self.parent_item.aspect_locked() != bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        if centered:
            new_width=max(min_size,2*new_width-width)
            new_height=max(min_size,2*new_height-height)
        if keep_aspect:
            from ui.widgets.layout_editing import aspect_resize_size
            new_width,new_height=aspect_resize_size(width,height,new_width,new_height,self.role)
            if "w" in self.role:
                new_x = x + (width - new_width)
            if "n" in self.role:
                new_y = y + (height - new_height)
            if self.role in {'e','w'}:new_y=y+(height-new_height)/2
            if self.role in {'n','s'}:new_x=x+(width-new_width)/2

        interaction = self.parent_item.canvas.view.object_interaction
        if interaction.geometry_adapter is not None:
            rect = QRectF(new_x * MM_TO_PX, new_y * MM_TO_PX, new_width * MM_TO_PX, new_height * MM_TO_PX)
            snapped = interaction.geometry_adapter.snap_resize(
                self.parent_item.ref, rect, self.role, event.modifiers(), keep_aspect)
            new_x, new_y, new_width, new_height = (number / MM_TO_PX for number in snapped.getRect())
            interaction.overlay.update()
        if centered:
            new_x=x+(width-new_width)/2
            new_y=y+(height-new_height)/2
        self.parent_item.apply_geometry(new_x,new_y,new_width,new_height,repaint=False,avoid=False)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self.start_geometry != self.parent_item.current_geometry():
            self.parent_item.canvas.current_figure().canvas['layout_template'] = ''
            figure=self.parent_item.canvas.current_figure()
            affected_below(self.parent_item.ref,self.start_geometry,figure.panel_refs,
                           row_gap=float(figure.canvas.get('row_gap_mm',7.5)))
        self.parent_item.canvas.reference_changed()
        self.parent_item.canvas.render()
        event.accept()


class ComposerImageMarks(QGraphicsRectItem):
    def __init__(self, panel_item):
        super().__init__(panel_item.rect(), panel_item)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setZValue(.5)

    def paint(self, painter, option, widget=None):
        item = self.parentItem()
        item.canvas.paint_image_marks(painter, item.ref, item.panel, self.rect())


class ComposerPanelItem(QGraphicsRectItem):
    def __init__(self, canvas: "ComposerCanvas", ref: PanelReference, panel, pixmap: QPixmap | None) -> None:
        super().__init__(0, 0, ref.width_mm * MM_TO_PX, ref.height_mm * MM_TO_PX)
        self.canvas = canvas
        self.ref = ref
        self.panel = panel
        self._svg_binding = None
        self._svg_text_items = []
        self._visual_item = None
        self._source_pixmap = pixmap
        self.native_raster_identity = None
        self._marks = None
        self._internal_preview_sources = {}
        self.setData(0, "panel_ref")
        self.setData(1, ref.ref_uid)
        self.setPos(ref.x_mm * MM_TO_PX, ref.y_mm * MM_TO_PX)
        flags = QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        if not ref.locked:
            flags |= QGraphicsItem.GraphicsItemFlag.ItemIsMovable
        self.setFlags(flags)
        border_pen = QPen(QColor(ref.border_color), ref.border_width_pt) if ref.border else QPen(Qt.PenStyle.NoPen)
        self.setPen(border_pen)
        self.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self.setZValue(ref.layer_index)
        self.handles = {role: ComposerResizeHandle(self, role) for role in RESIZE_HANDLES}

        if pixmap is not None and not pixmap.isNull():
            image_item = QGraphicsPixmapItem(pixmap, self)
            self._visual_item = image_item
            image_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            self._resize_visual()
        elif not self.ref.internal_layout:
            placeholder = QGraphicsTextItem(f"{panel.panel_id}\n{panel.panel_type}", self)
            placeholder.setDefaultTextColor(QColor("#333333"))
            placeholder.setTextWidth(max(1, ref.width_mm * MM_TO_PX - 8))
            placeholder.setPos(4, max(14, ref.height_mm * MM_TO_PX / 2 - 20))

        if not self.ref.internal_layout and canvas.calibrated_image(panel) is not None:
            self._marks = ComposerImageMarks(self)
        self.update_handles()

    def paint(self, painter, option, widget=None):
        if self.ref.internal_layout:
            self.canvas.paint_internal_panel(painter,self.ref,self.rect(),COMPOSER_PREVIEW_DPI,
                                             preview_sources=self._internal_preview_sources)
        super().paint(painter, option, widget)

    def _resize_visual(self) -> None:
        if self._marks is not None:
            self._marks.setRect(self.rect())
        if self._visual_item is None:
            return
        pixmap = self._source_pixmap
        crop = self.canvas.visible_crop(self.ref, pixmap.width() / max(1, pixmap.height()))
        if crop != FULL_FRAME:
            pixmap = pixmap.copy(*pixel_bounds(crop, pixmap.width(), pixmap.height()))
            self._visual_item.setPixmap(pixmap)
        target = self.canvas._fit_rect(self.canvas._panel_content_rect(self.rect()),
                                       pixmap.width() / max(1, pixmap.height()))
        self._visual_item.setScale(target.width() / max(1, pixmap.width()))
        self._visual_item.setPos(target.topLeft())

    def _rendered_svg_bytes(self):
        size = self.canvas._panel_content_rect(self.rect())
        return self.canvas._plot_payload_bytes_for_ref(
            self.panel, self.ref, "svg", max(1, size.width()),
            max(1, size.height()), COMPOSER_PREVIEW_DPI) or b""

    def _svg_override_key(self):
        payload = self.canvas._plot_payload_for_ref(self.panel, self.ref)
        return effective_composer_chart_kind(self.panel, self.ref, payload) if payload else "svg"

    def _svg_overrides(self):
        return self.ref.chart_text_overrides.get(self._svg_override_key(), {})

    def _store_shared_svg_text(self, index, value):
        self.ref.chart_text_overrides.setdefault(self._svg_override_key(), {})[str(index)] = value
        self.canvas.reference_changed()

    def _refresh_svg_payload(self):
        self._export_svg_bytes = self._rendered_svg_bytes()

    def _rebuild_svg_text_items(self):
        if self._visual_item is None or not self.scene():
            return
        if self.ref.fit_mode == 'cover' and self._source_pixmap is not None:
            aspect = self._source_pixmap.width() / max(1, self._source_pixmap.height())
            if self.canvas.visible_crop(self.ref, aspect) != FULL_FRAME:
                self._resize_visual()
                return
        svg = self._rendered_svg_bytes()
        if not svg:
            return
        from ui.widgets.shared_svg_text import SvgTextBinding
        if self._svg_binding is None:
            # Keep the existing full-resolution preview size; only remove its
            # text layer, which is now drawn by editable vector text objects.
            clean = QPixmap(self._visual_item.pixmap().size())
            clean.fill(Qt.GlobalColor.transparent)
            painter = QPainter(clean)
            QSvgRenderer(strip_svg_text_layers(svg)).render(painter)
            painter.end()
            self._visual_item.setPixmap(clean)
            self._svg_binding = SvgTextBinding(self, self._visual_item,
                self._rendered_svg_bytes, self._svg_overrides, self._store_shared_svg_text)
        self._svg_binding.rebuild()
        self._svg_text_items = self._svg_binding.items

    def current_geometry(self) -> tuple[float, float, float, float]:
        return (self.ref.x_mm, self.ref.y_mm, self.ref.width_mm, self.ref.height_mm)

    def aspect_locked(self) -> bool:
        return bool(self.ref.aspect_locked)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSceneHasChanged:
            self._rebuild_svg_text_items()
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and not self.canvas.updating_scene:
            self.ref.x_mm = float(value.x() / MM_TO_PX)
            self.ref.y_mm = float(value.y() / MM_TO_PX)
            self.canvas.reference_changed()
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            scene = self.scene()
            single = scene is None or len(scene.selectedItems()) <= 1
            self.set_handles_visible(bool(value) and single and not self.ref.locked)
        return super().itemChange(change, value)

    def apply_svg_text_override(self, index, text=None, *, dx=None, dy=None) -> bool:
        if not self._rendered_svg_bytes():
            return False
        previous = self._svg_overrides().get(str(index), {})
        previous = previous if isinstance(previous, dict) else {"text": previous}
        value = build_svg_text_override(previous, text=text,
            dx=float(previous.get("dx", 0)) + dx if dx is not None else None,
            dy=float(previous.get("dy", 0)) + dy if dy is not None else None)
        self._store_shared_svg_text(index, value)
        self._refresh_svg_payload()
        self._rebuild_svg_text_items()
        return True

    def contextMenuEvent(self,event):
        self.show_panel_menu(event.screenPos())
        event.accept()

    def show_panel_menu(self,position):
        from ui.labels import label
        menu=QMenu()
        if hasattr(self.canvas,'panel_menu'):self.canvas.panel_menu(menu,self)
        source=self.canvas._external_source_path(self.panel) if isinstance(self.panel,ExternalImagePanel) else None
        svg=source and source.suffix.lower()=='.svg'
        edit_action=menu.addAction(label('编辑 SVG 文字…','Edit SVG Text...')) if svg else None
        move_action=menu.addAction(label('移动 SVG 文字…','Move SVG Text...')) if svg else None
        action=menu.exec(position)
        if not action or action not in (edit_action,move_action):return
        source = self.canvas._external_source_path(self.panel)
        if source is None or not source.exists():
            return
        current_svg = self.canvas._plot_payload_bytes_for_ref(
            self.panel, self.ref, "svg", max(1, int(self.ref.width_mm * MM_TO_PX)),
            max(1, int(self.ref.height_mm * MM_TO_PX)), COMPOSER_PREVIEW_DPI,
        ) or source.read_bytes()
        if action == edit_action:
            edit = prompt_svg_text_edit(None, current_svg, "Edit SVG Text")
            if edit is not None:
                entry, replacement = edit
                self.apply_svg_text_override(entry.index, text=replacement)
        elif action == move_action:
            move = prompt_svg_text_position_edit(None, current_svg, "Move SVG Text")
            if move is not None:
                entry, dx, dy = move
                self.apply_svg_text_override(entry.index, dx=dx, dy=dy)
        event.accept()

    def set_handles_visible(self, visible: bool) -> None:
        for handle in self.handles.values():
            handle.setVisible(visible)

    def update_handles(self) -> None:
        rect = self.rect()
        points = {
            "nw": rect.topLeft(),
            "n": QPointF(rect.center().x(), rect.top()),
            "ne": rect.topRight(),
            "e": QPointF(rect.right(), rect.center().y()),
            "se": rect.bottomRight(),
            "s": QPointF(rect.center().x(), rect.bottom()),
            "sw": rect.bottomLeft(),
            "w": QPointF(rect.left(), rect.center().y()),
        }
        for role, point in points.items():
            self.handles[role].setPos(point)

    def apply_geometry(self, x_mm: float, y_mm: float, width_mm: float, height_mm: float,
                       repaint: bool = True, *, notify: bool = True, avoid: bool = True) -> None:
        if self.ref.locked:
            return
        self.canvas.updating_scene = True
        try:
            before = (self.ref.x_mm, self.ref.y_mm, self.ref.width_mm, self.ref.height_mm)
            if self.ref.internal_layout:
                height_mm=width_mm*self.ref.base_h_mm/max(.001,self.ref.base_w_mm)
            self.ref.x_mm = float(x_mm)
            self.ref.y_mm = float(y_mm)
            self.ref.width_mm = float(width_mm)
            self.ref.height_mm = float(height_mm)
            if notify and avoid and before[:2] == (self.ref.x_mm, self.ref.y_mm):
                figure = self.canvas.current_figure()
                old_y = {ref.ref_uid:ref.y_mm for ref in figure.panel_refs}
                affected_below(self.ref,before,figure.panel_refs,row_gap=float(figure.canvas.get('row_gap_mm',7.5)))
                for item in self.canvas.scene.items():
                    if item.data(0) == 'panel_ref' and item.ref.y_mm != old_y[item.ref.ref_uid]:
                        item.setY(item.ref.y_mm * MM_TO_PX)
            self.setPos(self.ref.x_mm * MM_TO_PX, self.ref.y_mm * MM_TO_PX)
            self.setRect(0, 0, self.ref.width_mm * MM_TO_PX, self.ref.height_mm * MM_TO_PX)
            self.update_handles()
            self._resize_visual()
        finally:
            self.canvas.updating_scene = False
        if notify:
            self.canvas.reference_changed()
        if repaint:
            self.canvas.render()


def paint_bracket(painter,obj):
    painter.save()
    painter.setPen(QPen(QColor(obj.style.text_color),max(.5,obj.style.stroke_width)))
    y=max(2.,obj.height-5.)
    painter.drawLine(QLineF(0,y,obj.width,y))
    for x in (0.,obj.width):
        painter.drawLine(QLineF(x,y,x,y+4.))
    painter.restore()


class ComposerTextItem(SharedTextItem):
    def __init__(self, canvas: "ComposerCanvas", annotation: AnnotationObject) -> None:
        self.canvas = canvas
        self.annotation = annotation
        super().__init__(canvas.annotation_object(annotation))
        self.setData(0, "annotation")
        self.setData(1, annotation.annotation_uid)
        self.setData(2, "text")
        self._text_changed_callback = self._sync_text
        self._style_changed_callback = self._sync_text
        self._geometry_changed_callback = self._sync_text
        if annotation.properties.get("role") == "panel_label":
            self.resize_handles_enabled = False
            self.update_handles()

    def _apply_style(self) -> None:
        obj = self.canvas.annotation_object(self.annotation)
        self.layout_object = obj
        self.apply_style(obj.style)
        self.setRotation(obj.rotation_deg)

    def _sync_text(self, *_args) -> None:
        if self.canvas.updating_scene:
            return
        previous=(self.annotation.x_mm,self.annotation.y_mm,self.annotation.properties.get('content',''))
        previous_color = self.annotation.properties.get('color')
        resolved_color = self.canvas.label_appearance(self.annotation)[0]
        update_annotation_from_layout(self.annotation, self.to_layout_object(), MM_TO_PX)
        props=self.annotation.properties
        if props.get('role')=='panel_label':
            if previous_color == 'auto' and props['color'] == resolved_color:
                props['color'] = 'auto'
            if previous[2]!=props.get('content',''):
                props['label_auto']=False
            ref=next((r for r in self.canvas.current_figure().panel_refs if r.ref_uid==props.get('panel_ref_uid')),None)
            if ref is not None:
                props['offset_x_mm'] = self.annotation.x_mm - ref.x_mm
                props['offset_y_mm'] = self.annotation.y_mm - ref.y_mm
                ref.figure_label=props.get('content','')
                ref.label_auto=bool(props.get('label_auto',False))
        self.canvas.annotation_changed()

    def paint(self, painter, option, widget=None):
        if self.annotation.properties.get('role')=='bracket':paint_bracket(painter,self.layout_object)
        _, background = self.canvas.label_appearance(self.annotation)
        if background:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(background))
            painter.drawRoundedRect(self.canvas.label_background_rect(self.annotation, self.document()), 3.0, 3.0)
            painter.restore()
        if self.annotation.properties.get("role") == "panel_label" and not self.is_editing and option is not None:
            from PyQt6.QtWidgets import QStyle, QStyleOptionGraphicsItem
            clean = QStyleOptionGraphicsItem(option)
            clean.state &= ~QStyle.StateFlag.State_Selected
            clean.state &= ~QStyle.StateFlag.State_HasFocus
            super().paint(painter, clean, widget)
            return
        super().paint(painter, option, widget)


class ComposerShapeItem(SharedShapeItem):
    """Composer model/units adapter; editing and painting are shared."""
    def __init__(self, canvas, annotation):
        self.canvas, self.annotation = canvas, annotation
        super().__init__(annotation_layout_object(annotation, MM_TO_PX))
        self.setData(0, "annotation")
        self.setData(1, annotation.annotation_uid)
        self.setData(2, "shape")
        for handle in self.handles.values():
            handle.setData(0, "resize_handle")
        self._geometry_changed_callback = self._sync_annotation
        self._style_changed_callback = self._sync_annotation

    def paint(self, painter, option, widget=None):
        if self.annotation.properties.get('needs_review') and self.shape_kind == 'arrow':
            geometry = shape_geometry_from_object(self.layout_object)
            pen = self.pen()
            pen.setColor(QColor('#f5b942'))
            painter.setPen(pen)
            painter.drawLine(geometry.start, geometry.end)
            _paint_arrow_head(painter, geometry.start, geometry.end, pen)
            return
        super().paint(painter, option, widget)

    def _sync_annotation(self, *_args):
        if self.canvas.updating_scene:
            return
        update_annotation_from_layout(self.annotation, self.layout_object, MM_TO_PX)
        self.canvas.annotation_changed()

    def current_geometry(self):
        obj = self.annotation
        return obj.x_mm, obj.y_mm, obj.properties["width_mm"], obj.properties["height_mm"]

    def aspect_locked(self):
        return bool(self.annotation.properties.get("aspect_locked", False))

    def set_handles_visible(self, visible):
        for handle in self.handles.values():
            handle.setVisible(visible and not self.annotation.locked)

    def apply_geometry(self, x_mm, y_mm, width_mm, height_mm, repaint=True):
        if self.annotation.locked:
            return
        self.update_geometry(x_mm*MM_TO_PX, y_mm*MM_TO_PX, width_mm*MM_TO_PX, height_mm*MM_TO_PX)
        if repaint:
            self.canvas.render()


class ComposerGraphicsView(CanvasGraphicsView):
    panel_dropped = pyqtSignal(str, QPointF)
    files_dropped = pyqtSignal(list, QPointF)

    def __init__(self, scene: QGraphicsScene, parent=None) -> None:
        super().__init__(scene, parent)
        self.setAcceptDrops(True)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheNone)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.save()
        painter.resetTransform()
        vp = self.viewport().rect()
        painter.fillRect(vp, QColor("#161412"))

        # Subtle Demo-parity warm dot matrix in screen space (never scales coarsely!)
        dot_pen = QPen(QColor(255, 244, 230, 15), 1.4)
        painter.setPen(dot_pen)
        step = 20
        points: list[QPointF] = []
        for x in range(10, vp.width(), step):
            for y in range(10, vp.height(), step):
                points.append(QPointF(x, y))
        if points:
            painter.drawPoints(points)

        canvas = canvas_owner_of(self)
        if canvas is not None and not canvas.paper_rect.isEmpty():
            view_paper = self.mapFromScene(canvas.paper_rect).boundingRect()
            # Multi-pass soft elevation shadow strictly under the real millimeter page
            painter.setPen(Qt.PenStyle.NoPen)
            for spread, offset_y, alpha in ((16, 10, 26), (10, 6, 40), (5, 3, 56), (2, 1, 72)):
                painter.setBrush(QColor(0, 0, 0, alpha))
                painter.drawRoundedRect(
                    QRectF(view_paper.adjusted(-spread, -spread + offset_y, spread, spread + offset_y)),
                    4.0, 4.0,
                )
            painter.fillRect(view_paper, QColor("#ffffff"))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
            painter.drawRect(view_paper)
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        canvas = canvas_owner_of(self)
        if canvas is not None and canvas.project is not None:
            canvas._paint_inset_connections(painter)
        if overlay := getattr(self, 'revision_overlay', None):
            overlay.paint_outlines(painter)
        if canvas is None or canvas.project is None or 'label_preset' not in canvas.current_figure().canvas:
            return
        page = canvas.paper_rect
        view_paper = self.mapFromScene(page).boundingRect()
        painter.save()
        painter.resetTransform()

        top = QRect(view_paper.left(), view_paper.top() - 20, view_paper.width(), 19)
        left = QRect(view_paper.left() - 26, view_paper.top(), 25, view_paper.height())
        corner = QRect(left.left(), top.top(), left.width(), top.height())

        ruler_bg = QColor("#1c1916")
        ruler_border = QColor("#352d26")
        painter.fillRect(corner, ruler_bg)
        painter.fillRect(top, ruler_bg)
        painter.fillRect(left, ruler_bg)
        painter.setPen(QPen(ruler_border, 1.0))
        painter.drawRect(corner)
        painter.drawRect(top)
        painter.drawRect(left)

        ruler_font = QFont(painter.font())
        ruler_font.setPointSizeF(7.5)
        painter.setFont(ruler_font)
        fm = painter.fontMetrics()

        width_mm, height_mm = canvas._canvas_size_mm()
        orient = ("竖版" if height_mm > width_mm else "横版") if get_language() != "en" else ("Portrait" if height_mm > width_mm else "Landscape")
        caption = f"{width_mm:g} × {height_mm:g} mm · {orient}"
        badge_w = min(top.width() - 32, fm.horizontalAdvance(caption) + 16)
        badge = QRect(top.right() - badge_w + 1, top.top(), badge_w, top.height())

        step = 10 if self.transform().m11() >= 1.35 else 20
        tick_pen = QPen(QColor("#594c41"), 1.0)
        text_pen = QPen(QColor("#96887c"), 1.0)
        for millimeters in range(0, int(width_mm) + 1, step):
            x = self.mapFromScene(QPointF(millimeters * MM_TO_PX, 0)).x()
            if x < top.left() or x > top.right():
                continue
            if badge_w > 40 and x + 22 >= badge.left():
                continue
            painter.setPen(tick_pen)
            painter.drawLine(x, top.bottom() - 5, x, top.bottom())
            painter.setPen(text_pen)
            painter.drawText(x + 3, top.bottom() - 5, str(millimeters))

        for millimeters in range(0, int(height_mm) + 1, step):
            y = self.mapFromScene(QPointF(0, millimeters * MM_TO_PX)).y()
            if y < left.top() or y > left.bottom() - 10:
                continue
            painter.setPen(tick_pen)
            painter.drawLine(left.right() - 5, y, left.right(), y)
            painter.setPen(text_pen)
            painter.drawText(QRect(left.left(), y - 1, left.width() - 4, 13), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, str(millimeters))

        if badge_w > 40:
            painter.fillRect(badge, QColor("#25201b"))
            painter.setPen(QPen(QColor("#4a3e34"), 1.0))
            painter.drawRect(badge)
            painter.setPen(QColor("#f0cab3"))
            painter.drawText(badge.adjusted(0, 0, -6, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, caption)
        painter.restore()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(PANEL_UUID_MIME) or dropped_image_paths(event.mimeData(), COMPOSER_IMAGE_SUFFIXES):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(PANEL_UUID_MIME) or dropped_image_paths(event.mimeData(), COMPOSER_IMAGE_SUFFIXES):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat(PANEL_UUID_MIME):
            panel_uuid = bytes(event.mimeData().data(PANEL_UUID_MIME)).decode("utf-8")
            self.panel_dropped.emit(panel_uuid, self.mapToScene(event.position().toPoint()))
            event.acceptProposedAction()
            return
        paths = dropped_image_paths(event.mimeData(), COMPOSER_IMAGE_SUFFIXES)
        if paths:
            self.files_dropped.emit(paths, self.mapToScene(event.position().toPoint()))
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        canvas = canvas_owner_of(self)
        if isinstance(canvas, ComposerCanvas):
            canvas.handle_first_view_paint()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        canvas = canvas_owner_of(self)
        if isinstance(canvas, ComposerCanvas):
            canvas.schedule_recenter_after_layout()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        canvas = canvas_owner_of(self)
        if isinstance(canvas, ComposerCanvas):
            canvas.schedule_recenter_after_layout()

    def wheelEvent(self, event) -> None:
        if handle_canvas_wheel(self, event):
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        if is_canvas_text_editing(self):
            super().keyPressEvent(event)
            return
        if handle_canvas_space_press(self, event):
            return
        if handle_canvas_zoom_shortcut(self, event):
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if handle_canvas_space_release(self, event):
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:
        if handle_canvas_pan_press(self, event):
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        canvas = canvas_owner_of(self)
        if event.button() == Qt.MouseButton.LeftButton and isinstance(canvas, ComposerCanvas):
            position = event.position().toPoint()
            top = self.itemAt(position)
            if top is not None and top.data(0) != 'annotation' and not isinstance(top,QGraphicsTextItem):
                item = top
                while item is not None and item.data(0) != 'panel_ref':
                    item = item.parentItem()
                if item is not None:
                    canvas.internal_edit_requested.emit(item.ref.ref_uid)
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if handle_canvas_pan_move(self, event):
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if handle_canvas_pan_release(self, event):
            return
        super().mouseReleaseEvent(event)


class ComposerCanvas(SceneCanvasOwnerMixin, QWidget):
    pages_changed = pyqtSignal()
    document_changed = pyqtSignal()
    scene_rendered = pyqtSignal()
    preflight_requested = pyqtSignal()
    export_requested = pyqtSignal()
    internal_edit_requested = pyqtSignal(str)
    FULL_RASTER_CACHE_LIMIT = 4
    PREVIEW_CACHE_LIMIT = 16

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ComposerCanvas")
        self.scene = QGraphicsScene(self)
        self.view = ComposerGraphicsView(self.scene, self)
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.view.setObjectName("ComposerView")
        self.zoom_controls = CanvasZoomControls()
        zoom_layout = self.zoom_controls.layout()
        if zoom_layout is not None:
            zoom_layout.setContentsMargins(0, 0, 0, 0)
        self.zoom_controls.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self._guides_visible = True
        self._dark_assets: dict[str, bool] = {}
        layout = QVBoxLayout(self)
        configure_canvas_layout(layout)
        layout.addWidget(self.zoom_controls, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.view, 1)
        self.project: Project | None = None
        self._publication_figure: ComposerFigure | None = None
        self.layout_model = ComposerLayout.create("2x2")
        self.paper_rect = QRectF(0, 0, self.layout_model.width_mm * MM_TO_PX, self.layout_model.height_mm * MM_TO_PX)
        self.updating_scene = False
        self._full_raster_cache: OrderedDict[tuple[str, int, int], QPixmap] = OrderedDict()
        self._pixmap_cache: OrderedDict[tuple[object, ...], QPixmap] = OrderedDict()
        self._plot_payload_bytes_cache: OrderedDict[tuple[object, ...], bytes] = OrderedDict()
        self._first_view_paint_pending = True
        attach_scene_canvas_controller(
            self,
            self.view,
            content_rect_provider=self._fit_target_rect,
            zoom_controls=self.zoom_controls,
            fit_delays=(0, 80),
            editable=True,
        )
        self.view.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)



    @property
    def guides_visible(self) -> bool:
        return self._guides_visible

    def set_guides_visible(self, visible: bool) -> None:
        visible = bool(visible)
        if self._guides_visible == visible:
            return
        self._guides_visible = visible
        self.render()

    def set_project(self, project: Project) -> None:
        if project is not self.project:
            self._dark_assets.clear()
        self.project = project
        figure = project.ensure_active_composer_figure()
        if not figure.panel_refs and not figure.annotations and 'unit_contract' not in figure.canvas:
            figure.canvas.update(width_mm=183.0, height_mm=135.0, margin_mm=4.0,
                                 column_gap_mm=3.5, row_gap_mm=7.5, unit_contract='physical_mm',
                                 label_preset=DEFAULT_LABEL_PRESET, layout_template=DEFAULT_TEMPLATE,
                                 page_preset='nature_half')
        preset = figure.canvas.get('grid_preset', project.get_composer_layout().preset)
        self.layout_model = figure.to_layout(preset)
        project.composer_layout = self.layout_model.to_dict()
        self._refresh_pages_strip()
        self.render()
        self.schedule_recenter_after_layout()

    def set_layout_preset(self, preset: str) -> None:
        if self.project is None:
            return
        self.current_figure().canvas["grid_preset"] = preset
        self.layout_model = self.current_figure().to_layout(preset)
        self.project.composer_layout = self.layout_model.to_dict()
        self.project.touch()
        self.document_changed.emit()
        self._refresh_pages_strip()
        self.render()

    def add_page(self) -> None:
        if self.project is None:
            return
        active = self.current_figure()
        figure = ComposerFigure(
            figure_id=self._next_page_name(),
            canvas=dict(active.canvas),
            global_style=dict(active.global_style),
            journal_preset=str(active.journal_preset),
            export_settings=dict(active.export_settings),
        )
        self.project.composer_figures.append(figure)
        self.project.active_figure_uid = figure.figure_uid
        self.project.composer_layout = figure.to_layout(self.layout_model.preset).to_dict()
        self.project.append_audit("composer_add_page", figure.figure_id)
        self.layout_model = figure.to_layout(self.layout_model.preset)
        self._refresh_pages_strip()
        self.render()
        self.schedule_recenter_after_layout()

    def delete_current_page(self) -> None:
        if self.project is None:
            return
        self.project.ensure_active_composer_figure()
        figures = list(self.project.composer_figures)
        if len(figures) <= 1:
            return
        active_uid = str(self.project.active_figure_uid or figures[0].figure_uid)
        active_index = next((index for index, figure in enumerate(figures) if figure.figure_uid == active_uid), 0)
        removed = figures.pop(active_index)
        next_index = min(active_index, len(figures) - 1)
        self.project.composer_figures = figures
        self.project.active_figure_uid = figures[next_index].figure_uid
        self.project.composer_layout = figures[next_index].to_layout(self.layout_model.preset).to_dict()
        self.project.append_audit("composer_delete_page", removed.figure_id)
        self.layout_model = figures[next_index].to_layout(self.layout_model.preset)
        self._refresh_pages_strip()
        self.render()
        self.schedule_recenter_after_layout()

    def set_active_page(self, figure_uid: str) -> None:
        if self.project is None:
            return
        for figure in self.project.composer_figures:
            if str(figure.figure_uid) == str(figure_uid):
                self.project.active_figure_uid = figure.figure_uid
                self.layout_model = figure.to_layout(figure.canvas.get('grid_preset', self.layout_model.preset))
                self.project.composer_layout = self.layout_model.to_dict()
                self.project.append_audit("composer_switch_page", figure.figure_id)
                self._refresh_pages_strip()
                self.render()
                self.schedule_recenter_after_layout()
                return

    def _next_page_name(self) -> str:
        if self.project is None:
            return "Figure 1"
        existing = {figure.figure_id for figure in self.project.composer_figures}
        index = len(existing) + 1
        while True:
            candidate = f"Figure {index}"
            if candidate not in existing:
                return candidate
            index += 1

    def _refresh_pages_strip(self) -> None:
        self.pages_changed.emit()

    def retranslate(self) -> None:
        self.zoom_controls.retranslate()
        for item in self.scene.items():
            if item.data(0)=='composer_guide_hint':item.setPlainText(tr('drop_panel_object'))
        self._refresh_pages_strip()

    def place_panel(self, panel_uuid: str, scene_pos: QPointF | None = None,
                    reset_existing: bool = False, *, defer_render: bool = False,
                    center_at_position: bool = False, keep_on_page: bool = False) -> None:
        if self.project is None:
            return
        first_placement = not self._has_canvas_content()
        figure = self.current_figure()
        if reset_existing:
            self.layout_model.remove_panel(panel_uuid)
            figure.panel_refs = [ref for ref in figure.panel_refs if ref.panel_uid != panel_uuid]
        panel = self.project.get_panel(panel_uuid)
        if panel is None:
            raise KeyError(f"Panel not found: {panel_uuid}")
        placement_layout = figure.to_layout(self.layout_model.preset) if defer_render else self.layout_model
        empty = next((cell for cell in placement_layout.cells if not cell.panel_uuid), None)
        if empty is not None:
            cell=ComposerCell.from_dict(empty.to_dict())
        else:
            offset=8.0+len(figure.panel_refs)%5*4
            cell=ComposerCell(row=0,col=0,x_mm=offset,y_mm=offset,
                width_mm=max(15,self.layout_model.width_mm/self.layout_model.cols-6),
                height_mm=max(15,self.layout_model.height_mm/self.layout_model.rows-6))
        if scene_pos is not None:
            cell.x_mm = float(scene_pos.x() / MM_TO_PX)
            cell.y_mm = float(scene_pos.y() / MM_TO_PX)
        preferred_width = float(panel.data.get("preferred_width_mm", 0.0) or 0.0) if hasattr(panel, "data") else 0.0
        preferred_height = float(panel.data.get("preferred_height_mm", 0.0) or 0.0) if hasattr(panel, "data") else 0.0
        ratio = self.panel_aspect(panel)
        if preferred_width > 0 and preferred_height > 0:
            max_width = max(5.0, self.layout_model.width_mm - cell.x_mm)
            max_height = max(5.0, self.layout_model.height_mm - cell.y_mm)
            scale = min(1.0, max_width / preferred_width, max_height / preferred_height)
            cell.width_mm = max(5.0, preferred_width * scale)
            cell.height_mm = max(5.0, preferred_height * scale)
        if 'label_preset' in figure.canvas:
            area = layout_area(figure.canvas)
            design=preferred_width if preferred_width>0 and preferred_height>0 else 68.
            cell.width_mm = min(design,area.width,area.height*ratio)
            cell.height_mm = cell.width_mm / ratio
            if scene_pos is None:
                cell.x_mm = area.x + (len(figure.panel_refs) % 4) * 14
                cell.y_mm = area.y + (len(figure.panel_refs) % 4) * 12
            elif center_at_position:
                cell.x_mm = max(area.x, scene_pos.x() / MM_TO_PX - cell.width_mm / 2)
                cell.y_mm = max(area.y, scene_pos.y() / MM_TO_PX - cell.height_mm / 2)
        if keep_on_page:
            width, height = self._canvas_size_mm()
            cell.x_mm = max(0., min(cell.x_mm, width - cell.width_mm))
            cell.y_mm = max(0., min(cell.y_mm, height - cell.height_mm))
        next_layer = self._next_layer_index()
        figure.panel_refs.append(
            PanelReference(
                panel_uid=panel_uuid,
                source_module=self._panel_source_module(panel),
                x_mm=float(cell.x_mm),
                y_mm=float(cell.y_mm),
                width_mm=float(cell.width_mm),
                height_mm=float(cell.height_mm),
                figure_label=cell.panel_letter or default_panel_label(len(figure.panel_refs), figure.global_style.get("panel_label_case")),
                original_aspect_ratio=ratio,
                base_w_mm=preferred_width if preferred_height>0 else 0,
                base_h_mm=preferred_height if preferred_width>0 else 0,
                layer_index=next_layer,
            )
        )
        occupied={r.figure_label.casefold() for r in figure.panel_refs[:-1]}
        n=0
        while figure.panel_refs[-1].figure_label.casefold() in occupied:
            figure.panel_refs[-1].figure_label=default_panel_label(n,figure.global_style.get('panel_label_case'))
            n+=1
        self._renumber_auto_labels()
        figure.append_audit("place_panel_reference", panel_uuid)
        if first_placement:
            self._view_controller.fit_mode = True
        if not defer_render:
            self.reference_changed()
            self.render()

    def panel_aspect(self, panel):
        width = float(panel.data.get('preferred_width_mm', 0) or 0)
        height = float(panel.data.get('preferred_height_mm', 0) or 0)
        if width > 0 and height > 0:
            return width / height
        if isinstance(panel, ExternalImagePanel):
            source = self._external_source_path(panel)
            if source is not None and source.exists():
                if source.suffix.lower()=='.svg':
                    from core.composer_page import svg_metrics
                    ratio,_=svg_metrics(source,source.stat().st_mtime_ns)
                    if ratio:
                        return ratio
                if source.suffix.lower() == '.pdf':
                    document = QPdfDocument(self)
                    try:
                        if document.load(str(source)) == QPdfDocument.Error.None_:
                            size = document.pagePointSize(0)
                            if size.height() > 0:
                                return size.width() / size.height()
                    finally:
                        document.close()
                        document.deleteLater()
                width_px, height_px = self._source_pixel_size(source)
                if width_px > 0 and height_px > 0:
                    return width_px / height_px
        thumbnail = self.panel_thumbnail(panel)
        return thumbnail.width() / thumbnail.height() if thumbnail is not None else 4 / 3

    def panel_reference(self, uid):
        return next((ref for ref in self.current_figure().panel_refs if ref.ref_uid == uid), None)

    def visible_crop(self, ref, source_aspect):
        crop = ref.crop_rect or FULL_FRAME
        if ref.fit_mode == 'cover':
            rect = self._panel_content_rect(QRectF(0, 0, ref.width_mm * MM_TO_PX, ref.height_mm * MM_TO_PX))
            return crop_to_aspect(crop, source_aspect, rect.width() / rect.height())
        return crop

    def calibrated_image(self, panel):
        if not isinstance(panel, ExternalImagePanel):
            return None
        calibration = panel.data.get('microscopy_calibration') or {}
        display = panel.data.get('browser_scale_display') or {}
        scalar = float(calibration.get('um_per_px') or display.get('um_per_px') or 0)
        scale_x = float(calibration.get('um_per_px_x') or scalar)
        scale_y = float(calibration.get('um_per_px_y') or scalar)
        source = self._external_source_path(panel)
        if source is None or not source.exists() or compound_suffix(source) not in COMPOSER_NATIVE_RASTER_SUFFIXES:
            return None
        if scale_x <= 0 or scale_y <= 0:
            return None
        width, height = self._source_pixel_size(source)
        return (width, height, scale_x, scale_y) if width > 0 and height > 0 else None

    def can_crop_image(self, panel):
        source = self._external_source_path(panel) if isinstance(panel, ExternalImagePanel) else None
        return source is not None and source.is_file() and compound_suffix(source) in COMPOSER_NATIVE_RASTER_SUFFIXES

    def image_target(self, rect, crop, source_aspect):
        _, _, width, height = crop
        return self._fit_rect(self._panel_content_rect(rect), source_aspect * width / height)

    def paint_image_marks(self, painter, ref, panel, rect):
        calibration = self.calibrated_image(panel)
        if calibration is None:
            return
        width, height, scale_x, _scale_y = calibration
        crop = self.visible_crop(ref, width / height)
        target = self.image_target(rect, crop, width / height)
        painter.save()
        painter.setClipRect(target, Qt.ClipOperation.IntersectClip)
        color = QColor('#f5b942')
        painter.setPen(QPen(color, 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        x, y, w, h = crop
        has_inset = False
        for child in self.current_figure().panel_refs:
            if child.inset_parent_uid == ref.ref_uid and child.visible and child.crop_rect:
                has_inset = True
                cx, cy, cw, ch = self.visible_crop(child, width / height)
                painter.drawRect(QRectF(target.x() + (cx - x) / w * target.width(),
                                        target.y() + (cy - y) / h * target.height(),
                                        cw / w * target.width(), ch / h * target.height()))
        display = panel.data.get('browser_scale_display') or {}
        if ref.crop_rect or ref.fit_mode == 'cover' or ref.inset_parent_uid or has_inset or ref.auto_scale_bar or display.get('visible'):
            field = width * w * scale_x
            length = float(display.get('length_um') or 0)
            if ref.crop_rect or ref.fit_mode == 'cover' or ref.auto_scale_bar or not 0 < length <= field / 2:
                length = scale_length_um(field)
            scale_width = target.width() * length / field
            right = target.right() - min(8.0, target.width() * .1)
            base = target.bottom() - min(8.0, target.height() * .12)
            text = f'{length:g} µm'
            font = QFont(str(display.get('font_family') or 'Arial'))
            font.setPixelSize(9)
            painter.setFont(font)
            text_width = QFontMetricsF(font).horizontalAdvance(text)
            left = min(right - text_width, right - scale_width)
            painter.fillRect(QRectF(left - 2, base - 12, right - left + 4, 15), QColor(0, 0, 0, 145))
            painter.setPen(QPen(QColor('#ffffff'), 1.7))
            painter.drawLine(QPointF(right - scale_width, base), QPointF(right, base))
            painter.drawText(QPointF(right - text_width, base - 3), text)
        painter.restore()

    def _paint_inset_connections(self, painter):
        refs = {ref.ref_uid: ref for ref in self.current_figure().panel_refs if ref.visible}
        painter.save()
        painter.setPen(QPen(QColor('#f5b942'), 1.2, Qt.PenStyle.DashLine))
        for child in refs.values():
            parent = refs.get(child.inset_parent_uid)
            if parent is None or not child.crop_rect:
                continue
            calibration = self.calibrated_image(self.project.get_panel(parent.panel_uid))
            if calibration is None:
                continue
            aspect = calibration[0] / calibration[1]
            x, y, w, h = parent_crop = self.visible_crop(parent, aspect)
            cx, cy, cw, ch = child_crop = self.visible_crop(child, aspect)
            box = self.image_target(self._reference_rect(parent), parent_crop, aspect)
            inset = self.image_target(self._reference_rect(child), child_crop, aspect)
            right = inset.center().x() >= box.center().x()
            from_x = box.left() + ((cx + cw if right else cx) - x) * box.width() / w
            to_x = inset.left() if right else inset.right()
            for from_y, to_y in ((cy, inset.top()), (cy + ch, inset.bottom())):
                painter.drawLine(QPointF(from_x, box.top() + (from_y - y) * box.height() / h), QPointF(to_x, to_y))
        painter.restore()

    def is_panel_placed(self, panel_uuid: str) -> bool:
        if self.project is None:
            return False
        return any(ref.panel_uid == panel_uuid for ref in self.current_figure().panel_refs)

    def current_figure(self) -> ComposerFigure:
        if self.project is None:
            raise RuntimeError("ComposerCanvas has no project.")
        if self._publication_figure is not None:
            return self._publication_figure
        return self.project.ensure_active_composer_figure()

    def reference_changed(self) -> None:
        if self.project is None:
            return
        figure = self.current_figure()
        sync_panel_labels(figure,MM_TO_PX)
        for item in self.scene.items():
            if isinstance(item,ComposerTextItem) and item.annotation.properties.get('role')=='panel_label' and item.annotation.properties.get('follow_panel',True):
                item.set_position_without_callback(item.annotation.x_mm*MM_TO_PX,item.annotation.y_mm*MM_TO_PX)
        figure.touch()
        self.layout_model = figure.to_layout(self.layout_model.preset)
        self.project.composer_layout = self.layout_model.to_dict()
        self.project.touch()
        self.document_changed.emit()

    def annotation_changed(self) -> None:
        if self.project is None:
            return
        self.current_figure().touch()
        self.project.touch()
        self.document_changed.emit()

    def label_for_reference(self,ref_uid):
        return label_for_reference(self.current_figure(),ref_uid)

    def set_label_follow(self,label_uid,follow):
        figure=self.current_figure()
        label=next((a for a in figure.annotations if a.annotation_uid==label_uid and a.properties.get('role')=='panel_label'),None)
        if label is None:
            return False
        if follow and not any(r.ref_uid==label.properties.get('panel_ref_uid') for r in figure.panel_refs):
            return False
        label.properties['follow_panel']=bool(follow)
        if follow:
            ref = next(ref for ref in figure.panel_refs if ref.ref_uid == label.properties['panel_ref_uid'])
            label.properties['offset_x_mm'] = label.x_mm - ref.x_mm
            label.properties['offset_y_mm'] = label.y_mm - ref.y_mm
        sync_panel_labels(figure,MM_TO_PX)
        self.annotation_changed()
        self.render()
        return True

    def _renumber_auto_labels(self,force=False) -> None:
        fig=self.current_figure()
        if not force and fig.canvas.get('keep_labels',True):
            return
        if not force:
            from core.composer_page import reading
            reserved={r.figure_label.casefold() for r in fig.panel_refs if r.label_locked}
            i=0
            for r in reading(r for r in fig.panel_refs if r.visible and not r.label_locked):
                case=fig.global_style.get('panel_label_case')
                while default_panel_label(i,case).casefold() in reserved:
                    i+=1
                r.figure_label=default_panel_label(i,case)
                r.label_auto=True
                a=label_for_reference(fig,r.ref_uid)
                if a:
                    a.properties['label_auto']=True
                i+=1
            return
        refs = [ref for row in panel_rows(ref for ref in self.current_figure().panel_refs if ref.visible) for ref in row]
        label_case = self.current_figure().global_style.get("panel_label_case", "lowercase")
        for index, ref in enumerate(refs):
            if ref.label_auto and not ref.label_locked:
                ref.figure_label = default_panel_label(index, label_case)

    def add_text_annotation(self, text: str = "Text", scene_pos: QPointF | None = None) -> AnnotationObject:
        figure = self.current_figure()
        x_mm = float((scene_pos.x() / MM_TO_PX) if scene_pos is not None else 8.0)
        y_mm = float((scene_pos.y() / MM_TO_PX) if scene_pos is not None else 8.0)
        annotation = AnnotationObject(
            type="text",
            x_mm=x_mm,
            y_mm=y_mm,
            properties={
                "content": text,
                "font_family": "Arial",
                "font_size_pt": 8.0,
                "font_bold": False,
                "font_italic": False,
                "color": "#000000",
                "rotation_deg": 0,
            },
            layer_index=self._next_layer_index(),
        )
        figure.annotations.append(annotation)
        figure.append_audit("add_text_annotation", text)
        self.annotation_changed()
        self.render()
        return annotation

    def add_shape_annotation(
        self,
        shape_type: str = "rectangle",
        scene_pos: QPointF | None = None,
        stroke_width_pt: float = 1.0,
        stroke_color: str = "#000000",
        fill_color: str = "#FFFFFF",
        width_mm: float = 18.0,
        height_mm: float = 12.0,
    ) -> AnnotationObject:
        figure = self.current_figure()
        x_mm = float((scene_pos.x() / MM_TO_PX) if scene_pos is not None else 10.0)
        y_mm = float((scene_pos.y() / MM_TO_PX) if scene_pos is not None else 10.0)
        resolved_shape = shape_type.lower()
        annotation = AnnotationObject(
            type="shape",
            x_mm=x_mm,
            y_mm=y_mm,
            properties={
                "shape_type": resolved_shape,
                "width_mm": float(width_mm),
                "height_mm": float(height_mm if resolved_shape != "line" else max(2.0, height_mm)),
                "stroke_width_pt": float(stroke_width_pt),
                "stroke_color": stroke_color,
                "fill_color": fill_color,
                "fill_alpha": 255,
            },
            layer_index=self._next_layer_index(),
        )
        figure.annotations.append(annotation)
        figure.append_audit("add_shape_annotation", resolved_shape)
        self.annotation_changed()
        self.render()
        return annotation

    def delete_selected(self) -> None:
        if self.project is None:
            return
        selected = self.scene.selectedItems()
        if not selected:
            return
        ref_uids = {str(item.data(1)) for item in selected if item.data(0) == "panel_ref"}
        annotation_uids = {str(item.data(1)) for item in selected if item.data(0) == "annotation"}
        figure = self.current_figure()
        if ref_uids:
            figure.panel_refs = [ref for ref in figure.panel_refs if ref.ref_uid not in ref_uids or ref.locked]
            remaining={r.ref_uid for r in figure.panel_refs}
            for ref in figure.panel_refs:
                if ref.inset_parent_uid not in remaining:
                    ref.inset_parent_uid = ''
            figure.annotations=[a for a in figure.annotations if not(a.properties.get('role')=='panel_label' and a.properties.get('follow_panel',True) and a.properties.get('panel_ref_uid') not in remaining)]
            self._renumber_auto_labels()
        if annotation_uids:
            for annotation in figure.annotations:
                if annotation.annotation_uid in annotation_uids and not annotation.locked and annotation.properties.get('role')=='panel_label':
                    ref=next((r for r in figure.panel_refs if r.ref_uid==annotation.properties.get('panel_ref_uid')),None)
                    if ref is not None:ref.label_visible=False
            figure.annotations = [annotation for annotation in figure.annotations if annotation.annotation_uid not in annotation_uids or annotation.locked]
        figure.append_audit("delete_composer_selection", f"panel_refs={len(ref_uids)}; annotations={len(annotation_uids)}")
        self.reference_changed()
        self.render()

    def resize_selected(self, factor: float) -> None:
        if self.project is None:
            return
        changed = False
        for item in self.scene.selectedItems():
            if item.data(0) != "panel_ref":
                continue
            ref_uid = str(item.data(1))
            ref = next((candidate for candidate in self.current_figure().panel_refs if candidate.ref_uid == ref_uid), None)
            if ref is None or ref.locked:
                continue
            k=max(factor,5/max(.001,min(ref.width_mm,ref.height_mm)))
            ref.width_mm*=k
            ref.height_mm*=k
            changed = True
        if changed:
            self.reference_changed()
            self.render()

    def _next_layer_index(self) -> int:
        figure = self.current_figure()
        layers = [ref.layer_index for ref in figure.panel_refs] + [annotation.layer_index for annotation in figure.annotations]
        return max(layers, default=-1) + 1

    def _selected_records(self) -> list[EditableLayoutRecord]:
        if self.project is None:
            return []
        records: list[EditableLayoutRecord] = []
        figure = self.current_figure()
        refs = {ref.ref_uid: ref for ref in figure.panel_refs}
        annotations = {annotation.annotation_uid: annotation for annotation in figure.annotations}
        for item in self.scene.selectedItems():
            kind = item.data(0)
            uid = str(item.data(1))
            if kind == "panel_ref" and uid in refs:
                ref = refs[uid]
                records.append(
                    EditableLayoutRecord(
                        kind="panel_ref",
                        uid=uid,
                        model=ref,
                        x=ref.x_mm,
                        y=ref.y_mm,
                        width=ref.width_mm,
                        height=ref.height_mm,
                        locked=ref.locked,
                        can_resize=True,
                    )
                )
            elif kind == "annotation" and uid in annotations:
                annotation = annotations[uid]
                if annotation.type == "shape":
                    width = float(annotation.properties.get("width_mm", item.sceneBoundingRect().width() / MM_TO_PX))
                    height = float(annotation.properties.get("height_mm", item.sceneBoundingRect().height() / MM_TO_PX))
                    can_resize = True
                else:
                    rect = item.sceneBoundingRect()
                    width = rect.width() / MM_TO_PX
                    height = rect.height() / MM_TO_PX
                    can_resize = False
                records.append(
                    EditableLayoutRecord(
                        kind=annotation.type,
                        uid=uid,
                        model=annotation,
                        x=annotation.x_mm,
                        y=annotation.y_mm,
                        width=width,
                        height=height,
                        locked=annotation.locked,
                        can_resize=can_resize,
                    )
                )
        return records

    def _commit_record_geometry(self, record: EditableLayoutRecord) -> None:
        model = record.model
        if getattr(model, "locked", False):
            return
        model.x_mm = float(record.x)
        model.y_mm = float(record.y)
        if isinstance(model, PanelReference):
            model.width_mm = max(5.0, float(record.width))
            model.height_mm = (model.width_mm*model.base_h_mm/max(.001,model.base_w_mm)
                               if model.internal_layout else max(5.0, float(record.height)))
        elif isinstance(model, AnnotationObject) and model.type == "shape":
            model.properties["width_mm"] = max(5.0, float(record.width))
            model.properties["height_mm"] = max(5.0, float(record.height))

    def _commit_records_geometry(self, records: list[EditableLayoutRecord]) -> None:
        for record in records:
            self._commit_record_geometry(record)

    def align_selected(self, mode: str, *, panels_only=False) -> None:
        records = self._selected_records()
        if panels_only:
            panel_ids = {ref.ref_uid for ref in self.current_figure().panel_refs}
            records = [record for record in records if record.uid in panel_ids]
        if not align_records(records, mode):
            return
        self._commit_records_geometry(records)
        self.current_figure().append_audit("align_composer_selection", mode)
        self.reference_changed()
        self.render()

    def distribute_selected(self, orientation: str) -> None:
        records = self._selected_records()
        if not distribute_records(records, orientation):
            return
        self._commit_records_geometry(records)
        self.current_figure().append_audit("distribute_composer_selection", orientation)
        self.reference_changed()
        self.render()

    def make_selected_same_size(self) -> None:
        records = self._selected_records()
        if not make_records_same_size(records):
            return
        self._commit_records_geometry(records)
        self.current_figure().append_audit("same_size_composer_selection", f"{len(records)} object(s)")
        self.reference_changed()
        self.render()

    def layer_selected(self, action: str) -> None:
        selected = [record.model for record in self._selected_records()]
        if not selected:
            return
        figure = self.current_figure()
        all_items = list(figure.panel_refs) + list(figure.annotations)
        if action == "front":
            top = max((item.layer_index for item in all_items), default=0)
            for offset, item in enumerate(selected, start=1):
                item.layer_index = top + offset
        elif action == "back":
            bottom = min((item.layer_index for item in all_items), default=0)
            for offset, item in enumerate(selected, start=1):
                item.layer_index = bottom - len(selected) + offset - 1
        elif action == "forward":
            for item in selected:
                item.layer_index += 1
        elif action == "backward":
            for item in selected:
                item.layer_index -= 1
        else:
            raise ValueError(f"Unsupported layer action: {action}")
        self._normalize_layers()
        figure.append_audit("layer_composer_selection", action)
        self.reference_changed()
        self.render()

    def _normalize_layers(self) -> None:
        figure = self.current_figure()
        all_items = sorted(list(figure.panel_refs) + list(figure.annotations), key=lambda item: item.layer_index)
        for index, item in enumerate(all_items):
            item.layer_index = index

    def toggle_lock_selected(self) -> None:
        records = self._selected_records()
        if not records:
            return
        should_lock = any(not getattr(record.model, "locked", False) for record in records)
        for record in records:
            record.model.locked = should_lock
        self.current_figure().append_audit("set_composer_selection_lock", str(should_lock))
        self.reference_changed()
        self.render()

    def hide_selected(self) -> None:
        records = self._selected_records()
        if not records:
            return
        for record in records:
            if not getattr(record.model, "locked", False):
                record.model.visible = False
        self.current_figure().append_audit("hide_composer_selection", str(len(records)))
        self.reference_changed()
        self.render()

    def show_all(self) -> None:
        figure = self.current_figure()
        for ref in figure.panel_refs:
            ref.visible = True
        for annotation in figure.annotations:
            annotation.visible = True
        figure.append_audit("show_all_composer_objects", "")
        self.reference_changed()
        self.render()

    def render(self, show_guides: bool = True, preserve_selection: bool = True) -> None:
        selected_uids = set()
        if preserve_selection:
            selected_uids = {
                str(item.data(1))
                for item in self.scene.selectedItems()
                if item.data(0) in {"panel_ref", "annotation"}
            }
        figure = self.current_figure() if self.project is not None else None
        visible_ids = {ref.ref_uid for ref in figure.panel_refs if ref.visible} if figure is not None else set()
        retained = {item.ref.ref_uid: (item.native_raster_identity, item._source_pixmap)
                    for item in self.scene.items() if isinstance(item, ComposerPanelItem)
                    and item.native_raster_identity is not None and item._source_pixmap is not None
                    and item.ref.ref_uid in visible_ids}
        self.updating_scene = True
        self.scene.clear()
        try:
            if figure is not None:
                sync_panel_labels(figure,MM_TO_PX)
            canvas = figure.canvas if figure is not None else {}
            width_mm = float(canvas.get("width_mm", self.layout_model.width_mm))
            height_mm = float(canvas.get("height_mm", self.layout_model.height_mm))
            self.paper_rect = QRectF(0, 0, width_mm * MM_TO_PX, height_mm * MM_TO_PX)
            paper = self.scene.addRect(self.paper_rect, QPen(QColor("#e2e4e8")), QBrush(QColor("white")))
            paper.setZValue(-10)

            if show_guides and self._guides_visible:
                self._render_layout_guides()

            if figure is not None:
                for ref in sorted(figure.panel_refs, key=lambda item: item.layer_index):
                    if not ref.visible:
                        continue
                    panel = self.project.get_panel(ref.panel_uid) if self.project is not None else None
                    if panel is None:
                        continue
                    identity, pixmap = None, None
                    if not ref.internal_layout:
                        identity = self._native_raster_identity(panel)
                        previous, pixmap = retained.get(ref.ref_uid, (None, None))
                        if pixmap is None or identity != previous:
                            pixmap = self._panel_pixmap(panel, int(ref.width_mm * MM_TO_PX),
                                                        int(ref.height_mm * MM_TO_PX), ref=ref)
                    item = ComposerPanelItem(self, ref, panel, pixmap)
                    item.native_raster_identity = identity
                    self.scene.addItem(item)
                    if ref.ref_uid in selected_uids:
                        item.setSelected(True)
                for annotation in sorted(figure.annotations, key=lambda item: item.layer_index):
                    if not label_is_visible(figure,annotation):
                        continue
                    if annotation.type == "text":
                        item = ComposerTextItem(self, annotation)
                    elif annotation.type == "shape":
                        item = ComposerShapeItem(self, annotation)
                    else:
                        continue
                    self.scene.addItem(item)
                    if annotation.annotation_uid in selected_uids:
                        item.setSelected(True)

            self.scene.setSceneRect(self.paper_rect)
            selected_now = self.scene.selectedItems()
            if len(selected_now) > 1:
                for item in selected_now:
                    if isinstance(item, ComposerPanelItem):
                        item.set_handles_visible(False)
            self._apply_canvas_zoom()
        finally:
            self.updating_scene = False
        self.scene_rendered.emit()

    def _render_layout_guides(self) -> None:
        if self.project is not None and 'label_preset' in self.current_figure().canvas:
            margin = float(self.current_figure().canvas.get('margin_mm', 4)) * MM_TO_PX
            bounds = self.paper_rect.adjusted(margin, margin, -margin, -margin)
            guide = self.scene.addRect(bounds, QPen(QColor('#67d9e9'), 0, Qt.PenStyle.DashLine))
            guide.setZValue(-5)
            if not self.current_figure().panel_refs and not self.current_figure().annotations:
                hint = self.scene.addText(tr('drop_panel_object'))
                hint.setData(0, 'composer_guide_hint')
                hint.setDefaultTextColor(QColor('#777777'))
                hint.setPos(self.paper_rect.center() - hint.boundingRect().center())
            return
        for cell in self.layout_model.cells:
            rect = QRectF(
                cell.x_mm * MM_TO_PX,
                cell.y_mm * MM_TO_PX,
                cell.width_mm * MM_TO_PX,
                cell.height_mm * MM_TO_PX,
            )
            cell_rect = self.scene.addRect(rect, QPen(QColor("#d5d9df"), 0.8, Qt.PenStyle.DashLine), QBrush(Qt.BrushStyle.NoBrush))
            cell_rect.setZValue(-5)
            if not cell.panel_uuid:
                hint = self.scene.addText(tr("drop_panel_object"))
                hint.setData(0,'composer_guide_hint')
                hint.setDefaultTextColor(QColor("#888888"))
                hint.setTextWidth(rect.width())
                hint.setPos(rect.x(), rect.center().y() - 12)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.schedule_recenter_after_layout()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.schedule_recenter_after_layout()

    def _fit_target_rect(self) -> QRectF:
        if self.project is not None and 'label_preset' in self.current_figure().canvas:
            return self.paper_rect.adjusted(-34, -64, 20, 22)
        return QRectF(self.paper_rect)

    def fit_to_width(self) -> None:
        bounds = self._fit_target_rect()
        scrollbar = self.view.verticalScrollBar()
        width = min(self.view.viewport().width(),
                    self.view.maximumViewportSize().width() - scrollbar.sizeHint().width()) - 24
        if width <= 0 or bounds.isEmpty():
            return
        self._view_controller.zoom_by(width / bounds.width() / max(0.01, self.view.transform().m11()))
        self._view_controller.pan_by(0, scrollbar.maximum() - scrollbar.minimum() + 1)

    def _has_canvas_content(self) -> bool:
        return any(isinstance(item, (ComposerPanelItem, ComposerTextItem, ComposerShapeItem))
                   for item in self.scene.items())

    def handle_first_view_paint(self) -> None:
        if not self._first_view_paint_pending:
            return
        self._first_view_paint_pending = False
        self.schedule_recenter_after_layout()

    def recenter_canvas(self) -> None:
        if self.paper_rect.isNull():
            return
        if self._fit_mode:
            self.fit_to_canvas()

    def schedule_recenter_after_layout(self) -> None:
        self._view_controller.schedule_fit()

    def _visible_viewport_rect(self) -> QRect:
        viewport = self.view.viewport()
        rect = viewport.visibleRegion().boundingRect()
        if rect.isNull() or rect.width() <= 0 or rect.height() <= 0:
            rect = viewport.rect()
        return rect

    def _panel_item(self, panel, rect: QRectF, ref: PanelReference | None = None) -> QGraphicsItem:
        pixmap = self._panel_pixmap(panel, int(rect.width() - 12), int(rect.height() - 12), ref=ref)
        if pixmap is not None:
            item = QGraphicsPixmapItem(pixmap)
            scale = min((rect.width() - 12) / pixmap.width(), (rect.height() - 12) / pixmap.height())
            item.setScale(scale)
            item.setPos(rect.x() + 6, rect.y() + 18)
            return item

        placeholder = QGraphicsTextItem(f"{panel.panel_id}\n{panel.panel_type}")
        placeholder.setDefaultTextColor(QColor("#333333"))
        placeholder.setTextWidth(rect.width() - 12)
        placeholder.setPos(rect.x() + 6, rect.y() + rect.height() / 2 - 24)
        return placeholder

    def _panel_pixmap(self, panel, width: int, height: int, *, ref: PanelReference | None = None) -> QPixmap | None:
        try:
            content = self._panel_content_rect(QRectF(0, 0, width, height))
            plot_bytes = self._plot_payload_bytes_for_ref(
                panel,
                ref,
                "svg",
                max(content.width(), 1),
                max(content.height(), 1),
                COMPOSER_PREVIEW_DPI,
            )
            if plot_bytes:
                renderer = QSvgRenderer(QByteArray(plot_bytes))
                if renderer.isValid():
                    size = renderer.defaultSize()
                    scale = COMPOSER_PREVIEW_DPI / 72.0
                    image = QImage(max(1, round(size.width() * scale)), max(1, round(size.height() * scale)), QImage.Format.Format_ARGB32)
                    image.fill(Qt.GlobalColor.transparent)
                    painter = QPainter(image)
                    renderer.render(painter)
                    painter.end()
                    return QPixmap.fromImage(image)
            if isinstance(panel, ExternalImagePanel):
                source_path = self._external_source_path(panel)
                suffix = compound_suffix(source_path) if source_path is not None else ""
                if source_path is not None and source_path.is_file() and suffix == '.pdf':
                    return self._external_pixmap(source_path, max(width, 256), max(height, 256))
                if source_path is not None and source_path.exists() and suffix in COMPOSER_NATIVE_RASTER_SUFFIXES:
                    # Canvas panels retain native source dimensions; OME inputs
                    # use ExternalImagePanel's existing multichannel merge.
                    return self._native_external_pixmap(panel, source_path, suffix)
            source_dpi = int(panel.data.get("source_dpi", 0) or 0) if hasattr(panel, "data") else 0
            if isinstance(panel, ExternalImagePanel) and bool(panel.data.get("is_vector")):
                preview_dpi = COMPOSER_PREVIEW_DPI
            else:
                preview_dpi = min(COMPOSER_MAX_PREVIEW_DPI, max(COMPOSER_PREVIEW_DPI, source_dpi))
            image = panel.render_preview(max(width, 1) / MM_TO_PX, max(height, 1) / MM_TO_PX, dpi=preview_dpi)
        except (FileNotFoundError, NotImplementedError, ValueError):
            return None
        if image is None or image.isNull():
            return None
        return QPixmap.fromImage(image)

    def _plot_payload_for_ref(self, panel, ref: PanelReference | None) -> dict | None:
        if is_image_like_composer_panel(panel):
            return None
        if isinstance(panel, QPCRPanel):
            return qpcr_live_plot_payload(panel, chart_kind=getattr(ref, "chart_kind", None))
        payload = panel_plot_payload(panel)
        if payload is not None:
            return payload
        if not is_statistical_composer_candidate(panel) or self.project is None:
            return None
        source_uuid = str(getattr(panel, "data", {}).get("source_panel_uuid") or "")
        source_panel = self.project.get_panel(source_uuid) if source_uuid else None
        if source_panel is None:
            return None
        try:
            from ui.layout_adapters.chart_adapter import plot_payload_for_export_item
            from core.chart_payload import layout_export_item_from_panel

            export_item = layout_export_item_from_panel(panel)
            current_hash = self._source_panel_context_hash(panel, source_panel)
            return hydrate_legacy_plot_payload(
                panel,
                source_panel=source_panel,
                current_source_context_hash=current_hash,
                plot_payload_for_export_item=plot_payload_for_export_item if export_item is not None else None,
            )
        except (ImportError, TypeError, ValueError):
            return None

    def _plot_svg_text_overrides_for_ref(self, panel, ref: PanelReference | None) -> dict:
        data = getattr(panel, "data", {})
        if isinstance(data, dict) and isinstance(data.get("svg_text_overrides"), dict):
            return normalize_svg_text_overrides(data.get("svg_text_overrides", {}))
        if isinstance(panel, QPCRPanel):
            target = str((qpcr_live_plot_payload(panel, chart_kind=getattr(ref, "chart_kind", None)) or {}).get("target", ""))
            for record in panel.layout_plot_records():
                if str(record.get("target", "")) == target:
                    return normalize_svg_text_overrides(record.get("svg_text_overrides", {}))
        return {}

    def _plot_payload_bytes_for_ref(
        self,
        panel,
        ref: PanelReference | None,
        fmt: str,
        width: int,
        height: int,
        dpi: int,
    ) -> bytes | None:
        payload = self._plot_payload_for_ref(panel, ref)
        if payload is None:
            if isinstance(panel, ExternalImagePanel) and fmt == "svg":
                source = self._external_source_path(panel)
                if source is not None and source.suffix.lower() == ".svg" and source.exists():
                    data=apply_svg_text_overrides(source.read_bytes(),
                        ref.chart_text_overrides.get("svg", {}) if ref is not None else {})
                    if ref and self.project and panel.data.get('export_item_key')=='wb_layout':
                        style=ref.print_typography or self.current_figure().global_style.get('print_typography')
                        if style and not style.get('charts_only'):
                            from xml.etree import ElementTree as ET
                            from ui.widgets.source_visual import serialize
                            from core.composer_publication import _svg_text
                            root=ET.fromstring(data)
                            vb=QSvgRenderer(data).viewBoxF()
                            crop=self.visible_crop(ref,vb.width()/vb.height())
                            box=self.image_target(self._reference_rect(ref),crop,vb.width()/vb.height())
                            unit=self._export_painter_scale(72)*25.4/72
                            sizes=_svg_text(root,box.width()*unit/crop[2],box.height()*unit/crop[3])
                            nodes=list(root.iter('{http://www.w3.org/2000/svg}text'))
                            for node,(pt,*_) in zip(nodes,sizes):
                                if pt>0:
                                    # Use an integral SVG font size so Qt does not round fractional glyphs.
                                    size=float(node.get('font-size','8'))*style['label_pt']/pt
                                    x,y=float(node.get('x','0')),float(node.get('y','0'))
                                    k=size/100
                                    node.set('font-size','100')
                                    node.set('transform',f'matrix({k},0,0,{k},{x*(1-k)},{y*(1-k)})')
                                if style.get('font_family'):node.set('font-family',style['font_family'])
                            data=serialize(root)
                    return data
            return None
        kind = effective_composer_chart_kind(panel, ref, payload)
        kind = normalize_chart_kind(kind, default=kind)
        typography = (ref.print_typography or (self.current_figure().global_style.get('print_typography') if self.project is not None else None)) if ref is not None else None
        if typography and typography.get('charts_only'):
            typography={key:value for key,value in typography.items() if key!='charts_only'}
        mm_per_scene_unit = self._export_painter_scale(72) * MM_PER_INCH / 72 if typography else 1 / MM_TO_PX
        svg_text_overrides = self._plot_svg_text_overrides_for_ref(panel, ref)
        key = plot_payload_cache_key(
            panel,
            ref,
            payload,
            chart_kind=kind,
            width=max(1, int(width)),
            height=max(1, int(height)),
            dpi=max(72, int(dpi)),
            svg_text_overrides=svg_text_overrides,
        ) + (str(fmt).lower().lstrip("."), repr(getattr(ref, "chart_text_overrides", {}).get(kind, {})),
             tuple((typography or {}).items()), float(width), float(height), mm_per_scene_unit)
        cached = self._plot_payload_bytes_cache.get(key)
        if cached is not None:
            self._plot_payload_bytes_cache.move_to_end(key)
            return cached
        try:
            rendered = render_plot_payload_bytes(
                payload,
                fmt=fmt,
                chart_kind=kind,
                width_mm=max(0.1, float(width) * mm_per_scene_unit),
                height_mm=max(0.1, float(height) * mm_per_scene_unit),
                dpi=max(72, int(dpi)),
                svg_text_overrides=svg_text_overrides,
                physical_typography=typography,
            )
        except (TypeError, ValueError, KeyError, RuntimeError):
            return None
        if fmt == "svg" and ref is not None:
            rendered = apply_svg_text_overrides(rendered, ref.chart_text_overrides.get(kind, {}))
        self._plot_payload_bytes_cache[key] = rendered
        self._plot_payload_bytes_cache.move_to_end(key)
        while len(self._plot_payload_bytes_cache) > self.PREVIEW_CACHE_LIMIT:
            self._plot_payload_bytes_cache.popitem(last=False)
        return rendered

    def panel_thumbnail(self, panel, width: int = 96, height: int = 64) -> QPixmap | None:
        # Shelf thumbnails are intentionally bounded.  They are not canvas
        # assets and must not retain an additional full-resolution copy.
        thumbnail_key = None
        if not isinstance(panel, ExternalImagePanel):
            thumbnail_key = ('panel-thumbnail', panel.panel_uuid, width, height,
                             repr((panel.panel_id, panel.data, panel.analysis, panel.style)))
            cached = self._pixmap_cache.get(thumbnail_key)
            if cached is not None:
                self._pixmap_cache.move_to_end(thumbnail_key)
                return cached
        if isinstance(panel, ExternalImagePanel):
            source_path = self._external_source_path(panel)
            if source_path is None or not source_path.exists():
                pixmap = None
            else:
                suffix = compound_suffix(source_path)
                if suffix in OME_RASTER_SUFFIXES:
                    pixmap = self._native_external_pixmap(panel, source_path, suffix)
                elif suffix in FLUORESCENCE_MICROSCOPY_SUFFIXES:
                    try:
                        image = panel.render_preview(width / MM_TO_PX, height / MM_TO_PX, dpi=COMPOSER_PREVIEW_DPI)
                        pixmap = QPixmap.fromImage(image)
                    except (OSError, ValueError, RuntimeError):
                        pixmap = None
                else:
                    pixmap = self._external_pixmap(source_path, width, height)
        else:
            try:
                image = panel.render_preview(max(width, 1) / MM_TO_PX, max(height, 1) / MM_TO_PX, dpi=COMPOSER_PREVIEW_DPI)
            except (FileNotFoundError, NotImplementedError, ValueError):
                image = None
            pixmap = QPixmap.fromImage(image) if image is not None and not image.isNull() else None
        if pixmap is None or pixmap.isNull():
            return None
        thumbnail = pixmap.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        if thumbnail_key is not None:
            self._store_cached_pixmap(thumbnail_key, thumbnail)
        return thumbnail

    def _external_pixmap(self, path: Path, width: int, height: int) -> QPixmap | None:
        suffix = compound_suffix(path)
        if suffix == ".svg":
            renderer = QSvgRenderer(str(path))
            if not renderer.isValid():
                return None
            image = QImage(QSize(width, height), QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            renderer.render(painter)
            painter.end()
            return QPixmap.fromImage(image)
        if suffix == ".pdf":
            document = QPdfDocument(None)
            if document.load(str(path)) != QPdfDocument.Error.None_:
                return None
            page_size = document.pagePointSize(0)
            aspect = page_size.width() / page_size.height() if page_size.height() else 1.0
            render_width = max(width, 64)
            render_height = max(int(render_width / aspect), 64)
            image = document.render(0, QSize(render_width, render_height))
            return QPixmap.fromImage(image)
        if suffix in COMMON_RASTER_SUFFIXES:
            return self._cached_raster_pixmap(path, width, height)
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        pixmap = QPixmap.fromImage(image) if not image.isNull() else QPixmap(str(path))
        if pixmap.isNull():
            return None
        return pixmap

    def _preview_bucket(self, width: int, height: int) -> int:
        requested = max(width, height, 1024)
        for bucket in (1024, 2048):
            if requested <= bucket:
                return bucket
        return 2048

    def _file_cache_identity(self, path: Path) -> tuple[str, int, int]:
        stat = path.stat()
        return (str(path.resolve()), int(stat.st_size), int(stat.st_mtime_ns))

    def _native_raster_identity(self, panel):
        if not isinstance(panel, ExternalImagePanel) or self._plot_payload_for_ref(panel, None) is not None:
            return None
        path = self._external_source_path(panel)
        if path is not None and compound_suffix(path) in COMPOSER_NATIVE_RASTER_SUFFIXES:
            try:
                return self._file_cache_identity(path)
            except OSError:
                return None
        return None

    def _cached_raster_pixmap(self, path: Path, width: int, height: int) -> QPixmap | None:
        try:
            identity = self._file_cache_identity(path)
        except OSError:
            return None
        bucket = self._preview_bucket(width, height)
        reusable = [
            (key, pixmap)
            for key, pixmap in self._pixmap_cache.items()
            if key[:3] == identity and key[3] >= bucket and not pixmap.isNull()
        ]
        if reusable:
            key, pixmap = min(reusable, key=lambda item: item[0][3])
            self._pixmap_cache.move_to_end(key)
            return pixmap.scaled(max(width, 1), max(height, 1), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

        suffix = path.suffix.lower()
        if suffix in {".tif", ".tiff"}:
            pixmap = self._tiff_preview_pixmap(path, bucket, bucket)
        else:
            pixmap = self._pillow_preview_pixmap(path, bucket, bucket)
        if pixmap is None or pixmap.isNull():
            return None
        self._store_cached_pixmap((*identity, bucket), pixmap)
        return pixmap.scaled(max(width, 1), max(height, 1), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def _native_external_pixmap(self, panel: ExternalImagePanel, path: Path, suffix: str) -> QPixmap | None:
        if suffix in COMMON_RASTER_SUFFIXES:
            return self._full_raster_pixmap(path)
        if suffix not in OME_RASTER_SUFFIXES:
            return None

        def load_merged_microscopy() -> QPixmap:
            try:
                image = panel.render_native_microscopy()
            except (FileNotFoundError, ValueError):
                return QPixmap()
            return QPixmap.fromImage(image) if not image.isNull() else QPixmap()

        return self._full_raster_pixmap(path, loader=load_merged_microscopy)

    def _full_raster_pixmap(self, path: Path, loader: Callable[[], QPixmap] | None = None) -> QPixmap | None:
        try:
            identity = self._file_cache_identity(path)
        except OSError:
            return None
        cached = self._full_raster_cache.get(identity)
        if cached is not None and not cached.isNull():
            self._full_raster_cache.move_to_end(identity)
            return cached
        pixmap = loader() if loader is not None else self._read_native_raster_pixmap(path)
        if pixmap.isNull():
            return None
        self._store_full_raster_pixmap(identity, pixmap)
        return pixmap

    def _read_native_raster_pixmap(self, path: Path) -> QPixmap:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            return QPixmap(str(path))
        return QPixmap.fromImage(image)

    def _store_full_raster_pixmap(self, key: tuple[str, int, int], pixmap: QPixmap) -> None:
        self._full_raster_cache[key] = pixmap
        self._full_raster_cache.move_to_end(key)
        while len(self._full_raster_cache) > self.FULL_RASTER_CACHE_LIMIT:
            self._full_raster_cache.popitem(last=False)

    def _store_cached_pixmap(self, key: tuple[object, ...], pixmap: QPixmap) -> None:
        self._pixmap_cache[key] = pixmap
        self._pixmap_cache.move_to_end(key)
        while len(self._pixmap_cache) > self.PREVIEW_CACHE_LIMIT:
            self._pixmap_cache.popitem(last=False)

    def _tiff_preview_pixmap(self, path: Path, width: int, height: int) -> QPixmap | None:
        try:
            import tifffile

            array = tifffile.memmap(path)
            if array.ndim < 2:
                return None
            if array.ndim > 3:
                array = np.asarray(array).reshape((-1, array.shape[-2], array.shape[-1]))[0]
            elif array.ndim == 3 and array.shape[-1] not in {3, 4}:
                array = np.asarray(array)[0]
            stride = max(1, int(max(array.shape[0] / max(height, 1), array.shape[1] / max(width, 1))))
            sample = np.asarray(array[::stride, ::stride])
            return self._numpy_preview_pixmap(sample, width, height)
        except Exception:
            return self._pillow_preview_pixmap(path, width, height)

    def _pillow_preview_pixmap(self, path: Path, width: int, height: int) -> QPixmap | None:
        try:
            from PIL import Image

            Image.MAX_IMAGE_PIXELS = None
            with Image.open(path) as image:
                image.thumbnail((max(width, 1), max(height, 1)), Image.Resampling.LANCZOS)
                image = image.convert("RGBA")
                data = image.tobytes("raw", "RGBA")
                qimage = QImage(data, image.width, image.height, image.width * 4, QImage.Format.Format_RGBA8888).copy()
                pixmap = QPixmap.fromImage(qimage)
                return None if pixmap.isNull() else pixmap
        except Exception:
            return None

    def _numpy_preview_pixmap(self, array: np.ndarray, width: int, height: int) -> QPixmap | None:
        if array.size == 0:
            return None
        sample = np.asarray(array)
        if sample.ndim == 2:
            rgb = self._normalize_channel(sample)
            rgba = np.stack([rgb, rgb, rgb, np.full_like(rgb, 255)], axis=-1)
        elif sample.ndim == 3:
            if sample.shape[-1] >= 4:
                rgba = sample[..., :4]
            elif sample.shape[-1] == 3:
                alpha = np.full(sample.shape[:2] + (1,), 255, dtype=np.uint8)
                rgba = np.concatenate([sample[..., :3], alpha], axis=-1)
            else:
                rgb = self._normalize_channel(sample[..., 0])
                rgba = np.stack([rgb, rgb, rgb, np.full_like(rgb, 255)], axis=-1)
        else:
            rgb = self._normalize_channel(sample.reshape(sample.shape[-2], sample.shape[-1]))
            rgba = np.stack([rgb, rgb, rgb, np.full_like(rgb, 255)], axis=-1)
        if rgba.dtype != np.uint8:
            rgba = self._normalize_rgba(rgba)
        rgba = np.ascontiguousarray(rgba)
        qimage = QImage(rgba.data, rgba.shape[1], rgba.shape[0], rgba.strides[0], QImage.Format.Format_RGBA8888).copy()
        pixmap = QPixmap.fromImage(qimage)
        if pixmap.isNull():
            return None
        return pixmap.scaled(max(width, 1), max(height, 1), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def _normalize_channel(self, channel: np.ndarray) -> np.ndarray:
        if channel.dtype == np.uint8:
            return np.asarray(channel)
        values = channel.astype(np.float32, copy=False)
        minimum = float(np.nanmin(values))
        maximum = float(np.nanmax(values))
        if maximum <= minimum:
            return np.zeros(channel.shape, dtype=np.uint8)
        return np.clip((values - minimum) / (maximum - minimum) * 255.0, 0, 255).astype(np.uint8)

    def _normalize_rgba(self, rgba: np.ndarray) -> np.ndarray:
        channels = []
        for index in range(min(4, rgba.shape[-1])):
            channels.append(self._normalize_channel(rgba[..., index]))
        while len(channels) < 4:
            channels.append(np.full(rgba.shape[:2], 255, dtype=np.uint8))
        return np.stack(channels[:4], axis=-1)

    def preflight_export(self, dpi: int = 300, *, minimum_source_dpi=None) -> list[dict[str, str]]:
        from ui.labels import label as L
        from ui.composer_assets import asset_name
        if self.project is None:
            return [{"severity": "error", "message": L("请先打开工程。", "No active project.")}]
        figure = self.current_figure()
        canvas_width = float(figure.canvas.get("width_mm", self.layout_model.width_mm))
        canvas_height = float(figure.canvas.get("height_mm", self.layout_model.height_mm))
        page_bounds=QRectF(0,0,canvas_width*MM_TO_PX,canvas_height*MM_TO_PX)
        annotation_items={str(item.data(1)):item for item in self.scene.items()
                          if item.data(0)=='annotation' and item.parentItem() is None}
        messages: list[dict[str, str]] = []
        panel_bounds = {
            ref.ref_uid: QRectF(ref.x_mm * MM_TO_PX, ref.y_mm * MM_TO_PX,
                                ref.width_mm * MM_TO_PX, ref.height_mm * MM_TO_PX)
            for ref in figure.panel_refs if ref.visible
        }
        visible_labels: list[str] = []
        hidden_count = 0
        for ref in figure.panel_refs:
            first_message=len(messages)
            if not ref.visible:
                hidden_count += 1
                continue
            if ref.x_mm < 0 or ref.y_mm < 0 or ref.x_mm + ref.width_mm > canvas_width or ref.y_mm + ref.height_mm > canvas_height:
                messages.append({"severity": "warning", "message": L(f"子图 {ref.figure_label or ref.panel_uid} 超出画布。", f"{ref.figure_label or ref.panel_uid} extends outside the canvas.")})
            if ref.label_visible:
                if ref.figure_label:
                    visible_labels.append(ref.figure_label)
                else:
                    messages.append({"severity": "warning", "message": L(f"子图 {ref.panel_uid} 缺少角标。", f"{ref.panel_uid} has no figure label.")})
            panel = self.project.get_panel(ref.panel_uid)
            if ref.internal_layout:
                model = PanelLayout.from_dict(ref.internal_layout)
                rects = self.placed_cells(ref,model)
                from ui.widgets.composer_panel_painter import conflicting_headers
                if conflicting_headers(model,rects):
                    messages.append(dict(severity='error',object_uid=ref.ref_uid,
                        message=L(f'{ref.figure_label} · 图格位置与表头或分组冲突，请恢复规则网格并核对标注。',
                                  f'{ref.figure_label} · Cells conflict with headers or groups. Restore the grid and check labels.')))
                from ui.widgets.composer_export_inspection import composite_text_size
                minimum=composite_text_size(ref)
                if minimum is not None and minimum<5:
                    messages.append(dict(severity='warning',object_uid=ref.ref_uid,
                        message=L(f'{ref.figure_label} · 图内最小字号约 {minimum:.1f} pt，请放大或编辑内部字号。',
                                  f'{ref.figure_label} · Smallest label ≈ {minimum:.1f} pt. Enlarge or edit inside.')))
                for (r,c),target in rects.items():
                    cell = model.cells[r][c]
                    if not cell.asset:
                        continue
                    asset = self.project.get_panel(cell.asset)
                    position = f'{ref.figure_label} / {r+1}×{c+1}'
                    if asset is None:
                        messages.append({'severity':'error','message':L(f"{position} 缺少图格素材。", f'{position}: missing cell source.')})
                        continue
                    path = self._external_source_path(asset) if isinstance(asset,ExternalImagePanel) else None
                    if isinstance(asset,ExternalImagePanel) and (path is None or not path.is_file()):
                        messages.append({'severity':'error','message':L(f"{position} 找不到外部图片。", f'{position}: missing external image.')})
                    elif path and compound_suffix(path) in COMPOSER_NATIVE_RASTER_SUFFIXES:
                        width,height=self._source_pixel_size(path)
                        if width<=0 or height<=0:
                            continue
                        calibration=self.calibrated_image(asset)
                        physical=(calibration[2],calibration[3]) if calibration else None
                        if cell.width_um:
                            physical=(cell.width_um/width,)*2
                        crop=cell_crop(cell,width,height,target,physical)
                        points=self._export_painter_scale(72)
                        effective=min(width*crop[2]*72/(target.width()*points),
                                      height*crop[3]*72/(target.height()*points))
                        if effective<(minimum_source_dpi if minimum_source_dpi is not None else dpi):
                            messages.append({'severity':'warning','code':'effective_crop_dpi',
                                             'message':f'{position}: {effective:.0f} DPI'})
                    if isinstance(asset,ExternalImagePanel) and asset.data.get('source_panel_uuid'):
                        parent=self.project.get_panel(str(asset.data['source_panel_uuid']))
                        if parent is None or self._external_panel_is_stale(asset,parent,path):
                            messages.append({'severity':'warning','message':L(f"{position} 的源图已更改，请核对后刷新。", f'{position}: generated asset may be stale.')})
            elif isinstance(panel, ExternalImagePanel):
                source_path = self._external_source_path(panel)
                if source_path is None or not source_path.exists():
                    messages.append({"severity": "error", "message": L(f"找不到「{asset_name(panel)}」的源文件。", f"Missing external source for {asset_name(panel)}.")})
                elif source_path.suffix.lower() not in {".svg", ".pdf"}:
                    width_px, height_px = self._source_pixel_size(source_path)
                    if width_px and height_px:
                        aspect = width_px / height_px
                        crop = self.visible_crop(ref, aspect)
                        target = self.image_target(self._reference_rect(ref), crop, aspect)
                        points = self._export_painter_scale(72)
                        effective_dpi = min(width_px * crop[2] * 72 / (target.width() * points),
                                            height_px * crop[3] * 72 / (target.height() * points))
                        if effective_dpi < (minimum_source_dpi if minimum_source_dpi is not None else dpi):
                            name=asset_name(panel)
                            if panel.data.get('export_item_key') and panel.panel_id!=name:
                                name+=f' ({panel.panel_id})'
                            text=L(f'{name} 的有效分辨率为 {effective_dpi:.0f} DPI。',f'{name} effective resolution is {effective_dpi:.0f} DPI.')
                            messages.append({'severity': 'warning', 'code': 'effective_crop_dpi', 'message': text})
                source_panel_uuid = str(panel.data.get("source_panel_uuid", "")).strip()
                if source_panel_uuid:
                    source_panel = self.project.get_panel(source_panel_uuid)
                    if source_panel is None:
                        messages.append({"severity": "warning", "message": L(f"「{asset_name(panel)}」的来源已从工程移除。", f"{asset_name(panel)} source panel is no longer in the project.")})
                    elif self._external_panel_is_stale(panel, source_panel, source_path):
                        messages.append({"severity": "warning", "message": L(f"「{asset_name(panel)}」的来源已更改，请核对后刷新。", f"{asset_name(panel)} generated asset may be stale relative to its source panel.")})
            for message in messages[first_message:]:message['object_uid']=ref.ref_uid
        duplicates = sorted({label for label in visible_labels if visible_labels.count(label) > 1})
        for label in duplicates:
            messages.append({"severity": "warning", "message": L(f"角标 {label} 重复。", f"Duplicate panel label: {label}.")})
        if hidden_count:
            messages.append({"severity": "info", "message": L(f"已隐藏的 {hidden_count} 个对象不会导出。", f"{hidden_count} hidden object(s) will not be exported.")})
        for annotation in figure.annotations:
            if not label_is_visible(figure, annotation):
                hidden_count += 1
                continue
            if annotation.type == "text":
                font_size = float(annotation.properties.get("font_size_pt", 8.0))
                if font_size < 5.0:
                    messages.append({"severity": "warning", "message": L(f"文字小于 5 pt：{annotation.properties.get('content', '')}。", f"Text annotation below 5 pt: {annotation.properties.get('content', '')}."),
                                     "object_uid":annotation.annotation_uid})
            if annotation.type in {'text','shape'}:
                item=annotation_items.get(annotation.annotation_uid)
                if item is None:
                    obj=self.annotation_object(annotation)
                    item=SharedTextItem(obj) if annotation.type=='text' else SharedShapeItem(obj)
                # Own bounds include rotation, text height, stroke and arrowheads,
                # but never child editor resize handles.
                if not page_bounds.contains(item.sceneBoundingRect()):
                    label='Text' if annotation.type=='text' else 'Shape'
                    detail=annotation.properties.get('content',annotation.properties.get('shape_type',''))
                    messages.append({"severity":"warning","message":L(f"标注超出画布：{detail}。", f"{label} annotation outside canvas: {detail}."),
                                     "object_uid":annotation.annotation_uid})
                if annotation.properties.get('role') == 'panel_label':
                    owner = annotation.properties.get('panel_ref_uid')
                    bounds = item.sceneBoundingRect()
                    if any(uid != owner and bounds.intersects(panel_rect) for uid, panel_rect in panel_bounds.items()):
                        text = str(annotation.properties.get('content', ''))
                        messages.append({"severity": "warning", "object_uid": annotation.annotation_uid,
                                         "message": tr("composer_label_overlaps_panel").format(label=text)})
        figure.export_settings["last_preflight"] = {"dpi": int(dpi), "messages": messages, "timestamp": utc_now_iso()}
        return messages

    def export_figure(self, path: str | Path, dpi: int = 300, include_source_data: bool = False) -> Path:
        target = Path(path)
        if self.project is None:
            raise RuntimeError("ComposerCanvas has no project.")
        target.parent.mkdir(parents=True, exist_ok=True)
        self.preflight_export(dpi=dpi)
        try:
            self.write_publication_file(target, dpi)
        finally:
            self.render(show_guides=True)
        self._record_export(target, dpi)
        if include_source_data:
            self.export_source_data_package(target)
        return target

    def export_figures(self, path: str | Path, dpi: int = 300, include_source_data: bool = False) -> Path:
        from contextlib import nullcontext
        import pymupdf

        self.current_figure()
        figures = tuple(self.project.composer_figures)
        target = Path(path)
        suffix = target.suffix.lower()
        if suffix not in {'.pdf', '.svg', '.png', '.tif', '.tiff'}:
            raise ValueError(f'Unsupported Composer export format: {suffix}')
        combined = suffix == '.pdf'
        destination = target if combined else target.with_name(f'{target.stem}_{suffix[1:]}')
        source_name = f'{target.stem}_source'
        source_destination = target.with_name(source_name)
        if not combined and destination.exists():
            raise FileExistsError(destination)
        if combined and include_source_data and source_destination.exists():
            raise FileExistsError(source_destination)

        target.parent.mkdir(parents=True, exist_ok=True)
        records = []
        with TemporaryDirectory(prefix='.sciefig-export-', dir=target.parent) as folder:
            staged = Path(folder) / destination.name
            if not combined:
                staged.mkdir()
            try:
                with (pymupdf.open() if combined else nullcontext()) as pdf:
                    for number, figure in enumerate(figures, 1):
                        self._publication_figure = figure
                        page_name = f'{target.stem}-{number:02d}{suffix}'
                        if combined:
                            with pymupdf.open(stream=self._publication_pdf(dpi), filetype='pdf') as page:
                                pdf.insert_pdf(page)
                            records.append((figure, destination))
                            if include_source_data:
                                self.export_source_data_package(Path(folder) / source_name / page_name, audit=False)
                        else:
                            self.write_publication_file(staged / page_name, dpi)
                            records.append((figure, destination / page_name))
                            if include_source_data:
                                self.export_source_data_package(staged / page_name, audit=False)
                    if combined:
                        pdf.save(staged, garbage=3, deflate=True)
            finally:
                self._publication_figure = None
            if combined and include_source_data:
                sources = Path(folder) / source_name
                sources.rename(source_destination)
                try:
                    staged.replace(destination)
                except OSError:
                    source_destination.rename(sources)
                    raise
            elif combined:
                staged.replace(destination)
            else:
                staged.rename(destination)

        for figure, output in records:
            self._record_export(output, dpi, figure=figure)
        return destination

    def write_publication_file(self, target: Path, dpi: int) -> None:
        suffix = target.suffix.lower()
        if suffix == '.pdf':
            self._export_pdf(target, dpi)
        elif suffix == '.svg':
            width_scene, height_scene = self._export_scene_size()
            generator = QSvgGenerator()
            generator.setFileName(str(target))
            generator.setResolution(int(SVG_DPI))
            generator.setSize(QSize(round(width_scene), round(height_scene)))
            generator.setViewBox(QRectF(0, 0, width_scene, height_scene))
            generator.setTitle('ScieFig Composer Export')
            painter = QPainter(generator)
            try:
                self._paint_export(painter, dpi)
            finally:
                painter.end()
            if self.current_figure().canvas.get('unit_contract') == 'physical_mm':
                import xml.etree.ElementTree as ET

                document = ET.parse(target)
                width_mm, height_mm = self._export_page_size_mm()
                document.getroot().set('width', f'{width_mm:g}mm')
                document.getroot().set('height', f'{height_mm:g}mm')
                document.write(target, encoding='utf-8', xml_declaration=True)
        elif suffix in {'.png', '.tif', '.tiff'}:
            self._export_raster(target, dpi)
        else:
            raise ValueError(f'Unsupported Composer export format: {suffix}')

    def _canvas_size_mm(self) -> tuple[float, float]:
        figure = self.current_figure()
        return (
            float(figure.canvas.get("width_mm", self.layout_model.width_mm)),
            float(figure.canvas.get("height_mm", self.layout_model.height_mm)),
        )

    def _export_scene_size(self) -> tuple[float, float]:
        width_mm, height_mm = self._canvas_size_mm()
        return width_mm * MM_TO_PX, height_mm * MM_TO_PX

    def _export_page_size_mm(self) -> tuple[float, float]:
        if self.current_figure().canvas.get('unit_contract')=='physical_mm':
            return self._canvas_size_mm()
        width_scene, height_scene = self._export_scene_size()
        return width_scene / SVG_DPI * MM_PER_INCH, height_scene / SVG_DPI * MM_PER_INCH

    def _export_painter_scale(self,dpi):
        return dpi/(MM_PER_INCH*MM_TO_PX) if self.current_figure().canvas.get('unit_contract')=='physical_mm' else dpi/SVG_DPI

    def _export_pdf(self, target: Path, dpi: int) -> None:
        target.write_bytes(self._publication_pdf(dpi))

    def _pdf_writer(self, destination, dpi):
        width_mm, height_mm = self._export_page_size_mm()
        writer = QPdfWriter(destination)
        writer.setResolution(int(dpi))
        writer.setPageSize(QPageSize(QSizeF(width_mm, height_mm), QPageSize.Unit.Millimeter))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
        return writer

    def _qt_pdf_layer(self, dpi, layers, *, background=False):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        writer = self._pdf_writer(buffer, dpi)
        painter = QPainter(writer)
        scale = self._export_painter_scale(dpi)
        painter.scale(scale, scale)
        try:
            if background:
                self._paint_export_background(painter)
            for kind, item in layers:
                if kind == 'annotation':
                    self._paint_annotation(painter, item)
                elif kind == 'connections':
                    self._paint_inset_connections(painter)
                elif kind == 'decoration':
                    self._paint_panel_decoration(painter, item)
                elif kind == 'composite_pdf':
                    self.paint_internal_panel(painter,item,self._reference_rect(item),dpi,skip_pdf=True)
                    self._paint_panel_decoration(painter,item)
                else:
                    self._paint_panel_ref(painter, item, dpi)
        finally:
            painter.end()
        del writer
        return bytes(buffer.data())

    def _publication_pdf(self, dpi):
        import pymupdf

        layers = self._export_layers()
        typography = self.current_figure().global_style.get('print_typography')
        external = any(kind == 'panel' and ref.visible and
                       (self._external_pdf_path(ref) is not None or self.internal_pdf_sources(ref) or ref.print_typography)
                       for kind, ref in layers)
        if not external and not typography:
            return self._qt_pdf_layer(dpi, layers, background=True)

        width_mm, height_mm = self._export_page_size_mm()
        unit = self._export_painter_scale(72)
        pending = []
        label_fonts = {}
        with pymupdf.open() as document:
            page = document.new_page(width=width_mm * 72 / MM_PER_INCH, height=height_mm * 72 / MM_PER_INCH)

            def flush(background=False):
                if pending or background:
                    with pymupdf.open(stream=self._qt_pdf_layer(dpi, pending, background=background), filetype='pdf') as part:
                        if part[0].get_contents():
                            page.show_pdf_page(page.rect, part, 0, keep_proportion=False)
                    pending.clear()

            def show_pdf(part, bounds, crop):
                source = part[0]
                if not source.get_contents():
                    return
                rect = source.rect
                x, y, w, h = crop
                clip = pymupdf.Rect(rect.x0 + x * rect.width, rect.y0 + y * rect.height,
                                    rect.x0 + (x + w) * rect.width, rect.y0 + (y + h) * rect.height)
                rotation = source.rotation
                if rotation:
                    clip = clip * source.derotation_matrix
                    source.set_rotation(0)
                box = pymupdf.Rect(bounds.left()*unit, bounds.top()*unit, bounds.right()*unit, bounds.bottom()*unit)
                page.show_pdf_page(box, part, 0, clip=clip, rotate=-rotation)

            flush(background=True)
            for kind, item in layers:
                if kind == 'connections':
                    pending.append((kind, item))
                    continue
                label_owner = self.panel_reference(item.properties.get('panel_ref_uid')) if kind=='annotation' else None
                printed_label = typography or (label_owner and label_owner.print_typography)
                if (printed_label and kind == 'annotation' and item.properties.get('role') == 'panel_label'
                        and label_is_visible(self.current_figure(), item)):
                    flush()
                    self._insert_pdf_label(page, item, unit, label_fonts)
                    continue
                if kind == 'panel' and item.visible and item.internal_layout:
                    sources = self.internal_pdf_sources(item)
                    if sources:
                        flush()
                        for source_path, bounds, crop, _ in sources:
                            with pymupdf.open(source_path) as part:
                                show_pdf(part, bounds, crop)
                        pending.append(('composite_pdf',item))
                    else:
                        pending.append((kind,item))
                    continue
                panel_path = self._external_pdf_path(item) if kind == 'panel' and item.visible else None
                vector = None
                panel = self.project.get_panel(item.panel_uid) if kind == 'panel' and item.visible else None
                rect = self._panel_content_rect(self._reference_rect(item)) if panel is not None else None
                if panel_path is None and rect is not None and (typography or item.print_typography) and not item.chart_text_overrides:
                    if not self._plot_svg_text_overrides_for_ref(panel, item):
                        vector = self._plot_payload_bytes_for_ref(panel, item, 'pdf', rect.width(), rect.height(), dpi)
                if panel_path is None and vector is None:
                    pending.append((kind, item))
                    continue
                flush()
                with (pymupdf.open(panel_path) if panel_path is not None
                      else pymupdf.open(stream=vector, filetype='pdf')) as part:
                    source = part[0].rect
                    aspect = source.width / source.height
                    crop = self.visible_crop(item, aspect) if panel_path is not None else FULL_FRAME
                    box = self._fit_rect(rect, aspect * crop[2] / crop[3])
                    show_pdf(part, box, crop)
                if item.border:
                    pending.append(('decoration', item))
            flush()
            return document.tobytes(garbage=3, deflate=True)

    def _insert_pdf_label(self, page, annotation, unit, fonts):
        import pymupdf
        from matplotlib.font_manager import FontProperties, findfont

        obj = self.annotation_object(annotation)
        font_key = (obj.style.font_family, obj.style.bold, obj.style.italic)
        if font_key not in fonts:
            file = findfont(FontProperties(family=[font_key[0]], weight='bold' if font_key[1] else 'normal',
                                           style='italic' if font_key[2] else 'normal'))
            name = f'SFLabel{len(fonts)}'
            font = pymupdf.Font(fontfile=file)
            page.insert_font(fontname=name, fontfile=file)
            fonts[font_key] = name, font
        name, font = fonts[font_key]
        size = obj.style.font_size_pt
        x, y = annotation.x_mm * MM_TO_PX * unit, annotation.y_mm * MM_TO_PX * unit
        baseline = pymupdf.Point(x, y + size * font.ascender)
        origin = pymupdf.Point(x, y)
        morph = (origin, pymupdf.Matrix(-obj.rotation_deg)) if obj.rotation_deg else None
        _, background = self.label_appearance(annotation)
        if background:
            color = QColor(background)
            rect = pymupdf.Rect(x - 2 * unit, y - unit, x + font.text_length(obj.text, fontsize=size) + 2 * unit,
                                baseline.y - size * font.descender + unit)
            page.draw_rect(rect, color=None, fill=(color.redF(), color.greenF(), color.blueF()),
                           fill_opacity=color.alphaF(), morph=morph)
        color = QColor(obj.style.text_color)
        page.insert_text(baseline, obj.text, fontsize=size, fontname=name, color=(color.redF(), color.greenF(), color.blueF()),
                         morph=morph)

    def _export_raster(self, target: Path, dpi: int) -> None:
        width_mm, height_mm = self._export_page_size_mm()
        width_px = max(1, int(round(width_mm / MM_PER_INCH * dpi)))
        height_px = max(1, int(round(height_mm / MM_PER_INCH * dpi)))
        image = QImage(width_px, height_px, QImage.Format.Format_ARGB32)
        dots_per_meter = int(round(dpi / 0.0254))
        image.setDotsPerMeterX(dots_per_meter)
        image.setDotsPerMeterY(dots_per_meter)
        image.fill(QColor("white"))
        painter = QPainter(image)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.scale(self._export_painter_scale(dpi),self._export_painter_scale(dpi))
        self._paint_export(painter, dpi)
        painter.end()
        writer = QImageWriter(str(target))
        if target.suffix.lower() in {'.tif', '.tiff'}:
            writer.setCompression(1)
        if not writer.write(image):
            raise ValueError(f"Could not save Composer export: {writer.errorString()}")

    def export_preview(self, dpi, *, max_width=580, max_height=420):
        width, height = self._export_scene_size()
        scale = min(max_width / width, max_height / height)
        image = QImage(max(1, round(width * scale)), max(1, round(height * scale)), QImage.Format.Format_RGB32)
        painter = QPainter(image)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.scale(scale, scale)
        self._paint_export(painter, dpi)
        painter.end()
        return QPixmap.fromImage(image)

    def _paint_export(self, painter: QPainter, dpi: int) -> None:
        self._paint_export_background(painter)
        for kind, item in self._export_layers():
            if kind == 'panel':
                self._paint_panel_ref(painter, item, dpi)
            elif kind == 'connections':
                self._paint_inset_connections(painter)
            else:
                self._paint_annotation(painter, item)

    def _paint_export_background(self, painter):
        width_scene, height_scene = self._export_scene_size()
        painter.fillRect(QRectF(0, 0, width_scene, height_scene), QColor("white"))

    def _export_layers(self):
        figure = self.current_figure()
        panel_layers = [(ref.layer_index, "panel", ref) for ref in figure.panel_refs]
        annotation_layers = [(annotation.layer_index, "annotation", annotation) for annotation in figure.annotations]
        layers = [(kind, item) for _layer, kind, item in sorted(panel_layers + annotation_layers, key=lambda value: value[0])]
        if any(ref.visible and ref.inset_parent_uid for ref in figure.panel_refs):
            layers.append(('connections', None))
        return layers

    @staticmethod
    def _reference_rect(ref):
        return QRectF(ref.x_mm * MM_TO_PX, ref.y_mm * MM_TO_PX, ref.width_mm * MM_TO_PX, ref.height_mm * MM_TO_PX)

    def _external_pdf_path(self, ref):
        if ref.internal_layout:
            return None
        panel = self.project.get_panel(ref.panel_uid)
        source = self._external_source_path(panel) if isinstance(panel, ExternalImagePanel) else None
        return source if source is not None and source.suffix.lower() == '.pdf' and source.is_file() else None

    def _paint_panel_ref(self, painter: QPainter, ref: PanelReference, dpi: int) -> None:
        if not ref.visible or self.project is None:
            return
        panel = self.project.get_panel(ref.panel_uid)
        if panel is None:
            return
        rect = self._reference_rect(ref)
        if ref.internal_layout:
            self.paint_internal_panel(painter, ref, rect, dpi)
        elif isinstance(panel, ExternalImagePanel):
            self._paint_external_panel(painter, panel, rect, dpi, ref=ref)
        elif isinstance(panel, QPCRPanel):
            self._paint_qpcr_panel(painter, panel, rect, dpi, ref=ref)
        else:
            self._paint_raster_panel(painter, panel, rect, dpi)
        self._paint_panel_decoration(painter, ref)

    def _paint_panel_decoration(self, painter, ref):
        panel = self.project.get_panel(ref.panel_uid)
        rect = self._reference_rect(ref)
        if not ref.internal_layout:
            self.paint_image_marks(painter, ref, panel, rect)
        if ref.border:
            painter.save()
            painter.setPen(QPen(QColor(ref.border_color), ref.border_width_pt))
            painter.drawRect(rect)
            painter.restore()

    def paint_internal_panel(self, painter, ref, rect, dpi, *, skip_pdf=False, preview_sources=None):
        from ui.widgets.composer_panel_editor import panel_asset

        model = PanelLayout.from_dict(ref.internal_layout)
        styles = ref.print_typography or {}
        sources = {} if preview_sources is None else preview_sources

        def source(cell):
            key = cell.asset, cell.width_um, cell.strip
            if key not in sources:
                sources[key] = panel_asset(self,cell,MM_TO_PX,preview=preview_sources is not None)
            return sources[key]

        def paint_content(cell, bounds, crop):
            panel = self.project.get_panel(cell.asset)
            if panel is None or cell.lane >= 0:
                return False
            virtual = PanelReference(panel_uid=cell.asset, source_module=self._panel_source_module(panel),
                                     width_mm=bounds.width()/MM_TO_PX, height_mm=bounds.height()/MM_TO_PX,
                                     crop_rect=crop, print_typography=styles)
            vector = isinstance(panel, ExternalImagePanel) and panel.data.get('is_vector')
            source_path = self._external_source_path(panel) if isinstance(panel, ExternalImagePanel) else None
            if source_path is not None and source_path.is_file() and source_path.suffix.lower() == '.pdf':
                if not skip_pdf:
                    self._paint_flat_pdf(painter, source_path, bounds, None, dpi, cell=cell)
                return True
            if not vector and self._plot_payload_for_ref(panel, virtual) is None:
                return False
            if isinstance(panel, ExternalImagePanel):
                self._paint_external_panel(painter,panel,bounds,dpi,ref=virtual)
            elif isinstance(panel, QPCRPanel):
                self._paint_qpcr_panel(painter,panel,bounds,dpi,ref=virtual)
            else:
                rendered = self._plot_payload_bytes_for_ref(panel,virtual,'svg',bounds.width(),bounds.height(),dpi)
                if not rendered:
                    return False
                QSvgRenderer(QByteArray(rendered)).render(painter,bounds)
            return True

        painter.save()
        painter.translate(rect.topLeft())
        k=self.internal_scale(ref,model)
        painter.scale(k,k)
        paint_panel(painter,model,ref.base_w_mm*MM_TO_PX,MM_TO_PX,source,
                    frame=QRectF(0,0,rect.width()/k,rect.height()/k),paint_content=paint_content)
        painter.restore()

    @staticmethod
    def internal_scale(ref,model):
        # Contain taller labels on an unchanged page frame.
        height=panel_geometry(model,ref.base_w_mm*MM_TO_PX,MM_TO_PX)[3]
        return min(ref.panel_scale,ref.height_mm*MM_TO_PX/max(.001,height))

    @staticmethod
    def placed_cells(ref,model):
        scale=ComposerCanvas.internal_scale(ref,model)
        return {key:QRectF(*(v*scale for v in rect.getRect()))
                for key,rect in panel_geometry(model,ref.base_w_mm*MM_TO_PX,MM_TO_PX)[0].items()}

    def internal_pdf_sources(self, ref):
        if not ref.internal_layout:
            return []
        import pymupdf

        model = PanelLayout.from_dict(ref.internal_layout)
        frame = self._reference_rect(ref)
        rectangles = self.placed_cells(ref,model)
        result = []
        for (r,c), bounds in rectangles.items():
            cell = model.cells[r][c]
            panel = self.project.get_panel(cell.asset)
            if not isinstance(panel, ExternalImagePanel) or cell.lane >= 0:
                continue
            path = self._external_source_path(panel)
            if path is None or path.suffix.lower() != '.pdf' or not path.is_file():
                continue
            visible = bounds.translated(frame.topLeft()).intersected(frame)
            if visible.isEmpty():
                continue
            try:
                with pymupdf.open(path) as source:
                    original = source[0].rect
                    crop = cell_crop(cell,original.width,original.height,bounds,None)
            except (RuntimeError,OSError,ValueError,IndexError):
                continue
            if visible.size() != bounds.size():
                x, y, w, h = crop
                crop = (x + (visible.x() - frame.x() - bounds.x()) / bounds.width() * w,
                        y + (visible.y() - frame.y() - bounds.y()) / bounds.height() * h,
                        w * visible.width() / bounds.width(), h * visible.height() / bounds.height())
            result.append((path,visible,crop,(r,c)))
        return result

    def _paint_external_panel(
        self,
        painter: QPainter,
        panel: ExternalImagePanel,
        rect: QRectF,
        dpi: int,
        *,
        ref: PanelReference | None = None,
    ) -> None:
        plot_bytes = self._plot_payload_bytes_for_ref(
            panel,
            ref,
            "svg",
            max(1, int(rect.width())),
            max(1, int(rect.height())),
            dpi,
        )
        if plot_bytes:
            renderer = QSvgRenderer(QByteArray(plot_bytes))
            if renderer.isValid():
                if self._plot_payload_for_ref(panel, ref) is not None:
                    renderer.render(painter, self._panel_content_rect(rect))
                else:
                    self._paint_external_svg(painter, renderer, rect, ref)
            return
        source_path = self._external_source_path(panel)
        if source_path is None or not source_path.exists():
            return
        suffix = compound_suffix(source_path)
        if suffix == ".svg":
            renderer = QSvgRenderer(str(source_path))
            if renderer.isValid():
                self._paint_external_svg(painter, renderer, rect, ref)
            return
        if suffix == '.pdf':
            self._paint_flat_pdf(painter, source_path, rect, ref, dpi)
            return
        if suffix in COMPOSER_NATIVE_RASTER_SUFFIXES:
            pixmap = self._native_external_pixmap(panel, source_path, suffix)
            if pixmap is None or pixmap.isNull():
                return
            aspect = pixmap.width() / max(pixmap.height(), 1)
            crop = self.visible_crop(ref, aspect) if ref is not None else FULL_FRAME
            target_rect = self.image_target(rect, crop, aspect)
            source_rect = QRectF(crop[0] * pixmap.width(), crop[1] * pixmap.height(),
                                 crop[2] * pixmap.width(), crop[3] * pixmap.height())
            painter.drawPixmap(target_rect, pixmap, source_rect)
            return
        try:
            image = panel.render_preview(rect.width() / MM_TO_PX, rect.height() / MM_TO_PX, dpi=dpi)
        except (FileNotFoundError, ValueError):
            return
        if image.isNull():
            return
        painter.drawImage(self._panel_content_rect(rect), image)

    def _paint_external_svg(self, painter, renderer, rect, ref):
        source = renderer.viewBoxF()
        if source.isEmpty():
            return
        aspect = source.width() / source.height()
        crop = self.visible_crop(ref, aspect) if ref is not None else FULL_FRAME
        x, y, width, height = crop
        target = self.image_target(rect, crop, aspect)
        full = QRectF(target.x() - x * target.width() / width, target.y() - y * target.height() / height,
                      target.width() / width, target.height() / height)
        painter.save()
        if crop != FULL_FRAME:
            painter.setClipRect(target, Qt.ClipOperation.IntersectClip)
        renderer.render(painter, full)
        painter.restore()

    def _paint_flat_pdf(self, painter, source, rect, ref, dpi, *, cell=None):
        import pymupdf

        with pymupdf.open(source) as doc:
            page = doc[0]
            aspect = page.rect.width / page.rect.height
            if cell is None:
                crop = self.visible_crop(ref, aspect) if ref is not None else FULL_FRAME
                target = self.image_target(rect, crop, aspect)
            else:
                crop = cell_crop(cell, page.rect.width, page.rect.height, rect, None)
                target = rect
            x, y, width, height = crop
            clip = pymupdf.Rect(x * page.rect.width, y * page.rect.height,
                                (x + width) * page.rect.width, (y + height) * page.rect.height)
            scale = target.width() * self._export_painter_scale(dpi) / clip.width
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
            image = QImage.fromData(pixmap.tobytes('png'), 'PNG')
        painter.drawImage(target, image)

    def _paint_qpcr_panel(
        self,
        painter: QPainter,
        panel: QPCRPanel,
        rect: QRectF,
        dpi: int,
        *,
        ref: PanelReference | None = None,
    ) -> None:
        content_rect = self._panel_content_rect(rect)
        plot_bytes = self._plot_payload_bytes_for_ref(
            panel,
            ref,
            "svg",
            max(1, int(content_rect.width())),
            max(1, int(content_rect.height())),
            dpi,
        )
        if plot_bytes:
            renderer = QSvgRenderer(QByteArray(plot_bytes))
            if renderer.isValid():
                renderer.render(painter, content_rect)
            return
        try:
            source = panel.render_export(rect.width() / MM_TO_PX, rect.height() / MM_TO_PX, dpi=dpi, format="svg")
        except (NotImplementedError, ValueError):
            return
        if not isinstance(source, bytes):
            return
        renderer = QSvgRenderer(QByteArray(source))
        if renderer.isValid():
            renderer.render(painter, content_rect)

    def _paint_raster_panel(self, painter: QPainter, panel, rect: QRectF, dpi: int) -> None:
        content_rect = self._panel_content_rect(rect)
        try:
            image = panel.render_preview(rect.width() / MM_TO_PX, rect.height() / MM_TO_PX, dpi=dpi)
        except (FileNotFoundError, NotImplementedError, ValueError):
            return
        if image is None or image.isNull():
            return
        painter.drawImage(content_rect, image)

    def _paint_annotation(self, painter: QPainter, annotation: AnnotationObject) -> None:
        if not label_is_visible(self.current_figure(),annotation):
            return
        if annotation.type == "shape":
            self._paint_shape_annotation(painter, annotation)
            return
        if annotation.type != "text":
            return
        properties = annotation.properties
        painter.save()
        painter.translate(annotation.x_mm * MM_TO_PX, annotation.y_mm * MM_TO_PX)
        painter.rotate(float(properties.get("rotation_deg", 0.0)))
        obj = self.annotation_object(annotation)
        if properties.get('role')=='bracket':paint_bracket(painter,obj)
        _, background = self.label_appearance(annotation)
        owner = self.panel_reference(properties.get('panel_ref_uid'))
        printed_label = self.current_figure().global_style.get('print_typography') or (owner and owner.print_typography)
        plain_print = properties.get('print_size') and not properties.get('text') and '\n' not in obj.text
        if (properties.get('role') == 'panel_label' and printed_label) or plain_print:
            font = QFont(obj.style.font_family)
            font.setPixelSize(100)
            font.setBold(obj.style.bold)
            font.setItalic(obj.style.italic)
            scale = obj.style.font_size_pt / (100 * self._export_painter_scale(72))
            painter.scale(scale, scale)
            painter.setFont(font)
            metrics = QFontMetricsF(font, painter.device())
            if background:
                painter.fillRect(QRectF(-2 / scale, -1 / scale, metrics.horizontalAdvance(obj.text) + 4 / scale,
                                        metrics.height() + 2 / scale), QColor(background))
            painter.setPen(QColor(obj.style.text_color))
            painter.drawText(QPointF(0, metrics.ascent()), obj.text)
            painter.restore()
            return
        if background:
            document = SharedTextLayout.document_for(obj)
            painter.fillRect(self.label_background_rect(annotation, document), QColor(background))
        if properties.get('print_size'):
            from PyQt6.QtGui import QImage
            dpi=QImage(1,1,QImage.Format.Format_RGB32).logicalDpiY()
            logical_px=max(1,int(obj.style.font_size_pt*dpi/72+.5))
            factor=obj.style.font_size_pt/(logical_px*self._export_painter_scale(72))
            painter.scale(factor,factor)
            obj=replace(obj,width=obj.width/factor,height=obj.height/factor)
        SharedTextLayout.render(painter, obj)
        painter.restore()

    def annotation_object(self, annotation):
        obj = annotation_layout_object(annotation, MM_TO_PX)
        color, _ = self.label_appearance(annotation)
        if color:
            font = QFont(obj.style.font_family)
            font.setPointSizeF(obj.style.font_size_pt)
            font.setBold(obj.style.bold)
            metrics = QFontMetricsF(font)
            width = max(12.0, metrics.horizontalAdvance(obj.text) + 1.0)
            obj = replace(obj, style=replace(obj.style, text_color=color),
                          width=width, height=max(obj.height, metrics.height()))
        return obj

    def label_appearance(self, annotation):
        props = annotation.properties
        if props.get('role') != 'panel_label':
            return None, None
        color = props.get('color', '#111111')
        background = props.get('background', 'none')
        dark = False
        if color == 'auto' or background == 'auto':
            ref = next((ref for ref in self.current_figure().panel_refs
                        if ref.ref_uid == props.get('panel_ref_uid')), None)
            if ref is not None and ref.x_mm <= annotation.x_mm < ref.x_mm + ref.width_mm and (
                    ref.y_mm <= annotation.y_mm < ref.y_mm + ref.height_mm):
                if ref.panel_uid not in self._dark_assets:
                    asset = self.project.get_panel(ref.panel_uid)
                    thumbnail = self.panel_thumbnail(asset, 12, 12) if asset is not None else None
                    self._dark_assets[ref.panel_uid] = self._dark_thumbnail(thumbnail)
                dark = self._dark_assets[ref.panel_uid]
        if background == 'auto':
            background = 'light' if dark else 'none'
        if color == 'auto':
            color = '#ffffff' if background == 'dark' or (background == 'none' and dark) else '#111111'
        return color, {'light': '#f5ffffff', 'dark': '#e6222020'}.get(background)

    @staticmethod
    def _dark_thumbnail(thumbnail):
        if thumbnail is None:
            return False
        image = thumbnail.toImage().convertToFormat(QImage.Format.Format_Grayscale8)
        samples = [image.pixelColor(x, y).red() for y in range(image.height()) for x in range(image.width())]
        return bool(samples) and sum(level < 128 for level in samples) > len(samples) / 2

    @staticmethod
    def label_background_rect(annotation, document):
        width = float(annotation.properties.get('width_mm', 8)) * MM_TO_PX
        bounds = document.size()
        return QRectF(-2, -1, min(width, document.idealWidth()) + 4, bounds.height() + 2)

    def _paint_shape_annotation(self, painter: QPainter, annotation: AnnotationObject) -> None:
        painter.save()
        try:
            painter.translate(annotation.x_mm * MM_TO_PX, annotation.y_mm * MM_TO_PX)
            painter.rotate(float(annotation.properties.get("rotation_deg", 0.0)))
            item = SharedShapeItem(annotation_layout_object(annotation, MM_TO_PX))
            painter.setOpacity(painter.opacity() * item.opacity())
            item.paint(painter, None)
        finally:
            painter.restore()

    def _panel_content_rect(self, rect: QRectF) -> QRectF:
        if self.project is not None and 'label_preset' in self.current_figure().canvas:
            return QRectF(rect)
        return QRectF(rect.x() + 4.0, rect.y() + 12.0, max(1.0, rect.width() - 8.0), max(1.0, rect.height() - 16.0))

    def _draw_text_path(self, painter: QPainter, pos: QPointF, text: str, font: QFont, color: QColor) -> None:
        path = QPainterPath()
        path.addText(pos, font, text)
        painter.fillPath(path, color)

    def _fit_rect(self, rect: QRectF, aspect: float) -> QRectF:
        if aspect <= 0:
            return rect
        rect_aspect = rect.width() / rect.height() if rect.height() else aspect
        if rect_aspect > aspect:
            width = rect.height() * aspect
            return QRectF(rect.x() + (rect.width() - width) / 2, rect.y(), width, rect.height())
        height = rect.width() / aspect
        return QRectF(rect.x(), rect.y() + (rect.height() - height) / 2, rect.width(), height)

    def _external_source_path(self, panel: ExternalImagePanel) -> Path | None:
        image_path = panel.data.get("image_path") or getattr(panel, "raw_source_path", None)
        if image_path:
            return Path(str(image_path))
        return None

    def _panel_source_module(self, panel) -> str:
        if isinstance(panel, ExternalImagePanel):
            return panel.normalized_source_module()
        return str(getattr(panel, "source_module", "") or getattr(panel, "panel_type", "unknown"))

    def _panel_source_metadata(self, panel) -> dict:
        if isinstance(panel, ExternalImagePanel):
            return panel.normalized_source_metadata()
        return {
            "source_module": str(getattr(panel, "source_module", "") or getattr(panel, "panel_type", "unknown")),
            "source_panel_uuid": str(getattr(panel, "panel_uuid", "")),
        }

    def _external_panel_is_stale(self, panel: ExternalImagePanel, source_panel, source_path: Path | None) -> bool:
        if source_path is None or not source_path.exists():
            return False
        expected_hash = str(panel.data.get("source_context_hash", "")).strip()
        if not expected_hash:
            return False
        current_hash = self._source_panel_context_hash(panel, source_panel)
        if current_hash:
            return current_hash != expected_hash
        source_modified = self._parse_utc_timestamp(str(getattr(source_panel, "modified_at", "")))
        if source_modified is None:
            return False
        asset_modified = datetime.fromtimestamp(source_path.stat().st_mtime, UTC)
        return source_modified > asset_modified

    def _source_panel_context_hash(self, panel: ExternalImagePanel, source_panel) -> str:
        if panel.data.get('single_result'):
            from ui.layout_adapters.chart_adapter import result_context_hash
            from core.chart_payload import layout_export_item_from_panel
            item=layout_export_item_from_panel(panel)
            if item is None:return ''
            try:return result_context_hash(source_panel,item)
            except (KeyError,ValueError,TypeError,AttributeError):return ''
        candidates = [
            panel.data.get("source_module", ""),
            panel.data.get("source_record_namespace", ""),
            getattr(source_panel, "source_module", ""),
            getattr(source_panel, "panel_type", ""),
        ]
        seen: set[str] = set()
        for candidate in candidates:
            key = str(candidate or "").strip()
            if not key or key in seen:
                continue
            seen.add(key)
            calculator = self._source_context_hash_calculator(key)
            if calculator is None:
                continue
            try:
                return str(calculator(source_panel)).strip()
            except Exception:
                return ""
        return ""

    def _source_context_hash_calculator(self, source_key: str):
        key = source_key.strip().lower()
        if key == "wb_export_item" or key.startswith("wb_") or key == "wb":
            from ui.layout_adapters.wb_layout_adapter import layout_context_hash

            return layout_context_hash
        if key in {"ihc", "ihc_layout", "ihc_overlay", "ihc_statistics"} or key.startswith("ihc_"):
            from ui.layout_adapters.ihc_layout_adapter import layout_context_hash

            return layout_context_hash
        if key in {"brightfield", "brightfield_layout", "brightfield_overlay", "brightfield_statistics"} or key.startswith("brightfield_"):
            from ui.layout_adapters.brightfield_layout_adapter import layout_context_hash

            return layout_context_hash
        if key in {"qpcr", "qpcr_layout", "qpcr_plot"} or key.startswith("qpcr_"):
            from ui.layout_adapters.qpcr_layout_adapter import layout_context_hash

            return layout_context_hash
        if key in {"fluorescence", "fluorescence_layout", "fluorescence_layout_plot", "fluorescence_plot"} or key.startswith("fluorescence_"):
            from ui.layout_adapters.fluorescence_layout_adapter import layout_context_hash

            return layout_context_hash
        return None

    def _parse_utc_timestamp(self, value: str) -> datetime | None:
        text = str(value).strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)

    def _source_pixel_size(self, path: Path) -> tuple[int, int]:
        suffix = path.suffix.lower()
        try:
            if suffix in {".tif", ".tiff"}:
                import tifffile

                with tifffile.TiffFile(path) as tif:
                    series = tif.series[0]
                    if 'X' in series.axes and 'Y' in series.axes:
                        return int(series.shape[series.axes.index('X')]), int(series.shape[series.axes.index('Y')])
                    return int(tif.pages[0].imagewidth), int(tif.pages[0].imagelength)
            from PIL import Image

            Image.MAX_IMAGE_PIXELS = None
            with Image.open(path) as image:
                return int(image.width), int(image.height)
        except Exception:
            return 0, 0

    def _export_source_qimage(self, path: Path, width: int, height: int) -> QImage | None:
        suffix = path.suffix.lower()
        if suffix in {".tif", ".tiff"}:
            pixmap = self._tiff_preview_pixmap(path, width, height)
            return pixmap.toImage() if pixmap is not None and not pixmap.isNull() else None
        pixmap = self._pillow_preview_pixmap(path, width, height)
        return pixmap.toImage() if pixmap is not None and not pixmap.isNull() else None

    def _record_export(self, target: Path, dpi: int, *, figure: ComposerFigure | None = None) -> None:
        if self.project is None:
            return
        figure = figure if figure is not None else self.current_figure()
        record = {
            "timestamp": utc_now_iso(),
            "path": str(target),
            "format": target.suffix.lower().lstrip("."),
            "dpi": int(dpi),
        }
        figure.export_settings["last_export"] = record
        figure.export_settings.setdefault("history", []).append(record)
        figure.append_audit("export_composer_figure", f"{target.name}; {dpi}dpi")
        self.project.append_audit("export_composer_figure", target.name)

    def export_source_data_package(self, figure_path: str | Path, *, audit: bool = True) -> Path:
        if self.project is None:
            raise RuntimeError("ComposerCanvas has no project.")
        target = Path(figure_path)
        figure = self.current_figure()
        source_dir = target.with_name(f"{target.stem}_source")
        external_dir = source_dir / "external_source_files"
        external_dir.mkdir(parents=True, exist_ok=True)
        (source_dir / f"{target.stem}_composer.json").write_text(json.dumps(figure.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        panel_payloads = []
        source_metadata_payloads = []
        placements = [(ref,uid) for ref in figure.panel_refs for uid in
                      (sorted(PanelLayout.from_dict(ref.internal_layout).assets()) if ref.internal_layout else [ref.panel_uid])]
        for ref,source_uid in placements:
            panel = self.project.get_panel(source_uid)
            if panel is None:
                continue
            panel_payloads.append(panel.to_dict())
            source_metadata_payload = {
                "ref_uid": ref.ref_uid,
                "panel_uid": source_uid,
                "panel_id": panel.panel_id,
                "source_module": self._panel_source_module(panel),
                "source_metadata": self._panel_source_metadata(panel),
            }
            if isinstance(panel, ExternalImagePanel):
                source_path = self._external_source_path(panel)
                if source_path and source_path.exists():
                    panel_external_dir = external_dir / panel.panel_uuid
                    panel_external_dir.mkdir(parents=True, exist_ok=True)
                    copied_path = panel_external_dir / source_path.name
                    copy2(source_path, copied_path)
                    legacy_path = external_dir / source_path.name
                    if not legacy_path.exists():
                        copy2(source_path, legacy_path)
                    source_metadata_payload["copied_source_path"] = copied_path.relative_to(source_dir).as_posix()
            source_metadata_payloads.append(source_metadata_payload)
        (source_dir / f"{target.stem}_panels.json").write_text(json.dumps(panel_payloads, ensure_ascii=False, indent=2), encoding="utf-8")
        (source_dir / f"{target.stem}_source_metadata.json").write_text(json.dumps(source_metadata_payloads, ensure_ascii=False, indent=2), encoding="utf-8")
        audit_lines = [json.dumps(entry.to_dict(), ensure_ascii=False, sort_keys=True) for entry in figure.audit_log]
        audit_lines.extend(json.dumps(entry.to_dict(), ensure_ascii=False, sort_keys=True) for entry in self.project.audit_log)
        (source_dir / f"{target.stem}_audit.log").write_text("\n".join(audit_lines) + ("\n" if audit_lines else ""), encoding="utf-8")
        (source_dir / f"{target.stem}_preflight.json").write_text(json.dumps(figure.export_settings.get("last_preflight", {}), ensure_ascii=False, indent=2), encoding="utf-8")
        if audit:
            figure.append_audit("export_source_data_package", source_dir.name)
        return source_dir
