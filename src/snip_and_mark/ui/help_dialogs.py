from __future__ import annotations

import platform
import sys
import urllib.parse
from pathlib import Path

from PySide6 import __version__ as PYSIDE_VERSION

from PySide6.QtCore import QRectF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from snip_and_mark.config.links import (
    APP_NAME,
    APP_VERSION,
    DIRECT_CONTACT_EMAIL,
    ISSUE_REPORT_FORM_URL,
    RELEASES_URL,
    STORE_TIP_3_ID,
    STORE_TIP_5_ID,
    STORE_TIP_10_ID,
    SUGGESTION_FORM_URL,
    UGIFT_CODE,
    UGIFT_URL,
)
from snip_and_mark.config.logger import (
    collect_system_diagnostics,
    get_log_dir,
    get_recent_log_tail,
)
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.platform.win_startup import is_running_as_msix
from snip_and_mark.platform.win_store import StorePurchaseOutcome, purchase_consumable_tip
from snip_and_mark.ui.icons import make_app_icon


def _styled_card(title: str, body: str, parent: QWidget | None = None) -> QFrame:
    card = QFrame(parent)
    card.setStyleSheet(
        "QFrame { background-color: #252830; border: 1px solid #343944; border-radius: 8px; }"
        "QLabel { border: none; background: transparent; }"
    )
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 10, 14, 10)
    lay.setSpacing(4)
    lbl_t = QLabel(title)
    lbl_t.setStyleSheet("font-weight: 700; color: #93C5FD; font-size: 10pt;")
    lbl_b = QLabel(body)
    lbl_b.setWordWrap(True)
    lbl_b.setStyleSheet("color: #D1D5DB; font-size: 9.5pt;")
    lay.addWidget(lbl_t)
    lay.addWidget(lbl_b)
    return card


