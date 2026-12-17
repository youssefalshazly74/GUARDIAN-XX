"""OI-02 / NEW-A1 — one GuardianX agent per user session.

The 2026-10-08 VM runs found 4 (clean rerun) and 19 (run 1) agents alive at once on
one participant buffer, because main.run() had no instance guard; every agent
adopts the newest active local session at construction, so a Resume in a second
agent would record the same input twice into a train-once dataset.

These tests drive the REAL named kernel mutex, never a stub of it: the guard's
whole value is that the kernel releases it when the holder dies, which no stub
can demonstrate.
"""

import ctypes
import os
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import time

import pytest

from agent.src.app import router
from agent.tests.conftest import RecordingShell

import agent.src.main as main_mod
from agent.src.ui import notify
from agent.tests.conftest import mark_enrolled

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutexes")

REPO_ROOT = Path(__file__).resolve().parents[2]
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
_k32.CreateMutexW.restype = ctypes.c_void_p
_k32.CloseHandle.argtypes = [ctypes.c_void_p]


def _raw_hold(name):
    # Creates the named mutex exactly as an independent first instance would.
    handle = _k32.CreateMutexW(None, False, "Local\\" + name)
    assert handle, ctypes.get_last_error()
    return handle


@pytest.fixture
def unique_agent_mutex(monkeypatch):
    # A fresh name per test so a real running GuardianX, or another test,
    # can never interfere.
    from agent.src.platform import single_instance

    name = f"GuardianX_Agent_test_{uuid.uuid4().hex}"
    monkeypatch.setattr(single_instance, "AGENT_MUTEX_NAME", name)
    return name


def _isolate_run(monkeypatch, tmp_path):
    log = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log)
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])
    boxes = []
    monkeypatch.setattr(notify, "_message_box", lambda msg, title, icon: boxes.append((title, msg)))
    built = {"sessions": 0, "trays": 0}

    class FakeSession:
        def __init__(self, **kwargs):
            built["sessions"] += 1

    class FakeTray:
        def __init__(self, *args, on_quit=None, **kwargs):
            built["trays"] += 1
            self._on_quit = on_quit

        def run(self, announce=None):
            self._on_quit()

    monkeypatch.setattr(main_mod, "CollectorSession", FakeSession)
    monkeypatch.setattr(main_mod, "TrayApp", FakeTray)
    # Already enrolled AND set up (M4), so the launch is routed to Home.
    store = main_mod.open_store(tmp_path / "epochs.sqlite")
    mark_enrolled(store)
    store.set_client_state("onboarding_completed", "1")
    store.close()
    # Phase 4 Stage 4.1 (ledgered): main no longer builds the collector or the tray itself; it hands
    # the window shell a collector factory and a tray factory. This stand-in does what the real
    # authorize_home() does with them when the route is Home (pinned against the real shell in
    # test_app_shell.py), so "built" still proves the handover works end to end.
    RecordingShell.on_run = _authorize_home_like_the_shell
    return log, boxes, built


def _authorize_home_like_the_shell(shell):
    if shell.route == router.R5_HOME:
        session = shell.kwargs["session_factory"]()
        shell.kwargs["tray_factory"](
            session, store=shell.kwargs["store"], device_id=shell.kwargs["device_id"],
            install_id=shell.kwargs["install_id"], on_open_settings=lambda: None,
            on_open_window=lambda: None, on_quit=lambda: None,
        )
    return 0


def test_second_agent_exits_before_building_a_collector_when_one_is_running(
    monkeypatch, tmp_path, unique_agent_mutex
):
    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    first_instance = _raw_hold(unique_agent_mutex)
    try:
        assert main_mod.main() == 0
    finally:
        _k32.CloseHandle(first_instance)

    assert built == {"sessions": 0, "trays": 0}, built
    text = log.read_text(encoding="utf-8")
    assert "another GuardianX agent is already running" in text
    # The participant is told, not left with "nothing happened" — and the notice
    # is true while the setup wizard is still open, when no tray icon exists yet
    # (Phase C finding: it used to point at an icon that was not there).
    assert len(boxes) == 1 and "already running" in boxes[0][1]
    # Stage 4.5 ledger (2026-10-14, R1-F4): the Phase 2 "setup window" wording is gone with the Phase 2 wizard. The
    # guarantee is kept for the one-window build: the box points first at the window (on the taskbar, true during
    # setup, when no tray icon exists yet) and mentions the icon only conditionally.
    assert "Look for its window on the taskbar." in boxes[0][1]
    assert "If GuardianX is running in the background" in boxes[0][1]


