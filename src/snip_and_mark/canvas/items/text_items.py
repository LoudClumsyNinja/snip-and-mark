from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.items.base import (
    TEXT_PAD_X,
    TEXT_PAD_Y,
    BaseMarkupItem,
    HandleSpec,
    build_qfont,
    compute_tight_text_size,
    compute_wrapped_text_size,
    make_rect_handles,
    resize_text_box_with_wrap_guard,
)
from snip_and_mark.config.style import MarkupStyle, ToolType


class TextBoxItem(BaseMarkupItem):
    tool_type = ToolType.TEXTBOX

    def __init__(
        self,
        rect: QRectF,
        text: str = "",
        style: MarkupStyle | None = None,
        manual_width: bool = False,
    ) -> None:
        super().__init__(style)
        self.rect: QRectF = rect.normalized()
        self.text: str = text
        self.manual_width: bool = manual_width
        self._drag_base_rect: QRectF | None = None
        self._drag_base_handle: str | None = None

    def boundingRect(self) -> QRectF:
        pad = max(6.0, self.style.border_width * 0.6 + 4.0)
        return self.rect.adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = self.style.border_width * 0.5 + 1.0 if self.style.show_border else 0.0
        return self.rect.adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.rect)
        return path

    def get_handles(self) -> list[HandleSpec]:
        return make_rect_handles(self.rect)

    def begin_geometry_edit(self) -> None:
        self._drag_base_rect = QRectF(self.rect)
        self._drag_base_handle = None

    def end_geometry_edit(self) -> None:
        self._drag_base_rect = None
        self._drag_base_handle = None

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        self.prepareGeometryChange()
        if self._drag_base_rect is not None:
            if self._drag_base_handle is None:
                self._drag_base_handle = handle_id
            elif self._drag_base_handle != handle_id:
                self._drag_base_rect = QRectF(self.rect)
                self._drag_base_handle = handle_id
            base = self._drag_base_rect
        else:
            base = self.rect
        self.rect = resize_text_box_with_wrap_guard(
            base,
            handle_id,
            scene_pos,
            self.text,
            build_qfont(self.style),
            TEXT_PAD_X,
            TEXT_PAD_Y,
        )
        self.manual_width = True
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        self.rect.translate(dx, dy)
        self.update()

    def auto_fit_height(self) -> None:
        self.prepareGeometryChange()
        font = build_qfont(self.style)
        if self.manual_width:
            sz = compute_wrapped_text_size(
                self.text,
                font,
                fixed_width=self.rect.width(),
                min_w=24.0,
                min_h=22.0,
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
            )
            self.rect.setWidth(max(self.rect.width(), sz.width()))
            self.rect.setHeight(max(self.rect.height(), sz.height()))
        else:
            sz = compute_wrapped_text_size(
                self.text,
                font,
                max_auto_width=320.0,
                min_w=max(90.0, self.rect.width()),
                min_h=24.0,
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
            )
            self.rect.setWidth(max(self.rect.width(), sz.width()))
            self.rect.setHeight(max(24.0, sz.height()))
        self.update()

    def autosize_to_text(self) -> bool:
        sz = compute_tight_text_size(
            self.text,
            build_qfont(self.style),
            self.rect.width(),
            TEXT_PAD_X,
            TEXT_PAD_Y,
        )
        self.prepareGeometryChange()
        self.rect = QRectF(self.rect.left(), self.rect.top(), sz.width(), sz.height())
        self.manual_width = True
        self.update()
        return True

    def supports_text(self) -> bool:
        return True

    def get_text(self) -> str:
        return self.text

    def set_text(self, text: str) -> None:
        self.text = text
        self.auto_fit_height()

    def get_text_edit_scene_rect(self) -> QRectF:
        return QRectF(self.rect)

    def apply_style(self, style: MarkupStyle) -> None:
        super().apply_style(style)
        self.auto_fit_height()

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "rect": [self.rect.x(), self.rect.y(), self.rect.width(), self.rect.height()],
            "manual_width": self.manual_width,
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        x, y, w, h = state["rect"]
        self.rect = QRectF(x, y, w, h).normalized()
        self.manual_width = bool(state.get("manual_width", False))
        self._drag_base_rect = None
        self._drag_base_handle = None
        self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        path = QPainterPath()
        path.addRoundedRect(self.rect, 3.0, 3.0)
        self.paint_styled_path(painter, path)
        self.draw_wrapped_text(
            painter,
            self.rect,
            self.text,
            pad_x=TEXT_PAD_X,
            pad_y=TEXT_PAD_Y,
            placeholder="Text...",
        )
        self.paint_selection_outline(painter, self.rect)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "text": self.text,
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TextBoxItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        x, y, w, h = geom.get("rect", [0.0, 0.0, 160.0, 36.0])
        item = cls(
            QRectF(x, y, w, h),
            text=str(data.get("text", "")),
            style=style,
            manual_width=bool(geom.get("manual_width", False)),
        )
        item.setZValue(float(data.get("z", 0.0)))
        return item


