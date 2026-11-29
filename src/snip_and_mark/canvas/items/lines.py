from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.geometry import (
    build_arrowhead_polygon,
    shaft_end_for_arrow,
    snap_point_to_angles,
)
from snip_and_mark.canvas.items.base import BaseMarkupItem, HandleSpec
from snip_and_mark.config.style import MarkupStyle, ToolType


class LineItem(BaseMarkupItem):
    tool_type = ToolType.LINE

    def __init__(
        self,
        p1: QPointF,
        p2: QPointF,
        style: MarkupStyle | None = None,
    ) -> None:
        super().__init__(style)
        self.p1 = QPointF(p1)
        self.p2 = QPointF(p2)

    def _draw_arrowhead(self) -> bool:
        return bool(self.style.arrow_end)

    def _draw_start_arrow(self) -> bool:
        return bool(self.style.arrow_start)

    def boundingRect(self) -> QRectF:
        pad = max(12.0, self.style.border_width + self.style.arrow_size + 6.0)
        return QRectF(self.p1, self.p2).normalized().adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = max(4.0, self.style.border_width * 0.5 + self.style.arrow_size * 0.6 + 2.0)
        return QRectF(self.p1, self.p2).normalized().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(self.p1)
        path.lineTo(self.p2)
        return self.stroke_hit_path(path, min_width=14.0)

    def get_handles(self) -> list[HandleSpec]:
        return [
            HandleSpec("p1", QPointF(self.p1), "vertex", Qt.CursorShape.CrossCursor),
            HandleSpec("p2", QPointF(self.p2), "vertex", Qt.CursorShape.CrossCursor),
        ]

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        self.prepareGeometryChange()
        target = QPointF(scene_pos)
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            origin = self.p2 if handle_id == "p1" else self.p1
            target = snap_point_to_angles(origin, target, 45.0)
        if handle_id == "p1":
            self.p1 = target
        elif handle_id == "p2":
            self.p2 = target
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        delta = QPointF(dx, dy)
        self.p1 += delta
        self.p2 += delta
        self.update()

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "p1": [self.p1.x(), self.p1.y()],
            "p2": [self.p2.x(), self.p2.y()],
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        self.p1 = QPointF(*state["p1"])
        self.p2 = QPointF(*state["p2"])
        self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        start = QPointF(self.p1)
        end = QPointF(self.p2)
        arrow_sz = max(6.0, self.style.arrow_size + self.style.border_width * 0.7)

        if self._draw_arrowhead():
            end = shaft_end_for_arrow(self.p1, self.p2, arrow_sz)
        if self._draw_start_arrow():
            start = shaft_end_for_arrow(self.p2, self.p1, arrow_sz)

        painter.save()
        pen = self.make_pen()
        painter.setPen(pen)
        painter.drawLine(start, end)

        fill_col = QColor(self.style.border_color)
        fill_col.setAlphaF(max(0.0, min(1.0, float(self.style.border_opacity))))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_col)

        if self._draw_arrowhead():
            poly = build_arrowhead_polygon(self.p1, self.p2, arrow_sz)
            if not poly.isEmpty():
                painter.drawPolygon(poly)
        if self._draw_start_arrow():
            poly = build_arrowhead_polygon(self.p2, self.p1, arrow_sz)
            if not poly.isEmpty():
                painter.drawPolygon(poly)
        painter.restore()

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LineItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        p1 = QPointF(*geom.get("p1", [0.0, 0.0]))
        p2 = QPointF(*geom.get("p2", [60.0, 0.0]))
        item = cls(p1, p2, style)
        item.setZValue(float(data.get("z", 0.0)))
        return item


class ArrowItem(LineItem):
    tool_type = ToolType.ARROW

    def _draw_arrowhead(self) -> bool:
        return True


class PolylineItem(BaseMarkupItem):
    tool_type = ToolType.POLYLINE

    def __init__(
        self,
        points: list[QPointF],
        style: MarkupStyle | None = None,
    ) -> None:
        super().__init__(style)
        self.points: list[QPointF] = [QPointF(p) for p in points]

    def _bounds_of_points(self) -> QRectF:
        if not self.points:
            return QRectF()
        xs = [p.x() for p in self.points]
        ys = [p.y() for p in self.points]
        return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))

    def boundingRect(self) -> QRectF:
        pad = max(12.0, self.style.border_width + self.style.arrow_size + 6.0)
        return self._bounds_of_points().adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = max(4.0, self.style.border_width * 0.5 + self.style.arrow_size * 0.6 + 2.0)
        return self._bounds_of_points().adjusted(-pad, -pad, pad, pad)

    def _raw_path(self) -> QPainterPath:
        path = QPainterPath()
        if not self.points:
            return path
        path.moveTo(self.points[0])
        for pt in self.points[1:]:
            path.lineTo(pt)
        return path

    def shape(self) -> QPainterPath:
        return self.stroke_hit_path(self._raw_path(), min_width=14.0)

    def get_handles(self) -> list[HandleSpec]:
        return [
            HandleSpec(f"pt_{i}", QPointF(pt), "vertex", Qt.CursorShape.CrossCursor)
            for i, pt in enumerate(self.points)
        ]

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        if not handle_id.startswith("pt_"):
            return
        idx = int(handle_id.split("_", 1)[1])
        if idx < 0 or idx >= len(self.points):
            return
        self.prepareGeometryChange()
        target = QPointF(scene_pos)
        if modifiers & Qt.KeyboardModifier.ShiftModifier and len(self.points) > 1:
            ref_idx = idx - 1 if idx > 0 else 1
            target = snap_point_to_angles(self.points[ref_idx], target, 45.0)
        self.points[idx] = target
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        delta = QPointF(dx, dy)
        self.points = [p + delta for p in self.points]
        self.update()

    def snapshot_geometry(self) -> dict[str, Any]:
        return {"points": [[p.x(), p.y()] for p in self.points]}

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        self.points = [QPointF(pt[0], pt[1]) for pt in state["points"]]
        self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        if len(self.points) < 2:
            return
        painter.save()
        painter.setPen(self.make_pen())

        draw_pts = [QPointF(p) for p in self.points]
        arrow_sz = max(6.0, self.style.arrow_size + self.style.border_width * 0.7)
        has_end_arrow = bool(self.style.arrow_end)
        if has_end_arrow and math.hypot(
            draw_pts[-1].x() - draw_pts[-2].x(),
            draw_pts[-1].y() - draw_pts[-2].y(),
        ) > 1e-4:
            draw_pts[-1] = shaft_end_for_arrow(self.points[-2], self.points[-1], arrow_sz)

        path = QPainterPath()
        path.moveTo(draw_pts[0])
        for pt in draw_pts[1:]:
            path.lineTo(pt)
        painter.drawPath(path)

        if has_end_arrow:
            poly = build_arrowhead_polygon(self.points[-2], self.points[-1], arrow_sz)
            if not poly.isEmpty():
                fill_col = QColor(self.style.border_color)
                fill_col.setAlphaF(max(0.0, min(1.0, float(self.style.border_opacity))))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill_col)
                painter.drawPolygon(poly)
        painter.restore()

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PolylineItem:
        style = MarkupStyle.from_dict(data.get("style"))
        raw_pts = data.get("geometry", {}).get("points", [[0.0, 0.0], [40.0, 0.0]])
        pts = [QPointF(p[0], p[1]) for p in raw_pts]
        item = cls(pts, style)
        item.setZValue(float(data.get("z", 0.0)))
        return item
