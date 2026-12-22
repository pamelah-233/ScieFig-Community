"""Within each worksheet group, visual marks repeat across measured times, not across groups."""
from types import SimpleNamespace
from copy import deepcopy
import math
import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.collections import PathCollection
from matplotlib.markers import MarkerStyle
from matplotlib.patches import Rectangle
from matplotlib.offsetbox import DrawingArea
from core.analysis.cck8_layout import enable_layout,layout_payload,layout_records,build_layout_figure

def test_bar_dot_uses_measured_group_styles_and_real_combined_handles():
    keys=list("ABCD")
    properties={
       'A':dict(bar_fill_pattern='solid',bar_edge_color='#061422',bar_line_width=.6,point_shape='circle'),
       'B':dict(bar_fill_pattern='none',bar_edge_color='#221512',bar_line_width=1.2,point_shape='square'),
       'C':dict(bar_fill_pattern='/',bar_edge_color='#111111',bar_line_width=1.8,point_shape='diamond'),
       'D':dict(bar_fill_pattern='x',bar_edge_color='#222222',bar_line_width=.8,point_shape='square')}
    rec=[[n,str(t),.5+i+t/100+d] for i,n in enumerate(keys) for t in (0,24,48) if not(n=='D' and t==24) for d in (-.1,.1)]
    p=SimpleNamespace(data={'cck8':{'sheets':[dict(name='Plate',axis=[[str(t),t] for t in (0,24,48)],records=rec)]}})
    enable_layout(p);payload=layout_payload(p,next(layout_records(p))[0],language='en')
    before=deepcopy(payload['cck8_series']);raw=deepcopy(p.data['cck8']['sheets'])
    payload['style'].update(layout_series_styles=properties,bar_fill_color='#FFFFFF',bar_use_series_colors=False,
            layout_colors={n:'#222222' for n in keys},layout_legend_aliases={'C':'C (display)'},layout_error='none')
    ax=build_layout_figure(payload,'bar_dot').axes[0]
    offsets=[(0,3),(3,6),(6,9),(9,11)]
    def shape_path(marker):
        m=MarkerStyle(marker)
        return m.get_path().transformed(m.get_transform())
    actual_legend=ax.get_legend()
    assert [t.get_text() for t in actual_legend.get_texts()]==['A','B','C (display)','D']
    boxes=[x for x in actual_legend.findobj(DrawingArea) if x.get_children()]
    assert len(boxes)==4
    for i,(name,marker,(a,b)) in enumerate(zip(keys,['o','s','D','s'],offsets)):
        hist=[(rect,dots) for rect,dots in zip(ax.patches[a:b],ax.collections[a:b])]
        shapes=boxes[i].get_children()
        assert len(shapes)==2 and isinstance(shapes[0],Rectangle) and isinstance(shapes[1],PathCollection)
        for rect,coll in hist+[tuple(shapes)]:
            pattern=properties[name]['bar_fill_pattern']
            assert rect.get_hatch()==hist[0][0].get_hatch() and (not rect.get_hatch() if pattern in ('none','solid') else pattern[0] in rect.get_hatch())
            assert (rect.get_facecolor()[3]==0)==(name=='B')
            assert to_rgb(rect.get_edgecolor())==to_rgb(properties[name]['bar_edge_color']) and math.isclose(rect.get_linewidth(),properties[name]['bar_line_width'])
            assert np.allclose(coll.get_paths()[0].vertices,shape_path(marker).vertices)
    line=build_layout_figure(payload,'line').axes[0]
    assert [x.get_marker() for x in line.get_legend().legend_handles]==['o','s','D','s']
    assert math.isnan([l for l in line.lines if l.get_label()=='D'][0].get_ydata()[1])
    assert payload['cck8_series']==before and p.data['cck8']['sheets']==raw
