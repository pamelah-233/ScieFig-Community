from copy import deepcopy
from types import SimpleNamespace
import pytest
from PIL import Image
from core.analysis import assay_field_layout as fields
from core.models.ihc_panel import IHCPanel
from core.models.project import Project
from core.sfig_io import save_project, load_project
from core.plotting.layout_result import series_display_labels
from core.plotting.chart_kinds import build_plot_payload_figure
from ui.panels.result_workspace import ResultWorkspace

def fixture(tmp_path, task):
    p=IHCPanel(panel_id="Scope")
    rows=[]
    specs=[('b','Field.png','Ctrl',78),('a','Field.png','Ctrl',42),('c','Field.png','Drug',0),
           ('d','Field.png','Ctrl',None),('e','Field.png [e]','Ctrl',16)]
    values={}
    for uid,name,group,value in specs:
        file=tmp_path/(uid+'.png')
        Image.new("RGB",(12,12),'white').save(file)
        rows.append(dict(uid=uid,source_path=str(file),source_name=name,group=group))
        if value is not None:
            values[uid]=({'cell_count':value,'stained_area_percent':value} if task=='transwell' else
            dict(status='measured',orientation='vertical',width_slope=0,mean_width_px=value,wound_area_pct=value,wound_area_px=value))
    p.data['ihc_images']=rows
    p.data['ihc_measurement_task']=task
    p.analysis[task+'_measurements']=values
    fields.enable_layout(p,task)
    return p

@pytest.mark.parametrize("task,metric", [('transwell','cell_count'),('scratch','mean_width_px')])
def test_labels_are_shared_across_list_and_plot_and_missing_fields(tmp_path, task, metric):
    p=fixture(tmp_path,task); before=deepcopy(p.analysis)
    key=task+'_plot:'+metric
    labels=fields.panel_field_categories(p)
    assert labels['@field:a']=='Ctrl · Field.png [1]'
    assert labels['@field:b']=='Ctrl · Field.png [2]'
    assert labels['@field:d']=='Ctrl · Field.png [3]'
    assert labels['@field:c']=='Drug · Field.png'
    assert labels['@field:e']=='Ctrl · Field.png [e]'
    payload=fields.payload(p,key)
    plotlabels=series_display_labels(payload)
    assert plotlabels=={key:labels[key] for key in plotlabels}
    ax=build_plot_payload_figure(payload,chart_kind='bar').axes[0]
    assert [t.get_text() for t in ax.get_xticklabels()]==list(plotlabels.values())
    assert [patch.get_height() for patch in ax.patches]==[78,42,0,16]
    p.data['ihc_images'].reverse()
    assert fields.panel_field_categories(p)==labels
    assert p.analysis==before

@pytest.mark.parametrize("task,metric", [('transwell','cell_count'),('scratch','mean_width_px')])
def test_scope_uses_panel_persistence_and_latest_zero_without_guessing(tmp_path,task,metric):
    p=fixture(tmp_path,task); raw=deepcopy(p.analysis)
    key=task+'_plot:'+metric
    assert fields.assay_scope_counts(p,task,metric) is None
    fields.record_assay_run(p,task,{'c':{},'b':{}})
    assert fields.assay_scope_counts(p,task,metric)==(2,4)
    proj=Project();proj.add_panel(p); path=tmp_path/'one.sfig';save_project(proj,path)
    new=load_project(path).panels[0]
    ws=SimpleNamespace(owner=SimpleNamespace())
    assert fields.assay_scope_counts(new,task,metric)==(2,4)
    msg=ResultWorkspace.assay_scope_summary(ws,new,key)
    assert msg and '2' in msg[0] and '4' in msg[0]
    assert new.analysis==raw
    copied=load_project(path).panels[0];copied.data.pop('assay_latest_run_uids')
    assert copied.panel_uuid==new.panel_uuid
    assert ResultWorkspace.assay_scope_summary(ws,copied,key) is None
    fields.record_assay_run(new,task,{'unmeasured':{}})
    assert fields.assay_scope_counts(new,task,metric)==(0,4)
    assert ResultWorkspace.assay_scope_summary(ws,new,key)


