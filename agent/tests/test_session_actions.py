"""G-2 — a tray action must never fail silently, and must never leave a lying state.

pystray's Win32 window procedure answers every message inside a bare `except:` that
sends the exception to `icon._log` (pystray/_win32.py:411-418). No logging handler is
configured anywhere in agent/src, so the record falls through to logging.lastResort,
a StreamHandler bound to sys.stderr -- which is None under pythonw.exe. A tray action
that raises therefore reaches no console, no log file and no screen.

Measured on 2026-10-08 before the fix (R1_G2_A5_INVESTIGATION.md §1.2): with
start_local_session raising, nothing escaped, no box was shown, and agent.log was
never even created. With CollectorSession.start() raising after the active row was
inserted, the hover tooltip said "not collecting" while the menu header said
"paused (0 epochs)" and offered Resume/End -- two participant-facing surfaces
contradicting each other over a session that never started.

These tests drive pystray's REAL window procedure with the REAL popup-menu
descriptors built by `Icon._update_menu()`: `callbacks[i]` is exactly the object
`_on_notify` invokes at _win32.py:224 when the participant clicks a menu item. No OS
window, no tray icon and no real input hook is created (the no-hook plugin replaces
the pynput listeners; see PHASE2_SESSION_PROMPT Appendix C).
"""

import sys
import time

import pytest

from agent.src import consent_gate
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.collector import CollectorSession
from agent.src.ui import notify
from agent.src.ui.tray import TrayApp

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 tray backend")

FAKE_HWND = 0x7FFF0003  # never a real window; only a key in pystray's routing table
PROBE_MSG = 0x8000 + 101  # a private message, dispatched like any other


class Boom(Exception):
    """A failure deliberately injected into a step a tray action depends on."""


@pytest.fixture
def tray_harness(tmp_path, monkeypatch):
    """A real TrayApp on a real pystray Icon, with the real menu descriptors.

    Yields a harness exposing `click(label)`, which dispatches that menu item
    through pystray's real `_dispatcher`, and the boxes/log it produced.
    """
    from pystray import _win32

    boxes = []
    monkeypatch.setattr(notify, "_message_box", lambda message, title, icon: boxes.append(
        {"title": title, "message": message, "icon": icon}
    ))

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    # These tests are about what an action does when a step of it fails, so the
    # participant is enrolled and has consented for this build and this installation.
    # Collection being gated on consent is NEW-A5's business and is proved in
    # test_consent_gate.py.
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store)
    session = CollectorSession(
        store=store, session_id="INIT", epoch_length_s=60, sample_interval_s=1,
        double_click_ms=500, screen_w=1920, screen_h=1080,
    )
    settings_calls = []
    open_calls = []

    def open_window():
        if getattr(open_window, "fail", False):
            raise Boom("the window could not be shown")
        open_calls.append(1)

    # Built the way the Stage 4.1 shell builds it, so the menu walked here is the shipped one
    # (4.1 review F4).
    tray = TrayApp(
        session, store=store, device_id="DEV",
        on_open_settings=lambda: settings_calls.append(1),
        on_open_window=open_window,
    )
    icon = tray._create_icon()
    tray._icon = icon
    stop_calls = []
    icon.stop = lambda: stop_calls.append(1)
    _win32.Icon._HWND_TO_ICON[FAKE_HWND] = icon

    class Harness:
        def __init__(self):
            self.tray = tray
            self.session = session
            self.store = store
            self.icon = icon
            self.boxes = boxes
            self.settings_calls = settings_calls
            self.stop_calls = stop_calls
            self.open_calls = open_calls
            self.open_window = open_window

        def labels(self):
            return [str(descriptor) for descriptor in icon.menu]

        def click(self, label):
            """Invokes the named menu item the way _on_notify does, through _dispatcher.

            Returns whatever _dispatcher returned. An exception raised by the action
            is swallowed by _dispatcher exactly as it is in the shipped agent, so a
            test can only observe the consequences -- which is the point.
            """
            icon._update_menu()
            handle = icon._menu_handle
            assert handle is not None, "the tray menu has no items at all"
            _hmenu, callbacks = handle
            labels = self.labels()
            assert label in labels, f"{label!r} is not in the menu: {labels}"
            index = labels.index(label)
            icon._message_handlers[PROBE_MSG] = lambda w, l: callbacks[index](icon) or 0
            try:
                return _win32._dispatcher(FAKE_HWND, PROBE_MSG, 0, 0)
            finally:
                icon._message_handlers.pop(PROBE_MSG, None)

        def log_text(self):
            if not notify.LOG_PATH.exists():
                return ""
            return notify.LOG_PATH.read_text(encoding="utf-8")

        def active_row(self):
            return self.store.get_active_local_session()

        def hooks_live(self):
            return (
                self.session._keyboard._listener is not None,
                self.session._mouse._listener is not None,
            )

    try:
        yield Harness()
    finally:
        _win32.Icon._HWND_TO_ICON.pop(FAKE_HWND, None)
        icon._unregister_class(icon._atom)
        # Several tests replace stop()/start() with raisers, so teardown must not
        # depend on them. The hooks are the thing that must not survive the test;
        # they are stopped directly, which is safe to call when never started.
        try:
            session._keyboard.stop()
            session._mouse.stop()
        except Exception as exc:  # noqa: BLE001 - teardown; reported, not hidden
            print(f"teardown could not stop a hook: {type(exc).__name__}: {exc}")
        session._stop_event.set()
        store.close()


