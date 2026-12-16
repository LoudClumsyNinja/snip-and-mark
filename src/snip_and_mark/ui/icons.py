from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from snip_and_mark.canvas.geometry import build_arrowhead_polygon, build_revision_cloud_path


_MITER_ICONS = {"rect", "save", "copy", "textbox", "callout", "close"}


def _paint_icon(name: str, painter: QPainter, color: QColor, stroke_w: float = 1.6) -> None:
    join = Qt.PenJoinStyle.MiterJoin if name in _MITER_ICONS else Qt.PenJoinStyle.RoundJoin
    cap = Qt.PenCapStyle.SquareCap if name in {"close"} else Qt.PenCapStyle.RoundCap
    pen = QPen(color, stroke_w, Qt.PenStyle.SolidLine, cap, join)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "select":
        poly = QPolygonF(
            [
                QPointF(6, 4),
                QPointF(6, 18),
                QPointF(10, 14.5),
                QPointF(13.2, 20.5),
                QPointF(15.3, 19.4),
                QPointF(12.1, 13.5),
                QPointF(17.5, 13.5),
            ]
        )
        painter.setBrush(color)
        painter.drawPolygon(poly)

    elif name == "callout":
        # Box on top-right, elbow arrow pointing bottom-left
        painter.drawRoundedRect(QRectF(10.5, 4.5, 10.0, 7.5), 1.5, 1.5)
        painter.drawLine(QPointF(12.5, 7.5), QPointF(18.5, 7.5))
        painter.drawLine(QPointF(12.5, 9.8), QPointF(16.8, 9.8))
        painter.drawLine(QPointF(10.5, 8.5), QPointF(7.5, 8.5))
        painter.drawLine(QPointF(7.5, 8.5), QPointF(4.2, 18.5))
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(build_arrowhead_polygon(QPointF(7.5, 8.5), QPointF(3.8, 19.5), 6.2))

    elif name == "cloud":
        cpath = build_revision_cloud_path(QRectF(5.5, 7.0, 13.0, 10.0), arc_size=5.0)
        painter.drawPath(cpath)

    elif name == "cloud_plus":
        cpath = build_revision_cloud_path(QRectF(4.0, 11.5, 9.5, 7.5), arc_size=4.0)
        painter.drawPath(cpath)
        painter.drawRoundedRect(QRectF(13.0, 4.5, 8.0, 6.0), 1.2, 1.2)
        painter.drawLine(QPointF(13.0, 7.5), QPointF(10.0, 7.5))
        painter.drawLine(QPointF(10.0, 7.5), QPointF(8.8, 11.2))

    elif name == "arrow":
        painter.drawLine(QPointF(4.5, 19.5), QPointF(17.5, 6.5))
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(build_arrowhead_polygon(QPointF(4.5, 19.5), QPointF(19.5, 4.5), 7.5))

    elif name == "line":
        painter.drawLine(QPointF(4.5, 19.0), QPointF(19.5, 5.0))

    elif name == "polyline":
        pts = [QPointF(4.0, 18.0), QPointF(9.5, 7.0), QPointF(15.0, 15.0), QPointF(20.0, 6.0)]
        for i in range(len(pts) - 1):
            painter.drawLine(pts[i], pts[i + 1])
        painter.setBrush(color)
        for pt in pts:
            painter.drawEllipse(pt, 1.6, 1.6)

    elif name == "rect":
        painter.drawRect(QRectF(4.5, 6.0, 15.0, 12.0))

    elif name == "ellipse":
        painter.drawEllipse(QRectF(4.5, 6.0, 15.0, 12.0))

    elif name == "highlighter":
        # Highlight stripe + marker nib
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FDE047"))
        painter.drawRoundedRect(QRectF(4.0, 16.5, 16.0, 4.0), 1.5, 1.5)
        painter.restore()
        poly = QPolygonF([QPointF(7.0, 14.5), QPointF(15.5, 4.5), QPointF(19.5, 8.0), QPointF(11.0, 17.5)])
        painter.drawPolygon(poly)

    elif name == "pen":
        path = QPainterPath()
        path.moveTo(4.0, 18.0)
        path.cubicTo(8.0, 8.0, 13.0, 20.0, 19.5, 6.5)
        painter.drawPath(path)

    elif name == "textbox":
        painter.drawRoundedRect(QRectF(4.0, 5.0, 16.0, 14.0), 2.0, 2.0)
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.drawText(QRectF(4.0, 5.0, 16.0, 14.0), Qt.AlignmentFlag.AlignCenter, "T")

    elif name == "sequence":
        painter.setBrush(QColor("#EF4444"))
        painter.setPen(QPen(color, 1.4))
        painter.drawEllipse(QRectF(4.5, 4.5, 15.0, 15.0))
        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.drawText(QRectF(4.5, 4.5, 15.0, 15.0), Qt.AlignmentFlag.AlignCenter, "1")

    elif name == "blur":
        cell = 4.5
        ox, oy = 5.2, 5.2
        painter.setPen(Qt.PenStyle.NoPen)
        for r in range(3):
            for c in range(3):
                alpha = 230 if (r + c) % 2 == 0 else 100
                col = QColor(color)
                col.setAlpha(alpha)
                painter.setBrush(col)
                painter.drawRect(QRectF(ox + c * cell, oy + r * cell, cell - 0.6, cell - 0.6))

    elif name == "snip":
        dash = QPen(color, 1.6, Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawRect(QRectF(4.5, 4.5, 15.0, 15.0))
        painter.setPen(QPen(QColor("#60A5FA"), 2.0))
        painter.drawLine(QPointF(8.0, 12.0), QPointF(16.0, 12.0))
        painter.drawLine(QPointF(12.0, 8.0), QPointF(12.0, 16.0))

    elif name == "open":
        painter.drawPath(
            _folder_path()
        )

    elif name == "paste":
        painter.drawRoundedRect(QRectF(5.5, 5.5, 13.0, 15.0), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(9.0, 3.5, 6.0, 3.0), 1.0, 1.0)
        painter.drawLine(QPointF(8.5, 11.0), QPointF(15.5, 11.0))
        painter.drawLine(QPointF(8.5, 14.5), QPointF(14.0, 14.5))

    elif name == "undo":
        path = QPainterPath()
        path.moveTo(6.0, 9.5)
        path.lineTo(13.5, 9.5)
        path.cubicTo(19.0, 9.5, 19.0, 18.0, 13.0, 18.0)
        path.lineTo(8.0, 18.0)
        painter.drawPath(path)
        painter.drawLine(QPointF(8.5, 6.5), QPointF(5.0, 9.5))
        painter.drawLine(QPointF(5.0, 9.5), QPointF(8.5, 12.5))

    elif name == "redo":
        path = QPainterPath()
        path.moveTo(18.0, 9.5)
        path.lineTo(10.5, 9.5)
        path.cubicTo(5.0, 9.5, 5.0, 18.0, 11.0, 18.0)
        path.lineTo(16.0, 18.0)
        painter.drawPath(path)
        painter.drawLine(QPointF(15.5, 6.5), QPointF(19.0, 9.5))
        painter.drawLine(QPointF(19.0, 9.5), QPointF(15.5, 12.5))

    elif name == "pin":
        painter.drawLine(QPointF(8.0, 5.0), QPointF(16.0, 5.0))
        painter.drawLine(QPointF(9.5, 5.0), QPointF(9.0, 12.0))
        painter.drawLine(QPointF(14.5, 5.0), QPointF(15.0, 12.0))
        painter.drawLine(QPointF(6.5, 12.0), QPointF(17.5, 12.0))
        painter.drawLine(QPointF(12.0, 12.0), QPointF(12.0, 20.0))

    elif name == "copy":
        painter.drawRoundedRect(QRectF(4.5, 4.5, 10.5, 12.0), 1.5, 1.5)
        painter.setBrush(QColor("#252830"))
        painter.drawRoundedRect(QRectF(9.0, 7.5, 10.5, 12.0), 1.5, 1.5)

    elif name == "save":
        painter.drawRoundedRect(QRectF(4.5, 4.5, 15.0, 15.0), 2.0, 2.0)
        painter.drawRect(QRectF(7.5, 4.5, 8.5, 5.5))
        painter.drawRect(QRectF(7.5, 13.0, 9.0, 6.5))

    elif name == "email":
        painter.drawRoundedRect(QRectF(3.5, 6.0, 17.0, 12.5), 1.6, 1.6)
        painter.drawLine(QPointF(4.2, 6.8), QPointF(12.0, 13.0))
        painter.drawLine(QPointF(19.8, 6.8), QPointF(12.0, 13.0))

    elif name == "settings":
        cx, cy = 12.0, 12.0
        painter.drawEllipse(QPointF(cx, cy), 3.5, 3.5)
        for i in range(8):
            ang = i * math.pi / 4.0
            p1 = QPointF(cx + 5.8 * math.cos(ang), cy + 5.8 * math.sin(ang))
            p2 = QPointF(cx + 8.2 * math.cos(ang), cy + 8.2 * math.sin(ang))
            painter.drawLine(p1, p2)

    elif name == "default_star":
        pts = []
        cx, cy = 12.0, 12.0
        for i in range(10):
            ang = -math.pi / 2.0 + i * math.pi / 5.0
            r = 8.0 if i % 2 == 0 else 3.6
            pts.append(QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang)))
        painter.setBrush(QColor("#FBBF24"))
        painter.setPen(QPen(QColor("#F59E0B"), 1.2))
        painter.drawPolygon(QPolygonF(pts))

    elif name == "reset":
        rect = QRectF(5.5, 5.5, 13.0, 13.0)
        painter.drawArc(rect, 45 * 16, 270 * 16)
        painter.drawLine(QPointF(16.5, 5.5), QPointF(16.5, 9.5))
        painter.drawLine(QPointF(12.5, 9.5), QPointF(16.5, 9.5))

    elif name == "history":
        rect = QRectF(4.8, 4.8, 14.4, 14.4)
        painter.drawArc(rect, 35 * 16, 295 * 16)
        painter.drawLine(QPointF(5.4, 5.4), QPointF(5.4, 9.2))
        painter.drawLine(QPointF(5.4, 9.2), QPointF(9.2, 9.2))
        painter.drawLine(QPointF(12.0, 8.2), QPointF(12.0, 12.2))
        painter.drawLine(QPointF(12.0, 12.2), QPointF(15.0, 13.8))

    elif name == "help":
        painter.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        qpath = QPainterPath()
        qpath.moveTo(9.4, 9.3)
        qpath.cubicTo(9.4, 7.2, 14.6, 7.2, 14.6, 9.5)
        qpath.cubicTo(14.6, 11.4, 12.0, 11.6, 12.0, 13.6)
        painter.drawPath(qpath)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(12.0, 16.4), 1.05, 1.05)

    elif name == "donate":
        # Graduation cap for Zack's College Fund
        cap = QPolygonF([QPointF(12.0, 5.0), QPointF(20.5, 9.5), QPointF(12.0, 14.0), QPointF(3.5, 9.5)])
        painter.drawPolygon(cap)
        painter.drawLine(QPointF(6.5, 11.3), QPointF(6.5, 16.2))
        painter.drawLine(QPointF(17.5, 11.3), QPointF(17.5, 16.2))
        painter.drawArc(QRectF(6.5, 13.5, 11.0, 5.0), 180 * 16, 180 * 16)
        painter.drawLine(QPointF(19.5, 10.0), QPointF(19.5, 16.5))

    elif name == "close":
        painter.drawLine(QPointF(6.0, 6.0), QPointF(18.0, 18.0))
        painter.drawLine(QPointF(18.0, 6.0), QPointF(6.0, 18.0))

    elif name == "align_left":
        for y, x2 in ((6.0, 19.5), (10.0, 14.5), (14.0, 18.5), (18.0, 12.5)):
            painter.drawLine(QPointF(4.5, y), QPointF(x2, y))

    elif name == "align_center":
        for y, x1, x2 in ((6.0, 4.5, 19.5), (10.0, 7.0, 17.0), (14.0, 5.5, 18.5), (18.0, 8.0, 16.0)):
            painter.drawLine(QPointF(x1, y), QPointF(x2, y))

    elif name == "align_right":
        for y, x1 in ((6.0, 4.5), (10.0, 9.5), (14.0, 5.5), (18.0, 11.5)):
            painter.drawLine(QPointF(x1, y), QPointF(19.5, y))


