from __future__ import annotations

import ctypes
import sys
from pathlib import Path

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "SnipAndMark"


def is_running_as_msix() -> bool:
    """Return True if running inside a Windows MSIX/Store package identity."""
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        fn = kernel32.GetCurrentPackageFullName
        fn.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p]
        fn.restype = ctypes.c_long
        length = ctypes.c_uint32(0)
        rc = fn(ctypes.byref(length), None)
        # ERROR_SUCCESS = 0; ERROR_INSUFFICIENT_BUFFER = 122; APPMODEL_ERROR_NO_PACKAGE = 15700
        return rc in (0, 122)
    except Exception:
        return False


def _launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interp = pythonw if pythonw.exists() else exe
    run_py = Path(__file__).resolve().parents[3] / "run.py"
    if run_py.exists():
        return f'"{interp}" "{run_py}"'
    return f'"{interp}" -m snip_and_mark'


def get_launch_at_startup() -> bool:
    if sys.platform != "win32" or is_running_as_msix():
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, _VALUE_NAME)
            return bool(val)
    except OSError:
        return False


def set_launch_at_startup(enabled: bool) -> bool:
    """Register or remove Snip & Mark in HKCU Run key when unpackaged."""
    if sys.platform != "win32" or is_running_as_msix():
        return False
    try:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(key, _VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
