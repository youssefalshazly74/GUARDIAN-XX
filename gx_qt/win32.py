"""Small Windows helpers for the GuardianX window. ctypes only, no extra packages.

* set_caption(hwnd, bg, ink)       colour the native Windows 11 title bar like the canvas
* set_titlebar_icon(hwnd, ico)     the small icon in the title bar (white or ink mark)
* round_corners(hwnd)              Windows 11 rounded corners for frameless popups
* cursor_pos(), work_area()        place the tray menu next to the tray
* mix(hex, hex, t)                 blend two colours (title bar under a dialog scrim)

Every function is a silent no-op on Windows 10 / non-Windows, so the app still runs.
"""
import ctypes
import sys
from ctypes import wintypes

IS_WIN = sys.platform == 'win32'

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
DWMWCP_ROUND = 2
WM_SETICON = 0x0080
ICON_SMALL, ICON_BIG = 0, 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
SPI_GETWORKAREA = 0x0030


def _hex_to_colorref(h):
    h = h.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r | (g << 8) | (b << 16)          # COLORREF is 0x00BBGGRR


def mix(a, b, t):
    """Blend colour a towards b by t (0..1). mix('#0E6B0E', '#000000', 0.42) = stage under the dialog scrim."""
    a, b = a.lstrip('#'), b.lstrip('#')
    out = [round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (0, 2, 4)]
    return '#%02X%02X%02X' % tuple(out)


def _dwm_set(hwnd, attr, value):
    if not IS_WIN or not hwnd:
        return False
    v = ctypes.c_int(value)
    try:
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v)) == 0
    except Exception:  # noqa: BLE001  (Windows 10: attribute not supported)
        return False


def set_caption(hwnd, bg, ink, border=None):
    """Title bar background, title text and 1 px border colours (Windows 11 build 22000+)."""
    ok = _dwm_set(hwnd, DWMWA_CAPTION_COLOR, _hex_to_colorref(bg))
    _dwm_set(hwnd, DWMWA_TEXT_COLOR, _hex_to_colorref(ink))
    _dwm_set(hwnd, DWMWA_BORDER_COLOR, _hex_to_colorref(border or bg))
    return ok


def round_corners(hwnd):
    return _dwm_set(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)


_icon_cache = {}


def set_titlebar_icon(hwnd, ico_path):
    """Swap the 16 px title-bar icon (canvas: white mark on coloured stages, ink mark on idle grey)."""
    if not IS_WIN or not hwnd:
        return
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    key = str(ico_path)
    if key not in _icon_cache:
        small = user32.LoadImageW(None, key, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        big = user32.LoadImageW(None, key, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        _icon_cache[key] = (small, big)
    small, big = _icon_cache[key]
    if small:
        user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small)
    if big:
        user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big)


def cursor_pos():
    if not IS_WIN:
        return 0, 0
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def work_area():
    """(left, top, right, bottom) of the primary work area in physical pixels."""
    if not IS_WIN:
        return 0, 0, 1920, 1040
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def monitor_work_area(x, y):
    """(left, top, right, bottom) of the work area of the monitor nearest the physical point (x, y): any monitor, any taskbar
    edge. Falls back to the primary work area."""
    if not IS_WIN:
        return work_area()
    try:
        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        mon = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)        # MONITOR_DEFAULTTONEAREST
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
            r = info.rcWork
            return r.left, r.top, r.right, r.bottom
    except Exception:  # noqa: BLE001
        pass
    return work_area()


def set_foreground(hwnd):
    if IS_WIN and hwnd:
        try:
            ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(hwnd))
        except Exception:  # noqa: BLE001
            pass


def post_message(hwnd, msg, wparam, lparam):
    if not IS_WIN or not hwnd:
        return False
    user32 = ctypes.windll.user32
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    return bool(user32.PostMessageW(hwnd, msg, wparam, lparam))


def dpi_scale(hwnd=None):
    if not IS_WIN:
        return 1.0
    try:
        dpi = ctypes.windll.user32.GetDpiForWindow(wintypes.HWND(hwnd)) if hwnd else ctypes.windll.user32.GetDpiForSystem()
        return dpi / 96.0
    except Exception:  # noqa: BLE001
        return 1.0


def hwnd_of(window):
    """HWND of a pywebview window (WinForms / EdgeChromium backend)."""
    try:
        return int(window.native.Handle.ToInt64())
    except Exception:  # noqa: BLE001
        return 0
