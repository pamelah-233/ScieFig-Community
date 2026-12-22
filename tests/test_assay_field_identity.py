from copy import deepcopy
from math import isclose
import pytest
from matplotlib.colors import to_hex
from core.analysis import assay_field_layout as fields
from core.plotting.chart_kinds import build_plot_payload_figure
from core.plotting.layout_result import groups,series_display_labels
from test_assay_result_layout import Source


def source(task):
    p=Source(); p.imgs=[dict(uid='a',source_name='A.png',group='Ctrl'),dict(uid='b',source_name='Ctrl · A.png')]
    if task=='scratch':
        p.analysis['scratch_measurements']={key:dict(status='measured',orientation='vertical',width_slope=0,
            mean_width_px=value,wound_area_pct=value,wound_area_px=value) for key,value in [('a',0),('b',48)]}
        metric='mean_width_px'
    else:
        p.analysis['transwell_measurements']={key:{'cell_count':value} for key,value in [('a',0),('b',48)]}
        metric='cell_count'
    fields.enable_layout(p,task)
    return p,f'{task}_plot:{metric}'


@pytest.mark.parametrize('task',['scratch','transwell'])
@pytest.mark.parametrize('kind',['bar','dot'])
def test_each_field_is_an_observation_and_style_survives_order_and_renaming(task,kind):
    p,k=source(task); row=p.data['assay_result_appearance'][k]; row['chart_kind']=kind
    orig=deepcopy(p.analysis)
    s=fields.payload(p,k);a,b=groups(s)
    assert a!=b and set(series_display_labels(s).values())=={'Ctrl · A.png [1]','Ctrl · A.png [2]'}
    s['style'].update(layout_colors={a:'#983723',b:'#008593'},use_series_colors=True,bar_use_series_colors=True,
                      layout_series_styles={b:{'point_shape':'diamond','bar_edge_color':'#009999','bar_line_width':3}})
    row['style']=deepcopy(s['style'])
    for reverse in [False,True]:
        if reverse:p.imgs.reverse();p.imgs[0]['group']='new'
        s=fields.payload(p,k); ax=build_plot_payload_figure(s).axes[0]
        expected=[48,0] if reverse else [0,48]
        assert [r['value'] for r in s['statistics_result']['plot_data']]==expected
        assert [t.get_text() for t in ax.get_xticklabels()]==list(series_display_labels(s).values())
        if kind=='bar':
            assert [z.get_height() for z in ax.patches]==expected
            assert all(to_hex(z.get_facecolor())==('#008593' if v else '#983723') for z,v in zip(ax.patches,expected))
            assert ax.patches[expected.index(48)].get_linewidth()==3
        else:
            assert list(ax.collections[0].get_offsets()[:,1])==expected
            assert len(ax.collections[0].get_paths())==2
    assert p.analysis==orig


def test_legacy_collision_style_never_assigned_by_guess():
    p,k=source('transwell');p.imgs.append(dict(uid='other',source_name='@field:a'))
    p.analysis['transwell_measurements']['other']={'cell_count':12}
    color={'Ctrl · A.png':'#111111','@field:a':'#127978'}
    p.data['assay_result_appearance'][k]['style']={'layout_colors':color,
        'layout_local_color_groups':list(color),'layout_series_styles':{'@field:a':{'point_shape':'square'}}}
    s=fields.payload(p,k)
    assert s['style']['layout_colors']=={'@field:other':'#127978'}
    assert s['style']['layout_local_color_groups']==['@field:other']
    assert s['style']['layout_series_styles']=={'@field:other':{'point_shape':'square'}}
    assert fields.field_appearance(s['statistics_result']['plot_data'],s['style'])==s['style']
    assert p.data['assay_result_appearance'][k]['style']['layout_colors']==color
def test_generated_tick_caption_cannot_hide_literal_third_filename():
    rows=[{'group':'X','image_uid':'a'},{'group':'X','image_uid':'b'},{'group':'X [1]','image_uid':'c'}]
    assert len(set(fields.field_categories(rows).values()))==3
    assert fields.field_categories(rows)==fields.field_categories(rows[::-1])
def test_old_placement_reset_delta_targets_uid_without_removing_sibling():
    from ui.controllers.composer_intake import local_plot_appearance,_apply_placement_style
    p,k=source('transwell');p.imgs[1]['source_name']='B.png'
    legacy=fields.payload(p,k);legacy['style']={'layout_series_styles':{'B.png':{'bar_fill_pattern':'x'}}}
    current=deepcopy(legacy)
    current['style']=fields.field_appearance(current['statistics_result']['plot_data'],legacy['style'])
    current['style'].pop('layout_series_styles')
    delta=local_plot_appearance(current,legacy)
    assert delta['style_removals']==[['layout_series_styles','@field:b','bar_fill_pattern']]
    fresh=deepcopy(current);fresh['style']['layout_series_styles']={
        '@field:a':{'bar_fill_pattern':'/'},'@field:b':{'bar_fill_pattern':'x','bar_line_width':1.2}}
    _apply_placement_style(fresh,delta['style'],delta['style_removals'])
    assert fresh['style']['layout_series_styles']=={'@field:a':{'bar_fill_pattern':'/'},'@field:b':{'bar_line_width':1.2}}
