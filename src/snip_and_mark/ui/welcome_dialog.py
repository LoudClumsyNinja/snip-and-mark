from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snip_and_mark.config.links import APP_NAME, APP_VERSION
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.platform.win_hotkey import (
    is_windows_printscreen_snipping_enabled,
    parse_hotkey_string,
)
from snip_and_mark.platform.win_startup import is_running_as_msix
from snip_and_mark.ui.icons import make_app_icon
from snip_and_mark.ui.properties_bar import CrispCheckBox
from snip_and_mark.ui.settings_dialog import (
    PRINTSCREEN_KEY,
    _KeyCaptureFilter,
    create_printscreen_hint_widget,
)


class WelcomeDialog(QDialog):
    """First-run onboarding card introducing Tray mode, hotkey customization, and Tip Jar."""

    snip_requested = Signal()
    donate_requested = Signal()

    def __init__(self, settings: SettingsManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._capture_filter = _KeyCaptureFilter(self)
        self._capture_filter.captured.connect(self._on_captured_hotkey)
        self._capture_filter.cancelled.connect(self._on_capture_cancelled)

        self.setWindowTitle(f"Welcome to {APP_NAME}!")
        self.setWindowIcon(make_app_icon())
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setSpacing(12)

        title = QLabel(f"Welcome to {APP_NAME} v{APP_VERSION}")
        title.setStyleSheet("font-size: 14pt; font-weight: 700; color: #F9FAFB;")
        root.addWidget(title)

        sub = QLabel(
            "Snip & Mark runs quietly in your Windows System Tray (bottom-right near the clock) "
            "so you can capture and annotate anywhere with zero pop-up windows."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #D1D5DB;")
        root.addWidget(sub)

        # Quick-start card
        guide = QFrame(self)
        guide.setStyleSheet(
            "QFrame { background-color: #252830; border: 1px solid #343944; border-radius: 8px; }"
            "QLabel { border: none; background: transparent; }"
        )
        g_lay = QVBoxLayout(guide)
        g_lay.setContentsMargins(14, 10, 14, 10)
        g_lay.setSpacing(5)
        for line in (
            "1. Hover over any window/card and click (or drag across monitors) to snip.",
            "2. Use Callouts (Q), Cloud+ (K), Borderless Highlights, and saved Defaults.",
            "3. Click Pushpin (Ctrl+P) to float snips on screen and scroll to zoom — or ? anytime for Help & Zack's College Fund Tip Jar.",
        ):
            lbl = QLabel(line)
            lbl.setWordWrap(True)
            g_lay.addWidget(lbl)
        root.addWidget(guide)

        # Hotkey + Startup setup
        form = QFormLayout()
        form.setSpacing(8)

        hk_row = QHBoxLayout()
        self.edit_hotkey = QLineEdit(settings.hotkey)
        self.btn_capture = QPushButton("Capture...")
        self.btn_capture.setCheckable(True)
        self.btn_capture.toggled.connect(self._toggle_capture)
        hk_row.addWidget(self.edit_hotkey, 1)
        hk_row.addWidget(self.btn_capture)
        form.addRow("Your Snip Hotkey:", hk_row)

        presets_row = QHBoxLayout()
        presets_row.setSpacing(5)
        self.preset_buttons: list[QPushButton] = []
        for preset in ("Ctrl+`", "Ctrl+Alt+A", "Ctrl+Shift+S", "Alt+Q", "F1"):
            btn = QPushButton(preset)
            btn.setStyleSheet("padding: 3px 7px; font-size: 8.5pt;")
            btn.clicked.connect(lambda _=False, p=preset: self._apply_preset(p))
            presets_row.addWidget(btn)
            self.preset_buttons.append(btn)
        presets_row.addStretch(1)
        form.addRow("Suggested HotKeys:", presets_row)

        self.printscreen_hint_widget, self.btn_printscreen_settings = create_printscreen_hint_widget(self)
        form.addRow("", self.printscreen_hint_widget)
        self.edit_hotkey.textChanged.connect(self._update_printscreen_hint)
        self._update_printscreen_hint()

        self.chk_startup = CrispCheckBox("Start Snip && Mark automatically when Windows starts")
        self.chk_startup.setChecked(settings.launch_at_startup)
        self.btn_startup_settings: QPushButton | None = None
        if is_running_as_msix():
            self.chk_startup.setVisible(False)
            startup_row = QHBoxLayout()
            startup_lbl = QLabel("Windows Startup:")
            startup_lbl.setStyleSheet("color: #D1D5DB;")
            self.btn_startup_settings = QPushButton("Open Windows Startup Settings...")
            self.btn_startup_settings.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl("ms-settings:startupapps"))
            )
            startup_row.addWidget(startup_lbl)
            startup_row.addWidget(self.btn_startup_settings)
            startup_row.addStretch(1)
            form.addRow("", startup_row)
        else:
            form.addRow("", self.chk_startup)

        root.addLayout(form)

        # Bottom actions
        bottom = QHBoxLayout()
        self.btn_donate = QPushButton("Zack's College Fund Tip Jar")
        self.btn_donate.clicked.connect(self._on_donate)
        bottom.addWidget(self.btn_donate)
        bottom.addStretch(1)

        self.btn_tray = QPushButton("Run in System Tray")
        self.btn_tray.clicked.connect(lambda: self._save_and_close(start_snip=False))
        self.btn_try_snip = QPushButton("Try a Snip Now")
        self.btn_try_snip.setObjectName("AccentBtn")
        self.btn_try_snip.clicked.connect(lambda: self._save_and_close(start_snip=True))

        bottom.addWidget(self.btn_tray)
        bottom.addWidget(self.btn_try_snip)
        root.addLayout(bottom)

    def _update_printscreen_hint(self, *_args) -> None:
        show = (
            parse_hotkey_string(self.edit_hotkey.text().strip()) == PRINTSCREEN_KEY
            and is_windows_printscreen_snipping_enabled()
        )
        self.printscreen_hint_widget.setVisible(show)

    def _toggle_capture(self, active: bool) -> None:
        if active:
            self.btn_capture.setText("Press keys...")
            self.edit_hotkey.installEventFilter(self._capture_filter)
            self.edit_hotkey.setFocus()
        else:
            self.btn_capture.setText("Capture...")
            self.edit_hotkey.removeEventFilter(self._capture_filter)

    def _on_captured_hotkey(self, combo: str) -> None:
        self.edit_hotkey.setText(combo)
        self.btn_capture.setChecked(False)

    def _on_capture_cancelled(self) -> None:
        self.btn_capture.setChecked(False)

    def _apply_preset(self, preset: str) -> None:
        if self.btn_capture.isChecked():
            self.btn_capture.setChecked(False)
        self.edit_hotkey.setText(preset)

    def _apply_settings(self) -> bool:
        hk = self.edit_hotkey.text().strip()
        if parse_hotkey_string(hk) is None:
            QMessageBox.warning(
                self,
                "Invalid Hotkey",
                f"'{hk}' is not a valid hotkey combination.",
            )
            return False
        self.accepted_hotkey = hk
        self.accepted_startup = self.chk_startup.isChecked()
        self.settings.first_run_completed = True
        self.settings.save()
        return True

    def _save_and_close(self, start_snip: bool) -> None:
        if not self._apply_settings():
            return
        self.accept()
        if start_snip:
            self.snip_requested.emit()

    def _on_donate(self) -> None:
        if self._apply_settings():
            self.accept()
            self.donate_requested.emit()

    def reject(self) -> None:
        self.settings.first_run_completed = True
        self.settings.save()
        super().reject()
