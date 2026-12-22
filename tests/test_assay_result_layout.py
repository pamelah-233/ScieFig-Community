"""Scientific result adapters: field != biological replicate; timepoint != pooled condition."""
from copy import deepcopy
from types import SimpleNamespace
from math import isclose, isnan
import pytest
from core.analysis import assay_field_layout as fields, cck8_layout
from core.chart_payload import kind_availability, payload_kind_unavailable_reason
from core.plotting.chart_kinds import build_plot_payload_figure, validate_plot_payload

class Source:
    def __init__(self):
        self.data={}
        self.analysis={}
        self.imgs=[]
    def images(self):return self.imgs
    def measurement_scale_bar(self,uid):
        return dict(calibrated=uid=='u1',assumed=False,um_per_px_x=.5,um_per_px_y=.5)

def test_fields_keep_identity_do_not_guess_replicates_or_merge_equal_names():
    p=Source()
    p.imgs=[dict(uid='u1',source_name='Field.png',group='Ctrl'),dict(uid='u2',source_name='Field.png',group='Ctrl'),dict(uid='u3',source_name='other.png')]
    p.analysis['transwell_measurements']={'u1':{'cell_count':0,'stained_area_percent':0},'u2':{'cell_count':24,'stained_area_percent':5.0}}
    baseline=deepcopy(p.analysis)
    fields.enable_layout(p,'transwell');k='transwell_plot:cell_count'
    s=validate_plot_payload(fields.payload(p,k))
    rows=s['statistics_result']['plot_data']
    assert [(r['image_uid'],r['value']) for r in rows]==[('u1',0),('u2',24)]
    assert len(set(r['group'] for r in rows))==2
    assert s['style']['layout_error']=='none' and s['statistics_result']['comparisons']==[]
    assert kind_availability(s)[0]==('dot','bar')
    assert payload_kind_unavailable_reason(s,'violin')
    assert p.analysis==baseline and fields.payload(p,'scratch_plot:mean_width_px') is None

def test_scratch_failed_not_zero_and_calibration_not_assumed():
    p=Source()
    p.imgs=[dict(uid=u,source_name=u) for u in ('u1','u2','u3')]
    measured=dict(status='measured',orientation='vertical',width_slope=0,
                  mean_width_px=10,wound_area_px=50,wound_area_pct=12.5)
    p.analysis['scratch_measurements']={'u1':measured,'u2':measured,'u3':dict(status='not_measured',mean_width_px=0)}
    fields.enable_layout(p,'scratch')
    assert [r['value'] for r in fields.payload(p,'scratch_plot:mean_width_px')['statistics_result']['plot_data']]==[10,10]
    assert [r['value'] for r in fields.payload(p,'scratch_plot:mean_width_um')['statistics_result']['plot_data']]==[5]
    assert [r['value'] for r in fields.payload(p,'scratch_plot:wound_area_um2')['statistics_result']['plot_data']]==[12.5]

def test_cck8_group_time_styles_are_geometry_not_data():
    p=Source()
    p.data['cck8']=dict(mode='raw',sheets=[dict(name='plate',axis=[['0 h',0],['24 h',24],['48 h',48]],records=[
        ['A','0 h',1],['A','0 h',3],['A','24 h',3],['B','0 h',2],['B','48 h',4]])])
    cck8_layout.enable_layout(p)
    key=next(cck8_layout.layout_records(p))[0]
    s=cck8_layout.layout_payload(p,key,language='en')
    baseline=deepcopy(s['cck8_series'])
    s['style'].update(axis_line_width=2.3,line_width=3.9,sem_line_width=1.3,bar_line_width=2.7,
                      layout_error='none',bar_width_fraction=.6,point_shape='diamond')
    line=build_plot_payload_figure(s,chart_kind='line').axes[0]
    b=next(l for l in line.lines if l.get_label()=='B')
    assert b.get_linewidth()==3.9 and b.get_marker()=='D'
    assert isnan(b.get_ydata()[1])
    assert line.spines['left'].get_linewidth()==2.3 and not line.containers
    bars=build_plot_payload_figure(s,chart_kind='bar',style_override={'bar_width_fraction':.85}).axes[0]
    assert len(bars.patches)==4 and bars.patches[0].get_linewidth()==2.7
    assert isclose(bars.patches[0].get_width(),24/2*.85)
    assert s['cck8_series']==baseline
