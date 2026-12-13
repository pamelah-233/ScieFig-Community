"""Template, panel arrangement, and label controls in Composer's native inspector."""
from PyQt6.QtCore import QEvent, QObject, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QBoxLayout, QCheckBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSlider, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from core.composer_arrangement import DEFAULT_LABEL_PRESET, TEMPLATES
from ui.labels import label


_ALIGNMENTS = (
    ('left', '左对齐', 'Align left'), ('hcenter', '水平居中', 'Horizontal center'),
    ('right', '右对齐', 'Align right'), ('top', '顶对齐', 'Align top'),
    ('vcenter', '垂直居中', 'Vertical center'), ('bottom', '底对齐', 'Align bottom'),
)
_PANEL_ACTIONS = (
    ('fill_row', '✦ 铺满栏宽', 'Fill width'),
    ('equal_row', '等高横排', 'Equal row'),
    ('equal_column', '等宽竖排', 'Equal col'),
    ('swap', '⇄ 互换两图', 'Swap two'),
    ('horizontal_gap', '水平定距', 'H gap'),
    ('vertical_gap', '垂直定距', 'V gap'),
    ('center_page', '页面居中', 'Center'),
)
_LABEL_ACTIONS = (
    ('row_y', '同行高度齐平', 'Align row Y'),
    ('align_x', '同列对齐', 'Align col X'),
    ('sync_offset', '同步偏移', 'Match offset'),
    ('style_all', '样式同步全局', 'Apply all'),
    ('reset', '↺ 复位', 'Reset'),
)
_TEMPLATE_ICON = {
    'row2': [(2, 5, 13, 14), (19, 5, 13, 14)],
    'row3': [(2, 6, 8, 13), (13, 6, 8, 13), (24, 6, 8, 13)],
    'grid22': [(2, 2, 13, 9), (19, 2, 13, 9), (2, 13, 13, 9), (19, 13, 13, 9)],
    'top2bot1': [(2, 2, 13, 9), (19, 2, 13, 9), (2, 14, 30, 8)],
    'left1right2': [(2, 2, 17, 20), (22, 2, 10, 9), (22, 13, 10, 9)],
    'top3bot2': [(2, 2, 8, 9), (13, 2, 8, 9), (24, 2, 8, 9), (2, 13, 14, 9), (18, 13, 14, 9)],
    'portrait3r': [(6, 1, 9, 6), (18, 1, 9, 6), (6, 9, 9, 6), (18, 9, 9, 6), (6, 17, 21, 6)],
    'singleCol': [(8, 1, 18, 6), (8, 9, 18, 6), (8, 17, 18, 6)],
}


