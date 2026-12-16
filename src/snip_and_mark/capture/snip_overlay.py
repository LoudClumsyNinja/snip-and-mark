from __future__ import annotations

from typing import Any

import shiboken6

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsItem,
    QGraphicsPathItem,
    QMessageBox,
    QStyleOptionGraphicsItem,
    QWidget,
)

from snip_and_mark.canvas.items import BaseMarkupItem, CalloutItem, TextBoxItem
from snip_and_mark.canvas.scene import MarkupScene
from snip_and_mark.canvas.view import MarkupView
from snip_and_mark.capture.screen_capture import (
    CapturedDesktop,
    MonitorGeometryInfo,
    capture_virtual_desktop,
    detect_visual_region_at,
    find_hovered_window_rect,
)
from snip_and_mark.capture.uia_detect import clear_uia_cache, find_uia_rect_at
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.config.style import MarkupStyle, ToolType
from snip_and_mark.ui.inline_toolbar import (
    InlineToolBar,
    clamp_bar_position,
    compute_inline_bar_positions,
)
from snip_and_mark.ui.properties_bar import PropertiesBar

_HANDLE_CURSORS: dict[str, Qt.CursorShape] = {
    "nw": Qt.CursorShape.SizeFDiagCursor,
    "n": Qt.CursorShape.SizeVerCursor,
    "ne": Qt.CursorShape.SizeBDiagCursor,
    "e": Qt.CursorShape.SizeHorCursor,
    "se": Qt.CursorShape.SizeFDiagCursor,
    "s": Qt.CursorShape.SizeVerCursor,
    "sw": Qt.CursorShape.SizeBDiagCursor,
    "w": Qt.CursorShape.SizeHorCursor,
}


def snip_handle_points(rect: QRect) -> dict[str, QPoint]:
    r = rect.normalized()
    cx = (r.left() + r.right()) // 2
    cy = (r.top() + r.bottom()) // 2
    return {
        "nw": r.topLeft(),
        "n": QPoint(cx, r.top()),
        "ne": r.topRight(),
        "e": QPoint(r.right(), cy),
        "se": r.bottomRight(),
        "s": QPoint(cx, r.bottom()),
        "sw": r.bottomLeft(),
        "w": QPoint(r.left(), cy),
    }


def hit_test_snip_handle(rect: QRect, pos: QPoint, radius: int = 10) -> str | None:
    r2 = radius * radius
    for hid, pt in snip_handle_points(rect).items():
        dx = pos.x() - pt.x()
        dy = pos.y() - pt.y()
        if dx * dx + dy * dy <= r2:
            return hid
    return None


def resize_snip_rect(rect: QRect, handle_id: str, pos: QPoint, bounds: QRect, min_size: int = 20) -> QRect:
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    px = max(bounds.left(), min(bounds.right(), pos.x()))
    py = max(bounds.top(), min(bounds.bottom(), pos.y()))
    if "w" in handle_id:
        left = min(px, right - min_size)
    if "e" in handle_id:
        right = max(px, left + min_size)
    if "n" in handle_id:
        top = min(py, bottom - min_size)
    if "s" in handle_id:
        bottom = max(py, top + min_size)
    return QRect(QPoint(left, top), QPoint(right, bottom)).normalized().intersected(bounds)


class _SnipChromeItem(QGraphicsItem):
    """Draws the blue snip border, 8 blue circular handles, and live W x H px badge."""

    def __init__(self, dpr: float) -> None:
        super().__init__()
        self._dpr = max(0.25, float(dpr))
        self._crop_rect = QRectF()
        self._screen_rect = QRectF()
        self.setData(0, "overlay_chrome")
        self.setZValue(9500.0)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)

    def set_rects(self, crop_rect: QRectF, screen_rect: QRectF) -> None:
        self.prepareGeometryChange()
        self._crop_rect = QRectF(crop_rect)
        self._screen_rect = QRectF(screen_rect)
        self.update()

    def boundingRect(self) -> QRectF:
        return self._screen_rect

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        if self._crop_rect.isEmpty():
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pen = QPen(QColor("#2563EB"), 2.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self._crop_rect)

        r = 5.0 * self._dpr
        h_pen = QPen(QColor("#FFFFFF"), 1.5)
        h_pen.setCosmetic(True)
        painter.setPen(h_pen)
        painter.setBrush(QColor("#2563EB"))

        cr = self._crop_rect
        cx = cr.center().x()
        cy = cr.center().y()
        for pt in (
            cr.topLeft(),
            QPointF(cx, cr.top()),
            cr.topRight(),
            QPointF(cr.right(), cy),
            cr.bottomRight(),
            QPointF(cx, cr.bottom()),
            cr.bottomLeft(),
            QPointF(cr.left(), cy),
        ):
            painter.drawEllipse(pt, r, r)

        pw = round(cr.width())
        ph = round(cr.height())
        badge_text = f"{pw} × {ph} px"
        font = QFont("Segoe UI", max(8, round(9 * self._dpr)), QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        bw = fm.horizontalAdvance(badge_text) + 16 * self._dpr
        bh = fm.height() + 8 * self._dpr
        gap = 6 * self._dpr
        bx = cr.left()
        by = cr.top() - bh - gap if cr.top() - bh - gap >= 4 * self._dpr else cr.top() + gap
        bx = max(4 * self._dpr, min(self._screen_rect.right() - bw - 4 * self._dpr, bx))
        by = max(4 * self._dpr, min(self._screen_rect.bottom() - bh - 4 * self._dpr, by))
        badge_rect = QRectF(bx, by, bw, bh)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(17, 24, 39, 225))
        painter.drawRoundedRect(badge_rect, 4.0 * self._dpr, 4.0 * self._dpr)
        painter.setPen(QColor("#F9FAFB"))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)
        painter.restore()


