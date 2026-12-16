from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QMenu,
    QToolButton,
    QWidget,
)

from snip_and_mark.config.style import TOOL_DISPLAY_NAMES, TOOL_SHORTCUTS, ToolType
from snip_and_mark.ui.help_menu import HelpMenuButton
from snip_and_mark.ui.icons import make_tool_icon

INLINE_TOOL_ORDER: list[ToolType] = [
    ToolType.SELECT,
    ToolType.CALLOUT,
    ToolType.CLOUD,
    ToolType.CLOUD_PLUS,
    ToolType.ARROW,
    ToolType.LINE,
    ToolType.POLYLINE,
    ToolType.RECT,
    ToolType.ELLIPSE,
    ToolType.HIGHLIGHTER,
    ToolType.PEN,
    ToolType.TEXTBOX,
    ToolType.SEQUENCE,
    ToolType.BLUR,
]


def _clamp(val: int, lo: int, hi: int) -> int:
    if hi < lo:
        return lo
    return max(lo, min(hi, val))


def clamp_bar_position(pos: QPoint, bar_size: QSize, bounds: QRect, margin: int = 4) -> QPoint:
    """Clamp a floating bar top-left `pos` so it stays inside `bounds` with `margin`."""
    min_x = bounds.left() + margin
    max_x = bounds.right() - bar_size.width() - margin
    min_y = bounds.top() + margin
    max_y = bounds.bottom() - bar_size.height() - margin
    return QPoint(_clamp(pos.x(), min_x, max_x), _clamp(pos.y(), min_y, max_y))


def compute_inline_bar_positions(
    screen_rect: QRect,
    sel_rect: QRect,
    tools_size: QSize,
    props_size: QSize,
    gap: int = 6,
    margin: int = 8,
) -> tuple[QPoint, QPoint]:
    """Compute best-fit (tools_pos, props_pos) inside `screen_rect` around `sel_rect`.

    Default layout:
    - Tools bar below `sel_rect`
    - Properties bar above `sel_rect` (opposite side)

    Dynamic adjustments:
    - If snip is too close to the bottom edge, Tools flips above `sel_rect` and
      Properties moves below `sel_rect` (or stacks above Tools if there is room).
    - If snip is too close to the top edge, Properties stacks below Tools when room permits.
    - If either side is still off-screen (e.g. full-screen snip),
      the bar docks cleanly inside `sel_rect` so neither bar ever leaves the screen.
    """
    tw, th = tools_size.width(), tools_size.height()
    pw, ph = props_size.width(), props_size.height()

    min_x_t = screen_rect.left() + margin
    max_x_t = screen_rect.right() - tw - margin
    min_y_t = screen_rect.top() + margin
    max_y_t = screen_rect.bottom() - th - margin

    min_x_p = screen_rect.left() + margin
    max_x_p = screen_rect.right() - pw - margin
    min_y_p = screen_rect.top() + margin
    max_y_p = screen_rect.bottom() - ph - margin

    fits_tools_below = (sel_rect.bottom() + gap + th) <= (screen_rect.bottom() - margin)
    fits_tools_above = (sel_rect.top() - gap - th) >= (screen_rect.top() + margin)

    if fits_tools_below:
        tools_y = sel_rect.bottom() + gap
        tools_side = "below"
    elif fits_tools_above:
        tools_y = sel_rect.top() - gap - th
        tools_side = "above"
    else:
        # Full-screen or tall snip: dock tools inside bottom edge
        tools_y = sel_rect.bottom() - th - margin
        tools_side = "inside_bottom"

    # Place Properties bar on the opposite side of Tools, or stack outside snip before docking inside
    if tools_side == "below":
        if (sel_rect.top() - gap - ph) >= (screen_rect.top() + margin):
            props_y = sel_rect.top() - gap - ph
        elif (tools_y + th + gap + ph) <= (screen_rect.bottom() - margin):
            props_y = tools_y + th + gap
        else:
            props_y = sel_rect.top() + margin
    elif tools_side == "inside_bottom":
        if (sel_rect.top() - gap - ph) >= (screen_rect.top() + margin):
            props_y = sel_rect.top() - gap - ph
        else:
            props_y = sel_rect.top() + margin
    else:
        # Tools flipped to top -> try Properties below, else stacked above Tools, else inside bottom
        if (sel_rect.bottom() + gap + ph) <= (screen_rect.bottom() - margin):
            props_y = sel_rect.bottom() + gap
        elif (tools_y - gap - ph) >= (screen_rect.top() + margin):
            props_y = tools_y - gap - ph
        else:
            props_y = sel_rect.bottom() - ph - margin

    tools_x = _clamp(sel_rect.right() - tw + 1, min_x_t, max_x_t)
    props_x = _clamp(sel_rect.left(), min_x_p, max_x_p)
    tools_y = _clamp(tools_y, min_y_t, max_y_t)
    props_y = _clamp(props_y, min_y_p, max_y_p)

    return QPoint(tools_x, tools_y), QPoint(props_x, props_y)


