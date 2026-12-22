# Single-result workflow. Composer opens the same inspector on a private draft.
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PyQt6.QtCore import Qt, QSignalBlocker, QSaveFile, QIODevice
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem,
                             QLabel, QPushButton, QFileDialog, QMessageBox, QSizePolicy)
from core.models import ExternalImagePanel, QPCRPanel, WesternBlotPanel, FluorescencePanel, IHCPanel, BrightfieldPanel
from core.plotting.layout_result import apply_visual, visual
from core.utils.hashing import sha256_json
# Lightweight UI translation
from ui.labels import label as L
from ui.controllers.result_editor import records, update
from ui.layout_adapters.chart_adapter import layout_chart_target
from ui.widgets.result_editor import ResultEditor


def charts(panel):
    for key, row in records(panel):
        target = layout_chart_target(panel, key)
        if not target:
            continue
        plot = target['payload']
        title = plot.get('target') or row.get('title') or plot.get('y_label') or key
        yield key, str(title), plot


def result_item(panel, key, width, height, path=''):
    args = (panel, key, width * 72 / 25.4, height * 72 / 25.4)
    options = dict(image_path=path, source_format='SVG', dpi=600)
    if isinstance(panel, QPCRPanel):
        from ui.layout_adapters.qpcr_layout_adapter import qpcr_export_item_for_scene_bounds
        row = dict(records(panel))[key]
        return qpcr_export_item_for_scene_bounds(*args, **options, plot_uuid=row['plot_uuid'],
                                                  qpcr_target=row['target'])
    if isinstance(panel,WesternBlotPanel):
        from ui.layout_adapters.wb_layout_adapter import wb_export_item_for_scene_bounds
        return wb_export_item_for_scene_bounds(*args,**options)
    if isinstance(panel,FluorescencePanel):
        from ui.layout_adapters.fluorescence_layout_adapter import fluorescence_export_item_for_scene_bounds
        if key.startswith('fluorescence_plot:'):
            row=dict(records(panel))[key]
            options.update(plot_uuid=row['plot_uuid'],plot_type=row.get('plot_type','statistics'))
        return fluorescence_export_item_for_scene_bounds(*args,**options)
    if isinstance(panel,(IHCPanel,BrightfieldPanel)):
        from dataclasses import replace
        from ui.layout_adapters.ihc_layout_adapter import ihc_export_item_for_scene_bounds
        from ui.layout_adapters.brightfield_layout_adapter import brightfield_export_item_for_scene_bounds
        make=ihc_export_item_for_scene_bounds if isinstance(panel,IHCPanel) else brightfield_export_item_for_scene_bounds
        kind,_,uid=key.partition(':')
        info=panel.measurement_by_uuid(uid) if kind=='measurement_overlay' else None
        metric=dict(records(panel)).get(key,{}).get('source_record_id','')
        item=make(panel,kind,*args[2:],measurement=info,metric=metric,**options)
        if kind=='source_image':
            return replace(item,source_record_id=uid,source_record_namespace=panel.source_module+'_image',
                           export_item_id=panel.panel_uuid+':'+key)
        return item
    raise ValueError(key)


def history_key(panel, key):
    return panel.panel_uuid, key


def result_fields(panel,key):
    # Snapshot only fields that the inspector writes, including absence of optional defaults.
    if key=='wb_layout':
        yield panel.data['wb_layout'],('bands','lane_labels','lane_hierarchy','style','result_width_mm',
                                       'display_order','show_kda','show_lanes')
    elif key=='fluorescence_layout':
        yield panel.active_image(),('layout_mode','scale_bar','layout_scale_bars')
    elif key.startswith(('source_image:','measurement_overlay:')):
        for name in ('result_widths','result_scales'):
            yield panel.data.get(name,{}),(key,)
    else:
        row=dict(records(panel))[key]
        yield row,('style','chart_kind')
        if isinstance(panel,FluorescencePanel):
            latest=panel.analysis.get('fluoro_stats_plot',{})
            if latest.get('plot_uuid')==row.get('plot_uuid'):
                yield latest,('style','chart_kind')


def stored_appearance(panel,key):
    return [{k:deepcopy(row[k]) for k in keys if k in row} for row,keys in result_fields(panel,key)]


