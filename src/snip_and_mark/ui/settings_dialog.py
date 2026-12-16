from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.platform.win_hotkey import (
    is_windows_printscreen_snipping_enabled,
    parse_hotkey_string,
)
from snip_and_mark.platform.win_startup import get_launch_at_startup, is_running_as_msix
from snip_and_mark.ui.properties_bar import CrispCheckBox

PRINTSCREEN_KEY = (0, 0x2C)


def create_printscreen_hint_widget(parent: QWidget | None = None) -> tuple[QWidget, QPushButton]:
    """Amber note + button that opens Windows keyboard settings for the PrintScreen takeover."""
    box = QWidget(parent)
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(5)
    note = QLabel(
        "Windows 11 reserves PrintScreen by default. Turn off 'Use the Print screen key "
        "to open screen capture' in Windows Keyboard Settings so PrintScreen triggers "
        "Snip && Mark."
    )
    note.setWordWrap(True)
    note.setStyleSheet("color: #FBBF24; font-size: 8.5pt;")
    btn = QPushButton("Open Windows Keyboard Settings...")
    btn.clicked.connect(
        lambda: QDesktopServices.openUrl(QUrl("ms-settings:easeofaccess-keyboard"))
    )
    row = QHBoxLayout()
    row.addWidget(btn)
    row.addStretch(1)
    lay.addWidget(note)
    lay.addLayout(row)
    box.setVisible(False)
    return box, btn


class _KeyCaptureFilter(QObject):
    captured = Signal(str)
    cancelled = Signal()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            key = event.key()
            if key == Qt.Key.Key_Escape:
                self.cancelled.emit()
                return True
            if key in (
                Qt.Key.Key_Control,
                Qt.Key.Key_Shift,
                Qt.Key.Key_Alt,
                Qt.Key.Key_Meta,
            ):
                return True
            mods = event.modifiers()
            parts: list[str] = []
            if mods & Qt.KeyboardModifier.ControlModifier:
                parts.append("Ctrl")
            if mods & Qt.KeyboardModifier.AltModifier:
                parts.append("Alt")
            if mods & Qt.KeyboardModifier.ShiftModifier:
                parts.append("Shift")
            if mods & Qt.KeyboardModifier.MetaModifier:
                parts.append("Win")

            if key == Qt.Key.Key_Print:
                key_str = "PrintScreen"
            else:
                seq = QKeySequence(key).toString(QKeySequence.SequenceFormat.PortableText)
                key_str = seq.strip()
            if key_str:
                parts.append(key_str)
                combo = "+".join(parts)
                if parse_hotkey_string(combo) is not None:
                    self.captured.emit(combo)
            return True
        return super().eventFilter(obj, event)


class SettingsDialog(QDialog):
    defaults_reset = Signal()
    welcome_requested = Signal()

    def __init__(self, settings: SettingsManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._capturing: bool = False
        self._capture_filter = _KeyCaptureFilter(self)
        self._capture_filter.captured.connect(self._on_captured_hotkey)
        self._capture_filter.cancelled.connect(self._on_capture_cancelled)

        self.setWindowTitle("Customize Snip & Mark")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        # Hotkey row
        hk_row = QHBoxLayout()
        self.edit_hotkey = QLineEdit(settings.hotkey)
        self.edit_hotkey.setPlaceholderText("e.g. Ctrl+`")
        self.btn_capture = QPushButton("Capture...")
        self.btn_capture.setCheckable(True)
        self.btn_capture.toggled.connect(self._toggle_capture)
        hk_row.addWidget(self.edit_hotkey, 1)
        hk_row.addWidget(self.btn_capture)
        form.addRow("Global Snip Hotkey:", hk_row)

        # Suggested hotkey buttons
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

        # Overflow background
        self.combo_overflow_bg = QComboBox()
        self.combo_overflow_bg.addItem("White (#FFFFFF)", "white")
        self.combo_overflow_bg.addItem("Transparent (PNG Alpha)", "transparent")
        self.combo_overflow_bg.addItem("Dark Slate (#1E2025)", "dark")
        idx = self.combo_overflow_bg.findData(settings.overflow_bg)
        self.combo_overflow_bg.setCurrentIndex(max(0, idx))
        form.addRow("Export Margin Background:", self.combo_overflow_bg)

        # Email attachment format
        self.combo_email_format = QComboBox()
        self.combo_email_format.addItem("PNG Image (.png) - Crisp text & markups", "png")
        self.combo_email_format.addItem("JPEG Image (.jpg) - Smaller file size", "jpg")
        idx_em = self.combo_email_format.findData(settings.email_format)
        self.combo_email_format.setCurrentIndex(max(0, idx_em))
        form.addRow("Email Attachment Format:", self.combo_email_format)

        # Minimize to tray
        self.chk_tray = CrispCheckBox("Minimize Editor to System Tray on close")
        self.chk_tray.setChecked(settings.minimize_to_tray)
        form.addRow("", self.chk_tray)

        # Launch at Windows startup
        self.chk_startup = CrispCheckBox("Start Snip && Mark automatically when Windows starts")
        self.btn_startup_settings: QPushButton | None = None
        if is_running_as_msix():
            self.chk_startup.setChecked(settings.launch_at_startup)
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
            self.chk_startup.setChecked(settings.launch_at_startup or get_launch_at_startup())
            form.addRow("", self.chk_startup)

        root.addLayout(form)

        note = QLabel(
            "Tip: You can customize any tool's color, border, highlight infill, or font "
            "in the Properties Bar and click 'Set as Default'."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #9CA3AF; font-size: 8.5pt;")
        root.addWidget(note)

        bottom_row = QHBoxLayout()
        self.btn_reset_defaults = QPushButton("Reset All Tool Defaults")
        self.btn_reset_defaults.clicked.connect(self._reset_all_defaults)
        self.btn_welcome = QPushButton("Welcome Guide...")
        self.btn_welcome.clicked.connect(self._open_welcome)
        bottom_row.addWidget(self.btn_reset_defaults)
        bottom_row.addWidget(self.btn_welcome)
        bottom_row.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        bottom_row.addWidget(buttons)
        root.addLayout(bottom_row)

    def _update_printscreen_hint(self, *_args) -> None:
        show = (
            parse_hotkey_string(self.edit_hotkey.text().strip()) == PRINTSCREEN_KEY
            and is_windows_printscreen_snipping_enabled()
        )
        self.printscreen_hint_widget.setVisible(show)

    def _toggle_capture(self, active: bool) -> None:
        self._capturing = active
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

    def _reset_all_defaults(self) -> None:
        self.settings.reset_all_tool_defaults()
        self.defaults_reset.emit()
        QMessageBox.information(
            self,
            "Defaults Reset",
            "All tool defaults have been restored to built-in styles.",
        )

    def _open_welcome(self) -> None:
        self.reject()
        self.welcome_requested.emit()

    def _on_accept(self) -> None:
        hk = self.edit_hotkey.text().strip()
        if parse_hotkey_string(hk) is None:
            QMessageBox.warning(
                self,
                "Invalid Hotkey",
                f"'{hk}' is not a valid hotkey combination.\nExamples: Ctrl+`, Ctrl+Alt+A, Ctrl+Shift+S, Alt+Q, F1.",
            )
            return
        self.accepted_hotkey = hk
        self.accepted_overflow_bg = str(self.combo_overflow_bg.currentData() or "white")
        self.accepted_email_format = str(self.combo_email_format.currentData() or "png")
        self.accepted_minimize_to_tray = self.chk_tray.isChecked()
        self.accepted_launch_at_startup = self.chk_startup.isChecked()
        self.accept()
