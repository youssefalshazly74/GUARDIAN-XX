"""Tests for keyboard hook re-registration mitigation (Build Spec §07, §00b Entry A).

Verifies sequential re-registration at 60s epoch boundaries, gap measurement,
sequence number continuity, pause/stop safety, and diagnostic logging.
"""

from pathlib import Path
import threading
import time

import pytest

from agent.src.collector import CollectorSession, open_store
from agent.src.hooks.event_queue import KIND_KEY, EventQueue
from agent.src.hooks.keyboard import KeyboardHook
from agent.src.ui import notify

SCREEN_W, SCREEN_H = 2880, 1800


def make_session(tmp_path, epoch_length_s=60):
    store = open_store(Path(tmp_path) / "epochs.sqlite")
    session = CollectorSession(
        store=store,
        session_id="TEST-REREG",
        epoch_length_s=epoch_length_s,
        sample_interval_s=1,
        double_click_ms=500,
        screen_w=SCREEN_W,
        screen_h=SCREEN_H,
    )
    return session, store


def test_keyboard_hook_re_register_replaces_listener_and_measures_gap():
    queue = EventQueue()
    hook = KeyboardHook(queue)
    hook.start()
    assert hook.is_alive()
    first_listener = hook._listener

    gap_ms = hook.re_register()
    assert isinstance(gap_ms, float)
    assert gap_ms >= 0.0
    assert hook.is_alive()
    assert hook._listener is not first_listener

    hook.stop()
    assert not hook.is_alive()


def test_start_never_leaves_a_previous_listener_running():
    # Build Spec §07 rejects overlapping hooks outright: two live listeners
    # enqueue the same key twice, which double-counts and corrupts the §07
    # reconciliation that exists to detect loss -- and it does so on an
    # unflagged row. start() must therefore never abandon a live listener.
    queue = EventQueue()
    hook = KeyboardHook(queue)
    hook.start()
    first = hook._listener
    assert first is not None
    assert first.is_alive()

    hook.start()

    assert hook._listener is not first
    assert not first.is_alive(), (
        "the previous listener is still installed alongside the replacement: "
        "both would enqueue every key"
    )

    hook.stop()
    assert not hook.is_alive()


def test_failed_re_registration_retry_does_not_leave_two_hooks(tmp_path, monkeypatch):
    # Ruling A retries keyboard.start() when re_register() raises. If the
    # failure happened BEFORE the old listener was stopped -- stop() or join()
    # raising is exactly that case -- the retry must not add a second listener
    # on top of a live one.
    session, store = make_session(tmp_path)
    session.start()
    try:
        original = session._keyboard._listener
        assert original is not None
        assert original.is_alive()

        def mock_re_register():
            raise RuntimeError("re-registration failed before the old hook was stopped")

        monkeypatch.setattr(session._keyboard, "re_register", mock_re_register)
        session._flush_epoch(partial=False)

        assert session.is_running()
        assert session._keyboard.is_alive()
        assert not original.is_alive(), (
            "the old listener is still delivering events alongside the replacement"
        )
    finally:
        session.stop()


def test_collector_re_registers_on_regular_epoch_flush(tmp_path):
    session, store = make_session(tmp_path)
    session.start()
    try:
        assert session.re_registration_count() == 0
        assert session.re_registration_gaps_ms() == []

        # Regular flush (not partial)
        session._flush_epoch(partial=False)
        assert session.re_registration_count() == 1
        gaps = session.re_registration_gaps_ms()
        assert len(gaps) == 1
        assert gaps[0] >= 0.0

        # Second regular flush
        session._flush_epoch(partial=False)
        assert session.re_registration_count() == 2
        assert len(session.re_registration_gaps_ms()) == 2
    finally:
        session.stop()


def test_collector_does_not_re_register_on_partial_or_paused_flush(tmp_path):
    session, store = make_session(tmp_path)
    session.start()
    try:
        # Enqueue one event so partial flush is not completely empty
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        session._flush_epoch(partial=True)
        assert session.re_registration_count() == 0
        assert len(session.re_registration_gaps_ms()) == 0
    finally:
        session.stop()

    assert session.re_registration_count() == 0


def test_sequence_continuity_across_re_registration(tmp_path):
    session, store = make_session(tmp_path)
    session.start()
    try:
        # Enqueue key down before first epoch flush
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})

        row1 = session._flush_epoch(partial=False)
        assert row1 is not None
        assert row1.sensor_integrity_flag == 0
        assert session.re_registration_count() == 1

        # Enqueue key down after re-registration
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "b", "is_down": True})
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "b", "is_down": False})

        row2 = session._flush_epoch(partial=False)
        assert row2 is not None
        assert row2.sensor_integrity_flag == 0
        assert session.re_registration_count() == 2
    finally:
        session.stop()


def test_simulated_pause_race_aborts_re_registration(tmp_path):
    session, store = make_session(tmp_path)
    session.start()
    try:
        # 1. Calling stop() puts session in stopped state
        session.stop()
        assert not session._keyboard.is_alive()

        # If _re_register_keyboard is attempted after stop, it must no-op and not resurrect hook
        session._re_register_keyboard()
        assert session.re_registration_count() == 0
        assert not session._keyboard.is_alive()
    finally:
        session.stop()


