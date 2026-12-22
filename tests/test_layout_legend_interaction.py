import pytest
from PyQt6.QtCore import QPointF,Qt
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from core.plotting.layout_result import render_layout_svg
from ui.widgets.chart_legend import ChartPreview
from tests.test_layout_legend_render import freq

@pytest.mark.parametrize('window',[(550,300),(360,590)])
def test_real_svg_legend_drag_single_commit_and_escape(window):
    app=QApplication.instance() or QApplication([])
    v=ChartPreview();v.resize(*window);v.show()
    p=freq('frequency_bar','brightfield');v.set_source(render_layout_svg(p));app.processEvents()
    def pos(q):
        box=v.renderer().viewBoxF();widget=v.rect()
        scale=min(widget.width()/box.width(),widget.height()/box.height())
        return (QPointF(widget.width()/2,widget.height()/2)+(q-box.center())*scale).toPoint()
    bounds=v.area('sciefig_legend_bounds');axes=v.area('sciefig_legend_axes')
    assert bounds.width()>1 and axes.width()>1
    start=pos(bounds.center());end=pos((bounds.center()+axes.center())*.5)
    emitted=[];v.moved.connect(lambda x,y:emitted.append([x,y]))
    try:
        QTest.mousePress(v,Qt.MouseButton.LeftButton,pos=start);assert v.drag
        QTest.mouseMove(v,end);QTest.keyClick(v,Qt.Key.Key_Escape)
        QTest.mouseRelease(v,Qt.MouseButton.LeftButton,pos=end)
        assert not emitted and not v.drag and v.area('sciefig_legend_bounds')==bounds
        QTest.mousePress(v,Qt.MouseButton.LeftButton,pos=start);QTest.mouseMove(v,end)
        assert v.area('sciefig_legend_bounds')!=bounds
        QTest.mouseRelease(v,Qt.MouseButton.LeftButton,pos=end)
        assert len(emitted)==1
        p['style'].update(layout_legend='free',layout_legend_xy=emitted[0]);v.set_source(render_layout_svg(p))
        b=v.area('sciefig_legend_bounds');a=v.area('sciefig_legend_axes')
        got=[(b.left()-a.left())/a.width(),(a.bottom()-b.top())/a.height()]
        assert got==pytest.approx(emitted[0],abs=.008)
    finally:v.close();v.deleteLater();app.processEvents()
