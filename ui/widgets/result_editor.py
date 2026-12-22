# Shared Layout result inspector. All edits live in a dialog-owned draft.
from copy import deepcopy
from functools import partial
import json
from PyQt6.QtCore import Qt, QSettings, QByteArray, QTimer, QSize, QRectF, QPointF, QSignalBlocker
from PyQt6.QtGui import QColor, QShortcut, QKeySequence, QPainter, QPen, QPixmap, QIcon
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QDialog,QWidget,QTabBar,QSizePolicy,QSplitter,QHBoxLayout,QVBoxLayout,QFormLayout,
    QLineEdit,QDoubleSpinBox,QComboBox,QPushButton,QLabel,QScrollArea,QCheckBox,QSlider,
    QColorDialog,QInputDialog,QMessageBox,QDialogButtonBox,QListWidget,QListWidgetItem,
    QFrame,QGridLayout,QStackedWidget,QToolButton,QGraphicsDropShadowEffect)
from core.chart_payload import kind_availability, render_plot_payload_bytes, chart_kind_label_key
from core.plotting.layout_result import visual, apply_visual, groups, chart_canvas_mm, DEFAULT_CHART_MM, chart_controls_for
from core.utils.i18n import tr
# Lightweight UI translation
from ui.labels import label as L



# Studio preview stage backdrop, vector kind icons, and card helpers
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
    return full.replace(' + ', '+')


