"""Small vector-drawn tools; no font-glyph or external asset dependency."""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap


def composer_tool_icon(kind):
    pixmap=QPixmap(48,48);pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pixmap);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor('#e4d8c9'),1.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind=='select':
        path=QPainterPath(QPointF(5,3))
        for x,y in [(5,19),(9,15),(12,21),(15,19),(12,13),(19,13),(5,3)]:path.lineTo(x,y)
        painter.drawPath(path)
    elif kind=='pan':
        path=QPainterPath(QPointF(7,12))
        path.lineTo(7,5);path.quadTo(9,2,11,5);path.lineTo(11,10)
        path.lineTo(11,4);path.quadTo(13,1,15,4);path.lineTo(15,11)
        path.quadTo(18,7,19,11);path.lineTo(20,15);path.quadTo(20,21,14,21)
        path.lineTo(11,21);path.quadTo(8,20,5,15);path.quadTo(2,11,5,11);path.lineTo(7,13)
        painter.drawPath(path)
    elif kind=='text':
        font=QFont('Arial');font.setPixelSize(21);font.setBold(True);painter.setFont(font)
        painter.drawText(QRectF(0,0,24,24),Qt.AlignmentFlag.AlignCenter,'T')
    elif kind=='rectangle':painter.drawRect(QRectF(4,5,16,14))
    elif kind=='ellipse':painter.drawEllipse(QRectF(3,5,18,14))
    elif kind in {'line','arrow'}:
        # Keep arrow icon clear of bottom-right MenuButtonPopup caret
        if kind=='arrow':
            painter.drawLine(QPointF(3.5,19.5),QPointF(18.0,5.0))
            painter.drawLine(QPointF(11.0,5.0),QPointF(18.0,5.0))
            painter.drawLine(QPointF(18.0,5.0),QPointF(18.0,12.0))
        else:
            painter.drawLine(QPointF(4,19),QPointF(20,5))
    elif kind=='box':
        dash_pen=QPen(QColor('#e4d8c9'),1.5,Qt.PenStyle.DashLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin)
        dash_pen.setDashPattern([3.0,2.5])
        painter.setPen(dash_pen)
        painter.drawRect(QRectF(4.5,5.0,15.0,14.0))
        painter.setPen(QPen(QColor('#f0cab3'),1.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        for cx,cy in ((4.5,5.0),(19.5,5.0),(4.5,19.0),(19.5,19.0)):
            painter.drawPoint(QPointF(cx,cy))
    elif kind=='number':
        font=QFont('Arial');font.setPixelSize(13);font.setBold(True);painter.setFont(font)
        painter.drawText(QRectF(1.0,3.5,12.0,16.0),Qt.AlignmentFlag.AlignCenter,'A')
        painter.drawLine(QPointF(13.0,12.0),QPointF(20.5,12.0))
        painter.drawLine(QPointF(17.5,9.0),QPointF(20.5,12.0))
        painter.drawLine(QPointF(17.5,15.0),QPointF(20.5,12.0))
    elif kind=='bracket':
        painter.drawLine(QPointF(5.0,17.5),QPointF(5.0,10.0))
        painter.drawLine(QPointF(5.0,10.0),QPointF(19.0,10.0))
        painter.drawLine(QPointF(19.0,10.0),QPointF(19.0,17.5))
        painter.drawLine(QPointF(12.0,6.0),QPointF(12.0,10.0))
    elif kind=='snap':
        path=QPainterPath(QPointF(6.5,5.5))
        path.lineTo(QPointF(6.5,13.5))
        path.arcTo(QRectF(6.5,8.0,11.0,11.0),180,180)
        path.lineTo(QPointF(17.5,5.5))
        painter.drawPath(path)
        painter.drawLine(QPointF(5.0,8.5),QPointF(8.0,8.5))
        painter.drawLine(QPointF(16.0,8.5),QPointF(19.0,8.5))
    elif kind in {'undo','redo'}:
        if kind=='undo':
            painter.drawLine(QPointF(8.5,6.0),QPointF(5.0,9.5))
            painter.drawLine(QPointF(8.5,13.0),QPointF(5.0,9.5))
            path=QPainterPath(QPointF(5.5,9.5))
            path.lineTo(QPointF(14.5,9.5))
            path.arcTo(QRectF(10.5,9.5,8.5,8.5),90,-180)
            path.lineTo(QPointF(10.0,18.0))
            painter.drawPath(path)
        else:
            painter.drawLine(QPointF(15.5,6.0),QPointF(19.0,9.5))
            painter.drawLine(QPointF(15.5,13.0),QPointF(19.0,9.5))
            path=QPainterPath(QPointF(18.5,9.5))
            path.lineTo(QPointF(9.5,9.5))
            path.arcTo(QRectF(5.0,9.5,8.5,8.5),90,180)
            path.lineTo(QPointF(14.0,18.0))
            painter.drawPath(path)
        
    elif kind=='delete':
        painter.drawLine(4,6,20,6);painter.drawLine(9,3,15,3)
        painter.drawRect(QRectF(6,7,12,14));painter.drawLine(10,10,10,17);painter.drawLine(14,10,14,17)
    painter.end()
    return QIcon(pixmap)
