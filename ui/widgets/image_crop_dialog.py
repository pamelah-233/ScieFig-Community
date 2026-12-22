"""Small source-coordinate crop picker for a Composer panel cell."""
from PyQt6.QtCore import QPointF,QRectF,Qt
from PyQt6.QtGui import QColor,QPainter,QPainterPath,QPen
from PyQt6.QtWidgets import QDialog,QDialogButtonBox,QLabel,QVBoxLayout,QWidget

from core.composer_revision import FULL_FRAME,crop_between_points
from ui.labels import label


class CropImage(QWidget):
    def __init__(self,pixmap,crop,parent=None):
        super().__init__(parent)
        self.pixmap,self.crop=pixmap,crop
        self.start=None
        self.setObjectName('ComposerCropImage')
        self.setMinimumSize(310,210)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def source_box(self):
        frame=QRectF(self.rect()).adjusted(6,6,-6,-6)
        scaled=self.pixmap.size().scaled(frame.size().toSize(),Qt.AspectRatioMode.KeepAspectRatio)
        image=QRectF(QPointF(),scaled)
        image.moveCenter(frame.center())
        return image

    def paintEvent(self,_):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(),QColor('#272321'))
        box=self.source_box()
        p.fillRect(box,QColor('white'))
        p.drawPixmap(box,self.pixmap,QRectF(self.pixmap.rect()))
        x,y,w,h=self.crop
        region=QRectF(box.x()+x*box.width(),box.y()+y*box.height(),w*box.width(),h*box.height())
        veil=QPainterPath();veil.addRect(box);veil.addRect(region)
        veil.setFillRule(Qt.FillRule.OddEvenFill)
        p.fillPath(veil,QColor(0,0,0,110))
        p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(QColor('#45d8e8'),1.5));p.drawRect(region)
        p.end()

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.source_box().contains(event.position()):
            self.start=QPointF(event.position());event.accept()

    def _move(self,point):
        if self.start is None or (point-self.start).manhattanLength()<3:
            return
        box=self.source_box()
        fx=lambda p:(p.x()-box.x())/box.width()
        fy=lambda p:(p.y()-box.y())/box.height()
        crop=crop_between_points(fx(self.start),fy(self.start),fx(point),fy(point))
        if crop:
            self.crop=crop
            self.update()

    def mouseMoveEvent(self,event):
        self._move(event.position())

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self._move(event.position())
            self.start=None


class ImageCropDialog(QDialog):
    def __init__(self,pixmap,crop,count=1,parent=None):
        super().__init__(parent)
        self.setWindowTitle(label('调整裁切','Crop image'))
        self.resize(540,400)
        layout=QVBoxLayout(self)
        help_text=label('在原图上拖出需要保留的范围。','Drag a box around the area to keep.')
        if count>1:
            help_text += ' '+label(f'同一比例应用到所选 {count} 张。',f'The same fractions apply to the {count} selected images.')
        layout.addWidget(QLabel(help_text))
        self.image=CropImage(pixmap,crop,self)
        layout.addWidget(self.image,1)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel
                                 |QDialogButtonBox.StandardButton.Reset)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(label('应用裁切','Apply crop'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Reset).clicked.connect(self.reset)
        layout.addWidget(buttons)

    def reset(self):
        self.image.crop=FULL_FRAME
        self.image.update()