class SequencePinItem(BaseMarkupItem):
    tool_type = ToolType.SEQUENCE

    def __init__(
        self,
        center: QPointF,
        label: str = "1",
        radius: float = 16.0,
        style: MarkupStyle | None = None,
    ) -> None:
        super().__init__(style)
        self.center = QPointF(center)
        self.label: str = str(label)
        self.radius: float = max(10.0, float(radius))

    def _circle_rect(self) -> QRectF:
        r = self.radius
        return QRectF(
            self.center.x() - r,
            self.center.y() - r,
            r * 2.0,
            r * 2.0,
        )

    def boundingRect(self) -> QRectF:
        pad = max(6.0, self.style.border_width + 4.0)
        return self._circle_rect().adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = max(2.0, self.style.border_width * 0.5 + 2.0)
        return self._circle_rect().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(self._circle_rect())
        return path

    def get_handles(self) -> list[HandleSpec]:
        r = self.radius
        return [
            HandleSpec("n", QPointF(self.center.x(), self.center.y() - r), "resize", Qt.CursorShape.SizeVerCursor),
            HandleSpec("e", QPointF(self.center.x() + r, self.center.y()), "resize", Qt.CursorShape.SizeHorCursor),
            HandleSpec("s", QPointF(self.center.x(), self.center.y() + r), "resize", Qt.CursorShape.SizeVerCursor),
            HandleSpec("w", QPointF(self.center.x() - r, self.center.y()), "resize", Qt.CursorShape.SizeHorCursor),
        ]

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        self.prepareGeometryChange()
        dist = math.hypot(scene_pos.x() - self.center.x(), scene_pos.y() - self.center.y())
        self.radius = max(10.0, min(80.0, dist))
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        self.center += QPointF(dx, dy)
        self.update()

    def supports_text(self) -> bool:
        return True

    def get_text(self) -> str:
        return self.label

    def set_text(self, text: str) -> None:
        self.prepareGeometryChange()
        self.label = text.strip() or "1"
        self.update()

    def get_text_edit_scene_rect(self) -> QRectF:
        r = max(self.radius, 18.0)
        return QRectF(self.center.x() - r, self.center.y() - r, r * 2.0, r * 2.0)

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "center": [self.center.x(), self.center.y()],
            "radius": self.radius,
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        self.center = QPointF(*state["center"])
        self.radius = max(10.0, float(state["radius"]))
        self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        rect = self._circle_rect()
        path = QPainterPath()
        path.addEllipse(rect)
        self.paint_styled_path(painter, path)

        if not self._is_editing_text:
            painter.save()
            font = build_qfont(self.style)
            # Scale font gently if radius grew beyond default
            scaled_pt = max(8, round(self.style.font_size * (self.radius / 16.0)))
            if len(self.label) >= 3:
                scaled_pt = max(7, round(scaled_pt * 0.8))
            font.setPointSize(scaled_pt)
            painter.setFont(font)
            painter.setPen(QColor(self.style.text_color))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.label)
            painter.restore()

        self.paint_selection_outline(painter, rect)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "text": self.label,
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SequencePinItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        center = QPointF(*geom.get("center", [20.0, 20.0]))
        radius = float(geom.get("radius", 16.0))
        item = cls(
            center=center,
            label=str(data.get("text", "1")),
            radius=radius,
            style=style,
        )
        item.setZValue(float(data.get("z", 0.0)))
        return item
