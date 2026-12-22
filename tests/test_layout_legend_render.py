"""Presentation-only legends retain the true Matplotlib artists, data identities and SVG geometry."""
from copy import deepcopy
from types import SimpleNamespace
import math
import pytest
from core.analysis import cck8_layout
from core.chart_payload import render_plot_payload_bytes
from core.plotting.chart_kinds import build_plot_payload_figure
from core.plotting.layout_result import legend_entries,visual,PLACEMENT_STYLE


@pytest.fixture(scope='module')
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def cck():
    p=SimpleNamespace(data={'cck8':dict(mode='raw',sheets=[dict(name='Plate',axis=[['0 h',0],['24 h',24],['48 h',48]],records=[
        ['Ctrl','0 h',1],['Ctrl','0 h',3],['Ctrl','24 h',3],['Drug','0 h',2],['Drug','48 h',4]])])})
    cck8_layout.enable_layout(p)
    return cck8_layout.layout_payload(p,next(cck8_layout.layout_records(p))[0],language='en')


def freq(kind, module='fluorescence'):
    return dict(schema_version=1,family='object_distribution',source_module=module,chart_kind=kind,sample_unit='object',unit='px',
      y_label='Count',x_label='Area',style={},distribution_result={'series':[
          {'lane_label':'Lane','values':[1,2,3]},{'lane_label':'Lane','values':[4,5,6]},
          {'lane_label':'Ignored','values':[]}]})

def rendered_axes_bbox(svg):
    from PyQt6.QtSvg import QSvgRenderer
    from PyQt6.QtCore import QByteArray
    qt=QSvgRenderer(QByteArray(svg))
    assert qt.isValid()
    rects=[]
    for key in ('sciefig_legend_axes','sciefig_legend_bounds'):
        assert qt.elementExists(key)
        r=qt.transformForElement(key).mapRect(qt.boundsOnElement(key));assert r.width()>0 and r.height()>0
        rects.append(r)
    return rects

@pytest.mark.parametrize('kind,module',[('frequency_line','fluorescence'),('frequency_bar','brightfield')])
def test_frequency_aliases_keep_duplicate_lanes_distinct_and_keep_handles(kind,module,qapp):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    p=freq(kind,module); base=deepcopy(p['distribution_result'])
    pairs=legend_entries(p);assert [label for _,label in pairs]==['Lane','Lane'] and pairs[0][0]!=pairs[1][0]
    p['style']={'layout_legend_aliases':{pairs[0][0]:'First',pairs[1][0]:'Second'},'layout_legend_ncols':0,
                'layout_legend_title':'Series','layout_legend_font_size_pt':9,'layout_legend_font_family':'DejaVu Sans',
                'layout_legend_frame':True,'layout_legend_columnspacing':1.5,'layout_legend_labelspacing':.7}
    ax=build_plot_payload_figure(p).axes[0];le=ax.get_legend()
    assert [v.get_text() for v in le.get_texts()]==['First','Second']
    assert le.get_title().get_text()=='Series' and le.get_title().get_fontsize()==9
    assert all(v.get_fontsize()==9 and 'DejaVu Sans' in v.get_fontfamily() for v in le.get_texts())
    assert le.get_frame().get_edgecolor()[-1]>0
    assert le._ncols==2 and le.columnspacing==1.5 and le.labelspacing==.7
    if kind=='frequency_line':
        assert all(isinstance(l,Line2D) for l in le.legend_handles)
        assert [l.get_color() for l in le.legend_handles]==[l.get_color() for l in ax.lines]
    else:
        assert all(isinstance(l,Rectangle) for l in le.legend_handles)
        assert [l.get_facecolor() for l in le.legend_handles]==[c.patches[0].get_facecolor() for c in ax.containers]
    assert p['distribution_result']==base
    rendered_axes_bbox(render_plot_payload_bytes(p,fmt='svg',width_mm=85,height_mm=65))

@pytest.mark.parametrize('exact',[False,True])
def test_free_anchor_matches_real_svg_bounds_and_keeps_real_color_and_missing_points(exact,qapp):
    p=cck();original=deepcopy(p['cck8_series']);assert legend_entries(p)==[('Ctrl','Ctrl'),('Drug','Drug')]
    oldsvg=render_plot_payload_bytes(p,fmt='svg',width_mm=85,height_mm=65,exact_canvas=exact)
    rendered_axes_bbox(oldsvg)
    p['style'].update(layout_legend='free',layout_legend_xy=[.22,.73],layout_legend_aliases={'Drug':'Test $2'},
                      layout_type_size_pt=7,layout_legend_font_size_pt=11,layout_legend_frame=False)
    ax=build_plot_payload_figure(p).axes[0];le=ax.get_legend()
    assert [v.get_text() for v in le.get_texts()]==['Ctrl','Test $2'] and le.get_texts()[1].get_parse_math() is False
    assert [v.get_fontsize() for v in le.get_texts()]==[11,11] and le.get_frame().get_edgecolor()[-1]==0
    assert math.isnan(next(l for l in ax.lines if l.get_label()=='Drug').get_ydata()[1])
    assert p['cck8_series']==original
    svg=render_plot_payload_bytes(p,fmt='svg',width_mm=85,height_mm=65,exact_canvas=exact)
    area,bounds=rendered_axes_bbox(svg)
    assert (bounds.left()-area.left())/area.width()==pytest.approx(.22,abs=.008)
    assert (area.bottom()-bounds.top())/area.height()==pytest.approx(.73,abs=.008)
    assert b'Test $2' in svg

def test_no_legend_invented_local_aliases_position_and_title_excluded_from_templates():
    p=cck();p['cck8_series']['axis']=[];assert not legend_entries(p)
    assert legend_entries({'chart_kind':'bar','assay_fields':{}})==[]
    local={'layout_legend_aliases':{'A':'Alias'},'layout_legend_xy':[.1,.8],'layout_legend_title':'Dose'}
    assert not visual(local) and set(local)<=PLACEMENT_STYLE

def test_explicit_tick_length_changes_both_axes_but_keeps_legacy_tickless_x():
    from matplotlib.figure import Figure
    from core.plotting.layout_result import finish_axes
    def sizes(style):
        ax=Figure().subplots()
        ax.tick_params(axis='x',length=0);ax.tick_params(axis='y',length=3)
        finish_axes(ax,style)
        return [axis.get_major_ticks()[0].tick1line.get_markersize() for axis in (ax.xaxis,ax.yaxis)]
    assert sizes({'tick_length':3})==[0,3]
    assert sizes({'tick_length':6,'layout_local_fields':['tick_length']})==[6,6]
    assert sizes({'tick_length':2,'layout_template_fields':['tick_length']})==[2,2]
def test_zero_legend_size_inherits_global_type_instead_of_rendering_one_point():
    p=cck();p['style'].update(layout_legend_font_size_pt=0,layout_type_size_pt=8)
    le=build_plot_payload_figure(p).axes[0].get_legend()
    assert all(t.get_fontsize()==8 for t in le.get_texts())
