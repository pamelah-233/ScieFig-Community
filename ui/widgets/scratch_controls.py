from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core.utils.i18n import bind_i18n, tr, trf
from ui.widgets.preview_canvas import SelectableImageLabel


def _mapped_edges(rect, result, boundaries):
    sx, sy = rect.width() / result["width_px"], rect.height() / result["height_px"]
    return [
        [[QPointF(rect.left() + x * sx, rect.top() + y * sy) for x, y in edge] for edge in pair]
        for pair in boundaries
    ]


def paint_scratch_boundaries(painter, rect, result, boundaries, *, handles=False):
    painter.save()
    painter.setClipRect(rect)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    line = max(2.0, max(rect.width(), rect.height()) / 430)
    edges = _mapped_edges(rect, result, boundaries)
    for near, far in edges:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(68, 230, 216, 50))
        painter.drawPolygon(QPolygonF(near + far[::-1]))
        for color, width in (("#102F36", line * 1.65), ("#67FFF0", line)):
            painter.setPen(QPen(QColor(color), width))
            for edge in (near, far):
                painter.drawPolyline(QPolygonF(edge))
        if handles:
            painter.setPen(QPen(QColor("#102F36"), 1.5))
            painter.setBrush(QColor("#67FFF0"))
            for edge in (near, far):
                for point in (edge[0], edge[-1]):
                    painter.drawEllipse(point, 4, 4)
    painter.restore()


class ScratchImageLabel(SelectableImageLabel):
    scratch_boundaries_changed = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self._scratch_result = None
        self._scratch_editable = False
        self._scratch_drag = None
        self._scratch_draft = None

    def set_scratch_result(self, result, editable=False):
        if result is self._scratch_result and editable == self._scratch_editable:
            return
        self._scratch_result = result
        self._scratch_editable = editable
        self._scratch_drag = self._scratch_draft = None
        self.unsetCursor()
        self.update()

    def _scratch_hit(self, position):
        if not self._scratch_editable or self._scratch_result is None:
            return None
        rect = QRectF(self._pixmap_rect())
        if not rect.contains(position):
            return None
        edges = _mapped_edges(rect, self._scratch_result, self._scratch_result["boundaries"])
        stroker = QPainterPathStroker()
        for segment, pair in enumerate(edges):
            for side, edge in enumerate(pair):
                for endpoint, point in ((0, edge[0]), (1, edge[-1])):
                    delta = point - position
                    if delta.x() ** 2 + delta.y() ** 2 <= 9 ** 2:
                        return segment, side, endpoint
        # Test narrower strokes first so close edges select the nearer one.
        for width in (5, 10, 16):
            stroker.setWidth(width)
            for segment, pair in enumerate(edges):
                for side, edge in enumerate(pair):
                    path = QPainterPath(edge[0])
                    for point in edge[1:]:
                        path.lineTo(point)
                    if stroker.createStroke(path).contains(position):
                        return segment, side, None
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.line_selection_enabled:
            hit = self._scratch_hit(event.position())
            if hit is not None:
                self._scratch_drag = (event.position(), hit)
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
        super().mousePressEvent(event)

    def _preview_boundary_move(self, position):
        from core.image_analysis.scratch_assay import move_scratch_boundary

        start, (segment, side, endpoint) = self._scratch_drag
        rect = self._pixmap_rect()
        if rect.isEmpty():
            return
        delta = position - start
        result = self._scratch_result
        boundaries = move_scratch_boundary(result, segment, side,
                                           delta.x() * result["width_px"] / rect.width(),
                                           delta.y() * result["height_px"] / rect.height(), endpoint)
        if boundaries is not None:
            self._scratch_draft = boundaries
            self.update()

    def mouseMoveEvent(self, event):
        if self._scratch_drag is not None:
            self._preview_boundary_move(event.position())
            event.accept()
            return
        if self._scratch_editable and not self.line_selection_enabled:
            if self._scratch_hit(event.position()) is not None:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._scratch_drag is not None:
            self._preview_boundary_move(event.position())
            draft = self._scratch_draft
            self._scratch_drag = self._scratch_draft = None
            self.unsetCursor()
            self.update()
            if draft is not None and draft != self._scratch_result["boundaries"]:
                self.scratch_boundaries_changed.emit(draft)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self._scratch_drag is not None:
            self._scratch_drag = self._scratch_draft = None
            self.unsetCursor()
            self.update()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._scratch_result is not None and not self._pixmap_rect().isEmpty():
            painter = QPainter(self)
            paint_scratch_boundaries(painter, QRectF(self._pixmap_rect()), self._scratch_result,
                                     self._scratch_draft or self._scratch_result["boundaries"],
                                     handles=self._scratch_editable)
            painter.end()


