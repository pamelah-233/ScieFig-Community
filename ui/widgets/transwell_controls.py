from __future__ import annotations

from PyQt6.QtCore import QSignalBlocker, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHeaderView, QLabel, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core.image_analysis.transwell import (
    DEFAULT_TRANSWELL_ALGORITHM, DEFAULT_TRANSWELL_MIN_AREA_PX, DEFAULT_TRANSWELL_SENSITIVITY,
    TRANSWELL_ALGORITHMS,
)
from core.utils.i18n import bind_i18n, tr, trf


class TranswellControls(QWidget):
    image_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        hint = bind_i18n(QLabel(), "transwell_hint")
        hint.setWordWrap(True)
        hint.setObjectName("DimLabel")
        layout.addWidget(hint)

        self.scope = QComboBox()
        self.scope.addItem("", "current")
        self.scope.addItem("", "all")
        self.algorithm = QComboBox()
        for algorithm in TRANSWELL_ALGORITHMS:
            self.algorithm.addItem("", algorithm)
        bind_i18n(self.algorithm, "transwell_algorithm_hint", "toolTip")
        self.sensitivity = QSpinBox()
        self.sensitivity.setRange(1, 100)
        self.sensitivity.setValue(DEFAULT_TRANSWELL_SENSITIVITY)
        self.minimum_area = QSpinBox()
        self.minimum_area.setRange(1, 1000000)
        self.minimum_area.setValue(DEFAULT_TRANSWELL_MIN_AREA_PX)
        form = QFormLayout()
        form.addRow(bind_i18n(QLabel(), "transwell_scope"), self.scope)
        form.addRow(bind_i18n(QLabel(), "transwell_algorithm"), self.algorithm)
        form.addRow(bind_i18n(QLabel(), "transwell_sensitivity"), self.sensitivity)
        form.addRow(bind_i18n(QLabel(), "transwell_min_area"), self.minimum_area)
        layout.addLayout(form)

        self.run_button = bind_i18n(QPushButton(), "transwell_measure")
        self.run_button.setObjectName("PrimaryButton")
        self.run_button.setEnabled(False)
        layout.addWidget(self.run_button)
        self.table = QTableWidget(0, 3)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setMinimumSectionSize(40)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setFixedHeight(181)
        self.table.currentCellChanged.connect(self._select_row)
        layout.addWidget(self.table)
        self.status = QLabel()
        self.status.setObjectName("DimLabel")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.export_button = bind_i18n(QPushButton(), "export_results_csv")
        self.export_button.setEnabled(False)
        layout.addWidget(self.export_button)
        self.retranslate()

    def retranslate(self) -> None:
        self.scope.setItemText(0, tr("transwell_current_field"))
        self.scope.setItemText(1, tr("transwell_all_fields"))
        for index, algorithm in enumerate(TRANSWELL_ALGORITHMS):
            self.algorithm.setItemText(index, tr(f"transwell_algorithm_{algorithm}"))
        self.table.setHorizontalHeaderLabels(
            [tr("transwell_field"), tr("transwell_count"), tr("transwell_stain_percent")]
        )

    def settings(self) -> dict[str, int | str]:
        return {"sensitivity": self.sensitivity.value(), "min_area_px": self.minimum_area.value(),
                "algorithm": self.algorithm.currentData()}

    def set_settings(self, settings: dict) -> None:
        with QSignalBlocker(self.algorithm), QSignalBlocker(self.sensitivity), QSignalBlocker(self.minimum_area):
            index = self.algorithm.findData(settings.get("algorithm", DEFAULT_TRANSWELL_ALGORITHM))
            self.algorithm.setCurrentIndex(max(0, index))
            self.sensitivity.setValue(settings.get("sensitivity", DEFAULT_TRANSWELL_SENSITIVITY))
            self.minimum_area.setValue(settings.get("min_area_px", DEFAULT_TRANSWELL_MIN_AREA_PX))

    def refresh(self, images: list[dict], results: dict, active_uid: str, busy: bool) -> None:
        current = results.get(active_uid)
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
                count = "—" if result is None else str(result["cell_count"])
                area = "—" if result is None else f'{result["stained_area_percent"]:.2f}'
                count_item = QTableWidgetItem(count)
                if result is not None:
                    algorithm = result.get("algorithm", DEFAULT_TRANSWELL_ALGORITHM)
                    count_item.setToolTip(tr(f"transwell_algorithm_{algorithm}"))
                self.table.setItem(row, 1, count_item)
                self.table.setItem(row, 2, QTableWidgetItem(area))
                if uid == active_uid:
                    self.table.selectRow(row)
        if busy:
            self.status.setText(tr("transwell_running"))
        elif current is None:
            self.status.setText(tr("transwell_no_result" if images else "transwell_import_first"))
        else:
            algorithm = current.get("algorithm", DEFAULT_TRANSWELL_ALGORITHM)
            self.status.setText(trf("transwell_result_settings", algorithm=tr(f"transwell_algorithm_{algorithm}"),
                                    sensitivity=current["sensitivity"], area=current["min_area_px"]))

    def _select_row(self, row: int, *_args) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            self.image_selected.emit(str(item.data(Qt.ItemDataRole.UserRole)))
