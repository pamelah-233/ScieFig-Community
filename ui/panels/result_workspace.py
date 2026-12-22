# Single-result workflow. Composer opens the same inspector on a private draft.
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from collections import Counter

from PyQt6.QtCore import Qt, QSignalBlocker, QSaveFile, QIODevice, QItemSelectionModel
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem,
                             QLabel, QLineEdit, QPushButton, QToolButton, QFileDialog, QMessageBox, QSizePolicy)
from core.models import ExternalImagePanel, QPCRPanel, WesternBlotPanel, FluorescencePanel, IHCPanel, BrightfieldPanel
from core.plotting.layout_result import apply_visual, visual, chart_canvas_mm
from core.utils.hashing import sha256_json
# Lightweight UI translation
from ui.labels import label as L

from ui.controllers.result_editor import records, update
from ui.layout_adapters.chart_adapter import layout_chart_target
from ui.widgets.result_editor import ResultEditor


def assay_display(key,fallback):
    token=key.partition('_')[0]
    return {'cck8':'CCK-8','scratch':L('划痕','Scratch'),'transwell':'Transwell'}.get(token,fallback)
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
    if isinstance(panel,IHCPanel) and key.startswith(('scratch_plot:','transwell_plot:','scratch_overlay:','transwell_overlay:')):
        from core.layout_export_items import LayoutExportItem,EXPORT_ITEM_INDIVIDUAL_PLOT,EXPORT_ITEM_OVERLAY
        from ui.layout_adapters.chart_adapter import export_item_with_plot_payload
        token,uid=key.split(':',1)
        is_plot=token.endswith('_plot')
        module=token.partition('_')[0]
        item=LayoutExportItem(export_item_id=f'{panel.panel_uuid}:{key}',export_item_type=EXPORT_ITEM_INDIVIDUAL_PLOT if is_plot else EXPORT_ITEM_OVERLAY,
            source_module=module,source_panel_uuid=panel.panel_uuid,export_item_key=key if is_plot else token,
            source_dpi=600,preferred_width_mm=width,preferred_height_mm=height,source_record_id=uid,
            source_record_namespace=token,image_path=str(path),source_format='SVG')
        return export_item_with_plot_payload(panel,item)
    if isinstance(panel,QPCRPanel) and key.startswith('cck8_plot:'):
        from core.layout_export_items import LayoutExportItem,EXPORT_ITEM_INDIVIDUAL_PLOT
        from ui.layout_adapters.chart_adapter import export_item_with_plot_payload
        uid=key.split(':',1)[1]
        item=LayoutExportItem(export_item_id=f'{panel.panel_uuid}:{key}',export_item_type=EXPORT_ITEM_INDIVIDUAL_PLOT,
            source_module='cck8',source_panel_uuid=panel.panel_uuid,export_item_key=key,source_dpi=600,
            preferred_width_mm=width,preferred_height_mm=height,source_record_id=uid,
            source_record_namespace='cck8_worksheet_plot',image_path=str(path),source_format='SVG')
        return export_item_with_plot_payload(panel,item)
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
        yield panel.active_image(),('layout_mode','layout_direction','channels','scale_bar','layout_scale_bars')
    elif key.startswith(('source_image:','measurement_overlay:','scratch_overlay:','transwell_overlay:')):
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
        self.results_sidebar = QWidget()
        self.results_sidebar.setObjectName('ModuleResultsSidebar')
        sidebar_layout = QVBoxLayout(self.results_sidebar)
        sidebar_layout.setContentsMargins(8, 10, 6, 8)
        sidebar_layout.setSpacing(6)
        header = QWidget()
        header.setFixedHeight(26)
        self._sidebar_header_layout = QHBoxLayout(header)
        self._sidebar_header_layout.setContentsMargins(2, 0, 0, 0)
        self._sidebar_header_layout.setSpacing(4)
        self.title = QLabel()
        self.title.setObjectName('ModuleResultsTitle')
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._sidebar_header_layout.addWidget(self.title, 1)
        self.results_sidebar_toggle = QToolButton()
        self.results_sidebar_toggle.setObjectName('ModuleResultsToggle')
        self.results_sidebar_toggle.setFixedSize(26, 26)
        self.results_sidebar_toggle.setAutoRaise(True)
        self.results_sidebar_toggle.setCheckable(True)
        self.results_sidebar_toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.results_sidebar_toggle.toggled.connect(self._set_results_sidebar_collapsed)
        self._sidebar_header_layout.addWidget(self.results_sidebar_toggle)
        sidebar_layout.addWidget(header)
        self.results_sidebar_body = QWidget()
        col = QVBoxLayout(self.results_sidebar_body)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self.results_search = QLineEdit()
        self.results_search.setObjectName('ModuleResultsSearch')
        self.results_search.setClearButtonEnabled(True)
        self.results_search.setPlaceholderText(L('筛选结果…', 'Filter results…'))
        self.results_search.textChanged.connect(self._filter_results_list)
        col.addWidget(self.results_search)
        sidebar_layout.addWidget(self.results_sidebar_body, 1)
        sidebar_layout.addStretch(0)
        self._set_results_sidebar_collapsed(False)
        self.list = QListWidget()
        self.list.setObjectName('ResultSyncList')
        self.list.setStyleSheet('QListWidget#ResultSyncList::item:selected {color:#fff3e7;background:#543a2d;border:1px solid #d59365;border-radius:4px;}')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.currentItemChanged.connect(self.select)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self._selection_actions)
        col.addWidget(self.list)
        self.legacy = QLabel()
        self.legacy.setWordWrap(True)
        col.addWidget(self.legacy)
        self.send_all_button=QPushButton()
        self.send_all_button.setMinimumWidth(0)
        self.send_all_button.clicked.connect(self.send_all)
        col.addWidget(self.send_all_button)
        self.send_selected_button=QPushButton(L('发送所选到素材库','Send selected'))
        self.send_selected_button.clicked.connect(self.send_selected)
        col.addWidget(self.send_selected_button)
        self.direct_figure_button=QPushButton(L('直接组图','Build Figure'))
        self.direct_figure_button.setObjectName('ResultBuildFigure')
        self.direct_figure_button.clicked.connect(self.direct_figure)
        col.addWidget(self.direct_figure_button)
        self._selection_actions()
        root.addWidget(self.results_sidebar)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        root.addWidget(self.empty, 1)

    def _filter_results_list(self, query: str) -> None:
        needle = str(query or '').strip().casefold()
        previous = self.list.currentItem()
        with QSignalBlocker(self.list):
            for idx in range(self.list.count()):
                item = self.list.item(idx)
                if item is None:
                    continue
                hidden = bool(needle) and needle not in item.text().casefold()
                item.setHidden(hidden)
                if hidden and item.isSelected():
                    item.setSelected(False)
        if previous is None or previous.isHidden():
            visible = [self.list.item(i) for i in range(self.list.count())
                       if not self.list.item(i).isHidden()]
            if visible:
                selected = next((item for item in visible if item.isSelected()), None)
                if selected is not None:
                    self.list.setCurrentItem(selected, QItemSelectionModel.SelectionFlag.NoUpdate)
                else:
                    self.list.setCurrentItem(visible[0], QItemSelectionModel.SelectionFlag.ClearAndSelect)
            else:
                with QSignalBlocker(self.list):
                    self.list.setCurrentItem(None)
                self.clear_editor()
                self.empty.setText(L('没有匹配的结果。','No matching results.'))
                self.empty.show()
        # Qt can reselect its old current index while invalidating it. Clear
        # hidden selections again after rehoming/clearing the editor.
        with QSignalBlocker(self.list):
            for item in self.list.selectedItems():
                if item.isHidden():
                    item.setSelected(False)
            if not any(not self.list.item(i).isHidden() for i in range(self.list.count())):
                self.list.clearSelection()
        self._selection_actions()

    def _step_result(self, delta: int) -> None:
        count = self.list.count()
        if count <= 1:
            return
        cur = self.list.currentRow()
        start = 0 if cur < 0 else cur
        for step in range(1, count + 1):
            nxt = (start + delta * step) % count
            item = self.list.item(nxt)
            if item is not None and not item.isHidden():
                self.list.setCurrentRow(nxt)
                return

    def _collapsed_pill_text(self) -> str:
        total = len(self.results) if self.results else self.list.count()
        sel = sum(not item.isHidden() for item in self.list.selectedItems()) if hasattr(self, 'list') else 0
        if sel > 1:
            return L(f'≡ 结果 {total} · 已选 {sel}', f'≡ Results {total} · {sel} sel')
        return L(f'≡ 结果 {total}', f'≡ Results {total}')

    def _dock_toggle_to_sidebar(self) -> None:
        toggle = self.results_sidebar_toggle
        if toggle.parent() is not self.results_sidebar and hasattr(self, '_sidebar_header_layout'):
            if self.editor is not None and hasattr(self.editor, '_results_pill_slot'):
                self.editor._results_pill_slot.removeWidget(toggle)
            self._sidebar_header_layout.addWidget(toggle)
        toggle.setProperty('collapsedPill', False)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        toggle.setText('')
        toggle.setArrowType(Qt.ArrowType.LeftArrow)
        toggle.setFixedSize(26, 26)
        toggle.setAutoRaise(True)
        toggle.show()
        toggle.style().unpolish(toggle)
        toggle.style().polish(toggle)

    def _sync_results_sidebar_toggle_host(self) -> None:
        collapsed = self.results_sidebar_toggle.isChecked()
        toggle = self.results_sidebar_toggle
        if not collapsed:
            self._dock_toggle_to_sidebar()
            if self.editor is not None and hasattr(self.editor, 'set_results_pill_visible'):
                self.editor.set_results_pill_visible(False)
            return
        toggle.setProperty('collapsedPill', True)
        toggle.setArrowType(Qt.ArrowType.NoArrow)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        toggle.setText(self._collapsed_pill_text())
        toggle.setAutoRaise(False)
        toggle.setMinimumSize(0, 24)
        toggle.setMaximumSize(16777215, 24)
        toggle.adjustSize()
        if self.editor is not None and hasattr(self.editor, '_results_pill_slot'):
            self._sidebar_header_layout.removeWidget(toggle)
            self.editor._results_pill_slot.insertWidget(0, toggle)
            self.editor.set_results_pill_visible(True)
            toggle.show()
        else:
            self._sidebar_header_layout.removeWidget(toggle)
            toggle.setParent(self)
            toggle.move(10, 10)
            toggle.show()
            toggle.raise_()
        toggle.style().unpolish(toggle)
        toggle.style().polish(toggle)

    def _set_results_sidebar_collapsed(self, collapsed):
        self.results_sidebar.setFixedWidth(0 if collapsed else 184)
        self.results_sidebar.setVisible(not collapsed)
        self.title.setVisible(not collapsed)
        self.results_sidebar_body.setVisible(not collapsed)
        toggle = self.results_sidebar_toggle
        text = (L('展开本模块结果', 'Show module results') if collapsed
                else L('收起本模块结果', 'Hide module results'))
        toggle.setToolTip(text)
        toggle.setAccessibleName(text)
        self._sync_results_sidebar_toggle_host()

    def assay_scope_summary(self, panel, key: str) -> tuple[str, str] | None:
        if not isinstance(panel, IHCPanel) or not isinstance(key, str):
            return None
        task = 'transwell' if key.startswith('transwell_') else ('scratch' if key.startswith('scratch_') else None)
        if not task:
            return None
        # different project with the same panel UUID. Count only plotted values.
        from core.analysis.assay_field_layout import METRICS, assay_scope_counts
        default_metric = METRICS[task][0][0]
        metric = key.partition(":")[2] if key.startswith(task + "_plot:") else default_metric
        counts = assay_scope_counts(panel, task, metric)
        if counts is None:
            return None
        current, total = counts
        if not total or current >= total:
            return None
        badge = L(f'本次 {current} / 累计有效 {total}', f'Run {current} / Valid {total}')
        detail = L(
            f'数据范围：本次有效 {current} 视野，历史保留 {total-current} 视野，累计有效 {total} 视野（含 0 值，不合并为重复）。',
            f'Scope: {current} valid fields from latest run, {total-current} retained from earlier runs; {total} valid total (including zeros; fields are not pooled).',
        )
        return badge, detail

    def _selection_actions(self):
        if not hasattr(self,'direct_figure_button'):
            return
        n=sum(not item.isHidden() for item in self.list.selectedItems())
        self.send_selected_button.setVisible(n>1)
        if n > 1:
            self.send_selected_button.setText(L(f'发送所选 ({n})', f'Send selected ({n})'))
        self.direct_figure_button.setEnabled(bool(n))
        self.direct_figure_button.setProperty('composerPrimary',n>1)
        if self.results_sidebar_toggle.isChecked():
            self.results_sidebar_toggle.setText(self._collapsed_pill_text())
            self.results_sidebar_toggle.adjustSize()

    def _selected_rows(self):
        rows=sorted(self.list.row(item) for item in self.list.selectedItems() if not item.isHidden())
        return rows or ([self.list.currentRow()] if self.list.currentRow()>=0 else [])

    def active(self):
        return self.owner.canvas_stack.currentWidget() is self

    def hideEvent(self,event):
        if getattr(self.owner,'v9_shell',None):self.owner.v9_shell.bind_layout_style(None)
        super().hideEvent(event)

    def clear_editor(self):
        if self.editor:
            self._dock_toggle_to_sidebar()
            self.owner.v9_shell.bind_layout_style(None)
            self.editor.timer.stop()
            self.editor.hide()
            self.layout().removeWidget(self.editor)
            self.editor.deleteLater()
            self.editor = None
            if self.results_sidebar_toggle.isChecked():
                self._sync_results_sidebar_toggle_host()
            self.owner._sync_preset_status()

    def enter(self, panel, selected=None,*,result_family=None):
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
        from core.analysis.assay_field_layout import METRICS,assay_task,enable_layout
        task=assay_task(panel) if isinstance(panel,IHCPanel) else None
        if task:enable_layout(panel,task)
        self.results = {key:(title,plot) for key,title,plot in charts(panel)
                        if (not isinstance(panel,QPCRPanel) or
                            ((key.startswith('cck8_plot:'))==(result_family=='cck8')))
                        and (not isinstance(panel,IHCPanel) or
                             (key.startswith(task+'_plot:') if task else key=='statistics_chart'))}
        if task:
            for metric,en,zh in METRICS[task]:
                key=f'{task}_plot:{metric}'
                if key in self.results:self.results[key]=(L(zh,en),self.results[key][1])
        if isinstance(panel,(IHCPanel,BrightfieldPanel)):
            name='ihc' if isinstance(panel,IHCPanel) else 'brightfield'
            visuals={}
            from core.analysis.assay_field_layout import panel_field_categories
            images = list(panel.images())
            field_captions = panel_field_categories(panel) if task else {}
            raw_captions=[Path(str(im.get('source_name') or im.get('original_source') or im['uid'])).name for im in images]
            cap_counts=Counter(raw_captions)
            cap_seen=Counter()
            for image, base_caption in zip(images, raw_captions):
                uid=image['uid']
                cap_seen[base_caption]+=1
                caption = field_captions.get(f"@field:{uid}")
                if caption is None:
                    caption=f'{base_caption} #{cap_seen[base_caption]}' if cap_counts[base_caption]>1 else base_caption
                visuals['source_image:'+uid]=(L('原图 · ','Original · ')+caption,None)
                if task:
                    result=panel.analysis.get(task+'_measurements',{}).get(uid)
                    if result and (task=='transwell' or result.get('status')=='measured'):
                        visuals[task+'_overlay:'+uid]=(L('标注图 · ','Overlay · ')+caption,None)
                    continue
                matches=[r for r in panel.analysis.get(name+'_measurements',[]) if r.get('image_uid')==uid and r.get('measurement_uuid')]
                for i,row in enumerate(matches,1):
                    visuals['measurement_overlay:'+row['measurement_uuid']]=(L('叠加','Overlay')+f' {i} · '+caption,None)
            for key,(title,plot) in tuple(self.results.items()):
                if key=='statistics_chart' and plot:
                    from core.plotting.layout_result import groups
                    actual=groups(plot)
                    if len(actual)>1:
                        self.results[key]=(L('跨组统计 · ','Across groups · ')+', '.join(actual),plot)
            self.results={**visuals,**self.results}
        if isinstance(panel,WesternBlotPanel) and panel.data.get('wb_layout',{}).get('bands'):
            self.results={'wb_layout':(L('条带与泳道','Strips and lanes'),None),**self.results}
        if isinstance(panel,FluorescencePanel):
            if panel.active_image():
                self.results={'fluorescence_layout':(L('通道与合并','Channels and merge'),None),**self.results}
            for key,row in records(panel):
                if row.get('plot_type') in ('line_profile','colocalization'):
                    self.results[key]=(row.get('title') or row['plot_type'],None)
        self.results_search.setPlaceholderText(L('筛选结果…', 'Filter results…'))
        with QSignalBlocker(self.results_search):
            self.results_search.clear()
        self.title.setText(L('本模块结果','Results') + f'  ·  {len(self.results)}')
        self._set_results_sidebar_collapsed(self.results_sidebar_toggle.isChecked())
        self.empty.setText(L('尚无可编辑的结果，请先完成分析。','Run the analysis to create a result.'))
        self.empty.setVisible(not self.results)
        self.send_all_button.setText(L('全部发送到素材库','Send all to shelf'))
        self.send_all_button.setToolTip(L('全部发送到 Composer 素材库','Send all to Composer shelf'))
        self.send_selected_button.setToolTip(L('发送所选到 Composer 素材库','Send selected to Composer shelf'))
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
        if result_family != 'cck8':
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
                    module = assay_display(other,panel.source_module)
                    targets.append((f'{module} · {panel.panel_id} · {name}',panel,other))
        renderer = None
        if plot is None:
            from ui.widgets.source_visual import Visual
            renderer=Visual(self.owner,self.panel,result_item(self.panel,key,85,65),Path(self.temp.name),85)
            draft=renderer.initial()
            targets=[]
        else:
            draft = layout_chart_target(self.panel,key)['payload']
        module = assay_display(key,self.panel.source_module)
        caption = f'{module} · {self.panel.panel_id} · {title}'
        editor = ResultEditor(self,caption,draft,renderer,targets,studio=self)
        self.editor = editor
        token = history_key(self.panel,key)
        signature = sha256_json(draft)
        if token in self.sessions and signature == self.sessions[token][0]:
            _,editor.history,editor.future = self.sessions[token]
            editor._sync_history_buttons()
        self.layout().addWidget(editor,1)
        editor.show()
        self._sync_results_sidebar_toggle_host()
        scope_info = self.assay_scope_summary(self.panel, key)
        if scope_info and hasattr(editor, 'set_mixed_scope_notice'):
            editor.set_mixed_scope_notice(*scope_info)
        self.owner.v9_shell.bind_layout_style(editor if renderer is None else None)
        self.owner._sync_preset_status()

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
            if self.key.startswith(('source_image:','measurement_overlay:','scratch_overlay:','transwell_overlay:')):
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
        self.owner._sync_preset_status()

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
                                             'SVG (*.svg);;PDF (*.pdf);;PNG (*.png);;TIFF (*.tiff)')
        if not path:return
        path=Path(path)
        if path.suffix.lower() not in ('.pdf','.png','.svg','.tif','.tiff'):
            path=path.with_suffix('.tiff' if kind.startswith('TIFF') else '.'+kind[:3].lower())
        return self.export_to(path)

    def export_to(self,path,*,dpi=600):
        if not self.editor or not self.editor.render():return
        try:
            data=self.editor.svg
            if path.suffix.lower()!='.svg':
                import pymupdf
                with pymupdf.open(stream=data,filetype='svg') as doc:
                    with pymupdf.open(stream=doc.convert_to_pdf(),filetype='pdf') as pdf:
                        data=pdf.tobytes() if path.suffix.lower()=='.pdf' else pdf[0].get_pixmap(dpi=dpi).tobytes('png')
            if path.suffix.lower() in ('.tif','.tiff'):
                from io import BytesIO
                from PIL import Image
                with Image.open(BytesIO(data)) as raster, BytesIO() as output:
                    raster.save(output,format='TIFF',dpi=(dpi,dpi),compression='tiff_lzw')
                    data=output.getvalue()
            write_result(path,data)
            self.owner.statusBar().showMessage(str(path),4000)
            return path
        except (ValueError,RuntimeError,OSError) as exc:
            QMessageBox.warning(self,L('导出失败','Export failed'),str(exc))

    def default_name(self):
        from ui.composer_assets import origin
        module = assay_display(self.key,origin(self.panel))
        return module+' · '+self.results[self.key][0]

    def _visit_rows(self,indices,action):
        current=self.list.currentRow()
        name=self.editor.asset_name.text() if self.editor else ''
        try:
            for index in indices:
                self.list.setCurrentRow(index,QItemSelectionModel.SelectionFlag.NoUpdate)
                if self.editor and index==current:
                    self.editor.asset_name.setText(name)
                action()
        finally:
            self.list.setCurrentRow(current,QItemSelectionModel.SelectionFlag.NoUpdate)
            if self.editor:
                self.editor.asset_name.setText(name)

    def send_selected(self):
        self._send_batch(self._selected_rows())

    def send_all(self):
        self._send_batch(range(self.list.count()))

    def _send_batch(self,indices):
        from ui.controllers.composer_intake import show_shelf_feedback,activate_batch_checks
        counts=Counter()
        assets=[]
        def send_item():
            outcome,asset=self._send_current()
            counts[outcome]+=1
            if asset:
                assets.append(asset)
        self._visit_rows(indices,send_item)
        self.owner.refresh_composer_panel_list()
        show_shelf_feedback(self.owner,counts,assets[-1] if assets else None)
        activate_batch_checks(self.owner,[p.panel_uuid for p in assets])

    def direct_figure(self):
        from ui.controllers.composer_intake import match_shelf
        from ui.layout_adapters.chart_adapter import result_context_hash
        module=self.owner.active_module
        assets=[]
        created=[]
        def take():
            descriptor=self._descriptor()
            result,asset=match_shelf(self.project,descriptor)
            if result=='unverified' or descriptor is None:
                raise ValueError(L('有结果来源无法唯一核对。未新建 Figure。','A result source is ambiguous. No Figure was added.'))
            same_context=asset and result_context_hash(self.panel,descriptor)==asset.data.get('source_context_hash')
            if not same_context:
                asset=self._materialize()
                if asset is None:
                    raise ValueError(L('有结果无法生成。未新建 Figure。','A result could not be rendered. No Figure was added.'))
                # A direct-group snapshot must not change or duplicate an existing shelf entry.
                if result=='existing':
                    asset.data['placement_only']=True
                created.append(asset)
            assets.append(asset)
        self_project=self.project
        placed=False
        try:
            self._visit_rows(self._selected_rows(),take)
            if not assets:
                return False
            wk=self.owner.composer_workspace
            for asset in created:
                self_project.add_panel(asset)
            self.owner.set_module('composer')
            from ui.controllers.composer_intake import build_figure_compat
            placed=build_figure_compat(wk,[p.panel_uuid for p in assets])
            if not placed:
                self.owner.set_module(module)
                raise ValueError(L('图组放不进当前页面尺寸。未新建 Figure。','These results do not fit the page. No Figure was added.'))
            wk.refresh_assets()
            return True
        except (ValueError,KeyError,RuntimeError,OSError,TypeError) as exc:
            self.owner.statusBar().showMessage(str(exc),6500)
            return False
        finally:
            if not placed:
                for asset in created:
                    if self_project.get_panel(asset.panel_uuid) is asset:
                        self_project.panels.remove(asset)
                    Path(asset.data['image_path']).unlink(missing_ok=True)

    def _descriptor(self):
        if not self.editor or self.project is not self.owner.project:
            return None
        return result_item(self.panel,self.key,85,60)

    def _materialize(self):
        if not self.editor or not self.editor.render():
            return None
        from ui.layout_adapters.chart_adapter import result_context_hash
        dest=self.owner._generated_asset_dir()/'layout_results'
        dest.mkdir(parents=True,exist_ok=True)
        path=dest/(uuid4().hex+'.svg')
        size=self.editor.preview.renderer().viewBoxF()
        dims=chart_canvas_mm(self.editor.state.get('style',{})) if not self.editor.render_source else None
        width=dims[0] if dims else self.editor.state.get('width_mm',85)
        if min(size.width(),size.height())<=0:
            raise ValueError(L('结果没有有效尺寸。','The result has no usable dimensions.'))
        item=result_item(self.panel,self.key,width,width*size.height()/size.width(),path)
        write_result(path,self.editor.svg)
        asset=ExternalImagePanel(panel_id=self.default_name())
        asset.import_image(path)
        asset.data.update(item.to_external_image_metadata())
        asset.data.update(single_result=True,source_context_hash=result_context_hash(self.panel,item))
        asset.data.update(result_key=self.key,composer_name=self.editor.asset_name.text().strip() or self.default_name())
        if self.results.get(self.key, ('',None))[1]:
            from core.chart_payload import attach_plot_payload
            attach_plot_payload(asset,self.editor.result)
        return asset

    def _send_current(self):
        from ui.controllers.composer_intake import match_shelf
        try:
            descriptor=self._descriptor()
            if descriptor is None:
                return 'failed',None
            result,asset=match_shelf(self.project,descriptor)
            if result!='added':
                return result,asset
            asset=self._materialize()
            if asset is None:
                return 'failed',None
            self.project.add_panel(asset)
            return 'added',asset
        except (ValueError,RuntimeError,OSError,KeyError,TypeError) as error:
            self.owner.statusBar().showMessage(str(error),4000)
            return 'failed',None

    def send(self,checked=False,*,batch=False):
        from ui.controllers.composer_intake import show_shelf_feedback
        result,asset=self._send_current()
        if not batch:
            if result=='added':
                self.owner.refresh_composer_panel_list()
            show_shelf_feedback(self.owner,{result:1},asset)
        return asset

    def choose_update(self):
        from PyQt6.QtWidgets import QMenu
        from ui.controllers.composer_intake import find_targets,update_placement,show_placement_feedback
        try:
            descriptor=self._descriptor()
            targets=find_targets(self.project,descriptor) if descriptor else []
            if not targets:
                self.owner.statusBar().showMessage(L('没有可唯一核对的画布位置，未更新。',
                                                     'No uniquely verified placement. Nothing was updated.'),6000)
                return
            menu=QMenu(self)
            by_action={}
            for location in targets:
                title=L('更新 ','Update ')+location.caption
                asset=self.project.get_panel(location.expected_asset_uid)
                from PyQt6.QtGui import QIcon
                pixmap=self.owner.composer_canvas.panel_thumbnail(asset)
                action=menu.addAction(QIcon(pixmap),title) if pixmap and not pixmap.isNull() else menu.addAction(title)
                by_action[action]=location
            button=self.editor.placement_update_button
            result=menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
            if result is not None:
                fresh=self._materialize()
                if fresh:
                    try:
                        if update_placement(self.owner,by_action[result],fresh):
                            show_placement_feedback(self.owner,by_action[result])
                    finally:
                        if self.project.get_panel(fresh.panel_uuid) is None:
                            Path(fresh.data['image_path']).unlink(missing_ok=True)
        except (OSError,RuntimeError,ValueError,TypeError,KeyError,IndexError) as error:
            self.owner.statusBar().showMessage(str(error),6500)


def write_result(path,data):
    f=QSaveFile(str(path))
    if not f.open(QIODevice.OpenModeFlag.WriteOnly) or f.write(data)!=len(data) or not f.commit():
        raise OSError(f.errorString())