# ---------------------------------------------------------------- never silent

def test_a_failing_start_is_reported_to_the_participant_and_to_the_log(tray_harness):
    h = tray_harness
    h.store.start_local_session = lambda **kwargs: (_ for _ in ()).throw(Boom("database is locked"))

    h.click("Start session")

    assert h.boxes, (
        "Start Session failed and the participant was shown nothing at all (G-2). "
        "pystray swallowed the exception; under pythonw there is no console either."
    )
    assert "Boom" in h.log_text(), "the failure was not named in agent.log"
    assert not h.session.is_running(), "collection started despite the failure"
    assert h.active_row() is None, "a session row survived a start that failed"


@pytest.mark.parametrize("label", ["Pause", "End session"])
def test_a_failing_stop_is_reported(tray_harness, label):
    h = tray_harness
    h.click("Start session")
    assert h.session.is_running()
    h.boxes.clear()
    h.session.stop = lambda: (_ for _ in ()).throw(Boom("flush failed"))

    h.click(label)

    assert h.boxes, f"{label} failed silently (G-2)"
    assert "Boom" in h.log_text(), f"{label}'s failure was not named in agent.log"


def test_a_failing_resume_is_reported(tray_harness):
    h = tray_harness
    h.click("Start session")
    h.click("Pause")
    assert not h.session.is_running()
    h.boxes.clear()
    h.session.start = lambda: (_ for _ in ()).throw(Boom("hook refused"))

    h.click("Resume")

    assert h.boxes, "Resume failed silently (G-2)"
    assert "Boom" in h.log_text()


def test_a_failing_settings_launch_is_reported(tray_harness):
    h = tray_harness
    h.tray._on_open_settings = lambda: (_ for _ in ()).throw(Boom("CreateProcess failed"))

    h.click("Settings")

    assert h.boxes, "Settings failed silently (G-2)"
    assert "Boom" in h.log_text()


def test_every_action_in_the_shipped_menu_is_covered_by_the_no_silent_failure_rule(tray_harness):
    """No menu item may be added without the guarantee the others have.

    Walks the REAL menu, so a new item wired straight to a bare method fails here.
    """
    h = tray_harness
    # Start/Pause/Resume/End are mutually exclusive by design, so no single moment
    # shows them all. Walking the three states the participant can be in covers the
    # whole menu without hard-coding what is in it.
    import pystray

    # pystray wraps a None action in a lambda of its own (MenuItem._assert_action), so
    # "has an action" cannot be tested by comparing to None. What distinguishes a thing
    # the participant can click is that it is enabled and is not a separator: the
    # status header is built disabled for exactly that reason.
    separator_text = str(pystray.Menu.SEPARATOR)
    seen = {}
    for reach in ((), ("Start session",), ("Start session", "Pause")):
        for label in reach:
            h.click(label)
        for descriptor in h.icon.menu:
            label = str(descriptor)
            if descriptor.enabled and label not in (separator_text, "Quit GuardianX"):
                # pystray keeps the callback on MenuItem._action and exposes no public
                # name for it; this reads the same private the dispatcher does.
                seen[label] = descriptor._action
        if h.tray.is_session_active():
            h.click("End session")

    # 2026-10-21 (P15, O-5): + "Uninstall GuardianX…", which must be guarded like the others (checked below).
    assert set(seen) == {"Open GuardianX", "Start session", "Pause", "Resume", "End session", "Settings",
                         "Uninstall GuardianX…"}, (
        f"the shipped menu offers actions this rule has not been applied to: {sorted(seen)}"
    )
    for label, action in seen.items():
        assert getattr(action, "_guarded_tray_action", False), (
            f"menu item {label!r} is wired to an unguarded callback: a failure "
            "inside it would be swallowed by pystray with no log line and no message"
        )


# Stage 4.1 (review F4): "Open GuardianX" does not go through the controller, so it reports its own
# failure; pystray would otherwise swallow it.
def test_open_guardianx_reports_a_failure_through_the_real_dispatcher(tray_harness):
    h = tray_harness
    h.click("Open GuardianX")
    assert h.open_calls == [1]
    h.open_window.fail = True
    h.boxes.clear()
    before = len(h.log_text())
    h.click("Open GuardianX")
    assert h.boxes, "Open GuardianX failed silently (G-2)"
    assert "Boom" in h.log_text()[before:]


