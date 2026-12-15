"""Native isolated editing mode for a Composer panel placement."""

from copy import deepcopy

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                             QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                             QListWidgetItem, QMenu, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from core.composer_panel_layout import (FLUORESCENCE_CHANNELS,FONT_FAMILIES,PanelCell,PanelLayout,
                                        affected_below,asset_cell,auto_matrix,other_axis)
from core.composer_revision import FULL_FRAME, centered_physical_crop, pixel_bounds, within_frame
from core.densitometry import detect_strip_lane_centers, qimage_to_gray_numpy
from core.models.external_image_panel import ExternalImagePanel
from core.models.wb_panel import WesternBlotPanel
from core.utils.image_formats import COMPOSER_IMAGE_SUFFIXES, dropped_image_paths
from ui.labels import label
from ui.widgets.composer_asset_shelf import ComposerAssetShelf
from ui.widgets.composer_panel_painter import (CORNERS, cell_crop, conflicting_headers, paint_panel, panel_geometry,
                                               scale_category, text_anchor, text_anchor_box)

WB_LANE_ROLE = Qt.ItemDataRole.UserRole + 3
WB_LANE_MIME = 'application/x-sciefig-wb-lane-index'


class PanelAssetShelf(ComposerAssetShelf):
    def panel_drag_mime_data(self,item):
        mime=super().panel_drag_mime_data(item)
        if mime is not None and (lane:=item.data(WB_LANE_ROLE)) is not None:
            mime.setData(WB_LANE_MIME,str(lane).encode('ascii'))
        return mime


def pixel_channel(pixmap):
    if pixmap is None or pixmap.isNull():
        return ''
    thumb = pixmap.toImage().scaled(32,32,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)
    blue = green = red = mixed = bright = blue_signal = green_signal = 0
    for y in range(thumb.height()):
        for x in range(thumb.width()):
            pixel = thumb.pixelColor(x, y)
            r,g,b=pixel.red(),pixel.green(),pixel.blue()
            if max(r,g,b)<42:
                continue
            bright+=1
            blue_signal += b>30 and b>1.35*r and b>.35*g
            green_signal += g>50 and g>1.35*r and g>1.2*b
            if g>85 and b>105 and abs(g-b)<120:
                mixed+=1
            elif b>1.45*g and b>1.8*r:
                blue+=1
            elif g>1.35*b and g>1.5*r:
                green+=1
            elif r>1.4*g and r>1.1*b:
                red+=1
    if bright<8:
        return ''
    coverage=.018*thumb.width()*thumb.height()
    if mixed>.22*bright or (blue_signal>coverage and green_signal>coverage) or (blue>.12*bright and red>.12*bright):
        return 'Merge'
    count,channel=max(((blue,'DAPI'),(green,'488'),(red,'594')))
    return channel if count>.35*bright else ''


