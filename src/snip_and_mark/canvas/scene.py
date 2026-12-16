from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QStyleOptionGraphicsItem,
    QWidget,
)

from snip_and_mark.canvas.commands import (
    AddItemCommand,
    ModifyGeometryCommand,
    ModifyStyleCommand,
    RemoveItemsCommand,
    ReorderZCommand,
)
from snip_and_mark.canvas.geometry import compute_export_rect, snap_point_to_angles
from snip_and_mark.canvas.items import (
    ArrowItem,
    BaseMarkupItem,
    BlurItem,
    CalloutItem,
    CalloutLeader,
    CloudItem,
    CloudPlusItem,
    EllipseItem,
    HandleSpec,
    HighlighterItem,
    LineItem,
    PenItem,
    PolylineItem,
    RectItem,
    SequencePinItem,
    TextBoxItem,
    deserialize_item,
)
from snip_and_mark.config.style import BUILTIN_TOOL_DEFAULTS, MarkupStyle, ToolType


class HandleGripItem(QGraphicsItem):
    """Screen-space constant-size manipulation handle for selected markups."""

    def __init__(self, owner: BaseMarkupItem, spec: HandleSpec) -> None:
        super().__init__()
        self.owner = owner
        self.spec = spec
        self.setPos(spec.scene_pos)
        self.setZValue(10000.0)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setCursor(spec.cursor)

    def boundingRect(self) -> QRectF:
        return QRectF(-6.5, -6.5, 13.0, 13.0)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.spec.kind in ("vertex", "knee"):
            fill = QColor("#F59E0B") if self.spec.kind == "vertex" else QColor("#06B6D4")
            border = QColor("#FFFFFF")
            diamond = QPolygonF(
                [
                    QPointF(0.0, -5.0),
                    QPointF(5.0, 0.0),
                    QPointF(0.0, 5.0),
                    QPointF(-5.0, 0.0),
                ]
            )
            painter.setPen(QPen(border, 1.5))
            painter.setBrush(fill)
            painter.drawPolygon(diamond)
        elif self.spec.kind == "rotate":
            painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
            painter.setBrush(QColor("#0EA5E9"))
            painter.drawEllipse(QRectF(-5.5, -5.5, 11.0, 11.0))
            painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(QRectF(-2.8, -2.8, 5.6, 5.6), 45 * 16, 225 * 16)
        else:
            painter.setPen(QPen(QColor("#3B82F6"), 1.6))
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawRect(QRectF(-4.2, -4.2, 8.4, 8.4))
        painter.restore()


TOOL_HINTS: dict[ToolType, str] = {
    ToolType.SELECT: "Click to select, drag to move (Shift locks straight), Ctrl+drag to duplicate, F2 to edit text, Alt+Z to fit box.",
    ToolType.CALLOUT: "Click or drag from target point to place Callout arrow and comment box.",
    ToolType.CLOUD: "Drag to draw a Revision Cloud. Toggle Fill + Highlight in the bar above.",
    ToolType.CLOUD_PLUS: "Step 1: Drag to draw Revision Cloud. Step 2: Move and click to place comment box.",
    ToolType.ARROW: "Drag to draw an Arrow (hold Shift to snap 45°).",
    ToolType.LINE: "Drag to draw a Line (hold Shift to snap 45°).",
    ToolType.POLYLINE: "Click to place vertices, Double-click or Right-click to finish (Shift snaps 45°, Esc cancels).",
    ToolType.RECT: "Drag to draw Rectangle (Shift for square). Uncheck Border + check Fill & Highlight for highlight box.",
    ToolType.ELLIPSE: "Drag to draw Ellipse (Shift for circle).",
    ToolType.HIGHLIGHTER: "Drag to highlight text cleanly (hold Shift for straight line).",
    ToolType.PEN: "Drag to draw freehand ink.",
    ToolType.TEXTBOX: "Click or drag to place an editable Text Box.",
    ToolType.SEQUENCE: "Click to stamp auto-numbered sequence pins (1, 2, 3...).",
    ToolType.BLUR: "Drag to pixelate, Gaussian-blur, or redact sensitive regions.",
}