@pytest.mark.parametrize(
    "reach,label",
    [
        ((), "Start session"),
        ((), "Settings"),
        (("Start session",), "Pause"),
        (("Start session",), "End session"),
        (("Start session", "Pause"), "Resume"),
    ],
)
def test_every_action_reports_a_failure_through_the_real_dispatcher(tray_harness, reach, label):
    """The marker above is a promise; this is the promise kept, action by action.

    Every guarded action begins by re-deriving state from the buffer, so making that
    one step raise exercises each action's reporting path without needing a different
    injection per action. The parameters are checked against the real menu by
    test_every_action_in_the_shipped_menu_is_covered_by_the_no_silent_failure_rule,
    so a new menu item cannot quietly escape this list.
    """
    h = tray_harness
    for step in reach:
        h.click(step)

    def explode():
        raise Boom("the buffer is gone")

    h.tray._controller.refresh_from_store = explode
    h.boxes.clear()
    before = len(h.log_text())

    h.click(label)

    assert h.boxes, f"{label!r} failed silently (G-2)"
    assert "Boom" in h.log_text()[before:], f"{label!r}'s failure was not named in agent.log"


# ------------------------------------------------- state is never left lying

def test_a_start_that_fails_after_the_row_exists_leaves_no_orphan_session(tray_harness):
    """Measured before the fix: active row + _session_active=True + collector stopped."""
    h = tray_harness
    h.session.start = lambda: (_ for _ in ()).throw(Boom("SetWindowsHookEx failed"))

    h.click("Start session")

    assert h.active_row() is None, (
        "an 'active' local_sessions row was left behind by a start that failed; the next "
        "agent would close it as a crash and the participant was told nothing"
    )
    assert not h.tray.is_session_active(), "the tray still believes a session is active"
    assert h.hooks_live() == (False, False), "an input hook survived a failed start"
    assert h.boxes, "the failed start was silent"


def test_a_start_that_fails_part_way_leaves_no_input_hook_installed(tray_harness):
    """Finding 3: the keyboard hook starts before the mouse hook, and _running is set last.

    A mouse-hook failure therefore used to leave a LIVE keyboard hook while
    is_running() reported False -- an input hook capturing while every surface said
    "not collecting", with no epoch thread to drain the queue, and stop() unable to
    clear it. Agent Briefing §4: nothing is measured until someone deliberately begins.
    """
    h = tray_harness
    h.session._mouse.start = lambda: (_ for _ in ()).throw(Boom("WH_MOUSE_LL failed"))

    h.click("Start session")

    assert h.hooks_live() == (False, False), (
        "a keyboard hook is still installed while the agent reports it is not collecting"
    )
    assert not h.session.is_running()
    assert h.active_row() is None
    assert h.boxes, "the failed start was silent"


def test_the_tooltip_and_the_menu_never_disagree(tray_harness):
    """Measured before the fix: tooltip "not collecting" vs menu header "paused"."""
    h = tray_harness
    h.session.start = lambda: (_ for _ in ()).throw(Boom("hook refused"))

    h.click("Start session")

    header = h.labels()[0]
    assert h.icon.title == header, (
        f"the hover tooltip says {h.icon.title!r} while the menu header says {header!r}; "
        "PROJECT_CONTEXT §5 promises the tray tells the participant what is happening"
    )
    assert "paused" not in header.lower(), (
        f"the participant is told {header!r} about a session that never started"
    )


def test_an_end_that_fails_to_stop_the_collector_still_ends_the_session(tray_harness):
    """Before the fix, stop() raising meant end_local_session was never reached."""
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    h.session.stop = lambda: (_ for _ in ()).throw(Boom("flush failed"))

    h.click("End session")

    row = h.store.get_local_session(session_id)
    assert row["status"] == "ended", (
        "End Session failed to stop the collector and therefore never ended the session; "
        "it stayed 'active' until some later agent closed it as a crash"
    )
    assert not h.tray.is_session_active()
    assert h.hooks_live() == (False, False), "an input hook survived a failed End Session"


def test_resume_refuses_a_session_the_buffer_has_already_ended(tray_harness):
    """NEW-B2: after the collector's own Ruling A shutdown the row is 'ended', but the
    tray was never told -- it offered Resume, and Resume wrote epochs into a session
    the buffer records as finished, on rows nothing flags."""
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    h.click("Pause")
    # exactly what _shutdown_on_hook_failure does, without the hook failure
    h.store.end_local_session(session_id, time.time() * 1000.0, "keyboard hook failed to restart")

    # Counted so this pins the guard BEFORE the collector is started, not only the
    # re-validation after it: an already-known-ended session must not install OS hooks
    # even for an instant. The post-start check (test_resume_does_not_survive_a_session
    # _that_ends_while_it_is_starting) covers the race where the row changes underneath.
    starts = []
    real_start = h.session.start
    h.session.start = lambda: (starts.append(1), real_start())[1]

    labels = h.labels()
    if "Resume" in labels:
        h.click("Resume")
    assert starts == [], (
        "the collector was started for a session already known to be over; input hooks "
        "were installed before anything noticed"
    )
    assert not h.session.is_running(), (
        "collection resumed into a session the buffer marks 'ended'; its epochs would be "
        "written under a finished session with no integrity flag"
    )
    assert h.store.get_local_session(session_id)["status"] == "ended"


