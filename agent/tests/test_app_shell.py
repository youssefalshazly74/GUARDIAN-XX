"""Stage 4.1: the single-window shell (requirements, not output, decide every expected value).

Sources: `.claude/phase3/UX_INTERACTION_MODEL.md` §1–§6, `UX_USER_JOURNEYS.md` §2.3–§2.4,
`UX_REQUIREMENTS_TRACEABILITY.md` C14–C17, C19, C21, C32, and r6.4 REQ-TS (DL-TS).
- C21: an empty store routes to onboarding screen 1.
- C32: every launch-router outcome -> CollectorSession.start 0 calls, no session row, no epoch.
- C14–C16: the APP host and the tray are created ONLY through authorize_home(); during setup there is
  no tray (SP-5); a refusal shows the router's screen and never loops.
- Router call count stays 1 for a whole launch while pages are navigated.
- C19: X (or Esc) on an APP page hides; the session is untouched; a notification every time while a
  session is open; the first time only otherwise. X in SETUP exits.
- A raising Tk callback is logged and shown, never fatal.
- Only the Tk thread touches Tk: actions from other threads arrive through the UI queue.
- C17 (shell side): a second launch's signal shows the window.
- DL-2: Quit with a session open asks first; Cancel is the safe, focused default.
- DL-TS: since 2026-10-21 (N3, Policy P14, superseding REQ-TS TS-1) the Tech Support Team dialog
  shows the role-route placeholder and no real person's contact details.
"""

import ast
import threading
import time
import tkinter as tk
import uuid
from pathlib import Path

import pytest

from agent.src import consent_gate
from agent.src import session_controller as sc
from agent.src.app import activation, facts as facts_mod, router
from agent.src.app.geometry import Scale
from agent.src.app.shell import AppShell, HIDE_NOTICES, QUIT_TITLE
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui import notify

INSTALL = "INSTALL-A"
SHELL_SRC = Path(__file__).resolve().parents[1] / "src" / "app" / "shell.py"


class FakeSession:
    def __init__(self):
        self.start_calls = 0
        self._id = "S"

    def start(self):
        self.start_calls += 1

    def is_running(self):
        return False

    def set_session_id(self, sid):
        self._id = sid

    def session_id(self):
        return self._id

    def epochs_written(self):
        return 0


class FakeTray:
    instances = []

    def __init__(self, session, **kwargs):
        self.session = session
        self.kwargs = kwargs
        self.notifications = []
        self.state = sc.IDLE
        self.active = False
        self.quit_calls = 0
        self.detached = False
        self.stopped = False
        FakeTray.instances.append(self)

    def run_detached(self):
        self.detached = True

    def stop(self):
        self.stopped = True

    def notify(self, title, message):
        self.notifications.append((title, message))

    def session_state(self):
        return self.state

    def is_session_active(self):
        return self.active

    def quit_now(self):
        self.quit_calls += 1
        self.kwargs["on_quit"]()


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


@pytest.fixture(autouse=True)
def _reset_tray():
    FakeTray.instances = []


_SHARED = {}


@pytest.fixture(autouse=True)
def _shared_interpreter(tk_root):
    # One Tcl interpreter for the whole run (as conftest's tk_root): creating a fresh interpreter per
    # test under pytest's fd capture intermittently failed to read init.tcl (measured 2026-10-12).
    _SHARED["root"] = tk_root
    yield
    _SHARED.pop("root", None)


@pytest.fixture
def log_lines(monkeypatch):
    lines = []
    monkeypatch.setattr(notify, "log", lambda m: lines.append(m))
    return lines


def _seed(store, *, m1=False, agreement=None, m3=None, m4=False, p1=None, p2=None):
    if m1:
        store.set_client_state("enrollment", "dev-stub")
    if agreement == "valid":
        consent_gate.record(store, install_id=INSTALL)
    elif agreement == "version_changed":
        consent_gate.record(store, version="2000-01-01.v0", install_id=INSTALL)
    if m3 is not None:
        store.set_client_state(facts_mod.SIGNIN_CHOICE_KEY, m3)
    if m4:
        store.set_client_state(facts_mod.SETUP_FINISHED_KEY, "1")
    if p1 is not None:
        store.set_client_state(facts_mod.ENROLLMENT_ATTEMPT_KEY, p1)
    if p2 is not None:
        store.set_client_state(facts_mod.RECONSENT_PENDING_KEY, p2)


