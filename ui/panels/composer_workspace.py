# 1.3.0 PyQt6 compatibility and Figure editing
"""Canvas-first Composer workspace. Tools are owned here, not by the main window."""
from pathlib import Path
# Composer asset controls
from ui.composer_assets import asset_name, origin, used_assets, unused_revisions
from ui.widgets.composer_asset_shelf import PLACED,MODULE
from PyQt6.QtWidgets import QLineEdit,QInputDialog
from PyQt6.QtGui import QShortcut,QKeySequence

from PyQt6.QtCore import Qt,QPoint,QPointF,QRectF,QSize,pyqtSignal
from PyQt6.QtGui import QColor,QGuiApplication,QIcon,QPainter,QPainterPath,QPen,QPixmap
from PyQt6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QBoxLayout,QFormLayout,QFrame,QPushButton,
    QToolButton,QLabel,QComboBox,QDoubleSpinBox,QCheckBox,QDialog,QScrollArea,QGridLayout,
    QListWidget,QListWidgetItem,QMessageBox,QGraphicsView,QSizePolicy,QButtonGroup,QMenu)
from core.models import ExternalImagePanel
from core.utils.i18n import get_language, retranslate_bound_widgets
from core.utils.image_formats import COMPOSER_IMAGE_SUFFIXES,dropped_image_paths
from core.models.composer import LAYOUT_PRESETS
from core.composer_arrangement import DEFAULT_TEMPLATE, PAGE_PRESETS as PUBLICATION_PAGES
from core.composer_publication import PUBLICATION_RULES
from core.composer_revision import TYPOGRAPHY_DEFAULTS
from ui.widgets.composer_canvas import ComposerCanvas,ComposerTextItem,MM_TO_PX
from ui.widgets.composer_asset_shelf import ASSET_SUBTITLE_ROLE, ComposerAssetShelf
from ui.widgets.composer_arrangement_controls import ComposerArrangementControls
from ui.widgets.composer_gestures import ComposerGestures
from ui.widgets.composer_export_inspection import inspect_candidate, panel_typography
# Left-aligned compact FlowLayout for dock and toolbar controls
from ui.widgets.flow_layout import FlowLayout

from ui.widgets.shared_layout_controls import SharedLayoutControls
from ui.widgets.shared_layout_drawing import LayoutDrawTool
from ui.widgets.composer_tool_icons import composer_tool_icon
from ui.controllers.composer_edit_controller import ComposerEditController
from ui.controllers.composer_revision_controller import ComposerRevisionController
# Lightweight UI translation
from ui.labels import label

# Lightweight UI translation
from ui.labels import label as composer_label



PAGE_PRESETS=[('双栏示例',180,150),('单栏示例',90,120),('A4 纵向',210,297),
              ('A4 横向',297,210),('16:9',254,142.875),('4:3',200,150),('1:1',180,180)]

# Labels for both docked and floating shelf controls.
_EN={'宽 W (mm)':'Width (mm)','高 H (mm)':'Height (mm)','排列对象':'Arrange objects','子图来源与回源返修':'Source and revisions','↗ 弹出':'Float','素材库（独立浮动窗）':'Asset library',
    '选择':'Select','至少选择三个未锁定对象':'Select at least three unlocked objects',
    '页面设置':'Page settings','页面':'Page','添加页面':'Add page','删除当前页面':'Delete current page',
    '素材':'Assets','属性 / 图层':'Properties / Layers','专注模式':'Focus mode','退出专注':'Exit focus',
    '撤销':'Undo','重做':'Redo','T 文字':'T Text','矩形':'Rectangle','椭圆':'Ellipse','直线':'Line','箭头':'Arrow',
    '底栏':'Bottom','左抽屉':'Left','↗ 弹出窗':'Float','弹出窗':'Float','弹出':'Float','收起':'Hide','适宽':'Fit W',
    '✦ 所选等高一行':'Fill row','所选等高一行':'Fill row','所选套版式':'Apply template',
    '停靠底栏':'Dock bottom','停靠左栏':'Dock left','智能排版与属性':'Layout & properties',
    '⇄ 横/竖':'Flip','横/竖':'Flip','导出图版':'Export figure','子图毫米坐标':'Panel geometry (mm)',
    '子图与角标图层':'Panel & label layers','磁吸':'Snap','边距':'Guides','+ 导入':'+ Import','移除':'Remove',
    '删除选中':'Delete selected','点字母选角标':'Click pill for label','多选 / 拖入画布':'Multi-select / drag',
    '高级对象与标注工具':'Advanced objects & styles','导出设置':'Export settings','专注':'Focus','退出专注':'Exit',
    '添加图形':'Draw shape','左对齐':'Align left','顶对齐':'Align top','等间距':'Distribute','网格':'Grid',
    '整理':'Arrange grid','参考线':'Guides','平移':'Pan','素材库':'Assets','导入图片':'Import images',
    '移除素材':'Remove asset','对象属性 / 图层':'Properties / Layers','未选择对象':'No selection',
    '宽 / mm':'Width / mm','高 / mm':'Height / mm','旋转':'Rotation','锁定图片宽高比':'Keep image aspect ratio',
    '角标跟随图片':'Label follows image','图层':'Layers','锁定 / 解锁':'Lock / Unlock','删除':'Delete',
    '置顶':'Bring to front','置底':'Send to back','统一尺寸':'Same size','水平居中':'Center horizontally',
    '右对齐':'Align right','垂直居中':'Center vertically','底对齐':'Align bottom','水平等间距':'Distribute horizontally',
    '垂直等间距':'Distribute vertically','排列':'Arrange','附带源数据包':'Include source package',
    '导出 DPI':'Export DPI','导出预检':'Export preflight','自定义':'Custom','页面类型':'Page type','宽':'Width','高':'Height',
    # Translate the native isolation and typography actions.
    # Copy editing
    '回源编辑':'Edit source copy',
    
    '编辑内部排版':'Edit panel layout','仅所选':'Selected only','字体':'Font',
    
    '子图返修与裁切':'Panel revision & crop','原位换图':'Replace in place','刷新源图':'Refresh source',
    '调整裁切':'Edit crop','重置裁切':'Reset crop','联动局部放大':'Linked inset','确认箭头已复核':'Arrows reviewed',
    '统一物理视野':'Match field width',
    '分组括号':'Group bracket','成稿字号统一':'Print typography','轴标题':'Axis titles','刻度':'Ticks','图例':'Legend','角标':'Panel letters',
    '应用本页':'Apply to this figure','应用全部页':'Apply to all figures','字号检查':'Check font sizes',
    '页面设置（与排版网格独立）':'Page settings (independent of grid)','横 / 竖互换':'Swap orientation','应用':'Apply',
    '双栏示例':'Double-column example','单栏示例':'Single-column example','A4 纵向':'A4 portrait','A4 横向':'A4 landscape',
    '单/双栏为示例，请以期刊要求为准。\n换页面不拉伸图片；旧工程按原导出尺寸转换到毫米。':
    'Column sizes are examples; follow your journal requirements.\nImages are not stretched. Legacy objects retain their exported size.',
    'Ctrl＋滚轮缩放 · 双击编辑文字 · F2 重命名素材':'Ctrl+wheel to zoom · Double-click text to edit · F2 to rename an asset',
    '在画布拖动创建；Shift 约束方向或比例，Esc 取消。':'Drag to create; Shift constrains direction or ratio, Esc cancels.',
    '双击文字编辑 · Ctrl＋Enter 完成 · 属性中调整格式':'Double-click to edit · Ctrl+Enter to finish · Format in Properties'}



def _text(value):
    return _EN.get(value,value) if get_language()=='en' else value


FONT_FAMILIES = ('Arial', 'Helvetica', 'Times New Roman', 'Calibri', '微软雅黑', '宋体')

