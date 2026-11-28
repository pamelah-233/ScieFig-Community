"""Draw result identifiers at their saved object geometry."""
from math import isfinite
from numbers import Real


def object_identifier(row, fallback=None):
    for key in ("object_id", "id"):
        value = row.get(key)
        if value is not None and value != "":
            return value
    return fallback


def object_center(row):
    for x_key, y_key in (("center_x_px", "center_y_px"), ("centroid_x", "centroid_y")):
        x, y = row.get(x_key), row.get(y_key)
        if all(isinstance(value, Real) and isfinite(value) for value in (x, y)):
            return float(x), float(y)
    left, top, right, bottom = (row.get(key) for key in ("bbox_x_min", "bbox_y_min", "bbox_x_max", "bbox_y_max"))
    if all(isinstance(value, Real) and isfinite(value) for value in (left, top, right, bottom)):
        return (float(left) + float(right)) / 2, (float(top) + float(bottom)) / 2
    x, y, width, height = (row.get(key) for key in ("x", "y", "w", "h"))
    if all(isinstance(value, Real) and isfinite(value) for value in (x, y, width, height)):
        return float(x) + width / 2, float(y) + height / 2
    if row.get("review_contours_px"):
        points = row["review_contours_px"][0]
    else:
        points = [(point.get("x"), point.get("y")) for point in row.get("contour_points_px", []) if isinstance(point, dict)]
    points = [(x, y) for x, y in points if all(isinstance(value, Real) and isfinite(value) for value in (x, y))]
    if points:
        xs, ys = zip(*points)
        return (float(min(xs)) + float(max(xs))) / 2, (float(min(ys)) + float(max(ys))) / 2
    return None


def draw_raster_number(image, identifier, center, *, above=False):
    import cv2

    if identifier is None or center is None:
        return
    height, width = image.shape[:2]
    label = str(identifier)
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = min(0.9, max(0.4, min(width, height) / 1600))
    (text_width, text_height), baseline = cv2.getTextSize(label, font, scale, 1)
    if text_width + 4 >= width or text_height + baseline + 4 >= height:
        return
    x = min(max(2, round(center[0] - text_width / 2)), width - text_width - 2)
    y = round(center[1] - 4 if above else center[1] + text_height / 2)
    y = min(max(text_height + 2, y), height - baseline - 2)
    cv2.putText(image, label, (x, y), font, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(image, label, (x, y), font, scale, (255, 255, 255), 1, cv2.LINE_AA)


def object_number_path(identifier, center, rect):
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QFont, QPainterPath

    font = QFont()
    font.setPixelSize(round(min(24, max(11, min(rect.width(), rect.height()) / 52))))
    font.setBold(True)
    path = QPainterPath()
    path.addText(QPointF(), font, str(identifier))
    bounds = path.boundingRect()
    if bounds.width() + 2 > rect.width() or bounds.height() + 2 > rect.height():
        return QPainterPath()
    x = min(max(rect.left() + 1, center.x() - bounds.width() / 2), rect.right() - bounds.width() - 1)
    y = min(max(rect.top() + 1, center.y() - bounds.height() / 2), rect.bottom() - bounds.height() - 1)
    path.translate(x - bounds.left(), y - bounds.top())
    return path