class MarkupScene(QGraphicsScene):
    tool_changed = Signal(object)
    selection_changed_items = Signal(list)
    request_text_edit = Signal(object)
    export_bounds_changed = Signal(QRectF, bool)
    status_hint = Signal(str)
    sequence_number_changed = Signal(int)
    document_modified = Signal()

    def __init__(
        self,
        base_image: QImage | None = None,
        parent=None,
        overlay_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.overlay_mode: bool = overlay_mode
        self.crop_rect: QRectF | None = None
        self.workspace_padding: float = 600.0
        self.overflow_bg: str = "white"
        self.undo_stack = QUndoStack(self)
        self.active_tool: ToolType = ToolType.CALLOUT
        self.active_styles: dict[ToolType, MarkupStyle] = {
            t: s.clone() for t, s in BUILTIN_TOOL_DEFAULTS.items()
        }
        self.next_sequence_number: int = 1
        self.is_exporting: bool = False

        self.base_image: QImage = QImage()
        self.base_pixmap_item = QGraphicsPixmapItem()
        self.base_pixmap_item.setZValue(-1000.0)
        self.base_pixmap_item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.addItem(self.base_pixmap_item)

        self._handle_grips: list[HandleGripItem] = []
        self._marquee_item: QGraphicsRectItem | None = None

        # Interaction / drawing state
        self._drag_mode: str | None = None
        self._active_grip: HandleGripItem | None = None
        self._drag_item: BaseMarkupItem | None = None
        self._drag_region: str = "move"
        self._drag_start_pos: QPointF = QPointF()
        self._drag_last_pos: QPointF = QPointF()
        self._drag_orig_snapshots: list[tuple[BaseMarkupItem, dict[str, Any]]] = []
        self._drag_cloned_items: list[BaseMarkupItem] = []
        self._drag_applied_offset: QPointF = QPointF()
        self._drag_clone_sources: list[BaseMarkupItem] = []
        self._drag_clone_base_snapshots: list[tuple[BaseMarkupItem, dict[str, Any]]] = []
        self._drag_press_mods: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier
        self._drag_hit_was_selected: bool = False

        self._preview_item: BaseMarkupItem | None = None
        self._pending_phase: str | None = None
        self._leader_edit_item: CalloutItem | TextBoxItem | None = None
        self._leader_edit_old_geom: dict[str, Any] | None = None
        self._draw_start_pos: QPointF = QPointF()
        self._poly_points: list[QPointF] = []

        self.selectionChanged.connect(self._on_qt_selection_changed)

        if base_image is not None and not base_image.isNull():
            self.set_base_image(base_image)
        else:
            blank = QImage(900, 560, QImage.Format.Format_ARGB32_Premultiplied)
            blank.fill(QColor("#FFFFFF"))
            self.set_base_image(blank)

    # ------------------------------------------------------------------
    # Base Image & Workspace
    # ------------------------------------------------------------------
    def set_base_image(self, image: QImage, clear_markups: bool = True) -> None:
        self._cancel_active_operation()
        if clear_markups:
            for item in list(self.markup_items()):
                self.removeItem(item)
            self.undo_stack.clear()
            self.next_sequence_number = 1
            self.sequence_number_changed.emit(self.next_sequence_number)

        self.base_image = image.copy()
        self.base_image.setDevicePixelRatio(1.0)
        self.base_pixmap_item.setPixmap(QPixmap.fromImage(self.base_image))
        self.base_pixmap_item.setPos(0.0, 0.0)

        for item in self.markup_items():
            if isinstance(item, BlurItem):
                item.invalidate_cache()
                item.update()

        self._update_scene_rect()
        self.refresh_handles()
        self._emit_export_bounds()

    def base_rect(self) -> QRectF:
        if self.crop_rect is not None and not self.crop_rect.isEmpty():
            return QRectF(self.crop_rect)
        return QRectF(0.0, 0.0, float(self.base_image.width()), float(self.base_image.height()))

    def set_crop_rect(self, rect: QRectF | None) -> None:
        self.crop_rect = QRectF(rect).normalized() if rect is not None else None
        self._emit_export_bounds()
        self.update()

    def _update_scene_rect(self) -> None:
        if self.overlay_mode:
            return
        base = self.base_rect()
        items_rect = self.items_export_bounds()
        union = base.united(items_rect) if items_rect is not None else base
        pad = self.workspace_padding
        self.setSceneRect(union.adjusted(-pad, -pad, pad, pad))

    def items_export_bounds(self) -> QRectF | None:
        items = self.markup_items()
        if not items:
            return None
        rect = items[0].export_bounds()
        for it in items[1:]:
            rect = rect.united(it.export_bounds())
        return rect

    def current_export_rect(self) -> tuple[QRectF, bool]:
        base = self.base_rect()
        items_rect = self.items_export_bounds()
        exp = compute_export_rect(base, items_rect, overflow_padding=16.0)
        expanded = exp != base
        return exp, expanded

    def _emit_export_bounds(self) -> None:
        exp, expanded = self.current_export_rect()
        self.export_bounds_changed.emit(exp, expanded)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        if self.is_exporting or self.overlay_mode:
            return
        painter.save()
        painter.fillRect(rect, QColor("#181A1F"))

        base = self.base_rect()
        # Subtle drop shadow behind the screenshot
        shadow = base.translated(4.0, 6.0)
        painter.fillRect(shadow, QColor(0, 0, 0, 95))

        # Checkerboard hint if base has alpha or transparent overflow
        painter.fillRect(base, QColor("#FFFFFF"))
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        if self.is_exporting:
            return
        exp, expanded = self.current_export_rect()
        painter.save()
        # Hairline frame around base screenshot
        frame_pen = QPen(QColor("#343944"), 1.0)
        frame_pen.setCosmetic(True)
        painter.setPen(frame_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.base_rect())

        # Show dashed export expansion boundary when markups extend past base image
        if expanded:
            exp_pen = QPen(QColor("#38BDF8"), 1.5, Qt.PenStyle.DashLine)
            exp_pen.setCosmetic(True)
            painter.setPen(exp_pen)
            painter.drawRect(exp)
        painter.restore()

    # ------------------------------------------------------------------
    # Item & Tool Management
    # ------------------------------------------------------------------
    def markup_items(self) -> list[BaseMarkupItem]:
        items = [it for it in self.items() if isinstance(it, BaseMarkupItem)]
        items.sort(key=lambda it: it.zValue())
        return items

    def selected_markup_items(self) -> list[BaseMarkupItem]:
        return [it for it in self.selectedItems() if isinstance(it, BaseMarkupItem)]

    def next_z_value(self) -> float:
        return max((it.zValue() for it in self.markup_items()), default=0.0) + 1.0

    def set_active_tool(self, tool: ToolType) -> None:
        if self._pending_phase is not None or self._preview_item is not None:
            self._cancel_active_operation()
        if self.active_tool != tool:
            self.active_tool = tool
            self.tool_changed.emit(tool)
        self.refresh_handles()
        self.status_hint.emit(TOOL_HINTS.get(tool, ""))

    def get_active_style(self, tool: ToolType | None = None) -> MarkupStyle:
        t = tool or self.active_tool
        st = self.active_styles.get(t)
        if st is None:
            st = BUILTIN_TOOL_DEFAULTS.get(t, MarkupStyle()).clone()
            self.active_styles[t] = st
        return st.clone()

    def set_tool_style(self, tool: ToolType, style: MarkupStyle) -> None:
        self.active_styles[tool] = style.clone()

    def apply_style_to_selection_or_active(self, new_style: MarkupStyle) -> None:
        selected = self.selected_markup_items()
        if selected:
            changes = []
            for it in selected:
                self.active_styles[it.tool_type] = new_style.clone()
                changes.append((it, it.style.clone(), new_style.clone()))
            self.undo_stack.push(ModifyStyleCommand(self, changes))
        elif self.active_tool != ToolType.SELECT:
            self.active_styles[self.active_tool] = new_style.clone()

    def set_next_sequence_number(self, value: int) -> None:
        self.next_sequence_number = max(1, int(value))
        self.sequence_number_changed.emit(self.next_sequence_number)

    def _on_qt_selection_changed(self) -> None:
        selected = self.selected_markup_items()
        self.refresh_handles()
        self.selection_changed_items.emit(selected)

    def refresh_handles(self) -> None:
        for g in self._handle_grips:
            if g.scene() is self:
                self.removeItem(g)
        self._handle_grips.clear()

        selected = self.selected_markup_items()
        if len(selected) == 1 and not self.is_exporting:
            owner = selected[0]
            for spec in owner.get_handles():
                grip = HandleGripItem(owner, spec)
                self.addItem(grip)
                self._handle_grips.append(grip)

    def on_scene_mutated(self) -> None:
        self._update_scene_rect()
        self.refresh_handles()
        self._emit_export_bounds()
        self.document_modified.emit()
        self.update()

    # ------------------------------------------------------------------
    # Actions (Delete, Duplicate, Z-order)
    # ------------------------------------------------------------------
    def delete_selected(self) -> None:
        selected = self.selected_markup_items()
        if not selected:
            return
        self.undo_stack.push(RemoveItemsCommand(self, selected))

    def duplicate_selected(self, offset: QPointF = QPointF(20.0, 20.0)) -> list[BaseMarkupItem]:
        selected = self.selected_markup_items()
        if not selected:
            return []
        clones: list[BaseMarkupItem] = []
        base_z = self.next_z_value()
        self.undo_stack.beginMacro("Duplicate Markup")
        for idx, item in enumerate(selected):
            clone = deserialize_item(item.to_dict())
            clone.translate_all(offset.x(), offset.y(), region="move")
            clone.setZValue(base_z + idx)
            self.undo_stack.push(AddItemCommand(self, clone, "Duplicate Markup"))
            clones.append(clone)
        self.undo_stack.endMacro()

        self.clearSelection()
        for clone in clones:
            clone.setSelected(True)
        self.on_scene_mutated()
        return clones

    def bring_to_front(self, item: BaseMarkupItem) -> None:
        new_z = self.next_z_value()
        if new_z > item.zValue():
            self.undo_stack.push(ReorderZCommand(self, item, item.zValue(), new_z, "Bring to Front"))

    def send_to_back(self, item: BaseMarkupItem) -> None:
        min_z = min((it.zValue() for it in self.markup_items()), default=0.0)
        new_z = max(-900.0, min_z - 1.0)
        if new_z < item.zValue():
            self.undo_stack.push(ReorderZCommand(self, item, item.zValue(), new_z, "Send to Back"))

    def nudge_selected(self, dx: float, dy: float) -> None:
        selected = self.selected_markup_items()
        if not selected:
            return
        snapshots = []
        for it in selected:
            old_g = it.snapshot_geometry()
            it.translate_all(dx, dy, region="move")
            new_g = it.snapshot_geometry()
            snapshots.append((it, old_g, new_g))
        self.undo_stack.push(ModifyGeometryCommand(self, snapshots, "Nudge Markup"))

    # ------------------------------------------------------------------
    # Mouse & Drawing Interaction
    # ------------------------------------------------------------------
    def _top_handle_at(self, pos: QPointF) -> HandleGripItem | None:
        for it in self.items(pos):
            if isinstance(it, HandleGripItem):
                return it
        return None

    def _top_markup_at(self, pos: QPointF) -> BaseMarkupItem | None:
        for it in self.items(pos):
            if isinstance(it, BaseMarkupItem):
                return it
        return None

    def _cancel_active_operation(self) -> None:
        if self._preview_item is not None and self._preview_item.scene() is self:
            self.removeItem(self._preview_item)
        if self._marquee_item is not None and self._marquee_item.scene() is self:
            self.removeItem(self._marquee_item)
        had_clones = bool(self._drag_cloned_items)
        clone_sources = list(self._drag_clone_sources)
        for clone in self._drag_cloned_items:
            if clone.scene() is self:
                self.removeItem(clone)
        restored = False
        if self._drag_mode in ("handle", "move") and self._drag_orig_snapshots:
            for it, old_geom in self._drag_orig_snapshots:
                it.restore_geometry(old_geom)
            restored = True
        if (
            self._pending_phase == "add_leader_tip"
            and self._leader_edit_item is not None
            and self._leader_edit_old_geom is not None
        ):
            if self._leader_edit_item.scene() is self:
                self._leader_edit_item.restore_geometry(self._leader_edit_old_geom)
                restored = True
        self._preview_item = None
        self._marquee_item = None
        self._pending_phase = None
        self._leader_edit_item = None
        self._leader_edit_old_geom = None
        self._poly_points.clear()
        if self._active_grip is not None:
            self._active_grip.owner.end_geometry_edit()
        self._active_grip = None
        self._drag_mode = None
        self._drag_item = None
        self._drag_orig_snapshots.clear()
        self._drag_cloned_items.clear()
        self._drag_applied_offset = QPointF()
        self._drag_clone_sources.clear()
        self._drag_clone_base_snapshots.clear()
        self._drag_press_mods = Qt.KeyboardModifier.NoModifier
        self._drag_hit_was_selected = False
        if had_clones and clone_sources:
            self.clearSelection()
            for src in clone_sources:
                if src.scene() is self:
                    src.setSelected(True)
        if restored:
            self._emit_export_bounds()
            self.update()

    def handle_escape(self) -> bool:
        """Progressive Escape: cancel active draw -> switch to SELECT (clearing selection) -> deselect in SELECT.

        Returns True if Escape was consumed by the scene.
        """
        if (
            self._pending_phase is not None
            or self._preview_item is not None
            or self._drag_mode is not None
        ):
            self._cancel_active_operation()
            self.refresh_handles()
            self.status_hint.emit(TOOL_HINTS.get(self.active_tool, ""))
            return True
        if self.active_tool != ToolType.SELECT:
            if self.selected_markup_items():
                self.clearSelection()
            self.set_active_tool(ToolType.SELECT)
            return True
        if self.selected_markup_items():
            self.clearSelection()
            return True
        return False

    def start_add_leader(
        self,
        item: CalloutItem | TextBoxItem | None = None,
        initial_tip: QPointF | None = None,
    ) -> bool:
        if item is None:
            selected = self.selected_markup_items()
            if len(selected) != 1 or not isinstance(selected[0], (CalloutItem, TextBoxItem)):
                return False
            item = selected[0]
        if not isinstance(item, (CalloutItem, TextBoxItem)) or item.scene() is not self:
            return False
        if self._pending_phase is not None or self._preview_item is not None:
            self._cancel_active_operation()

        self.clearSelection()
        item.setSelected(True)
        old_geom = item.snapshot_geometry()
        box_r = item.box_rect if isinstance(item, CalloutItem) else item.rect
        tip = (
            QPointF(initial_tip)
            if initial_tip is not None
            else QPointF(box_r.left() - 48.0, box_r.center().y() + 24.0)
        )
        item.add_leader(tip)
        self._leader_edit_item = item
        self._leader_edit_old_geom = old_geom
        self._pending_phase = "add_leader_tip"
        self.refresh_handles()
        self._emit_export_bounds()
        self.status_hint.emit(
            "Move cursor and click target point to place new leader arrow (Esc or Right-click to cancel)."
        )
        return True

    def remove_selected_leader(self, index: int = -1) -> bool:
        if self._pending_phase == "add_leader_tip":
            self._cancel_active_operation()
            self.on_scene_mutated()
            return True
        selected = self.selected_markup_items()
        if len(selected) != 1 or not isinstance(selected[0], (CalloutItem, TextBoxItem)):
            return False
        item = selected[0]
        if not item.can_remove_leader():
            return False
        old_g = item.snapshot_geometry()
        if item.remove_leader(index):
            new_g = item.snapshot_geometry()
            self.undo_stack.push(
                ModifyGeometryCommand(self, [(item, old_g, new_g)], "Remove Leader")
            )
            return True
        return False

    def finish_polyline_if_active(self) -> bool:
        if self._pending_phase != "polyline" or not isinstance(self._preview_item, PolylineItem):
            return False
        item = self._preview_item
        self._preview_item = None
        self._pending_phase = None
        pts = list(self._poly_points)
        self._poly_points.clear()

        # Drop trailing duplicate hover point if user ended with click/double-click
        if len(pts) > 2:
            last = pts[-1]
            prev = pts[-2]
            if math.hypot(last.x() - prev.x(), last.y() - prev.y()) < 3.0:
                pts.pop()

        if len(pts) >= 2 and math.hypot(pts[-1].x() - pts[0].x(), pts[-1].y() - pts[0].y()) >= 3.0:
            item.restore_geometry({"points": [[p.x(), p.y()] for p in pts]})
            if item.scene() is self:
                self.removeItem(item)
            self.undo_stack.push(AddItemCommand(self, item, "Add Polyline"))
        else:
            if item.scene() is self:
                self.removeItem(item)
        self.status_hint.emit(TOOL_HINTS.get(self.active_tool, ""))
        return True

    @staticmethod
    def _compute_move_offset(
        start_pos: QPointF,
        current_pos: QPointF,
        mods: Qt.KeyboardModifiers,
    ) -> QPointF:
        dx = current_pos.x() - start_pos.x()
        dy = current_pos.y() - start_pos.y()
        if mods & Qt.KeyboardModifier.ShiftModifier:
            if abs(dx) >= abs(dy):
                return QPointF(dx, 0.0)
            return QPointF(0.0, dy)
        return QPointF(dx, dy)

    def _ensure_clone_items_spawned(self) -> bool:
        if self._drag_cloned_items:
            if not self._drag_clone_base_snapshots:
                self._drag_clone_base_snapshots = [
                    (c, c.snapshot_geometry()) for c in self._drag_cloned_items
                ]
            return True
        if not self._drag_clone_sources:
            return False
        clones: list[BaseMarkupItem] = []
        base_z = self.next_z_value()
        for idx, src in enumerate(self._drag_clone_sources):
            clone = deserialize_item(src.to_dict())
            clone.setZValue(base_z + idx)
            self.addItem(clone)
            clones.append(clone)
        self.clearSelection()
        for c in clones:
            c.setSelected(True)
        self._drag_cloned_items = clones
        self._drag_clone_base_snapshots = [(c, c.snapshot_geometry()) for c in clones]
        return True

    def _apply_move_drag(self, pos: QPointF, mods: Qt.KeyboardModifiers) -> None:
        self._drag_last_pos = QPointF(pos)
        raw_dist = math.hypot(
            pos.x() - self._drag_start_pos.x(),
            pos.y() - self._drag_start_pos.y(),
        )
        if self._drag_mode == "move_clone":
            if not self._drag_cloned_items and raw_dist < 2.0:
                return
            if not self._ensure_clone_items_spawned():
                return
            target_snapshots = self._drag_clone_base_snapshots
        elif self._drag_mode == "move":
            target_snapshots = self._drag_orig_snapshots
        else:
            return

        offset = self._compute_move_offset(self._drag_start_pos, pos, mods)
        if (
            abs(offset.x() - self._drag_applied_offset.x()) <= 1e-9
            and abs(offset.y() - self._drag_applied_offset.y()) <= 1e-9
        ):
            return

        self._drag_applied_offset = offset
        for it, base_geom in target_snapshots:
            it.restore_geometry(base_geom)
            if abs(offset.x()) > 1e-9 or abs(offset.y()) > 1e-9:
                it.translate_all(offset.x(), offset.y(), region=self._drag_region)
        self._sync_grip_positions()
        self._emit_export_bounds()

    def update_drag_modifiers(self, mods: Qt.KeyboardModifiers) -> bool:
        """Immediately update active drag when Shift is pressed or released mid-drag."""
        if self._drag_mode in ("move", "move_clone"):
            self._apply_move_drag(self._drag_last_pos, mods)
            return True
        if self._drag_mode == "handle" and self._active_grip is not None:
            self._active_grip.owner.drag_handle(
                self._active_grip.spec.id, self._drag_last_pos, mods
            )
            self._sync_grip_positions()
            self._emit_export_bounds()
            return True
        return False

    def _start_move_drag(
        self,
        pos: QPointF,
        hit: BaseMarkupItem,
        mods: Qt.KeyboardModifiers,
    ) -> None:
        is_clone_mod = bool(
            mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        )
        is_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        was_selected = hit.isSelected()

        self._drag_hit_was_selected = was_selected
        self._drag_press_mods = mods
        self._drag_item = hit
        self._drag_start_pos = QPointF(pos)
        self._drag_last_pos = QPointF(pos)
        self._drag_applied_offset = QPointF(0.0, 0.0)
        self._drag_cloned_items.clear()
        self._drag_clone_base_snapshots.clear()

        if is_clone_mod:
            sources = self.selected_markup_items() if was_selected else [hit]
            if not sources:
                sources = [hit]
            self._drag_mode = "move_clone"
            self._drag_clone_sources = list(sources)
            self._drag_region = "move"
            return

        if not was_selected:
            if self.active_tool == ToolType.SELECT and is_shift:
                hit.setSelected(True)
            else:
                self.clearSelection()
                hit.setSelected(True)

        selected = self.selected_markup_items()
        if not selected:
            return
        self._drag_mode = "move"
        self._drag_region = hit.hit_test_region(pos) if len(selected) == 1 else "move"
        self._drag_orig_snapshots = [(it, it.snapshot_geometry()) for it in selected]

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        pos = event.scenePos()
        mods = event.modifiers()

        # Right-click finishes active polyline or cancels multi-step preview
        if event.button() == Qt.MouseButton.RightButton:
            if self._pending_phase == "polyline":
                self.finish_polyline_if_active()
                event.accept()
                return
            if self._pending_phase is not None:
                self._cancel_active_operation()
                event.accept()
                return
            # Ensure right-clicked item gets selected for context menu
            hit = self._top_markup_at(pos)
            if hit is not None and not hit.isSelected():
                self.clearSelection()
                hit.setSelected(True)
            super().mousePressEvent(event)
            return

        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        # 1. Handle multi-phase tools awaiting second click
        if self._pending_phase == "add_leader_tip" and self._leader_edit_item is not None:
            item = self._leader_edit_item
            old_g = self._leader_edit_old_geom
            self._pending_phase = None
            self._leader_edit_item = None
            self._leader_edit_old_geom = None
            if item.scene() is self and item.leaders and old_g is not None:
                item.prepareGeometryChange()
                item.leaders[-1].tip = QPointF(pos)
                item._sync_auto_knees()
                item.update()
                new_g = item.snapshot_geometry()
                self.undo_stack.push(
                    ModifyGeometryCommand(self, [(item, old_g, new_g)], "Add Leader")
                )
                self.clearSelection()
                item.setSelected(True)
                self.refresh_handles()
            self.status_hint.emit(TOOL_HINTS.get(self.active_tool, ""))
            event.accept()
            return

        if self._pending_phase == "callout_place_box" and isinstance(self._preview_item, CalloutItem):
            self._commit_callout_preview(pos)
            event.accept()
            return

        if self._pending_phase == "cloud_plus_place_box" and isinstance(self._preview_item, CloudPlusItem):
            self._commit_cloud_plus_preview(pos)
            event.accept()
            return

        if self._pending_phase == "polyline" and isinstance(self._preview_item, PolylineItem):
            target = QPointF(pos)
            if mods & Qt.KeyboardModifier.ShiftModifier and len(self._poly_points) >= 2:
                target = snap_point_to_angles(self._poly_points[-2], target, 45.0)
            self._poly_points[-1] = target
            self._poly_points.append(QPointF(target))
            self._preview_item.restore_geometry(
                {"points": [[p.x(), p.y()] for p in self._poly_points]}
            )
            event.accept()
            return

        # 2. Allow direct handle resize/rotate or dragging of an already-selected markup
        #    even while a drawing tool remains active (e.g. right after 1st Esc from text edit).
        is_clone_mod = bool(
            mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        )
        grip = self._top_handle_at(pos)
        if grip is not None and not is_clone_mod:
            self._drag_mode = "handle"
            self._active_grip = grip
            self._drag_start_pos = QPointF(pos)
            self._drag_last_pos = QPointF(pos)
            grip.owner.begin_geometry_edit()
            self._drag_orig_snapshots = [(grip.owner, grip.owner.snapshot_geometry())]
            event.accept()
            return

        if self.active_tool != ToolType.SELECT:
            hit = self._top_markup_at(pos) or (
                grip.owner if (is_clone_mod and grip is not None) else None
            )
            if hit is not None and (hit.isSelected() or is_clone_mod):
                self._start_move_drag(pos, hit, mods)
                event.accept()
                return

        # 3. SELECT mode interaction (move, Ctrl/Alt-clone, Shift straight lock, marquee)
        if self.active_tool == ToolType.SELECT:
            hit = self._top_markup_at(pos) or (
                grip.owner if (is_clone_mod and grip is not None) else None
            )
            if hit is not None:
                self._start_move_drag(pos, hit, mods)
                event.accept()
                return

            # Empty canvas -> marquee selection
            if not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
                self.clearSelection()
            self._drag_mode = "marquee"
            self._drag_start_pos = QPointF(pos)
            self._marquee_item = QGraphicsRectItem(QRectF(pos, pos))
            self._marquee_item.setZValue(9999.0)
            pen = QPen(QColor("#3B82F6"), 1.25, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            self._marquee_item.setPen(pen)
            self._marquee_item.setBrush(QBrush(QColor(59, 130, 246, 38)))
            self.addItem(self._marquee_item)
            event.accept()
            return

        # 4. Drawing tools
        self._start_drawing_tool(pos, mods)
        event.accept()

    def _start_drawing_tool(self, pos: QPointF, mods: Qt.KeyboardModifiers) -> None:
        self.clearSelection()
        self._draw_start_pos = QPointF(pos)
        style = self.get_active_style(self.active_tool)
        z = self.next_z_value()

        if self.active_tool == ToolType.CALLOUT:
            box = QRectF(pos.x() + 48.0, pos.y() - 13.0, 136.0, 26.0)
            leader = CalloutLeader(tip=pos, knee=QPointF(box.left() - 24.0, box.center().y()), auto_knee=True)
            item = CalloutItem(box, [leader], text="", style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "callout_drag"
            return

        if self.active_tool == ToolType.CLOUD:
            item = CloudItem(QRectF(pos, pos), style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "box_drag"
            return

        if self.active_tool == ToolType.CLOUD_PLUS:
            item = CloudItem(QRectF(pos, pos), style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "cloud_plus_drag_cloud"
            return

        if self.active_tool == ToolType.RECT:
            item = RectItem(QRectF(pos, pos), style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "box_drag"
            return

        if self.active_tool == ToolType.ELLIPSE:
            item = EllipseItem(QRectF(pos, pos), style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "box_drag"
            return

        if self.active_tool == ToolType.BLUR:
            item = BlurItem(QRectF(pos, pos), style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "box_drag"
            return

        if self.active_tool == ToolType.ARROW:
            item = ArrowItem(pos, pos, style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "line_drag"
            return

        if self.active_tool == ToolType.LINE:
            item = LineItem(pos, pos, style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "line_drag"
            return

        if self.active_tool == ToolType.POLYLINE:
            self._poly_points = [QPointF(pos), QPointF(pos)]
            item = PolylineItem(self._poly_points, style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "polyline"
            self.status_hint.emit("Click next vertex; Double-click or Right-click to finish Polyline.")
            return

        if self.active_tool == ToolType.PEN:
            item = PenItem([pos, pos], style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "freehand_drag"
            return

        if self.active_tool == ToolType.HIGHLIGHTER:
            item = HighlighterItem([pos, pos], style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "freehand_drag"
            return

        if self.active_tool == ToolType.TEXTBOX:
            item = TextBoxItem(QRectF(pos.x(), pos.y(), 136.0, 26.0), text="", style=style)
            item.setZValue(z)
            self.addItem(item)
            self._preview_item = item
            self._pending_phase = "textbox_drag"
            return

        if self.active_tool == ToolType.SEQUENCE:
            item = SequencePinItem(
                center=pos,
                label=str(self.next_sequence_number),
                radius=16.0,
                style=style,
            )
            item.setZValue(z)
            self.undo_stack.push(AddItemCommand(self, item, "Add Sequence Pin"))
            self.set_next_sequence_number(self.next_sequence_number + 1)
            return

    def _constrained_rect(self, start: QPointF, current: QPointF, square: bool) -> QRectF:
        dx = current.x() - start.x()
        dy = current.y() - start.y()
        if square:
            side = max(abs(dx), abs(dy))
            sx = 1.0 if dx >= 0 else -1.0
            sy = 1.0 if dy >= 0 else -1.0
            current = QPointF(start.x() + sx * side, start.y() + sy * side)
        return QRectF(start, current).normalized()

    def _position_callout_box_for_cursor(self, item: CalloutItem, cursor: QPointF) -> None:
        tip = item.leaders[0].tip
        w = item.box_rect.width()
        h = item.box_rect.height()
        if cursor.x() >= tip.x():
            box = QRectF(cursor.x(), cursor.y() - h * 0.5, w, h)
        else:
            box = QRectF(cursor.x() - w, cursor.y() - h * 0.5, w, h)
        item.prepareGeometryChange()
        item.box_rect = box
        item._sync_auto_knees()
        item.update()

    def _position_cloud_plus_box_for_cursor(self, item: CloudPlusItem, cursor: QPointF) -> None:
        w = item.box_rect.width()
        h = item.box_rect.height()
        if cursor.x() >= item.cloud_rect.center().x():
            box = QRectF(cursor.x(), cursor.y() - h * 0.5, w, h)
        else:
            box = QRectF(cursor.x() - w, cursor.y() - h * 0.5, w, h)
        item.prepareGeometryChange()
        item.box_rect = box
        item._sync_auto_knee()
        item.update()

    def _commit_callout_preview(self, cursor: QPointF) -> None:
        item = self._preview_item
        assert isinstance(item, CalloutItem)
        self._position_callout_box_for_cursor(item, cursor)
        if item.style.font_size > 16:
            item.auto_fit_text_box()
        self._preview_item = None
        self._pending_phase = None
        if item.scene() is self:
            self.removeItem(item)
        self.undo_stack.push(AddItemCommand(self, item, "Add Callout"))
        self.status_hint.emit(TOOL_HINTS.get(self.active_tool, ""))
        self.request_text_edit.emit(item)

    def _commit_cloud_plus_preview(self, cursor: QPointF) -> None:
        item = self._preview_item
        assert isinstance(item, CloudPlusItem)
        self._position_cloud_plus_box_for_cursor(item, cursor)
        if item.style.font_size > 16:
            item.auto_fit_text_box()
        self._preview_item = None
        self._pending_phase = None
        if item.scene() is self:
            self.removeItem(item)
        self.undo_stack.push(AddItemCommand(self, item, "Add Cloud+"))
        self.status_hint.emit(TOOL_HINTS.get(self.active_tool, ""))
        self.request_text_edit.emit(item)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        pos = event.scenePos()
        mods = event.modifiers()

        # Select interactions
        if self._drag_mode == "handle" and self._active_grip is not None:
            self._drag_last_pos = QPointF(pos)
            self._active_grip.owner.drag_handle(self._active_grip.spec.id, pos, mods)
            self._sync_grip_positions()
            self._emit_export_bounds()
            event.accept()
            return

        if self._drag_mode in ("move", "move_clone"):
            self._apply_move_drag(pos, mods)
            event.accept()
            return

        if self._drag_mode == "marquee" and self._marquee_item is not None:
            self._marquee_item.setRect(QRectF(self._drag_start_pos, pos).normalized())
            event.accept()
            return

        # Drawing previews
        if self._pending_phase == "add_leader_tip" and self._leader_edit_item is not None:
            item = self._leader_edit_item
            if item.scene() is self and item.leaders:
                item.prepareGeometryChange()
                item.leaders[-1].tip = QPointF(pos)
                item._sync_auto_knees()
                item.update()
                self._sync_grip_positions()
                self._emit_export_bounds()
            event.accept()
            return

        if self._pending_phase == "callout_drag" and isinstance(self._preview_item, CalloutItem):
            self._position_callout_box_for_cursor(self._preview_item, pos)
            event.accept()
            return

        if self._pending_phase == "callout_place_box" and isinstance(self._preview_item, CalloutItem):
            self._position_callout_box_for_cursor(self._preview_item, pos)
            event.accept()
            return

        if self._pending_phase == "cloud_plus_drag_cloud" and isinstance(self._preview_item, CloudItem):
            rect = self._constrained_rect(
                self._draw_start_pos, pos, bool(mods & Qt.KeyboardModifier.ShiftModifier)
            )
            self._preview_item.restore_geometry({"rect": [rect.x(), rect.y(), rect.width(), rect.height()]})
            event.accept()
            return

        if self._pending_phase == "cloud_plus_place_box" and isinstance(self._preview_item, CloudPlusItem):
            self._position_cloud_plus_box_for_cursor(self._preview_item, pos)
            event.accept()
            return

        if self._pending_phase == "box_drag" and self._preview_item is not None:
            rect = self._constrained_rect(
                self._draw_start_pos, pos, bool(mods & Qt.KeyboardModifier.ShiftModifier)
            )
            self._preview_item.restore_geometry({"rect": [rect.x(), rect.y(), rect.width(), rect.height()]})
            event.accept()
            return

        if self._pending_phase == "textbox_drag" and isinstance(self._preview_item, TextBoxItem):
            rect = QRectF(self._draw_start_pos, pos).normalized()
            if rect.width() >= 12.0 or rect.height() >= 12.0:
                w = max(56.0, rect.width())
                h = max(24.0, rect.height())
                self._preview_item.restore_geometry(
                    {"rect": [rect.x(), rect.y(), w, h], "manual_width": True}
                )
            event.accept()
            return

        if self._pending_phase == "line_drag" and isinstance(self._preview_item, LineItem):
            target = QPointF(pos)
            if mods & Qt.KeyboardModifier.ShiftModifier:
                target = snap_point_to_angles(self._draw_start_pos, target, 45.0)
            self._preview_item.restore_geometry(
                {
                    "p1": [self._draw_start_pos.x(), self._draw_start_pos.y()],
                    "p2": [target.x(), target.y()],
                }
            )
            event.accept()
            return

        if self._pending_phase == "polyline" and isinstance(self._preview_item, PolylineItem):
            if len(self._poly_points) >= 2:
                target = QPointF(pos)
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    target = snap_point_to_angles(self._poly_points[-2], target, 45.0)
                self._poly_points[-1] = target
                self._preview_item.restore_geometry(
                    {"points": [[p.x(), p.y()] for p in self._poly_points]}
                )
            event.accept()
            return

        if self._pending_phase == "freehand_drag" and self._preview_item is not None:
            if isinstance(self._preview_item, HighlighterItem) and (
                mods & Qt.KeyboardModifier.ShiftModifier
            ):
                snapped = snap_point_to_angles(self._draw_start_pos, pos, 45.0)
                pts = [self._draw_start_pos, snapped]
                self._preview_item.restore_geometry({"points": [[p.x(), p.y()] for p in pts]})
            elif isinstance(self._preview_item, (PenItem, HighlighterItem)):
                pts = self._preview_item.points
                last = pts[-1]
                if math.hypot(pos.x() - last.x(), pos.y() - last.y()) >= 2.5:
                    pts.append(QPointF(pos))
                    self._preview_item.restore_geometry({"points": [[p.x(), p.y()] for p in pts]})
            event.accept()
            return

        super().mouseMoveEvent(event)

    def _sync_grip_positions(self) -> None:
        if not self._handle_grips:
            return
        owner = self._handle_grips[0].owner
        spec_map = {s.id: s for s in owner.get_handles()}
        for grip in self._handle_grips:
            spec = spec_map.get(grip.spec.id)
            if spec is not None:
                grip.spec = spec
                grip.setPos(spec.scene_pos)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        pos = event.scenePos()
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return

        # 1. Finalize SELECT interactions
        if self._drag_mode == "handle" and self._active_grip is not None:
            owner = self._active_grip.owner
            handle_id = self._active_grip.spec.id
            owner.end_geometry_edit()
            old_item, old_g = self._drag_orig_snapshots[0]
            new_g = owner.snapshot_geometry()
            self._drag_mode = None
            self._active_grip = None
            self._drag_orig_snapshots.clear()
            if old_g != new_g:
                undo_label = "Rotate Text Box" if handle_id == "rotate" else "Resize Markup"
                self.undo_stack.push(
                    ModifyGeometryCommand(self, [(old_item, old_g, new_g)], undo_label)
                )
            else:
                self.on_scene_mutated()
            event.accept()
            return

        if self._drag_mode == "move":
            raw_moved = math.hypot(
                pos.x() - self._drag_start_pos.x(),
                pos.y() - self._drag_start_pos.y(),
            )
            if raw_moved >= 0.5 or math.hypot(
                self._drag_applied_offset.x(), self._drag_applied_offset.y()
            ) >= 0.5:
                self._apply_move_drag(pos, event.modifiers())
            snapshots = []
            for it, old_g in self._drag_orig_snapshots:
                new_g = it.snapshot_geometry()
                if old_g != new_g:
                    snapshots.append((it, old_g, new_g))
            was_stationary = raw_moved < 2.0 and not snapshots
            hit_item = self._drag_item
            was_sel = self._drag_hit_was_selected
            press_mods = self._drag_press_mods

            self._drag_mode = None
            self._drag_item = None
            self._drag_orig_snapshots.clear()
            self._drag_applied_offset = QPointF()
            self._drag_hit_was_selected = False
            self._drag_press_mods = Qt.KeyboardModifier.NoModifier

            if (
                was_stationary
                and self.active_tool == ToolType.SELECT
                and was_sel
                and bool(press_mods & Qt.KeyboardModifier.ShiftModifier)
                and hit_item is not None
            ):
                hit_item.setSelected(False)

            if snapshots:
                self.undo_stack.push(ModifyGeometryCommand(self, snapshots, "Move Markup"))
            else:
                self.on_scene_mutated()
            event.accept()
            return

        if self._drag_mode == "move_clone":
            raw_moved = math.hypot(
                pos.x() - self._drag_start_pos.x(),
                pos.y() - self._drag_start_pos.y(),
            )
            if self._drag_cloned_items or raw_moved >= 2.0:
                self._apply_move_drag(pos, event.modifiers())

            clones = list(self._drag_cloned_items)
            sources = list(self._drag_clone_sources)
            applied_dist = math.hypot(
                self._drag_applied_offset.x(), self._drag_applied_offset.y()
            )
            hit_item = self._drag_item
            was_sel = self._drag_hit_was_selected
            press_mods = self._drag_press_mods

            self._drag_mode = None
            self._drag_item = None
            self._drag_cloned_items.clear()
            self._drag_clone_sources.clear()
            self._drag_clone_base_snapshots.clear()
            self._drag_applied_offset = QPointF()
            self._drag_hit_was_selected = False
            self._drag_press_mods = Qt.KeyboardModifier.NoModifier

            if not clones:
                # Stationary Ctrl+Click (no drag): toggle selection in SELECT mode, or select item
                if (
                    bool(press_mods & Qt.KeyboardModifier.ControlModifier)
                    and hit_item is not None
                ):
                    if self.active_tool == ToolType.SELECT:
                        hit_item.setSelected(not was_sel)
                    elif not was_sel:
                        self.clearSelection()
                        hit_item.setSelected(True)
                self.refresh_handles()
            elif raw_moved < 2.0 and applied_dist < 2.0:
                for c in clones:
                    if c.scene() is self:
                        self.removeItem(c)
                if sources:
                    self.clearSelection()
                    for src in sources:
                        if src.scene() is self:
                            src.setSelected(True)
                self.refresh_handles()
            else:
                for c in clones:
                    if c.scene() is self:
                        self.removeItem(c)
                self.undo_stack.beginMacro("Duplicate Markup")
                for c in clones:
                    self.undo_stack.push(AddItemCommand(self, c, "Duplicate Markup"))
                self.undo_stack.endMacro()
                self.clearSelection()
                for c in clones:
                    c.setSelected(True)
                self.on_scene_mutated()
            event.accept()
            return

        if self._drag_mode == "marquee":
            rect = self._marquee_item.rect() if self._marquee_item is not None else QRectF()
            if self._marquee_item is not None and self._marquee_item.scene() is self:
                self.removeItem(self._marquee_item)
            self._marquee_item = None
            self._drag_mode = None
            if rect.width() >= 3.0 or rect.height() >= 3.0:
                for it in self.markup_items():
                    if it.sceneBoundingRect().intersects(rect):
                        it.setSelected(True)
            event.accept()
            return

        # 2. Finalize drawing tools
        if self._pending_phase == "callout_drag" and isinstance(self._preview_item, CalloutItem):
            dist = math.hypot(
                pos.x() - self._draw_start_pos.x(),
                pos.y() - self._draw_start_pos.y(),
            )
            if dist < 12.0:
                # Transition to click-move-click mode!
                self._pending_phase = "callout_place_box"
                self.status_hint.emit("Move cursor and click where to place the Callout comment box (Esc to cancel).")
            else:
                self._commit_callout_preview(pos)
            event.accept()
            return

        if self._pending_phase == "cloud_plus_drag_cloud" and isinstance(self._preview_item, CloudItem):
            cloud_preview = self._preview_item
            cloud_rect = cloud_preview.rect
            if self._preview_item.scene() is self:
                self.removeItem(cloud_preview)
            if cloud_rect.width() < 12.0 or cloud_rect.height() < 12.0:
                self._preview_item = None
                self._pending_phase = None
                event.accept()
                return
            box_rect = QRectF(
                cloud_rect.right() + 44.0,
                cloud_rect.center().y() - 13.0,
                136.0,
                26.0,
            )
            cp = CloudPlusItem(
                cloud_rect=cloud_rect,
                box_rect=box_rect,
                auto_knee=True,
                text="",
                style=cloud_preview.style.clone(),
            )
            cp.setZValue(cloud_preview.zValue())
            self.addItem(cp)
            self._preview_item = cp
            self._pending_phase = "cloud_plus_place_box"
            self.status_hint.emit("Move cursor and click to place the Cloud+ comment box (Esc to cancel).")
            event.accept()
            return

        if self._pending_phase == "box_drag" and self._preview_item is not None:
            item = self._preview_item
            self._preview_item = None
            self._pending_phase = None
            rect = item.rect  # type: ignore[attr-defined]
            if item.scene() is self:
                self.removeItem(item)
            if rect.width() >= 6.0 or rect.height() >= 6.0:
                if rect.width() < 6.0:
                    rect.setWidth(12.0)
                if rect.height() < 6.0:
                    rect.setHeight(12.0)
                item.restore_geometry({"rect": [rect.x(), rect.y(), rect.width(), rect.height()]})
                self.undo_stack.push(AddItemCommand(self, item))
            event.accept()
            return

        if self._pending_phase == "textbox_drag" and isinstance(self._preview_item, TextBoxItem):
            item = self._preview_item
            self._preview_item = None
            self._pending_phase = None
            if item.scene() is self:
                self.removeItem(item)
            dist = math.hypot(
                pos.x() - self._draw_start_pos.x(),
                pos.y() - self._draw_start_pos.y(),
            )
            if dist < 10.0:
                item.restore_geometry(
                    {
                        "rect": [self._draw_start_pos.x(), self._draw_start_pos.y(), 136.0, 26.0],
                        "manual_width": False,
                    }
                )
            if item.style.font_size > 16:
                item.auto_fit_height()
            self.undo_stack.push(AddItemCommand(self, item, "Add Text Box"))
            self.request_text_edit.emit(item)
            event.accept()
            return

        if self._pending_phase == "line_drag" and isinstance(self._preview_item, LineItem):
            item = self._preview_item
            self._preview_item = None
            self._pending_phase = None
            if item.scene() is self:
                self.removeItem(item)
            length = math.hypot(item.p2.x() - item.p1.x(), item.p2.y() - item.p1.y())
            if length >= 6.0:
                self.undo_stack.push(AddItemCommand(self, item))
            event.accept()
            return

        if self._pending_phase == "freehand_drag" and self._preview_item is not None:
            item = self._preview_item
            self._preview_item = None
            self._pending_phase = None
            if item.scene() is self:
                self.removeItem(item)
            pts = item.points  # type: ignore[attr-defined]
            if len(pts) >= 2:
                # Allow small highlighter dabs or strokes
                span = math.hypot(
                    pts[-1].x() - pts[0].x(),
                    pts[-1].y() - pts[0].y(),
                )
                if len(pts) > 2 or span >= 3.0:
                    self.undo_stack.push(AddItemCommand(self, item))
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._pending_phase == "polyline":
                self.finish_polyline_if_active()
                event.accept()
                return
            hit = self._top_markup_at(event.scenePos())
            if hit is not None and hit.supports_text():
                self.clearSelection()
                hit.setSelected(True)
                self.request_text_edit.emit(hit)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    # ------------------------------------------------------------------
    # Serialization & Export
    # ------------------------------------------------------------------
    def serialize_document(self) -> dict[str, Any]:
        if self.crop_rect is not None and not self.crop_rect.isEmpty():
            cr = self.crop_rect.toAlignedRect().intersected(self.base_image.rect())
            cropped_base = self.base_image.copy(cr)
            dx, dy = -float(cr.left()), -float(cr.top())
            items_data = []
            for it in self.markup_items():
                clone = deserialize_item(it.to_dict())
                clone.translate_all(dx, dy, region="move")
                items_data.append(clone.to_dict())
            return {
                "base_image": cropped_base,
                "overflow_bg": self.overflow_bg,
                "next_sequence_number": self.next_sequence_number,
                "items": items_data,
            }
        return {
            "base_image": self.base_image.copy(),
            "overflow_bg": self.overflow_bg,
            "next_sequence_number": self.next_sequence_number,
            "items": [it.to_dict() for it in self.markup_items()],
        }

    def load_document(self, doc: dict[str, Any]) -> None:
        base_img = doc.get("base_image")
        if isinstance(base_img, QImage) and not base_img.isNull():
            self.set_base_image(base_img, clear_markups=True)
        bg = doc.get("overflow_bg")
        if bg in ("white", "transparent", "dark"):
            self.overflow_bg = bg
        self.set_next_sequence_number(int(doc.get("next_sequence_number", 1)))
        for raw_item in doc.get("items", []):
            item = deserialize_item(raw_item)
            self.addItem(item)
        self.on_scene_mutated()

    def render_export_image(self, overflow_bg: str | None = None) -> QImage:
        exp_rect, _ = self.current_export_rect()
        w = max(1, round(exp_rect.width()))
        h = max(1, round(exp_rect.height()))

        out = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        bg = overflow_bg or self.overflow_bg
        if bg == "transparent":
            out.fill(Qt.GlobalColor.transparent)
        elif bg == "dark":
            out.fill(QColor("#1E2025"))
        else:
            out.fill(QColor("#FFFFFF"))

        selected = self.selected_markup_items()
        chrome_items = [it for it in self.items() if it.data(0) == "overlay_chrome"]
        prev_exporting = self.is_exporting
        has_crop = self.crop_rect is not None and not self.crop_rect.isEmpty()
        prev_base_visible = self.base_pixmap_item.isVisible()

        self.is_exporting = True
        for grip in self._handle_grips:
            grip.setVisible(False)
        for ch in chrome_items:
            ch.setVisible(False)
        for it in selected:
            it.setSelected(False)

        painter = QPainter(out)
        try:
            painter.setRenderHints(
                QPainter.RenderHint.Antialiasing
                | QPainter.RenderHint.SmoothPixmapTransform
                | QPainter.RenderHint.TextAntialiasing
            )
            target_rect = QRectF(0.0, 0.0, float(w), float(h))
            if has_crop and self.crop_rect is not None and not self.base_image.isNull():
                # Hide full-desktop pixmap item so overflow margins outside crop_rect
                # keep overflow_bg instead of leaking un-snipped surrounding desktop pixels.
                self.base_pixmap_item.setVisible(False)
                img_bounds = QRectF(
                    0.0, 0.0, float(self.base_image.width()), float(self.base_image.height())
                )
                valid_crop = self.crop_rect.normalized().intersected(img_bounds)
                if not valid_crop.isEmpty() and exp_rect.width() > 0 and exp_rect.height() > 0:
                    sx = float(w) / exp_rect.width()
                    sy = float(h) / exp_rect.height()
                    dst_crop = QRectF(
                        (valid_crop.left() - exp_rect.left()) * sx,
                        (valid_crop.top() - exp_rect.top()) * sy,
                        valid_crop.width() * sx,
                        valid_crop.height() * sy,
                    )
                    painter.drawImage(dst_crop, self.base_image, valid_crop)
            self.render(painter, target_rect, exp_rect)
        finally:
            if painter.isActive():
                painter.end()
            self.base_pixmap_item.setVisible(prev_base_visible)
            self.is_exporting = prev_exporting
            for it in selected:
                it.setSelected(True)
            for ch in chrome_items:
                ch.setVisible(True)
            for grip in self._handle_grips:
                grip.setVisible(True)
        return out
