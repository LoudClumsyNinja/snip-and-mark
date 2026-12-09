from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import sys
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap, QScreen

_log = logging.getLogger("snip_and_mark")


@dataclass
class CapturedScreen:
    screen: QScreen
    geometry: QRect
    dpr: float
    pixmap: QPixmap


@dataclass
class MonitorGeometryInfo:
    """Per-monitor physical, overlay-local, and Qt logical geometry + native DPR."""

    phys_rect: QRect
    local_rect: QRect
    qt_rect: QRect
    dpr: float


@dataclass
class CapturedDesktop:
    """Unified multi-monitor virtual desktop capture for cross-monitor snipping."""

    virtual_rect: QRect
    dpr: float
    pixmap: QPixmap
    screen_rects: list[QRect]  # Local to virtual_rect (0, 0)
    window_rects: list[QRect]  # Z-ordered visible top-level window rects, local to virtual_rect
    phys_virtual_rect: QRect | None = None  # Exact Win32 physical virtual screen bounds
    window_hwnds: list[int] | None = None  # Parallel list of Win32 HWNDs for UIA hit-testing
    monitors: list[MonitorGeometryInfo] | None = None


def _configure_win32_capture_funcs(user32, gdi32) -> None:
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetDC.argtypes = [ctypes.wintypes.HWND]
    user32.GetDC.restype = ctypes.wintypes.HDC
    user32.ReleaseDC.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.CreateCompatibleDC.argtypes = [ctypes.wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = ctypes.wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [ctypes.wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = ctypes.wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [ctypes.wintypes.HDC, ctypes.wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = ctypes.wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [
        ctypes.wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = ctypes.wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        ctypes.wintypes.HDC,
        ctypes.wintypes.HBITMAP,
        ctypes.wintypes.UINT,
        ctypes.wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = ctypes.wintypes.BOOL
    gdi32.DeleteDC.argtypes = [ctypes.wintypes.HDC]
    gdi32.DeleteDC.restype = ctypes.wintypes.BOOL


def _win32_capture_virtual_desktop() -> tuple[QRect, QImage] | None:
    """Capture all monitors in exact physical pixels via Win32 BitBlt (immune to mixed-DPI scaling)."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        _configure_win32_capture_funcs(user32, gdi32)

        SM_XVIRTUALSCREEN = 76
        SM_YVIRTUALSCREEN = 77
        SM_CXVIRTUALSCREEN = 78
        SM_CYVIRTUALSCREEN = 79
        SRCCOPY = 0x00CC0020
        DIB_RGB_COLORS = 0

        vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        if vw <= 0 or vh <= 0:
            _log.warning("Win32 virtual screen metrics invalid: %dx%d", vw, vh)
            return None

        hdc_screen = 0
        hdc_mem = 0
        hbmp = 0
        old_bmp = 0
        try:
            hdc_screen = user32.GetDC(0)
            if not hdc_screen:
                _log.warning("Win32 GetDC(0) returned NULL")
                return None

            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
            if not hdc_mem:
                _log.warning("Win32 CreateCompatibleDC failed")
                return None

            hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, vw, vh)
            if not hbmp:
                _log.warning("Win32 CreateCompatibleBitmap(%dx%d) failed", vw, vh)
                return None

            old_bmp = gdi32.SelectObject(hdc_mem, hbmp)
            if not old_bmp:
                _log.warning("Win32 SelectObject failed")
                return None

            if not gdi32.BitBlt(hdc_mem, 0, 0, vw, vh, hdc_screen, vx, vy, SRCCOPY):
                _log.warning("Win32 BitBlt(%d,%d,%dx%d) failed", vx, vy, vw, vh)
                return None

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", ctypes.wintypes.DWORD),
                    ("biWidth", ctypes.wintypes.LONG),
                    ("biHeight", ctypes.wintypes.LONG),
                    ("biPlanes", ctypes.wintypes.WORD),
                    ("biBitCount", ctypes.wintypes.WORD),
                    ("biCompression", ctypes.wintypes.DWORD),
                    ("biSizeImage", ctypes.wintypes.DWORD),
                    ("biXPelsPerMeter", ctypes.wintypes.LONG),
                    ("biYPelsPerMeter", ctypes.wintypes.LONG),
                    ("biClrUsed", ctypes.wintypes.DWORD),
                    ("biClrImportant", ctypes.wintypes.DWORD),
                ]

            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = vw
            bmi.biHeight = -vh  # top-down DIB
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0  # BI_RGB

            buf = ctypes.create_string_buffer(vw * vh * 4)
            scanlines = gdi32.GetDIBits(
                hdc_mem, hbmp, 0, vh, buf, ctypes.byref(bmi), DIB_RGB_COLORS
            )
            if scanlines == 0:
                _log.warning("Win32 GetDIBits failed (returned 0 scanlines)")
                return None

            img = QImage(buf.raw, vw, vh, vw * 4, QImage.Format.Format_RGB32).copy()
            img.setDevicePixelRatio(1.0)
            return QRect(vx, vy, vw, vh), img
        finally:
            if hdc_mem and old_bmp:
                gdi32.SelectObject(hdc_mem, old_bmp)
            if hbmp:
                gdi32.DeleteObject(hbmp)
            if hdc_mem:
                gdi32.DeleteDC(hdc_mem)
            if hdc_screen:
                user32.ReleaseDC(0, hdc_screen)
    except Exception as exc:
        _log.warning("Win32 virtual desktop capture failed: %s", exc)
        return None


def capture_all_screens() -> list[CapturedScreen]:
    results: list[CapturedScreen] = []
    for screen in QGuiApplication.screens():
        geo = screen.geometry()
        pix = screen.grabWindow(0)
        dpr = pix.width() / max(1, geo.width())
        results.append(
            CapturedScreen(
                screen=screen,
                geometry=geo,
                dpr=dpr,
                pixmap=pix,
            )
        )
    return results


def _match_win32_monitor_to_screen(
    phys_r: QRect,
    device_name: str,
    screens: list[CapturedScreen],
    used_indices: set[int],
) -> tuple[int, CapturedScreen] | None:
    """Match a Win32 monitor rect/device to a unique CapturedScreen."""
    def _screen_meta(sc: CapturedScreen) -> tuple[str, float]:
        name = sc.screen.name() if sc.screen is not None and hasattr(sc.screen, "name") else ""
        if sc.screen is not None and hasattr(sc.screen, "devicePixelRatio"):
            dpr = max(0.25, float(sc.screen.devicePixelRatio()))
        else:
            dpr = max(0.25, float(sc.dpr))
        return name, dpr

    def _size_matches(sc: CapturedScreen, sc_dpr: float) -> bool:
        return (
            abs(round(sc.geometry.width() * sc_dpr) - phys_r.width()) <= 2
            and abs(round(sc.geometry.height() * sc_dpr) - phys_r.height()) <= 2
        )

    # 1. Exact origin + native pixel size match (disambiguates identical monitors)
    for idx, sc in enumerate(screens):
        if idx in used_indices:
            continue
        _, sc_dpr = _screen_meta(sc)
        if (
            abs(sc.geometry.left() - phys_r.left()) <= 2
            and abs(sc.geometry.top() - phys_r.top()) <= 2
            and _size_matches(sc, sc_dpr)
        ):
            return idx, sc

    # 2. Exact OS device name match (e.g. \\.\DISPLAY1)
    if device_name:
        for idx, sc in enumerate(screens):
            if idx in used_indices:
                continue
            sc_name, _ = _screen_meta(sc)
            if sc_name == device_name:
                return idx, sc

    # 3. Nearest unused screen with matching native pixel size
    best_idx: int | None = None
    best_dist: int | None = None
    for idx, sc in enumerate(screens):
        if idx in used_indices:
            continue
        _, sc_dpr = _screen_meta(sc)
        if _size_matches(sc, sc_dpr):
            dx = sc.geometry.left() - phys_r.left()
            dy = sc.geometry.top() - phys_r.top()
            dist = dx * dx + dy * dy
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_idx = idx
    if best_idx is not None:
        return best_idx, screens[best_idx]
    return None


def _enumerate_win32_monitors(
    logical_vrect: QRect,
    phys_virtual_rect: QRect,
    screens: list[CapturedScreen],
) -> list[MonitorGeometryInfo]:
    """Return physical, overlay-local, and Qt logical rects + DPR for each active monitor."""
    if sys.platform != "win32" or phys_virtual_rect.width() <= 0 or phys_virtual_rect.height() <= 0:
        return []
    try:
        user32 = ctypes.windll.user32
        shcore = None
        try:
            shcore = ctypes.windll.shcore
            shcore.GetDpiForMonitor.argtypes = [
                ctypes.wintypes.HANDLE,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_uint),
                ctypes.POINTER(ctypes.c_uint),
            ]
            shcore.GetDpiForMonitor.restype = ctypes.c_long
        except Exception:
            shcore = None

        class MONITORINFOEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.wintypes.DWORD),
                ("rcMonitor", ctypes.wintypes.RECT),
                ("rcWork", ctypes.wintypes.RECT),
                ("dwFlags", ctypes.wintypes.DWORD),
                ("szDevice", ctypes.c_wchar * 32),
            ]

        MonitorEnumProc = ctypes.WINFUNCTYPE(
            ctypes.wintypes.BOOL,
            ctypes.wintypes.HMONITOR,
            ctypes.wintypes.HDC,
            ctypes.POINTER(ctypes.wintypes.RECT),
            ctypes.wintypes.LPARAM,
        )
        user32.GetMonitorInfoW.argtypes = [ctypes.wintypes.HMONITOR, ctypes.c_void_p]
        user32.GetMonitorInfoW.restype = ctypes.wintypes.BOOL
        user32.EnumDisplayMonitors.argtypes = [
            ctypes.wintypes.HDC,
            ctypes.c_void_p,
            MonitorEnumProc,
            ctypes.wintypes.LPARAM,
        ]
        user32.EnumDisplayMonitors.restype = ctypes.wintypes.BOOL

        sx = logical_vrect.width() / float(phys_virtual_rect.width())
        sy = logical_vrect.height() / float(phys_virtual_rect.height())
        ox = phys_virtual_rect.left()
        oy = phys_virtual_rect.top()
        results: list[MonitorGeometryInfo] = []
        used_indices: set[int] = set()

        def _cb(hmon, _hdc, _lprect, _lparam):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                return True
            r = info.rcMonitor
            pw = r.right - r.left
            ph = r.bottom - r.top
            if pw <= 0 or ph <= 0:
                return True
            phys_r = QRect(r.left, r.top, pw, ph)
            local_r = QRect(
                round((r.left - ox) * sx),
                round((r.top - oy) * sy),
                round(pw * sx),
                round(ph * sy),
            )

            mon_dpr = 0.0
            if shcore is not None:
                dpix = ctypes.c_uint(0)
                dpiy = ctypes.c_uint(0)
                if shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpix), ctypes.byref(dpiy)) == 0:
                    if dpix.value > 0:
                        mon_dpr = float(dpix.value) / 96.0

            matched = _match_win32_monitor_to_screen(phys_r, info.szDevice, screens, used_indices)
            matched_sc: CapturedScreen | None = None
            if matched is not None:
                m_idx, matched_sc = matched
                used_indices.add(m_idx)

            if matched_sc is not None:
                qt_rect = QRect(matched_sc.geometry)
                if mon_dpr <= 0.0 and matched_sc.screen is not None:
                    mon_dpr = max(0.25, float(matched_sc.screen.devicePixelRatio()))
                elif mon_dpr <= 0.0:
                    mon_dpr = max(0.25, float(matched_sc.dpr))
            else:
                if mon_dpr <= 0.0:
                    primary = QGuiApplication.primaryScreen()
                    mon_dpr = max(0.25, float(primary.devicePixelRatio()) if primary else 1.0)
                qt_rect = QRect(
                    round(r.left / mon_dpr),
                    round(r.top / mon_dpr),
                    round(pw / mon_dpr),
                    round(ph / mon_dpr),
                )

            results.append(
                MonitorGeometryInfo(
                    phys_rect=phys_r,
                    local_rect=local_r,
                    qt_rect=qt_rect,
                    dpr=mon_dpr,
                )
            )
            return True

        user32.EnumDisplayMonitors(0, None, MonitorEnumProc(_cb), 0)
        return results
    except Exception as exc:
        _log.warning("Win32 monitor enumeration failed: %s", exc)
        return []


def enumerate_visible_window_entries(
    virtual_rect: QRect,
    phys_virtual_rect: QRect | None = None,
) -> tuple[list[QRect], list[int]]:
    """Return Z-ordered visible top-level window (rects, hwnds) local to virtual_rect."""
    if sys.platform != "win32":
        return [], []
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        user32.IsWindowVisible.argtypes = [ctypes.wintypes.HWND]
        user32.IsWindowVisible.restype = ctypes.wintypes.BOOL
        user32.IsIconic.argtypes = [ctypes.wintypes.HWND]
        user32.IsIconic.restype = ctypes.wintypes.BOOL
        user32.GetWindowLongW.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.GetClassNameW.argtypes = [ctypes.wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.GetWindowRect.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(ctypes.wintypes.RECT)]
        user32.GetWindowRect.restype = ctypes.wintypes.BOOL
        dwmapi.DwmGetWindowAttribute.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    except Exception:
        return [], []

    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    DWMWA_CLOAKED = 14
    rects: list[QRect] = []
    hwnds: list[int] = []
    local_bounds = QRect(0, 0, virtual_rect.width(), virtual_rect.height())

    if phys_virtual_rect is not None and phys_virtual_rect.width() > 0 and phys_virtual_rect.height() > 0:
        px_ox = phys_virtual_rect.left()
        px_oy = phys_virtual_rect.top()
        sx = virtual_rect.width() / float(phys_virtual_rect.width())
        sy = virtual_rect.height() / float(phys_virtual_rect.height())
    else:
        primary = QGuiApplication.primaryScreen()
        dpr = primary.devicePixelRatio() if primary is not None else 1.0
        px_ox = round(virtual_rect.left() * dpr)
        px_oy = round(virtual_rect.top() * dpr)
        sx = 1.0 / dpr
        sy = 1.0 / dpr

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def _callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        # Skip tool windows and click-through transparent overlays
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TRANSPARENT = 0x00000020
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & (WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT):
            return True
        cls_buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls_buf, 64)
        if cls_buf.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "EdgeUiInputTopWndClass"):
            return True
        cloaked = ctypes.c_int(0)
        if dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        ) == 0 and cloaked.value != 0:
            return True

        wrect = ctypes.wintypes.RECT()
        res = dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(wrect), ctypes.sizeof(wrect)
        )
        if res != 0:
            if not user32.GetWindowRect(hwnd, ctypes.byref(wrect)):
                return True

        w = wrect.right - wrect.left
        h = wrect.bottom - wrect.top
        if w < 24 or h < 24:
            return True

        lx = round((wrect.left - px_ox) * sx)
        ly = round((wrect.top - px_oy) * sy)
        lw = round(w * sx)
        lh = round(h * sy)

        local = QRect(lx, ly, lw, lh).intersected(local_bounds)
        if local.width() >= 24 and local.height() >= 24:
            rects.append(local)
            hwnds.append(int(hwnd))
        return True

    user32.EnumWindows(EnumWindowsProc(_callback), 0)
    return rects, hwnds


def enumerate_visible_window_rects(
    virtual_rect: QRect,
    phys_virtual_rect: QRect | None = None,
) -> list[QRect]:
    rects, _ = enumerate_visible_window_entries(virtual_rect, phys_virtual_rect)
    return rects


def detect_visual_region_at(
    image: QImage,
    phys_pos: QPoint,
    container_phys_rect: QRect,
) -> QRect | None:
    """Fast edge-based detector for rectangular cards, panels, and images around `phys_pos`."""
    bounds = container_phys_rect.intersected(image.rect())
    if bounds.width() < 80 or bounds.height() < 60 or not bounds.contains(phys_pos):
        return None

    # Downscale crop by 4x for sub-10ms responsiveness
    scale = 4
    crop = image.copy(bounds).convertToFormat(QImage.Format.Format_Grayscale8)
    sw = max(20, bounds.width() // scale)
    sh = max(15, bounds.height() // scale)
    small = crop.scaled(sw, sh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    bpl = small.bytesPerLine()
    raw = bytes(small.constBits())

    cx = max(1, min(sw - 2, (phys_pos.x() - bounds.left()) // scale))
    cy = max(1, min(sh - 2, (phys_pos.y() - bounds.top()) // scale))

    def lum(x: int, y: int) -> int:
        return raw[y * bpl + x]

    # Scan outward from (cx, cy) along 4 rays to find strong horizontal/vertical border runs
    def find_horizontal_edge(start_y: int, step: int) -> int | None:
        y = start_y
        while 1 <= y < sh - 1:
            # Check if row y has a consistent vertical luminance jump across a wide horizontal span around cx
            hits = 0
            span = min(14, sw // 4)
            x0 = max(1, cx - span)
            x1 = min(sw - 2, cx + span)
            for x in range(x0, x1 + 1):
                if abs(lum(x, y) - lum(x, y + step)) >= 18:
                    hits += 1
            if hits >= max(6, int((x1 - x0 + 1) * 0.65)):
                return y
            y += step
        return None

    def find_vertical_edge(start_x: int, step: int, top_y: int, bot_y: int) -> int | None:
        x = start_x
        y0 = max(1, top_y + 2)
        y1 = min(sh - 2, bot_y - 2)
        if y1 - y0 < 6:
            y0 = max(1, cy - 10)
            y1 = min(sh - 2, cy + 10)
        while 1 <= x < sw - 1:
            hits = 0
            total = 0
            stride = max(1, (y1 - y0) // 18)
            for y in range(y0, y1 + 1, stride):
                total += 1
                if abs(lum(x, y) - lum(x + step, y)) >= 18:
                    hits += 1
            if total >= 4 and hits >= int(total * 0.65):
                return x
            x += step
        return None

    top_s = find_horizontal_edge(cy, -1)
    bot_s = find_horizontal_edge(cy, 1)
    if top_s is None:
        top_s = 0
    if bot_s is None:
        bot_s = sh - 1

    left_s = find_vertical_edge(cx, -1, top_s, bot_s)
    right_s = find_vertical_edge(cx, 1, top_s, bot_s)
    if left_s is None:
        left_s = 0
    if right_s is None:
        right_s = sw - 1

    rx = bounds.left() + left_s * scale
    ry = bounds.top() + top_s * scale
    rw = (right_s - left_s + 1) * scale
    rh = (bot_s - top_s + 1) * scale
    detected = QRect(rx, ry, rw, rh).intersected(bounds)

    # Only accept meaningful sub-regions (not tiny noise and not the entire window)
    if detected.width() < 60 or detected.height() < 40:
        return None
    if detected.width() >= bounds.width() * 0.94 and detected.height() >= bounds.height() * 0.94:
        return None
    return detected


def find_hovered_window_rect(window_rects: list[QRect], pos: QPoint) -> QRect | None:
    """Return the topmost visible window rect containing `pos`, or None."""
    for r in window_rects:
        if r.contains(pos):
            return QRect(r)
    return None


def capture_virtual_desktop() -> CapturedDesktop | None:
    """Capture all monitors into one unified virtual desktop pixmap."""
    screens = capture_all_screens()
    if not screens:
        return None

    virtual_rect = QRect(screens[0].geometry)
    for sc in screens[1:]:
        virtual_rect = virtual_rect.united(sc.geometry)

    screen_rects = [sc.geometry.translated(-virtual_rect.topLeft()) for sc in screens]

    # Prefer Win32 BitBlt on Windows so mixed-DPI multi-monitor setups capture 1:1 with zero black bars
    win32_cap = _win32_capture_virtual_desktop()
    if win32_cap is not None:
        phys_rect, canvas = win32_cap
        primary = QGuiApplication.primaryScreen()
        top_dpr = primary.devicePixelRatio() if primary is not None else 1.0
        # Logical rect sized in the overlay's native DPR so SetWindowPos matches 1:1
        logical_vrect = QRect(
            round(phys_rect.left() / top_dpr),
            round(phys_rect.top() / top_dpr),
            round(phys_rect.width() / top_dpr),
            round(phys_rect.height() / top_dpr),
        )
        pix = QPixmap.fromImage(canvas)
        monitors = _enumerate_win32_monitors(logical_vrect, phys_rect, screens)
        mapped_screen_rects = [m.local_rect for m in monitors] if monitors else screen_rects
        win_rects, win_hwnds = enumerate_visible_window_entries(logical_vrect, phys_rect)
        return CapturedDesktop(
            virtual_rect=logical_vrect,
            dpr=top_dpr,
            pixmap=pix,
            screen_rects=mapped_screen_rects,
            window_rects=win_rects,
            phys_virtual_rect=phys_rect,
            window_hwnds=win_hwnds,
            monitors=monitors or None,
        )

    dpr = max(sc.dpr for sc in screens)
    phys_w = max(1, round(virtual_rect.width() * dpr))
    phys_h = max(1, round(virtual_rect.height() * dpr))

    canvas = QImage(phys_w, phys_h, QImage.Format.Format_ARGB32_Premultiplied)
    canvas.fill(QColor("#000000"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for sc in screens:
        local_r = sc.geometry.translated(-virtual_rect.topLeft())
        target = QRect(
            round(local_r.left() * dpr),
            round(local_r.top() * dpr),
            round(local_r.width() * dpr),
            round(local_r.height() * dpr),
        )
        painter.drawPixmap(target, sc.pixmap)
    painter.end()

    pix = QPixmap.fromImage(canvas)
    win_rects = enumerate_visible_window_rects(virtual_rect)

    return CapturedDesktop(
        virtual_rect=virtual_rect,
        dpr=dpr,
        pixmap=pix,
        screen_rects=screen_rects,
        window_rects=win_rects,
    )


def crop_captured_screen(captured: CapturedScreen, logical_rect: QRect) -> QImage:
    norm = logical_rect.normalized()
    geo = captured.geometry
    pix = captured.pixmap
    if norm.isEmpty() or pix.isNull():
        return QImage()

    scale_x = pix.width() / max(1.0, float(geo.width()))
    scale_y = pix.height() / max(1.0, float(geo.height()))

    px = round(norm.left() * scale_x)
    py = round(norm.top() * scale_y)
    pw = max(1, round(norm.width() * scale_x))
    ph = max(1, round(norm.height() * scale_y))

    phys_rect = QRect(px, py, pw, ph).intersected(pix.rect())
    if phys_rect.isEmpty():
        return QImage()

    img = pix.copy(phys_rect).toImage()
    img.setDevicePixelRatio(1.0)
    return img