class ScratchControls(QWidget):
    image_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        hint = bind_i18n(QLabel(), "scratch_hint")
        hint.setWordWrap(True)
        hint.setObjectName("DimLabel")
        layout.addWidget(hint)

        self.scope = QComboBox()
        self.scope.addItem("", "current")
        self.scope.addItem("", "all")
        form = QFormLayout()
        form.addRow(bind_i18n(QLabel(), "transwell_scope"), self.scope)
        layout.addLayout(form)

        self.run_button = bind_i18n(QPushButton(), "scratch_measure")
        self.run_button.setObjectName("PrimaryButton")
        self.run_button.setEnabled(False)
        layout.addWidget(self.run_button)
        self.export_image_button = bind_i18n(QPushButton(), "scratch_export_boundaries")
        self.export_image_button.setEnabled(False)
        layout.addWidget(self.export_image_button)

        self.table = QTableWidget(0, 4)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setMinimumSectionSize(38)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setFixedHeight(181)
        self.table.currentCellChanged.connect(self._select_row)
        layout.addWidget(self.table)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("DimLabel")
        layout.addWidget(self.status)
        self.edit_hint = bind_i18n(QLabel(), "scratch_edit_hint")
        self.edit_hint.setWordWrap(True)
        self.edit_hint.setObjectName("DimLabel")
        self.edit_hint.hide()
        layout.addWidget(self.edit_hint)
        self.reset_boundaries_button = bind_i18n(QPushButton(), "scratch_reset_boundaries")
        self.reset_boundaries_button.hide()
        layout.addWidget(self.reset_boundaries_button)
        self.export_button = bind_i18n(QPushButton(), "export_results_csv")
        self.export_button.setEnabled(False)
        layout.addWidget(self.export_button)
        self.retranslate()

    def retranslate(self) -> None:
        self.scope.setItemText(0, tr("transwell_current_field"))
        self.scope.setItemText(1, tr("transwell_all_fields"))
        self.table.setHorizontalHeaderLabels(
            [tr(key) for key in ("transwell_field", "scratch_width", "scratch_area", "scratch_coverage")]
        )

    def refresh(self, images: list[dict], results: dict, active_uid: str, busy: bool) -> None:
        self.setEnabled(not busy)
        self.run_button.setEnabled(bool(images))
        self.export_button.setEnabled(any(str(image["uid"]) in results for image in images))
        with QSignalBlocker(self.table):
            self.table.clearContents()
            self.table.setRowCount(len(images))
            for row, image in enumerate(images):
                uid = str(image["uid"])
                result = results.get(uid)
                name = str(image.get("source_name") or uid)
                file_item = QTableWidgetItem(name)
                file_item.setToolTip(name)
                file_item.setData(Qt.ItemDataRole.UserRole, uid)
                self.table.setItem(row, 0, file_item)
                values = self._result_text(result)
                for column, value in enumerate(values, 1):
                    item = QTableWidgetItem(value)
                    item.setToolTip(value if value != "—" or result is None else tr("scratch_uncertain"))
                    self.table.setItem(row, column, item)
                if uid == active_uid:
                    self.table.setCurrentCell(row, 0)
        result = results.get(active_uid)
        measured = bool(result and result["status"] == "measured")
        self.export_image_button.setEnabled(measured)
        self.edit_hint.setVisible(measured)
        self.reset_boundaries_button.setVisible(measured and "automatic_result" in result)
        if busy:
            self.status.setText(tr("scratch_running"))
        elif not images:
            self.status.setText(tr("scratch_import_first"))
        elif result is None:
            self.status.setText(tr("scratch_no_result"))
        elif result["status"] != "measured":
            self.status.setText(tr("scratch_uncertain"))
        else:
            width, area, fraction = self._result_text(result)
            key = "scratch_result_manual" if "automatic_result" in result else "scratch_result"
            self.status.setText(trf(key, width=width, area=area, fraction=fraction))

    @staticmethod
    def _result_text(result: dict | None) -> tuple[str, str, str]:
        if result is None or result["status"] != "measured":
            return "—", "—", "—"
        if result["mean_width_um"] is not None:
            width = f'{result["mean_width_um"]:.2f} µm'
            area = f'{result["wound_area_um2"]:,.1f} µm²'
        else:
            width = f'{result["mean_width_px"]:.2f} px'
            area = f'{result["wound_area_px"]:,} px²'
        return width, area, f'{result["wound_area_pct"]:.2f}%'

    def _select_row(self, row: int, *_args) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            self.image_selected.emit(str(item.data(Qt.ItemDataRole.UserRole)))
