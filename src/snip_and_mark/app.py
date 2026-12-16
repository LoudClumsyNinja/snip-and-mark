from __future__ import annotations

import ctypes
import getpass
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPen
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

from snip_and_mark.capture.snip_overlay import SnipSessionController
from snip_and_mark.config.history import SnipHistoryManager
from snip_and_mark.config.links import APP_NAME
from snip_and_mark.config.logger import copy_image_to_clipboard_with_retry, setup_logging
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.platform.win_email import copy_and_email_snip, normalize_email_format
from snip_and_mark.platform.win_hotkey import GlobalHotkeyManager
from snip_and_mark.platform.win_startup import set_launch_at_startup
from snip_and_mark.ui.editor_window import EditorWindow
from snip_and_mark.ui.help_dialogs import (
    DonateDialog,
    HelpDialog,
    ReportIssueDialog,
    SuggestionDialog,
)
from snip_and_mark.ui.icons import make_app_icon, make_tool_icon
from snip_and_mark.ui.pin_window import PinWindow
from snip_and_mark.ui.settings_dialog import SettingsDialog
from snip_and_mark.ui.theme import DARK_QSS
from snip_and_mark.ui.welcome_dialog import WelcomeDialog

_logger = logging.getLogger("snip_and_mark")


def _instance_id_suffix() -> str:
    try:
        raw = getpass.getuser() or "default"
    except Exception:
        raw = "default"
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", raw)[:32]
    return safe or "default"


def get_instance_server_name() -> str:
    return f"SnipAndMarkSingleInstance_v2_{_instance_id_suffix()}"


INSTANCE_SERVER_NAME = get_instance_server_name()


def _acquire_instance_mutex() -> tuple[int | None, bool]:
    """Acquire a per-user Windows named mutex. Returns (handle, already_exists)."""
    if sys.platform != "win32":
        return None, False
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        name = f"Local\\SnipAndMarkMutex_{_instance_id_suffix()}"
        handle = kernel32.CreateMutexW(None, False, name)
        err = ctypes.get_last_error()
        already_exists = err == 183  # ERROR_ALREADY_EXISTS
        return handle, already_exists
    except Exception:
        return None, False


def _release_instance_mutex(handle: int | None) -> None:
    if sys.platform == "win32" and handle:
        try:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
        except Exception:
            pass


def make_welcome_canvas(hotkey: str) -> QImage:
    """Create a clean starter canvas for the standalone editor."""
    w, h = 920, 540
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#F8FAFC"))

    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)

    p.setPen(QPen(QColor("#E2E8F0"), 1.0))
    for x in range(0, w, 32):
        p.drawLine(x, 0, x, h)
    for y in range(0, h, 32):
        p.drawLine(0, y, w, y)

    card = QRectF(80, 60, w - 160, h - 120)
    p.setPen(QPen(QColor("#CBD5E1"), 1.5))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(card, 14.0, 14.0)

    p.setPen(QColor("#0F172A"))
    p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
    p.drawText(QRectF(110, 88, w - 220, 44), Qt.AlignmentFlag.AlignLeft, APP_NAME)

    p.setPen(QColor("#475569"))
    p.setFont(QFont("Segoe UI", 11))
    p.drawText(
        QRectF(110, 134, w - 220, 32),
        Qt.AlignmentFlag.AlignLeft,
        "Editable vector markups + instant screen capture and floating pins.",
    )

    lines = [
        f"• Press  {hotkey}  (or click New Snip) to capture any screen region.",
        "• Callout (Q) & Cloud+ (K): Arrow/Cloud connected to an auto-sizing comment box.",
        "• Select & Edit (V): Drag boxes independently, move arrow tips/knees, or resize any shape.",
        "• Highlight Fill: Check Fill + Highlight on Rectangle / Ellipse / Cloud; uncheck Border for borderless highlight.",
        "• Defaults: Customize properties above and click 'Set as Default' to persist per tool.",
        "• Pin to Screen (Ctrl+P): Float an annotated snip on top — right-click a Pin anytime to re-edit markups!",
    ]
    p.setPen(QColor("#1E293B"))
    p.setFont(QFont("Segoe UI", 10.5))
    y = 190.0
    for line in lines:
        p.drawText(QRectF(116, y, w - 232, 34), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, line)
        y += 40.0

    target = QRectF(116, 428, 320, 36)
    p.setPen(QPen(QColor("#94A3B8"), 1.0, Qt.PenStyle.DashLine))
    p.setBrush(QColor("#F1F5F9"))
    p.drawRoundedRect(target, 6.0, 6.0)
    p.setPen(QColor("#0F172A"))
    p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
    p.drawText(target, Qt.AlignmentFlag.AlignCenter, "Try highlighting or calling out this text!")

    p.end()
    return img