def test_agent_starts_normally_when_no_other_instance_holds_the_lock(
    monkeypatch, tmp_path, unique_agent_mutex
):
    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    assert main_mod.main() == 0
    assert built == {"sessions": 1, "trays": 1}
    assert boxes == []


def test_failure_to_create_the_lock_is_reported_and_collection_does_not_start(
    monkeypatch, tmp_path, unique_agent_mutex
):
    from agent.src.platform import single_instance

    log, boxes, built = _isolate_run(monkeypatch, tmp_path)

    def broken(name):
        raise OSError(5, "simulated CreateMutexW failure")

    monkeypatch.setattr(single_instance, "acquire", broken)
    assert main_mod.main() == 1
    assert built == {"sessions": 0, "trays": 0}
    assert len(boxes) == 1
    assert "could not start" in boxes[0][1].lower()
    assert "simulated CreateMutexW failure" in log.read_text(encoding="utf-8")


def test_lock_is_released_by_the_kernel_when_the_holder_dies(unique_agent_mutex):
    # A crashed or killed agent must never leave a stale lock that blocks the
    # next launch: the holder below is terminated, not closed politely.
    from agent.src.platform import single_instance

    holder_code = textwrap.dedent(
        f"""
        import ctypes, sys, time
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = ctypes.c_void_p
        h = k.CreateMutexW(None, False, "Local\\\\{unique_agent_mutex}")
        print("HELD" if h else "FAIL", flush=True)
        time.sleep(60)
        """
    )
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    holder = subprocess.Popen(
        [sys.executable, "-I", "-c", holder_code],
        stdout=subprocess.PIPE, text=True, env=env, cwd=str(REPO_ROOT),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        assert holder.stdout.readline().strip() == "HELD"
        assert single_instance.acquire(unique_agent_mutex) is None  # held elsewhere
    finally:
        holder.kill()
        holder.wait(timeout=10)

    handle = single_instance.acquire(unique_agent_mutex)
    assert handle is not None, "the lock outlived its dead holder"
    single_instance.release(handle)


def test_acquire_twice_in_one_process_reports_already_running(unique_agent_mutex):
    from agent.src.platform import single_instance

    first = single_instance.acquire(unique_agent_mutex)
    try:
        assert first is not None
        assert single_instance.acquire(unique_agent_mutex) is None
    finally:
        single_instance.release(first)


# Phase 4 Stage 4.1 (ledgered): the first agent is parked in its WINDOW (setup) instead of an
# onboarding child process. A launch while it is open must not open a second window or process.
def test_a_launch_during_onboarding_never_opens_a_second_wizard(
    monkeypatch, tmp_path, unique_agent_mutex
):
    import threading

    log = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log)
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: None)
    window_open = threading.Event()
    close_window = threading.Event()

    def parked_in_setup(shell):
        window_open.set()
        close_window.wait(30)
        return 0  # closed without enrolling

    RecordingShell.on_run = parked_in_setup
    results = {}
    first = threading.Thread(target=lambda: results.__setitem__("first", main_mod.main()))
    first.start()
    try:
        assert window_open.wait(30)
        results["second"] = main_mod.main()
    finally:
        close_window.set()
        first.join(30)
    assert results == {"first": 0, "second": 0}
    assert len(RecordingShell.instances) == 1, "a second window was opened"
    assert RecordingShell.instances[0].route == router.R1_ONBOARDING_START


# C17 (main side): with a running agent listening, a second launch signals it to show its window
# and exits; the participant gets no "already running" box, and no second window or collector.
def test_a_second_launch_signals_the_running_agent_and_shows_no_box(
    monkeypatch, tmp_path, unique_agent_mutex
):
    from agent.src.app.activation import ActivationListener

    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    activations = []
    first_instance = _raw_hold(unique_agent_mutex)
    listener = ActivationListener(unique_agent_mutex, lambda: activations.append(1))
    listener.start()
    try:
        assert main_mod.main() == 0
        for _ in range(100):
            if activations:
                break
            time.sleep(0.02)
    finally:
        listener.stop()
        _k32.CloseHandle(first_instance)
    assert activations == [1]
    assert boxes == []
    assert built == {"sessions": 0, "trays": 0}
    assert RecordingShell.instances == []
    assert "asked it to show its window" in log.read_text(encoding="utf-8")


def test_onboarding_launched_directly_refuses_when_already_enrolled(monkeypatch, tmp_path):
    # Phase C: `GuardianX.exe --onboarding` typed by hand took no lock and did not
    # check enrollment, so it could re-enroll while the agent ran.
    shown = []
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "run_onboarding", lambda **kw: shown.append(kw))
    store = main_mod.open_store(tmp_path / "epochs.sqlite")
    mark_enrolled(store)
    store.close()
    assert main_mod.run_onboarding_cli() == 0
    assert shown == [], "the wizard was shown to an enrolled participant"


