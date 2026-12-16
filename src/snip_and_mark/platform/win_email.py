"""Copy snip to clipboard and open a new draft email with PNG/JPG attachment."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
import logging
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter

from snip_and_mark.config.logger import copy_image_to_clipboard_with_retry

_logger = logging.getLogger("snip_and_mark")

_BROWSER_TOKENS = (
    "chromehtml",
    "msedgehtm",
    "firefoxurl",
    "bravehtml",
    "operastable",
    "operagxstable",
    "vivaldi",
    "iexplore",
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
)

_NON_MAIL_EML_TOKENS = (
    "notepad",
    "wordpad",
    "txtfile",
    "code.exe",
    "vscode",
    "chrome",
    "msedge",
    "firefox",
    "brave",
    "opera",
)


@dataclass
class EmailDraftOutcome:
    copied_to_clipboard: bool
    draft_opened: bool
    method: str
    attachment_path: Path | None
    message: str


def normalize_email_format(fmt: str | None) -> str:
    cleaned = str(fmt or "").strip().lower()
    if cleaned in ("jpg", "jpeg"):
        return "jpg"
    return "png"


def get_email_temp_dir() -> Path:
    return Path(tempfile.gettempdir()) / "SnipAndMark" / "email"


def cleanup_old_email_attachments(folder: Path, max_age_seconds: int = 86400) -> None:
    if not folder.exists():
        return
    cutoff = time.time() - max(60, int(max_age_seconds))
    try:
        for entry in folder.iterdir():
            if not entry.is_file():
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    entry.unlink(missing_ok=True)
            except OSError:
                continue
    except OSError:
        pass


def save_snip_email_attachment(
    image: QImage,
    fmt: str = "png",
    temp_dir: Path | None = None,
) -> Path:
    """Save the annotated snip image cleanly as PNG or alpha-safe JPEG."""
    if image.isNull():
        raise ValueError("Cannot attach an empty image.")

    ext = normalize_email_format(fmt)
    folder = temp_dir or get_email_temp_dir()
    folder.mkdir(parents=True, exist_ok=True)
    cleanup_old_email_attachments(folder)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = folder / f"Snip_{stamp}.{ext}"
    idx = 2
    while candidate.exists():
        candidate = folder / f"Snip_{stamp}_{idx}.{ext}"
        idx += 1

    if ext == "jpg":
        # Composite onto white so transparent overflow margins never render black in JPEG
        opaque = QImage(image.size(), QImage.Format.Format_RGB32)
        opaque.fill(QColor("#FFFFFF"))
        painter = QPainter(opaque)
        painter.drawImage(0, 0, image)
        painter.end()
        ok = opaque.save(str(candidate), "JPG", 92)
    else:
        ok = image.save(str(candidate), "PNG")

    if not ok or not candidate.exists():
        raise OSError(f"Failed to save email attachment to {candidate}")
    return candidate


def build_unsent_eml_file(attachment_path: Path, subject: str = "") -> Path:
    """Create an RFC 5322 draft .eml file starting with X-Unsent: 1 and the image attached."""
    ext = normalize_email_format(attachment_path.suffix.lstrip("."))
    subtype = "jpeg" if ext == "jpg" else "png"
    raw_bytes = attachment_path.read_bytes()

    msg = EmailMessage()
    if subject:
        msg["Subject"] = subject
    msg.set_content("")
    msg.add_attachment(
        raw_bytes,
        maintype="image",
        subtype=subtype,
        filename=attachment_path.name,
    )

    payload = msg.as_bytes()
    if not payload.startswith(b"X-Unsent:"):
        payload = b"X-Unsent: 1\r\n" + payload

    eml_path = attachment_path.with_suffix(".eml")
    eml_path.write_bytes(payload)
    return eml_path


def _split_executable_from_command(cmd_str: str) -> str | None:
    text = (cmd_str or "").strip()
    if not text:
        return None
    if text.startswith('"'):
        end = text.find('"', 1)
        if end > 1:
            return text[1:end].strip()
    lower = text.lower()
    exe_idx = lower.find(".exe")
    if exe_idx != -1:
        return text[: exe_idx + 4].strip().strip('"')
    try:
        parts = shlex.split(text, posix=False)
        if parts:
            return parts[0].strip('"')
    except Exception:
        pass
    return None


def _reg_read_str(root, subkey: str, value_name: str = "") -> str:
    if sys.platform != "win32":
        return ""
    import winreg

    try:
        with winreg.OpenKey(root, subkey) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return str(val or "").strip()
    except OSError:
        return ""


def _read_progid_info(progid: str) -> tuple[str, str]:
    """Return (open_command, app_user_model_id) for a Windows ProgId."""
    if sys.platform != "win32" or not progid:
        return "", ""
    import winreg

    cmd = ""
    aumid = ""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        if not cmd:
            cmd = _reg_read_str(root, rf"Software\Classes\{progid}\shell\open\command", "")
        if not aumid:
            aumid = _reg_read_str(root, rf"Software\Classes\{progid}\Application", "AppUserModelID")
    return cmd, aumid


def _is_classic_outlook_redirected_to_new() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Office\16.0\Outlook\Preferences",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "UseNewOutlook")
            return bool(int(val) == 1)
    except (OSError, ValueError, TypeError):
        return False


def _find_registered_app_eml_progid(match_token: str) -> str | None:
    """Locate a registered AppX/desktop mail app's .eml ProgId from RegisteredApplications."""
    if sys.platform != "win32" or not match_token:
        return None
    import winreg

    needle = match_token.lower()
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"Software\RegisteredApplications") as reg_key:
                idx = 0
                while True:
                    try:
                        name, cap_path, _ = winreg.EnumValue(reg_key, idx)
                        idx += 1
                    except OSError:
                        break
                    cap_str = str(cap_path or "")
                    if needle in str(name or "").lower() or needle in cap_str.lower():
                        eml_progid = _reg_read_str(root, rf"{cap_str}\FileAssociations", ".eml")
                        if eml_progid:
                            return eml_progid
        except OSError:
            continue
    return None


