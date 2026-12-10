from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QTransform,
)
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.geometry import (
    build_arrowhead_polygon,
    compute_callout_anchor_and_knee,
    compute_callout_anchor_for_manual_knee,
    shaft_end_for_arrow,
)
from snip_and_mark.canvas.items.base import (
    TEXT_PAD_X,
    TEXT_PAD_Y,
    BaseMarkupItem,
    HandleSpec,
    build_qfont,
    compute_tight_text_size,
    compute_wrapped_text_size,
    make_rect_handles,
    point_to_segment_distance,
    resize_text_box_with_wrap_guard,
)
from snip_and_mark.canvas.items.callout import CalloutLeader
from snip_and_mark.config.style import MarkupStyle, ToolType


class TextBoxItem(BaseMarkupItem):
    tool_type = ToolType.TEXTBOX

    def __init__(
        self,
        rect: QRectF,
        text: str = "",
        style: MarkupStyle | None = None,
        manual_width: bool = False,
        angle: float = 0.0,
        leaders: list[CalloutLeader] | None = None,
    ) -> None:
        super().__init__(style)
        self.rect: QRectF = rect.normalized()
        self.text: str = text
        self.manual_width: bool = manual_width
        self.angle: float = self._normalize_angle(angle)
        self.leaders: list[CalloutLeader] = [
            CalloutLeader(QPointF(ld.tip), QPointF(ld.knee), bool(ld.auto_knee))
            for ld in (leaders or [])
        ]
        self._is_rotating: bool = False
        self._drag_base_rect: QRectF | None = None
        self._drag_base_handle: str | None = None
        self._drag_base_angle: float = self.angle
        self._sync_auto_knees()

    @staticmethod
    def _normalize_angle(angle: float) -> float:
        a = float(angle) % 360.0
        if a < 1e-6 or abs(a - 360.0) < 1e-6:
            return 0.0
        return a

    def _to_scene_transform(
        self,
        rect: QRectF | None = None,
        angle: float | None = None,
    ) -> QTransform:
        r = self.rect if rect is None else rect
        ang = self.angle if angle is None else angle
        t = QTransform()
        if abs(ang) >= 1e-6:
            c = r.center()
            t.translate(c.x(), c.y())
            t.rotate(ang)
            t.translate(-c.x(), -c.y())
        return t

    def _to_local_point(
        self,
        scene_pos: QPointF,
        rect: QRectF | None = None,
        angle: float | None = None,
    ) -> QPointF:
        inv, ok = self._to_scene_transform(rect=rect, angle=angle).inverted()
        return inv.map(scene_pos) if ok else QPointF(scene_pos)

    def _rotate_handle_pos(self) -> QPointF:
        return self._to_scene_transform().map(
            QPointF(self.rect.center().x(), self.rect.top() - 26.0)
        )

    def _leader_anchor_and_knee(self, leader: CalloutLeader) -> tuple[QPointF, QPointF]:
        t = self._to_scene_transform()
        if leader.auto_knee:
            local_tip = self._to_local_point(leader.tip)
            local_anchor, local_knee = compute_callout_anchor_and_knee(
                self.rect, local_tip, shoulder_len=24.0
            )
            return t.map(local_anchor), t.map(local_knee)
        local_knee = self._to_local_point(leader.knee)
        local_anchor = compute_callout_anchor_for_manual_knee(self.rect, local_knee)
        return t.map(local_anchor), QPointF(leader.knee)

    def _sync_auto_knees(self) -> None:
        if not self.leaders:
            return
        for ld in self.leaders:
            if ld.auto_knee:
                _, knee = self._leader_anchor_and_knee(ld)
                ld.knee = knee

    def add_leader(self, tip_pos: QPointF) -> None:
        self.prepareGeometryChange()
        ld = CalloutLeader(QPointF(tip_pos), QPointF(tip_pos), True)
        _, knee = self._leader_anchor_and_knee(ld)
        ld.knee = knee
        self.leaders.append(ld)
        self.update()

    def can_remove_leader(self) -> bool:
        return len(self.leaders) > 0

    def remove_leader(self, index: int = -1) -> bool:
        if not self.leaders:
            return False
        if index < -len(self.leaders) or index >= len(self.leaders):
            return False
        self.prepareGeometryChange()
        self.leaders.pop(index)
        self.update()
        return True

    def leader_index_at(self, scene_pos: QPointF, tolerance: float = 10.0) -> int | None:
        for idx, ld in enumerate(self.leaders):
            anchor, knee = self._leader_anchor_and_knee(ld)
            if (
                point_to_segment_distance(scene_pos, anchor, knee) <= tolerance
                or point_to_segment_distance(scene_pos, knee, ld.tip) <= tolerance
            ):
                return idx
        return None

    def _leaders_points_rect(self) -> QRectF | None:
        if not self.leaders:
            return None
        xs: list[float] = []
        ys: list[float] = []
        for ld in self.leaders:
            anchor, knee = self._leader_anchor_and_knee(ld)
            xs.extend([ld.tip.x(), knee.x(), anchor.x()])
            ys.extend([ld.tip.y(), knee.y(), anchor.y()])
        return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))

    def set_angle(self, angle_deg: float) -> None:
        self.prepareGeometryChange()
        self.angle = self._normalize_angle(angle_deg)
        self._sync_auto_knees()
        self.update()

    def boundingRect(self) -> QRectF:
        pad = max(6.0, self.style.border_width * 0.6 + 4.0)
        base_rect = self._to_scene_transform().mapRect(self.rect.adjusted(-pad, -pad, pad, pad))
        lrect = self._leaders_points_rect()
        if lrect is not None:
            lpad = max(12.0, self.style.border_width + self.style.arrow_size + 8.0)
            base_rect = base_rect.united(lrect.adjusted(-lpad, -lpad, lpad, lpad))
        if self.isSelected() or self._is_rotating:
            rh = self._rotate_handle_pos()
            base_rect = base_rect.united(QRectF(rh.x() - 36.0, rh.y() - 36.0, 104.0, 72.0))
        return base_rect

    def export_bounds(self) -> QRectF:
        pad = self.style.border_width * 0.5 + 1.0 if self.style.show_border else 0.0
        out = self._to_scene_transform().mapRect(self.rect.adjusted(-pad, -pad, pad, pad))
        lrect = self._leaders_points_rect()
        if lrect is not None:
            lpad = max(4.0, self.style.border_width * 0.5 + self.style.arrow_size * 0.6 + 2.0)
            out = out.united(lrect.adjusted(-lpad, -lpad, lpad, lpad))
        return out

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.rect)
        mapped = self._to_scene_transform().map(path)
        if self.leaders:
            leader_path = QPainterPath()
            for ld in self.leaders:
                anchor, knee = self._leader_anchor_and_knee(ld)
                leader_path.moveTo(anchor)
                leader_path.lineTo(knee)
                leader_path.lineTo(ld.tip)
            stroker = QPainterPathStroker()
            stroker.setWidth(max(14.0, self.style.border_width + 10.0))
            mapped.addPath(stroker.createStroke(leader_path))
        return mapped

    def hit_test_region(self, scene_pos: QPointF) -> str:
        if not self.leaders:
            return "move"
        local_pt = self._to_local_point(scene_pos)
        if self.rect.adjusted(-4.0, -4.0, 4.0, 4.0).contains(local_pt):
            return "move_box"
        return "move_all"

    def get_handles(self) -> list[HandleSpec]:
        t = self._to_scene_transform()
        handles = [
            HandleSpec(s.id, t.map(s.scene_pos), s.kind, s.cursor)
            for s in make_rect_handles(self.rect)
        ]
        handles.append(
            HandleSpec(
                "rotate",
                self._rotate_handle_pos(),
                "rotate",
                Qt.CursorShape.OpenHandCursor,
            )
        )
        for idx, ld in enumerate(self.leaders):
            _, knee = self._leader_anchor_and_knee(ld)
            handles.append(
                HandleSpec(f"tip_{idx}", QPointF(ld.tip), "vertex", Qt.CursorShape.CrossCursor)
            )
            handles.append(
                HandleSpec(f"knee_{idx}", QPointF(knee), "knee", Qt.CursorShape.SizeAllCursor)
            )
        return handles

    def begin_geometry_edit(self) -> None:
        self._drag_base_rect = QRectF(self.rect)
        self._drag_base_handle = None
        self._drag_base_angle = self.angle

    def end_geometry_edit(self) -> None:
        self.prepareGeometryChange()
        self._is_rotating = False
        self._drag_base_rect = None
        self._drag_base_handle = None
        self.update()

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        self.prepareGeometryChange()
        if handle_id.startswith("tip_"):
            idx = int(handle_id.split("_", 1)[1])
            if 0 <= idx < len(self.leaders):
                self.leaders[idx].tip = QPointF(scene_pos)
                self._sync_auto_knees()
            self.update()
            return
        if handle_id.startswith("knee_"):
            idx = int(handle_id.split("_", 1)[1])
            if 0 <= idx < len(self.leaders):
                self.leaders[idx].knee = QPointF(scene_pos)
                self.leaders[idx].auto_knee = False
            self.update()
            return
        if handle_id == "rotate":
            self._is_rotating = True
            c = self.rect.center()
            raw_deg = math.degrees(math.atan2(scene_pos.y() - c.y(), scene_pos.x() - c.x())) + 90.0
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                raw_deg = round(raw_deg / 15.0) * 15.0
            self.angle = self._normalize_angle(raw_deg)
            self._sync_auto_knees()
            self.update()
            return

        if self._drag_base_rect is not None:
            if self._drag_base_handle is None:
                self._drag_base_handle = handle_id
            elif self._drag_base_handle != handle_id:
                self._drag_base_rect = QRectF(self.rect)
                self._drag_base_handle = handle_id
            base = self._drag_base_rect
        else:
            base = self.rect
        local_pos = self._to_local_point(scene_pos, rect=base, angle=self.angle)
        new_local = resize_text_box_with_wrap_guard(
            base,
            handle_id,
            local_pos,
            self.text,
            build_qfont(self.style),
            TEXT_PAD_X,
            TEXT_PAD_Y,
        )
        if abs(self.angle) >= 1e-6:
            target_center = self._to_scene_transform(rect=base, angle=self.angle).map(
                new_local.center()
            )
            new_local.moveCenter(target_center)
        self.rect = new_local
        self.manual_width = True
        self._sync_auto_knees()
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        self.rect.translate(dx, dy)
        if self.leaders:
            if region == "move_box":
                self._sync_auto_knees()
            else:
                delta = QPointF(dx, dy)
                for ld in self.leaders:
                    ld.tip += delta
                    ld.knee += delta
        self.update()

    def auto_fit_height(self) -> None:
        self.prepareGeometryChange()
        old_center = self.rect.center()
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
                max_auto_width=max(320.0, float(self.style.font_size) * 10.0),
                min_w=max(90.0, self.rect.width()),
                min_h=24.0,
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
            )
            self.rect.setWidth(max(self.rect.width(), sz.width()))
            self.rect.setHeight(max(24.0, sz.height()))
        if abs(self.angle) >= 1e-6:
            self.rect.moveCenter(old_center)
        self._sync_auto_knees()
        self.update()

    def autosize_to_text(self) -> bool:
        old_center = self.rect.center()
        sz = compute_tight_text_size(
            self.text,
            build_qfont(self.style),
            self.rect.width(),
            TEXT_PAD_X,
            TEXT_PAD_Y,
        )
        self.prepareGeometryChange()
        self.rect = QRectF(self.rect.left(), self.rect.top(), sz.width(), sz.height())
        if abs(self.angle) >= 1e-6:
            self.rect.moveCenter(old_center)
        self.manual_width = True
        self._sync_auto_knees()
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
            "angle": float(self.angle),
            "leaders": [
                {
                    "tip": [ld.tip.x(), ld.tip.y()],
                    "knee": [ld.knee.x(), ld.knee.y()],
                    "auto_knee": ld.auto_knee,
                }
                for ld in self.leaders
            ],
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        x, y, w, h = state["rect"]
        self.rect = QRectF(x, y, w, h).normalized()
        self.manual_width = bool(state.get("manual_width", False))
        self.angle = self._normalize_angle(state.get("angle", 0.0))
        self.leaders = [
            CalloutLeader(
                tip=QPointF(*ld["tip"]),
                knee=QPointF(*ld["knee"]),
                auto_knee=bool(ld.get("auto_knee", True)),
            )
            for ld in state.get("leaders", [])
        ]
        self._is_rotating = False
        self._drag_base_rect = None
        self._drag_base_handle = None
        self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        sc = self.scene()
        is_exporting = bool(getattr(sc, "is_exporting", False)) if sc else False
        apply_rot = abs(self.angle) >= 1e-6 and not self._is_editing_text

        if self.leaders:
            arrow_sz = max(6.0, self.style.arrow_size + self.style.border_width * 0.6)
            leader_col = QColor(
                self.style.border_color if self.style.show_border else self.style.text_color
            )
            leader_col.setAlphaF(max(0.0, min(1.0, float(self.style.border_opacity))))
            leader_width = self.style.border_width if self.style.show_border else 2.0

            for ld in self.leaders:
                anchor, knee = self._leader_anchor_and_knee(ld)
                end_pt = shaft_end_for_arrow(knee, ld.tip, arrow_sz)
                painter.save()
                pen = self.make_pen(
                    color_hex=leader_col.name(),
                    width=leader_width,
                )
                painter.setPen(pen)
                painter.drawLine(anchor, knee)
                painter.drawLine(knee, end_pt)

                poly = build_arrowhead_polygon(knee, ld.tip, arrow_sz)
                if not poly.isEmpty():
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(leader_col)
                    painter.drawPolygon(poly)
                painter.restore()

        painter.save()
        if apply_rot:
            c = self.rect.center()
            painter.translate(c.x(), c.y())
            painter.rotate(self.angle)
            painter.translate(-c.x(), -c.y())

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
        painter.restore()

        if self.isSelected() and not is_exporting and not self._is_editing_text:
            top_mid = self._to_scene_transform().map(QPointF(self.rect.center().x(), self.rect.top()))
            rh = self._rotate_handle_pos()
            painter.save()
            stem_pen = QPen(QColor("#0EA5E9"), 1.25)
            stem_pen.setCosmetic(True)
            painter.setPen(stem_pen)
            painter.drawLine(top_mid, rh)
            painter.restore()

        if self._is_rotating and not is_exporting:
            rh = self._rotate_handle_pos()
            disp = round(self.angle)
            if disp > 180:
                disp -= 360
            label = f"{disp}°"
            painter.save()
            font = QFont("Segoe UI", 8)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            bw = max(32.0, fm.horizontalAdvance(label) + 12.0)
            bh = fm.height() + 6.0
            badge = QRectF(rh.x() + 12.0, rh.y() - bh - 4.0, bw, bh)
            painter.setPen(QPen(QColor("#0EA5E9"), 1.0))
            painter.setBrush(QColor(17, 24, 39, 230))
            painter.drawRoundedRect(badge, 4.0, 4.0)
            painter.setPen(QColor("#F9FAFB"))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)
            painter.restore()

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
        leaders = [
            CalloutLeader(
                tip=QPointF(*ld["tip"]),
                knee=QPointF(*ld["knee"]),
                auto_knee=bool(ld.get("auto_knee", True)),
            )
            for ld in geom.get("leaders", [])
        ]
        item = cls(
            QRectF(x, y, w, h),
            text=str(data.get("text", "")),
            style=style,
            manual_width=bool(geom.get("manual_width", False)),
            angle=float(geom.get("angle", 0.0)),
            leaders=leaders,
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
