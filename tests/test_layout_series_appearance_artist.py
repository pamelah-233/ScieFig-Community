"""Per-series mark styling is checked against real Matplotlib artists and rendered files."""
from io import BytesIO

from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from matplotlib.markers import MarkerStyle
import numpy as np
import pandas as pd
from PIL import Image
import pytest

from core.plotting.chart_kinds import draw_grouped_chart
from core.plotting.qpcr_plot import build_qpcr_figure
from core.plotting.statistics_plot import (
    build_distribution_comparison_figure, build_group_statistics_figure, distribution_series_entries,
)

_RAW = {"Alpha":[1.,1.3,1.6], "Beta":[1.9,2.7,3.8], "Gamma":[3.,4.1,4.8]}
_RESULTS = {"plot_data":[{"group":g,"value":v} for g,rows in _RAW.items() for v in rows],"comparisons":[]}
_PALETTE = {"Alpha":"#287696","Beta":"#B7A521","Gamma":"#398060"}
_STYLE = {
    "bar_use_series_colors":True,"use_series_colors":True,"layout_colors":_PALETTE,
    "bar_alpha":.7,"bar_edge_color":"#161A20","bar_line_width":.8,
    "layout_series_styles":{
        "Alpha":{"bar_fill_pattern":"none","bar_edge_color":"#963714","bar_line_width":1.8,"point_shape":"square"},
        "Beta":{"bar_fill_pattern":"/","bar_edge_color":"#575B10","bar_line_width":.4,"point_shape":"diamond"},
    },
}


def _points(ax):
    return next(c for c in ax.collections if hasattr(c, "get_sizes"))


def _path_matches(path, marker):
    mark = MarkerStyle(marker)
    expected = mark.get_path().transformed(mark.get_transform())
    return np.allclose(path.vertices,expected.vertices) and np.array_equal(path.codes,expected.codes)


def _bars_geometry(ax):
    return [(b.get_x(),b.get_y(),b.get_width(),b.get_height()) for b in ax.patches]


def _figure_qpcr(style):
    rows=[dict(target="T",group=g,fold_change=v,mean_fold_change=float(np.mean(vals)),error=.12)
          for g,vals in _RAW.items() for v in vals]
    return build_qpcr_figure(pd.DataFrame(rows),{},chart_kind="bar_dot",style=style)


def _figure_grouped(style):
    return build_group_statistics_figure(_RESULTS,chart_kind="bar_dot",style=style)


