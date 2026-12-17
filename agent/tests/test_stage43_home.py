"""Stage 4.3: Home and sessions, with the REAL TrayApp / SessionController over a fake collector.

Expected values come from the records:
- `UX_INTERACTION_MODEL.md` §3.1 (Home actions through the one controller, guarded; the additive start
  guard = the authorize_home() predicate), §3.4 (never optimistic: the badge changes only after the
  ActionResult), §4 (worker, 1 Hz lock-holding observe), §5 (R-13; H-4 re-runs the router).
- `UX_USER_JOURNEYS.md` §2.10 (W1–W9 rows and notices N1–N4; no launch writes Windows), J6 (H-10,
  H-11), J9 / REQ-HD (End and Quit ask first, the safe choice focused — UXD-6), §4.1.
- `UX_REQUIREMENTS_TRACEABILITY.md` C18, C35–C40, C39 (e); UXD-7 (session line), UXD-8 (tray text),
  UXD-13 (the two collector strings), UXD-21 (stale banner); SI-13 (Start never pre-focused).
"""

import threading
import time
from datetime import datetime

import pytest

from agent.src import consent_gate
from agent.src import session_controller as sc
from agent.src.app import facts as F
from agent.src.app import home_page as hp
from agent.src.app.runtime import Worker
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui import notify
from agent.src.ui.design.widgets import Dialog
from agent.tests.stage42_helpers import ControllerHarness, FailingStore, INSTALL, texts, walk

DISABLED_BYTES = bytes([0x03] + [0] * 11)
ON, OFF = autostart.EFFECTIVE_ENABLED, autostart.EFFECTIVE_DISABLED
OFF_WIN, CANT = autostart.EFFECTIVE_DISABLED_IN_WINDOWS, autostart.EFFECTIVE_UNKNOWN


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


@pytest.fixture
def log_lines(monkeypatch):
    lines = []
    monkeypatch.setattr(notify, "log", lambda m: lines.append(m))
    return lines


@pytest.fixture
def boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(notify, "show_error", lambda m, title=None: shown.append(("error", m)))
    monkeypatch.setattr(notify, "show_info", lambda m, title=None: shown.append(("info", m)))
    return shown


@pytest.fixture
def writes(monkeypatch):
    calls = []
    real = autostart.apply_autostart

    def spy(enable):
        calls.append(enable)
        return real(enable)

    monkeypatch.setattr(autostart, "apply_autostart", spy)
    return calls


@pytest.fixture
def home(tk_root):
    made = []

    def make(store, m3="on", windows=None, **kw):
        store.set_client_state("enrollment", "dev-stub")
        consent_gate.record(store, install_id=INSTALL)
        store.set_client_state(F.SETUP_FINISHED_KEY, "1")
        if m3 is not None:
            store.set_client_state(F.SIGNIN_CHOICE_KEY, m3)
        h = ControllerHarness(tk_root, store, windows=windows or (lambda: OFF), **kw)
        made.append(h)
        return h

    yield make
    for h in made:
        h.close()


def _btn(page, text):
    found = [w for w in walk(page) if getattr(w, "accessible_name", None) == text and w.winfo_exists()]
    assert found, f"no button {text!r}"
    return found[0]


def _has_btn(page, text):
    return any(getattr(w, "accessible_name", None) == text and w.winfo_exists() for w in walk(page))


# ======================================================================== Home states (H-1…H-3)

def test_h1_not_measuring_start_offered_but_never_focused(store, home):
    h = home(store)
    assert h.shell.page == "home" and h.home.badge.state == "not_measuring"
    assert "GuardianX isn’t measuring" in texts(h.home)
    start = _btn(h.home, "Start session")
    focused = []
    start.focus_set = lambda: focused.append("start")
    rail = h.shell.app_rail.items["home"]
    rail.focus_set = lambda: focused.append("rail")
    h.shell.show_app_page("settings")
    h.shell.show_app_page("home")                     # Home shown again, e.g. reopened from the tray
    assert focused == ["rail"]                        # SI-13: the rail item, never Start
    h.shell._on_return(type("E", (), {"widget": h.shell.root})())     # Enter on Home: nothing
    assert h.collectors[0].start_calls == 0


