from pathlib import Path

import numpy as np
import pytest
from openpyxl import Workbook
from PIL import Image
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from core.analysis.cck8 import summarize_cck8
from core.image_analysis.scratch_assay import move_scratch_boundary
from core.models import Project, QPCRPanel
from core.parsers.qpcr_parser import parse_qpcr_file
from ui.main_window import MainWindow


@pytest.fixture
def window(qt_application, monkeypatch):
    def unexpected_dialog(*args):
        pytest.fail(f"Unexpected dialog: {args[1:]}")

    monkeypatch.setattr(QMessageBox, "warning", unexpected_dialog)
    monkeypatch.setattr(QMessageBox, "critical", unexpected_dialog)
    widget = MainWindow(resources_dir=Path(__file__).resolve().parents[1] / "resources")
    widget.project_recovery.timer.stop()
    widget.project_recovery._alive = False
    try:
        yield widget
    finally:
        widget._capture_clean_project_baseline()
        widget.close()
        qt_application.processEvents()


def wait_for_analysis(window, key):
    for _ in range(300):
        if not window._analysis_job_service.is_busy(key):
            return
        QTest.qWait(40)
    pytest.fail(f"{key} did not finish")


def test_table_workflows_and_cck8_roundtrip(window, tmp_path, monkeypatch):
    qpcr = tmp_path / "instrument.tsv"
    qpcr.write_text("Instrument export\n[Results]\nWell\tSample Name\tTarget Name\tCt\nA1\tControl\tACTB\t21.2\nA2\tControl\tACTB\t21.4\n", encoding="utf-8")
    parsed = parse_qpcr_file(qpcr)
    assert parsed.dataframe[["well", "sample", "target", "ct"]].values.tolist() == [
        ["A1", "Control", "ACTB", 21.2], ["A2", "Control", "ACTB", 21.4],
    ]

    book = Workbook()
    book.active.append(("Group", "Time", "OD450"))
    for time in (24, 48):
        for group, values in (("Blank", (.1, .1)), ("Control", (.5, .5)), ("Treatment", (.3, .3))):
            for od in values:
                book.active.append((group, time, od))
    workbook = tmp_path / "吸光度.xlsx"
    book.save(workbook)
    window.set_module("qpcr")
    window.table_task.setCurrentIndex(window.table_task.findData("cck8"))
    workspace = window.cck8_workspace
    assert window.canvas_stack.currentWidget() is workspace
    assert workspace.import_file(str(workbook))
    workspace.mode_combo.setCurrentIndex(workspace.mode_combo.findData("relative"))
    summary = summarize_cck8(workspace.state["sheets"][0], "relative", "Control")
    assert [item["mean"] for item in summary] == pytest.approx([100, 100, 50, 50])
    assert workspace.table.rowCount() == 4 and workspace._figure is not None
    plot = tmp_path / "CCK-8.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(plot), "PNG (*.png)"))
    workspace.export_figure()
    assert plot.is_file()
    project = tmp_path / "CCK-8.sfig"
    window.project.save_sfig(project)
    loaded = Project.load_sfig(project)
    try:
        panel = next(panel for panel in loaded.panels if isinstance(panel, QPCRPanel))
        assert panel.data["cck8"]["mode"] == "relative"
    finally:
        loaded.dispose()
    window.table_task.setCurrentIndex(window.table_task.findData("qpcr"))
    assert not window.is_cck8_active()


def test_experiment_measurement_and_exports(window, tmp_path, monkeypatch):
    y, x = np.mgrid[:240, :320]
    rgb = np.full((240, 320, 3), 230, np.uint8)
    for cy, cx in ((45, 50), (70, 140), (170, 210), (180, 70)):
        rgb[(y-cy)**2 + (x-cx)**2 < 100] = [112, 39, 119]
    paths = [tmp_path / "Transwell 1.png", tmp_path / "Transwell 2.png"]
    for path in paths:
        Image.fromarray(rgb).save(path)
    window.set_module("ihc")
    window.import_ihc_images(list(map(str, paths)))
    wait_for_analysis(window, "import:ihc")
    panel = window._active_ihc_panel()
    assert len(panel.images()) == 2
    tasks = window.data_panel.ihc_measure_task
    tasks.setCurrentIndex(tasks.findData("transwell"))
    controls = window.data_panel.ihc_transwell
    controls.scope.setCurrentIndex(controls.scope.findData("all"))
    for method in ("sciefig", "cellcounter", "iabacus"):
        controls.algorithm.setCurrentIndex(controls.algorithm.findData(method))
        controls.run_button.click()
        wait_for_analysis(window, "transwell")
        results = panel.analysis["transwell_measurements"]
        assert len(results) == 2
        assert all(item["algorithm"] == method and item["cell_count"] > 0 for item in results.values())
    csv_path = tmp_path / "Transwell.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(csv_path), "CSV (*.csv)"))
    controls.export_button.click()
    assert len(csv_path.read_text(encoding="utf-8-sig").splitlines()) == 3

    rng = np.random.default_rng(14)
    gray = np.clip(rng.normal(145, 32, (240, 320)), 0, 255).astype(np.uint8)
    gray[:, 124:196] = 195
    scratch_path = tmp_path / "Scratch.png"
    Image.fromarray(np.repeat(gray[..., None], 3, axis=2)).save(scratch_path)
    window.import_ihc_images([str(scratch_path)])
    wait_for_analysis(window, "import:ihc")
    uid = next(image["uid"] for image in panel.images() if image["source_path"] == str(scratch_path))
    window.select_ihc_image(uid)
    tasks.setCurrentIndex(tasks.findData("scratch"))
    scratch = window.scratch_assay
    scratch.run()
    wait_for_analysis(window, "scratch")
    result = panel.analysis["scratch_measurements"][uid]
    assert result["status"] == "measured" and result["mean_width_px"] > 0
    boundaries = move_scratch_boundary(result, 0, 1, 4, 0)
    assert boundaries is not None
    scratch._commit_boundaries(boundaries)
    assert panel.analysis["scratch_measurements"][uid]["mean_width_px"] > result["mean_width_px"]
    scratch._reset_boundaries()
    assert panel.analysis["scratch_measurements"][uid] == result
    output = tmp_path / "Scratch overlay.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(output), "PNG (*.png)"))
    scratch.export_image(marked_only=True)
    with Image.open(output) as overlay:
        assert overlay.size == (320, 240)
    tasks.setCurrentIndex(tasks.findData("ihc"))
    assert panel.data["ihc_measurement_task"] == "ihc"
