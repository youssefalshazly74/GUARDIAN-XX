"""The three Option B seams (owner decision Q1): UI-layer code only. No application logic is re-implemented here.

1. Dialog seam  - `PortDialog` is the real `widgets.Dialog` (a hidden Tk Toplevel, because the shell runs with display=False)
   that also records what it was built with, so the Qt window can draw it as canvas dialog 38..46 and its buttons can call
   the real `finish(value)` on the Tk thread. `install_dialog_seam()` makes the app's existing `Dialog(...)` calls build it.
2. Window seam  - `QtBackedShell` is the real `AppShell`. Each window operation runs the real method first (same state, same
   notifications, same logging) and then tells the Qt window what to do. Esc, Enter and the window's X call the real
   `_on_escape`, `_on_return` and `on_close`.
3. State seam   - lives in `gx_qt.snapshot` (it reads attributes and widgets; nothing here decides anything).

Threads: every method of `QtBackedShell` runs on the Tk thread (the real `_require_tk_thread` guard still applies). The Qt
side is reached only through `bridge`, whose methods are thread-safe (they emit queued Qt signals).
"""
from __future__ import annotations

import threading
import types

from agent.src.app.shell import AppShell
from agent.src.ui import notify
from agent.src.ui.design import widgets

_REAL_DIALOG = widgets.Dialog


class PortDialog(_REAL_DIALOG):
    """The real Dialog, plus a record of its arguments (title, body, buttons, safe value, width). Nothing else differs."""

    live: list = []                     # dialogs built and not yet finished, oldest first (Tk thread only)
    _lock = threading.Lock()

    def __init__(self, root, design, title, body, buttons, safe_value, on_result, width=440, extra=None):
        self.gx = {"title": title, "body": body, "buttons": [tuple(b) for b in buttons], "safe": safe_value,
                   "width": width, "has_extra": extra is not None}
        self.gx_finished = False
        with PortDialog._lock:
            PortDialog.live.append(self)
        try:
            super().__init__(root, design, title, body, buttons, safe_value, on_result, width=width, extra=extra)
        except Exception:
            with PortDialog._lock:
                if self in PortDialog.live:
                    PortDialog.live.remove(self)
            raise

    def finish(self, value):
        self.gx_finished = True
        with PortDialog._lock:
            if self in PortDialog.live:
                PortDialog.live.remove(self)
        super().finish(value)

    @classmethod
    def current(cls):
        """The newest dialog that is still open, or None. Tk thread only."""
        with cls._lock:
            for d in reversed(cls.live):
                try:
                    if not d.gx_finished and d.winfo_exists():
                        return d
                except Exception:  # noqa: BLE001 - a destroyed widget
                    continue
        return None


_REAL_BANNER = widgets.Banner


class PortBanner(_REAL_BANNER):
    """The real Banner, plus a record of its arguments (kind, title, body, action labels and their commands)."""

    def __init__(self, parent, design, kind, title, body="", actions=(), dismissible=False, on_dismiss=None):
        self.gx = {"kind": kind, "title": title, "body": body, "actions": [(text, command, k) for text, command, k in actions],
                   "dismissible": bool(dismissible)}
        super().__init__(parent, design, kind, title, body, actions=actions, dismissible=dismissible, on_dismiss=on_dismiss)


def install_seams():
    """Makes every `Dialog(...)` and `Banner(...)` the app builds a PortDialog / PortBanner (the real classes plus a record).
    Idempotent. Only the new UI calls it (GX_UI=new), before the shell builds any page."""
    import agent.src.app.home_page as home_page            # these imported the names at module level
    import agent.src.app.settings_page as settings_page
    import agent.src.app.setup_pages as setup_pages

    widgets.Dialog = PortDialog
    home_page.Dialog = PortDialog
    widgets.Banner = PortBanner
    for module in (home_page, settings_page, setup_pages):
        module.Banner = PortBanner
    return PortDialog, PortBanner


install_dialog_seam = install_seams


class QtBackedShell(AppShell):
    """The real AppShell with the window operations forwarded to the Qt window (Option B, seam 2)."""

    def __init__(self, *, bridge, **kwargs):
        kwargs["display"] = False                       # the hidden Tk root is never mapped; Dialog honours it too
        super().__init__(**kwargs)
        self.bridge = bridge

    # ------------------------------------------------------------------ window state, mirrored to Qt
    def _show_window(self):
        super()._show_window()
        self.bridge.show_window()

    def hide(self):
        super().hide()                                  # the real REQ-HD notification logic (HIDE_NOTICES)
        self.bridge.hide_window()

    def activate(self):
        super().activate()                              # real: hidden=False, _show_window, schedules _check_foreground
        if not self.exited:
            self.bridge.activate_window()

    def _check_foreground(self):
        """The real check, against the Qt window's handle instead of the hidden Tk root."""
        import ctypes

        if self._activation_pending:                    # the Tk root never maps, so its <Map> log is made here
            self._activation_pending = False
            try:
                from agent.src.app.activation import read_qpc

                notify.log(f"lifecycle: activation shown qpc={read_qpc()}")
            except Exception as exc:  # noqa: BLE001 - measurement aid only; logged
                notify.log(f"activation timing could not be read: {type(exc).__name__}: {exc}")
        try:
            user32 = ctypes.windll.user32
            hwnd = self.bridge.window_handle()
            granted = bool(hwnd) and user32.GetForegroundWindow() == hwnd
            if not granted and hwnd:
                from ctypes import wintypes

                class FLASHWINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                                ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]

                info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x2 | 0xC, 0, 0)  # TRAY | TIMERNOFG
                user32.FlashWindowEx(ctypes.byref(info))
            notify.log(f"lifecycle: activation foreground={'granted' if granted else 'refused; taskbar flashed'}")
        except Exception as exc:  # noqa: BLE001 - activation still showed the window
            notify.log(f"activation foreground check failed: {type(exc).__name__}: {exc}")

    def exit(self):
        was = self.exited
        super().exit()
        if not was:
            self.bridge.quit()

    # ------------------------------------------------------------------ keys and the window's X, from Qt
    def qt_escape(self):
        self._on_escape(None)                           # the real rule: no dialog -> app hides, setup goes back

    def qt_return(self):
        """Enter with the focus on no self-activating control (the Qt side checks that, as is_self_activating did)."""
        self._on_return(types.SimpleNamespace(widget=None))

    def qt_close(self):
        self.on_close()                                 # the real X rule (app hides; setup asks its page; else exit)
