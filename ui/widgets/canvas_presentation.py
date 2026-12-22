"""Shared screen-only canvas framing; exported document geometry stays separate."""
import sys
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen

OUTER_MARGIN = 8
CONTROL_SPACING = 6
FIT_VIEWPORT_MARGIN_PX = 16
PAPER_INSET = 28
REFERENCE_PAPER_SIZE = (620, 420)
SURROUND_COLOR = "#171717" if sys.platform in {'darwin', 'win32'} else "#211c17"
PAPER_COLOR = "#ffffff"
PAPER_BORDER_COLOR = "#e2e4e8"
VIEWPORT_BORDER_COLOR = "#3a3734" if sys.platform in {'darwin', 'win32'} else "#3a342d"
CORNER_RADIUS = 6


def configure_canvas_layout(layout):
    layout.setContentsMargins(OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN)
    layout.setSpacing(CONTROL_SPACING)


def configure_canvas_viewport(widget):
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    widget.setStyleSheet(f"""
        QGraphicsView, QScrollArea#CanvasScrollArea {{
            background: {SURROUND_COLOR};
            border: 1px solid {VIEWPORT_BORDER_COLOR};
            border-radius: {CORNER_RADIUS}px;
        }}
        QWidget#CanvasScrollContent {{ background: {SURROUND_COLOR}; }}
    """)


def configure_canvas_paper(widget):
    widget.setStyleSheet(f"""
        QFrame#PaperCanvas {{
            background: {PAPER_COLOR};
            border: 1px solid {PAPER_BORDER_COLOR};
            border-radius: {CORNER_RADIUS}px;
        }}
        QFrame#PaperCanvas[emptyState="true"] {{
            background: #1c1814;
            border: 1.5px dashed #4a3e34;
            border-radius: 10px;
        }}
        QFrame#PaperCanvas[emptyState="true"] QLabel#CanvasTitle {{
            background: transparent;
            color: #f0eae2;
            font-size: 15px;
            font-weight: 600;
        }}
        QFrame#PaperCanvas[emptyState="true"] QLabel#CanvasBody {{
            background: transparent;
            color: #a6998d;
            font-size: 12px;
        }}
    """)


def content_scale(width, height):
    return min((REFERENCE_PAPER_SIZE[0]-2*PAPER_INSET)/max(1,width),
               (REFERENCE_PAPER_SIZE[1]-2*PAPER_INSET)/max(1,height))


def content_frame_rect(bounds, *, margin=None):
    rect = QRectF(bounds)
    if rect.isEmpty():
        return QRectF(0,0,*REFERENCE_PAPER_SIZE)
    if margin is not None:
        return rect.adjusted(-margin, -margin, margin, margin)
    scale = content_scale(rect.width(),rect.height())
    paper = QRectF(0,0,REFERENCE_PAPER_SIZE[0]/scale,REFERENCE_PAPER_SIZE[1]/scale)
    paper.moveCenter(rect.center())
    return paper


def paint_canvas_surround(painter, rect):
    painter.fillRect(rect, QColor(SURROUND_COLOR))


def paint_canvas_paper(painter, rect, zoom=1.0, color=PAPER_COLOR, *, empty=False):
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = max(zoom, 1e-6)
    if empty:
        pen = QPen(QColor("#4a3e34"), 1.5, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QColor("#1c1814"))
        radius = 10.0 / scale
        painter.drawRoundedRect(rect, radius, radius)
        painter.restore()
        return
    # Soft studio elevation shadow strictly outside the white paper bounds
    painter.setPen(Qt.PenStyle.NoPen)
    radius = CORNER_RADIUS / scale
    for spread, alpha in ((14.0, 20), (8.0, 32), (3.0, 48)):
        s = spread / scale
        painter.setBrush(QColor(0, 0, 0, alpha))
        painter.drawRoundedRect(rect.adjusted(-s * 0.35, s * 0.25, s * 0.55, s * 0.85), radius + s * 0.2, radius + s * 0.2)
    pen = QPen(QColor(PAPER_BORDER_COLOR), 1)
    pen.setCosmetic(True)
    painter.setPen(pen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()

