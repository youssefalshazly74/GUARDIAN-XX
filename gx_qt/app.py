"""GX_UI=new: the Qt window in front of the REAL AppShell (Option B, owner decision 2).

`main.AppShell(...)` returns a `QtShellHost` when GX_UI=new. Its `run()` is called on the main thread by main.py exactly where
the Tk shell's `run()` was called, and returns the shell's exit code. Inside:

  main thread : QGuiApplication, the QML engine, the port (`gx`), the window, the title-bar colours
  Tk thread   : QtBackedShell.run() - the real AppShell on a hidden Tk root (pages, flow, Worker, UiQueue, tray creation)

Shutdown order (Prompt 1 finding; tested: exit code 0): the shell exits on the Tk thread and tells Qt to quit; the host joins
the Tk thread, which drops every Tk reference and collects garbage ON the Tk thread; then the QML window and engine are
deleted BEFORE the port. If Qt quits first (Windows ending the session), the host asks the shell to exit and waits for it.
"""
from __future__ import annotations

import gc
import threading

from agent.src.ui import notify

TK_JOIN_S = 15.0


def _wait_for_tray(shell, timeout=5.0):
    """Tk thread, after the shell's own shutdown (which asks the tray icon to stop): waits for the icon's thread to end, so the
    tray's references to the shell are released before the last Tk reference is dropped here (Tk objects must die on the Tk
    thread). Bounded; never raises."""
    try:
        icon = getattr(getattr(shell, "tray", None), "_icon", None)
        thread = getattr(icon, "_thread", None)
        if thread is not None and thread is not threading.current_thread() and thread.is_alive():
            thread.join(timeout)
    except Exception as exc:  # noqa: BLE001 - logged without data; shutdown continues
        notify.log(f"window error: waiting for the tray icon to stop failed: {type(exc).__name__}")