def _find_eml_progid_for_mailto_progid(mailto_progid: str, aumid: str) -> str | None:
    if sys.platform != "win32":
        return None
    import winreg

    # Match the Capabilities key whose URLAssociations\mailto equals mailto_progid
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"Software\RegisteredApplications") as reg_key:
                idx = 0
                while True:
                    try:
                        _name, cap_path, _ = winreg.EnumValue(reg_key, idx)
                        idx += 1
                    except OSError:
                        break
                    cap_str = str(cap_path or "")
                    if not cap_str:
                        continue
                    url_mailto = _reg_read_str(root, rf"{cap_str}\URLAssociations", "mailto")
                    if url_mailto and url_mailto.lower() == mailto_progid.lower():
                        eml_progid = _reg_read_str(root, rf"{cap_str}\FileAssociations", ".eml")
                        if eml_progid:
                            return eml_progid
        except OSError:
            continue

    if aumid:
        pkg_prefix = aumid.split("_")[0].split("!")[0]
        if pkg_prefix:
            found = _find_registered_app_eml_progid(pkg_prefix)
            if found:
                return found
    return None


def _shell_execute_with_progid(file_path: Path, progid: str) -> bool:
    """Invoke Windows ShellExecuteExW forcing a specific ProgId (supports MSIX DelegateExecute)."""
    if sys.platform != "win32" or not progid:
        return False

    SEE_MASK_CLASSNAME = 0x00000001
    SW_SHOWNORMAL = 1

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_CLASSNAME
    sei.lpVerb = "open"
    sei.lpFile = str(file_path)
    sei.lpClass = progid
    sei.nShow = SW_SHOWNORMAL

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    ok = bool(shell32.ShellExecuteExW(ctypes.byref(sei)))
    if not ok:
        _logger.warning(
            "ShellExecuteExW with class '%s' failed (err=%s)",
            progid,
            ctypes.get_last_error(),
        )
    return ok


def _default_eml_progid() -> str:
    if sys.platform != "win32":
        return ""
    import winreg

    progid = _reg_read_str(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.eml\UserChoice",
        "ProgId",
    )
    if not progid:
        progid = _reg_read_str(winreg.HKEY_LOCAL_MACHINE, r"Software\Classes\.eml", "")
    return progid


def _is_browser_handler(progid: str, open_cmd: str) -> bool:
    hay = f"{progid} {open_cmd}".lower()
    return any(tok in hay for tok in _BROWSER_TOKENS)


def _is_valid_mail_eml_handler(eml_progid: str) -> bool:
    if not eml_progid:
        return False
    cmd, _aumid = _read_progid_info(eml_progid)
    hay = f"{eml_progid} {cmd}".lower()
    return not any(tok in hay for tok in _NON_MAIL_EML_TOKENS)


def _open_webmail_and_reveal(attachment_path: Path) -> tuple[bool, str]:
    opened = QDesktopServices.openUrl(QUrl("mailto:"))
    if sys.platform == "win32":
        try:
            subprocess.Popen(["explorer.exe", f"/select,{attachment_path}"])
        except Exception as exc:
            _logger.warning("Could not highlight email attachment in Explorer: %s", exc)
    return bool(opened), "webmail_mailto"


