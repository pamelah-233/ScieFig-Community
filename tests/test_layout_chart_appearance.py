"""Chart appearance must modify geometry, not the experiment it describes."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import matplotlib as mpl
from matplotlib.container import BarContainer, ErrorbarContainer
import numpy as np
import pytest
from PyQt6.QtWidgets import QApplication,QDoubleSpinBox,QToolButton,QCheckBox
from core.models.project import Project
from core.plotting.chart_kinds import build_plot_payload_figure
from core.plotting.layout_result import chart_controls_for,chart_canvas_mm
from ui.controllers.result_editor import records,update
from ui.layout_adapters.chart_adapter import layout_chart_target
from ui.widgets.result_editor import ResultEditor
from test_layout_chart_adapter import _qpcr_panel,_wb_panel,_ihc_panel,_bf_panel,_fluoro_panel

def ax(plot,**overrides):
    draft=deepcopy(plot);draft['style'].update(overrides)
    return build_plot_payload_figure(draft).axes[0]

def bars(a):
    return [p for c in a.containers if isinstance(c,BarContainer) for p in c.patches]

def errors(a):
    return [c for c in a.containers if isinstance(c,ErrorbarContainer) and c.has_yerr]

@pytest.mark.parametrize('factory,key',[
    (_qpcr_panel,'qpcr_plot:plot-spns1'),(_wb_panel,'wb_stats_plot'),
    (_fluoro_panel,'fluorescence_plot:plot-stats'),(_ihc_panel,'statistics_chart'),
    (_bf_panel,'statistics_chart')])
def test_new_chart_appearance_survives_project_and_keeps_data(factory,key,tmp_path):
    from PIL import Image
    panel=factory()
    # The original adapter tests intentionally use mock paths; archive a real surrogate here.
    asset=tmp_path/'measurement.png'
    Image.fromarray(np.arange(64*48,dtype=np.uint8).reshape(48,64)).save(asset)
    if str(panel.panel_type)=='western_blot':
        panel.raw_source_path=asset;panel.data['image_path']=str(asset)
    for collection in ('fluorescence_images','ihc_images','brightfield_images'):
        for image in panel.data.get(collection,[]):image['source_path']=str(asset)
    plot=layout_chart_target(panel,key)['payload']
    plot['chart_kind']='bar_dot'
    old=ax(plot);scientific={k:deepcopy(v) for k,v in plot.items() if k not in ('style','chart_kind')}
    custom=dict(layout_width_mm=105,layout_height_mm=72,layout_xlabel='Group ID',layout_type_size_pt=11,
                bar_width_fraction=.27,bar_line_width=2.2,axis_line_width=2.3,tick_width=1.45,
                sem_line_width=2.5,sem_cap_size=4.8,sem_cap_thick=1.8,layout_frame=True)
    plot['style'].update(custom)
    update(panel,dict(records(panel))[key],plot)
    project=Project();project.add_panel(panel)
    path=tmp_path/'chart.sfig';project.save_sfig(path)
    reopened=Project.load_sfig(path).get_panel(panel.panel_uuid)
    saved=layout_chart_target(reopened,key)['payload']
    for k,v in custom.items():assert saved['style'][k]==v
    assert {k:saved[k] for k in scientific}==scientific
    a=ax(saved)
    assert [p.get_height() for p in bars(a)]==pytest.approx([p.get_height() for p in bars(old)])
    assert len(bars(a))>=2
    assert all(p.get_width()==pytest.approx(.27) and p.get_linewidth()==pytest.approx(2.2) for p in bars(a))
    assert a.get_xlabel()=='Group ID' and a.xaxis.label.get_fontsize()==11
    assert a.spines['left'].get_linewidth()==pytest.approx(2.3)
    assert a.yaxis.majorTicks[0].tick1line.get_markeredgewidth()==pytest.approx(1.45)
    e=errors(a);assert len(e)==1
    assert e[0][2][0].get_linewidths()[0]==pytest.approx(2.5)
    assert all(c.get_markersize()==pytest.approx(9.6) and c.get_markeredgewidth()==pytest.approx(1.8) for c in e[0][1])
    assert not errors(ax(saved,layout_error='none'))
    for c in ax(saved,layout_error='none').containers:
        if isinstance(c,BarContainer): assert c.errorbar is None
    line=deepcopy(saved);line['chart_kind']='line'
    line_ax=ax(line,layout_error='none',line_width=2.7,point_shape='square')
    assert not errors(line_ax) and any(l.get_linewidth()==pytest.approx(2.7) and l.get_marker()=='s' for l in line_ax.lines)

@pytest.mark.parametrize('factory,key',[
    (_fluoro_panel,'fluorescence_plot:plot-freq'),(lambda:_bf_panel(frequency=True),'statistics_chart')])
def test_frequency_bar_width_never_rebins_or_changes_default(factory,key):
    plot=layout_chart_target(factory(),key)['payload'];plot['chart_kind']='frequency_bar'
    old=ax(plot)
    new=ax(plot,frequency_bar_width_fraction=.34,bar_line_width=2.1,layout_legend='lower left')
    assert bars(new) and len(bars(new))==len(bars(old))
    for p,q in zip(bars(new),bars(old)):
        assert p.get_height()==q.get_height()
        assert p.get_width()/q.get_width()==pytest.approx(.34/.8)
        assert p.get_linewidth()==pytest.approx(2.1)
        assert p.get_x()+p.get_width()/2==pytest.approx(q.get_x()+q.get_width()/2)
    assert new.get_legend()._loc==3
    assert not ax(plot,layout_legend='hide').get_legend().get_visible()
    assert 'sem_line_width' not in chart_controls_for(plot)
    assert 'frequency_bar_width_fraction' in chart_controls_for(plot)
    assert 'bar_width_fraction' not in chart_controls_for(plot)
    plot['chart_kind']='frequency_line'
    a=ax(plot,line_width=2.7);assert all(l.get_linewidth()==pytest.approx(2.7) for l in a.lines)
    assert 'frequency_bar_width_fraction' not in chart_controls_for(plot)

def test_lock_size_single_undo_and_per_type_visibility():
    app=QApplication.instance() or QApplication([])
    panel=_fluoro_panel();plot=layout_chart_target(panel,'fluorescence_plot:plot-stats')['payload']
    plot['chart_kind']='bar_dot'
    ed=ResultEditor(None,'Size',plot);ed.tabs.setCurrentIndex(1);ed.show();app.processEvents()
    try:
        def widget(typ,name):return ed.findChild(typ,name)
        assert not widget(QDoubleSpinBox,'layout_width_mm').isEnabled()
        assert not widget(QToolButton,'layout_line_details').isChecked()
        widget(QCheckBox,'layout_fixed_canvas').click();widget(QCheckBox,'layout_lock_aspect').click()
        before=len(ed.history);widget(QDoubleSpinBox,'layout_width_mm').setValue(102)
        assert len(ed.history)==before+1 and chart_canvas_mm(ed.state['style'])==pytest.approx([102,78])
        ed.travel(False);assert chart_canvas_mm(ed.state['style'])==pytest.approx([85,65])
        ed.travel(True);assert chart_canvas_mm(ed.state['style'])==pytest.approx([102,78])
        ed.change(ed.state,'chart_kind','line')
        assert widget(QDoubleSpinBox,'bar_width_fraction').isHidden()
        assert not widget(QDoubleSpinBox,'line_width').isHidden()
    finally:
        ed.reject();ed.deleteLater();app.processEvents()


def test_custom_cjk_axis_text_renders_without_missing_glyphs():
    import warnings
    from matplotlib.font_manager import fontManager
    from core.chart_payload import render_plot_payload_bytes
    if not {'Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC','SimHei'}.intersection(f.name for f in fontManager.ttflist):
        pytest.skip('No installed CJK font')
    p=layout_chart_target(_qpcr_panel(),'qpcr_plot:plot-spns1')['payload']
    p['style']['layout_xlabel']='组别';p['style']['layout_ylabel']='相对表达量'
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        data=render_plot_payload_bytes(p,fmt='png',width_mm=105,height_mm=72,exact_canvas=True)
    assert data.startswith(bytes([137,80,78,71]))
    assert not [notice for notice in w if 'Glyph' in str(notice.message) and 'missing from font' in str(notice.message)]


def test_template_switch_keeps_local_geometry_without_leaking_previous_preset():
    app=QApplication.instance() or QApplication([])
    plot=layout_chart_target(_qpcr_panel(),'qpcr_plot:plot-spns1')['payload']
    ed=ResultEditor(None,'Template',plot)
    try:
        ed.change_fields(ed.state['style'],dict(bar_width_fraction=.37,layout_width_mm=104,layout_height_mm=74))
        ed.presets['Demo']={'bar_width_fraction':.88,'layout_type_size_pt':13,'axis_line_width':2.7}
        ed.apply_toolbar_template('personal','Demo')
        assert ed.state['style']['bar_width_fraction']==.37 and ed.state['style']['axis_line_width']==2.7
        assert ed.state['style']['layout_type_size_pt']==13
        ed.apply_toolbar_template('journal','Nature')
        assert ed.state['style']['bar_width_fraction']==.37 and chart_canvas_mm(ed.state['style'])==(104,74)
        assert ed.state['style'].get('layout_type_size_pt')!=13
        assert ed.state['style']['layout_template_name']=='Nature'
    finally:ed.reject();ed.deleteLater();app.processEvents()

def test_only_explicit_group_color_follows_chart_through_preset_reopen_and_undo():
    from core.plotting.layout_result import groups
    import json
    app=QApplication.instance() or QApplication([])
    p=layout_chart_target(_qpcr_panel(),'qpcr_plot:plot-spns1')['payload']
    a,b=groups(p)[:2];e=ResultEditor(None,'Colors',p); reopened=None
    try:
        e.apply_toolbar_template('journal','Nature')
        colors=e.state['style']['layout_colors']
        e.change_fields(e.state['style'],{'layout_colors':{**colors,a:'#123456'}})
        e.presets['Pair']={'layout_colors':{a:'#ff00cc',b:'#000000'}}
        e.apply_toolbar_template('personal','Pair')
        assert e.state['style']['layout_colors']=={a:'#123456',b:'#000000'}
        assert e.state['style']['layout_local_color_groups']==[a]
        assert e.state['style']['series_colors'][:2]==['#123456','#000000']
        assert [mpl.colors.to_hex(p.get_facecolor()) for p in bars(ax(e.state))][:2]==['#123456','#000000']
        # A reopened editor receives the same serialized native chart payload as source editing.
        saved=json.loads(json.dumps(e.state))
        reopened=ResultEditor(None,'Restored source',saved)
        reopened.presets['Pair 2']={'layout_colors':{a:'#777777',b:'#dc9911'}}
        reopened.apply_toolbar_template('personal','Pair 2')
        assert reopened.state['style']['layout_colors']=={a:'#123456',b:'#dc9911'}
        assert reopened.state['style']['layout_local_color_groups']==[a]
        reopened.travel(False)
        assert reopened.state['style']['layout_colors']=={a:'#123456',b:'#000000'}
        reopened.travel(True)
        assert reopened.state['style']['layout_colors']=={a:'#123456',b:'#dc9911'}
    finally:
        if reopened:reopened.reject();reopened.deleteLater()
        e.reject();e.deleteLater();app.processEvents()


@pytest.mark.parametrize('sparse',[True,False])
def test_legacy_group_colors_are_not_all_pinned(sparse):
    from core.plotting.layout_result import groups
    from core.plotting.style_presets import plot_style_from_preset,get_journal_preset
    app=QApplication.instance() or QApplication([])
    p=layout_chart_target(_qpcr_panel(),'qpcr_plot:plot-spns1')['payload']
    a,b=groups(p)[:2]; s=p['style'];base=plot_style_from_preset(get_journal_preset('Nature'))['series_colors']
    s.update(layout_colors={a:'#123456'} if sparse else {a:'#123456',b:base[1]},
             layout_local_fields=['layout_colors'])
    e=ResultEditor(None,'Legacy',p)
    try:
        e.presets['Pair']={'layout_colors':{a:'#cccccc',b:'#eeeeee'}}
        e.apply_toolbar_template('personal','Pair')
        assert e.state['style']['layout_colors']=={a:'#123456',b:'#eeeeee'}
        assert e.state['style']['layout_local_color_groups']==[a]
    finally:e.reject();e.deleteLater();app.processEvents()


def test_placement_delta_includes_physical_size_and_source_labels_not_values():
    from core.plotting.layout_result import render_layout_svg
    from ui.controllers.composer_intake import local_plot_appearance
    source=layout_chart_target(_qpcr_panel(),'qpcr_plot:plot-spns1')['payload']
    placed=deepcopy(source)
    placed['style'].update(layout_width_mm=112,layout_height_mm=79,layout_xlabel='Follow-up',layout_max=9)
    delta=local_plot_appearance(placed,source)
    assert delta['style']=={k:placed['style'][k] for k in ('layout_width_mm','layout_height_mm','layout_xlabel','layout_max')}
    root=ET.fromstring(render_layout_svg(placed))
    assert float(root.get('width')[:-2])*25.4/72==pytest.approx(112,abs=.001)
    assert float(root.get('height')[:-2])*25.4/72==pytest.approx(79,abs=.001)

@pytest.mark.parametrize('kind',['frequency_bar','frequency_line'])
def test_distribution_uses_requested_tick_angle(kind):
    p=layout_chart_target(_fluoro_panel(),'fluorescence_plot:plot-freq')['payload']
    p['chart_kind']=kind
    for angle in (45,-45,0):
        a=ax(p,x_tick_rotation=angle,layout_auto_x_ticks=False)
        assert all(t.get_rotation()==angle%360 for t in a.get_xticklabels())

def test_colliding_labels_rotate_only_in_auto_mode_without_changing_names():
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from core.plotting.layout_result import relieve_label_collisions,finish_axes
    fig=Figure(figsize=(3.4,2.6),dpi=160);canvas=FigureCanvasAgg(fig)
    names=['Untreated vehicle control','Vehicle plus antibody','Compound treatment','Recovery at day seven']
    a=fig.subplots();a.plot(range(len(names)),[1,3,1,2]);a.set_xticks(range(len(names)),names,fontsize=9)
    finish_axes(a,{});canvas.draw()
    def collides():
        boxes=[t.get_window_extent(canvas.get_renderer()) for t in a.get_xticklabels()]
        return any(x.x1>=y.x0 for x,y in zip(boxes,boxes[1:]))
    assert collides()
    relieve_label_collisions(fig,{});canvas.draw()
    assert not collides() and all(t.get_rotation()>0 for t in a.get_xticklabels())
    assert [t.get_text() for t in a.get_xticklabels()]==names
    finish_axes(a,{'x_tick_rotation':0,'layout_auto_x_ticks':False})
    relieve_label_collisions(fig,{'x_tick_rotation':0,'layout_auto_x_ticks':False})
    assert all(t.get_rotation()==0 for t in a.get_xticklabels())

def test_follow_template_font_zero_and_reset_preserve_dimensions_and_scientific_state():
    app=QApplication.instance() or QApplication([])
    p=layout_chart_target(_qpcr_panel(),'qpcr_plot:plot-spns1')['payload'];e=ResultEditor(None,'Reset',p)
    scientific=deepcopy(p['fold_change_rows'])
    try:
        e.presets['Fourteen']={'layout_type_size_pt':14,'axis_line_width':1.8}
        e.change_fields(e.state['style'],{'layout_type_size_pt':9,'axis_line_width':4})
        e.change(e.state['style'],'layout_type_size_pt',0)
        assert 'layout_type_size_pt' not in e.state['style']['layout_local_fields']
        e.apply_toolbar_template('personal','Fourteen');s=e.state['style']
        assert s['layout_type_size_pt']==14 and s['axis_line_width']==4
        e.change_fields(s,{'layout_width_mm':110,'layout_height_mm':77,'layout_xlabel':'Specimen','layout_legend_title':'Assay'})
        e.apply_toolbar_template('personal','Fourteen',reset=True)
        assert e.state['style']['axis_line_width']==1.8 and not e.state['style']['layout_local_fields']
        for k,v in [('layout_width_mm',110),('layout_height_mm',77),('layout_xlabel','Specimen'),('layout_legend_title','Assay')]:
            assert e.state['style'][k]==v
        assert e.state['fold_change_rows']==scientific
        e.travel(False);assert e.state['style']['axis_line_width']==4 and e.state['style']['layout_type_size_pt']==14
        e.travel(True);assert e.state['style']['axis_line_width']==1.8
    finally:e.reject();e.deleteLater();app.processEvents()
