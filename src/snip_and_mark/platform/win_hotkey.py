from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
from typing import Tuple

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

_SPECIAL_VKS: dict[str, int] = {
    "PRINTSCREEN": 0x2C,
    "PRTSC": 0x2C,
    "SNAPSHOT": 0x2C,
    "PRINT": 0x2C,
    "SPACE": 0x20,
    "TAB": 0x09,
    "RETURN": 0x0D,
    "ENTER": 0x0D,
    "INSERT": 0x2D,
    "INS": 0x2D,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PGUP": 0x21,
    "PAGEDOWN": 0x22,
    "PGDOWN": 0x22,
    "PGDN": 0x22,
    "PAUSE": 0x13,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    "\\": 0xDC,
    "`": 0xC0,
    "~": 0xC0,
}
for _i in range(1, 25):
    _SPECIAL_VKS[f"F{_i}"] = 0x6F + _i


def is_windows_printscreen_snipping_enabled() -> bool:
    """True when Windows is set to open its own capture tool on the PrintScreen key."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Control Panel\Keyboard", 0, winreg.KEY_READ
            ) as key:
                val, _ = winreg.QueryValueEx(key, "PrintScreenKeyForSnippingEnabled")
                return bool(int(val))
        except FileNotFoundError:
            return sys.getwindowsversion().build >= 22621
    except (OSError, ValueError):
        return False


def parse_hotkey_string(shortcut: str) -> Tuple[int, int] | None:
    """Parse a shortcut string like 'Ctrl+`' into Win32 (modifiers, vk)."""
    if not shortcut or not shortcut.strip():
        return None
    parts = [p.strip() for p in shortcut.split("+") if p.strip()]
    if not parts:
        return None

    mods = 0
    vk: int | None = None
    for part in parts:
        upper = part.upper()
        if upper in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif upper == "ALT":
            mods |= MOD_ALT
        elif upper == "SHIFT":
            mods |= MOD_SHIFT
        elif upper in ("WIN", "META", "SUPER"):
            mods |= MOD_WIN
        elif len(upper) == 1 and ("A" <= upper <= "Z" or "0" <= upper <= "9"):
            vk = ord(upper)
        elif upper in _SPECIAL_VKS:
            vk = _SPECIAL_VKS[upper]
        else:
            return None

    if vk is None:
        return None
    return mods, vk


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, eventType, message):
        if sys.platform == "win32" and eventType in (
            b"windows_generic_MSG",
            b"windows_dispatcher_MSG",
        ):
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeyManager(QObject):
    """Registers a single Windows global hotkey and emits `triggered` on press."""

    triggered = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hotkey_id: int = 0x5A11
        self._registered: bool = False
        self._current_shortcut: str = ""
        self._filter = _WinHotkeyEventFilter(self._hotkey_id, self.triggered.emit)
        self._filter_installed: bool = False

    def register(self, shortcut: str) -> tuple[bool, str]:
        self.unregister()
        if sys.platform != "win32":
            return False, "Global hotkeys are only supported on Windows."

        parsed = parse_hotkey_string(shortcut)
        if parsed is None:
            return False, f"Invalid hotkey format: {shortcut!r}"
        mods, vk = parsed

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        ok = bool(user32.RegisterHotKey(None, self._hotkey_id, mods | MOD_NOREPEAT, vk))
        if not ok:
            err = ctypes.get_last_error()
            if err == 1409:
                if mods == 0 and vk == _SPECIAL_VKS["PRINTSCREEN"]:
                    return False, (
                        "PrintScreen is reserved by Windows. Turn off 'Use the Print screen key "
                        "to open screen capture' in Windows Settings > Accessibility > Keyboard."
                    )
                return False, f"Hotkey '{shortcut}' is already in use by another app."
            return False, f"Could not register '{shortcut}' (Win32 error {err})."

        app = QCoreApplication.instance()
        if app is not None and not self._filter_installed:
            app.installNativeEventFilter(self._filter)
            self._filter_installed = True

        self._registered = True
        self._current_shortcut = shortcut
        return True, ""

    def unregister(self) -> None:
        if sys.platform == "win32" and self._registered:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
            except Exception:
                pass
        self._registered = False
        if self._filter_installed:
            app = QCoreApplication.instance()
            if app is not None:
                try:
                    app.removeNativeEventFilter(self._filter)
                except Exception:
                    pass
            self._filter_installed = False

    @property
    def is_registered(self) -> bool:
        return self._registered

    @property
    def current_shortcut(self) -> str:
        return self._current_shortcut