class ResultWorkspace(QWidget):
    def __init__(self, window):
        super().__init__()
        self.owner = window
        self.editor = self.panel = self.project = None
        self.sessions = {}
        self.last = {}
        self.results = {}
        self.temp = TemporaryDirectory(prefix="sciefig_result_")
        self.key = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)
        sidebar = QWidget()
        sidebar.setFixedWidth(155)
        col = QVBoxLayout(sidebar)
        col.setContentsMargins(6, 10, 4, 6)
        self.title = QLabel()
        col.addWidget(self.title)
        self.list = QListWidget()
        self.list.setObjectName('ResultSyncList')
        self.list.setStyleSheet('QListWidget#ResultSyncList::item:selected {color:#fff3e7;background:#543a2d;border:1px solid #d59365;border-radius:4px;}')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.currentItemChanged.connect(self.select)
        col.addWidget(self.list)
        self.legacy = QLabel()
        self.legacy.setWordWrap(True)
        col.addWidget(self.legacy)
        self.send_all_button=QPushButton()
        self.send_all_button.setMinimumWidth(0)
        self.send_all_button.clicked.connect(self.send_all)
        col.addWidget(self.send_all_button)
        root.addWidget(sidebar)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        root.addWidget(self.empty, 1)

    def active(self):
        return self.owner.canvas_stack.currentWidget() is self

    def clear_editor(self):
        if self.editor:
            self.editor.timer.stop()
            self.editor.hide()
            self.layout().removeWidget(self.editor)
            self.editor.deleteLater()
            self.editor = None

    def enter(self, panel, selected=None):
        self.clear_editor()
        if self.project is not self.owner.project:
            self.sessions.clear()
            self.last.clear()
            self.project = self.owner.project
        self.panel = panel
        if isinstance(panel, QPCRPanel):
            panel.layout_plot_records()
        if isinstance(panel,(IHCPanel,BrightfieldPanel)):
            is_ihc=isinstance(panel,IHCPanel)
            name='ihc' if is_ihc else 'brightfield'
            stats=panel.analysis.get(name+'_statistics',{})
            export={} if is_ihc else panel.analysis.get('brightfield_chart_export',{})
            if stats or export:
                rows=panel.data.setdefault(name+'_layout',{}).setdefault('outputs',[])
                if not any(r.get('export_item_key')=='statistics_chart' and not r.get('instance_uid') for r in rows):
                    rows.insert(0,dict(export_item_key='statistics_chart',enabled=True,
                                       source_record_id=export.get('metric') or stats.get('metric','')))
        self.results = {key:(title,plot) for key,title,plot in charts(panel)}
        if isinstance(panel,(IHCPanel,BrightfieldPanel)):
            name='ihc' if isinstance(panel,IHCPanel) else 'brightfield'
            visuals={}
            for image in panel.images():
                uid=image['uid']
                caption=str(image.get('source_name') or image.get('original_source') or uid)
                visuals['source_image:'+uid]=(L('原图 · ','Original · ')+caption,None)
                matches=[r for r in panel.analysis.get(name+'_measurements',[]) if r.get('image_uid')==uid and r.get('measurement_uuid')]
                for i,row in enumerate(matches,1):
                    visuals['measurement_overlay:'+row['measurement_uuid']]=(L('叠加','Overlay')+f' {i} · '+caption,None)
            self.results={**visuals,**self.results}
        if isinstance(panel,WesternBlotPanel) and panel.data.get('wb_layout',{}).get('bands'):
            self.results={'wb_layout':(L('条带与泳道','Strips and lanes'),None),**self.results}
        if isinstance(panel,FluorescencePanel):
            if panel.active_image():
                self.results={'fluorescence_layout':(L('通道与合并','Channels and merge'),None),**self.results}
            for key,row in records(panel):
                if row.get('plot_type') in ('line_profile','colocalization'):
                    self.results[key]=(row.get('title') or row['plot_type'],None)
        self.title.setText(L('本模块结果','Results') + f'  ·  {len(self.results)}')
        self.empty.setText(L('尚无可编辑的结果，请先完成分析。','Run the analysis to create a result.'))
        self.empty.setVisible(not self.results)
        self.send_all_button.setText(L('全部发往 Composer','Send all to Composer'))
        self.send_all_button.setEnabled(bool(self.results))
        self.legacy.setText(L('原有自由标注保存在工程中。请在 Composer 继续组版。',
                              'Legacy annotations remain in the project. Arrange figures in Composer.'))
        self.legacy.setVisible(any(isinstance(v,dict) and any(v.get(k) for k in
            ('annotations','shapes','texts','free_annotations')) for v in panel.data.values()))
        chosen = selected or self.last.get(panel.panel_uuid)
        with QSignalBlocker(self.list):
            self.list.clear()
            for i,(key,(title,_)) in enumerate(self.results.items(),1):
                item = QListWidgetItem(f'{i:02}   {title}', self.list)
                item.setToolTip(title)
                item.setData(Qt.ItemDataRole.UserRole,key)
        self.owner.canvas_stack.setCurrentWidget(self)
        self.owner.v9_shell.set_right_panel_available(False)
        self.owner.v9_shell.show_result_navigation()
        self.owner.chart_kind_controls.hide()
        if self.results:
            self.list.setCurrentRow(list(self.results).index(chosen) if chosen in self.results else 0)
        self.owner.workflow_ui.schedule_sync()

    def select(self,item,previous):
        if not item:
            return
        self.clear_editor()
        self.empty.hide()
        try:
            self.open_result(item)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            self.empty.setText(L('无法读取结果，请核对来源。','Check the source of this result.')+' '+str(exc))
            self.empty.show()

    def open_result(self,item):
        key = item.data(Qt.ItemDataRole.UserRole)
        self.key = self.last[self.panel.panel_uuid] = key
        title, plot = self.results[key]
        targets = []
        for panel in self.project.panels:
            for other,name,_ in charts(panel):
                if panel is not self.panel or other != key:
                    targets.append((f'{panel.source_module} · {panel.panel_id} · {name}',panel,other))
        renderer = None
        if plot is None:
            from ui.widgets.source_visual import Visual
            renderer=Visual(self.owner,self.panel,result_item(self.panel,key,85,65),Path(self.temp.name),85)
            draft=renderer.initial()
            targets=[]
        else:
            draft = layout_chart_target(self.panel,key)['payload']
        caption = f'{self.panel.source_module} · {self.panel.panel_id} · {title}'
        editor = ResultEditor(self,caption,draft,renderer,targets,studio=self)
        self.editor = editor
        token = history_key(self.panel,key)
        signature = sha256_json(draft)
        if token in self.sessions and signature == self.sessions[token][0]:
            _,editor.history,editor.future = self.sessions[token]
            editor._sync_history_buttons()
        self.layout().addWidget(editor,1)
        editor.show()

    def history_record(self,state):
        return state,stored_appearance(self.panel,self.key)

    def store(self,editor,restore=None):
        if editor is not self.editor or self.project is not self.owner.project:
            return
        if restore is not None:
            for (row,keys),saved in zip(result_fields(self.panel,self.key),restore):
                for key in keys:
                    if key in saved:row[key]=deepcopy(saved[key])
                    else:row.pop(key,None)
            if self.key.startswith(('source_image:','measurement_overlay:')):
                for name,saved in zip(('result_widths','result_scales'),restore):
                    if saved:self.panel.data.setdefault(name,{}).update(deepcopy(saved))
                    elif not self.panel.data.get(name):self.panel.data.pop(name,None)
        elif editor.render_source:
            editor.render_source.apply(self.panel,editor.state)
        else:
            row=dict(records(self.panel)).get(self.key)
            if row is None:return
            apply_visual(editor.state,editor.state['style'])
            update(self.panel,row,editor.state)
        state=editor.render_source.initial() if editor.render_source else layout_chart_target(self.panel,self.key)['payload']
        self.sessions[history_key(self.panel,self.key)]=(sha256_json(state),editor.history,editor.future)

    def sync_selected(self,indices):
        changes=[]
        for i in indices:
            _,panel,key=self.editor.targets[i]
            plot=layout_chart_target(panel,key)['payload']
            before={k:deepcopy(plot[k]) for k in ('style','chart_kind')}
            token=history_key(panel,key)
            old=self.sessions.get(token)
            history=old[1] if old and old[0]==sha256_json(plot) else []
            apply_visual(plot,visual(self.editor.state['style']))
            if before['style']!=plot['style']:
                changes.append((panel,key,plot,history[-59:]+[(before,stored_appearance(panel,key))]))
        for panel,key,plot,history in changes:
            update(panel,dict(records(panel))[key],plot)
            self.sessions[history_key(panel,key)]=(sha256_json(layout_chart_target(panel,key)['payload']),history,[])
        self.owner.statusBar().showMessage(L(f'已更新 {len(changes)} 张图的外观。',f'Updated {len(changes)} charts.'),3500)

    def export(self):
        if not self.editor or not self.editor.render():
            return
        path,kind=QFileDialog.getSaveFileName(self,L('导出当前结果','Export current result'),'result.svg',
                                             'SVG (*.svg);;PDF (*.pdf);;PNG (*.png)')
        if not path:return
        path=Path(path)
        if path.suffix.lower() not in ('.pdf','.png','.svg'):
            path=path.with_suffix('.'+kind[:3].lower())
        return self.export_to(path)

    def export_to(self,path):
        if not self.editor or not self.editor.render():return
        try:
            data=self.editor.svg
            if path.suffix.lower()!='.svg':
                import pymupdf
                with pymupdf.open(stream=data,filetype='svg') as doc:
                    with pymupdf.open(stream=doc.convert_to_pdf(),filetype='pdf') as pdf:
                        data=pdf.tobytes() if path.suffix.lower()=='.pdf' else pdf[0].get_pixmap(dpi=600).tobytes('png')
            if path.suffix.lower() in ('.tif','.tiff'):
                from io import BytesIO
                from PIL import Image
                with Image.open(BytesIO(data)) as raster, BytesIO() as output:
                    raster.save(output,format='TIFF',dpi=(600,600),compression='tiff_lzw')
                    data=output.getvalue()
            write_result(path,data)
            self.owner.statusBar().showMessage(str(path),4000)
            return path
        except (ValueError,RuntimeError,OSError) as exc:
            QMessageBox.warning(self,L('导出失败','Export failed'),str(exc))

    def default_name(self):
        from ui.composer_assets import origin
        return origin(self.panel)+' · '+self.results[self.key][0]

    def send_all(self):
        current=self.list.currentRow()
        name=self.editor.asset_name.text() if self.editor else ''
        failed=[]
        try:
            for index, (key,(title,_)) in enumerate(self.results.items()):
                self.list.setCurrentRow(index)
                if self.editor and index==current:self.editor.asset_name.setText(name)
                if not self.send(batch=True):failed.append(title)
        finally:
            self.list.setCurrentRow(current)
            if self.editor:self.editor.asset_name.setText(name)
            self.owner.refresh_composer_panel_list()
        if failed:
            QMessageBox.warning(self,'Composer',L('未发送以下结果','Unable to send')+'\n'+'\n'.join(failed))

    def send(self,checked=False,*,batch=False):
        if not self.editor or not self.editor.render():return
        try:
            dest=self.owner._generated_asset_dir()/'layout_results'
            dest.mkdir(parents=True,exist_ok=True)
            path=dest/(uuid4().hex+'.svg')
            size=self.editor.preview.renderer().viewBoxF()
            width=self.editor.state.get('width_mm',85)
            item=result_item(self.panel,self.key,width,width*size.height()/size.width(),path)
            write_result(path,self.editor.svg)
            # Reuse the exact source record, including projects saved before result_key existed.
            previous=None
            if batch:
                # A send never silently revises material already used by an existing figure.
                from ui.composer_assets import used_assets
                placed = used_assets(self.project)
                previous=next((x for x in self.project.panels if isinstance(x,ExternalImagePanel)
                               and x.panel_uuid not in placed
                               and x.data.get('source_panel_uuid')==self.panel.panel_uuid
                               and not x.data.get('layout_parent') and x.data.get('single_result')
                               and x.data.get('export_item_key')==item.export_item_key
                               and x.data.get('source_record_id','')==item.source_record_id),None)
            asset=ExternalImagePanel(panel_id=self.default_name())
            asset.import_image(path)
            asset.data.update(item.to_external_image_metadata())
            from ui.layout_adapters.chart_adapter import result_context_hash
            asset.data.update(single_result=True,source_context_hash=result_context_hash(self.panel,item))
            asset.data.update(result_key=self.key,composer_name=self.editor.asset_name.text().strip() or self.default_name())
            if self.results.get(self.key, ('',None))[1]:
                # Store the actual computed statistical payload rather than recovering numbers from the SVG.
                from core.chart_payload import attach_plot_payload
                attach_plot_payload(asset, self.editor.result)
            if previous:
                asset.data['composer_name']=previous.data.get('composer_name') or asset.data['composer_name']
                previous.data.update(asset.data)
                previous.raw_source_path=path
                self.project.touch()
                asset=previous
            else:
                self.project.add_panel(asset)
            if not batch:self.owner.refresh_composer_panel_list()
            self.owner.statusBar().showMessage(L('已发送到 Composer 素材库。','Sent to the Composer shelf.'),4000)
            return asset
        except (ValueError,RuntimeError,OSError,KeyError) as exc:
            QMessageBox.warning(self,L('发送失败','Could not send to Composer'),str(exc))


def write_result(path,data):
    f=QSaveFile(str(path))
    if not f.open(QIODevice.OpenModeFlag.WriteOnly) or f.write(data)!=len(data) or not f.commit():
        raise OSError(f.errorString())