class BarDragController:
    """Shared drag state and parent-relative clamping for floating overlay bars."""

    def __init__(self, bar: QWidget) -> None:
        self.bar = bar
        self.bounds_resolver: Callable[[QPoint, QSize, QPoint], QPoint] | None = None
        self.dragging: bool = False
        self.offset: QPoint = QPoint()

    def begin(self, global_pos: QPoint) -> bool:
        parent = self.bar.parentWidget()
        if parent is None:
            return False
        self.offset = parent.mapFromGlobal(global_pos) - self.bar.pos()
        self.dragging = True
        self.bar.raise_()
        self.bar.setCursor(Qt.CursorShape.ClosedHandCursor)
        return True

    def update(self, global_pos: QPoint) -> QPoint | None:
        if not self.dragging:
            return None
        parent = self.bar.parentWidget()
        if parent is None:
            return None
        cursor_in_parent = parent.mapFromGlobal(global_pos)
        desired = cursor_in_parent - self.offset
        if self.bounds_resolver is not None:
            clamped = self.bounds_resolver(desired, self.bar.size(), cursor_in_parent)
        else:
            clamped = clamp_bar_position(desired, self.bar.size(), parent.rect(), margin=4)
        self.bar.move(clamped)
        return clamped

    def end(self) -> bool:
        was_dragging = self.dragging
        self.dragging = False
        self.bar.unsetCursor()
        return was_dragging


class DragGripHandle(QWidget):
    """Compact 2x3 dotted drag grip for repositioning a floating overlay bar."""

    reset_requested = Signal()

    def __init__(self, target_bar: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent or target_bar)
        self._target_bar = target_bar
        self._hovered: bool = False
        self._pressed: bool = False
        self.setFixedWidth(12)
        self.setMinimumHeight(20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Drag to move (double-click to reset position)")

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self._target_bar._begin_drag(event.globalPosition().toPoint())
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pressed:
            self._target_bar._update_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._target_bar._end_drag()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._target_bar._end_drag()
            self.reset_requested.emit()
            self.update()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._hovered or self._pressed:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1.0, 2.0, -1.0, -2.0), 1.5, 1.5)
        dot_col = QColor("#D1D5DB") if (self._hovered or self._pressed) else QColor("#6B7280")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_col)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        dx = 2.1
        dy = 3.8
        r = 1.15
        for row in (-1, 0, 1):
            for col in (-1, 1):
                p.drawEllipse(QRectF(cx + col * dx - r, cy + row * dy - r, r * 2.0, r * 2.0))
        p.end()


