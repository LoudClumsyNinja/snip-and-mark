from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
import threading
import time

from PySide6.QtCore import QRect

_uia_instance = None
_uia_walker = None
_uia_init_attempted = False
_uia_thread_id: int | None = None
_woken_hwnds: set[int] = set()


def _ensure_uia():
    global _uia_instance, _uia_walker, _uia_init_attempted, _uia_thread_id
    cur_tid = threading.get_ident()
    if _uia_init_attempted:
        if _uia_thread_id != cur_tid:
            return None, None
        return _uia_instance, _uia_walker
    if sys.platform != "win32":
        return None, None
    try:
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitialize()
        except OSError:
            # e.g. RPC_E_CHANGED_MODE when COM is already initialized on this thread
            pass
        uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
        instance = comtypes.client.CreateObject(
            "{ff48dba4-60ef-4201-aa87-54103eef594e}",
            interface=uia_mod.IUIAutomation,
        )
        walker = instance.ControlViewWalker
        _uia_instance = instance
        _uia_walker = walker
        _uia_thread_id = cur_tid
        _uia_init_attempted = True
    except Exception:
        _uia_instance = None
        _uia_walker = None
        _uia_thread_id = None
    return _uia_instance, _uia_walker


def clear_uia_cache() -> None:
    _woken_hwnds.clear()


def _wake_chromium_accessibility(hwnd: int) -> None:
    """Nudge Chromium/Electron windows (Chrome, Edge, Antigravity) to expose their UIA DOM tree."""
    if hwnd in _woken_hwnds or sys.platform != "win32":
        return
    if len(_woken_hwnds) > 128:
        _woken_hwnds.clear()
    _woken_hwnds.add(hwnd)
    try:
        WM_GETOBJECT = 0x003D
        OBJID_CLIENT = -4
        SMTO_ABORTIFHUNG = 0x0002
        send_timeout = ctypes.windll.user32.SendMessageTimeoutW
        send_timeout.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.wintypes.UINT,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
            ctypes.wintypes.UINT,
            ctypes.wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        send_timeout.restype = ctypes.c_ssize_t
        res = ctypes.c_size_t(0)
        send_timeout(
            hwnd, WM_GETOBJECT, 0, OBJID_CLIENT, SMTO_ABORTIFHUNG, 30, ctypes.byref(res)
        )
    except Exception:
        pass


def find_uia_rect_at(
    hwnd: int,
    phys_x: int,
    phys_y: int,
    max_depth: int = 18,
    max_nodes: int = 450,
    time_budget_ms: float = 35.0,
) -> QRect | None:
    """Spatially pruned Windows UI Automation hit-test directly on `hwnd` behind the overlay.

    Handles both native Win32/WinUI apps (Explorer, Terminal) and Chromium/Electron apps
    (Chrome, Edge, Antigravity) including zero-rect wrapper containers.
    """
    if not hwnd or sys.platform != "win32":
        return None
    uia, walker = _ensure_uia()
    if uia is None or walker is None:
        return None

    _wake_chromium_accessibility(hwnd)

    deadline = time.perf_counter() + max(0.005, float(time_budget_ms) / 1000.0)
    try:
        root = uia.ElementFromHandle(hwnd)
        if root is None:
            return None
    except Exception:
        return None

    best_rect: QRect | None = None
    best_area: int = 10**12
    visited = 0

    def _raw_rect(el) -> tuple[QRect | None, bool]:
        """Return (rect_if_meaningful, is_empty_wrapper)."""
        try:
            r = el.CurrentBoundingRectangle
            w = int(r.right - r.left)
            h = int(r.bottom - r.top)
            if w <= 0 or h <= 0:
                return None, True
            if w < 24 or h < 20:
                return None, False
            return QRect(int(r.left), int(r.top), w, h), False
        except Exception:
            return None, False

    # Stack of (element, depth) for spatially-pruned DFS
    stack: list[tuple[object, int]] = [(root, 0)]

    while stack and visited < max_nodes and time.perf_counter() < deadline:
        current, depth = stack.pop()
        if depth >= max_depth:
            continue
        try:
            child = walker.GetFirstChildElement(current)
        except Exception:
            continue

        matches: list[tuple[int, object]] = []
        wrappers: list[object] = []
        siblings_checked = 0

        while (
            child is not None
            and visited < max_nodes
            and siblings_checked < 120
            and time.perf_counter() < deadline
        ):
            visited += 1
            siblings_checked += 1
            cr, is_empty = _raw_rect(child)
            if cr is not None and cr.contains(phys_x, phys_y):
                area = cr.width() * cr.height()
                if area < best_area:
                    best_area = area
                    best_rect = cr
                matches.append((area, child))
            elif is_empty:
                wrappers.append(child)
            try:
                child = walker.GetNextSiblingElement(child)
            except Exception:
                break

        # Push wrappers first (lower priority), then matching children (smallest last -> explored first!)
        for w_el in wrappers[:8]:
            stack.append((w_el, depth + 1))
        matches.sort(key=lambda pair: pair[0], reverse=True)
        for _area, m_el in matches:
            stack.append((m_el, depth + 1))

    return best_rect
