from __future__ import annotations

import os

from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import QApplication, QLabel

from core.models import BrightfieldPanel, IHCPanel
import pytest
from pathlib import Path
from ui.panels.brightfield_workspace import BrightfieldWorkspace
from ui.panels.ihc_workspace import IHCWorkspace


def _app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _pixmap(color: str) -> QPixmap:
    pixmap = QPixmap(12, 10)
    pixmap.fill(QColor(color))
    return pixmap


def _source_color(workspace) -> QColor:
    assert workspace.canvas._source_pixmap is not None
    return workspace.canvas._source_pixmap.toImage().pixelColor(0, 0)


def test_ihc_workspace_switches_cached_original_and_overlay_pixmaps() -> None:
    app = _app()
    workspace = IHCWorkspace(QLabel("context"))

    workspace.canvas.set_pixmap(_pixmap("#AA0000"), title="Histology / IHC preview")

    assert workspace.current_preview_mode() == "original"
    assert workspace.original_preview_button.isChecked()
    assert not workspace.overlay_preview_button.isEnabled()
    assert _source_color(workspace) == QColor("#AA0000")

    workspace.canvas.set_pixmap(_pixmap("#00AA00"), title="Histology / IHC analysis overlay")

    assert workspace.current_preview_mode() == "overlay"
    assert workspace.overlay_preview_button.isEnabled()
    assert workspace.overlay_preview_button.isChecked()
    assert _source_color(workspace) == QColor("#00AA00")

    workspace.original_preview_button.click()
    app.processEvents()

    assert workspace.current_preview_mode() == "original"
    assert workspace.original_preview_button.isChecked()
    assert _source_color(workspace) == QColor("#AA0000")

    workspace.overlay_preview_button.click()
    app.processEvents()

    assert workspace.current_preview_mode() == "overlay"
    assert workspace.overlay_preview_button.isChecked()
    assert _source_color(workspace) == QColor("#00AA00")


def test_ihc_preview_toggle_remains_visible_after_measurement_step() -> None:
    app = _app()
    workspace = IHCWorkspace(QLabel("context"))
    workspace.show()
    workspace.canvas.set_pixmap(_pixmap("#AA0000"), title="Histology / IHC preview")
    workspace.canvas.set_pixmap(_pixmap("#00AA00"), title="Histology / IHC analysis overlay")

    workspace.set_step(1)
    app.processEvents()

    assert workspace.original_preview_button.isVisibleTo(workspace.workflow_panel)
    assert workspace.overlay_preview_button.isVisibleTo(workspace.workflow_panel)
    assert workspace.overlay_preview_button.isEnabled()
    workspace.close()
    app.processEvents()


def test_ihc_preview_toggle_is_hidden_during_import_step() -> None:
    app = _app()
    workspace = IHCWorkspace(QLabel("context"))
    workspace.show()
    workspace.set_step(0)
    workspace.canvas.set_pixmap(_pixmap("#AA0000"), title="Histology / IHC preview")
    workspace.canvas.set_pixmap(_pixmap("#00AA00"), title="Histology / IHC analysis overlay")
    app.processEvents()

    assert workspace.preview_toggle_panel.isVisibleTo(workspace.workflow_panel)
    assert workspace.overlay_preview_button.isEnabled()
    workspace.close()
    app.processEvents()


def test_ihc_preview_canvas_reuses_scaled_base_pixmap_for_roi_refreshes() -> None:
    app = _app()
    workspace = IHCWorkspace(QLabel("context"))
    workspace.show()
    workspace.canvas.set_pixmap(_pixmap("#AA0000"), title="Histology / IHC preview")
    app.processEvents()

    workspace.canvas.set_roi_rect(None)
    cache_size = len(workspace.canvas._scaled_base_cache)
    workspace.canvas.set_roi_rect(None)

    assert len(workspace.canvas._scaled_base_cache) == cache_size
    workspace.close()
    app.processEvents()








