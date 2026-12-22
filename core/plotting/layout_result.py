# Per-result visual settings, independent from statistical inputs
from copy import deepcopy
import math

from core.chart_payload import raw_groups_from_payload


_LEGEND_FORMAT = frozenset(('layout_legend_font_family','layout_legend_font_size_pt','layout_legend_frame',
                            'layout_legend_ncols','layout_legend_columnspacing','layout_legend_labelspacing','layout_legend_text_color','layout_legend_edge_color'))
_LEGEND_LOCAL = frozenset(('layout_legend_aliases','layout_legend_xy','layout_legend_title'))

def _keyed_labels(labels):
    from collections import Counter
    counts = Counter(labels)
    reserved = set(labels)
    seen = Counter()
    entries = []
    for label in labels:
        seen[label] += 1
        key = label
        if counts[label] > 1:
            key = f'@legend:{seen[label]}:{label}'
            while key in reserved:
                key = '@' + key
            reserved.add(key)
        entries.append((key,label))
    return entries


def legend_entries(plot):
    """Ordered (display key, original text) pairs that the chart actually puts in its legend."""
    series = plot.get('cck8_series')
    kind = plot.get('chart_kind')
    if series and series.get('axis'):
        available = {r['group'] for r in series.get('measurements',())}
        labels=[g for g in plot.get('group_order',()) if kind=='line' or g in available]
    elif kind in ('frequency_line','frequency_bar'):
        from core.plotting.statistics_plot import distribution_series_entries
        return [(k,name) for k,name,_ in distribution_series_entries(plot.get('distribution_result',{})) if name]
    else:
        return []
    return _keyed_labels([s for s in labels if s])


def legend_items(plot):
    return [key for key,_ in legend_entries(plot)]


def _finish_legend(ax, style, legend_series=None):
    legend = ax.get_legend()
    if legend is None:
        return
    ax.patch.set_gid('sciefig_legend_axes')
    position = style.get('layout_legend','source')
    if position == 'hide':
        legend.set_visible(False)
        return
    if legend_series is None:
        handles,labels=ax.get_legend_handles_labels()
    else:
        handles=[handle for handle,_ in legend_series]
        labels=[label for _,label in legend_series]
    # Rebuild only for explicit local formatting. In particular, old plots keep their exact font,
    # handle artists, legend positioning and spacing rather than receiving new UI defaults.
    format_requested = any(k in style for k in (_LEGEND_FORMAT | {'layout_legend_aliases','layout_legend_title'}))
    if format_requested and labels:
        aliases=style.get('layout_legend_aliases') or {}
        display=[str(aliases.get(key) or original) for key,original in _keyed_labels(labels)]
        font=legend.get_texts()[0].get_fontproperties().copy()
        family=style.get('layout_legend_font_family')
        pt=style.get('layout_legend_font_size_pt')
        if family: font.set_family(family)
        if pt is not None and float(pt)>0: font.set_size(float(pt))
        options=dict(prop=font, frameon=style.get('layout_legend_frame',legend.get_frame_on()),
                     title=style.get('layout_legend_title',legend.get_title().get_text()) or None)
        cols=style.get('layout_legend_ncols')
        if cols is not None: options['ncols']=min(len(labels),max(1,int(cols))) if int(cols) else len(labels)
        if 'layout_legend_columnspacing' in style:options['columnspacing']=float(style['layout_legend_columnspacing'])
        if 'layout_legend_labelspacing' in style:options['labelspacing']=float(style['layout_legend_labelspacing'])
        # Feed Matplotlib the real handles (e.g. line+marker vs bar patch), not generated swatches.
        legend=ax.legend(handles,display,**options)
        for text,new,original in zip(legend.get_texts(),display,labels):
            # A user-entered alias is literal, including dollar signs.
            if original != new:text.set_parse_math(False)
        if options['title']:
            legend.get_title().set_parse_math(False)
            legend.get_title().set_fontproperties(font.copy())
    if position=='free':
        xy=style.get('layout_legend_xy')
        if isinstance(xy,(tuple,list)) and len(xy)==2 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in xy):
            legend.set_bbox_to_anchor(tuple(xy),transform=ax.transAxes)
            legend.borderaxespad=0
            legend.set_loc('upper left')
    elif position in ('best','upper right','upper left','lower right','lower left'):
        legend.set_loc(position)
    # SVG coordinate anchors for hit testing, including frameless legends: transparent edges and
    # fill preserve the visible result, while the element retains the full padded legend bounds.
    frame=legend.get_frame()
    frame.set_gid('sciefig_legend_bounds')
    if legend.get_frame_on() and style.get('layout_legend_edge_color'):
        # Matplotlib's legend normally applies 0.8 opacity to the entire patch. An explicit edge
        # must print at the chosen color, without changing the inherited face transparency.
        face=frame.get_facecolor();frame.set_alpha(None);frame.set_facecolor(face);frame.set_edgecolor(style['layout_legend_edge_color'])
    if not legend.get_frame_on():
        legend.set_frame_on(True)
        frame.set_facecolor('none')
        frame.set_edgecolor('none')
    return legend

