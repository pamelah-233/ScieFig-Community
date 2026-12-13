"""Reproduce the confirmed layout integration defects at real UI entry points."""
import os
from copy import deepcopy
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt
from PyQt6.QtGui import QImage, QWheelEvent
from PyQt6.QtWidgets import QApplication, QScrollArea
from ui.main_window import MainWindow

APP = QApplication.instance() or QApplication([])


@pytest.fixture
def window():
    widget = MainWindow(resources_dir=Path(__file__).resolve().parents[1] / 'resources')
    widget.project_recovery.timer.stop()
    widget.project_recovery._alive = False
    widget.show()
    widget.show_qpcr_layout()
    APP.processEvents()

    yield widget
    widget._capture_clean_project_baseline()
    widget.close()
    APP.processEvents()


@pytest.mark.parametrize('language', ['zh','en'])
def test_composer_shared_tools_fit_inside_workspace(window,language):
    from core.utils.i18n import get_language,set_language
    previous=get_language()
    try:
        set_language(language)
        window.set_module('composer')
        workspace=window.composer_workspace
        workspace.retranslate()
        window.resize(1280,900)
        APP.processEvents()
        button=workspace.canvas.zoom_controls.zoom_in_button
        right=button.mapTo(workspace,button.rect().topRight()).x()
        assert right<workspace.width()
        assert workspace.canvas.zoom_controls.width()>=workspace.canvas.zoom_controls.minimumSizeHint().width()
    finally:set_language(previous)


@pytest.mark.parametrize('field', ['format', 'geometry'])
def test_property_window_wheel_scrolls_without_editing(window, field):
    window.set_module('composer')
    ws = window.composer_workspace
    ws.controller.add_annotation('text')
    ws.show_inspector()
    dialog, spin = ws.sidebar, ws.format_controls.font_size
    if field=='geometry':spin=ws.geometry_fields['x_mm']
    window.resize(1000,500)
    dialog.resize(320, 250)
    APP.processEvents()
    scroll = dialog if isinstance(dialog,QScrollArea) else dialog.findChild(QScrollArea)
    bar = scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(0)
    value = spin.value()
    point = spin.rect().center()
    wheel = QWheelEvent(QPointF(point), QPointF(spin.mapToGlobal(point)), QPoint(), QPoint(0, -120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    APP.sendEvent(spin, wheel)
    assert bar.value() > 0
    assert spin.value() == value

@pytest.mark.parametrize('count', [1, 2, 5])
def test_qpcr_new_target_plots_start_in_non_overlapping_rows(count):
    from core.models import QPCRPanel
    panel = QPCRPanel(panel_id='initial-placement')
    panel.data['processed_data'] = {'fold_change': [{'target': f'Target{i}'} for i in range(count)]}
    protected = deepcopy(panel.data['processed_data'])
    records = panel.layout_plot_records()
    bounds = [QRectF(r['x'], r['y'], r['width_px'], r['height_px']) for r in records]
    assert all(not a.intersects(b) for i, a in enumerate(bounds) for b in bounds[i+1:])
    assert all(r['width_px'] == 520 and r['height_px'] == 360 for r in records)
    if count > 1:
        assert records[0]['y'] == records[1]['y']
    if count > 2:
        assert records[2]['y'] > records[0]['y']
    before = deepcopy(records)
    assert panel.layout_plot_records() == before
    assert panel.data['processed_data'] == protected


def test_qpcr_new_target_avoids_existing_resized_plot_without_rearranging_it():
    from core.models import QPCRPanel
    panel = QPCRPanel(panel_id='append-placement')
    # Existing target comes last in the analysis order: reserve it before placing new targets.
    panel.data['processed_data'] = {'fold_change': [{'target': name} for name in ['NewA', 'NewB', 'Existing']]}
    existing = {'plot_uuid': 'manual', 'plot_type': 'qpcr_target', 'target': 'Existing', 'enabled': True,
                'x': -50., 'y': -20., 'width_px': 1200, 'height_px': 800,
                'style': {'bar_edge_color': '#123456'}, 'svg_text_overrides': {'1': 'keep'}}
    panel.data['qpcr_layout'] = {'plots': [deepcopy(existing)]}
    records = panel.layout_plot_records()
    assert records[-1] == existing
    bounds = [QRectF(r['x'], r['y'], r['width_px'], r['height_px']) for r in records]
    assert all(not a.intersects(b) for i, a in enumerate(bounds) for b in bounds[i+1:])


def test_qpcr_saved_overlapping_positions_are_not_silently_rearranged():
    from core.models import QPCRPanel
    panel = QPCRPanel(panel_id='saved-placement')
    panel.data['processed_data'] = {'fold_change': [{'target': name} for name in ['A', 'B']]}
    records = panel.layout_plot_records()
    records[1].update(x=records[0]['x'], y=records[0]['y'])
    before = deepcopy(records)
    assert panel.layout_plot_records() == before