class ComposerArrangementControls(QObject):
    def __init__(self, workspace, layout):
        super().__init__(workspace)
        self.workspace = workspace
        self.canvas = workspace.canvas
        self.controller = workspace.controller
        self.viewport = self.canvas.view.viewport()
        self._syncing = False
        self._text_widgets = []
        self._panel_buttons = {}
        self._template_buttons = {}
        self._spacing = {}
        self._label_fields = {}
        self._style_buttons = {}

        # 1. Highlighted Dedicated Per-Label Inspector Card (Demo v3 parity!)
        self.label_inspector = QFrame()
        self.label_inspector.setObjectName('ComposerLabelInspector')
        lab = QVBoxLayout(self.label_inspector)
        lab.setContentsMargins(9, 8, 9, 9)
        lab.setSpacing(6)
        layout.addWidget(self.label_inspector)

        top_head = self._row(lab)
        self.label_inspector_title = QLabel()
        self.label_inspector_title.setObjectName('ComposerLabelCardTitle')
        top_head.addWidget(self.label_inspector_title, 1)
        done_btn = self._button('完成', 'Done', self.canvas.scene.clearSelection)
        done_btn.setObjectName('ComposerMiniButton')
        done_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        done_btn.setFixedSize(46, 22)
        top_head.addWidget(done_btn)

        heading = self._row(lab)
        heading.addWidget(self._caption('文字', 'Text'))
        self.label_text = QLineEdit()
        self.label_text.setObjectName('ComposerLabelTextInput')
        self.label_text.setFixedHeight(25)
        self.label_text.setMinimumWidth(32)
        self.label_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.label_text.editingFinished.connect(
            lambda: self.controller.update_labels('content', self.label_text.text().strip()))
        heading.addWidget(self.label_text, 1)
        heading.addWidget(self._button('恢复自动', 'Auto', lambda: self.controller.update_labels('auto')), 1)
        heading.addWidget(self._button('选同行', 'Row', lambda: self.controller.select_labels(same_row=True)), 1)

        coordinates = QGridLayout()
        coordinates.setHorizontalSpacing(6)
        coordinates.setVerticalSpacing(3)
        lab.addLayout(coordinates)
        for index, (key, zh, en) in enumerate((
                ('x_mm', '绝对 X (mm)', 'Abs X (mm)'), ('y_mm', '绝对高度 Y (mm)', 'Abs Y (mm)'),
                ('offset_x_mm', '相对 ΔX (mm)', 'Rel ΔX (mm)'),
                ('offset_y_mm', '相对高度 ΔY (mm)', 'Rel ΔY (mm)'))):
            field = self._spin(-5000, 5000, .2)
            field.editingFinished.connect(lambda k=key, f=field: self.controller.update_labels(k, f.value()))
            cap = self._caption(zh, en)
            cap.setObjectName('ComposerFieldLabelAccent' if 'y' in key else 'ComposerFieldLabel')
            coordinates.addWidget(cap, index // 2 * 2, index % 2)
            coordinates.addWidget(field, index // 2 * 2 + 1, index % 2)
            self._label_fields[key] = field

        typography = self._row(lab)
        typography.addWidget(self._caption('字号', 'Size'))
        size = self._spin(7, 18, .5)
        size.setSuffix(' pt')
        size.editingFinished.connect(lambda: self.controller.update_labels('font_size_pt', size.value()))
        typography.addWidget(size, 1)
        self._label_fields['font_size_pt'] = size
        self.bold = QCheckBox()
        self._text_widgets.append((self.bold, '粗体', 'Bold'))
        self.bold.toggled.connect(lambda checked: self._set_label_check('font_bold', checked))
        typography.addWidget(self.bold)

        for key, zh, en, choices in (
                ('color', '字色', 'Text', [('auto', '自动', 'Auto'), ('#111111', '黑', 'Black'),
                                         ('#ffffff', '白', 'White'), ('#d97757', '铜色', 'Copper')]),
                ('background', '衬底', 'Bg', [('auto', '智能', 'Auto'), ('none', '无底', 'None'),
                                             ('light', '白底', 'Light'), ('dark', '黑底', 'Dark')])):
            row = self._row(lab)
            cap = self._caption(zh, en)
            cap.setFixedWidth(28)
            row.addWidget(cap)
            seg = QFrame()
            seg.setObjectName('ComposerSegmentedBar')
            seg_layout = QHBoxLayout(seg)
            seg_layout.setContentsMargins(2, 2, 2, 2)
            seg_layout.setSpacing(2)
            buttons = {}
            for value, text_zh, text_en in choices:
                button = self._button(text_zh, text_en, lambda k=key, v=value: self.controller.update_labels(k, v), checkable=True)
                button.setObjectName('ComposerSegButton')
                button.setFixedHeight(22)
                buttons[value] = button
                seg_layout.addWidget(button, 1)
            row.addWidget(seg, 1)
            self._style_buttons[key] = buttons

        self.follow = QCheckBox()
        self._text_widgets.append((self.follow, '跟随所属子图（拖动保留偏移）', 'Follow panel and keep offset'))
        self.follow.toggled.connect(lambda checked: self._set_label_check('follow_panel', checked))
        lab.addWidget(self.follow)

        label_row = self._row(lab)
        b_row_y = self._button('与同行齐平', 'Align row Y', lambda: self.controller.update_labels('row_y'))
        b_row_y.setProperty('composerPrimary', True)
        b_row_y.setIcon(self._make_align_icon('top', '#1f130d', '#7c675b'))
        b_row_y.setIconSize(QSize(13, 13))
        b_style = self._button('样式同步全部', 'Sync style', lambda: self.controller.update_labels('style_all'))
        label_row.addWidget(b_row_y, 1)
        label_row.addWidget(b_style, 1)

        # 2. Scientific Figure Templates + Live Column/Row/Margin Sliders
        from ui.widgets.composer_page_controls import PageControls
        self.page=PageControls(self,layout)
        # Quick templates live inside the fourth layout tab.
        body=self.page.preset_body
        grid = QGridLayout()
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(6)
        body.addLayout(grid)
        for index, (key, zh, en) in enumerate(TEMPLATES):
            button = QToolButton()
            button.setObjectName('ComposerTemplateButton')
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setIconSize(QSize(30, 20))
            button.clicked.connect(lambda checked=False, t=key: self.controller.apply_template(t))
            self._text_widgets.append((button, zh, en))
            button.setIcon(self._make_template_icon(key))
            grid.addWidget(button, index // 4, index % 4)
            self._template_buttons[key] = button

        body=self.page.layout_body
        body.addSpacing(4)
        sliders_box = QVBoxLayout()
        sliders_box.setContentsMargins(0, 2, 0, 2)
        sliders_box.setSpacing(7)
        body.addLayout(sliders_box)
        for key, zh, en, low, high in (
                ('column_gap_mm', '列距(横)', 'Col gap', 2, 24),
                ('row_gap_mm', '行距(纵)', 'Row gap', 4, 28),
                ('margin_mm', '页边距', 'Margin', 4, 24)):
            row = self._row(sliders_box)
            row.setSpacing(6)
            cap = self._caption(zh, en)
            cap.setFixedWidth(48)
            cap.setObjectName('ComposerFieldLabel')
            row.addWidget(cap)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setObjectName('ComposerSlider')
            slider.setMinimumWidth(40)
            slider.setRange(low, high)
            slider.setSingleStep(1)
            slider.setFixedHeight(20)
            row.addWidget(slider, 1)
            summary = QLabel()
            summary.setObjectName('ComposerMetricValue')
            summary.setFixedWidth(max(56,summary.fontMetrics().horizontalAdvance('14.0 mm')+8))
            summary.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(summary)
            slider.sliderPressed.connect(lambda: self.controller.begin('版式间距'))
            slider.sliderReleased.connect(self.controller.end)
            slider.valueChanged.connect(lambda value, k=key: self._spacing_changed(k, value / 2))
            self._spacing[key] = slider, summary

        # 3. Selected Panels Smart Align Section
        body=self.page.local_card.layout()
        row=self._row(body)
        for action,zh,en in _PANEL_ACTIONS[:2]:
            row.addWidget(self._panel_button(action,zh,en),1)
        row.addWidget(self._button('锁定 / 解锁','Lock / unlock',lambda:self.controller.perform('Lock',self.canvas.toggle_lock_selected)),1)
        row=self._row(body)
        self.actions_menu=QToolButton()
        self.actions_menu.setObjectName('ComposerMenuButton')
        self.actions_menu.setFixedHeight(26)
        from PyQt6.QtWidgets import QMenu
        self.actions_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu=QMenu(self.actions_menu)
        self.actions_menu.setMenu(menu)
        self._text_widgets.append((self.actions_menu,'其他排列','More'))
        for mode,zh,en in _ALIGNMENTS:
            if mode in ('left','top'):
                row.addWidget(self._button(zh,en,lambda m=mode:self.controller.align_panels(m)),1)
            else:
                self._text_widgets.append((menu.addAction(label(zh,en),lambda _,m=mode:self.controller.align_panels(m)),zh,en))
        for mode,zh,en in _PANEL_ACTIONS[2:]:
            self._text_widgets.append((menu.addAction(label(zh,en),lambda _,m=mode:self.controller.arrange_panels(m)),zh,en))
        row.addWidget(self.actions_menu)
        body=self.page.label_body
        self.lower,self.upper=self.page.lower,self.page.upper
        row = self._row(body)
        self.placement_buttons = {}
        for key, zh, en in (('outside-top', '外顶左上', 'Above'),
                            ('outside-left', '外左齐顶', 'Outside left'), ('inside', '图内左上', 'Inside')):
            button = self._button(zh, en, lambda p=key: self.controller.set_label_preset(p), checkable=True)
            self.placement_buttons[key] = button
            row.addWidget(button, 1)
        row = self._row(body)

        all_rows_btn = self._button('全图同行齐平', 'Align every row', lambda: self.controller.update_labels('all_rows'))
        all_rows_btn.setIcon(self._make_align_icon('top', '#e5d9cc', '#6b6156'))
        all_rows_btn.setIconSize(QSize(13, 13))
        row.addWidget(all_rows_btn, 1)

        # 5. Floating Context Magic Toolbars on Canvas Viewport
        self.panel_bar = self._float_bar('ComposerPanelFloat')
        for zh,en,fn in [('等高横排','Equal height',lambda:self.controller.arrange_panels('equal_row')),
                         ('左对齐','Left',lambda:self.controller.align_panels('left')),
                         ('顶对齐','Top',lambda:self.controller.align_panels('top')),
                         ('编为跨行排版组…','Nest rows…',self.page.group)]:
            btn=self._button(zh,en,lambda f=fn:self.page.run(f))
            btn.setFixedHeight(24)
            self.panel_bar.layout().addWidget(btn)
        self.label_bar = self._float_bar('ComposerLabelFloat')
        self.label_float_tag = QLabel('角标')
        self.label_float_tag.setObjectName('ComposerFloatTag')
        self.label_bar.layout().addWidget(self.label_float_tag)
        self.label_bar.layout().addWidget(self._vsep())
        for action, zh, en in _LABEL_ACTIONS:
            button = self._button(zh, en, lambda a=action: self.controller.update_labels(a))
            button.setFixedHeight(24)
            if action == 'row_y':
                button.setProperty('composerPrimary', True)
                button.setIcon(self._make_align_icon('top', '#1f130d', '#7c675b'))
                button.setIconSize(QSize(13, 13))
            elif action == 'align_x':
                button.setIcon(self._make_align_icon('left', '#e5d9cc', '#6b6156'))
                button.setIconSize(QSize(13, 13))
            self.label_bar.layout().addWidget(button)

        self.canvas.scene.changed.connect(self.sync)
        self.canvas.view.horizontalScrollBar().valueChanged.connect(self.sync)
        self.canvas.view.verticalScrollBar().valueChanged.connect(self.sync)
        self.viewport.installEventFilter(self)
        self.retranslate()
        self.sync()

    @staticmethod
    def _make_template_icon(key):
        pix = QPixmap(36, 24)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor('#cbbba9'), 1.25))
        painter.setBrush(QColor(217, 119, 87, 22))
        for x, y, width, height in _TEMPLATE_ICON[key]:
            painter.drawRoundedRect(QRectF(x + 0.5, y + 0.5, width, height), 1.5, 1.5)
        painter.end()
        return QIcon(pix)

    @staticmethod
    def _make_align_icon(mode, color='#e5d9cc', disabled_color='#6b6156'):
        def render(hex_color):
            pix = QPixmap(16, 16)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            c = QColor(hex_color)
            p.setPen(QPen(c, 1.5))
            p.setBrush(c)
            if mode == 'left':
                p.drawLine(2, 2, 2, 14)
                p.drawRect(5, 3, 8, 3)
                p.drawRect(5, 9, 5, 3)
            elif mode == 'hcenter':
                p.drawLine(8, 2, 8, 14)
                p.drawRect(3, 4, 10, 3)
                p.drawRect(5, 9, 6, 3)
            elif mode == 'right':
                p.drawLine(14, 2, 14, 14)
                p.drawRect(3, 3, 8, 3)
                p.drawRect(6, 9, 5, 3)
            elif mode == 'top':
                p.drawLine(2, 2, 14, 2)
                p.drawRect(3, 5, 3, 8)
                p.drawRect(9, 5, 3, 5)
            elif mode == 'vcenter':
                p.drawLine(2, 8, 14, 8)
                p.drawRect(4, 3, 3, 10)
                p.drawRect(9, 5, 3, 6)
            elif mode == 'bottom':
                p.drawLine(2, 14, 14, 14)
                p.drawRect(3, 3, 3, 8)
                p.drawRect(9, 6, 3, 5)
            p.end()
            return pix

        icon = QIcon()
        icon.addPixmap(render(color), QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(render(disabled_color), QIcon.Mode.Disabled, QIcon.State.Off)
        return icon

    @staticmethod
    def _vsep():
        sep = QFrame()
        sep.setObjectName('ComposerFloatSep')
        sep.setFixedSize(1, 18)
        return sep

    def _section(self, zh, en, *, first=False):
        surface = QFrame()
        surface.setObjectName('ComposerSectionFirst' if first else 'ComposerSection')
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(9, 8, 9, 9)
        layout.setSpacing(6)
        heading = self._caption(zh, en)
        heading.setObjectName('ComposerSectionTitle')
        layout.addWidget(heading)
        return surface, layout

    def restore_margins(self):
        """Restore card inner padding after workflow compact_sidebar_margins strips nested gutters."""
        if self.label_inspector.layout() is not None:
            self.label_inspector.layout().setContentsMargins(8, 8, 8, 9)
        for seg in self.label_inspector.findChildren(QFrame, 'ComposerSegmentedBar'):
            if seg.layout() is not None:
                seg.layout().setContentsMargins(2, 2, 2, 2)
        if hasattr(self, 'page'):
            from PyQt6.QtWidgets import QHeaderView
            if self.page.tabs:
                tab_bar = self.page.tabs[0].parentWidget()
                if tab_bar is not None and tab_bar.layout() is not None:
                    tab_bar.layout().setContentsMargins(2, 2, 2, 2)
            row_hdr = self.page.list.horizontalHeader()
            row_hdr.setStretchLastSection(False)
            row_hdr.setMinimumSectionSize(24)
            row_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            row_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
            row_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
            self.page.list.setColumnWidth(1, 28)
            self.page.list.setColumnWidth(2, 28)
            self.page.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            for g_hdr in (self.page.table.horizontalHeader(), self.page.table.verticalHeader()):
                g_hdr.hide()
                g_hdr.setMinimumSectionSize(16)
                g_hdr.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.page.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.page.fit_cells()
        for field in self._label_fields.values():
            field.setMinimumWidth(0)
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            field.setFixedHeight(26)
        self.label_text.setMinimumWidth(32)
        self.label_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def _caption(self, zh, en):
        caption = QLabel()
        self._text_widgets.append((caption, zh, en))
        return caption

    @staticmethod
    def _row(parent):
        row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        parent.addLayout(row)
        return row

    @staticmethod
    def _spin(low, high, step):
        field = QDoubleSpinBox()
        field.setRange(low, high)
        field.setDecimals(1)
        field.setSingleStep(step)
        field.setKeyboardTracking(False)
        field.setMinimumWidth(0)
        field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        field.setFixedHeight(25)
        return field

    def _button(self, zh, en, callback, checkable=False):
        button = QPushButton()
        button.setObjectName('ComposerArrangeButton')
        button.setMinimumWidth(0)
        button.setFixedHeight(26)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.setCheckable(checkable)
        button.clicked.connect(lambda: callback())
        self._text_widgets.append((button, zh, en))
        return button

    def _panel_button(self, action, zh, en):
        button = self._button(zh, en, lambda: self.controller.arrange_panels(action))
        self._panel_buttons.setdefault(action, []).append(button)
        return button

    def _float_bar(self, name):
        bar = QFrame(self.viewport)
        bar.setObjectName(name)
        layout = QHBoxLayout(bar)
        layout.setSpacing(4)
        layout.setContentsMargins(7, 4, 7, 4)
        bar.hide()
        return bar

    def _set_label_check(self, key, value):
        if not self._syncing:
            self.controller.update_labels(key, value)

    def _spacing_changed(self, key, value):
        if not self._syncing and self.canvas.project is not None:
            cfg=self.page.cmd.config()
            if cfg.get('active'):
                self.page.run(lambda:self.page.cmd.apply(cfg,spacing={key:value}))
            else:
                self.controller.change_spacing(key, value)
            self.sync()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.sync()
        return False

    def retranslate(self):
        for widget, zh, en in self._text_widgets:
            text = label(zh, en)
            widget.setText(text)
            if isinstance(widget, (QPushButton, QToolButton)):
                widget.setToolTip(text)
                if widget.parentWidget() in (self.panel_bar, self.label_bar, getattr(self.workspace, 'revision_bar', None)):
                    widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        for action, zh, en in _ALIGNMENTS:
            tip = label(zh, en)
            for button in self._panel_buttons.get(action, ()):
                button.setToolTip(tip)
                button.setAccessibleName(tip)
        self.page.key=None
        self.sync()
        for button in self._template_buttons.values():
            button.setFixedHeight(54)

    def sync(self, *_args):
        if self.canvas.project is None or self.canvas.updating_scene or self._syncing:
            return
        self._syncing = True
        try:
            self._sync_state()
        finally:
            self._syncing = False

    def _sync_state(self):
        figure = self.canvas.current_figure()
        self.page.sync()
        settings = figure.canvas
        for key, button in self._template_buttons.items():
            button.setChecked(settings.get('layout_template') == key)
        for key, (slider, summary) in self._spacing.items():
            current = float(settings.get(key, {'column_gap_mm': 3.5, 'row_gap_mm': 7.5, 'margin_mm': 4}[key]))
            slider.setValue(round(current * 2))
            summary.setText(f'{current:.1f} mm')
        for key, button in self.placement_buttons.items():
            button.setChecked(settings.get('label_preset', DEFAULT_LABEL_PRESET) == key)
        lower = figure.global_style.get('panel_label_case') == 'lowercase'
        self.lower.setChecked(lower)
        self.upper.setChecked(not lower)
        selected = self.canvas.scene.selectedItems()
        panels = [item for item in selected if item.data(0) == 'panel_ref' and not item.ref.locked]
        labels = [item for item in selected if getattr(item, 'annotation', None) is not None and
                  item.annotation.properties.get('role') == 'panel_label' and not item.annotation.locked]
        for action, buttons in self._panel_buttons.items():
            enabled = len(panels) == 2 if action == 'swap' else len(panels) >= (1 if action == 'center_page' else 2)
            for button in buttons:
                button.setEnabled(enabled)

        self.label_inspector.setVisible(bool(labels))
        if hasattr(self.workspace,'context'):
            self.workspace.context.sync(selected)
        if labels:
            annotation = labels[0].annotation
            props = annotation.properties
            name = str(props.get('content', ''))
            follow_txt = label('跟随子图', 'Follow') if props.get('follow_panel', True) else label('自由坐标', 'Free')
            if len(labels) == 1:
                self.label_inspector_title.setText(f"◈ {label('角标', 'Label')}「{name}」· {follow_txt}")
                self.label_float_tag.setText(f"{label('角标', 'Label')}「{name}」")
            else:
                self.label_inspector_title.setText(f"◈ {label(f'批量编辑 {len(labels)} 个角标', f'Editing {len(labels)} labels')}")
                self.label_float_tag.setText(label(f'已选 {len(labels)} 个角标', f'{len(labels)} labels'))
            if not self.label_text.hasFocus():
                self.label_text.setText(name if len(labels) == 1 else '')
            self.label_text.setEnabled(len(labels) == 1)
            for key, field in self._label_fields.items():
                if not field.hasFocus():
                    field.setValue(float(getattr(annotation, key, props.get(key, 0))))
            self.bold.setChecked(bool(props.get('font_bold', True)))
            self.follow.setChecked(bool(props.get('follow_panel', True)))
            for key, buttons in self._style_buttons.items():
                for value, button in buttons.items():
                    button.setChecked(props.get(key) == value)
        self._position_bar(self.panel_bar, panels if len(panels) >= 2 and not labels else [], is_group=True)
        self._position_bar(self.label_bar, labels, is_group=False)
        if hasattr(self.workspace, 'revision_bar'):
            self._position_bar(self.workspace.revision_bar, panels if len(panels) == 1 and not labels else [])

    def _position_bar(self, bar, items, *, is_group=False):
        if not items or self.canvas.view.object_interaction.mode is not None:
            bar.hide()
            return
        bounds = self.canvas.view.object_interaction.bounds(items)
        rect = self.canvas.view.mapFromScene(bounds).boundingRect()
        paper_rect = self.canvas.view.mapFromScene(self.canvas.paper_rect).boundingRect()
        bar.adjustSize()
        if self.viewport.width() < bar.width() + 8 or not self.viewport.rect().intersects(rect):
            bar.hide()
            return
        x = max(8, min(self.viewport.width() - bar.width() - 8, rect.center().x() - bar.width() // 2))
        ruler_top = paper_rect.top() - 22
        above_in_paper = rect.top() - bar.height() - 16
        above_ruler = ruler_top - bar.height() - 6
        below_sel = rect.bottom() + (28 if is_group else 14)

        if rect.top()<44 and below_sel+bar.height()<self.viewport.height():
            y=below_sel
        elif above_in_paper >= paper_rect.top() + 8:
            y = above_in_paper
        elif above_ruler >= 6:
            y = above_ruler
        elif below_sel + bar.height() <= self.viewport.height() - 8:
            y = below_sel
        else:
            y = 6
        bar.move(x, max(6, y))
        bar.show()
        bar.raise_()
