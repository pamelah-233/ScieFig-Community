# Shared Layout result inspector. All edits live in a dialog-owned draft.
from copy import deepcopy
from functools import partial
import json
from PyQt6.QtCore import Qt, QSettings, QByteArray, QTimer, QSize, QRectF, QPointF
from PyQt6.QtGui import QColor, QShortcut, QKeySequence, QPainter, QPen, QPixmap, QIcon
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QDialog,QWidget,QTabBar,QSizePolicy,QSplitter,QHBoxLayout,QVBoxLayout,QFormLayout,
    QLineEdit,QDoubleSpinBox,QComboBox,QPushButton,QLabel,QScrollArea,QCheckBox,
    QColorDialog,QInputDialog,QMessageBox,QDialogButtonBox,QListWidget,QListWidgetItem,
    QFrame,QGridLayout,QStackedWidget,QToolButton,QGraphicsDropShadowEffect)
from core.chart_payload import kind_availability, render_plot_payload_bytes, chart_kind_label_key
from core.plotting.layout_result import visual, apply_visual, groups
from core.utils.i18n import tr
# Lightweight UI translation
from ui.labels import label as L



class _StudioPreviewStage(QWidget):
    """Warm-obsidian dot-grid studio backdrop framing the crisp SVG paper sheet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('ResultEditorStage')

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#13100e'))
        painter.setPen(QColor('#2d251e'))
        step = 20
        w, h = self.width(), self.height()
        for y in range(10, h, step):
            for x in range(10, w, step):
                painter.drawPoint(x, y)
        painter.end()


def _chart_kind_icon(kind: str, active: bool = False) -> QIcon:
    pix = QPixmap(34, 22)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    fg = QColor('#f3ccb5' if active else '#b6aaa0')
    accent = QColor('#e09873' if active else '#8d7a6c')
    p.setPen(QPen(fg, 1.3))
    # Baseline axis
    p.drawLine(3, 19, 31, 19)
    p.drawLine(3, 3, 3, 19)
    if kind in ('bar', 'bar_dot', 'frequency_bar'):
        bars = [(7, 10, 6, 9), (16, 6, 6, 13), (25, 12, 5, 7)]
        p.setBrush(QColor(200, 131, 96, 85 if active else 42))
        for x, y, w, h in bars:
            p.drawRect(QRectF(x, y, w, h))
        if 'dot' in kind:
            p.setBrush(fg)
            for cx, cy in ((10, 8), (19, 5), (27.5, 10)):
                p.drawEllipse(QPointF(cx, cy), 1.4, 1.4)
    elif kind in ('box', 'box_dot'):
        p.setBrush(QColor(200, 131, 96, 75 if active else 35))
        for cx, top, bot in ((11, 8, 15), (23, 5, 13)):
            p.drawLine(cx, top - 3, cx, bot + 3)
            p.drawRect(QRectF(cx - 3.5, top, 7, bot - top))
            p.drawLine(QPointF(cx - 3.5, (top + bot) / 2), QPointF(cx + 3.5, (top + bot) / 2))
        if 'dot' in kind:
            p.setBrush(fg)
            for cx, cy in ((11, 10), (23, 7)):
                p.drawEllipse(QPointF(cx, cy), 1.3, 1.3)
    elif kind in ('violin', 'violin_dot'):
        p.setBrush(QColor(200, 131, 96, 75 if active else 35))
        for cx, top, bot in ((11, 5, 17), (23, 4, 16)):
            p.drawEllipse(QRectF(cx - 3.5, top, 7, bot - top))
            p.drawLine(cx, top + 2, cx, bot - 2)
    elif kind in ('line', 'frequency_line', 'cdf'):
        p.setPen(QPen(accent, 1.6))
        pts = [QPointF(7, 15), QPointF(15, 9), QPointF(22, 11), QPointF(29, 5)]
        for a, b in zip(pts, pts[1:]):
            p.drawLine(a, b)
        p.setBrush(fg)
        for pt in pts:
            p.drawEllipse(pt, 1.6, 1.6)
    else:  # scatter / mean_sd / dot
        p.setBrush(fg)
        for cx, cy in ((9, 13), (11, 11), (10, 15), (21, 7), (23, 9), (22, 6)):
            p.drawEllipse(QPointF(cx, cy), 1.4, 1.4)
        p.setPen(QPen(accent, 1.6))
        p.drawLine(7, 13, 13, 13)
        p.drawLine(19, 7, 25, 7)
    p.end()
    return QIcon(pix)


def _short_kind_label(kind: str) -> str:
    short_zh = {
        'bar_dot': '柱状+点',
        'bar': '纯柱状',
        'box_dot': '箱线+点',
        'box': '纯箱线',
        'violin_dot': '小提琴+点',
        'violin': '纯小提琴',
        'scatter_mean': '散点均值',
        'line': '折线误差',
        'frequency_bar': '频率柱图',
        'frequency_line': '频率折线',
        'histogram': '直方图',
        'cdf': '累积分布',
    }
    full = tr(chart_kind_label_key(kind))
    if any('\u4e00' <= ch <= '\u9fff' for ch in full):
        return short_zh.get(kind, full)
    return full


def _module_display_name(token: str) -> str:
    key = str(token or '').strip().lower()
    mapping = {
        'qpcr': L('qPCR 工作台', 'qPCR'),
        'wb': L('Western Blot 工作台', 'Western Blot'),
        'western blot': L('Western Blot 工作台', 'Western Blot'),
        'fluorescence': L('免疫荧光工作台', 'Fluorescence'),
        'fluoro': L('免疫荧光工作台', 'Fluorescence'),
        'ihc': L('IHC 免疫组化工作台', 'IHC'),
        'brightfield': L('明场染色工作台', 'Brightfield'),
        'external': L('外部统计图', 'External chart'),
    }
    return mapping.get(key, token)


def _parse_header_meta(title: str, targets, renderer):
    parts = [p.strip() for p in str(title or '').split('·') if p.strip()]
    from_composer = targets is None and ('Composer' in title or '/' in title)
    if from_composer:
        crumbs = [p.strip() for p in str(title or '').split('/') if p.strip()]
        primary = crumbs[0] if crumbs else title
        secondary = ' / '.join(crumbs[1:]) if len(crumbs) > 1 else ''
        if renderer is not None and renderer.__class__.__name__ == 'Appearance':
            scope = L('外部 SVG · 仅外观', 'External SVG · Appearance')
            scope_kind = 'warn'
        else:
            scope = L('来自 Composer · 原位更新', 'From Composer · In-place')
            scope_kind = 'composer'
        return primary, secondary, scope, scope_kind
    primary = _module_display_name(parts[0]) if parts else title
    secondary = ' · '.join(parts[1:3]) if len(parts) > 1 else ''
    scope = L('仅编辑当前结果', 'Current result only')
    return primary, secondary, scope, 'module'



class ResultEditor(QDialog):
    # Share the studio between the workflow stack and the private Composer dialog.
    def __init__(self,parent,title,draft,renderer=None,targets=(),*,studio=None):
        super().__init__(parent)
        self.studio=studio
        if studio is not None:
            self.setWindowFlags(Qt.WindowType.Widget)
        self.setWindowTitle(title)
        self.setObjectName('LayoutResultEditor')

        self.resize(1120,720)
        # Embedded views must shrink with the central stack.
        if studio is None:self.setMinimumSize(860,560)
        else:self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)

        self.state=deepcopy(draft)
        if not renderer:self.state.setdefault('style',{})
        self.render_source=renderer
        self.history=[]
        self.future=[]
        self.targets=targets
        self.sync=[]
        self.prefs=QSettings('ScieFig','LayoutResult')
        self.presets=json.loads(self.prefs.value('visual','{}'))
        self.timer=QTimer(self,singleShot=True,interval=160)
        self.timer.timeout.connect(self.render)
        self.finished.connect(self.timer.stop)
        self.finished.connect(self.deleteLater)

        # -> Footer)]
        root=QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)

        primary_title, secondary_title, scope_text, scope_kind = _parse_header_meta(title, targets, renderer)
        header = QFrame()
        header.setObjectName('ResultEditorHeader')
        header.setFixedHeight(46)
        head_lay = QHBoxLayout(header)
        head_lay.setContentsMargins(16, 0, 16, 0)
        head_lay.setSpacing(10)
        self._header_primary = QLabel(primary_title)
        self._header_primary.setObjectName('ResultEditorTitle')
        head_lay.addWidget(self._header_primary)
        if secondary_title:
            sep = QLabel('/')
            sep.setObjectName('ResultEditorCrumbSep')
            self._header_secondary = QLabel(secondary_title)
            self._header_secondary.setObjectName('ResultEditorSubtitle')
            head_lay.addWidget(sep)
            head_lay.addWidget(self._header_secondary)
        head_lay.addStretch(1)
        self._scope_badge = QLabel(scope_text)
        self._scope_badge.setObjectName('ResultEditorScopeBadge')
        self._scope_badge.setProperty('scopeKind', scope_kind)
        self._scope_badge.setFixedHeight(24)
        self._scope_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        head_lay.addWidget(self._scope_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(header)

        split=QSplitter(Qt.Orientation.Horizontal)
        split.setObjectName('ResultEditorSplitter')
        split.setHandleWidth(4)
        split.setChildrenCollapsible(False)
        root.addWidget(split,1)

        # Left: Studio Dot-Grid Preview Stage framing crisp white paper card
        stage = _StudioPreviewStage()
        stage_lay = QVBoxLayout(stage)
        stage_lay.setContentsMargins(24, 16, 24, 14)
        stage_lay.setSpacing(8)

        paper_meta = QHBoxLayout()
        paper_meta.setContentsMargins(2, 0, 2, 0)
        paper_meta.setSpacing(8)
        meta_left = QLabel(secondary_title or primary_title)
        meta_left.setObjectName('ResultEditorPaperTitle')
        meta_right = QLabel(L('实时矢量预览 · 保留原始数据', 'Live vector preview · Source preserved'))
        meta_right.setObjectName('ResultEditorPaperMeta')
        paper_meta.addWidget(meta_left)
        paper_meta.addStretch(1)
        paper_meta.addWidget(meta_right)
        stage_lay.addLayout(paper_meta)

        paper_frame = QFrame()
        paper_frame.setObjectName('ResultEditorPaper')
        paper_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        shadow = QGraphicsDropShadowEffect(paper_frame)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 140))
        paper_frame.setGraphicsEffect(shadow)
        paper_lay = QVBoxLayout(paper_frame)
        paper_lay.setContentsMargins(14, 14, 14, 14)
        paper_lay.setSpacing(0)

        self.preview=QSvgWidget()
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding,
                                   QSizePolicy.Policy.Expanding)
        self.preview.setStyleSheet('background:white; border:none;')
        # Allow short screens without cropping the inspector.
        self.preview.setMinimumSize(120,110)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        stage.setMinimumWidth(0)
        stage.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        for caption in (meta_left,meta_right):
            caption.setMinimumWidth(0)
            caption.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        paper_meta.setStretch(0,2)
        paper_meta.setStretch(2,3)
        paper_lay.addWidget(self.preview, 1)
        stage_lay.addWidget(paper_frame, 1)

        # Bottom status pill inside stage
        status_wrap = QHBoxLayout()
        status_wrap.setContentsMargins(0, 2, 0, 0)
        status_wrap.addStretch(1)
        self.status = QLabel()
        self.status.setObjectName('ResultEditorStatusPill')
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_wrap.addWidget(self.status)
        status_wrap.addStretch(1)
        stage_lay.addLayout(status_wrap)
        split.addWidget(stage)

        # Right: Studio Inspector Column
        inspector=QFrame()
        inspector.setObjectName('ResultEditorInspector')
        inspector.setMinimumWidth(366)
        column=QVBoxLayout(inspector)
        column.setContentsMargins(10,12,10,10)
        column.setSpacing(10)

        self._tabs_frame = QFrame()
        self._tabs_frame.setObjectName('ResultEditorTabShell')
        tabs_lay = QHBoxLayout(self._tabs_frame)
        tabs_lay.setContentsMargins(3, 3, 3, 3)
        tabs_lay.setSpacing(0)
        self.tabs=QTabBar()
        self.tabs.setObjectName('ResultEditorTabs')
        self.tabs.setExpanding(True)
        self.tabs.setDrawBase(False)
        for text in (L('图型与数据','Chart'),L('风格与配色','Style'),L('坐标与标注','Axes')):
            self.tabs.addTab(text)
        tabs_lay.addWidget(self.tabs)
        column.addWidget(self._tabs_frame)
        self._tabs_frame.setVisible(not renderer)
        self.tabs.setVisible(not renderer)
        self.tabs.currentChanged.connect(self.select_tab)

        self.scroll=QScrollArea()
        self.scroll.setObjectName('ResultEditorScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column.addWidget(self.scroll, 1)
        split.addWidget(inspector)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([720, 396])

        # Studio Footer Bar
        footer = QFrame()
        footer.setObjectName('ResultEditorFooter')
        row=QHBoxLayout(footer)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(8)
        root.addWidget(footer)
        def button(name,fn,key='',obj_name='ResultEditorBtn'):
            b=QPushButton(name)
            b.setObjectName(obj_name)
            b.setAutoDefault(False)
            b.setFixedHeight(30)
            b.clicked.connect(fn)
            if key and studio is None: QShortcut(QKeySequence(key),self,activated=fn)
            row.addWidget(b)
            return b
        self._undo_btn = button(L('撤销','Undo'),lambda:self.travel(False),'Ctrl+Z','ResultEditorGhostBtn')
        self._redo_btn = button(L('重做','Redo'),lambda:self.travel(True),'Ctrl+Y','ResultEditorGhostBtn')
        if targets:
            self.sync_button=button(L('同步视觉样式…','Sync appearance…'),self.select_targets,'','ResultEditorAccentBtn')
        row.addStretch(1)
        # The embedded result writes through to the project, never to a file.
        self.asset_name=QLineEdit()
        self.asset_name.setMinimumWidth(0)
        self.asset_name.setPlaceholderText(L('素材名称','Asset name'))
        self.asset_name.setToolTip(L('仅更改 Composer 素材名','Name in Composer only'))
        if studio is None:
            row.addWidget(self.asset_name,2)
            button(L('取消','Cancel'),self.reject,'','ResultEditorGhostBtn')
            self.save=button(L('保存并原位更新','Save in place'),self.finish,'','PrimaryButton')
        else:
            self.export_button=button(L('单独导出…','Export…'),studio.export)
            row.addWidget(self.asset_name,2)
            self.asset_name.setText(studio.default_name())
            self.save=button(L('发送到 Composer','Send to Composer'),studio.send,'','PrimaryButton')
        self._page_stack = None
        self.pages = []
        self._sync_history_buttons()

        self.rebuild()
        self.render()


    def _sync_history_buttons(self):
        if hasattr(self, '_undo_btn'):
            self._undo_btn.setEnabled(bool(self.history))
        if hasattr(self, '_redo_btn'):
            self._redo_btn.setEnabled(bool(self.future))

    def make_card(self, title: str, subtitle: str = '', *, accent: bool = False, warn: bool = False):
        card = QFrame()
        if warn:
            card.setObjectName('ResultEditorWarnCard')
        elif accent:
            card.setObjectName('ResultEditorAccentCard')
        else:
            card.setObjectName('ResultEditorCard')
        lay = QVBoxLayout(card)
        lay.setContentsMargins(11, 9, 11, 10)
        lay.setSpacing(8)
        if title:
            head = QHBoxLayout()
            head.setContentsMargins(0, 0, 0, 0)
            head.setSpacing(6)
            t_lbl = QLabel(title)
            t_lbl.setObjectName('ResultEditorWarnTitle' if warn else 'ResultEditorCardTitle')
            head.addWidget(t_lbl)
            if subtitle:
                head.addStretch(1)
                s_lbl = QLabel(subtitle)
                s_lbl.setObjectName('ResultEditorCardSub')
                head.addWidget(s_lbl)
            lay.addLayout(head)
        return card, lay

    def _make_line_widget(self, obj, key):
        control=QLineEdit(str(obj.get(key,'') or ''))
        control.setObjectName(key)
        control.setFixedHeight(27)
        control.setMinimumWidth(0)
        control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        control.textEdited.connect(partial(self.change,obj,key))
        return control

    def _make_number_widget(self, obj, key, default, lo, hi, step=.5):
        control=QDoubleSpinBox()
        control.setObjectName(key)
        control.setFixedHeight(27)
        control.setMinimumWidth(0)
        control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        control.setRange(lo,hi)
        control.setSingleStep(step)
        control.setValue(float(obj.get(key,default)))
        control.valueChanged.connect(partial(self.change,obj,key))
        return control

    def _make_combo_widget(self, obj, key, values, labels=None):
        control=QComboBox()
        control.setObjectName(key)
        control.setFixedHeight(27)
        control.setMinimumWidth(0)
        control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        control.addItems(labels or values)
        value=obj.get(key)
        if value in values:control.setCurrentIndex(values.index(value))
        control.currentIndexChanged.connect(lambda i:self.change(obj,key,values[i]))
        return control

    def _make_segment_row(self, caption: str, obj, key, values, labels):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        lbl = QLabel(caption)
        lbl.setObjectName('ResultEditorFieldLabel')
        row.addWidget(lbl)
        seg = QFrame()
        seg.setObjectName('ResultEditorSegBar')
        seg.setMinimumWidth(0)
        seg_lay = QHBoxLayout(seg)
        seg_lay.setContentsMargins(2, 2, 2, 2)
        seg_lay.setSpacing(2)
        current = obj.get(key, values[0] if values else None)
        buttons = []
        for val, text in zip(values, labels):
            btn = QPushButton(text)
            btn.setObjectName('ResultEditorSegBtn')
            btn.setCheckable(True)
            btn.setChecked(val == current)
            btn.setFixedHeight(23)
            btn.setMinimumWidth(0)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.setAutoDefault(False)
            def _pick(_checked=False, v=val, me=btn):
                for other in buttons:
                    other.setChecked(other is me)
                self.change(obj, key, v)
            btn.clicked.connect(_pick)
            seg_lay.addWidget(btn, 1)
            buttons.append(btn)
        row.addWidget(seg, 1)
        return row


    def change(self,obj,key,value):
        if obj.get(key)==value:return
        # Store only mutable appearance for a source statistic.
        self.history.append(self.snapshot())
        self.history=self.history[-60:]
        self.future.clear()
        obj[key]=value
        self._sync_history_buttons()
        self.timer.start()
        # Persist even if navigation precedes the preview debounce.
        if self.studio is not None:self.studio.store(self)

    # Avoid duplicating raw observations in undo stacks.
    def snapshot(self):
        if self.studio is not None and not self.render_source:
            return self.studio.history_record({k:deepcopy(self.state[k]) for k in ('style','chart_kind')})
        if self.studio is not None:return self.studio.history_record(deepcopy(self.state))
        return deepcopy(self.state)

    def travel(self,redo):
        src,dst=(self.future,self.history) if redo else (self.history,self.future)
        if not src:return
        # Source editing only changes display fields.
        dst.append(self.snapshot())
        if self.studio is not None:
            draft,stored=src.pop()
            if self.render_source:self.state=draft
            else:self.state.update(draft)
            self.studio.store(self,restore=stored)
        else:self.state=src.pop()
        self._sync_history_buttons()
        self.rebuild()
        self.render()

    def select_targets(self):
        d=QDialog(self)
        d.setObjectName('ResultSyncDialog')
        d.setWindowTitle(L('视觉样式同步 · 仅同步外观','Sync visual appearance only'))
        layout=QVBoxLayout(d)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        warn = QLabel(L('仅同步视觉样式（配色、字体、字号、线宽、框线）；绝不改动目标图的数据、统计设置、单位或坐标量程。',
                        'Visual appearance only (colors, fonts, sizes, line widths, frame). Analysis, units and axis ranges stay untouched.'))
        warn.setObjectName('ResultEditorWarnBanner')
        warn.setWordWrap(True)
        layout.addWidget(warn)
        box=QListWidget()
        box.setObjectName('ResultSyncList')
        layout.addWidget(box, 1)
        for i,(title,*_) in enumerate(self.targets):
            item=QListWidgetItem(title,box)
            item.setCheckState(Qt.CheckState.Checked if i in self.sync else Qt.CheckState.Unchecked)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        layout.addWidget(buttons)
        d.resize(520,400)
        if d.exec():
            self.sync=[i for i in range(box.count()) if box.item(i).checkState()==Qt.CheckState.Checked]
            # Apply explicit visual-only selection to independent histories.
            if self.studio is not None:
                self.studio.sync_selected(self.sync)
                self.sync=[]

    def line(self,name,obj,key):
        control=self._make_line_widget(obj,key)
        self.form.addRow(name,control)
        return control

    def number(self,name,obj,key,default,lo,hi,step=.5):
        control=self._make_number_widget(obj,key,default,lo,hi,step)
        self.form.addRow(name,control)
        return control

    def combo(self,name,obj,key,values,labels=None):
        control=self._make_combo_widget(obj,key,values,labels)
        self.form.addRow(name,control)
        return control

    def rebuild(self):
        old=self.scroll.verticalScrollBar().value()
        widget=QWidget()
        widget.setObjectName('ResultEditorBody')
        widget.setMinimumWidth(0)
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if self.render_source:

            self._page_stack = None
            self.card_layout = QVBoxLayout(widget)
            self.card_layout.setContentsMargins(0, 0, 4, 8)
            self.card_layout.setSpacing(10)
            self.form = QFormLayout()
            self.render_source.controls(self)
            if self.form.rowCount() > 0:
                fallback_card, flay = self.make_card(L('参数设置', 'Parameters'))
                flay.addLayout(self.form)
                self.card_layout.addWidget(fallback_card)
            self.card_layout.addStretch(1)

        else:

            body_lay = QVBoxLayout(widget)
            body_lay.setContentsMargins(0, 0, 4, 8)
            body_lay.setSpacing(0)
            self._page_stack = QStackedWidget()
            self._page_stack.setMinimumWidth(0)
            self._page_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            body_lay.addWidget(self._page_stack)
            self.form = QFormLayout()
            self.chart_controls()

        # Long values must not impose a horizontal minimum.
        for cls in (QLineEdit,QComboBox,QDoubleSpinBox):
            for field in widget.findChildren(cls):
                field.setMinimumWidth(0)
        self.scroll.setWidget(widget)
        if not self.render_source:self.select_tab(self.tabs.currentIndex())
        self.scroll.verticalScrollBar().setValue(old)

    def select_tab(self,index):
        if self.render_source:return
        if self._page_stack is not None and 0 <= index < self._page_stack.count():
            self._page_stack.setCurrentIndex(index)
        self.scroll.verticalScrollBar().setValue(0)

    def journal_style(self,index):
        if not index:return
        from core.plotting.style_presets import get_journal_preset,plot_style_from_preset
        preset=plot_style_from_preset(get_journal_preset(self.journals[index-1]))
        palette=preset.get('series_colors') or [preset['point_color']]
        preset['layout_colors']={name:palette[i%len(palette)] for i,name in enumerate(groups(self.state))}
        tmp=deepcopy(self.state)
        apply_visual(tmp,preset)
        self.change(self.state,'style',tmp['style'])
        self.rebuild()

    def chart_controls(self):

        plot=self.state
        style=plot['style']
        kinds,reasons=kind_availability(plot)
        values=[k for k in kinds if k not in reasons]
        group_names = list(groups(plot))
        colors=style.get('series_colors') or ['#557a9e','#da825f','#579f93','#ae93ba']

        # ==================== PAGE 0: 图型与数据 ====================
        p0 = QWidget()
        p0_lay = QVBoxLayout(p0)
        p0_lay.setContentsMargins(0, 0, 0, 0)
        p0_lay.setSpacing(10)

        # Card 1: Chart kind visual card grid + hidden synced QComboBox('chart_kind') for 100% API compatibility
        mod_label = _module_display_name(plot.get('source_module', ''))
        kind_card, kind_lay = self.make_card(
            L('图表类型', 'Chart type'),
            mod_label or L('当前数据族', 'Active family'),
            accent=True,
        )
        kind_combo = self._make_combo_widget(plot, 'chart_kind', values, [tr(chart_kind_label_key(k)) for k in values])
        kind_combo.hide()
        kind_lay.addWidget(kind_combo)

        kind_grid = QGridLayout()
        kind_grid.setContentsMargins(0, 0, 0, 0)
        kind_grid.setSpacing(5)
        current_kind = plot.get('chart_kind')
        kind_buttons = []
        cols = 4 if len(values) >= 4 else max(1, len(values))
        for idx, k in enumerate(values):
            btn = QToolButton()
            btn.setObjectName('ResultKindCard')
            btn.setMinimumWidth(0)
            btn.setCheckable(True)
            is_cur = (k == current_kind)
            btn.setChecked(is_cur)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setText(_short_kind_label(k))
            btn.setToolTip(tr(chart_kind_label_key(k)))
            btn.setIcon(_chart_kind_icon(k, is_cur))
            btn.setIconSize(QSize(34, 22))
            btn.setFixedHeight(52)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            def _choose_kind(_checked=False, ki=idx, kv=k):
                for bi, (bk, bbtn) in enumerate(kind_buttons):
                    active = (bi == ki)
                    bbtn.setChecked(active)
                    bbtn.setIcon(_chart_kind_icon(bk, active))
                kind_combo.setCurrentIndex(ki)
            btn.clicked.connect(_choose_kind)
            kind_grid.addWidget(btn, idx // cols, idx % cols)
            kind_buttons.append((k, btn))
        kind_lay.addLayout(kind_grid)
        p0_lay.addWidget(kind_card)

        # Card 2: Error bars, point shape & significance
        geom_card, geom_lay = self.make_card(L('误差线、点形与显著性', 'Error, points & comparisons'))
        geom_lay.addLayout(self._make_segment_row(
            L('点形', 'Shape'), style, 'point_shape',
            ['circle', 'square', 'diamond'], [L('● 圆', '●'), L('■ 方', '■'), L('◆ 菱', '◆')],
        ))
        if plot.get('statistics_result', {}).get('plot_data'):
            geom_lay.addLayout(self._make_segment_row(
                L('均值误差线', 'Mean error'), style, 'layout_error',
                ['SEM', 'SD', 'none'], ['SEM', 'SD', L('无', 'None')],
            ))
        comparisons = (
            plot.get('statistics_result', {}).get('comparisons')
            or plot.get('statistics', {}).get('targets', {}).get(plot.get('target'), {}).get('comparisons', [])
        )
        if comparisons:
            comp_row = QHBoxLayout()
            comp_row.setSpacing(8)
            cl = QLabel(L('组间比较', 'Comparisons'))
            cl.setObjectName('ResultEditorFieldLabel')
            comp_row.addWidget(cl)
            comp_row.addWidget(self._make_combo_widget(
                style, 'layout_significance', ['source', 'exact', 'hide'],
                [L('原检验标记', 'Source'), L('已知 P 值', 'Known P values'), L('隐藏', 'Hide')],
            ), 1)
            geom_lay.addLayout(comp_row)
        else:
            no_comp = QLabel(L('没有检验结果，不显示显著性。', 'No comparisons available.'))
            no_comp.setObjectName('ResultEditorMutedBox')
            no_comp.setWordWrap(True)
            geom_lay.addWidget(no_comp)
        p0_lay.addWidget(geom_card)

        # Card 3: Group overview chips
        if group_names:
            grp_card, grp_lay = self.make_card(L('当前数据分组', 'Groups'), f'{len(group_names)} ' + L('组', 'groups'))
            for i, name in enumerate(group_names):
                color = style.get('layout_colors', {}).get(name, colors[i % len(colors)])
                chip = QFrame()
                chip.setObjectName('ResultGroupChip')
                chip_lay = QHBoxLayout(chip)
                chip_lay.setContentsMargins(8, 5, 8, 5)
                chip_lay.setSpacing(8)
                dot = QFrame()
                dot.setFixedSize(12, 12)
                dot.setStyleSheet(f'background:{color}; border:1px solid rgba(255,255,255,0.22); border-radius:3px;')
                name_lbl = QLabel(name)
                name_lbl.setObjectName('ResultGroupChipName')
                chip_lay.addWidget(dot)
                chip_lay.addWidget(name_lbl, 1)
                grp_lay.addWidget(chip)
            p0_lay.addWidget(grp_card)
        p0_lay.addStretch(1)
        self._page_stack.addWidget(p0)

        # ==================== PAGE 1: 风格与配色 ====================
        p1 = QWidget()
        p1_lay = QVBoxLayout(p1)
        p1_lay.setContentsMargins(0, 0, 0, 0)
        p1_lay.setSpacing(10)

        # Card 1: Journal Presets visual cards + My styles
        from core.plotting.style_presets import journal_preset_names, get_journal_preset, plot_style_from_preset
        self.journals = journal_preset_names()
        preset_card, preset_lay = self.make_card(L('期刊风格与个人样式', 'Journal & personal styles'))
        pgrid = QGridLayout()
        pgrid.setContentsMargins(0, 0, 0, 0)
        pgrid.setSpacing(6)
        for idx, jname in enumerate(self.journals):
            pstyle = plot_style_from_preset(get_journal_preset(jname))
            pal = (pstyle.get('series_colors') or [pstyle.get('point_color', '#557a9e')])[:4]
            pbtn = QPushButton()
            pbtn.setObjectName('ResultPresetCard')
            pbtn.setAutoDefault(False)
            pbtn.setFixedHeight(44)
            pbtn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            pbtn.clicked.connect(partial(self.journal_style, idx + 1))
            inner = QVBoxLayout(pbtn)
            inner.setContentsMargins(8, 5, 8, 6)
            inner.setSpacing(4)
            plbl = QLabel(jname)
            plbl.setObjectName('ResultPresetName')
            plbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            inner.addWidget(plbl)
            sw_row = QHBoxLayout()
            sw_row.setContentsMargins(0, 0, 0, 0)
            sw_row.setSpacing(3)
            for hex_c in pal:
                sw = QFrame()
                sw.setFixedHeight(6)
                sw.setStyleSheet(f'background:{hex_c}; border-radius:2px; border:none;')
                sw.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                sw_row.addWidget(sw, 1)
            inner.addLayout(sw_row)
            pgrid.addWidget(pbtn, idx // 2, idx % 2)
        preset_lay.addLayout(pgrid)

        my_row = QHBoxLayout()
        my_row.setSpacing(6)
        my_lbl = QLabel(L('我的样式', 'My styles'))
        my_lbl.setObjectName('ResultEditorFieldLabel')
        preset_combo = QComboBox()
        preset_combo.setFixedHeight(27)
        preset_combo.setMinimumWidth(0)
        preset_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        preset_combo.addItems([L('选择样式', 'Choose style'), *self.presets])
        preset_combo.activated.connect(lambda i: self.use_preset(i))
        my_row.addWidget(my_lbl)
        my_row.addWidget(preset_combo, 1)
        if self.targets is not None:
            save_btn = QPushButton(L('另存…', 'Save…'))
            save_btn.setObjectName('ResultEditorSubBtn')
            save_btn.setAutoDefault(False)
            save_btn.setFixedHeight(27)
            save_btn.setToolTip(L('另存为个人样式', 'Save style as…'))
            save_btn.clicked.connect(self.save_style)
            my_row.addWidget(save_btn)
        preset_lay.addLayout(my_row)
        p1_lay.addWidget(preset_card)

        # Typography and free drawing live in Composer.
        type_card, type_lay = self.make_card(L('线条与数据点', 'Lines and markers'))
        num_grid = QGridLayout()
        num_grid.setContentsMargins(0, 2, 0, 0)
        num_grid.setHorizontalSpacing(8)
        num_grid.setVerticalSpacing(5)
        num_specs = [
            (L('轴线 pt', 'Axis line'), 'axis_line_width', .6, .1, 4, .1),
            (L('柱宽比例', 'Bar width'), 'bar_width_fraction', .58, .05, .98, .05),
            (L('散点 pt²', 'Marker pt²'), 'point_size', 16, 1, 100, 1),
            (L('括号线宽', 'Bracket'), 'bracket_line_width', .7, .1, 4, .1),
        ]
        for idx, (label_txt, key, v, lo, hi, step) in enumerate(num_specs):
            r, c = (idx // 2) * 2, idx % 2
            nl = QLabel(label_txt)
            nl.setObjectName('ResultEditorFieldLabel')
            num_grid.addWidget(nl, r, c)
            num_grid.addWidget(self._make_number_widget(style, key, v, lo, hi, step), r + 1, c)
        type_lay.addLayout(num_grid)
        p1_lay.addWidget(type_card)

        # Card 3: Group colors
        if group_names:
            col_card, col_lay = self.make_card(L('单组配色', 'Series colors'), L('点击改色', 'Click to pick'))
            for i, name in enumerate(group_names):
                color = style.get('layout_colors', {}).get(name, colors[i % len(colors)])
                crow = QHBoxLayout()
                crow.setContentsMargins(0, 0, 0, 0)
                crow.setSpacing(8)
                gl = QLabel(name)
                gl.setObjectName('ResultEditorFieldLabel')
                b = QPushButton(str(color).upper())
                b.setObjectName('ResultSwatchButton')
                b.setAutoDefault(False)
                b.setFixedHeight(26)
                b.setStyleSheet(
                    f'QPushButton#ResultSwatchButton {{ text-align:left; padding:0 10px 0 8px;'
                    f' background:#191512; border:1px solid #4a3f36; border-left:22px solid {color};'
                    f' border-radius:5px; color:#f0eae2; font-family:Consolas,monospace; font-size:11px; }}'
                    f'QPushButton#ResultSwatchButton:hover {{ border-color:#c88360; }}'
                )
                b.clicked.connect(partial(self.choose_color, name, color))
                crow.addWidget(gl, 1)
                crow.addWidget(b, 1)
                col_lay.addLayout(crow)
            p1_lay.addWidget(col_card)
        p1_lay.addStretch(1)
        self._page_stack.addWidget(p1)

        # ==================== PAGE 2: 坐标与标注 ====================
        p2 = QWidget()
        p2_lay = QVBoxLayout(p2)
        p2_lay.setContentsMargins(0, 0, 0, 0)
        p2_lay.setSpacing(10)

        ax_card, ax_lay = self.make_card(L('坐标轴与量程', 'Axes & range'))
        ax_form = QFormLayout()
        ax_form.setContentsMargins(0, 0, 0, 0)
        ax_form.setSpacing(6)
        ax_form.addRow(L('标题', 'Title'), self._make_line_widget(style, 'layout_title'))
        ax_form.addRow(L('纵轴', 'Y label'), self._make_line_widget(style, 'layout_ylabel'))
        ax_form.addRow(L('组名角度', 'Label angle'), self._make_number_widget(style, 'x_tick_rotation', 0, -90, 90, 5))
        ax_lay.addLayout(ax_form)

        chk_row = QHBoxLayout()
        chk_row.setContentsMargins(0, 2, 0, 2)
        chk_row.setSpacing(10)
        grid_chk = QCheckBox(L('水平网格', 'Y grid'))
        grid_chk.setChecked(bool(style.get('layout_grid')))
        grid_chk.toggled.connect(partial(self.change, style, 'layout_grid'))
        frame_chk = QCheckBox(L('完整边框', 'Full frame'))
        frame_chk.setChecked(bool(style.get('layout_frame', False)))
        frame_chk.toggled.connect(partial(self.change, style, 'layout_frame'))
        auto_chk = QCheckBox(L('自动量程', 'Auto range'))
        auto_chk.setChecked(bool(style.get('layout_auto', True)))
        auto_chk.toggled.connect(partial(self.change, style, 'layout_auto'))
        chk_row.addWidget(grid_chk)
        chk_row.addWidget(frame_chk)
        chk_row.addWidget(auto_chk)
        chk_row.addStretch(1)
        ax_lay.addLayout(chk_row)

        lim_grid = QGridLayout()
        lim_grid.setContentsMargins(0, 0, 0, 0)
        lim_grid.setHorizontalSpacing(8)
        lim_grid.setVerticalSpacing(4)
        lmin_lbl = QLabel('Y min'); lmin_lbl.setObjectName('ResultEditorFieldLabel')
        lmax_lbl = QLabel('Y max'); lmax_lbl.setObjectName('ResultEditorFieldLabel')
        spin_min = self._make_number_widget(style, 'layout_min', 0, -1e9, 1e9)
        spin_max = self._make_number_widget(style, 'layout_max', 1, -1e9, 1e9)
        for sp in (spin_min, spin_max):
            sp.setDecimals(5)
            sp.setDisabled(auto_chk.isChecked())
            auto_chk.toggled.connect(sp.setDisabled)
        lim_grid.addWidget(lmin_lbl, 0, 0)
        lim_grid.addWidget(lmax_lbl, 0, 1)
        lim_grid.addWidget(spin_min, 1, 0)
        lim_grid.addWidget(spin_max, 1, 1)
        ax_lay.addLayout(lim_grid)
        p2_lay.addWidget(ax_card)

        # Only Composer copies retain free text editing.
        if self.studio is None:
            note_card, note_lay = self.make_card(L('图内文字标注', 'Annotations'))
            self.notes(style, target_layout=note_lay)
            p2_lay.addWidget(note_card)
        else:
            help_label=QLabel(L('发送到 Composer 后可调整字体、字号并添加文字和图形。',
                                'Use Composer for typography, text and shapes.'))
            help_label.setWordWrap(True)
            p2_lay.addWidget(help_label)
        p2_lay.addStretch(1)
        self._page_stack.addWidget(p2)

    # Independent history and rendering
    def notes(self,style,*,target_layout=None):

        if target_layout is None:
            if hasattr(self, 'card_layout') and self.render_source:
                note_card, target_layout = self.make_card(L('图内文字标注', 'Annotations'))
                self.card_layout.addWidget(note_card)
            else:
                target_layout = None
        if target_layout is not None:
            for i, note in enumerate(style.get('layout_notes', [])):
                item_card = QFrame()
                item_card.setObjectName('ResultNoteItem')
                ilay = QVBoxLayout(item_card)
                ilay.setContentsMargins(8, 7, 8, 7)
                ilay.setSpacing(6)
                top = QHBoxLayout()
                top.setSpacing(6)
                txt = self._make_line_widget(note, 'text')
                txt.setPlaceholderText(L('输入标注文字…', 'Annotation text…'))
                rm = QPushButton(L('移除', 'Remove'))
                rm.setObjectName('ResultEditorMiniBtn')
                rm.setAutoDefault(False)
                rm.setFixedHeight(25)
                rm.clicked.connect(partial(self.note_change, style, i))
                top.addWidget(txt, 1)
                top.addWidget(rm)
                ilay.addLayout(top)
                coords = QGridLayout()
                coords.setContentsMargins(0, 0, 0, 0)
                coords.setHorizontalSpacing(6)
                coords.setVerticalSpacing(2)
                for c, (clbl, ckey, cdef, clo, chi, cstep) in enumerate((
                    ('X', 'x', .5, 0, 1, .02),
                    ('Y ↑', 'y', .9, 0, 1, .02),
                    ('pt', 'size', 8, 3, 48, .5),
                )):
                    lb = QLabel(clbl)
                    lb.setObjectName('ResultEditorFieldLabel')
                    coords.addWidget(lb, 0, c)
                    coords.addWidget(self._make_number_widget(note, ckey, cdef, clo, chi, cstep), 1, c)
                ilay.addLayout(coords)
                target_layout.addWidget(item_card)
            b = QPushButton(L('＋ 添加文字标注', '＋ Add annotation'))
            b.setObjectName('addResultNote')
            b.setProperty('resultAccentAction', True)
            b.setAutoDefault(False)
            b.setFixedHeight(28)
            b.clicked.connect(partial(self.note_change, style, -1))
            target_layout.addWidget(b)
            return

        for i,note in enumerate(style.get('layout_notes',[])):
            self.line(L('文字标注','Annotation'),note,'text')
            self.number('X',note,'x',.5,0,1,.02)
            self.number('Y ↑',note,'y',.9,0,1,.02)
            self.number('pt',note,'size',8,3,48)
            b=QPushButton(L('移除标注','Remove note'))
            b.clicked.connect(partial(self.note_change,style,i))
            self.form.addRow(b)
        b=QPushButton(L('＋ 文字标注','＋ Annotation'))
        b.setObjectName('addResultNote')
        b.clicked.connect(partial(self.note_change,style,-1))
        self.form.addRow(b)

    def note_change(self,style,index,*args):
        if not self.render_source:self.tabs.setCurrentIndex(2)
        notes=list(style.get('layout_notes',[]))
        if index<0:
            notes.append(dict(text='',x=.5,y=.9,size=8))
        else:notes.pop(index)
        self.change(style,'layout_notes',notes)
        self.rebuild()
        if index<0:
            field=self.scroll.widget().findChildren(QLineEdit,'text')[-1]
            self.scroll.ensureWidgetVisible(field)
            field.setFocus()

    def choose_color(self,name,color,*args):
        chosen=QColorDialog.getColor(QColor(color),self)
        if chosen.isValid():
            style=self.state['style']
            self.change(style,'layout_colors',{**style.get('layout_colors',{}),name:chosen.name()})
            self.rebuild()

    def save_style(self):
        name,ok=QInputDialog.getText(self,L('保存样式','Save style'),L('样式名','Name'))
        if ok and name.strip():
            name=name.strip()
            if name in self.presets and QMessageBox.question(self,name,L('覆盖同名样式？','Overwrite style?'))!=QMessageBox.StandardButton.Yes:return
            self.presets[name]=visual(self.state['style'])
            self.prefs.setValue('visual',json.dumps(self.presets))
            self.rebuild()

    def use_preset(self,i):
        if i:
            plot=deepcopy(self.state)
            apply_visual(plot,list(self.presets.values())[i-1])
            self.change(self.state,'style',plot['style'])
            self.rebuild()

    def render(self):
        self.timer.stop()
        try:
            draft=deepcopy(self.state)
            if self.render_source:
                data=self.render_source(draft)
            else:
                apply_visual(draft,draft['style'])
                data=render_plot_payload_bytes(draft,fmt='svg',width_mm=85,height_mm=65)
            self.preview.load(QByteArray(data))
            renderer=self.preview.renderer()
            if not renderer.isValid():raise ValueError(L('无法读取 SVG 图像。','Cannot read the SVG image.'))
            renderer.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            self.result=draft
            self.svg=data
            hint=getattr(self.render_source,'hint','')
            if not self.render_source and draft['style'].get('layout_auto') is False:
                hint=L('请核对自定义量程是否截断数据或显著性标记。','Check that custom limits do not clip values or comparisons.')
            self.status.setText(hint or L('实时矢量预览 · Ctrl+Z 撤销 / Ctrl+Y 重做', 'Live vector preview · Ctrl+Z Undo / Ctrl+Y Redo'))
            self.status.setProperty('statusTone', 'warn' if ('⚠' in hint or '截断' in hint or 'read-only' in hint or '只读' in hint) else 'normal')
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            if self.studio is not None:self.export_button.setEnabled(True)
            self.save.setEnabled(True)
            return True
        except Exception as exc:
            self.status.setText(str(exc))
            self.status.setProperty('statusTone', 'error')
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            if self.studio is not None:self.export_button.setEnabled(False)
            self.save.setEnabled(False)
            return False

    def finish(self):
        if self.studio is not None or not self.render():
            return
        # Only Composer copies need a shelf decision. Cancel keeps the draft open.
        if self.targets is None:
            prompt = QMessageBox(self)
            prompt.setWindowTitle(L('保存回源编辑', 'Save edited panel'))
            prompt.setText(L('素材库中要保留原图吗？', 'Keep the original in the asset shelf?'))
            prompt.setInformativeText(L(
                '保留原图会另存一份新图。替换原图后，素材库只显示新图。两种方式都只更新当前子图，不改其他子图、原始文件或实验数据。',
                'Keep both versions or show only the new one in the shelf. Only this panel changes. Other panels, original files and data stay intact.'))
            keep = prompt.addButton(L('保留原图', 'Keep both'), QMessageBox.ButtonRole.AcceptRole)
            replace = prompt.addButton(L('替换原图', 'Replace'), QMessageBox.ButtonRole.ActionRole)
            cancel = prompt.addButton(L('取消', 'Cancel'), QMessageBox.ButtonRole.RejectRole)
            prompt.setDefaultButton(keep)
            prompt.setEscapeButton(cancel)
            prompt.exec()
            if prompt.clickedButton() not in (keep, replace):
                return
            self.replace_in_shelf = prompt.clickedButton() is replace
            self.saved_asset_name = self.asset_name.text().strip()
        self.accept()