def test_re_registration_is_not_even_attempted_while_stopped(tmp_path, monkeypatch):
    # Build Spec §07 requires that re-registration does not RUN while paused,
    # not merely that its effects are undone afterwards. The existing pause test
    # passed even with the entry guard deleted, because the second guard stopped
    # the hook after the fact -- so this asserts the call never happens at all.
    session, store = make_session(tmp_path)
    session.start()
    try:
        session.stop()

        attempts = []

        def spy_re_register():
            attempts.append(1)
            return 0.0

        monkeypatch.setattr(session._keyboard, "re_register", spy_re_register)
        session._re_register_keyboard()

        assert attempts == [], "re-registration was attempted while the session was stopped"
        assert session.re_registration_count() == 0
        assert not session._keyboard.is_alive()
    finally:
        session.stop()


def test_re_registration_aborts_and_cleans_up_if_stopped_concurrently(tmp_path, monkeypatch):
    session, store = make_session(tmp_path)
    session.start()
    try:
        # Simulate stop occurring during keyboard.re_register() execution:
        orig_re_register = session._keyboard.re_register

        def mock_re_register():
            # While in the middle of re_registering, stop event gets set
            session._stop_event.set()
            session._running = False
            return orig_re_register()

        monkeypatch.setattr(session._keyboard, "re_register", mock_re_register)

        session._re_register_keyboard()
        # Count must not increment because re-registration was aborted by stop
        assert session.re_registration_count() == 0
        # Hook must not be left running
        assert not session._keyboard.is_alive()
    finally:
        session.stop()


def test_re_registration_diagnostic_logging(tmp_path, monkeypatch):
    log_file = tmp_path / "test_agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_file)

    session, store = make_session(tmp_path)
    session.start()
    try:
        session._flush_epoch(partial=False)
        assert session.re_registration_count() == 1
        content = log_file.read_text(encoding="utf-8")
        assert "Keyboard hook re-registered (gap:" in content
    finally:
        session.stop()


def test_failed_re_registration_is_recorded_in_thread_errors(tmp_path, monkeypatch):
    session, store = make_session(tmp_path)
    session.start()
    try:
        def mock_broken_re_register():
            raise RuntimeError("Synthetic hook re-registration failure")

        def mock_broken_start():
            raise RuntimeError("Synthetic hook start failure")

        monkeypatch.setattr(session._keyboard, "re_register", mock_broken_re_register)
        monkeypatch.setattr(session._keyboard, "start", mock_broken_start)
        session._flush_epoch(partial=False)

        errors = session.thread_errors()
        assert len(errors) > 0
        assert any("keyboard re-registration error: RuntimeError: Synthetic hook" in err for err in errors)
    finally:
        session.stop()


def test_re_registration_retry_succeeds_continues_session(tmp_path, monkeypatch):
    session, store = make_session(tmp_path)
    session.start()
    try:
        call_count = {"re_register": 0}

        def mock_broken_re_register():
            call_count["re_register"] += 1
            raise RuntimeError("Temporary hook re-registration failure")

        monkeypatch.setattr(session._keyboard, "re_register", mock_broken_re_register)
        session._flush_epoch(partial=False)

        # Retry start() should have succeeded:
        assert session.is_running()
        assert session._keyboard.is_alive()
        assert call_count["re_register"] == 1
    finally:
        session.stop()


def test_re_registration_retry_fails_ends_session_and_flags_epoch(tmp_path, monkeypatch):
    session, store = make_session(tmp_path)
    store.start_local_session(session.session_id(), time.perf_counter() * 1000.0)
    session.start()
    try:
        def mock_broken_re_register():
            raise RuntimeError("Permanent hook re-registration failure")

        def mock_broken_start():
            raise RuntimeError("Permanent hook start failure")

        monkeypatch.setattr(session._keyboard, "re_register", mock_broken_re_register)
        monkeypatch.setattr(session._keyboard, "start", mock_broken_start)

        session._flush_epoch(partial=False)

        session.wait_for_shutdown(timeout=5)

        # After shutdown, no keyboard or mouse hook is alive
        assert not session.is_running()
        assert not session._keyboard.is_alive()
        assert not session._mouse.is_alive()

        # Thread errors contain the failure
        errors = session.thread_errors()
        assert any("keyboard hook failed to restart" in err or "Permanent hook" in err for err in errors)

        # Local session marked ended with reason
        sess = store.get_local_session(session.session_id())
        assert sess is not None
        assert sess["status"] == "ended"
        assert sess["ended_reason"] == "keyboard hook failed to restart"

        # Final partial epoch flagged with sensor_integrity_flag and reason
        import json
        cursor = store._conn.execute(
            "SELECT sensor_integrity_flag, integrity_reasons FROM epochs ORDER BY epoch_start_ms DESC"
        )
        rows = cursor.fetchall()
        assert len(rows) >= 1
        final_epoch = rows[0]
        assert final_epoch["sensor_integrity_flag"] == 1
        reasons = json.loads(final_epoch["integrity_reasons"])
        assert "keyboard hook failed to restart" in reasons
    finally:
        session.stop()


def test_re_registration_failure_with_concurrent_pause_or_end(tmp_path, monkeypatch):
    session, store = make_session(tmp_path)
    store.start_local_session(session.session_id(), time.perf_counter() * 1000.0)
    session.start()
    try:
        def mock_broken_re_register():
            # Simulate participant pressing Pause/End right as failure occurs
            session.stop()
            raise RuntimeError("Failure during stop race")

        monkeypatch.setattr(session._keyboard, "re_register", mock_broken_re_register)
        session._flush_epoch(partial=False)

        session.wait_for_shutdown(timeout=5)
        assert not session.is_running()
        assert not session._keyboard.is_alive()
        assert not session._mouse.is_alive()
    finally:
        session.stop()

