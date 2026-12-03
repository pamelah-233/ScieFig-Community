from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, QItemSelectionModel, QSettings, QSignalBlocker, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSlider,
    QVBoxLayout, QWidget,
)

from core.image_analysis.browser_color import (
    color_profile, correct_rgb, load_rgb, write_corrected_png,
)
from core.image_browser import rgb_to_qimage
from core.utils.i18n import bind_i18n, retranslate_combo, tr
from core.utils.image_formats import COMMON_RASTER_SUFFIXES, WHOLE_SLIDE_SUFFIXES, compound_suffix, image_filter
from core.utils.recent_directory import recent_directory, remember_directory


_MODES = {"he": "color_he", "match": "color_generic", "white": "color_white"}
_FOCUS_METHODS = {"adaptive": "focus_adaptive", "wiener": "focus_wiener", "restormer": "focus_restormer"}
_RESTORMER_MODEL_PAGE = "https://huggingface.co/spaces/swzamir/Restormer/blob/main/single_image_defocus_deblurring.pt"
_RESTORMER_WEIGHTS_SETTING = "browser/restormer_weights"


class ImageBrowserColorController(QObject):
    progress = pyqtSignal(int, int)

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._tool = None
        self._strength_by_tool = {"color": 100, "focus": 35}
        self.reference = None
        self.profile = None
        self._reference_token = 0
        self._preview_token = 0
        self._preview_running = False
        self._exporting = False
        self._reference_label = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(140)
        self._timer.timeout.connect(self._start_preview)
        self.progress.connect(self._progress_changed)

        self.actions = QWidget()
        actions = QVBoxLayout(self.actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(4)
        self.count_label = bind_i18n(QLabel(), "color_select_targets_hint", "toolTip")
        self.count_label.setWordWrap(True)
        self.count_label.setObjectName("ImageBrowserColorSelection")
        actions.addWidget(self.count_label)
        buttons = QHBoxLayout()
        self.toggle = bind_i18n(QPushButton(), "color_batch")
        self.toggle.setObjectName("ImageBrowserBatchColorButton")
        self.focus_toggle = bind_i18n(QPushButton(), "focus_batch")
        self.focus_toggle.setObjectName("ImageBrowserFocusButton")
        for tool, button in (("color", self.toggle), ("focus", self.focus_toggle)):
            button.setCheckable(True)
            button.toggled.connect(lambda checked, name=tool: self._toggle(name, checked))
            buttons.addWidget(button, 1)
        actions.addLayout(buttons)

        self.panel = QWidget()
        self.panel.setObjectName("ImageBrowserBatchColorSettings")
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("ImageBrowserColorScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        panel_layout.addWidget(scroll, 1)
        settings = QWidget()
        scroll.setWidget(settings)
        layout = QVBoxLayout(settings)
        layout.setContentsMargins(0, 0, 0, 0)
        self.focus_hint = bind_i18n(QLabel(), "focus_hint")
        self.focus_hint.setWordWrap(True)
        self.focus_hint.hide()
        self.focus_options = QWidget()
        focus_layout = QVBoxLayout(self.focus_options)
        focus_layout.setContentsMargins(0, 0, 0, 0)
        focus_layout.addWidget(bind_i18n(QLabel(), "focus_method"))
        self.focus_method = QComboBox()
        self.focus_method.setObjectName("ImageBrowserFocusMethod")
        for method, key in _FOCUS_METHODS.items():
            self.focus_method.addItem(tr(key), method)
        focus_layout.addWidget(self.focus_method)
        focus_layout.addWidget(self.focus_hint)
        self.restormer_options = QWidget()
        restormer_layout = QVBoxLayout(self.restormer_options)
        restormer_layout.setContentsMargins(0, 0, 0, 0)
        self.restormer_file = QLabel()
        self.restormer_file.setTextFormat(Qt.TextFormat.PlainText)
        self.restormer_file.setWordWrap(True)
        restormer_layout.addWidget(self.restormer_file)
        choose_model = bind_i18n(QPushButton(), "focus_model_choose")
        choose_model.clicked.connect(self._choose_restormer_model)
        restormer_layout.addWidget(choose_model)
        download_model = bind_i18n(QPushButton(), "focus_model_download")
        download_model.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(_RESTORMER_MODEL_PAGE)))
        restormer_layout.addWidget(download_model)
        focus_layout.addWidget(self.restormer_options)
        self.focus_options.hide()
        layout.addWidget(self.focus_options)
        self.mode_label = bind_i18n(QLabel(), "color_mode")
        layout.addWidget(self.mode_label)
        self.mode = QComboBox()
        self.mode.setObjectName("ImageBrowserColorMode")
        for key, text in _MODES.items():
            self.mode.addItem(tr(text), key)
        layout.addWidget(self.mode)
        self.reference_panel = QWidget()
        reference_layout = QVBoxLayout(self.reference_panel)
        reference_layout.setContentsMargins(0, 0, 0, 0)
        reference_layout.addWidget(bind_i18n(QLabel(), "color_reference"))
        reference_row = QHBoxLayout()
        self.reference_thumbnail = QLabel()
        self.reference_thumbnail.setFixedSize(60, 44)
        self.reference_thumbnail.setObjectName("ImageBrowserColorReferenceThumb")
        self.reference_thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        reference_row.addWidget(self.reference_thumbnail)
        self.reference_name = QLabel()
        self.reference_name.setWordWrap(True)
        self.reference_name.setTextFormat(Qt.TextFormat.PlainText)
        reference_row.addWidget(self.reference_name, 1)
        reference_layout.addLayout(reference_row)
        buttons = QHBoxLayout()
        self.current_reference = bind_i18n(QPushButton(), "color_use_current")
        self.current_reference.clicked.connect(self._use_current)
        buttons.addWidget(self.current_reference)
        self.file_reference = bind_i18n(QPushButton(), "color_choose_reference")
        self.file_reference.clicked.connect(self._choose_reference)
        buttons.addWidget(self.file_reference)
        reference_layout.addLayout(buttons)
        layout.addWidget(self.reference_panel)

        strength_row = QHBoxLayout()
        self.strength_label = bind_i18n(QLabel(), "color_strength")
        strength_row.addWidget(self.strength_label, 1)
        self.strength_value = QLabel("100%")
        strength_row.addWidget(self.strength_value)
        layout.addLayout(strength_row)
        self.strength = QSlider(Qt.Orientation.Horizontal)
        self.strength.setObjectName("ImageBrowserColorStrength")
        self.strength.setRange(0, 100)
        self.strength.setValue(100)
        self.strength.setAccessibleName(tr("color_strength"))
        layout.addWidget(self.strength)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addStretch(1)
        panel_layout.addWidget(self.status)
        self.export = QPushButton()
        self.export.setObjectName("ImageBrowserColorExport")
        self.export.clicked.connect(self._choose_export)
        panel_layout.addWidget(self.export)
        note = bind_i18n(QLabel(), "color_export_note")
        note.setWordWrap(True)
        panel_layout.addWidget(note)

        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.focus_method.currentIndexChanged.connect(lambda _index: self.preview_changed())
        self.strength.valueChanged.connect(self._strength_changed)
        self.refresh()

    def retranslate(self):
        retranslate_combo(self.mode, {mode: tr(key) for mode, key in _MODES.items()})
        retranslate_combo(self.focus_method, {method: tr(key) for method, key in _FOCUS_METHODS.items()})
        if self._reference_label is not None:
            self._mark_reference()
        self.refresh()

    def _paths(self):
        return [
            Path(item.data(Qt.ItemDataRole.UserRole))
            for item in sorted(self.browser.thumbnail_list.selectedItems(), key=self.browser.thumbnail_list.row)
            if compound_suffix(item.data(Qt.ItemDataRole.UserRole)) not in WHOLE_SLIDE_SUFFIXES
        ]

    @property
    def active(self):
        return self._tool is not None

    def _operation_mode(self):
        return "focus" if self._tool == "focus" else self.mode.currentData()

    def _needs_reference(self):
        return self._operation_mode() in {"he", "match"}

    def _targets(self, paths):
        if self._needs_reference():
            return [path for path in paths if path != self.reference]
        return paths

    def _restormer_weights(self):
        path = QSettings("ScieFig", "ScieFig").value(_RESTORMER_WEIGHTS_SETTING, "", type=str)
        return Path(path) if path and Path(path).is_file() else None

    def _choose_restormer_model(self):
        path, _ = QFileDialog.getOpenFileName(self.panel, tr("focus_model_choose"), recent_directory(), "TorchScript (*.pt)")
        if path:
            QSettings("ScieFig", "ScieFig").setValue(_RESTORMER_WEIGHTS_SETTING, path)
            self.preview_changed()

    def _requires_model(self):
        return self._tool == "focus" and self.focus_method.currentData() == "restormer"

    def refresh(self):
        paths = self._paths()
        targets = self._targets(paths)
        self.toggle.setEnabled(bool(paths) or self.active)
        self.focus_toggle.setEnabled(bool(paths) or self.active)
        self.current_reference.setEnabled(self.browser.thumbnail_list.currentItem() is not None)
        self.count_label.setText(
            tr("color_selection_ready").format(selected=len(paths), targets=len(targets))
            if self.active else tr("color_selected").format(count=len(paths))
        )
        self.export.setText(tr("focus_export" if self._tool == "focus" else "color_export").format(count=len(targets)))
        requires_model = self._requires_model()
        self.restormer_options.setVisible(requires_model)
        self.export.setEnabled(bool(targets) and not self._exporting and (
            not self._needs_reference() or self.profile is not None
        ) and (not requires_model or self._restormer_weights() is not None))
        if self._tool == "focus":
            method = self.focus_method.currentData()
            self.focus_hint.setText(tr({"adaptive": "focus_hint", "wiener": "focus_wiener_hint",
                                        "restormer": "focus_restormer_hint"}[method]))
        if requires_model:
            weights = self._restormer_weights()
            self.restormer_file.setText(weights.name if weights else tr("focus_model_required"))
            self.restormer_file.setToolTip(str(weights) if weights else "")
        self.reference_name.setText(self.reference.name if self.reference else tr("color_reference_required"))
        self.reference_name.setToolTip(str(self.reference) if self.reference else "")

    def _toggle(self, tool, enabled):
        if not enabled and self._tool != tool:
            return
        if self._tool is not None:
            self._strength_by_tool[self._tool] = self.strength.value()
        self._tool = tool if enabled else None
        focus = self._tool == "focus"
        if enabled:
            other = self.toggle if focus else self.focus_toggle
            with QSignalBlocker(other):
                other.setChecked(False)
            with QSignalBlocker(self.strength):
                self.strength.setValue(self._strength_by_tool[tool])
            self.strength_value.setText(f"{self.strength.value()}%")
        strength_key = "focus_strength" if focus else "color_strength"
        bind_i18n(self.strength_label, strength_key)
        self.strength.setAccessibleName(tr(strength_key))
        self.mode_label.setVisible(not focus)
        self.mode.setVisible(not focus)
        self.reference_panel.setVisible(self._needs_reference())
        self.focus_options.setVisible(focus)
        self.focus_hint.setVisible(focus)
        self._mark_reference()
        thumbnails = self.browser.thumbnail_list
        thumbnails.setIconSize(QSize(104, 78) if enabled else QSize(176, 132))
        thumbnails.setGridSize(QSize(124, 106) if enabled else QSize())
        thumbnails.setProperty("colorBatchActive", enabled)
        thumbnails.style().unpolish(thumbnails)
        thumbnails.style().polish(thumbnails)
        if thumbnails.currentItem() is not None:
            thumbnails.scrollToItem(thumbnails.currentItem())
        self.browser.canvas.set_color_tools_visible(enabled, focus=focus)
        self.browser.settings_pages.setCurrentWidget(self.panel if enabled else self.browser.settings_scroll)
        self.preview_changed()

    def reset(self):
        self.toggle.setChecked(False)
        self.focus_toggle.setChecked(False)
        self._clear_reference()
        self.preview_changed()

    def _clear_reference(self):
        if self._reference_label is not None:
            item, text = self._reference_label
            item.setText(text)
            self._reference_label = None
        self.reference = self.profile = None
        self.reference_thumbnail.clear()
        self._reference_token += 1
        if self._tool != "focus" and not self._exporting:
            self.status.clear()

    def _mark_reference(self):
        if self._reference_label is not None:
            item, text = self._reference_label
            item.setText(text)
            self._reference_label = None
        if self.reference is not None and self._needs_reference():
            item = self.browser._item_for_path(self.reference)
            if item is not None:
                self._reference_label = (item, item.text())
                item.setText(tr("color_reference_prefix").format(name=item.text()))

    def _mode_changed(self):
        mode = self.mode.currentData()
        self.reference_panel.setVisible(self._needs_reference())
        if self.reference is not None and mode != "white":
            self.set_reference(self.reference)
        else:
            self._reference_token += 1
            self._mark_reference()
            self.preview_changed()

    def _strength_changed(self, value):
        self.strength_value.setText(f"{value}%")
        self.preview_changed(keep_display=True)

    def _use_current(self):
        item = self.browser.thumbnail_list.currentItem()
        if item is not None:
            self.set_reference(Path(item.data(Qt.ItemDataRole.UserRole)))

    def _choose_reference(self):
        path, _ = QFileDialog.getOpenFileName(
            self.panel, tr("color_choose_reference"), recent_directory(),
            image_filter(tr("color_rgb_files"), COMMON_RASTER_SUFFIXES),
        )
        if path:
            self.set_reference(Path(path))

    def set_reference(self, path):
        self._clear_reference()
        self.reference = path
        self._mark_reference()
        self.preview_changed()
        if self._tool != "focus" and not self._exporting:
            self.status.setText(tr("color_reading_reference"))
        mode = self.mode.currentData()

        def prepare():
            rgb = load_rgb(path)
            profile = color_profile(rgb, mode)
            step = max(1, max(rgb.shape[:2]) // 120)
            icon = rgb[::step, ::step]
            thumb = rgb_to_qimage(icon).scaled(60, 44, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation)
            return profile, thumb

        self.browser._start_job(self._reference_token, "color_reference", path, prepare)

    def _focus_preview_target(self):
        if self._tool != "color" or self.browser._requested_path != self.reference:
            return
        thumbnails = self.browser.thumbnail_list
        selected = next((path for path in self._targets(self._paths())
                         if compound_suffix(path) in COMMON_RASTER_SUFFIXES), None)
        item = self.browser._item_for_path(selected) if selected is not None else None
        if item is None:
            count = thumbnails.count()
            current = thumbnails.currentRow()
            for offset in range(1, count):
                candidate = thumbnails.item((current + offset) % count)
                path = candidate.data(Qt.ItemDataRole.UserRole)
                if path and compound_suffix(path) in COMMON_RASTER_SUFFIXES:
                    item = candidate
                    break
        if item is not None:
            thumbnails.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
            thumbnails.scrollToItem(item)

    def preview_changed(self, *, keep_display=False):
        self._preview_token += 1
        self._timer.stop()
        if not keep_display:
            self.browser.canvas.set_color_preview(None)
        self.refresh()
        if self._ready_to_preview() and not self._preview_running:
            self._timer.start()
        elif not self._exporting and (not self.active or not self._needs_reference() or self.profile is not None):
            if self.active and self._needs_reference() and self.browser._requested_path == self.reference:
                self.status.setText(tr("color_reference_view"))
            else:
                self.status.clear()

    def _ready_to_preview(self):
        path = self.browser._cached_path
        return bool(
            self.active and path is not None and path == self.browser._requested_path
            and (not self._needs_reference() or (self.profile is not None and path != self.reference))
            and (not self._requires_model() or self._restormer_weights() is not None)
        )

    def _start_preview(self):
        if not self._ready_to_preview():
            return
        path = self.browser._cached_path
        mode, strength, profile = self._operation_mode(), self.strength.value(), self.profile
        focus = mode == "focus"
        method = self.focus_method.currentData()
        weights = self._restormer_weights() if self._requires_model() else None
        self._preview_running = True
        if not self._exporting:
            self.status.setText(tr("focus_previewing" if focus else "color_previewing"))

        def prepare():
            rgb = load_rgb(path, require_color=not focus)
            result = correct_rgb(rgb, mode, strength, profile, preview_size=None if focus else 1600,
                                 focus_method=method, restormer_weights=weights)
            return rgb_to_qimage(result)

        self.browser._start_job(self._preview_token, "color_preview", path, prepare)

    def _choose_export(self):
        title = "focus_output_folder" if self._tool == "focus" else "color_output_folder"
        folder = QFileDialog.getExistingDirectory(self.panel, tr(title), recent_directory())
        if folder:
            remember_directory(folder)
            self.export_to(Path(folder))

    def export_to(self, folder):
        paths = self._targets(self._paths())
        mode, strength, profile = self._operation_mode(), self.strength.value(), self.profile
        focus = mode == "focus"
        method = self.focus_method.currentData()
        weights = self._restormer_weights() if self._requires_model() else None
        if self._exporting or not paths or (self._needs_reference() and profile is None):
            return
        if self._requires_model() and weights is None:
            return
        self._exporting = True
        self.refresh()
        self._progress_changed(0, len(paths))

        def export():
            successes, failures = [], []
            for index, path in enumerate(paths, 1):
                try:
                    rgb = load_rgb(path, require_color=not focus)
                    rgb = correct_rgb(rgb, mode, strength, profile, focus_method=method, restormer_weights=weights)
                    successes.append(write_corrected_png(rgb, path, folder, focus=focus, focus_method=method))
                except Exception as exc:
                    failures.append((path, str(exc) or type(exc).__name__))
                self.progress.emit(index, len(paths))
            return successes, failures, focus

        self.browser._start_job(0, "color_export", folder, export)

    def _progress_changed(self, done, total):
        if self._exporting:
            self.status.setText(tr("color_progress").format(done=done, total=total))

    def worker_finished(self, token, kind, result=None, error=None):
        if kind == "color_reference":
            if token != self._reference_token:
                return
            if error:
                self._clear_reference()
                self.refresh()
                if self._tool != "focus" and not self._exporting:
                    self.status.setText(tr(error))
                return
            self.profile, thumbnail = result
            self.reference_thumbnail.setPixmap(QPixmap.fromImage(thumbnail))
            if self._tool == "color":
                if not self._exporting:
                    self.status.clear()
                self._focus_preview_target()
                self.preview_changed()
        elif kind == "color_preview":
            self._preview_running = False
            if token != self._preview_token:
                if self._ready_to_preview():
                    self._timer.start()
                return
            self.browser.canvas.set_color_preview(None if error else QPixmap.fromImage(result))
            if not self._exporting:
                self.status.setText(tr(error) if error else "")
        elif kind == "color_export":
            self._exporting = False
            self.refresh()
            if error:
                self.status.setText(tr(error))
                return
            successes, failures, focus = result
            summary = tr("color_finished").format(written=len(successes), skipped=len(failures))
            self.status.setText(summary)
            self.browser.status_changed.emit(summary)
            if failures:
                dialog = QMessageBox(self.panel)
                dialog.setWindowTitle(tr("focus_batch" if focus else "color_batch"))
                dialog.setText(summary)
                dialog.setDetailedText("\n".join(f"{path.name}: {tr(reason)}" for path, reason in failures))
                dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
                dialog.open()
