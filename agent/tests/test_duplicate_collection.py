"""F3 — can two GuardianX agents collect at the same time? (Phase 2 recovery, 2026-10-08)

OI-02 / NEW-A1: main.run() had no single-instance guard, so every launch of an
enrolled install started another agent with its own tray, and every agent adopts
the newest active local session. The VM runs found 4 and 19 agents alive at once.

History (QA_REPORT test-change ledger): this file first held a strict-xfail test
that put two TrayApps on one buffer directly and observed `collectors running=
[True, True], active local sessions=2`. That reproduced the consequence but bypassed
main.run(), where the protection now lives, so it could never pass by design. It is
replaced by the test below, which states the SAME invariant — at most one collector
and at most one active local session per buffer — and drives it through the real
entry point and the real kernel mutex.
"""

import sqlite3
import sys
import threading

import pytest

import agent.src.main as main_mod
from agent.src.collector import CollectorSession
from agent.src.ui import notify
from agent.src.ui.tray import TrayApp
from agent.src.app import router
from agent.tests.conftest import RecordingShell, mark_enrolled

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutexes")


def _active_local_sessions(db_path):
    con = sqlite3.connect(str(db_path))
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "local_sessions" not in tables:
            return 0
        return con.execute(
            "SELECT COUNT(*) FROM local_sessions WHERE status = 'active'"
        ).fetchone()[0]
    finally:
        con.close()


def test_two_agents_on_one_buffer_cannot_both_collect(tmp_path, monkeypatch):
    db_path = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(notify, "LOG_PATH", tmp_path / "agent.log")
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])
    enrolled = main_mod.open_store(db_path)
    mark_enrolled(enrolled)
    enrolled.set_client_state("onboarding_completed", "1")   # M4: the launch goes to Home
    enrolled.close()

    sessions, trays = [], []
    entered_tray_loop = threading.Event()
    leave_tray_loop = threading.Event()

    def recording_session(**kwargs):
        session = CollectorSession(**kwargs)
        sessions.append(session)
        return session

    class BlockingTray(TrayApp):
        # The real TrayApp, minus the OS tray icon: run() parks the way
        # pystray's message loop would, until the test lets it go.
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            trays.append(self)

    # Phase 4 Stage 4.1 (ledgered): the agent's main loop is the window shell, not the tray. This
    # stand-in authorizes Home the way the real shell does (collector and tray from main's
    # factories), then parks the way the Tk main loop would, until the test lets it go.
    def parked_at_home(shell):
        assert shell.route == router.R5_HOME
        session = shell.kwargs["session_factory"]()
        tray = shell.kwargs["tray_factory"](
            session, store=shell.kwargs["store"], device_id=shell.kwargs["device_id"],
            install_id=shell.kwargs["install_id"], on_open_settings=lambda: None,
            on_open_window=lambda: None, on_quit=lambda: None,
        )
        entered_tray_loop.set()
        leave_tray_loop.wait(30)
        tray._quit()
        return 0

    RecordingShell.on_run = parked_at_home
    monkeypatch.setattr(main_mod, "CollectorSession", recording_session)
    monkeypatch.setattr(main_mod, "TrayApp", BlockingTray)

    results = {}
    first = threading.Thread(target=lambda: results.__setitem__("first", main_mod.main()))
    first.start()
    try:
        assert entered_tray_loop.wait(30), "first agent never reached its tray loop"

        # Second launch while the first is running.
        results["second"] = main_mod.main()
        assert results["second"] == 0
        assert len(sessions) == 1 and len(trays) == 1, (
            f"second agent built a collector anyway: sessions={len(sessions)} trays={len(trays)}"
        )

        # The one agent that exists starts a session; nothing else can.
        trays[0]._start()
        running = [s.is_running() for s in sessions]
        active = _active_local_sessions(db_path)
        assert running.count(True) <= 1 and active <= 1, (
            f"two agents on one buffer: collectors running={running}, active local sessions={active}"
        )
        assert running == [True] and active == 1
    finally:
        leave_tray_loop.set()
        first.join(30)
        for session in sessions:
            if session.is_running():
                session.stop()
    assert results.get("first") == 0