class QtShellHost:
    def __init__(self, *args, **kwargs):
        if args:
            raise TypeError("AppShell takes keyword arguments only")
        self.kwargs = kwargs
        self.exit_code = 0
        self.tk_error = None

    # ------------------------------------------------------------------ main thread
    def run(self):
        from PySide6.QtCore import QObject, Qt, Signal

        from . import engine, seams, vm as vmmod, win32
        from .driver import ShellDriver
        from .port import LogicPort

        app = engine.create_application()
        seams.install_seams()

        class Relay(QObject):
            vmReady = Signal(dict)
            showWindow = Signal()
            hideWindow = Signal()
            activateWindow = Signal()
            quitApp = Signal()
            trayMenu = Signal(dict)

        relay = Relay()
        driver = ShellDriver(relay)
        port = LogicPort(driver, {})
        self.port, self.driver = port, driver                # for tests and diagnostics
        port.window_defaults = vmmod.window_defaults()
        eng = engine.create_engine(port)
        roots = engine.load_main(eng)
        if not roots:
            notify.log("window error: the new window could not be loaded")
            raise RuntimeError("the QML window could not be loaded")
        win = roots[0]
        state = {"hwnd": 0, "caption": None, "quitting": False}

        def hwnd():
            if not state["hwnd"]:
                state["hwnd"] = int(win.winId())
            return state["hwnd"]

        def apply_caption():
            vm = port.vm
            pair = (vm.get("titleBg"), vm.get("titleInk"))
            if pair[0] and pair != state["caption"]:
                state["caption"] = pair
                try:
                    win32.set_caption(hwnd(), pair[0], pair[1])
                except Exception as exc:  # noqa: BLE001 - cosmetic; logged
                    notify.log(f"window error: title bar colour not applied: {type(exc).__name__}")

        def on_vm(vm):
            port.publish(vm)
            apply_caption()

        def show():
            if not win.isVisible():
                win.show()
            apply_caption()

        def activate():
            show()
            win.raise_()
            win.requestActivate()

        def quit_app():
            state["quitting"] = True
            app.exit(0)                                     # not quit(): Qt 6's quit() asks every window, and ours refuses closes

        relay.vmReady.connect(on_vm, Qt.QueuedConnection)
        relay.showWindow.connect(show, Qt.QueuedConnection)
        relay.hideWindow.connect(win.hide, Qt.QueuedConnection)
        relay.activateWindow.connect(activate, Qt.QueuedConnection)
        relay.quitApp.connect(quit_app, Qt.QueuedConnection)

        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QWindow

        from . import tray as traymod

        def on_tray_menu(payload):
            """Main thread: the tray icon was right-clicked (gx_qt.tray): show the QML menu next to it and give it the focus."""
            if state["quitting"]:
                return
            menu = vmmod.tray_menu_vm(payload)
            menu["hwnd"] = payload.get("hwnd", 0)
            port.show_tray(menu, traymod.place(payload["point"], (menu["width"], menu["height"])))
            popup = win.findChild(QWindow, "trayPopup")

            def activate_popup():
                if popup is not None and popup.isVisible():
                    phwnd = int(popup.winId())
                    win32.round_corners(phwnd)
                    popup.requestActivate()
                    win32.set_foreground(phwnd)          # the tray click gave this process the right to take the foreground

            QTimer.singleShot(0, activate_popup)

        relay.trayMenu.connect(on_tray_menu, Qt.QueuedConnection)

        class Bridge:
            """What the Tk-thread shell may ask of the Qt window. Every method is safe from any thread."""

            def show_window(self):
                relay.showWindow.emit()

            def hide_window(self):
                relay.hideWindow.emit()

            def activate_window(self):
                relay.activateWindow.emit()

            def quit(self):
                relay.quitApp.emit()

            def window_handle(self):
                return state["hwnd"]

        hwnd()                                              # create the native window now, so the handle is known
        from .seams import QtBackedShell

        on_ready_user = self.kwargs.pop("on_ready", None)

        def on_ready(shell):
            driver.attach(shell)
            driver.start()
            if on_ready_user is not None:
                on_ready_user(shell)

        shell_kwargs = dict(self.kwargs, on_ready=on_ready)
        if "tray_factory" in shell_kwargs:                  # the existing TrayApp, with the QML right-click menu (gx_qt.tray)
            shell_kwargs["tray_factory"] = traymod.qt_tray_factory(shell_kwargs["tray_factory"], relay.trayMenu.emit)
        tk_done = threading.Event()

        def tk_main():
            shell = None
            try:
                shell = QtBackedShell(bridge=Bridge(), **shell_kwargs)
                self.shell = shell
                self.exit_code = shell.run()
            except BaseException as exc:  # noqa: BLE001 - reported on the main thread after the join
                self.tk_error = exc
            finally:
                # Tk objects must die on THIS thread, or Tcl aborts the process at exit (Tcl_AsyncDelete, exit code 3).
                # Callables still queued for the (finished) Tk loop are discarded first: they hold the shell.
                if shell is not None:
                    _wait_for_tray(shell)
                    try:
                        while True:
                            shell.ui._q.get_nowait()
                    except Exception:  # noqa: BLE001 - queue.Empty: nothing left
                        pass
                self.shell = None
                driver.shell = None
                shell = None
                gc.collect()
                tk_done.set()
                relay.quitApp.emit()

        tk = threading.Thread(target=tk_main, name="gx-tk-shell")
        tk.start()
        app.exec()

        if tk.is_alive():
            # Qt ended first (Windows closing the window or ending the session): a close requested by Windows means "end the
            # session and quit", so the shell's own quit steps run (the tray's stop steps on the worker, then exit), never a bare
            # exit that would leave a session open. If they cannot run in time, the shell exits anyway (never blocks Windows).
            shell = self.shell
            if shell is not None and not shell.exited:
                try:
                    shell.ui.post(shell._quit_now)
                except Exception:  # noqa: BLE001
                    pass
            shell = None
            tk.join(TK_JOIN_S / 2)
            shell = self.shell
            if tk.is_alive() and shell is not None and not shell.exited:
                try:
                    shell.ui.post(shell.exit)
                except Exception:  # noqa: BLE001
                    pass
            shell = None
            tk.join(TK_JOIN_S / 2)
        if tk.is_alive():
            notify.log("window error: the window thread did not stop in time")
        # The window and engine go before the port, so no binding reads a deleted `gx` (no teardown TypeError lines).
        import shiboken6

        try:
            win.hide()
        except Exception:  # noqa: BLE001
            pass
        del roots, win
        shiboken6.delete(eng)                               # deletes the root objects (the window) with it, now
        eng = None
        app.processEvents()
        shiboken6.delete(port)
        port = None
        app.processEvents()
        if self.tk_error is not None:
            raise self.tk_error
        return self.exit_code
