# Composer command bar and property panel.
"""Compact shared commands in the existing canvas row, not a new workflow header."""
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QToolButton, QMenu, QInputDialog, QMessageBox
# Lightweight UI translation
from ui.labels import label



class LayoutToolsBar(QWidget):
    def __init__(self, tools):
        super().__init__()
        self.tools = tools
        row = QHBoxLayout(self); row.setContentsMargins(0,0,0,0); row.setSpacing(4)
        self.properties = QToolButton(); self.properties.setText(label('属性','Properties'))
        self.properties.clicked.connect(tools.properties_requested.emit)
        row.addWidget(self.properties)
        self.buttons = {}
        kinds=[('arrange','排列','Arrange'),('group','组合','Group'),
                              ('style','格式','Style'),('view','视图','View')]
        for kind,zh,en in kinds:
            button = QToolButton(); button.setText(label(zh,en)); button.setFixedHeight(26)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(button); menu.setToolTipsVisible(True)
            menu.aboutToShow.connect(lambda k=kind,m=menu:self.populate(k,m))
            button.setMenu(menu); row.addWidget(button); self.buttons[kind] = button
        self.properties.setFixedHeight(26)

    def retranslate(self):
        for kind,zh,en in [('arrange','排列','Arrange'),('group','组合','Group'),
                           ('style','格式','Style'),('view','视图','View')]:
            if kind in self.buttons:self.buttons[kind].setText(label(zh,en))
        self.tools.sync_summary()

    def create_inline_panel(self):
        if not hasattr(self,'inline_panel'):
            self.inline_panel=LayoutToolsPanel(self)
        for button in self.buttons.values():button.hide()
        self.inline_panel.refresh()
        return self.inline_panel

    def action(self, menu, command, zh, en, shortcut=''):
        action = menu.addAction(label(zh,en)+('  '+shortcut if shortcut else ''))
        enabled, reason = self.tools.available(command)
        action.setEnabled(enabled); action.setToolTip('' if enabled else reason)
        action.setData(command); action.triggered.connect(lambda:self.tools.execute(command))
        return action

    def populate(self, kind, menu):
        menu.clear()
        if kind == 'arrange':
            for command,zh,en in [('align_left','左对齐','Align left'),('align_hcenter','水平居中','Center horizontally'),
                ('align_right','右对齐','Align right'),('align_top','顶对齐','Align top'),
                ('align_vcenter','垂直居中','Center vertically'),('align_bottom','底对齐','Align bottom'),
                ('distribute_horizontal','水平等间距','Distribute horizontally'),
                ('distribute_vertical','垂直等间距','Distribute vertically'),('same_size','统一尺寸','Same size')]:
                self.action(menu,command,zh,en)
            menu.addSeparator()
            aspect=menu.addAction(label('锁定图片宽高比（Shift 临时切换）','Keep image ratio (Shift toggles temporarily)'))
            items=self.tools.selected()
            images=[i for i in items if self.tools.is_image(i)]
            aspect.setCheckable(True); aspect.setEnabled(bool(images) and len(images)==len(items))
            aspect.setChecked(bool(images) and all(self.tools.image_aspect_locked(i) for i in images))
            aspect.triggered.connect(self.tools.set_image_aspect)
        elif kind == 'group':
            self.action(menu,'group','组合','Group','Ctrl+G')
            self.action(menu,'ungroup','取消组合','Ungroup','Ctrl+Shift+G')
            hint = menu.addAction(label('Alt 点击：单独选择组内对象','Alt-click: select an individual member')); hint.setEnabled(False)
        elif kind == 'style':
            self.action(menu,'copy_style','复制格式','Copy style','Ctrl+Alt+C')
            self.action(menu,'paste_style','应用格式','Apply style','Ctrl+Alt+V')
            menu.addSeparator()
            save = menu.addAction(label('保存为标注样式…','Save annotation style…'))
            save.setEnabled(self.tools.available('copy_style')[0]); save.triggered.connect(self.save_style)
            apply = menu.addMenu(label('应用标注样式','Apply annotation style'))
            remove = menu.addMenu(label('删除标注样式','Delete annotation style'))
            records = self.tools.presets()
            apply.setEnabled(bool(records)); remove.setEnabled(bool(records))
            for name,value in sorted(records.items()):
                action = apply.addAction(name)
                action.setEnabled(bool(self.tools.selected()) and all(self.tools.style_kind(i)==value['kind'] for i in self.tools.selected()))
                action.triggered.connect(lambda checked=False,n=name:self.tools.apply_preset(n))
                remove.addAction(name).triggered.connect(lambda checked=False,n=name:self.tools.remove_preset(n))
        elif kind == 'view':
            for mode,zh,en in [('page','页面居中','Center page'),('all','显示全部对象','Show all objects'),
                                ('selection','定位选中对象','Locate selection')]:
                action = menu.addAction(label(zh,en)); action.setData(mode)
                action.setEnabled(mode!='selection' or bool(self.tools.selected()))
                action.triggered.connect(lambda checked=False,m=mode:self.tools.frame_view(m))

    def save_style(self):
        name, ok = QInputDialog.getText(self,label('保存标注样式','Save annotation style'),label('名称','Name'))
        if not ok or not name.strip(): return
        name = name.strip()
        if name in self.tools.presets() and QMessageBox.question(self,label('覆盖样式','Replace style'),
                label('同名样式已存在，是否覆盖？','A style with this name exists. Replace it?')) != QMessageBox.StandardButton.Yes:
            return
        if not self.tools.save_preset(name):
            self.tools.message.emit(label('样式未保存，请检查当前选择或设置文件的写入权限。',
                                           'Style was not saved. Check the selection and settings write access.'))