def test_a_start_after_an_externally_ended_session_opens_a_new_one(tray_harness):
    """The recovery from NEW-B2 must be a real new session, not a silent dead end.

    pystray evaluates a menu item's visible/enabled callbacks when it rebuilds the
    menu, which it does after each action -- not on each right-click. So a session
    ended behind the tray's back still shows Resume/End until the next action. That
    action is where it is caught: Resume refuses and says why, the menu is rebuilt in
    pystray's own finally, and Start Session is then available. The participant is
    never allowed to collect into the finished session, which is the part that matters
    for the data.
    """
    h = tray_harness
    h.click("Start session")
    first = h.session.session_id()
    h.click("Pause")  # the state in which the tray offers Resume
    h.store.end_local_session(first, time.time() * 1000.0, "ended behind the tray's back")

    h.click("Resume")
    assert not h.session.is_running(), "collection resumed into a finished session"
    assert "Start session" in h.labels(), (
        f"after refusing Resume the menu still does not offer a new session: {h.labels()}"
    )

    h.click("Start session")

    assert h.session.is_running(), "the participant could not start a new session"
    assert h.session.session_id() != first, "the ended session was reused"
    assert h.store.get_local_session(h.session.session_id())["status"] == "active"
    assert h.store.get_local_session(first)["status"] == "ended"


# -------------------------------------------------------------- timestamps (D12)

def test_a_started_session_records_a_wall_clock_timestamp(tray_harness):
    """D12. §02 sessions.started_at is TIMESTAMPTZ and §05 /v1/sessions/start takes
    started_at; Stage 1 buffers offline, so this row is the only source for it.
    time.perf_counter() can never become one -- it measured 1348278610.06 on this host,
    and it restarts per process, which also made ORDER BY started_at_ms meaningless."""
    h = tray_harness
    before = time.time() * 1000.0
    h.click("Start session")
    after = time.time() * 1000.0

    row = h.store.get_local_session(h.session.session_id())
    assert before <= row["started_at_ms"] <= after, (
        f"started_at_ms {row['started_at_ms']!r} is not a wall-clock millisecond value "
        f"(expected between {before!r} and {after!r})"
    )


def test_a_started_session_id_names_the_stored_start_time(tray_harness):
    """Owner decision 2026-12-03: the session id is readable and traceable. It is made from the SAME clock reading
    as started_at_ms, so the time it names is the stored start (local time, to the second)."""
    import datetime
    import re

    h = tray_harness
    h.click("Start session")
    sid = h.session.session_id()
    row = h.store.get_local_session(sid)
    assert re.match(r"^S-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}-[0-9a-f]{8}$", sid), sid
    local = datetime.datetime.fromtimestamp(row["started_at_ms"] / 1000.0)
    assert sid.startswith("S-" + local.strftime("%Y-%m-%d-%H-%M-%S") + "-"), (sid, row["started_at_ms"])


def test_an_ended_session_records_a_wall_clock_timestamp(tray_harness):
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    before = time.time() * 1000.0
    h.click("End session")
    after = time.time() * 1000.0

    row = h.store.get_local_session(session_id)
    assert before <= row["ended_at_ms"] <= after, (
        f"ended_at_ms {row['ended_at_ms']!r} is not a wall-clock millisecond value"
    )
    assert row["ended_at_ms"] >= row["started_at_ms"], "the session ended before it started"


# ------------------------------------------------------------------ Quit / shutdown

def test_quit_tells_the_participant_when_a_closing_step_failed(tray_harness):
    """_stop_and_exit isolates and logs each step (D-5) but said nothing on screen."""
    h = tray_harness
    h.click("Start session")
    h.session.stop = lambda: (_ for _ in ()).throw(Boom("flush failed"))
    h.boxes.clear()

    h.click("Quit GuardianX")

    assert "Boom" in h.log_text(), "the failing closing step was not logged"
    assert h.boxes, (
        "a closing step failed and the participant was shown nothing; they would be "
        "left believing their last minute of data was saved"
    )
    assert h.stop_calls == [1], "the tray loop was not stopped despite the failure"


def test_windows_ending_the_session_never_raises_a_message_box(tray_harness):
    """F3's time budget: Windows is waiting on WM_ENDSESSION, so no modal box.

    The same _stop_and_exit runs for Quit and for Windows ending the session, which is
    exactly why the difference has to be pinned: a box here would hold up a shutdown.
    """
    h = tray_harness
    h.click("Start session")
    h.session.stop = lambda: (_ for _ in ()).throw(Boom("flush failed"))
    h.boxes.clear()

    h.tray._on_end_session(1, 0)

    assert "Boom" in h.log_text(), "the failing closing step was not logged"
    assert h.boxes == [], (
        f"a modal box was raised while Windows was ending the session: {h.boxes}"
    )

# ----------------------------------------------- the action layer's own guarantees
#
# The two tests below exist because a mutation survived without them: removing the
# controller's own teardown, and skipping its repaint, both went unnoticed. The first
# was masked by CollectorSession.start() having become atomic -- correct, but it must
# not be what the action layer depends on, because D5 will drive these same actions
# from a Home window and the guarantee has to hold on its own.


