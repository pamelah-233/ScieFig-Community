from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from tempfile import TemporaryDirectory

from PyQt6.QtWidgets import QMessageBox,QInputDialog,QDialog,QCheckBox
from core.models import QPCRPanel,WesternBlotPanel,FluorescencePanel,IHCPanel,BrightfieldPanel,ExternalImagePanel
from core.chart_payload import (attach_plot_payload,panel_plot_payload,layout_export_item_from_panel,
    effective_composer_chart_kind,source_context_matches,qpcr_live_plot_payload)
from core.plotting.layout_result import apply_visual,visual,external_plot
from ui.layout_adapters.chart_adapter import layout_chart_target,plot_payload_for_export_item
from ui.labels import label as L
from ui.widgets.result_editor import ResultEditor


def records(panel):
    if isinstance(panel,QPCRPanel):
        for row in panel.data.get('qpcr_layout',{}).get('plots',[]):
            yield 'qpcr_plot:'+str(row.get('plot_uuid')),row
    elif isinstance(panel,WesternBlotPanel):
        row=panel.data.get('wb_layout',{}).get('stats_plot')
        if row and row.get('enabled') and panel.data.get('wb_statistics'):
            yield 'wb_stats_plot',row
    elif isinstance(panel,FluorescencePanel):
        for row in panel.analysis.get('fluoro_layout_plots',[]):
            yield 'fluorescence_plot:'+str(row.get('plot_uuid')),row
    elif isinstance(panel,(IHCPanel,BrightfieldPanel)):
        key='ihc_layout' if isinstance(panel,IHCPanel) else 'brightfield_layout'
        for row in panel.data.get(key,{}).get('outputs',[]):
            if row.get('export_item_key')=='statistics_chart' and not row.get('instance_uid'):
                yield 'statistics_chart',row


def update(panel,row,plot):
    row.update(style=deepcopy(plot['style']),chart_kind=plot['chart_kind'])
    if isinstance(panel,FluorescencePanel):
        latest=panel.analysis.get('fluoro_stats_plot',{})
        if latest.get('plot_uuid')==row.get('plot_uuid'):
            latest.update(style=deepcopy(plot['style']),chart_kind=plot['chart_kind'])


def guarded(window,fn,*args):
    try:fn(window,*args)
    except (OSError,RuntimeError,ValueError,TypeError,KeyError,IndexError) as exc:
        QMessageBox.warning(window,L('无法编辑结果','Cannot edit result'),str(exc))


