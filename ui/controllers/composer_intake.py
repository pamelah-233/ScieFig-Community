"""Shared Layout source identity and standalone placement update for the PyQt6 compatibility version."""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import re,math
from xml.etree import ElementTree as ET
from PyQt6.QtWidgets import QMessageBox
from core.chart_payload import attach_plot_payload,layout_export_item_from_panel,panel_plot_payload,qpcr_live_plot_payload,render_plot_payload_bytes
from core.models import BrightfieldPanel,ExternalImagePanel,FluorescencePanel,IHCPanel,QPCRPanel,WesternBlotPanel
from core.plotting.layout_result import apply_visual,groups,visual
from ui.labels import label as L
MODULES=(QPCRPanel,WesternBlotPanel,FluorescencePanel,IHCPanel,BrightfieldPanel)
_STYLE_MAPS=frozenset(("layout_colors","layout_legend_aliases","layout_series_styles"))


def identity(project, item):
    """A matching item needs the actual project module, stable record and exact output kind."""
    if item is None or not item.source_record_id:
        return None
    source=project.get_panel(item.source_panel_uuid)
    if not isinstance(source, MODULES):
        return None
    if isinstance(source,IHCPanel) and item.source_module in ('scratch','transwell'):
        from core.analysis.assay_field_layout import payload
        kind=item.source_module; key=item.export_item_key; uid=item.source_record_id
        if key==kind+'_plot:'+uid:
            valid=bool(payload(source,key))
        elif key==kind+'_overlay':
            row=source.analysis.get(kind+'_measurements',{}).get(uid)
            valid=bool(row and (kind=='transwell' or row.get('status')=='measured')
                       and any(im['uid']==uid for im in source.images()))
        else:valid=False
        return (kind,item.source_panel_uuid,uid,key,item.export_item_type) if valid else None
    if isinstance(source,QPCRPanel) and item.source_module=='cck8':
        from core.analysis.cck8_layout import layout_records
        if item.export_item_key=='cck8_plot:'+item.source_record_id and item.export_item_key in dict(layout_records(source)):
            return 'cck8',item.source_panel_uuid,item.source_record_id,item.export_item_key,item.export_item_type
        return None
    def family(name):
        name=str(name).casefold()
        for prefix,label in (('qpcr','qpcr'),('western','wb'),('wb','wb'),
                             ('fluor','fluorescence'),('ihc','ihc'),('brightfield','brightfield')):
            if name.startswith(prefix):
                return label
        return ''
    module=family(source.source_module)
    if not module or family(item.source_module)!=module:
        return None
    record=item.source_record_id
    if isinstance(source,QPCRPanel):
        records=source.data.get('qpcr_layout',{}).get('plots',[])
        if item.export_item_key!='qpcr_plot:'+record or not any(r.get('plot_uuid')==record for r in records):
            return None
    if isinstance(source,(IHCPanel,BrightfieldPanel)):
        if item.export_item_key=='source_image' and not any(im.get('uid')==record for im in source.images()):
            return None
        if item.export_item_key=='measurement_overlay' and not source.measurement_by_uuid(record):
            return None
    if isinstance(source,FluorescencePanel) and item.export_item_key.startswith('fluorescence_plot:'):
        rows=source.analysis.get('fluoro_layout_plots',[])
        if item.export_item_key!='fluorescence_plot:'+record or not any(r.get('plot_uuid')==record for r in rows):
            return None
    if isinstance(source,FluorescencePanel) and item.export_item_key=='fluorescence_layout':
        image_ids=[str(row.get('uid','')) for row in source.images()]
        if record=='fluorescence_layout':
            # Older files only support a safe match if the source had one possible image.
            if len(image_ids)!=1:
                return None
            record=image_ids[0]
        if record not in image_ids or not record:
            return None
    return module,item.source_panel_uuid,record,item.export_item_key,item.export_item_type


def editable_source(project, asset):
    if isinstance(asset,QPCRPanel):
        return bool(qpcr_live_plot_payload(asset))
    if not isinstance(asset,ExternalImagePanel):
        return False
    item=layout_export_item_from_panel(asset)
    if not identity(project,item):
        return False
    return bool(panel_plot_payload(asset)) or item.export_item_key in {
        'wb_layout','fluorescence_layout','ihc_layout','brightfield_layout','source_image','measurement_overlay','scratch_overlay','transwell_overlay'}