def _folder_path() -> QPainterPath:
    p = QPainterPath()
    p.moveTo(4.0, 6.5)
    p.lineTo(10.0, 6.5)
    p.lineTo(12.0, 8.5)
    p.lineTo(20.0, 8.5)
    p.lineTo(20.0, 18.5)
    p.lineTo(4.0, 18.5)
    p.closeSubpath()
    return p


def make_tool_icon(name: str, color: str = "#F3F4F6", logical_size: int = 20, stroke_px: float = 1.4) -> QIcon:
    icon = QIcon()
    for dpr in (1.0, 1.25, 1.5, 2.0):
        px = max(1, round(logical_size * dpr))
        pix = QPixmap(px, px)
        pix.setDevicePixelRatio(float(dpr))
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        base_scale = logical_size / 24.0
        half = logical_size / 2.0
        painter.translate(half, half)
        painter.scale(base_scale, base_scale)
        painter.translate(-12.0, -12.0)
        _paint_icon(name, painter, QColor(color), stroke_w=stroke_px / base_scale)
        painter.end()
        icon.addPixmap(pix)
    return icon


def make_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64):
        pix = QPixmap(sz, sz)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Blue slate badge
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1D4ED8"))
        r = QRectF(1, 1, sz - 2, sz - 2)
        p.drawRoundedRect(r, sz * 0.22, sz * 0.22)
        # White callout box + red arrow inside
        scale = sz / 24.0
        p.scale(scale, scale)
        p.setPen(QPen(QColor("#FFFFFF"), 1.8))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(10.5, 4.5, 9.5, 7.0), 1.5, 1.5)
        p.setPen(QPen(QColor("#F87171"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(10.5, 8.0), QPointF(7.5, 8.0))
        p.drawLine(QPointF(7.5, 8.0), QPointF(4.8, 17.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F87171"))
        p.drawPolygon(build_arrowhead_polygon(QPointF(7.5, 8.0), QPointF(4.2, 19.2), 6.0))
        p.end()
        icon.addPixmap(pix)
    return icon