@pytest.mark.parametrize("make",[_figure_qpcr,_figure_grouped], ids=["qpcr","wb_grouped"])
def test_hollow_hatch_and_markers_preserve_every_qpcr_or_wb_figure_coordinate(make):
    base = make({k:v for k,v in _STYLE.items() if k!="layout_series_styles"}).axes[0]
    ax = make(_STYLE).axes[0]
    assert _bars_geometry(ax)==_bars_geometry(base)
    assert ax.get_xlim()==base.get_xlim() and ax.get_ylim()==base.get_ylim()
    assert [x.get_text() for x in ax.get_xticklabels()]==["Alpha","Beta","Gamma"]
    a,b,c=ax.patches
    assert a.get_facecolor()[3]==0 and a.get_edgecolor()==pytest.approx(to_rgba("#963714",.7))
    assert a.get_linewidth()==1.8 and not a.get_hatch()
    assert b.get_facecolor()==pytest.approx(to_rgba(_PALETTE["Beta"],.7)) and b.get_hatch()=="/"
    assert b.get_edgecolor()==pytest.approx(to_rgba("#575B10",.7)) and b.get_linewidth()==.4
    assert c.get_facecolor()==base.patches[2].get_facecolor() and not c.get_hatch()
    assert c.get_edgecolor()==base.patches[2].get_edgecolor() and c.get_linewidth()==.8
    pts = _points(ax)
    assert np.array_equal(pts.get_offsets(),_points(base).get_offsets())
    assert len(pts.get_paths())==9
    for i,p in enumerate(pts.get_paths()):
        assert _path_matches(p,("s","D","o")[i//3])


def test_named_group_style_follows_series_when_group_order_changes():
    ax=Figure().subplots()
    drawn=draw_grouped_chart(ax,_RAW,None,chart_kind="bar_dot",style=_STYLE,group_order=["Gamma","Alpha","Beta"])
    assert list(drawn["positions"])==["Gamma","Alpha","Beta"]
    assert [b.get_height() for b in ax.patches]==pytest.approx([np.mean(_RAW[g]) for g in drawn["group_order"]])
    assert ax.patches[0].get_facecolor()==pytest.approx(to_rgba(_PALETTE["Gamma"],.7))
    assert ax.patches[1].get_facecolor()[3]==0 and ax.patches[2].get_hatch()=="/"
    for i,p in enumerate(_points(ax).get_paths()):
        assert _path_matches(p,("o","s","D")[i//3])


def test_grouped_line_keeps_one_connection_and_group_markers_at_the_exact_same_points():
    base=build_group_statistics_figure(_RESULTS,chart_kind="line").axes[0]
    new=build_group_statistics_figure(_RESULTS,chart_kind="line",style=_STYLE).axes[0]
    assert np.array_equal(base.lines[0].get_xdata(),new.lines[0].get_xdata())
    assert np.array_equal(base.lines[0].get_ydata(),new.lines[0].get_ydata())
    assert new.lines[0].get_marker()=="None"
    marks=[l for l in new.lines[1:] if len(l.get_xdata())==1 and l.get_marker() in ("o","s","D")]
    assert [mark.get_marker() for mark in marks]==["s","D","o"]
    assert [mark.get_xdata()[0] for mark in marks]==list(base.lines[0].get_xdata())
    assert [mark.get_ydata()[0] for mark in marks]==list(base.lines[0].get_ydata())


def _replicated_labels():
    return {"series":[
        {"lane_label":"Same","values":[.7,1.3,2.,2.4]},
        {"lane_label":"Same","values":[1.1,1.7,2.2,3.]},
        {"lane_label":"_Not in legend","values":[1.4,2.,2.8,3.2]},
    ]}


def test_frequency_duplicate_label_legend_follows_actual_patch_of_the_second_series_only():
    data=_replicated_labels()
    keys=[k for k,_,row in distribution_series_entries(data)]
    assert keys==["@legend:1:Same","@legend:2:Same","_Not in legend"]
    initial=build_distribution_comparison_figure(data,frequency_mode="percent").axes[0]
    style={"layout_series_styles":{keys[1]:{"bar_fill_pattern":"x","bar_edge_color":"#B42C87","bar_line_width":1.6}}}
    ax=build_distribution_comparison_figure(data,frequency_mode="percent",style=style).axes[0]
    assert _bars_geometry(ax)==_bars_geometry(initial)
    assert not ax.containers[0].patches[0].get_hatch() and not ax.containers[2].patches[0].get_hatch()
    altered=ax.containers[1].patches[0]
    assert altered.get_hatch()=="x" and altered.get_linewidth()==1.6
    handles=ax.get_legend().legend_handles
    assert [t.get_text() for t in ax.get_legend().get_texts()]==["Same","Same","_Not in legend"]
    assert not handles[2].get_hatch()
    assert handles[2].get_facecolor()==ax.containers[2].patches[0].get_facecolor()
    assert not handles[0].get_hatch()
    assert handles[1].get_hatch()==altered.get_hatch()
    assert handles[1].get_linewidth()==altered.get_linewidth()
    assert handles[1].get_edgecolor()==altered.get_edgecolor()


def test_duplicates_keep_group_point_identity_when_switching_frequency_line_to_dot():
    data=_replicated_labels()
    key=distribution_series_entries(data)[1][0]
    style={"layout_series_styles":{key:{"point_shape":"diamond"}}}
    ax=build_distribution_comparison_figure(data,chart_kind="frequency_line",style=style).axes[0]
    assert [line.get_marker() for line in ax.lines]==["o","D","o"]
    assert [line.get_marker() for line in ax.get_legend().legend_handles]==["o","D","o"]
    assert [t.get_text() for t in ax.get_legend().get_texts()]==["Same","Same","_Not in legend"]
    dots=build_distribution_comparison_figure(data,chart_kind="dot",style=style).axes[0]
    initial=build_distribution_comparison_figure(data,chart_kind="dot").axes[0]
    paths=_points(dots).get_paths()
    assert np.array_equal(_points(dots).get_offsets(),_points(initial).get_offsets())
    for i,p in enumerate(paths):
        assert _path_matches(p,("o","D","o")[i//4])


def test_explicit_solid_and_inherited_default_dont_change_previous_renders_and_exports_keep_hatch(tmp_path):
    base = _figure_grouped({k:v for k,v in _STYLE.items() if k!="layout_series_styles"})
    solid = _figure_grouped({**_STYLE,"layout_series_styles":{"Alpha":{"bar_fill_pattern":"solid"}}})
    a,b=BytesIO(),BytesIO()
    base.savefig(a,format="png");solid.savefig(b,format="png")
    assert a.getvalue()==b.getvalue()
    custom=_figure_grouped(_STYLE)
    for extension in ("png","svg","pdf"):
        p=tmp_path/f"series_styles.{extension}"
        custom.savefig(p,format=extension)
        assert p.stat().st_size>1000
    svg=(tmp_path/"series_styles.svg").read_text(encoding="utf-8").lower()
    assert "<pattern" in svg and "#963714" in svg and "#575b10" in svg
    pdf=(tmp_path/"series_styles.pdf").read_bytes()
    assert b"/Pattern" in pdf and pdf.startswith(b"%PDF")
    a.seek(0)
    assert np.count_nonzero(np.asarray(Image.open(a))!=np.asarray(Image.open(tmp_path/"series_styles.png")))>1000
