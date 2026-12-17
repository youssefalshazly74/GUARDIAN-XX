"""Project tests: per-epoch integrity facts (security remediation 2026-10-21, owner decision O-1; finding N9, Policy P09
"flag injected (synthetic) input for each minute ... Every stored record SHALL include a hash of the settings used ...
records where the two [clocks] disagree SHALL be flagged"; P15 pause time).

Synthetic events through a real CollectorSession and a real buffer in pytest's temporary folder, under a scripted clock;
the protected-context monitor is a fake (no real foreground window is ever inspected). Expected values are written from
the rules: drift = wall duration - monotonic duration; flag when |drift| > 500 ms; NULL means not measured.
"""

import json
import sqlite3

import pytest

import agent.src.collector as collector_module
import agent.src.hooks.event_queue as event_queue_module
from agent.src import measurement_settings
from agent.src.buffer.sqlite_store import INTEGRITY_COLUMN_NAMES, SqliteEpochStore
from agent.src.collector import CollectorSession


class _Clock:
    def __init__(self):
        self.mono_s, self.wall_s = 1000.0, 1_700_000_000.0

    def perf_counter(self):
        return self.mono_s

    def time(self):
        return self.wall_s

    def advance(self, seconds, wall_extra=0.0):
        self.mono_s += seconds
        self.wall_s += seconds + wall_extra

    def __getattr__(self, name):                 # sleep() etc. from the real module
        import time
        return getattr(time, name)


class _FakeMonitor:
    def __init__(self, set_paused, paused_ms=0.0):
        self.set_paused, self.paused_ms, self.started, self.stopped, self.pruned = set_paused, paused_ms, 0, 0, []

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def is_paused(self):
        return False

    def paused_ms_between(self, start_ms, end_ms):
        return self.paused_ms

    def prune(self, before_ms):
        self.pruned.append(before_ms)


@pytest.fixture
def scripted(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(collector_module, "time", clock)
    monkeypatch.setattr(event_queue_module, "time", clock)
    monkeypatch.setattr(collector_module, "sample_foreground", lambda own_pids: {"app_category": "browser",
                                                                                  "ram_pct": 1.0})
    monkeypatch.setattr(collector_module, "get_own_pids", lambda: frozenset())
    return clock


def _session(store, monitor_paused_ms=None):
    factory = None if monitor_paused_ms is None else (lambda set_paused: _FakeMonitor(set_paused, monitor_paused_ms))
    return CollectorSession(store=store, session_id="S-N9", epoch_length_s=60, sample_interval_s=3600,
                            double_click_ms=500, screen_w=1920, screen_h=1080,
                            protected_context_factory=factory)


def _rows(db):
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute("SELECT * FROM epochs ORDER BY rowid")]
    finally:
        con.close()


def _one_epoch(session, clock, injected=0, wall_extra=0.0):
    for i in range(3):
        clock.advance(0.2)
        payload = {"key": f"letter#{i}", "is_down": True}
        if i < injected:
            payload["injected"] = True
        session._queue.stamp_and_enqueue("key", payload)
        clock.advance(0.1)
        session._queue.stamp_and_enqueue("key", {"key": f"letter#{i}", "is_down": False})
    clock.advance(10.0, wall_extra=wall_extra)
    session._flush_epoch(False)


def test_every_fact_is_stored_on_the_epoch_and_the_settings_json_can_be_read_back(tmp_path, scripted):
    db = tmp_path / "epochs.sqlite"
    store = SqliteEpochStore(db)
    session = _session(store, monitor_paused_ms=250.0)
    try:
        session.start()
        _one_epoch(session, scripted, injected=2, wall_extra=0.0)
        _one_epoch(session, scripted, injected=0, wall_extra=2.0)        # the wall clock jumps 2 s forward
        session.stop()
        rows = _rows(db)
        assert rows[0]["injected_event_count"] == 2 and rows[1]["injected_event_count"] == 0
        assert abs(rows[0]["clock_drift_ms"]) < 0.01 and rows[0]["clock_flag"] == 0     # float resolution of ~1.7e12 ms
        assert rows[1]["clock_drift_ms"] == pytest.approx(2000.0) and rows[1]["clock_flag"] == 1
        assert rows[0]["protected_pause_ms"] == 250.0
        h = rows[0]["settings_hash"]
        assert len(h) == 64 and rows[1]["settings_hash"] == h
        stored = json.loads(store.get_measurement_settings(h))
        assert stored["epoch_length_s"] == 60 and stored["clock_drift_tolerance_ms"] == 500.0
        assert measurement_settings.settings_hash(stored)[0] == h      # the stored JSON reproduces the hash
        assert rows[0]["sensor_integrity_flag"] == 0                   # Q7: the facts do not raise the sensor flag
    finally:
        session.quiesce()
        store.close()


def test_training_eligibility_follows_the_rule_and_a_fact_that_was_not_measured_is_excluded(tmp_path, scripted):
    db = tmp_path / "epochs.sqlite"
    store = SqliteEpochStore(db)
    measured, unmeasured = _session(store, monitor_paused_ms=0.0), None
    try:
        measured.start()
        _one_epoch(measured, scripted, injected=0)                    # clean -> 1
        _one_epoch(measured, scripted, injected=1)                    # injected -> 0
        measured.stop()
        unmeasured = _session(store)                                  # no monitor -> pause not measured -> 0 (Q8)
        unmeasured.start()
        _one_epoch(unmeasured, scripted)
        unmeasured.stop()
        con = sqlite3.connect(str(db))
        got = [r[0] for r in con.execute("SELECT training_eligible FROM epochs_integrity_readable ORDER BY buffer_seq")]
        con.close()
        assert got == [1, 0, 0]                                       # Q8 (2026-10-22): unknown is excluded, not NULL
    finally:
        measured.quiesce()
        if unmeasured is not None:
            unmeasured.quiesce()
        store.close()


