"""Fresh source data updates presentation without resurrecting explicit local resets."""
from copy import deepcopy
import json
from types import SimpleNamespace

from core.chart_payload import attach_plot_payload
from core.models import ExternalImagePanel
from core.models.composer import PanelReference
from core.plotting.chart_kinds import build_plot_payload_figure
from core.plotting.layout_result import legend_entries
from ui.controllers.composer_intake import _without_unsafe_edits, local_plot_appearance


def _asset(plot, override=None):
    p = ExternalImagePanel(panel_id='test')
    attach_plot_payload(p, deepcopy(plot))
    if override is not None:
        # JSON round trip matches placement metadata in saved .sfig.
        p.data['placement_plot_appearance'] = json.loads(json.dumps(override))
    return p


def _refresh(saved, original, fresh, override=None):
    override = local_plot_appearance(saved, original) if override is None else override
    warnings, result, persisted = _without_unsafe_edits(
        SimpleNamespace(), PanelReference(panel_uid='fixture', source_module='qpcr'), _asset(saved, override), _asset(fresh))
    assert not warnings
    return result, persisted


def _qpcr():
    from test_layout_chart_adapter import _qpcr_panel
    from ui.layout_adapters.chart_adapter import layout_chart_target
    return layout_chart_target(_qpcr_panel(), 'qpcr_plot:plot-spns1')['payload']


def test_clear_only_old_group_properties_and_keep_fresh_data_and_local_size():
    before = _qpcr()
    before['style'].update(layout_series_styles={'siCtrl': {'bar_fill_pattern': '/', 'bar_line_width': 2.1}},
                           layout_width_mm=85, layout_height_mm=65)
    saved = deepcopy(before)
    saved['style'].pop('layout_series_styles')
    saved['style'].update(layout_xlabel='Follow-up', layout_width_mm=98)
    fresh = deepcopy(before)
    fresh['style']['layout_series_styles']['siCtrl']['point_shape'] = 'square'
    fresh['style']['font_family'] = 'DejaVu Sans Mono'
    for row in fresh['fold_change_rows']:
        row['fold_change'] = row.get('fold_change', 1.0) + 3
    orig = deepcopy(fresh)

    result, persisted = _refresh(saved, before, fresh)
    st = result['style']
    assert st['layout_series_styles'] == {'siCtrl': {'point_shape': 'square'}}
    assert st['layout_xlabel'] == 'Follow-up' and st['layout_width_mm'] == 98 and st['layout_height_mm'] == 65
    assert st['font_family'] == 'DejaVu Sans Mono'
    assert result['fold_change_rows'] == orig['fold_change_rows']
    assert fresh == orig
    assert ['layout_series_styles', 'siCtrl', 'bar_fill_pattern'] in persisted['style_removals']
    assert ['layout_series_styles', 'siCtrl', 'bar_line_width'] in persisted['style_removals']
    assert build_plot_payload_figure(result).axes[0].patches[0].get_hatch() is None


def test_clear_alias_by_identity_and_do_not_replace_other_source_aliases():
    from test_layout_legend_render import freq
    before = freq('frequency_bar')
    left,right = (key for key,_ in legend_entries(before))
    before['style'].update(layout_legend_aliases={left: 'Old left', right: 'Old right'})
    saved = deepcopy(before)
    saved['style']['layout_legend_aliases'].pop(left)
    fresh = deepcopy(before)
    fresh['style']['layout_legend_aliases'][right] = 'New right'
    result, persisted = _refresh(saved, before, fresh)
    assert result['style']['layout_legend_aliases'] == {right: 'New right'}
    legend = build_plot_payload_figure(result).axes[0].get_legend()
    assert [text.get_text() for text in legend.get_texts()] == ['Lane', 'New right']
    assert ['layout_legend_aliases', left] in persisted['style_removals']


def test_cleared_local_font_and_template_do_not_reappear_and_unrelated_style_survives():
    before = _qpcr()
    before['style'].update(font_family='Courier New', layout_type_size_pt=11,
                           layout_template_name='Demo', layout_template_source='personal',
                           layout_template_fields=['font_family'], layout_local_fields=['layout_type_size_pt'])
    saved = deepcopy(before)
    cleared = ('font_family', 'layout_type_size_pt', 'layout_template_name', 'layout_template_source',
               'layout_template_fields', 'layout_local_fields')
    for key in cleared:
        saved['style'].pop(key)
    saved['style']['layout_xlabel']='After reset'
    fresh = deepcopy(before)
    fresh['style'].update(layout_ylabel='New numerical result', bar_line_width=0.95)
    result, persisted = _refresh(saved, before, fresh)
    assert all(key not in result['style'] for key in cleared)
    assert result['style']['layout_xlabel']=='After reset' and result['style']['layout_ylabel']=='New numerical result'
    assert result['style']['bar_line_width']==0.95
    assert all([key] in persisted['style_removals'] for key in cleared)


def test_old_positive_only_style_keeps_previous_project_semantics():
    before = _qpcr()
    before['style']['layout_series_styles'] = {'siCtrl': {'bar_fill_pattern': '/'}}
    override = {'style': {'layout_series_styles': {'siSpns1': {'point_shape': 'diamond'}}}, 'kind': ''}
    result, persisted = _refresh(before, before, before, override)
    assert result['style']['layout_series_styles'] == override['style']['layout_series_styles']
    assert 'style_removals' not in persisted