class ScreenSnipOverlay(QWidget):
    """Unified multi-monitor snipping overlay with auto-window highlight and 8-handle inline annotation."""

    def __init__(
        self,
        captured: CapturedDesktop,
        controller: SnipSessionController,
        settings: SettingsManager | None = None,
    ) -> None:
        super().__init__(None)
        self.captured = captured
        self.controller = controller
        self.settings = settings

        self._phase: str = "selecting"  # "selecting" | "annotating"
        self._dragging: bool = False
        self._start_pos: QPoint = QPoint()
        self._current_pos: QPoint = QPoint()
        self._hover_rect: QRect | None = None
        self._hover_window_rect: QRect | None = None
        self._prefer_full_window: bool = False
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._refine_hover_region)
        self._locked_sel: QRect = QRect()
        self._cursor_pos: QPoint = QPoint(-1, -1)
        self._cached_qimage: QImage = captured.pixmap.toImage()
        self._cached_qimage.setDevicePixelRatio(1.0)

        self._snip_drag_handle: str | None = None
        self._snip_moving: bool = False
        self._snip_move_last: QPoint = QPoint()

        self._scene: MarkupScene | None = None
        self._view: MarkupView | None = None
        self._veil_item: QGraphicsPathItem | None = None
        self._chrome_item: _SnipChromeItem | None = None
        self._tools_bar: InlineToolBar | None = None
        self._props_bar: PropertiesBar | None = None
        self._tools_bar_user_moved: bool = False
        self._props_bar_user_moved: bool = False
        self._edit_safe_shortcuts: list[QShortcut] = []
        self._closing: bool = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(captured.virtual_rect)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # On Windows with mixed-DPI monitors, force exact physical virtual-screen bounds
        if self.captured.phys_virtual_rect is not None:
            import ctypes
            import sys
            if sys.platform == "win32":
                pr = self.captured.phys_virtual_rect
                HWND_TOPMOST = -1
                SWP_SHOWWINDOW = 0x0040
                ctypes.windll.user32.SetWindowPos(
                    int(self.winId()),
                    HWND_TOPMOST,
                    pr.left(),
                    pr.top(),
                    pr.width(),
                    pr.height(),
                    SWP_SHOWWINDOW,
                )

    def _overlay_scale(self) -> tuple[float, float]:
        if not self._cached_qimage.isNull() and self.width() > 0 and self.height() > 0:
            return (
                self._cached_qimage.width() / float(self.width()),
                self._cached_qimage.height() / float(self.height()),
            )
        dpr = max(0.25, float(self.captured.dpr))
        return dpr, dpr

    def _overlay_window_rects(self) -> list[QRect]:
        vsize = self.captured.virtual_rect.size()
        if (
            self.width() > 0
            and self.height() > 0
            and vsize.width() > 0
            and vsize.height() > 0
            and (self.width() != vsize.width() or self.height() != vsize.height())
        ):
            rx = self.width() / float(vsize.width())
            ry = self.height() / float(vsize.height())
            return [
                QRect(round(r.left() * rx), round(r.top() * ry), round(r.width() * rx), round(r.height() * ry))
                for r in self.captured.window_rects
            ]
        return self.captured.window_rects

    def _overlay_screen_rects(self) -> list[QRect]:
        if (
            self.captured.monitors
            and self.captured.phys_virtual_rect is not None
            and self.width() > 0
            and self.height() > 0
        ):
            pr = self.captured.phys_virtual_rect
            if pr.width() > 0 and pr.height() > 0:
                rx = self.width() / float(pr.width())
                ry = self.height() / float(pr.height())
                ox, oy = pr.left(), pr.top()
                return [
                    QRect(
                        round((m.phys_rect.left() - ox) * rx),
                        round((m.phys_rect.top() - oy) * ry),
                        round(m.phys_rect.width() * rx),
                        round(m.phys_rect.height() * ry),
                    )
                    for m in self.captured.monitors
                ]
        return self.captured.screen_rects

    def _monitor_rect_for_point(self, pt: QPoint) -> QRect:
        rects = self._overlay_screen_rects()
        for sr in rects:
            if sr.contains(pt):
                return QRect(sr)
        if rects:
            # Pick nearest monitor if point lies slightly outside or on an edge
            best = min(
                rects,
                key=lambda r: (pt.x() - r.center().x()) ** 2 + (pt.y() - r.center().y()) ** 2,
            )
            return QRect(best)
        return self.rect()

    def _monitor_info_for_overlay_point(self, pt: QPoint) -> MonitorGeometryInfo | None:
        monitors = self.captured.monitors
        if not monitors:
            return None
        pr = self.captured.phys_virtual_rect
        if pr is not None and self.width() > 0 and self.height() > 0:
            sx = pr.width() / float(self.width())
            sy = pr.height() / float(self.height())
            px = pr.left() + round(pt.x() * sx)
            py = pr.top() + round(pt.y() * sy)
            for m in monitors:
                if m.phys_rect.contains(px, py):
                    return m
            return min(
                monitors,
                key=lambda m: (px - m.phys_rect.center().x()) ** 2 + (py - m.phys_rect.center().y()) ** 2,
            )
        for m in monitors:
            if m.local_rect.contains(pt):
                return m
        return monitors[0]

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._view is not None:
            self._view.setGeometry(self.rect())
            sx, _sy = self._overlay_scale()
            self._view.set_zoom(1.0 / max(0.25, sx))
            self._sync_crop_visuals()
            self._position_bars()

    def _selection_rect(self) -> QRect:
        if self._phase == "annotating":
            return QRect(self._locked_sel)
        if self._dragging:
            return QRect(self._start_pos, self._current_pos).normalized().intersected(self.rect())
        if self._hover_rect is not None:
            return QRect(self._hover_rect)
        return QRect()

    def enterEvent(self, event) -> None:
        if self._phase == "selecting":
            self._cursor_pos = self.mapFromGlobal(self.cursor().pos())
            self._hover_rect = find_hovered_window_rect(self._overlay_window_rects(), self._cursor_pos)
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self._phase == "selecting" and not self._dragging:
            self._cursor_pos = QPoint(-1, -1)
            self._hover_rect = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._phase != "selecting":
            super().mousePressEvent(event)
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.controller.cancel()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._start_pos = event.position().toPoint()
            self._current_pos = self._start_pos
            self._cursor_pos = self._start_pos
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._phase != "selecting":
            super().mouseMoveEvent(event)
            return
        pos = event.position().toPoint()
        self._cursor_pos = pos
        if self._dragging:
            self._current_pos = pos
        else:
            win_r = find_hovered_window_rect(self._overlay_window_rects(), pos)
            self._hover_window_rect = win_r
            self._hover_rect = win_r
            if not self._prefer_full_window and win_r is not None:
                self._hover_timer.start(35)
        self.update()
        event.accept()

    def _find_hovered_window_and_hwnd(self, pos: QPoint) -> tuple[QRect | None, int]:
        hwnds = self.captured.window_hwnds or []
        for idx, r in enumerate(self._overlay_window_rects()):
            if r.contains(pos):
                hw = hwnds[idx] if idx < len(hwnds) else 0
                return QRect(r), hw
        return None, 0

    def _refine_hover_region(self) -> None:
        if self._phase != "selecting" or self._dragging or self._prefer_full_window:
            return
        if self._cursor_pos.x() < 0 or self._hover_window_rect is None:
            return
        dpr = max(0.25, float(self.captured.dpr))
        wr, hwnd = self._find_hovered_window_and_hwnd(self._cursor_pos)
        if wr is None:
            return

        # Try Windows UI Automation directly on the underlying HWND (Chrome, Antigravity, Explorer, etc.)
        if hwnd and self.captured.phys_virtual_rect is not None:
            pr = self.captured.phys_virtual_rect
            sx = pr.width() / max(1.0, float(self.width()))
            sy = pr.height() / max(1.0, float(self.height()))
            gx = pr.left() + round(self._cursor_pos.x() * sx)
            gy = pr.top() + round(self._cursor_pos.y() * sy)
            uia_r = find_uia_rect_at(hwnd, gx, gy)
            if uia_r is not None:
                local_uia = QRect(
                    round((uia_r.left() - pr.left()) / sx),
                    round((uia_r.top() - pr.top()) / sy),
                    round(uia_r.width() / sx),
                    round(uia_r.height() / sy),
                ).intersected(wr)
                if local_uia.width() >= 24 and local_uia.height() >= 20:
                    self._hover_rect = local_uia
                    self.update()
                    return

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._phase != "selecting":
            super().mouseReleaseEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._current_pos = event.position().toPoint()
            drag_rect = QRect(self._start_pos, self._current_pos).normalized().intersected(self.rect())
            self._dragging = False
            if drag_rect.width() >= 5 and drag_rect.height() >= 5:
                self._enter_annotating_mode(drag_rect)
                event.accept()
                return
            # Single click -> accept auto-highlighted window rect if present!
            if self._hover_rect is not None and self._hover_rect.width() >= 5 and self._hover_rect.height() >= 5:
                self._enter_annotating_mode(self._hover_rect)
                event.accept()
                return
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if self._phase == "selecting":
            if key == Qt.Key.Key_Escape:
                self.controller.cancel()
                event.accept()
                return
            if key == Qt.Key.Key_Tab:
                self._prefer_full_window = not self._prefer_full_window
                self._hover_rect = self._hover_window_rect
                if not self._prefer_full_window:
                    self._refine_hover_region()
                self.update()
                event.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F):
                target = (
                    self._monitor_rect_for_point(self._cursor_pos)
                    if self._cursor_pos.x() >= 0
                    else self.rect()
                )
                self._enter_annotating_mode(target)
                event.accept()
                return
        elif self._phase == "annotating":
            if (
                key == Qt.Key.Key_Shift
                and not event.isAutoRepeat()
                and self._scene is not None
                and self._scene.update_drag_modifiers(
                    event.modifiers() | Qt.KeyboardModifier.ShiftModifier
                )
            ):
                event.accept()
                return
            if key == Qt.Key.Key_Escape:
                if self._view is not None and self._view.is_editing_text():
                    self._view.commit_text_edit(clear_selection=False)
                    event.accept()
                    return
                if self._scene is not None and self._scene.handle_escape():
                    event.accept()
                    return
                self._do_copy()
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if (
            self._phase == "annotating"
            and event.key() == Qt.Key.Key_Shift
            and not event.isAutoRepeat()
            and self._scene is not None
            and self._scene.update_drag_modifiers(
                event.modifiers() & ~Qt.KeyboardModifier.ShiftModifier
            )
        ):
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ------------------------------------------------------------------
    # Inline Annotation Phase (with live 8-handle snip adjustment)
    # ------------------------------------------------------------------
    def _enter_annotating_mode(self, sel: QRect) -> None:
        self._phase = "annotating"
        self._locked_sel = QRect(sel).normalized().intersected(self.rect())
        self.setCursor(Qt.CursorShape.ArrowCursor)

        sx, _sy = self._overlay_scale()
        full_img = self._cached_qimage
        self._scene = MarkupScene(full_img, parent=self, overlay_mode=True)
        if self.settings is not None:
            self._scene.overflow_bg = self.settings.overflow_bg
            for tool in ToolType:
                if tool != ToolType.SELECT:
                    self._scene.set_tool_style(tool, self.settings.get_tool_default(tool))

        full_rect = QRectF(0.0, 0.0, float(full_img.width()), float(full_img.height()))
        self._scene.setSceneRect(full_rect)

        self._veil_item = QGraphicsPathItem()
        self._veil_item.setData(0, "overlay_chrome")
        self._veil_item.setZValue(-500.0)
        self._veil_item.setPen(QPen(Qt.PenStyle.NoPen))
        self._veil_item.setBrush(QBrush(QColor(0, 0, 0, 118)))
        self._scene.addItem(self._veil_item)

        self._chrome_item = _SnipChromeItem(sx)
        self._scene.addItem(self._chrome_item)

        self._view = MarkupView(self._scene, self)
        self._view.setFrameShape(QFrame.Shape.NoFrame)
        self._view.setGeometry(self.rect())
        self._view.set_overlay_transparent(True)
        self._view.set_zoom(1.0 / max(0.25, sx))
        self._view.viewport().installEventFilter(self)
        self._view.show()

        self._tools_bar_user_moved = False
        self._props_bar_user_moved = False

        self._tools_bar = InlineToolBar(self)
        self._tools_bar.tool_selected.connect(self._scene.set_active_tool)
        self._tools_bar.undo_requested.connect(self._scene.undo_stack.undo)
        self._tools_bar.redo_requested.connect(self._scene.undo_stack.redo)
        self._tools_bar.pin_requested.connect(self._do_pin)
        self._tools_bar.save_requested.connect(self._do_save)
        self._tools_bar.set_email_format(self.settings.email_format if self.settings else "png")
        self._tools_bar.email_requested.connect(self._do_email)
        self._tools_bar.copy_requested.connect(self._do_copy)
        self._tools_bar.cancel_requested.connect(self.controller.cancel)
        self._tools_bar.help_action_requested.connect(self._on_help_action_requested)
        self._tools_bar.set_drag_bounds_resolver(self._clamp_bar_drag_pos)
        self._tools_bar.user_moved.connect(lambda _pt: self._mark_bar_user_moved("tools"))
        self._tools_bar.reset_position_requested.connect(lambda: self._reset_bar_position("tools"))

        self._props_bar = PropertiesBar(self, draggable=True)
        self._props_bar.setStyleSheet(
            "QFrame#PropertiesBar {"
            " background-color: rgba(24, 27, 33, 248);"
            " border: 1px solid #3F4756;"
            " border-radius: 2px;"
            "}"
            "QFrame#PropertiesBar QSpinBox, QFrame#PropertiesBar QDoubleSpinBox,"
            " QFrame#PropertiesBar QComboBox {"
            " border-radius: 2px; padding: 1px 4px; min-height: 20px;"
            "}"
            "QFrame#PropertiesBar QSpinBox, QFrame#PropertiesBar QDoubleSpinBox {"
            " padding-right: 16px;"
            "}"
            "QFrame#PropertiesBar QToolButton { border-radius: 1px; }"
            "QFrame#PropertiesBar QPushButton { border-radius: 2px; padding: 2px 8px; }"
            "QFrame#PropertiesBar QCheckBox::indicator { border-radius: 1px; }"
        )
        self._props_bar.style_edited.connect(self._scene.apply_style_to_selection_or_active)
        self._props_bar.set_default_requested.connect(self._on_set_default)
        self._props_bar.reset_default_requested.connect(self._on_reset_default)
        self._props_bar.sequence_next_changed.connect(self._scene.set_next_sequence_number)
        self._props_bar.add_leader_requested.connect(self._on_add_leader_requested)
        self._props_bar.remove_leader_requested.connect(self._on_remove_leader_requested)
        self._props_bar.set_drag_bounds_resolver(self._clamp_bar_drag_pos)
        self._props_bar.user_moved.connect(lambda _pt: self._mark_bar_user_moved("props"))
        self._props_bar.reset_position_requested.connect(lambda: self._reset_bar_position("props"))

        self._scene.tool_changed.connect(self._on_tool_changed)
        self._scene.selection_changed_items.connect(lambda _items: self._refresh_props())
        self._scene.sequence_number_changed.connect(self._props_bar.set_sequence_next)
        self._scene.undo_stack.canUndoChanged.connect(self._tools_bar.btn_undo.setEnabled)
        self._scene.undo_stack.canRedoChanged.connect(self._tools_bar.btn_redo.setEnabled)
        self._scene.undo_stack.indexChanged.connect(lambda _idx: self._refresh_props())
        self._view.set_default_from_item_requested.connect(self._on_set_default_from_item)
        self._view.editing_text_changed.connect(self._on_editing_text_changed)

        sc_copy = QShortcut(QKeySequence("Ctrl+C"), self)
        sc_copy.activated.connect(self._do_copy)
        sc_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        sc_undo.activated.connect(self._scene.undo_stack.undo)
        sc_redo = QShortcut(QKeySequence("Ctrl+Y"), self)
        sc_redo.activated.connect(self._scene.undo_stack.redo)
        sc_redo2 = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        sc_redo2.activated.connect(self._scene.undo_stack.redo)
        self._edit_safe_shortcuts = [sc_copy, sc_undo, sc_redo, sc_redo2]

        sc_save = QShortcut(QKeySequence("Ctrl+S"), self)
        sc_save.activated.connect(self._do_save)
        sc_email = QShortcut(QKeySequence("Ctrl+M"), self)
        sc_email.activated.connect(lambda: self._do_email(""))
        sc_pin = QShortcut(QKeySequence("Ctrl+P"), self)
        sc_pin.activated.connect(self._do_pin)

        self._scene.set_active_tool(ToolType.SELECT)
        self._on_tool_changed(ToolType.SELECT)

        self._sync_crop_visuals()
        self._tools_bar.show()
        self._props_bar.show()
        self._tools_bar.raise_()
        self._props_bar.raise_()
        self._position_bars()

        self.activateWindow()
        self._view.setFocus()
        self.update()

    def _sync_crop_visuals(self) -> None:
        if self._scene is None:
            return
        sx, sy = self._overlay_scale()
        crop = QRectF(
            self._locked_sel.left() * sx,
            self._locked_sel.top() * sy,
            self._locked_sel.width() * sx,
            self._locked_sel.height() * sy,
        )
        full_rect = QRectF(
            0.0,
            0.0,
            float(self._cached_qimage.width()),
            float(self._cached_qimage.height()),
        )
        self._scene.set_crop_rect(crop)

        if self._veil_item is not None:
            veil = QPainterPath()
            veil.addRect(full_rect)
            hole = QPainterPath()
            hole.addRect(crop)
            self._veil_item.setPath(veil.subtracted(hole))

        if self._chrome_item is not None:
            self._chrome_item.set_rects(crop, full_rect)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if self._view is not None and obj is self._view.viewport() and self._phase == "annotating":
            if self._view.is_editing_text():
                return super().eventFilter(obj, event)
            etype = event.type()
            if etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    pos = event.position().toPoint()
                    hid = hit_test_snip_handle(self._locked_sel, pos, radius=11)
                    if hid is not None:
                        self._snip_drag_handle = hid
                        return True
                    if (
                        self._scene is not None
                        and self._scene.active_tool == ToolType.SELECT
                        and self._locked_sel.contains(pos)
                    ):
                        scene_pos = self._view.mapToScene(pos)
                        if (
                            self._scene._top_handle_at(scene_pos) is None
                            and self._scene._top_markup_at(scene_pos) is None
                        ):
                            self._snip_moving = True
                            self._snip_move_last = pos
                            self._view.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
                            return True

            elif etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                pos = event.position().toPoint()
                if self._snip_drag_handle is not None:
                    self._locked_sel = resize_snip_rect(
                        self._locked_sel, self._snip_drag_handle, pos, self.rect(), min_size=20
                    )
                    self._sync_crop_visuals()
                    self._position_bars()
                    return True
                if self._snip_moving:
                    delta = pos - self._snip_move_last
                    self._snip_move_last = pos
                    moved = self._locked_sel.translated(delta)
                    if moved.left() < 0:
                        moved.moveLeft(0)
                    if moved.top() < 0:
                        moved.moveTop(0)
                    if moved.right() > self.rect().right():
                        moved.moveRight(self.rect().right())
                    if moved.bottom() > self.rect().bottom():
                        moved.moveBottom(self.rect().bottom())
                    self._locked_sel = moved
                    self._sync_crop_visuals()
                    self._position_bars()
                    return True
                hid = hit_test_snip_handle(self._locked_sel, pos, radius=11)
                if hid is not None:
                    self._view.viewport().setCursor(_HANDLE_CURSORS[hid])
                elif not self._view._space_down and not self._view._panning:
                    self._view.viewport().setCursor(Qt.CursorShape.ArrowCursor)

            elif etype == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    if self._snip_drag_handle is not None:
                        self._snip_drag_handle = None
                        return True
                    if self._snip_moving:
                        self._snip_moving = False
                        self._view.viewport().setCursor(Qt.CursorShape.ArrowCursor)
                        return True
        return super().eventFilter(obj, event)

    def prepare_close(self) -> None:
        """Detach scene/bars and silence signals so teardown never touches deleted C++ objects."""
        if self._closing:
            return
        self._closing = True
        try:
            self._hover_timer.stop()
        except RuntimeError:
            pass
        scene = self._scene
        if scene is not None and shiboken6.isValid(scene):
            scene.blockSignals(True)
            if shiboken6.isValid(scene.undo_stack):
                scene.undo_stack.blockSignals(True)
        if self._view is not None and shiboken6.isValid(self._view):
            self._view.blockSignals(True)
        self._scene = None
        self._props_bar = None
        self._tools_bar = None

    def closeEvent(self, event) -> None:
        self.prepare_close()
        super().closeEvent(event)

    def _on_editing_text_changed(self, editing: bool) -> None:
        if self._closing:
            return
        for sc in self._edit_safe_shortcuts:
            if shiboken6.isValid(sc):
                sc.setEnabled(not editing)

    def _on_tool_changed(self, tool: ToolType) -> None:
        if self._tools_bar is not None:
            self._tools_bar.set_active_tool(tool)
        self._refresh_props()

    def _refresh_props(self) -> None:
        if (
            self._closing
            or self._scene is None
            or self._props_bar is None
            or not shiboken6.isValid(self._scene)
            or not shiboken6.isValid(self._props_bar)
        ):
            return
        selected = self._scene.selected_markup_items()
        if selected:
            primary = selected[0]
            single = len(selected) == 1
            can_add_ld = single and isinstance(primary, (CalloutItem, TextBoxItem))
            can_rm_ld = can_add_ld and primary.can_remove_leader()
            has_ld = single and isinstance(primary, TextBoxItem) and len(primary.leaders) > 0
            self._props_bar.set_context(
                primary.tool_type,
                primary.style,
                selected_mode=True,
                can_add_leader=can_add_ld,
                can_remove_leader=can_rm_ld,
                has_leaders=has_ld,
            )
        else:
            tool = self._scene.active_tool
            self._props_bar.set_context(tool, self._scene.get_active_style(tool), selected_mode=False)
        self._props_bar.set_sequence_next(self._scene.next_sequence_number)
        self._position_bars()

    def _on_add_leader_requested(self) -> None:
        if self._closing or self._scene is None or self._view is None:
            return
        if self._view.is_editing_text():
            self._view.commit_text_edit(clear_selection=False)
        vp_pt = self._view.viewport().mapFromGlobal(self.cursor().pos())
        init_tip = self._view.mapToScene(vp_pt) if self._view.viewport().rect().contains(vp_pt) else None
        if self._scene.start_add_leader(initial_tip=init_tip):
            self._view.setFocus()
            self._refresh_props()

    def _on_remove_leader_requested(self) -> None:
        if self._closing or self._scene is None or self._view is None:
            return
        if self._view.is_editing_text():
            self._view.commit_text_edit(clear_selection=False)
        if self._scene.remove_selected_leader():
            self._view.setFocus()
            self._refresh_props()

    def _mark_bar_user_moved(self, which: str) -> None:
        if which == "tools":
            self._tools_bar_user_moved = True
        else:
            self._props_bar_user_moved = True

    def _reset_bar_position(self, which: str) -> None:
        if which == "tools":
            self._tools_bar_user_moved = False
        else:
            self._props_bar_user_moved = False
        self._position_bars()

    def _clamp_bar_drag_pos(
        self,
        desired_pos: QPoint,
        bar_size: QSize,
        cursor_pos: QPoint,
    ) -> QPoint:
        rects = self._overlay_screen_rects()
        if len(rects) <= 1:
            return clamp_bar_position(
                desired_pos,
                bar_size,
                self._monitor_rect_for_point(cursor_pos),
                margin=4,
            )
        cand = clamp_bar_position(desired_pos, bar_size, self.rect(), margin=4)
        cand_rect = QRect(cand, bar_size)
        center_pt = cand_rect.center()
        grip_pt = cand + QPoint(8, bar_size.height() // 2)
        if any(r.contains(center_pt) or r.contains(grip_pt) for r in rects):
            return cand
        return clamp_bar_position(
            desired_pos,
            bar_size,
            self._monitor_rect_for_point(cursor_pos),
            margin=4,
        )

    def _position_bars(self) -> None:
        if (
            self._closing
            or self._tools_bar is None
            or self._props_bar is None
            or not shiboken6.isValid(self._tools_bar)
            or not shiboken6.isValid(self._props_bar)
        ):
            return
        self._tools_bar.adjustSize()
        self._props_bar.adjustSize()
        mon_rect = self._monitor_rect_for_point(self._locked_sel.center())
        default_max_w = max(200, mon_rect.width() - 16)

        t_center = self._tools_bar.geometry().center()
        t_mon = self._monitor_rect_for_point(t_center) if self._tools_bar_user_moved else mon_rect
        t_max_w = max(200, t_mon.width() - 16) if self._tools_bar_user_moved else default_max_w

        p_center = self._props_bar.geometry().center()
        p_mon = self._monitor_rect_for_point(p_center) if self._props_bar_user_moved else mon_rect
        p_max_w = max(200, p_mon.width() - 16) if self._props_bar_user_moved else default_max_w

        tools_sz = QSize(min(self._tools_bar.sizeHint().width(), t_max_w), self._tools_bar.height())
        props_sz = QSize(min(self._props_bar.sizeHint().width(), p_max_w), self._props_bar.height())
        self._tools_bar.resize(tools_sz)
        self._props_bar.resize(props_sz)

        # Clamp bars inside the active monitor so they never straddle a bezel gap
        t_pos, p_pos = compute_inline_bar_positions(
            mon_rect,
            self._locked_sel.intersected(mon_rect) if self._locked_sel.intersects(mon_rect) else self._locked_sel,
            tools_sz,
            props_sz,
        )
        if self._tools_bar_user_moved:
            self._tools_bar.move(self._clamp_bar_drag_pos(self._tools_bar.pos(), tools_sz, t_center))
        else:
            self._tools_bar.move(t_pos)

        if self._props_bar_user_moved:
            self._props_bar.move(self._clamp_bar_drag_pos(self._props_bar.pos(), props_sz, p_center))
        else:
            self._props_bar.move(p_pos)

    def _on_set_default(self, tool: ToolType, style: MarkupStyle) -> None:
        if self.settings is not None:
            self.settings.set_tool_default(tool, style)
        if self._scene is not None:
            self._scene.set_tool_style(tool, style)

    def _on_reset_default(self, tool: ToolType) -> None:
        if self.settings is None or self._scene is None:
            return
        style = self.settings.reset_tool_default(tool)
        self._scene.set_tool_style(tool, style)
        self._refresh_props()

    def _on_set_default_from_item(self, item: BaseMarkupItem) -> None:
        self._on_set_default(item.tool_type, item.style)

    def _commit_if_editing(self) -> None:
        if self._view is not None and self._view.is_editing_text():
            self._view.commit_text_edit()

    def _do_copy(self) -> None:
        if self._scene is None:
            return
        self._commit_if_editing()
        doc = self._scene.serialize_document()
        img = self._scene.render_export_image()
        self.controller.finish_copy(img, doc=doc)

    def _do_save(self) -> None:
        if self._scene is None:
            return
        self._commit_if_editing()
        doc = self._scene.serialize_document()
        img = self._scene.render_export_image()
        self.controller.finish_save(img, doc=doc)

    def _do_email(self, fmt_override: str = "") -> None:
        if self._scene is None:
            return
        self._commit_if_editing()
        doc = self._scene.serialize_document()
        img = self._scene.render_export_image()
        self.controller.finish_email(img, fmt_override, doc=doc)

    def _on_help_action_requested(self, action_id: str) -> None:
        if self._scene is not None and len(self._scene.markup_items()) > 0:
            ans = QMessageBox.question(
                self,
                "Discard Unsaved Markups?",
                "Opening this option will close the snip overlay and discard your current markups.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.controller.finish_menu_action(action_id)

    def _do_pin(self) -> None:
        if self._scene is None:
            return
        self._commit_if_editing()
        img = self._scene.render_export_image()
        doc = self._scene.serialize_document()
        exp_rect, _ = self._scene.current_export_rect()
        pr = self.captured.phys_virtual_rect
        gx_phys = (pr.left() + round(exp_rect.left())) if pr is not None else 0
        gy_phys = (pr.top() + round(exp_rect.top())) if pr is not None else 0
        mon: MonitorGeometryInfo | None = None
        if pr is not None and self.captured.monitors:
            mon = next(
                (m for m in self.captured.monitors if m.phys_rect.contains(gx_phys, gy_phys)),
                None,
            )
        if mon is None:
            mon = self._monitor_info_for_overlay_point(self._locked_sel.center())
        if mon is not None and pr is not None:
            mon_dpr = max(0.25, float(mon.dpr))
            pin_pos = mon.qt_rect.topLeft() + QPoint(
                round((gx_phys - mon.phys_rect.left()) / mon_dpr),
                round((gy_phys - mon.phys_rect.top()) / mon_dpr),
            )
        else:
            mon_dpr = max(0.25, float(self.captured.dpr))
            pin_pos = self.captured.virtual_rect.topLeft() + QPoint(
                round(exp_rect.left() / mon_dpr),
                round(exp_rect.top() / mon_dpr),
            )
        self.controller.finish_pin(img, doc, pin_pos, mon_dpr)

    # ------------------------------------------------------------------
    # Painting (selecting phase only — annotating phase paints via MarkupView)
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:
        if self._phase == "annotating":
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.drawPixmap(self.rect(), self.captured.pixmap)

        sel = self._selection_rect()
        is_auto_hover = not self._dragging and self._hover_rect is not None

        veil = QPainterPath()
        veil.addRect(QRectF(self.rect()))
        if not sel.isEmpty():
            hole = QPainterPath()
            hole.addRect(QRectF(sel))
            veil = veil.subtracted(hole)
        painter.fillPath(veil, QColor(0, 0, 0, 118))

        if not self._dragging and self._cursor_pos.x() >= 0 and not is_auto_hover:
            guide_pen = QPen(QColor(59, 130, 246, 140), 1.0, Qt.PenStyle.DashLine)
            painter.setPen(guide_pen)
            painter.drawLine(self._cursor_pos.x(), 0, self._cursor_pos.x(), self.height())
            painter.drawLine(0, self._cursor_pos.y(), self.width(), self._cursor_pos.y())

        if not sel.isEmpty():
            border_col = QColor("#38BDF8") if is_auto_hover else QColor("#2563EB")
            painter.setPen(QPen(border_col, 2.5 if is_auto_hover else 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(sel).adjusted(0.5, 0.5, -0.5, -0.5))

            if self._dragging:
                painter.setBrush(QColor("#2563EB"))
                painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
                for pt in snip_handle_points(sel).values():
                    painter.drawEllipse(QPointF(pt), 4.5, 4.5)

            sx, sy = self._overlay_scale()
            phys_w = round(sel.width() * sx)
            phys_h = round(sel.height() * sy)
            badge_text = f"{phys_w} × {phys_h} px" + ("  (Click to select)" if is_auto_hover else "")
            badge_font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            painter.setFont(badge_font)
            fm = painter.fontMetrics()
            bw = fm.horizontalAdvance(badge_text) + 16
            bh = fm.height() + 8
            bx = sel.left()
            by = sel.top() - bh - 6 if sel.top() - bh - 6 >= 4 else sel.top() + 6
            bx = max(4, min(self.width() - bw - 4, bx))
            by = max(4, min(self.height() - bh - 4, by))
            badge_rect = QRectF(bx, by, bw, bh)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(17, 24, 39, 225))
            painter.drawRoundedRect(badge_rect, 4.0, 4.0)
            painter.setPen(QColor("#F9FAFB"))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

        if self._cursor_pos.x() >= 0 and self.rect().contains(self._cursor_pos):
            self._paint_magnifier(painter, self._cursor_pos)

        painter.end()

    def _paint_magnifier(self, painter: QPainter, cursor: QPoint) -> None:
        loupe_size = 128
        footer_h = 38
        total_h = loupe_size + footer_h
        offset = 22

        mon = self._monitor_rect_for_point(cursor)
        lx = cursor.x() + offset
        ly = cursor.y() + offset
        if lx + loupe_size + 8 > mon.right():
            lx = cursor.x() - loupe_size - offset
        if ly + total_h + 8 > mon.bottom():
            ly = cursor.y() - total_h - offset
        lx = max(mon.left() + 6, lx)
        ly = max(mon.top() + 6, ly)

        box = QRectF(lx, ly, loupe_size, total_h)
        zoom_area = QRectF(lx, ly, loupe_size, loupe_size)

        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(box, 8.0, 8.0)
        painter.setClipPath(clip)

        sx, sy = self._overlay_scale()
        px = round(cursor.x() * sx)
        py = round(cursor.y() * sy)
        sample_half = 16
        src = QRect(px - sample_half, py - sample_half, sample_half * 2, sample_half * 2)
        painter.fillRect(zoom_area, QColor("#111827"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawPixmap(zoom_area, self.captured.pixmap, QRectF(src))

        cx = lx + loupe_size / 2.0
        cy = ly + loupe_size / 2.0
        painter.setPen(QPen(QColor("#3B82F6"), 1.5))
        painter.drawLine(QPointF(lx, cy), QPointF(lx + loupe_size, cy))
        painter.drawLine(QPointF(cx, ly), QPointF(cx, ly + loupe_size))
        painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(cx - 2.0, cy - 2.0, 4.0, 4.0))

        footer = QRectF(lx, ly + loupe_size, loupe_size, footer_h)
        painter.fillRect(footer, QColor(17, 24, 39, 238))
        img_px = max(0, min(self._cached_qimage.width() - 1, px))
        img_py = max(0, min(self._cached_qimage.height() - 1, py))
        pixel_col = self._cached_qimage.pixelColor(img_px, img_py)
        hex_str = pixel_col.name().upper()

        painter.setPen(QColor("#9CA3AF"))
        painter.setFont(QFont("Consolas", 8))
        painter.drawText(
            QRectF(lx + 8, ly + loupe_size + 3, loupe_size - 16, 15),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"X:{px}  Y:{py}",
        )
        swatch = QRectF(lx + 8, ly + loupe_size + 20, 11, 11)
        painter.setPen(QPen(QColor("#FFFFFF"), 1.0))
        painter.setBrush(pixel_col)
        painter.drawRect(swatch)
        painter.setPen(QColor("#F9FAFB"))
        painter.drawText(
            QRectF(lx + 24, ly + loupe_size + 18, loupe_size - 30, 16),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            hex_str,
        )
        painter.restore()

        painter.save()
        painter.setPen(QPen(QColor("#4B5563"), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(box, 8.0, 8.0)
        painter.restore()


MAX_SNIP_STACK_DEPTH = 3


def _extract_overlay_highlight_rects(
    overlay: ScreenSnipOverlay,
    virtual_rect: QRect,
) -> list[QRect]:
    """Return mapped highlightable rects (Properties Bar, Toolbar, locked snip) from an active overlay."""
    ow = max(1, overlay.width())
    oh = max(1, overlay.height())
    vw = max(1, virtual_rect.width())
    vh = max(1, virtual_rect.height())
    bounds = QRect(0, 0, vw, vh)

    def _map_rect(r: QRect) -> QRect:
        return QRect(
            round(r.left() * vw / float(ow)),
            round(r.top() * vh / float(oh)),
            round(r.width() * vw / float(ow)),
            round(r.height() * vh / float(oh)),
        ).intersected(bounds)

    results: list[QRect] = []
    for bar in (overlay._props_bar, overlay._tools_bar):
        if bar is not None and shiboken6.isValid(bar) and bar.isVisible():
            mapped = _map_rect(bar.geometry())
            if mapped.width() >= 12 and mapped.height() >= 12:
                results.append(mapped)
    if overlay._phase == "annotating" and not overlay._locked_sel.isEmpty():
        mapped_sel = _map_rect(overlay._locked_sel)
        if mapped_sel.width() >= 12 and mapped_sel.height() >= 12:
            results.append(mapped_sel)
    return results


class SnipSessionController(QObject):
    """Coordinates the unified multi-monitor inline snip overlay (including nested snip-a-snip)."""

    copied = Signal(QImage)
    pinned = Signal(QImage, dict, QPoint, float)
    save_requested = Signal(QImage)
    email_requested = Signal(QImage, str)
    snip_recorded = Signal(dict, QImage, str)
    menu_action_requested = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        settings: SettingsManager | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self._overlay: ScreenSnipOverlay | None = None
        self._paused_overlays: list[ScreenSnipOverlay] = []
        self._active: bool = False

    def is_active(self) -> bool:
        return self._active

    def can_start_snip(self) -> bool:
        return not self._active or (1 + len(self._paused_overlays)) < MAX_SNIP_STACK_DEPTH

    def start(self) -> None:
        if not self.can_start_snip():
            return
        prev_overlay = self._overlay if (self._active and self._overlay is not None) else None
        if prev_overlay is not None and shiboken6.isValid(prev_overlay):
            try:
                prev_overlay._hover_timer.stop()
            except RuntimeError:
                pass
            prev_overlay.repaint()
            QApplication.processEvents()
        else:
            prev_overlay = None

        desktop = capture_virtual_desktop()
        if desktop is None:
            if prev_overlay is None:
                self.cancelled.emit()
            return

        if prev_overlay is not None:
            nested_rects = _extract_overlay_highlight_rects(prev_overlay, desktop.virtual_rect)
            desktop.window_rects = nested_rects
            desktop.window_hwnds = [0] * len(nested_rects)
            popup = QApplication.activePopupWidget()
            while popup is not None:
                popup.close()
                popup = QApplication.activePopupWidget()
            prev_overlay.hide()
            self._paused_overlays.append(prev_overlay)

        self._active = True
        ov = ScreenSnipOverlay(desktop, self, settings=self.settings)
        if QApplication.activeModalWidget() is not None:
            ov.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._overlay = ov
        ov.show()
        ov.raise_()
        ov.activateWindow()

    def _destroy_overlay_widget(self, ov: ScreenSnipOverlay | None) -> None:
        if ov is not None and shiboken6.isValid(ov):
            ov.prepare_close()
            try:
                ov._hover_timer.stop()
            except RuntimeError:
                pass
            ov.hide()
            ov._cached_qimage = QImage()
            ov.close()
            ov.deleteLater()

    def _close_overlay(self) -> None:
        self._destroy_overlay_widget(self._overlay)
        self._overlay = None
        for paused in self._paused_overlays:
            self._destroy_overlay_widget(paused)
        self._paused_overlays.clear()
        clear_uia_cache()
        self._active = False

    def finish_menu_action(self, action_id: str) -> None:
        if not self._active:
            return
        self._close_overlay()
        QTimer.singleShot(40, lambda: self.menu_action_requested.emit(action_id))

    def finish_copy(self, image: QImage, doc: dict[str, Any] | None = None) -> None:
        if not self._active:
            return
        self._close_overlay()
        if doc is not None:
            self.snip_recorded.emit(doc, image, "copy")
        self.copied.emit(image)

    def finish_save(self, image: QImage, doc: dict[str, Any] | None = None) -> None:
        if not self._active:
            return
        self._close_overlay()
        if doc is not None:
            self.snip_recorded.emit(doc, image, "save")
        self.save_requested.emit(image)

    def finish_email(
        self,
        image: QImage,
        fmt_override: str = "",
        doc: dict[str, Any] | None = None,
    ) -> None:
        if not self._active:
            return
        self._close_overlay()
        if doc is not None:
            self.snip_recorded.emit(doc, image, "email")
        self.email_requested.emit(image, fmt_override)

    def finish_pin(
        self,
        image: QImage,
        doc_state: dict[str, Any],
        global_pos: QPoint,
        dpr: float,
    ) -> None:
        if not self._active:
            return
        self._close_overlay()
        self.snip_recorded.emit(doc_state, image, "pin")
        self.pinned.emit(image, doc_state, global_pos, dpr)

    def cancel(self) -> None:
        if not self._active:
            return
        self._destroy_overlay_widget(self._overlay)
        self._overlay = None
        while self._paused_overlays:
            resumed = self._paused_overlays.pop()
            if shiboken6.isValid(resumed):
                self._overlay = resumed
                self._active = True
                resumed.show()
                resumed.raise_()
                resumed.activateWindow()
                if resumed._view is not None and shiboken6.isValid(resumed._view):
                    resumed._view.setFocus()
                return
        clear_uia_cache()
        self._active = False
        self.cancelled.emit()
