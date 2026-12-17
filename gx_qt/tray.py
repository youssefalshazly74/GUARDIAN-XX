"""The tray menu in the new window (canvas 47-50), on the EXISTING tray icon.

`agent.src.ui.tray.TrayApp` is unchanged: its icon, its tooltip, its menu items with their handlers, and its WM_QUERYENDSESSION /
WM_ENDSESSION handlers are the same objects as in the old UI. `qt_tray_factory` subclasses it with one difference: a right-click
on the icon shows the QML menu (placed next to the notification area) instead of the native Win32 menu. The QML menu lists the
same pystray MenuItems, read when it opens (their own `visible` / `enabled` / `text` / `default`), and choosing one posts a
message back to the icon's own window, so the item's own action runs on the tray thread exactly as pystray's native menu runs it
(`descriptor(icon)`). A left-click is unchanged (pystray's default item: Open GuardianX).
"""
from __future__ import annotations

import itertools

from agent.src.ui import notify

WM_USER = 0x0400
WM_NOTIFY = WM_USER + 11            # pystray's tray callback message (pystray._util.win32.WM_NOTIFY)
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
WM_GX_MENU = WM_USER + 0x200        # ours: "the participant chose item <wparam> of menu <lparam>"

_tokens = itertools.count(1)


def menu_entries(icon):
    """The icon's pystray menu as it would show now: [(MenuItem, {label, default, enabled, sep})], without the status line
    and its separator at the top (the QML menu's coloured band shows the state), without doubled or trailing separators."""
    import pystray

    items = list(getattr(icon, "menu", None) or ())
    out = []
    for i, item in enumerate(items):
        sep = item is pystray.Menu.SEPARATOR
        if i < 2 and (sep or not item.enabled) and not item.default:
            continue                                   # "GuardianX — <state>" (disabled) and the separator under it
        if not item.visible:
            continue
        if sep and (not out or out[-1][1]["sep"]):
            continue
        out.append((item, {"label": "" if sep else str(item.text), "default": bool(item.default), "enabled": bool(item.enabled),
                           "sep": sep}))
    while out and out[-1][1]["sep"]:
        out.pop()
    return out


def qt_tray_factory(base, on_menu):
    """`base` (the shell's tray factory) with the QML right-click menu, when it is TrayApp or a subclass; anything else (a test
    stand-in) is returned unchanged. `on_menu(payload)` is called on the tray thread and must be thread-safe."""
    from agent.src.ui.tray import TrayApp

    if not (isinstance(base, type) and issubclass(base, TrayApp)):
        return base

    class QtTrayApp(base):
        _gx_menu = (0, ())

        def _create_icon(self):
            icon = super()._create_icon()              # the real icon, with the real end-session handlers installed
            handlers = getattr(icon, "_message_handlers", None)
            if handlers is None or WM_NOTIFY not in handlers:
                notify.log("window error: the tray icon has no message table; its own menu is kept")
                return icon
            native = handlers[WM_NOTIFY]

            def on_notify(wparam, lparam):
                if lparam in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    try:
                        self._gx_open_menu(icon)
                        return 0
                    except Exception as exc:  # noqa: BLE001 - fall back to pystray's own menu; logged without data
                        notify.log(f"window error: the tray menu could not open: {type(exc).__name__}")
                return native(wparam, lparam)

            handlers[WM_NOTIFY] = on_notify
            handlers[WM_GX_MENU] = lambda wparam, lparam: self._gx_choose(icon, wparam, lparam)
            return icon

        def _gx_open_menu(self, icon):
            from . import win32

            entries = menu_entries(icon)
            token = next(_tokens) & 0x7FFFFFFF
            self._gx_menu = (token, tuple(item for item, _ in entries))
            started = None
            seen = self._controller.observe(timeout=0.05)
            if seen is not None:
                started = seen.get("session_started_at_ms")
            x, y = win32.cursor_pos()
            on_menu({"token": token, "hwnd": int(getattr(icon, "_hwnd", 0) or 0), "state": self._controller.state(),
                     "started_at_ms": started, "items": [e for _, e in entries], "point": [x, y]})

        def _gx_choose(self, icon, wparam, lparam):
            token, items = self._gx_menu
            if lparam != token:
                return 0                                # a stale menu (it was reopened or changed)
            self._gx_menu = (0, ())
            if 0 <= wparam < len(items):
                item = items[wparam]
                if item.visible and item.enabled:
                    item(icon)                          # what pystray's native menu does with the chosen item
            return 0

    QtTrayApp.__name__ = QtTrayApp.__qualname__ = f"Qt{base.__name__}"
    return QtTrayApp


def place(point, size, dpr_of_point=None):
    """Where the menu goes, in Qt logical coordinates: next to the point (the cursor on the tray icon), inside that monitor's work
    area, on whichever side has room, for any taskbar edge, monitor and scale. `size` = (w, h) in logical px."""
    from PySide6.QtGui import QGuiApplication

    from . import win32

    px, py = point
    screen = None
    for s in QGuiApplication.screens():
        g, dpr = s.geometry(), s.devicePixelRatio()
        if g.x() <= px < g.x() + g.width() * dpr and g.y() <= py < g.y() + g.height() * dpr:
            screen = s
            break
    screen = screen or QGuiApplication.primaryScreen()
    g, dpr = screen.geometry(), (dpr_of_point or screen.devicePixelRatio())
    w, h = size[0] * dpr, size[1] * dpr
    left, top, right, bottom = win32.monitor_work_area(px, py)
    x = px - w if px - w >= left else px
    y = py - h if py - h >= top else py
    x = min(max(x, left), right - w)
    y = min(max(y, top), bottom - h)
    # Qt (Windows, per-monitor DPI): a screen's logical geometry keeps its native top-left; sizes are divided by the scale
    return {"x": round(g.x() + (x - g.x()) / dpr), "y": round(g.y() + (y - g.y()) / dpr)}