def test_brightfield_workspace_switches_cached_original_and_overlay_pixmaps() -> None:
    app = _app()
    workspace = BrightfieldWorkspace(QLabel("context"))

    workspace.canvas.set_display_state(_pixmap("#1111AA"), title="Brightfield preview")

    assert workspace.current_preview_mode() == "original"
    assert workspace.original_preview_button.isChecked()
    assert not workspace.overlay_preview_button.isEnabled()
    assert _source_color(workspace) == QColor("#1111AA")

    workspace.canvas.set_display_state(_pixmap("#AA11AA"), title="Brightfield segmentation overlay")

    assert workspace.current_preview_mode() == "overlay"
    assert workspace.overlay_preview_button.isEnabled()
    assert workspace.overlay_preview_button.isChecked()
    assert _source_color(workspace) == QColor("#AA11AA")

    workspace.original_preview_button.click()
    app.processEvents()

    assert workspace.current_preview_mode() == "original"
    assert workspace.original_preview_button.isChecked()
    assert _source_color(workspace) == QColor("#1111AA")

    workspace.overlay_preview_button.click()
    app.processEvents()

    assert workspace.current_preview_mode() == "overlay"
    assert workspace.overlay_preview_button.isChecked()
    assert _source_color(workspace) == QColor("#AA11AA")


def test_brightfield_preview_toggle_remains_visible_after_measurement_step() -> None:
    app = _app()
    workspace = BrightfieldWorkspace(QLabel("context"))
    workspace.show()
    workspace.canvas.set_display_state(_pixmap("#1111AA"), title="Brightfield preview")
    workspace.canvas.set_display_state(_pixmap("#AA11AA"), title="Brightfield segmentation overlay")

    workspace.set_step(2)
    app.processEvents()

    assert workspace.original_preview_button.isVisibleTo(workspace.workflow_panel)
    assert workspace.overlay_preview_button.isVisibleTo(workspace.workflow_panel)
    assert workspace.overlay_preview_button.isEnabled()
    workspace.close()
    app.processEvents()


def test_brightfield_preview_toggle_is_hidden_during_import_step() -> None:
    app = _app()
    workspace = BrightfieldWorkspace(QLabel("context"))
    workspace.show()
    workspace.set_step(0)
    workspace.canvas.set_display_state(_pixmap("#1111AA"), title="Brightfield preview")
    workspace.canvas.set_display_state(_pixmap("#AA11AA"), title="Brightfield segmentation overlay")
    app.processEvents()

    assert workspace.preview_toggle_panel.isVisibleTo(workspace.workflow_panel)
    assert workspace.overlay_preview_button.isEnabled()
    workspace.close()
    app.processEvents()

@pytest.mark.parametrize('module,step',[('ihc',3),('brightfield',4)])
def test_histology_native_results_are_independent(module,step,tmp_path,monkeypatch):
    from ui.main_window import MainWindow
    from PyQt6.QtGui import QImage
    monkeypatch.setenv('SCIEFIG_ASSET_DIR',str(tmp_path/'assets'))
    app=_app()
    w=MainWindow(resources_dir=Path(__file__).resolve().parents[1]/'resources')
    w._confirm_destructive_action=lambda *args:True
    try:
        path=tmp_path/'source.png'
        image=QImage(340,240,QImage.Format.Format_RGB32)
        image.fill(QColor('#976832'))
        assert image.save(str(path))
        panel=getattr(w,'_active_'+module+'_panel')()
        panel.import_image(path)
        if module=='ihc':
            panel.measure_dab_positive_area()
        else:
            panel.create_measurement()
        w.set_module(module)
        w.workflow_ui.buttons[module][step].click()
        ws=w.results
        assert ws.active() and ws.key.startswith('source_image:')
        ed=ws.editor
        scale=ed.state['image_scale']
        ed.change(scale,'manual_um_per_px',.25)
        ed.change(scale['template'],'label_length_um',20)
        ed.change(scale,'enabled',True)
        assert ed.render(),ed.status.text()
        assert ws.export_to(tmp_path/'native.png')
        source=ws.send()
        ws.list.setCurrentRow(1)
        assert ws.key.startswith('measurement_overlay:')
        assert not ws.editor.state['image_scale']['enabled']
        overlay=ws.send()
        assert overlay.data['source_record_id'] != source.data['source_record_id']
        assert ws.export_to(tmp_path/'overlay.pdf')
        ws.list.setCurrentRow(0)
        assert ws.editor.state['image_scale']['enabled']
        assert ws.editor.state['image_scale']['template']['label_length_um']==20
    finally:
        w.close()
        app.processEvents()