def _module_display_name(token: str) -> str:
    key = str(token or '').strip().lower()
    mapping = {
        'qpcr': L('qPCR 工作台', 'qPCR'),
        'cck8': 'CCK-8', 'cck-8': 'CCK-8',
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
        # Balanced studio dimensions, header bar, framed preview, and footer
        self.resize(1120,720)
        # Embedded views must shrink with the central stack.
        if studio is None:self.setMinimumSize(860,560)
        else:self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        
        
        self.state=deepcopy(draft)
        if not renderer:
            style=self.state.setdefault('style',{})
            if self.state.get('assay_fields'):
                from core.analysis.assay_field_layout import field_appearance
                style=self.state['style']=field_appearance(self.state['statistics_result']['plot_data'],style)
            # Prior projects may contain sparse source-level overrides but no explicit key mask.
            if studio is not None and 'layout_local_fields' not in style:
                from ui.controllers.result_editor import records
                saved=dict(records(studio.panel)).get(studio.key,{}).get('style',{})
                if saved:style['layout_local_fields']=sorted(visual(saved))
        self.render_source=renderer
        self.history=[]
        self.future=[]
        self.targets=targets
        self.sync=[]
        self._open_series_key = None
        self.prefs=QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "ScieFig", "LayoutResult")
        self.presets=json.loads(self.prefs.value('visual','{}'))
        self.timer=QTimer(self,singleShot=True,interval=160)
        self.timer.timeout.connect(self.render)
        self.finished.connect(self.timer.stop)
        if studio is not None:
            self.finished.connect(self.deleteLater)

        root=QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)

        primary_title, secondary_title, scope_text, scope_kind = _parse_header_meta(title, targets, renderer)
        header = QFrame()
        header.setObjectName('ResultEditorHeader')
        header.setFixedHeight(44)
        head_lay = QHBoxLayout(header)
        head_lay.setContentsMargins(12, 0, 14, 0)
        head_lay.setSpacing(8)
        self._results_pill_wrap = QWidget()
        pill_row = QHBoxLayout(self._results_pill_wrap)
        pill_row.setContentsMargins(0, 0, 0, 0)
        pill_row.setSpacing(3)
        self._results_pill_slot = QHBoxLayout()
        self._results_pill_slot.setContentsMargins(0, 0, 0, 0)
        self._results_pill_slot.setSpacing(0)
        pill_row.addLayout(self._results_pill_slot)
        self._step_prev_btn = QToolButton()
        self._step_prev_btn.setObjectName('ResultStepBtn')
        self._step_prev_btn.setText('‹')
        self._step_prev_btn.setFixedSize(22, 24)
        self._step_prev_btn.setToolTip(L('上一项结果', 'Previous result'))
        self._step_next_btn = QToolButton()
        self._step_next_btn.setObjectName('ResultStepBtn')
        self._step_next_btn.setText('›')
        self._step_next_btn.setFixedSize(22, 24)
        self._step_next_btn.setToolTip(L('下一项结果', 'Next result'))
        if studio is not None and hasattr(studio, '_step_result'):
            self._step_prev_btn.clicked.connect(lambda: studio._step_result(-1))
            self._step_next_btn.clicked.connect(lambda: studio._step_result(1))
        pill_row.addWidget(self._step_prev_btn)
        pill_row.addWidget(self._step_next_btn)
        self._results_pill_wrap.setVisible(False)
        head_lay.addWidget(self._results_pill_wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        self._header_primary = QLabel(primary_title)
        self._header_primary.setObjectName('ResultEditorTitle')
        head_lay.addWidget(self._header_primary)
        if secondary_title:
            sep = QLabel('/')
            sep.setObjectName('ResultEditorCrumbSep')
            self._header_secondary = QLabel(secondary_title)
            self._header_secondary.setObjectName('ResultEditorSubtitle')
            head_lay.addWidget(sep)
            self._header_secondary.setToolTip(secondary_title)
            self._header_secondary.setMinimumWidth(0)
            head_lay.addWidget(self._header_secondary)
        head_lay.addStretch(1)
        self.modal_style=None
        if studio is None and not renderer:
            from ui.widgets.app_shell import ChartStyleCombo
            from core.plotting.style_presets import journal_preset_names
            head_lay.addWidget(QLabel(L('样式','Style')))
            self.modal_style=ChartStyleCombo(header);self.modal_style.setObjectName('ChartModalStyle')
            self.modal_style.setAccessibleName(L('当前图样式','Current chart style'))
            shell=getattr(parent,'v9_shell',None)
            self.modal_style.bind(self,journal_preset_names(),getattr(shell,'_module_style_name','Nature'))
            head_lay.addWidget(self.modal_style)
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
        self._paper_meta_right = meta_right
        paper_meta.addWidget(meta_left)
        paper_meta.addStretch(1)
        paper_meta.addWidget(meta_right)
        stage_lay.addLayout(paper_meta)
        self._mixed_banner = QLabel()
        self._mixed_banner.setObjectName('ResultMixedScopeBanner')
        self._mixed_banner.setWordWrap(True)
        self._mixed_banner.setVisible(False)
        stage_lay.addWidget(self._mixed_banner)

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

        from ui.widgets.chart_legend import ChartPreview
        self.preview=ChartPreview()
        self.preview.moved.connect(self.move_legend)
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
        self.status.setWordWrap(False)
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
        inspector.setMinimumWidth(310)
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
        for text in (L('图型与数据','Chart'),L('风格与系列','Style && Series'),L('坐标与图例','Axes && Legend')):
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
        from PyQt6.QtWidgets import QBoxLayout
        self.footer_rows = QBoxLayout(QBoxLayout.Direction.LeftToRight,footer)
        self.footer_rows.setContentsMargins(8, 6, 8, 6)
        self.footer_rows.setSpacing(6)
        row=QHBoxLayout()
        row.setSpacing(5)
        self.footer_rows.addLayout(row)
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
        actions = QHBoxLayout()
        actions.setSpacing(5)
        self.footer_rows.addLayout(actions)
        # The embedded result writes through to the project, never to a file.
        self.asset_name=QLineEdit()
        self.asset_name.setMinimumWidth(0)
        self.asset_name.setPlaceholderText(L('素材名称','Asset name'))
        self.asset_name.setToolTip(L('仅更改 Composer 素材名','Name in Composer only'))
        if studio is None:
            row.addWidget(self.asset_name,2)
            row=actions
            button(L('取消','Cancel'),self.reject,'','ResultEditorGhostBtn')
            self.save=button(L('保存并原位更新','Save in place'),self.finish,'','PrimaryButton')
        else:
            row.addWidget(self.asset_name,2)
            row=actions
            self.export_button=button(L('单独导出…','Export…'),studio.export)
            self.asset_name.setText(studio.default_name())
            self.save=button(L('发送到 Composer 素材库','Send to Composer shelf'),studio.send,'','PrimaryButton')
            self.placement_update_button=button(L('更新画布位置…','Update a placement…'),studio.choose_update)
            self.placement_update_button.setObjectName('ComposerUpdatePlacement')
        
        self._page_stack = None
        self.pages = []
        self._sync_history_buttons()
        
        self.rebuild()
        self.render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'footer_rows'):
            from PyQt6.QtWidgets import QBoxLayout
            layout = self.footer_rows
            needed = sum(layout.itemAt(i).sizeHint().width() for i in range(layout.count())) + 168
            direction = QBoxLayout.Direction
            layout.setDirection(direction.TopToBottom if event.size().width() < needed else direction.LeftToRight)

    # Studio inspector card & widget factory helpers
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
        self.change_fields(obj, {key: value})

    def change_fields(self, obj, values):
        # Zero means inherit, not a zero-valued local override.
        inherited={k for k in ('font_family','layout_text_color','layout_type_size_pt','layout_legend_font_size_pt','layout_legend_font_family','layout_legend_text_color','layout_legend_edge_color','bar_fill_color','bar_edge_color','point_face_color','point_edge_color')
                   if k in values and not values[k] and obj is self.state.get('style')}
        if inherited:
            preset=self.presets.get(obj.get('layout_template_name'),{}) if obj.get('layout_template_source')=='personal' else {}
            if inherited.intersection(('font_family','bar_fill_color','bar_edge_color','point_edge_color')):
                from core.plotting.style_presets import get_journal_preset,plot_style_from_preset
                name=obj.get('layout_template_name','Nature') if obj.get('layout_template_source')=='journal' else getattr(getattr(self.studio,'panel',None),'style',{}).get('preset','Nature')
                preset={**plot_style_from_preset(get_journal_preset(name)),**preset}
            values={**values,**{k:preset.get(k,0 if k.endswith('_pt') else '') for k in inherited}}
        if obj is self.state.get('style') and 'layout_colors' in values:
            old=obj.get('layout_colors',{})
            changed={n for n,c in values['layout_colors'].items() if c!=old.get(n)}
            if changed:
                values={**values,'layout_local_color_groups':sorted(self.local_color_groups(obj)|changed)}
        if all(obj.get(k) == v for k,v in values.items()) and not (inherited & set(obj.get("layout_local_fields",()))): return
        # Store only mutable appearance for a source statistic.
        self.history.append(self.snapshot())
        
        self.history=self.history[-60:]
        self.future.clear()
        obj.update(values)
        if obj is self.state.get('style'):
            tracked=set(obj.get('layout_local_fields',()))
            tracked.update(k for k in visual(values) if k in values)
            obj['layout_local_fields']=sorted(tracked-inherited)
        callback=getattr(self, '_refresh_chart_controls', None)
        if callback and any(k in values for k in ('chart_kind','layout_error','layout_significance')): callback()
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
        if self.studio is not None and not self.render_source and self.studio.active():
            self.studio.owner.v9_shell.bind_layout_style(self)
        elif self.modal_style is not None:
            self.modal_style.bind(self,self.modal_style.journals,self.modal_style.module_name)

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
        self._refresh_chart_controls = None
        old=self.scroll.verticalScrollBar().value()
        widget=QWidget()
        widget.setObjectName('ResultEditorBody')
        widget.setMinimumWidth(0)
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if self.render_source:
            # Card-based vertical inspector for Visual/Appearance editors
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
            # Clean 3-page stacked card inspector for chart editor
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

    def local_color_groups(self,style):
        # Only deliberate per-series choices survive a template change. Older projects
        # stored resolved palettes without naming which chips the user actually set.
        colors=style.get('layout_colors') or {}
        if 'layout_local_color_groups' in style:
            return set(style['layout_local_color_groups']) & colors.keys()
        if 'layout_local_fields' in style and 'layout_colors' not in style['layout_local_fields']:
            return set()
        names=groups(self.state)
        if not colors or len(colors)<len(names):
            return set(colors)&set(names)
        from core.plotting.statistics_plot import resolve_statistics_plot_style
        prior=style.get('layout_template_name')
        journal=getattr(getattr(self.studio,'panel',None),'style',{}).get('preset','Nature')
        journal=prior if prior and style.get('layout_template_source')=='journal' else journal
        default=resolve_statistics_plot_style(journal)
        values=(self.presets.get(prior, {}) if style.get('layout_template_source')=='personal' else default)
        prior_map=values.get('layout_colors') or {}
        palette=values.get('series_colors') or default.get('series_colors') or [default['point_color']]
        return {n for i,n in enumerate(names) if n in colors and
                str(colors[n]).lower()!=str(prior_map.get(n,palette[i%len(palette)])).lower()}

    def apply_toolbar_template(self,mode,name,*,reset=False):
        from core.plotting.style_presets import get_journal_preset,plot_style_from_preset
        if mode=='personal':
            values=deepcopy(self.presets[name])
        else:
            values=plot_style_from_preset(get_journal_preset(name))
            colors=values.get('series_colors') or [values['point_color']]
            values['layout_colors']={group:colors[i%len(colors)] for i,group in enumerate(groups(self.state))}
        previous=self.state['style']
        local={k:deepcopy(previous[k]) for k in previous.get('layout_local_fields',[]) if k in previous}
        # Existing projects did not store explicit masks. Preserve their result-local chart settings.
        if 'layout_local_fields' not in previous and self.studio is not None:
            from ui.controllers.result_editor import records
            row=dict(records(self.studio.panel)).get(self.studio.key,{})
            saved=row.get('style',{})
            for k in visual(saved):
                if k in previous:local[k]=deepcopy(previous[k])
        local.pop('layout_colors',None)
        local_groups=self.local_color_groups(previous)
        if reset:
            local={};local_groups=set()
        group_colors={n:previous['layout_colors'][n] for n in local_groups}
        tmp=deepcopy(self.state)
        if reset:
            tmp['style'].pop('layout_series_styles',None)
            # Source titles, legend aliases, experimental references and physical dimensions are not template defaults.
            preserve={'layout_xlabel','layout_ylabel','layout_title','layout_legend_title','layout_legend_aliases'}
            for k in set(visual(previous)) | {'layout_legend_xy','layout_auto_x_ticks'}:
                if k not in preserve:tmp['style'].pop(k,None)
        # Drop the outgoing template's unmatched fields, not unrelated local settings.
        for k in previous.get('layout_template_fields',()):
            if k not in local:tmp['style'].pop(k,None)
        # Resolve the new template for every group first, then overlay only explicit chips.
        default_name=getattr(getattr(self.studio,'panel',None),'style',{}).get('preset','Nature')
        from core.plotting.statistics_plot import resolve_statistics_plot_style
        base=resolve_statistics_plot_style(default_name)
        palette=values.get('series_colors') or base.get('series_colors') or [base['point_color']]
        named=values.get('layout_colors') or {}
        names=groups(self.state)
        resolved={n:group_colors.get(n,named.get(n,palette[i%len(palette)])) for i,n in enumerate(names)}
        if names:values={**values,'layout_colors':resolved}
        apply_visual(tmp,values)
        apply_visual(tmp,local)
        tmp['style'].update(local)
        flags=set(local)
        if group_colors:flags.add('layout_colors')
        tmp['style'].update(layout_template_source=mode,layout_template_name=name,
                            layout_template_fields=sorted(visual(values)),layout_local_fields=sorted(flags),
                            layout_local_color_groups=sorted(group_colors))
        self.change(self.state,'style',tmp['style'])
        self.rebuild()

    def chart_controls(self):
        # Structured V2-reference cards across all 3 chart tabs
        plot=self.state
        style=plot['style']
        kinds,reasons=kind_availability(plot)
        values=[k for k in kinds if k not in reasons]
        from core.plotting.layout_result import series_display_labels
        group_names = list(groups(plot));group_labels=series_display_labels(plot)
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
        def segment(caption,key,values,labels):
            wrapper=QWidget();row=self._make_segment_row(caption,style,key,values,labels)
            row.setContentsMargins(0,0,0,0);wrapper.setLayout(row);geom_lay.addWidget(wrapper)
            return wrapper
        shape_row=segment(L('点形','Shape'),'point_shape',['circle','square','diamond'],
                          [L('● 圆','●'),L('■ 方','■'),L('◆ 菱','◆')])
        raw_error=bool(plot.get('statistics_result',{}).get('plot_data')) and not plot.get('assay_fields') and not plot.get('cck8_series')
        ev,el=(['SEM','SD','none'],['SEM','SD',L('无','None')]) if raw_error else (['source','none'],[L('沿用数据','Source'),L('无','None')])
        error_row=segment(L('误差线','Error bars'),'layout_error',ev,el)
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

        if group_names:
            from ui.widgets.flow_layout import FlowLayout
            grp_card, grp_lay = self.make_card(
                L('数据分组快览', 'Groups'),
                L('点击直达单组样式 →', 'Click to style →'),
            )
            chip_host = QWidget()
            chip_flow = FlowLayout(chip_host, margin=0, h_spacing=5, v_spacing=5)
            for i, name in enumerate(group_names):
                color = style.get('layout_colors', {}).get(name, colors[i % len(colors)])
                disp = group_labels.get(name, name)
                chip = QPushButton(disp)
                chip.setObjectName('ResultQuickSeriesChip')
                chip.setAutoDefault(False)
                chip.setToolTip(f'{disp} ({name})' if disp != name else disp)
                chip.setStyleSheet(
                    f'QPushButton#ResultQuickSeriesChip {{ padding:3px 9px 3px 9px;'
                    f' border-radius:5px; border-left:8px solid {color}; }}'
                )
                def _jump_series(_checked=False, target_name=name):
                    self._open_series_key = target_name
                    self.tabs.setCurrentIndex(1)
                    self.rebuild()
                chip.clicked.connect(_jump_series)
                chip_flow.addWidget(chip)
            grp_lay.addWidget(chip_host)
            p0_lay.addWidget(grp_card)
        p0_lay.addStretch(1)
        self._page_stack.addWidget(p0)

        # ==================== PAGE 1: 风格与系列 ====================
        p1 = QWidget()
        p1_lay = QVBoxLayout(p1)
        p1_lay.setContentsMargins(0, 0, 0, 0)
        p1_lay.setSpacing(10)

        # Templates are selected in the original toolbar Style menu, not repeated here.
        from core.plotting.statistics_plot import resolve_statistics_plot_style
        resolved = resolve_statistics_plot_style(local_override=style)
        type_card, type_lay = self.make_card(L('线条、柱形与数据点', 'Lines, bars & markers'))
        detail_toggle=QToolButton();detail_toggle.setText(L('刻度、边线、误差端帽与括号…','Ticks, outline, error caps && brackets…'))
        detail_toggle.setObjectName('layout_line_details');detail_toggle.setCheckable(True)
        detail_toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        detail_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        detail_toggle.setArrowType(Qt.ArrowType.RightArrow);type_lay.addWidget(detail_toggle)
        detail_box=QWidget();detail_box.setVisible(False);type_lay.addWidget(detail_box)
        detail_toggle.toggled.connect(detail_box.setVisible)
        detail_toggle.toggled.connect(lambda on:detail_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
        grid = QGridLayout(detail_box)
        grid.setContentsMargins(0,2,0,0)
        grid.setHorizontalSpacing(8)
        essential=QFormLayout();essential.setSpacing(6);type_lay.insertLayout(1,essential)
        props = [
            ('bar_width_fraction',L('柱宽 / 组距','Width / group'),.58,.05,.98,.05),
            ('frequency_bar_width_fraction',L('柱宽 / 分箱','Width / bin'),.8,.05,.98,.05),
            ('line_width',L('折线宽 pt','Series line (pt)'),1.2,.1,6,.1),
            ('point_size',L('数据点 pt²','Marker (pt²)'),16,1,100,1),
            ('axis_line_width', L('坐标轴粗细 pt','Axis line (pt)'), .6,.1,4,.1),
            ('tick_width',L('刻度线宽 pt','Tick line (pt)'),.6,.1,4,.1),
            ('tick_length',L('刻度长度 pt','Tick length (pt)'),3,0,14,.5),
            ('bar_line_width',L('图形边线 pt','Outline (pt)'),.9,0,6,.1),
            ('sem_line_width',L('误差线宽 pt','Error line (pt)'),.8,.1,6,.1),
            ('sem_cap_size',L('端帽长度 pt','Cap length (pt)'),3,0,12,.5),
            ('sem_cap_thick',L('端帽线宽 pt','Cap line (pt)'),.8,.1,6,.1),
            ('bracket_line_width',L('显著性括号 pt','Bracket (pt)'),.7,.1,4,.1),
        ]
        essential_keys = ('bar_width_fraction','frequency_bar_width_fraction','point_size','line_width','axis_line_width')
        widgets = {}
        essential_rows = {}
        for key,caption,default,lo,hi,step in props:
            lb = QLabel(caption); lb.setObjectName('ResultEditorFieldLabel')
            field=self._make_number_widget(style,key,resolved.get(key,default),lo,hi,step)
            widgets[key]=(lb,field)
            if key in essential_keys:
                row_wrap = QWidget()
                rl = QHBoxLayout(row_wrap)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(6)
                scale = round(1.0 / step) if step < 1 else 1
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setObjectName('ResultInlineSlider')
                slider.setRange(int(round(lo * scale)), int(round(hi * scale)))
                slider.setValue(int(round(field.value() * scale)))
                slider.valueChanged.connect(lambda iv, sp=field, sc=scale: sp.setValue(iv / sc) if abs(sp.value() - iv / sc) > 1e-6 else None)
                field.valueChanged.connect(lambda fv, sl=slider, sc=scale: (sl.blockSignals(True), sl.setValue(int(round(fv * sc))), sl.blockSignals(False)))
                field.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                field.setFixedWidth(78)
                field.setProperty('compactSpin', True)
                rl.addWidget(slider, 1)
                rl.addWidget(field, 0)
                essential.addRow(lb, row_wrap)
                essential_rows[key] = row_wrap
        from ui.widgets.chart_legend import color_picker
        artist_toggle=QToolButton();artist_toggle.setObjectName('layout_artist_details');artist_toggle.setCheckable(True)
        artist_toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        artist_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);artist_toggle.setArrowType(Qt.ArrowType.RightArrow)
        type_lay.addWidget(artist_toggle);artist_box=QWidget();type_lay.addWidget(artist_box);artist_box.hide()
        artist_toggle.toggled.connect(artist_box.setVisible)
        artist_toggle.toggled.connect(lambda on:artist_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
        af=QFormLayout(artist_box);af.setContentsMargins(0,2,0,0);artist_widgets={}
        def arow(key,text,widget):
            af.addRow(text,widget);artist_widgets[key]=widget
        bar_mode=QComboBox();bar_mode.setObjectName('bar_use_series_colors')
        bar_mode.addItem(L('按组配色','Series colors'),True);bar_mode.addItem(L('统一填色','Single color'),False)
        mode_parent=set(style.get('layout_local_fields',()))|set(style.get('layout_template_fields',()))
        enabled=style.get('bar_use_series_colors',True) if 'bar_use_series_colors' in mode_parent else (
            True if (plot.get('cck8_series') or plot.get('chart_kind')=='frequency_bar' or style.get('layout_colors')) else resolved.get('bar_use_series_colors',False))
        bar_mode.setCurrentIndex(0 if enabled else 1)
        bar_mode.currentIndexChanged.connect(lambda _:self.change(style,'bar_use_series_colors',bar_mode.currentData()))
        arow('bar_use_series_colors',L('柱填充','Bar fill'),bar_mode)
        def set_artist_color(key, value):
            if key=='bar_fill_color' and value:
                self.change_fields(style,{key:value,'bar_use_series_colors':False})
            else:
                self.change(style,key,value)
        for k,zh,en in [('bar_fill_color','柱填充色','Bar color'),('bar_edge_color','柱边框色','Bar outline'),
                        ('point_face_color','点填充色','Marker fill'),('point_edge_color','点描边色','Marker edge')]:
            widget=color_picker(k,style.get(k) if k in mode_parent else '',lambda v,key=k:set_artist_color(key,v),L('跟随模板','From template'))
            arow(k,L(zh,en),widget)
        artist_widgets['bar_fill_color'].setEnabled(not enabled)
        bar_mode.currentIndexChanged.connect(lambda _:artist_widgets['bar_fill_color'].setEnabled(not bar_mode.currentData()))
        for k,zh,en,d,hi,step in [('bar_alpha','柱不透明度','Bar opacity',1.,1.,.05),('point_alpha','点不透明度','Marker opacity',1.,1.,.05),('point_line_width','点描边 pt','Marker edge (pt)',.35,6.,.1)]:
            spin=self._make_number_widget(style,k,resolved.get(k,d),0,hi,step);arow(k,L(zh,en),spin)
        p1_lay.insertWidget(0,type_card)

        canvas, canvas_lay = self.make_card(L('图幅与文字', 'Canvas and text'))
        exact = QCheckBox(L('精确尺寸 (mm)', 'Exact size (mm)'))
        exact.setObjectName('layout_fixed_canvas')
        dims = chart_canvas_mm(style)
        exact.setChecked(dims is not None)
        # Place exact-size checkbox cleanly on card header row to save vertical space
        canvas_head = canvas_lay.itemAt(0).layout()
        if canvas_head is not None:
            canvas_head.addStretch(1)
            canvas_head.addWidget(exact)
        cf = QFormLayout()
        cf.setSpacing(6)
        lock = QCheckBox(L('锁', 'L'))
        lock.setObjectName('layout_lock_aspect')
        lock.setToolTip(L('锁定宽高比例', 'Lock aspect ratio'))
        lock.setAccessibleName(L('锁定比例', 'Lock aspect ratio'))
        lock.setChecked(bool(style.get('layout_lock_aspect',False)))
        spins = []
        metric=QWidget();metric_row=QHBoxLayout(metric);metric_row.setContentsMargins(0,0,0,0);metric_row.setSpacing(5)
        def set_dims(axis, value):
            pair = [s.value() for s in spins]
            previous = chart_canvas_mm(style) or DEFAULT_CHART_MM
            if lock.isChecked():
                ratio = previous[1-axis]/previous[axis]
                low, high = max(15.,15./ratio), min(300.,300./ratio)
                pair[axis] = max(low, min(high, value))
                pair[1-axis] = pair[axis] * ratio
                for s,v in zip(spins,pair):
                    with QSignalBlocker(s): s.setValue(v)
            self.change_fields(style, dict(zip(('layout_width_mm','layout_height_mm'),[s.value() for s in spins])))
        for idx,(key,caption) in enumerate((('layout_width_mm',L('宽 mm','Width (mm)')),('layout_height_mm',L('高 mm','Height (mm)')))):
            spin=QDoubleSpinBox();spin.setObjectName(key);spin.setRange(15,300);spin.setDecimals(2)
            spin.setValue((dims or DEFAULT_CHART_MM)[idx]);spin.setEnabled(exact.isChecked())
            spin.setPrefix((L('宽','W') if idx==0 else L('高','H'))+' ');spin.setSuffix(' mm');spin.setDecimals(1)
            spin.setMinimumWidth(0);spin.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            spin.setAccessibleName(caption);spin.valueChanged.connect(partial(set_dims,idx));spins.append(spin)
        metric_row.addWidget(spins[0], 1)
        metric_row.addWidget(lock, 0)
        metric_row.addWidget(spins[1], 1)
        cf.addRow(metric)
        size_presets = QHBoxLayout()
        size_presets.setContentsMargins(0, 0, 0, 0)
        size_presets.setSpacing(4)
        for pw, ph, plbl in ((85.0, 65.0, '85×65'), (105.0, 72.0, '105×72'), (62.0, 52.0, '62×52')):
            chip = QPushButton(plbl + ' mm')
            chip.setObjectName('ResultMiniChip')
            chip.setAutoDefault(False)
            def _pick_size(_checked=False, w_mm=pw, h_mm=ph):
                with QSignalBlocker(exact):
                    exact.setChecked(True)
                for s, val in zip(spins, (w_mm, h_mm)):
                    s.setEnabled(True)
                    with QSignalBlocker(s):
                        s.setValue(val)
                lock.setEnabled(True)
                self.change_fields(style, {'layout_width_mm': w_mm, 'layout_height_mm': h_mm})
            chip.clicked.connect(_pick_size)
            size_presets.addWidget(chip)
        size_presets.addStretch(1)
        cf.addRow(size_presets)
        def toggle_size(on):
            for s in spins:s.setEnabled(on)
            lock.setEnabled(on)
            self.change_fields(style,dict(zip(('layout_width_mm','layout_height_mm'),[s.value() if on else None for s in spins])))
        lock.setEnabled(exact.isChecked())
        lock.toggled.connect(partial(self.change,style,'layout_lock_aspect'))
        exact.toggled.connect(toggle_size)
        from ui.widgets.chart_legend import family_picker,color_picker
        own=set(style.get('layout_local_fields',()))
        family=family_picker('font_family',style.get('font_family') if 'font_family' in own else '',
                             lambda v:self.change(style,'font_family',v),L('跟随模板','From template'))
        cf.addRow(L('字体','Font'),family)
        font=self._make_number_widget(style,'layout_type_size_pt',0,0,36,.5)
        font.setSpecialValueText(L('跟随模板','Template'))
        if 'layout_type_size_pt' not in style.get('layout_local_fields',()):
            with QSignalBlocker(font):font.setValue(0)
        cf.addRow(L('图中文字 pt','Text size (pt)'),font)
        ink=color_picker('layout_text_color',style.get('layout_text_color') if 'layout_text_color' in own else '',
                         lambda v:self.change(style,'layout_text_color',v),L('跟随模板','From template'))
        cf.addRow(L('文字颜色','Text color'),ink)
        canvas_lay.addLayout(cf);p1_lay.insertWidget(0,canvas)

        # Card 3: Inline Expandable Per-Series Styles (with 12 fill patterns + per-group marker shape!)
        drawer_bar_rows = []
        drawer_pts_rows = []
        drawer_bar_hints = []
        if group_names:
            col_card, col_lay = self.make_card(L('分系列样式','Series styles'),L('点组名就地展开','Click to expand'))
            all_series_styles = style.get('layout_series_styles') or {}
            local_color_set = self.local_color_groups(style)
            hatch_specs = [
                ('solid', '■', L('实心', 'Solid')), ('none', '□', L('空心', 'Hollow')),
                ('/', '/', L('正斜纹', 'Diag /')), (chr(92), chr(92), L('反斜纹', 'Diag \\')),
                ('x', '×', L('交叉纹', 'Cross')), ('.', '·', L('细点纹', 'Dots')),
                ('-', '─', L('横条纹', 'Horiz')), ('|', '│', L('竖条纹', 'Vert')),
                ('+', '+', L('方格纹', 'Grid')), ('//', '//', L('密斜纹', 'Dense /')),
                (chr(92)*2, chr(92)*2, L('密反斜', 'Dense \\')), ('o', '○', L('圆圈纹', 'Circles')),
            ]
            for i, name in enumerate(group_names):
                color = style.get('layout_colors', {}).get(name, colors[i % len(colors)])
                disp = group_labels.get(name, name)
                cur_s = dict(all_series_styles.get(name) or {})
                is_open = (self._open_series_key == name)

                s_card = QFrame()
                s_card.setObjectName('ResultSeriesCard')
                s_card.setProperty('expanded', is_open)
                s_lay = QVBoxLayout(s_card)
                s_lay.setContentsMargins(0, 0, 0, 0)
                s_lay.setSpacing(0)

                head_w = QWidget()
                crow = QHBoxLayout(head_w)
                crow.setContentsMargins(8, 5, 8, 5)
                crow.setSpacing(7)
                gl = QLabel(disp)
                gl.setObjectName('ResultEditorFieldLabel')
                gl.setToolTip(f'{disp} ({name})' if disp != name else disp)
                gl.setMinimumWidth(0)
                gl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

                badges = []
                if cur_s.get('bar_fill_pattern') and cur_s.get('bar_fill_pattern') != 'solid':
                    badges.append(str(cur_s['bar_fill_pattern']))
                if cur_s.get('point_shape'):
                    badges.append({'circle':'●','square':'■','diamond':'◆'}.get(cur_s['point_shape'], ''))
                tag_txt = ' '.join(b for b in badges if b) or (str(color).upper() if name in local_color_set else L('默认','Auto'))

                b = QPushButton(f'{tag_txt}  {"▴" if is_open else "▾"}')
                b.setObjectName('ResultSwatchButton')
                b.setAutoDefault(False)
                b.setFixedHeight(25)
                b.setStyleSheet(
                    f'QPushButton#ResultSwatchButton {{ text-align:left; padding:0 8px 0 7px;'
                    f' background:#191512; border:1px solid #4a3f36; border-left:18px solid {color};'
                    f' border-radius:5px; color:#f0eae2; font-family:Consolas,monospace; font-size:10.5px; }}'
                    f'QPushButton#ResultSwatchButton:hover {{ border-color:#c88360; }}'
                )
                b.setProperty('seriesKey', name)
                b.setToolTip(L('展开/收起本组样式', 'Expand/collapse this series style'))
                def _toggle_series(_checked=False, target_name=name):
                    self._open_series_key = None if self._open_series_key == target_name else target_name
                    self.rebuild()
                b.clicked.connect(_toggle_series)
                crow.addWidget(gl, 1)
                crow.addWidget(b, 0)
                s_lay.addWidget(head_w)

                if is_open:
                    drawer = QFrame()
                    drawer.setObjectName('ResultSeriesDrawer')
                    dlay = QVBoxLayout(drawer)
                    dlay.setContentsMargins(9, 8, 9, 8)
                    dlay.setSpacing(7)
                    dform = QFormLayout()
                    dform.setContentsMargins(0, 0, 0, 0)
                    dform.setSpacing(6)

                    # 1) Series color
                    cur_explicit = color if name in local_color_set else ''
                    cp = color_picker(f'inline_color_{i}', cur_explicit,
                                      lambda v, nm=name: self._apply_series_inline(nm, color_val=v or None),
                                      L('跟随模板', 'From template'))
                    dform.addRow(L('系列颜色', 'Color'), cp)

                    # 2) Bar fill pattern (12 patterns in compact 6x2 grid) + Bar outline (toggled live by refresh_props)
                    uhint = QLabel(L('提示：当前为“统一填色”，切回“按组配色”后系列色作用于柱面。',
                                     'Single-color mode active; switch Bar fill to Series colors to tint bars.'))
                    uhint.setObjectName('ResultEditorMutedBox')
                    uhint.setWordWrap(True)
                    dlay.addWidget(uhint)
                    drawer_bar_hints.append(uhint)
                    h_wrap = QWidget()
                    h_grid = QGridLayout(h_wrap)
                    h_grid.setContentsMargins(0, 0, 0, 0)
                    h_grid.setSpacing(3)
                    cur_pat = cur_s.get('bar_fill_pattern') or 'solid'
                    for hidx, (hkey, hsym, htip) in enumerate(hatch_specs):
                        hb = QPushButton(hsym)
                        hb.setObjectName('ResultHatchBtn')
                        hb.setCheckable(True)
                        hb.setChecked(cur_pat == hkey)
                        hb.setAutoDefault(False)
                        hb.setToolTip(htip)
                        hb.clicked.connect(lambda _c=False, nm=name, hk=hkey: self._apply_series_inline(
                            nm, updates={'bar_fill_pattern': hk} if hk != 'solid' else {}, clear_keys=('bar_fill_pattern',) if hk == 'solid' else ()
                        ))
                        h_grid.addWidget(hb, hidx // 6, hidx % 6)
                    dform.addRow(L('填充纹理', 'Fill'), h_wrap)
                    drawer_bar_rows.append((dform, h_wrap))

                    ec = color_picker(f'inline_edge_{i}', cur_s.get('bar_edge_color', ''),
                                      lambda v, nm=name: self._apply_series_inline(
                                          nm, updates={'bar_edge_color': v} if v else {}, clear_keys=('bar_edge_color',) if not v else ()
                                      ), L('跟随图表', 'From chart'))
                    dform.addRow(L('边框颜色', 'Outline'), ec)
                    drawer_bar_rows.append((dform, ec))

                    ew = QDoubleSpinBox()
                    ew.setFixedHeight(25)
                    ew.setRange(-0.1, 6.0)
                    ew.setDecimals(2)
                    ew.setSingleStep(0.1)
                    ew.setSpecialValueText(L('跟随图表', 'From chart'))
                    ew.setSuffix(' pt')
                    ew.setValue(float(cur_s.get('bar_line_width', -0.1)))
                    ew.valueChanged.connect(lambda v, nm=name: self._apply_series_inline(
                        nm, updates={'bar_line_width': float(v)} if v >= 0 else {}, clear_keys=('bar_line_width',) if v < 0 else ()
                    ))
                    dform.addRow(L('边框粗细', 'Outline pt'), ew)
                    drawer_bar_rows.append((dform, ew))

                    # 3) Per-series marker shape (works for grouped bars, dots, lines, CCK-8, scratch/transwell single bars!)
                    p_seg = QFrame()
                    p_seg.setObjectName('ResultEditorSegBar')
                    p_lay = QHBoxLayout(p_seg)
                    p_lay.setContentsMargins(2, 2, 2, 2)
                    p_lay.setSpacing(2)
                    cur_ps = cur_s.get('point_shape')
                    for pval, plbl in ((None, L('跟随','Auto')), ('circle', '●'), ('square', '■'), ('diamond', '◆')):
                        pb = QPushButton(plbl)
                        pb.setObjectName('ResultEditorSegBtn')
                        pb.setCheckable(True)
                        pb.setChecked(cur_ps == pval)
                        pb.setFixedHeight(22)
                        pb.setAutoDefault(False)
                        pb.clicked.connect(lambda _c=False, nm=name, pv=pval: self._apply_series_inline(
                            nm, updates={'point_shape': pv} if pv else {}, clear_keys=('point_shape',) if not pv else ()
                        ))
                        p_lay.addWidget(pb, 1)
                    dform.addRow(L('本组点形', 'Marker'), p_seg)
                    drawer_pts_rows.append((dform, p_seg))

                    dlay.addLayout(dform)
                    foot = QHBoxLayout()
                    foot.addStretch(1)
                    rst = QPushButton(L('本组恢复默认', 'Reset series'))
                    rst.setObjectName('ResultMiniChip')
                    rst.setAutoDefault(False)
                    rst.clicked.connect(lambda _c=False, nm=name: self._apply_series_inline(nm, reset=True))
                    foot.addWidget(rst)
                    dlay.addLayout(foot)
                    s_lay.addWidget(drawer)

                col_lay.addWidget(s_card)
            p1_lay.addWidget(col_card)
        p1_lay.addStretch(1)
        self._page_stack.addWidget(p1)

        # ==================== PAGE 2: 坐标与图例 ====================
        p2 = QWidget()
        p2_lay = QVBoxLayout(p2)
        p2_lay.setContentsMargins(0, 0, 0, 0)
        p2_lay.setSpacing(10)

        ax_card, ax_lay = self.make_card(L('坐标轴与量程', 'Axes & range'))
        ax_form = QFormLayout()
        ax_form.setContentsMargins(0, 0, 0, 0)
        ax_form.setSpacing(6)
        ax_form.addRow(L('标题', 'Title'), self._make_line_widget(style, 'layout_title'))
        ax_form.addRow(L('横轴', 'X label'), self._make_line_widget(style, 'layout_xlabel'))
        ax_form.addRow(L('纵轴', 'Y label'), self._make_line_widget(style, 'layout_ylabel'))
        from core.plotting.layout_result import auto_x_rotation
        ang_wrap = QWidget()
        ang_row = QHBoxLayout(ang_wrap)
        ang_row.setContentsMargins(0, 0, 0, 0)
        ang_row.setSpacing(4)
        angle=QDoubleSpinBox();angle.setObjectName('x_tick_rotation');angle.setDecimals(0);angle.setFixedHeight(26)
        angle.setRange(-91,90);angle.setSpecialValueText(L('自动','Auto'));angle.setSuffix('°')
        angle.setValue(-91 if auto_x_rotation(style) else style.get('x_tick_rotation',0))
        angle.valueChanged.connect(lambda v:self.change_fields(style,{'x_tick_rotation':0 if v==-91 else float(v),'layout_auto_x_ticks':v==-91}))
        ang_row.addWidget(angle, 1)
        for aval, albl in ((-91, L('自动','Auto')), (0, '0°'), (30, '30°'), (45, '45°')):
            ab = QPushButton(albl)
            ab.setObjectName('ResultMiniChip')
            ab.setAutoDefault(False)
            ab.clicked.connect(lambda _c=False, v=aval, sp=angle: sp.setValue(v))
            ang_row.addWidget(ab, 0)
        ax_form.addRow(L('横轴角度','Label angle'), ang_wrap)

        y_step_spin = QDoubleSpinBox()
        y_step_spin.setObjectName('layout_y_tick_step')
        y_step_spin.setFixedHeight(26)
        y_step_spin.setRange(0.0, 1e9)
        y_step_spin.setDecimals(4)
        y_step_spin.setSingleStep(0.5)
        y_step_spin.setSpecialValueText(L('自动', 'Auto'))
        y_step_spin.setValue(float(style.get('layout_y_tick_step') or 0.0))
        y_step_spin.setToolTip(L('设置纵轴主刻度步长；0 为自动分段。', 'Major Y-axis tick interval; 0 = automatic.'))
        y_step_spin.valueChanged.connect(lambda v: self.change(style, 'layout_y_tick_step', float(v) if v > 0 else 0.0))
        ax_form.addRow(L('主刻度步长', 'Y tick step'), y_step_spin)

        minor_seg = self._make_segment_row(
            '', style, 'layout_y_minor_ticks',
            [0, 1, 3, 4], [L('无', 'Off'), '2×', '4×', '5×'],
        )
        # Hide empty leading label inside segment row so QFormLayout renders label cleanly
        if minor_seg.count() >= 2:
            minor_seg.itemAt(0).widget().hide()
            minor_w = QWidget()
            minor_w.setLayout(minor_seg)
            minor_w.setToolTip(L('每两个主刻度之间细分的小刻度段数', 'Minor tick subdivisions per major interval'))
            ax_form.addRow(L('次刻度分段', 'Minor ticks'), minor_w)
        from ui.widgets.chart_legend import LegendOptions
        legend=LegendOptions(self,style);self.legend_options=legend
        ax_form.addRow(L('图例','Legend'),legend)
        def refresh_props():
            active_keys=chart_controls_for(plot)
            kind=plot.get('chart_kind','bar_dot')
            # Match historical artist defaults without writing them back as local edits.
            tracked=set(style.get('layout_local_fields',()))|set(style.get('layout_template_fields',()))
            defaults={'bar_alpha':.78 if plot.get('cck8_series') else (.85 if kind=='frequency_bar' or kind.startswith('violin') else 1.)}
            if kind in ('line','frequency_line') and 'point_line_width' not in tracked:
                from matplotlib import rcParams
                defaults['point_line_width']=float(rcParams['lines.markeredgewidth'])
            else:defaults['point_line_width']=style.get('point_line_width',resolved.get('point_line_width',.35))
            for key,value in defaults.items():
                if key=='bar_alpha':value=style.get(key,resolved.get(key,value))
                control=artist_widgets[key];blocked=control.blockSignals(True)
                try:control.setValue(float(value))
                finally:control.blockSignals(blocked)
            shape_row.setVisible('point_shape' in active_keys)
            error_row.setVisible('error_selector' in active_keys)
            geom_card.setVisible(bool(comparisons or 'point_shape' in active_keys or 'error_selector' in active_keys))
            active_index=0
            for key,(label,field) in widgets.items():
                if key in essential_keys:
                    if key=='bar_width_fraction':
                        kind=plot.get('chart_kind','bar_dot');label.setText(L('箱体宽 / 组距','Box width') if kind.startswith('box') else (L('小提琴宽 / 组距','Violin width') if kind.startswith('violin') else L('柱宽 / 组距','Bar width')))
                    show = key in active_keys
                    field.setVisible(show)
                    essential.setRowVisible(essential_rows[key], show)
                    continue
                grid.removeWidget(label);grid.removeWidget(field)
                show=key in active_keys
                label.setVisible(show);field.setVisible(show)
                if show:
                    r,c=2*(active_index//2),active_index%2
                    grid.addWidget(label,r,c);grid.addWidget(field,r+1,c);active_index+=1
            show_bar='bar_alpha' in active_keys;show_point='point_alpha' in active_keys
            artist_toggle.setVisible(show_bar or show_point)
            artist_toggle.setText(L('柱与点外观…','Bars and markers…') if show_bar and show_point else L('柱外观…','Bar appearance…') if show_bar else L('点外观…','Marker appearance…'))
            artist_box.setVisible((show_bar or show_point) and artist_toggle.isChecked())
            for key,widget in artist_widgets.items():af.setRowVisible(widget,key in active_keys)
            drawer_has_bars = 'bar_fill_color' in active_keys
            drawer_has_pts = 'point_shape' in active_keys
            for uh in drawer_bar_hints:
                uh.setVisible(drawer_has_bars and bar_mode.currentData() is False)
            for df, w_item in drawer_bar_rows:
                df.setRowVisible(w_item, drawer_has_bars)
            for df, w_item in drawer_pts_rows:
                df.setRowVisible(w_item, drawer_has_pts)
            legend.refresh();ax_form.setRowVisible(legend, 'layout_legend' in active_keys and legend.series.count()>0)
        self._refresh_chart_controls=refresh_props
        refresh_props()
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

        lim_wrap = QWidget()
        lim_grid = QGridLayout(lim_wrap)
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
        lim_wrap.setVisible(not auto_chk.isChecked())
        auto_chk.toggled.connect(lambda on: lim_wrap.setVisible(not on))
        ax_lay.addWidget(lim_wrap)
        p2_lay.addWidget(ax_card)

        # Only Composer copies retain free text editing.
        if self.studio is None:
            note_card, note_lay = self.make_card(L('图内文字标注', 'Annotations'))
            self.notes(style, target_layout=note_lay)
            p2_lay.addWidget(note_card)
        else:
            help_label=QLabel(L('字号在“风格与系列”中设置。自由标注和图形可在 Composer 中添加。',
                                'Change text size under Style & Series. Add free text and shapes in Composer.'))
            help_label.setWordWrap(True)
            p2_lay.addWidget(help_label)
        
        p2_lay.addStretch(1)
        self._page_stack.addWidget(p2)
        

    # Independent history and rendering
    def notes(self,style,*,target_layout=None):
        # Compact annotation mini-cards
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

    def set_results_pill_visible(self, visible: bool) -> None:
        if hasattr(self, '_results_pill_wrap'):
            self._results_pill_wrap.setVisible(bool(visible))

    def set_mixed_scope_notice(self, badge_text: str, detail_text: str) -> None:
        if hasattr(self, '_scope_badge'):
            self._scope_badge.setText(badge_text)
            self._scope_badge.setToolTip(detail_text)
            self._scope_badge.setProperty('scopeKind', 'mixed')
            self._scope_badge.style().unpolish(self._scope_badge)
            self._scope_badge.style().polish(self._scope_badge)
        if hasattr(self, '_mixed_banner'):
            self._mixed_banner.setText(detail_text)
            self._mixed_banner.setVisible(True)

    def _apply_series_inline(self, name, *, updates=None, clear_keys=(), color_val='__KEEP__', reset=False):
        from core.plotting.statistics_plot import resolve_statistics_plot_style
        style = self.state['style']
        groups_local = self.local_color_groups(style)
        nxt = deepcopy(style)
        mapping = dict(nxt.get('layout_series_styles') or {})
        cur = dict(mapping.get(name) or {})
        if reset:
            cur.clear()
            color_val = None
        else:
            for k in clear_keys:
                cur.pop(k, None)
            if updates:
                cur.update(updates)
        if cur:
            mapping[name] = cur
        else:
            mapping.pop(name, None)
        if mapping:
            nxt['layout_series_styles'] = mapping
        else:
            nxt.pop('layout_series_styles', None)
        if color_val != '__KEEP__':
            colors_map = dict(style.get('layout_colors') or {})
            if color_val:
                colors_map[name] = color_val
                groups_local.add(name)
            else:
                groups_local.discard(name)
                owner = getattr(getattr(self.studio, 'panel', None), 'style', {}).get('preset', 'Nature')
                journal = style.get('layout_template_name', owner) if style.get('layout_template_source') == 'journal' else owner
                preset = resolve_statistics_plot_style(journal)
                if style.get('layout_template_source') == 'personal':
                    preset.update(self.presets.get(style.get('layout_template_name'), {}))
                pal = preset.get('series_colors') or [preset.get('point_color', '#557a9e')]
                all_names = groups(self.state)
                idx = all_names.index(name) if name in all_names else 0
                colors_map[name] = (preset.get('layout_colors') or {}).get(name, pal[idx % len(pal)])
            nxt['layout_colors'] = colors_map
            nxt['layout_local_color_groups'] = sorted(groups_local)
            flags = set(nxt.get('layout_local_fields', ()))
            if groups_local:
                flags.add('layout_colors')
            else:
                flags.discard('layout_colors')
            nxt['layout_local_fields'] = sorted(flags)
        if nxt == style:
            return
        self.change(self.state, 'style', nxt)
        self.rebuild()

    def edit_series_style(self,name,color,*_):
        from ui.widgets.chart_series_style import edit_series
        from core.plotting.layout_result import series_display_labels
        from core.plotting.statistics_plot import resolve_statistics_plot_style
        style=self.state['style'];groups_local=self.local_color_groups(style)
        current=(style.get('layout_series_styles') or {}).get(name,{})
        keys=chart_controls_for(self.state)
        old_color=color if name in groups_local else None
        fill_mode=self.findChild(QComboBox,'bar_use_series_colors')
        res=edit_series(self,series_display_labels(self.state).get(name,name),current,old_color,color,
                        bars='bar_fill_color' in keys,points='point_shape' in keys,
                        uniform_bars=fill_mode is not None and fill_mode.currentData() is False)
        if res is None:return
        per_group,chosen=res
        if per_group==current and chosen==old_color:return
        nxt=deepcopy(style);mapping=nxt.get('layout_series_styles',{})
        if per_group:mapping[name]=per_group
        else:mapping.pop(name,None)
        if mapping:nxt['layout_series_styles']=mapping
        else:nxt.pop('layout_series_styles',None)
        if chosen!=old_color:
            colors=dict(style.get('layout_colors') or {})
            if chosen:
                colors[name]=chosen;groups_local.add(name)
            else:
                groups_local.discard(name)
                owner=getattr(getattr(self.studio,'panel',None),'style',{}).get('preset','Nature')
                journal=style.get('layout_template_name',owner) if style.get('layout_template_source')=='journal' else owner
                preset=resolve_statistics_plot_style(journal)
                if style.get('layout_template_source')=='personal':preset.update(self.presets.get(style.get('layout_template_name'),{}))
                pal=preset.get('series_colors') or [preset.get('point_color','#557a9e')]
                colors[name]=(preset.get('layout_colors') or {}).get(name,pal[groups(self.state).index(name)%len(pal)])
            nxt['layout_colors']=colors;nxt['layout_local_color_groups']=sorted(groups_local)
            flags=set(nxt.get('layout_local_fields',()))
            if groups_local:flags.add('layout_colors')
            else:flags.discard('layout_colors')
            nxt['layout_local_fields']=sorted(flags)
        self.change(self.state,'style',nxt);self.rebuild()

    def choose_color(self,name,color,*args):
        chosen=QColorDialog.getColor(QColor(color),self)
        if chosen.isValid():
            style=self.state['style']
            self.change_fields(style,{'layout_colors':{**style.get('layout_colors',{}),name:chosen.name()},
                                     'layout_local_color_groups':sorted(self.local_color_groups(style)|{name})})
            self.rebuild()

    def move_legend(self,x,y):
        style=self.state['style']
        self.change_fields(style,{'layout_legend':'free','layout_legend_xy':[x,y]})
        controls=getattr(self,'legend_options',None)
        if controls is not None:controls.sync_position()
        self.render()

    def save_style(self):
        name,ok=QInputDialog.getText(self,L('保存样式','Save style'),L('样式名','Name'))
        if ok and name.strip():
            name=name.strip()
            if name in self.presets and QMessageBox.question(self,name,L('覆盖同名样式？','Overwrite style?'))!=QMessageBox.StandardButton.Yes:return
            self.presets[name]=visual(self.state['style'])
            self.prefs.setValue('visual',json.dumps(self.presets))
            self.rebuild()

    def render(self):
        self.timer.stop()
        try:
            draft=deepcopy(self.state)
            if self.render_source:
                data=self.render_source(draft)
            else:
                apply_visual(draft,draft['style'])
                from core.plotting.layout_result import render_layout_svg
                data=render_layout_svg(draft)
                if hasattr(self, '_paper_meta_right'):
                    dims_now = chart_canvas_mm(draft['style'])
                    if dims_now:
                        self._paper_meta_right.setText(L(
                            f'精确输出 {dims_now[0]:.1f} × {dims_now[1]:.1f} mm · 实时矢量',
                            f'Exact output {dims_now[0]:.1f} × {dims_now[1]:.1f} mm · Vector',
                        ))
                    else:
                        self._paper_meta_right.setText(L('自动裁切 · 实时矢量预览', 'Auto-crop · Live vector preview'))
            self.preview.set_source(data,chart=not self.render_source)
            renderer=self.preview.renderer()
            if not renderer.isValid():raise ValueError(L('无法读取 SVG 图像。','Cannot read the SVG image.'))
            renderer.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            self.result=draft
            self.svg=data
            hint=getattr(self.render_source,'hint','')
            if not self.render_source and draft['style'].get('layout_auto') is False:
                hint=L('请核对自定义量程是否截断数据或显著性标记。','Check that custom limits do not clip values or comparisons.')
            self.status.setWordWrap(bool(hint))
            self.status.setText(hint or L('矢量预览 · Ctrl+Z / Ctrl+Y', 'Vector preview · Ctrl+Z / Ctrl+Y'))
            self.status.setToolTip(hint or L('Ctrl+Z 撤销，Ctrl+Y 重做', 'Ctrl+Z Undo, Ctrl+Y Redo'))
            self.status.setProperty('statusTone', 'warn' if ('⚠' in hint or '截断' in hint or 'read-only' in hint or '只读' in hint) else 'normal')
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            if self.studio is not None:self.export_button.setEnabled(True)
            self.save.setEnabled(True)
            return True
        except Exception as exc:
            self.status.setWordWrap(True)
            self.status.setText(str(exc))
            self.status.setToolTip(str(exc))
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
        
    
