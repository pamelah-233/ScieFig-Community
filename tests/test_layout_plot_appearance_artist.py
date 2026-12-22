"""Real backend artist and exported bytes for the per-result mark appearance."""
from copy import deepcopy
from io import BytesIO

import numpy as np
import pandas as pd
import pytest
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from PIL import Image

from core.plotting.chart_kinds import draw_grouped_chart
from core.plotting.qpcr_plot import build_qpcr_figure
from core.plotting.statistics_plot import build_distribution_comparison_figure, build_group_statistics_figure


_GROUPS = {"Control": [1.0, 1.3, 1.6], "Treatment": [2.1, 3.3, 4.5]}
_DATA = {
    "plot_data": [{"group": group, "value": value} for group, values in _GROUPS.items() for value in values],
    "comparisons": [{"group1": "Control", "group2": "Treatment", "label": "ns"}],
}
_PALETTE = {"Control": "#1c4093", "Treatment": "#d56125"}
_MARKS = dict(bar_fill_color="#048a7e", bar_edge_color="#6b2052", bar_line_width=1.75, bar_alpha=.37,
              point_face_color="#f29e54", point_edge_color="#621ea1", point_line_width=1.25, point_alpha=.61,
              point_size=31, point_shape="diamond")


def _point_collection(ax):
    return next(c for c in ax.collections if hasattr(c, "get_sizes"))


def _geometry(ax):
    return ([(r.get_x(),r.get_y(),r.get_width(),r.get_height()) for r in ax.patches],
            tuple(ax.get_xlim()),tuple(ax.get_ylim()),[t.get_text() for t in ax.get_xticklabels()])


def _axis_qpcr(style):
    rows = [{"target":"Demo","group":group,"mean_fold_change":float(np.mean(values)),
             "error":.15,"fold_change":value} for group, values in _GROUPS.items() for value in values]
    return build_qpcr_figure(pd.DataFrame(rows),{},style=style,chart_kind="bar_dot")


def _axis_wb_grouped(style):
    # WB results use this exact shared source; the existing raw P value is not regenerated.
    return build_group_statistics_figure(_DATA,style=style,chart_kind="bar_dot")


@pytest.mark.parametrize("make", [_axis_qpcr, _axis_wb_grouped], ids=("qPCR", "WB-and-grouped-statistics"))
def test_colors_opacity_and_width_are_real_and_leave_data_geometry_alone(make):
    baseline = make({}).axes[0]
    ax = make(_MARKS).axes[0]
    assert _geometry(ax) == _geometry(baseline)
    for patch in ax.patches:
        assert patch.get_facecolor() == pytest.approx(to_rgba(_MARKS["bar_fill_color"], .37))
        assert patch.get_edgecolor() == pytest.approx(to_rgba(_MARKS["bar_edge_color"], .37))
        assert patch.get_linewidth() == 1.75
    dots = _point_collection(ax)
    assert np.array_equal(dots.get_offsets(), _point_collection(baseline).get_offsets())
    assert dots.get_facecolors()[0] == pytest.approx(to_rgba(_MARKS["point_face_color"], .61))
    assert dots.get_edgecolors()[0] == pytest.approx(to_rgba(_MARKS["point_edge_color"], .61))
    assert dots.get_linewidths()[0] == 1.25
    assert dots.get_sizes()[0] == 31


def test_named_series_color_survives_reordering_and_overrides_plain_fill_only_when_selected():
    fig = Figure()
    ax = fig.subplots()
    style=dict(_MARKS, layout_colors=_PALETTE, use_series_colors=True, bar_use_series_colors=True)
    drawn = draw_grouped_chart(ax,_GROUPS,None,chart_kind="bar_dot",style=style,group_order=["Treatment","Control"])
    assert drawn["group_order"] == ["Treatment","Control"]
    bars=drawn["artists"]["bars"]
    assert [r.get_height() for r in bars] == pytest.approx([3.3,1.3])
    assert bars[0].get_facecolor() == pytest.approx(to_rgba(_PALETTE["Treatment"], .37))
    assert bars[1].get_facecolor() == pytest.approx(to_rgba(_PALETTE["Control"], .37))
    # The explicit independent point face must really be used, not the foreground legend color.
    assert drawn["artists"]["scatter"].get_facecolors()[0] == pytest.approx(to_rgba("#f29e54",.61))


