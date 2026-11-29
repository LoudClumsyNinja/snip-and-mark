from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.geometry import build_revision_cloud_path
from snip_and_mark.canvas.items.base import (
    BaseMarkupItem,
    HandleSpec,
    apply_rect_handle_drag,
    make_rect_handles,
)
from snip_and_mark.config.style import MarkupStyle, ToolType


class _BaseRectShapeItem(BaseMarkupItem):
    def __init__(self, rect: QRectF, style: MarkupStyle | None = None) -> None:
        super().__init__(style)
        self.rect: QRectF = rect.normalized()

    def _geometry_path(self) -> QPainterPath:
        raise NotImplementedError

    def _pad(self) -> float:
        return max(4.0, self.style.border_width * 0.6 + 4.0)

    def boundingRect(self) -> QRectF:
        p = self._pad()
        return self.rect.adjusted(-p, -p, p, p)

    def export_bounds(self) -> QRectF:
        pad = self.style.border_width * 0.5 + 1.0 if self.style.show_border else 0.0
        return self.rect.adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = self._geometry_path()
        if self.style.show_fill:
            return path
        return self.stroke_hit_path(path, min_width=14.0)

    def get_handles(self) -> list[HandleSpec]:
        return make_rect_handles(self.rect)

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        self.prepareGeometryChange()
        self.rect = apply_rect_handle_drag(self.rect, handle_id, scene_pos, min_size=12.0)
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        self.rect.translate(dx, dy)
        self.update()

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "rect": [self.rect.x(), self.rect.y(), self.rect.width(), self.rect.height()]
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        x, y, w, h = state["rect"]
        self.rect = QRectF(x, y, w, h).normalized()
        self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        self.paint_styled_path(painter, self._geometry_path())
        self.paint_selection_outline(painter, self.rect)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> _BaseRectShapeItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        x, y, w, h = geom.get("rect", [0.0, 0.0, 80.0, 60.0])
        item = cls(QRectF(x, y, w, h), style)
        item.setZValue(float(data.get("z", 0.0)))
        return item


class RectItem(_BaseRectShapeItem):
    tool_type = ToolType.RECT

    def _geometry_path(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.rect)
        return path


class EllipseItem(_BaseRectShapeItem):
    tool_type = ToolType.ELLIPSE

    def _geometry_path(self) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(self.rect)
        return path


class CloudItem(_BaseRectShapeItem):
    tool_type = ToolType.CLOUD

    def _geometry_path(self) -> QPainterPath:
        return build_revision_cloud_path(self.rect, self.style.cloud_arc_size)

    def _pad(self) -> float:
        return self.style.cloud_arc_size * 0.75 + self.style.border_width + 6.0

    def export_bounds(self) -> QRectF:
        border_pad = self.style.border_width * 0.5 + 1.0 if self.style.show_border else 0.0
        pad = self.style.cloud_arc_size * 0.58 + border_pad
        return self.rect.adjusted(-pad, -pad, pad, pad)