class ComposerWorkspace(QWidget):
    status_changed=pyqtSignal(str)
    import_requested=pyqtSignal()
    files_import_requested=pyqtSignal(list)
    canvas_files_import_requested=pyqtSignal(list,QPointF)
    remove_asset_requested=pyqtSignal(str)
    refresh_asset_requested=pyqtSignal(str)
    # Isolated result revision
    source_edit_requested=pyqtSignal(str)
    focus_changed=pyqtSignal(bool)
    # Keep batch export alongside the existing export settings.
    export_all_requested=pyqtSignal()

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName('ComposerWorkspace')
        self.setAcceptDrops(True)
        root=QVBoxLayout(self)
        self.canvas=ComposerCanvas()
        self.controller=ComposerEditController(self.canvas)
        # Rebuild the shared shelf after undo and redo of source edits.
        self.controller.revision_shelf_changed.connect(self.refresh_assets)
        
        self.revision=ComposerRevisionController(self)
        interaction = self.canvas.view.object_interaction
        interaction.geometry_adapter = ComposerGestures(self.canvas, self.controller, MM_TO_PX)
        self.canvas.zoom_controls.snap_button.setChecked(True)
        self.installEventFilter(self.controller)
        self.draw=LayoutDrawTool(self.canvas.view)
        self.draw.created.connect(self._finish_drawing)
        self._syncing=False
        self._focus_mode=False
        self._layer_signature=None
        self._assets_mode = 'bottom'
        # Keep the existing Figure page when entering isolation.
        
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(4)
        header_bar = QFrame()
        header_bar.setObjectName('ComposerCommandBar')
        header=QBoxLayout(QBoxLayout.Direction.LeftToRight,header_bar);header.setContentsMargins(6,4,6,4);header.setSpacing(6)
        self.header_layout=header
        self.command_bar=QWidget()
        self.command_bar.setMinimumWidth(0)
        self.command_layout=QBoxLayout(QBoxLayout.Direction.LeftToRight,self.command_bar)
        self.command_layout.setContentsMargins(0,0,0,0);self.command_layout.setSpacing(6)
        self.page_controls=QWidget()
        self.page_controls.setMinimumWidth(0)
        self.page_controls.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        # One non-wrapping page row. Existing shelf buttons move to their dock.
        toolbar=QHBoxLayout(self.page_controls)
        toolbar.setContentsMargins(0,0,0,0)
        # Tight left-grouped spacing for page/preset/undo/redo controls
        toolbar.setSpacing(4)
        
        self.command_layout.addWidget(self.page_controls,1)
        
        # Compact Demo-style segmented pill for Asset Shelf modes (never stretches full-row on wrap!)
        self.asset_controls = QFrame()
        self.asset_controls.setObjectName('ComposerSegmentedBar')
        self.asset_controls.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.asset_controls.setMinimumWidth(0)
        asset_toolbar=QHBoxLayout(self.asset_controls)
        asset_toolbar.setContentsMargins(2,2,2,2)
        asset_toolbar.setSpacing(2)

        self.assets_button=self._button('素材',self.show_assets)
        self.assets_button.setParent(self)
        self.assets_button.hide()
        self.asset_mode_buttons = {}
        # Compact unclipped dock switcher labels with Preferred sizing
        for mode, text in (('bottom', '底栏'), ('left', '左抽屉'), ('popup', '弹出'), ('hidden', '收起')):
            button = self._button(text, lambda checked=False, m=mode: self.set_asset_mode(m))
            button.setObjectName('ComposerSegButton')
            button.setFixedHeight(23)
            button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            button.setCheckable(True)
            asset_toolbar.addWidget(button)
            self.asset_mode_buttons[mode] = button
        

        self.page_button=self._button('页面设置',self.show_page_settings)
        self.page_button.setFixedHeight(26)
        self.page_button.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed)
        self.pages_combo=QComboBox()
        self.pages_combo.setFixedHeight(26)
        self.pages_combo.setMinimumWidth(78)
        self.pages_combo.setMaximumWidth(104)
        self.pages_combo.activated.connect(lambda:self.canvas.set_active_page(self.pages_combo.currentData()))
        toolbar.addWidget(self.pages_combo)
        self.add_page_button=self._button('+',self.canvas.add_page)
        self.add_page_button.setToolTip('添加页面')
        self.delete_page_button=self._button('−',self.canvas.delete_current_page)
        self.delete_page_button.setToolTip('删除当前页面')
        for button in (self.add_page_button,self.delete_page_button):
            button.setFixedSize(24, 26);toolbar.addWidget(button)
        toolbar.addWidget(self.page_button)
        for button in (self.page_button,self.add_page_button,self.delete_page_button):
            button.hide()

        self.publication_pages = QComboBox()
        self.publication_pages.setFixedHeight(26)
        # Reserve enough minimum width for compact 'Nature 183x230' and expand up to max before trailing stretch
        self.publication_pages.setMinimumWidth(122)
        self.publication_pages.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.publication_pages.setMaximumWidth(224)
        
        self.publication_pages.activated.connect(self._apply_publication_page)
        toolbar.addWidget(self.publication_pages,1)
        flip_btn = self._button('⇄ 横/竖', self._flip_page)
        flip_btn.setFixedHeight(26)
        self.flip_btn=flip_btn
        flip_btn.setParent(self)
        flip_btn.hide()

        self.undo_button=self._button('撤销',self.controller.undo)
        self.redo_button=self._button('重做',self.controller.redo)
        self.undo_button.setFixedHeight(26)
        self.redo_button.setFixedHeight(26)
        # Prevent wide-window floating gaps between left command bar controls
        self.undo_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.redo_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        toolbar.addWidget(self.undo_button)
        toolbar.addWidget(self.redo_button)
        toolbar.addStretch(0)
        

        # Clean Demo-style toggle pills for Snap & Guides (synced bi-directionally with underlying checkboxes)
        self.snap_toggle = self._button('磁吸', lambda: None)
        self.snap_toggle.setObjectName('ComposerTogglePill')
        self.snap_toggle.setCheckable(True)
        self.snap_toggle.setChecked(True)
        self.snap_toggle.setFixedHeight(26)
        self.snap_toggle.toggled.connect(self.canvas.zoom_controls.snap_button.setChecked)
        self.canvas.zoom_controls.snap_button.toggled.connect(self.snap_toggle.setChecked)


        self.guides=QCheckBox('参考线')
        self.guides.setChecked(True)
        self.guides.toggled.connect(self.canvas.set_guides_visible)
        self.guides.hide()
        self.canvas.zoom_controls.object_controls.setParent(self)
        self.canvas.zoom_controls.object_controls.hide()

        self.focus_button=self._button('专注',self.toggle_focus)
        self.focus_button.setFixedHeight(26)
        header.addWidget(self.command_bar,1)
        actions=QWidget()
        self.action_row=QHBoxLayout(actions)
        self.action_row.setContentsMargins(0,0,0,0)
        self.action_row.setSpacing(4)
        header.addWidget(actions)
        self.action_row.addWidget(self.focus_button)
        self.arrange_cancel=self._button('取消预览',self.cancel_arrangement_preview)
        self.arrange_cancel.hide()
        self.action_row.addWidget(self.arrange_cancel)
        self._action_row_stretch=QWidget()
        self.action_row.addWidget(self._action_row_stretch,1)
        self._arrangement_preview=None
        self.canvas.document_changed.connect(self.cancel_arrangement_preview)
        self.canvas.scene_rendered.connect(self.cancel_arrangement_preview)
        root.addWidget(header_bar)

        self.distribute_button=QToolButton(self)
        self.distribute_button.setObjectName('ComposerDistributeButton')
        self.distribute_button.setProperty('composerLabel','等间距')
        self.distribute_button.setText(_text('等间距'))
        self.distribute_button.setProperty('composerTip','至少选择三个未锁定对象')
        self.distribute_button.setToolTip(_text('至少选择三个未锁定对象'))
        self.distribute_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        distribution=QMenu(self.distribute_button)
        self.distribute_actions={}
        for direction,label in [('horizontal','水平等间距'),('vertical','垂直等间距')]:
            action=distribution.addAction(_text(label))
            action.triggered.connect(lambda checked=False,d=direction:self.controller.perform('等间距',lambda:self.canvas.distribute_selected(d)))
            self.distribute_actions[direction]=action
        self.distribute_button.setMenu(distribution)
        self.grid_combo=QComboBox()
        self.grid_combo.addItems(list(LAYOUT_PRESETS))
        self.grid_combo.activated.connect(lambda:self.controller.set_grid(self.grid_combo.currentText()))

        self.controller.tools.bar.hide()
        self.canvas.zoom_controls.layout().setContentsMargins(0,0,0,0)
        self.canvas.zoom_controls.layout().setSpacing(4)
        self.command_layout.addWidget(self.canvas.zoom_controls)
        self.legacy_grid_label = QLabel('网格')

        self.legacy_grid_button = self._button('整理',self.controller.arrange_to_grid)


        stage=QHBoxLayout();stage.setContentsMargins(0,0,0,0);stage.setSpacing(6)
        self.stage_layout = stage
        self.workspace_layout = root
        self.tool_rail=QFrame();self.tool_rail.setObjectName('ComposerToolRail');self.tool_rail.setFixedWidth(44)
        tools=QVBoxLayout(self.tool_rail);tools.setContentsMargins(4,6,4,6);tools.setSpacing(4)
        self.tool_group=QButtonGroup(self);self.tool_group.setExclusive(True)
        self.tool_buttons={}
        for kind,label in [('select','选择'),('pan','平移'),('text','T 文字'),('rectangle','矩形'),('ellipse','椭圆'),('line','直线'),('arrow','箭头'),('bracket','分组括号')]:
            button=self._tool_button(kind,label)
            button.setCheckable(True);self.tool_group.addButton(button)
            button.clicked.connect(lambda checked=False,k=kind:self.activate_tool(k))
            self.tool_buttons[kind]=button
            if kind in ('pan','line','rectangle','ellipse'):
                button.setParent(self.tool_rail)
                button.hide()
                continue
            tools.addWidget(button)
            if kind=='select':
                # Unified vector icons and shared rail QSS for box & click-number tools
                self.box_tool=QToolButton()
                self.box_tool.setObjectName('ComposerTool_box')
                self.number_tool=QToolButton()
                self.number_tool.setObjectName('ComposerTool_number')
                for b,ico in [(self.box_tool,'box'),(self.number_tool,'number')]:
                    b.setFixedSize(34,34)
                    b.setIconSize(QSize(21,21))
                    b.setIcon(composer_tool_icon(ico))
                    b.setCheckable(True)
                    tools.addWidget(b)
                
        arrow=self.tool_buttons['arrow']
        shapes=QMenu(arrow)
        for k in ('line','rectangle','ellipse'):
            b=self.tool_buttons[k]
            shapes.addAction(b.icon(),b.toolTip(),b.click)
        arrow.setMenu(shapes)
        arrow.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.tool_buttons['select'].setChecked(True)
        self.draw.mode_changed.connect(lambda kind:self.tool_buttons[kind or 'select'].setChecked(True))
        tools.addStretch()
        # Remove dangling bottom rail separator above hidden delete button
        self.delete_button=self._tool_button('delete','删除')
        self.delete_button.clicked.connect(lambda:self.controller.perform('删除',self.canvas.delete_selected))
        self.delete_button.setParent(self.tool_rail)
        self.delete_button.hide()
        
        stage.addWidget(self.tool_rail);stage.addWidget(self.canvas,1)
        root.addLayout(stage,1)
        self.controller.paste_rejected.connect(self.status_changed.emit)

        # Demo-parity Asset Dock (Bottom Filmstrip / Left Drawer / Pop-out Window — ZERO ugly giant bottom buttons!)
        self.asset_dialog=self._dialog('素材库（独立浮动窗）', 440)
        self.asset_dialog.setObjectName('ComposerAssetPopupDialog')
        self.asset_dialog.resize(440, 500)
        self.asset_dialog.finished.connect(self._asset_popup_closed)
        self.asset_pane = QFrame()
        self.asset_pane.setObjectName('ComposerAssetDock')
        asset_body = QVBoxLayout(self.asset_pane)
        asset_body.setContentsMargins(0, 0, 0, 0)
        asset_body.setSpacing(0)

        self.asset_header_bar = QFrame()
        self.asset_header_bar.setObjectName('ComposerAssetHeader')
        asset_header = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.asset_header_bar)
        asset_header.setContentsMargins(10, 3, 10, 3)
        asset_header.setSpacing(6)
        self.asset_header = asset_header

        title_row = QHBoxLayout(); title_row.setContentsMargins(0, 0, 0, 0); title_row.setSpacing(6)
        dock_title = QLabel('素材库')
        dock_title.setObjectName('ComposerDockTitle')
        dock_hint = QLabel('多选 / 拖入画布')
        dock_hint.setObjectName('ComposerDockHint')
        title_row.addWidget(dock_title)
        title_row.addWidget(dock_hint)
        # Collapsible spacer prevents blank top-left hole in left-drawer dock mode
        self._asset_title_spacer = QWidget()
        self._asset_title_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        title_row.addWidget(self._asset_title_spacer, 1)
        
        self.asset_title_widget = QWidget()
        self.asset_title_widget.setLayout(title_row)
        asset_header.addWidget(self.asset_title_widget, 1)

        self.asset_action_bar = QWidget()
        self.asset_action_grid = QGridLayout(self.asset_action_bar)
        self.asset_action_grid.setContentsMargins(0, 0, 0, 0)
        self.asset_action_grid.setSpacing(4)
        self.import_button = self._button('+ 导入', self.import_requested.emit)
        self.remove_asset_button = self._button('移除', self._request_remove_asset)
        self.place_row_button = self._button('✦ 所选等高一行', lambda: self._place_checked(False))
        self.place_row_button.setProperty('composerPrimary', True)
        self.place_template_button = self._button('所选套版式', lambda: self._place_checked(True))
        title_row.addWidget(self.asset_controls)
        for btn in (self.import_button,self.remove_asset_button,self.place_row_button,self.place_template_button):
            btn.setFixedHeight(24)
        asset_header.addWidget(self.asset_action_bar)
        asset_body.addWidget(self.asset_header_bar)

        # Same shelf controls for bottom, drawer and floating modes.
        self.assets = ComposerAssetShelf()
        self.assets.enable_management()
        self.assets.rename.connect(self.controller.rename_asset)
        self.assets.activate_asset.connect(self.activate_asset)
        self.controller.revision_shelf_changed.connect(self._sync_revision_controls)
        self.controller.revision_shelf_changed.connect(self.sync_layers)
        self.canvas.panel_menu=self.panel_menu
        self.rename_shortcut=QShortcut(QKeySequence('F2'),self.canvas.view,activated=self.rename_selected)
        self.rename_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.filter_bar=QWidget()
        self.filters=FlowLayout(self.filter_bar)
        self.module_filter=''
        self.unplaced=QCheckBox(composer_label('未放入','Unused'))
        self.unplaced.toggled.connect(self.filter_assets)
        self.filters.addWidget(self.unplaced)
        self.cleanup_button=QPushButton(composer_label('清理未使用旧副本','Clean unused copies'))
        self.cleanup_button.clicked.connect(self.controller.cleanup_revisions)
        self.filters.addWidget(self.cleanup_button)
        self.cleanup_button.hide()
        self.filter_buttons={}
        asset_body.addWidget(self.filter_bar)
        self.canvas.scene_rendered.connect(self.update_placement)
        
        asset_body.addWidget(self.assets, 1)
        self.set_asset_mode('bottom')
        self.assets.files_dropped.connect(self.files_import_requested)
        self.canvas.view.files_dropped.connect(self.canvas_files_import_requested)
        self.canvas.view.panel_dropped.connect(self.drop_asset)

        # Streamlined Right Inspector (Demo v3 hierarchy + preserved drawing/style/advanced tools!)
        self.inspector_dialog=self._dialog('对象属性 / 图层',320)
        self.inspector_dialog.setProperty('parameterScrollSurface',True)
        scroll=QScrollArea()
        scroll.setObjectName('ComposerInspectorScroll')
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content=QWidget()
        body=QVBoxLayout(content)
        body.setContentsMargins(10, 8, 12, 16)
        body.setSpacing(9)
        self.selection_label=QLabel('未选择对象')
        self.selection_label.setObjectName('ComposerSelectionSummary')
        body.addWidget(self.selection_label)
        self.arrangement = ComposerArrangementControls(self, body)
        self.format_controls=SharedLayoutControls()
        self.format_controls.setObjectName('ComposerFormatControls')
        self.format_controls.layout().setContentsMargins(0, 4, 0, 2)
        self.format_controls.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Maximum)
        for button,_ in self.format_controls._insert_buttons:button.hide()
        self.format_controls.style_requested.connect(self.controller.apply_style)

        # Card-padded geometry, layers, format, export sections
        self.geometry_section = QFrame()
        self.geometry_section.setObjectName('ComposerSection')
        geo_sec_layout = QVBoxLayout(self.geometry_section)
        geo_sec_layout.setContentsMargins(9, 8, 9, 9)
        geo_sec_layout.setSpacing(6)
        geometry_title = QLabel('子图毫米坐标')
        geometry_title.setObjectName('ComposerSectionTitle')
        geo_sec_layout.addWidget(geometry_title)
        self.geometry=QWidget()
        geometry_form=QGridLayout(self.geometry)
        geometry_form.setContentsMargins(0,0,0,0)
        geometry_form.setHorizontalSpacing(6)
        geometry_form.setVerticalSpacing(3)
        self.geometry_fields={}
        for index,(field_text,key) in enumerate((('X (mm)','x_mm'),('Y (mm)','y_mm'),('宽 W (mm)','width_mm'),('高 H (mm)','height_mm'))):
            spin=QDoubleSpinBox()
            spin.setDecimals(1)
            spin.setFixedHeight(25)
            spin.setRange(-5000 if key in {'x_mm','y_mm'} else .1,5000)
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda value,k=key:self._geometry_change(k,value))
            lbl_geo = QLabel(field_text); lbl_geo.setObjectName('ComposerFieldLabel')
            geometry_form.addWidget(lbl_geo, 2 * (index // 2), index % 2)
            geometry_form.addWidget(spin, 2 * (index // 2) + 1, index % 2)
            self.geometry_fields[key]=spin
        geo_sec_layout.addWidget(self.geometry)
        self.rotation_spin=QDoubleSpinBox()
        self.rotation_spin.setFixedHeight(25)
        self.rotation_spin.setRange(-360,360)
        self.rotation_spin.setSuffix('°')
        self.rotation_spin.valueChanged.connect(self._rotation_change)
        rot_lbl = QLabel('旋转'); rot_lbl.setObjectName('ComposerFieldLabel')
        geometry_form.addWidget(rot_lbl, 4, 0)
        geometry_form.addWidget(self.rotation_spin, 4, 1)
        self.aspect=QCheckBox('锁定图片宽高比')
        self.aspect.toggled.connect(self._aspect_change)
        geo_sec_layout.addWidget(self.aspect)
        quick_obj = QHBoxLayout(); quick_obj.setSpacing(5)
        quick_obj.addWidget(self._button('锁定 / 解锁', lambda: self.controller.perform('锁定', self.canvas.toggle_lock_selected)), 1)
        quick_obj.addWidget(self._button('删除选中', lambda: self.controller.perform('删除', self.canvas.delete_selected)), 1)
        geo_sec_layout.addLayout(quick_obj)
        body.addWidget(self.geometry_section)
        # Restore general object ordering for text and shapes as well as panels.
        arrange = QToolButton(self.geometry_section)
        # Match Composer menu-button style & full row width
        arrange.setObjectName('ComposerMenuButton')
        arrange.setFixedHeight(26)
        arrange.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        
        arrange.setText(composer_label('排列对象','Arrange objects'))
        arrange.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(arrange)
        for zh, en, mode in (('左对齐','Left','left'),('水平居中','Horizontal center','hcenter'),('右对齐','Right','right'),
                             ('顶对齐','Top','top'),('垂直居中','Vertical center','vcenter'),('底对齐','Bottom','bottom')):
            menu.addAction(composer_label(zh,en), lambda _checked=False,m=mode: self.controller.perform('排列',lambda:self.canvas.align_selected(m)))
        for zh,en,axis in (('水平等间距','Distribute horizontally','horizontal'),('垂直等间距','Distribute vertically','vertical')):
            menu.addAction(composer_label(zh,en),lambda _checked=False,a=axis:self.controller.perform('等间距',lambda:self.canvas.distribute_selected(a)))
        menu.addAction(composer_label('统一尺寸','Same size'),lambda:self.controller.perform('统一尺寸',self.canvas.make_selected_same_size))
        arrange.setMenu(menu)
        geo_sec_layout.addWidget(arrange)
        self.general_arrange = arrange
        
        self._build_revision_controls(body)
        self._build_typography_controls(body)

        # Layers Section
        layers_sec = QFrame()
        layers_sec.setObjectName('ComposerSection')
        layers_lay = QVBoxLayout(layers_sec)
        layers_lay.setContentsMargins(9, 8, 9, 9)
        layers_lay.setSpacing(6)
        layers_head = QHBoxLayout(); layers_head.setContentsMargins(0, 0, 0, 0)
        layers_title = QLabel('子图与角标图层')
        layers_title.setObjectName('ComposerSectionTitle')
        layers_sub = QLabel('点字母选角标')
        layers_sub.setObjectName('ComposerFieldLabel')
        layers_head.addWidget(layers_title)
        layers_head.addStretch(1)
        layers_head.addWidget(layers_sub)
        layers_lay.addLayout(layers_head)
        self.layer_list=QListWidget()
        self.layer_list.setObjectName('ComposerLayerList')
        self.layer_list.setMaximumHeight(168)
        self.layer_list.itemClicked.connect(self._select_layer)
        self.layer_list.itemChanged.connect(self._toggle_layer_visible)
        layers_lay.addWidget(self.layer_list)
        self.layers_sec=layers_sec
        layers_sec.hide()
        self.layers_toggle=self._button('▸ 图层与对象列表',self._toggle_layers_panel)
        self.layers_toggle.setCheckable(True)
        self.layers_toggle.setObjectName('ComposerAccToggle')
        body.addWidget(self.layers_toggle)
        body.addWidget(layers_sec)

        # Text / Line / Shape Format Section (ALWAYS preserved for drawing lines/arrows/shapes/text!)
        format_sec = QFrame()
        format_sec.setObjectName('ComposerSection')
        format_lay = QVBoxLayout(format_sec)
        format_lay.setContentsMargins(9, 8, 9, 9)
        format_lay.setSpacing(5)
        format_lay.addWidget(self.format_controls)
        body.addWidget(format_sec)

        # Collapsible Advanced Legacy Tools (Z-order, Group/Ungroup, Copy/Paste/Preset Styles, Frame View)
        self.advanced_toggle = self._button('▸ 高级对象与标注样式（组合 / 置顶 / 样式预设）', self._toggle_advanced_tools)
        self.advanced_toggle.setObjectName('ComposerCollapseToggle')
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setFixedHeight(26)
        body.addWidget(self.advanced_toggle)

        self.advanced_panel = QFrame()
        self.advanced_panel.setObjectName('ComposerAdvancedCard')
        self.advanced_layout = QVBoxLayout(self.advanced_panel)
        self.advanced_layout.setContentsMargins(8, 6, 8, 8)
        self.advanced_layout.setSpacing(5)
        zoom_controls = self.canvas.zoom_controls
        zoom_controls.snap_button.hide()
        z_row = QHBoxLayout(); z_row.setSpacing(5)
        z_row.addWidget(self._button('置顶', lambda: self.controller.perform('图层', lambda: self.canvas.layer_selected('front'))), 1)
        z_row.addWidget(self._button('置底', lambda: self.controller.perform('图层', lambda: self.canvas.layer_selected('back'))), 1)
        self.advanced_layout.addLayout(z_row)

        legacy_row=QHBoxLayout()
        for b in (self.legacy_grid_label,self.grid_combo,self.legacy_grid_button):
            legacy_row.addWidget(b)
        self.advanced_layout.addLayout(legacy_row)
        self.advanced_panel.hide()
        body.addWidget(self.advanced_panel)

        # Fold detailed commands into the advanced section.
        self.same_size_button=self._button('统一尺寸',lambda:self.controller.perform('统一尺寸',self.canvas.make_selected_same_size))
        common=QHBoxLayout()
        common.addWidget(self.distribute_button)
        common.addWidget(self.same_size_button)
        self.advanced_layout.addLayout(common)
        
        # Compact Export Settings Section
        export_sec = QFrame()
        export_sec.setObjectName('ComposerSection')
        export_lay = QVBoxLayout(export_sec)
        export_lay.setContentsMargins(9, 8, 9, 9)
        export_lay.setSpacing(6)
        
        exp_title = QLabel('导出设置')
        exp_title.setObjectName('ComposerSectionTitle')
        export_lay.addWidget(exp_title)
        export_row = QHBoxLayout(); export_row.setSpacing(6)
        dpi_lbl = QLabel('DPI'); dpi_lbl.setObjectName('ComposerFieldLabel')
        self.dpi_combo=QComboBox()
        self.dpi_combo.setFixedHeight(25)
        self.dpi_combo.addItems(['300','600','1200'])
        self.dpi_combo.setCurrentText('600')
        self.source_check=QCheckBox('附带源数据包')
        export_row.addWidget(dpi_lbl)
        export_row.addWidget(self.dpi_combo)
        # Avoid forcing the English checkbox and DPI selector into one narrow row.
        export_row.addStretch(1)
        export_lay.addLayout(export_row)
        export_lay.addWidget(self.source_check)
        
        # Export every Figure in document order.
        self.export_all_button = self._button('导出全部页', self.export_all_requested.emit)
        export_lay.addWidget(self.export_all_button)
        self.typography_section.layout().addWidget(export_sec,9,0,1,2)
        export_sec.setObjectName('ComposerExportSummary')

        scroll.setWidget(content)
        self.inspector_dialog.layout().addWidget(scroll)
        self.inspector_body=body
        self.preflight_button=self._button('导出预检',self.canvas.preflight_requested.emit)
        self.preflight_button.setProperty('composerPrimary', True)
        self.preflight_button.setFixedHeight(26)
        self.typography_check.hide()
        # Scene-only helpers are not part of publication artwork.
        self.origin_toggle=QPushButton(composer_label('来源角标','Sources'))
        self.origin_toggle.setObjectName('ComposerTogglePill')
        self.origin_toggle.setCheckable(True)
        self.origin_toggle.setFixedHeight(26)
        self.origin_toggle.toggled.connect(lambda _:self.canvas.render() if self.canvas.project else None)
        self.origin_toggle.setParent(self)
        self.origin_toggle.hide()
        

        self.controller.tools.properties_requested.connect(self.show_inspector)
        self.controller.tools.message.connect(self.status_changed.emit)
        self.canvas.scene.selectionChanged.connect(self.sync_selection)
        self.canvas.pages_changed.connect(self.sync_pages)
        self.canvas.document_changed.connect(self.sync_layers)
        self.canvas.scene.selectionChanged.connect(self._sync_resize_handles)
        self.controller.undo_group.canUndoChanged.connect(self.undo_button.setEnabled)
        self.controller.undo_group.canRedoChanged.connect(self.redo_button.setEnabled)
        self.undo_button.setEnabled(False)
        self.redo_button.setEnabled(False)
        self._build_group_annot_controls(body)
        self.canvas.panel_edit_requested.connect(self.open_panel_editor)
        from ui.widgets.composer_context import ComposerContext
        self.context=ComposerContext(self,format_sec,geometry_title,rot_lbl)
        page=self.arrangement.page
        self.number_tool.clicked.connect(page.clickbtn.click)
        self.box_tool.clicked.connect(page.box.click)
        self.canvas.zoom_controls.marquee_button.toggled.connect(self.box_tool.setChecked)
        self.box_tool.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.box_tool.customContextMenuRequested.connect(lambda _:page.box_objects())
        
        
        self.retranslate()

    def _button(self,label,callback):
        button=QPushButton(_text(label))
        button.setObjectName('ComposerToolbarButton')
        button.setProperty('composerLabel',label)
        button.setMinimumWidth(0)
        button.clicked.connect(callback)
        return button

    def _tool_button(self,kind,label):
        button=QToolButton()
        button.setObjectName('ComposerTool_'+kind)
        button.setFixedSize(34,34);button.setIconSize(QSize(21,21))
        # Use unified vector icon for bracket tool too
        button.setIcon(composer_tool_icon(kind))
        
        button.setProperty('composerTip',label)
        button.setToolTip(_text(label));button.setAccessibleName(_text(label))
        return button

    def activate_tool(self,kind):
        if hasattr(self,'arrangement'):
            if self.arrangement.page.numbering:
                self.arrangement.page.toggle()
            self.canvas.zoom_controls.marquee_button.setChecked(False)
        if kind not in {'select','pan'}:
            self.add_annotation(kind)
            return
        self.controller.flush_edits()
        self.draw.cancel()
        self.canvas.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag if kind=='pan' else QGraphicsView.DragMode.RubberBandDrag)
        self.tool_buttons[kind].setChecked(True)

    def _dialog(self,title,width):
        dialog=QDialog(self,Qt.WindowType.Tool)
        dialog.setWindowTitle(title)
        dialog.resize(width,620)
        dialog.setLayout(QVBoxLayout())
        dialog.layout().setContentsMargins(8,8,8,8)
        return dialog

    def set_project(self,project):
        changed=project is not self.canvas.project
        # A draft belongs to the project that opened it.
        
        self.controller.flush_edits()
        self.canvas.set_project(project)
        if changed:self.controller.reset()
        self.sync_pages()
        self.refresh_assets()
        self.sync_selection()

    # Selection, filtering and navigation share the project UUID.
    def filter_assets(self,*_):
        for i in range(self.assets.count()):
            item=self.assets.item(i)
            item.setHidden(bool((self.module_filter and item.data(MODULE)!=self.module_filter)
                                or (self.unplaced.isChecked() and item.data(PLACED))))

    def choose_filter(self,name):
        self.module_filter=name
        for key,button in self.filter_buttons.items():button.setChecked(key==name)
        self.filter_assets()

    def update_placement(self):
        project=self.canvas.project
        if not project:return
        used=used_assets(project)
        self.filter_bar.setVisible(self.assets.count()>0)
        if self.assets._flow_mode=='bottom':
            self.assets.setMinimumHeight(62 if self.assets.count() else 26)
            self.assets.setMaximumHeight(68 if self.assets.count() else 30)
        self.cleanup_button.setVisible(bool(unused_revisions(project)))
        modules={''}
        for i in range(self.assets.count()):
            item=self.assets.item(i)
            modules.add(item.data(MODULE) or '')
            placed=item.data(Qt.ItemDataRole.UserRole) in used
            item.setData(PLACED,placed)
            item.setData(ASSET_SUBTITLE_ROLE,(label('已放画布','Placed')+' · ' if placed else '')+(item.data(MODULE) or ''))
        for key in sorted(modules):
            if key not in self.filter_buttons:
                btn=QPushButton(key or label('全部','All'))
                btn.setCheckable(True)
                btn.setFixedHeight(23)
                btn.clicked.connect(lambda _,k=key:self.choose_filter(k))
                self.filters.addWidget(btn)
                self.filter_buttons[key]=btn
        # Prune stale-language filter buttons so zh/en switching leaves zero hidden orphan widgets
        for key in list(self.filter_buttons):
            if key not in modules:
                stale = self.filter_buttons.pop(key)
                self.filters.removeWidget(stale)
                stale.setParent(None)
                stale.deleteLater()
        
        for key,btn in self.filter_buttons.items():btn.setVisible(key in modules)
        self.choose_filter(self.module_filter if self.module_filter in modules else '')

    def activate_asset(self,uid):
        project=self.canvas.project
        if not project or not project.get_panel(uid):return
        for page in sorted(project.composer_figures,key=lambda page:page is not self.canvas.current_figure()):
            for ref in page.panel_refs:
                if ref.panel_uid!=uid:continue
                if page is not self.canvas.current_figure():self.canvas.set_active_page(page.figure_uid)
                self.focus_ref(ref.ref_uid)
                return
        self.place_asset(uid)

    def focus_ref(self,uid):
        target=next((it for it in self.canvas.scene.items() if it.data(0)=='panel_ref' and it.data(1)==uid),None)
        if target is None:return
        self.canvas.scene.clearSelection()
        target.setSelected(True)
        self.canvas.view.centerOn(target)
        self.canvas.view.setFocus()

    def rename_selected(self):
        ref=self.revision.selected_one()
        if not ref:return
        old=asset_name(self.canvas.project.get_panel(ref.panel_uid))
        name,ok=QInputDialog.getText(self,'Composer',label('素材名称','Asset name'),text=old)
        if ok:self.controller.rename_asset(ref.panel_uid,name)

    def panel_menu(self,menu,item):
        # Preserve multi-selection for nesting from a panel context menu.
        page=self.arrangement.page
        if not item.isSelected() or len(page.cmd.selected())<2:
            self.focus_ref(item.ref.ref_uid)
        menu.addAction(label('编为跨行排版组…','Nest panels…'),lambda:page.run(page.group)).setEnabled(len(page.cmd.selected())>=2)
        menu.addAction(label('解散排版组','Unnest panels'),lambda:page.run(page.cmd.group)).setEnabled(
            any(r.ref_uid in g['ids'] for r in page.cmd.selected() for g in page.cmd.config()['groups']))
        menu.addSeparator()
        if len(page.cmd.selected())>1:
            return
        
        for zh,en,slot,enabled in [
            ('回源编辑','Edit source',self.source_edit_button.click,self.source_edit_button.isEnabled()),
            ('原位换图…','Replace in place…',self.revision_replace.click,self.revision_replace.isEnabled()),
            ('裁切 / 局部放大…','Crop / linked inset…',None,True),
            ('重命名素材… (F2)','Rename asset… (F2)',self.rename_selected,True),
            ('刷新源图','Refresh source',self.revision_refresh.click,self.revision_refresh.isEnabled()),
            ('锁定 / 解锁','Lock / unlock',lambda:self.controller.perform('Lock',self.canvas.toggle_lock_selected),True),
            ('从画布移除','Remove from canvas',self.delete_button.click,not item.ref.locked)]:
            if slot is None:
                sub=menu.addMenu(label(zh,en))
                for title,btn in [(label('调整裁切','Crop'),self.revision_crop),(label('联动局部放大','Linked inset'),self.revision_inset)]:
                    sub.addAction(title,btn.click).setEnabled(btn.isEnabled())
            else:menu.addAction(label(zh,en),slot).setEnabled(enabled)
        menu.addSeparator()
    

    def refresh_assets(self,project=None):
        project=project or self.canvas.project
        if project is None:return
        current=self.assets.currentItem()
        selected=current.data(Qt.ItemDataRole.UserRole) if current else None
        checked = set(self._checked_assets())
        self.assets.pending.stop()
        self.assets.clear()
        # Keep referenced originals available to every figure, independent of shelf visibility.
        replaced = {p.data.get('layout_parent') for p in project.panels
                    if p.data.get('layout_replace_in_shelf') and not p.data.get('layout_undone')}
        for panel in project.panels:
            if panel.panel_uuid in replaced or panel.data.get('layout_undone'):
                continue
            
            thumbnail=self.canvas.panel_thumbnail(panel)
            # Keep generated assets available to relink when their file is missing.
            display_name=asset_name(panel)
            if thumbnail is None or thumbnail.isNull():
                if not panel.data.get('export_item_key'):
                    continue
                thumbnail=QPixmap(96,64)
                thumbnail.fill(QColor('#433931'))
                if not panel.data.get('composer_name'):
                    display_name=Path(panel.data.get('image_path','')).name or display_name
            
            ratio = thumbnail.width() / max(1, thumbnail.height())
            src_mod = str(panel.data.get('source_module') or panel.source_module or panel.panel_type or '').strip()
            subtitle = f'{src_mod} · {ratio:.2f}:1' if src_mod else f'{ratio:.2f}:1'
            item=QListWidgetItem(QIcon(thumbnail), display_name)
            item.setData(Qt.ItemDataRole.UserRole,panel.panel_uuid)
            item.setData(ASSET_SUBTITLE_ROLE, subtitle)
            item.setData(MODULE,origin(panel))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            item.setCheckState(Qt.CheckState.Checked if panel.panel_uuid in checked else Qt.CheckState.Unchecked)
            item.setToolTip(f'{display_name}\n{subtitle}')
            self.assets.addItem(item)
            if panel.panel_uuid==selected:self.assets.setCurrentItem(item)

        self.update_placement()

    def selected_asset_uuid(self):
        item=self.assets.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def attach_chart_controls(self,controls):
        # Chart-only properties share the selected panel's edit card.
        self.revision_section.layout().addWidget(controls,4,0,1,2)
        

    def _toggle_advanced_tools(self):
        expanded = self.advanced_toggle.isChecked()
        self.advanced_panel.setVisible(expanded)
        prefix = '▾ ' if expanded else '▸ '
        text = label('更多属性','More properties')
        self.advanced_toggle.setText(prefix + text)
        if hasattr(self,'context') and self.canvas.project:self.context.after_render()

    def dock_sidebar(self,shell):
        self._sidebar_shell=shell
        if not hasattr(self,'sidebar'):
            flat=self.controller.tools.bar.create_inline_panel()
            self.advanced_layout.addWidget(flat)
            scroll=self.inspector_dialog.findChild(QScrollArea)
            self.inspector_body.addStretch(1)
            self.inspector_dialog.layout().removeWidget(scroll)
            self.sidebar = scroll
            self.sidebar.setProperty('parameterScrollSurface',True)
            self.sidebar.setMinimumWidth(0)
            self.inspector_dialog.hide()
            from ui.widgets.workflow_forms import readable_forms
            from ui.widgets.responsive_action_grid import adapt_action_rows
            readable_forms(self.sidebar);adapt_action_rows(self.sidebar)
            # Re-apply explicit inspector & card gutters after workflow compact_sidebar_margins runs at startup.
            self.inspector_body.setContentsMargins(10, 8, 12, 16)
            self.inspector_body.setSpacing(9)
            self.arrangement.restore_margins()
            # Preserve card inner padding & compact numeric spinboxes after readable_forms
            for card_name in ('ComposerSection', 'ComposerSectionFirst', 'ComposerRouteSection'):
                for card in self.sidebar.findChildren(QFrame, card_name):
                    if card.layout() is not None:
                        card.layout().setContentsMargins(9, 7, 9, 8)
            for seg in self.sidebar.findChildren(QFrame, 'ComposerSegmentedBar'):
                if seg.layout() is not None:
                    seg.layout().setContentsMargins(2, 2, 2, 2)
            for spin in self.sidebar.findChildren(QDoubleSpinBox):
                spin.setMinimumHeight(25)
                spin.setFixedHeight(26)
            for combo in self.sidebar.findChildren(QComboBox):
                combo.setMinimumHeight(25)
                combo.setFixedHeight(26)
            
            self.advanced_layout.setContentsMargins(8, 7, 8, 8)
        return self.sidebar

    def _request_remove_asset(self):
        uid=self.selected_asset_uuid()
        if uid:self.remove_asset_requested.emit(uid)

    def place_asset(self, uid, scene_pos=None):
        self.place_assets([uid], scene_pos)

    def drop_asset(self, uid, position):
        panel = self.canvas.project.get_panel(uid) if self.canvas.project is not None else None
        if panel is None:
            return
        target = next((item for item in self.canvas.scene.items(position) if item.data(0) == 'panel_ref'), None)
        if target is None:
            self.place_assets([uid], position, center_at_position=True)
        elif target.ref.locked:
            self.status_changed.emit(label('请先解锁子图。', 'Unlock the panel first.'))
        
        else:
            self.choose_replacement(target.ref, panel, position)

    def choose_replacement(self, ref, asset, scene_pos=None):
        if ref.panel_uid == asset.panel_uuid:
            return
        frame_aspect = ref.width_mm / ref.height_mm
        if abs(self.canvas.panel_aspect(asset) / frame_aspect - 1) <= .06:
            self.revision.replace_panel(ref, asset, 'cover')
            return
        prompt = QDialog(self.canvas, Qt.WindowType.Popup)
        prompt.setObjectName('ComposerReplacePopup')
        prompt.setWindowTitle(label('原位换图', 'Replace panel in place'))
        layout = QVBoxLayout(prompt)
        title = QLabel(label(f'将「{asset_name(asset)}」换入子图 {ref.figure_label}',
                             f'Place “{asset_name(asset)}” in panel {ref.figure_label}'))
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setObjectName('ComposerSectionTitle')
        layout.addWidget(title)
        modes = {11: 'cover', 12: 'contain', 13: 'reflow'}
        for code, zh, en, tip_zh, tip_en in (
            (11, '裁切填满原框', 'Crop to fill frame', '保持外框，居中裁切新素材', 'Keep the frame and crop around the center'),
            (12, '完整放入原框', 'Fit entirely in frame', '完整显示新素材，外框内可留白', 'Show the entire asset, with space inside the frame if needed'),
            (13, '按新图比例调高', 'Set height from the new aspect ratio', '保留原宽度和角标', 'Keep the original width and panel label'),
        ):
            button = QPushButton(label(zh, en))
            button.setToolTip(label(tip_zh, tip_en))
            button.clicked.connect(lambda _checked=False, value=code: prompt.done(value))
            if code == 11:
                button.setDefault(True)
                button.setProperty('composerPrimary', True)
            layout.addWidget(button)
        cancel = QPushButton(label('取消', 'Cancel'))
        cancel.clicked.connect(prompt.reject)
        layout.addWidget(cancel)
        prompt.setMinimumWidth(265)
        prompt.adjustSize()
        scene_pos = scene_pos if scene_pos is not None else self.canvas._reference_rect(ref).center()
        view = self.canvas.view
        point = view.viewport().mapToGlobal(view.mapFromScene(scene_pos))
        screen = QGuiApplication.screenAt(point) or view.screen()
        bounds = screen.availableGeometry()
        prompt.move(max(bounds.left(), min(point.x() - prompt.width() // 2, bounds.right() - prompt.width() + 1)),
                    max(bounds.top(), min(point.y(), bounds.bottom() - prompt.height() + 1)))
        prompt.exec()
        if mode := modes.get(prompt.result()):
            self.revision.replace_panel(ref, asset, mode)
        prompt.deleteLater()

    def _choose_asset_for_replacement(self, anchor=None):
        ref = self.revision.selected_one()
        if ref is None:
            return
        menu = QMenu(self.canvas)
        for index in range(self.assets.count()):
            item = self.assets.item(index)
            uid = str(item.data(Qt.ItemDataRole.UserRole))
            asset = self.canvas.project.get_panel(uid)
            if asset is not None and uid != ref.panel_uid:
                menu.addAction(item.icon(), item.text(), lambda checked=False, chosen=asset: self.choose_replacement(ref, chosen))
        if menu.isEmpty():
            self.status_changed.emit(label('请先导入替换素材。', 'Import a replacement asset first.'))
            return
        anchor = anchor or self.revision_replace
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def _build_revision_controls(self, body):
        # Accented Source & Round-Trip Card matching V2 Composer reference
        section = QFrame()
        section.setObjectName('ComposerRouteSection')
        self.revision_section = section
        layout = QGridLayout(section)
        layout.setContentsMargins(9, 8, 9, 9)
        layout.setHorizontalSpacing(5)
        layout.setVerticalSpacing(5)

        head_row = QHBoxLayout()
        head_row.setContentsMargins(0, 0, 0, 0)
        head_row.setSpacing(6)
        title = QLabel('子图来源与回源返修')
        title.setObjectName('ComposerSectionTitle')
        self.source_route_badge = QLabel('未选子图')
        self.source_route_badge.setObjectName('ComposerRouteBadge')
        head_row.addWidget(title)
        head_row.addStretch(1)
        head_row.addWidget(self.source_route_badge)
        layout.addLayout(head_row, 0, 0, 1, 2)

        self.source_meta_label = QLabel('选中子图可查看来源。回源编辑只更新当前子图，保留原件。')
        self.source_meta_label.setObjectName('ComposerRouteBox')
        self.source_meta_label.setWordWrap(True)
        layout.addWidget(self.source_meta_label, 1, 0, 1, 2)

        # Compress single-panel actions when 0 or >1 panels are selected
        self.revision_detail_body = QWidget()
        detail_lay = QGridLayout(self.revision_detail_body)
        detail_lay.setContentsMargins(0, 0, 0, 0)
        detail_lay.setHorizontalSpacing(5)
        detail_lay.setVerticalSpacing(5)
        # Open the selected panel's internal workspace.
        self.source_edit_button=self._button('回源编辑',lambda:self._revision_selected(
            lambda ref:self.source_edit_requested.emit(ref.ref_uid)))
        self.source_edit_button.setProperty('composerPrimary', True)
        self.source_edit_button.setFixedHeight(28)
        detail_lay.addWidget(self.source_edit_button, 0, 0, 1, 2)

        self.revision_replace = self._button('原位换图', self._choose_asset_for_replacement)
        self.revision_refresh = self._button('刷新源图', lambda: self._revision_selected(
            lambda ref: self.refresh_asset_requested.emit(ref.ref_uid)))
        self.revision_crop = self._button('调整裁切', lambda: self._revision_selected(self.revision.toggle_crop))
        self.revision_reset = self._button('重置裁切', lambda: self._revision_selected(self.revision.reset_crop))
        self.revision_inset = self._button('联动局部放大', lambda: self._revision_selected(self.revision.add_inset))
        self.revision_review = self._button('确认箭头已复核', lambda: self._revision_selected(self.revision.review_arrows))
        for offset, button in enumerate((self.revision_replace, self.revision_refresh, self.revision_crop,
                                          self.revision_reset, self.revision_inset, self.revision_review)):
            button.setFixedHeight(25)
            detail_lay.addWidget(button, 1 + offset // 2, offset % 2)
        self.revision_info = QLabel()
        self.revision_info.setObjectName('ComposerFieldLabel')
        self.revision_info.setWordWrap(True)
        detail_lay.addWidget(self.revision_info, 4, 0, 1, 2)
        # Edit shelf name without changing the source.
        self.name_field=QLineEdit()
        self.name_field.setMinimumWidth(0)
        self.name_field.editingFinished.connect(lambda:self.controller.rename_asset(
            self.name_field.property('uid'),self.name_field.text()) if self.name_field.property('uid') else None)
        self.asset_name_label=QLabel(label('素材名称','Asset name'))
        detail_lay.addWidget(self.asset_name_label,5,0)
        detail_lay.addWidget(self.name_field,5,1)
        
        layout.addWidget(self.revision_detail_body, 2, 0, 1, 2)

        self.revision_fov_row = QWidget()
        fov_lay = QHBoxLayout(self.revision_fov_row)
        fov_lay.setContentsMargins(0, 0, 0, 0)
        fov_lay.setSpacing(5)
        self.fov_width = QDoubleSpinBox()
        # The field may shrink independently of its maximum seven-digit value.
        self.fov_width.setMinimumWidth(0)
        self.fov_width.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.fov_width.setFixedHeight(25)
        self.fov_width.setDecimals(2)
        self.fov_width.setRange(.01, 1_000_000)
        self.fov_width.setValue(200)
        self.fov_width.setSuffix(' µm')
        fov_lay.addWidget(self.fov_width, 1)
        self.revision_match = self._button('统一物理视野', lambda: self.revision.match_fov(self.fov_width.value()))
        self.revision_match.setFixedHeight(25)
        fov_lay.addWidget(self.revision_match, 1)
        layout.addWidget(self.revision_fov_row, 3, 0, 1, 2)
        # Place Source & Round-Trip card right below label_inspector so it is immediately discoverable!
        insert_idx = max(1, body.indexOf(self.arrangement.label_inspector) + 1)
        body.insertWidget(insert_idx, section)
        
        self.revision_bar = self.arrangement._float_bar('ComposerPanelFloat')
        self.revision_float_source = self.arrangement._button('回源编辑', 'Edit source', self.source_edit_button.click)
        self.revision_float_source.setProperty('composerPrimary', True)
        self.revision_float_source.setFixedHeight(24)
        self.revision_bar.layout().addWidget(self.revision_float_source)
        self.revision_float_replace = self.arrangement._button('原位换图', 'Replace in place',
                                                               lambda: self._choose_asset_for_replacement(self.revision_float_replace))
        self.revision_float_reset = self.arrangement._button('重置裁切', 'Reset crop', self.revision_reset.click)
        self.revision_float_done = self.arrangement._button('完成裁切', 'Finish crop', self.revision.apply_crop)
        self.revision_float_done.setProperty('composerPrimary', True)
        for button in (self.revision_float_replace,self.revision_float_reset,self.revision_float_done):
            button.setFixedHeight(24)
            self.revision_bar.layout().addWidget(button)
        # Make the same action available from the canvas float bar.
        
        self.canvas.scene_rendered.connect(self._sync_revision_controls)
        self.canvas.scene.selectionChanged.connect(self._sync_revision_controls)
        self.revision.crop_mode_changed.connect(self._sync_revision_controls)
        self._sync_revision_controls()

    def _revision_selected(self, action):
        if ref := self.revision.selected_one():
            action(ref)

    def _build_typography_controls(self, body):
        section = QFrame()
        section.setObjectName('ComposerSection')
        layout = QGridLayout(section)
        layout.setContentsMargins(9, 8, 9, 9)
        layout.setHorizontalSpacing(5)
        layout.setVerticalSpacing(5)
        title = QLabel('成稿字号统一')
        title.setObjectName('ComposerSectionTitle')
        layout.addWidget(title, 0, 0, 1, 2)
        self.typography_spins = {}
        for index, (key, name) in enumerate((('label_pt', '角标'), ('axis_pt', '轴标题'),
                                              ('tick_pt', '刻度'), ('legend_pt', '图例'))):
            spin = QDoubleSpinBox()
            spin.setRange(1, 72)
            spin.setDecimals(1)
            spin.setSingleStep(.5)
            spin.setSuffix(' pt')
            spin.setValue(TYPOGRAPHY_DEFAULTS[key])
            self.typography_spins[key] = spin
            layout.addWidget(QLabel(name), 1 + index // 2 * 2, index % 2)
            layout.addWidget(spin, 2 + index // 2 * 2, index % 2)
        # Figure-level font and selected-only typography application.
        self.typography_font = QComboBox()
        self.typography_font.addItems(FONT_FAMILIES)
        layout.addWidget(QLabel('字体'), 5, 0)
        layout.addWidget(self.typography_font, 5, 1)
        layout.addWidget(self._button('仅所选', lambda: self._apply_typography(False, selection_only=True)), 7, 1)
        
        # Keep all three scope actions in the same section.
        layout.addWidget(self._button('应用本页', lambda: self._apply_typography(False)), 6, 0)
        layout.addWidget(self._button('应用全部页', lambda: self._apply_typography(True)), 6, 1)
        self.typography_check = QCheckBox('字号检查')
        self.typography_check.toggled.connect(self._show_typography_checks)
        layout.addWidget(self.typography_check, 7, 0)
        
        self.free_typography=QCheckBox(label('同步覆盖画布自由文字与括号','Include text and brackets'))
        layout.addWidget(self.free_typography,8,0,1,2)
        self.typography_section = section
        body.addWidget(section)
        self.canvas.pages_changed.connect(self._sync_typography_controls)
        self.controller.typography_changed.connect(self._sync_typography_controls)
        self.canvas.scene_rendered.connect(self._draw_typography_checks)
        self._sync_typography_controls()

    # Pass the font and scope to the undoable document command.
    def _apply_typography(self, all_pages, *, selection_only=False):
        style = {key: spin.value() for key, spin in self.typography_spins.items()}
        style['font_family'] = self.typography_font.currentText()
        self.controller.set_typography(style, all_pages=all_pages, selection_only=selection_only,include_free=self.free_typography.isChecked())
        self.typography_check.setChecked(True)
    

    def _sync_typography_controls(self):
        figure = self.canvas.current_figure() if self.canvas.project is not None else None
        self.typography_section.setEnabled(figure is not None)
        style = figure.global_style.get('print_typography', TYPOGRAPHY_DEFAULTS) if figure else TYPOGRAPHY_DEFAULTS
        # Restore the current Figure font in the inspector.
        self.typography_font.setCurrentText(style.get('font_family','Arial'))
        
        for key, spin in self.typography_spins.items():
            spin.setValue(float(style.get(key, TYPOGRAPHY_DEFAULTS[key])))

    def _show_typography_checks(self, _checked):
        if self.canvas.project is not None:
            self.canvas.render()

    def _draw_typography_checks(self):
        for item in self.canvas.scene.items():
            if item.data(0)=='panel_ref' and abs(item.ref.panel_scale-1)>.0005:
                badge=self.revision.add_panel_badge(item,label('整块 ','Scale ')+f'{item.ref.panel_scale*100:.1f}%','#e4b181')
                badge.setPos(2,max(0,item.rect().height()-badge.rect().height()-2))
        if getattr(self,'origin_toggle',None) and self.origin_toggle.isChecked():
            for it in self.canvas.scene.items():
                if it.data(0)=='panel_ref':self.revision.add_panel_badge(it,origin(it.panel),'#538995',offset=40 if self.typography_check.isChecked() else 19)
        if self.canvas.project is None or not self.typography_check.isChecked():
            return
        journal = self._preflight_journal()
        for item in self.canvas.scene.items():
            if item.data(0) != 'panel_ref':
                continue
            result = panel_typography(self.canvas, item.ref, journal)
            if result is not None:
                caption, passing = result
                self.revision.add_panel_badge(item, caption, '#669c78' if passing else '#d67362' if passing is False else '#928477',
                                              offset=19 if self.revision.source_is_stale(item.panel) else 0)

    def _sync_revision_controls(self):
        if self.canvas.updating_scene:
            return
        refs = self.revision.selected()
        ref = refs[0] if len(refs) == 1 else None
        panel = self.revision.image(ref) if ref else None
        calibration = self.canvas.calibrated_image(panel)
        self.name_field.setEnabled(bool(ref))
        uid=ref.panel_uid if ref else ''
        if self.name_field.property('uid')!=uid or not self.name_field.hasFocus():
            self.name_field.setProperty('uid',uid)
            self.name_field.setText(asset_name(self.canvas.project.get_panel(uid)) if uid else '')
        self.revision_replace.setEnabled(ref is not None)

        self.revision_replace.setEnabled(ref is not None)
        self.revision_refresh.setEnabled(bool(panel and panel.data.get('source_panel_uuid')))
        # Scope single-image controls to single placements.
        self.revision_crop.setEnabled(bool(ref and not ref.locked
                                           and self.canvas.can_crop_image(panel)))
        self.revision_crop.setText(label('应用裁切','Apply crop') if ref and self.revision.crop_uid==ref.ref_uid
                                   else label('调整裁切','Crop'))
        self.revision_reset.setEnabled(bool(ref and (ref.crop_rect or ref.fit_mode == 'cover')))
        self.revision_inset.setEnabled(bool(calibration and not ref.inset_parent_uid))
        self.revision_float_replace.setEnabled(self.revision_replace.isEnabled())
        editing=bool(ref and self.revision.crop_uid==ref.ref_uid)
        self.revision_float_replace.setVisible(not editing)
        self.revision_float_source.setVisible(bool(ref and not ref.inset_parent_uid and not editing))
        # Populate read-only source identity summary and compact unused single-panel actions
        any_calibrated = any(self.canvas.calibrated_image(self.revision.image(item)) for item in refs)
        if hasattr(self, 'revision_detail_body'):
            self.revision_detail_body.setVisible(ref is not None)
        if hasattr(self, 'revision_fov_row'):
            self.revision_fov_row.setVisible(bool(calibration or (len(refs) > 1 and any_calibrated)))
        if hasattr(self, 'source_route_badge') and hasattr(self, 'source_meta_label'):
            if len(refs) > 1:
                self.source_route_badge.setText(label(f'已多选 {len(refs)} 张', f'{len(refs)} panels'))
                self.source_meta_label.setText(label(
                    f'已选中 {len(refs)} 张子图 · 下方可直接局部排版、跨行编组与批量调角标。',
                    f'{len(refs)} panels selected · Use Local layout, Nesting & Batch labels below.',
                ))
            elif ref is None:
                self.source_route_badge.setText(label('未选子图', 'No panel'))
                self.source_meta_label.setText(label('点击子图查看来源与回源；未选时下方直接排整页。',
                                                     'Click a panel for source & revision. Arrange the page below.'))
            else:
                src_mod = str((panel.data.get('source_module') if panel else '') or getattr(ref, 'source_module', '') or '').strip().lower()
                mod_map = {
                    'wb': 'Western Blot', 'wb_export_item': 'Western Blot',
                    'qpcr': 'qPCR', 'qpcr_export_item': 'qPCR',
                    'fluorescence': label('免疫荧光', 'Fluorescence'), 'fluoro': label('免疫荧光', 'Fluorescence'), 'fluoro_export_item': label('免疫荧光', 'Fluorescence'),
                    'ihc': 'IHC', 'ihc_export_item': 'IHC',
                    'brightfield': label('明场', 'Brightfield'), 'brightfield_export_item': label('明场', 'Brightfield'),
                    'external': label('外部素材', 'External'),
                }
                src_label = mod_map.get(src_mod, origin(panel) if panel else label('外部素材','External'))
                rev = int(panel.data.get('layout_revision', 0)) if panel and isinstance(panel.data, dict) else 0
                rev_txt = f' · v{rev}' if rev > 0 else ''
                panel_name = asset_name(panel) if panel else ref.figure_label
                self.source_route_badge.setText(label('子图 ','Panel ')+f'{ref.figure_label}{rev_txt}')
                if panel and panel.data.get('source_panel_uuid'):
                    detail = label(f'来源：{src_label}（{panel_name}）· 回源编辑只更新当前子图，保留原件。',
                                   f'Source: {src_label} ({panel_name}). Edits update in place and preserve the original.')
                elif panel and isinstance(panel, ExternalImagePanel) and str(panel.data.get('image_path', '')).lower().endswith('.svg'):
                    detail = label(f'来源：外部 SVG（{panel_name}）· 有可验证的原始数据时可重绘，否则只能调整外观。',
                                   f'Source: External SVG ({panel_name}). Appearance or verified data only.')
                else:
                    detail = label(f'来源：{src_label}（{panel_name}）· 支持原位换图或按来源边界处理。',
                                   f'Source: {src_label} ({panel_name}). Replace in place or edit within source rules.')
                self.source_meta_label.setText(detail)
        
        self.revision_float_done.setVisible(editing)
        self.revision_float_reset.setVisible(editing)
        self.revision_float_reset.setEnabled(self.revision_reset.isEnabled())
        self.arrangement.sync()
        self.revision_match.setEnabled(any_calibrated)
        review = bool(ref and any(a.properties.get('panel_ref_uid') == ref.ref_uid and a.properties.get('needs_review')
                                  for a in self.canvas.current_figure().annotations))
        self.revision_review.setEnabled(review)
        self.revision_review.setVisible(review)
        from core.chart_payload import layout_export_item_from_panel
        from core.models import QPCRPanel
        qualified = isinstance(panel, QPCRPanel) or bool(panel and (
            layout_export_item_from_panel(panel) or panel.data.get('direct_qpcr_layout_copy')))
        self.source_edit_button.setEnabled(bool(ref and not ref.inset_parent_uid
                                               and not ref.locked and qualified))
        self.revision_refresh.setVisible(self.revision_refresh.isEnabled())
        # Span Replace button cleanly when Refresh is hidden so no orphaned half-row remains
        solo_replace = self.revision_replace.isVisibleTo(self.revision_detail_body) and not self.revision_refresh.isVisibleTo(self.revision_detail_body)
        if bool(self.revision_replace.property('soloSpan')) != solo_replace:
            self.revision_replace.setProperty('soloSpan', solo_replace)
            details=self.revision_detail_body.layout()
            details.removeWidget(self.revision_replace)
            details.addWidget(self.revision_replace, 1, 0, 1, 2 if solo_replace else 1)
        self.revision_reset.setVisible(self.revision_reset.isEnabled())
        self.revision_crop.setVisible(self.revision_crop.isEnabled())
        self.revision_inset.setVisible(self.revision_inset.isEnabled())
        if calibration:
            width, height, scale_x, scale_y = calibration
            _, _, crop_width, crop_height = self.canvas.visible_crop(ref, width / height)
            self.revision_info.setText(label('视野', 'Field of view') +
                                       f' {width * crop_width * scale_x:g} × {height * crop_height * scale_y:g} µm')
            self.revision_info.setVisible(True)
        else:
            self.revision_info.clear()
            self.revision_info.setVisible(False)

    def place_assets(self, panel_uuids, scene_pos=None, *, center_at_position=False):
        # Finish a batch drop with one scene rebuild.
        panel_uuids = list(panel_uuids)
        if not panel_uuids:
            return

        def place():
            for index, uid in enumerate(panel_uuids):
                offset = index * 4 * MM_TO_PX
                position = scene_pos + QPointF(offset, offset) if scene_pos is not None else None
                self.canvas.place_panel(uid, position, defer_render=True, center_at_position=center_at_position,
                                        keep_on_page=len(panel_uuids) > 1)
            self.canvas.reference_changed()
            self.canvas.render()
        

        self.controller.perform('放置素材', place)
        self.sync_layers()

    def show_assets(self):
        self.set_asset_mode(self._assets_mode if self._assets_mode != 'hidden' else 'bottom')

    def set_asset_mode(self, mode):
        self._assets_mode = mode
        for layout in (self.workspace_layout, self.stage_layout, self.asset_dialog.layout()):
            layout.removeWidget(self.asset_pane)
        self.asset_dialog.hide()
        self.asset_pane.setParent(self)
        self.asset_pane.setMaximumWidth(16777215)
        self.asset_pane.setMaximumHeight(16777215)
        self.assets.set_flow(mode)

        # Rebuild compact action buttons layout cleanly per dock mode (Bottom single-row / Left 2x2 / Popup toolbar)
        all_btns=(self.import_button,self.remove_asset_button,self.place_row_button,self.place_template_button)
        self.asset_title_widget.layout().itemAt(1).widget().setVisible(mode=='bottom' and self.width()>950)
        self.asset_title_widget.layout().itemAt(0).widget().setVisible(mode not in ('left','popup'))
        # Keep dock switcher horizontal & flush-left in drawer/popup without empty left hole
        self._asset_title_spacer.setVisible(mode == 'bottom')
        self.asset_controls.setSizePolicy(
            QSizePolicy.Policy.Expanding if mode in ('left', 'popup') else QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        self.asset_controls.layout().setDirection(QBoxLayout.Direction.LeftToRight)
        for btn_m in self.asset_mode_buttons.values():
            self.asset_controls.layout().setStretchFactor(btn_m, 1 if mode in ('left', 'popup') else 0)
        
        for btn in all_btns:
            self.asset_action_grid.removeWidget(btn)
            btn.hide()

        if mode == 'left':
            self.asset_header.setDirection(QBoxLayout.Direction.TopToBottom)
            self.asset_action_grid.addWidget(self.place_row_button, 0, 0)
            self.asset_action_grid.addWidget(self.place_template_button, 0, 1)
            self.asset_action_grid.addWidget(self.import_button, 1, 0)
            self.asset_action_grid.addWidget(self.remove_asset_button, 1, 1)
            for b in (self.place_row_button, self.place_template_button, self.import_button, self.remove_asset_button):
                b.show()
            self.asset_pane.setMaximumWidth(244)
            self.asset_pane.setMinimumWidth(226)
            self.stage_layout.insertWidget(1, self.asset_pane)
        elif mode == 'popup':
            self.asset_header.setDirection(QBoxLayout.Direction.TopToBottom)
            self.asset_action_grid.addWidget(self.place_row_button, 0, 0)
            self.asset_action_grid.addWidget(self.place_template_button, 0, 1)
            self.asset_action_grid.addWidget(self.import_button, 1, 0)
            self.asset_action_grid.addWidget(self.remove_asset_button, 1, 1)
            for b in all_btns:
                b.show()
            self.asset_pane.setMinimumWidth(0)
            self.asset_dialog.layout().addWidget(self.asset_pane)
            self.asset_dialog.show()
            self.asset_dialog.raise_()
        else:
            self.asset_header.setDirection(QBoxLayout.Direction.LeftToRight)
            row_btns = (self.import_button, self.remove_asset_button,
                        self.place_row_button, self.place_template_button)
            for col, b in enumerate(row_btns):
                self.asset_action_grid.addWidget(b, 0, col)
                b.show()
            self.asset_pane.setMinimumWidth(0)
            if mode == 'bottom':
                self.workspace_layout.addWidget(self.asset_pane)

        self.asset_pane.setVisible(mode != 'hidden')
        if hasattr(self,'cleanup_button'):self.update_placement()
        for key, button in self.asset_mode_buttons.items():
            button.setChecked(key == mode)
        self.canvas.schedule_recenter_after_layout()

    def _asset_popup_closed(self, _result):
        if self._assets_mode == 'popup':
            self.set_asset_mode('hidden')

    def _checked_assets(self):
        return [str(self.assets.item(index).data(Qt.ItemDataRole.UserRole)) for index in range(self.assets.count())
                if self.assets.item(index).checkState() == Qt.CheckState.Checked]

    def _place_checked(self, use_template):
        checked = self._checked_assets()
        if checked:
            self.controller.place_arranged(checked, use_template)
            self.sync_selection()
        else:
            self.status_changed.emit(label('请在素材库勾选要放置的图片。', 'Check the assets to place in the asset shelf.'))

    def _apply_publication_page(self, index):
        key, _, _, width, height = PUBLICATION_PAGES[index]
        self.controller.set_page(width, height, key, reflow=True)

    def _flip_page(self):
        if self.canvas.project is not None:
            width, height = self.canvas._canvas_size_mm()
            self.controller.set_page(height, width, reflow=True, horizontal_template=DEFAULT_TEMPLATE)

    def show_inspector(self):
        self.sync_selection()
        if hasattr(self,'sidebar'):
            self._sidebar_shell.restore_right_panel()
            return
        self.inspector_dialog.move(self.mapToGlobal(QPoint(max(0,self.width()-340),45)))
        self.inspector_dialog.show()
        self.inspector_dialog.raise_()

    def add_annotation(self,kind):
        self.activate_tool('select')
        self.inspector_dialog.hide()
        self.draw.arm(kind)
        self.status_changed.emit(_text('在画布拖动创建；Shift 约束方向或比例，Esc 取消。'))

    def _finish_drawing(self,kind,rect,endpoints):
        self.draw.cancel()
        annotation=self.controller.add_annotation(kind,rect,endpoints)
        self.canvas.view.setFocus()
        if kind=='text':
            item=next((i for i in self.canvas.scene.items() if isinstance(i,ComposerTextItem) and i.annotation is annotation),None)
            if item is not None:item.begin_edit()
        self.status_changed.emit(_text('双击文字编辑 · Ctrl＋Enter 完成 · 属性中调整格式'))

    def sync_selection(self):
        if self.canvas.updating_scene:return
        self._syncing=True
        items=self.canvas.scene.selectedItems()
        eligible=sum(not record.locked for record in self.canvas._selected_records())
        self.distribute_button.setEnabled(eligible>=3)
        for action in self.distribute_actions.values():action.setEnabled(eligible>=3)
        self.format_controls.set_selection(items)
        self.selection_label.setText((f'{len(items)} object(s) selected' if get_language()=='en' else f'已选择 {len(items)} 个对象') if items else _text('未选择对象'))
        single=items[0] if len(items)==1 else None
        ref=getattr(single,'ref',None)
        ann=getattr(single,'annotation',None)
        self.geometry.setEnabled(ref is not None or ann is not None)
        if ref is not None:
            values={k:getattr(ref,k) for k in self.geometry_fields}
        elif ann is not None:
            values={'x_mm':ann.x_mm,'y_mm':ann.y_mm,'width_mm':ann.properties.get('width_mm',55),'height_mm':ann.properties.get('height_mm',20)}
        else:values={}
        for key,value in values.items():self.geometry_fields[key].setValue(value)
        self.rotation_spin.setEnabled(ann is not None and not ann.locked)
        self.rotation_spin.setValue(float(ann.properties.get('rotation_deg',0)) if ann else 0)
        self.aspect.setVisible(ref is not None)
        if ref is not None:self.aspect.setChecked(ref.aspect_locked)
        self._syncing=False
        self.arrangement.sync()
        self.sync_layers()
        self._layout_command_row()

    def _geometry_change(self,key,value):
        if not self._syncing:self.controller.move_resize({key:value})

    def _rotation_change(self,value):
        if self._syncing:return
        items=self.canvas.scene.selectedItems()
        if len(items)!=1 or not hasattr(items[0],'annotation') or items[0].annotation.locked:return
        def change():
            item=items[0]
            item.setRotation(value)
            item.annotation.properties['rotation_deg']=value
            self.canvas.annotation_changed()
        self.controller.perform('旋转文字 / 图形',change)

    def _aspect_change(self,value):
        if self._syncing:return
        items=self.canvas.scene.selectedItems()
        if len(items)==1 and hasattr(items[0],'ref'):
            self.controller.perform('宽高比',lambda:setattr(items[0].ref,'aspect_locked',value))

    def _sync_resize_handles(self):
        if self.canvas.updating_scene:
            return
        items = self.canvas.scene.selectedItems()
        for item in self.canvas.view.object_interaction.items():
            if item.data(0) == 'panel_ref':
                item.set_handles_visible(len(items) == 1 and item.isSelected() and not item.ref.locked)

    def sync_layers(self):
        if self.canvas.project is None:return
        figure=self.canvas.current_figure()
        self.delete_page_button.setEnabled(len(self.canvas.project.composer_figures)>1)
        selected_uids = frozenset(
            str(item.data(1)) for item in self.canvas.scene.selectedItems()
            if item.data(0) in {'panel_ref', 'annotation'}
        )
        signature=(
            tuple((r.ref_uid,r.visible,r.locked,r.panel_uid,asset_name(self.canvas.project.get_panel(r.panel_uid))) for r in figure.panel_refs)
            + tuple((a.annotation_uid,a.visible,a.locked,str(a.properties.get('content',a.type))) for a in figure.annotations)
        )
        if signature==self._layer_signature:
            self._sync_layer_highlight(selected_uids)
            return
        self._layer_signature=signature
        scroll=self.layer_list.verticalScrollBar().value()
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        modern = 'label_preset' in figure.canvas
        for ref in reversed(figure.panel_refs):
            panel=self.canvas.project.get_panel(ref.panel_uid)
            row = self._layer(ref.ref_uid,'panel_ref',asset_name(panel) if panel else '图片',ref.visible,ref.locked, checkable=not modern)
            if modern:
                self._set_panel_layer_controls(row, ref, panel, selected_uids)
        for ann in reversed(figure.annotations):
            if modern and ann.properties.get('role') == 'panel_label':
                continue  # Panel labels are directly selectable via each panel's clickable copper letter badge!
            name=ann.properties.get('content') if ann.type=='text' else ann.properties.get('shape_type','图形')
            self._layer(ann.annotation_uid,'annotation',name,ann.visible,ann.locked, checkable=True)
        self.layer_list.blockSignals(False)
        self.layer_list.verticalScrollBar().setValue(scroll)

    def _sync_layer_highlight(self, selected_uids):
        for index in range(self.layer_list.count()):
            item = self.layer_list.item(index)
            widget = self.layer_list.itemWidget(item)
            if widget is None:
                continue
            ref_uid = widget.property('layerRefUid')
            row_selected = bool(ref_uid and ref_uid in selected_uids)
            if widget.property('selectedRow') != row_selected:
                widget.setProperty('selectedRow', row_selected)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            pill = widget.findChild(QPushButton, 'ComposerLayerLabelPill')
            if pill is not None:
                label_uid = pill.property('layerLabelUid')
                pill_selected = bool(label_uid and label_uid in selected_uids)
                if pill.property('selectedLabel') != pill_selected:
                    pill.setProperty('selectedLabel', pill_selected)
                    pill.style().unpolish(pill)
                    pill.style().polish(pill)

    def _layer(self,uid,kind,name,visible,locked,*,checkable=True):
        item=QListWidgetItem('' if not checkable else (('🔒 ' if locked else '')+str(name).replace('\n',' ')[:35]))
        item.setData(Qt.ItemDataRole.UserRole,(kind,uid))
        if checkable:
            item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
        else:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        self.layer_list.addItem(item)
        return item

    @staticmethod
    def _layer_flag_icon(kind):
        pix = QPixmap(14, 14)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if kind in ('locked', 'unlocked'):
            color = QColor('#d97757' if kind == 'locked' else '#7d7266')
            p.setPen(QPen(color, 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if kind == 'locked':
                p.drawArc(QRectF(4.2, 1.8, 5.6, 5.6), 0, 180 * 16)
                p.drawLine(QPointF(4.2, 4.6), QPointF(4.2, 6.4))
                p.drawLine(QPointF(9.8, 4.6), QPointF(9.8, 6.4))
            else:
                p.drawArc(QRectF(5.5, 1.5, 5.6, 5.6), 0, 165 * 16)
                p.drawLine(QPointF(5.5, 4.3), QPointF(5.5, 6.4))
            p.setBrush(color if kind == 'locked' else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(3.0, 6.4, 8.0, 5.8), 1.4, 1.4)
        else:
            color = QColor('#bfb4a8' if kind == 'visible' else '#685e54')
            p.setPen(QPen(color, 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            path.moveTo(1.5, 7.0)
            path.quadTo(7.0, 2.2, 12.5, 7.0)
            path.quadTo(7.0, 11.8, 1.5, 7.0)
            p.drawPath(path)
            if kind == 'visible':
                p.setBrush(color)
                p.drawEllipse(QPointF(7.0, 7.0), 1.8, 1.8)
            else:
                p.drawLine(QPointF(2.5, 11.5), QPointF(11.5, 2.5))
        p.end()
        return QIcon(pix)

    def _set_panel_layer_controls(self, item, ref, panel, selected_uids=frozenset()):
        widget = QFrame()
        widget.setObjectName('ComposerLayerRow')
        widget.setProperty('layerRefUid', ref.ref_uid)
        widget.setProperty('selectedRow', ref.ref_uid in selected_uids)
        row = QHBoxLayout(widget)
        row.setContentsMargins(4, 2, 4, 2)
        row.setSpacing(5)
        angle = self.canvas.label_for_reference(ref.ref_uid)
        if angle is not None:
            angle_button = self._button(angle.properties.get('content', ''), lambda: self._select_object('annotation', angle.annotation_uid))
            angle_button.setObjectName('ComposerLayerLabelPill')
            angle_button.setProperty('layerLabelUid', angle.annotation_uid)
            angle_button.setProperty('selectedLabel', angle.annotation_uid in selected_uids)
            angle_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            angle_button.setFixedSize(24, 20)
            angle_button.setToolTip(label(f"选中角标「{angle.properties.get('content', '')}」", "Select panel label"))
            row.addWidget(angle_button)
        raw_title = asset_name(panel) if panel else '图片'
        clean_title = Path(raw_title).stem if '.' in raw_title and Path(raw_title).suffix.lower() in {'.jpg','.jpeg','.png','.tif','.tiff'} else raw_title
        title = self._button(clean_title, lambda: self._select_object('panel_ref', ref.ref_uid))
        title.setObjectName('ComposerLayerNameBtn')
        title.setFixedHeight(20)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        title.setToolTip(raw_title)
        row.addWidget(title, 1)
        for flag, icon_kind, zh, en in (
                ('locked', 'locked' if ref.locked else 'unlocked', '锁定 / 解锁', 'Lock / unlock'),
                ('visible', 'visible' if ref.visible else 'hidden', '显示 / 隐藏', 'Show / hide')):
            button = QPushButton()
            button.setObjectName('ComposerLayerIconBtn')
            button.setIcon(self._layer_flag_icon(icon_kind))
            button.setIconSize(QSize(13, 13))
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setFixedSize(22, 20)
            button.setToolTip(label(zh, en))
            button.setAccessibleName(label(zh, en))
            button.clicked.connect(lambda checked=False, key=flag: self._toggle_ref_flag(ref, key))
            row.addWidget(button)
        item.setSizeHint(QSize(0, 26))
        self.layer_list.setItemWidget(item, widget)

    def _toggle_ref_flag(self, ref, flag):
        def change():
            setattr(ref, flag, not getattr(ref, flag))
            self.canvas.reference_changed()
            self.canvas.render()
        self.controller.perform('调整子图图层', change)

    def _select_layer(self,item):
        kind,uid=item.data(Qt.ItemDataRole.UserRole)
        self._select_object(kind, uid)

    def _select_object(self, kind, uid):
        self.canvas.scene.clearSelection()
        target=next((i for i in self.canvas.scene.items() if i.data(0)==kind and i.data(1)==uid),None)
        if target is not None:target.setSelected(True)

    def _toggle_layer_visible(self,item):
        kind,uid=item.data(Qt.ItemDataRole.UserRole)
        figure=self.canvas.current_figure()
        values=figure.panel_refs if kind=='panel_ref' else figure.annotations
        target=next((v for v in values if getattr(v,'ref_uid',None)==uid or getattr(v,'annotation_uid',None)==uid),None)
        if target is None:return
        def change():
            target.visible=item.checkState()==Qt.CheckState.Checked
            self.canvas.annotation_changed()
            self.canvas.render()
        self.controller.perform('显隐',change)

    def sync_pages(self):
        # Present the batch command when there are multiple pages.
        project = self.canvas.project
        self.export_all_button.setEnabled(project is not None and len(project.composer_figures) > 1)
        self.export_all_button.setText(label('导出全部页', 'Export all pages'))
        self.export_all_button.setToolTip(label('PDF 合为一个文件。SVG、PNG、TIFF 按页保存到各自格式的文件夹。',
                                               'PDF combines the pages. SVG, PNG and TIFF save numbered pages in format-specific folders.'))
        if project is None:
            return
        
        self.delete_page_button.setEnabled(len(self.canvas.project.composer_figures)>1)
        self.pages_combo.blockSignals(True)
        self.pages_combo.clear()
        figure=self.canvas.current_figure()
        for page in self.canvas.project.composer_figures:self.pages_combo.addItem(page.figure_id,page.figure_uid)
        self.pages_combo.setCurrentIndex(self.pages_combo.findData(figure.figure_uid))
        self.pages_combo.blockSignals(False)
        width,height=self.canvas._export_page_size_mm()
        preset_index = next((index for index, (_, _, _, w, h) in enumerate(PUBLICATION_PAGES)
                             if abs(width - w) < .01 and abs(height - h) < .01), -1)
        self.publication_pages.setCurrentIndex(preset_index)
        legacy = 'label_preset' not in figure.canvas
        for control in (self.legacy_grid_label, self.legacy_grid_button, self.grid_combo):
            control.setVisible(legacy)
        self.page_button.setText(_text('页面'))
        self.page_button.setToolTip(f'{_text("页面设置")} · {width:g} × {height:g} mm')
        self.grid_combo.setCurrentText(self.canvas.layout_model.preset)

    def show_page_settings(self):
        dialog=QDialog(self)
        dialog.setWindowTitle('页面设置（与排版网格独立）')
        form=QFormLayout(dialog)
        presets=QComboBox()
        presets.addItem('自定义',None)
        for label,w,h in PAGE_PRESETS:presets.addItem(label,(w,h))
        width=QDoubleSpinBox();height=QDoubleSpinBox()
        for spin in (width,height):spin.setRange(10,2000);spin.setDecimals(3);spin.setSuffix(' mm')
        w,h=self.canvas._export_page_size_mm();width.setValue(w);height.setValue(h)
        def choose():
            value=presets.currentData()
            if value:width.setValue(value[0]);height.setValue(value[1])
        presets.activated.connect(choose)
        form.addRow('页面类型',presets);form.addRow('宽',width);form.addRow('高',height)
        def swap():
            w,h=width.value(),height.value();width.setValue(h);height.setValue(w)
        form.addRow(self._button('横 / 竖互换',swap))
        note=QLabel('单/双栏为示例，请以期刊要求为准。\n换页面不拉伸图片；旧工程按原导出尺寸转换到毫米。')
        note.setWordWrap(True);form.addRow(note)
        form.addRow(self._button('应用',dialog.accept))
        self._translate_widgets(dialog)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.controller.set_page(width.value(),height.value(),presets.currentText())

    def toggle_focus(self):
        self._focus_mode=not self._focus_mode
        if hasattr(self,'_sidebar_shell'):
            if self._focus_mode:
                self._focus_sidebar_collapsed=self._sidebar_shell.is_right_panel_collapsed()
                self._sidebar_shell.collapse_right_panel()
            elif not self._focus_sidebar_collapsed:
                self._sidebar_shell.restore_right_panel()
        self.command_bar.setVisible(not self._focus_mode)
        self.tool_rail.setVisible(not self._focus_mode)
        if self._focus_mode:self.asset_dialog.hide();self.inspector_dialog.hide()
        self._sync_command_buttons()
        self._layout_command_row()
        self.focus_changed.emit(self._focus_mode)

    def _sync_command_buttons(self):
        compact = self.isVisible() and self.width() <= 1400
        # Crisp vector undo/redo icons in compact topbar
        for button, icon_key, text_key, shortcut in (
            (self.undo_button, 'undo', '撤销', ' (Ctrl+Z)'),
            (self.redo_button, 'redo', '重做', ' (Ctrl+Y)'),
        ):
            full = _text(text_key)
            if compact:
                button.setText('')
                button.setIcon(composer_tool_icon(icon_key))
                button.setIconSize(QSize(15, 15))
                button.setFixedWidth(28)
            else:
                button.setIcon(QIcon())
                button.setText(full)
                button.setMinimumWidth(0)
                button.setMaximumWidth(16777215)
            button.setToolTip(full + shortcut)
            button.setAccessibleName(full)
            button.setFixedHeight(26)
        
        focus_txt = _text('退出专注' if self._focus_mode else '专注')
        self.focus_button.setText(focus_txt)
        self.focus_button.setToolTip(_text('退出专注' if self._focus_mode else '专注模式'))
        self.focus_button.setAccessibleName(focus_txt)
        self.focus_button.setFixedHeight(26)
        self.focus_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    # Narrow-safe journal page labels so mm dimensions and drop arrow never clip
    def _sync_publication_page_labels(self):
        narrow = self.width() < 960
        cur_idx = self.publication_pages.currentIndex()
        old = self.publication_pages.blockSignals(True)
        for index, (key, zh, en, width, height) in enumerate(PUBLICATION_PAGES):
            full_text = f'{label(zh, en)} ({width}×{height})'
            short_prefix = en.split()[0] if en else key
            compact_text = f'{short_prefix} {width}×{height}'
            display = compact_text if narrow else full_text
            if index < self.publication_pages.count():
                self.publication_pages.setItemText(index, display)
            else:
                self.publication_pages.addItem(display, key)
            self.publication_pages.setItemData(index, full_text, Qt.ItemDataRole.ToolTipRole)
        if 0 <= cur_idx < self.publication_pages.count():
            self.publication_pages.setCurrentIndex(cur_idx)
            self.publication_pages.setToolTip(
                str(self.publication_pages.itemData(cur_idx, Qt.ItemDataRole.ToolTipRole) or self.publication_pages.currentText())
            )
        else:
            self.publication_pages.setToolTip(label('期刊幅面预设', 'Journal page presets'))
        self.publication_pages.blockSignals(old)
    

    # Keep zoom and edit commands on one line.
    def _layout_command_row(self):
        wrapped=self.width()<990
        self.header_layout.setDirection(QBoxLayout.Direction.TopToBottom if wrapped else QBoxLayout.Direction.LeftToRight)
        self._action_row_stretch.setVisible(wrapped)
        if hasattr(self,'context'):
            self.context.preview_button.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed)
        self.focus_button.setVisible(self._focus_mode)
        self.publication_pages.setMaximumWidth(148 if self.width() < 960 else 224)
        self._sync_publication_page_labels()
        self.asset_title_widget.layout().itemAt(1).widget().setVisible(self._assets_mode=='bottom' and self.width()>950)
        if hasattr(self,'context'):self.context.retranslate()
    

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self._sync_command_buttons()
        self._layout_command_row()

    def export_dpi(self):return int(self.dpi_combo.currentText())
    def export_include_source(self):return self.source_check.isChecked()

    def interaction_hint(self):
        return _text('Ctrl＋滚轮缩放 · 双击编辑文字 · F2 重命名素材')

    def _preflight_journal(self):
        if self.canvas.project is None:
            return 'Nature'
        journal = self.canvas.current_figure().export_settings.get('preflight_journal', 'Nature')
        return journal if journal in PUBLICATION_RULES else 'Nature'

    def show_preflight(self):
        if self.canvas.project is None:
            return self.canvas.preflight_export(dpi=self.export_dpi())
        if not hasattr(self,'preflight_dialog'):
            self.preflight_dialog=self._dialog(label('投稿预检', 'Submission preflight'), 620)
            selectors = QHBoxLayout()
            selectors.addWidget(QLabel(label('目标期刊', 'Journal')))
            self.preflight_journal = QComboBox()
            self.preflight_journal.addItems(list(PUBLICATION_RULES))
            selectors.addWidget(self.preflight_journal)
            selectors.addWidget(QLabel(label('检查文件', 'Check output')))
            self.preflight_format = QComboBox()
            for name in ('pdf', 'svg', 'tiff', 'png'):
                self.preflight_format.addItem(name.upper(), name)
            selectors.addWidget(self.preflight_format)
            selectors.addStretch(1)
            self.preflight_dialog.layout().addLayout(selectors)
            content = QHBoxLayout()
            self.preflight_dialog.layout().addLayout(content, 1)
            self.preflight_preview=QLabel()
            self.preflight_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.preflight_preview.setObjectName('ComposerPreflightPreview')
            self.preflight_preview.setStyleSheet('background: #1c1916; border-radius: 6px;')
            self.preflight_list=QListWidget()
            self.preflight_list.setMinimumWidth(252)
            self.preflight_list.setWordWrap(True)
            self.preflight_list.itemDoubleClicked.connect(self._locate_preflight)
            content.addWidget(self.preflight_list, 1)
            content.addWidget(self.preflight_preview, 2)
            locate=QPushButton(label('定位所选问题对象','Locate selected issue'))
            locate.clicked.connect(lambda:self._locate_preflight(self.preflight_list.currentItem()))
            actions=QHBoxLayout()
            actions.addWidget(locate)
            actions.addWidget(self._button('导出图版', self.canvas.export_requested.emit))
            self.preflight_dialog.layout().addLayout(actions)
            self.preflight_journal.currentTextChanged.connect(self._change_preflight_journal)
            self.preflight_format.currentIndexChanged.connect(self._update_preflight)
        old = self.preflight_journal.blockSignals(True)
        self.preflight_journal.setCurrentText(self._preflight_journal())
        self.preflight_journal.blockSignals(old)
        figure = self.canvas.current_figure()
        default = 'tiff' if self._preflight_journal() == 'PLOS ONE' else 'pdf'
        old = self.preflight_format.blockSignals(True)
        self.preflight_format.setCurrentIndex(max(0, self.preflight_format.findData(figure.export_settings.get('preflight_format', default))))
        self.preflight_format.blockSignals(old)
        messages = self._update_preflight()
        screen = self.screen().availableGeometry()
        self.preflight_dialog.resize(min(900, screen.width()), min(570, screen.height()))
        self.preflight_dialog.show()
        self.preflight_dialog.raise_()
        return messages

    def _change_preflight_journal(self, journal):
        if self.canvas.project is None:
            return
        self.canvas.current_figure().export_settings['preflight_journal'] = journal
        desired = self.preflight_format.findData('tiff' if journal == 'PLOS ONE' else 'pdf')
        if self.preflight_format.currentIndex() != desired:
            self.preflight_format.setCurrentIndex(desired)
        else:
            self._update_preflight()
        if self.typography_check.isChecked():
            self.canvas.render()

    def _update_preflight(self, *_):
        if self.canvas.project is None:
            return []
        journal = self.preflight_journal.currentText()
        output_format = self.preflight_format.currentData()
        figure = self.canvas.current_figure()
        figure.export_settings['preflight_format'] = output_format
        dpi = self.export_dpi()
        messages = self.canvas.preflight_export(dpi=dpi, minimum_source_dpi=PUBLICATION_RULES[journal].min_dpi)
        try:
            measured, preview = inspect_candidate(self.canvas, journal, output_format, dpi)
            self.preflight_preview.setPixmap(preview)
            messages = measured + messages
        except (RuntimeError, OSError, ValueError) as exc:
            self.preflight_preview.clear()
            messages.insert(0, {'severity': 'error', 'message': label(f'实际导出检查失败。{exc}', f'Could not inspect the actual export. {exc}')})
        self.preflight_list.clear()
        for message in messages:
            # Keep machine severity keys out of the report.
            severity={'info':label('提示','Info'),'warning':label('警告','Warning'),'error':label('错误','Error')}.get(message.get('severity'),label('提示','Info'))
            item=QListWidgetItem(f"[{severity}] {message['message']}")
            
            if message.get('severity') in ('warning', 'error'):
                item.setForeground(QColor('#edbd78' if message['severity'] == 'warning' else '#f08c86'))
            item.setData(Qt.ItemDataRole.UserRole,message.get('object_uid'))
            self.preflight_list.addItem(item)
            # Give every actionable finding its own locate button.
            if message.get('object_uid'):
                row = QWidget()
                layout = QHBoxLayout(row)
                layout.setContentsMargins(4, 2, 4, 2)
                detail = QLabel(item.text())
                detail.setWordWrap(True)
                detail.setMinimumWidth(135)
                layout.addWidget(detail,1)
                locate = QPushButton(label('定位子图','Locate panel'))
                locate.clicked.connect(lambda _checked=False, finding=item: self._locate_preflight(finding))
                layout.addWidget(locate)
                item.setSizeHint(QSize(235,max(44,row.sizeHint().height())))
                self.preflight_list.setItemWidget(item,row)
        if not messages:self.preflight_list.addItem(label('未发现导出问题。','No export issues found.'))
        return messages

    def _locate_preflight(self,item):
        uid=item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not uid:
            self.status_changed.emit(label('此提示不对应单个对象。','This message does not refer to a single object.'))
            return
        self.canvas.scene.clearSelection()
        target=next((i for i in self.canvas.view.object_interaction.items() if self.controller.tools.item_key(i)==uid),None)
        if target is not None:
            # Return directly to the highlighted object.
            if hasattr(self,'preflight_dialog'):
                self.preflight_dialog.hide()
            self.canvas.view.setFocus()
            target.setSelected(True)
            self.controller.tools.frame_view('selection')
            self.canvas.view.centerOn(target)
        else:self.status_changed.emit(label('对象已移除，请重新运行预检。','Object removed. Run preflight again.'))

    def hideEvent(self,event):
        self.draw.cancel()
        self.asset_dialog.hide();self.inspector_dialog.hide()
        if hasattr(self,'preflight_dialog'):self.preflight_dialog.hide()
        super().hideEvent(event)

    def showEvent(self,event):
        super().showEvent(event)
        self._sync_command_buttons()
        self._layout_command_row()
        if self._assets_mode == 'popup' and not self._focus_mode:
            self.asset_dialog.show()

    def dragEnterEvent(self,event):
        if dropped_image_paths(event.mimeData(),COMPOSER_IMAGE_SUFFIXES):event.acceptProposedAction()
        else:super().dragEnterEvent(event)

    def dropEvent(self,event):
        paths=dropped_image_paths(event.mimeData(),COMPOSER_IMAGE_SUFFIXES)
        if paths:
            self.files_import_requested.emit(paths)
            event.acceptProposedAction()
        else:super().dropEvent(event)

    def closeEvent(self,event):
        self.draw.cancel()
        self.controller.flush_edits()
        self.asset_dialog.hide();self.inspector_dialog.close()
        super().closeEvent(event)

    def retranslate(self):
        # Dynamic shelf and inspector labels also follow in-session language changes.
        self._toggle_advanced_tools()
        self.general_arrange.setText(label('排列对象','Arrange objects'))
        for action,(zh,en) in zip(self.general_arrange.menu().actions(),[
                ('左对齐','Align left'),('水平居中','Center horizontally'),('右对齐','Align right'),
                ('顶对齐','Align top'),('垂直居中','Center vertically'),('底对齐','Align bottom'),
                ('水平等间距','Distribute horizontally'),('垂直等间距','Distribute vertically'),('统一尺寸','Same size')]):
            action.setText(label(zh,en))
        self.asset_name_label.setText(label('素材名称','Asset name'))
        self.unplaced.setText(label('未放入','Unused'))
        self.cleanup_button.setText(label('清理未使用旧副本','Clean unused copies'))
        self.origin_toggle.setText(label('来源角标','Sources'))
        self.free_typography.setText(label('同步覆盖画布自由文字与括号','Include text and brackets'))
        if '' in self.filter_buttons:self.filter_buttons[''].setText(label('全部','All'))
        if self.canvas.project:self.refresh_assets()
        
        self._retranslate_group_annot_controls()
        self._toggle_layers_panel()
        self.arrange_cancel.setText(label('取消预览','Cancel preview'))
        self.format_controls.retranslate()
        self.controller.tools.bar.retranslate()
        self.canvas.retranslate()
        retranslate_bound_widgets(self.canvas.zoom_controls.object_controls)
        self.arrangement.retranslate()
        self.publication_pages.clear()
        for key, zh, en, width, height in PUBLICATION_PAGES:
            self.publication_pages.addItem(f'{label(zh,en)} ({width}×{height})',key)
        self._translate_widgets(self)
        if hasattr(self,'sidebar'):
            self._translate_widgets(self.sidebar)
        self._sync_command_buttons()
        if self.canvas.project:self._sync_revision_controls()
        for direction,action_text in [('horizontal','水平等间距'),('vertical','垂直等间距')]:
            self.distribute_actions[direction].setText(_text(action_text))
        self.distribute_button.setMinimumWidth(self.distribute_button.fontMetrics().horizontalAdvance(_text('等间距'))+28)
        for button in self.tool_buttons.values():button.setAccessibleName(button.toolTip())
        self.sync_pages()
        self.sync_selection()
        self._layout_command_row()
        # Refresh canvas edit badges on in-session language switch
        if self.canvas.project is not None:
            self.canvas.render()
        
        self.snap_toggle.setAccessibleName(self.snap_toggle.toolTip())

    @staticmethod
    def _translate_widgets(root):
        for widget in [root,*root.findChildren(QWidget)]:
            if isinstance(widget,(QPushButton,QToolButton,QLabel,QCheckBox)):
                original=widget.property('composerLabel') or widget.text()
                if original in _EN:
                    widget.setProperty('composerLabel',original)
                    widget.setText(_text(original))
            if isinstance(widget,QComboBox):
                for index in range(widget.count()):
                    original=widget.itemData(index,Qt.ItemDataRole.UserRole+1) or widget.itemText(index)
                    if original in _EN:
                        widget.setItemData(index,original,Qt.ItemDataRole.UserRole+1)
                        widget.setItemText(index,_text(original))
            for field,getter,setter in [('composerTip',widget.toolTip,widget.setToolTip),('composerTitle',widget.windowTitle,widget.setWindowTitle)]:
                original=widget.property(field) or getter()
                if original in _EN:
                    widget.setProperty(field,original);setter(_text(original))


    def open_panel_editor(self,uid):
        ref=self.canvas.panel_reference(uid)
        if not ref or ref.locked:return
        self.focus_ref(uid)
        panel=self.canvas.project.get_panel(ref.panel_uid)
        if self.source_edit_button.isEnabled():
            self.source_edit_requested.emit(uid)
        elif isinstance(panel,ExternalImagePanel):
            path=self.canvas._external_source_path(panel)
            if path and path.suffix.lower()=='.svg':
                item=next((i for i in self.canvas.scene.items() if getattr(i,'ref',None) is ref),None)
                if item:item.show_panel_menu(None,edit_text=True)
            elif self.canvas.can_crop_image(panel):
                self.revision_crop.click()

    def grid_preview_active(self):
        return self._arrangement_preview is not None

    def cancel_arrangement_preview(self,*_):
        if not self._arrangement_preview:return
        from PyQt6 import sip
        cfg,item=self._arrangement_preview
        self._arrangement_preview=None
        for node,opacity in self._grid_originals:
            if not sip.isdeleted(node):node.setOpacity(opacity)
        self._grid_originals.clear()
        if not sip.isdeleted(item) and item.scene() is self.canvas.scene:
            self.canvas.scene.removeItem(item)
        self.arrange_cancel.hide()

    def apply_arrangement_preview(self):
        cfg,_=self._arrangement_preview
        self.cancel_arrangement_preview()
        self.arrangement.page.cmd.apply(cfg)

    def preview_grid(self, cfg):
        from core.composer_labels import sync_panel_labels
        from copy import deepcopy
        target,_=self.arrangement.page.cmd.plan(cfg)
        target.annotations=deepcopy(target.annotations)
        canvas=self.canvas
        previous=canvas._publication_figure
        canvas._publication_figure=target
        try:
            canvas._renumber_auto_labels()
            sync_panel_labels(target,MM_TO_PX)
            width,height=canvas._export_scene_size()
            image=canvas.export_preview(96,max_width=1200,max_height=960)
        finally:
            canvas._publication_figure=previous
        # Hide originals outside the paper as well; preserve selection and per-item opacity.
        self._grid_originals=[(node,node.opacity()) for node in canvas.scene.items()
                              if node.data(0) in ('panel_ref','annotation')]
        for node,_ in self._grid_originals:
            node.setOpacity(0)
        item=canvas.scene.addPixmap(image)
        item.setScale(min(width/image.width(),height/image.height()))
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        item.setZValue(5001)
        self._arrangement_preview=(cfg,item)
        self.arrange_cancel.show()

    def equal_panel_axis(self,axis):
        if axis not in ('width','height'):
            return False
        canvas=self.canvas
        selected=set(self.controller._selection())
        refs=[r for r in canvas.current_figure().panel_refs if r.visible and not r.locked and r.ref_uid in selected]
        if len(refs)<2:
            return False
        target=min(getattr(r,axis+'_mm') for r in refs)
        def apply():
            for ref in refs:
                scale=target/max(.01,getattr(ref,axis+'_mm'))
                ref.width_mm*=scale
                ref.height_mm*=scale
            canvas.reference_changed()
            canvas.render()
            self.controller._select([r.ref_uid for r in refs])
        self.controller.perform(label('等宽','Equal width') if axis=='width' else label('等高','Equal height'),apply)
        return True

    def _toggle_layers_panel(self):

        expanded = self.layers_toggle.isChecked()
        self.layers_sec.setVisible(expanded)
        prefix = '▾ ' if expanded else '▸ '
        self.layers_toggle.setText(prefix + label('图层与对象列表', 'Layers & objects'))

    def add_treatment_row(self, *, name: str | None = None, orientation: str | None = None, signs: list[str] | None = None):
        if self.canvas.project is None:
            return []
        from core.models.composer import AnnotationObject
        fig = self.canvas.current_figure()
        selected_refs = [i.ref for i in self.canvas.scene.selectedItems() if i.data(0) == 'panel_ref' and i.ref.visible]
        refs = selected_refs if selected_refs else [r for r in fig.panel_refs if r.visible]
        if not refs:
            self.status_changed.emit(label('请先放置至少一张图，再添加 ± 处理条件。', 'Place at least one image before adding a +/- condition row.'))
            return []

        if name is None or orientation is None or signs is None:
            dialog = QDialog(self)
            dialog.setWindowTitle(label('添加 + / − 处理条件行', 'Add + / - treatment row'))
            form = QFormLayout(dialog)
            name_edit = QLineEdit(name or 'Treatment')
            orient_combo = QComboBox()
            orient_combo.addItem(label('上方按列对齐（横排）', 'Top · align to columns'), 'top')
            orient_combo.addItem(label('左侧按行对齐（竖排）', 'Left · align to rows'), 'left')
            if orientation == 'left':
                orient_combo.setCurrentIndex(1)
            # Determine default column/row count for initial signs
            def _clusters(axis):
                sorted_r = sorted(refs, key=lambda r: (r.x_mm if axis == 'top' else r.y_mm))
                groups = []
                for r in sorted_r:
                    c = (r.x_mm + r.width_mm * 0.5) if axis == 'top' else (r.y_mm + r.height_mm * 0.5)
                    span = max(r.width_mm if axis == 'top' else r.height_mm, 4.0) * 0.55
                    if groups and abs(c - groups[-1][0]) <= span:
                        groups[-1][1].append(r)
                        groups[-1][0] = sum(((x.x_mm + x.width_mm * 0.5) if axis == 'top' else (x.y_mm + x.height_mm * 0.5)) for x in groups[-1][1]) / len(groups[-1][1])
                    else:
                        groups.append([c, [r]])
                return groups
            n_default = max(1, len(_clusters(orient_combo.currentData())))
            default_signs = ', '.join(['−'] + ['+'] * max(0, n_default - 1))
            signs_edit = QLineEdit(', '.join(signs) if signs else default_signs)
            tip = QLabel(label('用逗号分隔 − / +（生成后可在画布自由拖动，双击任意符号可切换 − / +）。',
                               'Separate - / + with commas. All labels are freely draggable; double-click a sign to flip it.'))
            tip.setWordWrap(True)
            form.addRow(label('条件名称', 'Condition'), name_edit)
            form.addRow(label('对齐方式', 'Alignment'), orient_combo)
            form.addRow(label('符号序列', 'Signs'), signs_edit)
            form.addRow(tip)
            row_btns = QHBoxLayout()
            ok_btn = QPushButton(label('添加到画布', 'Add to canvas'))
            ok_btn.setProperty('composerPrimary', True)
            cancel_btn = QPushButton(label('取消', 'Cancel'))
            ok_btn.clicked.connect(dialog.accept)
            cancel_btn.clicked.connect(dialog.reject)
            row_btns.addStretch(1)
            row_btns.addWidget(cancel_btn)
            row_btns.addWidget(ok_btn)
            form.addRow(row_btns)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return []
            name = name_edit.text().strip() or 'Treatment'
            orientation = str(orient_combo.currentData() or 'top')
            raw = signs_edit.text().replace('，', ',').split(',')
            signs = [s.strip() for s in raw if s.strip()]

        orientation = 'left' if orientation == 'left' else 'top'
        # Cluster target images into columns (for top) or rows (for left)
        sorted_refs = sorted(refs, key=lambda r: (r.x_mm if orientation == 'top' else r.y_mm))
        clusters = []
        for r in sorted_refs:
            center = (r.x_mm + r.width_mm * 0.5) if orientation == 'top' else (r.y_mm + r.height_mm * 0.5)
            tol = max(r.width_mm if orientation == 'top' else r.height_mm, 4.0) * 0.55
            if clusters and abs(center - clusters[-1][0]) <= tol:
                clusters[-1][1].append(r)
                clusters[-1][0] = sum(
                    ((x.x_mm + x.width_mm * 0.5) if orientation == 'top' else (x.y_mm + x.height_mm * 0.5))
                    for x in clusters[-1][1]
                ) / len(clusters[-1][1])
            else:
                clusters.append([center, [r]])

        if not signs:
            signs = ['−'] + ['+'] * max(0, len(clusters) - 1)
        while len(signs) < len(clusters):
            signs.append('+')

        existing_rows = sum(1 for a in fig.annotations if a.properties.get('role') == 'treatment_label')
        row_step = 4.6
        font_pt = 8.0
        created_ids: list[str] = []

        def apply():
            layer = self.canvas._next_layer_index()
            if orientation == 'top':
                min_x = min(r.x_mm for r in refs)
                min_y = min(r.y_mm for r in refs)
                row_y = min_y - 5.2 - existing_rows * row_step
                # Expand top margin only in sub-canvas mode; outer Figure keeps fixed journal page size
                if row_y < 1.5:
                    row_y = 1.5
                label_w = max(16.0, sum(2.6 if ord(ch) > 127 else 1.8 for ch in name) + 6.0)
                label_x = min_x - label_w - 2.0
                if label_x < 1.5:
                    label_x = 1.5
                lbl_ann = AnnotationObject(
                    type='text', x_mm=round(label_x, 3), y_mm=round(row_y, 3),
                    layer_index=layer,
                    properties={
                        'content': name, 'role': 'treatment_label',
                        'text': {'alignment': 'right', 'runs': [{'text': name}]},
                        'font_family': 'Arial', 'font_size_pt': font_pt,
                        'font_bold': False, 'color': '#111111',
                        'width_mm': round(label_w, 2), 'height_mm': 4.4,
                        'print_size': True,
                    },
                )
                fig.annotations.append(lbl_ann)
                created_ids.append(lbl_ann.annotation_uid)
                for idx, (cx, _grp) in enumerate(clusters):
                    sign_txt = '−' if signs[idx] in ('-', '−', '–') else signs[idx]
                    sign_ann = AnnotationObject(
                        type='text', x_mm=round(cx - 2.5, 3), y_mm=round(row_y, 3),
                        layer_index=layer + 1 + idx,
                        properties={
                            'content': sign_txt, 'role': 'treatment_sign',
                            'text': {'alignment': 'center', 'runs': [{'text': sign_txt}]},
                            'font_family': 'Arial', 'font_size_pt': font_pt + 0.5,
                            'font_bold': True, 'color': '#111111',
                            'width_mm': 5.0, 'height_mm': 4.4,
                            'print_size': True,
                        },
                    )
                    fig.annotations.append(sign_ann)
                    created_ids.append(sign_ann.annotation_uid)
            else:
                min_x = min(r.x_mm for r in refs)
                min_y = min(r.y_mm for r in refs)
                label_w = max(16.0, sum(2.6 if ord(ch) > 127 else 1.8 for ch in name) + 6.0)
                col_x = min_x - max(8.5, label_w * 0.5 + 3.0) - existing_rows * 9.0
                if col_x - label_w * 0.5 < 1.5:
                    col_x = max(1.5, min_x - 7.0)
                hdr_y = min_y - 5.2
                if hdr_y < 1.5:
                    hdr_y = 1.5
                lbl_ann = AnnotationObject(
                    type='text', x_mm=round(max(1.0, col_x - label_w * 0.5 + 2.5), 3), y_mm=round(hdr_y, 3),
                    layer_index=layer,
                    properties={
                        'content': name, 'role': 'treatment_label',
                        'text': {'alignment': 'center', 'runs': [{'text': name}]},
                        'font_family': 'Arial', 'font_size_pt': font_pt,
                        'font_bold': False, 'color': '#111111',
                        'width_mm': round(label_w, 2), 'height_mm': 4.4,
                        'print_size': True,
                    },
                )
                fig.annotations.append(lbl_ann)
                created_ids.append(lbl_ann.annotation_uid)
                for idx, (cy, _grp) in enumerate(clusters):
                    sign_txt = '−' if signs[idx] in ('-', '−', '–') else signs[idx]
                    sign_ann = AnnotationObject(
                        type='text', x_mm=round(col_x, 3), y_mm=round(cy - 2.2, 3),
                        layer_index=layer + 1 + idx,
                        properties={
                            'content': sign_txt, 'role': 'treatment_sign',
                            'text': {'alignment': 'center', 'runs': [{'text': sign_txt}]},
                            'font_family': 'Arial', 'font_size_pt': font_pt + 0.5,
                            'font_bold': True, 'color': '#111111',
                            'width_mm': 5.0, 'height_mm': 4.4,
                            'print_size': True,
                        },
                    )
                    fig.annotations.append(sign_ann)
                    created_ids.append(sign_ann.annotation_uid)
            self.canvas.layout_model = fig.to_layout(self.canvas.layout_model.preset)
            self.canvas.project.composer_layout = self.canvas.layout_model.to_dict()
            self.canvas.annotation_changed()
            self.canvas.render()
            self.controller._select(created_ids)
        self.controller.perform(label('添加 ± 处理条件', 'Add +/- treatment row'), apply)
        return created_ids

    def _build_group_annot_controls(self, body):
        """Prominent first-screen card in sub-canvas mode for headers, group brackets, +/- rows, text & shapes."""
        section = QFrame()
        section.setObjectName('ComposerSection')
        lay = QVBoxLayout(section)
        lay.setContentsMargins(9, 7, 9, 8)
        lay.setSpacing(6)
        self.sub_annot_title = QLabel(label('标注与组别', 'Labels & groups'))
        self.sub_annot_title.setObjectName('ComposerSectionTitle')
        lay.addWidget(self.sub_annot_title)
        self.sub_annot_hint = QLabel(label('一键对齐生成，画布上可自由拖动、双击改字', 'Auto-aligned · Drag freely or double-click text'))
        self.sub_annot_hint.setObjectName('ComposerFieldLabel')
        self.sub_annot_hint.setWordWrap(True)
        lay.addWidget(self.sub_annot_hint)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        self.sub_col_hdr_btn = self._button('+ 列标题（通道）', lambda: self.add_column_headers())
        self.sub_row_hdr_btn = self._button('+ 行标题（组别）', lambda: self.add_row_headers())
        self.sub_bracket_btn = self._button('+ 分组括号', lambda: self.add_group_bracket())
        self.sub_treat_btn = self._button('+ ± 处理条件', lambda: self.add_treatment_row())
        for idx, b in enumerate((self.sub_col_hdr_btn, self.sub_row_hdr_btn, self.sub_bracket_btn, self.sub_treat_btn)):
            b.setFixedHeight(25)
            if idx in (0, 1):
                b.setProperty('composerMagic', True)
            grid.addWidget(b, idx // 2, idx % 2)
        lay.addLayout(grid)

        draw_row = QGridLayout()
        draw_row.setContentsMargins(0, 0, 0, 0)
        draw_row.setHorizontalSpacing(4)
        self.sub_text_btn = self._button('T 自由文字', lambda: self.activate_tool('text'))
        self.sub_arrow_btn = self._button('↗ 箭头', lambda: self.activate_tool('arrow'))
        self.sub_rect_btn = self._button('▭ 方框', lambda: self.activate_tool('rectangle'))
        for idx, b in enumerate((self.sub_text_btn, self.sub_arrow_btn, self.sub_rect_btn)):
            b.setFixedHeight(24)
            draw_row.addWidget(b, 0, idx)
        lay.addLayout(draw_row)

        body.addWidget(section)
        self.group_annot_section = section

    def _retranslate_group_annot_controls(self):
        if self.group_annot_section is None:
            return
        self.sub_annot_title.setText(label('标注与组别', 'Labels & groups'))
        self.sub_annot_hint.setText(label('一键对齐生成，画布上可自由拖动、双击改字', 'Auto-aligned · Drag freely or double-click text'))
        self.sub_col_hdr_btn.setText(label('+ 列标题（通道）', '+ Col headers'))
        self.sub_row_hdr_btn.setText(label('+ 行标题（组别）', '+ Row headers'))
        self.sub_bracket_btn.setText(label('+ 分组括号', '+ Group bracket'))
        self.sub_treat_btn.setText(label('+ ± 处理条件', '+ +/- condition'))
        self.sub_text_btn.setText(label('T 自由文字', 'T Free text'))
        self.sub_arrow_btn.setText(label('↗ 箭头', '↗ Arrow'))
        self.sub_rect_btn.setText(label('▭ 方框', '▭ Box'))

    def _cluster_refs(self, refs, axis: str):
        sorted_r = sorted(refs, key=lambda r: (r.x_mm if axis == 'col' else r.y_mm))
        clusters = []
        for r in sorted_r:
            center = (r.x_mm + r.width_mm * 0.5) if axis == 'col' else (r.y_mm + r.height_mm * 0.5)
            tol = max(r.width_mm if axis == 'col' else r.height_mm, 4.0) * 0.55
            if clusters and abs(center - clusters[-1][0]) <= tol:
                clusters[-1][1].append(r)
                clusters[-1][0] = sum(
                    ((x.x_mm + x.width_mm * 0.5) if axis == 'col' else (x.y_mm + x.height_mm * 0.5))
                    for x in clusters[-1][1]
                ) / len(clusters[-1][1])
            else:
                clusters.append([center, [r]])
        return clusters

    def add_column_headers(self, *, names: list[str] | None = None):
        if self.canvas.project is None:
            return []
        from core.models.composer import AnnotationObject
        fig = self.canvas.current_figure()
        sel = [i.ref for i in self.canvas.scene.selectedItems() if i.data(0) == 'panel_ref' and i.ref.visible]
        refs = sel if sel else [r for r in fig.panel_refs if r.visible]
        if not refs:
            self.status_changed.emit(label('请先放置图片，再添加列标题。', 'Place images before adding column headers.'))
            return []
        clusters = self._cluster_refs(refs, 'col')
        if names is None:
            defaults = [f'Ch {idx + 1}' for idx in range(len(clusters))]
            if len(clusters) == 2:
                defaults = ['DAPI', 'Merge']
            elif len(clusters) == 3:
                defaults = ['DAPI', 'Target', 'Merge']
            raw, ok = QInputDialog.getText(
                self,
                label('添加列标题（通道 / 组别）', 'Add column headers'),
                label(f'检测到 {len(clusters)} 列，用逗号分隔各列标题（生成后可自由拖动、双击改字）：',
                      f'Detected {len(clusters)} column(s). Separate header names with commas:'),
                text=', '.join(defaults),
            )
            if not ok:
                return []
            names = [s.strip() for s in raw.replace('，', ',').split(',') if s.strip()]
        if not names:
            return []
        created_ids: list[str] = []
        def apply():
            layer = self.canvas._next_layer_index()
            min_y = min(r.y_mm for r in refs)
            hdr_y = min_y - 6.0
            if hdr_y < 1.5:
                hdr_y = 1.5
            for idx, (cx, grp) in enumerate(clusters):
                if idx >= len(names):
                    break
                text = names[idx]
                col_span = max(max(r.width_mm for r in grp), sum(2.6 if ord(ch) > 127 else 1.8 for ch in text) + 4.0)
                ann = AnnotationObject(
                    type='text',
                    x_mm=round(cx - col_span * 0.5, 3),
                    y_mm=round(hdr_y, 3),
                    layer_index=layer + idx,
                    properties={
                        'content': text, 'role': 'col_header',
                        'text': {'alignment': 'center', 'runs': [{'text': text}]},
                        'font_family': 'Arial', 'font_size_pt': 8.5,
                        'font_bold': True, 'color': '#111111',
                        'width_mm': round(col_span, 2), 'height_mm': 5.0,
                        'print_size': True,
                    },
                )
                fig.annotations.append(ann)
                created_ids.append(ann.annotation_uid)
            self.canvas.layout_model = fig.to_layout(self.canvas.layout_model.preset)
            self.canvas.project.composer_layout = self.canvas.layout_model.to_dict()
            self.canvas.annotation_changed()
            self.canvas.render()
            self.controller._select(created_ids)
        self.controller.perform(label('添加列标题', 'Add column headers'), apply)
        return created_ids

    def add_row_headers(self, *, names: list[str] | None = None):
        if self.canvas.project is None:
            return []
        from core.models.composer import AnnotationObject
        fig = self.canvas.current_figure()
        sel = [i.ref for i in self.canvas.scene.selectedItems() if i.data(0) == 'panel_ref' and i.ref.visible]
        refs = sel if sel else [r for r in fig.panel_refs if r.visible]
        if not refs:
            self.status_changed.emit(label('请先放置图片，再添加行标题。', 'Place images before adding row headers.'))
            return []
        clusters = self._cluster_refs(refs, 'row')
        if names is None:
            defaults = ['Ctrl', 'Treat'] if len(clusters) == 2 else [f'Group {idx + 1}' for idx in range(len(clusters))]
            raw, ok = QInputDialog.getText(
                self,
                label('添加行标题（组别 / 蛋白名）', 'Add row headers'),
                label(f'检测到 {len(clusters)} 行，用逗号分隔各行标题（生成后可自由拖动、双击改字）：',
                      f'Detected {len(clusters)} row(s). Separate header names with commas:'),
                text=', '.join(defaults),
            )
            if not ok:
                return []
            names = [s.strip() for s in raw.replace('，', ',').split(',') if s.strip()]
        if not names:
            return []
        max_w = max(18.0, max(sum(2.6 if ord(ch) > 127 else 1.85 for ch in n) + 6.0 for n in names))
        created_ids: list[str] = []
        def apply():
            layer = self.canvas._next_layer_index()
            min_x = min(r.x_mm for r in refs)
            hdr_x = min_x - max_w - 2.0
            if hdr_x < 1.5:
                hdr_x = 1.5
            for idx, (cy, _grp) in enumerate(clusters):
                if idx >= len(names):
                    break
                text = names[idx]
                ann = AnnotationObject(
                    type='text',
                    x_mm=round(hdr_x, 3),
                    y_mm=round(cy - 2.5, 3),
                    layer_index=layer + idx,
                    properties={
                        'content': text, 'role': 'row_header',
                        'text': {'alignment': 'right', 'runs': [{'text': text}]},
                        'font_family': 'Arial', 'font_size_pt': 8.5,
                        'font_bold': True, 'color': '#111111',
                        'width_mm': round(max_w, 2), 'height_mm': 5.0,
                        'print_size': True,
                    },
                )
                fig.annotations.append(ann)
                created_ids.append(ann.annotation_uid)
            self.canvas.layout_model = fig.to_layout(self.canvas.layout_model.preset)
            self.canvas.project.composer_layout = self.canvas.layout_model.to_dict()
            self.canvas.annotation_changed()
            self.canvas.render()
            self.controller._select(created_ids)
        self.controller.perform(label('添加行标题', 'Add row headers'), apply)
        return created_ids

    def add_group_bracket(self, *, text: str | None = None):
        if self.canvas.project is None:
            return None
        from core.models.composer import AnnotationObject
        fig = self.canvas.current_figure()
        sel = [i.ref for i in self.canvas.scene.selectedItems() if i.data(0) == 'panel_ref' and i.ref.visible]
        refs = sel if sel else [r for r in fig.panel_refs if r.visible]
        if not refs:
            return self.activate_tool('bracket')
        if text is None:
            raw, ok = QInputDialog.getText(
                self,
                label('添加分组括号', 'Add group bracket'),
                label('输入括号上方分组名（生成后可拖拉调整跨度与位置）：', 'Group label above the bracket (drag to resize span):'),
                text=label('实验组', 'Group'),
            )
            if not ok:
                return None
            text = raw.strip() or label('实验组', 'Group')
        created: list[str] = []
        def apply():
            layer = self.canvas._next_layer_index()
            min_x = min(r.x_mm for r in refs)
            max_x = max(r.x_mm + r.width_mm for r in refs)
            top_items = [r.y_mm for r in refs]
            for a in fig.annotations:
                if a.visible and a.properties.get('role') in ('col_header', 'bracket', 'treatment_sign'):
                    top_items.append(a.y_mm)
            by = min(top_items) - 7.0
            if by < 1.5:
                by = 1.5
            ann = AnnotationObject(
                type='text',
                x_mm=round(min_x, 3),
                y_mm=round(by, 3),
                layer_index=layer,
                properties={
                    'role': 'bracket', 'content': text,
                    'text': {'alignment': 'center', 'runs': [{'text': text}]},
                    'font_family': 'Arial', 'font_size_pt': 8.5,
                    'font_bold': False, 'color': '#111111',
                    'stroke_color': '#111111', 'stroke_width_pt': 1.0,
                    'width_mm': round(max(12.0, max_x - min_x), 2), 'height_mm': 6.0,
                    'orientation': 'top', 'print_size': True,
                },
            )
            fig.annotations.append(ann)
            created.append(ann.annotation_uid)
            self.canvas.layout_model = fig.to_layout(self.canvas.layout_model.preset)
            self.canvas.project.composer_layout = self.canvas.layout_model.to_dict()
            self.canvas.annotation_changed()
            self.canvas.render()
            self.controller._select(created)
        self.controller.perform(label('添加分组括号', 'Add group bracket'), apply)
        return created[0] if created else None


