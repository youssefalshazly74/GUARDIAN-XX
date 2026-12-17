"""Child process for test_exit_codes.py (never imported by pytest): runs the INTEGRATED new UI exactly as GX_UI=new does
(gx_qt.app.QtShellHost: Qt on the main thread, the real AppShell on a hidden Tk root, the real TrayApp with its real icon, a real
CollectorSession whose pynput listeners are the no-hook plugin's inert ones) on a throwaway home, walks one scenario through the
real actions, and prints one RESULT line. The process exit code is the thing under test.

usage: python exit_child.py <quit|hidden|session|windows>    (cwd = repository root; HOME/USERPROFILE = a throwaway folder)
"""
import json
import os
import sys
import uuid
import weakref
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agent" / "tools"))

import nohook_plugin  # noqa: E402,F401 - inert pynput listeners (no OS hooks) and the .env refusal, before any agent import

from agent.src.platform.dpi import enable_dpi_awareness, get_physical_screen_size  # noqa: E402

enable_dpi_awareness()

from agent.src import config, consent_gate  # noqa: E402
from agent.src.collector import CollectorSession, open_store  # noqa: E402
from agent.src.platform import autostart  # noqa: E402
from agent.src.ui import notify  # noqa: E402

from agent.src.platform.install_id import read_install_id  # noqa: E402

SCENARIO = sys.argv[1]
INSTALL = "EXIT-TEST-INSTALL" if SCENARIO == "consent_lost" else read_install_id()   # read-only, as main.py; the collector's
if INSTALL is None:                                                                 # consent check compares with it
    print("RESULT " + json.dumps({"scenario": SCENARIO, "skip": "no installation id on this machine"}), flush=True)
    sys.exit(0)
home = Path(os.environ["USERPROFILE"])
(home / ".guardianx").mkdir(parents=True, exist_ok=True)
notify.LOG_PATH = home / ".guardianx" / "agent.log"
notify._message_box = lambda *a, **k: None
autostart.set_registry_override({})
store = open_store(home / ".guardianx" / "epochs.sqlite")
store.set_client_state("enrollment", "dev-stub")
consent_gate.record(store, install_id=INSTALL)
store.set_client_state("onboarding_completed", "1")
store.set_client_state("signin_window_choice", "off")
sw, sh = get_physical_screen_size()
result = {"scenario": SCENARIO, "steps": []}


def session_factory():
    return CollectorSession(store=store, session_id=f"EXIT-TEST-{uuid.uuid4().hex[:6]}", epoch_length_s=60,
                            sample_interval_s=config.get_int("SAMPLE_INTERVAL_S", 5), double_click_ms=config.get_double_click_ms(),
                            screen_w=sw, screen_h=sh,
                            consent_check=lambda: consent_gate.permits_collection(consent_gate.evaluate(store)))


from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from agent.src.ui.tray import TrayApp  # noqa: E402
from gx_qt import tray as qtray, win32  # noqa: E402
from gx_qt.app import QtShellHost  # noqa: E402

shell_ref = {"s": None}
host = QtShellHost(store=store, install_id=INSTALL, session_factory=session_factory, device_id="EXIT-TEST-DEVICE",
                   tray_factory=TrayApp, mutex_name=f"GuardianX_exit_test_{uuid.uuid4().hex}",
                   on_ready=lambda shell: shell_ref.__setitem__("s", weakref.ref(shell)))


def shell():
    return shell_ref["s"]() if shell_ref["s"] else None


def main_hwnd():
    for w in QGuiApplication.topLevelWindows():
        if w.objectName() != "trayPopup" and w.isVisible():
            return int(w.winId())
    return 0


def send(hwnd, msg, wparam, lparam):
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    return int(user32.SendMessageW(hwnd, msg, wparam, lparam))


def tray_hwnd():
    s = shell()
    icon = getattr(getattr(s, "tray", None), "_icon", None)
    return int(getattr(icon, "_hwnd", 0) or 0)


def screen(name):
    return lambda vm: vm.get("screen") == name and not vm.get("dialog")