def test_only_one_onboarding_wizard_at_a_time(monkeypatch, tmp_path):
    from agent.src.platform import single_instance

    shown = []
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "run_onboarding", lambda **kw: shown.append(kw))
    other_wizard = _raw_hold(single_instance.ONBOARDING_MUTEX_NAME)
    try:
        assert main_mod.run_onboarding_cli() == 0
    finally:
        _k32.CloseHandle(other_wizard)
    assert shown == []
    # And with no other wizard, an un-enrolled participant does get one.
    assert main_mod.run_onboarding_cli() == 0
    assert len(shown) == 1


def _seeded_enrolled_run(monkeypatch, tmp_path):
    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    return log


def test_a_session_left_active_by_a_dead_agent_is_closed_at_the_next_start(
    monkeypatch, tmp_path, unique_agent_mutex
):
    # Phase C: after a crash, a kill, a power cut or a shutdown handler that timed
    # out, the next agent adopted the dead process's 'active' session and Resume
    # continued it — across a reboot, with perf_counter times from another boot.
    # With the single-instance lock held, no live agent can own that row.
    from agent.src.buffer.sqlite_store import SqliteEpochStore

    log = _seeded_enrolled_run(monkeypatch, tmp_path)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.start_local_session("DEAD-AGENT-SESSION", 1234.0, device_id="DEV")
    store.close()

    assert main_mod.main() == 0

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        row = store.get_local_session("DEAD-AGENT-SESSION")
        assert row["status"] == "ended"
        assert "without ending the session" in row["ended_reason"]
        # When it really ended is not known; it is left empty, not invented.
        assert row["ended_at_ms"] is None
        assert store.get_active_local_session() is None
    finally:
        store.close()
    assert "stale local session" in log.read_text(encoding="utf-8")


def test_closing_stale_sessions_creates_nothing_on_a_fresh_buffer(tmp_path):
    import sqlite3

    from agent.src.buffer.sqlite_store import SqliteEpochStore

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        assert store.end_stale_active_sessions("reason") == 0
    finally:
        store.close()
    con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert "local_sessions" not in tables


def test_a_second_launch_never_closes_the_live_agents_session(
    monkeypatch, tmp_path, unique_agent_mutex
):
    # Phase D (NEW-D2): running the stale-session cleanup before owning the lock
    # survived the suite. In the field that would end the session of the agent
    # that is collecting right now, while it carries on writing epochs to it.
    from agent.src.buffer.sqlite_store import SqliteEpochStore

    _isolate_run(monkeypatch, tmp_path)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.start_local_session("LIVE-AGENT-SESSION", 1000.0, device_id="DEV")
    store.close()
    live_agent = _raw_hold(unique_agent_mutex)
    try:
        assert main_mod.main() == 0
    finally:
        _k32.CloseHandle(live_agent)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        row = store.get_local_session("LIVE-AGENT-SESSION")
        assert row["status"] == "active" and row["ended_reason"] is None
    finally:
        store.close()


def test_sessions_that_already_ended_are_left_exactly_as_they_were(
    monkeypatch, tmp_path, unique_agent_mutex
):
    # Phase D (NEW-D2): dropping `WHERE status = 'active'` survived the suite and
    # would rewrite the reason on every session that ever ended.
    from agent.src.buffer.sqlite_store import SqliteEpochStore

    _isolate_run(monkeypatch, tmp_path)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.start_local_session("ENDED-NORMALLY", 1000.0, device_id="DEV")
    store.end_local_session("ENDED-NORMALLY", 5000.0, "keyboard hook failed to restart")
    store.close()
    assert main_mod.main() == 0
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        row = store.get_local_session("ENDED-NORMALLY")
        assert row["ended_reason"] == "keyboard hook failed to restart"
        assert row["ended_at_ms"] == 5000.0
    finally:
        store.close()