def source_editor_available(project, asset, path):
    return editable_source(project, asset) or bool(path and path.is_file() and path.suffix.lower()=='.svg')


def _same_unresolved_bucket(panel,item):
    data=panel.data
    return data.get('source_panel_uuid')==item.source_panel_uuid and data.get('export_item_key')==item.export_item_key


def match_shelf(project,item):
    token=identity(project,item)
    if not token:
        return 'unverified',None
    aliases=[]
    unknown=False
    for panel in project.panels:
        if not isinstance(panel,ExternalImagePanel) or panel.data.get('placement_only') or panel.data.get('layout_undone'):
            continue
        old=layout_export_item_from_panel(panel)
        check=identity(project,old)
        if check==token:
            aliases.append(panel)
        elif check is None and _same_unresolved_bucket(panel,item):
            unknown=True
    roots=[p for p in aliases if not p.data.get('layout_parent')]
    if unknown or len(roots)>1 or aliases and not roots:
        return 'unverified',None
    if not roots:
        return 'added',None
    # Follow only a single explicit shelf replacement chain, never a private placement version.
    visible=roots[0]
    for _ in range(len(aliases)):
        next_items=[p for p in aliases if p.data.get('layout_parent')==visible.panel_uuid
                    and p.data.get('layout_replace_in_shelf')]
        if len(next_items)>1:
            return 'unverified',None
        if not next_items:
            return 'existing',visible
        visible=next_items[0]
    return 'unverified',None


def publish_generated(project, asset, path):
    """Intake for old toolbar commands that already rendered a fresh, owned output file."""
    result, prev=match_shelf(project,layout_export_item_from_panel(asset))
    if result=='added':
        project.add_panel(asset)
        return result,asset
    # Path was generated by this command, not selected by a user or looked up on the shelf.
    if not any(p.data.get('image_path')==str(path) for p in project.panels if p is not asset):
        Path(path).unlink(missing_ok=True)
    return result,prev


def shelf_status(counts):
    if sum(counts.values())==1:
        if counts.get('added'):
            return L('已发送到 Composer 素材库。','Sent to the Composer shelf.')
        if counts.get('existing'):
            return L('素材已存在于 Composer 素材库。','Already on the Composer shelf.')
        if counts.get('unverified'):
            return L('来源无法唯一核对，未发送到素材库。','The source could not be verified. Nothing was sent.')
    return L(
        f"Composer 素材库：新增 {counts.get('added',0)}，已有 {counts.get('existing',0)}，"
        f"待核对 {counts.get('unverified',0)}，失败 {counts.get('failed',0)}。",
        f"Composer shelf: {counts.get('added',0)} added, {counts.get('existing',0)} existing, "
        f"{counts.get('unverified',0)} need review, {counts.get('failed',0)} failed.")


def _svg_text_signature(canvas, asset, ref):
    path=canvas._external_source_path(asset)
    payload=None
    if panel_plot_payload(asset):
        virtual=deepcopy(ref)
        virtual.chart_text_overrides={}
        payload=canvas._plot_payload_bytes_for_ref(asset,virtual,'svg',
                virtual.width_mm*4,virtual.height_mm*4,int(asset.data.get('source_dpi',600)))
    if not payload and path and path.suffix.lower()=='.svg':
        payload=path.read_bytes()
    if not payload:
        return None
    root=ET.fromstring(payload)
    return tuple(''.join(n.itertext()) for n in root.iter() if n.tag.rsplit('}',1)[-1]=='text')


def _svg_intrinsic_size(path):
    try:
        root=ET.parse(path).getroot()
        dimension=tuple(round(float(v),4) for v in re.split(r'[\s,]+',root.get('viewBox','').strip()) if v)
        return dimension if len(dimension)==4 and min(dimension[2:])>0 else None
    except (ET.ParseError,OSError,ValueError):
        return None


def _style_map_delta(new, old, path, removals):
    delta = {}
    for key in sorted(old.keys() | new.keys()):
        if isinstance(old.get(key), dict) and (key not in new or isinstance(new[key], dict)):
            nested = _style_map_delta(new.get(key, {}), old[key], [*path, key], removals)
            if nested:
                delta[key] = nested
        elif key not in new:
            removals.append([*path, key])
        elif key not in old or new[key] != old[key]:
            delta[key] = deepcopy(new[key])
    return delta


