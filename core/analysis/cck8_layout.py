"""Stable CCK-8 worksheet results for the shared Layout/Composer editor."""
from copy import deepcopy
from uuid import uuid4
from core.analysis.cck8 import CCK8ImportError, cck8_control, cck8_groups, summarize_cck8
from core.utils.i18n import tr


def enable_layout(panel):
    state=panel.data.get('cck8',{})
    if not state.get('sheets'):
        return
    for sheet in state['sheets']:
        sheet.setdefault('layout_id',uuid4().hex)
    state.setdefault('layout_appearance',{})
    for sheet in state['sheets']:
        state['layout_appearance'].setdefault(sheet['layout_id'],{})


def layout_records(panel):
    state=panel.data.get('cck8',{})
    for sheet in state.get('sheets',[]):
        uid=sheet.get('layout_id')
        if uid and uid in state.get('layout_appearance',{}):
            yield 'cck8_plot:'+uid,state['layout_appearance'][uid]


def layout_payload(panel,key, *, language=None):
    if not isinstance(key,str) or not key.startswith('cck8_plot:'):
        return None
    state=panel.data.get('cck8',{})
    uid=key.split(':',1)[1]
    sheet=next((sheet for sheet in state.get('sheets',[]) if sheet.get('layout_id')==uid),None)
    if sheet is None:
        return None
    appearance=state.get('layout_appearance',{}).get(uid,{})
    mode=state.get('mode','raw')
    control=state.get('control','')
    group_names=cck8_groups(sheet)
    if mode=='relative' and control not in group_names:
        control=cck8_control(group_names)
    try:
        data=summarize_cck8(sheet,mode,control)
    except CCK8ImportError:
        return None
    if not data:
        return None
    rows=[{'group':row['group'],'value':value} for row in data for value in row['values']]
    from core.utils.i18n import TRANSLATIONS
    translate = tr if language is None else TRANSLATIONS[language].__getitem__
    y=translate('cck8_'+mode)
    x=sheet.get('x_label') or translate('cck8_x' if sheet.get('axis') else 'cck8_group')
    allowed=('line','bar','bar_dot','dot') if sheet['axis'] else ('bar','bar_dot','dot')
    chart_kind=appearance.get('chart_kind')
    if chart_kind not in allowed:
        chart_kind='line' if sheet['axis'] else 'dot'
    return dict(schema_version=1,family='grouped',source_module='cck8',target=sheet['name'],
        plot_type='cck8_series', chart_kind=chart_kind, group_order=group_names,
        style=deepcopy(appearance.get('style',{})), sample_unit='well', unit='',
        y_label=y,x_label=x,statistics_result={'plot_data':rows,'comparisons':[]},
        cck8_series={'axis':deepcopy(sheet['axis']),'measurements':data,'mode':mode,'control':control,
                     'preset':state.get('preset','Nature'),'allowed':list(allowed)})


