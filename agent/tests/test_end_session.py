"""NEW-A2 — Windows shutdown / sign-out must end the session cleanly.

Directive Phase 2: "End Session (or shutting the laptop down) turns it off."
Forensic review A (2026-10-08) found that the tray agent handles neither
WM_QUERYENDSESSION nor WM_ENDSESSION. Worse than ignoring them: pystray's window
procedure answers every message it has no handler for with 0, and 0 in reply to
WM_QUERYENDSESSION means "this application refuses to end the session". So on
shutdown the collector was never stopped (the partial epoch unflushed, the local
session left 'active'), and Restart Manager — which Setup and the uninstaller use
to close running applications — was refused as well (OI-20).

These tests send the messages through pystray's REAL window procedure
(`pystray._win32._dispatcher`) to a REAL pystray Icon built by TrayApp, so they
test what Windows would actually get back. No OS window or tray icon is created.
"""

import sys

import pytest

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.collector import CollectorSession
from agent.src.ui.tray import TrayApp
from agent.tests.conftest import mark_enrolled

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 tray backend")

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
ENDSESSION_CLOSEAPP = 0x00000001
ENDSESSION_LOGOFF = 0x80000000
FAKE_HWND = 0x7FFF0001  # never a real window; only a key in pystray's routing table


@pytest.fixture
def wired_tray(tmp_path):
    from pystray import _win32

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    # Shutdown handling is about a session in progress, so the participant has
    # finished setup; the consent gate itself is tested in test_consent_gate.py.
    mark_enrolled(store)
    session = CollectorSession(
        store=store, session_id="INIT", epoch_length_s=60, sample_interval_s=1,
        double_click_ms=500, screen_w=1920, screen_h=1080,
    )
    quit_calls = []
    tray = TrayApp(session, store=store, device_id="DEV", on_quit=lambda: quit_calls.append(1))
    icon = tray._create_icon()
    tray._icon = icon
    stop_calls = []
    icon.stop = lambda: stop_calls.append(1)
    _win32.Icon._HWND_TO_ICON[FAKE_HWND] = icon

    def send(msg, wparam, lparam):
        return _win32._dispatcher(FAKE_HWND, msg, wparam, lparam)

    try:
        yield tray, session, store, send, quit_calls, stop_calls
    finally:
        _win32.Icon._HWND_TO_ICON.pop(FAKE_HWND, None)
        icon._unregister_class(icon._atom)
        if session.is_running():
            session.stop()
        store.close()


def test_windows_is_allowed_to_end_the_session(wired_tray):
    tray, session, store, send, quit_calls, stop_calls = wired_tray
    # Nonzero = "yes, you may end the session". 0 would veto shutdown/sign-out.
    assert send(WM_QUERYENDSESSION, 0, 0) != 0
    tray._start()
    assert send(WM_QUERYENDSESSION, 0, ENDSESSION_LOGOFF) != 0
    # Answering the query must not itself stop anything: another application
    # may still veto, and then the session goes on.
    assert session.is_running()


def _flushed_rows(store):
    counts = store.counts()
    return counts["total"] + counts["rejected"]


def test_shutdown_stops_collection_flushes_and_ends_the_session(wired_tray):
    import time

    tray, session, store, send, quit_calls, stop_calls = wired_tray
    tray._start()
    session_id = session.session_id()
    assert store.get_local_session(session_id)["status"] == "active"
    # Let the sampler record at least one sample (sample_interval_s=1), so the
    # final partial epoch has content and a flush must write a row. Phase C
    # showed that skipping stop()/flush survived the earlier assertions.
    time.sleep(1.5)
    rows_before = _flushed_rows(store)

    send(WM_ENDSESSION, 1, ENDSESSION_LOGOFF)

    assert not session.is_running(), "collector still running after Windows ended the session"
    assert _flushed_rows(store) == rows_before + 1, "the final partial epoch was not flushed"
    assert session._keyboard._listener is None and session._mouse._listener is None, (
        "input hooks still installed after Windows ended the session"
    )
    row = store.get_local_session(session_id)
    assert row["status"] == "ended"
    assert row["ended_at_ms"] is not None
    assert "windows" in (row["ended_reason"] or "").lower()
    assert quit_calls == [1], "the buffer was not closed"
    assert stop_calls == [1], "the tray loop was not stopped"


def test_restart_manager_close_request_also_ends_the_session(wired_tray):
    # Setup and the uninstaller close running apps through Restart Manager,
    # which sends WM_ENDSESSION with ENDSESSION_CLOSEAPP (OI-20).
    tray, session, store, send, quit_calls, stop_calls = wired_tray
    tray._start()
    session_id = session.session_id()

    assert send(WM_QUERYENDSESSION, 0, ENDSESSION_CLOSEAPP) != 0
    send(WM_ENDSESSION, 1, ENDSESSION_CLOSEAPP)

    assert not session.is_running()
    assert store.get_local_session(session_id)["status"] == "ended"
    assert stop_calls == [1]


def test_cancelled_shutdown_changes_nothing(wired_tray):
    # wParam FALSE: another application vetoed, the session is NOT ending.
    tray, session, store, send, quit_calls, stop_calls = wired_tray
    tray._start()
    send(WM_ENDSESSION, 0, 0)
    assert session.is_running()
    assert store.get_local_session(session.session_id())["status"] == "active"
    assert quit_calls == [] and stop_calls == []


def test_shutdown_with_no_active_session_still_exits_cleanly(wired_tray):
    tray, session, store, send, quit_calls, stop_calls = wired_tray
    send(WM_ENDSESSION, 1, 0)
    assert stop_calls == [1] and quit_calls == [1]


def test_one_failing_step_does_not_skip_the_others(wired_tray, monkeypatch, tmp_path):
    # Phase C: pystray swallows exceptions raised in a window-message handler. With
    # end_local_session failing, the buffer stayed open and the tray loop never
    # stopped, and nothing but the opening log line said why.
    from agent.src.ui import notify

    tray, session, store, send, quit_calls, stop_calls = wired_tray
    log = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log)
    tray._start()

    def broken_end(*args, **kwargs):
        raise RuntimeError("simulated end_local_session failure")

    monkeypatch.setattr(store, "end_local_session", broken_end)
    send(WM_ENDSESSION, 1, ENDSESSION_LOGOFF)

    assert not session.is_running()
    assert quit_calls == [1], "buffer not closed after an earlier step failed"
    assert stop_calls == [1], "tray loop not stopped after an earlier step failed"
    assert "simulated end_local_session failure" in log.read_text(encoding="utf-8")


def test_a_failing_collector_stop_still_ends_the_session(wired_tray, monkeypatch, tmp_path):
    from agent.src.ui import notify

    tray, session, store, send, quit_calls, stop_calls = wired_tray
    log = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log)
    tray._start()
    session_id = session.session_id()
    real_stop = session.stop

    def broken_stop():
        real_stop()
        raise RuntimeError("simulated stop failure")

    monkeypatch.setattr(session, "stop", broken_stop)
    send(WM_ENDSESSION, 1, 0)
    assert store.get_local_session(session_id)["status"] == "ended"
    assert quit_calls == [1] and stop_calls == [1]
    assert "simulated stop failure" in log.read_text(encoding="utf-8")
