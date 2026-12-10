from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.geometry import (
    build_arrowhead_polygon,
    build_revision_cloud_path,
    compute_callout_anchor_and_knee,
    compute_callout_anchor_for_manual_knee,
    rect_perimeter_anchor,
    shaft_end_for_arrow,
)
from snip_and_mark.canvas.items.base import (
    TEXT_PAD_X,
    TEXT_PAD_Y,
    BaseMarkupItem,
    HandleSpec,
    apply_rect_handle_drag,
    build_qfont,
    compute_tight_text_size,
    compute_wrapped_text_size,
    make_rect_handles,
    point_to_segment_distance,
    resize_text_box_with_wrap_guard,
)
from snip_and_mark.config.style import MarkupStyle, ToolType


@dataclass
class CalloutLeader:
    tip: QPointF
    knee: QPointF
    auto_knee: bool = True


class CalloutItem(BaseMarkupItem):
    tool_type = ToolType.CALLOUT

    def __init__(
        self,
        box_rect: QRectF,
        leaders: list[CalloutLeader],
        text: str = "",
        style: MarkupStyle | None = None,
        manual_width: bool = False,
    ) -> None:
        super().__init__(style)
        self.box_rect: QRectF = box_rect.normalized()
        self.leaders: list[CalloutLeader] = [
            CalloutLeader(QPointF(ld.tip), QPointF(ld.knee), bool(ld.auto_knee))
            for ld in leaders
        ] or [CalloutLeader(self.box_rect.topLeft() - QPointF(40, 20), self.box_rect.topLeft() - QPointF(20, 0), True)]
        self.text: str = text
        self.manual_width: bool = manual_width
        self._drag_base_rect: QRectF | None = None
        self._drag_base_handle: str | None = None
        self._sync_auto_knees()

    def _leader_anchor_and_knee(self, leader: CalloutLeader) -> tuple[QPointF, QPointF]:
        if leader.auto_knee:
            return compute_callout_anchor_and_knee(self.box_rect, leader.tip, shoulder_len=24.0)
        anchor = compute_callout_anchor_for_manual_knee(self.box_rect, leader.knee)
        return anchor, QPointF(leader.knee)

    def _sync_auto_knees(self) -> None:
        for ld in self.leaders:
            if ld.auto_knee:
                _, knee = compute_callout_anchor_and_knee(self.box_rect, ld.tip, shoulder_len=24.0)
                ld.knee = knee

    def add_leader(self, tip_pos: QPointF) -> None:
        self.prepareGeometryChange()
        _, knee = compute_callout_anchor_and_knee(self.box_rect, tip_pos, shoulder_len=24.0)
        self.leaders.append(CalloutLeader(QPointF(tip_pos), knee, True))
        self.update()

    def can_remove_leader(self) -> bool:
        return len(self.leaders) > 1

    def remove_leader(self, index: int = -1) -> bool:
        if len(self.leaders) <= 1:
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

    def _all_points_rect(self) -> QRectF:
        xs = [self.box_rect.left(), self.box_rect.right()]
        ys = [self.box_rect.top(), self.box_rect.bottom()]
        for ld in self.leaders:
            anchor, knee = self._leader_anchor_and_knee(ld)
            xs.extend([ld.tip.x(), knee.x(), anchor.x()])
            ys.extend([ld.tip.y(), knee.y(), anchor.y()])
        return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))

    def boundingRect(self) -> QRectF:
        pad = max(12.0, self.style.border_width + self.style.arrow_size + 8.0)
        return self._all_points_rect().adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = max(4.0, self.style.border_width * 0.5 + self.style.arrow_size * 0.6 + 2.0)
        return self._all_points_rect().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.box_rect)
        leader_path = QPainterPath()
        for ld in self.leaders:
            anchor, knee = self._leader_anchor_and_knee(ld)
            leader_path.moveTo(anchor)
            leader_path.lineTo(knee)
            leader_path.lineTo(ld.tip)
        stroker = QPainterPathStroker()
        stroker.setWidth(max(14.0, self.style.border_width + 10.0))
        path.addPath(stroker.createStroke(leader_path))
        return path

    def hit_test_region(self, scene_pos: QPointF) -> str:
        if self.box_rect.adjusted(-4.0, -4.0, 4.0, 4.0).contains(scene_pos):
            return "move_box"
        for ld in self.leaders:
            anchor, knee = self._leader_anchor_and_knee(ld)
            if (
                point_to_segment_distance(scene_pos, anchor, knee) <= 10.0
                or point_to_segment_distance(scene_pos, knee, ld.tip) <= 10.0
            ):
                return "move_all"
        return "move_all"

    def get_handles(self) -> list[HandleSpec]:
        handles = make_rect_handles(self.box_rect, prefix="box_")
        for idx, ld in enumerate(self.leaders):
            anchor, knee = self._leader_anchor_and_knee(ld)
            _ = anchor
            handles.append(
                HandleSpec(f"tip_{idx}", QPointF(ld.tip), "vertex", Qt.CursorShape.CrossCursor)
            )
            handles.append(
                HandleSpec(f"knee_{idx}", QPointF(knee), "knee", Qt.CursorShape.SizeAllCursor)
            )
        return handles

    def begin_geometry_edit(self) -> None:
        self._drag_base_rect = QRectF(self.box_rect)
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
        if handle_id.startswith("box_"):
            if self._drag_base_rect is not None:
                if self._drag_base_handle is None:
                    self._drag_base_handle = handle_id
                elif self._drag_base_handle != handle_id:
                    self._drag_base_rect = QRectF(self.box_rect)
                    self._drag_base_handle = handle_id
                base = self._drag_base_rect
            else:
                base = self.box_rect
            self.box_rect = resize_text_box_with_wrap_guard(
                base,
                handle_id,
                scene_pos,
                self.text,
                build_qfont(self.style),
                TEXT_PAD_X,
                TEXT_PAD_Y,
            )
            self.manual_width = True
            self._sync_auto_knees()
        elif handle_id.startswith("tip_"):
            idx = int(handle_id.split("_", 1)[1])
            if 0 <= idx < len(self.leaders):
                self.leaders[idx].tip = QPointF(scene_pos)
                self._sync_auto_knees()
        elif handle_id.startswith("knee_"):
            idx = int(handle_id.split("_", 1)[1])
            if 0 <= idx < len(self.leaders):
                self.leaders[idx].knee = QPointF(scene_pos)
                self.leaders[idx].auto_knee = False
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        delta = QPointF(dx, dy)
        if region == "move_box":
            self.box_rect.translate(dx, dy)
            self._sync_auto_knees()
        else:
            self.box_rect.translate(dx, dy)
            for ld in self.leaders:
                ld.tip += delta
                ld.knee += delta
        self.update()

    def auto_fit_text_box(self) -> None:
        self.prepareGeometryChange()
        font = build_qfont(self.style)
        if self.manual_width:
            sz = compute_wrapped_text_size(
                self.text,
                font,
                fixed_width=self.box_rect.width(),
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
                min_w=24.0,
                min_h=22.0,
            )
            self.box_rect.setWidth(max(self.box_rect.width(), sz.width()))
            self.box_rect.setHeight(max(self.box_rect.height(), sz.height()))
        else:
            sz = compute_wrapped_text_size(
                self.text,
                font,
                max_auto_width=max(280.0, float(self.style.font_size) * 10.0),
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
                min_w=max(96.0, self.box_rect.width()),
                min_h=24.0,
            )
            old_center_x = self.box_rect.center().x()
            new_w = max(96.0, sz.width())
            # Keep anchored edge stable if pointing left vs right
            if self.leaders and self.leaders[0].tip.x() > old_center_x:
                # Leader on right -> keep right edge fixed
                self.box_rect.setLeft(self.box_rect.right() - new_w)
            else:
                self.box_rect.setWidth(new_w)
            self.box_rect.setHeight(max(24.0, sz.height()))
        self._sync_auto_knees()
        self.update()

    def autosize_to_text(self) -> bool:
        sz = compute_tight_text_size(
            self.text,
            build_qfont(self.style),
            self.box_rect.width(),
            TEXT_PAD_X,
            TEXT_PAD_Y,
        )
        if self.leaders and self.leaders[0].tip.x() > self.box_rect.center().x():
            new_left = self.box_rect.right() - sz.width()
        else:
            new_left = self.box_rect.left()
        self.prepareGeometryChange()
        self.box_rect = QRectF(new_left, self.box_rect.top(), sz.width(), sz.height())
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
        self.auto_fit_text_box()

    def get_text_edit_scene_rect(self) -> QRectF:
        return QRectF(self.box_rect)

    def apply_style(self, style: MarkupStyle) -> None:
        super().apply_style(style)
        self.auto_fit_text_box()

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "box_rect": [
                self.box_rect.x(),
                self.box_rect.y(),
                self.box_rect.width(),
                self.box_rect.height(),
            ],
            "leaders": [
                {
                    "tip": [ld.tip.x(), ld.tip.y()],
                    "knee": [ld.knee.x(), ld.knee.y()],
                    "auto_knee": ld.auto_knee,
                }
                for ld in self.leaders
            ],
            "manual_width": self.manual_width,
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        x, y, w, h = state["box_rect"]
        self.box_rect = QRectF(x, y, w, h).normalized()
        self.leaders = [
            CalloutLeader(
                tip=QPointF(*ld["tip"]),
                knee=QPointF(*ld["knee"]),
                auto_knee=bool(ld.get("auto_knee", True)),
            )
            for ld in state["leaders"]
        ]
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

        box_path = QPainterPath()
        box_path.addRoundedRect(self.box_rect, 3.0, 3.0)
        self.paint_styled_path(painter, box_path)
        self.draw_wrapped_text(
            painter,
            self.box_rect,
            self.text,
            pad_x=TEXT_PAD_X,
            pad_y=TEXT_PAD_Y,
            placeholder="Comment...",
        )
        self.paint_selection_outline(painter, self.box_rect)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "text": self.text,
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CalloutItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        x, y, w, h = geom.get("box_rect", [100.0, 40.0, 180.0, 38.0])
        raw_leaders = geom.get("leaders", [])
        leaders = [
            CalloutLeader(
                tip=QPointF(*ld["tip"]),
                knee=QPointF(*ld["knee"]),
                auto_knee=bool(ld.get("auto_knee", True)),
            )
            for ld in raw_leaders
        ]
        item = cls(
            box_rect=QRectF(x, y, w, h),
            leaders=leaders,
            text=str(data.get("text", "")),
            style=style,
            manual_width=bool(geom.get("manual_width", False)),
        )
        item.setZValue(float(data.get("z", 0.0)))
        return item


