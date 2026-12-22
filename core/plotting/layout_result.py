# Per-result visual settings, independent from statistical inputs
from copy import deepcopy
import math

from core.chart_payload import raw_groups_from_payload

VISUAL = frozenset(('font_family','font_size_pt','axis_label_size_pt','tick_label_size_pt',
    'axis_line_width','bar_line_width','bar_width_fraction','point_size','show_top_spine',
    'show_right_spine','layout_frame','layout_grid','layout_colors','bracket_line_width','point_shape','x_tick_rotation','font_weight'))


def groups(plot):
    raw = raw_groups_from_payload(plot)
    if isinstance(raw, dict):
        return list(raw)
    return list(dict.fromkeys(str(row['group']) for row in raw if row.get('group')))


def visual(style):
    return {key:deepcopy(style[key]) for key in VISUAL if key in style}


def apply_visual(plot, settings):
    style = plot['style']
    original=style.get('layout_colors',{})
    settings=visual(settings)
    requested=settings.pop('layout_colors',{})
    style.update(settings)
    matched={name:requested[name] for name in groups(plot) if name in requested}
    if matched:
        style['layout_colors']={**original,**matched}
    names = groups(plot)
    mapping = style.get('layout_colors', {})
    if mapping:
        old = style.get('series_colors') or [style.get('bar_fill_color','#ffffff')]
        style['layout_colors'] = {n:mapping.get(n,old[i%len(old)]) for i,n in enumerate(names)}
        if names:
            style.update(series_colors=list(style['layout_colors'].values()), use_series_colors=True,
                         bar_use_series_colors=True)


def external_plot(text, label):
    rows, seen = [],set()
    for line in text.splitlines():
        if not line.strip():
            continue
        name, sep, rest = line.partition(':')
        name = name.strip()
        if not sep or not name or name in seen:
            raise ValueError('每行需要一个不同的组名和一组原始数值。')
        seen.add(name)
        for value in rest.split(','):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError('数值必须有限。')
            rows.append(dict(group=name, value=number))
    if not rows or not label.strip():
        raise ValueError('请提供原始数据和纵轴名称。')
    return dict(schema_version=1, family='grouped', chart_kind='bar_dot', style={},
                source_module='external', sample_unit='user input', unit='', y_label=label.strip(),
                statistics_result=dict(plot_data=rows, comparisons=[]))


def finish_axes(ax, style):
    if style.get('layout_grid'):
        ax.set_axisbelow(True)
        ax.grid(axis='y', color='#dedede', linewidth=.45)
    if style.get('layout_ylabel'):
        ax.set_ylabel(style['layout_ylabel'])
    if style.get('layout_title'):
        ax.set_title(style['layout_title'],fontsize=style.get('axis_label_size_pt',8))
    if style.get('layout_auto') is False:
        low,high=style.get('layout_min',0),style.get('layout_max',1)
        if not low<high:raise ValueError('Y min < Y max')
        ax.set_ylim(low,high)
    if style.get('layout_frame'):
        for spine in ax.spines.values():spine.set_visible(True)
    for note in style.get('layout_notes',[]):
        ax.text(note['x'],note['y'],note['text'],transform=ax.transAxes,
                fontsize=note['size'],fontfamily=style.get('font_family','Arial'),
                ha='center',va='center',parse_math=False)

# Format existing comparisons only. Keep tests and numerical results intact.
def displayed_comparisons(records,style):
    mode=style.get('layout_significance','source')
    if mode=='hide':return []
    if mode=='source':return records
    out=[]
    for row in records:
        value=row.get('p_value')
        if type(value) in (int,float) and math.isfinite(value) and 0<=value<=1:
            out.append(dict(row,label=f'P = {value:.4g}' if value else 'P < 0.0001'))
    return out

