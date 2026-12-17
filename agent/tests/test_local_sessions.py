"""Tests for local_sessions, client_state, and TrayApp lifecycle (Decisions 1, 11, 19)."""

from pathlib import Path
import sqlite3
import time

import pytest

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.collector import CollectorSession
from agent.src.ui.tray import TrayApp, make_icon_image
from agent.tests.conftest import mark_enrolled

SCREEN_W, SCREEN_H = 2880, 1800


def make_store_and_session(tmp_path):
    db_path = Path(tmp_path) / "test_epochs.sqlite"
    store = SqliteEpochStore(db_path)
    session = CollectorSession(
        store=store,
        session_id="INIT-SESSION",
        epoch_length_s=60,
        sample_interval_s=1,
        double_click_ms=500,
        screen_w=SCREEN_W,
        screen_h=SCREEN_H,
    )
    return store, session


def test_local_sessions_table_created_lazily_at_start_session(tmp_path):
    db_path = Path(tmp_path) / "test_lazy.sqlite"
    store = SqliteEpochStore(db_path)
    try:
        # Assert local_sessions table does NOT exist initially (Decision 11)
        raw_conn = sqlite3.connect(str(db_path))
        tables = [
            row[0]
            for row in raw_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        raw_conn.close()
        assert "local_sessions" not in tables
        assert "sessions" not in tables

        # Start a local session
        now_ms = time.perf_counter() * 1000.0
        store.start_local_session("SESS-001", now_ms, device_id="DEV-HASH-123")

        # Now local_sessions must exist
        row = store.get_local_session("SESS-001")
        assert row is not None
        assert row["session_id"] == "SESS-001"
        assert row["started_at_ms"] == pytest.approx(now_ms, rel=1e-3)
        assert row["status"] == "active"
        assert row["device_id"] == "DEV-HASH-123"
        assert row["ended_at_ms"] is None

        # Active session query
        active = store.get_active_local_session()
        assert active is not None
        assert active["session_id"] == "SESS-001"

        # End the session
        end_ms = now_ms + 5000.0
        store.end_local_session("SESS-001", end_ms)

        row_ended = store.get_local_session("SESS-001")
        assert row_ended["status"] == "ended"
        assert row_ended["ended_at_ms"] == pytest.approx(end_ms, rel=1e-3)
        assert store.get_active_local_session() is None
    finally:
        store.close()


def test_client_state_storage_and_enrollment_check(tmp_path):
    store, _ = make_store_and_session(tmp_path)
    try:
        assert not store.is_enrolled()
        assert store.get_client_state("enrollment") is None
        assert store.get_client_state("nonexistent", default="fallback") == "fallback"

        # Set enrollment state (Decision 1)
        mark_enrolled(store)
        assert store.is_enrolled()
        assert store.get_client_state("enrollment") == "dev-stub"

        # Set another state variable
        store.set_client_state("autostart", "1")
        assert store.get_client_state("autostart") == "1"
    finally:
        store.close()


def test_tray_lifecycle_start_pause_resume_end(tmp_path):
    store, session = make_store_and_session(tmp_path)
    try:
        mark_enrolled(store)
        tray = TrayApp(session=session, store=store, device_id="DEV-123")
        assert not tray.is_session_active()
        assert not session.is_running()

        # 1. Start Session
        tray._start()
        assert tray.is_session_active()
        assert session.is_running()
        active_sess = store.get_active_local_session()
        assert active_sess is not None
        session_id = active_sess["session_id"]
        assert session_id == session.session_id()

        # 2. Pause (stops collector, session remains active)
        tray._pause()
        assert tray.is_session_active()
        assert not session.is_running()

        # 3. Resume (starts collector, session remains active)
        tray._resume()
        assert tray.is_session_active()
        assert session.is_running()

        # 4. End Session (stops collector, marks local_sessions ended)
        tray._end_session()
        assert not tray.is_session_active()
        assert not session.is_running()
        ended_sess = store.get_local_session(session_id)
        assert ended_sess["status"] == "ended"
        assert ended_sess["ended_at_ms"] is not None
        assert store.get_active_local_session() is None
    finally:
        session.stop()
        store.close()


def test_tray_app_recovers_active_session_on_launch(tmp_path):
    store, session = make_store_and_session(tmp_path)
    try:
        # Pre-seed active session
        store.start_local_session("RECOVER-SESS", 1000.0, "DEV-ABC")

        tray = TrayApp(session=session, store=store, device_id="DEV-ABC")
        assert tray.is_session_active()
        assert session.session_id() == "RECOVER-SESS"
    finally:
        store.close()


# Stage 4.5 ledger (2026-10-14): these two tests pinned the interim tray icon (the 64 px procedural shield
# with a state-coloured core). The confirmed UXD-2 glyphs (r6.8) show the state by SHAPE at the size they are
# drawn, so each test keeps its guarantee against the confirmed files instead (test_stage45_screens.py
# reproduces every glyph pixel for pixel).
def test_tray_icon_images_generated_for_all_states():
    for size in (16, 20, 24, 32):
        for state in ("running", "paused", "stopped", True, False):   # booleans: backwards compatibility
            assert make_icon_image(state, size).size == (size, size)
    assert make_icon_image("running").size == (16, 16)                 # 100 % default


def test_tray_icon_uses_the_brand_mark_not_a_placeholder():
    from pathlib import Path as _P

    if not (_P(__file__).resolve().parents[2] / ".claude" / "phase4" / "artifacts" / "4.5" / "artwork_candidates" / "v3" / "tray_measuring_32.png").exists():
        pytest.skip("the confirmed UXD-2 artwork folder is not on this machine")
    # Directive Phase 2 step 1: the GuardianX mark on the tray icon, not a placeholder. Since Stage 4.5 the
    # tray glyph is the confirmed shield (UXD-2 r6.8): every state has the confirmed shield's silhouette, and
    # the states still differ (PROJECT_CONTEXT §5: the icon shows honestly whether it is running).
    from pathlib import Path

    from PIL import Image, ImageChops

    confirmed = (Path(__file__).resolve().parents[2] / ".claude" / "phase4" / "artifacts" / "4.5"
                 / "artwork_candidates" / "v3" / "tray_measuring_32.png")

    def silhouette(img):
        return img.convert("RGBA").split()[-1].point(lambda a: 255 if a > 40 else 0)

    reference = silhouette(Image.open(confirmed))
    for state in ("running", "paused", "stopped"):
        diff = ImageChops.difference(silhouette(make_icon_image(state, 32)), reference)
        assert diff.getbbox() is None, f"the tray icon for {state!r} is not the GuardianX shield"
    running, paused, stopped = (make_icon_image(s, 32).tobytes() for s in ("running", "paused", "stopped"))
    assert running != paused
    assert paused != stopped
    assert running != stopped