VISUAL = _LEGEND_FORMAT | frozenset(('font_family','layout_text_color','font_size_pt','axis_label_size_pt','tick_label_size_pt',
    'bar_alpha','bar_fill_color','bar_edge_color','bar_use_series_colors','point_face_color','point_edge_color','point_alpha','point_line_width',
    'axis_line_width','bar_line_width','bar_width_fraction','frequency_bar_width_fraction','tick_width','tick_length',
    'sem_line_width','sem_cap_thick','sem_cap_size','line_width','layout_type_size_pt','layout_legend',
    'layout_y_minor_ticks',
    'point_size','show_top_spine',
    'show_right_spine','layout_frame','layout_grid','layout_colors','bracket_line_width','point_shape','x_tick_rotation','font_weight'))


DEFAULT_CHART_MM = (85.0, 65.0)


def chart_canvas_mm(style):
    width, height = (style.get(key) for key in ('layout_width_mm', 'layout_height_mm'))
    if width is None or height is None:
        return None
    width, height = float(width), float(height)
    if not all(math.isfinite(v) and 15 <= v <= 300 for v in (width, height)):
        raise ValueError('Chart dimensions must be 15–300 mm.')
    return width, height


PLACEMENT_STYLE=VISUAL | _LEGEND_LOCAL | frozenset(('layout_series_styles','layout_title','layout_xlabel','layout_ylabel','layout_notes',
    'layout_width_mm','layout_height_mm','layout_lock_aspect','layout_auto','layout_min','layout_max',
    'layout_y_tick_step','layout_y_minor_ticks',
    'layout_error','layout_significance','layout_auto_x_ticks','layout_template_name','layout_template_source',
    'layout_template_fields','layout_local_fields','layout_local_color_groups','layout_field_uid_keys'))

def render_layout_svg(plot, *, dpi=180):
    from core.chart_payload import render_plot_payload_bytes
    dims=chart_canvas_mm(plot.get('style',{}))
    width,height=dims or DEFAULT_CHART_MM
    return render_plot_payload_bytes(plot,fmt='svg',width_mm=width,height_mm=height,dpi=dpi,exact_canvas=bool(dims))