def test_a_state_change_does_not_drop_the_keyboard_focus_and_never_lands_on_start_resume_or_end(store, home, monkeypatch):
    """RC3 review: a focused action button is replaced when the state changes, so the focus fell to the window. It now goes
    to Pause (when measuring) or to the Home navigation item - never to Start, Resume (SI-13) or End session."""
    h = home(store)
    focused = []
    monkeypatch.setattr(hp.Button, "focus_set", lambda self: focused.append(self.accessible_name))
    h.shell.app_rail.items["home"].focus_set = lambda: focused.append("home-nav")
    h.home._focus_is_in_actions = lambda: True        # the keyboard focus was on the button that was just used
    _btn(h.home, "Start session").invoke()
    assert h.home.badge.state == "measuring" and focused == ["Pause"]
    focused.clear()
    _btn(h.home, "Pause").invoke()
    assert h.home.badge.state == "paused" and focused == ["home-nav"]      # Resume and End session: neither is focused
    focused.clear()
    _btn(h.home, "Resume").invoke()
    assert focused == ["Pause"]
    focused.clear()
    h.home._focus_is_in_actions = lambda: False        # focus was elsewhere (the mouse was used): nothing is moved
    _btn(h.home, "Pause").invoke()
    assert h.home.badge.state == "paused" and focused == []


def test_start_then_pause_resume_end_with_confirmation_and_the_session_line(store, home):
    h = home(store)
    _btn(h.home, "Start session").invoke()
    assert h.home.badge.state == "measuring" and h.collectors[0].running
    row = store.get_active_local_session()
    expected = hp.session_line(row["started_at_ms"])
    assert expected.startswith("Session open since ") and expected.endswith(" today")   # UXD-7, no duration
    assert h.home.session_label.cget("text") == expected
    _btn(h.home, "Pause").invoke()
    assert h.home.badge.state == "paused" and _has_btn(h.home, "Resume")
    _btn(h.home, "Resume").invoke()
    assert h.home.badge.state == "measuring"
    _btn(h.home, "End session").invoke()
    dlg = [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog)][-1]
    assert "End this session?" in texts(dlg) and dlg.focus_target is dlg.buttons["keep"]   # safe default
    dlg.finish("keep")
    assert h.home.badge.state == "measuring" and store.get_active_local_session() is not None
    _btn(h.home, "End session").invoke()
    [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog)][-1].finish("end")
    assert h.home.badge.state == "not_measuring" and store.get_active_local_session() is None


def test_session_line_names_the_day_when_not_today():
    start = datetime(2026, 10, 12, 9, 14).timestamp() * 1000
    now = datetime(2026, 10, 14, 10, 0).timestamp()
    assert hp.session_line(start, now=now) == "Session open since 09:14 on 12 Oct"


def test_home_actions_are_the_guarded_controller_actions(store, home):
    h = home(store)
    jobs = []
    real = h.shell.worker.submit
    h.shell.worker.submit = lambda job, done: (jobs.append(job), real(job, done))[1]
    _btn(h.home, "Start session").invoke()
    _btn(h.home, "Pause").invoke()
    _btn(h.home, "Resume").invoke()
    _btn(h.home, "End session").invoke()
    [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog)][-1].finish("end")
    assert [j.__name__ for j in jobs] == ["start", "pause", "resume", "end"]
    assert all(getattr(j, "_guarded_tray_action", False) for j in jobs)
    assert all(j.__self__ is h.controller for j in jobs)     # the one controller the tray uses (G-2)


def test_the_badge_changes_only_after_the_action_result(store, home):
    h = home(store)
    h.shell.worker = Worker(h.shell.ui)
    gate = threading.Event()
    h.collectors[0].gate = gate
    _btn(h.home, "Start session").invoke()
    assert h.home.badge.state == "not_measuring"
    assert _btn(h.home, "Start session").enabled is False and "Starting…" in texts(h.home)
    gate.set()
    deadline = time.time() + 5
    while h.home.busy is not None and time.time() < deadline:
        h.shell.ui.drain()
        time.sleep(0.01)
    assert h.home.badge.state == "measuring"


def test_a_failed_start_shows_the_banner_with_try_again_and_stays_not_measuring(store, home, boxes):
    h = home(store)

    def boom():
        raise RuntimeError("hook refused")

    h.collectors[0].start = boom
    _btn(h.home, "Start session").invoke()
    h.shell.ui.drain()
    assert h.home.badge.state == "not_measuring"
    assert "Couldn’t start a session" in texts(h.home) and _has_btn(h.home, "Try again")
    assert boxes == []                     # shown in the window, not as an OS box
    assert store.get_active_local_session() is None


