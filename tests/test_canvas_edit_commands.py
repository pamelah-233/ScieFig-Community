from copy import deepcopy
import pytest

from PyQt6.QtCore import Qt, QPointF
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget

from core.models import Project, ExternalImagePanel, QPCRPanel
from ui.controllers.composer_edit_controller import ComposerEditController
from ui.widgets.composer_canvas import ComposerCanvas

APP = QApplication.instance() or QApplication([])


def test_composer_copy_cut_paste_keep_source_reference_and_single_history_step():
    project = Project(title='clipboard')
    panel = ExternalImagePanel(panel_id='source')
    project.add_panel(panel)
    canvas = ComposerCanvas()
    canvas.set_project(project)
    canvas.place_panel(panel.panel_uuid)
    canvas.add_text_annotation('H2O')
    canvas.add_shape_annotation('arrow')
    controller = ComposerEditController(canvas)
    controller.reset()
    for item in canvas.scene.items():
        if item.data(0) in {'panel_ref', 'annotation'}:
            item.setSelected(True)
    before = deepcopy(controller._snapshot())
    assert hasattr(controller, 'handle_command')
    assert controller.handle_command('copy')
    assert controller.handle_command('paste')
    figure = canvas.current_figure()
    assert len(figure.panel_refs) == 2
    assert all(ref.panel_uid == panel.panel_uuid for ref in figure.panel_refs)
    assert len(project.panels) == 1
    assert len({a.annotation_uid for a in figure.annotations}) == len(figure.annotations)
    assert controller.undo_stack.count() == 1
    after = deepcopy(controller._snapshot())
    controller.undo()
    assert controller._snapshot() == before
    controller.redo()
    assert controller._snapshot() == after
    assert controller.handle_command('cut')
    assert len(canvas.current_figure().panel_refs) == 1
    controller.undo()
    assert controller._snapshot() == after
    canvas.close()


def test_external_plain_text_pastes_as_one_undoable_text_object():
    APP.clipboard().setText('First line\n第二行')
    canvas=ComposerCanvas();canvas.set_project(Project(title='paste text'))
    controller=ComposerEditController(canvas);controller.reset()
    controller.handle_command('paste')
    assert len(canvas.current_figure().annotations)==1
    assert canvas.current_figure().annotations[0].properties['content']=='First line\n第二行'
    controller.undo();assert not canvas.current_figure().annotations
    canvas.close()