def edit_panel(window,uid):
    from ui.widgets.source_visual import Visual,Appearance
    canvas=window.composer_canvas
    ref=canvas.panel_reference(uid)
    if ref is None:return
    if ref.locked:
        window.statusBar().showMessage(L('请先解锁子图。','Unlock the panel first.'),3500)
        return
    asset=window.project.get_panel(ref.panel_uid)
    if asset is None:return
    if getattr(ref,'internal_layout',None) or ref.inset_parent_uid:
        raise ValueError(L('请先选择独立的原始子图。','Select the original standalone panel.'))
    path=canvas._external_source_path(asset) if isinstance(asset,ExternalImagePanel) else None
    binding=asset
    if path and path.suffix.lower()=='.svg' and not asset.data.get('source_panel_uuid') and not panel_plot_payload(asset):
        from core.utils.hashing import sha256_file
        digest=sha256_file(path)
        matches=[node for node in window.project.panels if isinstance(node,ExternalImagePanel)
                 and node is not asset and node.data.get('raw_hash')==digest
                 and layout_export_item_from_panel(node) and panel_plot_payload(node)]
        identities={(node.data['source_panel_uuid'],node.data.get('source_record_id'),node.data.get('export_item_key')) for node in matches}
        if len(identities)==1:binding=matches[-1]
    source=window.project.get_panel(str(binding.data.get('source_panel_uuid') or ''))
    item=layout_export_item_from_panel(binding)
    plot=panel_plot_payload(binding)
    if source and not item:
        # Only a direct qPCR reference can be resolved without an export record.
        if isinstance(source,QPCRPanel) and plot:
            original=qpcr_live_plot_payload(source)
            if not original or any(original.get(key)!=plot.get(key) for key in ('target','fold_change_rows','statistics')):
                raise ValueError(L('原始结果已有变化，请先核对。','Review the changed source first.'))
        else:
            source=None
    if plot and not source and not asset.data.get('layout_parent') and plot.get('source_module')!='external':
        # An orphaned payload cannot assert the identity of an internal result.
        plot=deepcopy(plot)
        plot['source_module']='external'
    if plot and source and item:
        if not source_context_matches(binding,source,canvas._source_panel_context_hash(binding,source)):
            raise ValueError(L('源结果已有变化，请先核对刷新。','Source changed. Verify and refresh first.'))
        bound=plot_payload_for_export_item(source,item)
        if not bound:
            raise ValueError(L('无法核对原结果。','Cannot verify the linked result.'))
        for field in ('family','target','fold_change_rows','statistics_result','distribution_result','statistics'):
            if plot.get(field)!=bound.get(field):
                raise ValueError(L('当前数据与原结果不一致，请先核对刷新。','Source data mismatch. Verify and refresh first.'))
    if isinstance(asset,QPCRPanel):
        source=asset
        plot=qpcr_live_plot_payload(asset)
    title='Composer · '+str(ref.figure_label)+' / '
    module_names={'wb':'Western Blot','fluorescence':L('免疫荧光','Fluorescence'),'qpcr':'qPCR',
                  'ihc':'IHC','brightfield':L('明场','Brightfield')}
    renderer=None
    with TemporaryDirectory() as tmp:
        if not plot and source and not item:
            source=None
        if source and item and not plot:
            if not source_context_matches(binding,source,canvas._source_panel_context_hash(binding,source)):
                raise ValueError(L('来源已变化或无法验证，请先核对并刷新源图。','Source changed or unavailable. Verify and refresh first.'))
            plot=plot_payload_for_export_item(source,item)
            if not plot:
                renderer=Visual(window,source,item,Path(tmp),ref.width_mm)
                draft=renderer.initial()
                draft.update(deepcopy(asset.data.get('layout_draft') or {}))
                title+=module_names.get(source.source_module,source.source_module)+' / '+L('排版副本','Layout copy')
        if not plot and not renderer:
            if path and path.suffix.lower()=='.svg':
                candidate=Appearance(path)
                generic=candidate.grouped_data()
                if generic and QMessageBox.question(window,'SVG',L('检测到分组原始数值。使用通用统计图编辑器重绘？不沿用未经验证的显著性。','Use embedded observations for a new chart without significance tests?'))==QMessageBox.StandardButton.Yes:
                    plot=generic
                else:
                    renderer=candidate
                    draft=renderer.initial()
                    title+=L('外部 SVG · 仅外观','External SVG · Appearance only')
            elif path and path.suffix.lower() in ('.png','.jpg','.jpeg','.tiff','.tif','.bmp'):
                answer=QMessageBox(window)
                answer.setWindowTitle(L('外部位图','External bitmap'))
                answer.setText(L('显微图和 WB 只支持整块等比排版及原位换图。统计图仅可用原始数值重绘，不推算检验结果。','Microscopy and WB: replace as a whole. Charts require original data.'))
                replace=answer.addButton(L('原位换图','Replace'),QMessageBox.ButtonRole.ActionRole)
                raw=answer.addButton(L('另用统计原始数据重绘','Redraw from original chart values'),QMessageBox.ButtonRole.ActionRole)
                protected=bool(asset.data.get('microscopy_calibration') or
                    str(asset.data.get('source_module','')).lower().startswith(('wb','fluoro','ihc','brightfield','microscopy')))
                if protected:answer.removeButton(raw)
                raw.setEnabled(False)
                if not protected:
                    confirm=QCheckBox(L('确认这是统计图，且我有原始数据','This is a chart and I have its original data'))
                    confirm.toggled.connect(raw.setEnabled)
                    answer.setCheckBox(confirm)
                answer.addButton(QMessageBox.StandardButton.Cancel)
                answer.exec()
                if answer.clickedButton() is replace:
                    window.composer_workspace.revision_replace.click()
                    return
                if protected or answer.clickedButton() is not raw or not confirm.isChecked():return
                text,ok=QInputDialog.getMultiLineText(window,L('重绘统计图','Redraw chart'),L('仅限统计图，每行输入 组名: 数值, 数值','Charts only. One group per line: values separated by commas'))
                if not ok:return
                y,ok=QInputDialog.getText(window,L('重绘统计图','Redraw chart'),L('纵轴名称及单位','Y axis and unit'))
                if not ok:return
                plot=external_plot(text,y)
            else:raise ValueError(L('无可验证的源结果，请使用原位换图。','No verified result. Replace in place.'))
        if plot:
            draft=deepcopy(plot)
            if ref.chart_kind and panel_plot_payload(asset):
                draft['chart_kind']=effective_composer_chart_kind(asset,ref,draft)
            title+=(module_names.get(source.source_module,source.source_module) if source else L('外部图 · 通用统计','External · Statistics'))+' / '+str(plot.get('target') or plot.get('y_label'))
        from ui.composer_assets import asset_name
        dialog=ResultEditor(window,title+' · '+asset_name(asset),draft,renderer,targets=None)
        dialog.asset_name.setText(asset_name(asset)+f" · v{int(asset.data.get('layout_revision',0))+1}")
        if not dialog.exec():return
        folder=window._generated_asset_dir()/'layout_revisions'
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/(uuid4().hex+'.svg')
        target.write_bytes(dialog.svg)
        fresh=ExternalImagePanel(panel_id=f'{asset.panel_id}_v{int(asset.data.get("layout_revision",0))+1}')
        if isinstance(asset,QPCRPanel):
            fresh.data.update(source_panel_uuid=asset.panel_uuid,source_module='qpcr',
                source_context_hash=canvas._source_panel_context_hash(asset,asset))
        if isinstance(binding,ExternalImagePanel) and (source or panel_plot_payload(binding)):
            fresh.data.update(deepcopy(binding.data))
        fresh.import_image(target)
        fresh.data.pop('layout_undone', None)
        fresh.data['composer_name']=asset_name(asset) if dialog.replace_in_shelf else (dialog.asset_name.text().strip() or fresh.panel_id)
        fresh.data['layout_replace_in_shelf'] = dialog.replace_in_shelf
        fresh.data['layout_display_name'] = asset.data.get('layout_display_name') or asset.data.get('raw_source') or asset.panel_id
        fresh.data.update(layout_revision=int(asset.data.get('layout_revision',0))+1,
                          layout_parent=asset.panel_uuid)
        if plot:
            attach_plot_payload(fresh,dialog.result)
            fresh.data['chart_kind']=dialog.result['chart_kind']
        elif isinstance(renderer,Visual):
            fresh.data['layout_draft']=dialog.result
        revision=window.composer_workspace.revision
        def commit():
            window.project.add_panel(fresh)
            ref.panel_uid=fresh.panel_uuid
            ref.chart_kind=''
            ref.source_module=canvas._panel_source_module(fresh)
            revision._changed()
        revision.edit.perform(L('回源编辑','Edit source copy'),commit,revision_uid=fresh.panel_uuid)
        window.refresh_composer_panel_list()