def dialog(kind):
    return lambda vm: (vm.get("dialog") or {}).get("kind") == kind


def hidden(_vm):
    s = shell()
    return s is not None and s.hidden


def tray_menu_open(_vm):
    """True once the QML menu is open. The menu closes itself when it loses activation (a click elsewhere), which another
    window taking the foreground also causes; so the right-click is repeated every 2 s until the menu is seen open."""
    if host.port.trayOpen:
        return True
    state["retry"] = state.get("retry", 0) + 1
    if state["retry"] % 40 == 0:
        open_tray_menu()
    return False


def open_tray_menu():
    win32.post_message(tray_hwnd(), qtray.WM_NOTIFY, 0, qtray.WM_RBUTTONUP)      # a right-click on the real icon


def choose_quit():
    items = host.port.trayVm["items"]
    host.port.trayChoose(next(i["index"] for i in items if i["label"] == "Quit GuardianX"))


def windows_ends_the_session(qt_first=False):
    from agent.src.ui import tray as tray_mod

    qt, tr = main_hwnd(), tray_hwnd()
    order = [("qt", qt), ("tray", tr)] if qt_first else [("tray", tr), ("qt", qt)]
    for name, hwnd in order:
        result[f"{name}_query"] = send(hwnd, tray_mod.WM_QUERYENDSESSION, 0, 0)
    for name, hwnd in order:
        result[f"{name}_end"] = send(hwnd, tray_mod.WM_ENDSESSION, 1, 0)


STEPS = {
    "quit": [(screen("23"), "nav:quit")],
    "hidden": [(screen("23"), "window:close"), (hidden, open_tray_menu), (tray_menu_open, choose_quit)],
    "session": [(screen("23"), "home:start"), (screen("24"), "nav:quit"), (dialog("d39"), "dialog:quit")],
    "windows": [(screen("23"), "home:start"), (screen("24"), windows_ends_the_session)],
    # Qt's loop ends first while measuring (as when Windows closes the window): the shell's own quit steps end the session
    "qt_first": [(screen("23"), "home:start"), (screen("24"), lambda: QGuiApplication.instance().exit(0))],
    # Windows asks the Qt window first, then the tray
    "windows_qt_first": [(screen("23"), "home:start"), (screen("24"), lambda: windows_ends_the_session(qt_first=True))],
    # the agreement stops being valid while measuring (here: another installation's id): the collector stops at once and the
    # window reports it; then the participant quits
    "consent_lost": [(screen("23"), "home:start"), (lambda vm: vm.get("view") != "measuring" and state.get("waited", 0) > 40
                                                   or state.__setitem__("waited", state.get("waited", 0) + 1), "nav:quit"),
                     (dialog("d39"), "dialog:quit")],
}[SCENARIO]
state = {"i": 0, "t": 0}


def tick():
    state["t"] += 50
    port = getattr(host, "port", None)
    if state["t"] > 30000:
        result["timeout_at_step"] = state["i"]
        s = shell()
        if s is not None:
            s.ui.post(s.exit)
        return
    if port is not None and state["i"] < len(STEPS):
        pred, action = STEPS[state["i"]]
        if pred(dict(port.vm)):
            result["steps"].append(port.vm.get("screen"))
            state["i"] += 1
            if callable(action):
                action()
            else:
                port.act(action)
    QTimer.singleShot(50, tick)


from gx_qt import engine  # noqa: E402

engine.create_application()                         # the timer needs the application; QtShellHost.run() reuses it
QTimer.singleShot(50, tick)
code = host.run()
result["run_code"] = code
result["tk_error"] = repr(host.tk_error) if host.tk_error else None
try:
    rows = store._conn.execute("SELECT status, ended_reason FROM local_sessions").fetchall()
except Exception as exc:  # noqa: BLE001 - no session was ever started (no table yet)
    rows = []
result["sessions"] = [{"status": r[0], "reason": r[1]} for r in rows]
store.close()
del host
print("RESULT " + json.dumps(result), flush=True)
sys.exit(code)
