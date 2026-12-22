from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core.analysis.cck8 import (
    CCK8ImportError, build_cck8_figure, cck8_control, cck8_groups, load_cck8_workbook, summarize_cck8,
)
from core.utils.i18n import bind_i18n, retranslate_bound_widgets, tr, trf
from core.utils.recent_directory import recent_directory, remember_file_directory
from ui.export_menu import FIGURE_DIALOG_FILTER, apply_selected_figure_suffix, suggested_export_path
from ui.widgets.measurement_excel_export import EXCEL_VALUE_ROLE, measurement_excel_button


class CCK8Workspace(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.state = {}
        self._figure = self._canvas = None
        self._chart_layout = QVBoxLayout(self)
        self._chart_layout.setContentsMargins(12, 12, 12, 12)
        self._message = bind_i18n(QLabel(), "cck8_start")
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)
        self._chart_layout.addWidget(self._message, 1)
        self.setAcceptDrops(True)

        self.side_panel = QWidget()
        self.side_panel.setObjectName("CCK8WorkflowRightPanel")
        layout = QVBoxLayout(self.side_panel)
        layout.setContentsMargins(10, 10, 10, 10)
        self.import_button = bind_i18n(QPushButton(), "cck8_import")
        self.import_button.setObjectName("PrimaryButton")
        layout.addWidget(self.import_button)
        self.import_button.clicked.connect(self.choose_file)

        self.source_label = QLabel()
        self.source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.source_label.setWordWrap(True)
        self.source_label.setObjectName("DimLabel")
        layout.addWidget(self.source_label)

        self.options = QWidget()
        form = QFormLayout(self.options)
        form.setContentsMargins(0, 0, 0, 0)
        self.sheet_combo = QComboBox()
        self.mode_combo = QComboBox()
        self.control_combo = QComboBox()
        form.addRow(bind_i18n(QLabel(), "cck8_sheet"), self.sheet_combo)
        form.addRow(bind_i18n(QLabel(), "cck8_display"), self.mode_combo)
        self.control_label = bind_i18n(QLabel(), "cck8_control")
        form.addRow(self.control_label, self.control_combo)
        for combo in (self.sheet_combo, self.mode_combo, self.control_combo):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
        self.sheet_combo.currentIndexChanged.connect(self._sheet_changed)
        self.mode_combo.currentIndexChanged.connect(self._settings_changed)
        self.control_combo.currentIndexChanged.connect(self._settings_changed)
        layout.addWidget(self.options)

        self.table = QTableWidget(0, 5)
        self.table.setProperty("workflowGroupTable", True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(24)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column, width in ((2, 32), (3, 54), (4, 54)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(column, width)
        self.table.setMinimumHeight(110)
        layout.addWidget(self.table, 1)
        self.export_excel_button = measurement_excel_button(
            self.side_panel, [("CCK-8", self.table, (2, 3, 4))], "CCK-8.xlsx",
        )
        layout.addWidget(self.export_excel_button)
        from ui.labels import label
        self.layout_button=QPushButton(label('进入 Layout','Open Layout'))
        self.layout_button.setObjectName('CCK8OpenResultLayout')
        self.layout_button.clicked.connect(self.open_layout)
        layout.addWidget(self.layout_button)
        self.hint = bind_i18n(QLabel(), "cck8_format_hint")
        self.hint.setObjectName("DimLabel")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.retranslate()

    @property
    def preset(self) -> str:
        return self.state.get("preset", "Nature")

    def bind_project(self) -> None:
        self.state = self.window._active_qpcr_panel().data.get("cck8", {})
        self._populate()

    def open_layout(self):
        from core.analysis.cck8_layout import enable_layout
        panel=self.window._active_qpcr_panel()
        sheets=self.state.get('sheets',[])
        index=self.sheet_combo.currentIndex()
        if not 0<=index<len(sheets):
            return
        enable_layout(panel)
        self.window.results.enter(panel,'cck8_plot:'+sheets[index]['layout_id'],result_family='cck8')

    def retranslate(self) -> None:
        from ui.labels import label
        self.layout_button.setText(label('进入 Layout','Open Layout'))
        retranslate_bound_widgets(self.side_panel)
        self.table.setHorizontalHeaderLabels([tr("cck8_group"), tr("cck8_x"), "n", tr("cck8_mean"), "SEM"])
        self._populate()

    def _populate(self) -> None:
        sheets = self.state.get("sheets", [])
        source = self.state.get("source", "")
        skipped = sheets[0].get("skipped_sheets", []) if sheets else []
        if skipped:
            source += "\n" + trf("cck8_sheets_skipped", sheets=", ".join(skipped))
        self.source_label.setText(source)
        self.source_label.setVisible(bool(sheets))
        self.options.setVisible(bool(sheets))
        self.table.setVisible(bool(sheets))
        self.hint.setVisible(not sheets)
        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        self.sheet_combo.addItems([sheet["name"] for sheet in sheets])
        self.sheet_combo.setCurrentIndex(self.state.get("sheet", 0))
        self.sheet_combo.blockSignals(False)
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        for mode in ("raw", "corrected", "relative"):
            self.mode_combo.addItem(tr(f"cck8_{mode}"), mode)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self.state.get("mode", "raw"))))
        self.mode_combo.blockSignals(False)
        self._populate_control()
        self._render()

    def _populate_control(self) -> None:
        index = self.sheet_combo.currentIndex()
        groups = cck8_groups(self.state["sheets"][index]) if index >= 0 else []
        selected = self.state.get("control", "")
        if selected not in groups:
            selected = cck8_control(groups)
        self.control_combo.blockSignals(True)
        self.control_combo.clear()
        self.control_combo.addItem(tr("cck8_choose_control"), "")
        for group in groups:
            self.control_combo.addItem(group, group)
        self.control_combo.setCurrentIndex(max(0, self.control_combo.findData(selected)))
        self.control_combo.blockSignals(False)

    def _sheet_changed(self, index: int) -> None:
        if index >= 0:
            self.state["sheet"] = index
            self._populate_control()
            self._settings_changed()

    def _settings_changed(self) -> None:
        if not self.state:
            return
        self.state["mode"] = self.mode_combo.currentData()
        self.state["control"] = self.control_combo.currentData()
        self.window.project.touch()
        self._render()

    def set_preset(self, preset: str) -> None:
        if not self.state or self.preset == preset:
            return
        self.state["preset"] = preset
        self.window.project.touch()
        self._render()

    def _render(self) -> None:
        if self._canvas is not None:
            self._chart_layout.removeWidget(self._canvas)
            self._canvas.hide()
            self._canvas.deleteLater()
            self._figure = self._canvas = None
        self.table.setRowCount(0)
        self.export_excel_button.setEnabled(False)
        self.layout_button.setEnabled(False)
        index = self.sheet_combo.currentIndex()
        mode = self.mode_combo.currentData()
        self.control_label.setVisible(mode == "relative")
        self.control_combo.setVisible(mode == "relative")
        self._message.setText(tr("cck8_start"))
        self._message.show()
        if index < 0:
            return
        sheet = self.state["sheets"][index]
        try:
            summary = summarize_cck8(sheet, mode, self.control_combo.currentData())
        except CCK8ImportError as exc:
            self._message.setText(trf(f"cck8_error_{exc.reason}", **exc.context))
            return

        self.table.setColumnHidden(1, not sheet["axis"])
        y_label = tr(f"cck8_y_{mode}")
        self.table.setHorizontalHeaderLabels([
            tr("cck8_group"), sheet["x_label"] or tr("cck8_x"), "n", f"{tr('cck8_mean')} ({y_label})", "SEM",
        ])
        self.table.setRowCount(len(summary))
        for i, row in enumerate(summary):
            sem = row["sem"]
            values = (row["group"], row["x"] or "", str(row["n"]), f"{row['mean']:.4g}",
                      f"{sem:.4g}" if sem is not None else "–")
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(i, j, item)
            self.table.item(i, 3).setData(EXCEL_VALUE_ROLE, row["mean"])
            if sem is not None:
                self.table.item(i, 4).setData(EXCEL_VALUE_ROLE, sem)
        self.export_excel_button.setEnabled(bool(summary))
        self.layout_button.setEnabled(bool(summary))

        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

        self._figure = build_cck8_figure(sheet, summary, self.preset, y_label,
                                         sheet["x_label"] or tr("cck8_x" if sheet["axis"] else "cck8_group"))
        self._canvas = FigureCanvasQTAgg(self._figure)
        self._chart_layout.addWidget(self._canvas, 1)
        self._message.hide()

    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("cck8_import"), recent_directory(), "Excel (*.xlsx *.xlsm *.xls)")
        if path:
            self.import_file(path)

    def import_file(self, path: str) -> bool:
        try:
            sheets = load_cck8_workbook(path)
        except CCK8ImportError as exc:
            QMessageBox.warning(self, tr("cck8_import"), trf(f"cck8_error_{exc.reason}", **exc.context))
            return False
        except Exception as exc:
            QMessageBox.warning(self, tr("cck8_import"), trf("cck8_error_read", error=exc))
            return False
        source = Path(path).name
        preset = self.window.v9_shell.style_preset_combo.currentText() or self.preset
        self.state = {"source": source, "sheets": sheets, "preset": preset, "sheet": 0, "mode": "raw"}
        self.window._active_qpcr_panel().data["cck8"] = self.state
        self.window.project.append_audit("import_cck8", source)
        remember_file_directory(path)
        self._populate()
        self.window.statusBar().showMessage(trf("cck8_imported", name=source), 5000)
        return True

    def dragEnterEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile() and Path(urls[0].toLocalFile()).suffix.lower() in {".xlsx", ".xlsm", ".xls"}:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.import_file(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()

    def export_figure(self) -> None:
        if self._figure is None:
            QMessageBox.information(self, tr("export_figure"), tr("cck8_no_figure"))
            return
        path, selected = QFileDialog.getSaveFileName(
            self, tr("export_figure"), suggested_export_path("CCK-8.pdf"), FIGURE_DIALOG_FILTER,
        )
        if not path:
            return
        target = Path(apply_selected_figure_suffix(path, selected))
        try:
            from matplotlib import rc_context

            with rc_context({"svg.fonttype": "none", "pdf.fonttype": 42}):
                self._figure.savefig(target, dpi=600)
        except (OSError, ValueError) as exc:
            self.window._report_export_failure(tr("export_figure"), exc)
            return
        remember_file_directory(target)
        self.window.statusBar().showMessage(trf("exported_file_status", name=target.name), 4000)