def precut(window):
    from PyQt6.QtWidgets import QFileDialog,QFormLayout,QLineEdit,QDialogButtonBox,QLabel,QScrollArea,QWidget,QVBoxLayout
    from core.constants import WB_STEP_LAYOUT
    panel=window._active_wb_panel()
    if any(panel.data.get(k) for k in ('band_strips','crops','wb_statistics','densitometry','image_data')):
        raise ValueError(L('请在空白 WB 中导入，已有条带请使用原排版入口。','Use an empty WB workspace to protect existing strips.'))
    paths,_=QFileDialog.getOpenFileNames(window,L('已裁条带','Precut strips'),'',L('图片','Images')+' (*.png *.tif *.tiff *.jpg *.jpeg *.bmp)')
    if not paths:return
    d=QDialog(window)
    d.setWindowTitle(L('已裁条带 · 直接排版','Precut strips · Layout'))
    d.resize(600,420)
    box=QVBoxLayout(d)
    box.addWidget(QLabel(L('请确认各条带泳道顺序一致，再依次填写名称和分子量。','Confirm identical lane order across strips. Enter protein names and optional kDa.')))
    area=QScrollArea()
    area.setWidgetResizable(True)
    w=QWidget()
    form=QFormLayout(w)
    area.setWidget(w)
    box.addWidget(area)
    lanes=QLineEdit()
    lanes.setObjectName('lanes')
    form.addRow(L('泳道名，逗号分隔','Lanes, comma separated'),lanes)
    fields=[]
    for path in paths:
        protein,mw=QLineEdit(),QLineEdit()
        protein.setObjectName('protein')
        mw.setObjectName('mw')
        form.addRow(Path(path).name,protein)
        form.addRow('kDa',mw)
        fields.append((protein,mw))
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
    box.addWidget(buttons)
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)
    while d.exec():
        names=[name.strip() for name in lanes.text().replace('，',',').split(',')]
        bands=[dict(protein=p.text().strip(),mw_kda=m.text().strip()) for p,m in fields]
        if all(names) and all(b['protein'] for b in bands) and len(names)<=window.data_panel.wb_lane_count_spin.maximum():break
        QMessageBox.warning(d,'WB',L('请检查泳道名、数量和蛋白名。','Check lane labels, count and protein names.'))
    else:return
    draft=deepcopy(panel)
    for path in paths:draft.import_full_blot(path)
    draft.data['placed_strip_ids']=[s['strip_id'] for s in draft.data['band_strips']]
    draft.set_band_configuration(bands,names,lane_hierarchy={'levels':[],'total_lanes':len(names)})
    before=window._capture_wb_state()
    panel.data=draft.data
    panel.raw_source_path=draft.raw_source_path
    window._load_wb_annotation_controls(panel)
    window._refresh_wb_ui(panel)
    window.data_panel.set_wb_step(WB_STEP_LAYOUT)
    window._record_wb_change('Precut WB layout',before)