# ======================================================================== observe() (R-13)

def test_observe_holds_the_action_lock(store, home):
    h = home(store)
    c = h.controller
    held, release = threading.Event(), threading.Event()

    def tray_action():
        with c._action_lock:
            held.set()
            release.wait(5)

    t = threading.Thread(target=tray_action)
    t.start()
    assert held.wait(5)
    assert c.observe(timeout=0.05) is None            # never interleaves with an action
    got = []
    w = threading.Thread(target=lambda: got.append(c.observe()))
    w.start()
    time.sleep(0.1)
    assert got == []                                  # waits for the action
    release.set()
    t.join(5)
    w.join(5)
    assert got and got[0]["state"] == sc.IDLE


def test_a_session_the_collector_ended_reads_not_measuring_with_the_reason(store, home):
    h = home(store)
    _btn(h.home, "Start session").invoke()
    sid = store.get_active_local_session()["session_id"]
    _btn(h.home, "Pause").invoke()                     # the controller now believes "paused"
    store.end_local_session(sid, time.time() * 1000.0, reason="keyboard hook failed to restart")
    h.home.observe()
    assert h.home.badge.state == "not_measuring"
    words = " ".join(texts(h.home))
    assert "Your session ended at" in words and "stopped receiving keyboard input" in words
    h.home.observe()                                   # reported once
    assert h.controller.observe()["ended_reason"] is None


def test_an_end_from_the_tray_is_not_reported_as_unexpected(store, home):
    h = home(store)
    _btn(h.home, "Start session").invoke()
    h.home.observe()
    h.controller.end()
    assert h.controller.observe()["ended_reason"] is None


# ======================================================================== the start guard (§3.1)

@pytest.mark.parametrize("break_it", ["m4", "p2"])
def test_the_start_guard_refuses_without_m4_and_while_p2_is_present(store, home, boxes, break_it):
    h = home(store)
    if break_it == "m4":
        store.set_client_state(F.SETUP_FINISHED_KEY, "")
    else:
        store.set_client_state(F.RECONSENT_PENDING_KEY, "version_changed")
    result = h.controller.start()
    assert result.ok and result.message == sc.GUARD_REFUSAL
    assert h.collectors[0].start_calls == 0 and store.get_active_local_session() is None
    h.shell.ui.drain()
    assert any(sc.GUARD_REFUSAL in m for _k, m in boxes) or sc.GUARD_REFUSAL in " ".join(texts(h.home))


def test_without_a_guard_the_controller_behaves_as_before(store):
    from agent.tests.stage42_helpers import FakeCollector

    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id=INSTALL)
    c = sc.SessionController(FakeCollector(), store=store, install_id=INSTALL, report_error=lambda *a, **k: None,
                             report_info=lambda *a, **k: None)
    assert c.start().ok and store.get_active_local_session() is not None


def test_a_guard_that_raises_refuses(store):
    from agent.tests.stage42_helpers import FakeCollector

    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id=INSTALL)

    def broken():
        raise OSError("disk")

    col = FakeCollector()
    c = sc.SessionController(col, store=store, install_id=INSTALL, start_guard=broken,
                             report_error=lambda *a, **k: None, report_info=lambda *a, **k: None)
    assert c.start().message == sc.GUARD_REFUSAL and col.start_calls == 0


# ======================================================================== H-4, C18, tray text

def test_h4_agreement_needed_has_no_start_and_review_reruns_the_router(store, home):
    h = home(store)
    store.set_client_state(consent_gate.CONSENT_VERSION_KEY, "2000-01-01.v0")
    h.home.observe()
    assert h.home.badge.state == "attention" and not _has_btn(h.home, "Start session")
    assert h.tray._status_text() == "GuardianX — Agreement needed"
    _btn(h.home, "Review the agreement").invoke()
    assert h.shell.page == "RC-1" and h.shell.router_calls == 2 and h.shell.tray is None


def test_c18_stale_banner_once_and_nothing_started(store, home):
    h = home(store, stale_sessions=1)
    title = "Your last session was closed"
    assert texts(h.home).count(title) == 1
    h.shell.show_app_page("settings")
    h.shell.show_app_page("home")
    assert texts(h.home).count(title) == 1                     # shown once, not added again
    assert h.collectors[0].start_calls == 0 and store.get_active_local_session() is None