def test_the_monitor_starts_and_stops_with_the_session_and_its_intervals_are_pruned(tmp_path, scripted):
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    session = _session(store, monitor_paused_ms=0.0)
    try:
        session.start()
        _one_epoch(session, scripted)
        session.stop()
        assert session._monitor.started == 1 and session._monitor.stopped >= 1 and session._monitor.pruned
    finally:
        session.quiesce()
        store.close()


def test_a_quarantined_row_carries_the_facts_too(tmp_path, scripted, monkeypatch):
    monkeypatch.setattr(collector_module, "validate_epoch_row", lambda row: ["typing_wpm out of bounds (forced)"])
    db = tmp_path / "epochs.sqlite"
    store = SqliteEpochStore(db)
    session = _session(store, monitor_paused_ms=0.0)
    try:
        session.start()
        _one_epoch(session, scripted, injected=1)
        session.stop()
        con = sqlite3.connect(str(db))
        row = con.execute("SELECT injected_event_count, settings_hash FROM rejected_epochs").fetchone()
        con.close()
        assert row[0] == 1 and len(row[1]) == 64
    finally:
        session.quiesce()
        store.close()


def test_a_buffer_left_at_version_zero_by_a_failed_migration_still_collects(tmp_path, scripted, monkeypatch):
    from agent.tests.test_buffer_migration import build_rc2_buffer

    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)

    def boom(self, conn):
        raise RuntimeError("simulated migration failure")

    monkeypatch.setattr(SqliteEpochStore, "_round_existing_rows", boom)
    store = SqliteEpochStore(db)
    session = _session(store, monitor_paused_ms=0.0)
    try:
        assert store.schema_status["result"] == "failed" and not store._has_integrity_columns
        session.start()
        _one_epoch(session, scripted)
        session.stop()
        con = sqlite3.connect(str(db))
        cols = {r[1] for r in con.execute("PRAGMA table_info(epochs)")}
        n = con.execute("SELECT COUNT(*) FROM epochs").fetchone()[0]
        con.close()
        assert not set(INTEGRITY_COLUMN_NAMES) & cols                  # the version-0 buffer was not altered
        assert n == 6 + 1                                              # and the new epoch was still written
    finally:
        session.quiesce()
        store.close()


def test_drift_is_not_measured_without_an_observed_wall_start():
    assert measurement_settings.clock_drift_ms(0.0, 60_000.0, None, 1.0) is None
    assert measurement_settings.clock_flag(None) is None
    assert measurement_settings.clock_flag(500.0) == 0 and measurement_settings.clock_flag(500.1) == 1
    assert measurement_settings.clock_flag(-501.0) == 1


def test_one_changed_bound_in_the_feature_spec_changes_the_hash(tmp_path, monkeypatch):
    from agent.src import config

    base = dict(epoch_length_s=60, sample_interval_s=5, double_click_ms=500, max_key_hold_ms=60000.0,
                screen_w=1920, screen_h=1080, wheel_scroll_lines=3)
    h1 = measurement_settings.settings_hash(measurement_settings.build_settings(**base))[0]
    copy = tmp_path / "feature_spec.yaml"
    copy.write_bytes(config.FEATURE_SPEC_PATH.read_bytes().replace(b"max: 220", b"max: 221", 1))
    monkeypatch.setattr(config, "FEATURE_SPEC_PATH", copy)
    h2 = measurement_settings.settings_hash(measurement_settings.build_settings(**base))[0]
    assert h1 != h2
    assert measurement_settings.settings_hash(measurement_settings.build_settings(**{**base, "wheel_scroll_lines": 4}))[0] != h2


def test_main_gives_every_session_the_real_protected_context_monitor_unstarted():
    import inspect

    import agent.src.main as main_mod
    from agent.src.platform.protected_context import ProtectedContextMonitor, Win32Inspector

    flips = []
    monitor = main_mod._protected_context_monitor(flips.append)      # constructed only; never started here
    assert isinstance(monitor, ProtectedContextMonitor) and isinstance(monitor._inspector, Win32Inspector)
    assert flips == []
    src = inspect.getsource(main_mod.run)
    assert "protected_context_factory=_protected_context_monitor" in src


def test_a_buffer_that_carries_the_older_null_definition_of_the_view_converges_on_open(tmp_path):
    """Q8: CREATE VIEW IF NOT EXISTS would keep the 2026-10-21 definition (NULL = unknown). Opening must replace it."""
    db = tmp_path / "epochs.sqlite"
    SqliteEpochStore(db).close()
    con = sqlite3.connect(str(db))
    old_sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'epochs_integrity_readable'").fetchone()[0]
    con.execute("DROP VIEW epochs_integrity_readable")
    con.execute(old_sql.replace("OR e.settings_hash IS NULL THEN 0", "OR e.settings_hash IS NULL THEN NULL"))
    con.commit()
    assert "THEN NULL" in con.execute("SELECT sql FROM sqlite_master WHERE name = 'epochs_integrity_readable'").fetchone()[0]
    con.close()
    SqliteEpochStore(db).close()
    con = sqlite3.connect(str(db))
    sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'epochs_integrity_readable'").fetchone()[0]
    con.close()
    assert "THEN NULL" not in sql and "OR e.settings_hash IS NULL THEN 0" in sql