def _run(store, actions, windows=lambda: autostart.EFFECTIVE_DISABLED, **kw):
    root = _SHARED.get("root")
    """Runs a real shell; `actions(shell)` is called once the main loop is running and must end by
    calling shell.exit() (directly or by scheduling it)."""
    sessions = []

    def session_factory():
        sessions.append(FakeSession())
        return sessions[-1]

    mapped = []

    def guarded(shell):
        # Tests must never put a window on the participant's (developer's) screen.
        shell.root.bind("<Map>", lambda e: isinstance(e.widget, (tk.Tk, tk.Toplevel)) and mapped.append(str(e.widget)),
                        add="+")
        actions(shell)

    shell = AppShell(store=store, install_id=INSTALL, session_factory=session_factory, device_id="DEV",
                     tray_factory=FakeTray, windows_state=windows,
                     mutex_name="GuardianX_TEST_shell_" + uuid.uuid4().hex,
                     work_area=(0, 0, 1600, 1000), scale=Scale(96), poll_ms=10,
                     on_ready=guarded, display=False,
                     tk_factory=(lambda: tk.Toplevel(root)) if root is not None else None, **kw)
    assert shell.run() == 0
    assert mapped == [], f"a window was shown on screen during a test: {mapped}"
    return shell, (sessions[0] if sessions else FakeSession())


def _exit_soon(shell, ms=50):
    shell.root.after(ms, shell.exit)


ROUTE_SEEDS = [
    (dict(), router.R1_ONBOARDING_START),
    (dict(p1="dev-stub 2026-10-12T00:00:00Z"), router.R0_ENROLLMENT_RECOVERY),
    (dict(m1=True, agreement="version_changed", m4=True), router.R2_RECONSENT_STEP1),
    (dict(m1=True, agreement="valid", m4=True, p2="version_changed"), router.R2B_RECONSENT_STEP2),
    (dict(m1=True, agreement="valid"), router.R3_ONBOARDING_SIGNIN),
    (dict(m1=True, agreement="valid", m3="off"), router.R4_ONBOARDING_SESSIONS),
    (dict(m1=True, agreement="valid", m4=True), router.R5M_SIGNIN_QUESTION),   # Windows verified on
    (dict(m1=True, agreement="valid", m4=True, m3="on"), router.R5_HOME),
]


# ----------------------------------------------------------------------- routes (C21, C32, C14–C16)

@pytest.mark.parametrize("seed, expected", ROUTE_SEEDS)
def test_c32_every_route_shows_its_screen_and_never_starts_a_session(store, seed, expected):
    _seed(store, **seed)
    shell, session = _run(store, _exit_soon, windows=lambda: autostart.EFFECTIVE_ENABLED)
    assert shell.route == expected
    assert shell.router_calls == 1
    assert session.start_calls == 0
    assert store.get_active_local_session() is None
    # No collector object exists unless Home was authorized (Agent Briefing §4).
    assert shell.session_builds == (1 if expected == router.R5_HOME else 0)
    assert store.counts()["total"] == 0 and store.counts()["rejected"] == 0
    is_home = expected == router.R5_HOME
    assert shell.app_host_builds == (1 if is_home else 0)
    assert shell.tray_builds == (1 if is_home else 0)
    assert len(FakeTray.instances) == (1 if is_home else 0)
    assert shell.mode == ("app" if is_home else "setup")


def test_c21_an_empty_store_shows_onboarding_screen_one_and_no_tray(store):
    shell, _ = _run(store, _exit_soon)
    assert shell.route == router.R1_ONBOARDING_START
    assert shell.page == "OB-1"   # Stage 4.2 ledger: in-flow pages are keyed by mockup id (was the route R1)
    assert FakeTray.instances == []