"""First-level layout commands, using the existing shared command controller."""
from PyQt6.QtCore import QSignalBlocker
from PyQt6.QtWidgets import QWidget,QVBoxLayout,QGridLayout,QHBoxLayout,QPushButton,QLabel,QComboBox,QCheckBox,QSizePolicy,QFrame
# Lightweight UI translation
from ui.labels import label



class LayoutToolsPanel(QWidget):
    def __init__(self,bar):
        super().__init__();self.bar=bar;self.tools=bar.tools
        self.setProperty('workflowPlain',True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Maximum)
        # Studio section cards for LayoutToolsPanel
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0);root.setSpacing(8)
        self.commands={};self.labels=[]
        for zh,en,commands in (
            ('排列与组合','Arrange and group',[
                ('align_left','左对齐','Align left'),('align_right','右对齐','Align right'),
                ('align_top','顶对齐','Align top'),('align_bottom','底对齐','Align bottom'),
                ('align_hcenter','水平居中','Center X'),('align_vcenter','垂直居中','Center Y'),
                ('distribute_horizontal','水平等距','H spacing'),('distribute_vertical','垂直等距','V spacing'),
                ('same_size','统一尺寸','Same size'),('group','组合','Group'),('ungroup','取消组合','Ungroup')]),
            ('格式与视图','Style and view',[
                ('copy_style','复制格式','Copy style'),('paste_style','应用格式','Paste style')])):
            card=QFrame();card.setObjectName('ModuleLayoutCard')
            clay=QVBoxLayout(card);clay.setContentsMargins(9,8,9,9);clay.setSpacing(6)
            title=QLabel();title.setObjectName('ModuleSectionTitle');clay.addWidget(title);self.labels.append((title,zh,en))
            grid=QGridLayout();grid.setContentsMargins(0,0,0,0);grid.setSpacing(5)
            for index,(command,cn,eng) in enumerate(commands):
                button=QPushButton();button.setMinimumWidth(0);button.setFixedHeight(25)
                button.clicked.connect(lambda checked=False,c=command:self.tools.execute(c))
                grid.addWidget(button,index//2,index%2);self.commands[command]=button;self.labels.append((button,cn,eng))
            clay.addLayout(grid)
            if zh=='格式与视图':
                self._style_card_layout=clay
            root.addWidget(card)
        tail=self._style_card_layout
        self.aspect=QCheckBox();self.aspect.clicked.connect(self.tools.set_image_aspect);tail.addWidget(self.aspect)
        self.labels.append((self.aspect,'锁定图片宽高比','Keep image ratio'))
        views=QGridLayout();views.setContentsMargins(0,0,0,0);views.setSpacing(5)
        for index,(mode,cn,eng) in enumerate((('page','页面居中','Center page'),('all','显示全部','Show all'),('selection','定位选中','Locate selection'))):
            button=QPushButton();button.setMinimumWidth(0);button.setFixedHeight(25)
            button.clicked.connect(lambda checked=False,m=mode:self.tools.frame_view(m));views.addWidget(button,index//2,index%2)
            self.labels.append((button,cn,eng))
        tail.addLayout(views)
        self.presets=QComboBox();self.presets.setMinimumWidth(0);self.presets.setFixedHeight(26);tail.addWidget(self.presets)
        actions=QHBoxLayout();actions.setContentsMargins(0,0,0,0);actions.setSpacing(4)
        for cn,eng,callback in (('保存样式','Save style',self.save),('应用样式','Apply',self.apply),('删除样式','Delete',self.remove)):
            button=QPushButton();button.setMinimumWidth(0);button.setFixedHeight(25);button.clicked.connect(callback)
            actions.addWidget(button);self.labels.append((button,cn,eng))
        tail.addLayout(actions);self.refresh()
        

    def refresh(self):
        for widget,cn,eng in self.labels:widget.setText(label(cn,eng))
        for command,button in self.commands.items():
            enabled,reason=self.tools.available(command);button.setEnabled(enabled);button.setToolTip(reason or '')
        items=self.tools.selected();images=[item for item in items if self.tools.is_image(item)]
        blocker=QSignalBlocker(self.aspect)
        self.aspect.setEnabled(bool(images) and len(images)==len(items))
        self.aspect.setChecked(bool(images) and all(self.tools.image_aspect_locked(item) for item in images))
        del blocker
        names=sorted(self.tools.presets())
        if names!=[self.presets.itemText(i) for i in range(self.presets.count())]:
            selected=self.presets.currentText();self.presets.clear();self.presets.addItems(names)
            index=self.presets.findText(selected)
            if index>=0:self.presets.setCurrentIndex(index)

    def save(self):self.bar.save_style();self.refresh()
    def apply(self):
        if self.presets.currentText():self.tools.apply_preset(self.presets.currentText())
    def remove(self):
        if self.presets.currentText():self.tools.remove_preset(self.presets.currentText());self.refresh()