def chart_controls_for(plot):
    kind = plot.get('chart_kind') or 'bar_dot'
    style = plot.get('style') or {}
    keys = {'axis_line_width','tick_width','tick_length','layout_type_size_pt'}
    raw = kind in ('dot','bar_dot','box_dot','violin_dot')
    group_shape = kind in ('bar','bar_dot','box','box_dot','violin','violin_dot')
    if group_shape: keys.update(('bar_width_fraction', 'bar_line_width'))
    if kind == 'frequency_bar': keys.update(('frequency_bar_width_fraction','bar_line_width'))
    if kind in ('bar','bar_dot','frequency_bar'):keys.update(('bar_use_series_colors','bar_fill_color','bar_edge_color','bar_alpha'))
    if raw or kind in ('line','frequency_line'):
        keys.update(('point_shape','point_face_color','point_edge_color','point_line_width','point_alpha'))
    if raw or kind in ('line','frequency_line'): keys.add('point_size')
    if kind in ('line','frequency_line'): keys.add('line_width')
    summary_errors=(kind in ('bar','bar_dot','line') or (plot.get('cck8_series') and kind=='dot')) and not plot.get('assay_fields')
    if summary_errors:
        keys.add('error_selector')
        if style.get('layout_error') != 'none': keys.update(('sem_line_width','sem_cap_size','sem_cap_thick'))
    comparisons = (plot.get('statistics_result',{}).get('comparisons') or
                   plot.get('statistics',{}).get('targets',{}).get(plot.get('target'),{}).get('comparisons',[]))
    if comparisons and style.get('layout_significance') != 'hide': keys.add('bracket_line_width')
    if kind in ('frequency_bar','frequency_line') or (plot.get('cck8_series') and plot['cck8_series'].get('axis')):
        keys.add('layout_legend')
    return keys


def series_display_labels(plot):
    if plot.get('assay_fields'):
        from core.analysis.assay_field_layout import field_categories
        return field_categories(plot['statistics_result']['plot_data'], plot['assay_fields'].get('field_labels'))
    if plot.get('distribution_result'):
        from collections import Counter
        from core.plotting.statistics_plot import distribution_series_entries
        rows=distribution_series_entries(plot['distribution_result'])
        counts=Counter(label for _,label,_ in rows);seen=Counter();visible={}
        for key,label,_ in rows:
            seen[label]+=1
            visible[key]=label if counts[label]==1 else f'{label} ({seen[label]})'
        return visible
    return dict(legend_entries(plot))

def groups(plot):
    if plot.get('distribution_result'):
        from core.plotting.statistics_plot import distribution_series_entries
        return [k for k,name,_ in distribution_series_entries(plot['distribution_result']) if name]
    if plot.get('cck8_series') or plot.get('chart_kind') in ('frequency_bar','frequency_line'):
        entries=legend_entries(plot)
        if entries:return [key for key,_ in entries]
    raw = raw_groups_from_payload(plot)
    if isinstance(raw, dict):
        return list(raw)
    return list(dict.fromkeys(str(row['group']) for row in raw if row.get('group')))


def visual(style):
    # Free coordinates and data-specific names belong only to this result, not a shared preset.
    return {key:deepcopy(style[key]) for key in VISUAL if key in style
            and not (key=='layout_legend' and style[key]=='free')}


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
            explicit='bar_use_series_colors' in set(style.get('layout_local_fields',()))|set(style.get('layout_template_fields',()))
            style.update(series_colors=list(style['layout_colors'].values()),use_series_colors=True)
            if not explicit and 'bar_use_series_colors' not in settings:style['bar_use_series_colors']=True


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


def auto_x_rotation(style):
    return style.get('layout_auto_x_ticks',
                     'x_tick_rotation' not in style.get('layout_local_fields',()) and not style.get('x_tick_rotation',0))

def rotate_axis_labels(axes,angle):
    axes.tick_params(axis='x',which='major',labelrotation=angle)
    for label in axes.get_xticklabels():
        label.set_rotation_mode('anchor')
        label.set_ha('right' if angle>0 else ('left' if angle<0 else 'center'))

