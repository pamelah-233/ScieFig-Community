# 1.3.0 PyQt6 compatibility and Figure editing
# Page commands share the active Figure's undo stack.
from copy import copy, deepcopy
from core import composer_page as page
from core.composer_labels import label_for_reference, label_defaults
from core.models.composer import default_panel_label
from ui.controllers.composer_edit_controller import PHYSICAL_UNITS


class PageCommands:
    def __init__(self, editor):
        self.editor=editor
        self.canvas=editor.canvas

    @property
    def fig(self):
        return self.canvas.current_figure()

    def config(self):
        cfg=deepcopy(self.fig.canvas.get('page_layout',{}))
        refs=page.ordered(self.fig,cfg)
        cfg['order']=[r.ref_uid for r in refs]
        valid={r.ref_uid for r in self.fig.panel_refs}
        cfg['groups']=[g for g in cfg.get('groups',[]) if set(g['ids'])<=valid]
        count=len(page.units(refs,cfg,0,0))
        if not cfg.get('rows') or sum(cfg['rows'])!=count:
            cfg.update(rows=page.balanced(count,4),weights=[])
        return cfg

    def selected(self):
        ids=set(self.editor._selection())
        ids.update(a.properties.get('panel_ref_uid') for a in self.fig.annotations
                   if a.annotation_uid in ids and a.properties.get('role')=='panel_label')
        return page.reading(r for r in self.fig.panel_refs if r.visible and r.ref_uid in ids)

    def commit(self,title,operation,renumber=False):
        def change():
            selection=self.editor._selection()
            operation()
            if renumber:
                self.editor._refresh_layout(renumber=True)
            else:
                # A label edit must not decode every external image again.
                from ui.widgets.composer_canvas import ComposerTextItem
                self.canvas.reference_changed()
                self.canvas.updating_scene=True
                try:
                    for item in self.canvas.scene.items():
                        if isinstance(item,ComposerTextItem) and item.annotation.properties.get('role')=='panel_label':
                            self.canvas.scene.removeItem(item)
                    for a in self.fig.annotations:
                        if a.properties.get('role')=='panel_label' and a.visible:
                            owner=self.canvas.panel_reference(a.properties.get('panel_ref_uid'))
                            if owner and owner.visible:
                                self.canvas.scene.addItem(ComposerTextItem(self.canvas,a))
                finally:
                    self.canvas.updating_scene=False
            if set(self.editor._selection())!=set(selection):
                self.editor._select(selection)
        self.editor.perform(title,change)

    def option(self,key,value):
        self.commit(key,lambda:self.fig.canvas.update({key:value}))

    def plan(self,cfg,local=None,spacing=None):
        fig=self.fig
        # Resolve legacy page units on a copy before opening an undo command.
        target=copy(fig)
        target.canvas=deepcopy(fig.canvas)
        target.panel_refs=deepcopy(fig.panel_refs)
        legacy=target.canvas.get('unit_contract')!=PHYSICAL_UNITS
        if legacy:
            target.annotations=deepcopy(fig.annotations)
            w,h=self.canvas._export_page_size_mm()
            self.editor._convert_legacy(target)
            target.canvas.update(width_mm=w,height_mm=h,unit_contract=PHYSICAL_UNITS)
        target.canvas.setdefault('label_preset','outside-top')
        if spacing:
            target.canvas.update(spacing)
        for ref in target.panel_refs:
            if ref.locked or ref.crop_rect or (local is not None and ref.ref_uid not in {r.ref_uid for r in local}):
                continue
            panel=self.canvas.project.get_panel(ref.panel_uid)
            if panel and panel.panel_type=='external_image' and panel.data.get('media_type')=='svg':
                ref.original_aspect_ratio=self.canvas.panel_aspect(panel)
        if local is not None:
            ids={r.ref_uid for r in local}
            local=[r for r in target.panel_refs if r.ref_uid in ids]
            if len(local)<2:
                raise ValueError('selection')
        result=page.plan(target,cfg,local)
        for ref in target.panel_refs:
            if ref.ref_uid in result['rects']:
                ref.x_mm,ref.y_mm,ref.width_mm,ref.height_mm=result['rects'][ref.ref_uid]
        return target,result['rects']

    def apply(self,cfg,local=None,spacing=None):
        fig=self.fig
        target,rects=self.plan(cfg,local,spacing)
        def change():
            if fig.canvas.get('unit_contract')!=PHYSICAL_UNITS:
                self.editor._convert_legacy(fig)
            fig.canvas.update(target.canvas)
            source={r.ref_uid:r for r in target.panel_refs}
            for ref in fig.panel_refs:
                if ref.ref_uid in rects:
                    ref.original_aspect_ratio=source[ref.ref_uid].original_aspect_ratio
                    ref.x_mm,ref.y_mm,ref.width_mm,ref.height_mm=rects[ref.ref_uid]

            if local is None:
                saved=deepcopy(cfg)
                saved['active']=True
            else:
                saved=self.config()
                ids={r.ref_uid for r in local}
                saved.update(active=False,local=deepcopy(cfg))
                saved['groups']=[g for g in saved['groups'] if not ids.intersection(g['ids'])]
            fig.canvas.update(page_layout=saved,layout_template='')
        self.commit('局部排版' if local is not None else '整页排版',change,True)

    def group(self,rows=None):
        selected=self.selected()
        if not selected or (rows and len(selected)<2):
            raise ValueError('selection')
        if any(r.locked for r in selected):
            raise ValueError('locked')
        ids=[r.ref_uid for r in selected]
        cfg=self.config()
        cfg['groups']=[g for g in cfg['groups'] if not set(ids).intersection(g['ids'])]
        if rows:
            if sum(rows)!=len(ids):
                raise ValueError('counts')
            cfg['groups'].append(dict(ids=ids,rows=rows))
            order=cfg['order']
            pos=min(order.index(i) for i in ids)
            cfg['order']=order[:pos]+ids+[i for i in order[pos:] if i not in ids]
        # Replace affected members with one unit in their first row.
        old=self.config()
        before=page.units(page.ordered(self.fig,old),old,0,0)
        after=page.units(page.ordered(self.fig,cfg),cfg,0,0)
        band={r.ref_uid:k for k,line in enumerate(page.chunks(before,old['rows']))
              for u in line for sub in u.lines for r in sub}
        counts=[0]*len(old['rows'])
        for u in after:
            counts[band[u.lines[0][0].ref_uid]]+=1
        cfg.update(rows=[n for n in counts if n],weights=[],kind='rows')
        self.apply(cfg)

    def template(self,name=None,index=None):
        cfg=self.config()
        saved=deepcopy(self.fig.canvas.get('page_templates',[]))
        order=cfg['order']
        if index is not None:
            available=[t for f in self.canvas.project.composer_figures for t in f.canvas.get('page_templates',[])]
            t=deepcopy(available[index])
            if t['count']!=len(order):
                raise ValueError('template')
            params=t['params']
            for g in params['groups']:
                g['ids']=[order[i] for i in g['ids']]
            params['order']=order
            self.apply(params,spacing=t['spacing'])
            return
        cfg.pop('order')
        cfg.pop('local',None)
        cfg['groups']=[dict(rows=g['rows'],ids=[order.index(i) for i in g['ids']])
                       for g in cfg['groups'] if set(g['ids'])<=set(order)]
        spacing={k:self.fig.canvas.get(k,v) for k,v in [('margin_mm',4),('column_gap_mm',3.5),('row_gap_mm',7.5)]}
        saved.append(dict(name=name,count=len(order),params=cfg,spacing=spacing))
        self.option('page_templates',saved)

    def letter(self,i):
        return default_panel_label(i,self.fig.global_style.get('panel_label_case'))

    def write(self,r,value):
        a=label_for_reference(self.fig,r.ref_uid)
        r.figure_label=value
        r.label_auto=False
        if a:
            a.properties.update(content=value,label_auto=False)
            a.properties.pop('text',None)

    def assign(self,r,value):
        other=next((p for p in self.fig.panel_refs if p!=r and p.figure_label.casefold()==value.casefold()),None)
        if r.label_locked or (other and other.label_locked):
            raise ValueError('locked')
        def change():
            if other:
                self.write(other,r.figure_label)
            self.write(r,value)
        self.commit('指定角标',change)

    def sequence(self,column=False,case=None):
        refs=page.reading([r for r in self.fig.panel_refs if r.visible],column)
        def change():
            if case:
                self.fig.global_style['panel_label_case']=case
            reserved={r.figure_label.casefold() for r in refs if r.label_locked}
            i=0
            for r in refs:
                if r.label_locked:
                    continue
                while self.letter(i).casefold() in reserved:
                    i+=1
                value=self.letter(i) if not case else (r.figure_label.upper() if case=='uppercase' else r.figure_label.lower())
                self.write(r,value)
                i+=1
        self.commit('角标顺序',change)

    def offset(self,axis=None,value=0,anchor=None):
        refs=self.selected()
        if not refs:
            raise ValueError('selection')
        def change():
            for r in refs:
                ann=label_for_reference(self.fig,r.ref_uid)
                if ann is None or ann.locked:
                    continue
                p=ann.properties
                old=label_defaults(p.get('page_anchor',self.fig.canvas.get('label_preset','outside-top')))
                new=label_defaults(anchor or p.get('page_anchor',self.fig.canvas.get('label_preset','outside-top')))
                for k in 'xy':
                    key='offset_'+k+'_mm'
                    delta=p.get(key,old[key])-old[key]
                    p[key]=new[key]+(value if axis in (k,'both') else delta)
                if anchor:
                    p.update(page_anchor=anchor,color=new['color'],background=new['background'])
                p['follow_panel']=True
        self.commit('角标位置',change)