def test_frequency_bar_legend_uses_actual_group_patch_and_keeps_histogram_data():
    spec={"series":[{"lane_label":g,"values":vs} for g,vs in _GROUPS.items()]}
    baseline=build_distribution_comparison_figure(spec,frequency_mode="percent").axes[0]
    style=dict(_MARKS,layout_colors=_PALETTE,bar_use_series_colors=True)
    ax=build_distribution_comparison_figure(spec,style=style,frequency_mode="percent").axes[0]
    assert _geometry(ax)==_geometry(baseline)
    for group,container,handle in zip(_GROUPS,ax.containers,ax.get_legend().legend_handles):
        patch=container.patches[0]
        assert patch.get_facecolor()==pytest.approx(to_rgba(_PALETTE[group],.37))
        assert handle.get_facecolor()==patch.get_facecolor()
        assert handle.get_edgecolor()==patch.get_edgecolor()
        assert sum(p.get_height() for p in container.patches)==pytest.approx(100)
    assert [t.get_text() for t in ax.get_legend().get_texts()]==list(_GROUPS)
    assert baseline.containers[0].patches[0].get_alpha()==.85
    explicit=build_distribution_comparison_figure(spec,style=dict(style,bar_use_series_colors=False)).axes[0]
    assert explicit.containers[1].patches[0].get_facecolor()==pytest.approx(to_rgba("#048a7e",.37))


def test_frequency_line_marker_opacity_leaves_connecting_line_opaque_and_legend_accurate():
    spec={"series":[{"lane_label":g,"values":vs} for g,vs in _GROUPS.items()]}
    style=dict(_MARKS,layout_colors=_PALETTE,
               layout_local_fields=["point_edge_color","point_line_width"])
    base=build_distribution_comparison_figure(spec,chart_kind="frequency_line").axes[0]
    ax=build_distribution_comparison_figure(spec,style=style,chart_kind="frequency_line").axes[0]
    for group, original, line, handle in zip(_GROUPS,base.lines,ax.lines,ax.get_legend().legend_handles):
        assert np.array_equal(line.get_xdata(),original.get_xdata()) and np.array_equal(line.get_ydata(),original.get_ydata())
        assert to_rgba(line.get_color())==to_rgba(_PALETTE[group])
        assert line.get_alpha() is None
        assert line.get_marker()=="D"
        assert line.get_markersize()==31*.25
        assert line.get_markeredgewidth()==1.25
        assert line.get_markerfacecolor()==pytest.approx(to_rgba("#f29e54",.61))
        assert line.get_markeredgecolor()==pytest.approx(to_rgba("#621ea1",.61))
        assert handle.get_markerfacecolor()==line.get_markerfacecolor()
        assert handle.get_markeredgecolor()==line.get_markeredgecolor()
        assert original.get_marker()=="o" and to_rgba(original.get_markeredgecolor())==to_rgba(original.get_color())


def test_grouped_line_uses_real_marker_edge_width_and_its_own_opacity():
    base=build_group_statistics_figure(_DATA,chart_kind="line").axes[0]
    style=dict(_MARKS,layout_template_fields=["point_edge_color","point_line_width"])
    ax=build_group_statistics_figure(_DATA,style=style,chart_kind="line").axes[0]
    original,line=base.lines[0],ax.lines[0]
    assert np.array_equal(line.get_xdata(),original.get_xdata()) and np.array_equal(line.get_ydata(),original.get_ydata())
    assert line.get_alpha() is None
    assert line.get_markeredgewidth()==1.25
    assert line.get_markerfacecolor()==pytest.approx(to_rgba("#f29e54",.61))


def test_custom_style_is_visible_in_svg_pdf_png_without_rewriting_raw_data(tmp_path):
    baseline=deepcopy(_DATA)
    fig=_axis_wb_grouped(_MARKS)
    original=_axis_wb_grouped({})
    custom_png=BytesIO()
    plain_png=BytesIO()
    for name in ("svg","pdf","png"):
        fig.savefig(tmp_path/f"artist.{name}",format=name)
        assert (tmp_path/f"artist.{name}").stat().st_size>1000
    svg=(tmp_path/"artist.svg").read_text(encoding="utf-8").lower()
    for color in ("#048a7e","#6b2052","#f29e54","#621ea1"):
        assert color in svg
    assert "opacity: 0.37" in svg and "opacity: 0.61" in svg
    raw_pdf=(tmp_path/"artist.pdf").read_bytes()
    assert raw_pdf.startswith(b"%PDF") and b"/ca 0.37" in raw_pdf and b"/ca 0.61" in raw_pdf
    fig.savefig(custom_png,format="png")
    original.savefig(plain_png,format="png")
    different=np.abs(np.asarray(Image.open(custom_png)).astype(int)-np.asarray(Image.open(plain_png)).astype(int))
    assert np.count_nonzero(different)>1000
    assert _DATA == baseline