class SnipAndMarkApp:
    def __init__(
        self,
        qt_app: QApplication,
        force_welcome: bool = False,
        instance_mutex: int | None = None,
    ) -> None:
        self.qt_app = qt_app
        self.qt_app.setQuitOnLastWindowClosed(False)
        self.qt_app.setStyleSheet(DARK_QSS)
        self.qt_app.setWindowIcon(make_app_icon())

        self.settings = SettingsManager()
        self.history = SnipHistoryManager()
        self._editor: EditorWindow | None = None
        self._instance_mutex = instance_mutex

        self.snip_controller = SnipSessionController(settings=self.settings)
        self.hotkey_mgr = GlobalHotkeyManager()
        self._pins: list[PinWindow] = []
        self._editing_pin_origin: tuple[QPoint, float] | None = None
        self._editor_was_visible: bool = False
        self._pending_snip: bool = False

        self._setup_tray()
        self._setup_single_instance_server()
        self._wire_signals()
        self._register_hotkey()

        if force_welcome or not self.settings.first_run_completed:
            first_run = not self.settings.first_run_completed
            QTimer.singleShot(250, lambda fr=first_run: self.show_welcome(is_first_run=fr))
        else:
            self._show_tray_running_message()

    def _show_tray_running_message(self) -> None:
        self.tray.showMessage(
            APP_NAME,
            f"Running in the system tray. Press {self.settings.hotkey} or click the tray icon to snip.",
            QSystemTrayIcon.MessageIcon.Information,
            3000,
        )

    @property
    def editor(self) -> EditorWindow:
        return self._get_editor()

    def _get_editor(self) -> EditorWindow:
        if self._editor is None:
            ed = EditorWindow(self.settings, history=self.history)
            if self.history.entries:
                ed.load_latest_from_history()
            else:
                ed.load_captured_image(make_welcome_canvas(self.settings.hotkey))
            ed.hide()
            ed.new_snip_requested.connect(self.start_snip)
            ed.pin_requested.connect(self._on_editor_pin_requested)
            ed.settings_requested.connect(self.open_settings)
            ed.help_action_requested.connect(self.open_support_action)
            self._editor = ed
        return self._editor

    def _setup_single_instance_server(self) -> None:
        server_name = get_instance_server_name()
        self._server = QLocalServer()
        self._server.newConnection.connect(self._on_second_instance)
        if not self._server.listen(server_name):
            if not _notify_existing_instance(b""):
                QLocalServer.removeServer(server_name)
                if not self._server.listen(server_name):
                    _logger.warning(
                        "Single-instance server failed to listen on %s: %s",
                        server_name,
                        self._server.errorString(),
                    )

    def _dispatch_instance_command(self, cmd: str) -> None:
        if cmd == "OPEN":
            self.show_editor()
        elif cmd == "WELCOME":
            self.show_welcome()
        elif cmd == "SNIP":
            self.start_snip()

    def _on_second_instance(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                continue
            buf = bytearray()
            handled = {"done": False}

            def _process(
                s: QLocalSocket = sock,
                b: bytearray = buf,
                h: dict[str, bool] = handled,
            ) -> None:
                if h["done"]:
                    return
                if s.bytesAvailable() > 0:
                    b.extend(bytes(s.readAll()))
                cmd = bytes(b).decode("utf-8", errors="ignore").strip()
                if cmd:
                    h["done"] = True
                    self._dispatch_instance_command(cmd)
                    s.disconnectFromServer()

            sock.readyRead.connect(_process)
            sock.disconnected.connect(lambda s=sock, p=_process: (p(), s.deleteLater()))
            if sock.bytesAvailable() > 0:
                _process()

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_app_icon(), self.qt_app)
        self.tray.setToolTip(f"{APP_NAME} ({self.settings.hotkey})")

        menu = QMenu()
        self._tray_menu = menu
        self.act_tray_snip = menu.addAction(f"New Snip ({self.settings.hotkey})")
        self.act_tray_snip.triggered.connect(self.start_snip)

        self.act_tray_edit_last = menu.addAction(
            make_tool_icon("history", "#60A5FA"), "Edit Last Snip"
        )
        self.act_tray_edit_last.triggered.connect(self.edit_last_snip)

        self.recent_tray_menu = menu.addMenu(
            make_tool_icon("history", "#93C5FD"), "Recent Snips (Last 20)"
        )
        self.recent_tray_menu.aboutToShow.connect(self._populate_recent_tray_menu)
        menu.aboutToShow.connect(self._sync_tray_history_actions)

        act_open = menu.addAction("Open Editor")
        act_open.triggered.connect(self.show_editor)

        act_paste = menu.addAction("Paste from Clipboard")
        act_paste.triggered.connect(self._paste_and_show)

        act_close_pins = menu.addAction("Close All Pins")
        act_close_pins.triggered.connect(self.close_all_pins)

        menu.addSeparator()
        act_help = menu.addAction(make_tool_icon("help"), "Help && Shortcuts...")
        act_help.triggered.connect(lambda: self.open_support_action("help"))

        act_welcome = menu.addAction("Welcome Guide...")
        act_welcome.triggered.connect(lambda: self.open_support_action("welcome"))

        act_suggest = menu.addAction("Make a Suggestion...")
        act_suggest.triggered.connect(lambda: self.open_support_action("suggest"))

        act_issue = menu.addAction("Report a Technical Issue...")
        act_issue.triggered.connect(lambda: self.open_support_action("report_issue"))

        act_settings = menu.addAction(make_tool_icon("settings"), "Customize App...")
        act_settings.triggered.connect(lambda: self.open_support_action("customize"))

        act_donate = menu.addAction(make_tool_icon("donate", "#FBBF24"), "Support Zack's College Fund...")
        act_donate.triggered.connect(lambda: self.open_support_action("donate"))

        menu.addSeparator()
        act_exit = menu.addAction("Exit")
        act_exit.triggered.connect(self.quit_app)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _wire_signals(self) -> None:
        self.hotkey_mgr.triggered.connect(self.start_snip)
        self.snip_controller.copied.connect(self._on_inline_copied)
        self.snip_controller.pinned.connect(self._on_inline_pinned)
        self.snip_controller.save_requested.connect(self._on_inline_save)
        self.snip_controller.email_requested.connect(self._on_inline_email)
        self.snip_controller.snip_recorded.connect(self._on_snip_recorded)
        self.snip_controller.menu_action_requested.connect(self.open_support_action)
        self.snip_controller.cancelled.connect(self._on_snip_cancelled)

    def _register_hotkey(self) -> None:
        ok, err = self.hotkey_mgr.register(self.settings.hotkey)
        self.act_tray_snip.setText(f"New Snip ({self.settings.hotkey})")
        self.tray.setToolTip(f"{APP_NAME} ({self.settings.hotkey})")
        if not ok and err:
            _logger.warning("Global hotkey '%s' registration failed: %s", self.settings.hotkey, err)
            self.tray.showMessage(
                f"{APP_NAME} Hotkey",
                f"{err}\nYou can change it in Customize App or click the tray icon to snip.",
                QSystemTrayIcon.MessageIcon.Warning,
                4000,
            )

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.start_snip()

    def _active_dialog_parent(self) -> EditorWindow | None:
        if self._editor is not None and self._editor.isVisible():
            return self._editor
        return None

    def show_editor(self) -> None:
        ed = self._get_editor()
        if ed._active_history_id is None and self.history.entries:
            ed.load_latest_from_history()
        ed.show()
        ed.raise_()
        ed.activateWindow()

    def edit_last_snip(self) -> None:
        self._editing_pin_origin = None
        ed = self._get_editor()
        if self.history.entries:
            ed.load_latest_from_history()
        else:
            ed.show()
            ed.raise_()
            ed.activateWindow()
            ed.toast.show_message("No recent snips yet - capture a snip first!")

    def open_history_snip(self, entry_id: str) -> None:
        self._editing_pin_origin = None
        ed = self._get_editor()
        ed.load_history_entry(entry_id)

    def _sync_tray_history_actions(self) -> None:
        count = len(self.history.entries)
        self.act_tray_edit_last.setEnabled(count > 0)
        self.recent_tray_menu.setTitle(f"Recent Snips ({count}/{self.history.max_entries})")

    def _populate_recent_tray_menu(self) -> None:
        self.recent_tray_menu.clear()
        if not self.history.entries:
            empty = self.recent_tray_menu.addAction("No recent snips yet")
            empty.setEnabled(False)
            return
        for idx, entry in enumerate(self.history.entries, start=1):
            icon = QIcon(self.history.get_thumbnail_pixmap(entry.entry_id, QSize(48, 32)))
            act = self.recent_tray_menu.addAction(icon, entry.display_label(idx))
            act.triggered.connect(lambda _=False, eid=entry.entry_id: self.open_history_snip(eid))
        self.recent_tray_menu.addSeparator()
        act_clear = self.recent_tray_menu.addAction("Clear Recent Snips")
        act_clear.triggered.connect(self.history.clear)

    def _on_snip_recorded(self, doc_state: dict[str, Any], image: QImage, source_action: str) -> None:
        try:
            self.history.record_snip(doc_state, preview_image=image, source_action=source_action)
        except Exception as exc:
            _logger.warning("Could not record snip to local history: %s", exc)

    def _paste_and_show(self) -> None:
        self._editing_pin_origin = None
        self.show_editor()
        self._get_editor().paste_from_clipboard()

    def start_snip(self) -> None:
        if self._pending_snip or self.snip_controller.is_active():
            return
        self._editing_pin_origin = None
        self._pending_snip = True
        self._editor_was_visible = self._editor is not None and self._editor.isVisible()
        if self._editor_was_visible and self._editor is not None:
            self._editor.hide()
        QTimer.singleShot(180, self._begin_snip_session)

    def _begin_snip_session(self) -> None:
        self._pending_snip = False
        self.snip_controller.start()

    def _on_inline_copied(self, image: QImage) -> None:
        if copy_image_to_clipboard_with_retry(image):
            self.tray.showMessage(
                APP_NAME,
                f"Copied snip to clipboard ({image.width()} × {image.height()} px)",
                QSystemTrayIcon.MessageIcon.Information,
                1800,
            )
        else:
            self.tray.showMessage(
                APP_NAME,
                "Could not copy snip to clipboard (clipboard busy). Please try again.",
                QSystemTrayIcon.MessageIcon.Warning,
                2500,
            )

    def _on_inline_save(self, image: QImage) -> None:
        start_dir = self.settings.last_save_dir or str(Path.home() / "Pictures")
        default_name = f"Snip_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        path, _ = QFileDialog.getSaveFileName(
            None,
            "Save Annotated Snip",
            str(Path(start_dir) / default_name),
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg)",
        )
        if not path:
            return
        if image.save(path):
            self.settings.last_save_dir = str(Path(path).parent)
            self.settings.save()
            self.tray.showMessage(
                APP_NAME,
                f"Saved {Path(path).name}",
                QSystemTrayIcon.MessageIcon.Information,
                1800,
            )
        else:
            _logger.warning("Inline snip failed to save image to %s", path)
            self.tray.showMessage(
                APP_NAME,
                f"Failed to save {Path(path).name}",
                QSystemTrayIcon.MessageIcon.Warning,
                2500,
            )

    def _on_inline_email(self, image: QImage, fmt_override: str = "") -> None:
        fmt = normalize_email_format(fmt_override or self.settings.email_format)
        if fmt_override and fmt != self.settings.email_format:
            self.settings.email_format = fmt
            self.settings.save()
            if self._editor is not None:
                self._editor.sync_defaults_from_settings()
        outcome = copy_and_email_snip(image, fmt=fmt)
        icon = (
            QSystemTrayIcon.MessageIcon.Information
            if outcome.draft_opened
            else QSystemTrayIcon.MessageIcon.Warning
        )
        self.tray.showMessage(APP_NAME, outcome.message, icon, 3000)

    def _on_inline_pinned(
        self,
        image: QImage,
        doc_state: dict[str, Any],
        global_pos: QPoint,
        dpr: float,
    ) -> None:
        self._create_pin(image, doc_state, pos=global_pos, dpr=dpr)

    def _on_snip_cancelled(self) -> None:
        if self._editor_was_visible:
            self.show_editor()

    def _on_editor_pin_requested(self, image: QImage, doc_state: dict[str, Any]) -> None:
        origin = self._editing_pin_origin
        self._editing_pin_origin = None
        if origin is not None:
            self._create_pin(image, doc_state, pos=origin[0], dpr=origin[1])
        else:
            self._create_pin(image, doc_state, pos=None)

    def _create_pin(
        self,
        image: QImage,
        doc_state: dict[str, Any],
        pos: QPoint | None = None,
        dpr: float = 1.0,
    ) -> None:
        pin = PinWindow(image, doc_state, settings=self.settings, initial_dpr=dpr)
        pin.edit_requested.connect(self._on_pin_edit_requested)
        pin.closed.connect(self._on_pin_closed)
        self._pins.append(pin)

        if pos is not None:
            pin.move(pos)
        else:
            screen = (
                (self._editor.screen() if self._editor is not None else None)
                or self.qt_app.primaryScreen()
            )
            if screen is not None:
                avail = screen.availableGeometry()
                offset = (len(self._pins) - 1) * 24
                x = avail.center().x() - pin.width() // 2 + offset
                y = avail.center().y() - pin.height() // 2 + offset
                pin.move(x, y)
        pin.show()
        if pos is not None and pin.pos() != pos:
            pin.move(pos)
        pin.raise_()

    def _on_pin_edit_requested(self, pin: PinWindow) -> None:
        self._editing_pin_origin = (QPoint(pin.pos()), float(pin._initial_dpr))
        doc = pin.document_state
        pin.close()
        self._get_editor().load_document(doc)

    def _on_pin_closed(self, pin: PinWindow) -> None:
        if pin in self._pins:
            self._pins.remove(pin)

    def close_all_pins(self) -> None:
        for pin in list(self._pins):
            pin.close()
        self._pins.clear()

    def open_support_action(self, action_id: str) -> None:
        parent = self._active_dialog_parent()
        if action_id == "recent_snips":
            self.edit_last_snip()
        elif action_id == "help":
            dlg = HelpDialog(self.settings, parent)
            dlg.suggest_requested.connect(lambda: self.open_support_action("suggest"))
            dlg.donate_requested.connect(lambda: self.open_support_action("donate"))
            dlg.exec()
        elif action_id == "welcome":
            self.show_welcome()
        elif action_id == "suggest":
            SuggestionDialog(parent).exec()
        elif action_id == "report_issue":
            ReportIssueDialog(self.settings, parent).exec()
        elif action_id == "customize":
            self.open_settings()
        elif action_id == "donate":
            DonateDialog(parent).exec()

    def show_welcome(self, is_first_run: bool = False) -> None:
        dlg = WelcomeDialog(self.settings, self._active_dialog_parent())
        dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            dlg.adjustSize()
            avail = screen.availableGeometry()
            sz = dlg.sizeHint()
            dlg.move(
                avail.center().x() - sz.width() // 2,
                avail.center().y() - sz.height() // 2,
            )
        dlg.snip_requested.connect(lambda: QTimer.singleShot(0, self.start_snip))
        dlg.donate_requested.connect(lambda: QTimer.singleShot(0, lambda: self.open_support_action("donate")))
        QTimer.singleShot(0, lambda: (dlg.raise_(), dlg.activateWindow()))
        if dlg.exec():
            old_hk = self.settings.hotkey
            self.settings.hotkey = getattr(dlg, "accepted_hotkey", old_hk)
            self.settings.launch_at_startup = getattr(dlg, "accepted_startup", self.settings.launch_at_startup)
            self.settings.save()
            set_launch_at_startup(self.settings.launch_at_startup)
            if self._editor is not None:
                self._editor.sync_defaults_from_settings()
            if self.settings.hotkey != old_hk or not self.hotkey_mgr.is_registered:
                self._register_hotkey()
        elif is_first_run:
            set_launch_at_startup(self.settings.launch_at_startup)
            self._show_tray_running_message()

    def open_settings(self) -> None:
        parent = self._active_dialog_parent()
        dlg = SettingsDialog(self.settings, parent)
        if self._editor is not None:
            dlg.defaults_reset.connect(self._editor.sync_defaults_from_settings)
        dlg.welcome_requested.connect(self.show_welcome)
        if dlg.exec():
            old_hk = self.settings.hotkey
            self.settings.hotkey = dlg.accepted_hotkey
            self.settings.overflow_bg = dlg.accepted_overflow_bg
            self.settings.email_format = dlg.accepted_email_format
            self.settings.minimize_to_tray = dlg.accepted_minimize_to_tray
            self.settings.launch_at_startup = dlg.accepted_launch_at_startup
            self.settings.save()
            set_launch_at_startup(self.settings.launch_at_startup)
            if self._editor is not None:
                self._editor.sync_defaults_from_settings()
            if self.settings.hotkey != old_hk or not self.hotkey_mgr.is_registered:
                self._register_hotkey()

    def quit_app(self) -> None:
        self.hotkey_mgr.unregister()
        self.close_all_pins()
        if self._editor is not None:
            self._editor.force_quit = True
            self._editor.close()
        self.tray.hide()
        self.tray.setContextMenu(None)
        if hasattr(self, "_tray_menu") and self._tray_menu is not None:
            self._tray_menu.deleteLater()
        self.tray.deleteLater()
        self._server.close()
        self._server.deleteLater()
        _release_instance_mutex(self._instance_mutex)
        self._instance_mutex = None
        self.qt_app.quit()


def _notify_existing_instance(cmd: bytes = b"SNIP") -> bool:
    sock = QLocalSocket()
    sock.connectToServer(get_instance_server_name())
    if sock.waitForConnected(250):
        if cmd:
            sock.write(cmd)
            sock.flush()
            sock.waitForBytesWritten(250)
        sock.close()
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv
    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("SnipAndMark")

    force_welcome = "--welcome" in args[1:]
    cmd = b"WELCOME" if force_welcome else b"SNIP"
    if _notify_existing_instance(cmd):
        return 0

    mutex_handle, already_exists = _acquire_instance_mutex()
    if already_exists:
        for _ in range(4):
            time.sleep(0.05)
            if _notify_existing_instance(cmd):
                _release_instance_mutex(mutex_handle)
                return 0
        _release_instance_mutex(mutex_handle)
        return 0

    setup_logging()
    controller = SnipAndMarkApp(
        app,
        force_welcome=force_welcome,
        instance_mutex=mutex_handle,
    )
    _ = controller
    return app.exec()