@pytest.mark.parametrize("with_active_row", [False, True])
def test_a_buffer_from_before_ended_reason_still_starts(
    monkeypatch, tmp_path, unique_agent_mutex, with_active_row
):
    # Phase D (NEW-D1, proven by the verifier): a local_sessions table created
    # before the ended_reason column existed made every launch fail with
    # "no such column: ended_reason", because the stale-session cleanup ran
    # before anything migrated the column.
    import sqlite3

    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
    con.executescript(
        """
        CREATE TABLE local_sessions (
            session_id    TEXT PRIMARY KEY,
            started_at_ms REAL NOT NULL,
            ended_at_ms   REAL,
            status        TEXT NOT NULL CHECK (status IN ('active', 'ended')),
            device_id     TEXT
        );
        """
    )
    con.execute(
        "INSERT INTO local_sessions VALUES ('OLD-ENDED', 1.0, 2.0, 'ended', 'DEV')"
    )
    if with_active_row:
        con.execute(
            "INSERT INTO local_sessions VALUES ('OLD-ACTIVE', 3.0, NULL, 'active', 'DEV')"
        )
    con.commit()
    con.close()

    # The REAL TrayApp is constructed (Phase E): since NEW-E1 the stale-session
    # cleanup writes nothing when nothing is stale, and the production path that
    # adds the column on such a buffer is TrayApp's own constructor.
    from agent.src.ui.tray import TrayApp as RealTrayApp

    class _SessionStub:
        def is_running(self):
            return False

        def set_session_id(self, session_id):
            pass

        def session_id(self):
            return None

    def real_tray(
        session, store=None, device_id=None, on_open_settings=None, on_quit=None,
        **kwargs,
    ):
        built["trays"] += 1
        RealTrayApp(_SessionStub(), store=store, device_id=device_id, on_quit=on_quit)

        class _Loop:
            def run(self, announce=None):
                on_quit()

        return _Loop()

    monkeypatch.setattr(main_mod, "TrayApp", real_tray)

    assert main_mod.main() == 0, log.read_text(encoding="utf-8")
    assert built == {"sessions": 1, "trays": 1}
    con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(local_sessions)")}
        assert "ended_reason" in cols
        rows = {r[0]: r[1:] for r in con.execute(
            "SELECT session_id, status, ended_at_ms, ended_reason FROM local_sessions"
        )}
    finally:
        con.close()
    assert rows["OLD-ENDED"] == ("ended", 2.0, None)
    if with_active_row:
        assert rows["OLD-ACTIVE"][0] == "ended" and rows["OLD-ACTIVE"][1] is None
        assert "without ending the session" in rows["OLD-ACTIVE"][2]


def test_the_wizard_lock_is_held_for_the_whole_life_of_the_wizard(monkeypatch, tmp_path):
    # Phase D: releasing the onboarding lock right after taking it passed the suite.
    from agent.src.platform import single_instance

    observed = []
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")

    def wizard_running(**kwargs):
        # While this wizard is open, another wizard must not get the lock.
        handle = single_instance.acquire(single_instance.ONBOARDING_MUTEX_NAME)
        observed.append(handle)
        if handle is not None:
            single_instance.release(handle)

    monkeypatch.setattr(main_mod, "run_onboarding", wizard_running)
    assert main_mod.run_onboarding_cli() == 0
    assert observed == [None], "the wizard lock was not held while the wizard ran"


def test_a_refused_second_wizard_says_why(monkeypatch, tmp_path):
    # Phase D: with the parent of an open wizard killed and GuardianX relaunched,
    # the new wizard child exited without a word. It must say a setup window is open.
    from agent.src.platform import single_instance

    boxes = []
    monkeypatch.setattr(notify, "_message_box", lambda msg, title, icon: boxes.append(msg))
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "run_onboarding", lambda **kw: None)
    other_wizard = _raw_hold(single_instance.ONBOARDING_MUTEX_NAME)
    try:
        assert main_mod.run_onboarding_cli() == 0
    finally:
        _k32.CloseHandle(other_wizard)
    assert len(boxes) == 1 and "setup window is already open" in boxes[0]


def test_the_normal_wizard_path_shows_no_notice(monkeypatch, tmp_path):
    # Phase E: a mutant that showed the "setup window is already open" box on the
    # normal path survived. The notice belongs to the refused case only.
    boxes = []
    shown = []
    monkeypatch.setattr(notify, "_message_box", lambda msg, title, icon: boxes.append(msg))
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "run_onboarding", lambda **kw: shown.append(kw))
    assert main_mod.run_onboarding_cli() == 0
    assert len(shown) == 1 and boxes == []


