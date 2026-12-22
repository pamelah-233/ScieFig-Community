from copy import deepcopy
from types import SimpleNamespace
import pytest
from matplotlib.collections import PathCollection
from matplotlib.lines import Line2D
from matplotlib.offsetbox import DrawingArea
from matplotlib.patches import Rectangle

from core.analysis.cck8_layout import build_layout_figure, enable_layout, layout_payload, layout_records
from core.plotting.layout_result import groups, legend_entries

@pytest.mark.parametrize('kind', ['line','bar','dot','bar_dot'])
@pytest.mark.parametrize('edited', [False,True])
def test_literal_groups_in_legend_and_editor(kind,edited):
    names=['_Ctrl','Drug','_nolegend_']
    raw=[[g,x,i+delta] for i,g in enumerate(names) for x in ('0h','24h') for delta in (.25,.75)]
    panel=SimpleNamespace(data={'cck8':{'sheets':[dict(name='Sheet',axis=[['0h',0],['24h',24]],records=deepcopy(raw))]}})
    enable_layout(panel)
    payload=layout_payload(panel,next(layout_records(panel))[0],language='en')
    payload['chart_kind']=kind
    names=payload['group_order']
    assert set(names)=={'_Ctrl','Drug','_nolegend_'}
    original=deepcopy(payload['cck8_series'])
    if edited:
        payload['style'].update(layout_legend_aliases={'_Ctrl':'_Reference'},layout_legend_font_size_pt=10,
            layout_series_styles={'_Ctrl':{'bar_fill_pattern':'/','point_shape':'diamond'}})
    assert legend_entries(payload)==[(s,s) for s in names] and groups(payload)==names
    ax=build_layout_figure(payload).axes[0];leg=ax.get_legend()
    assert [t.get_text() for t in leg.get_texts()]==[('_Reference' if edited and s=='_Ctrl' else s) for s in names]
    boxes=[b.get_children() for b in leg.findobj(DrawingArea) if b.get_children()]
    expected={'line':[Line2D],'bar':[Rectangle],'dot':[PathCollection],'bar_dot':[Rectangle,PathCollection] if edited else [Rectangle]}[kind]
    assert len(boxes)==len(names)
    for items in boxes:
        assert len(items)==len(expected) and all(isinstance(i,t) for i,t in zip(items,expected))
    assert payload['cck8_series']==original and panel.data['cck8']['sheets'][0]['records']==raw