def local_plot_appearance(updated, baseline):
    from core.plotting.layout_result import PLACEMENT_STYLE
    after, before = updated.get('style', {}), baseline.get('style', {})
    if updated.get('assay_fields') and baseline.get('assay_fields'):
        # Compare like identities when the original snapshot predates UID-keyed appearance.
        from core.analysis.assay_field_layout import field_appearance
        after=field_appearance(updated['statistics_result']['plot_data'],after)
        before=field_appearance(baseline['statistics_result']['plot_data'],before)
    removals = []
    delta = {}
    for key in sorted(PLACEMENT_STYLE & (after.keys() | before.keys())):
        if key in _STYLE_MAPS:
            changes = _style_map_delta(after.get(key) or {}, before.get(key) or {}, [key], removals)
            if changes:
                delta[key] = changes
        elif key not in after:
            removals.append([key])
        elif key not in before or after[key] != before[key]:
            delta[key] = deepcopy(after[key])
    return {'style': delta, 'style_removals': removals,
            'kind': updated.get('chart_kind') if updated.get('chart_kind') != baseline.get('chart_kind') else ''}


def _drop_style_path(obj, path):
    if len(path) == 1:
        obj.pop(path[0], None)
    elif isinstance(obj.get(path[0]), dict):
        child = obj[path[0]]
        _drop_style_path(child, path[1:])
        if not child:
            obj.pop(path[0], None)


def _merge_style_map(target, patch):
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_style_map(target[key], value)
        else:
            target[key] = deepcopy(value)


def _apply_placement_style(plot, previous, removals):
    from core.plotting.layout_result import PLACEMENT_STYLE
    style = plot['style']
    # Absent on older files: their positive-only maps keep their original replacement semantics.
    scoped = removals is not None
    for path in removals or ():
        if (isinstance(path, (list, tuple)) and 1 <= len(path) <= 3
                and all(isinstance(part, str) for part in path) and path[0] in PLACEMENT_STYLE
                and (len(path) == 1 or path[0] in _STYLE_MAPS)):
            _drop_style_path(style, path)
    if not scoped:
        apply_visual(plot, previous)
    for key in previous.keys() & PLACEMENT_STYLE:
        if key != 'layout_colors':
            if scoped and key in _STYLE_MAPS and isinstance(style.get(key), dict):
                _merge_style_map(style[key], previous[key])
            else:
                style[key] = deepcopy(previous[key])
    if scoped:
        apply_visual(plot, previous)