def test_no_stale_banner_without_a_stale_session(store, home):
    h = home(store)
    assert "Your last session was closed" not in texts(h.home)


@pytest.mark.parametrize("state, text", [(sc.IDLE, "GuardianX — Not measuring"),
                                         (sc.ACTIVE_COLLECTING, "GuardianX — Measuring"),
                                         (sc.ACTIVE_PAUSED, "GuardianX — Paused"),
                                         (sc.CONSENT_REQUIRED, "GuardianX — Agreement needed")])
def test_uxd8_tray_status_text(store, home, monkeypatch, state, text):
    h = home(store)
    monkeypatch.setattr(h.controller, "state", lambda: state)
    assert h.tray._status_text() == text and "epoch" not in h.tray._status_text()


def test_tray_end_and_quit_are_confirmed_in_the_window(store, home):
    h = home(store)
    _btn(h.home, "Start session").invoke()
    h.tray._end_session()
    h.shell.ui.drain()
    dlg = [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog)][-1]
    assert "End this session?" in texts(dlg) and dlg.focus_target is dlg.buttons["keep"]
    dlg.finish("keep")
    assert store.get_active_local_session() is not None
    h.tray._quit()
    h.shell.ui.drain()
    dlg = [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog)][-1]
    assert "Quit GuardianX?" in texts(dlg) and dlg.focus_target is dlg.buttons["cancel"]
    dlg.finish("cancel")
    assert not h.shell.exited and store.get_active_local_session() is not None


def test_uxd13_the_collector_box_says_what_happened_without_jargon():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "src" / "collector.py").read_text(encoding="utf-8")
    assert src.count("GuardianX stopped receiving keyboard input, so it ended your session to keep the ") == 2
    assert src.count('title="GuardianX — your session ended"') == 2
    assert "system hook error" not in src and "Please restart GuardianX" not in src


# ======================================================================== the sign-in row (C35–C40)

@pytest.mark.parametrize("m3, windows, row, notice", [
    ("on", ON, "On", None),                                   # W1
    ("off", OFF, "Off", None),                                # W2
    ("", ON, "On — not chosen yet", "N1"),                    # W3
    ("unchanged", ON, "On — not chosen yet", "N1"),
    ("", OFF, "Off", None),                                   # W4 (C38)
    ("on", OFF, "Off — not what you chose", None),            # W5 (C36)
    ("off", ON, "On — not what you chose", "N2"),             # W6 (C35)
    ("on", OFF_WIN, "Off in Windows settings", None),         # W7
    ("", OFF_WIN, "Off in Windows settings", None),
    ("on", CANT, "Can’t tell", None),                         # W8a
    ("off", CANT, "Can’t tell — you chose not to open", "N4"),  # W8b (C40)
    ("", CANT, "Can’t tell", "N3"),                           # W9 (C37)
])
def test_the_matrix_row_and_notice_with_no_write_on_launch_or_display(store, home, writes, m3, windows, row,
                                                                       notice):
    h = home(store, m3=m3, windows=lambda: windows)
    if h.shell.page != "home":                                # W3 at launch is SI-F (R5m): close it first
        assert h.shell.page == "SI-F"
        h.shell.on_close()
        h.shell.activate()
        h.shell.show_app_page("home")
    assert h.home.signin_value.cget("text") == row
    assert h.home.notice_id == notice
    words = texts(h.home)
    if notice != "N4":
        assert not any("preference is saved" in w for w in words)
    assert writes == []                                       # SI-19: no launch or Home display writes


def test_c35_n2_turn_off_again_writes_once_keep_it_on_writes_nothing(store, home, writes):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    h = home(store, m3="off", windows=autostart.effective_autostart_state)
    assert h.home.notice_id == "N2"
    _btn(h.home, "Keep it on").invoke()
    assert writes == [] and store.get_client_state(F.SIGNIN_CHOICE_KEY) == "on"
    store.set_client_state(F.SIGNIN_CHOICE_KEY, "off")
    h.home.read_windows()
    _btn(h.home, "Turn it off again").invoke()
    assert writes == [False] and h.home.signin_value.cget("text") == "Off"