def test_home_tray_gets_the_window_callbacks_and_runs_detached(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    shell, _ = _run(store, _exit_soon)
    tray = FakeTray.instances[0]
    assert tray.detached is True
    assert set(tray.kwargs) >= {"on_open_settings", "on_open_window", "on_quit", "install_id", "store"}
    assert tray.kwargs["install_id"] == INSTALL
    assert tray.stopped is True          # stopped when the window loop ends


def test_authorize_home_refuses_unfinished_setup_and_shows_the_router_screen(store, log_lines):
    _seed(store, m1=True, agreement="valid")
    results = []

    def actions(shell):
        results.append(shell.authorize_home("test"))
        _exit_soon(shell)

    shell, _ = _run(store, actions)
    assert results == [False]
    assert shell.app_host_builds == 0 and shell.tray_builds == 0
    assert shell.mode == "setup" and shell.page == "OB-8"   # Stage 4.2 ledger: R3's page is OB-8
    assert any("Home refused for test" in line for line in log_lines)


def test_authorize_home_admits_once_setup_is_finished(store):
    _seed(store, m1=True, agreement="valid", m3="on")
    results = []

    def actions(shell):
        store.set_client_state(facts_mod.SETUP_FINISHED_KEY, "1")   # screen 10 saved M4
        results.append(shell.authorize_home("screen 10"))
        _exit_soon(shell)

    shell, _ = _run(store, actions)
    assert results == [True]
    assert shell.mode == "app" and shell.page == "home"
    assert shell.app_host_builds == 1 and shell.tray_builds == 1


def test_c14_only_authorize_home_builds_the_app_host_or_creates_the_tray():
    tree = ast.parse(SHELL_SRC.read_text(encoding="utf-8"))
    callers = {"_build_app_host": set(), "_create_tray": set()}
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in callers:
                callers[node.func.attr].add(fn.name)
    assert callers == {"_build_app_host": {"authorize_home"}, "_create_tray": {"authorize_home"}}


def test_navigating_pages_never_reruns_the_router(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")

    def actions(shell):
        for key in ("settings", "about", "home", "settings", "home"):
            shell.show_app_page(key)
        _exit_soon(shell)

    shell, _ = _run(store, actions)
    assert shell.router_calls == 1
    assert shell.page == "home"


# ----------------------------------------------------------------------- close behaviour (C19)

def test_c19_x_on_home_hides_and_notifies_every_time_while_measuring(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")

    def actions(shell):
        tray = FakeTray.instances[0]
        tray.state = sc.ACTIVE_COLLECTING
        tray.active = True
        shell.on_close()
        assert shell.hidden and not shell.exited
        shell.activate()
        shell.on_close()
        _exit_soon(shell)

    shell, session = _run(store, actions)
    tray = FakeTray.instances[0]
    assert tray.notifications == [HIDE_NOTICES["measuring"], HIDE_NOTICES["measuring"]]
    assert session.start_calls == 0 and tray.quit_calls == 0


def test_c19_paused_notifies_every_time_and_idle_only_the_first_time(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")

    def actions(shell):
        tray = FakeTray.instances[0]
        for state in (sc.IDLE, sc.IDLE, sc.ACTIVE_PAUSED, sc.ACTIVE_PAUSED):
            tray.state = state
            shell.on_close()
            shell.activate()
        _exit_soon(shell)

    _run(store, actions)
    assert FakeTray.instances[0].notifications == [
        HIDE_NOTICES["idle"], HIDE_NOTICES["paused"], HIDE_NOTICES["paused"]]


def test_escape_on_an_app_page_hides_like_x(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")

    def actions(shell):
        shell._on_escape(None)
        assert shell.hidden and not shell.exited
        _exit_soon(shell)

    _run(store, actions)


def test_x_in_setup_exits_with_no_tray(store):
    def actions(shell):
        shell.on_close()

    shell, _ = _run(store, actions)
    assert shell.exited and FakeTray.instances == []


# ----------------------------------------------------------------------- quit (DL-2)

def test_quit_with_a_session_open_asks_and_cancel_is_the_safe_focused_default(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    seen = {}

    def actions(shell):
        tray = FakeTray.instances[0]
        tray.active = True
        shell.request_quit()
        dialogs = [w for w in shell.root.winfo_children() if isinstance(w, tk.Toplevel)]
        seen["dialogs"] = len(dialogs)
        dlg = dialogs[0]
        seen["title_ok"] = any(isinstance(c, tk.Label) and c.cget("text") == QUIT_TITLE
                               for c in dlg.winfo_children()[0].winfo_children())
        shell.root.update()
        # The safe choice is the dialog's focus target (focus_get() is None while another app owns
        # the foreground, as it does under a test runner).
        seen["focus"] = dlg.focus_target is dlg.buttons["cancel"]
        dlg.finish("cancel")
        seen["quit_after_cancel"] = tray.quit_calls
        shell.request_quit()
        dlg2 = [w for w in shell.root.winfo_children() if isinstance(w, tk.Toplevel)][0]
        dlg2.finish("quit")

    shell, _ = _run(store, actions)
    assert seen == {"dialogs": 1, "title_ok": True, "focus": True, "quit_after_cancel": 0}
    assert FakeTray.instances[0].quit_calls == 1
    assert shell.exited


def test_quit_without_a_session_needs_no_confirmation(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")

    def actions(shell):
        shell.request_quit()

    shell, _ = _run(store, actions)
    assert FakeTray.instances[0].quit_calls == 1 and shell.exited


# ----------------------------------------------------------------------- threads and errors

def test_a_tray_action_from_another_thread_runs_on_the_tk_thread(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    tk_thread = threading.get_ident()
    seen = []

    def actions(shell):
        original = shell.show_app_page

        def recording(key):
            seen.append((key, threading.get_ident()))
            original(key)
        shell.show_app_page = recording
        t = threading.Thread(target=FakeTray.instances[0].kwargs["on_open_settings"])
        t.start()
        t.join(5)
        assert not t.is_alive(), "a tray callback blocked"
        shell.root.after(200, shell.exit)

    shell, _ = _run(store, actions)
    assert seen == [("settings", tk_thread)]
    assert shell.page == "settings"


def test_a_raising_tk_callback_is_logged_and_shown_not_fatal(store, log_lines, monkeypatch):
    shown = []
    monkeypatch.setattr(notify, "show_error", lambda msg, title="GuardianX": shown.append(msg))

    def actions(shell):
        shell.root.after(0, lambda: 1 / 0)
        shell.root.after(100, shell.exit)

    shell, _ = _run(store, actions)
    assert any("ZeroDivisionError" in line for line in log_lines)
    assert len(shown) == 1 and "Tech Support Team" in shown[0]


# ----------------------------------------------------------------------- second launch (C17, shell side)

def test_c17_a_second_launch_signal_brings_the_window_forward(store, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    state = {}

    def actions(shell):
        shell.on_close()
        state["hidden_before"] = shell.hidden
        state["signalled"] = activation.signal_running_instance(shell.mutex_name)
        # Stage 4.6 hygiene (V1b-1, 2026-10-14): wait for the activation's foreground check instead of a fixed 400 ms.
        # Under full-suite load activation can land after ~350 ms; exit() then cancelled the check 50 ms behind it,
        # and the line this test asserts was never written (1 of 1537 in run V1b; 30/30 isolated passes).
        deadline = time.monotonic() + 5

        def done():
            if not any("activation foreground=" in line for line in log_lines) and time.monotonic() < deadline:
                shell.root.after(50, done)
                return
            state["hidden_after"] = shell.hidden
            shell.exit()

        shell.root.after(50, done)

    _run(store, actions)
    assert state == {"hidden_before": True, "signalled": True, "hidden_after": False}
    assert any("activation foreground=" in line for line in log_lines)


# ----------------------------------------------------------------------- Tech Support Team from setup (r6.4)

def test_dl_ts_shows_the_role_placeholder_and_no_personal_contact_details(store):
    # Security remediation 2026-10-21 (N3, Policy P14) supersedes REQ-TS TS-1 ("exactly as the user gave
    # them"): the program carries no real person's details. Until an approved role route exists the Tech
    # Support Team dialog shows the explicit placeholder, with no value fields and no Copy/Email actions.
    from agent.src.ui.design import tokens as T

    captured = {}

    def actions(shell):
        # Stage 4.2 ledger: OB-1 is the centred welcome page with no rail (gallery OB-1); the setup
        # rail and its Tech Support Team link start at OB-2, reached in-flow by Get started.
        shell.flow.page.primary()
        shell.setup_rail.tech_support_button.invoke()
        dlg = shell.tech_support_dialog
        block = [w for w in _walk(dlg) if w.__class__.__name__ == "ContactBlock"][0]
        captured["entries"] = len(block.value_entries)
        captured["copy"] = len(block.copy_buttons)
        captured["email"] = len(block.email_buttons)
        captured["placeholder"] = block.placeholder_label.cget("text") if block.placeholder_label else None
        captured["texts"] = [w.cget("text") for w in _walk(dlg) if isinstance(w, tk.Label)]
        dlg.finish("close")
        _exit_soon(shell)

    _run(store, actions, open_mail=lambda a: pytest.fail("no address exists to mail"),
         clipboard=lambda v: pytest.fail("no contact value exists to copy"))
    assert captured["placeholder"] == T.TECH_SUPPORT_CONTACT_PLACEHOLDER
    assert captured["entries"] == captured["copy"] == captured["email"] == 0
    assert T.TECH_SUPPORT_CONTACTS == ()
    assert not any("@" in str(t) for t in captured["texts"])


def _walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _walk(child)


# Moved here from test_onboarding_invariants.py (Stage 4.1 ledger): Ruling C's single-instance guard
# for Settings. Repeated Settings requests (tray clicks, from the tray thread) show ONE Settings page in
# the one window: no process is started and the page is not built twice.
def test_settings_requests_show_one_settings_page_never_a_process(store, monkeypatch):
    import subprocess

    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    spawned = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: spawned.append(a))
    seen = {}

    def actions(shell):
        request = FakeTray.instances[0].kwargs["on_open_settings"]
        threads = [threading.Thread(target=request) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        def check():
            seen["page"] = shell.page
            seen["settings_pages"] = sum(1 for k in shell.app_pages if k == "settings")
            seen["toplevels"] = len([w for w in shell.root.winfo_children() if isinstance(w, tk.Toplevel)])
            shell.exit()
        shell.root.after(200, check)

    _run(store, actions)
    assert spawned == []
    assert seen == {"page": "settings", "settings_pages": 1, "toplevels": 0}


# Design system §6 + Windows convention (visual check 2026-10-12: H-1 shows no ring at open): focus
# rings in the main window are invisible until the keyboard is used; dialog buttons show theirs.
def test_focus_rings_appear_only_after_keyboard_navigation(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    from agent.src.ui.design import tokens as T
    seen = {}

    def actions(shell):
        home = shell.app_rail.items["home"]
        seen["before"] = home.cget("highlightcolor")
        seen["rail_bg"] = T.BG_RAIL
        # Headless (unmapped) windows get no synthesized key events, so check the binding and call
        # the bound handler directly.
        bound = set(shell.root.bind())
        seen["bound"] = {"<Key-Tab>", "<Shift-Key-Tab>", "<Key-Down>", "<Key-Up>"} <= bound
        shell.design.show_focus_rings()
        seen["after"] = home.cget("highlightcolor")
        _exit_soon(shell)

    _run(store, actions)
    assert seen["bound"] is True
    assert seen["before"].upper() == seen["rail_bg"].upper()
    assert seen["after"].upper() == T.FOCUS.upper()


def test_dialog_buttons_show_their_focus_ring_from_the_start(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    from agent.src.ui.design import tokens as T
    seen = {}

    def actions(shell):
        FakeTray.instances[0].active = True
        shell.request_quit()
        dlg = [w for w in shell.root.winfo_children() if isinstance(w, tk.Toplevel)][0]
        seen["cancel"] = dlg.buttons["cancel"].cget("highlightcolor")
        dlg.finish("cancel")
        _exit_soon(shell)

    _run(store, actions)
    assert seen["cancel"].upper() == T.FOCUS.upper()


# 4.1 review F2: a Tk entry point called from another thread fails at once (logged), instead of
# touching Tk off its thread or hanging.
def test_a_tk_entry_point_called_off_the_tk_thread_fails_fast(store, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    errors = []

    def actions(shell):
        def offender():
            try:
                shell.show_app_page("settings")
            except RuntimeError as exc:
                errors.append(str(exc))
        t = threading.Thread(target=offender)
        t.start()
        t.join(5)
        errors.append("joined" if not t.is_alive() else "hung")
        _exit_soon(shell)

    shell, _ = _run(store, actions)
    assert errors[-1] == "joined" and "Tk thread" in errors[0]
    assert shell.page == "home"
    assert any("called off the Tk thread" in line for line in log_lines)


# 4.1 review F1 (major): a failure after the tray exists and before the main loop must still stop
# the tray and the listener, or the tray's NON-daemon thread keeps the process -- and the agent lock --
# alive with nothing on screen. Run in a child process so a regression shows as a timeout, not a hang.
_F1_CHILD = r"""
import sys, threading, uuid, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from agent.src import consent_gate
from agent.src.app import facts as F, pages
from agent.src.app.shell import AppShell
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.ui import notify
notify.log = lambda m: None
notify._message_box = lambda *a, **k: None
store = SqliteEpochStore(Path(sys.argv[2]) / "e.sqlite")   # the test's tmp_path: cleaned up by pytest
store.set_client_state("enrollment", "dev-stub"); consent_gate.record(store, install_id="X")
store.set_client_state(F.SETUP_FINISHED_KEY, "1"); store.set_client_state(F.SIGNIN_CHOICE_KEY, "on")

class NonDaemonTray:
    def __init__(self, session, **kw):
        self.stop_event = threading.Event()
    def run_detached(self):
        threading.Thread(target=self.stop_event.wait, daemon=False).start()   # like pystray's loop
    def stop(self):
        print("TRAY_STOPPED", flush=True); self.stop_event.set()

class BrokenPage:
    def __init__(self, *a, **k):
        raise RuntimeError("the Home page could not be built")
pages.StagedAppPage = BrokenPage
# Stage 4.3 ledger: Home is the real HomePage now, so the injected failure breaks that class too.
from agent.src.app import home_page
home_page.HomePage = BrokenPage
shell = AppShell(store=store, install_id="X", session_factory=lambda: object(), device_id="D",
                 tray_factory=NonDaemonTray, windows_state=lambda: "disabled",
                 mutex_name="GX_TEST_F1_" + uuid.uuid4().hex, display=False)
try:
    shell.run()
except RuntimeError as exc:
    print("RAISED", exc, flush=True)
"""


def test_f1_a_failure_before_the_main_loop_stops_the_tray_and_the_process_exits(tmp_path):
    import subprocess
    import sys

    proc = subprocess.run([sys.executable, "-B", "-c", _F1_CHILD, str(Path(__file__).resolve().parents[2]),
                           str(tmp_path)],
                          capture_output=True, text=True, timeout=60, cwd=str(tmp_path))
    assert "RAISED the Home page could not be built" in proc.stdout, proc.stdout + proc.stderr
    assert "TRAY_STOPPED" in proc.stdout, "the tray was left running"


# 4.1 review F5: a failure inside the Quit steps is logged, and the window still closes.
def test_a_failing_quit_is_logged_and_the_window_still_closes(store, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")

    def actions(shell):
        def broken_quit():
            raise RuntimeError("stop failed")
        FakeTray.instances[0].quit_now = broken_quit
        shell.request_quit()

    shell, _ = _run(store, actions)
    assert shell.exited
    assert any("while quitting: RuntimeError: stop failed" in line for line in log_lines)


# §6 amendment (review F7): an Alt+H/S/A page shortcut is keyboard use and reveals the rings.
def test_an_alt_page_shortcut_reveals_the_focus_rings(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    seen = {}

    def actions(shell):
        seen["before"] = shell.design.keyboard_used
        shell._alt_nav("settings")
        seen["after"] = shell.design.keyboard_used
        seen["page"] = shell.page
        _exit_soon(shell)

    _run(store, actions)
    assert seen == {"before": False, "after": True, "page": "settings"}


# 4.1 closure review C1: shutdown stops the tray and the activation listener each in its own
# guard, so one failing never skips the other; the tray's thread is the one that can keep the
# process (and the agent lock) alive.
def _break_one_shutdown_step(shell, calls, failing):
    tray, listener = FakeTray.instances[0], shell._listener
    real_stop = listener.stop

    def tray_stop():
        calls.append("tray")
        if failing == "tray":
            raise RuntimeError("tray stop failed")
        tray.stopped = True

    def listener_stop():
        calls.append("listener")
        real_stop()   # the real listener thread still ends, so the test leaves nothing running
        if failing == "listener":
            raise RuntimeError("listener stop failed")

    tray.stop = tray_stop
    listener.stop = listener_stop
    _exit_soon(shell)


def test_a_failing_listener_stop_still_stops_the_tray_and_is_logged(store, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    calls = []
    shell, _ = _run(store, lambda s: _break_one_shutdown_step(s, calls, "listener"))
    assert shell.exited
    assert calls == ["tray", "listener"]
    assert FakeTray.instances[0].stopped
    assert any("stopping the activation listener failed: RuntimeError: listener stop failed" in line
               for line in log_lines)


def test_a_failing_tray_stop_still_stops_the_listener_and_is_logged(store, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    calls = []
    shell, _ = _run(store, lambda s: _break_one_shutdown_step(s, calls, "tray"))
    assert shell.exited
    assert calls == ["tray", "listener"]
    assert not shell._listener.is_alive()
    assert any("stopping the tray icon failed: RuntimeError: tray stop failed" in line
               for line in log_lines)
