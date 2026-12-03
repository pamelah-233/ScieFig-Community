"""Whole-slide navigation in level-zero pixel coordinates."""
from math import ceil, floor, log10

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.image_analysis.whole_slide import (
    NEUTRAL_SLIDE_TONE, NEUTRAL_WHITE, REFERENCE_FIELD_NUMBER, crop_bounds, crop_scale_parameters,
)
from core.image_browser import ScaleBarState, draw_scale_bar
from core.utils.i18n import bind_i18n, tr


class _SlideViewport(QWidget):
    frame_requested = pyqtSignal(object, object)
    selection_changed = pyqtSignal(object)
    white_point_picked = pyqtSignal(int, int)

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.source = None
        self._overview = QPixmap()
        self._frame = None
        self._requested = None
        self._loading = False
        self._zoom = 1.0
        self._center = QPointF()
        self._fitted = True
        self._crop_start = None
        self._last = None
        self._crop_hover = None
        self.selecting = False
        self.crop_preset = None
        self.picking_white = False
        self.selection = None
        self.regions = ()
        self.tone = NEUTRAL_SLIDE_TONE
        self.white = NEUTRAL_WHITE
        self.comparison = 'after'
        self.split = .5
        self._timer = QTimer(self, singleShot=True, interval=38)
        self._timer.timeout.connect(self._request_frame)

    def set_source(self, source, overview=None):
        self._timer.stop()
        self.source = source
        self._overview = QPixmap.fromImage(overview) if overview is not None else QPixmap()
        self._frame = None
        self._requested = None
        self._crop_start = self._last = None
        self.selection = None
        self.regions = ()
        self.selection_changed.emit(None)
        self.fit()
        self.update()

    def _fit_zoom(self):
        _, _, width, height = self.source.bounds
        return min(max(1, self.width() - 28) / width, max(1, self.height() - 28) / height, 1.0)

    def fit(self):
        if self.source is None:
            return
        self._fitted = True
        x, y, width, height = self.source.bounds
        self._center = QPointF(x + width / 2, y + height / 2)
        self._zoom = self._fit_zoom()
        self._update_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fitted:
            self.fit()
        else:
            self._update_view()

    def _origin(self):
        return QPointF(self.width() / 2, self.height() / 2) - self._center * self._zoom

    def _screen_rect(self, x, y, width, height):
        origin = self._origin()
        return QRectF(origin.x() + x * self._zoom, origin.y() + y * self._zoom,
                      width * self._zoom, height * self._zoom)

    def _slide_point(self, point):
        return (point - self._origin()) / self._zoom

    def _visible_bounds(self):
        left = self._slide_point(QPointF())
        right = self._slide_point(QPointF(self.width(), self.height()))
        x0, y0 = max(0, floor(left.x())), max(0, floor(left.y()))
        x1, y1 = min(self.source.width, ceil(right.x())), min(self.source.height, ceil(right.y()))
        return x0, y0, max(x1 - x0, 0), max(y1 - y0, 0)

    def _update_view(self):
        if self.source is not None:
            self.update()
            self._timer.start()

    def _request_frame(self):
        if self.source is None or self._loading:
            return
        bounds = self._visible_bounds()
        if not (bounds[2] and bounds[3]):
            return
        request = self.source.viewport_request(bounds, 1 / (self._zoom * self.devicePixelRatioF()))
        if request is None or (request, self.tone, self.white) == self._requested:
            return
        self._requested = request, self.tone, self.white
        self._loading = True
        self.frame_requested.emit(self.source, request)

    def accept_frame(self, source=None, request=None, image=None, adjusted=None):
        self._loading = False
        if source is self.source and image is not None:
            self._frame = request, QPixmap.fromImage(image), QPixmap.fromImage(adjusted) if adjusted is not None else None
            self.update()
        if self.source is not None:
            self._timer.start()

    def set_tone(self, tone, comparison, split, white=NEUTRAL_WHITE):
        self.tone, self.comparison, self.split, self.white = tone, comparison, split, white
        self._update_view()

    def zoom_to(self, value, anchor=None):
        if self.source is None:
            return
        anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        sample = self._slide_point(anchor)
        self._zoom = min(4.0, max(self._fit_zoom() / 2, value))
        self._center = sample - (anchor - QPointF(self.width() / 2, self.height() / 2)) / self._zoom
        self._fitted = False
        self._clamp_center()
        self._update_view()

    def _clamp_center(self):
        self._center.setX(min(self.source.width, max(0, self._center.x())))
        self._center.setY(min(self.source.height, max(0, self._center.y())))

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if self.source is None or not delta:
            return super().wheelEvent(event)
        self.zoom_to(self._zoom * 1.25 ** max(-5, min(5, delta / 120)), event.position())
        event.accept()

    def _map_rect(self):
        source = self.source
        scale = min(150 / source.width, 112 / source.height)
        width, height = source.width * scale, source.height * scale
        return QRectF(self.width() - width - 14, self.height() - height - 14, width, height)

    def set_selecting(self, enabled):
        self.selecting = enabled
        self._crop_start = self._last = None
        self._crop_hover = None
        self.setCursor(Qt.CursorShape.CrossCursor if enabled or self.picking_white else Qt.CursorShape.OpenHandCursor)
        self.update()

    def set_white_picking(self, enabled):
        self.picking_white = enabled
        self.set_selecting(self.selecting)

    def _crop_for_gesture(self, position):
        last = self._slide_point(position)
        first = self._crop_start if self._crop_start is not None else last
        return crop_bounds((first.x(), first.y()), (last.x(), last.y()), self.source.width, self.source.height,
                           self.crop_preset)

    def mousePressEvent(self, event):
        if self.source is None or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        position = event.position()
        if self.picking_white:
            point = self._slide_point(position)
            if 0 <= point.x() < self.source.width and 0 <= point.y() < self.source.height:
                self.white_point_picked.emit(int(point.x()), int(point.y()))
            return
        mini = self._map_rect()
        if not self.selecting and mini.contains(position):
            self._center = QPointF((position.x() - mini.x()) * self.source.width / mini.width(),
                                   (position.y() - mini.y()) * self.source.height / mini.height())
            self._fitted = False
            self._update_view()
            return
        self._last = position
        if self.selecting:
            self._crop_start = self._slide_point(position)
        else:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._last is None:
            if self.source is not None and self.selecting and self.crop_preset and self.crop_preset[0] == 'pixels':
                point = event.position()
                native = self._slide_point(point)
                inside = 0 <= native.x() < self.source.width and 0 <= native.y() < self.source.height
                self._crop_hover = point if inside and not self._map_rect().contains(point) else None
                self.update()
            return super().mouseMoveEvent(event)
        position = event.position()
        if not self.selecting:
            self._center -= (position - self._last) / self._zoom
            self._fitted = False
            self._clamp_center()
            self._update_view()
        self._last = position
        self.update()

    def leaveEvent(self, event):
        if self._crop_hover is not None:
            self._crop_hover = None
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._last is None or event.button() != Qt.MouseButton.LeftButton:
            return super().mouseReleaseEvent(event)
        if self.selecting:
            self.selection = self._crop_for_gesture(event.position())
            self.selection_changed.emit(self.selection)
        self.set_selecting(self.selecting)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#171717'))
        if self.source is None:
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        source = self.source
        slide = self._screen_rect(0, 0, source.width, source.height)
        exposed = slide.intersected(QRectF(self.rect()))
        if not self._overview.isNull() and not exposed.isEmpty():
            sx, sy = self._overview.width() / slide.width(), self._overview.height() / slide.height()
            area = QRectF((exposed.x() - slide.x()) * sx, (exposed.y() - slide.y()) * sy,
                          exposed.width() * sx, exposed.height() * sy)
            painter.drawPixmap(exposed, self._overview, area)
        if self._frame is not None:
            (left, top, level, width, height), pixels, adjusted = self._frame
            factor = source.downsamples[level]
            painter.save()
            painter.setClipRect(slide)
            target = self._screen_rect(left, top, width * factor, height * factor)
            if adjusted is not None and self.comparison == 'after':
                pixels = adjusted
            painter.drawPixmap(target, pixels, QRectF(pixels.rect()))
            if adjusted is not None and self.comparison == 'split':
                x = self.width() * self.split
                painter.setClipRect(QRectF(x, 0, self.width() - x, self.height()), Qt.ClipOperation.IntersectClip)
                painter.drawPixmap(target, adjusted, QRectF(adjusted.rect()))
            painter.restore()
        if self.comparison == 'split':
            x = self.width() * self.split
            painter.setPen(QPen(QColor('#fff0df'), 2))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        active_bounds = self.selection
        if self._crop_start is not None:
            active_bounds = self._crop_for_gesture(self._last)
        elif self.selecting and self._crop_hover is not None:
            active_bounds = self._crop_for_gesture(self._crop_hover)
        selection = self._screen_rect(*active_bounds) if active_bounds else QRectF()
        painter.setPen(QPen(QColor('#ffbd9c'), 1))
        for number, bounds in self.regions:
            region = self._screen_rect(*bounds)
            painter.drawRect(region)
            painter.drawText(region.topLeft() + QPointF(3, 13), str(number))
        if not selection.isEmpty():
            painter.fillRect(selection, QColor(255, 189, 156, 32))
            painter.drawRect(selection)
            mpp = source.mpp_x or source.mpp_y
            if mpp and selection.width() >= 55 and selection.height() >= 26:
                width, height = active_bounds[2:]
                state = ScaleBarState(**crop_scale_parameters(width, height, mpp))
                state.font_size_px = max(state.font_size_px, 9 / self._zoom)
                state.line_thickness_px = max(state.line_thickness_px, 2 / self._zoom)
                state.line_y_px = min(state.line_y_px, height - 5 / self._zoom)
                state.text_color = state.line_color = '#fff2d9'
                draw_scale_bar(painter, selection, QSize(width, height), state)
            elif mpp and selection.width() >= 8 and selection.height() >= 8:
                width, height = active_bounds[2:]
                anchor = crop_scale_parameters(width, height, mpp)
                x = selection.left() + anchor['center_x_px'] * self._zoom
                y = selection.top() + anchor['line_y_px'] * self._zoom
                half = anchor['length_um'] / mpp * self._zoom / 2
                painter.setPen(QPen(QColor('#fff2d9'), 1.5))
                painter.drawLine(QPointF(x - half, y), QPointF(x + half, y))
        mini = self._map_rect()
        painter.drawPixmap(mini, self._overview, QRectF(self._overview.rect()))
        painter.drawRect(mini)
        x, y, width, height = self._visible_bounds()
        painter.drawRect(QRectF(mini.x() + x * mini.width() / source.width,
                                mini.y() + y * mini.height() / source.height,
                                width * mini.width() / source.width, height * mini.height() / source.height))
        if source.mpp_x:
            self._draw_scale(painter, source.mpp_x / self._zoom)
        visible_selection = selection.intersected(QRectF(self.rect()))
        if not visible_selection.isEmpty():
            self._draw_field_label(painter, visible_selection, active_bounds[2])

    def _field_label(self, width_px):
        if self.source.mpp_x is None:
            return tr('viewer_slide_field_uncalibrated')
        width_um = width_px * self.source.mpp_x
        width_mm = width_um / 1000
        value = REFERENCE_FIELD_NUMBER / width_mm
        magnification = f'{value:.1f}'.removesuffix('.0') if value >= 1 else f'{value:.2g}'
        width = f'{width_mm:.3g} mm' if width_mm >= 1 else f'{width_um:.3g} µm'
        return tr('viewer_slide_field_reference').format(magnification=magnification, width=width,
                                                        field_number=REFERENCE_FIELD_NUMBER)

    def _draw_field_label(self, painter, selection, width_px):
        text = self._field_label(width_px)
        metrics = painter.fontMetrics()
        available = self.rect().adjusted(4, 4, -4, -4)
        height = metrics.height() + 6
        if available.width() < 16 or available.height() < height:
            return
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, available.width() - 12)
        width = metrics.horizontalAdvance(text) + 12
        x = max(available.left(), min(selection.x(), available.right() - width + 1))
        y = selection.top() - height - 4
        if y < available.top():
            y = selection.top() + 4
        y = min(y, available.bottom() - height + 1)
        badge = QRectF(x, y, width, height)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(37, 28, 22, 235))
        painter.setPen(QPen(QColor('#9f7458'), 1))
        painter.drawRoundedRect(badge, 4, 4)
        painter.setPen(QColor('#fff2d9'))
        painter.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), text)
        painter.restore()

    def _draw_scale(self, painter, um_per_screen_pixel):
        approximate = 100 * um_per_screen_pixel
        power = 10 ** floor(log10(approximate))
        length = max(unit * power for unit in (0.5, 1, 2, 5) if unit * power <= approximate)
        x, y = 19, self.height() - 22
        label = f'{length / 1000:g} mm' if length >= 1000 else f'{length:g} µm'
        painter.fillRect(QRectF(x - 7, y - 34, 118, 42), QColor(0, 0, 0, 180))
        painter.setPen(QPen(QColor('#ffffff'), 2))
        painter.drawLine(QPointF(x, y), QPointF(x + length / um_per_screen_pixel, y))
        painter.drawText(QPointF(x, y - 8), label)


