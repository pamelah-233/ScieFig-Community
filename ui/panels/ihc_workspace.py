from __future__ import annotations

from uuid import uuid4

from PyQt6.QtCore import QPoint, Qt, QRect, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QButtonGroup, QComboBox, QDoubleSpinBox, QFontComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from core.models import IHCPanel
from core.models.layout_editor import LayoutObject, LayoutObjectStyle
from core.layout_scale_bar import apply_native_image_scale_overlay, layout_scale_manual_um_per_px, normalize_scale_bar_template, resolve_layout_scale_bar_template
from core.utils.image_formats import IHC_IMAGE_SUFFIXES, dropped_image_paths
from core.utils.i18n import bind_i18n, retranslate_bound_widgets, retranslate_combo, tr
from ui.panels.placeholder_panel import STEP6_IMPORT_LIMITATION_TEXT
from ui.layout_adapters.ihc_layout_adapter import apply_ihc_layout_objects, ihc_canvas_spec, ihc_layout_objects
from ui.panels.brightfield_workspace import measurement_preview_length_label, measurement_preview_line_px, paint_committed_measurement_scale
from ui.widgets.preview_canvas import PreviewCanvas, SelectableImageLabel
from ui.widgets.scratch_controls import ScratchImageLabel

SCALE_BAR_COLOR_OPTIONS = [
    ("Black", "#111111"),
    ("Dark gray", "#222222"),
    ("White", "#FFFFFF"),
    ("Yellow", "#FFD13B"),
]


def apply_ihc_native_export_scale(image: QImage, panel: IHCPanel, image_uid: str, committed_scale: dict | None = None) -> QImage:
    image_record = {}
    for item in panel.images():
        if str(item.get("uid", "")) == str(image_uid):
            image_record = item
            break
    if not image_record:
        image_record = panel.active_image() or {}
    layout = dict(panel.data.get("ihc_layout") or {})
    measurement_scale = dict(image_record.get("measurement_scale_bar") or {})
    return apply_native_image_scale_overlay(
        image,
        target_id=str(image_uid),
        native_width_px=image.width(),
        native_height_px=image.height(),
        source_metadata=dict(image_record.get("metadata") or {}),
        measurement_scale=measurement_scale,
        template=resolve_layout_scale_bar_template(layout, measurement_scale),
        states=layout.get("scale_bars"),
        fallback_painter=(lambda img: paint_committed_measurement_scale(img, committed_scale)),
    )


def ihc_dropped_paths(mime_data) -> list[str]:
    return dropped_image_paths(mime_data, IHC_IMAGE_SUFFIXES)


