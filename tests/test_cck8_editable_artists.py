"""CCK-8 legend handles describe the actual measured series. No fabricated axis points."""
from copy import deepcopy
from types import SimpleNamespace
from math import isclose, isnan
from matplotlib.colors import to_rgba
from core.analysis.cck8_layout import enable_layout, layout_records, layout_payload, build_layout_figure

def test_timecourse_bar_and_dot_styles_preserve_measurements_and_legend_handles():
    p=SimpleNamespace(data={'cck8':{'sheets':[{'name':'Plate','axis':[['0 h',0],['24 h',24],['48 h',48]],
               'records':[['Control','0 h',1],['Control','0 h',3],['Control','24 h',3],['Drug','0 h',2],['Drug','48 h',4]]}]}})
    enable_layout(p)
    row=layout_payload(p,next(layout_records(p))[0],language='en')
    original=deepcopy(row['cck8_series'])
    st=row['style'];st.update(layout_colors={'Control':'#233455','Drug':'#bb7733'},bar_use_series_colors=True,
           bar_edge_color='#669977',bar_line_width=2.1,bar_alpha=.44,point_shape='diamond',point_size=36,
           point_face_color='#227799',point_edge_color='#663355',point_line_width=1.8,point_alpha=.62,
           layout_local_fields=['point_face_color','point_edge_color','point_line_width','point_alpha'],
           layout_legend_aliases={'Drug':'Treatment'},layout_error='none')
    ax=build_layout_figure(row,'bar').axes[0]
    assert [t.get_text() for t in ax.get_legend().get_texts()]==['Control','Treatment']
    for handle,prefix in zip(ax.get_legend().legend_handles,['Control','Drug']):
        assert handle.get_facecolor()==to_rgba(st['layout_colors'][prefix],.44)
        assert handle.get_edgecolor()==to_rgba('#669977',.44) and isclose(handle.get_linewidth(),2.1)
    assert [patch.get_height() for patch in ax.patches]==[2,3,2,4]
    st.update(bar_use_series_colors=False,bar_fill_color='#00aabb')
    ax=build_layout_figure(row,'bar_dot').axes[0]
    assert all(x.get_facecolor()==to_rgba('#00aabb',.44) for x in ax.patches)
    assert all(tuple(c.get_facecolors()[0])==to_rgba('#227799',.62) and tuple(c.get_edgecolors()[0])==to_rgba('#663355',.62) and isclose(c.get_linewidths()[0],1.8) for c in ax.collections)
    ax=build_layout_figure(row,'dot').axes[0]
    for artist in ax.get_legend().legend_handles:
        assert tuple(artist.get_facecolors()[0])==to_rgba('#227799',.62)
        assert tuple(artist.get_edgecolors()[0])==to_rgba('#663355',.62)
    ax=build_layout_figure(row,'line').axes[0]
    for artist in [l for l in ax.lines if l.get_label() in ('Drug','Control')]+ax.get_legend().legend_handles:
        assert artist.get_marker()=='D' and isclose(artist.get_markersize(),6)
        assert to_rgba(artist.get_markerfacecolor())==to_rgba('#227799',.62)
        assert to_rgba(artist.get_markeredgecolor())==to_rgba('#663355',.62)
        assert isclose(artist.get_markeredgewidth(),1.8) and artist.get_alpha() is None
    assert isnan(next(x for x in ax.lines if x.get_label()=='Drug').get_ydata()[1])
    assert row['cck8_series']==original