def build_layout_figure(payload,chart_kind=None,style_override=None):
    from itertools import cycle
    from math import nan
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from core.plotting.style_presets import apply_matplotlib_preset,get_journal_preset,plot_style_from_preset
    from core.plotting.layout_result import finish_axes
    from core.plotting.chart_kinds import bar_appearance, point_appearance, line_marker_appearance, series_point_marker
    from matplotlib.container import Container
    spec=payload['cck8_series']
    groups=payload['group_order']
    kind=chart_kind if chart_kind in spec['allowed'] else payload['chart_kind']
    if kind not in spec['allowed']:
        kind=spec['allowed'][0]
    preset=get_journal_preset(spec['preset'])
    style={**plot_style_from_preset(preset),**payload['style'],**(style_override or {})}
    error_mode=style.get('layout_error','SEM')
    fill_fraction=max(.05,min(.98,float(style['bar_width_fraction'])))
    data={(r['group'],r['x']):r for r in spec['measurements']}
    points=spec['axis']
    palette=cycle(style['series_colors'])
    with rc_context():
        apply_matplotlib_preset(preset)
        fig=Figure(figsize=(6.5,4.4),layout='constrained',facecolor='white')
        ax=fig.subplots()
        legend_series=[]
        for i,group in enumerate(groups):
            point_marker=series_point_marker(style,group)
            combine_marks=bool(kind=='bar_dot' and points and style.get('layout_series_styles'))
            suggested=next(palette)
            color=style.get('layout_colors',{}).get(group,suggested)
            values=[(x,pos,data.get((group,x))) for x,pos in points] if points else [(None,i,data.get((group,None)))]
            if kind=='line':
                line,=ax.plot([pos for _,pos,_ in values],[r['mean'] if r else nan for _,_,r in values],
                        color=color,marker=point_marker,linewidth=style.get('line_width',1.2),markersize=style['point_size']**.5,label=group,
                        **line_marker_appearance(style,color,default_edge=color))
                legend_series.append((line,group))
            dx=min((b[1]-a[1] for a,b in zip(points,points[1:]) if b[1]>a[1]),default=1.)
            slot=dx/max(1,len(groups)) if points else 1.
            width=slot*fill_fraction
            first=True
            for n,(_,pos,row) in enumerate(values):
                if not row:
                    continue
                center=pos + ((i-(len(groups)-1)/2)*slot if points and kind!='line' else 0)
                if kind in ('bar','bar_dot'):
                    fill=color if style.get('bar_use_series_colors',True) else style['bar_fill_color']
                    bars=ax.bar(center,row['mean'],width=width,label=group if first and points and not combine_marks else None,
                                **bar_appearance(style,fill,group=group,default_alpha=.78))
                if kind in ('bar_dot','dot'):
                    offsets=[center+width*.55*(j/max(1,len(row['values'])-1)-.5) for j in range(len(row['values']))]
                    if len(offsets)==1:
                        offsets=[center]
                    observed=ax.scatter(offsets,row['values'],marker=point_marker,s=style['point_size'],
                               label=group if first and points and kind=='dot' else None,
                               **point_appearance(style,color,default_edge=style['point_edge_color']))
                if first and points and kind!='line':
                    if combine_marks:
                        handle=Container((bars.patches[0],observed),label=group)
                        ax.add_container(handle)
                    else:
                        handle=observed if kind=='dot' else bars
                    legend_series.append((handle,group))
                if error_mode!='none' and len(row['values'])>1:
                    from statistics import stdev
                    error=stdev(row['values']) if error_mode=='SD' else row['sem']
                    ax.errorbar(center,row['mean'],yerr=error,fmt='_' if kind=='dot' else 'none',
                                color='#242424' if kind!='line' else color,capsize=style['sem_cap_size'],
                                elinewidth=style['sem_line_width'],capthick=style['sem_cap_thick'])
                elif kind=='dot':
                    ax.plot(center,row['mean'],marker='_',color=color,linestyle='none')
                first=False
        ax.set_xticks([pos for _,pos in points] if points else range(len(groups)),
                      [x for x,_ in points] if points else groups,rotation=style.get('x_tick_rotation',0))
        ax.set_xlabel(payload['x_label']);ax.set_ylabel(payload['y_label'])
        ax.tick_params(labelsize=style.get('tick_label_size_pt',style.get('font_size_pt',9)),width=style['tick_width'],length=style['tick_length'])
        for spine in ax.spines.values():spine.set_linewidth(style['axis_line_width'])
        for label in (ax.xaxis.label,ax.yaxis.label):
            label.set_fontsize(style.get('axis_label_size_pt',9))
        for direction,option in [('top','show_top_spine'),('right','show_right_spine')]:
            if option in style:
                ax.spines[direction].set_visible(bool(style[option]))
        if points:
            ax.legend([handle for handle,_ in legend_series],[group for _,group in legend_series],loc='best')
        finish_axes(ax,style,legend_series=legend_series)
        return fig
