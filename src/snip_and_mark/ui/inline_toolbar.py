from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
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


def compute_inline_bar_positions(
    screen_rect: QRect,
    sel_rect: QRect,
    tools_size: QSize,
    props_size: QSize,
    gap: int = 8,
    margin: int = 8,
) -> tuple[QPoint, QPoint]:
    """Compute best-fit (tools_pos, props_pos) inside `screen_rect` around `sel_rect`.

    Default layout:
    - Tools bar below `sel_rect`
    - Properties bar above `sel_rect` (opposite side)

    Dynamic adjustments:
    - If snip is too close to the bottom edge, Tools flips above `sel_rect` and
      Properties moves below `sel_rect`.
    - If either side is still off-screen (e.g. full-screen or near-edge snip),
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

    # Place Properties bar on the opposite side of Tools
    if tools_side in ("below", "inside_bottom"):
        if (sel_rect.top() - gap - ph) >= (screen_rect.top() + margin):
            props_y = sel_rect.top() - gap - ph
        else:
            props_y = sel_rect.top() + margin
    else:
        # Tools flipped to top -> try Properties below, else inside bottom
        if (sel_rect.bottom() + gap + ph) <= (screen_rect.bottom() - margin):
            props_y = sel_rect.bottom() + gap
        else:
            props_y = sel_rect.bottom() - ph - margin

    tools_x = _clamp(sel_rect.right() - tw + 1, min_x_t, max_x_t)
    props_x = _clamp(sel_rect.left(), min_x_p, max_x_p)
    tools_y = _clamp(tools_y, min_y_t, max_y_t)
    props_y = _clamp(props_y, min_y_p, max_y_p)

    return QPoint(tools_x, tools_y), QPoint(props_x, props_y)


class InlineToolBar(QFrame):
    """Compact floating toolbar with vector markup tools and quick actions."""

    tool_selected = Signal(object)
    undo_requested = Signal()
    redo_requested = Signal()
    pin_requested = Signal()
    save_requested = Signal()
    copy_requested = Signal()
    cancel_requested = Signal()
    help_action_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InlineToolBar")
        self.setStyleSheet(
            "QFrame#InlineToolBar {"
            " background-color: rgba(34, 37, 44, 245);"
            " border: 1px solid #4B5563;"
            " border-radius: 7px;"
            "}"
            "QFrame#InlineToolBar QToolButton {"
            " padding: 3px;"
            "}"
        )
        self.setFixedHeight(40)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(2)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._tool_buttons: dict[ToolType, QToolButton] = {}

        for tool in INLINE_TOOL_ORDER:
            btn = QToolButton(self)
            btn.setCheckable(True)
            btn.setFixedSize(30, 30)
            btn.setIconSize(QSize(20, 20))
            btn.setIcon(make_tool_icon(tool.value))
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
            style="QToolButton { background-color: #0F766E; border: 1px solid #14B8A6; border-radius: 5px; }"
                  "QToolButton:hover { background-color: #0D9488; }",
        )
        self.btn_save = self._make_action_btn("save", "Save As... (Ctrl+S)", self.save_requested.emit)
        self.btn_copy = self._make_action_btn(
            "copy",
            "Copy to Clipboard (Ctrl+C)",
            self.copy_requested.emit,
            style="QToolButton { background-color: #2563EB; border: 1px solid #60A5FA; border-radius: 5px; }"
                  "QToolButton:hover { background-color: #1D4ED8; }",
        )
        self.btn_cancel = QToolButton(self)
        self.btn_cancel.setText("✕")
        self.btn_cancel.setFixedSize(30, 30)
        self.btn_cancel.setToolTip("Cancel (Esc)")
        self.btn_cancel.setStyleSheet(
            "QToolButton { color: #F87171; font-weight: bold; font-size: 11pt; }"
            "QToolButton:hover { background-color: #7F1D1D; color: #FFFFFF; border-radius: 5px; }"
        )
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)

        self.btn_help = HelpMenuButton(self, icon_size=20)
        self.btn_help.action_triggered.connect(self.help_action_requested.emit)

        lay.addWidget(self.btn_pin)
        lay.addWidget(self.btn_save)
        lay.addWidget(self.btn_copy)
        lay.addWidget(self._make_sep())
        lay.addWidget(self.btn_help)
        lay.addWidget(self.btn_cancel)

        self.adjustSize()

    def _make_sep(self) -> QFrame:
        sep = QFrame(self)
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("background-color: #4B5563; max-width: 1px; min-width: 1px; margin: 4px 3px;")
        return sep

    def _make_action_btn(
        self,
        icon_name: str,
        tooltip: str,
        slot,
        style: str = "",
    ) -> QToolButton:
        btn = QToolButton(self)
        btn.setFixedSize(30, 30)
        btn.setIconSize(QSize(20, 20))
        btn.setIcon(make_tool_icon(icon_name))
        btn.setToolTip(tooltip)
        if style:
            btn.setStyleSheet(style)
        btn.clicked.connect(slot)
        return btn

    def set_active_tool(self, tool: ToolType) -> None:
        btn = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)