class InlineToolBar(QFrame):
    """Compact floating toolbar with vector markup tools and quick actions."""

    tool_selected = Signal(object)
    undo_requested = Signal()
    redo_requested = Signal()
    pin_requested = Signal()
    save_requested = Signal()
    email_requested = Signal(str)
    copy_requested = Signal()
    cancel_requested = Signal()
    help_action_requested = Signal(str)
    user_moved = Signal(QPoint)
    reset_position_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InlineToolBar")
        self.setStyleSheet(
            "QFrame#InlineToolBar {"
            " background-color: rgba(24, 27, 33, 248);"
            " border: 1px solid #3F4756;"
            " border-radius: 2px;"
            "}"
            "QFrame#InlineToolBar QToolButton {"
            " background-color: transparent;"
            " border: 1px solid transparent;"
            " border-radius: 1px;"
            " padding: 2px;"
            "}"
            "QFrame#InlineToolBar QToolButton:hover {"
            " background-color: #2E3440;"
            " border: 1px solid #4B5563;"
            "}"
            "QFrame#InlineToolBar QToolButton:pressed {"
            " background-color: #3B4252;"
            "}"
            "QFrame#InlineToolBar QToolButton:checked {"
            " background-color: #2563EB;"
            " border: 1px solid #60A5FA;"
            "}"
            "QFrame#InlineToolBar QToolButton:disabled {"
            " background-color: transparent;"
            " border: 1px solid transparent;"
            "}"
        )
        self.setFixedHeight(32)
        self._drag = BarDragController(self)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 2, 3, 2)
        lay.setSpacing(1)

        self._drag_grip = DragGripHandle(self, self)
        self._drag_grip.reset_requested.connect(self.reset_position_requested.emit)
        lay.addWidget(self._drag_grip)
        lay.addWidget(self._make_sep())

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._tool_buttons: dict[ToolType, QToolButton] = {}

        for tool in INLINE_TOOL_ORDER:
            btn = QToolButton(self)
            btn.setCheckable(True)
            btn.setFixedSize(26, 26)
            btn.setIconSize(QSize(16, 16))
            btn.setIcon(make_tool_icon(tool.value, "#E5E7EB", logical_size=16, stroke_px=1.35))
            sc = TOOL_SHORTCUTS.get(tool, "")
            name = TOOL_DISPLAY_NAMES.get(tool, tool.value)
            btn.setToolTip(f"{name} ({sc})" if sc else name)
            btn.clicked.connect(lambda _=False, t=tool: self.tool_selected.emit(t))
            self._group.addButton(btn)
            self._tool_buttons[tool] = btn
            lay.addWidget(btn)

        lay.addWidget(self._make_sep())

        self.btn_undo = self._make_action_btn("undo", "Undo (Ctrl+Z)", self.undo_requested.emit)
        self.btn_redo = self._make_action_btn("redo", "Redo (Ctrl+Y)", self.redo_requested.emit)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        lay.addWidget(self.btn_undo)
        lay.addWidget(self.btn_redo)

        lay.addWidget(self._make_sep())

        self.btn_pin = self._make_action_btn(
            "pin",
            "Pin to Screen (Ctrl+P)",
            self.pin_requested.emit,
            color="#2DD4BF",
            style="QToolButton:hover { background-color: #134E4A; border: 1px solid #14B8A6; }",
        )
        self.btn_save = self._make_action_btn("save", "Save As... (Ctrl+S)", self.save_requested.emit)
        self._email_format: str = "png"
        self.btn_email = self._make_action_btn(
            "email",
            "Copy & Email Snip as PNG (Ctrl+M) - Right-click for PNG / JPG",
            lambda: self.email_requested.emit(""),
            color="#38BDF8",
            style="QToolButton:hover { background-color: #0C4A6E; border: 1px solid #0284C7; }",
        )
        self.btn_email.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_email.customContextMenuRequested.connect(self._show_email_format_menu)
        self.btn_copy = self._make_action_btn(
            "copy",
            "Copy to Clipboard (Ctrl+C)",
            self.copy_requested.emit,
            color="#60A5FA",
            style="QToolButton:hover { background-color: #1E3A8A; border: 1px solid #3B82F6; }",
        )
        self.btn_cancel = self._make_action_btn(
            "close",
            "Discard Snip",
            self.cancel_requested.emit,
            color="#F87171",
            style="QToolButton:hover { background-color: #7F1D1D; border: 1px solid #EF4444; }",
        )

        self.btn_help = HelpMenuButton(self, icon_size=16, button_size=26, crisp=True)
        self.btn_help.action_triggered.connect(self.help_action_requested.emit)

        lay.addWidget(self.btn_pin)
        lay.addWidget(self.btn_save)
        lay.addWidget(self.btn_email)
        lay.addWidget(self.btn_copy)
        lay.addWidget(self._make_sep())
        lay.addWidget(self.btn_help)
        lay.addWidget(self.btn_cancel)

        self.adjustSize()

    def _make_sep(self) -> QFrame:
        sep = QFrame(self)
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("background-color: #374151; max-width: 1px; min-width: 1px; margin: 5px 2px;")
        return sep

    def _make_action_btn(
        self,
        icon_name: str,
        tooltip: str,
        slot,
        style: str = "",
        color: str = "#E5E7EB",
    ) -> QToolButton:
        btn = QToolButton(self)
        btn.setFixedSize(26, 26)
        btn.setIconSize(QSize(16, 16))
        btn.setIcon(make_tool_icon(icon_name, color, logical_size=16, stroke_px=1.35))
        btn.setToolTip(tooltip)
        if style:
            btn.setStyleSheet(style)
        btn.clicked.connect(slot)
        return btn

    def set_active_tool(self, tool: ToolType) -> None:
        btn = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)

    def set_email_format(self, fmt: str) -> None:
        self._email_format = "jpg" if str(fmt).strip().lower() in ("jpg", "jpeg") else "png"
        self.btn_email.setToolTip(
            f"Copy & Email Snip as {self._email_format.upper()} (Ctrl+M) - Right-click for PNG / JPG"
        )

    def _show_email_format_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        act_png = menu.addAction("Email as PNG (.png)")
        act_png.setCheckable(True)
        act_png.setChecked(self._email_format == "png")
        act_jpg = menu.addAction("Email as JPEG (.jpg)")
        act_jpg.setCheckable(True)
        act_jpg.setChecked(self._email_format == "jpg")
        chosen = menu.exec(self.btn_email.mapToGlobal(pos))
        if chosen is act_png:
            self.set_email_format("png")
            self.email_requested.emit("png")
        elif chosen is act_jpg:
            self.set_email_format("jpg")
            self.email_requested.emit("jpg")

    def set_drag_bounds_resolver(
        self,
        resolver: Callable[[QPoint, QSize, QPoint], QPoint] | None,
    ) -> None:
        self._drag.bounds_resolver = resolver

    def _begin_drag(self, global_pos: QPoint) -> bool:
        return self._drag.begin(global_pos)

    def _update_drag(self, global_pos: QPoint) -> None:
        moved = self._drag.update(global_pos)
        if moved is not None:
            self.user_moved.emit(moved)

    def _end_drag(self) -> None:
        self._drag.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, QAbstractButton):
                if self._begin_drag(event.globalPosition().toPoint()):
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag.dragging:
            self._update_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag.dragging:
            self._end_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)
