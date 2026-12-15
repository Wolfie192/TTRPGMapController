import math
from PyQt6.QtWidgets import (
    QGraphicsPathItem, QGraphicsEllipseItem, QGraphicsRectItem,
    QGraphicsPolygonItem, QGraphicsLineItem
)
from PyQt6.QtGui import QColor, QPen, QBrush, QPainterPath, QPolygonF
from PyQt6.QtCore import Qt, QPointF, QRectF


def create_drawing_item(data: dict, parent=None):
    """Build a QGraphicsItem in map-local coordinates from a drawing dict."""
    kind = data["type"]
    border_color = QColor(data.get("border_color", "#ff4444"))
    fill_color = QColor(data.get("fill_color", border_color.name()))
    fill_opacity = data.get("fill_opacity", 25)  # 0 to 100
    width = data.get("width", 4)

    # Border pen (width 0 = no border on closed shapes)
    if width <= 0 and kind in ("circle", "rect", "cone"):
        pen = QPen(Qt.PenStyle.NoPen)
    else:
        pen = QPen(border_color, max(1, width))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    # Fill brush (0% = clear, 100% = solid opaque)
    if fill_opacity <= 0:
        brush = QBrush(Qt.BrushStyle.NoBrush)
    else:
        fill_color.setAlpha(int(fill_opacity * 255 / 100))
        brush = QBrush(fill_color)

    if kind == "freehand":
        points = data["points"]
        path = QPainterPath()
        if points:
            path.moveTo(QPointF(*points[0]))
            for pt in points[1:]:
                path.lineTo(QPointF(*pt))
        item = QGraphicsPathItem(path, parent)
        item.setPen(pen)
        return item

    if kind == "circle":
        cx, cy = data["start"]
        ex, ey = data["end"]
        radius = math.hypot(ex - cx, ey - cy)
        rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        item = QGraphicsEllipseItem(rect, parent)
        item.setPen(pen)
        item.setBrush(brush)
        return item

    if kind == "rect":
        sx, sy = data["start"]
        ex, ey = data["end"]
        rect = QRectF(QPointF(sx, sy), QPointF(ex, ey)).normalized()
        item = QGraphicsRectItem(rect, parent)
        item.setPen(pen)
        item.setBrush(brush)
        return item

    if kind == "cone":
        sx, sy = data["start"]
        ex, ey = data["end"]
        length = math.hypot(ex - sx, ey - sy)
        angle = math.atan2(ey - sy, ex - sx)
        half_spread = math.atan(0.5)  # Width at end == length

        p1 = QPointF(sx, sy)
        p2 = QPointF(
            sx + length * math.cos(angle - half_spread),
            sy + length * math.sin(angle - half_spread),
        )
        p3 = QPointF(
            sx + length * math.cos(angle + half_spread),
            sy + length * math.sin(angle + half_spread),
        )
        item = QGraphicsPolygonItem(QPolygonF([p1, p2, p3]), parent)
        item.setPen(pen)
        item.setBrush(brush)
        return item

    if kind == "line":
        sx, sy = data["start"]
        ex, ey = data["end"]
        item = QGraphicsLineItem(sx, sy, ex, ey, parent)
        item.setPen(pen)
        return item

    return None