def test_c40_n4_check_again_rereads_only_and_has_no_write_action(store, home, writes):
    class Unreadable(dict):
        def __contains__(self, key):
            raise PermissionError("denied")

    autostart.set_registry_override(Unreadable())
    store.set_client_state(F.SIGNIN_CHOICE_AT_KEY, "2026-10-01T00:00:00+00:00")
    h = home(store, m3="off", windows=autostart.effective_autostart_state)
    assert h.home.notice_id == "N4"
    labels = {getattr(w, "accessible_name", None) for w in walk(h.home.notice_widget)}
    assert labels >= {"Check again", "How to check in Windows"}
    assert not labels & {"Open at sign-in", "Don’t open at sign-in", "Turn it off again", "Keep it on"}
    _btn(h.home.notice_widget, "Check again").invoke()
    _btn(h.home.notice_widget, "How to check in Windows").invoke()
    assert "Windows Settings › Apps › Startup lists GuardianX and whether it is on." in texts(h.home)
    _btn(h.home.notice_widget, "Dismiss").invoke()
    assert writes == [] and store.get_client_state(F.SIGNIN_CHOICE_KEY) == "off"
    assert store.get_client_state(F.SIGNIN_CHOICE_AT_KEY) == "2026-10-01T00:00:00+00:00"
    autostart.set_registry_override({})                       # readable "off" now -> W2
    h.home.read_windows()
    assert h.home.signin_value.cget("text") == "Off" and h.home.notice_id is None


def test_c40_negative_a_failed_m3_save_never_shows_n4_but_n3(store, home):
    class Unreadable(dict):
        def __contains__(self, key):
            raise PermissionError("denied")

    autostart.set_registry_override(Unreadable())
    h = home(FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY]), m3=None,
             windows=autostart.effective_autostart_state)
    assert h.home.notice_id == "N3"
    _btn(h.home, "Don’t open at sign-in").invoke()
    assert "Your choice couldn’t be saved" in texts(h.home)
    assert h.home.notice_id == "N3" and not any("preference is saved" in w for w in texts(h.home))


def test_c37_n3_buttons_write_once_each(store, home, writes):
    class Unreadable(dict):
        def __contains__(self, key):
            raise PermissionError("denied")

    autostart.set_registry_override(Unreadable())
    h = home(store, m3=None, windows=autostart.effective_autostart_state)
    _btn(h.home, "Open at sign-in").invoke()
    assert writes == [True] and store.get_client_state(F.SIGNIN_CHOICE_KEY) == "on"


def test_closing_a_notice_writes_nothing_and_hides_it_for_this_run(store, home, writes):
    h = home(store, m3="off", windows=lambda: ON)
    assert h.home.notice_id == "N2"
    _btn(h.home.notice_widget, "Dismiss").invoke()
    h.shell.show_app_page("settings")
    h.shell.show_app_page("home")
    assert h.home.notice_id is None and writes == [] and store.get_client_state(F.SIGNIN_CHOICE_KEY) == "off"


def test_c39e_x_on_sif_then_open_from_the_tray_shows_home_with_n1_and_no_write(store, home, writes):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    h = home(store, m3=None, windows=autostart.effective_autostart_state)
    assert h.shell.page == "SI-F"
    h.shell.on_close()
    assert h.shell.hidden and h.shell.mode == "app"
    h.tray._open_window()
    h.shell.ui.drain()
    assert not h.shell.hidden and h.shell.page == "home" and h.home.notice_id == "N1"
    assert writes == [] and store.get_client_state(F.SIGNIN_CHOICE_KEY) is None


# ======================================================================== 4.3 review F3, F4, F5

def _drain_until_idle(h):
    deadline = time.time() + 5
    while time.time() < deadline:
        h.shell.ui.drain()
        if h.home.busy is None and not h.shell.worker.busy:
            h.shell.ui.drain()
            return
        time.sleep(0.01)
    raise AssertionError("the Home action never finished")


@pytest.mark.parametrize("worker", ["real", "sync"])
def test_f3_a_start_refused_while_the_last_session_is_still_finishing_is_said_on_home(store, home, worker):
    from agent.src.collector import SessionEndingError

    h = home(store)
    if worker == "real":
        h.shell.worker = Worker(h.shell.ui)

    def still_ending():
        raise SessionEndingError("the previous session is still ending")

    h.collectors[0].start = still_ending
    h.home.show_ended("keyboard hook failed to restart", time.time() * 1000)
    _btn(h.home, "Start session").invoke()
    _drain_until_idle(h)
    words = texts(h.home)
    assert "Still finishing your last session" in words                       # H-8, never silent (G-2, F-1)
    assert any(w.startswith("Your session ended at") for w in words)          # the H-10 banner is kept
    assert h.home.badge.state == "not_measuring" and store.get_active_local_session() is None