def panel_asset(canvas, cell, units=4.0, *, preview=False, panel=None):
    panel = panel or canvas.project.get_panel(cell.asset)
    if panel is None:
        return None, None
    if isinstance(panel, WesternBlotPanel) and cell.strip.startswith('band:'):
        index = int(cell.strip.split(':',1)[1])
        bands = panel._render_band_sources()
        if 0 <= index < len(bands):
            return QPixmap.fromImage(panel._band_image(bands[index])), None
        return None,None
    pixmap = canvas._panel_pixmap(panel, int(45*units), int(45*units))
    if pixmap is None or pixmap.isNull():
        return pixmap, None
    native_width = pixmap.width()
    if preview and max(pixmap.width(),pixmap.height()) > 1024 and cell.lane < 0:
        pixmap = pixmap.scaled(1024,1024,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
    if cell.width_um:
        scale = cell.width_um / pixmap.width()
        return pixmap, (scale, scale, cell.width_um / native_width)
    if data := canvas.calibrated_image(panel):
        width, height, dx, dy = data
        return pixmap, (dx * width / pixmap.width(), dy * height / pixmap.height(), dx)
    return pixmap, None


class PanelView(QGraphicsView):
    def __init__(self, editor):
        super().__init__(QGraphicsScene(editor), editor)
        self._auto_fit = True
        self.editor = editor
        self.setAcceptDrops(True)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor('#201c19'))
        self.setStyleSheet('QGraphicsView { border: 0; }')
        self.drag_state = None
        self.scale_hits = {}
        self.editor_input = QLineEdit(self.viewport())
        self.editor_input.hide()
        self.editor_input.editingFinished.connect(lambda: self._finish_text())
        self.text_key = None
        self.editor_input.installEventFilter(self)
        self.group_action = QPushButton(label('＋ 分组括号','+ Group bracket'),self.viewport())
        self.group_action.setObjectName('ComposerArrangeButton')
        self.group_action.clicked.connect(self.editor.add_group)
        self.group_action.hide()

    def reload(self):
        geometry = self.editor.geometry()
        self.scene().setSceneRect(QRectF(0, 0, self.editor.paper_width, geometry[3]).adjusted(-15, -15, 15, 15))
        self.group_action.setVisible(not self.editor.previewing and
                                     (len(self.editor.selected)>1 or len(self.editor.elements)>1))
        self.group_action.adjustSize()
        self.group_action.move(max(0,self.viewport().width()-self.group_action.width()-12),8)
        self.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._auto_fit:
            self.fit_width()
        if hasattr(self,'group_action'):
            self.group_action.move(max(0,self.viewport().width()-self.group_action.width()-12),8)

    def fit_width(self):
        self._auto_fit = True
        paper = self.scene().sceneRect()
        frame_width = self.viewport().width()-18
        frame_height = self.viewport().height()-12
        factor = min(5.0, max(.20, min(frame_width/max(1.,paper.width()),frame_height/max(1.,paper.height()))))
        self.resetTransform()
        self.scale(factor, factor)

    def wheelEvent(self,event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y() or event.pixelDelta().y()
            if not delta:
                return super().wheelEvent(event)
            factor = 1.15 if delta > 0 else 1 / 1.15
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
            scale = self.transform().m11()*factor
            if .15 <= scale <= 9:
                self._auto_fit = False
                self.scale(factor,factor)
            event.accept()
            return
        super().wheelEvent(event)

    def drawForeground(self, painter, _rect):
        edit = self.editor
        if edit.model is None:
            return
        painter.fillRect(QRectF(0, 0, edit.paper_width, edit.geometry()[3]), QColor('white'))
        self.scale_hits = paint_panel(painter, edit.model, edit.paper_width, edit.units, edit.source,
                                      editing=not edit.previewing, selected=edit.selected,
                                      scale_selected=edit.scale_selected, selected_elements=edit.elements)
        if edit.previewing:
            return
        painter.setPen(QPen(QColor('#76695f'), 0))
        if edit.model.free_boxes:
            painter.setBrush(QColor('#ffffff'))
            painter.setPen(QPen(QColor('#2874d6'),0))
            for _,_,box in self.corners():
                painter.drawRect(box)
        for axis, index, rect in edit.handles():
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), '⋯' if axis == 'columns' else '⋮')
        if self.drag_state and self.drag_state['type'] == 'select':
            painter.setPen(QPen(QColor('#c9794b'), 0, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(self.drag_state['start'], self.drag_state['point']).normalized())

    def corners(self):
        cells=self.editor.geometry()[0]
        size=8/max(.1,self.transform().m11())
        for pos in self.editor.selected:
            r=QRectF()
            for k in self.editor.target_cells(pos,cells):
                r=r.united(cells[k])
            for i,pt in enumerate([r.topLeft(),r.topRight(),r.bottomLeft(),r.bottomRight()]):
                yield pos,i,QRectF(pt.x()-size/2,pt.y()-size/2,size,size)
            break

    def hit(self, point):
        if self.editor.model.free_boxes:
            for pos,i,bounds in self.corners():
                if bounds.contains(point):
                    return 'corner',(pos,i)
        cells, texts, _, _ = self.editor.geometry()
        for position, rect in self.scale_hits.items():
            if rect.isValid() and rect.adjusted(-3, -3, 3, 3).contains(point):
                return 'scale', position
        for axis, index, rect in self.editor.handles():
            if rect.contains(point):
                return 'handle', (axis, index)
        for box in reversed(texts):
            if box.rect.translated(box.style.get('dx', 0) * self.editor.units, box.style.get('dy', 0) * self.editor.units).contains(point):
                return 'text', box.key
        for pos, rect in cells.items():
            if rect.contains(point):
                return 'cell', pos
        if self.editor.model.free_boxes:
            return 'select', None
        for (r, c), rect in cells.items():
            if (r, c + 1) in cells and rect.top() <= point.y() <= rect.bottom() and rect.right() <= point.x() <= cells[r, c+1].left():
                return 'gap', 'gap_x'
            if (r + 1, c) in cells and rect.left() <= point.x() <= rect.right() and rect.bottom() <= point.y() <= cells[r+1, c].top():
                return 'gap', 'gap_y'
        return 'select', None

    def mousePressEvent(self, event):
        if self.editor.previewing or event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        point = self.mapToScene(event.position().toPoint())
        kind, target = self.hit(point)
        self.drag_state = dict(type=kind, target=target, start=point, point=point,
                               extend=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        if self.editor.model.free_boxes and kind in ('cell','corner') and not self.drag_state['extend']:
            self.drag_state.update(boxes=self.editor.geometry()[0],before=self.editor.snapshot())
        if kind == 'gap':
            self.drag_state['value'] = getattr(self.editor.model,target)
        event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_state:
            self.drag_state['point'] = self.mapToScene(event.position().toPoint())
            state=self.drag_state
            if 'boxes' in state:
                d=state['point']-state['start']
                if state['type']=='corner':
                    pos,corner=state['target']
                    box=QRectF()
                    for k in self.editor.target_cells(pos,state['boxes']):
                        box=box.united(state['boxes'][k])
                    w=box.width()*(1 if corner%2 else -1)
                    h=box.height()*(1 if corner>=2 else -1)
                    center=bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
                    factor=1+(2 if center else 1)*(d.x()*w+d.y()*h)/max(.001,w*w+h*h)
                    self.editor.transform_cells(state['boxes'],pos,factor=factor,corner=corner,center=center)
                else:
                    self.editor.transform_cells(state['boxes'],state['target'],d.x(),d.y())
            if self.drag_state['type']=='gap':
                state = self.drag_state
                delta = (state['point']-state['start'])/self.editor.units
                value = state['value'] + (delta.x() if state['target']=='gap_x' else delta.y())
                setattr(self.editor.model,state['target'],max(0,min(20,value)))
            self.viewport().update()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        state, self.drag_state = self.drag_state, None
        if state is None:
            super().mouseReleaseEvent(event)
            return
        point = self.mapToScene(event.position().toPoint())
        edit = self.editor
        kind, target, start = state['type'], state['target'], state['start']
        distance = (self.mapFromScene(point) - self.mapFromScene(start)).manhattanLength()
        if kind=='gap':
            setattr(edit.model,target,state['value'])
        if 'boxes' in state:
            if distance>4:
                if edit.header_conflict(edit.geometry()[0]):
                    edit.model.free_boxes=state['before'][1]['free_boxes']
                    self.viewport().update()
                    return
                edit._undo.append(state['before'])
                edit._redo.clear()
                pos=target[0] if kind=='corner' else target
                edit.anchor=pos
                if pos not in edit.selected:
                    edit.selected={pos}
                edit.refresh()
                return
            edit.store_boxes(state['boxes'])
            if kind=='corner':
                return
        if distance > 4:
            edit.drag(kind, target, start, point, state['extend'])
        else:
            edit.pick(kind, target, state['extend'], point)
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.drag_state = None
        if self.editor.previewing:
            return
        kind, key = self.hit(self.mapToScene(event.position().toPoint()))
        if kind in ('text','handle'):
            self.start_text(key)
        event.accept()

    def contextMenuEvent(self, event):
        if self.editor.previewing:return
        self.editor.context(self.hit(self.mapToScene(event.pos())), event.globalPos())

    def keyPressEvent(self,event):
        if self.editor.previewing:return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.key() == Qt.Key.Key_Z:
                (self.editor.redo if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else self.editor.undo)()
                return
            if event.key() == Qt.Key.Key_Y:
                self.editor.redo()
                return
            if event.key() == Qt.Key.Key_A:
                self.editor.select_cells('all')
                return
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and len(self.editor.elements)==1:
            self.start_text(next(iter(self.editor.elements)))
            event.accept()
            return
        super().keyPressEvent(event)

    def start_text(self, key):
        if key[0] == 'matrix':
            return
        box = next((box for box in self.editor.geometry()[1] if box.key == key), None)
        if box is None:
            return
        self.text_key = key
        bounds = box.rect
        if bounds.isEmpty() and key[0] in ('rows','columns'):
            bounds = next(rect for axis,index,rect in self.editor.handles() if (axis,index)==key)
        rectangle = self.mapFromScene(bounds).boundingRect()
        self.editor_input.setGeometry(rectangle.x(), rectangle.y(), max(110, rectangle.width()), 27)
        self.editor_input.setText(box.content if key[0] not in {'rows','columns'} else self.editor.element(key)['text'])
        self.editor_input.show()
        self.editor_input.selectAll()
        self.editor_input.setFocus()

    def _finish_text(self, step=0):
        key, self.text_key = self.text_key, None
        if key is None:
            return
        self.editor.set_element_text(key,self.editor_input.text().strip())
        self.editor_input.hide()
        if step and key[0] in ('rows', 'columns'):
            axis,index = key[0],key[1]+step
            if 0 <= index < len(getattr(self.editor.model,axis)):
                self.start_text((axis,index))
                return
        self.setFocus()

    def eventFilter(self, watched, event):
        if watched is getattr(self,'editor_input',None) and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.text_key = None
                self.editor_input.hide()
                self.setFocus()
                return True
            if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                backwards = event.key()==Qt.Key.Key_Backtab or (
                    event.key()==Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self._finish_text(-1 if backwards else 1)
                return True
            if event.key() == Qt.Key.Key_V and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                content = QGuiApplication.clipboard().text()
                if self.text_key and self.text_key[0] in ('rows', 'columns') and ('\t' in content or '\n' in content):
                    self.editor.paste_headers(*self.text_key, content)
                    self.text_key = None
                    self.editor_input.hide()
                    self.setFocus()
                    return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event):
        if self.editor.previewing:return
        from ui.widgets.composer_canvas import PANEL_UUID_MIME
        if not self.editor.previewing and (event.mimeData().hasUrls() or event.mimeData().hasFormat(PANEL_UUID_MIME)):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if self.editor.previewing:return
        from ui.widgets.composer_canvas import PANEL_UUID_MIME
        kind, target = self.hit(self.mapToScene(event.position().toPoint()))
        mime = event.mimeData()
        if mime.hasFormat(PANEL_UUID_MIME):
            uid = bytes(mime.data(PANEL_UUID_MIME)).decode('utf-8')
            if mime.hasFormat(WB_LANE_MIME) and kind=='cell' and self.editor.model.mode=='wb':
                lane=int(bytes(mime.data(WB_LANE_MIME)))
                self.editor.put_strip(uid,target,lane_index=lane)
            else:
                self.editor.fill([uid], target if kind in ('cell', 'scale') else None)
        elif paths := dropped_image_paths(mime, COMPOSER_IMAGE_SUFFIXES):
            self.editor.import_paths(paths, auto=len(paths) > 1, position=target if kind == 'cell' else None)
        else:
            return
        event.acceptProposedAction()


class ComposerPanelEditor(QWidget):
    def __init__(self, workspace, units):
        super().__init__(workspace)
        self.setObjectName('ComposerPanelEditor')
        self.workspace = workspace
        self.canvas = workspace.canvas
        self.units = units
        self.model = None
        self._captions=[]
        self.paper_width = 85 * units
        self.previewing = False
        self.selected = set()
        self.scale_selected = set()
        self.elements = set()
        self.anchor = (0, 0)
        self.pending_asset = ''
        self.pending_lane = None
        self._sources = {}
        self.staged={}
        self._strip_bounds = {}
        self._checked_ids = {}
        self._syncing = False
        self._undo = []
        self._redo = []
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 4)
        self.root.setSpacing(4)
        top_bar = QFrame()
        top_bar.setObjectName('ComposerCommandBar')
        top = QHBoxLayout(top_bar)
        top.setContentsMargins(8, 4, 8, 4)
        top.setSpacing(5)
        self.title = QLabel()
        self.title.setObjectName('ComposerBreadcrumb')
        self.root.addWidget(top_bar)
        top.addWidget(self.title, 1)
        for btn in (
            self.button(top, '适合画布', 'Fit', self.view_fit),
            self.button(top, '撤销', 'Undo', self.undo),
            self.button(top, '重做', 'Redo', self.redo),
        ):
            btn.setFixedHeight(26)
        self.preview = self.button(top, '成品预览', 'Preview', self.toggle_preview)
        self.preview.setCheckable(True)
        self.preview.setFixedHeight(26)
        sep_exit = QFrame()
        sep_exit.setObjectName('ComposerFloatSep')
        sep_exit.setFixedSize(1, 18)
        top.addWidget(sep_exit)
        discard_btn = self.button(top, '放弃修改', 'Discard changes', self.cancel)
        discard_btn.setFixedHeight(26)
        done_btn = self.button(top, '完成并返回整页', 'Done · Back to Figure', self.finish)
        done_btn.setProperty('composerPrimary', True)
        done_btn.setFixedHeight(26)
        stage = QHBoxLayout()
        stage.setContentsMargins(4, 0, 4, 0)
        stage.setSpacing(6)
        self.root.addLayout(stage, 1)
        self.view = PanelView(self)
        stage.addWidget(self.view, 1)
        self.inspector = QScrollArea()
        self.inspector.setObjectName('ComposerInspectorScroll')
        self.inspector.setWidgetResizable(True)
        self.inspector.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inspector.setMinimumWidth(256)
        self.inspector.setMaximumWidth(325)
        body = QWidget()
        from PyQt6.QtWidgets import QStackedWidget
        self.tabs=QStackedWidget()
        self.tab_buttons=[]
        shell=QVBoxLayout(body)
        shell.setContentsMargins(6,6,8,8)
        shell.setSpacing(7)
        tab_frame = QFrame()
        tab_frame.setObjectName('ComposerSegmentedBar')
        tabs = QHBoxLayout(tab_frame)
        tabs.setContentsMargins(2, 2, 2, 2)
        tabs.setSpacing(2)
        shell.addWidget(tab_frame)
        shell.addWidget(self.tabs)
        for i,(zh,en) in enumerate([('排布','Layout'),('表头与分组','Headers'),('图格与比例尺','Cells & scales')]):
            widget=QWidget()
            column=QVBoxLayout(widget)
            column.setContentsMargins(0,0,0,0)
            column.setSpacing(7)
            column.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.tabs.addWidget(widget)
            button=self.button(tabs,zh,en,lambda _,i=i:self.show_tab(i))
            button.setObjectName('ComposerSegButton')
            button.setFixedHeight(24)
            button.setCheckable(True)
            tabs.setStretchFactor(button, 1)
            self.tab_buttons.append(button)
        self.tabs.currentChanged.connect(self.show_tab)
        self.show_tab(0)
        self.controls=self.tabs.widget(0).layout()
        self.inspector.setWidget(body)
        stage.addWidget(self.inspector)
        self._build_inspector()
        self.status = QLabel()
        self.status.setObjectName('ComposerFieldLabel')
        self.status.setWordWrap(True)
        self.status.setContentsMargins(6, 0, 6, 0)
        self.root.addWidget(self.status)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 0, 6, 0)
        bar.setSpacing(5)
        self.root.addLayout(bar)
        self.toggle_shelf = self.button(bar, '素材库', 'Assets', lambda value: self.shelf.setVisible(value))
        self.toggle_shelf.setCheckable(True)
        self.toggle_shelf.setChecked(True)
        self.filter = QComboBox()
        for key, zh, en in [('all','全部素材','All assets'), ('used','本组','In this panel'),
                            ('fluorescence','荧光','Fluorescence'), ('wb','WB','WB'), ('stain','染色','Staining'),
                            ('figure','整页素材','On this figure'), ('imported','本地导入','Local imports')]:
            self._option(self.filter,(zh,en),key)
        self.filter.currentIndexChanged.connect(self.refresh_shelf)
        bar.addWidget(self.filter, 1)
        self.button(bar, '＋ 导入本地图片', '+ Import images', self.import_dialog)
        self.button(bar, '自动成阵', 'Build grid', lambda: self.auto_fill(self.checked()))
        self.button(bar, '按序填充', 'Fill in order', lambda: self.fill(self.checked()))
        self.strip_button = self.button(bar, '整条填入选中行', 'Fill row with strip', self.fill_strip)
        self.shelf = PanelAssetShelf()
        self.shelf.set_flow('bottom')
        self.shelf.setFixedHeight(86)
        self.shelf.itemClicked.connect(self.arm_asset)
        self.shelf.itemChanged.connect(self.track_checked_asset)
        self.shelf.files_dropped.connect(self.import_paths)
        self.root.addWidget(self.shelf)

    def _caption(self,widget,words):
        widget.setText(label(*words))
        self._captions.append((widget,words))
        return widget

    def _option(self,combo,words,key):
        if isinstance(words,tuple):
            combo.addItem(label(*words),key)
            combo.setItemData(combo.count()-1,words,Qt.ItemDataRole.UserRole+1)
        else:
            combo.addItem(words,key)

    def retranslate(self):
        for widget,words in self._captions:
            widget.setText(label(*words))
        for combo in self.findChildren(QComboBox):
            for i in range(combo.count()):
                words=combo.itemData(i,Qt.ItemDataRole.UserRole+1)
                if words:
                    combo.setItemText(i,label(*words))
        self.scale_groups.setPlaceholderText(label('选择倍镜或染色','Select…'))
        if self.workspace.context_stack.currentWidget() is self and self.model is not None:
            ref=self.canvas.panel_reference(self.ref_uid)
            if ref:
                self._heading(ref)
                self.refresh_shelf()
                self.refresh()

    def button(self,layout, zh, en, action):
        button = self._caption(QPushButton(),(zh,en))
        button.setObjectName('ComposerToolbarButton')
        button.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Fixed)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def view_fit(self):
        self.view.fit_width()

    def _section(self, zh, en):
        frame = QFrame()
        frame.setObjectName('ComposerSection')
        form = QFormLayout(frame)
        form.setContentsMargins(9, 7, 9, 8)
        form.setVerticalSpacing(5)
        form.setHorizontalSpacing(6)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        title = self._caption(QLabel(),(zh,en))
        title.setObjectName('ComposerSectionTitle')
        form.addRow(title)
        self.controls.addWidget(frame)
        return form

    def _spin(self, form, text, low, high, suffix, action):
        spin = QDoubleSpinBox()
        spin.setMinimumWidth(0)
        spin.setFixedHeight(26)
        spin.setRange(low, high)
        spin.setDecimals(2)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        spin.valueChanged.connect(lambda value: None if self._syncing else action(value))
        form.addRow(self._caption(QLabel(),text), spin)
        return spin

    def _choice(self, form, text, options, action):
        combo = QComboBox()
        combo.setMinimumWidth(0)
        combo.setFixedHeight(26)
        for text_, key in options:
            self._option(combo,text_,key)
        combo.currentIndexChanged.connect(lambda _: None if self._syncing else action(combo.currentData()))
        form.addRow(self._caption(QLabel(),text), combo)
        return combo

    def _row(self, form):
        row = QHBoxLayout()
        form.addRow(row)
        return row

    def _build_inspector(self):
        form=self._section('内部排布模式','Internal layout')
        mode_seg = QFrame()
        mode_seg.setObjectName('ComposerSegmentedBar')
        row = QHBoxLayout(mode_seg)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.grid=self.button(row,'规则网格','Grid',lambda:self.convert(False))
        self.free=self.button(row,'自由排版','Free',lambda:self.convert(True))
        for button in (self.grid,self.free):
            button.setObjectName('ComposerSegButton')
            button.setFixedHeight(24)
            button.setCheckable(True)
            row.setStretchFactor(button, 1)
        form.addRow(mode_seg)
        self.merge_focus=self.button(self._row(form),'突出两张 Merge','Highlight both merges',self.highlight)
        self.merge_focus.setProperty('composerMagic', True)
        self.merge_focus.setFixedHeight(26)
        form=self._section('设计尺寸与间距','Design size & gutters')
        self.structure=form.parentWidget()
        self.width = self._spin(form, ('总宽','Width'), 12, 1000, ' mm', self.set_width)
        row = self._row(form)
        for width in (85,120,174):
            self.button(row,f'{width} mm',f'{width} mm',lambda _checked=False,w=width:self.set_width(w))
        self.gap_x = self._spin(form, ('列距','Column gap'), 0, 20, ' mm', lambda v: self.set_model('gap_x', v))
        self.gap_y = self._spin(form, ('行距','Row gap'), 0, 20, ' mm', lambda v: self.set_model('gap_y', v))
        self.ratio = self._choice(form, ('图格比例','Cell ratio'), [('1:1',1.), ('4:3',4/3), ('3:4',.75), ('16:9',16/9)],
                                  lambda v: self.set_model('ratio', v))
        self.mode = self._choice(form, ('形态','Layout'), [(('等比图格','Image grid'),'grid'), ('WB','wb')], self.set_mode)
        row = self._row(form)
        self.button(row, '＋ 行', '+ Row', lambda: self.axis_change('rows', True))
        self.button(row, '＋ 列', '+ Column', lambda: self.axis_change('columns', True))
        row = self._row(form)
        self.button(row, '移除行', 'Remove row', lambda: self.axis_change('rows', False))
        self.button(row, '移除列', 'Remove column', lambda: self.axis_change('columns', False))
        row = self._row(form)
        self.button(row, '行列互换', 'Transpose', self.transpose)
        self.axis = self._choice(form, ('通道排向','Channel axis'),
                                 [(('通道成列','Channels in columns'),'columns'),(('通道成行','Channels in rows'),'rows')],
                                 lambda axis: self.transpose() if self.model.channel_axis != axis else None)

        self.controls=self.tabs.widget(1).layout()
        form = self._section('表头与分组', 'Headers & groups')
        row = self._row(form)
        self.button(row,'按同通道选','Same channel',lambda: self.select_cells('channel'))
        self.button(row,'按同组别选','Same group',lambda: self.select_cells('group'))
        row = self._row(form)
        self.button(row,'按同倍镜/染色选','Same objective / stain',lambda: self.select_cells('category'))
        self.button(row,'全选','Select all',lambda: self.select_cells('all'))
        row = self._row(form)
        self.button(row,'加分组括号','Add group bracket',self.add_group)
        self.button(row,'合并相邻标签','Merge adjacent labels',self.merge_headers)
        row = self._row(form)
        self.button(row,'＋ 处理项','+ Treatment',self.add_matrix)
        self.button(row,'组名 ↔ ±','Group ↔ ±',self.toggle_matrix)
        row = self._row(form)
        self.button(row,'＋ 文本框','+ Text box',self.add_text)
        self.button(row,'归位到对应通道','Move to matching channel',self.correct_channel)

        form = self._section('文字样式','Text style')
        row = self._row(form)
        self.button(row, '同类全选','Select same type',self.select_elements)
        self.button(row, '复位自动位置','Reset position',lambda: self.style_elements(dx=0, dy=0))
        self.font = self._choice(form,('字体','Font'),[(f,f) for f in FONT_FAMILIES],lambda v: self.style_elements(font=v))
        self.pt = self._spin(form,('字号','Size'),1,72,' pt',lambda v: self.style_elements(pt=v))
        self.align = self._choice(form,('对齐','Alignment'),
                     [(('左 / 顶','Left / top'),'start'),(('居中','Center'),'center'),(('右 / 底','Right / bottom'),'end')],
                     lambda v: self.style_elements(align=v))
        self.background = self._choice(form,('文字底色','Text background'),
                      [(('无底','None'),'none'),(('暗底','Dark'),'dark'),(('白底','White'),'white')],
                      lambda v: self.style_elements(background=v))
        row = self._row(form)
        self.bold = self._caption(QCheckBox(),('粗体','Bold'))
        self.bold.toggled.connect(lambda v: None if self._syncing else self.style_elements(bold=v))
        row.addWidget(self.bold)
        self.vertical = self._caption(QCheckBox(),('竖排','Vertical'))
        self.vertical.toggled.connect(lambda v: None if self._syncing else self.style_elements(vertical=v))
        row.addWidget(self.vertical)
        self.button(row,'颜色','Color',self.text_color)

        self.controls=self.tabs.widget(2).layout()
        size=self._section('当前图格 · 成稿尺寸','Cell · final size')
        self.cell_w=self._spin(size,('宽','W'),.01,2000,' mm',lambda v:self.size_cell(v,0))
        self.cell_h=self._spin(size,('高','H'),.01,2000,' mm',lambda v:self.size_cell(v,1))
        row=self._row(size)
        self.steps=[self.button(row,t,t,lambda _,f=f:self.scale_cell(f)) for t,f in [('− 10%',.9),('+ 10%',1.1)]]
        form = self._section('比例尺与视野', 'Scale bars & field of view')
        self.scale_card=form.parentWidget()
        self.scale_mode = self._choice(form,('显示','Show'),
                         [((text,en),key) for text,en,key in [('按倍镜/染色各留一根','One per objective / stain','by_group'),
                          ('仅右下格','Bottom right','corner'),('每行末格','Last in each row','row'),('全部','All','all'),('隐藏','Hide','none')]],
                         lambda v: self.set_model('scale_mode',v))
        self.scale_scope = self._choice(form,('修改范围','Edit scope'),
                         [((text,en),key) for text,en,key in [('全选本 Panel','Entire panel','all'),
                          ('按同倍镜·同染色部分选','Same objective & stain','category'),('仅当前行','Current row','row'),
                          ('仅当前格独立','Current cell','cell')]],self.set_scale_scope)
        self.scale_groups = self._choice(form,('倍镜 / 染色','Objective / stain'),[],self.select_scale_group)
        self.scale_groups.setPlaceholderText(label('选择倍镜或染色','Select…'))
        self.corner = self._choice(form,('位置','Corner'),
                     [((zh,en),key) for (zh,en),key in zip([('左上','Top left'),('右上','Top right'),
                      ('左下','Bottom left'),('右下','Bottom right')],CORNERS)],lambda v: self.style_scale(corner=v))
        self.length = self._spin(form,('比例尺长度','Bar length'),0,100000,' µm',lambda v: self.style_scale(length=v))
        self.bar_width = self._spin(form,('线条粗细','Stroke'),.1,10,' pt',lambda v: self.style_scale(weight=v))
        self.margin = self._spin(form,('边距','Margin'),0,20,' mm',lambda v: self.style_scale(margin=v))
        self.scale_color = self._choice(form,('颜色','Color'),[(('自动','Auto'),'auto'),
                          (('白','White'),'#ffffff'),(('黑','Black'),'#181818')],lambda v: self.style_scale(color=v))
        self.number = self._caption(QCheckBox(),('图上显示数值','Display length'))
        self.number.toggled.connect(lambda v: None if self._syncing else self.style_scale(number=v))
        form.addRow(self.number)
        row = self._row(form)
        self.button(row,'恢复全 Panel 统一','Reset uniform scale style',self.reset_scale)
        self.source_width = self._spin(form,('原图整宽','Source width'),0,1000000,' µm',self.manual_width)
        self.field = self._spin(form,('目标视野','Target field'),0,1000000,' µm',self.set_field)
        row = self._row(form)
        self.button(row,'重置取景','Reset crop',self.reset_crop)
        self.button(row,'微调取景','Adjust crop',self.crop_dialog)
        for index in range(self.tabs.count()):
            self.tabs.widget(index).layout().addStretch()
        self.free_note=QLabel()
        self.free_note.setObjectName('ComposerWarnCallout')
        self.free_note.setWordWrap(True)
        self.inspector.widget().layout().insertWidget(1,self.free_note)

    def show_tab(self,index):
        self.tabs.setCurrentIndex(index)
        for i,b in enumerate(self.tab_buttons):
            b.setChecked(i==index)
        self.inspector.verticalScrollBar().setValue(0)

    def convert(self,free):
        from PyQt6.QtWidgets import QMessageBox
        model=self.model
        if bool(model.free_boxes)==free:
            self.refresh()
            return
        if not free and QMessageBox.question(self,label('恢复规则网格','Restore grid'),
                label('按现有行列和间距重排，保留素材和标注。可撤销。','Restore current rows and gaps? Images and annotations are retained.'))!=QMessageBox.StandardButton.Yes:
            self.refresh()
            return
        self.remember()
        if free:
            cells,_,_,height=self.geometry()
            model.free_height=height/self.paper_width
            self.store_boxes(cells)
        else:
            model.free_boxes={}
            model.free_height=0.
            model.feature_merge=False
        self.refresh()

    def store_boxes(self,cells):
        self.model.free_boxes={f'{r},{c}':[v/self.paper_width for v in rect.getRect()] for (r,c),rect in cells.items()}

    def merges(self):
        m=self.model
        if m.mode!='grid' or m.groups or m.matrix or len(m.positions())!=6:
            return []
        return [pos for pos in m.positions() if self.cell(pos).asset and
                (self.cell(pos).channel or m.expected_channel(pos))=='Merge']

    def highlight(self):
        merges=self.merges()
        if len(merges)!=2 or not self.model.free_boxes:
            return
        from ui.widgets.composer_panel_painter import text_size
        self.remember()
        cells,_,_,height=self.geometry()
        pad=max(text_size(self.model,'Mg',s,self.units)[1] for s in self.model.columns+self.model.rows)+self.units
        gap=self.units
        ar=next(iter(cells.values())).width()/next(iter(cells.values())).height()
        usable=min((height-pad*2-gap)*ar,(self.paper_width-3*gap)*.75)
        if usable<12:
            self._undo.pop()
            return
        small=sorted(set(cells)-set(merges))
        for keys,y,w in [(merges,pad,usable*2/3),(small,2*pad+gap+usable*2/(3*ar),usable/3)]:
            x=(self.paper_width-len(keys)*w-(len(keys)-1)*gap)/2
            for pos in keys:
                cells[pos]=QRectF(x,y,w,w/ar)
                x+=w+gap
        self.store_boxes(cells)
        self.model.feature_merge=True
        self.refresh()

    def target_cells(self,pos,cells):
        if self.model.mode=='wb':
            axis=int(self.model.lane_axis=='rows')
            return [q for q in cells if q[axis]==pos[axis]]
        return list(self.selected) if pos in self.selected else [pos]

    def transform_cells(self,cells,pos,dx=0.,dy=0.,factor=1.,corner=3,center=False):
        keys=self.target_cells(pos,cells)
        wb=self.model.mode=='wb'
        shared=wb and (factor!=1 or (dx and self.model.lane_axis=='columns') or (dy and self.model.lane_axis=='rows'))
        strip=keys
        if shared:
            keys=list(cells)
        rect=QRectF()
        for key in keys:
            rect=rect.united(cells[key])
        x=rect.center().x() if center else rect.left() if corner%2 else rect.right()
        y=rect.center().y() if center else rect.top() if corner>=2 else rect.bottom()
        width,height=self.paper_width,self.model.free_height*self.paper_width
        top=0
        if self.model.feature_merge:
            from ui.widgets.composer_panel_painter import text_size
            top=text_size(self.model,'Mg',{},self.units)[1]
        for distance,limit in [(x-rect.left(),x),(rect.right()-x,width-x),(y-rect.top(),y-top),(rect.bottom()-y,height-y)]:
            if distance>0:
                factor=min(factor,max(1.,limit/distance))
        factor=max(min(1.,4/max(.01,min(rect.width(),rect.height()))),factor)
        dx=max(-rect.left(),min(dx,width-rect.right()))
        dy=max(min(0,top-rect.top()),min(dy,height-rect.bottom()))
        result=dict(cells)
        for k in keys:
            a=cells[k]
            shift_x=dx if k in strip or self.model.lane_axis=='columns' else 0
            shift_y=dy if k in strip or self.model.lane_axis=='rows' else 0
            result[k]=QRectF(x+(a.x()-x)*factor+shift_x,y+(a.y()-y)*factor+shift_y,a.width()*factor,a.height()*factor)
        self.store_boxes(result)

    def header_conflict(self,cells):
        if not conflicting_headers(self.model,cells):
            return False
        if self.model.feature_merge:
            self.allow_structure()
        else:
            self.status.setText(label('图格位置与共用表头冲突。请在规则网格中调整行列顺序。',
                                      'Cell positions conflict with the headers. Reorder rows or columns in the grid.'))
        return True

    def allow_structure(self):
        if not self.model.feature_merge:
            return True
        self.status.setText(label('突出 Merge 时无法添加分组或处理项。请先恢复规则网格。',
                                  'Restore the grid before adding groups or treatments to a Merge layout.'))
        return False

    def size_cell(self,value,axis):
        box=self.geometry()[0][self.anchor]
        self.scale_cell(value*self.units/self.open_scale/(box.height() if axis else box.width()))

    def scale_cell(self,factor):
        if self.model.free_boxes:
            before=self.snapshot()
            self.transform_cells(self.geometry()[0],self.anchor,factor=factor,center=True)
            if self.header_conflict(self.geometry()[0]):
                self.model.free_boxes=before[1]['free_boxes']
            else:
                self._undo.append(before)
                self._redo.clear()
            self.refresh()

    def free_feedback(self):
        model=self.model
        free=bool(model.free_boxes)
        self.grid.setChecked(not free)
        self.free.setChecked(free)
        self.merge_focus.setVisible(free and len(self.merges())==2)
        cells=self.geometry()[0]
        rect=cells[self.anchor]
        self.cell_w.setValue(rect.width()*self.open_scale/self.units)
        self.cell_h.setValue(rect.height()*self.open_scale/self.units)
        for field in [self.cell_w,self.cell_h,*self.steps]:
            field.setEnabled(free)
        self.structure.setVisible(not free)
        self.scale_card.setVisible(model.mode!='wb')
        scales=[]
        missing=False
        if model.mode!='wb':
            from ui.widgets.composer_panel_painter import cell_crop
            for pos,box in cells.items():
                cell=self.cell(pos)
                if not cell.asset:
                    continue
                pix,cal=self.source(cell)
                if not cal or not pix:
                    missing=True
                    continue
                crop=cell_crop(cell,pix.width(),pix.height(),box,cal)
                scales.append(pix.width()*crop[2]*cal[0]/box.width())
        note=''
        if scales and max(scales)>min(scales)*1.001:
            note=label('各图显示倍率不同，比例尺仅适用于所在图格。','Scales differ. Each bar applies only to its own cell.')
        elif missing:
            note=label('部分图格缺少标定。比例尺仅适用于所在图格。','Missing calibration. Each bar applies only to its own cell.')
        elif scales:
            note=label('显示倍率一致，比例尺随图宽联动。','Matched scales. Bars follow image width.')
        elif free and model.mode=='wb':
            note=label('条带可上下移动。横移与缩放联动所有泳道，保持分组对齐。','Move strips vertically. Horizontal moves and scaling keep lanes aligned.')
        if free and any(a.intersects(b.adjusted(.01,.01,-.01,-.01)) for i,a in cells.items() for j,b in cells.items() if i!=j):
            note=label('图格重叠，请检查。','Overlapping cells. ')+note
        self.free_note.setText(note)
        self.free_note.setVisible(bool(note))

    def open(self, ref):
        self.ref_uid = ref.ref_uid
        self.figure_uid = self.canvas.current_figure().figure_uid
        self.original = ref.internal_layout
        self.model = PanelLayout.from_dict(ref.internal_layout) if ref.internal_layout else PanelLayout()
        self.open_scale=ref.panel_scale if self.original else 1.
        self.paper_width = (ref.base_w_mm if self.original else ref.width_mm)*self.units
        self.open_structure=(len(self.model.rows),len(self.model.columns),self.model.mode,self.model.ratio,self.model.channel_axis,self.model.lane_axis)
        self.tabs.setCurrentIndex(0)
        self.width_original = self.paper_width
        self._sources.clear()
        self._strip_bounds.clear()
        self.asset_metadata = {}
        self.staged.clear()
        self.pending_asset = ''
        self.pending_lane = None
        self.selected, self.scale_selected, self.elements = {(0,0)}, set(), set()
        self.anchor = (0,0)
        self._show_scale_scope('all')
        self._undo.clear()
        self._redo.clear()
        self.preview.setChecked(False)
        self.previewing = False
        self.inspector.show()
        self._checked_ids.clear()
        self.filter.setCurrentIndex(0)
        if not self.original:
            style = ref.print_typography or self.canvas.current_figure().global_style.get('print_typography') or {}
            self.model.font = style.get('font_family',self.model.font)
            self.model.pt = style.get('label_pt',self.model.pt)
            self.model.cells[0][0] = self.asset(ref.panel_uid)
            self.model.cells[0][0].crop = ref.crop_rect or FULL_FRAME
            image, _ = self.source(self.model.cells[0][0])
            if image and not image.isNull():
                self.model.ratio = image.width()/max(1,image.height())
        self.initial = self.snapshot()
        self._heading(ref)
        self.header_conflict(self.geometry()[0])
        self.refresh_shelf()
        self.refresh()
        self.view.fit_width()

    def _heading(self,ref):
        self.title.setText(f"{self.canvas.current_figure().figure_id}  ›  {label('子图','Panel')} {ref.figure_label} · {label('内部编辑','Edit inside')}")
        self.status.setText(label('可将同批图片拖入画布自动成阵。拖入单张图可替换格位。',
                                  'Drop a batch to build a grid. Drop one image to replace a cell.'))

    def snapshot(self):
        return self.paper_width, self.model.to_dict()

    def remember(self):
        self._undo.append(self.snapshot())
        self._redo.clear()

    def restore(self, state):
        self.paper_width, payload = state
        self.model = PanelLayout.from_dict(payload)
        self.elements.clear()
        self.reset_selection()
        self.refresh()
        self.refresh_shelf()

    def undo(self):
        if self._undo:
            self._redo.append(self.snapshot())
            self.restore(self._undo.pop())

    def redo(self):
        if self._redo:
            self._undo.append(self.snapshot())
            self.restore(self._redo.pop())

    def cancel(self):
        self.view.text_key = None
        self.view.editor_input.hide()
        self.staged.clear()
        self._sources.clear()
        self.workspace.close_internal_editor()

    def finish(self):
        self.view._finish_text()
        if self.header_conflict(self.geometry()[0]):
            return
        figure = self.canvas.current_figure()
        ref = self.canvas.panel_reference(self.ref_uid)
        if ref is not None and figure.figure_uid == self.figure_uid and self.snapshot() != self.initial:
            additions={uid:p for uid,p in self.staged.items() if uid in self.model.assets()}
            def change():
                for panel in additions.values():
                    self.canvas.project.add_panel(panel)
                previous = (ref.x_mm,ref.y_mm,ref.width_mm,ref.height_mm)
                ref.internal_layout = self.model.to_dict()
                structure=(len(self.model.rows),len(self.model.columns),self.model.mode,self.model.ratio,self.model.channel_axis,self.model.lane_axis)
                if not self.original or structure!=self.open_structure or self.paper_width!=self.width_original:
                    ref.base_w_mm=self.paper_width/self.units
                    ref.base_h_mm=self.geometry()[3]/self.units
                ref.width_mm=ref.base_w_mm*self.open_scale
                ref.height_mm=ref.base_h_mm*self.open_scale
                ref.aspect_locked=True
                ref.original_aspect_ratio = ref.width_mm / ref.height_mm
                affected_below(ref,previous,figure.panel_refs,row_gap=float(figure.canvas.get('row_gap_mm',7.5)))
                figure.canvas['layout_template']=''
                self.canvas.reference_changed()
                self.canvas.render()
                self.workspace.controller._select([ref.ref_uid])
            self.workspace.controller.perform(label('编辑内部排版','Edit panel layout'), change,added_assets=tuple(additions))
            if additions:
                self.workspace.refresh_assets()
        self.staged.clear()
        self._sources.clear()
        self.workspace.close_internal_editor()

    def geometry(self):
        if not self.model:
            return {}, [], [], 1
        return panel_geometry(self.model, self.paper_width, self.units)

    def source(self, cell):
        key = cell.asset, cell.width_um, cell.strip
        if key not in self._sources:
            self._sources[key] = panel_asset(self.canvas, cell, self.units,preview=True,panel=self.staged.get(cell.asset))
        return self._sources[key]

    def asset(self, uid):
        if uid not in self.asset_metadata:
            panel = self.staged.get(uid) or self.canvas.project.get_panel(uid)
            if panel is None:
                return PanelCell()
            name = str(panel.data.get('raw_source') or panel.data.get('source_name') or panel.panel_id)
            def classify():
                if self.canvas.can_crop_image(panel):
                    return pixel_channel(self.source(PanelCell(asset=uid))[0])
                return ''
            self.asset_metadata[uid] = asset_cell(uid, name, panel.data, classify)
        return deepcopy(self.asset_metadata[uid])

    def refresh_shelf(self):
        if not self.model or not hasattr(self, 'shelf'):
            return
        used = self.model.assets()
        placed = {ref.panel_uid for ref in self.canvas.current_figure().panel_refs}
        for ref in self.canvas.current_figure().panel_refs:
            if ref.internal_layout:
                placed.update(PanelLayout.from_dict(ref.internal_layout).assets())
        choice = self.filter.currentData()
        self.shelf.clear()
        originals=[self.workspace.assets.item(i) for i in range(self.workspace.assets.count())]
        for uid,panel in self.staged.items():
            item=QListWidgetItem(QIcon(self.canvas.panel_thumbnail(panel)),panel.data['raw_source'])
            item.setData(Qt.ItemDataRole.UserRole,uid)
            item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            originals.append(item)
        for original in originals:
            uid = str(original.data(Qt.ItemDataRole.UserRole))
            panel = self.staged.get(uid) or self.canvas.project.get_panel(uid)
            if not panel:
                continue
            meta = asset_cell(uid, original.text(), panel.data)
            module=self.canvas._panel_source_module(panel)
            is_wb = module in ('wb','western_blot') or any(word in original.text().casefold() for word in
                                                          ('wb','blot','gapdh','actin','tubulin','akt','erk'))
            show = {'all':True, 'used':uid in used, 'figure':uid in placed, 'wb':is_wb,
                    'fluorescence':meta.channel in FLUORESCENCE_CHANNELS or meta.channel=='Merge' or module in ('fluorescence','fluoro'),
                    'stain':bool(meta.stain), 'imported':isinstance(panel,ExternalImagePanel) and module=='external'}
            if not show.get(choice, True):
                continue
            item = QListWidgetItem(original)
            item.setCheckState(Qt.CheckState.Checked if uid in self._checked_ids else Qt.CheckState.Unchecked)
            self.shelf.addItem(item)
            if choice=='wb' and self.model.mode=='wb' and not isinstance(panel,WesternBlotPanel):
                self.add_lane_cards(item,uid)

    def strip_bounds(self,source,image,lanes):
        key=source.asset,source.strip,lanes
        if key not in self._strip_bounds:
            gray=qimage_to_gray_numpy(image.toImage())
            centers=detect_strip_lane_centers(gray,lanes,'auto')
            if len(centers)!=lanes:
                centers=[(i+.5)*image.width()/lanes for i in range(lanes)]
            self._strip_bounds[key]=[0.]+[(a+b)/(2*image.width()) for a,b in zip(centers,centers[1:])]+[1.]
        return self._strip_bounds[key]

    def add_lane_cards(self,whole,uid):
        source=PanelCell(asset=uid)
        image,_=self.source(source)
        lanes=len(getattr(self.model,self.model.lane_axis))
        if image is None or image.isNull() or lanes>image.width():
            return
        bounds=self.strip_bounds(source,image,lanes)
        for lane in range(lanes):
            crop=(bounds[lane],0.,bounds[lane+1]-bounds[lane],1.)
            thumb=image.copy(*pixel_bounds(crop,image.width(),image.height()))
            title=f"{label('泳道','Lane')} {lane+1} · {whole.text()}"
            card=QListWidgetItem(QIcon(thumb),title)
            card.setToolTip(title)
            card.setData(Qt.ItemDataRole.UserRole,uid)
            card.setData(WB_LANE_ROLE,lane)
            card.setFlags(card.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.shelf.addItem(card)

    def checked(self):
        return list(self._checked_ids)

    def track_checked_asset(self,item):
        if item.data(WB_LANE_ROLE) is not None:
            return
        uid=str(item.data(Qt.ItemDataRole.UserRole))
        if item.checkState()==Qt.CheckState.Checked:
            self._checked_ids[uid]=None
        else:
            self._checked_ids.pop(uid,None)

    def arm_asset(self, item):
        lane=item.data(WB_LANE_ROLE)
        if lane is not None:
            self.pending_asset=str(item.data(Qt.ItemDataRole.UserRole))
            self.pending_lane=lane
            self.status.setText(label('点目标图格放入单泳道。','Click the target cell to insert the lane.'))
            return
        self.pending_lane=None
        if QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            checked = item.checkState()==Qt.CheckState.Checked
            item.setCheckState(Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked)
            self.pending_asset=''
        else:
            uid=str(item.data(Qt.ItemDataRole.UserRole))
            self.pending_asset='' if uid==self.pending_asset else uid
        self.status.setText(label('点画布中的图格填入素材。','Click a cell to fill it with the selected asset.')
                            if self.pending_asset else label('已取消点选素材。','Asset disarmed.'))

    def import_dialog(self):
        filters = ' '.join(f'*{suffix}' for suffix in sorted(COMPOSER_IMAGE_SUFFIXES))
        paths, _ = QFileDialog.getOpenFileNames(self, label('导入本地图片','Import images'), '', f'Images ({filters})')
        if paths:
            self.import_paths(paths, auto=len(paths)>=4)

    def import_paths(self, paths, *, auto=False, position=None):
        new=[]
        for path in paths:
            panel=ExternalImagePanel(panel_id=f'ExternalImage{len(self.canvas.project.panels)+len(self.staged)+1}')
            try:
                panel.import_image(path)
                if self.canvas.panel_thumbnail(panel) is None:
                    raise ValueError(label('无法读取图像','Unreadable image'))
            except (OSError,ValueError,RuntimeError) as error:
                self.status.setText(str(error))
                continue
            self.staged[panel.panel_uuid]=panel
            new.append(panel.panel_uuid)
        if new:
            self.filter.setCurrentIndex(self.filter.findData('imported'))
        self.refresh_shelf()
        if auto and new:
            self.auto_fill(new)
        elif new and position is not None:
            self.fill(new, position)
        elif len(new) == 1:
            self.pending_asset = new[0]

    def auto_fill(self, uids):
        if uids:
            if self.model.free_boxes:
                self.status.setText(label('请先恢复规则网格再自动成阵。','Restore the grid before automatic layout.'))
                return
            self.remember()
            if self.model.mode == 'wb':
                axis=other_axis(self.model.lane_axis)
                first=self.model.position_for(self.anchor,axis)
                names=getattr(self.model,axis)
                while len(names)<first+len(uids):
                    self.model.insert(axis,len(names))
                    names=getattr(self.model,axis)
                for index,uid in enumerate(uids,first):
                    position=(index,0) if axis=='rows' else (0,index)
                    self.put_strip(uid,position,batch=True)
                self.refresh()
                return
            auto_matrix(self.model, [self.asset(uid) for uid in uids])
            self.model.mode = 'grid'
            self.model.ratio = 1.
            self.reset_selection()
            self.refresh()
            self.view.fit_width()
            self.status.setText(f'{len(self.model.rows)} × {len(self.model.columns)} · ' +
                                label('已自动成阵','Grid built'))

    def fill(self, uids, position=None):
        if not uids:
            return
        if self.model.mode=='wb' and self.model.free_boxes:
            self.status.setText(label('请恢复网格后更改泳道。','Restore grid before changing lanes.'))
            return
        if self.model.mode=='wb' and len(uids)==1 and position is not None and self.put_strip(uids[0],position):
            return
        self.remember()
        position = position or min(self.selected,default=self.anchor)
        spots = self.model.positions()
        start = spots.index(position)
        for (r,c), uid in zip(spots[start:], uids):
            lane_source = self.asset(uid)
            self.model.cells[r][c] = lane_source
        self.pending_asset = ''
        self._checked_ids.clear()
        self.refresh_shelf()
        self.refresh()

    def fill_strip(self, *, single=False):
        item = self.shelf.currentItem()
        if item is None and not self.pending_asset:
            return
        uid = self.pending_asset or str(item.data(Qt.ItemDataRole.UserRole))
        self.put_strip(uid,self.anchor,single=single)

    def put_strip(self,uid,position,*,single=False,batch=False,lane_index=None):
        if self.model.free_boxes:
            self.status.setText(label('请恢复网格后更改泳道。','Restore grid before changing lanes.'))
            return True
        source = self.asset(uid)
        panel = self.staged.get(uid) or self.canvas.project.get_panel(uid)
        band = None
        if isinstance(panel, WesternBlotPanel) and (bands := panel._render_band_sources()):
            choices = [f"{i+1}. {entry.get('protein') or label('条带','Strip')}" for i,entry in enumerate(bands)]
            selected = choices[0]
            if len(choices)>1 and not batch:
                selected,okay=QInputDialog.getItem(self,'WB',label('选择条带','Select strip'),choices,editable=False)
                if not okay:
                    return
            index=choices.index(selected)
            band=bands[index]
            source.strip=f'band:{index}'
        image, _ = self.source(source)
        if image is None or image.isNull():
            return
        axis = self.model.lane_axis
        lanes = len(getattr(self.model,axis))
        if lanes > image.width():
            return
        bounds=self.strip_bounds(source,image,lanes)
        r,c=position
        chosen = self.model.position_for(position,axis)
        if single:
            chosen, okay = QInputDialog.getInt(self, 'WB', label('源泳道编号','Source lane'), chosen+1, 1, lanes)
            if not okay:
                return
            chosen -= 1
        elif lane_index is not None:
            if not 0<=lane_index<lanes:
                return False
            single,chosen=True,lane_index
        if not batch:
            self.remember()
        self.model.mode = 'wb'
        if band and not single:
            row=(self.model.rows[r] if axis=='columns' else self.model.columns[c])
            if not row['text']:
                row['text']=str(band.get('protein') or '')
                mass=band.get('mw_kda')
                if mass:
                    row['mass']=f'{mass} kDa' if str(mass).replace('.','',1).isdigit() else str(mass)
        for target in ([self.model.position_for(position,axis)] if single else range(lanes)):
            lane = chosen if single else target
            cell = deepcopy(source)
            cell.strip, cell.lane = source.strip or uid, lane
            cell.lane_bounds = (bounds[lane], 0., bounds[lane+1]-bounds[lane], 1.)
            cell.strip_aspect = image.width()/image.height()
            if axis=='columns':
                self.model.cells[r][target] = cell
            else:
                self.model.cells[target][c] = cell
        self.pending_asset = ''
        self.pending_lane = None
        self.status.setText(label('相邻泳道来源不同或编号不连续时会显示拼接线。','Splice lines mark different strips or nonconsecutive lanes.'))
        if not batch:
            self.refresh()
        return True

    def set_width(self, value):
        self.remember()
        self.paper_width = value * self.units
        self.refresh()
        self.view.fit_width()

    def set_model(self, name, value):
        self.remember()
        setattr(self.model, name, value)
        self.refresh()

    def set_mode(self, mode):
        self.set_model('mode',mode)
        self.refresh_shelf()

    def axis_change(self, axis, add):
        self.remember()
        index = self.model.position_for(self.anchor, axis)
        if add:
            self.model.insert(axis, len(getattr(self.model, axis)))
        else:
            self.model.remove(axis, index)
        self.elements.clear()
        self.reset_selection()
        self.refresh()
        self.refresh_shelf()

    def transpose(self):
        if self.model.mode=='wb' and self.model.lane_axis=='columns':
            self.status.setText(label('WB 条带保留横向泳道。','WB strips keep their horizontal lane order.'))
            self.refresh()
            return
        self.remember()
        self.model.transpose()
        self.anchor = self.anchor[::-1]
        self.selected = {p[::-1] for p in self.selected}
        self.scale_selected = {p[::-1] for p in self.scale_selected}
        self.elements.clear()
        self.refresh()
        self.view.fit_width()

    def reset_selection(self):
        self.anchor = (0,0)
        self.selected, self.scale_selected = {self.anchor}, set()
        self._show_scale_scope('all')

    def handles(self):
        if self.model.free_boxes:
            return
        cells, _, _, _ = self.geometry()
        for (r,c), rect in cells.items():
            if r == 0:
                yield 'columns',c,QRectF(rect.center().x()-8,-13,16,13)
            if c == 0:
                yield 'rows',r,QRectF(-13,rect.center().y()-8,13,16)

    def pick(self, kind, target, extend, point):
        if not extend:
            self.show_tab(1 if kind=='text' else 2 if kind in ('cell','scale') else 0)
        if kind in ('cell','scale'):
            self.elements.clear()
            if self.pending_asset and kind == 'cell':
                if self.pending_lane is not None and self.model.mode=='wb':
                    self.put_strip(self.pending_asset,target,lane_index=self.pending_lane)
                else:
                    self.fill([self.pending_asset],target)
            if extend:
                top,bottom = sorted((self.anchor[0],target[0]))
                left,right = sorted((self.anchor[1],target[1]))
                self.selected |= {(r,c) for r in range(top,bottom+1) for c in range(left,right+1)}
            else:
                self.anchor, self.selected = target, {target}
            self.scale_selected = {target} if kind == 'scale' else set()
            if kind == 'scale':
                self.anchor = target
            self._show_scale_scope('cell' if kind == 'scale' else 'all')
        elif kind == 'text':
            if target[0] == 'matrix':
                index, offset = target[1:]
                values = self.model.matrix[index]['values']
                symbols = ('','+','−')
                self.remember()
                values[offset] = symbols[(symbols.index(values[offset])+1)%3]
            elif extend:
                self.elements.add(target)
            else:
                self.elements = {target}
        self.refresh()

    def drag(self, kind, target, start, end, extend):
        cells, _, _, _ = self.geometry()
        delta = (end-start)/self.units
        if kind == 'gap':
            movement = delta.x() if target == 'gap_x' else delta.y()
            self.set_model(target,max(0,min(20,getattr(self.model,target)+movement)))
        elif kind == 'handle':
            axis, index = target
            offset = 0 if axis == 'rows' else 1
            coord = end.y() if offset == 0 else end.x()
            after = min(range(len(getattr(self.model,axis))), key=lambda i:
                        abs(coord-(cells[i,0].center().y() if not offset else cells[0,i].center().x())))
            if index != after:
                self.remember()
                self.model.move(axis,index,after)
                self.reset_selection()
                self.elements.clear()
        elif kind == 'text' and target[0] not in ('matrix','matrix_name'):
            entry = self.element(target)
            self.remember()
            if target[0] == 'free':
                anchor = text_anchor(entry, cells) + end - start
                position = next((p for p, rect in cells.items() if rect.contains(anchor)), None)
                entry['cell'] = list(position) if position is not None else None
                rect = text_anchor_box(entry, cells)
                entry.update(rx=(anchor.x()-rect.x())/rect.width(), ry=(anchor.y()-rect.y())/rect.height())
            else:
                entry['dx'] = entry.get('dx',0)+delta.x()
                entry['dy'] = entry.get('dy',0)+delta.y()
        elif kind == 'scale':
            rect = cells[target]
            corner = ('top' if end.y()<rect.center().y() else 'bottom')+'-'+('left' if end.x()<rect.center().x() else 'right')
            if target not in self.scale_selected:
                self.anchor = target
                self.scale_selected = {target}
                self._show_scale_scope('cell')
            self.style_scale(corner=corner)
        elif kind == 'cell':
            other = next((pos for pos,rect in cells.items() if rect.contains(end)),None)
            if other is not None and other != target and not extend:
                source, destination = self.cell(target),self.cell(other)
                self.remember()
                self.model.cells[target[0]][target[1]],self.model.cells[other[0]][other[1]] = destination,source
                self.anchor,self.selected = other,{other}
            elif extend:
                self.selected |= {pos for pos,rect in cells.items() if rect.intersects(QRectF(start,end).normalized())}
        elif kind == 'select':
            picked = {pos for pos,rect in cells.items() if rect.intersects(QRectF(start,end).normalized())}
            self.selected = self.selected | picked if extend else picked
            if self.selected:
                self.anchor = min(self.selected)
        self.refresh()

    def context(self, hit, point):
        if self.previewing:
            return
        kind,key = hit
        menu = QMenu(self)
        if kind in ('text','handle'):
            self.elements = {key}
            menu.addAction(label('编辑文字','Edit text'), lambda: self.view.start_text(key))
            if self.model.mode == 'wb' and key[0] == other_axis(self.model.lane_axis):
                menu.addAction(label('填写分子量','Set molecular weight'),lambda: self.mass(key))
            if key[0] in ('group','free','matrix_name'):
                menu.addAction(label('删除','Delete'), lambda: self.remove_element(key))
        if kind in ('cell','scale'):
            self.anchor = key
            menu.addAction(label('按同通道选','Same channel'),lambda: self.select_cells('channel'))
            menu.addAction(label('按同组别选','Same group'),lambda: self.select_cells('group'))
            menu.addAction(label('微调取景','Adjust crop'),self.crop_dialog)
            menu.addAction(label('清空图格','Clear cell'),lambda: self.clear_cell(key))
            if self.model.mode == 'wb':
                menu.addAction(label('填入单泳道','Insert a single lane'),lambda: self.fill_strip(single=True))
        menu.addAction(label('加分组括号','Add group bracket'),self.add_group)
        menu.addAction(label('＋ 文本框','+ Text box'),self.add_text)
        menu.exec(point)

    def clear_cell(self,position):
        self.remember()
        self.model.cells[position[0]][position[1]]=PanelCell()
        self.refresh()

    def cell(self, position):
        return self.model.cells[position[0]][position[1]]

    def select_cells(self, mode):
        def semantic(position):
            cell=self.cell(position)
            if mode=='channel':
                return self.model.expected_channel(position) or cell.channel
            if mode=='group':
                groups = self.model.rows if self.model.channel_axis=='columns' else self.model.columns
                r,c = position
                return cell.group or groups[r if self.model.channel_axis=='columns' else c]['text']
            return cell.scale_group
        current=semantic(self.anchor)
        self.selected = {p for p in self.model.positions() if mode == 'all' or semantic(p)==current}
        self.refresh()

    def element(self,key):
        kind,index = key[:2]
        return getattr(self.model,{'group':'groups','free':'texts','matrix_name':'matrix','matrix':'matrix'}.get(kind,kind))[index]

    def set_element_text(self,key,value):
        entry = self.element(key)
        field = 'name' if key[0]=='matrix_name' else 'text'
        if entry[field] != value:
            self.remember()
            entry[field] = value
            self.refresh()

    def paste_headers(self,axis,index,content):
        values = [value for line in content.splitlines() for field in line.split('\t') if (value:=field.strip())]
        changes=list(zip(getattr(self.model,axis)[index:],values))
        if any(value!=entry['text'] for entry,value in changes):
            self.remember()
            for entry,value in changes:
                entry['text']=value
        self.refresh()
        self.status.setText(label(f'已粘贴 {len(changes)} 个表头。',f'Pasted {len(changes)} headers.'))

    def active_axis(self):
        selected = [key[0] for key in self.elements if key[0] in ('rows','columns')]
        if selected:
            return selected[0]
        rows, cols = {p[0] for p in self.selected}, {p[1] for p in self.selected}
        return 'rows' if len(rows)>len(cols) else 'columns'

    def add_group(self):
        if not self.allow_structure():
            return
        axis = self.active_axis()
        indexes = sorted({key[1] for key in self.elements if key[0]==axis} or
                         {self.model.position_for(p,axis) for p in self.selected})
        if not indexes or indexes != list(range(indexes[0],indexes[-1]+1)):
            self.status.setText(label('请先选中相邻表头或图格。','Select adjacent headers or cells first.'))
            return
        value,okay = QInputDialog.getText(self,label('加分组括号','Add group bracket'),label('组名','Group name'))
        if okay and value.strip():
            self.remember()
            self.model.add_group(axis,indexes,value.strip())
            self.refresh()

    def merge_headers(self):
        if not self.allow_structure():
            return
        from itertools import groupby
        axis = self.active_axis()
        entries = getattr(self.model,axis)
        runs = [(value,[i for i,_ in span]) for value,span in groupby(enumerate(entries), key=lambda pair:pair[1]['text'])]
        self.remember()
        for value, indexes in runs:
            if value and len(indexes)>1:
                self.model.add_group(axis,indexes,value)
                for i in indexes:
                    entries[i]['text'] = ''
        self.refresh()

    def add_matrix(self):
        if not self.allow_structure():
            return
        axis = self.active_axis()
        name,okay = QInputDialog.getText(self,label('添加处理项','Add treatment'),label('处理因素','Treatment factor'))
        if okay and name.strip():
            self.remember()
            self.model.matrix.append({'axis':axis,'name':name.strip(),'values':['']*len(getattr(self.model,axis))})
            self.refresh()

    def toggle_matrix(self):
        if not self.allow_structure():
            return
        axis = self.active_axis()
        headers = getattr(self.model,axis)
        existing = [entry for entry in self.model.matrix if entry['axis']==axis]
        self.remember()
        if existing:
            for index,entry in enumerate(headers):
                entry['text'] = ' / '.join(f"{matrix['name']}{matrix['values'][index]}" for matrix in existing if matrix['values'][index])
            self.model.matrix[:] = [entry for entry in self.model.matrix if entry['axis']!=axis]
        else:
            factors = {}
            for i,entry in enumerate(headers):
                for part in entry['text'].split('/'):
                    part = part.strip()
                    if part:
                        sign = part[-1] if part[-1] in '+−-' else '+'
                        name = part[:-1] if part[-1] in '+−-' else part
                        factors.setdefault(name,['−']*len(headers))[i] = '−' if sign=='-' else sign
                entry['text'] = ''
            self.model.matrix.extend({'axis':axis,'name':name,'values':values} for name,values in factors.items())
        self.elements.clear()
        self.refresh()

    def add_text(self):
        cell = self.cell(self.anchor)
        pixmap, calibration = self.source(cell)
        dark = False
        if pixmap is not None and not pixmap.isNull():
            image = pixmap.toImage()
            rect = self.geometry()[0][self.anchor]
            x, y, w, h = cell_crop(cell, image.width(), image.height(), rect, calibration)
            pixel = image.pixelColor(min(image.width()-1, int((x+w*.5)*image.width())),
                                     min(image.height()-1, int((y+h*.2)*image.height())))
            dark = pixel.lightness() < 128
        self.remember()
        self.model.texts.append(dict(text=label('标注文字','Annotation'), cell=list(self.anchor), rx=.5, ry=.2,
                                     point_anchor=True, bold=True, background='dark' if dark else 'white'))
        key=('free',len(self.model.texts)-1)
        self.elements={key}
        self.refresh()
        self.view.start_text(key)

    def remove_element(self,key):
        self.remember()
        getattr(self.model,{'group':'groups','free':'texts','matrix_name':'matrix'}[key[0]]).pop(key[1])
        self.elements.clear()
        self.refresh()

    def mass(self,key):
        entry=self.element(key)
        value,okay=QInputDialog.getText(self,'WB',label('分子量（例如 37 kDa）','Molecular weight (e.g. 37 kDa)'),text=entry.get('mass',''))
        if okay:
            self.remember()
            entry['mass']=value
            self.refresh()

    def correct_channel(self):
        r,c = self.anchor
        cell = self.cell(self.anchor)
        if not cell.channel:
            return
        for position in self.model.positions():
            if (position[0]==r if self.model.channel_axis=='columns' else position[1]==c) and self.model.expected_channel(position)==cell.channel:
                if position != self.anchor:
                    self.remember()
                    self.model.cells[r][c],self.model.cells[position[0]][position[1]] = self.cell(position),cell
                    self.anchor,self.selected=position,{position}
                    self.refresh()
                return

    def select_elements(self):
        if self.elements:
            kind=next(iter(self.elements))[0]
            self.elements={box.key for box in self.geometry()[1] if box.key[0]==kind}
            self.refresh()

    def style_elements(self,**values):
        self.remember()
        if self.elements:
            for key in self.elements:
                self.element(key).update(values)
        else:
            for name,value in values.items():
                if name in ('font','pt','bold'):
                    setattr(self.model,name,value)
        self.refresh()

    def text_color(self):
        from PyQt6.QtWidgets import QColorDialog
        color=QColorDialog.getColor(parent=self)
        if color.isValid() and self.elements:
            self.style_elements(color=color.name())

    def style_scale(self,**settings):
        scope = self.scale_scope.currentData()
        if scope == 'all':
            self.remember()
            self.model.scale.update(settings)
            for row in self.model.cells:
                for cell in row:
                    for key in settings:
                        cell.scale.pop(key,None)
        else:
            positions = self._scale_targets(scope)
            if not positions:
                return
            self.remember()
            for position in positions:
                self.cell(position).scale.update(settings)
        self.refresh()

    def _show_scale_scope(self, scope):
        previous = self.scale_scope.blockSignals(True)
        self.scale_scope.setCurrentIndex(self.scale_scope.findData(scope))
        self.scale_scope.blockSignals(previous)

    def _scale_categories(self):
        return {position: scale_category(cell, calibration) for position in self.model.positions()
                if (cell := self.cell(position)).asset and (calibration := self.source(cell)[1])}

    def _scale_targets(self, scope):
        categories = self._scale_categories()
        return {p for p, group in categories.items() if scope == 'all' or
                scope == 'category' and group == categories.get(self.anchor) or
                scope == 'row' and p[0] == self.anchor[0] or scope == 'cell' and p == self.anchor}

    def set_scale_scope(self,scope):
        self.scale_selected = self._scale_targets(scope)
        self.refresh()

    def select_scale_group(self, group):
        categories = self._scale_categories()
        matches = {p for p, key in categories.items() if key == group}
        if matches:
            representative = max(matches & self.model.scale_positions(categories) or matches)
            self.anchor = representative
            self.selected = {representative}
            self._show_scale_scope('category')
            self.set_scale_scope('category')

    def reset_scale(self):
        self.remember()
        for row in self.model.cells:
            for cell in row:
                cell.scale.clear()
        self.refresh()

    def manual_width(self,value):
        self.remember()
        for position in self.selected or {self.anchor}:
            self.cell(position).width_um=value
        self.refresh()

    def set_field(self,value):
        pending=[]
        rectangles = self.geometry()[0]
        for position in self.selected or {self.anchor}:
            cell=self.cell(position)
            image,scale=self.source(cell)
            rect=rectangles[position]
            if value and (not scale or not centered_physical_crop(value,rect.width()/rect.height(),image.width(),image.height(),scale[0],(.5,.5),scale[1])):
                self.status.setText(label('所选图格有未标定或视野不足的图像。','A selected cell is uncalibrated or smaller than the requested field.'))
                self.refresh()
                return
            pending.append(cell)
        self.remember()
        for cell in pending:
            cell.field_um=value
        self.refresh()

    def reset_crop(self):
        self.remember()
        for position in self.selected or {self.anchor}:
            cell=self.cell(position)
            cell.crop,cell.field_um=FULL_FRAME,0.
        self.refresh()

    def crop_dialog(self):
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox
        cell=self.cell(self.anchor)
        dialog=QDialog(self)
        dialog.setWindowTitle(label('微调取景','Adjust crop'))
        form=QFormLayout(dialog)
        fields=[]
        for value,zh,en in zip(cell.crop,('左','上','宽','高'),('Left','Top','Width','Height')):
            spin=QDoubleSpinBox()
            spin.setDecimals(2)
            spin.setRange(.5 if en in ('Width','Height') else 0,100)
            spin.setSuffix('%')
            spin.setValue(value*100)
            form.addRow(label(zh,en),spin)
            fields.append(spin)
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        form.addRow(actions)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.remember()
            crop=within_frame(tuple(field.value()/100 for field in fields),FULL_FRAME)
            for position in self.selected or {self.anchor}:
                self.cell(position).crop=crop
            self.refresh()

    def toggle_preview(self,value):
        self.previewing=value
        for button in self.findChildren(QPushButton):
            if button is self.preview or self.inspector.isAncestorOf(button):
                continue
            if value:
                button.setProperty('priorEnabled',button.isEnabled())
                button.setEnabled(False)
            elif button.property('priorEnabled') is not None:
                button.setEnabled(button.property('priorEnabled'))
        self.shelf.setEnabled(not value)
        self.filter.setEnabled(not value)
        self.inspector.setVisible(not value)
        self.view.reload()
        self.view.fit_width()

    def refresh(self):
        self._syncing=True
        try:
            model=self.model
            self.free_feedback()
            self.width.setValue(self.paper_width/self.units)
            horizontal_wb=model.mode=='wb' and model.lane_axis=='columns'
            self.gap_x.setValue(0. if horizontal_wb else model.gap_x)
            self.gap_x.setEnabled(not horizontal_wb)
            self.gap_y.setValue(model.gap_y)
            self.ratio.setCurrentIndex(self.ratio.findData(model.ratio))
            self.ratio.setEnabled(model.mode=='grid')
            self.mode.setCurrentIndex(self.mode.findData(model.mode))
            self.strip_button.setVisible(model.mode=='wb' and not model.free_boxes)
            self.strip_button.setText(label('整条填入选中行','Fill row with strip') if model.lane_axis=='columns'
                                      else label('整条填入选中列','Fill column with strip'))
            self.axis.setCurrentIndex(self.axis.findData(model.channel_axis))
            self.axis.setEnabled(model.mode=='grid')
            style=self.element(next(iter(self.elements))) if self.elements else {}
            self.font.setCurrentIndex(self.font.findData(style.get('font',model.font)))
            self.pt.setValue(style.get('pt',model.pt))
            self.bold.setChecked(style.get('bold',model.bold))
            self.vertical.setChecked(style.get('vertical',False))
            self.align.setCurrentIndex(self.align.findData(style.get('align','center')))
            self.background.setCurrentIndex(self.background.findData(style.get('background','none')))
            self.scale_mode.setCurrentIndex(self.scale_mode.findData(model.scale_mode))
            cell=self.cell(self.anchor)
            scope = self.scale_scope.currentData()
            if self.scale_selected:
                self.scale_selected = self._scale_targets(scope)
            style = model.scale if scope == 'all' else {**model.scale, **cell.scale}
            self.corner.setCurrentIndex(self.corner.findData(style.get('corner','bottom-right')))
            self.length.setValue(style.get('length',0))
            self.bar_width.setValue(style.get('weight',.7))
            self.margin.setValue(style.get('margin',1))
            self.scale_color.setCurrentIndex(self.scale_color.findData(style.get('color','auto')))
            self.number.setChecked(style.get('number',True))
            self.source_width.setValue(cell.width_um)
            self.field.setValue(cell.field_um)
            self.scale_groups.clear()
            categories = self._scale_categories() if model.mode == 'grid' else {}
            groups = {key: (self.cell(pos).magnification, self.cell(pos).stain)
                      for pos, key in categories.items()}
            selected_group = -1
            for index, (group, names) in enumerate(sorted(groups.items())):
                self.scale_groups.addItem(' / '.join(filter(None, names)) or group[0], group)
                if scope == 'category' and group == categories.get(self.anchor):
                    selected_group = index
            self.scale_groups.setCurrentIndex(selected_group)
            self.scale_groups.parentWidget().layout().labelForField(self.scale_groups).setVisible(len(groups)>1)
            self.scale_groups.setVisible(len(groups)>1)
        finally:
            self._syncing=False
        self.view.reload()