def test_the_action_layer_quiesces_a_session_that_does_not_clean_up_after_itself(tmp_path):
    """A start() that raises without tidying up must still leave nothing measuring.

    Uses a real buffer with a real consent fact: the subject here is the rollback, and
    a controller without a buffer now correctly refuses to start at all (D9).
    """
    from agent.src.platform.install_id import read_install_id
    from agent.src.session_controller import SessionController

    class UntidySession:
        """start() raises AFTER installing its hook and never releases it."""

        def __init__(self):
            self.hook_installed = False
            self.quiesced = 0
            self._session_id = "INIT"

        def is_running(self):
            return False

        def start(self):
            self.hook_installed = True
            raise Boom("hook installed, then failed")

        def stop(self):
            pass

        def quiesce(self):
            self.quiesced += 1
            self.hook_installed = False

        def session_id(self):
            return self._session_id

        def set_session_id(self, session_id):
            self._session_id = str(session_id)

        def epochs_written(self):
            return 0

    session = UntidySession()
    boxes = []
    store = SqliteEpochStore(tmp_path / "untidy.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store)
    controller = SessionController(
        session,
        store=store,
        device_id="DEV",
        report_error=lambda message, title=None: boxes.append(title),
        install_id=read_install_id(),
    )

    try:
        result = controller.start()
    finally:
        store.close()

    assert not result.ok
    assert session.quiesced == 1, (
        "the action layer did not tear down a collector that failed to start; it was "
        "relying on the collector to tidy up after itself"
    )
    assert not session.hook_installed, "an input hook survived a failed start"
    assert boxes, "the failed start was silent"


def test_a_successful_start_repaints_the_icon_and_the_tooltip(tray_harness):
    """The repaint runs after every action, not only after a failure."""
    h = tray_harness
    assert h.icon.title == "GuardianX — Not measuring"   # Stage 4.3 ledger: UXD-8 wording

    h.click("Start session")

    assert h.icon.title == "GuardianX — Measuring", (   # Stage 4.3 ledger: UXD-8 wording
        f"the hover tooltip still says {h.icon.title!r} while a session is running; "
        "PROJECT_CONTEXT §5 promises the tray shows whether it is running"
    )
    assert h.icon.title == h.labels()[0], "the tooltip and the menu header disagree"
    assert h.icon.icon is not None


# ------------------------------- the Ruling A race (finding F-1, 2026-10-09)
#
# `CollectorSession._shutdown_on_hook_failure` runs on a background thread: it calls
# stop() and only THEN ends the local session row, and it shares no lock with the
# action layer. So there is a window in which the row still says 'active' while the
# collector is already stopped.
#
# An independent verifier forced that interleaving and got a running collector whose
# row was 'ended' -- epochs written under a finished session, on rows nothing flags --
# and then found that neither Pause nor End would stop it, because both gated on the
# row rather than on the collector. Quit was the only way out.
#
# These tests force the same interleaving deterministically. They are not about whether
# a human can hit the window; they are about the state machine being correct when it is
# hit.


def test_resume_does_not_survive_a_session_that_ends_while_it_is_starting(tray_harness):
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    h.click("Pause")

    # Exactly the Ruling A ordering: the row is ended DURING session.start(), which is
    # where the real shutdown thread ends it -- after stop() has already returned.
    real_start = h.session.start

    def start_then_the_session_ends():
        real_start()
        h.store.end_local_session(
            session_id, time.time() * 1000.0, "keyboard hook failed to restart"
        )

    h.session.start = start_then_the_session_ends

    h.click("Resume")

    assert not h.session.is_running(), (
        "the collector is measuring into a session the buffer records as finished; "
        "its epochs would be written under an ended session with no integrity flag"
    )
    assert h.hooks_live() == (False, False), "an input hook survived the race"
    assert not h.tray.is_session_active()
    assert h.store.get_local_session(session_id)["status"] == "ended"
    assert h.boxes, "the participant was told nothing about why Resume did nothing"


def test_pause_stops_measurement_even_when_the_row_is_already_ended(tray_harness):
    """Pause is the participant's control for stopping measurement. It must work."""
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    # The F-1 state: collector running, row already 'ended' behind its back.
    h.store.end_local_session(session_id, time.time() * 1000.0, "ended behind its back")
    assert h.session.is_running()

    h.click("Pause")

    assert not h.session.is_running(), (
        "Pause left measurement running because the buffer said the session was over; "
        "the participant had no way to stop being measured short of Quit"
    )
    assert h.hooks_live() == (False, False)


def test_end_session_stops_measurement_even_when_the_row_is_already_ended(tray_harness):
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    h.store.end_local_session(session_id, time.time() * 1000.0, "ended behind its back")
    assert h.session.is_running()

    h.click("End session")

    assert not h.session.is_running(), (
        "End Session left measurement running because the row was already ended"
    )
    assert h.hooks_live() == (False, False)
    assert not h.tray.is_session_active()


def test_the_tray_reports_collecting_whenever_the_collector_is_running(tray_harness):
    """F-6: consent decides what may be STARTED; the state must say what IS happening.

    Checking consent first meant a collector that was genuinely running reported
    "stopped" and the menu offered no Pause, leaving the participant no way to stop
    measurement they could see no sign of.
    """
    h = tray_harness
    h.click("Start session")
    assert h.session.is_running()

    # The agreement lapses under the running agent.
    h.store.set_client_state("consent_version", "a-different-version")
    h.tray._controller.refresh_from_store()

    assert h.tray._controller.state() == "active_collecting", (
        "a running collector reported "
        f"{h.tray._controller.state()!r} because consent was no longer valid"
    )
    assert h.tray._status_text() == "GuardianX — Measuring"   # Stage 4.3 ledger: UXD-8 wording
    h.icon._update_menu()
    assert "Pause" in h.labels(), (
        f"no way to stop measurement that is running: {h.labels()}"
    )

    h.click("Pause")
    assert not h.session.is_running()


def test_two_threads_starting_at_once_create_only_one_session(tray_harness):
    """F-2: the action layer is the seam D5's Home window will drive too."""
    import threading as _threading

    h = tray_harness
    barrier = _threading.Barrier(2)
    errors = []

    def racer():
        try:
            barrier.wait(timeout=5)
            h.tray._controller.start()
        except Exception as exc:  # noqa: BLE001 - surfaced below
            errors.append(exc)

    threads = [_threading.Thread(target=racer) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert errors == [], f"a concurrent start raised: {errors}"
    rows = h.store._conn.execute(
        "SELECT COUNT(*) FROM local_sessions WHERE status = 'active'"
    ).fetchone()[0]
    assert rows == 1, f"two concurrent starts left {rows} active sessions"


# ------------- the F-1 residual: the window INSIDE end_local_session (2026-10-09)
#
# Independent review H's re-check found that re-reading the row after start() is not
# enough. If the Resume lands inside `end_local_session` but before its UPDATE commits,
# the re-read still sees 'active', Resume succeeds, and the row turns 'ended' with the
# collector running — epochs under a finished session until the participant pressed
# Pause. No check the action layer can make closes that: the row IS 'active' at every
# moment the action layer can look.
#
# So the refusal moved into `CollectorSession.start()`, under the same `_hook_lock` the
# shutdown path holds, keyed on a flag that is raised the moment the hook failure is
# seen and lowered only once the row has been marked ended.


def test_resume_is_refused_while_the_collector_is_ending_the_session(tray_harness):
    """The exact residual: the row is still 'active' the whole time Resume can look."""
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()

    # Drive the real Ruling A path, but freeze it INSIDE end_local_session, before the
    # UPDATE — precisely where review H landed the resume click.
    import threading

    inside_end = threading.Event()
    release = threading.Event()
    real_end = h.store.end_local_session

    def end_local_session_that_pauses(*args, **kwargs):
        inside_end.set()
        release.wait(timeout=5)
        return real_end(*args, **kwargs)

    h.store.end_local_session = end_local_session_that_pauses
    h.session._handle_hook_failure("keyboard hook failed to restart")
    assert inside_end.wait(timeout=5), "the shutdown never reached end_local_session"

    # The collector is stopped and the row still reads 'active'. This is the window.
    assert not h.session.is_running()
    assert h.store.get_local_session(session_id)["status"] == "active"

    h.click("Resume")

    assert not h.session.is_running(), (
        "collection restarted while the collector was ending the session; its epochs "
        "would land under a row that is about to read 'ended', with no integrity flag"
    )
    assert h.hooks_live() == (False, False), "an input hook survived the window"
    # Told what happened, not handed a generic "could not resume" failure: the session
    # is over because GuardianX lost the keyboard, and the way forward is a new one.
    assert h.boxes, "the refusal was silent"
    said = " ".join(box["message"].lower() for box in h.boxes)
    assert "finish" in said, f"the participant was not told the session ended: {said!r}"
    assert "start session" in said, f"no way forward was offered: {said!r}"

    release.set()
    h.session.wait_for_shutdown(timeout=5)
    h.store.end_local_session = real_end
    assert h.store.get_local_session(session_id)["status"] == "ended"
    assert not h.session.is_running(), "collection was running after the shutdown"


def test_start_is_refused_while_the_collector_is_ending_the_session(tray_harness):
    """A NEW session must not be started into the window either.

    Ruling A's stop() would stop whatever the Start had just brought up, leaving an
    'active' row with a dead collector — the orphan state this package exists to stop.
    """
    import threading

    h = tray_harness
    h.click("Start session")
    first = h.session.session_id()

    inside_end = threading.Event()
    release = threading.Event()
    real_end = h.store.end_local_session

    def end_local_session_that_pauses(*args, **kwargs):
        inside_end.set()
        release.wait(timeout=5)
        return real_end(*args, **kwargs)

    h.store.end_local_session = end_local_session_that_pauses
    h.session._handle_hook_failure("keyboard hook failed to restart")
    assert inside_end.wait(timeout=5)

    # Driven through the controller rather than the menu: the tray still shows the
    # stale Resume/End pair (F-4), and clicking End Session here would block on the
    # frozen end_local_session stub. A Home window (D5) would call start() exactly
    # like this, which is the case that has to be safe.
    #
    # In THIS window it is the existing active-row guard that refuses, because the row
    # still reads 'active' and so no second session may begin. The shutting-down flag
    # covers the narrower sliver after the row has been ended but before the shutdown
    # has finished, which test_start_is_refused_in_the_sliver_after_the_row_is_ended
    # pins. Either way the outcome asserted here is the one that matters: nothing new
    # starts, and no second row appears for Ruling A's stop() to orphan.
    h.boxes.clear()
    h.tray._controller.start()

    assert not h.session.is_running(), (
        "a new session was started into a shutdown that would immediately stop it"
    )
    rows = h.store._conn.execute(
        "SELECT COUNT(*) FROM local_sessions WHERE status = 'active'"
    ).fetchone()[0]
    assert rows == 1, (
        f"{rows} 'active' row(s): a second session was opened during the shutdown"
    )

    release.set()
    h.session.wait_for_shutdown(timeout=5)
    h.store.end_local_session = real_end
    assert h.store.get_local_session(first)["status"] == "ended"


def test_a_session_can_be_started_again_once_the_shutdown_has_finished(tray_harness):
    """The refusal must be a window, not a one-way door."""
    h = tray_harness
    h.click("Start session")
    first = h.session.session_id()

    h.session._handle_hook_failure("keyboard hook failed to restart")
    h.session.wait_for_shutdown(timeout=5)
    assert not h.session.is_shutting_down(), "the session never stopped refusing"

    # The tray has not resynced yet, so it still offers the stale Resume/End pair
    # (F-4). Taking either one resyncs it and brings Start Session back -- the recovery
    # path a participant actually walks.
    h.click("End session")
    assert "Start session" in h.labels(), (
        f"no way back to a new session after a hook failure: {h.labels()}"
    )

    h.click("Start session")

    assert h.session.is_running(), "GuardianX could not be used again after a hook failure"
    assert h.session.session_id() != first
    assert h.store.get_local_session(h.session.session_id())["status"] == "active"
    assert h.store.get_local_session(first)["status"] == "ended"


def test_the_shutdown_stops_refusing_even_if_ending_the_row_fails(tray_harness):
    """F-6: that thread was unguarded, so a raise took it down with nothing recorded.

    If the flag were left raised, GuardianX could never start a session again without
    being restarted.
    """
    h = tray_harness
    h.click("Start session")
    h.store.end_local_session = lambda *a, **k: (_ for _ in ()).throw(Boom("buffer gone"))

    h.session._handle_hook_failure("keyboard hook failed to restart")
    h.session.wait_for_shutdown(timeout=5)

    assert not h.session.is_shutting_down(), (
        "the session is permanently refusing to start because ending the row raised"
    )


def test_a_hook_failure_is_still_reported_when_ending_the_row_raises(tray_harness):
    """The one failure the participant most needs to hear about must not vanish.

    The Ruling A thread was unguarded: a raise from stop() or from the row update
    killed it, which also skipped the message box, so GuardianX losing its connection
    to the keyboard produced no visible sign at all (finding F-6).
    """
    h = tray_harness
    h.click("Start session")
    h.store.end_local_session = lambda *a, **k: (_ for _ in ()).throw(Boom("buffer gone"))
    h.boxes.clear()

    h.session._handle_hook_failure("keyboard hook failed to restart")
    h.session.wait_for_shutdown(timeout=5)

    assert h.boxes, "a hook failure was reported to nobody"
    assert any("stopped receiving keyboard input" in box["message"] for box in h.boxes)   # ledger: UXD-13
    assert "Boom" in h.log_text(), "the failed step was not recorded"
    assert any("hook-failure" in err for err in h.session.thread_errors()), (
        f"the failure was not recorded on the session: {h.session.thread_errors()}"
    )
    assert not h.session.is_running(), "collection continued after a hook failure"


def test_start_is_refused_in_the_sliver_after_the_row_is_ended(tray_harness):
    """The flag's own window: the row is already 'ended' but the shutdown is not done.

    Ruling A ends the row and only then lowers the flag, so for a moment the action
    layer sees no active session and would happily open a new one -- which that
    shutdown's stop() would then stop, leaving an 'active' row with a dead collector.
    """
    h = tray_harness
    h.click("Start session")
    first = h.session.session_id()
    h.store.end_local_session(first, time.time() * 1000.0, "keyboard hook failed to restart")
    h.session.stop()
    # The state Ruling A is in between ending the row and lowering the flag. Set
    # directly: the end-to-end interleaving is covered by the two tests above, and this
    # pins the guard itself.
    h.session._shutting_down = True
    h.boxes.clear()
    try:
        # Through the controller: the tray's menu is still stale (F-4) so Start is not
        # on it yet, and a Home window (D5) would call this the same way.
        h.tray._controller.start()

        assert not h.session.is_running(), (
            "a new session was started while the previous one was still shutting down"
        )
        assert h.boxes, "the refusal was silent"
        rows = h.store._conn.execute(
            "SELECT COUNT(*) FROM local_sessions WHERE status = 'active'"
        ).fetchone()[0]
        assert rows == 0, f"{rows} orphan 'active' row(s) left by the refused start"
    finally:
        h.session._shutting_down = False


def test_a_hook_failure_still_ends_the_session_when_stopping_raises(tray_harness):
    """Each shutdown step is isolated, so one failing does not skip the others.

    If stopping raised, the row was never ended (left 'active' for the next agent to
    close as a crash) AND the message box was skipped -- so the participant saw
    nothing and the buffer recorded the wrong reason.
    """
    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    h.session.stop = lambda: (_ for _ in ()).throw(Boom("flush failed"))
    h.boxes.clear()

    h.session._handle_hook_failure("keyboard hook failed to restart")
    h.session.wait_for_shutdown(timeout=5)

    row = h.store.get_local_session(session_id)
    assert row["status"] == "ended", (
        "stopping raised and the session was left 'active'; the next agent would "
        "record it as a crash instead of a hook failure"
    )
    assert "hook" in (row["ended_reason"] or "").lower()
    assert h.boxes, "the participant was told nothing about the hook failure"
    assert h.hooks_live() == (False, False), (
        "an input hook survived a hook-failure shutdown whose stop() raised"
    )
    assert not h.session.is_shutting_down()


# ------------------- review H, defect N-1 and observation N-2 (2026-10-09)


def test_a_hook_failure_whose_shutdown_thread_cannot_start_still_ends_the_session(
    tray_harness, monkeypatch
):
    """The flag must never be left raised (review H defect N-1).

    `_handle_hook_failure` raises the shutting-down flag before starting the thread
    that lowers it. If that thread cannot be created, the flag stayed up forever: the
    collector kept running with the failed keyboard hook, Resume answered "already
    finishing", Start answered "still finishing the previous session", and no box told
    the participant anything. GuardianX could not be used again without a restart.
    """
    import threading as _threading

    h = tray_harness
    h.click("Start session")
    session_id = h.session.session_id()
    h.boxes.clear()

    real_thread = _threading.Thread

    class _CannotStart(real_thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    monkeypatch.setattr("agent.src.collector.threading.Thread", _CannotStart)
    h.session._handle_hook_failure("keyboard hook failed to restart")
    monkeypatch.setattr("agent.src.collector.threading.Thread", real_thread)

    assert not h.session.is_shutting_down(), (
        "the session is permanently refusing to start: the shutdown thread never ran, "
        "so nothing ever lowered the flag"
    )
    assert not h.session.is_running(), "collection continued after a hook failure"
    assert h.hooks_live() == (False, False), "an input hook survived"
    row = h.store.get_local_session(session_id)
    assert row["status"] == "ended" and "hook" in (row["ended_reason"] or "").lower()
    assert h.boxes, "the participant was told nothing about the hook failure"
    assert any("stopped receiving keyboard input" in box["message"] for box in h.boxes)   # ledger: UXD-13

    # And GuardianX is usable again.
    h.click("End session")
    h.click("Start session")
    assert h.session.is_running(), "GuardianX could not be used again"
    assert h.session.session_id() != session_id


def test_start_explains_itself_when_the_previous_session_is_still_finishing(tray_harness):
    """Observation N-2: the refusal was tested, the explanation was not.

    A mutant that let SessionEndingError fall through to the generic failure branch
    survived the whole suite, because nothing asserted what Start actually tells the
    participant. Being refused with "GuardianX hit a problem" instead of "it is still
    finishing the previous session, try again in a moment" is the difference between a
    participant waiting a second and a participant giving up.
    """
    h = tray_harness
    h.click("Start session")
    first = h.session.session_id()
    h.store.end_local_session(first, time.time() * 1000.0, "keyboard hook failed to restart")
    h.session.stop()
    h.session._shutting_down = True
    h.boxes.clear()
    try:
        h.tray._controller.start()

        assert h.boxes, "the refusal was silent"
        said = " ".join(box["message"].lower() for box in h.boxes)
        assert "finishing the previous session" in said, (
            f"Start did not say why it refused: {said!r}"
        )
        assert "again" in said, f"no way forward was offered: {said!r}"
        assert "unexpected" not in said and "could not start a session" not in said, (
            f"a refusal was reported as a failure: {said!r}"
        )
    finally:
        h.session._shutting_down = False


# 4.1 review F6: the window's Quit runs the stop steps under the controller's action lock
# (UX_INTERACTION_MODEL.md §4), so it is serialised with tray actions and cannot interleave a Start.
def test_quit_from_the_window_holds_the_action_lock(tray_harness):
    h = tray_harness
    held = []
    h.tray._stop_and_exit = lambda icon, reason=None, announce_failures=False: held.append(
        h.tray._controller._action_lock._is_owned())
    h.tray.quit_now()
    assert held == [True]


# ------------------------------------------------------------------ 2026-10-22: startup behaviour (owner decision O-9)
def test_the_windows_startup_entry_is_the_bare_quoted_executable_so_every_sign_in_opens_the_window_and_starts_no_session(monkeypatch):
    """The product requirement: the window opens at sign-in and the participant presses Start Session. The Run value
    carries no argument (nothing like --hidden or --start), and a launch never starts a session (SI-4; test_app_shell
    c32)."""
    from agent.src.platform import autostart

    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", r"C:\Program Files\GuardianX\GuardianX.exe")
    assert autostart.get_default_command() == r'"C:\Program Files\GuardianX\GuardianX.exe"'