def test_filter_hides_and_deselects_old_results(qt_application, tmp_path):
    from pathlib import Path
    from core.models.qpcr_panel import QPCRPanel
    from core.analysis.cck8_layout import enable_layout
    from ui.main_window import MainWindow
    from core.utils.i18n import set_language
    p=QPCRPanel(panel_id='Filter regression')
    p.data['cck8']={'active_sheet_index':0,'sheets':[
        {'name': f'Day {n:02d} Viability','axis':[['0',0],['24',24]],
         'records': [[group,str(t),val+n/100] for group,val in [('Ctrl',1.),('Drug',.7)]
                     for t in (0,24)]} for n in range(1,56)]}
    enable_layout(p)
    root=Path(__file__).resolve().parents[1]
    w=MainWindow(resources_dir=root/'resources'); w.project=Project(); w.project.add_panel(p)
    w._generated_asset_dir=lambda: tmp_path/'generated';set_language('en')
    try:
        w.show();w.results.enter(p,result_family='cck8');qt_application.processEvents()
        ws=w.results;assert ws.list.count()==55
        ws.list.setCurrentRow(4);ws.list.item(6).setSelected(True)
        assert len(ws._selected_rows())==2
        ws.results_search.setText('Day 42');qt_application.processEvents()
        assert ws.list.currentRow()==41
        assert ws._selected_rows()==[41]
        assert all(not item.isHidden() for item in ws.list.selectedItems())
        ws.results_search.setText('NO_SUCH_ROW');qt_application.processEvents()
        assert not ws.list.selectedItems() and ws._selected_rows()==[]
        assert ws.editor is None and not ws.direct_figure_button.isEnabled()
        ws.results_search.clear();qt_application.processEvents()
        assert ws.editor is not None and ws.list.currentItem() is not None
        assert not ws.list.currentItem().isHidden()
    finally:
        w._capture_clean_project_baseline();w.close();qt_application.processEvents()



# a sibling task imports fields, while real value changes still invalidate.
@pytest.mark.parametrize("task,metric", [('transwell','cell_count'),('scratch','mean_width_px')])
def test_display_captions_do_not_change_legacy_source_context(tmp_path,task,metric):
    from core.utils.hashing import sha256_json
    from ui.panels.result_workspace import result_item
    from ui.layout_adapters.chart_adapter import result_context_hash, plot_payload_for_export_item
    from core.chart_payload import source_context_matches
    p=fixture(tmp_path,task)
    key=task+'_plot:'+metric
    item=result_item(p,key,98,68)
    plot=plot_payload_for_export_item(p,item)
    assert len(plot['assay_fields']['field_labels'])==4
    legacy=deepcopy(plot);legacy['assay_fields'].pop('field_labels')
    old_hash=sha256_json([p.panel_uuid,key,legacy])
    current=result_context_hash(p,item)
    assert current==old_hash
    asset=SimpleNamespace(data={'source_panel_uuid':p.panel_uuid,'source_context_hash':old_hash})
    assert source_context_matches(asset,p,current)
    assert fields.assay_payload_data_matches(legacy,plot)
    migrated=fields.with_current_field_captions(legacy,plot)
    assert migrated==plot and 'field_labels' not in legacy['assay_fields']
    changed=deepcopy(plot);changed['assay_fields']['metric']='wrong'
    assert not fields.assay_payload_data_matches(legacy,changed)
    newfile=tmp_path/'unrelated.png';Image.new('RGB',(12,12),'white').save(newfile)
    p.data['ihc_images'].append({'uid':'new-other','source_path':str(newfile),'source_name':'Unrelated.png','group':'Other'})
    assert result_context_hash(p,item)==old_hash
    assert source_context_matches(asset,p,result_context_hash(p,item))
    # A new same-name unmeasured field can affect display numbering only. Preserve
    # immutable assay data identity; do not silently allow a changed measurement.
    p.data['ihc_images'].append({'uid':'0-new','source_path':str(newfile),'source_name':'Field.png','group':'Ctrl'})
    assert result_context_hash(p,item)==old_hash
    p.analysis[task+'_measurements']['b'][metric]=79
    assert result_context_hash(p,item)!=old_hash
    assert not source_context_matches(asset,p,result_context_hash(p,item))