class CloudPlusItem(BaseMarkupItem):
    tool_type = ToolType.CLOUD_PLUS

    def __init__(
        self,
        cloud_rect: QRectF,
        box_rect: QRectF,
        knee: QPointF | None = None,
        auto_knee: bool = True,
        text: str = "",
        style: MarkupStyle | None = None,
        manual_width: bool = False,
    ) -> None:
        super().__init__(style)
        self.cloud_rect: QRectF = cloud_rect.normalized()
        self.box_rect: QRectF = box_rect.normalized()
        self.auto_knee: bool = auto_knee
        self.knee: QPointF = QPointF(knee) if knee is not None else QPointF()
        self.text: str = text
        self.manual_width: bool = manual_width
        self._drag_base_rect: QRectF | None = None
        self._drag_base_handle: str | None = None
        if self.auto_knee or knee is None:
            self._sync_auto_knee()

    def _anchor_and_knee(self) -> tuple[QPointF, QPointF, QPointF]:
        cloud_center = self.cloud_rect.center()
        if self.auto_knee:
            box_anchor, knee = compute_callout_anchor_and_knee(
                self.box_rect, cloud_center, shoulder_len=24.0
            )
        else:
            knee = QPointF(self.knee)
            box_anchor = compute_callout_anchor_for_manual_knee(self.box_rect, knee)

        cloud_anchor = rect_perimeter_anchor(
            self.cloud_rect,
            knee,
            outward_offset=self.style.cloud_arc_size * 0.35,
        )
        return box_anchor, knee, cloud_anchor

    def _sync_auto_knee(self) -> None:
        _, knee = compute_callout_anchor_and_knee(
            self.box_rect, self.cloud_rect.center(), shoulder_len=24.0
        )
        self.knee = knee

    def _combined_bounds(self) -> QRectF:
        box_anchor, knee, cloud_anchor = self._anchor_and_knee()
        cloud_pad = self.style.cloud_arc_size * 0.7 + self.style.border_width
        c_ext = self.cloud_rect.adjusted(-cloud_pad, -cloud_pad, cloud_pad, cloud_pad)
        xs = [
            c_ext.left(),
            c_ext.right(),
            self.box_rect.left(),
            self.box_rect.right(),
            box_anchor.x(),
            knee.x(),
            cloud_anchor.x(),
        ]
        ys = [
            c_ext.top(),
            c_ext.bottom(),
            self.box_rect.top(),
            self.box_rect.bottom(),
            box_anchor.y(),
            knee.y(),
            cloud_anchor.y(),
        ]
        return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))

    def boundingRect(self) -> QRectF:
        pad = max(10.0, self.style.border_width + 8.0)
        return self._combined_bounds().adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = max(2.0, self.style.border_width * 0.5 + 2.0)
        return self._combined_bounds().adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.box_rect)
        cloud_path = build_revision_cloud_path(self.cloud_rect, self.style.cloud_arc_size)
        if self.style.show_fill:
            path.addPath(cloud_path)
        else:
            path.addPath(self.stroke_hit_path(cloud_path, min_width=14.0))

        box_anchor, knee, cloud_anchor = self._anchor_and_knee()
        leader_path = QPainterPath()
        leader_path.moveTo(box_anchor)
        leader_path.lineTo(knee)
        leader_path.lineTo(cloud_anchor)
        path.addPath(self.stroke_hit_path(leader_path, min_width=14.0))
        return path

    def hit_test_region(self, scene_pos: QPointF) -> str:
        if self.box_rect.adjusted(-4.0, -4.0, 4.0, 4.0).contains(scene_pos):
            return "move_box"
        cloud_pad = self.style.cloud_arc_size * 0.65 + 6.0
        if self.cloud_rect.adjusted(-cloud_pad, -cloud_pad, cloud_pad, cloud_pad).contains(scene_pos):
            return "move_cloud"
        return "move_all"

    def get_handles(self) -> list[HandleSpec]:
        handles = make_rect_handles(self.cloud_rect, prefix="cloud_")
        handles.extend(make_rect_handles(self.box_rect, prefix="box_"))
        _, knee, _ = self._anchor_and_knee()
        handles.append(
            HandleSpec("knee", QPointF(knee), "knee", Qt.CursorShape.SizeAllCursor)
        )
        return handles

    def begin_geometry_edit(self) -> None:
        self._drag_base_rect = QRectF(self.box_rect)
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
        if handle_id.startswith("cloud_"):
            self.cloud_rect = apply_rect_handle_drag(
                self.cloud_rect, handle_id, scene_pos, min_size=24.0
            )
            if self.auto_knee:
                self._sync_auto_knee()
        elif handle_id.startswith("box_"):
            if self._drag_base_rect is not None:
                if self._drag_base_handle is None:
                    self._drag_base_handle = handle_id
                elif self._drag_base_handle != handle_id:
                    self._drag_base_rect = QRectF(self.box_rect)
                    self._drag_base_handle = handle_id
                base = self._drag_base_rect
            else:
                base = self.box_rect
            self.box_rect = resize_text_box_with_wrap_guard(
                base,
                handle_id,
                scene_pos,
                self.text,
                build_qfont(self.style),
                TEXT_PAD_X,
                TEXT_PAD_Y,
            )
            self.manual_width = True
            if self.auto_knee:
                self._sync_auto_knee()
        elif handle_id == "knee":
            self.knee = QPointF(scene_pos)
            self.auto_knee = False
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        delta = QPointF(dx, dy)
        if region == "move_box":
            self.box_rect.translate(dx, dy)
            if self.auto_knee:
                self._sync_auto_knee()
        elif region == "move_cloud":
            self.cloud_rect.translate(dx, dy)
            if self.auto_knee:
                self._sync_auto_knee()
        else:
            self.cloud_rect.translate(dx, dy)
            self.box_rect.translate(dx, dy)
            self.knee += delta
        self.update()

    def auto_fit_text_box(self) -> None:
        self.prepareGeometryChange()
        font = build_qfont(self.style)
        if self.manual_width:
            sz = compute_wrapped_text_size(
                self.text,
                font,
                fixed_width=self.box_rect.width(),
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
                min_w=24.0,
                min_h=22.0,
            )
            self.box_rect.setWidth(max(self.box_rect.width(), sz.width()))
            self.box_rect.setHeight(max(self.box_rect.height(), sz.height()))
        else:
            sz = compute_wrapped_text_size(
                self.text,
                font,
                max_auto_width=max(280.0, float(self.style.font_size) * 10.0),
                pad_x=TEXT_PAD_X,
                pad_y=TEXT_PAD_Y,
                min_w=max(96.0, self.box_rect.width()),
                min_h=24.0,
            )
            new_w = max(96.0, sz.width())
            if self.cloud_rect.center().x() > self.box_rect.center().x():
                self.box_rect.setLeft(self.box_rect.right() - new_w)
            else:
                self.box_rect.setWidth(new_w)
            self.box_rect.setHeight(max(24.0, sz.height()))
        if self.auto_knee:
            self._sync_auto_knee()
        self.update()

    def autosize_to_text(self) -> bool:
        sz = compute_tight_text_size(
            self.text,
            build_qfont(self.style),
            self.box_rect.width(),
            TEXT_PAD_X,
            TEXT_PAD_Y,
        )
        if self.cloud_rect.center().x() > self.box_rect.center().x():
            new_left = self.box_rect.right() - sz.width()
        else:
            new_left = self.box_rect.left()
        self.prepareGeometryChange()
        self.box_rect = QRectF(new_left, self.box_rect.top(), sz.width(), sz.height())
        self.manual_width = True
        if self.auto_knee:
            self._sync_auto_knee()
        self.update()
        return True

    def supports_text(self) -> bool:
        return True

    def get_text(self) -> str:
        return self.text

    def set_text(self, text: str) -> None:
        self.text = text
        self.auto_fit_text_box()

    def get_text_edit_scene_rect(self) -> QRectF:
        return QRectF(self.box_rect)

    def apply_style(self, style: MarkupStyle) -> None:
        super().apply_style(style)
        self.auto_fit_text_box()

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "cloud_rect": [
                self.cloud_rect.x(),
                self.cloud_rect.y(),
                self.cloud_rect.width(),
                self.cloud_rect.height(),
            ],
            "box_rect": [
                self.box_rect.x(),
                self.box_rect.y(),
                self.box_rect.width(),
                self.box_rect.height(),
            ],
            "knee": [self.knee.x(), self.knee.y()],
            "auto_knee": self.auto_knee,
            "manual_width": self.manual_width,
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        cx, cy, cw, ch = state["cloud_rect"]
        bx, by, bw, bh = state["box_rect"]
        self.cloud_rect = QRectF(cx, cy, cw, ch).normalized()
        self.box_rect = QRectF(bx, by, bw, bh).normalized()
        self.knee = QPointF(*state["knee"])
        self.auto_knee = bool(state.get("auto_knee", True))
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
        # 1. Paint Cloud (supports fill + Multiply highlight fill + border)
        cloud_path = build_revision_cloud_path(self.cloud_rect, self.style.cloud_arc_size)
        self.paint_styled_path(painter, cloud_path)

        # 2. Paint Leader elbow connecting cloud perimeter to comment box
        box_anchor, knee, cloud_anchor = self._anchor_and_knee()
        painter.save()
        leader_col = self.style.border_color if self.style.show_border else self.style.text_color
        painter.setPen(self.make_pen(color_hex=leader_col))
        painter.drawLine(box_anchor, knee)
        painter.drawLine(knee, cloud_anchor)
        painter.restore()

        # 3. Paint readable comment box
        box_path = QPainterPath()
        box_path.addRoundedRect(self.box_rect, 3.0, 3.0)
        painter.save()
        if not self.style.show_fill or self.style.highlight_fill:
            box_fill = QColor("#FFFFFF")
            box_fill.setAlphaF(0.96)
        else:
            box_fill = QColor(self.style.fill_color)
            box_fill.setAlphaF(max(0.82, float(self.style.fill_opacity)))
        painter.fillPath(box_path, box_fill)
        if self.style.show_border and self.style.border_width > 0.0:
            painter.setPen(self.make_pen())
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(box_path)
        painter.restore()

        # 4. Paint wrapped text
        self.draw_wrapped_text(
            painter,
            self.box_rect,
            self.text,
            pad_x=TEXT_PAD_X,
            pad_y=TEXT_PAD_Y,
            placeholder="Comment...",
        )
        self.paint_selection_outline(painter, self.cloud_rect)
        self.paint_selection_outline(painter, self.box_rect)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "text": self.text,
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CloudPlusItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        cx, cy, cw, ch = geom.get("cloud_rect", [20.0, 20.0, 120.0, 80.0])
        bx, by, bw, bh = geom.get("box_rect", [180.0, 30.0, 180.0, 38.0])
        knee_raw = geom.get("knee")
        knee = QPointF(*knee_raw) if knee_raw else None
        item = cls(
            cloud_rect=QRectF(cx, cy, cw, ch),
            box_rect=QRectF(bx, by, bw, bh),
            knee=knee,
            auto_knee=bool(geom.get("auto_knee", True)),
            text=str(data.get("text", "")),
            style=style,
            manual_width=bool(geom.get("manual_width", False)),
        )
        item.setZValue(float(data.get("z", 0.0)))
        return item