class HelpDialog(QDialog):
    """Help, Shortcuts, Offline Privacy & Open-Source Licenses window."""

    suggest_requested = Signal()
    donate_requested = Signal()

    def __init__(self, settings: SettingsManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(f"{APP_NAME} — Help & Shortcuts")
        self.setWindowIcon(make_app_icon())
        self.resize(620, 500)

        root = QVBoxLayout(self)
        root.setSpacing(12)

        tabs = QTabWidget(self)
        tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #343944; border-radius: 6px; background: #1E2025; }"
            "QTabBar::tab { background: #252830; color: #9CA3AF; padding: 7px 14px; border-top-left-radius: 5px; border-top-right-radius: 5px; margin-right: 2px; }"
            "QTabBar::tab:selected { background: #2563EB; color: #FFFFFF; font-weight: 600; }"
        )

        # --- Tab 1: Guide ---
        tab_guide = QWidget()
        g_lay = QVBoxLayout(tab_guide)
        g_lay.setSpacing(10)
        g_lay.setContentsMargins(12, 12, 12, 12)
        g_lay.addWidget(
            _styled_card(
                "1. Capture & Auto-Highlight",
                f"Press {settings.hotkey} (or click the System Tray icon) to freeze all monitors. "
                "Hover over any window, explorer pane, or webpage card and click once to select it, "
                "or drag across multiple monitors. Press Tab while hovering to toggle full-window vs inner element. "
                "Use the 8 blue handles to fine-tune the snip rectangle anytime before copying, saving, or pinning.",
            )
        )
        g_lay.addWidget(
            _styled_card(
                "2. Vector Markups & Saved Defaults",
                "• Callout (Q) & Cloud+ (K): Point arrow/cloud at target, place comment box, type, and press Esc or click outside to keep text.\n"
                "• Highlight Infill: On Rectangle (R), Ellipse (E), or Cloud (C), check Fill + Highlight (keeps dark text crisp); uncheck Border for borderless highlights.\n"
                "• Per-Tool Defaults: Customize stroke, fill, font, or blur strength and click ★ Set as Default.",
            )
        )
        g_lay.addWidget(
            _styled_card(
                "3. Pin to Screen & Re-Edit Last 20 Snips",
                "Click Pin (Ctrl+P) to float your snip always-on-top, or Email (Ctrl+M) to copy & attach PNG/JPG to a new draft email. "
                "Finished a snip and want to tweak or add more markups? Open System Tray -> Edit Last Snip (or Recent Snips) "
                "to reopen any of your last 20 snips with all vector markups still 100% editable.",
            )
        )
        g_lay.addStretch(1)
        tabs.addTab(tab_guide, "How to Use")

        # --- Tab 2: Shortcuts ---
        tab_keys = QWidget()
        k_lay = QVBoxLayout(tab_keys)
        k_lay.setContentsMargins(12, 12, 12, 12)
        shortcuts_text = (
            f"{settings.hotkey:<18} Start new screen snip\n"
            f"{'Tab (hover)':<18} Toggle element vs full-window highlight\n"
            f"{'Enter / F':<18} Capture active monitor\n"
            f"{'V / Esc':<18} Select tool / Esc (exit text -> Select (V) -> Copy & exit)\n"
            f"{'F2':<18} Edit text on selected text box / callout (F2 again or Esc to exit)\n"
            f"{'Q':<18} Callout (Arrow + Comment Box)\n"
            f"{'C / K':<18} Revision Cloud / Cloud+\n"
            f"{'A / L / N':<18} Arrow / Line / Polyline\n"
            f"{'R / E':<18} Rectangle / Ellipse\n"
            f"{'H / P':<18} Highlighter / Freehand Pen\n"
            f"{'T / S / B':<18} Text Box / Sequence Pin (1,2,3) / Blur\n"
            f"{'Ctrl+C / Ctrl+S':<18} Copy to Clipboard / Save Image\n"
            f"{'Ctrl+M':<18} Copy snip & attach to new draft email (PNG/JPG)\n"
            f"{'Ctrl+P':<18} Pin floating snip to screen\n"
            f"{'Ctrl+Drag / Ctrl+D':<18} Duplicate markup (hold Shift to lock straight)\n"
            f"{'Shift+Drag':<18} Move markup straight horizontally or vertically\n"
            f"{'Alt+Z':<18} Fit text / comment box tightly to text\n"
            f"{'Ctrl+Z / Ctrl+Y':<18} Undo / Redo\n"
            f"{'Arrows / Shift+Arrow':<18} Nudge selected markup 1 px / 10 px"
        )
        box_keys = QPlainTextEdit(shortcuts_text)
        box_keys.setReadOnly(True)
        box_keys.setStyleSheet(
            "background-color: #16181D; border: 1px solid #343944; border-radius: 6px; "
            "font-family: Consolas, monospace; font-size: 9.5pt; padding: 10px; color: #E5E7EB;"
        )
        k_lay.addWidget(box_keys)
        tabs.addTab(tab_keys, "Keyboard Shortcuts")

        # --- Tab 3: Privacy & Open-Source Licenses ---
        tab_legal = QWidget()
        l_lay = QVBoxLayout(tab_legal)
        l_lay.setContentsMargins(12, 12, 12, 12)
        legal_text = (
            f"{APP_NAME} v{APP_VERSION}\n"
            "100% Free • 100% Offline • Zero Telemetry\n\n"
            "Privacy Promise:\n"
            "Snip & Mark never phones home, never runs background network requests, and never uploads "
            "screenshots. Settings and crash logs are stored strictly on your local computer under %APPDATA%\\SnipAndMark.\n\n"
            "Third-Party Open-Source Notices:\n"
            f"• PySide6 {PYSIDE_VERSION} / Qt 6 & shiboken6 — Licensed under GNU LGPLv3.\n"
            "  Snip & Mark dynamically links unmodified Qt6/PySide6/shiboken6 shared libraries in the "
            "application directory so users may inspect or replace them as permitted under LGPLv3.\n"
            f"• Python {platform.python_version()} — Python Software Foundation (PSF-2.0) License.\n"
            "• Pillow — Historical Permission Notice and Disclaimer (HPND / MIT-CMU).\n"
            "• comtypes — MIT License.\n\n"
            "See THIRD_PARTY_NOTICES.md and LICENSE in the application folder for full details and source links.\n"
        )
        self.box_legal = QPlainTextEdit(legal_text)
        self.box_legal.setReadOnly(True)
        self.box_legal.setStyleSheet(
            "background-color: #16181D; border: 1px solid #343944; border-radius: 6px; "
            "font-size: 9.5pt; padding: 10px; color: #D1D5DB;"
        )
        l_lay.addWidget(self.box_legal)
        tabs.addTab(tab_legal, "Privacy & Licenses")

        root.addWidget(tabs, 1)

        footer = QHBoxLayout()
        btn_suggest = QPushButton("Make a Suggestion")
        btn_suggest.clicked.connect(self._on_suggest)
        self.btn_updates = QPushButton("Check for Updates")
        self.btn_updates.clicked.connect(self._open_updates)
        if is_running_as_msix():
            self.btn_updates.setToolTip("Open Microsoft Store to check for updates")
        btn_donate = QPushButton("Zack's College Fund")
        btn_donate.clicked.connect(self._on_donate)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("AccentBtn")
        btn_close.clicked.connect(self.accept)

        footer.addWidget(btn_suggest)
        footer.addWidget(self.btn_updates)
        footer.addWidget(btn_donate)
        footer.addStretch(1)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    def _open_updates(self) -> None:
        target = "ms-windows-store://updates" if is_running_as_msix() else RELEASES_URL
        QDesktopServices.openUrl(QUrl(target))

    def _on_suggest(self) -> None:
        self.accept()
        self.suggest_requested.emit()

    def _on_donate(self) -> None:
        self.accept()
        self.donate_requested.emit()


