from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.geometry import smooth_polyline_path
from snip_and_mark.canvas.items.base import (
    BaseMarkupItem,
    HandleSpec,
    apply_rect_handle_drag,
    make_rect_handles,
)
from snip_and_mark.config.style import MarkupStyle, ToolType


class _BaseFreehandItem(BaseMarkupItem):
    def __init__(
        self,
        points: list[QPointF],
        style: MarkupStyle | None = None,
    ) -> None:
        super().__init__(style)
        self.points: list[QPointF] = [QPointF(p) for p in points]
        self._drag_orig_bounds: QRectF | None = None
        self._drag_orig_points: list[QPointF] | None = None

    def _raw_bounds(self, pts: list[QPointF] | None = None) -> QRectF:
        source = pts if pts is not None else self.points
        if not source:
            return QRectF(0.0, 0.0, 1.0, 1.0)
        xs = [p.x() for p in source]
        ys = [p.y() for p in source]
        rect = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
        # Ensure non-zero rect for straight horizontal/vertical strokes so handles work cleanly
        if rect.width() < 2.0:
            cx = rect.center().x()
            rect.setLeft(cx - 1.0)
            rect.setRight(cx + 1.0)
        if rect.height() < 2.0:
            cy = rect.center().y()
            rect.setTop(cy - 1.0)
            rect.setBottom(cy + 1.0)
        return rect

    def boundingRect(self) -> QRectF:
        pad = max(8.0, self.style.border_width * 0.75 + 6.0)
        return self._raw_bounds().adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = max(2.0, self.style.border_width * 0.55 + 2.0)
        return self._raw_bounds().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = smooth_polyline_path(self.points)
        return self.stroke_hit_path(path, min_width=max(14.0, self.style.border_width + 8.0))

    def get_handles(self) -> list[HandleSpec]:
        return make_rect_handles(self._raw_bounds())

    def begin_geometry_edit(self) -> None:
        self._drag_orig_bounds = self._raw_bounds()
        self._drag_orig_points = [QPointF(p) for p in self.points]

    def end_geometry_edit(self) -> None:
        self._drag_orig_bounds = None
        self._drag_orig_points = None

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        orig_rect = self._drag_orig_bounds or self._raw_bounds()
        orig_pts = self._drag_orig_points or self.points
        if not orig_pts:
            return
        new_rect = apply_rect_handle_drag(orig_rect, handle_id, scene_pos, min_size=10.0)
        ow = max(1e-6, orig_rect.width())
        oh = max(1e-6, orig_rect.height())

        self.prepareGeometryChange()
        scaled: list[QPointF] = []
        for pt in orig_pts:
            rx = (pt.x() - orig_rect.left()) / ow
            ry = (pt.y() - orig_rect.top()) / oh
            scaled.append(
                QPointF(
                    new_rect.left() + rx * new_rect.width(),
                    new_rect.top() + ry * new_rect.height(),
                )
            )
        self.points = scaled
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
        self.points = [QPointF(p[0], p[1]) for p in state["points"]]
        self.update()

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> _BaseFreehandItem:
        style = MarkupStyle.from_dict(data.get("style"))
        raw_pts = data.get("geometry", {}).get("points", [[0.0, 0.0], [20.0, 20.0]])
        pts = [QPointF(p[0], p[1]) for p in raw_pts]
        item = cls(pts, style)
        item.setZValue(float(data.get("z", 0.0)))
        return item


class PenItem(_BaseFreehandItem):
    tool_type = ToolType.PEN

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        if not self.points:
            return
        painter.save()
        painter.setPen(self.make_pen())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(smooth_polyline_path(self.points))
        painter.restore()
        self.paint_selection_outline(painter, self._raw_bounds())


class HighlighterItem(_BaseFreehandItem):
    tool_type = ToolType.HIGHLIGHTER

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        if not self.points:
            return
        painter.save()
        if self.style.highlight_fill:
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_Multiply
            )
        painter.setPen(self.make_pen(style_str="solid"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(smooth_polyline_path(self.points))
        painter.restore()
        self.paint_selection_outline(painter, self._raw_bounds())
