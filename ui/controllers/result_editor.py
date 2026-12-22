# Source-aware result editing and immutable Composer revisions
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from tempfile import TemporaryDirectory

from PyQt6.QtWidgets import QMessageBox,QDialog
from core.models import QPCRPanel,WesternBlotPanel,FluorescencePanel,IHCPanel,BrightfieldPanel,ExternalImagePanel
from core.chart_payload import (attach_plot_payload,panel_plot_payload,layout_export_item_from_panel,
    effective_composer_chart_kind,source_context_matches,qpcr_live_plot_payload)
from core.plotting.layout_result import apply_visual,visual
from ui.layout_adapters.chart_adapter import layout_chart_target,plot_payload_for_export_item
# Lightweight UI translation
from ui.labels import label as L
from ui.widgets.result_editor import ResultEditor


def records(panel):
    if isinstance(panel,QPCRPanel):
        from core.analysis.cck8_layout import layout_records
        yield from layout_records(panel)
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
        if isinstance(panel,IHCPanel):
            from core.analysis.assay_field_layout import records as assay_records
            yield from assay_records(panel)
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


def resolve_source(window, asset):
    if isinstance(asset, QPCRPanel):
        plot = qpcr_live_plot_payload(asset)
        if not plot:
            raise ValueError(L('请先在 qPCR 模块生成图表。', 'Generate a chart in qPCR first.'))
        return asset, None, plot
    if isinstance(asset, ExternalImagePanel) and asset.data.get('direct_qpcr_layout_copy'):
        source = window.project.get_panel(str(asset.data.get('source_panel_uuid','')))
        original = qpcr_live_plot_payload(source) if isinstance(source, QPCRPanel) else None
        saved = panel_plot_payload(asset)
        if not original or not saved or any(original.get(key) != saved.get(key) for key in ('target','fold_change_rows','statistics')):
            raise ValueError(L('qPCR 源结果已有变化。', 'The qPCR source result changed.'))
        return source, None, saved
    item = layout_export_item_from_panel(asset)
    source = window.project.get_panel(item.source_panel_uuid) if item else None
    if source is None or not isinstance(source, (QPCRPanel, WesternBlotPanel, FluorescencePanel, IHCPanel, BrightfieldPanel)):
        raise ValueError(L('没有可验证的本项目来源。请回原模块，或使用原位换图。',
                           'No verified source in this project. Return to the module or replace in place.'))
    context = window.composer_canvas._source_panel_context_hash(asset, source)
    if not source_context_matches(asset, source, context):
        raise ValueError(L('原始结果已有变化或无法核对。请在原模块重新导出该结果。',
                           'The source changed or cannot be verified. Re-export that result from its module.'))
    bound = plot_payload_for_export_item(source, item)
    saved = panel_plot_payload(asset)
    if saved:
        from core.analysis.assay_field_layout import assay_payload_data_matches, with_current_field_captions
        if bound is None or not assay_payload_data_matches(saved,bound):
            raise ValueError(L('图表数据与原结果不匹配，不允许重绘。','The plotted data do not match their source result.'))
        saved=with_current_field_captions(saved,bound)
    if saved or bound:
        return source, item, saved or bound
    if not visual_key(source, item.export_item_key):
        raise ValueError(L('此结果不能安全重建，请在原模块编辑。','Edit this unsupported result in the original module.'))
    return source, item, None


def visual_key(source, key):
    if isinstance(source, WesternBlotPanel):
        return key == 'wb_layout'
    if isinstance(source, FluorescencePanel):
        return key == 'fluorescence_layout' or key.startswith('fluorescence_plot:')
    if isinstance(source,IHCPanel) and key in ('scratch_overlay','transwell_overlay'):
        return True
    if isinstance(source, (IHCPanel, BrightfieldPanel)):
        return key in {'ihc_layout','brightfield_layout','source_image','measurement_overlay'}
    return False


