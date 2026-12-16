from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QMenu, QToolButton, QWidget

from snip_and_mark.ui.icons import make_tool_icon


class _HoverPopupMenu(QMenu):
    """QMenu that supports auto-dismiss when the cursor leaves both menu and trigger button."""

    left_menu = Signal()

    def leaveEvent(self, event) -> None:
        self.left_menu.emit()
        super().leaveEvent(event)


class HelpMenuButton(QToolButton):
    """'?' button that expands a 5-item menu on EITHER hover or click."""

    action_triggered = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        icon_size: int = 20,
        button_size: int = 30,
        crisp: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(button_size, button_size)
        self.setIconSize(QSize(icon_size, icon_size))
        if crisp:
            self.setIcon(
                make_tool_icon("help", "#D1D5DB", logical_size=icon_size, stroke_px=1.35)
            )
        else:
            self.setIcon(make_tool_icon("help", "#E5E7EB"))
        self.setToolTip("Help, Feedback, Customize & Zack's College Fund")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._menu = _HoverPopupMenu(self)
        if crisp:
            self._menu.setStyleSheet(
                "QMenu { background-color: #181B21; border: 1px solid #3F4756; border-radius: 2px; padding: 3px; }"
                "QMenu::item { padding: 5px 16px 5px 10px; border-radius: 1px; color: #F3F4F6; }"
                "QMenu::item:selected { background-color: #2563EB; color: #FFFFFF; }"
                "QMenu::separator { height: 1px; background: #374151; margin: 3px 6px; }"
            )
        else:
            self._menu.setStyleSheet(
                "QMenu { background-color: #22252C; border: 1px solid #4B5563; border-radius: 6px; padding: 5px; }"
                "QMenu::item { padding: 7px 18px 7px 12px; border-radius: 4px; color: #F3F4F6; }"
                "QMenu::item:selected { background-color: #2563EB; color: #FFFFFF; }"
                "QMenu::separator { height: 1px; background: #374151; margin: 4px 8px; }"
            )

        act_recent = self._menu.addAction(
            make_tool_icon("history", "#60A5FA"), "Edit Last Snip / Recent Snips..."
        )
        act_recent.triggered.connect(lambda: self.action_triggered.emit("recent_snips"))

        self._menu.addSeparator()

        act_help = self._menu.addAction(make_tool_icon("help"), "Help && Shortcuts")
        act_help.triggered.connect(lambda: self.action_triggered.emit("help"))

        act_welcome = self._menu.addAction("Welcome Guide...")
        act_welcome.triggered.connect(lambda: self.action_triggered.emit("welcome"))

        act_suggest = self._menu.addAction("Make a Suggestion...")
        act_suggest.triggered.connect(lambda: self.action_triggered.emit("suggest"))

        act_issue = self._menu.addAction("Report a Technical Issue...")
        act_issue.triggered.connect(lambda: self.action_triggered.emit("report_issue"))

        act_custom = self._menu.addAction(make_tool_icon("settings"), "Customize App...")
        act_custom.triggered.connect(lambda: self.action_triggered.emit("customize"))

        self._menu.addSeparator()

        act_donate = self._menu.addAction(make_tool_icon("donate", "#FBBF24"), "Support Zack's College Fund...")
        act_donate.triggered.connect(lambda: self.action_triggered.emit("donate"))

        self._hover_open_timer = QTimer(self)
        self._hover_open_timer.setSingleShot(True)
        self._hover_open_timer.timeout.connect(self.show_menu)

        self._hover_close_timer = QTimer(self)
        self._hover_close_timer.setSingleShot(True)
        self._hover_close_timer.timeout.connect(self._check_close_on_leave)

        self._menu.left_menu.connect(self._schedule_close_check)
        self.clicked.connect(self.show_menu)

    def enterEvent(self, event) -> None:
        self._hover_close_timer.stop()
        if not self._menu.isVisible():
            self._hover_open_timer.start(150)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_open_timer.stop()
        if self._menu.isVisible():
            self._schedule_close_check()
        super().leaveEvent(event)

    def _schedule_close_check(self) -> None:
        self._hover_close_timer.start(180)

    def _check_close_on_leave(self) -> None:
        if not self._menu.isVisible():
            return
        gpos = QCursor.pos()
        btn_top_left = self.mapToGlobal(QPoint(0, 0))
        btn_global = self.rect().translated(btn_top_left).adjusted(-4, -4, 4, 4)
        menu_global = self._menu.geometry().adjusted(-6, -6, 6, 6)
        if not btn_global.contains(gpos) and not menu_global.contains(gpos):
            self._menu.hide()

    def show_menu(self) -> None:
        self._hover_open_timer.stop()
        self._hover_close_timer.stop()
        if self._menu.isVisible():
            return
        self._menu.adjustSize()
        menu_sz = self._menu.sizeHint()
        below_pos = self.mapToGlobal(QPoint(self.width() - menu_sz.width(), self.height() + 4))
        above_pos = self.mapToGlobal(QPoint(self.width() - menu_sz.width(), -menu_sz.height() - 4))

        screen = QGuiApplication.screenAt(self.mapToGlobal(QPoint(self.width() // 2, self.height() // 2)))
        if screen is not None:
            avail = screen.availableGeometry()
            pos = below_pos if below_pos.y() + menu_sz.height() <= avail.bottom() else above_pos
            x = max(avail.left() + 4, min(avail.right() - menu_sz.width() - 4, pos.x()))
            y = max(avail.top() + 4, min(avail.bottom() - menu_sz.height() - 4, pos.y()))
            pos = QPoint(x, y)
        else:
            pos = below_pos

        self._menu.popup(pos)

    def popup_menu(self) -> QMenu:
        return self._menu