def _launch_email_draft_with_attachment(attachment_path: Path) -> tuple[bool, str]:
    """Open the user's default Windows email client with `attachment_path` attached."""
    if sys.platform != "win32":
        opened = QDesktopServices.openUrl(QUrl("mailto:"))
        return bool(opened), "webmail_mailto"

    import winreg

    mailto_progid = _reg_read_str(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\mailto\UserChoice",
        "ProgId",
    )
    open_cmd, aumid = _read_progid_info(mailto_progid)
    cmd_lower = open_cmd.lower()
    aumid_lower = aumid.lower()

    # 1. Browser webmail handler (e.g. Gmail in Chrome/Edge)
    if _is_browser_handler(mailto_progid, open_cmd):
        return _open_webmail_and_reveal(attachment_path)

    # 2. Classic Microsoft Outlook (OUTLOOK.EXE)
    if "outlook.exe" in cmd_lower and "olk.exe" not in cmd_lower:
        if _is_classic_outlook_redirected_to_new():
            new_eml_progid = _find_registered_app_eml_progid("OutlookForWindows")
            if new_eml_progid:
                eml_path = build_unsent_eml_file(attachment_path)
                if _shell_execute_with_progid(eml_path, new_eml_progid):
                    return True, "appx_eml"
        exe_path = _split_executable_from_command(open_cmd)
        if exe_path and Path(exe_path).exists():
            try:
                subprocess.Popen([exe_path, "/c", "ipm.note", "/a", str(attachment_path)])
                return True, "outlook_cli"
            except Exception as exc:
                _logger.warning("Classic Outlook draft launch failed: %s", exc)

    # 3. Mozilla Thunderbird
    if "thunderbird.exe" in cmd_lower:
        exe_path = _split_executable_from_command(open_cmd)
        if exe_path and Path(exe_path).exists():
            try:
                subprocess.Popen([exe_path, "-compose", f"attachment='{attachment_path}'"])
                return True, "thunderbird_cli"
            except Exception as exc:
                _logger.warning("Thunderbird draft launch failed: %s", exc)

    # 4. New Outlook (olk.exe / Microsoft.OutlookForWindows) or other MSIX AppX mail app
    if (
        "outlookforwindows" in aumid_lower
        or "olk.exe" in cmd_lower
        or mailto_progid.lower().startswith("appx")
    ):
        eml_progid = _find_eml_progid_for_mailto_progid(mailto_progid, aumid)
        if not eml_progid and ("outlookforwindows" in aumid_lower or "olk.exe" in cmd_lower):
            eml_progid = _find_registered_app_eml_progid("OutlookForWindows")
        if eml_progid:
            eml_path = build_unsent_eml_file(attachment_path)
            if _shell_execute_with_progid(eml_path, eml_progid):
                return True, "appx_eml"

    # 5. Generic desktop mail client via .eml (X-Unsent: 1) association
    default_eml = _default_eml_progid()
    if _is_valid_mail_eml_handler(default_eml):
        try:
            eml_path = build_unsent_eml_file(attachment_path)
            os.startfile(str(eml_path))
            return True, "eml_shell"
        except Exception as exc:
            _logger.warning("Fallback .eml draft launch failed: %s", exc)

    # 6. Final universal fallback: mailto: + highlight saved file in Explorer
    return _open_webmail_and_reveal(attachment_path)


def copy_and_email_snip(
    image: QImage,
    fmt: str = "png",
    temp_dir: Path | None = None,
) -> EmailDraftOutcome:
    """Copy `image` to clipboard, save PNG/JPG copy, and open a draft email with it attached."""
    norm_fmt = normalize_email_format(fmt)
    copied = copy_image_to_clipboard_with_retry(image)

    try:
        attachment_path = save_snip_email_attachment(image, fmt=norm_fmt, temp_dir=temp_dir)
    except Exception as exc:
        _logger.warning("Could not save snip for email attachment: %s", exc)
        return EmailDraftOutcome(
            copied_to_clipboard=copied,
            draft_opened=False,
            method="failed",
            attachment_path=None,
            message="Copied snip to clipboard, but failed to save attachment file."
            if copied
            else "Could not save snip for email.",
        )

    draft_opened, method = _launch_email_draft_with_attachment(attachment_path)
    fname = attachment_path.name
    clip_prefix = "Copied snip & " if copied else ""

    if draft_opened:
        if method == "webmail_mailto":
            msg = (
                f"{clip_prefix}opened webmail draft "
                f"(press Ctrl+V inline, or drag {fname} to attach)"
            )
        else:
            msg = f"{clip_prefix}attached {fname} to a new email draft"
    else:
        msg = (
            f"Copied snip to clipboard, but could not open a default email app ({fname} saved)."
            if copied
            else f"Could not open a default email app ({fname} saved)."
        )

    return EmailDraftOutcome(
        copied_to_clipboard=copied,
        draft_opened=draft_opened,
        method=method,
        attachment_path=attachment_path,
        message=msg,
    )