def edit_panel(window, uid):
    """Edit the bound result on a private draft and preserve all page-space geometry."""
    from ui.composer_assets import asset_name
    from ui.widgets.result_editor import ResultEditor
    from ui.widgets.source_visual import Visual

    canvas = window.composer_canvas
    ref = canvas.panel_reference(uid)
    if ref is None or ref.locked or ref.inset_parent_uid:
        raise ValueError(L('请选择未锁定的独立子图。', 'Select an unlocked standalone panel.'))
    asset = window.project.get_panel(ref.panel_uid)
    if asset is None:
        raise ValueError(L('找不到子图素材。','Panel asset is unavailable.'))
    source, item, plot = resolve_source(window, asset)
    with TemporaryDirectory(prefix='sciefig-source-copy-') as tmp:
        renderer = None
        if plot:
            draft = deepcopy(plot)
            if ref.chart_kind and panel_plot_payload(asset):
                draft['chart_kind'] = effective_composer_chart_kind(asset, ref, draft)
        else:
            renderer = Visual(window, source, item, Path(tmp), ref.width_mm)
            draft = renderer.initial()
            draft.update(deepcopy(asset.data.get('layout_draft') or {}))
        dialog = ResultEditor(window, 'Composer · ' + str(ref.figure_label) + ' / ' + asset_name(asset), draft, renderer, targets=None)
        revision_number = int(asset.data.get('layout_revision',0)) + 1
        dialog.asset_name.setText(asset_name(asset) + f' · v{revision_number}')
        if not dialog.exec():
            return None
        # Check the original binding twice; future non-modal previews cannot commit a stale draft.
        if canvas.panel_reference(uid) is not ref or ref.panel_uid != asset.panel_uuid:
            raise ValueError(L('子图已变化，请重新打开。','The panel changed. Reopen the editor.'))
        resolve_source(window, asset)
        folder = window._generated_asset_dir() / 'layout_revisions'
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (uuid4().hex + '.svg')
        target.write_bytes(dialog.svg)
        fresh = ExternalImagePanel(panel_id=f'{asset.panel_id}_v{revision_number}')
        if isinstance(asset, ExternalImagePanel):
            fresh.data.update(deepcopy(asset.data))
        else:
            fresh.data.update(source_panel_uuid=source.panel_uuid, source_module='qpcr')
        fresh.import_image(target)
        saved_asset_name = dialog.saved_asset_name
        fresh.data.pop('layout_undone', None)
        fresh.data.update(layout_revision=revision_number, layout_parent=asset.panel_uuid,
                          composer_name=asset_name(asset) if dialog.replace_in_shelf else
                                        (dialog.saved_asset_name or fresh.panel_id),
                          layout_replace_in_shelf=dialog.replace_in_shelf,
                          layout_display_name=asset.data.get('layout_display_name') or asset.panel_id)
        if plot:
            attach_plot_payload(fresh, dialog.result)
            fresh.data['chart_kind'] = dialog.result['chart_kind']
            baseline = plot_payload_for_export_item(source, item) if item else None
            if baseline:
                from ui.controllers.composer_revision_controller import local_plot_appearance
                fresh.data['placement_plot_appearance'] = local_plot_appearance(dialog.result, baseline)
            # Direct legacy qPCR references receive a stable key for the next edit.
            if item is None:
                # The only source is the exact live qPCR result; later reshaping requires revalidation.
                fresh.data.update(direct_qpcr_layout_copy=True)
        else:
            fresh.data['layout_draft'] = deepcopy(dialog.result)
        revision = window.composer_workspace.revision
        def commit():
            window.project.add_panel(fresh)
            ref.panel_uid = fresh.panel_uuid
            ref.chart_kind = ''
            ref.source_module = canvas._panel_source_module(fresh)
            revision._changed()
        revision.edit.perform(L('回源编辑','Edit source copy'), commit, revision_uid=fresh.panel_uuid)
        window.refresh_composer_panel_list()
        return fresh


# Precut WB strips: require the user's lane correspondence, never infer lanes.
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