def _without_unsafe_edits(window,ref,old,fresh):
    """Keep compatible presentation overrides, never carry an old numerical result."""
    old_plot=panel_plot_payload(old)
    new_plot=panel_plot_payload(fresh)
    current=deepcopy(new_plot) if new_plot else None
    warnings=[]
    if ref.chart_text_overrides:
        old_text=_svg_text_signature(window.composer_canvas,old,ref)
        if old_text is None or old_text!=_svg_text_signature(window.composer_canvas,fresh,ref):
            warnings.append(('text',L('SVG 文字节点已变化。','The SVG text nodes changed.')))
    if ref.crop_rect and not current:
        old_size=old.data.get('source_width_px'),old.data.get('source_height_px')
        new_size=fresh.data.get('source_width_px'),fresh.data.get('source_height_px')
        if not all(old_size) or not all(new_size) or old_size!=new_size:
            old_path=window.composer_canvas._external_source_path(old)
            new_path=window.composer_canvas._external_source_path(fresh)
            if not(old_path and new_path and old_path.suffix.lower()==new_path.suffix.lower()=='.svg'
                   and _svg_intrinsic_size(old_path)==_svg_intrinsic_size(new_path)!=None):
                warnings.append(('crop',L('源图尺寸变化或未知，旧裁切不能确认。','Image dimensions changed or are unknown; its old crop cannot be verified.')))
    if old.data.get('layout_draft'):
        warnings.append(('draft',L('旧布局副本无法和当前来源逐项验证。','The previous local visual draft cannot be verified against the current source.')))
    overrides=deepcopy(old.data.get('placement_plot_appearance'))
    if old_plot and current and overrides is None and old.data.get('layout_parent'):
        # Existing Composer copies predate explicit deltas. Compare with their linked
        # parent, never with a fresh upstream result or a guessed sibling.
        parent=window.project.get_panel(old.data['layout_parent'])
        former=panel_plot_payload(parent)
        if former:
            overrides=local_plot_appearance(old_plot,former)
    overrides=overrides or {'style':{},'kind':''}
    if old_plot and current:
        previous=overrides['style']
        if old_plot.get('assay_fields') and current.get('assay_fields'):
            from core.analysis.assay_field_layout import field_appearance
            previous=field_appearance(old_plot['statistics_result']['plot_data'],{
                'layout_field_uid_keys':old_plot.get('style',{}).get('layout_field_uid_keys',False),**previous})
            present=set(groups(current))
            for prop in ('layout_colors','layout_series_styles'):
                if prop in previous:previous[prop]={k:v for k,v in previous[prop].items() if k in present}
            if 'layout_local_color_groups' in previous:
                previous['layout_local_color_groups']=[k for k in previous['layout_local_color_groups'] if k in present]
        elif set(groups(old_plot))!=set(groups(current)) and previous.get('layout_colors'):
            previous.pop('layout_colors',None)
            warnings.append(('colors',L('统计分组已变化，原分组配色不再全适用。','The statistical groups changed; old group colours no longer all apply.')))
        _apply_placement_style(current, previous, overrides.get('style_removals'))
        # Check local kinds against current data; do not move old numerical results or significance.
        kind=ref.chart_kind or overrides.get('kind')
        if kind:
            from core.chart_payload import raw_groups_from_payload, payload_family
            from core.plotting.chart_kinds import FAMILY_OBJECT_DISTRIBUTION, chart_kind_unavailable_reason
            supported=(payload_family(current)==FAMILY_OBJECT_DISTRIBUTION and payload_family(old_plot)==payload_family(current)
                       or payload_family(current)!=FAMILY_OBJECT_DISTRIBUTION and not
                           chart_kind_unavailable_reason(kind,raw_groups_from_payload(current),has_raw=bool(current.get('has_raw',True))))
            if not supported:
                overrides['kind']=''
                warnings.append(('kind',L('局部图型不再适用于当前数据。','The local chart kind cannot render the current data.')))
            elif not ref.chart_kind:
                current['chart_kind']=kind
    return warnings,current,overrides



@dataclass(frozen=True)
class PlacementTarget:
    page_uid: str
    ref_uid: str
    expected_asset_uid: str
    caption: str

def find_targets(project,item):
    token=identity(project,item)
    if not token:return []
    found=[]
    for page in project.composer_figures:
        for ref in page.panel_refs:
            # 1.3 keeps existing standalone placement semantics; never treats a legacy
            # composite or inset as a 2.0 free sub-canvas.
            if ref.locked or ref.inset_parent_uid or getattr(ref,'internal_layout',None):continue
            asset=project.get_panel(ref.panel_uid)
            if not isinstance(asset,ExternalImagePanel) or identity(project,layout_export_item_from_panel(asset))!=token:continue
            name=re.sub(r'^Figure\s*(\d+)$',r'Fig. \1',str(page.figure_id),flags=re.I)
            caption=f'{name} · {ref.figure_label.upper()}'
            found.append(PlacementTarget(page.figure_uid,ref.ref_uid,asset.panel_uuid,caption))
    return [x for x in found if sum(y.caption==x.caption for y in found)==1]

def checked_target(project,target,item):
    if target not in find_targets(project,item):
        raise ValueError(L('来源或画布位置已变化，未更新。','The source or placement changed; nothing was updated.'))
    page=next(p for p in project.composer_figures if p.figure_uid==target.page_uid)
    ref=next(r for r in page.panel_refs if r.ref_uid==target.ref_uid)
    return page,ref,project.get_panel(target.expected_asset_uid)

