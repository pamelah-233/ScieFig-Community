# 1.3.0 PyQt6 compatibility and Figure editing
"""Composer document commands and history; no asset pixels in undo snapshots."""
from copy import deepcopy
import re
from uuid import uuid4
from PyQt6 import sip
from PyQt6.QtCore import QObject,QEvent,QPointF,Qt,pyqtSignal
from PyQt6.QtGui import QUndoStack,QUndoCommand,QUndoGroup
from core.models.composer import PanelReference,AnnotationObject,ComposerLayout
from core.composer_arrangement import (
    DEFAULT_LABEL_PRESET, DEFAULT_TEMPLATE, LABEL_PRESETS, arrange_row, arrange_selection,
    arrange_template, layout_area, panel_rows,
)
from core.composer_labels import label_defaults, label_is_visible
from core.composer_revision import TYPOGRAPHY_DEFAULTS
from ui.widgets.shared_layout_text import SharedTextItem
from ui.widgets.shared_layout_controls import apply_selection_style
from ui.widgets.layout_clipboard import read_layout_clipboard,write_layout_clipboard
from core.models.layout_editor import LayoutObject
from core.utils.i18n import tr
from ui.layout_adapters.composer_layout_adapter import update_annotation_from_layout
from ui.controllers.layout_tools_controller import LayoutToolsController

PHYSICAL_UNITS='physical_mm'
LEGACY_FACTOR=4.0*25.4/72.0


# Undo aliases and shelf cleanup without rolling back unrelated pages.
class _CleanupRevisions(QUndoCommand):
    def __init__(self,owner,ids):
        super().__init__('清理未使用旧副本 / Clean unused copies')
        self.owner=owner
        self.entries=[(i,p) for i,p in enumerate(owner.canvas.project.panels) if p.panel_uuid in ids]

    def _notify(self):
        self.owner.canvas.project.touch()
        self.owner.revision_shelf_changed.emit()
        self.owner.canvas.document_changed.emit()

    def redo(self):
        from ui.composer_assets import used_assets
        project=self.owner.canvas.project
        used=used_assets(project)
        for index,p in self.entries:
            if p.panel_uuid not in used and project.get_panel(p.panel_uuid) is p:
                self.owner.detached[p.panel_uuid]=(index,p)
                project.panels[:]=[other for other in project.panels if other is not p]
        self._notify()

    def undo(self):
        self.owner.restore_assets({p.panel_uuid for _,p in self.entries})
        self._notify()


class _AssetChange(QUndoCommand):
    def __init__(self,owner,key,values):
        super().__init__('Composer · '+key)
        self.owner,self.key,self.values=owner,key,values
        self.old={uid:owner.canvas.project.get_panel(uid).data.get(key) for uid in values}

    def apply(self,values):
        project=self.owner.canvas.project
        for uid,value in values.items():
            asset=project.get_panel(uid)
            if asset is None:continue
            if value is None:asset.data.pop(self.key,None)
            else:asset.data[self.key]=value
        project.touch()
        self.owner.revision_shelf_changed.emit()
        self.owner.canvas.document_changed.emit()

    def undo(self):self.apply(self.old)
    def redo(self):self.apply(self.values)



class _FigureChange(QUndoCommand):
    def __init__(self,controller,title,before,after):
        super().__init__(title)
        self.controller=controller
        self.before,self.after=before,after
        self.before_selection=list(controller._last_selection)
        self.after_selection=controller._selection()
        self.first=True
    # Track the revision owned by this command, independent of other pages.
    revision_uid = None
    added_assets = ()

    def _restore_revision(self, undone):
        if not self.revision_uid:
            return
        asset = self.controller.canvas.project.get_panel(self.revision_uid)
        if asset is not None:
            if undone:
                asset.data['layout_undone'] = True
            else:
                asset.data.pop('layout_undone', None)
            self.controller.revision_shelf_changed.emit()

    def undo(self):
        self.controller._restore(self.before,self.before_selection)
        # Undo local imports only when no other Figure uses them.
        self._restore_revision(True)
        if self.added_assets:
            from ui.composer_assets import used_assets
            project=self.controller.canvas.project
            used=used_assets(project)
            for uid in self.added_assets:
                panel=project.get_panel(uid)
                if panel and uid not in used:
                    self.controller.detached[uid]=(project.panels.index(panel),panel)
                    project.panels.remove(panel)
            self.controller.revision_shelf_changed.emit()
        
    def redo(self):
        if self.first:self.first=False
        else:
            self.controller._restore(self.after,self.after_selection)
            self._restore_revision(False)
    


