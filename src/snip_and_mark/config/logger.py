from __future__ import annotations

import atexit
import logging
import os
import platform
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QImage

from .links import APP_NAME, APP_VERSION

_LOGGER_NAME = "snip_and_mark"
_INITIALIZED = False
_PREV_EXCEPTHOOK = None
_PREV_THREAD_EXCEPTHOOK = None
_PREV_QT_MSG_HANDLER = None
_HOOKS_INSTALLED = False


def get_log_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / "SnipAndMark" / "logs"


def get_log_file() -> Path:
    return get_log_dir() / "app.log"


def _install_exception_hooks(logger: logging.Logger) -> None:
    global _PREV_EXCEPTHOOK, _PREV_THREAD_EXCEPTHOOK, _PREV_QT_MSG_HANDLER, _HOOKS_INSTALLED
    if _HOOKS_INSTALLED:
        return
    _HOOKS_INSTALLED = True

    _PREV_EXCEPTHOOK = sys.excepthook

    def _excepthook(exc_type, exc_val, exc_tb) -> None:
        try:
            logger.critical(
                "Unhandled exception",
                exc_info=(exc_type, exc_val, exc_tb),
            )
        except Exception:
            pass
        if _PREV_EXCEPTHOOK is not None:
            _PREV_EXCEPTHOOK(exc_type, exc_val, exc_tb)

    sys.excepthook = _excepthook

    _PREV_THREAD_EXCEPTHOOK = threading.excepthook

    def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
        try:
            tname = args.thread.name if args.thread is not None else "unknown"
            logger.critical(
                "Unhandled thread exception (%s)",
                tname,
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            )
        except Exception:
            pass
        if _PREV_THREAD_EXCEPTHOOK is not None:
            _PREV_THREAD_EXCEPTHOOK(args)

    threading.excepthook = _thread_excepthook

    def _qt_message_handler(mode: QtMsgType, context, message: str) -> None:
        try:
            if mode == QtMsgType.QtWarningMsg:
                logger.warning("Qt: %s", message)
            elif mode == QtMsgType.QtCriticalMsg:
                logger.error("Qt critical: %s", message)
            elif mode == QtMsgType.QtFatalMsg:
                logger.critical("Qt fatal: %s", message)
        except Exception:
            pass
        if _PREV_QT_MSG_HANDLER is not None:
            try:
                _PREV_QT_MSG_HANDLER(mode, context, message)
            except Exception:
                pass

    _PREV_QT_MSG_HANDLER = qInstallMessageHandler(_qt_message_handler)

    def _restore_hooks_on_exit() -> None:
        try:
            qInstallMessageHandler(_PREV_QT_MSG_HANDLER)
        except Exception:
            pass

    atexit.register(_restore_hooks_on_exit)


def setup_logging(log_dir: Path | None = None) -> Path:
    """Configure local rotating file logging and global excepthooks (100% offline)."""
    global _INITIALIZED
    target_dir = log_dir or get_log_dir()
    log_path = target_dir / "app.log"

    logger = logging.getLogger(_LOGGER_NAME)
    if not _INITIALIZED or log_dir is not None:
        logger.setLevel(logging.INFO)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            fh = RotatingFileHandler(
                log_path,
                maxBytes=512_000,
                backupCount=2,
                encoding="utf-8",
            )
            fh.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
            logger.addHandler(fh)
        except OSError:
            logger.addHandler(logging.NullHandler())

        _INITIALIZED = True
        _install_exception_hooks(logger)
        try:
            logger.info("%s v%s logging initialized", APP_NAME, APP_VERSION)
        except Exception:
            pass

    return log_path


def _image_signature(img: QImage) -> tuple[int, int, int, int, int] | None:
    if img.isNull():
        return None
    w, h = img.width(), img.height()
    return (
        w,
        h,
        img.pixel(0, 0) & 0x00FFFFFF,
        img.pixel(w // 2, h // 2) & 0x00FFFFFF,
        img.pixel(w - 1, h - 1) & 0x00FFFFFF,
    )


def copy_image_to_clipboard_with_retry(
    image: QImage,
    attempts: int = 3,
    delay_s: float = 0.025,
) -> bool:
    """Copy `image` to clipboard with retries, verifying clipboard contents changed/match."""
    if image.isNull():
        return False
    cb = QGuiApplication.clipboard()
    target_sig = _image_signature(image)
    before_sig = _image_signature(cb.image())
    logger = logging.getLogger(_LOGGER_NAME)

    for attempt in range(max(1, attempts)):
        cb.setImage(image)
        md = cb.mimeData()
        copied = cb.image()
        if (
            md is not None
            and md.hasImage()
            and not copied.isNull()
            and copied.size() == image.size()
        ):
            copied_sig = _image_signature(copied)
            if before_sig is None or target_sig == before_sig or copied_sig != before_sig:
                return True
        if attempt < attempts - 1:
            time.sleep(delay_s)

    logger.warning(
        "Failed to verify copied image on clipboard after %d attempts (%dx%d)",
        attempts,
        image.width(),
        image.height(),
    )
    return False


def get_recent_log_tail(max_lines: int = 40, log_path: Path | None = None) -> str:
    path = log_path or get_log_file()
    try:
        if not path.exists():
            return "(No local log entries yet.)"
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:]) if lines else "(Log file is empty.)"
    except Exception as exc:
        return f"(Could not read log file: {exc})"


def collect_system_diagnostics(hotkey: str = "") -> str:
    """Return non-sensitive local environment info for troubleshooting."""
    lines = [
        f"App: {APP_NAME} v{APP_VERSION}",
        f"OS: {platform.system()} {platform.release()} ({platform.version()})",
        f"Python: {platform.python_version()} | PySide6: {PYSIDE_VERSION}",
        f"Packaged (frozen): {bool(getattr(sys, 'frozen', False))}",
    ]
    if hotkey:
        lines.append(f"Snip Hotkey: {hotkey}")

    screens = QGuiApplication.screens()
    if screens:
        lines.append(f"Monitors ({len(screens)}):")
        for idx, sc in enumerate(screens, start=1):
            g = sc.geometry()
            lines.append(
                f"  #{idx}: {g.width()}x{g.height()} at ({g.x()},{g.y()}) DPR={sc.devicePixelRatio():.2f}"
            )
    return "\n".join(lines)
