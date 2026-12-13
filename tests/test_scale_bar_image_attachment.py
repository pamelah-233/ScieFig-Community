from copy import deepcopy
from pathlib import Path

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QApplication, QGraphicsItem
from PyQt6.QtTest import QTest

from core.models import FluorescencePanel
from ui.widgets.fluoro_canvas import FluorescenceCanvas

APP=QApplication.instance() or QApplication([])


@pytest.fixture
def fluoro(tmp_path):
    image=QImage(320,240,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.darkBlue)
    path=tmp_path/'image.png';image.save(str(path))
    panel=FluorescencePanel(panel_id='scale');panel.import_image(path)
    record=panel.active_image();record['layout_mode']='merge_only'
    record['layout_scale_bars']=[{'target_id':'merge_only:merge','enabled':True,'manual_um_per_px':1,
        'template':{'label_length_um':40,'font_size':8.5,'line_thickness':3,'label_gap':4}}]
    canvas=FluorescenceCanvas();canvas.set_panel(panel);canvas.set_step(4)
    yield canvas,panel
    canvas.close();APP.processEvents()


def parts(canvas):
    picture=next(i for i in canvas.scene.items() if i.data(0)=='fluoro_image_merge')
    line=next(i for i in canvas.scene.items() if i.data(0)=='fluoro_scale_bar' and i.data(3)=='line')
    text=next(i for i in canvas.scene.items() if i.data(0)=='fluoro_scale_bar' and i.data(3)=='text')
    return picture,line,text


@pytest.mark.parametrize('sx,sy',[(2.0,2.0),(1.5,.75)])
def test_unselected_scale_bar_tracks_image_resize_and_refresh(fluoro,sx,sy):
    canvas,panel=fluoro
    picture,line,text=parts(canvas)
    picture.setSelected(True)
    line_start=picture.mapFromScene(line.mapToScene(line.line().p1()))
    length=line.line().length();font=text.font().pointSizeF();label=text.toPlainText()
    pixels=picture._visual_item.pixmap().size()
    calibration=deepcopy(panel.active_image().get('measurement_scale_bar'))
    picture.apply_geometry(picture.pos().x(),picture.pos().y(),picture.rect().width()*sx,picture.rect().height()*sy)
    picture,line,text=parts(canvas)
    assert line.line().length()==pytest.approx(length*sx)
    actual=picture.mapFromScene(line.mapToScene(line.line().p1()))
    assert (actual-QPointF(line_start.x()*sx,line_start.y()*sy)).manhattanLength()<1
    assert text.font().pointSizeF()==pytest.approx(font*sy)
    assert text.toPlainText()==label
    assert picture._visual_item.pixmap().size()==pixels
    before=line.sceneBoundingRect()
    canvas.apply_layout_objects(canvas.layout_objects())
    _,line,text=parts(canvas)
    assert line.sceneBoundingRect().width()==pytest.approx(before.width(),abs=1)
    assert text.font().pointSizeF()==pytest.approx(font*sy)
    assert panel.active_image().get('measurement_scale_bar')==calibration


def test_scale_bar_is_independently_movable_but_still_follows_image(fluoro):
    canvas,_=fluoro
    picture,line,text=parts(canvas)
    assert line.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable
    picture_before=QPointF(picture.pos())
    text_before=QPointF(text.pos())
    line.setSelected(True)
    line.setPos(line.pos()+QPointF(-10,-5))
    assert picture.pos()==picture_before
    assert text.pos()==text_before+QPointF(-10,-5)
    line.setSelected(False)
    before=line.mapToScene(line.line().p1())
    picture.setPos(picture.pos()+QPointF(70,30))
    assert line.mapToScene(line.line().p1())==before+QPointF(70,30)
    local=picture.mapFromScene(line.mapToScene(line.line().p1()))
    picture.apply_geometry(picture.pos().x(),picture.pos().y(),picture.rect().width()*2,picture.rect().height()*2)
    expected=picture.mapToScene(local*2)
    canvas.apply_layout_objects(canvas.layout_objects())
    _,line,_=parts(canvas)
    assert (line.mapToScene(line.line().p1())-expected).manhattanLength()<1


def test_resize_keeps_existing_scale_label_and_manual_display_calibration(fluoro):
    canvas,panel=fluoro
    record=panel.active_image();record.pop('layout_scale_bars')
    record['scale_bar']={'length_um':25,'manual_um_per_px':1,'show_text':True}
    canvas.refresh()
    picture,line,text=parts(canvas)
    label=text.toPlainText();length=line.line().length()
    picture.apply_geometry(picture.pos().x(),picture.pos().y(),picture.rect().width()*2,picture.rect().height()*2)
    canvas.apply_layout_objects(canvas.layout_objects())
    _,line,text=parts(canvas)
    assert text.toPlainText()==label
    assert line.line().length()==pytest.approx(length*2)
