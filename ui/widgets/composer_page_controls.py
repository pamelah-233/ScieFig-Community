# 1.3.0 PyQt6 compatibility and Figure editing
# Native Composer inspector and edit-only viewport controls.
from copy import deepcopy
import re
from PyQt6.QtCore import QEvent, QPointF, Qt, QSize, QObject
from PyQt6.QtGui import QIcon, QPixmap, QColor, QPainter
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QPushButton, QSizePolicy, QSpinBox, QStackedWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QVBoxLayout, QWidget)
from core import composer_page as page
from core.composer_labels import label_defaults, label_for_reference
from ui.labels import label as L
from ui.controllers.composer_page_controller import PageCommands
from ui.widgets.composer_export_inspection import panel_typography


# Auto-height stacked container so inactive tall tabs never leave dead space
class _FitStackedWidget(QStackedWidget):
    def sizeHint(self):
        cur = self.currentWidget()
        return cur.sizeHint() if cur is not None else super().sizeHint()

    def minimumSizeHint(self):
        cur = self.currentWidget()
        return cur.minimumSizeHint() if cur is not None else super().minimumSizeHint()



class PageControls(QObject):
    def __init__(self,host,layout):
        super().__init__(host)
        self.h=host
        self.cmd=PageCommands(host.controller)
        self.canvas=host.canvas
        self.canvas.view.page_marquee=True
        self.v=host.viewport
        self.key=self.uid=self.drag=None
        self.row_source=self.grid_source=None
        self.numbering=False
        self.steps=[]
        self.bars=[]
        self.suggestions=[]
        self.fields={}
        self.options={}
        card,body=host._section('整页排版', 'Figure layout', first=True)
        # Reuse figure layout card for spacing and shortcuts.
        self.layout_card=card
        self.layout_body=body
        layout.addWidget(card)
        
        # Segmented tab strip + auto-fitting stacked layout for 4 page modes
        tab_bar = QFrame()
        tab_bar.setObjectName('ComposerSegmentedBar')
        tabs = QHBoxLayout(tab_bar)
        tabs.setContentsMargins(2, 2, 2, 2)
        tabs.setSpacing(2)
        body.addWidget(tab_bar)
        self.tabs=[]
        self.stack=_FitStackedWidget()
        self.stack.setMinimumWidth(0)
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Maximum)
        _tab_tips = (
            ('智能推荐排版（三种方案点击即应用）', 'Smart layout recommendations (click to apply)'),
            ('自定义行列网格、跨行合并与列宽比', 'Custom grid, merged spans & width ratios'),
            ('自定义逐行子图数与嵌套跨行块', 'Row-by-row layout with nested groups'),
            ('常用科研版式','Quick presets'),
        )
        for i,(zh,en) in enumerate([('推荐','Ideas'),('网格','Grid'),('逐行','Rows'),('常用','Presets')]):
            btn=self.button(tabs,zh,en,lambda i=i:self.tab(i),True)
            btn.setObjectName('ComposerSegButton')
            btn.setFixedHeight(23)
            btn.setProperty('composerTipZh', _tab_tips[i][0])
            btn.setProperty('composerTipEn', _tab_tips[i][1])
            self.tabs.append(btn)
            if i==2:tabs.insertWidget(0,btn,1)
            widget=QWidget()
            col=QVBoxLayout(widget)
            col.setContentsMargins(0,2,0,0)
            col.setSpacing(5)
            self.stack.addWidget(widget)
            if i==3:
                self.preset_body=col
                self.local_card,col=host._section('对齐与尺寸统一','Align & size')
                layout.addWidget(self.local_card)

                self.local_primary_body = col
                self.local_adv_toggle = host._button('▸ 高级局部排布（行式 / 网格 / 跨行编组）', '▸ Advanced local layout (rows / grid / nest)', self._toggle_local_adv, True)
                self.local_adv_toggle.setObjectName('ComposerAccToggle')
                self.local_adv_wrap = QWidget()
                self.local_adv_layout = QVBoxLayout(self.local_adv_wrap)
                self.local_adv_layout.setContentsMargins(0, 4, 0, 0)
                self.local_adv_layout.setSpacing(5)
                self.local_adv_wrap.hide()
                col = self.local_adv_layout

            if i==0:
                self.ideas=[]
                for j,(z,t) in enumerate([('突出高主图 · 左高右叠','Tall lead + stack'),('保持顺序 · 均衡行排','Balanced rows'),('保持顺序 · 紧凑省高','Compact rows')]):
                    b=self.button(col,z,t,lambda j=j:self.cmd.apply(self.suggestions[j]))
                    b.setObjectName('ComposerIdeaBtn')
                    b.setIconSize(QSize(52,46))
                    b.setFixedHeight(56)
                    self.ideas.append(b)
                idea_hint = host._caption('点击即应用，可随时 Ctrl+Z 撤销', 'Click to apply · Undoable with Ctrl+Z')
                idea_hint.setObjectName('ComposerFieldLabel')
                col.addWidget(idea_hint)
            if i==1:

                self.shape = QLineEdit('3 × 3')
                self.shape.hide()
                grid_top = QHBoxLayout()
                grid_top.setContentsMargins(0, 0, 0, 0)
                grid_top.setSpacing(4)
                lbl_r = host._caption('行', 'Rows')
                lbl_r.setObjectName('ComposerFieldLabel')
                self.grid_rows_spin = QSpinBox()
                self.grid_rows_spin.setRange(1, 20)
                self.grid_rows_spin.setValue(3)
                self.grid_rows_spin.setFixedHeight(25)
                self.grid_rows_spin.setMinimumWidth(46)
                lbl_x = QLabel('×')
                lbl_x.setObjectName('ComposerFieldLabel')
                lbl_x.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_c = host._caption('列', 'Cols')
                lbl_c.setObjectName('ComposerFieldLabel')
                self.grid_cols_spin = QSpinBox()
                self.grid_cols_spin.setRange(1, 20)
                self.grid_cols_spin.setValue(3)
                self.grid_cols_spin.setFixedHeight(25)
                self.grid_cols_spin.setMinimumWidth(46)
                self.grid_rows_spin.valueChanged.connect(lambda _v: self._on_grid_spin_changed())
                self.grid_cols_spin.valueChanged.connect(lambda _v: self._on_grid_spin_changed())
                grid_top.addWidget(lbl_r)
                grid_top.addWidget(self.grid_rows_spin, 1)
                grid_top.addWidget(lbl_x)
                grid_top.addWidget(lbl_c)
                grid_top.addWidget(self.grid_cols_spin, 1)
                col.addLayout(grid_top)

                # One-click common grid presets (sets Rows x Cols, rebuilds preview, and applies immediately)
                quick_grid_row = QHBoxLayout()
                quick_grid_row.setContentsMargins(0, 0, 0, 0)
                quick_grid_row.setSpacing(3)
                self.grid_quick_btns = []
                for qr, qc in ((1, 3), (2, 2), (2, 3), (3, 3), (3, 4)):
                    qb = QPushButton(f'{qr}×{qc}')
                    qb.setObjectName('ComposerMiniButton')
                    qb.setFixedHeight(22)
                    qb.setToolTip(L(f'一键按 {qr} 行 {qc} 列网格排版', f'Apply {qr}×{qc} grid immediately'))
                    qb.clicked.connect(lambda _checked=False, r=qr, c=qc: self.run(lambda: self._apply_quick_grid(r, c)))
                    quick_grid_row.addWidget(qb, 1)
                    self.grid_quick_btns.append((qb, qr, qc))
                col.addLayout(quick_grid_row)

                ratio_row = QHBoxLayout()
                ratio_row.setContentsMargins(0, 0, 0, 0)
                ratio_row.setSpacing(5)
                lbl_ratios = host._caption('列宽比', 'Col ratios')
                lbl_ratios.setObjectName('ComposerFieldLabel')
                self.ratios = QLineEdit()
                self.ratios.setMinimumWidth(0)
                self.ratios.setFixedHeight(24)
                self.ratios.setPlaceholderText(L('留空等宽，如 2:1:1', 'Optional, e.g. 2:1:1'))
                self.ratios.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                self.ratios.returnPressed.connect(lambda: self.run(self.apply_grid))
                ratio_row.addWidget(lbl_ratios)
                ratio_row.addWidget(self.ratios, 1)
                col.addLayout(ratio_row)

                merge_cap = host._caption('格位合并预览（拖选相邻格后点「合并选区」）', 'Cell merge preview (drag cells → Merge)')
                merge_cap.setObjectName('ComposerFieldLabel')
                col.addWidget(merge_cap)

                self.table=QTableWidget()
                self.table.setObjectName('ComposerGridTable')
                self.table._readable_presentation = type('_Noop', (), {'schedule': lambda *a: None})()
                self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
                self.table.setSelectionMode(QTableWidget.SelectionMode.ContiguousSelection)
                self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
                for header in (self.table.verticalHeader(),self.table.horizontalHeader()):
                    header.hide()
                    header.setMinimumSectionSize(12)
                    header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
                self.grid_view=self.table.viewport()
                self.grid_view.installEventFilter(self)
                self.table.setFixedHeight(104)
                col.addWidget(self.table)
                line=host._row(col)
                self.button(line,'合并选区','Merge',self.merge)
                # Refresh the grid preview when merging or clearing spans.
                self.button(line,'拆分全部','Split all',self.clear_spans)
                self.ratios.textEdited.connect(lambda _: self.run(self.preview_grid))

                apply_g = self.button(line,'应用网格','Apply',self.apply_grid)
                apply_g.setProperty('composerPrimary', True)
                self.spans=[]

            if i==2:
                line=host._row(col)
                self.expr=self.field(line,'3 + 4 + 2 + 5 + 4')
                self.expr.setFixedHeight(26)
                self.expr.returnPressed.connect(lambda:self.run(self.rows))
                apply_r = self.button(line,'应用','Apply',self.rows)
                apply_r.setProperty('composerPrimary', True)
                self.list=QTableWidget(0,3)
                self.list.setObjectName('ComposerRowList')
                self.list._readable_presentation = type('_Noop', (), {'schedule': lambda *a: None})()
                self.list.setShowGrid(False)
                self.list.setFrameShape(QFrame.Shape.NoFrame)
                self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.list.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
                self.list.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
                self.list.horizontalHeader().hide()
                self.list.verticalHeader().hide()
                self.list.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
                self.list.verticalHeader().setMinimumSectionSize(24)
                self.list.verticalHeader().setDefaultSectionSize(28)
                self.list.horizontalHeader().setMinimumSectionSize(24)
                self.list.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Fixed)
                self.list.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Fixed)
                self.list.setColumnWidth(1,28)
                self.list.setColumnWidth(2,28)
                self.list.setFixedHeight(148)
                col.addWidget(self.list)
                line=host._row(col)
                self.button(line,'重置行高','Reset heights',self.rows)
                self.button(line,'另存为我的模板','Save template',self.save)
            if i==3:
                line=host._row(col)
                self.box=self.button(line,'框选子图','Box panels',self.box_panels,True)
                self.button(line,'框选通用对象','Box objects',self.box_objects)
                self.selection=QLabel()
                self.selection.setObjectName('ComposerSelectionPill')
                self.selection.setWordWrap(True)
                col.addWidget(self.selection)
                line=host._row(col)
                self.local=self.field(line,'3+2',stretch=1)
                self.local.setFixedHeight(25)
                self.local.setMaximumWidth(76)
                self.button(line,'局部行排','Local rows',lambda:self.cmd.apply(dict(rows=page.numbers(self.local.text())),self.cmd.selected()))
                self.button(line,'单列竖排','Column',lambda:self.cmd.apply(dict(rows=[1]*len(self.cmd.selected())),self.cmd.selected()))
                line=host._row(col)
                self.localgrid=self.field(line,'2 × 3',stretch=1)
                self.localgrid.setFixedHeight(25)
                self.localgrid.setMaximumWidth(76)
                self.localgrid.setText('2 × 3')
                self.button(line,'局部网格','Local grid',lambda:self.cmd.apply(dict(kind='grid',grid=self.grid_size(self.localgrid)),self.cmd.selected()))
                line=host._row(col)
                nest_btn = self.button(line,'编为跨行排版组…','Nest rows…',self.group)
                nest_btn.setProperty('composerMagic', True)
                self.button(line,'解散排版组','Unnest',self.cmd.group)
                col=self.preset_body
                preset_cap = host._caption('整页跨行预设',
                                           'Full-page stack presets')
                preset_cap.setObjectName('ComposerFieldLabel')
                col.addWidget(preset_cap)
                line=host._row(col)
                self.button(line,'左高 1 | 3+2','1 | 3+2',lambda:self.preset(True))
                self.button(line,'左叠 2+2 | 1','2+2 | 1',lambda:self.preset(False))
        body.addWidget(self.stack)
        
        self.templates=QComboBox()
        self.templates.setMinimumWidth(0)
        self.templates.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.templates.activated.connect(lambda i:self.run(lambda:self.cmd.template(index=i-1)) if i else None)
        body.addWidget(self.templates)
        self.check(body,'protect','整页重排时保留锁定子图',
                   'Keep locked panels in place')
        # Styled risk summary pill & label-scope indicator + polished click-order banner
        self.risk=QLabel()
        self.risk.setObjectName('ComposerRiskPill')
        self.risk.setWordWrap(True)
        body.addWidget(self.risk)
        self.message=QLabel()
        # Styled warning callout instead of raw inline style
        self.message.setObjectName('ComposerWarnCallout')
        self.message.setWordWrap(True)
        
        layout.addWidget(self.message)
        self.message.hide()
        card,body=host._section('角标体系','Panel labels')
        self.labels_card=card

        self.labels_toggle = host._button('▸ 角标规则', '▸ Label rules', self._toggle_labels_acc, True)
        self.labels_toggle.setObjectName('ComposerAccToggle')
        body.addWidget(self.labels_toggle)
        self.labels_quick_wrap = QWidget()
        quick_lbl = host._row(QVBoxLayout(self.labels_quick_wrap))
        self.labels_quick_wrap.layout().setContentsMargins(0, 2, 0, 0)
        self.labels_quick_wrap.layout().setSpacing(0)
        self.quick_number_btn = self.button(quick_lbl, 'A→ 点选连号', 'A→ Number by click', self.toggle, True)
        self.quick_number_btn.setProperty('composerMagic', True)
        self.quick_align_rows_btn = self.button(quick_lbl, '全图角标齐平', 'Align all rows', lambda: self.h.controller.update_labels('all_rows'))
        body.addWidget(self.labels_quick_wrap)
        self.labels_body_wrap = QWidget()
        self.label_body = QVBoxLayout(self.labels_body_wrap)
        self.label_body.setContentsMargins(0, 4, 0, 0)
        self.label_body.setSpacing(5)
        self.labels_body_wrap.hide()
        body.addWidget(self.labels_body_wrap)
        body = self.label_body

        layout.addWidget(card)
        self.check(body,'keep_labels','重排 / 换位时保持原角标','Keep labels with panels')
        self.check(body,'align_labels','同行角标顶齐','Align row labels')
        line=host._row(body)
        self.button(line,'Z 行优先','Rows Z',self.cmd.sequence)
        self.button(line,'N 列优先','Cols N',lambda:self.cmd.sequence(True))
        self.clickbtn=self.button(line,'点选连号','By click',self.toggle,True)
        self.clickbtn.setProperty('composerMagic', True)
        line=host._row(body)
        # Dedicated single and batch offsets.
        self.upper=self.button(line,'A, B, C','A, B, C',lambda:self.cmd.sequence(case='uppercase'),True)
        self.lower=self.button(line,'a, b, c','a, b, c',lambda:self.cmd.sequence(case='lowercase'),True)
        self.button(line,'全选调偏移','All offsets',lambda:self.cmd.editor._select([r.ref_uid for r in self.cmd.fig.panel_refs if r.visible]))
        self.offset_card,body=host._section('角标微调','Label offsets')
        layout.addWidget(self.offset_card)

        self.offset_toggle = host._button('▸ 角标微调（本图 / 批量）', '▸ Label offsets', self._toggle_offset_acc, True)
        self.offset_toggle.setObjectName('ComposerAccToggle')
        body.addWidget(self.offset_toggle)
        self.offset_body_wrap = QWidget()
        offset_inner = QVBoxLayout(self.offset_body_wrap)
        offset_inner.setContentsMargins(0, 4, 0, 0)
        offset_inner.setSpacing(5)
        self.offset_body_wrap.hide()
        body.addWidget(self.offset_body_wrap)
        body = offset_inner

        line=host._row(body)
        self.rename_btn=self.button(line,'改字母','Rename',lambda:self.rename(self.cmd.selected()[0]))
        
        self.button(line,'选同行','Same row',self.same)
        self.button(line,'全选','All',lambda:self.cmd.editor._select([r.ref_uid for r in self.cmd.fig.panel_refs if r.visible]))
        self.label_scope = QLabel()
        self.label_scope.setObjectName('ComposerLabelScopePill')
        self.label_scope.setWordWrap(True)
        body.addWidget(self.label_scope)
        line=host._row(body)
        for k in 'xy':
            spin=host._spin(-100,100,.2)
            spin.setPrefix(k.upper()+' ')
            spin.setSuffix(' mm')
            spin.setToolTip(L('相对当前锚点的偏移量（仅移动所选角标，不移动图片）',
                              'Relative offset from the current anchor (moves selected labels only)'))
            spin.editingFinished.connect(lambda k=k,s=spin:self.run(lambda:self.cmd.offset(k,s.value())))
            line.addWidget(spin,1)
            self.fields[k]=spin
        line=host._row(body)
        for key,zh,en,dot in [('inside','图内','Inside',(10,11)),('outside-top','图外上方','Above',(7,4)),
                              ('outside-left','图外左侧','Left',(3,11)),('outside-right','图外右侧','Right',(23,11))]:
            if key == 'outside-left':
                line=host._row(body)
            button=self.button(line,zh,en,lambda k=key:self.cmd.offset(anchor=k))
            pix=QPixmap(29,23);pix.fill(Qt.GlobalColor.transparent)
            from PyQt6.QtGui import QPen
            from PyQt6.QtCore import QRectF
            paint=QPainter(pix)
            paint.setPen(QPen(QColor('#c7a78d'),1.3))
            paint.drawRoundedRect(QRectF(7,7,13,13),2,2)
            paint.setPen(Qt.PenStyle.NoPen)
            paint.setBrush(QColor('#ee9a72'))
            paint.drawEllipse(QRectF(dot[0]-2,dot[1]-2,4,4))
            paint.end()
            button.setIcon(QIcon(pix))
            button.setToolTip(L(zh,en))
        zero_btn = self.button(host._row(body),'偏移归零','Zero',lambda:self.cmd.offset('both'))
        zero_btn.setToolTip(L('将所选角标相对偏移归零（回到当前锚点，不改字母）',
                              'Reset relative offset to zero at current anchor (keeps letters)'))
        self.banner=QFrame(self.v)
        self.banner.setObjectName('ComposerNumberBanner')
        line=QHBoxLayout(self.banner)
        line.setContentsMargins(10,5,10,5)
        line.setSpacing(6)
        self.prompt=QLabel()
        self.prompt.setObjectName('ComposerBannerPrompt')
        line.addWidget(self.prompt)
        for idx_b, (zh,en,fn) in enumerate([('撤回上一点','Back',self.back),('完成','Done',self.toggle)]):
            b=self.button(line,zh,en,fn)
            b.setObjectName('ComposerBannerBtn')
            b.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Fixed)
            b.setFixedHeight(24)
            if idx_b == 1:
                b.setProperty('composerPrimary', True)
        self.banner.hide()
        
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.canvas.zoom_controls.marquee_button.toggled.connect(self.reset_box)
        self.canvas.zoom_controls.marquee_button.toggled.connect(self.h.sync)
        self.v.installEventFilter(self)
        self.tab(2)

    def button(self,line,zh,en,fn,check=False):
        b=self.h._button(zh,en,lambda:self.run(fn),checkable=check)
        if isinstance(line,QVBoxLayout):
            line.addWidget(b)
        else:
            line.addWidget(b,1)
        return b

    def field(self,line,hint,stretch=2):
        f=QLineEdit()
        f.setMinimumWidth(0)
        f.setPlaceholderText(hint)
        f.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        line.addWidget(f,stretch)
        return f

    def check(self,body,key,zh,en):
        b=QCheckBox()
        self.h._text_widgets.append((b,zh,en))
        b.clicked.connect(lambda value:self.run(lambda:self.set_option(key,value)))
        body.addWidget(b)
        self.options[key]=b

    def set_option(self,key,value):
        if key=='protect':
            cfg=self.cmd.config()
            cfg[key]=value
            self.cmd.option('page_layout',cfg)
        else:
            self.cmd.option(key,value)

    def run(self,fn):
        if self.canvas.project is None:
            return
        self.message.hide()
        try:
            fn()
        except ValueError as exc:
            self.message.setText(L(*{
                'counts':('请核对行数之和与排版单元数。','Check row totals against the unit count.'),
                'locked':('没有可排子图，或选区包含锁定项。','No available panels or selection locked.'),
                'space':('空间不足，请缩小间距或减少行列。','Reduce spacing or use fewer rows or columns.'),
                'selection':('请先选中子图。','Select panels first.'),
                'collision':('局部排版会覆盖其他图，请重选。','Other panels occupy this area.'),
                'template':('模板所需单元数不匹配。','Template panel count differs.'),
            }.get(str(exc),('请检查网格尺寸、空位和列宽比。','Check grid capacity and ratios.'))))
            self.message.show()
            self.message.setToolTip(str(exc))
        self.h.sync()

    def tab(self,i):
        # Remove grid artwork when switching away from the grid tab.
        if i != 1 and self.h.workspace.grid_preview_active():
            self.h.workspace.cancel_arrangement_preview()

        for j,b in enumerate(self.tabs):
            b.setChecked(j==i)
        self.stack.setCurrentIndex(i)
        # Shrink stack height immediately and refresh read-only thumbnails on Ideas tab
        self.stack.updateGeometry()
        if i == 0:
            self.key = None
            if self.canvas.project is not None:
                self.previews(self.cmd.config())
        

    def rows(self):
        cfg=self.cmd.config()
        cfg.update(rows=page.numbers(self.expr.text()),kind='rows',weights=[])
        self.cmd.apply(cfg)

    def adjust(self,i,d):
        cfg=self.cmd.config()
        rows=cfg['rows']
        if d>0:
            j=next((k for k in range(i+1,len(rows)) if rows[k]>0),None)
            if j is None:
                return
            rows[i]+=1
            rows[j]-=1
        else:
            if i==len(rows)-1:
                if rows[i]==1:
                    return
                rows.append(0)
            rows[i]-=1
            rows[i+1]+=1
        cfg.update(rows=[k for k in rows if k],kind='rows',weights=[])
        self.cmd.apply(cfg)

    def save(self):
        name,ok=QInputDialog.getText(self.v,L('保存版式','Save layout'),L('模板名称','Template name'))
        if ok and name.strip():
            self.cmd.template(name.strip())

    def grid_size(self,field):
        vals=page.numbers(re.sub('[×xX*]','+',field.text().replace(' ','')))
        if len(vals)!=2 or max(vals)>100:
            raise ValueError('grid')
        return vals

    def _on_grid_spin_changed(self):
        r, c = self.grid_rows_spin.value(), self.grid_cols_spin.value()
        self.shape.setText(f'{r} × {c}')
        self.build()
        # Reuse the non-destructive preview instead of committing every spin.
        self.run(self.preview_grid)

    def preview_grid(self):
        self.h.workspace.cancel_arrangement_preview()
        self.h.workspace.preview_grid(self.grid_config())


    def _apply_quick_grid(self, r: int, c: int):
        self.grid_rows_spin.blockSignals(True)
        self.grid_cols_spin.blockSignals(True)
        try:
            self.grid_rows_spin.setValue(r)
            self.grid_cols_spin.setValue(c)
        finally:
            self.grid_rows_spin.blockSignals(False)
            self.grid_cols_spin.blockSignals(False)
        self.shape.setText(f'{r} × {c}')
        self.build()
        # A preset replaces an outstanding manual preview.
        self.h.workspace.cancel_arrangement_preview()
        self.apply_grid()


    def build(self,spans=()):
        r,c=self.grid_size(self.shape)
        if hasattr(self, 'grid_rows_spin') and (self.grid_rows_spin.value() != r or self.grid_cols_spin.value() != c):
            self.grid_rows_spin.blockSignals(True)
            self.grid_cols_spin.blockSignals(True)
            try:
                self.grid_rows_spin.setValue(max(1, min(20, r)))
                self.grid_cols_spin.setValue(max(1, min(20, c)))
            finally:
                self.grid_rows_spin.blockSignals(False)
                self.grid_cols_spin.blockSignals(False)
        self.spans=deepcopy(list(spans))
        self.table.clearSpans()
        self.table.clearContents()
        self.table.setRowCount(r)
        self.table.setColumnCount(c)
        for i,(x,y,w,h) in enumerate(page.slots(r,c,spans)):
            if w*h>1:
                self.table.setSpan(y,x,h,w)
            cell = QTableWidgetItem(str(i+1))
            # Center grid cell numbers & distinguish merged spans
            cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if w * h > 1:
                cell.setBackground(QColor('#463226'))
                cell.setForeground(QColor('#f5c9ae'))
                cell.setToolTip(L(f'合并格 {w}×{h}（序号 {i+1}）', f'Merged {w}×{h} (slot {i+1})'))
            
            self.table.setItem(y,x,cell)

        self.fit_cells()

    def fit_cells(self):
        r,c=self.table.rowCount(),self.table.columnCount()
        if r and c:
            # Use Stretch resize mode so 4x5 and 5x5 grids never overflow horizontally
            hh = self.table.horizontalHeader()
            vh = self.table.verticalHeader()
            hh.hide(); vh.hide()
            hh.setMinimumSectionSize(16)
            vh.setMinimumSectionSize(16)
            hh.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            vh.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            

    def merge(self):
        for sel in self.table.selectedRanges():
            b=[sel.leftColumn(),sel.topRow(),sel.columnCount(),sel.rowCount()]
            spans=[s for s in self.spans if not page.intersects(s,b)]
            self.build(spans+[b])
            # Preview span changes without modifying the underlying panels.
            self.preview_grid()
            break

    def clear_spans(self):
        self.build()
        self.preview_grid()


    # One set of options for preview, quick presets and Apply.
    def grid_config(self):
        cfg=self.cmd.config()
        ratios=[float(k) for k in re.split(r'[:：,，+\s]+',self.ratios.text().strip())] if self.ratios.text().strip() else []
        cfg.update(kind='grid',grid=self.grid_size(self.shape),ratios=ratios,spans=self.spans)
        return cfg

    def apply_grid(self):
        if self.h.workspace.grid_preview_active():
            self.h.workspace.apply_arrangement_preview()
        else:
            self.h.workspace.cancel_arrangement_preview()
            self.cmd.apply(self.grid_config())


    def group(self):
        n=len(self.cmd.selected())
        if n<2:
            raise ValueError('selection')
        text,ok=QInputDialog.getText(self.v,L('编为跨行排版组','Nest panels'),L('组内每行子图数','Panels per row'),text=self.local.text())
        if ok:
            self.cmd.group(page.numbers(text,n))

    def preset(self,left):
        cfg=self.cmd.config()
        ids=cfg['order']
        if len(ids)<(6 if left else 5):
            raise ValueError('counts')
        cfg.update(kind='rows',groups=[dict(ids=ids[1:6] if left else ids[:4],rows=[3,2] if left else [2,2])],
                   rows=[2]+page.balanced(len(ids)-(6 if left else 5),4),weights=[])
        self.cmd.apply(cfg)

    def reset_box(self,enabled):
        if not enabled:
            self.canvas.view.panel_box=False
            self.box.setChecked(False)

    def box_panels(self):
        active=self.box.isChecked()
        if self.numbering:
            self.toggle()
        self.h.workspace.activate_tool('select')
        self.canvas.zoom_controls.marquee_button.setChecked(active)
        self.canvas.view.panel_box=active
        if active and hasattr(self.h, 'set_marquee_filter'):
            self.h.set_marquee_filter('smart')

    def box_objects(self):
        if self.numbering:
            self.toggle()
        self.h.workspace.activate_tool('select')
        self.reset_box(False)
        self.canvas.zoom_controls.marquee_button.setChecked(True)
        if hasattr(self.h, 'set_marquee_filter'):
            self.h.set_marquee_filter('all')


    def _toggle_local_adv(self):
        expanded = self.local_adv_toggle.isChecked()
        self.local_adv_wrap.setVisible(expanded)
        prefix = '▾ ' if expanded else '▸ '
        self.local_adv_toggle.setText(prefix + L('高级局部排布（行式 / 网格 / 跨行编组）', 'Advanced local layout (rows / grid / nest)'))

    def _toggle_labels_acc(self):
        expanded = self.labels_toggle.isChecked()
        self.labels_body_wrap.setVisible(expanded)
        self.labels_quick_wrap.setVisible(not expanded)
        prefix = '▾ ' if expanded else '▸ '
        self.labels_toggle.setText(prefix + L('角标规则', 'Label rules'))

    def _toggle_offset_acc(self):
        expanded = self.offset_toggle.isChecked()
        self.offset_body_wrap.setVisible(expanded)
        self._sync_offset_toggle_caption()

    def _sync_offset_toggle_caption(self):
        if not hasattr(self, 'offset_toggle'):
            return
        expanded = self.offset_toggle.isChecked()
        prefix = '▾ ' if expanded else '▸ '
        selected = self.cmd.selected() if self.canvas.project is not None else []
        if len(selected) == 1:
            lbl = selected[0].figure_label or '?'
            self.offset_toggle.setText(prefix + L(f'本图角标（{lbl}）', f'Panel label ({lbl})'))
        elif len(selected) > 1:
            self.offset_toggle.setText(prefix + L(f'批量角标微调（{len(selected)} 个）', f'Batch label offsets ({len(selected)})'))
        else:
            self.offset_toggle.setText(prefix + L('角标微调', 'Label offsets'))


    def same(self):
        refs=self.cmd.selected()
        self.cmd.editor._select([r.ref_uid for r in self.cmd.fig.panel_refs if r.visible and any(abs(r.y_mm-s.y_mm)<1.5 for s in refs)])


    def toggle(self):
        self.steps=[]
        if not self.numbering:
            self.h.workspace.activate_tool('select')
        self.numbering=not self.numbering
        if self.numbering:
            self.canvas.zoom_controls.marquee_button.setChecked(False)
        self.banner_state()

    def banner_state(self):
        self.clickbtn.setChecked(self.numbering)
        if hasattr(self, 'quick_number_btn'):
            self.quick_number_btn.setChecked(self.numbering)
        if hasattr(self.h.workspace,'number_tool'):
            self.h.workspace.number_tool.setChecked(self.numbering)
        self.banner.setVisible(self.numbering)
        if self.numbering:
            for b in self.bars:
                b.hide()
            letter=self.cmd.letter(len(self.steps))
            self.prompt.setText(L('点选子图 · 下一位 ','Click panel · Next ')+letter)
            self.banner.adjustSize()
            self.banner.move(max(0,(self.v.width()-self.banner.width())//2),5)
            self.banner.raise_()

    def back(self):
        stack=self.cmd.editor.undo_stack
        if self.steps and self.steps[-1][1]==stack.index():
            _,_,changed=self.steps.pop()
            if changed:
                self.cmd.editor.undo()
            self.banner_state()

    def number(self,r):
        if any(s[0]==r.ref_uid for s in self.steps):
            return
        stack=self.cmd.editor.undo_stack
        before=stack.index()
        self.cmd.assign(r,self.cmd.letter(len(self.steps)))
        self.steps.append((r.ref_uid,stack.index(),before!=stack.index()))
        self.banner_state()

    def rename(self,r):
        text,ok=QInputDialog.getText(self.v,L('修改角标','Edit label'),L('角标字母','Letter'),text=r.figure_label)
        if ok and text.strip():
            self.cmd.assign(r,text.strip())

    def eventFilter(self,obj,event):
        kind=event.type()
        if obj is getattr(self,'grid_view',None):
            if kind==QEvent.Type.Resize:
                self.fit_cells()
            return False
        if kind not in (QEvent.Type.MouseButtonPress,QEvent.Type.MouseButtonDblClick,
                        QEvent.Type.MouseMove,QEvent.Type.MouseButtonRelease):
            return False
        if self.canvas.project is None:
            return False
        if self.drag is not None:
            if kind==QEvent.Type.MouseMove:
                self.run(lambda:self.resize_rows(event.globalPosition().y()))
            if kind==QEvent.Type.MouseButtonRelease:
                self.drag=None
                try:
                    if self.pending:
                        self.run(lambda:self.cmd.apply(self.pending))
                finally:
                    self.cmd.editor.end()
                self.sync()
            return True
        if kind not in (QEvent.Type.MouseButtonPress,QEvent.Type.MouseButtonDblClick) or event.button()!=Qt.MouseButton.LeftButton:
            return False
        # Dismiss a preview before resuming direct manipulation.
        if obj is self.v and self.h.workspace.grid_preview_active():
            self.h.workspace.cancel_arrangement_preview()
            return True

        if obj in self.bars and not self.numbering and obj.isVisible():
            cfg=self.cmd.config()
            try:
                result=page.plan(self.cmd.fig,cfg)
            except ValueError:
                return False
            self.pending=None
            self.drag=(self.bars.index(obj),event.globalPosition().y(),cfg,result)
            self.cmd.editor.begin('调整行高')
            return True
        if not self.numbering and kind!=QEvent.Type.MouseButtonDblClick:
            return False
        top=self.canvas.view.itemAt(event.position().toPoint())
        while top is not None:
            a=getattr(top,'annotation',None)
            if a and a.properties.get('role')=='panel_label':
                r=self.canvas.panel_reference(a.properties.get('panel_ref_uid'))
                if r:
                    self.run(lambda:self.number(r) if self.numbering else self.rename(r))
                    return True
            if self.numbering and top.data(0)=='panel_ref':
                self.run(lambda:self.number(top.ref))
                return True
            top=top.parentItem()
        return self.numbering

    def resize_rows(self,y):
        i,y0,cfg,p=self.drag
        dy=(y-y0)/max(.001,4*self.canvas.view.transform().m22())
        heights=p['heights'][:]
        heights[i]=max(1.5,min(p['caps'][i],heights[i]+dy))
        heights[i+1]=max(1.5,min(p['caps'][i+1],heights[i+1]-dy))
        base=page.plan(self.cmd.fig,dict(cfg,weights=[]))['heights']
        trial=dict(cfg,weights=[h/b for h,b in zip(heights,base)])
        geom=page.plan(self.cmd.fig,trial)['rects']
        self.pending=trial
        self.canvas.updating_scene=True
        try:
            for item in self.canvas.scene.items():
                if item.data(0)=='panel_ref' and item.ref.ref_uid in geom:
                    r=item.ref
                    x,y,w,h=geom[r.ref_uid]
                    item.setPos(4*x,4*y)
                    item.setScale(h/r.height_mm)
                if item.data(0)=='annotation' and hasattr(item,'annotation'):
                    props=item.annotation.properties
                    uid=props.get('panel_ref_uid')
                    if props.get('role')=='panel_label' and uid in geom and props.get('follow_panel',True):
                        x,y,_,_=geom[uid]
                        item.set_position_without_callback(4*(x+props.get('offset_x_mm',0)),4*(y+props.get('offset_y_mm',0)))
        finally:
            self.canvas.updating_scene=False
        bar=self.bars[i]
        bar.move(bar.x(),self.canvas.view.mapFromScene(QPointF(0,4*(p['cuts'][i]+heights[i]-p['heights'][i]))).y()-2)

    def dividers(self,cfg):
        cuts=[]
        if cfg.get('active') and cfg.get('kind')=='rows' and self.stack.currentIndex()==2 and not self.numbering and not self.canvas.view.object_interaction.force_marquee:
            try:
                p=page.plan(self.cmd.fig,cfg)
                if all(all(abs(a-b)<.02 for a,b in zip(page.bounds([r]),p['rects'][r.ref_uid]))
                       for r in page.ordered(self.cmd.fig,cfg)):
                    cuts=p['cuts']
            except ValueError:
                pass
        while len(self.bars)<len(cuts):
            line=QFrame(self.v)
            line.setStyleSheet('background:rgba(233,131,69,150);border-radius:2px')
            line.setCursor(Qt.CursorShape.SizeVerCursor)
            line.installEventFilter(self)
            self.bars.append(line)
        for i,b in enumerate(self.bars):
            b.setVisible(i<len(cuts))
            if i<len(cuts):
                x,_,w,_=p['box']
                a=self.canvas.view.mapFromScene(QPointF(4*x,4*cuts[i]))
                right=self.canvas.view.mapFromScene(QPointF(4*(x+w),4*cuts[i]))
                b.setGeometry(a.x(),a.y()-2,max(1,right.x()-a.x()),4)
                b.raise_()

    def previews(self,cfg):
        self.suggestions=[]
        for i,button in enumerate(self.ideas):
            try:
                algo=page.suggest(self.cmd.fig,cfg,i)
                result=page.plan(self.cmd.fig,algo)
            except ValueError:
                button.setEnabled(False)
                button.setIcon(QIcon())
                self.suggestions.append(None)
                continue
            self.suggestions.append(algo)
            # Crisp ivory paper thumbnails with tall-hero accent on Idea 0
            image=QPixmap(52,46)
            image.fill(QColor('#f6f1ea'))
            painter=QPainter(image)
            painter.setPen(QColor('#cbbba9'))
            painter.drawRect(0, 0, 51, 45)
            x,y,w,h=result['box']
            first_uid = next(iter(result['rects']), None)
            for uid_r, (u,v,s,t) in result['rects'].items():
                rx = 3 + int((u-x)/max(1e-3,w)*46)
                ry = 3 + int((v-y)/max(1e-3,h)*40)
                rw = max(2, int(s/max(1e-3,w)*46) - 1)
                rh = max(2, int(t/max(1e-3,h)*40) - 1)
                fill = QColor('#4f8ef7') if (i == 0 and uid_r == first_uid) else QColor('#d68b63')
                painter.fillRect(rx, ry, rw, rh, fill)
            painter.end()
            
            button.setIcon(QIcon(image))
            button.setEnabled(True)

    def report(self,fig):
        small=unknown=narrow=0
        for r in fig.panel_refs:
            if not r.visible:
                continue
            narrow+=r.width_mm<26
            ann=label_for_reference(fig,r.ref_uid)
            label_small=ann and ann.visible and float(ann.properties.get('font_size_pt',10))<5
            info=panel_typography(self.canvas,r,'Nature')
            numbers=re.findall(r'\d+(?:\.\d+)?',info[0]) if info and info[1] is not None else []
            panel=self.canvas.project.get_panel(r.panel_uid)
            if not numbers and panel and panel.panel_type=='external_image':
                source=self.canvas._external_source_path(panel)
                if source and source.suffix.lower()=='.svg' and source.is_file():
                    ratio,size=page.svg_metrics(source,source.stat().st_mtime_ns)
                    if size:
                        numbers=[size*min(r.width_mm,r.height_mm*ratio)]
            unknown+=not numbers
            small+=bool(label_small or numbers and min(map(float,numbers))<5)
        self.risk.setText(L(f'偏窄 <26 mm：{narrow}　小字 <5 pt：{small}　字号未知：{unknown}',
                            f'<26 mm: {narrow}   <5 pt: {small}   Unknown: {unknown}'))

    def sync(self):
        fig=self.cmd.fig
        cfg=self.cmd.config()
        if self.uid!=fig.figure_uid:
            self.uid=fig.figure_uid
            self.numbering=False
            self.steps=[]
            self.banner_state()
            self.key=None
        if self.drag:
            return
        self.dividers(cfg)
        selected=self.cmd.selected()
        for k,b in self.options.items():
            b.setChecked(cfg.get('protect',True) if k=='protect' else fig.canvas.get(k,k=='keep_labels'))
        for k,s in self.fields.items():
            s.setEnabled(bool(selected))
            if selected and not s.hasFocus():
                a=label_for_reference(fig,selected[0].ref_uid)
                if a:
                    props=a.properties
                    default=label_defaults(props.get('page_anchor',fig.canvas.get('label_preset','outside-top')))
                    key='offset_'+k+'_mm'
                    s.setValue(float(props.get(key,default[key]))-default[key])
        ids=tuple(r.ref_uid for r in selected)
        if ids!=getattr(self,'selected_ids',None):
            self.selected_ids=ids
            self.local.setText('+'.join(map(str,page.balanced(len(ids),max(1,(len(ids)+1)//2)))))
        self.selection.setText(L(f'已选 {len(ids)} 张 · 只调整选区内的图',f'{len(ids)} selected · Local changes only'))
        # Explicit label-offset scope indicator + tab hover tooltips
        if hasattr(self, 'label_scope'):
            if not selected:
                self.label_scope.setText(L('未选子图 · 选中后可批量调相对偏移', 'No panels selected · Select to offset labels'))
            elif len(selected) == 1:
                lbl_ch = selected[0].figure_label or '?'
                self.label_scope.setText(L(f'当前影响：1 个角标（{lbl_ch}）· 相对锚点偏移', f'Target: 1 label ({lbl_ch}) · Relative offset'))
            else:
                preview_lbls = ', '.join((r.figure_label or '?') for r in selected[:5])
                suffix = '…' if len(selected) > 5 else ''
                self.label_scope.setText(L(f'当前影响：批量 {len(selected)} 个角标（{preview_lbls}{suffix}）',
                                           f'Target: {len(selected)} labels ({preview_lbls}{suffix})'))
        if hasattr(self, '_sync_offset_toggle_caption'):
            self._sync_offset_toggle_caption()
        if hasattr(self, 'labels_card'):
            lbl_title = self.labels_card.findChild(QLabel, 'ComposerSectionTitle')
            if lbl_title is not None:
                lbl_title.hide()
        if hasattr(self, 'offset_card'):
            off_title = self.offset_card.findChild(QLabel, 'ComposerSectionTitle')
            if off_title is not None:
                off_title.hide()
        for b in self.tabs:
            tip_zh = b.property('composerTipZh')
            tip_en = b.property('composerTipEn')
            if tip_zh and tip_en:
                b.setToolTip(L(tip_zh, tip_en))
        
        key=(repr(fig.canvas),repr(fig.global_style),self.stack.currentIndex(),tuple(
             (r.ref_uid,r.locked,r.visible,r.figure_label,r.original_aspect_ratio,r.width_mm,r.height_mm) for r in fig.panel_refs),
             tuple(a.properties.get('font_size_pt') for a in fig.annotations))
        if self.key==key:
            return
        self.key=key
        self.report(fig)
        if self.stack.currentIndex()==0:
            self.previews(cfg)
        # Reload drafts only when their committed values or Figure change.
        rows=(fig.figure_uid,tuple(cfg['rows']))
        if self.row_source!=rows:
            self.row_source=rows
            self.expr.setText(' + '.join(map(str,cfg['rows'])))
        
        self.expr.setToolTip(L('每行填写单元数，方括号中的排版组计为 1。','Enter units per row. Each bracketed group counts as one.'))
        items=page.units(page.ordered(fig,cfg),cfg,0,0)
        # Clean unclipped row list & dedicated step buttons
        n_rows = len(cfg['rows'])
        self.list.clearContents()
        self.list.setRowCount(n_rows)
        self.list.setFixedHeight(max(66, min(168, n_rows * 28 + 8)))
        hdr = self.list.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setMinimumSectionSize(24)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.list.setColumnWidth(1, 28)
        self.list.setColumnWidth(2, 28)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for i,line in enumerate(page.chunks(items,cfg['rows']) if items else []):
            names=[]
            for unit in line:
                rows=[' '.join(r.figure_label for r in sub) for sub in unit.lines]
                names.append('['+' / '.join(rows)+']' if len(rows)>1 or len(unit.lines[0])>1 else rows[0])
            row_prefix = L(f'第{i+1}行', f'R{i+1}')
            cell=QTableWidgetItem(f'{row_prefix}  ' + '  '.join(names))
            cell.setToolTip(f"{row_prefix} ({len(line)} {L('单元','units')}): " + '  '.join(names))
            self.list.setItem(i,0,cell)
            self.list.setRowHeight(i,28)
            for j,d in enumerate((-1,1),1):
                b=QPushButton('−' if d<0 else '+')
                b.setObjectName('ComposerRowStepBtn')
                b.setToolTip(L('减少本行 1 个单元', 'Remove 1 unit from row') if d < 0 else L('增加本行 1 个单元', 'Add 1 unit to row'))
                b.clicked.connect(lambda _,i=i,d=d:self.run(lambda:self.adjust(i,d)))
                self.list.setCellWidget(i,j,b)
        self.stack.updateGeometry()
        
        self.templates.clear()
        templates=[t for f in self.canvas.project.composer_figures for t in f.canvas.get('page_templates',[])]
        self.templates.addItem(L('我的模板','My templates'))
        self.templates.addItems([t['name'] for t in templates])
        self.templates.setVisible(bool(templates))
        r,c=cfg.get('grid',[max(1,(len(items)+3)//4),4])
        grid=(fig.figure_uid,r,c,tuple(cfg.get('ratios',[])),tuple(map(tuple,cfg.get('spans',[]))))
        if self.grid_source==grid:
            return
        self.grid_source=grid
        self.shape.setText(f'{r} × {c}')
        self.ratios.setText(':'.join(map(str,cfg.get('ratios',[]))))
        self.build(cfg.get('spans',[]))

