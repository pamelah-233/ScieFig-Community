from pathlib import Path
from ui.labels import label


def asset_name(panel):
    if panel is None:
        return ''
    data=panel.data
    if data.get('composer_name'):
        return data['composer_name']
    if data.get('layout_display_name'):
        return Path(data['layout_display_name']).stem + f" · v{data.get('layout_revision',1)}"
    raw=data.get('raw_source') or data.get('image_path')
    return Path(str(raw)).stem if raw and panel.panel_type=='external_image' else str(panel.panel_id)


def origin(panel):
    key=str(panel.data.get('source_module') or panel.source_module or '').lower()
    for prefix,name in [('qpcr','qPCR'),('wb','WB'),('western','WB'),('fluor',label('荧光','Fluorescence')),
                        ('ihc','IHC'),('brightfield',label('明场','Brightfield'))]:
        if key.startswith(prefix):return name
    return label('外部','External')+' '+str(panel.data.get('source_format') or '').upper()


def used_assets(project):
    used=set()
    for figure in project.composer_figures:
        for ref in figure.panel_refs:
            used.add(ref.panel_uid)
            if ref.internal_layout:
                from core.composer_panel_layout import PanelLayout
                layout=PanelLayout.from_dict(ref.internal_layout)
                used.update(cell.asset for row in layout.cells for cell in row if cell.asset)
    return used


def unused_revisions(project):
    used=used_assets(project)
    return {p.panel_uuid for p in project.panels if p.data.get('layout_parent')
            and p.panel_uuid not in used and not p.data.get('layout_undone')}
