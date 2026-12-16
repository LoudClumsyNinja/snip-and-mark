from __future__ import annotations

import os
import platform

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QFrame

from snip_and_mark.config.links import (
    DIRECT_CONTACT_EMAIL,
    ISSUE_REPORT_FORM_URL,
    RELEASES_URL,
    SUGGESTION_FORM_URL,
    UGIFT_CODE,
    UGIFT_URL,
)
from snip_and_mark.config.logger import (
    collect_system_diagnostics,
    copy_image_to_clipboard_with_retry,
    get_recent_log_tail,
    setup_logging,
)
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.ui import help_dialogs, settings_dialog, welcome_dialog
from snip_and_mark.ui.help_dialogs import (
    DonateDialog,
    HelpDialog,
    ReportIssueDialog,
    SuggestionDialog,
)
from snip_and_mark.ui.help_menu import HelpMenuButton
from snip_and_mark.ui.inline_toolbar import InlineToolBar, compute_inline_bar_positions
from snip_and_mark.ui.properties_bar import PropertiesBar
from snip_and_mark.ui.settings_dialog import SettingsDialog, _KeyCaptureFilter
from snip_and_mark.ui.welcome_dialog import WelcomeDialog


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_settings_welcome_and_startup_persistence(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.json"
    mgr = SettingsManager(cfg)
    assert mgr.hotkey == "Ctrl+`"
    assert mgr.first_run_completed is False
    assert mgr.launch_at_startup is True

    mgr.first_run_completed = True
    mgr.launch_at_startup = False
    mgr.save()

    reloaded = SettingsManager(cfg)
    assert reloaded.hotkey == "Ctrl+`"
    assert reloaded.first_run_completed is True
    assert reloaded.launch_at_startup is False


def test_logging_and_diagnostics(tmp_path: Path) -> None:
    _ensure_app()
    log_path = setup_logging(tmp_path / "logs")
    assert log_path.exists()
    tail = get_recent_log_tail(10, log_path=log_path)
    assert "Snip & Mark" in tail

    diag = collect_system_diagnostics("Ctrl+Alt+A")
    assert "Snip & Mark" in diag
    assert "Ctrl+Alt+A" in diag


def test_help_menu_button_actions_and_inline_toolbar() -> None:
    _ensure_app()
    btn = HelpMenuButton()
    triggered: list[str] = []
    btn.action_triggered.connect(triggered.append)

    actions = [act for act in btn.popup_menu().actions() if not act.isSeparator()]
    assert len(actions) == 7
    for act in actions:
        act.trigger()

    assert triggered == ["recent_snips", "help", "welcome", "suggest", "report_issue", "customize", "donate"]

    tb = InlineToolBar()
    props = PropertiesBar()
    assert isinstance(props, QFrame)
    assert props.testAttribute(Qt.WidgetAttribute.WA_StyledBackground) is True
    tb_events: list[str] = []
    tb.help_action_requested.connect(tb_events.append)
    tb.btn_help.action_triggered.emit("donate")
    assert tb_events == ["donate"]

    screen = QRect(0, 0, 1920, 1080)
    t_pos, p_pos = compute_inline_bar_positions(
        screen, QRect(300, 300, 700, 300), tb.sizeHint(), QSize(680, 42)
    )
    assert screen.contains(QRect(t_pos, tb.sizeHint()))
    assert screen.contains(QRect(p_pos, QSize(680, 42)))


def test_crisp_compact_toolbar_and_native_dpr_icons() -> None:
    from PySide6.QtCore import QSize
    from snip_and_mark.ui.icons import make_tool_icon

    _ensure_app()
    tb = InlineToolBar()
    assert tb.height() == 32
    for btn in tb._tool_buttons.values():
        assert btn.size() == QSize(26, 26)
    for b in (tb.btn_undo, tb.btn_redo, tb.btn_pin, tb.btn_save, tb.btn_copy, tb.btn_cancel, tb.btn_help):
        assert b.size() == QSize(26, 26)
    assert tb.btn_cancel.icon().isNull() is False
    assert tb.btn_cancel.toolTip() == "Discard Snip"
    tb.close()

    floating = PropertiesBar(draggable=True)
    docked = PropertiesBar()
    assert floating.height() == 32
    assert docked.height() == 38
    assert floating.sizeHint().width() < docked.sizeHint().width()
    floating.close()
    docked.close()

    pm = make_tool_icon("callout", logical_size=16).pixmap(QSize(16, 16), 1.25)
    assert pm.size() == QSize(20, 20)
    assert pm.devicePixelRatio() == 1.25


def test_support_and_donate_dialogs(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    opened_urls: list[str] = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        staticmethod(lambda url: opened_urls.append(url.toString()) or True),
    )

    settings = SettingsManager(tmp_path / "settings.json")

    # 1. HelpDialog
    help_dlg = HelpDialog(settings)
    assert "Snip & Mark" in help_dlg.windowTitle()
    help_dlg.close()

    # 2. SuggestionDialog (Google Form primary + Email secondary)
    sug_dlg = SuggestionDialog()
    sug_dlg.btn_google_form.click()
    assert SUGGESTION_FORM_URL in opened_urls
    sug_dlg.btn_email.click()
    assert any(u.startswith(f"mailto:{DIRECT_CONTACT_EMAIL}") for u in opened_urls)
    sug_dlg.btn_copy_email.click()
    assert QGuiApplication.clipboard().text() == DIRECT_CONTACT_EMAIL
    sug_dlg.close()

    # 3. ReportIssueDialog
    issue_dlg = ReportIssueDialog(settings)
    assert "Snip & Mark" in issue_dlg.text_diag.toPlainText()
    issue_dlg.btn_issue_form.click()
    assert ISSUE_REPORT_FORM_URL in opened_urls
    assert "Snip & Mark" in QGuiApplication.clipboard().text()
    issue_dlg.close()

    # 4. DonateDialog (Ugift 529 + 1-click Store Tip Jar, zero "Donate" / zero age text)
    assert UGIFT_CODE == "P9K-40S"
    donate_dlg = DonateDialog()
    assert "donate" not in donate_dlg.windowTitle().lower()
    story = donate_dlg.lbl_story.text()
    assert "donate" not in story.lower()
    assert "donation" not in story.lower()
    assert "1 year old" not in story.lower()
    assert "2026" not in story
    assert "Zack" in story
    assert not donate_dlg.lbl_zack_photo.pixmap().isNull()
    assert "However, if you find this tool to be valuable to you" in story
    assert "(any amount at all)" in story
    assert "Ascensus" in donate_dlg.lbl_ugift_info.text()
    assert "529" in donate_dlg.lbl_ugift_info.text()
    assert donate_dlg.btn_tip_3.text() == "$3 Tip"
    assert donate_dlg.btn_tip_5.text() == "$5 Tip"
    assert donate_dlg.btn_tip_10.text() == "$10 Tip"
    donate_dlg.btn_open_ugift.click()
    assert QGuiApplication.clipboard().text() == "P9K-40S"
    assert UGIFT_URL in opened_urls

    from snip_and_mark.platform.win_store import StorePurchaseOutcome, purchase_consumable_tip

    unpackaged_outcome = purchase_consumable_tip("YOUR_STORE_TIP_3_ID", int(donate_dlg.winId()))
    assert unpackaged_outcome.succeeded is False
    assert unpackaged_outcome.status == "not_packaged"

    donate_dlg._on_store_tip_finished(StorePurchaseOutcome(True, "succeeded", "Thank you!"))
    assert donate_dlg.lbl_tip_status.isHidden() is False
    assert "Thank you" in donate_dlg.lbl_tip_status.text()
    donate_dlg.close()

    # 5. WelcomeDialog & SettingsDialog
    welcome_dlg = WelcomeDialog(settings)
    assert welcome_dlg.edit_hotkey.text() == "Ctrl+`"
    assert welcome_dlg._apply_settings() is True
    assert settings.first_run_completed is True
    welcome_dlg.close()

    settings_dlg = SettingsDialog(settings)
    assert "Customize" in settings_dlg.windowTitle()
    assert settings_dlg.edit_hotkey.text() == "Ctrl+`"
    settings_dlg.close()


def test_clipboard_retry_rejects_stale_image(monkeypatch) -> None:
    _ensure_app()
    red = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
    red.fill(QColor("#EF4444"))
    blue = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
    blue.fill(QColor("#3B82F6"))

    class _FakeMime:
        def hasImage(self) -> bool:
            return True

    class _FakeClipboard:
        def __init__(self) -> None:
            self.current = red
            self.calls = 0
            self.succeed_on_call = 99

        def setImage(self, img: QImage) -> None:
            self.calls += 1
            if self.calls >= self.succeed_on_call:
                self.current = img

        def image(self) -> QImage:
            return self.current

        def mimeData(self):
            return _FakeMime()

    fake_cb = _FakeClipboard()
    monkeypatch.setattr(QGuiApplication, "clipboard", staticmethod(lambda: fake_cb))
    assert copy_image_to_clipboard_with_retry(blue, attempts=2, delay_s=0.0) is False

    fake_cb2 = _FakeClipboard()
    fake_cb2.succeed_on_call = 2
    monkeypatch.setattr(QGuiApplication, "clipboard", staticmethod(lambda: fake_cb2))
    assert copy_image_to_clipboard_with_retry(blue, attempts=3, delay_s=0.0) is True
    assert fake_cb2.calls == 2


def test_key_capture_escape_and_presets(tmp_path: Path) -> None:
    _ensure_app()
    settings = SettingsManager(tmp_path / "settings.json")

    filt = _KeyCaptureFilter()
    cancelled: list[bool] = []
    captured: list[str] = []
    filt.cancelled.connect(lambda: cancelled.append(True))
    filt.captured.connect(captured.append)

    esc_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert filt.eventFilter(filt, esc_ev) is True
    assert cancelled == [True]
    assert captured == []

    sd = SettingsDialog(settings)
    assert [b.text() for b in sd.preset_buttons] == ["Ctrl+`", "Ctrl+Alt+A", "Ctrl+Shift+S", "Alt+Q", "F1"]
    assert sd.chk_startup.isChecked() is True
    sd.btn_capture.setChecked(True)
    assert sd.btn_capture.isChecked() is True
    sd._apply_preset("F1")
    assert sd.btn_capture.isChecked() is False
    assert sd.edit_hotkey.text() == "F1"
    sd.close()

    wd = WelcomeDialog(settings)
    assert [b.text() for b in wd.preset_buttons] == ["Ctrl+`", "Ctrl+Alt+A", "Ctrl+Shift+S", "Alt+Q", "F1"]
    assert wd.chk_startup.isChecked() is True
    wd.btn_capture.setChecked(True)
    wd._apply_preset("Ctrl+Alt+A")
    assert wd.btn_capture.isChecked() is False
    assert wd.edit_hotkey.text() == "Ctrl+Alt+A"
    wd.close()


def test_msix_startup_updates_licenses_and_email_diag(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    opened_urls: list[str] = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        staticmethod(lambda url: opened_urls.append(url.toString()) or True),
    )

    settings = SettingsManager(tmp_path / "settings.json")

    # Non-MSIX opens RELEASES_URL
    monkeypatch.setattr(help_dialogs, "is_running_as_msix", lambda: False)
    hd_non = HelpDialog(settings)
    hd_non.btn_updates.click()
    assert RELEASES_URL in opened_urls
    legal_txt = hd_non.box_legal.toPlainText()
    assert "shiboken6" in legal_txt
    assert platform.python_version() in legal_txt
    hd_non.close()

    # ReportIssueDialog._open_email copies full diagnostics + log tail
    QGuiApplication.clipboard().setText("")
    issue_dlg = ReportIssueDialog(settings)
    issue_dlg._open_email()
    assert "Snip & Mark" in QGuiApplication.clipboard().text()
    assert any(u.startswith("mailto:") for u in opened_urls)
    issue_dlg.close()

    # MSIX opens ms-windows-store://updates and ms-settings:startupapps
    opened_urls.clear()
    monkeypatch.setattr(help_dialogs, "is_running_as_msix", lambda: True)
    monkeypatch.setattr(settings_dialog, "is_running_as_msix", lambda: True)
    monkeypatch.setattr(welcome_dialog, "is_running_as_msix", lambda: True)

    hd_msix = HelpDialog(settings)
    hd_msix.btn_updates.click()
    assert "ms-windows-store://updates" in opened_urls
    hd_msix.close()

    sd_msix = SettingsDialog(settings)
    assert sd_msix.btn_startup_settings is not None
    assert sd_msix.chk_startup.isVisible() is False
    sd_msix.btn_startup_settings.click()
    assert "ms-settings:startupapps" in opened_urls
    sd_msix.close()

    wd_msix = WelcomeDialog(settings)
    assert wd_msix.btn_startup_settings is not None
    assert wd_msix.chk_startup.isVisible() is False
    wd_msix.btn_startup_settings.click()
    assert opened_urls.count("ms-settings:startupapps") == 2
    wd_msix.close()


def test_properties_bar_narrow_screen_scrolls() -> None:
    _ensure_app()
    props = PropertiesBar()
    assert isinstance(props, QFrame)
    assert props.testAttribute(Qt.WidgetAttribute.WA_StyledBackground) is True
    assert props.sizeHint().width() > 480
    assert props.minimumSizeHint().width() <= 480
    props.resize(480, props.height())
    assert props.width() == 480


def test_app_single_instance_dispatch_and_double_snip_guard(tmp_path: Path, monkeypatch) -> None:
    from snip_and_mark import app as app_mod

    qt_app = _ensure_app()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    pre_cfg = SettingsManager(tmp_path / "SnipAndMark" / "settings.json")
    pre_cfg.first_run_completed = True
    pre_cfg.save()

    monkeypatch.setattr(qt_app, "setStyleSheet", lambda *a, **kw: None)
    monkeypatch.setattr(qt_app, "quit", lambda *a, **kw: None)
    monkeypatch.setattr(app_mod.GlobalHotkeyManager, "register", lambda self, hk: (True, ""))
    monkeypatch.setattr(app_mod.QSystemTrayIcon, "show", lambda self: None)
    monkeypatch.setattr(app_mod.QSystemTrayIcon, "showMessage", lambda *a, **kw: None)
    monkeypatch.setattr(app_mod.QTimer, "singleShot", staticmethod(lambda *a, **kw: None))

    controller = app_mod.SnipAndMarkApp(qt_app, force_welcome=False)
    try:
        called: list[str] = []
        with monkeypatch.context() as mp:
            mp.setattr(controller, "start_snip", lambda: called.append("SNIP"))
            mp.setattr(controller, "show_editor", lambda: called.append("OPEN"))
            mp.setattr(controller, "show_welcome", lambda *a, **kw: called.append("WELCOME"))

            controller._dispatch_instance_command("")
            controller._dispatch_instance_command("UNKNOWN")
            assert called == []
            controller._dispatch_instance_command("OPEN")
            controller._dispatch_instance_command("WELCOME")
            controller._dispatch_instance_command("SNIP")
            assert called == ["OPEN", "WELCOME", "SNIP"]

        ed = controller._get_editor()
        ed.show()
        assert ed.isVisible() is True
        controller.start_snip()
        assert controller._pending_snip is True
        # Editor window stays visible so users can snip directly over "Edit Last Snip"
        assert ed.isVisible() is True
        # Second rapid call while pending is safely ignored
        controller.start_snip()
        assert ed.isVisible() is True
        controller._pending_snip = False
    finally:
        controller.quit_app()
        qt_app.processEvents()


def test_logging_handles_unwritable_dir(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    bad_dir = tmp_path / "blocked"

    def _fail_mkdir(self, *args, **kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "mkdir", _fail_mkdir)
    res = setup_logging(bad_dir)
    assert res == bad_dir / "app.log"


def test_properties_bar_text_align_and_max_font_144() -> None:
    from snip_and_mark.config.style import MarkupStyle, ToolType

    _ensure_app()
    props = PropertiesBar()
    assert props.spin_font_size.maximum() == 144
    props.spin_font_size.setValue(144)
    assert props.spin_font_size.value() == 144

    emitted: list[MarkupStyle] = []
    props.style_edited.connect(emitted.append)

    for tool in (ToolType.TEXTBOX, ToolType.CALLOUT, ToolType.CLOUD_PLUS):
        props.set_context(tool, MarkupStyle(), selected_mode=False)
        assert props.align_group_widget.isVisibleTo(props) is True

    props.set_context(ToolType.SEQUENCE, MarkupStyle(), selected_mode=False)
    assert props.align_group_widget.isVisibleTo(props) is False

    props.set_context(ToolType.TEXTBOX, MarkupStyle(text_align="left"), selected_mode=True)
    props.btn_align_center.click()
    assert emitted[-1].text_align == "center"
    props.btn_align_right.click()
    assert emitted[-1].text_align == "right"
    props.close()


def test_printscreen_hint_and_startup_checkbox_ampersand(tmp_path: Path, monkeypatch) -> None:
    _ensure_app()
    opened_urls: list[str] = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        staticmethod(lambda url: opened_urls.append(url.toString()) or True),
    )
    settings = SettingsManager(tmp_path / "settings.json")

    for dlg_cls, dlg_mod in ((SettingsDialog, settings_dialog), (WelcomeDialog, welcome_dialog)):
        # Windows reserves PrintScreen -> hint appears only for the PrintScreen hotkey
        monkeypatch.setattr(dlg_mod, "is_windows_printscreen_snipping_enabled", lambda: True)
        dlg = dlg_cls(settings)
        assert "Snip && Mark" in dlg.chk_startup.text()
        assert dlg.printscreen_hint_widget.isVisibleTo(dlg) is False

        dlg.edit_hotkey.setText("PrintScreen")
        assert dlg.printscreen_hint_widget.isVisibleTo(dlg) is True
        opened_urls.clear()
        dlg.btn_printscreen_settings.click()
        assert opened_urls == ["ms-settings:easeofaccess-keyboard"]

        dlg.edit_hotkey.setText("Ctrl+Alt+A")
        assert dlg.printscreen_hint_widget.isVisibleTo(dlg) is False
        dlg.close()

        # Windows capture-on-PrintScreen already disabled -> hint stays hidden
        monkeypatch.setattr(dlg_mod, "is_windows_printscreen_snipping_enabled", lambda: False)
        dlg2 = dlg_cls(settings)
        dlg2.edit_hotkey.setText("PrintScreen")
        assert dlg2.printscreen_hint_widget.isVisibleTo(dlg2) is False
        dlg2.close()