class SuggestionDialog(QDialog):
    """Make a Suggestion dialog — Google Form primary, direct email secondary."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Make a Suggestion")
        self.setWindowIcon(make_app_icon())
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)

        intro = QLabel(
            "Have an idea for a new markup tool, shortcut, or workflow improvement? "
            "Share it below — every suggestion helps make Snip & Mark better!"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        self.btn_google_form = QPushButton("Open Suggestion Form (Google Form)")
        self.btn_google_form.setObjectName("AccentBtn")
        self.btn_google_form.setMinimumHeight(36)
        self.btn_google_form.clicked.connect(self._open_form)
        root.addWidget(self.btn_google_form)

        sep_lbl = QLabel("Or reach out directly:")
        sep_lbl.setStyleSheet("color: #9CA3AF; padding-top: 4px;")
        root.addWidget(sep_lbl)

        email_row = QHBoxLayout()
        self.btn_email = QPushButton(f"Email Me Directly ({DIRECT_CONTACT_EMAIL})")
        self.btn_email.clicked.connect(self._open_email)
        self.btn_copy_email = QPushButton("Copy Email")
        self.btn_copy_email.setFixedWidth(100)
        self.btn_copy_email.clicked.connect(self._copy_email)
        email_row.addWidget(self.btn_email, 1)
        email_row.addWidget(self.btn_copy_email)
        root.addLayout(email_row)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        close_row.addWidget(btn_close)
        root.addLayout(close_row)

    def _open_form(self) -> None:
        QDesktopServices.openUrl(QUrl(SUGGESTION_FORM_URL))

    def _open_email(self) -> None:
        subj = urllib.parse.quote(f"{APP_NAME} v{APP_VERSION} Suggestion")
        body = urllib.parse.quote("Hi Brian,\n\nHere is my suggestion for Snip & Mark:\n\n")
        QDesktopServices.openUrl(QUrl(f"mailto:{DIRECT_CONTACT_EMAIL}?subject={subj}&body={body}"))

    def _copy_email(self) -> None:
        QGuiApplication.clipboard().setText(DIRECT_CONTACT_EMAIL)
        self.btn_copy_email.setText("Copied!")
        QTimer.singleShot(1600, lambda: self.btn_copy_email.setText("Copy Email"))


class ReportIssueDialog(QDialog):
    """Report a Technical Issue dialog with offline diagnostics + Google Form & Email options."""

    def __init__(self, settings: SettingsManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(f"{APP_NAME} — Report a Technical Issue")
        self.setWindowIcon(make_app_icon())
        self.resize(560, 470)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        intro = QLabel(
            "Below are your non-sensitive system diagnostics and recent local error logs "
            "(no screenshots are included). Copy them into the issue form or email them directly:"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        self._diagnostics_text = (
            collect_system_diagnostics(settings.hotkey)
            + "\n\n--- Recent Local Log ---\n"
            + get_recent_log_tail(30)
        )
        self.text_diag = QPlainTextEdit(self._diagnostics_text)
        self.text_diag.setReadOnly(True)
        self.text_diag.setStyleSheet(
            "background-color: #16181D; border: 1px solid #343944; border-radius: 6px; "
            "font-family: Consolas, monospace; font-size: 8.5pt; padding: 8px; color: #D1D5DB;"
        )
        root.addWidget(self.text_diag, 1)

        util_row = QHBoxLayout()
        self.btn_copy_diag = QPushButton("Copy Diagnostics")
        self.btn_copy_diag.clicked.connect(self._copy_diagnostics)
        self.btn_open_logs = QPushButton("Open Logs Folder")
        self.btn_open_logs.clicked.connect(self._open_logs_folder)
        util_row.addWidget(self.btn_copy_diag)
        util_row.addWidget(self.btn_open_logs)
        util_row.addStretch(1)
        root.addLayout(util_row)

        self.btn_issue_form = QPushButton("Copy Diagnostics && Open Issue Form (Google Form)")
        self.btn_issue_form.setObjectName("AccentBtn")
        self.btn_issue_form.setMinimumHeight(36)
        self.btn_issue_form.clicked.connect(self._open_form)
        root.addWidget(self.btn_issue_form)

        email_row = QHBoxLayout()
        self.btn_email_issue = QPushButton(f"Email Issue Directly ({DIRECT_CONTACT_EMAIL})")
        self.btn_email_issue.clicked.connect(self._open_email)
        self.btn_copy_email = QPushButton("Copy Email")
        self.btn_copy_email.setFixedWidth(100)
        self.btn_copy_email.clicked.connect(self._copy_email)
        email_row.addWidget(self.btn_email_issue, 1)
        email_row.addWidget(self.btn_copy_email)
        root.addLayout(email_row)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        close_row.addWidget(btn_close)
        root.addLayout(close_row)

    def _copy_diagnostics(self) -> None:
        QGuiApplication.clipboard().setText(self._diagnostics_text)
        self.btn_copy_diag.setText("Copied!")
        QTimer.singleShot(1600, lambda: self.btn_copy_diag.setText("Copy Diagnostics"))

    def _open_logs_folder(self) -> None:
        log_dir = get_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))

    def _open_form(self) -> None:
        self._copy_diagnostics()
        QDesktopServices.openUrl(QUrl(ISSUE_REPORT_FORM_URL))

    def _open_email(self) -> None:
        self._copy_diagnostics()
        subj = urllib.parse.quote(f"{APP_NAME} v{APP_VERSION} Issue Report")
        summary = collect_system_diagnostics(self.settings.hotkey)
        body = urllib.parse.quote(
            f"What happened:\n\n\nSteps to reproduce:\n\n\n--- System Info ---\n{summary}\n\n"
            "(Full diagnostics and recent local log were copied to your clipboard — paste below if helpful.)\n"
        )
        QDesktopServices.openUrl(QUrl(f"mailto:{DIRECT_CONTACT_EMAIL}?subject={subj}&body={body}"))

    def _copy_email(self) -> None:
        QGuiApplication.clipboard().setText(DIRECT_CONTACT_EMAIL)
        self.btn_copy_email.setText("Copied!")
        QTimer.singleShot(1600, lambda: self.btn_copy_email.setText("Copy Email"))


def _resolve_ui_asset(filename: str) -> Path:
    local = Path(__file__).resolve().parent / "assets" / filename
    if local.exists():
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "snip_and_mark" / "ui" / "assets" / filename
    return local


def _make_round_avatar_pixmap(
    path: Path,
    size: int = 112,
    border_color: str = "#FBBF24",
    border_width: float = 2.5,
) -> QPixmap:
    src = QPixmap(str(path))
    if src.isNull():
        return QPixmap()

    dpr = 2
    px = size * dpr
    out = QPixmap(px, px)
    out.fill(Qt.GlobalColor.transparent)

    p = QPainter(out)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)

    inset = border_width * dpr * 0.5 + 1.0
    circle_rect = QRectF(inset, inset, px - 2.0 * inset, px - 2.0 * inset)

    clip_path = QPainterPath()
    clip_path.addEllipse(circle_rect)
    p.save()
    p.setClipPath(clip_path)
    scaled = src.scaled(
        px,
        px,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    sx = (px - scaled.width()) // 2
    sy = (px - scaled.height()) // 2
    p.drawPixmap(sx, sy, scaled)
    p.restore()

    pen = QPen(QColor(border_color), border_width * dpr)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(circle_rect)
    p.end()

    out.setDevicePixelRatio(float(dpr))
    return out


class _StoreTipThread(QThread):
    finished_outcome = Signal(object)

    def __init__(self, store_id: str, hwnd: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store_id = store_id
        self.hwnd = hwnd

    def run(self) -> None:
        outcome = purchase_consumable_tip(self.store_id, self.hwnd)
        self.finished_outcome.emit(outcome)


class DonateDialog(QDialog):
    """Voluntary College Fund (Ugift 529) & Microsoft Store Tip Jar support window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Support Zack's College Fund — Tip Jar")
        self.setWindowIcon(make_app_icon())
        self.setMinimumWidth(540)
        self._tip_thread: _StoreTipThread | None = None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        hero_row = QHBoxLayout()
        hero_row.setSpacing(16)

        self.lbl_zack_photo = QLabel(self)
        self.lbl_zack_photo.setFixedSize(112, 112)
        self.lbl_zack_photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar = _make_round_avatar_pixmap(_resolve_ui_asset("zack.png"), size=112)
        if not avatar.isNull():
            self.lbl_zack_photo.setPixmap(avatar)
            hero_row.addWidget(self.lbl_zack_photo, 0, Qt.AlignmentFlag.AlignTop)
        else:
            self.lbl_zack_photo.hide()

        hero_text = QVBoxLayout()
        hero_text.setSpacing(6)

        hdr = QLabel(f"{APP_NAME} is 100% Free Forever — Nothing is locked behind a paywall.")
        hdr.setWordWrap(True)
        hdr.setStyleSheet("font-size: 11.5pt; font-weight: 700; color: #F9FAFB;")
        hero_text.addWidget(hdr)

        self.lbl_story = QLabel(
            "However, if you find this tool to be valuable to you, please consider "
            "contributing (any amount at all) to my son Zack's college fund. "
            "Ugift is preferred because 100% of your gift goes straight into Zack's 529 "
            "with zero fees — or feel free to use the Tip Jar via Microsoft Store Checkout below."
        )
        self.lbl_story.setWordWrap(True)
        self.lbl_story.setStyleSheet("color: #D1D5DB;")
        hero_text.addWidget(self.lbl_story)
        hero_text.addStretch(1)

        hero_row.addLayout(hero_text, 1)
        root.addLayout(hero_row)

        # Option 1 (Preferred): Direct Ugift 529 contribution
        ugift_card = QFrame(self)
        ugift_card.setStyleSheet(
            "QFrame { background-color: #252830; border: 1px solid #3B82F6; border-radius: 8px; }"
            "QLabel { border: none; background: transparent; }"
        )
        u_lay = QVBoxLayout(ugift_card)
        u_lay.setContentsMargins(14, 12, 14, 12)
        u_lay.setSpacing(8)
        u_title = QLabel("Preferred: Contribute Directly to Zack's 529 College Fund (Ugift)")
        u_title.setStyleSheet("font-weight: 700; color: #93C5FD;")
        u_lay.addWidget(u_title)

        code_row = QHBoxLayout()
        code_lbl = QLabel("Ugift Code:")
        code_box = QLabel(UGIFT_CODE)
        code_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        code_box.setStyleSheet(
            "background-color: #16181D; border: 1px solid #4B5563; border-radius: 5px; "
            "padding: 5px 10px; font-family: Consolas, monospace; font-weight: 700; color: #FBBF24;"
        )
        self.btn_copy_ugift = QPushButton("Copy Code")
        self.btn_copy_ugift.clicked.connect(self._copy_ugift_code)
        code_row.addWidget(code_lbl)
        code_row.addWidget(code_box, 1)
        code_row.addWidget(self.btn_copy_ugift)
        u_lay.addLayout(code_row)

        self.btn_open_ugift = QPushButton("Copy Ugift Code && Open Ugift529.com")
        self.btn_open_ugift.setObjectName("AccentBtn")
        self.btn_open_ugift.setMinimumHeight(34)
        self.btn_open_ugift.clicked.connect(self._copy_and_open_ugift)
        u_lay.addWidget(self.btn_open_ugift)

        self.lbl_ugift_info = QLabel(
            "Ugift (operated by Ascensus) is the official, fee-free 529 gifting service — "
            "100% of your gift goes straight into Zack's 529 college savings account."
        )
        self.lbl_ugift_info.setWordWrap(True)
        self.lbl_ugift_info.setStyleSheet("color: #9CA3AF; font-size: 8.5pt;")
        u_lay.addWidget(self.lbl_ugift_info)
        root.addWidget(ugift_card)

        # Option 2: 1-Click Tip Jar via Microsoft Store Checkout
        tip_card = QFrame(self)
        tip_card.setStyleSheet(
            "QFrame { background-color: #252830; border: 1px solid #343944; border-radius: 8px; }"
            "QLabel { border: none; background: transparent; }"
        )
        c_lay = QVBoxLayout(tip_card)
        c_lay.setContentsMargins(14, 12, 14, 12)
        c_lay.setSpacing(8)
        c_title = QLabel("Alternative: 1-Click Tip Jar (Microsoft Store Checkout)")
        c_title.setStyleSheet("font-weight: 700; color: #E5E7EB;")
        c_lay.addWidget(c_title)

        c_sub = QLabel(
            "Quick in-app tip using your Microsoft Store account (card, PayPal, or Store balance):"
        )
        c_sub.setWordWrap(True)
        c_sub.setStyleSheet("color: #9CA3AF; font-size: 8.5pt;")
        c_lay.addWidget(c_sub)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_tip_3 = QPushButton("$3 Tip")
        self.btn_tip_5 = QPushButton("$5 Tip")
        self.btn_tip_10 = QPushButton("$10 Tip")
        for btn, store_id in (
            (self.btn_tip_3, STORE_TIP_3_ID),
            (self.btn_tip_5, STORE_TIP_5_ID),
            (self.btn_tip_10, STORE_TIP_10_ID),
        ):
            btn.setMinimumHeight(34)
            btn.clicked.connect(lambda _=False, sid=store_id: self._start_store_tip(sid))
            btn_row.addWidget(btn)
        c_lay.addLayout(btn_row)

        self.lbl_tip_status = QLabel("")
        self.lbl_tip_status.setWordWrap(True)
        self.lbl_tip_status.setVisible(False)
        c_lay.addWidget(self.lbl_tip_status)
        root.addWidget(tip_card)

        bottom = QHBoxLayout()
        note = QLabel("Completely optional — thank you for using Snip & Mark!")
        note.setStyleSheet("color: #9CA3AF; font-size: 8.5pt;")
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        bottom.addWidget(note, 1)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)

    def _set_tip_buttons_enabled(self, enabled: bool) -> None:
        for btn in (self.btn_tip_3, self.btn_tip_5, self.btn_tip_10):
            btn.setEnabled(enabled)

    def _start_store_tip(self, store_id: str) -> None:
        if self._tip_thread is not None and self._tip_thread.isRunning():
            return
        self._set_tip_buttons_enabled(False)
        self.lbl_tip_status.setStyleSheet("color: #93C5FD; font-size: 9pt;")
        self.lbl_tip_status.setText("Opening Microsoft Store Checkout...")
        self.lbl_tip_status.setVisible(True)

        thread = _StoreTipThread(store_id, int(self.winId()), self)
        thread.finished_outcome.connect(self._on_store_tip_finished)
        thread.finished.connect(thread.deleteLater)
        self._tip_thread = thread
        thread.start()

    def _on_store_tip_finished(self, outcome: StorePurchaseOutcome) -> None:
        self._tip_thread = None
        self._set_tip_buttons_enabled(True)
        color = "#4ADE80" if outcome.succeeded else "#FBBF24"
        self.lbl_tip_status.setStyleSheet(f"color: {color}; font-size: 9pt;")
        self.lbl_tip_status.setText(outcome.message)
        self.lbl_tip_status.setVisible(True)

    def closeEvent(self, event) -> None:
        if self._tip_thread is not None and self._tip_thread.isRunning():
            self._tip_thread.wait(1500)
        super().closeEvent(event)

    def _copy_ugift_code(self) -> None:
        QGuiApplication.clipboard().setText(UGIFT_CODE)
        self.btn_copy_ugift.setText("Copied!")
        QTimer.singleShot(1600, lambda: self.btn_copy_ugift.setText("Copy Code"))

    def _copy_and_open_ugift(self) -> None:
        self._copy_ugift_code()
        QDesktopServices.openUrl(QUrl(UGIFT_URL))
