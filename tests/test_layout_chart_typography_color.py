from copy import deepcopy

from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from core.plotting.layout_result import finish_axes, visual, PLACEMENT_STYLE

def test_display_layer_font_and_color_inheritance():
    f=Figure();ax=f.subplots(); line,=ax.plot([0,1],[2,3],label='Drug',color='#aabbcc');ax.set_title('Title');ax.set_xlabel('Time');ax.legend()
    source={'family':'grouped','chart_kind':'line','style':{'font_family':'Times New Roman','layout_local_fields':['font_family'],
        'layout_text_color':'#116633','layout_type_size_pt':12,'layout_legend_font_size_pt':8,'layout_legend_text_color':'#552255',
        'layout_legend_edge_color':'#aa7733','layout_legend_frame':True,'layout_legend_font_family':'Microsoft YaHei'}}
    raw=deepcopy(list(line.get_xydata()));finish_axes(ax,source['style'])
    legend=ax.get_legend()
    assert ax.title.get_fontfamily()==['Times New Roman'] and ax.title.get_fontsize()==12
    assert to_rgba(ax.xaxis.label.get_color())==to_rgba('#116633')
    assert legend.get_texts()[0].get_fontfamily()==['Microsoft YaHei'] and legend.get_texts()[0].get_fontsize()==8
    assert to_rgba(legend.get_texts()[0].get_color())==to_rgba('#552255')
    assert legend.get_frame().get_edgecolor()==to_rgba('#aa7733')
    assert line.get_color()=='#aabbcc'
    assert [tuple(x) for x in raw]==[tuple(x) for x in line.get_xydata()]

def test_local_series_appearance_stays_with_placement_not_generic_template():
    fields={'layout_series_styles':{'Control':{'bar_fill_pattern':'/','bar_line_width':1.2,'point_shape':'square'}}}
    assert 'layout_series_styles' in PLACEMENT_STYLE
    assert 'layout_series_styles' not in visual(fields)

def test_series_edit_actions_follow_application_language(monkeypatch):
    from PyQt6.QtWidgets import QApplication,QDialog,QDialogButtonBox,QLabel
    from ui.widgets.chart_series_style import edit_series
    from core.utils.i18n import set_language,get_language
    app=QApplication.instance() or QApplication([])
    originals=get_language();read=[]
    def inspect(dialog):
        msg=dialog.findChild(QLabel,'series_uniform_hint');assert msg and ('按组配色' in msg.text() if get_language()=='zh' else 'Series colors' in msg.text())
        buttons=dialog.findChild(QDialogButtonBox)
        read.append(tuple(buttons.button(k).text() for k in (QDialogButtonBox.StandardButton.Ok,QDialogButtonBox.StandardButton.Cancel)))
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(QDialog,'exec',inspect)
    try:
        for language in ('zh','en'):
            set_language(language)
            assert edit_series(None,'Control',{},None,'#123456',bars=True,points=True,uniform_bars=True) is None
        assert read==[('确定','取消'),('OK','Cancel')]
    finally:
        set_language(originals)