class IHCPreviewCanvas(PreviewCanvas):
    preview_mode_changed = pyqtSignal(str, bool)
    scratch_boundaries_changed = pyqtSignal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._roi_rect_px: QRect | None = None
        self._roi_selection_enabled = False
        self._point_selection_enabled = False
        self._example_markers: list[dict[str, object]] = []
        self._scaled_base_cache: dict[tuple[int, int, int], QPixmap] = {}
        self._original_pixmap: QPixmap | None = None
        self._overlay_pixmap: QPixmap | None = None
        self._original_title = ""
        self._original_body = ""
        self._overlay_title = ""
        self._overlay_body = ""
        self._preview_mode = "original"
        self._measurement_scale_bar: dict[str, object] = {}
        self._preview_image_uid = ""

    def bind_preview_image(self, image_uid: str) -> None:
        uid = str(image_uid or "")
        if self._preview_image_uid == uid:
            return
        if self.image_label is not None:
            self.image_label.clear_selection_draft()
            self.image_label.set_scratch_result(None)
        self._preview_image_uid = uid
        self._view_controller.set_content_identity(("image",uid))
        self._original_pixmap = None
        self._overlay_pixmap = None
        self._original_title = ""
        self._original_body = ""
        self._overlay_title = ""
        self._overlay_body = ""
        self._preview_mode = "original"

    def current_preview_mode(self) -> str:
        return self._preview_mode

    def has_original_pixmap(self) -> bool:
        return self._original_pixmap is not None and not self._original_pixmap.isNull()

    def has_overlay_pixmap(self) -> bool:
        return self._overlay_pixmap is not None and not self._overlay_pixmap.isNull()

    def show_original_preview(self) -> None:
        self._apply_preview_mode("original")

    def show_overlay_preview(self) -> None:
        self._apply_preview_mode("overlay")

    def _ensure_image_label(self) -> SelectableImageLabel:
        if self.figure_canvas is not None:
            self.figure_canvas.setParent(None)
            self.figure_canvas.deleteLater()
            self.figure_canvas = None
        if self.image_label is None:
            self.image_label = ScratchImageLabel()
            self.image_label.selection_enabled = self._roi_selection_enabled
            self.image_label.point_selection_enabled = self._point_selection_enabled
            self.image_label.roi_selected.connect(self.roi_selected)
            self.image_label.point_selected.connect(self.point_selected)
            self.image_label.line_selected.connect(self.line_selected)
            self.image_label.line_dragged.connect(self.line_dragged)
            self.image_label.scratch_boundaries_changed.connect(self.scratch_boundaries_changed)
            self.paper_layout.addWidget(self.image_label, 1)
            self.image_label.installEventFilter(self)
        return self.image_label

    def _is_overlay_title(self, title: str) -> bool:
        lowered = title.strip().lower()
        return "overlay" in lowered or "segmentation" in lowered

    def _cached_pixmap_for_mode(self, mode: str) -> tuple[QPixmap | None, str, str, str]:
        if mode == "overlay" and self.has_overlay_pixmap():
            return self._overlay_pixmap, self._overlay_title, self._overlay_body, "overlay"
        if self.has_original_pixmap():
            return self._original_pixmap, self._original_title, self._original_body, "original"
        if self.has_overlay_pixmap():
            return self._overlay_pixmap, self._overlay_title, self._overlay_body, "overlay"
        return None, "", "", "original"

    def _apply_preview_mode(self, mode: str) -> None:
        pixmap, title, body, resolved_mode = self._cached_pixmap_for_mode(mode)
        if pixmap is None:
            self._preview_mode = "original"
            self.preview_mode_changed.emit(self._preview_mode, self.has_overlay_pixmap())
            return
        self._ensure_image_label()
        self._source_pixmap = QPixmap(pixmap)
        if resolved_mode=='original' and hasattr(self,'display_transform'):
            self._source_pixmap=self.display_transform(self._source_pixmap)
        self._preview_mode = resolved_mode
        if title:
            self.title.setText(title)
        if body:
            self.body.setText(body)
        self._apply_paper_zoom()
        self.preview_mode_changed.emit(self._preview_mode, self.has_overlay_pixmap())

    def set_roi_selection_enabled(self, enabled: bool) -> None:
        self._roi_selection_enabled = bool(enabled)
        if self.image_label is not None:
            self.image_label.selection_enabled = self._roi_selection_enabled
            self.image_label.point_selection_enabled = self._point_selection_enabled

    def set_point_selection_enabled(self, enabled: bool) -> None:
        self._point_selection_enabled = bool(enabled)
        super().set_point_selection_enabled(enabled)
        if self.image_label is not None:
            self.image_label.selection_enabled = self._roi_selection_enabled
            self.image_label.point_selection_enabled = self._point_selection_enabled

    def set_roi_rect(self, rect: QRect | None) -> None:
        self._roi_rect_px = QRect(rect) if rect is not None else None
        self._refresh_image_display()

    def current_roi_rect(self) -> QRect | None:
        return QRect(self._roi_rect_px) if self._roi_rect_px is not None else None

    def clear_roi_rect(self) -> None:
        self.set_roi_rect(None)

    def set_example_markers(self, markers: list[dict[str, object]] | None) -> None:
        self._example_markers = [dict(marker) for marker in list(markers or [])]
        self._refresh_image_display()

    def example_marker_count(self) -> int:
        return len(self._example_markers)

    def set_pixmap(
        self,
        pixmap: QPixmap,
        title: str = "",
        body: str = "",
        enable_roi_selection: bool = False,
        is_overlay: bool | None = None,
    ) -> None:
        self.placeholder.hide()
        incoming = QPixmap(pixmap)
        overlay_mode = is_overlay if is_overlay is not None else self._is_overlay_title(title)
        if overlay_mode:
            self._overlay_pixmap = incoming
            self._overlay_title = title
            self._overlay_body = body
            next_mode = "overlay"
        else:
            self._original_pixmap = incoming
            self._original_title = title
            self._original_body = body
            self._overlay_pixmap = None
            self._overlay_title = ""
            self._overlay_body = ""
            next_mode = "original"
        image_label = self._ensure_image_label()
        image_label.selection_enabled = bool(enable_roi_selection)
        image_label.point_selection_enabled = self._point_selection_enabled
        self._roi_selection_enabled = bool(enable_roi_selection)
        self._apply_preview_mode(next_mode)

    def set_measurement_scale_bar(self, scale_bar: dict[str, object] | None) -> None:
        self._measurement_scale_bar = dict(scale_bar or {})
        self._refresh_image_display()

    def clear_overlay_pixmap(self) -> None:
        self._overlay_pixmap = None
        self._overlay_title = ""
        self._overlay_body = ""
        if self._preview_mode == "overlay":
            self._apply_preview_mode("original")
        else:
            self.preview_mode_changed.emit(self._preview_mode, False)

    def clear_figure(self) -> None:
        super().clear_figure()
        self._example_markers = []
        self._scaled_base_cache.clear()
        self._original_pixmap = None
        self._overlay_pixmap = None
        self._original_title = ""
        self._original_body = ""
        self._overlay_title = ""
        self._overlay_body = ""
        self._preview_mode = "original"
        self._measurement_scale_bar = {}
        self._preview_image_uid = ""
        self.set_roi_selection_enabled(False)
        self.set_point_selection_enabled(False)
        self.preview_mode_changed.emit(self._preview_mode, False)

    def _refresh_image_display(self) -> None:
        if self.image_label is None or self._source_pixmap is None or self._source_pixmap.isNull():
            return
        display = self._scaled_base_pixmap(self._image_display_size())
        split_preview = getattr(self, 'display_split_preview', None)
        if split_preview is not None:
            display = split_preview(display)
        if self._roi_rect_px is not None and not self._roi_rect_px.isNull():
            overlay = QPixmap(display)
            painter = QPainter(overlay)
            pen = QPen(QColor("#FFD13B"), 2)
            pen.setCosmetic(True)
            painter.setPen(pen)
            display_rect = self._display_rect_for_roi(self._roi_rect_px, overlay)
            painter.drawRect(
                display_rect.x(),
                display_rect.y(),
                max(0, display_rect.width() - 1),
                max(0, display_rect.height() - 1),
            )
            painter.end()
            display = overlay
        if self._example_markers:
            overlay = QPixmap(display)
            painter = QPainter(overlay)
            marker_colors = {
                "positive": QColor("#1E8E3E"),
                "negative": QColor("#C5221F"),
            }
            scale_x = overlay.width() / max(1, self._source_pixmap.width())
            scale_y = overlay.height() / max(1, self._source_pixmap.height())
            for index, marker in enumerate(self._example_markers, start=1):
                kind = str(marker.get("kind", "")).strip().lower()
                color = marker_colors.get(kind, QColor("#1D4F8F"))
                px = int(round(int(marker.get("x", 0)) * scale_x))
                py = int(round(int(marker.get("y", 0)) * scale_y))
                painter.setPen(QPen(color, 2))
                painter.setBrush(color)
                painter.drawEllipse(px - 5, py - 5, 10, 10)
                painter.setPen(QPen(QColor("#FFFFFF"), 1))
                painter.drawText(px + 8, py - 8, str(index))
            painter.end()
            display = overlay
        scale_painter = getattr(self, 'scale_overlay_painter', None)
        styled = scale_painter(display, self._source_pixmap) if scale_painter else None
        if styled is not None:
            display = styled
        if self._measurement_scale_bar and styled is None:
            line = measurement_preview_line_px(self._measurement_scale_bar)
            if line and self._source_pixmap is not None and not self._source_pixmap.isNull():
                overlay = QPixmap(display)
                painter = QPainter(overlay)
                scale_x = overlay.width() / max(1, self._source_pixmap.width())
                scale_y = overlay.height() / max(1, self._source_pixmap.height())
                x1 = float(line.get("x1", 0.0)) * scale_x
                y1 = float(line.get("y1", 0.0)) * scale_y
                x2 = float(line.get("x2", 0.0)) * scale_x
                y2 = float(line.get("y2", 0.0)) * scale_y
                pen = QPen(QColor("#FFD13B"), 3)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawLine(int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2)))
                label = measurement_preview_length_label(self._measurement_scale_bar)
                if label:
                    painter.setPen(QPen(QColor("#FFFFFF"), 1))
                    text_width = painter.fontMetrics().horizontalAdvance(label)
                    painter.drawText(
                        int(round((x1 + x2) / 2.0 - text_width / 2.0)),
                        int(round(min(y1, y2) - 6)),
                        label,
                    )
                painter.end()
                display = overlay
        source_line = measurement_preview_line_px(self._measurement_scale_bar) if styled is None else {}
        if not getattr(self, 'scale_editing_enabled', True):
            source_line = {}
        self.image_label.set_source_line(source_line)
        self.image_label.set_source_pixmap(self._source_pixmap, display)
        self.image_label.selection_enabled = self._roi_selection_enabled
        self.image_label.point_selection_enabled = self._point_selection_enabled

    def _scaled_base_pixmap(self, display_size: QSize) -> QPixmap:
        cache_key = (
            int(self._source_pixmap.cacheKey()) if self._source_pixmap is not None else 0,
            int(display_size.width()),
            int(display_size.height()),
        )
        cached = self._scaled_base_cache.get(cache_key)
        if cached is not None:
            return QPixmap(cached)
        scaled = self._source_pixmap.scaled(
            display_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if len(self._scaled_base_cache) >= 8:
            self._scaled_base_cache.pop(next(iter(self._scaled_base_cache)))
        self._scaled_base_cache[cache_key] = QPixmap(scaled)
        return scaled



    def _display_rect_for_roi(self, rect: QRect, display_pixmap: QPixmap) -> QRect:
        if display_pixmap.isNull() or self._source_pixmap is None or self._source_pixmap.isNull():
            return QRect()
        scale_x = display_pixmap.width() / max(1, self._source_pixmap.width())
        scale_y = display_pixmap.height() / max(1, self._source_pixmap.height())
        left = int(round(rect.x() * scale_x))
        top = int(round(rect.y() * scale_y))
        right = int(round((rect.x() + rect.width()) * scale_x))
        bottom = int(round((rect.y() + rect.height()) * scale_y))
        return QRect(left, top, max(1, right - left), max(1, bottom - top))


class IHCWorkspace(QWidget):
    files_dropped = pyqtSignal(list)
    import_requested = pyqtSignal()
    remove_requested = pyqtSignal()
    point_selected = pyqtSignal(QPoint)
    measurement_calibration_changed = pyqtSignal()

    def __init__(self, ihc_context_panel: QWidget, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.current_step = 0
        self.panel: IHCPanel | None = None
        self._workflow_i18n_labels: list[QLabel] = []
        self.canvas = IHCPreviewCanvas()
        self.canvas.setAcceptDrops(False)
        self.canvas.files_dropped.connect(self.files_dropped.emit)
        self.canvas.point_selected.connect(self.point_selected.emit)
        self.canvas.line_selected.connect(self._set_measurement_scale_line)
        self.canvas.line_dragged.connect(self._preview_measurement_scale_line)
        self._ihc_scale_line_move_active = False
        self.import_button = QPushButton("+ Add IHC Images")
        self.import_button.setObjectName("PrimaryButton")
        self.import_button.setToolTip(f"Import histology or IHC raster images.\n{STEP6_IMPORT_LIMITATION_TEXT}")
        self.import_button.clicked.connect(self.import_requested.emit)
        self.remove_button = QPushButton("Remove Selected")
        self.remove_button.clicked.connect(self.remove_requested.emit)
        self.preview_button = QPushButton("Preview")
        self.preview_button.clicked.connect(self.show_preview)
        self.preview_button.hide()
        self.original_preview_button = QPushButton("Original")
        self.original_preview_button.setObjectName("IHCOriginalPreviewButton")
        self.original_preview_button.setCheckable(True)
        self.original_preview_button.setChecked(True)
        self.original_preview_button.clicked.connect(self.show_original_preview)
        self.overlay_preview_button = QPushButton("Overlay")
        self.overlay_preview_button.setObjectName("IHCOverlayPreviewButton")
        self.overlay_preview_button.setCheckable(True)
        self.overlay_preview_button.setEnabled(False)
        self.overlay_preview_button.clicked.connect(self.show_overlay_preview)
        self.preview_mode_group = QButtonGroup(self)
        self.preview_mode_group.setExclusive(True)
        self.preview_mode_group.addButton(self.original_preview_button)
        self.preview_mode_group.addButton(self.overlay_preview_button)
        self.canvas.preview_mode_changed.connect(self._sync_preview_toggle_buttons)
        # Analysis retains calibration, result editing is in the workflow stack.
        self._build_scale_bar_controls()
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.canvas_stack = QStackedWidget()
        self.canvas_stack.addWidget(self.canvas)
        self.workflow_panel = self._build_side_panel(ihc_context_panel)
        self.side_panel = self.workflow_panel
        root.addWidget(self.canvas_stack, 1)
        self._bind_static_i18n()
        self.retranslate()

    def _bind_static_i18n(self) -> None:
        for widget, key in (
            (self.import_button, "add_ihc_images"),
            (self.remove_button, "remove_selected"),
            (self.preview_button, "v9_preview"),
            (self.original_preview_button, "original"),
            (self.overlay_preview_button, "v9_overlay"),
            (self.draw_scale_button, "draw_scale"),
            (self.scale_bar_apply_current_button, "scale_bar_apply_current"),
            (self.scale_bar_apply_all_button, "scale_bar_apply_all_images"),
            (self.scale_bar_remove_current_button, "scale_bar_remove_current"),
            (self.scale_bar_remove_all_button, "scale_bar_remove_all_images"),
        ):
            bind_i18n(widget, key)

    def _build_side_panel(self, ihc_context_panel: QWidget) -> QWidget:
        side_panel = QWidget()
        side_panel.setMinimumWidth(0)
        side_panel.setMaximumWidth(16777215)

        layout = QVBoxLayout(side_panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        scroll = QScrollArea()
        scroll.setObjectName("IHCWorkflowRightScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setMinimumWidth(0)
        content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)
        scroll.setWidget(content)

        header = QWidget()
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)

        self.title_label = QLabel()
        self.title_label.setObjectName("SectionLabel")
        self.subtitle_label = QLabel()
        self.subtitle_label.setObjectName("DimLabel")
        self.subtitle_label.setWordWrap(True)

        header_layout.addWidget(self.title_label)
        header_layout.addWidget(self.subtitle_label)
        active_image_combo = self._take_context_child(ihc_context_panel, "IHCActiveImageCombo")
        if active_image_combo is not None:
            header_layout.addWidget(active_image_combo)
        header_layout.addWidget(self.import_button)
        header_layout.addWidget(self.remove_button)

        self.preview_toggle_panel = QWidget()
        preview_toggle_layout = QHBoxLayout(self.preview_toggle_panel)
        preview_toggle_layout.setContentsMargins(0, 0, 0, 0)
        preview_toggle_layout.setSpacing(6)
        preview_toggle_layout.addWidget(self.original_preview_button)
        preview_toggle_layout.addWidget(self.overlay_preview_button)
        self.preview_toggle_panel.setVisible(False)

        step_nav = self._take_context_child(ihc_context_panel, "IHCWorkflowStepNav")
        step_group = self._workflow_group("workflow_steps")
        if step_nav is not None:
            step_group.layout().addWidget(step_nav)
        content_layout.addWidget(step_group, 0)

        source_group = self._workflow_group("active_image_selector")
        source_group.layout().addWidget(header)
        self.active_image_group = source_group
        content_layout.addWidget(source_group, 0)
        from ui.controllers.histology_white_balance_controller import HistologyWhiteBalanceController
        self.white_balance=HistologyWhiteBalanceController(self)
        content_layout.addWidget(self.white_balance.widget,0)
        content_layout.addWidget(self.preview_toggle_panel, 0)
        from ui.widgets.calibration_controls import CalibrationControls
        self.calibration_controls = CalibrationControls()
        self.draw_scale_button = bind_i18n(QPushButton(), "draw_scale")
        self.draw_scale_button.setObjectName("IHCDrawScaleButton")
        self.draw_scale_button.setAccessibleName(tr("draw_scale"))
        apply_calibration = bind_i18n(QPushButton(), 'apply_scale')
        reset_calibration = bind_i18n(QPushButton(), 'reset')
        from ui.widgets.calibration_controls import action_grid
        self.calibration_controls.layout().addWidget(action_grid((self.draw_scale_button, apply_calibration, reset_calibration)))
        self.draw_scale_button.clicked.connect(self._start_measurement_scale_line)
        apply_calibration.clicked.connect(self._apply_current_calibration)
        reset_calibration.clicked.connect(lambda: self._apply_calibration_preset(dict(um_per_px=0, calibration_source='embedded', preset_id=None, preset_name=None)))
        self.calibration_controls.calibration_applied.connect(self._apply_calibration_preset)
        if active_image_combo is not None:
            active_image_combo.currentIndexChanged.connect(self._sync_calibration_controls)
        content_layout.addWidget(self.calibration_controls, 0)

        content_layout.addWidget(self.scale_bar_controls_panel, 0)
        workflow_group = self._workflow_group("workflow")
        workflow_group.layout().addWidget(ihc_context_panel, 1)
        self.workflow_group = workflow_group
        content_layout.addWidget(workflow_group, 1)
        content_layout.addStretch(1)
        layout.addWidget(scroll, 1)
        return side_panel

    def _workflow_group(self, title_key: str) -> QFrame:
        group = QFrame()
        group.setObjectName("V9RightWorkbenchGroup")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(8)
        label = QLabel(tr(title_key))
        label.setProperty("i18nKey", title_key)
        label.setObjectName("SectionLabel")
        layout.addWidget(label)
        self._workflow_i18n_labels.append(label)
        return group

    def _take_context_child(self, parent: QWidget, object_name: str) -> QWidget | None:
        child = parent.findChild(QWidget, object_name)
        if child is None:
            return None
        parent_layout = parent.layout()
        if parent_layout is not None:
            parent_layout.removeWidget(child)
        child.setParent(None)
        return child

    def retranslate(self) -> None:
        retranslate_bound_widgets(self)
        retranslate_bound_widgets(self.workflow_panel)
        self.calibration_controls.retranslate()
        retranslate_combo(self.scale_bar_text_position_combo, {"above": tr("above"), "below": tr("below")})
        from ui.widgets.calibration_controls import retranslate_scale_colors
        retranslate_scale_colors(self)
        self.import_button.setToolTip(tr("ihc_import_instructions") + "\n" + tr("histology_import_formats"))
        for label in self._workflow_i18n_labels:
            key = label.property("i18nKey")
            if isinstance(key, str):
                label.setText(tr(key))
        self.import_button.setText("+ " + tr("add_ihc_images"))
        self.remove_button.setText(tr("remove_selected"))
        self.preview_button.setText(tr("v9_preview"))
        self.original_preview_button.setText(tr("original"))
        self.overlay_preview_button.setText(tr("v9_overlay"))
        self.draw_scale_button.setText(tr("draw_scale"))
        self.draw_scale_button.setAccessibleName(tr("draw_scale"))
        self.scale_bar_apply_current_button.setText(tr("scale_bar_apply_current"))
        self.scale_bar_apply_all_button.setText(tr("scale_bar_apply_all_images"))
        self.scale_bar_remove_current_button.setText(tr("scale_bar_remove_current"))
        self.scale_bar_remove_all_button.setText(tr("scale_bar_remove_all_images"))
        self.title_label.setText(tr("histology_ihc"))
        self.subtitle_label.setText(tr("ihc_workflow_subtitle"))
        if hasattr(self.canvas, "zoom_controls"):
            self.canvas.zoom_controls.retranslate()

    def set_panel(self, panel: IHCPanel) -> None:
        self.panel = panel
        self.white_balance.sync()
        self._sync_calibration_controls()

    def _scale_target_changed(self):
        self._sync_scale_appearance_controls()

    def _sync_scale_appearance_controls(self) -> None:
        if self.panel is None or not hasattr(self, "scale_target_combo"):
            return
        from ui.widgets.calibration_controls import set_scale_targets, sync_scale_appearance_controls
        active_uid = (self.panel.active_image() or {}).get("uid")
        preferred = active_uid if active_uid != getattr(self, "_scale_active_uid", None) else None
        self._scale_active_uid = active_uid
        set_scale_targets(self, [(str(i.get("source_name") or i.get("uid")), str(i.get("uid"))) for i in self.panel.images()], preferred)
        layout = self.panel.data.get("ihc_layout", {})
        target = self.scale_target_combo.currentData()
        state = next((s for s in layout.get("scale_bars", []) if s.get("target_id") == target), {})
        template = {**dict(layout.get("scale_bar_template") or {}), **dict(state.get("template") or {})}
        sync_scale_appearance_controls(self, normalize_scale_bar_template(template), manual_um_per_px=state.get("manual_um_per_px", 0))

    def _sync_calibration_controls(self, *_args) -> None:
        image = self.panel.active_image() if self.panel else None
        self.calibration_controls.setEnabled(image is not None)
        scale = self.panel.measurement_scale_bar(str(image['uid'])) if image else {}
        self.calibration_controls.set_scale(scale, metadata=image.get('metadata', {}) if image else {})
        self.canvas.set_measurement_scale_bar(scale)
        self._sync_scale_appearance_controls()

    def _apply_calibration_preset(self, updates) -> None:
        image = self.panel.active_image() if self.panel else None
        if image is None:
            return
        self.panel.update_measurement_scale_bar(str(image['uid']), **updates)
        self._sync_calibration_controls()
        self._refresh_layout_after_scale_bar_change()
        self.measurement_calibration_changed.emit()

    def _apply_current_calibration(self) -> None:
        image = self.panel.active_image() if self.panel else None
        if image is not None:
            self._apply_calibration_preset(self.calibration_controls.updates_for(self.panel.measurement_scale_bar(str(image['uid']))))

    def _start_measurement_scale_line(self) -> None:
        if self.panel is None or self.panel.active_image() is None:
            return
        self.show_original_preview()
        self.canvas.set_roi_selection_enabled(False)
        self.canvas.set_point_selection_enabled(False)
        self.canvas.set_line_selection_enabled(True)

    def _set_measurement_scale_line(self, line: dict) -> None:
        image = self.panel.active_image() if self.panel else None
        if image is None:
            return
        if bool(getattr(self, "_ihc_scale_line_move_active", False)):
            self._ihc_scale_line_move_active = False
            self._commit_ihc_display_line_move(str(image.get("uid", "")), dict(line))
            return
        scale = self.panel.update_measurement_scale_bar(
            str(image.get("uid", "")),
            length_um=self.calibration_controls.length_spin.value(),
            line_px=dict(line),
            calibration_source="manual_line",
        )
        self.canvas.set_line_selection_enabled(False)
        self.canvas.set_measurement_scale_bar(scale)
        self._sync_calibration_controls()
        self._refresh_layout_after_scale_bar_change()
        self.measurement_calibration_changed.emit()

    def _preview_measurement_scale_line(self, line: dict) -> None:
        image = self.panel.active_image() if self.panel else None
        if image is None:
            return
        from ui.main_window import MainWindow

        self._ihc_scale_line_move_active = True
        scale = dict(self.panel.measurement_scale_bar(str(image.get("uid", ""))))
        metadata = dict(image.get("metadata") or {})
        preview_line = MainWindow._length_preserving_line(
            measurement_preview_line_px(scale) or dict(scale.get("line_px") or {}),
            dict(line),
            int(metadata.get("width_px") or metadata.get("width") or 0),
            int(metadata.get("height_px") or metadata.get("height") or 0),
        )
        if "display_line_px" in scale:
            scale["display_line_px"] = preview_line
            if str(scale.get("calibration_source") or "") == "manual_line":
                scale["line_px"] = dict(preview_line)
        else:
            scale["line_px"] = dict(preview_line)
        self.canvas.set_measurement_scale_bar(scale)

    def _commit_ihc_display_line_move(self, image_uid: str, line: dict) -> None:
        from ui.main_window import MainWindow

        if self.panel is None:
            return
        scale = dict(self.panel.measurement_scale_bar(image_uid))
        image = self.panel.active_image() or {}
        metadata = dict(image.get("metadata") or {})
        moved = MainWindow._length_preserving_line(
            measurement_preview_line_px(scale) or dict(scale.get("line_px") or {}),
            dict(line),
            int(metadata.get("width_px") or metadata.get("width") or 0),
            int(metadata.get("height_px") or metadata.get("height") or 0),
        )
        updates: dict[str, object] = {"display_line_px": dict(moved)}
        if str(scale.get("calibration_source") or "") == "manual_line":
            updates["line_px"] = dict(moved)
            updates["calibration_source"] = "manual_line"
        resolved = self.panel.update_measurement_scale_bar(image_uid, **updates)
        self.canvas.set_measurement_scale_bar(resolved)
        self._sync_calibration_controls()
        self._refresh_layout_after_scale_bar_change()

    def set_step(self, step_index: int) -> None:
        self.current_step = max(0, int(step_index))
        self._sync_preview_controls_visibility()
        if hasattr(self, "workflow_group"):
            self.workflow_group.setVisible(True)
        if self.current_step != 1:
            self.canvas.set_roi_selection_enabled(False)
            self.canvas.set_point_selection_enabled(False)

    def show_preview(self) -> None:
        self.canvas_stack.setCurrentWidget(self.canvas)

    def show_original_preview(self) -> None:
        self.show_preview()
        self.canvas.show_original_preview()

    def show_overlay_preview(self) -> None:
        self.show_preview()
        self.canvas.show_overlay_preview()

    def current_preview_mode(self) -> str:
        return self.canvas.current_preview_mode()

    def _sync_preview_toggle_buttons(self, mode: str, has_overlay: bool) -> None:
        self.original_preview_button.blockSignals(True)
        self.overlay_preview_button.blockSignals(True)
        self.overlay_preview_button.setEnabled(bool(has_overlay))
        self.original_preview_button.setChecked(mode != "overlay")
        self.overlay_preview_button.setChecked(mode == "overlay" and bool(has_overlay))
        self.overlay_preview_button.blockSignals(False)
        self.original_preview_button.blockSignals(False)
        self._sync_preview_controls_visibility()

    def _sync_preview_controls_visibility(self) -> None:
        if hasattr(self, "active_image_group"):
            self.active_image_group.setVisible(True)
        if hasattr(self, "preview_toggle_panel"):
            self.preview_toggle_panel.setVisible(self.canvas.has_original_pixmap())

    def _build_scale_bar_controls(self) -> None:
        self.scale_bar_controls_panel = QWidget()
        form = QFormLayout(self.scale_bar_controls_panel)
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(6)
        self.scale_bar_length_spin = QDoubleSpinBox()
        self.scale_bar_length_spin.setRange(0.1, 100000.0)
        self.scale_bar_length_spin.setValue(50.0)
        self.scale_bar_manual_um_per_px_spin = QDoubleSpinBox()
        self.scale_bar_manual_um_per_px_spin.setRange(0.0, 100000.0)
        self.scale_bar_manual_um_per_px_spin.setDecimals(6)
        self.scale_bar_manual_um_per_px_spin.setSpecialValueText("Embedded / assumed")
        self.scale_bar_font_combo = QFontComboBox()
        self.scale_bar_font_size_spin = QDoubleSpinBox()
        self.scale_bar_font_size_spin.setRange(4.0, 72.0)
        self.scale_bar_font_size_spin.setValue(10.0)
        self.scale_bar_line_width_spin = QDoubleSpinBox()
        self.scale_bar_line_width_spin.setRange(0.1, 48.0)
        self.scale_bar_line_width_spin.setValue(4.0)
        self.scale_bar_line_color_combo = QComboBox()
        self.scale_bar_text_color_combo = QComboBox()
        for label, value in SCALE_BAR_COLOR_OPTIONS:
            self.scale_bar_line_color_combo.addItem(label, value)
            self.scale_bar_text_color_combo.addItem(label, value)
        self.scale_bar_text_position_combo = QComboBox()
        self.scale_bar_text_position_combo.addItem("Above", "above")
        self.scale_bar_text_position_combo.addItem("Below", "below")
        self.scale_bar_apply_current_button = QPushButton("Apply Scale Bar")
        self.scale_bar_apply_all_button = QPushButton("Apply to All Images")
        self.scale_bar_remove_current_button = QPushButton("Remove Scale Bar")
        self.scale_bar_remove_all_button = QPushButton("Remove from All Images")
        self.scale_bar_apply_current_button.clicked.connect(lambda: self._apply_scale_bar(current_only=True))
        self.scale_bar_apply_all_button.clicked.connect(lambda: self._apply_scale_bar(current_only=False))
        self.scale_bar_remove_current_button.clicked.connect(lambda: self._remove_scale_bar(current_only=True))
        self.scale_bar_remove_all_button.clicked.connect(lambda: self._remove_scale_bar(current_only=False))
        from ui.widgets.calibration_controls import add_scale_appearance_rows
        add_scale_appearance_rows(self, form)

    def _scale_bar_template_from_controls(self) -> dict[str, object]:
        layout=self.panel.data.get("ihc_layout",{}) if self.panel is not None else {}
        target=self.scale_target_combo.currentData()
        state=next((s for s in layout.get('scale_bars',[]) if s.get('target_id')==target),{})
        return normalize_scale_bar_template(
            {
                **dict(layout.get('scale_bar_template') or {}),
                **dict(state.get('template') or {}),
                "label_length_um": self.scale_bar_length_spin.value(),
                "font_family": self.scale_bar_font_combo.currentFont().family(),
                "font_size": self.scale_bar_font_size_spin.value(),
                "line_thickness": self.scale_bar_line_width_spin.value(),
                "line_color": str(self.scale_bar_line_color_combo.currentData() or "#111111"),
                "text_color": str(self.scale_bar_text_color_combo.currentData() or "#111111"),
                "text_position": self.scale_bar_text_position_combo.currentData(),
            }
        )

    def _scale_bar_target_ids(self, current_only: bool) -> list[str]:
        if self.panel is None:
            return []
        if current_only:
            target = self.scale_target_combo.currentData()
            return [str(target)] if target else []
        return [str(image["uid"]) for image in self.panel.images()]

    def _apply_scale_bar(self, *, current_only: bool) -> None:
        if self.panel is None:
            return
        from ui.widgets.calibration_controls import apply_target_scale_style, validate_import_scale
        targets = self._scale_bar_target_ids(current_only)
        images = [image for image in self.panel.images() if str(image['uid']) in targets]
        if not validate_import_scale(self, images):
            return
        template = self._scale_bar_template_from_controls()
        manual = self.scale_bar_manual_um_per_px_spin.value() if self.current_step != 0 else 0
        layout = self.panel.data.setdefault("ihc_layout", {})
        apply_target_scale_style(layout, "scale_bars", self._scale_bar_target_ids(current_only), template, manual)
        self._refresh_layout_after_scale_bar_change()
        self._sync_scale_appearance_controls()

    def _remove_scale_bar(self, *, current_only: bool) -> None:
        if self.panel is None:
            return
        layout = self.panel.data.setdefault("ihc_layout", {})
        existing = {str(item.get("target_id", "")): dict(item) for item in layout.get("scale_bars", []) if isinstance(item, dict)}
        for target_id in self._scale_bar_target_ids(current_only):
            state = dict(existing.get(target_id, {"target_id": target_id}))
            state["enabled"] = False
            existing[target_id] = state
        layout["scale_bars"] = list(existing.values())
        self._refresh_layout_after_scale_bar_change()

    def _refresh_layout_after_scale_bar_change(self):
        self.canvas._refresh_image_display()

    def set_roi_selection_enabled(self, enabled: bool) -> None:
        self.canvas.set_roi_selection_enabled(enabled)

    def set_point_selection_enabled(self, enabled: bool) -> None:
        self.canvas.set_point_selection_enabled(enabled)

    def set_roi_rect(self, rect: QRect | None) -> None:
        self.canvas.set_roi_rect(rect)

    def set_current_roi(self, rect: QRect | None) -> None:
        self.set_roi_rect(rect)

    def current_roi(self) -> QRect | None:
        return self.canvas.current_roi_rect()

    def clear_roi_rect(self) -> None:
        self.canvas.clear_roi_rect()

    def set_example_markers(self, markers: list[dict[str, object]] | None) -> None:
        self.canvas.set_example_markers(markers)

    def dragEnterEvent(self, event) -> None:
        if ihc_dropped_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if ihc_dropped_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        paths = ihc_dropped_paths(event.mimeData())
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)