class WholeSlideView(QWidget):
    export_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.viewport = _SlideViewport()
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.fit_button = bind_i18n(QPushButton(), 'viewer_slide_fit')
        native = bind_i18n(QPushButton('100%'), 'viewer_slide_native_tip', 'toolTip')
        self.select_button = bind_i18n(QPushButton(), 'viewer_slide_select')
        self.select_button.setCheckable(True)
        self.export_button = bind_i18n(QPushButton(), 'viewer_slide_export')
        self.export_button.setEnabled(False)
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.fit_button)
        toolbar.addWidget(native)
        toolbar.addStretch(1)
        toolbar.addWidget(self.select_button)
        toolbar.addWidget(self.export_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(toolbar)
        layout.addWidget(self.info)
        layout.addWidget(self.viewport, 1)
        self.fit_button.clicked.connect(self.viewport.fit)
        native.clicked.connect(lambda: self.viewport.zoom_to(1.0))
        self.select_button.toggled.connect(self.viewport.set_selecting)
        self.export_button.clicked.connect(self.export_requested)
        self.viewport.selection_changed.connect(self._selection_changed)

    @property
    def source(self):
        return self.viewport.source

    def set_slide(self, source, overview=None):
        self.select_button.setChecked(False)
        self.viewport.set_white_picking(False)
        self.viewport.set_selecting(False)
        self.viewport.set_source(source, overview)

    def _selection_changed(self, selection):
        self.export_button.setEnabled(selection is not None)
        self.select_button.setChecked(False)
        self.retranslate()

    def retranslate(self):
        source = self.source
        if source is None:
            self.info.clear()
            return
        info = [f'{source.path.name}  ·  {source.width:,} × {source.height:,} px']
        if source.objective:
            info.append(tr('viewer_slide_scan_objective').format(magnification=source.objective))
        if source.fluorescence:
            if source.filter_channels:
                info.append(tr('viewer_slide_channels_count').format(
                    available=len(source.filter_channels), total=len(source.filter_channels) + len(source.unavailable_channels)
                ))
            else:
                info.append(tr('viewer_slide_fluorescence'))
        if self.viewport.selection:
            _, _, width, height = self.viewport.selection
            info.append(tr('viewer_slide_selection_size').format(width=width, height=height))
        self.info.setText('  ·  '.join(info))
        self.viewport.update()
