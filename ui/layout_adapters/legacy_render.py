# Read-only rendering for a legacy whole-layout binding. No view or editing tools.
from PyQt6.QtCore import QRectF, Qt, QPointF
from PyQt6.QtGui import QImage,QPainter,QPen,QBrush,QFont,QColor,QPixmap
from PyQt6.QtWidgets import QGraphicsScene
from core.models.layout_editor import LayoutObject,LayoutObjectStyle
from core.utils.svg_text import apply_svg_text_overrides
from ui.widgets.shared_layout_text import SharedTextItem
from ui.widgets.shared_layout_shapes import SharedShapeItem


class LegacyScale(SharedShapeItem):
    def apply_style(self, style: LayoutObjectStyle) -> None:
        self.layout_object = LayoutObject.from_dict({**self.layout_object.to_dict(), "style": style.to_dict()})
        self.setPen(QPen(Qt.GlobalColor.transparent, 0.0))
        self.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self.setOpacity(float(style.opacity))
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: ANN001, D102
        del option, widget
        style = self.layout_object.style
        metadata = dict(style.metadata)
        rect = self.rect()
        line_width = max(1.0, float(style.stroke_width))
        gap = max(0.0, float(metadata.get("label_gap", 4.0)))
        show_text = bool(metadata.get("show_text", True)) and bool(self.layout_object.text)
        text_position = str(metadata.get("text_position", "above"))
        font = QFont(style.font_family)
        font.setPointSizeF(float(style.font_size_pt))
        font.setBold(style.bold)
        font.setItalic(style.italic)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setFont(font)

        text_height = max(0.0, float(style.font_size_pt) * 1.4) if show_text else 0.0
        if show_text and text_position == "below":
            line_y = line_width / 2.0
            text_rect = QRectF(rect.left(), line_width + gap, rect.width(), text_height)
        elif show_text:
            line_y = text_height + gap + line_width / 2.0
            text_rect = QRectF(rect.left(), 0.0, rect.width(), text_height)
        else:
            line_y = rect.center().y()
            text_rect = QRectF()

        line_pen = QPen(QColor(style.stroke_color), line_width)
        line_pen.setCapStyle(Qt.PenCapStyle.SquareCap)
        painter.setPen(line_pen)
        painter.drawLine(QPointF(rect.left(), line_y), QPointF(rect.right(), line_y))

        if show_text:
            painter.setPen(QPen(QColor(style.text_color), 1.0))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, self.layout_object.text)



def render_layout(spec,objects,provider,dpi):
    scene=QGraphicsScene()
    bounds=QRectF(0,0,spec.width_px,spec.height_px)
    scene.setSceneRect(bounds)
    for obj in sorted(objects,key=lambda o:o.z_order):
        if obj.hidden or obj.object_type.endswith('_layout_root'):continue
        if obj.object_type in ('image','plot'):
            asset=provider(obj)
            if isinstance(asset,bytes):
                from ui.widgets.editable_text_item import svg_bytes_to_pixmap
                item=scene.addPixmap(svg_bytes_to_pixmap(apply_svg_text_overrides(asset,obj.metadata.get('svg_text_overrides',{}))))
            elif isinstance(asset,(QPixmap,QImage)):
                item=scene.addPixmap(asset if isinstance(asset,QPixmap) else QPixmap.fromImage(asset))
            else:continue
            size=item.boundingRect()
            if size.isEmpty():continue
            k=min(obj.width/size.width(),obj.height/size.height())
            item.setScale(k)
            item.setPos(obj.x+(obj.width-k*size.width())/2,obj.y+(obj.height-k*size.height())/2)
            item.setRotation(obj.rotation_deg)
        elif obj.object_type in ('text','shape','line','scale_bar'):
            item={'text':SharedTextItem,'scale_bar':LegacyScale}.get(obj.object_type,SharedShapeItem)(obj)
            scene.addItem(item)
        else:continue
        item.setZValue(obj.z_order)
    image=QImage(round(bounds.width()*dpi/72),round(bounds.height()*dpi/72),QImage.Format.Format_ARGB32)
    image.fill(QColor(spec.background_color))
    painter=QPainter(image)
    try:scene.render(painter,QRectF(image.rect()),bounds)
    finally:
        painter.end()
        scene.clear()
    image.setDotsPerMeterX(round(dpi/.0254))
    image.setDotsPerMeterY(round(dpi/.0254))
    return image
