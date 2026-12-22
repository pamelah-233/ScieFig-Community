from __future__ import annotations

from dataclasses import replace

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent, QPainter, QPixmap
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QWidget

from core.image_browser import ScaleBarState, draw_scale_bar, scale_bar_layout
from ui.widgets.preview_canvas import PreviewCanvas, SelectableImageLabel, draw_preview_split_divider
from ui.widgets.image_navigation import ImageNavigationButton
from core.utils.i18n import bind_i18n, tr


class ImageBrowserScaleBarLabel(SelectableImageLabel):
    """Image Browser-only image label with a draggable scale-bar overlay."""

    scale_bar_moved = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.scale_bar_state = ScaleBarState()
        self._scale_bar_dragging = False
        self._scale_bar_drag_start_pos: QPoint | None = None
        self._scale_bar_drag_start_state: ScaleBarState | None = None
        self.color_pixmap: QPixmap | None = None
        self.color_view = "split"
        self.result_text_key = "color_corrected"
        self.color_divider = 0.5
        self._color_dragging = False

    def set_scale_bar_state(self, state: ScaleBarState) -> None:
        self.scale_bar_state = replace(state)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        self._paint_color_preview()
        if not self.scale_bar_state.visible or self.pixmap() is None or self.pixmap().isNull() or self._source_size.isEmpty():
            return
        target = QRectF(self._pixmap_rect())
        painter = QPainter(self)
        painter.setClipRect(target)
        draw_scale_bar(painter, target, self._source_size, self.scale_bar_state)
        painter.end()

    def _paint_color_preview(self) -> None:
        if self.color_pixmap is None or self.color_view == "original":
            return
        target = QRectF(self._pixmap_rect())
        if target.isEmpty():
            return
        split = target.left() + self.color_divider * target.width()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.color_view == "split":
            painter.setClipRect(QRectF(split, target.top(), target.right() - split, target.height()))
        painter.drawPixmap(target, self.color_pixmap, QRectF(self.color_pixmap.rect()))
        if self.color_view == "split":
            painter.setClipping(False)
            draw_preview_split_divider(painter, target, split, tr('color_original'), tr(self.result_text_key))
        painter.end()

    def _move_color_divider(self, event: QMouseEvent) -> None:
        rect = self._pixmap_rect()
        self.color_divider = min(0.97, max(0.03, (event.position().x() - rect.left()) / max(1, rect.width())))
        self.update()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (self.color_pixmap is not None and self.color_view == "split"
                and event.button() == Qt.MouseButton.LeftButton):
            point = event.position().toPoint()
            rect = self._pixmap_rect()
            if rect.contains(point) and abs(point.x() - (rect.left() + self.color_divider * rect.width())) <= 14:
                self._color_dragging = True
                self._move_color_divider(event)
                return
        if not self.line_selection_enabled and event.button() == Qt.MouseButton.LeftButton and self._start_scale_bar_drag(event.position().toPoint()):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._color_dragging:
            self._move_color_divider(event)
            return
        if self._scale_bar_dragging:
            self._update_scale_bar_drag(event.position().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._color_dragging:
            self._color_dragging = False
            self._move_color_divider(event)
            return
        if self._scale_bar_dragging and event.button() == Qt.MouseButton.LeftButton:
            self._update_scale_bar_drag(event.position().toPoint())
            self._scale_bar_dragging = False
            self._scale_bar_drag_start_pos = None
            self._scale_bar_drag_start_state = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _start_scale_bar_drag(self, point: QPoint) -> bool:
        if not self.scale_bar_state.visible or self.pixmap() is None or self.pixmap().isNull() or self._source_size.isEmpty():
            return False
        target = QRectF(self._pixmap_rect())
        try:
            layout = scale_bar_layout(target, self._source_size, self.scale_bar_state)
        except ValueError:
            return False
        if not layout.bounds.contains(QPointF(point)):
            return False
        mapped = self._map_label_point_to_source(point)
        if mapped is None:
            return False
        source_target = QRectF(0.0, 0.0, float(self._source_size.width()), float(self._source_size.height()))
        source_layout = scale_bar_layout(source_target, self._source_size, self.scale_bar_state)
        self._scale_bar_dragging = True
        self._scale_bar_drag_start_pos = mapped
        self._scale_bar_drag_start_state = replace(
            self.scale_bar_state,
            # ``source_layout`` is already expressed in native pixels.  Do
            # not divide its center by the display scale a second time: that
            # would make the drag origin drift whenever the image is fitted or
            # zoomed.
            center_x_px=float(source_layout.line_rect.center().x() - source_target.left()),
            line_y_px=float(source_layout.line_rect.center().y() - source_target.top()),
        )
        return True

    def _update_scale_bar_drag(self, point: QPoint) -> None:
        if not self._scale_bar_dragging or self._scale_bar_drag_start_pos is None or self._scale_bar_drag_start_state is None:
            return
        mapped = self._map_label_point_to_source(self._clamp_to_pixmap(point))
        if mapped is None:
            return
        start_pos = self._scale_bar_drag_start_pos
        candidate = replace(
            self._scale_bar_drag_start_state,
            center_x_px=float(self._scale_bar_drag_start_state.center_x_px + mapped.x() - start_pos.x()),
            line_y_px=float(self._scale_bar_drag_start_state.line_y_px + mapped.y() - start_pos.y()),
        )
        target = QRectF(0.0, 0.0, float(self._source_size.width()), float(self._source_size.height()))
        layout = scale_bar_layout(target, self._source_size, candidate)
        candidate.center_x_px = float(layout.line_rect.center().x())
        candidate.line_y_px = float(layout.line_rect.center().y())
        self.set_scale_bar_state(candidate)
        self.scale_bar_moved.emit(replace(candidate))

    def _clamp_to_pixmap(self, point: QPoint) -> QPoint:
        rect = self._pixmap_rect()
        if rect.isEmpty():
            return point
        return QPoint(
            min(max(point.x(), rect.left()), rect.right()),
            min(max(point.y(), rect.top()), rect.bottom()),
        )


class ImageBrowserCanvas(PreviewCanvas):
    """PreviewCanvas variant that owns the Image Browser scale-bar label."""

    scale_bar_moved = pyqtSignal(object)
    previous_requested = pyqtSignal()
    next_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        self.scale_bar_state = ScaleBarState()
        super().__init__(parent)
        viewport=self.scroll_area.viewport()
        self._navigation_viewport=viewport
        self.previous_button=ImageNavigationButton(-1,viewport)
        self.next_button=ImageNavigationButton(1,viewport)
        self.previous_button.setObjectName('ImageBrowserPrevious')
        self.next_button.setObjectName('ImageBrowserNext')
        self.previous_button.clicked.connect(lambda:self.previous_requested.emit())
        self.next_button.clicked.connect(lambda:self.next_requested.emit())
        self._navigation_visible=False
        self._color_view = "split"
        self._color_result_key = "color_corrected"
        self.color_tools = QWidget()
        compare_layout = QHBoxLayout(self.color_tools)
        compare_layout.setContentsMargins(0, 0, 0, 0)
        compare_layout.addStretch(1)
        self.color_buttons = QButtonGroup(self.color_tools)
        for mode, key in (("original", "color_original"), ("corrected", "color_corrected"), ("split", "color_split")):
            button = bind_i18n(QPushButton(), key)
            button.setObjectName("ImageBrowserColorView_" + mode)
            button.setCheckable(True)
            button.setChecked(mode == self._color_view)
            button.clicked.connect(lambda _checked, value=mode: self._set_color_view(value))
            if mode == "corrected":
                self.color_result_button = button
            self.color_buttons.addButton(button)
            compare_layout.addWidget(button)
        self.layout().insertWidget(1, self.color_tools)
        self.color_tools.hide()
        from ui.widgets.whole_slide_view import WholeSlideView

        self.whole_slide = WholeSlideView()
        self.layout().addWidget(self.whole_slide, 1)
        self.whole_slide.hide()
        self.set_color_preview(None)
        viewport.installEventFilter(self)
        self.whole_slide.viewport.installEventFilter(self)
        self.set_navigation_state(False,False,visible=False)
        self.retranslate()

    def set_color_tools_visible(self, visible, *, focus=False):
        self._color_result_key = "focus_corrected" if focus else "color_corrected"
        bind_i18n(self.color_result_button, self._color_result_key)
        self.color_tools.setVisible(visible)

    def show_slide(self, active, source=None, overview=None):
        self.whole_slide.set_slide(source, overview)
        self.whole_slide.setVisible(active)
        self.scroll_area.setVisible(not active)
        self.zoom_controls.setVisible(not active)
        viewport = self.whole_slide.viewport if active else self.scroll_area.viewport()
        if viewport is not self._navigation_viewport:
            self._navigation_viewport = viewport
            self.previous_button.setParent(viewport)
            self.next_button.setParent(viewport)
            self._update_navigation_buttons()

    def set_color_preview(self, pixmap):
        self.color_tools.setEnabled(pixmap is not None)
        if isinstance(self.image_label, ImageBrowserScaleBarLabel):
            self.image_label.color_pixmap = pixmap
            self.image_label.result_text_key = self._color_result_key
            self.image_label.color_view = self._color_view
            self.image_label.update()

    def _set_color_view(self, mode):
        self._color_view = mode
        if isinstance(self.image_label, ImageBrowserScaleBarLabel):
            self.image_label.color_view = mode
            self.image_label.update()

    def set_navigation_state(self, previous, next_, *, visible=True):
        self._navigation_visible = bool(visible)
        self.previous_button.setEnabled(bool(previous))
        self.next_button.setEnabled(bool(next_))
        self._update_navigation_buttons()

    def _update_navigation_buttons(self):
        drawing = self.image_label is not None and self.image_label.line_selection_enabled
        for button in (self.previous_button, self.next_button):
            button.setVisible(self._navigation_visible and not drawing)
            button.raise_()
        self._position_navigation()

    def _position_navigation(self):
        viewport = self._navigation_viewport
        y = max(0, (viewport.height() - self.previous_button.height()) // 2)
        self.previous_button.move(10, y)
        self.next_button.move(max(10, viewport.width() - self.next_button.width() - 10), y)

    def eventFilter(self, watched, event):
        if watched is self._navigation_viewport and event.type() == QEvent.Type.Resize:
            self._position_navigation()
        # The slide owns its wheel and drag handling. Only observe its size.
        if watched is self._navigation_viewport and watched is not self.scroll_area.viewport():
            return False
        
        return super().eventFilter(watched, event)

    def set_line_selection_enabled(self, enabled):
        super().set_line_selection_enabled(enabled)
        if self.image_label is not None:
            self.image_label.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)
        self._update_navigation_buttons()

    def retranslate(self):
        super().retranslate()
        if not hasattr(self,'previous_button'):return
        self.whole_slide.retranslate()
        for button,key in ((self.previous_button,'viewer_previous_image'),(self.next_button,'viewer_next_image')):
            button.setToolTip(tr(key));button.setAccessibleName(tr(key))

    def _make_image_label(self) -> SelectableImageLabel:
        label = ImageBrowserScaleBarLabel()
        label.set_scale_bar_state(self.scale_bar_state)
        label.scale_bar_moved.connect(self._on_scale_bar_moved)
        return label

    def set_scale_bar_state(self, state: ScaleBarState) -> None:
        self.scale_bar_state = replace(state)
        if isinstance(self.image_label, ImageBrowserScaleBarLabel):
            self.image_label.set_scale_bar_state(self.scale_bar_state)

    def _on_scale_bar_moved(self, state: ScaleBarState) -> None:
        self.scale_bar_state = replace(state)
        self.scale_bar_moved.emit(replace(self.scale_bar_state))