def update_placement(window,target,fresh,*,allow_prompt=True):
    canvas,project=window.composer_canvas,window.project
    item=layout_export_item_from_panel(fresh)
    page,ref,old=checked_target(project,target,item)
    if canvas.project is not project:
        window.composer_workspace.set_project(project)
        page,ref,old=checked_target(project,target,item)
    conflicts,plot,overrides=_without_unsafe_edits(window,ref,old,fresh)
    if conflicts:
        if not allow_prompt:return False
        answer=QMessageBox.question(window,L('更新前请核对','Review before updating'),
            '\n'.join(msg for _,msg in conflicts)+'\n'+L('只将冲突项改用来源设置？选择否保留旧图。','Use source settings only for conflicts? No keeps the old version.'),
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)
        if answer!=QMessageBox.StandardButton.Yes:return False
    if window.project is not project:raise ValueError(L('工程已变化。','The project changed.'))
    blocked={key for key,_ in conflicts}
    if plot:
        from core.plotting.layout_result import render_layout_svg
        from ui.panels.result_workspace import write_result
        path=canvas._external_source_path(fresh);write_result(path,render_layout_svg(plot,dpi=item.source_dpi));fresh.import_image(path)
        attach_plot_payload(fresh,plot)
        fresh.data['placement_plot_appearance']=overrides
    fresh.data.update(placement_only=True,layout_parent=old.panel_uuid,layout_revision=int(old.data.get('layout_revision',0))+1)
    fresh.data.pop('layout_replace_in_shelf',None)
    current_page=canvas.current_figure().figure_uid
    try:
        if current_page!=page.figure_uid:canvas.set_active_page(page.figure_uid)
        page,ref,old=checked_target(project,target,item)
        def apply():
            project.add_panel(fresh);ref.panel_uid=fresh.panel_uuid;ref.source_module=canvas._panel_source_module(fresh)
            if 'text' in blocked:ref.chart_text_overrides.clear()
            if 'crop' in blocked:ref.crop_rect=None
            if 'kind' in blocked:ref.chart_kind=''
            canvas.reference_changed();canvas.render()
        window.composer_workspace.controller.perform(L('更新 ','Update ')+target.caption,apply,added_assets=(fresh.panel_uuid,))
    finally:
        if canvas.current_figure().figure_uid!=current_page:canvas.set_active_page(current_page)
    window.refresh_composer_panel_list()
    return True

def show_shelf_feedback(window,counts,asset=None):
    window.statusBar().showMessage(shelf_status(counts),6500)

def activate_batch_checks(window,ids):
    # Reuse existing checkable asset shelf without changing workspace on send.
    from PyQt6.QtCore import Qt
    w=window.composer_workspace
    ids=set(ids)
    for index in range(w.assets.count()):
        item=w.assets.item(index)
        if item.data(Qt.ItemDataRole.UserRole) in ids:item.setCheckState(Qt.CheckState.Checked)

def show_placement_feedback(window,target):
    window.statusBar().showMessage(L('已更新 ','Updated ')+target.caption,6500)

def build_figure_compat(workspace,uids):
    """Plan ordinary 1.3 panels in a new Figure, not 2.0 free sub-canvas objects."""
    from core.composer_arrangement import layout_area
    canvas=workspace.canvas;project=canvas.project
    if not uids or project is None:return False
    original=canvas.current_figure();area=layout_area(original.canvas)
    cols=max(1,min(len(uids),math.ceil(math.sqrt(len(uids)*area.width/max(area.height,1)))))
    rows=math.ceil(len(uids)/cols)
    gapx=min(area.column_gap,area.width/(cols*4));gapy=min(area.row_gap,area.height/(rows*4))
    cellw=(area.width-gapx*(cols-1))/cols;cellh=(area.height-gapy*(rows-1))/rows
    if min(cellw,cellh)<5:return False
    geometry=[]
    for index,uid in enumerate(uids):
        panel=project.get_panel(uid)
        if panel is None:return False
        aspect=canvas.panel_aspect(panel)
        if not math.isfinite(aspect) or aspect<=0:return False
        w=min(cellw,cellh*aspect);h=w/aspect
        x=area.x+(index%cols)*(cellw+gapx)+(cellw-w)/2;y=area.y+(index//cols)*(cellh+gapy)+(cellh-h)/2
        geometry.append((x,y,w,h))
    canvas.add_page();page=canvas.current_figure()
    def apply():
        for uid,box in zip(uids,geometry):
            canvas.place_panel(uid,defer_render=True,keep_on_page=True)
            ref=page.panel_refs[-1]
            ref.x_mm,ref.y_mm,ref.width_mm,ref.height_mm=box
        canvas.reference_changed();canvas.render()
    try:workspace.controller.perform(L('直接组图','Build Figure'),apply)
    except Exception:
        # Only remove the newly created test/action page; do not disturb any existing Figure.
        project.composer_figures[:]=[f for f in project.composer_figures if f.figure_uid!=page.figure_uid]
        canvas.set_active_page(original.figure_uid);raise
    workspace.sync_pages();workspace.sync_layers();return True