def test_a_held_write_lock_does_not_stop_a_start_with_nothing_stale(
    monkeypatch, tmp_path, unique_agent_mutex
):
    # Phase E (NEW-E1, proven by the verifier): the stale-session cleanup always
    # ran an UPDATE, which needs the write lock even when nothing matches, so a
    # write transaction held by anything else made startup wait out the 30 s busy
    # timeout and abort. Code before the cleanup existed started instantly.
    import sqlite3
    import time

    from agent.src.buffer.sqlite_store import SqliteEpochStore

    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.start_local_session("DONE", 1.0, device_id="DEV")
    store.end_local_session("DONE", 2.0)
    store.close()
    blocker = sqlite3.connect(str(tmp_path / "epochs.sqlite"), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        assert main_mod.main() == 0, log.read_text(encoding="utf-8")
        elapsed = time.monotonic() - started
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert elapsed < 5.0, f"startup waited {elapsed:.1f}s on a lock it did not need"
    assert built == {"sessions": 1, "trays": 1}


def test_a_failed_column_migration_is_reported_with_its_real_cause(tmp_path):
    # Phase E (NEW-E2): `except sqlite3.OperationalError: pass` around the ALTER
    # swallowed every failure, so a read-only or locked legacy buffer surfaced as
    # "no such column: ended_reason" instead of the real cause.
    import sqlite3

    import pytest as _pytest

    from agent.src.buffer.sqlite_store import SqliteEpochStore

    con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
    con.executescript(
        "CREATE TABLE local_sessions (session_id TEXT PRIMARY KEY, started_at_ms REAL NOT NULL,"
        " ended_at_ms REAL, status TEXT NOT NULL CHECK (status IN ('active','ended')), device_id TEXT);"
    )
    con.close()
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        store._conn.execute("PRAGMA query_only = ON")
        with _pytest.raises(sqlite3.OperationalError, match="readonly"):
            store._ensure_local_sessions_table()
    finally:
        store.close()


def test_a_migration_blocked_by_a_write_lock_also_reports_its_real_cause(tmp_path):
    # G-1 (review G, folded into R1 by decision D13). The test above pins only the
    # read-only cause, so a migration that narrowed its except to swallow
    # "database is locked" instead of "duplicate column name" survived it -- and a
    # locked buffer would again surface later as a misleading
    # "no such column: ended_reason". Verified 2026-10-08 that the lock failure lands
    # on the ALTER statement itself, which is the line this pins.
    import sqlite3

    import pytest as _pytest

    from agent.src.buffer.sqlite_store import SqliteEpochStore

    con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
    con.executescript(
        "CREATE TABLE local_sessions (session_id TEXT PRIMARY KEY, started_at_ms REAL NOT NULL,"
        " ended_at_ms REAL, status TEXT NOT NULL CHECK (status IN ('active','ended')), device_id TEXT);"
    )
    con.close()

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    blocker = sqlite3.connect(str(tmp_path / "epochs.sqlite"), isolation_level=None)
    try:
        # The store waits 30 s on a busy buffer by design; the test must not. This
        # shortens only this connection's wait, never the shipped default.
        store._conn.execute("PRAGMA busy_timeout = 0")
        blocker.execute("PRAGMA busy_timeout = 0")
        blocker.execute("BEGIN EXCLUSIVE")
        with _pytest.raises(sqlite3.OperationalError, match="locked"):
            store._ensure_local_sessions_table()
    finally:
        blocker.rollback()
        blocker.close()
        store.close()


def test_an_already_migrated_table_is_still_accepted_silently(tmp_path):
    from agent.src.buffer.sqlite_store import SqliteEpochStore

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        store._ensure_local_sessions_table()
        store._ensure_local_sessions_table()  # "duplicate column name" is expected and ignored
    finally:
        store.close()


# C17 (traceability row, review F12): TWO concurrent extra launches while an agent runs -> both
# signal and exit; no second window, no collector, no box; the running agent is asked twice.
def test_two_concurrent_second_launches_both_signal_and_exit(monkeypatch, tmp_path, unique_agent_mutex):
    import threading

    from agent.src.app.activation import ActivationListener

    log, boxes, built = _isolate_run(monkeypatch, tmp_path)
    activations = []
    first_instance = _raw_hold(unique_agent_mutex)
    listener = ActivationListener(unique_agent_mutex, lambda: activations.append(1))
    listener.start()
    results = {}
    go = threading.Event()

    def launch(key):
        go.wait(5)
        results[key] = main_mod.main()

    threads = [threading.Thread(target=launch, args=(k,)) for k in ("a", "b")]
    try:
        for t in threads:
            t.start()
        go.set()
        for t in threads:
            t.join(30)
        for _ in range(100):
            if len(activations) == 2:
                break
            time.sleep(0.02)
    finally:
        listener.stop()
        _k32.CloseHandle(first_instance)
    assert results == {"a": 0, "b": 0}
    assert len(activations) == 2
    assert boxes == [] and RecordingShell.instances == []
    assert built == {"sessions": 0, "trays": 0}
