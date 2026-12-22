from __future__ import annotations

from PyQt6.QtCore import QTimer, QEvent, QLineF, QMimeData, QPoint, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QWidget,
)

from core.utils.image_formats import COMPOSER_IMAGE_SUFFIXES, dropped_image_paths
from ui.widgets.composer_canvas import PANEL_UUID_MIME

ASSET_SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 2


class ComposerAssetCardDelegate(QStyledItemDelegate):
    """Demo-parity dark rounded card renderer for Composer's asset shelf."""

    def __init__(self, shelf: "ComposerAssetShelf") -> None:
        super().__init__(shelf)
        self.shelf = shelf

    # Commit through the undo command, not the list model.
    def setModelData(self,editor,model,index):
        if not self.shelf.manage:return super().setModelData(editor,model,index)
        uid=index.data(Qt.ItemDataRole.UserRole)
        name=editor.text()
        QTimer.singleShot(0,lambda:self.shelf.rename.emit(uid,name))

    def updateEditorGeometry(self,editor,option,index):
        editor.setGeometry(option.rect.adjusted(26,9,-4,-9))
    

    def sizeHint(self, option, index) -> QSize:
        if self.shelf._flow_mode == "bottom":
            return QSize(206, 56)
        if self.shelf._flow_mode == "popup":
            return QSize(198, 58)
        return QSize(max(190, self.shelf.viewport().width() - 8), 58)

    def checkbox_rect(self, item_rect: QRect) -> QRect:
        card = item_rect.adjusted(3, 3, -3, -3)
        return QRect(card.left() + 8, card.center().y() - 7, 15, 15)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        card = QRectF(option.rect.adjusted(3, 3, -3, -3))
        # Read the shelf item's check state directly.
        state = index.data(Qt.ItemDataRole.CheckStateRole)
        item = self.shelf.item(index.row())
        checked = (item.checkState() == Qt.CheckState.Checked if item is not None
                   else state in (Qt.CheckState.Checked, Qt.CheckState.Checked.value))
        
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)

        if checked:
            bg = QColor("#36261e")
            border = QColor("#d97757")
            border_w = 1.4
        elif hovered or selected:
            bg = QColor("#302923")
            border = QColor("#8f634a")
            border_w = 1.1
        else:
            bg = QColor("#27221d")
            border = QColor("#433931")
            border_w = 1.0

        painter.setBrush(bg)
        painter.setPen(QPen(border, border_w))
        painter.drawRoundedRect(card, 7.0, 7.0)

        # Lane cards are directly selectable and do not carry batch checkboxes.
        cb = QRectF(self.checkbox_rect(option.rect))
        checkable = item is not None and bool(item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        if checkable and checked:
            painter.setBrush(QColor("#d97757"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(cb, 3.5, 3.5)
            pen = QPen(QColor("#1e120b"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            tip_x = cb.center().x() - 0.6
            tip_y = cb.bottom() - 3.6
            painter.drawLine(QLineF(cb.left() + 3.4, cb.center().y() + 0.3, tip_x, tip_y))
            painter.drawLine(QLineF(tip_x, tip_y, cb.right() - 3.2, cb.top() + 3.8))
        elif checkable:
            painter.setBrush(QColor("#1c1815"))
            painter.setPen(QPen(QColor("#6c5f54"), 1.2))
            painter.drawRoundedRect(cb, 3.5, 3.5)
        

        # Thumbnail frame
        thumb_w, thumb_h = 50, 40
        thumb = QRectF(cb.right() + 8, card.center().y() - thumb_h / 2, thumb_w, thumb_h)
        clip = QPainterPath()
        clip.addRoundedRect(thumb, 4.0, 4.0)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(thumb, QColor("#110f0d"))
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon is not None and not icon.isNull():
            pix = icon.pixmap(QSize(120, 96))
            if not pix.isNull():
                scaled = pix.scaled(
                    int(thumb_w * 2),
                    int(thumb_h * 2),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                dw = scaled.width() / 2.0
                dh = scaled.height() / 2.0
                target = QRectF(thumb.center().x() - dw / 2.0, thumb.center().y() - dh / 2.0, dw, dh)
                painter.drawPixmap(target, scaled, QRectF(scaled.rect()))
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#4f4338"), 1.0))
        painter.drawRoundedRect(thumb, 4.0, 4.0)

        # Title + Subtitle
        text_left = int(thumb.right() + 8)
        text_w = max(24, int(card.right() - text_left - (24 if self.shelf.manage else 8)))
        title_text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        sub_text = str(index.data(ASSET_SUBTITLE_ROLE) or "")

        title_font = QFont(option.font)
        title_font.setPointSizeF(9.0)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor("#f3ede6"))
        fm_title = QFontMetrics(title_font)
        elided_title = fm_title.elidedText(title_text, Qt.TextElideMode.ElideRight, text_w)
        if sub_text:
            painter.drawText(QRect(text_left, int(card.top() + 9), text_w, 18), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_title)
            sub_font = QFont(option.font)
            sub_font.setPointSizeF(8.0)
            painter.setFont(sub_font)
            painter.setPen(QColor("#b6ab9f"))
            fm_sub = QFontMetrics(sub_font)
            elided_sub = fm_sub.elidedText(sub_text, Qt.TextElideMode.ElideRight, text_w)
            painter.drawText(QRect(text_left, int(card.top() + 28), text_w, 16), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_sub)
        else:
            painter.drawText(QRect(text_left, int(card.top()), text_w, int(card.height())), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_title)

        # Composer cards only. Lane selectors reuse the delegate.
        if self.shelf.manage:
            painter.setFont(title_font)
            painter.setPen(QColor('#ebaf90'))
            painter.drawText(QRectF(card.right()-23,card.top()+4,22,22),Qt.AlignmentFlag.AlignCenter,'✎')
            if index.data(PLACED):
                painter.setBrush(QColor('#70c49a'))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QRectF(card.right()-16,card.bottom()-17,8,8))
        
        painter.restore()


PLACED=Qt.ItemDataRole.UserRole+4
MODULE=Qt.ItemDataRole.UserRole+5


class AssetShelfViewport(QWidget):
    def __init__(self, shelf: "ComposerAssetShelf") -> None:
        super().__init__(shelf)
        self.shelf = shelf
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        if self.shelf._handle_external_file_drop_event(event):
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if self.shelf._handle_external_file_drop_event(event):
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if self.shelf._handle_external_file_drop_event(event):
            return
        super().dropEvent(event)


class ComposerAssetShelf(QListWidget):
    # Distinguish single-click place/locate, drag, check, and rename.
    manage=False
    rename=pyqtSignal(str,str)
    activate_asset=pyqtSignal(str)

    def enable_management(self):
        self.manage=True
        self.pending=QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.timeout.connect(lambda:self.activate_asset.emit(self.pending_uid))
        self.setEditTriggers(self.EditTrigger.NoEditTriggers)
        self.itemClicked.connect(self.schedule_click)

    def schedule_click(self,item):
        self.pending_uid=item.data(Qt.ItemDataRole.UserRole)
        self.pending.start(QApplication.doubleClickInterval())

    def mouseDoubleClickEvent(self,event):
        item=self.itemAt(event.position().toPoint())
        if self.manage and item:
            self.pending.stop()
            self._drag_start_pos=None
            if event.position().x()-self.visualItemRect(item).left()>88:self.editItem(item)
            else:self.activate_asset.emit(item.data(Qt.ItemDataRole.UserRole))
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
    
    files_dropped = pyqtSignal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._drag_start_pos: QPoint | None = None
        self._flow_mode = "bottom"
        self.setViewport(AssetShelfViewport(self))
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.viewport().setAcceptDrops(True)
        self.viewport().setMouseTracking(True)
        self.viewport().installEventFilter(self)
        self.setMouseTracking(True)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setObjectName("ComposerAssetShelf")
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setWrapping(False)
        self.setSpacing(2)
        self.setIconSize(QSize(50, 40))
        self.setGridSize(QSize(208, 58))
        self.setMaximumHeight(68)
        self._delegate = ComposerAssetCardDelegate(self)
        self.setItemDelegate(self._delegate)
        self._enable_external_file_drops()

    def set_flow(self, mode):
        self._flow_mode = mode
        bottom = mode == "bottom"
        popup = mode == "popup"
        self.setFlow(QListWidget.Flow.LeftToRight if (bottom or popup) else QListWidget.Flow.TopToBottom)
        self.setWrapping(popup)
        self.setIconSize(QSize(50, 40))
        if bottom:
            self.setGridSize(QSize(208, 58))
            self.setMaximumHeight(68)
            self.setMinimumHeight(62)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        elif popup:
            self.setGridSize(QSize(202, 62))
            self.setMaximumHeight(16777215)
            self.setMinimumHeight(0)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            self.setGridSize(QSize())
            self.setMaximumHeight(16777215)
            self.setMinimumHeight(0)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.doItemsLayout()
        self.viewport().update()

    def _enable_external_file_drops(self) -> None:
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)

    def showEvent(self, event) -> None:
        self._enable_external_file_drops()
        super().showEvent(event)

    def _dropped_file_paths(self, mime_data: QMimeData) -> list[str]:
        return dropped_image_paths(mime_data, COMPOSER_IMAGE_SUFFIXES)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.viewport() and event.type() in {
            QEvent.Type.DragEnter,
            QEvent.Type.DragMove,
            QEvent.Type.Drop,
        }:
            if self._handle_external_file_drop_event(event):
                return True
        return super().eventFilter(watched, event)

    def viewportEvent(self, event) -> bool:
        if event.type() in {QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop}:
            if self._handle_external_file_drop_event(event):
                return True
        return super().viewportEvent(event)

    def _handle_external_file_drop_event(self, event) -> bool:
        paths = self._dropped_file_paths(event.mimeData())
        if not paths:
            return False
        if event.type() == QEvent.Type.Drop:
            self.files_dropped.emit(paths)
        event.acceptProposedAction()
        return True

    def dragEnterEvent(self, event) -> None:
        if self._dropped_file_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if self._dropped_file_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        paths = self._dropped_file_paths(event.mimeData())
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def startDrag(self, supported_actions) -> None:
        item = self.currentItem()
        self._start_panel_drag(item)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            item = self.itemAt(pos)
            if item is not None:
                self.setCurrentItem(item)
                rect = self.visualItemRect(item)
                if self.manage and pos.x()>=rect.right()-27:
                    self.pending.stop()
                    self._drag_start_pos=None
                    self.editItem(item)
                    event.accept()
                    return
                cb = self._delegate.checkbox_rect(rect).adjusted(-6, -8, 6, 8)
                # Keep the checkbox area clickable only for checkable assets.
                if cb.contains(pos) and item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                    
                    new_state = (
                        Qt.CheckState.Unchecked
                        if item.checkState() == Qt.CheckState.Checked
                        else Qt.CheckState.Checked
                    )
                    item.setCheckState(new_state)
                    self._drag_start_pos = None
                    self.viewport().update()
                    event.accept()
                    return
            self._drag_start_pos = pos
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not event.buttons() & Qt.MouseButton.LeftButton or self._drag_start_pos is None:
            super().mouseMoveEvent(event)
            return
        distance = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
        if distance < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return
        item = self.itemAt(self._drag_start_pos) or self.currentItem()
        self._start_panel_drag(item)

    def _start_panel_drag(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        mime = self.panel_drag_mime_data(item)
        if mime is None:
            return
        drag = QDrag(self)
        drag.setMimeData(mime)
        icon = item.icon()
        if not icon.isNull():
            drag.setPixmap(icon.pixmap(self.iconSize()))
        drag.exec(Qt.DropAction.CopyAction)

    def panel_drag_mime_data(self, item: QListWidgetItem | None) -> QMimeData | None:
        if item is None:
            return None
        panel_uuid = item.data(Qt.ItemDataRole.UserRole)
        if not panel_uuid:
            return None
        mime = QMimeData()
        mime.setData(PANEL_UUID_MIME, str(panel_uuid).encode("utf-8"))
        return mime