@pytest.mark.parametrize("worker", ["real", "sync"])
def test_f3_a_start_guard_refusal_is_said_on_home(store, home, worker):
    h = home(store)
    if worker == "real":
        h.shell.worker = Worker(h.shell.ui)
    store.set_client_state(F.SETUP_FINISHED_KEY, "")
    _btn(h.home, "Start session").invoke()
    _drain_until_idle(h)
    assert "GuardianX can’t start a session yet" in texts(h.home)
    assert sc.GUARD_REFUSAL in texts(h.home) and h.collectors[0].start_calls == 0


def test_f3_a_failed_start_with_the_real_worker_shows_one_banner(store, home, boxes):
    h = home(store)
    h.shell.worker = Worker(h.shell.ui)

    def boom():
        raise RuntimeError("refused")

    h.collectors[0].start = boom
    _btn(h.home, "Start session").invoke()
    _drain_until_idle(h)
    words = texts(h.home)
    assert words.count("Couldn’t start a session") == 1 and boxes == []


def test_f4_with_the_window_the_tray_offers_no_start_while_an_agreement_is_needed(store, home):
    h = home(store)
    store.set_client_state(consent_gate.CONSENT_VERSION_KEY, "2000-01-01.v0")
    h.controller.refresh_from_store()
    assert h.controller.state() == sc.CONSENT_REQUIRED
    menu = h.tray.build_menu()
    visible = [i.text for i in menu.items if isinstance(i.text, str) and i.visible]
    assert "Start session" not in visible and "Resume" not in visible
    assert {"Open GuardianX", "Quit GuardianX"} <= set(visible)


def test_f5_an_unverified_change_on_home_is_not_called_a_refusal(store, home):
    class Unreadable(dict):
        def __contains__(self, key):
            raise PermissionError("denied")

    autostart.set_registry_override(Unreadable())
    h = home(store, m3=None, windows=autostart.effective_autostart_state)
    _btn(h.home, "Open at sign-in").invoke()
    words = texts(h.home)
    assert "GuardianX couldn’t check whether Windows accepted this" in words
    assert "Windows didn’t accept this" not in words


# ======================================================================== 4.3 review round 2: F8, F9

@pytest.mark.parametrize("banner", ["ended", "stale"])
def test_f8_a_new_session_removes_the_ended_and_stale_banners(store, home, banner):
    h = home(store, stale_sessions=1 if banner == "stale" else 0)
    if banner == "ended":
        h.home.show_ended("keyboard hook failed to restart", time.time() * 1000)
    title = "Your last session was closed" if banner == "stale" else None
    assert (title in texts(h.home)) if title else any(w.startswith("Your session ended at") for w in texts(h.home))
    _btn(h.home, "Start session").invoke()
    words = texts(h.home)
    assert h.home.badge.state == "measuring"
    assert not any("Nothing is being measured" in w or "Start a new session" in w for w in words)
    assert "Your last session was closed" not in words and not any(w.startswith("Your session ended") for w in words)


def test_f8_a_session_started_from_the_tray_also_removes_them(store, home):
    h = home(store)
    h.home.show_ended("keyboard hook failed to restart", time.time() * 1000)
    h.controller.start()                                           # from the tray
    h.home.observe()
    assert h.home.badge.state == "measuring"
    assert not any(w.startswith("Your session ended") for w in texts(h.home))


def test_f9_a_message_during_a_sign_in_change_is_shown_not_held(store, home):
    h = home(store)
    h.home.busy = "signin"
    h.home.show_controller_message("error", "GuardianX could not do something from the tray.")
    assert "GuardianX could not do something from the tray." in " ".join(texts(h.home))
    assert h.home._pending_reports == []


@pytest.mark.parametrize("outcome", ["no_change", "applied", "progress_not_saved", "refused", "unverified"])
def test_f9_a_message_during_a_sign_in_change_survives_its_completion(store, home, outcome):
    from agent.src.enrollment_controller import SigninResult

    h = home(store)
    h.home.busy = "signin"
    message = "GuardianX could not do something from the tray."
    h.home.show_controller_message("error", message)
    h.home._signin_done(SigninResult(outcome, autostart.EFFECTIVE_DISABLED, outcome != "no_change", "off"), None, False)
    assert message in " ".join(texts(h.home)) and h.home.busy is None