def relieve_label_collisions(figure,style):
    if not auto_x_rotation(style):return
    from matplotlib.backends.backend_agg import RendererAgg
    renderer=RendererAgg(max(1,int(figure.bbox.width)),max(1,int(figure.bbox.height)),figure.dpi)
    for ax in figure.axes:
        labels=[t for t in ax.get_xticklabels() if t.get_visible() and t.get_text()]
        if len(labels)<2:continue
        def overlaps():
            bounds=sorted((t.get_window_extent(renderer) for t in labels),key=lambda box:box.x0)
            return any(a.x1+figure.dpi/72>b.x0 for a,b in zip(bounds,bounds[1:]))
        if overlaps():
            for angle in (30,45,60,90):
                rotate_axis_labels(ax,angle)
                if not overlaps():break

def finish_axes(ax, style, *, legend_series=None):
    rotate_axis_labels(ax,0 if auto_x_rotation(style) else float(style.get('x_tick_rotation',0)))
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
    y_step = style.get('layout_y_tick_step')
    if y_step is not None and float(y_step) > 0:
        step_val = float(y_step)
        if not math.isfinite(step_val):
            raise ValueError('Y tick interval must be finite and positive.')
        y0, y1 = ax.get_ylim()
        span = abs(float(y1) - float(y0))
        if span > 0 and span / step_val > 200:
            raise ValueError('Y tick interval is too small for the current axis range.')
        from matplotlib.ticker import MultipleLocator
        ax.yaxis.set_major_locator(MultipleLocator(step_val))
    minor_count = int(style.get('layout_y_minor_ticks') or 0)
    if minor_count > 0:
        from matplotlib.ticker import AutoMinorLocator
        ax.yaxis.set_minor_locator(AutoMinorLocator(min(10, minor_count + 1)))
        base_tw = float(style.get('tick_width', style.get('axis_line_width', .6)))
        base_tl = float(style.get('tick_length', 3.0))
        ax.tick_params(axis='y', which='minor', width=max(0.2, base_tw * 0.75), length=max(1.5, base_tl * 0.6))
    if style.get('layout_xlabel'):
        ax.set_xlabel(style['layout_xlabel'])
    if style.get('layout_frame'):
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_linewidth(float(style.get('axis_line_width', .6)))
    # Older categorical plots deliberately hide X ticks even though the resolved preset includes
    # tick_length for Y. A saved local/new template edit is the explicit request to change both.
    if 'tick_length' in style and ('tick_length' in style.get('layout_local_fields',()) or
                                   'tick_length' in style.get('layout_template_fields',())):
        ax.tick_params(axis='both',which='major',length=float(style['tick_length']))
    legend = _finish_legend(ax,style,legend_series)
    if style.get('layout_type_size_pt'):
        pt = float(style['layout_type_size_pt'])
        ax.tick_params(axis='both', which='both', labelsize=pt)
        for elem in (ax.xaxis.label, ax.yaxis.label, ax.title, ax.xaxis.get_offset_text(),
                     ax.yaxis.get_offset_text(), *ax.texts):
            elem.set_fontsize(pt)
        if legend and not style.get("layout_legend_font_size_pt"):
            for elem in (*legend.get_texts(), legend.get_title()): elem.set_fontsize(pt)
    for note in style.get('layout_notes',[]):
        ax.text(note['x'],note['y'],note['text'],transform=ax.transAxes,
                fontsize=note['size'],fontfamily=style.get('font_family','Arial'),
                ha='center',va='center',parse_math=False)
    fields=set(style.get('layout_template_fields',()))|set(style.get('layout_local_fields',()))
    family=style.get('font_family') if 'font_family' in fields else None
    ink=style.get('layout_text_color')
    if family or ink:
        for label in (ax.title,ax.xaxis.label,ax.yaxis.label,ax.xaxis.get_offset_text(),ax.yaxis.get_offset_text(),
                      *ax.get_xticklabels(),*ax.get_yticklabels(),*ax.texts):
            if family:label.set_fontfamily(family)
            if ink:label.set_color(ink)
    if legend:
        for label in (*legend.get_texts(),legend.get_title()):
            if family and not style.get('layout_legend_font_family'):label.set_fontfamily(family)
            color=style.get('layout_legend_text_color') or ink
            if color:label.set_color(color)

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