class _TypographyChange(QUndoCommand):
    def __init__(self, controller, title, before, style):
        super().__init__(title)
        self.controller = controller
        self.before = before
        self.style = style

    def undo(self):
        self.controller._apply_typography(self.before)

    def redo(self):
        # Figure typography clears older placement overrides.
        pages = {uid: (self.style, {key: {'font_size_pt': self.style['label_pt'], 'font_family': self.style.get('font_family')}
                                    for key in labels}, dict.fromkeys(refs))
                 for uid, (_, labels, refs) in self.before.items()}
        
        for uid,(_,labels,_) in pages.items():
            for aid,props in labels.items():
                props['print_size']=True
                text=deepcopy(self.before[uid][1][aid].get('text'))
                if text:
                    for run in text.get('runs',[]):
                        run.pop('font_size_pt',None)
                        run.pop('font_family',None)
                    props['text']=text
        self.controller._apply_typography(pages)


class ComposerEditController(QObject):
    # Refresh shelf only on source edit undo/redo.
    revision_shelf_changed = pyqtSignal()
    
    paste_rejected=pyqtSignal(str)
    typography_changed = pyqtSignal()

    def __init__(self,canvas):
        super().__init__(canvas)
        self.canvas=canvas
        self.tools=LayoutToolsController(self)
        self.undo_group=QUndoGroup(self)
        self._page_stacks={}
        self.detached={}
        self._activate_history(None)
        self._depth=0
        self._restoring=False
        self._last=None
        self._title='编辑'
        self._last_selection=[]
        canvas.document_changed.connect(self.record_change)
        canvas.pages_changed.connect(self._page_changed)
        interaction=canvas.view.object_interaction
        interaction.editing_tools=self.tools
        interaction.command_handler=self.handle_command
        interaction.gesture_started.connect(self.begin)
        interaction.gesture_finished.connect(self._finish_gesture)
        self.tools.bind()

    @property
    def undo_stack(self):
        return self.undo_group.activeStack()

    def _activate_history(self,uid):
        if uid not in self._page_stacks:
            stack=QUndoStack(self)
            stack.setUndoLimit(50)
            self.undo_group.addStack(stack)
            self._page_stacks[uid]=stack
        self.undo_group.setActiveStack(self._page_stacks[uid])

    def _selection(self):
        return [str(item.data(1)) for item in self.canvas.scene.selectedItems() if item.data(0) in {'panel_ref','annotation'}]

    def _select(self,ids):
        self.canvas.scene.clearSelection()
        for item in self.canvas.scene.items():
            if item.data(0) in {'panel_ref','annotation'}:item.setSelected(str(item.data(1)) in ids)

    def _finish_gesture(self,cancelled):
        if cancelled and self._last is not None:
            self._restore(self._last,self._last_selection)
        self.end()

    def _page_changed(self):
        if self._restoring:return
        current=self._snapshot()
        if current and (not self._last or self._last['figure_uid']!=current['figure_uid']):
            self._activate_history(current['figure_uid'])
            self._last=current
            self._last_selection=self._selection()

    def _snapshot(self):
        if self.canvas.project is None:return None
        figure=self.canvas.current_figure()
        return {'figure_uid':figure.figure_uid,'canvas':deepcopy(figure.canvas),
                'global_style':deepcopy(figure.global_style),
                'panel_refs':deepcopy([ref.to_dict() for ref in figure.panel_refs]),
                'annotations':deepcopy([a.to_dict() for a in figure.annotations])}

    def reset(self):
        self.detached.clear()
        for stack in self._page_stacks.values():
            self.undo_group.removeStack(stack)
            stack.deleteLater()
        self._page_stacks={}
        self._activate_history(self.canvas.current_figure().figure_uid if self.canvas.project is not None else None)
        if self.canvas.project is not None:
            figure=self.canvas.current_figure()
            if not figure.panel_refs and not figure.annotations:
                figure.canvas['unit_contract']=PHYSICAL_UNITS
        self._last=self._snapshot()
        self._last_selection=self._selection()

    # Attach only the saved asset ID to its figure command.
    def record_change(self, *, revision_uid=None,added_assets=()):
        if self._restoring or self._depth:return
        after=self._snapshot()
        if self._last is not None and after!=self._last:
            command = _FigureChange(self,self._title,self._last,after)
            command.revision_uid = revision_uid
            command.added_assets=added_assets
            self.undo_stack.push(command)
        self._last=after
        self._last_selection=self._selection()
    

    def begin(self,title='移动 / 缩放'):
        if not self._depth:
            self._title=title
            self._last=self._snapshot()
            self._last_selection=self._selection()
        self._depth+=1

    # Propagate revision identity without changing ordinary edit history.
    def end(self, *, revision_uid=None,added_assets=()):
        self._depth=max(0,self._depth-1)
        if not self._depth:self.record_change(revision_uid=revision_uid,added_assets=added_assets)

    def perform(self,title,operation, *, revision_uid=None,added_assets=()):
        self.begin(title)
        try:return operation()
        finally:self.end(revision_uid=revision_uid,added_assets=added_assets)
    

    def eventFilter(self,watched,event):
        if sip.isdeleted(self.canvas) or sip.isdeleted(self.canvas.view):return False
        if event.type() in {QEvent.Type.KeyPress,QEvent.Type.ShortcutOverride}:
            return self.canvas.view.object_interaction.eventFilter(watched,event)
        return False

    def _restore(self,state,selection=None):
        if not state or self.canvas.project is None:return
        self._restoring=True
        try:
            project=self.canvas.project
            figure=next((f for f in project.composer_figures if f.figure_uid==state['figure_uid']),None)
            if figure is None:return
            project.active_figure_uid=figure.figure_uid
            self._activate_history(figure.figure_uid)
            figure.canvas=deepcopy(state['canvas'])
            figure.global_style=deepcopy(state['global_style'])
            figure.panel_refs=[PanelReference.from_dict(v) for v in state['panel_refs']]
            figure.annotations=[AnnotationObject.from_dict(v) for v in state['annotations']]
            if self.detached:
                from ui.composer_assets import used_assets
                self.restore_assets(used_assets(project))
            self.canvas.layout_model=figure.to_layout(figure.canvas.get('grid_preset','2x2'))
            project.composer_layout=self.canvas.layout_model.to_dict()
            project.touch()
            self.canvas.render()
            if selection is not None:self._select(selection)
            self.canvas.pages_changed.emit()
            self._last=self._snapshot()
        finally:self._restoring=False

    def handle_command(self,command):
        if self.canvas.project is None:return False
        self.flush_edits()
        if command in {'undo','redo'}:
            getattr(self,command)();return True
        if command=='delete':
            self.perform('删除',self.canvas.delete_selected);return True
        if command in {'copy','cut'}:
            ids=set(self._selection())
            figure=self.canvas.current_figure()
            entries=[]
            refs=[ref for ref in figure.panel_refs if ref.ref_uid in ids]
            ref_ids={ref.ref_uid for ref in refs}
            for ref in refs:entries.append({'kind':'panel_ref','object':deepcopy(ref.to_dict())})
            for ann in figure.annotations:
                if ann.annotation_uid in ids or ann.properties.get('panel_ref_uid') in ref_ids:
                    entries.append({'kind':'annotation','object':deepcopy(ann.to_dict())})
            if not entries:return True
            for entry in entries:
                entry['editor_id']=entry['object'].get('ref_uid',entry['object'].get('annotation_uid'))
            write_layout_clipboard({'kind':'composer','project_uuid':self.canvas.project.project_uuid,'entries':entries,
                                    'groups':self.tools.clipboard_groups()})
            if command=='cut':self.perform('剪切',self.canvas.delete_selected)
            return True
        if command!='paste':return False
        payload=read_layout_clipboard()
        if payload and payload.get('kind')=='text':
            def paste_text():
                center=self.canvas.view.mapToScene(self.canvas.view.viewport().rect().center())
                annotation=self.canvas.add_text_annotation(payload['text'],center)
                self._select([annotation.annotation_uid])
            self.perform('粘贴文字',paste_text)
            return True
        if payload and payload.get('kind')=='source':
            try:
                annotations=[]
                for entry in payload['entries']:
                    if entry.get('kind')!='annotation':raise ValueError('Source-backed assets require explicit transfer')
                    obj=LayoutObject.from_dict(entry['object'])
                    if obj.object_type not in {'text','shape','line'}:raise ValueError('Not an annotation')
                    annotation=AnnotationObject(type='text' if obj.object_type=='text' else 'shape')
                    update_annotation_from_layout(annotation,obj)
                    annotations.append({'kind':'annotation','object':annotation.to_dict(),
                                        'editor_id':entry.get('editor_id',obj.object_id)})
                payload={'kind':'composer','project_uuid':self.canvas.project.project_uuid,'entries':annotations,
                         'groups':payload.get('groups',{})}
            except (KeyError,TypeError,ValueError):
                self.paste_rejected.emit(tr('canvas_paste_unsupported'))
                return True
        if not payload or payload.get('kind')!='composer':return True
        if payload.get('project_uuid')!=self.canvas.project.project_uuid:return True
        try:
            refs=[PanelReference.from_dict(e['object']) for e in payload['entries'] if e.get('kind')=='panel_ref']
            annotations=[AnnotationObject.from_dict(e['object']) for e in payload['entries'] if e.get('kind')=='annotation']
        except (TypeError,ValueError,KeyError):return True
        existing_panels={panel.panel_uuid for panel in self.canvas.project.panels}
        if any(ref.panel_uid not in existing_panels for ref in refs):return True
        def paste():
            figure=self.canvas.current_figure()
            models=refs+annotations
            if not models:return
            occupied={(round(o.x_mm,3),round(o.y_mm,3)) for o in figure.panel_refs+figure.annotations}
            offset=6.0
            while (round(models[0].x_mm+offset,3),round(models[0].y_mm+offset,3)) in occupied:offset+=6.0
            ids={ref.ref_uid:str(uuid4()) for ref in refs}
            annotation_ids={ann.annotation_uid:str(uuid4()) for ann in annotations}
            identifiers={entry.get('editor_id'):({**ids,**annotation_ids}).get(
                entry['object'].get('ref_uid',entry['object'].get('annotation_uid'))) for entry in payload['entries']}
            top=self.canvas._next_layer_index()
            bottom=min(o.layer_index for o in models)
            pasted=[]
            for ref in refs:
                ref.ref_uid=ids[ref.ref_uid]
                ref.inset_parent_uid=ids.get(ref.inset_parent_uid, '')
                pasted.append(ref.ref_uid)
            for ann in annotations:
                ann.annotation_uid=annotation_ids[ann.annotation_uid];pasted.append(ann.annotation_uid)
                props=ann.properties
                if props.get('role')=='panel_label':
                    old=props.get('panel_ref_uid')
                    if old in ids:props['panel_ref_uid']=ids[old]
                    else:
                        for key in ('role','panel_ref_uid','follow_panel','label_auto'):props.pop(key,None)
                elif 'panel_ref_uid' in props:
                    previous = props.pop('panel_ref_uid')
                    if previous in ids:
                        props['panel_ref_uid'] = ids[previous]
            for obj in models:
                obj.x_mm+=offset;obj.y_mm+=offset
                obj.layer_index=top+obj.layer_index-bottom
            figure.panel_refs.extend(refs);figure.annotations.extend(annotations)
            self.tools.paste_groups(payload.get('groups',{}),{key:value for key,value in identifiers.items() if key and value})
            self.canvas.reference_changed();self.canvas.render();self._select(pasted)
        self.perform('粘贴',paste)
        return True

    def undo(self):
        focused=self.canvas.scene.focusItem()
        if isinstance(focused,SharedTextItem) and focused.is_editing:focused.document().undo()
        else:self.undo_stack.undo()

    def redo(self):
        focused=self.canvas.scene.focusItem()
        if isinstance(focused,SharedTextItem) and focused.is_editing:focused.document().redo()
        else:self.undo_stack.redo()

    # Apply physical typography to the selection or to complete Figures.
    def rename_asset(self,uid,name):
        from ui.composer_assets import asset_name
        panel=self.canvas.project.get_panel(uid)
        if panel and name.strip() and name.strip()!=asset_name(panel):
            self.undo_stack.push(_AssetChange(self,'composer_name',{uid:name.strip()}))

    def cleanup_revisions(self):
        from ui.composer_assets import unused_revisions
        ids=unused_revisions(self.canvas.project)
        if ids:self.undo_stack.push(_CleanupRevisions(self,ids))

    def restore_assets(self,ids):
        project=self.canvas.project
        entries=[self.detached.pop(uid) for uid in ids if uid in self.detached]
        for index,panel in sorted(entries,key=lambda entry:entry[0]):
            if not project.get_panel(panel.panel_uuid):project.panels.insert(index,panel)
        if entries:self.revision_shelf_changed.emit()

    def set_typography(self, style, *, all_pages=False, selection_only=False, include_free=False):
        if self.canvas.project is None:
            return
        current = self.canvas.current_figure()
        pages = self.canvas.project.composer_figures if all_pages else [current]
        normalized = {key: float(style[key]) for key in TYPOGRAPHY_DEFAULTS}
        if style.get('font_family'):
            normalized['font_family'] = style['font_family']
        # New typography commands exclude native WB strip text.
        normalized['charts_only']=True
        def strip(ref):
            panel=self.canvas.project.get_panel(ref.panel_uid)
            return panel is not None and panel.data.get('export_item_key')=='wb_layout'
        if selection_only:
            selected = self._selection()
        
            if not selected:
                return
            def apply():
                for ref in current.panel_refs:
                    if ref.ref_uid in selected:
                        # Leave structural annotations untouched.
                        if not strip(ref):
                            ref.print_typography = dict(normalized)
                        
                for annotation in current.annotations:
                    if annotation.properties.get('panel_ref_uid') in selected or annotation.annotation_uid in selected:
                        applies = annotation.type == 'text' and (include_free or annotation.properties.get('role')=='panel_label')
                        if applies:
                            annotation.properties['font_size_pt'] = normalized['label_pt']
                            annotation.properties['print_size']=True
                            for run in (annotation.properties.get('text') or {}).get('runs',[]):
                                run.pop('font_size_pt',None)
                                run.pop('font_family',None)
                            if normalized.get('font_family'):
                                annotation.properties['font_family'] = normalized['font_family']
                self.canvas.reference_changed()
                self.canvas.render()
            self.perform('成稿字号 / Print typography', apply)
            return
        previous = {}
        for figure in pages:
            labels = {annotation.annotation_uid: {key: deepcopy(annotation.properties.get(key))
                                                 for key in ('font_size_pt', 'text', 'font_family','print_size')}
                      for annotation in figure.annotations if annotation.properties.get('role') == 'panel_label' or (include_free and annotation.type=='text')}
            # Typography undo owns only chart styles.
            refs = {ref.ref_uid:deepcopy(ref.print_typography) for ref in figure.panel_refs
                    if not strip(ref)}
            
            previous[figure.figure_uid] = (deepcopy(figure.global_style.get('print_typography')), labels, refs)
        self.undo_stack.push(_TypographyChange(self, '成稿字号 / Print typography', previous, normalized))

    def _apply_typography(self, pages):
        if self.canvas.project is None:
            return
        self._restoring = True
        try:
            selection = self._selection()
            for figure in self.canvas.project.composer_figures:
                if figure.figure_uid not in pages:
                    continue
                style, labels, refs = pages[figure.figure_uid]
                if style is None:
                    figure.global_style.pop('print_typography', None)
                else:
                    figure.global_style['print_typography'] = dict(style)
                for ref in figure.panel_refs:
                    if ref.ref_uid in refs:
                        # Preserve composite design typography.
                        ref.print_typography=deepcopy(refs[ref.ref_uid])
                        
                for annotation in figure.annotations:
                    properties = labels.get(annotation.annotation_uid)
                    if properties is None:
                        continue
                    for key in ('font_size_pt', 'text', 'font_family','print_size'):
                        if properties.get(key) is None:
                            annotation.properties.pop(key, None)
                        else:
                            annotation.properties[key] = deepcopy(properties[key])
                figure.touch()
            self.canvas.project.touch()
            self.canvas.render()
            self._select(selection)
            self.canvas.document_changed.emit()
            self.typography_changed.emit()
            self._last = self._snapshot()
            self._last_selection = self._selection()
        finally:
            self._restoring = False

    

    def apply_style(self,delta):
        items=list(self.canvas.scene.selectedItems())
        self.perform('文字 / 图形格式',lambda:apply_selection_style(items,delta))
        self.tools.sync_summary()

    def add_annotation(self,kind,rect=None,endpoints=None):
        def create():
            pos=rect.topLeft() if rect is not None else None
            # A bracket has an editable caption and a single geometry.
            if kind=='bracket':
                from ui.labels import label
                annotation=self.canvas.add_text_annotation(label('分组','Group'),pos)
                annotation.properties.update(role='bracket',width_mm=35, height_mm=9)
            elif kind=='text':annotation=self.canvas.add_text_annotation('Text',pos)
            else:
                annotation=self.canvas.add_shape_annotation(kind,pos,
                    width_mm=rect.width()/4 if rect else 24,
                    height_mm=rect.height()/4 if rect else 16)
                annotation.properties['fill_alpha']=0
                if endpoints:
                    annotation.properties.update({key:float(value)/4 for key,value in endpoints.items()})
            
            if rect is not None and kind in ('text','bracket'):
                annotation.properties.update(width_mm=max(10,rect.width()/4),height_mm=max(6,rect.height()/4))
            self.canvas.render()
            self.canvas.scene.clearSelection()
            item=next((i for i in self.canvas.scene.items() if i.data(0)=='annotation' and i.data(1)==annotation.annotation_uid),None)
            if item is not None:item.setSelected(True)
            return annotation
        return self.perform('添加标注',create)

    def set_page(self,width_mm,height_mm,preset='custom', *, reflow=False, horizontal_template=None):
        if width_mm<=0 or height_mm<=0:raise ValueError('页面尺寸必须大于零')
        def change():
            figure=self.canvas.current_figure()
            if figure.canvas.get('unit_contract')!=PHYSICAL_UNITS:
                self._convert_legacy(figure)
            figure.canvas.update(width_mm=float(width_mm),height_mm=float(height_mm),
                                 page_preset=preset,unit_contract=PHYSICAL_UNITS)
            if reflow:
                template = ('singleCol' if width_mm <= 105 else 'portrait3r') if height_mm > width_mm else (
                    horizontal_template or figure.canvas.get('layout_template') or DEFAULT_TEMPLATE
                )
                self._arrange_template(figure, template)
            self.canvas.layout_model=figure.to_layout(figure.canvas.get('grid_preset','2x2'))
            self.canvas.reference_changed()
            self.canvas.render()
            self.canvas.fit_to_canvas()
            self.canvas.pages_changed.emit()
        self.perform('页面尺寸',change)

    def _arrange_template(self, figure, template, refs=None):
        if figure.canvas.get('unit_contract') != PHYSICAL_UNITS:
            width, height = self.canvas._export_page_size_mm()
            self._convert_legacy(figure)
            figure.canvas.update(width_mm=width, height_mm=height, unit_contract=PHYSICAL_UNITS)
        if 'label_preset' not in figure.canvas:
            for ref in figure.panel_refs:
                panel = self.canvas.project.get_panel(ref.panel_uid)
                if panel is not None:
                    ref.original_aspect_ratio = self.canvas.panel_aspect(panel)
        # Retire row handles when switching to a fixed preset.
        if 'page_layout' in figure.canvas:
            figure.canvas['page_layout']['active']=False
        
        figure.canvas['layout_template'] = template
        figure.canvas.setdefault('label_preset', DEFAULT_LABEL_PRESET)
        refs = refs if refs is not None else [ref for ref in figure.panel_refs if ref.visible and not ref.locked]
        ordered = [ref for row in panel_rows(refs) for ref in row]
        arrange_template(ordered, template, layout_area(figure.canvas))
        self.canvas._renumber_auto_labels()

    def _refresh_layout(self, renumber=False):
        if renumber:
            self.canvas._renumber_auto_labels()
        self.canvas.reference_changed()
        self.canvas.render()

    def apply_template(self, template):
        def change():
            self._arrange_template(self.canvas.current_figure(), template)
            self._refresh_layout()
        self.perform('套用版式', change)

    def change_spacing(self, key, value):
        def change():
            figure = self.canvas.current_figure()
            figure.canvas[key] = float(value)
            template = figure.canvas.get('layout_template')
            if template:
                self._arrange_template(figure, template)
            self._refresh_layout()
        self.perform('版式间距', change)

    def arrange_panels(self, action, *, ids=None):
        ids = self._selection() if ids is None else ids
        figure = self.canvas.current_figure()
        refs = [ref for ref in figure.panel_refs if ref.ref_uid in ids and ref.visible and not ref.locked]
        if action == 'swap' and len(refs) != 2 or len(refs) < (1 if action == 'center_page' else 2):
            return
        def change():
            figure.canvas['layout_template'] = ''
            # Preserve changed order in the next whole-page plan.
            cfg=figure.canvas.get('page_layout')
            if cfg:
                cfg['active']=False
                if action=='swap':
                    a,b=[r.ref_uid for r in refs]
                    def exchange(uid):
                        return b if uid==a else a if uid==b else uid
                    cfg['order']=[exchange(uid) for uid in cfg.get('order',[])]
                    for group in cfg.get('groups',[]):
                        group['ids']=[exchange(uid) for uid in group['ids']]
            
            arrange_selection(refs, action, layout_area(figure.canvas), float(figure.canvas['width_mm']))
            self._refresh_layout(renumber=True)
        self.perform('调整子图排版', change)

    def align_panels(self, mode):
        def change():
            self.canvas.current_figure().canvas['layout_template'] = ''
            self.canvas.align_selected(mode, panels_only=True)
            self._refresh_layout(renumber=True)
        self.perform('对齐子图', change)

    def place_arranged(self, panel_uuids, use_template):
        def change():
            figure = self.canvas.current_figure()
            existing = {ref.ref_uid for ref in figure.panel_refs}
            for uid in panel_uuids:
                self.canvas.place_panel(uid, defer_render=True)
            added = [ref for ref in figure.panel_refs if ref.ref_uid not in existing]
            if not added:
                return
            if use_template:
                self._arrange_template(figure, figure.canvas.get('layout_template') or DEFAULT_TEMPLATE)
            else:
                area = layout_area(figure.canvas)
                bottom = max((ref.y_mm + ref.height_mm for ref in figure.panel_refs
                              if ref.ref_uid in existing and ref.visible), default=area.y - area.row_gap)
                y = bottom + area.row_gap
                remaining = area.y + area.height - y
                # An appended row stays below existing panels. If the page is
                # full, preflight identifies the overflow without hiding content.
                arrange_row(added, area.x, y, area.column_gap, width=area.width,
                            max_height=remaining if remaining >= 12 else None)
            self._refresh_layout(renumber=True)
            self._select([ref.ref_uid for ref in added])
        self.perform('批量放置素材', change)

    def set_label_preset(self, preset):
        def change():
            figure = self.canvas.current_figure()
            *_, column_gap, row_gap = LABEL_PRESETS[preset]
            figure.canvas.update(label_preset=preset, column_gap_mm=column_gap, row_gap_mm=row_gap)
            for annotation in self._labels(include_hidden=True):
                if annotation.locked:
                    continue
                # Reset the individual anchor with the global preset.
                annotation.properties.pop('page_anchor',None)
                
                annotation.properties.update(label_defaults(preset))
                annotation.properties.pop('text', None)
            template = figure.canvas.get('layout_template')
            if template:
                self._arrange_template(figure, template)
            self._refresh_layout()
        self.perform('角标位置预设', change)

    # Explicit numbering and case share the same command.
    def set_label_case(self, case=None):
        from ui.controllers.composer_page_controller import PageCommands
        PageCommands(self).sequence(case=case)
    

    def _labels(self, selected=False, include_hidden=False):
        figure = self.canvas.current_figure()
        ids = set(self._selection()) if selected else None
        return [ann for ann in figure.annotations if ann.properties.get('role') == 'panel_label'
                and (include_hidden or label_is_visible(figure, ann)) and (ids is None or ann.annotation_uid in ids)]

    def select_labels(self, same_row=False):
        selected = self._labels(selected=True)
        labels = self._labels()
        if same_row and selected:
            panel_uid = selected[0].properties.get('panel_ref_uid')
            rows = panel_rows(ref for ref in self.canvas.current_figure().panel_refs if ref.visible)
            row = next((row for row in rows if any(ref.ref_uid == panel_uid for ref in row)), ())
            ids = {ref.ref_uid for ref in row}
            labels = [ann for ann in labels if ann.properties.get('panel_ref_uid') in ids]
        self._select([ann.annotation_uid for ann in labels])

    def update_labels(self, action, value=None):
        figure = self.canvas.current_figure()
        selected = [ann for ann in self._labels(selected=True) if not ann.locked]
        all_labels = [ann for ann in self._labels() if not ann.locked]
        # Resolve conflicts for direct inspector edits too.
        if action=='content' and value and len(selected)==1:
            from ui.controllers.composer_page_controller import PageCommands
            ref=self.canvas.panel_reference(selected[0].properties.get('panel_ref_uid'))
            if ref:
                try:
                    PageCommands(self).assign(ref,value)
                except ValueError:
                    return
                return
        
        if not selected and action != 'all_rows':
            return
        panel_by_uid = {ref.ref_uid: ref for ref in figure.panel_refs if ref.visible}

        def set_coordinate(annotation, axis, position):
            key = axis + '_mm'
            setattr(annotation, key, float(position))
            ref = panel_by_uid.get(annotation.properties.get('panel_ref_uid'))
            if ref is not None:
                annotation.properties['offset_' + key] = float(position) - getattr(ref, key)

        def change():
            rows = panel_rows(panel_by_uid.values())
            if action in {'row_y', 'all_rows', 'align_x'}:
                labels_by_panel = {ann.properties.get('panel_ref_uid'): ann for ann in all_labels}
                if action == 'all_rows':
                    for row in rows:
                        labels = [labels_by_panel[ref.ref_uid] for ref in row if ref.ref_uid in labels_by_panel]
                        if labels:
                            y = min(ann.y_mm for ann in labels)
                            for ann in labels:
                                set_coordinate(ann, 'y', y)
                elif action == 'row_y':
                    lead = selected[0]
                    row = next((row for row in rows if any(ref.ref_uid == lead.properties.get('panel_ref_uid')
                                                           for ref in row)), ())
                    targets = [labels_by_panel[ref.ref_uid] for ref in row if ref.ref_uid in labels_by_panel]
                    y = lead.y_mm if len(selected) == 1 else min(ann.y_mm for ann in selected)
                    for ann in targets if len(selected) == 1 else selected:
                        set_coordinate(ann, 'y', y)
                else:
                    x = min(ann.x_mm for ann in selected)
                    for ann in selected:
                        set_coordinate(ann, 'x', x)
            elif action in {'sync_offset', 'style_all'}:
                source = selected[0].properties
                keys = ('offset_x_mm', 'offset_y_mm') if action == 'sync_offset' else (
                    'font_size_pt', 'font_bold', 'font_family', 'color', 'background')
                targets = selected if action == 'sync_offset' and len(selected) > 1 else [
                    ann for ann in self._labels(include_hidden=True) if not ann.locked]
                for ann in targets:
                    props = ann.properties
                    props.update({key: source[key] for key in keys if key in source})
                    if action == 'sync_offset':
                        props['follow_panel'] = True
                        ref = panel_by_uid.get(props.get('panel_ref_uid'))
                        if ref is not None:
                            ann.x_mm = ref.x_mm + props.get('offset_x_mm', 0.0)
                            ann.y_mm = ref.y_mm + props.get('offset_y_mm', 0.0)
                    else:
                        props.pop('text', None)
            else:
                for ann in selected:
                    props = ann.properties
                    ref = panel_by_uid.get(props.get('panel_ref_uid'))
                    if action == 'reset':
                        defaults = label_defaults(figure.canvas.get('label_preset', DEFAULT_LABEL_PRESET))
                        props.update({key: defaults[key] for key in ('follow_panel', 'offset_x_mm', 'offset_y_mm')})
                    elif action == 'auto':
                        props['label_auto'] = True
                        if ref is not None:
                            ref.label_auto = True
                    elif action in {'x_mm', 'y_mm'}:
                        set_coordinate(ann, action[0], value)
                    elif action in {'offset_x_mm', 'offset_y_mm'} and ref is not None:
                        axis = action[7]
                        set_coordinate(ann, axis, getattr(ref, f'{axis}_mm') + value)
                    elif action == 'content' and value:
                        props.update(content=value, label_auto=False)
                        props.pop('text', None)
                        if ref is not None:
                            ref.label_auto = False
                    elif action != 'content':
                        props[action] = value
                        if action in {'font_size_pt', 'font_bold', 'color', 'background'}:
                            props.pop('text', None)
            # The explicit auto command overrides label preservation.
            if action=='auto':
                self.canvas._renumber_auto_labels(force=True)
            self._refresh_layout()
            
        self.perform('编辑角标', change)

    @staticmethod
    def _convert_legacy(figure):
        # Keep the legacy page's actual exported object sizes when adopting real mm.
        factor=LEGACY_FACTOR
        for ref in figure.panel_refs:
            # Keep ratios on unit migration.
            for key in ('x_mm','y_mm','width_mm','height_mm','base_w_mm','base_h_mm'):
            
                setattr(ref,key,getattr(ref,key)*factor)
        for ann in figure.annotations:
            ann.x_mm*=factor
            ann.y_mm*=factor
            props=ann.properties
            for key in ('width_mm','height_mm','offset_x_mm','offset_y_mm','font_size_pt','stroke_width_pt','x1','y1','x2','y2'):
                if key in props:props[key]=float(props[key])*factor
            rich=props.get('text',{})
            for run in rich.get('runs',[]):
                if 'font_size_pt' in run:run['font_size_pt']*=factor
            if rich.get('html'):
                rich['html']=re.sub(r'(font-size\s*:\s*)([\d.]+)(pt|px)',
                    lambda m:f'{m[1]}{float(m[2])*factor:g}{m[3]}',rich['html'])

    def set_grid(self,preset):
        self.perform('排版网格',lambda:self.canvas.set_layout_preset(preset))

    def arrange_to_grid(self):
        def arrange():
            figure=self.canvas.current_figure()
            layout=ComposerLayout.create(self.canvas.layout_model.preset)
            margin=float(figure.canvas.get('margin_mm',2))
            layout.width_mm=max(10,float(figure.canvas['width_mm'])-2*margin)
            layout.height_mm=max(10,float(figure.canvas['height_mm'])-2*margin)
            layout.rebuild_empty_cells()
            refs=[r for r in figure.panel_refs if not r.locked and r.visible]
            for ref,cell in zip(refs,layout.cells):
                ratio=ref.width_mm/max(.01,ref.height_mm)
                ref.width_mm=min(cell.width_mm,cell.height_mm*ratio)
                ref.height_mm=ref.width_mm/ratio
                ref.x_mm,ref.y_mm=cell.x_mm+margin,cell.y_mm+margin
            self.canvas.reference_changed()
            self.canvas.render()
        self.perform('按网格整理',arrange)

    def move_resize(self,delta,*,avoid=True):
        items=self.canvas.scene.selectedItems()
        if len(items)!=1:return
        item=items[0]
        def change():
            ref=getattr(item,'ref',None)
            ann=getattr(item,'annotation',None)
            if ref is not None:
                if ref.locked:return
                values={k:getattr(ref,k) for k in ('x_mm','y_mm','width_mm','height_mm')}
                values.update(delta)
                # Composite size fields are linked.
                if ref.aspect_locked:
                
                    if 'width_mm' in delta and 'height_mm' not in delta:
                        values['height_mm']=values['width_mm']*ref.height_mm/max(.01,ref.width_mm)
                    elif 'height_mm' in delta and 'width_mm' not in delta:
                        values['width_mm']=values['height_mm']*ref.width_mm/max(.01,ref.height_mm)
                item.apply_geometry(**values,repaint=True,avoid=avoid)
            elif ann is not None and not ann.locked:
                values={'x_mm':ann.x_mm,'y_mm':ann.y_mm,
                    'width_mm':ann.properties.get('width_mm',55),'height_mm':ann.properties.get('height_mm',20)}
                values.update(delta)
                item.update_geometry(values['x_mm']*4,values['y_mm']*4,values['width_mm']*4,values['height_mm']*4)
        self.perform('位置 / 尺寸',change)

    def flush_edits(self):
        for item in list(self.canvas.scene.items()):
            if isinstance(item,SharedTextItem) and item.is_editing:
                item.finish_edit(commit=True)
                break

