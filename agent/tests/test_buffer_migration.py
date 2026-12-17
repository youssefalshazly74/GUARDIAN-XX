"""The readable views and the schema 0 -> 1 migration of the local buffer (RC3, 2026-10-19).

What must hold: every session, epoch, id, rowid, flag, status and timestamp of an rc.2 buffer survives the
migration unchanged; only the measured values are rounded (precision.POLICY); a verified backup exists; an
interrupted or failed migration leaves the buffer exactly as it was; the Phase 8 session verifier gives the same
answer on the migrated copy of the real evidence database as on the unmigrated one.

The rc.2 buffer is built here from a FROZEN copy of the rc.2 schema, not from the module under test, so a later
change to SCHEMA cannot silently make these fixtures agree with themselves.
"""

import datetime
import hashlib
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from agent.src.buffer import sqlite_store
from agent.src.buffer.precision import POLICY, round_half_up
from agent.src.buffer.sqlite_store import BUFFER_SCHEMA_VERSION, SqliteEpochStore
from agent.tests.test_buffer_precision import make_row

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".claude" / "phase8" / "evidence" / "post_run_db_copy_20261018"
RUN_REPORT = ROOT / ".claude" / "phase8" / "runs" / "p8-20261018T192546Z-18fc9281.PASS" / "report.json"

# The rc.2 epochs/rejected/client_state schema, frozen (agent/src/buffer/sqlite_store.py as built into 0.3.0-rc.2).
RC2_SCHEMA = """
CREATE TABLE IF NOT EXISTS epochs (
    batch_id            TEXT PRIMARY KEY,
    session_id          TEXT NOT NULL,
    epoch_start_ms      REAL NOT NULL,
    epoch_end_ms        REAL NOT NULL,
    epoch_start_wall_ms REAL,
    epoch_end_wall_ms   REAL,
    click_rate_single   REAL NOT NULL CHECK (click_rate_single >= 0),
    click_rate_double   REAL NOT NULL CHECK (click_rate_double >= 0),
    scroll_px_s         REAL NOT NULL CHECK (scroll_px_s >= 0),
    typing_wpm          REAL NOT NULL CHECK (typing_wpm BETWEEN 0 AND 220),
    typing_error_rate   REAL NOT NULL CHECK (typing_error_rate BETWEEN 0 AND 1),
    active_time_s       REAL NOT NULL CHECK (active_time_s >= 0),
    ram_pct             REAL          CHECK (ram_pct BETWEEN 0 AND 100),
    app_category        TEXT NOT NULL,
    app_state           TEXT NOT NULL CHECK (app_state IN ('active','idle')),
    keyboard_latency_ms REAL          CHECK (keyboard_latency_ms >= 0),
    mouse_idle_s        REAL NOT NULL CHECK (mouse_idle_s >= 0),
    heatmap_grid        TEXT NOT NULL,
    sensor_integrity_flag INTEGER NOT NULL DEFAULT 0,
    integrity_reasons   TEXT NOT NULL DEFAULT '[]',
    sent                INTEGER NOT NULL DEFAULT 0,
    dropped_reason      TEXT
);
CREATE INDEX IF NOT EXISTS idx_epochs_unsent ON epochs(sent, epoch_start_ms);
CREATE TABLE IF NOT EXISTS rejected_epochs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     TEXT NOT NULL,
    epoch_start_ms REAL NOT NULL,
    epoch_start_wall_ms REAL,
    epoch_end_wall_ms   REAL,
    reasons        TEXT NOT NULL,
    row_json       TEXT NOT NULL,
    rejected_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS client_state (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""
RC2_LOCAL_SESSIONS = """
CREATE TABLE IF NOT EXISTS local_sessions (
    session_id      TEXT PRIMARY KEY,
    started_at_ms   REAL NOT NULL,
    ended_at_ms     REAL,
    status          TEXT NOT NULL CHECK (status IN ('active', 'ended')),
    device_id       TEXT,
    ended_reason    TEXT
);
"""

# (raw value as the rc.2 agent stored it, its two-decimal form) - the owner's examples first
TAILS = dict(scroll_px_s=55.38461538461539, typing_wpm=137.12345, typing_error_rate=0.00666666666666667,
             active_time_s=52.0, ram_pct=0.8473357483, keyboard_latency_ms=0.3682678, mouse_idle_s=60.0128414)


def build_rc2_buffer(path, local_sessions=True, epochs=6):
    """A buffer exactly as the rc.2 agent left it: version 0, long float tails, WAL mode, no views."""
    con = sqlite3.connect(str(path))
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(RC2_SCHEMA)
    for i in range(epochs):
        wall = 1_700_000_000_000.0 + i * 60_030.123456 if i != 3 else None        # one legacy row, never placed in time
        con.execute(
            "INSERT INTO epochs (batch_id, session_id, epoch_start_ms, epoch_end_ms, epoch_start_wall_ms, epoch_end_wall_ms,"
            " click_rate_single, click_rate_double, scroll_px_s, typing_wpm, typing_error_rate, active_time_s, ram_pct,"
            " app_category, app_state, keyboard_latency_ms, mouse_idle_s, heatmap_grid, sensor_integrity_flag,"
            " integrity_reasons, sent, dropped_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"B{i}", "S-A" if i < 4 else "S-B", 5_000_000.0 + i * 60_030.123456789, 5_060_030.123456789 + i * 60_030.123456789,
             wall, None if wall is None else wall + 60_030.123456,
             float(i), float(i // 2), TAILS["scroll_px_s"] * i, TAILS["typing_wpm"] - i, TAILS["typing_error_rate"] / (i + 1),
             TAILS["active_time_s"] - i + 0.0049, None if i == 2 else TAILS["ram_pct"] + i,
             "browser", "active" if i % 2 == 0 else "idle", None if i == 1 else TAILS["keyboard_latency_ms"] + i * 0.001,
             TAILS["mouse_idle_s"], json.dumps({"3": 2, "44": 1}), 1 if i == 4 else 0,
             json.dumps(["gap"]) if i == 4 else "[]", 1 if i == 0 else 0, "server said no" if i == 5 else None))
    con.execute("INSERT INTO rejected_epochs (session_id, epoch_start_ms, epoch_start_wall_ms, epoch_end_wall_ms, reasons, row_json)"
                " VALUES ('S-A', 1.5, 1700000000000.5, 1700000060000.5, '[\"typing_wpm=220.004 exceeds\"]', '{\"typing_wpm\": 220.004}')")
    con.execute("INSERT INTO client_state (key, value) VALUES ('enrollment', 'dev-stub')")
    if local_sessions:
        con.executescript(RC2_LOCAL_SESSIONS)
        con.execute("INSERT INTO local_sessions VALUES ('S-A', 1700000000000.5, 1700000240000.75, 'ended', 'dev', 'user')")
        con.execute("INSERT INTO local_sessions VALUES ('S-B', 1700000300000.25, NULL, 'active', 'dev', NULL)")
        con.execute("INSERT INTO local_sessions VALUES ('S-OLD', 5000.0, 9000.0, 'ended', NULL, NULL)")     # pre-D12: perf_counter
    con.commit()
    con.close()


def digest(path_or_conn):
    """Independent row-for-row digest: every table, rowid order, rowid included, repr of each value."""
    own = isinstance(path_or_conn, (str, Path))
    con = sqlite3.connect(str(path_or_conn)) if own else path_or_conn
    try:
        h = hashlib.sha256()
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("epochs", "rejected_epochs", "client_state", "local_sessions"):
            if table in names:
                h.update(table.encode())
                for row in con.execute(f"SELECT rowid, * FROM {table} ORDER BY rowid"):
                    h.update(repr(tuple(row)).encode())
        return h.hexdigest()
    finally:
        if own:
            con.close()


def backups(path):
    return sorted(Path(path).parent.glob(Path(path).name + ".pre-v1-backup-*.sqlite"))


def objects(path, kind):
    con = sqlite3.connect(str(path))
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type=?", (kind,))}
    finally:
        con.close()


def user_version(path):
    con = sqlite3.connect(str(path))
    try:
        return con.execute("PRAGMA user_version").fetchone()[0]
    finally:
        con.close()


def epoch_columns(path):
    con = sqlite3.connect(str(path))
    try:
        cur = con.execute("SELECT rowid, * FROM epochs ORDER BY rowid")
        return [d[0] for d in cur.description], [tuple(r) for r in cur.fetchall()]
    finally:
        con.close()


# ----------------------------------------------------------------------------- a fresh buffer


def test_a_fresh_buffer_is_created_at_the_current_version_with_its_views_and_no_backup(tmp_path):
    db = tmp_path / "fresh.sqlite"
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "created" and store.schema_status["backup"] is None
    finally:
        store.close()
    assert user_version(db) == BUFFER_SCHEMA_VERSION == 1
    assert {"epochs_readable", "rejected_epochs_readable"} <= objects(db, "view")
    assert "local_sessions_readable" not in objects(db, "view") and "local_sessions" not in objects(db, "table")
    assert backups(db) == []


def test_reopening_a_current_buffer_changes_nothing_and_writes_no_backup(tmp_path):
    db = tmp_path / "b.sqlite"
    SqliteEpochStore(db).close()
    before = digest(db)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "current"
    finally:
        store.close()
    assert digest(db) == before and backups(db) == []


# ----------------------------------------------------------------------------- the readable views


def insert_two_epochs(store):
    store.insert_epoch(make_row(epoch_start_ms=5_000_000.0, epoch_end_ms=5_060_030.0, typing_error_rate=0.0067,
                                scroll_px_s=12.3456, click_rate_single=3.0, click_rate_double=1.0),
                       "S1", epoch_start_wall_ms=1_700_000_000_000.0, epoch_end_wall_ms=1_700_000_060_030.0)
    store.insert_epoch(make_row(epoch_start_ms=5_060_030.0, epoch_end_ms=5_120_060.0),
                       "S1", epoch_start_wall_ms=1_700_000_060_123.4, epoch_end_wall_ms=1_700_000_120_999.9)
    store.insert_epoch(make_row(epoch_start_ms=1.0, epoch_end_ms=2.0), "S2")          # never placed in wall time


def test_the_epoch_view_shows_utc_dates_durations_and_two_decimals_in_a_plain_connection(tmp_path):
    db = tmp_path / "v.sqlite"
    store = SqliteEpochStore(db)
    try:
        insert_two_epochs(store)
        first = store._conn.execute("SELECT batch_id FROM epochs ORDER BY rowid LIMIT 1").fetchone()[0]
        store.mark_sent(first)
    finally:
        store.close()
    con = sqlite3.connect(str(db))                 # a plain connection: no custom functions, as in any DB viewer
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM epochs_readable ORDER BY buffer_seq").fetchall()
    finally:
        con.close()
    a, b, c = rows
    # 1_700_000_000 s since 1970 is 2023-11-14 22:13:20 UTC
    assert a["epoch_start_utc"] == "2023-11-14T22:13:20.000Z" and a["epoch_end_utc"] == "2023-11-14T22:14:20.030Z"
    assert b["epoch_start_utc"] == "2023-11-14T22:14:20.123Z"             # .4 ms rounds to the nearest ms
    assert b["epoch_end_utc"] == "2023-11-14T22:15:21.000Z"               # .999.9 ms rolls the second over
    assert a["wall_duration_s"] == 60.03 and a["epoch_duration_s"] == 60.03
    assert a["session_offset_s"] == 0.0 and b["session_offset_s"] == 60.03   # monotonic seconds from the session's first epoch
    assert a["clicks_single"] == 3 and a["clicks_double"] == 1 and isinstance(a["clicks_single"], int)
    assert a["scroll_px_s"] == 12.35 and a["typing_error_pct"] == 0.67
    assert (a["upload_state"], b["upload_state"]) == ("sent", "pending")
    # a row whose wall clock was never observed shows NULL dates, not an invented one
    assert c["epoch_start_utc"] is None and c["epoch_end_utc"] is None and c["wall_duration_s"] is None


def test_the_view_never_presents_a_monotonic_value_as_a_date(tmp_path):
    db = tmp_path / "v.sqlite"
    store = SqliteEpochStore(db)
    try:
        insert_two_epochs(store)
    finally:
        store.close()
    con = sqlite3.connect(str(db))
    try:
        columns = [d[0] for d in con.execute("SELECT * FROM epochs_readable").description]
        assert "epoch_start_ms" not in columns and "epoch_end_ms" not in columns
        dates = [r[0] for r in con.execute("SELECT epoch_start_utc FROM epochs_readable WHERE epoch_start_utc IS NOT NULL")]
        assert all(d.startswith("2023-") for d in dates)
    finally:
        con.close()


def test_the_rejected_view_gives_a_utc_text_time(tmp_path):
    db = tmp_path / "v.sqlite"
    store = SqliteEpochStore(db)
    try:
        store.insert_rejected(make_row(typing_wpm=220.004), "S1", ["typing_wpm=220.004 exceeds 220"],
                              epoch_start_wall_ms=1_700_000_000_000.0, epoch_end_wall_ms=1_700_000_060_000.0)
    finally:
        store.close()
    con = sqlite3.connect(str(db))
    try:
        row = con.execute("SELECT rejected_at_utc, epoch_start_utc, reasons, row_json FROM rejected_epochs_readable").fetchone()
    finally:
        con.close()
    assert len(row[0]) == 20 and row[0].endswith("Z") and row[1] == "2023-11-14T22:13:20.000Z"
    assert "220.004" in row[2] and "220.004" in row[3]           # the evidence is quoted raw, never rounded


def test_the_sessions_view_appears_with_the_table_and_labels_the_time_basis(tmp_path):
    db = tmp_path / "v.sqlite"
    store = SqliteEpochStore(db)
    try:
        assert "local_sessions_readable" not in objects(db, "view")        # Decision 11: nothing until a session starts
        store.start_local_session("S1", 1_700_000_000_000.0, "dev")
        store.end_local_session("S1", 1_700_000_090_500.0, "user")
        store.start_local_session("S-OLD", 5000.0)
        store.end_local_session("S-OLD", 9000.0)
    finally:
        store.close()
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    try:
        rows = {r["session_id"]: r for r in con.execute("SELECT * FROM local_sessions_readable")}
    finally:
        con.close()
    assert rows["S1"]["started_utc"] == "2023-11-14T22:13:20.000Z" and rows["S1"]["ended_utc"] == "2023-11-14T22:14:50.500Z"
    assert rows["S1"]["duration_s"] == 90.5 and rows["S1"]["time_basis"] == "wall_clock"
    # a session written before decision D12 holds perf_counter time: no date, labelled
    assert rows["S-OLD"]["started_utc"] is None and rows["S-OLD"]["duration_s"] is None
    assert rows["S-OLD"]["time_basis"] == "legacy_monotonic_pre_D12"


# ----------------------------------------------------------------------------- the migration


def test_migration_preserves_every_row_and_only_rounds_the_policy_columns(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    cols0, rows0 = epoch_columns(db)
    assert user_version(db) == 0 and objects(db, "view") == set()

    store = SqliteEpochStore(db)
    try:
        status = store.schema_status
    finally:
        store.close()
    assert status["result"] == "migrated" and status["from"] == 0 and status["to"] == 1 and status["error"] is None
    assert user_version(db) == 1 and {"epochs_readable", "rejected_epochs_readable", "local_sessions_readable"} <= objects(db, "view")

    cols1, rows1 = epoch_columns(db)
    # N9 (2026-10-21, O-1): after a successful migration the five nullable integrity columns follow the original
    # columns, and they are NULL in every pre-existing row (not measured; never back-filled).
    from agent.src.buffer.sqlite_store import INTEGRITY_COLUMN_NAMES
    assert cols1 == cols0 + list(INTEGRITY_COLUMN_NAMES) and len(rows1) == len(rows0) == 6
    assert all(v is None for row in rows1 for v in row[len(cols0):])
    for old, new in zip(rows0, rows1):
        for name, a, b in zip(cols0, old, new):
            if name in POLICY:
                assert b == round_half_up(a, POLICY[name]), (name, a, b)
            else:
                assert a == b and type(a) is type(b), (name, a, b)         # rowid, ids, timestamps, flags, JSON, counts
    got = {n: v for n, v in zip(cols1, rows1[0])}
    assert got["ram_pct"] == 0.85 and got["mouse_idle_s"] == 60.01 and got["typing_wpm"] == 137.12
    assert got["keyboard_latency_ms"] == 0.37 and got["typing_error_rate"] == 0.0067
    # rows the migration must not touch at all
    con = sqlite3.connect(str(db))
    try:
        assert con.execute("SELECT row_json FROM rejected_epochs").fetchone()[0] == '{"typing_wpm": 220.004}'
        assert con.execute("SELECT COUNT(*) FROM client_state").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM local_sessions").fetchone()[0] == 3
        assert con.execute("SELECT status, ended_at_ms FROM local_sessions WHERE session_id='S-B'").fetchone() == ("active", None)
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        con.close()


def test_the_migration_keeps_the_nullable_columns_null_and_the_legacy_row_unplaced(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    SqliteEpochStore(db).close()
    con = sqlite3.connect(str(db))
    try:
        assert con.execute("SELECT ram_pct FROM epochs WHERE batch_id='B2'").fetchone()[0] is None
        assert con.execute("SELECT keyboard_latency_ms FROM epochs WHERE batch_id='B1'").fetchone()[0] is None
        assert con.execute("SELECT epoch_start_wall_ms, epoch_end_wall_ms FROM epochs WHERE batch_id='B3'").fetchone() == (None, None)
    finally:
        con.close()


def test_the_backup_is_a_verified_restorable_copy_of_the_pre_migration_buffer(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    store = SqliteEpochStore(db)
    try:
        backup = Path(store.schema_status["backup"])
    finally:
        store.close()
    assert backups(db) == [backup] and backup.name.startswith("epochs.sqlite.pre-v1-backup-") and backup.suffix == ".sqlite"
    assert user_version(backup) == 0 and digest(backup) == before            # row for row what rc.2 left
    assert digest(db) != before                                              # and the migrated buffer really changed
    con = sqlite3.connect(str(backup))
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "delete"   # one self-contained file
    finally:
        con.close()
    # restore procedure from the docstring: replace the buffer with the backup; the agent opens it and migrates it again
    for sidecar in ("-wal", "-shm"):
        Path(str(db) + sidecar).unlink(missing_ok=True)
    shutil.copyfile(backup, db)
    assert digest(db) == before and user_version(db) == 0


def test_a_second_open_after_migration_is_a_no_op(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    SqliteEpochStore(db).close()
    after_first = digest(db)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "current"
    finally:
        store.close()
    assert digest(db) == after_first and len(backups(db)) == 1


def test_a_buffer_without_local_sessions_gets_the_session_view_only_when_the_table_appears(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db, local_sessions=False)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "migrated"
        assert "local_sessions_readable" not in objects(db, "view") and "local_sessions" not in objects(db, "table")
        store.start_local_session("S1", 1_700_000_000_000.0)
    finally:
        store.close()
    assert "local_sessions_readable" in objects(db, "view")


def test_a_buffer_from_a_newer_agent_is_left_alone(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    con = sqlite3.connect(str(db))
    con.execute("PRAGMA user_version = 7")
    con.commit()
    con.close()
    before = digest(db)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "newer"
    finally:
        store.close()
    assert digest(db) == before and user_version(db) == 7 and backups(db) == [] and objects(db, "view") == set()


def test_a_buffer_that_fails_its_integrity_check_is_neither_migrated_nor_copied(tmp_path, monkeypatch):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    monkeypatch.setattr(SqliteEpochStore, "_integrity_ok", staticmethod(lambda conn: False))
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "skipped:integrity"
        store.insert_epoch(make_row(mouse_idle_s=60.0128414), "S-NEW")       # collection carries on
    finally:
        store.close()
    assert user_version(db) == 0 and backups(db) == [] and objects(db, "view") == set()
    assert digest(db) != before                                              # only because of the new row
    assert epoch_columns(db)[1][-1][epoch_columns(db)[0].index("mouse_idle_s")] == 60.01


# ----------------------------------------------------------------------------- failure and interruption


def test_a_failure_after_the_rounding_rolls_everything_back_and_removes_its_backup(tmp_path, monkeypatch):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    columns_before, rows_before = epoch_columns(db)

    def boom(self, name):
        if name == "after_update":
            raise RuntimeError("injected failure after the UPDATE")

    monkeypatch.setattr(SqliteEpochStore, "_migration_checkpoint", boom)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed" and "injected failure" in store.schema_status["error"]
        assert store.schema_status["backup"] is None
        assert digest(db) == before                                          # exactly as rc.2 left it
        store.insert_epoch(make_row(), "S-NEW")                              # the agent still collects
    finally:
        store.close()
    assert user_version(db) == 0 and objects(db, "view") == set() and backups(db) == []
    # The agent kept using the SAME connection after the failure and committed a row. If the failed migration's
    # transaction had been left open, that commit would also have committed the half-done rounding: the old rows must
    # still be exactly what rc.2 wrote.
    columns_now, rows_now = epoch_columns(db)
    assert columns_now == columns_before and rows_now[:6] == rows_before and len(rows_now) == 7
    monkeypatch.undo()
    # the next start migrates, and the row written in between survives
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "migrated"
    finally:
        store.close()
    assert user_version(db) == 1 and len(epoch_columns(db)[1]) == 7


def test_a_failure_leaves_the_original_rows_byte_identical(tmp_path, monkeypatch):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    columns_before, rows_before = epoch_columns(db)

    def boom(self, name):
        if name == "after_views":
            raise RuntimeError("injected failure after the views")

    monkeypatch.setattr(SqliteEpochStore, "_migration_checkpoint", boom)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed" and store.schema_status["backup"] is None
        # A write through the SAME connection: if the failed transaction were still open, this commit would carry the
        # half-done migration to disk (closing the store without writing would roll it back by itself and prove nothing).
        store.insert_epoch(make_row(), "S-NEW")
    finally:
        store.close()
    assert backups(db) == [] and user_version(db) == 0 and objects(db, "view") == set()
    columns_now, rows_now = epoch_columns(db)
    assert columns_now == columns_before and rows_now[:6] == rows_before and len(rows_now) == 7


def test_a_backup_that_does_not_match_the_buffer_aborts_the_migration(tmp_path, monkeypatch):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    calls = iter(range(1000))
    monkeypatch.setattr(SqliteEpochStore, "_logical_digest", classmethod(lambda cls, conn: f"digest-{next(calls)}"))
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed" and "row for row" in store.schema_status["error"]
    finally:
        store.close()
    assert digest(db) == before and user_version(db) == 0 and backups(db) == []        # nothing was migrated, no stray copy


def test_a_written_value_that_differs_from_the_rule_is_caught(tmp_path, monkeypatch):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)

    def wrong_udf_only(self, conn):
        conn.create_function("gx_round_half_up", 2, lambda v, p: None if v is None else v + 0.5, deterministic=True)
        conn.execute(
            "UPDATE epochs SET scroll_px_s = gx_round_half_up(scroll_px_s, 2), typing_wpm = gx_round_half_up(typing_wpm, 2), "
            "typing_error_rate = gx_round_half_up(typing_error_rate, 4), active_time_s = gx_round_half_up(active_time_s, 2), "
            "ram_pct = gx_round_half_up(ram_pct, 2), keyboard_latency_ms = gx_round_half_up(keyboard_latency_ms, 2), "
            "mouse_idle_s = gx_round_half_up(mouse_idle_s, 2)")

    monkeypatch.setattr(SqliteEpochStore, "_round_existing_rows", wrong_udf_only)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed" and "not exactly the old epochs" in store.schema_status["error"]
    finally:
        store.close()
    assert digest(db) == before and user_version(db) == 0 and backups(db) == []


def test_a_kill_between_the_rounding_and_the_commit_leaves_version_zero_untouched(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    child = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {str(ROOT)!r})
        from agent.src.buffer import sqlite_store
        def die(self, name):
            if name == "after_update":
                os._exit(3)            # a hard kill: no rollback, no close, no atexit
        sqlite_store.SqliteEpochStore._migration_checkpoint = die
        sqlite_store.SqliteEpochStore({str(db)!r})
    """)
    result = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=60,
                            env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert result.returncode == 3, result.stderr
    assert user_version(db) == 0 and digest(db) == before and objects(db, "view") == set()
    leftover = backups(db)                                   # the interrupted attempt's copy is kept: valid and complete
    assert len(leftover) == 1 and digest(leftover[0]) == before
    store = SqliteEpochStore(db)                             # the next start migrates normally
    try:
        assert store.schema_status["result"] == "migrated"
    finally:
        store.close()
    assert user_version(db) == 1 and len(backups(db)) == 2


def test_two_agents_opening_the_same_old_buffer_migrate_it_exactly_once(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    barrier = threading.Barrier(2)
    results = []

    def open_it():
        barrier.wait()
        store = SqliteEpochStore(db)
        results.append(store.schema_status["result"])
        store.close()

    threads = [threading.Thread(target=open_it) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert sorted(results) == ["current", "migrated"], results
    assert user_version(db) == 1 and len(backups(db)) == 1 and digest(backups(db)[0]) == before


# ----------------------------------------------------------------------------- damaged and unusual buffers


@pytest.mark.parametrize("payload", [b"this is not a database" * 100, bytes(range(256)) * 16])
def test_a_damaged_file_raises_as_before_and_gets_no_backup_beside_it(tmp_path, payload):
    db = tmp_path / "epochs.sqlite"
    db.write_bytes(payload)
    with pytest.raises(sqlite3.DatabaseError):
        SqliteEpochStore(db)
    assert db.read_bytes() == payload and backups(db) == []


def test_an_empty_database_file_is_treated_as_fresh(tmp_path):
    db = tmp_path / "epochs.sqlite"
    db.write_bytes(b"")
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "created"
    finally:
        store.close()
    assert backups(db) == []


def test_a_buffer_older_than_the_wall_clock_columns_migrates_too(tmp_path):
    # NEW-B5 added epoch_*_wall_ms later; a buffer from before that gets the columns (unchanged code), then version 1.
    db = tmp_path / "epochs.sqlite"
    con = sqlite3.connect(str(db))
    con.executescript(RC2_SCHEMA.replace("    epoch_start_wall_ms REAL,\n    epoch_end_wall_ms   REAL,\n", "")
                      .replace("    epoch_start_wall_ms REAL,\n    epoch_end_wall_ms   REAL,\n", ""))
    con.execute("INSERT INTO epochs (batch_id, session_id, epoch_start_ms, epoch_end_ms, click_rate_single, click_rate_double,"
                " scroll_px_s, typing_wpm, typing_error_rate, active_time_s, app_category, app_state, mouse_idle_s, heatmap_grid)"
                " VALUES ('B0','S',1,2,0,0,55.384615,10.123456,0.1,5,'other','idle',60.0128414,'{}')")
    con.commit()
    con.close()
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "migrated"
    finally:
        store.close()
    con = sqlite3.connect(str(db))
    try:
        assert con.execute("SELECT scroll_px_s, mouse_idle_s, epoch_start_wall_ms FROM epochs").fetchone() == (55.38, 60.01, None)
    finally:
        con.close()


def test_a_failed_backup_copy_leaves_no_partial_file_beside_the_buffer(tmp_path, monkeypatch):
    """Opus review finding 3: a disk-full style failure while COPYING (not while verifying) left the half-written backup behind,
    and every later start added another."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)

    class CopyFails(sqlite3.Connection):
        def backup(self, *args, **kwargs):
            raise sqlite3.OperationalError("database or disk is full")

    real_connect = sqlite3.connect

    def connect(path, *args, **kwargs):
        # the backup's reader connection is the only one opened with a timeout and without check_same_thread
        if str(path) == str(db) and "timeout" in kwargs and "check_same_thread" not in kwargs:
            return real_connect(path, *args, factory=CopyFails, **kwargs)
        return real_connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite_store, "sqlite3", type("S", (), {**vars(sqlite3), "connect": staticmethod(connect)}))
    for attempt in range(2):                                                  # and a second start must not pile up files either
        store = SqliteEpochStore(db)
        try:
            assert store.schema_status["result"] == "failed" and "disk is full" in store.schema_status["error"]
        finally:
            store.close()
    assert backups(db) == [] and [p.name for p in tmp_path.iterdir() if "backup" in p.name] == []
    assert user_version(db) == 0 and digest(db) == before


def test_when_the_rollback_itself_fails_the_backup_is_kept_and_the_next_write_cannot_commit_the_migration(tmp_path, monkeypatch):
    """Opus re-review finding 1: a failed rollback left the transaction open; the backup was deleted anyway, and the agent's very
    next ordinary write committed the half-done rounding at version 0 with no copy of the original values left."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    columns_before, rows_before = epoch_columns(db)
    before = digest(db)

    class RollbackFails(sqlite3.Connection):
        def rollback(self):
            raise sqlite3.OperationalError("disk I/O error")

    real_connect = sqlite3.connect

    def connect(path, *args, **kwargs):
        if str(path) == str(db) and "check_same_thread" in kwargs:           # the store's own per-thread connection
            return real_connect(path, *args, factory=RollbackFails, **kwargs)
        return real_connect(path, *args, **kwargs)

    def boom(self, name):
        if name == "after_views":
            raise RuntimeError("injected failure after the views")

    monkeypatch.setattr(SqliteEpochStore, "_migration_checkpoint", boom)
    monkeypatch.setattr(sqlite_store, "sqlite3", type("S", (), {**vars(sqlite3), "connect": staticmethod(connect)}))
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed" and "injected failure" in store.schema_status["error"]
        kept = backups(db)
        assert len(kept) == 1 and store.schema_status["backup"] == str(kept[0])       # the only copy of the original values stays
        assert digest(kept[0]) == before
        store.set_client_state("after_failure", "1")                                  # the agent's next ordinary write
    finally:
        store.close()
    assert user_version(db) == 0 and objects(db, "view") == set()
    columns_now, rows_now = epoch_columns(db)
    assert columns_now == columns_before and rows_now == rows_before               # no rounding was committed behind our back


def test_a_clean_up_that_cannot_delete_does_not_hide_the_real_failure(tmp_path, monkeypatch):
    """Opus re-review finding 2: a PermissionError from deleting the partial copy replaced the real cause in the log."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)

    class CopyFails(sqlite3.Connection):
        def backup(self, *args, **kwargs):
            raise sqlite3.OperationalError("database or disk is full")

    real_connect = sqlite3.connect
    real_unlink = Path.unlink

    def connect(path, *args, **kwargs):
        if str(path) == str(db) and "timeout" in kwargs and "check_same_thread" not in kwargs:
            return real_connect(path, *args, factory=CopyFails, **kwargs)
        return real_connect(path, *args, **kwargs)

    def unlink(self, *args, **kwargs):
        if "pre-v1-backup" in self.name:
            raise PermissionError("held by a scanner")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(sqlite_store, "sqlite3", type("S", (), {**vars(sqlite3), "connect": staticmethod(connect)}))
    monkeypatch.setattr(Path, "unlink", unlink)
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed"
        assert "disk is full" in store.schema_status["error"] and "scanner" not in store.schema_status["error"]
    finally:
        store.close()
        monkeypatch.undo()


def test_a_very_old_sessions_table_still_gets_a_working_readable_view(tmp_path):
    """Opus review finding 9: SQLite does not check a view's columns when it is created, so a local_sessions table from before
    ended_reason existed made local_sessions_readable fail at SELECT. The migration now creates that view only when the column is
    there; the lazy path (which owns adding the column) creates it right after adding it."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db, local_sessions=False)
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE local_sessions (session_id TEXT PRIMARY KEY, started_at_ms REAL NOT NULL, ended_at_ms REAL, "
                "status TEXT NOT NULL CHECK (status IN ('active', 'ended')), device_id TEXT)")
    con.execute("INSERT INTO local_sessions VALUES ('S-OLD', 1700000000000.0, 1700000090000.0, 'ended', 'dev')")
    con.commit()
    con.close()
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "migrated"
        assert "local_sessions_readable" not in objects(db, "view")           # no broken view, and local_sessions itself untouched
        assert "ended_reason" not in {r[1] for r in store._conn.execute("PRAGMA table_info(local_sessions)")}
        store._ensure_local_sessions_table()                                  # what the first session action does
    finally:
        store.close()
    con = sqlite3.connect(str(db))
    try:
        row = con.execute("SELECT session_id, started_utc, duration_s, time_basis, ended_reason FROM local_sessions_readable").fetchone()
        assert row == ("S-OLD", "2023-11-14T22:13:20.000Z", 90.0, "wall_clock", None)
        assert con.execute("SELECT status, device_id FROM local_sessions").fetchone() == ("ended", "dev")
    finally:
        con.close()


def test_the_migration_reports_how_long_it_took(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    store = SqliteEpochStore(db)
    try:
        seconds = store.schema_status["seconds"]
    finally:
        store.close()
    assert isinstance(seconds, float) and 0 <= seconds < 30
    again = SqliteEpochStore(db)
    try:
        assert again.schema_status["result"] == "current" and again.schema_status["seconds"] is not None
    finally:
        again.close()


# ----------------------------------------------------------------------------- the real evidence database (a copy)


def load_gate_tool():
    spec = importlib.util.spec_from_file_location("phase8_perf_gate_under_test", ROOT / "agent" / "tools" / "phase8_perf_gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def copy_evidence(target_dir):
    target_dir.mkdir()
    for name in ("epochs.sqlite", "epochs.sqlite-wal", "epochs.sqlite-shm"):
        if (EVIDENCE / name).exists():
            shutil.copyfile(EVIDENCE / name, target_dir / name)
    return target_dir / "epochs.sqlite"


@pytest.mark.skipif(not (EVIDENCE / "epochs.sqlite").exists() or not RUN_REPORT.exists(), reason="rc.2 evidence not present")
def test_the_real_rc2_evidence_database_migrates_on_a_copy_and_the_verifier_still_confirms_coverage(tmp_path):
    source_hash = hashlib.sha256((EVIDENCE / "epochs.sqlite").read_bytes()).hexdigest()
    reference = copy_evidence(tmp_path / "reference")
    migrated = copy_evidence(tmp_path / "migrated")

    tool = load_gate_tool()
    report = json.loads(RUN_REPORT.read_text(encoding="utf-8"))
    unmigrated_findings = [f for f in tool.check_session_coverage(reference, report) if not f.startswith("NOTE:")]
    assert unmigrated_findings == []                                        # the rc.2 record confirms, as it did on the day

    ref_cols, ref_rows = epoch_columns(reference)
    ref_counts = {t: sqlite3.connect(str(reference)).execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("epochs", "rejected_epochs", "client_state", "local_sessions")}
    store = SqliteEpochStore(migrated)
    try:
        assert store.schema_status["result"] == "migrated", store.schema_status
    finally:
        store.close()

    cols, rows = epoch_columns(migrated)
    # N9 (2026-10-21, O-1): after a successful migration the five nullable integrity columns follow the original
    # columns, and they are NULL in every pre-existing row (not measured; never back-filled).
    from agent.src.buffer.sqlite_store import INTEGRITY_COLUMN_NAMES
    assert cols == ref_cols + list(INTEGRITY_COLUMN_NAMES) and len(rows) == len(ref_rows) == ref_counts["epochs"]
    assert all(v is None for row in rows for v in row[len(ref_cols):])
    cols = ref_cols
    for old, new in zip(ref_rows, rows):
        for name, a, b in zip(cols, old, new):
            if name in POLICY:
                assert b == round_half_up(a, POLICY[name])
                if b is not None:                                             # NULL stays NULL (not measured)
                    assert len(repr(b).split(".")[-1]) <= (4 if name == "typing_error_rate" else 2), (name, b)
            else:
                assert a == b and type(a) is type(b), name
    con = sqlite3.connect(str(migrated))
    try:
        for table, count in ref_counts.items():
            assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == count
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        # the first epochs of the official session, read through the readable view
        view = con.execute("SELECT epoch_start_utc, epoch_end_utc, wall_duration_s, scroll_px_s, mouse_idle_s FROM epochs_readable "
                           "WHERE session_id LIKE '%80edb6' ORDER BY buffer_seq LIMIT 1").fetchone()
    finally:
        con.close()
    assert view[0].startswith("2026-10-18T19:25:21") and view[0].endswith("Z") and 59.9 <= view[2] <= 60.2
    migrated_findings = [f for f in tool.check_session_coverage(migrated, report) if not f.startswith("NOTE:")]
    assert migrated_findings == []                                          # the same answer after migration
    assert hashlib.sha256((EVIDENCE / "epochs.sqlite").read_bytes()).hexdigest() == source_hash   # the evidence was never touched
    assert len(backups(migrated)) == 1


# ----------------------------------------------------------------------------- Opus review of 2026-10-20 (F1, F2, F3)


def test_a_commit_that_reports_an_error_keeps_the_backup(tmp_path, monkeypatch):
    """Opus review F1: an error from commit() can arrive after the data reached the disk (an fsync failure is ambiguous). The
    buffer may then already be at version 1, so the only copy of the original values must not be deleted."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    armed = []

    class CommitThenRaise(sqlite3.Connection):
        def commit(self):
            super().commit()                                   # the data IS on disk ...
            if armed:
                armed.clear()
                raise sqlite3.OperationalError("disk I/O error")        # ... and the caller is told it failed

    real_connect = sqlite3.connect

    def connect(path, *args, **kwargs):
        if str(path) == str(db) and "check_same_thread" in kwargs:           # the store's own per-thread connection
            return real_connect(path, *args, factory=CommitThenRaise, **kwargs)
        return real_connect(path, *args, **kwargs)

    monkeypatch.setattr(SqliteEpochStore, "_migration_checkpoint", lambda self, name: armed.append(1) if name == "after_views" else None)
    monkeypatch.setattr(sqlite_store, "sqlite3", type("S", (), {**vars(sqlite3), "connect": staticmethod(connect)}))
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed" and "disk I/O error" in store.schema_status["error"]
        kept = backups(db)
        assert len(kept) == 1 and store.schema_status["backup"] == str(kept[0])
        assert digest(kept[0]) == before
    finally:
        store.close()
    assert user_version(db) == 1                      # why the copy had to stay: the migration did reach the disk


def test_a_kill_during_the_backup_copy_leaves_no_file_named_as_a_backup(tmp_path):
    """Opus review F2: the copy used to be written straight to the backup's name, so a kill or power cut part-way left a short
    file that passes SQLite's integrity check (an empty database is valid) and looks like a backup - and the documented restore
    would have restored it."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    con = sqlite3.connect(str(db))
    con.executemany("INSERT INTO client_state (key, value) VALUES (?, ?)", [(f"pad{i}", "x" * 500) for i in range(200)])
    con.commit()
    con.close()
    before = digest(db)
    child = textwrap.dedent(f"""
        import os, sqlite3, sys
        sys.path.insert(0, {str(ROOT)!r})
        from agent.src.buffer import sqlite_store
        real = sqlite3.connect
        class Dying(sqlite3.Connection):
            def backup(self, target, **kwargs):
                return super().backup(target, pages=2, progress=lambda status, remaining, total: os._exit(7))
        def connect(path, *args, **kwargs):
            if str(path) == {str(db)!r} and "timeout" in kwargs and "check_same_thread" not in kwargs:
                return real(path, *args, factory=Dying, **kwargs)        # the backup's reader connection
            return real(path, *args, **kwargs)
        sqlite3.connect = connect
        sqlite_store.SqliteEpochStore({str(db)!r})
    """)
    result = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=60,
                            env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert result.returncode == 7, result.stderr
    assert backups(db) == []                                      # nothing carries the backup's name
    assert user_version(db) == 0 and digest(db) == before and objects(db, "view") == set()
    # The killed attempt's leftovers carry this second's stamp, and a start within the same second would reuse that very name
    # (and overwrite it), so age them: then only the stale clean-up can remove them (Opus re-review N1). Files that merely
    # look similar must survive it.
    for p in list(tmp_path.iterdir()):
        if ".partial" in p.name:
            stamp = p.name.split("backup-", 1)[1][:16]
            p.rename(tmp_path / p.name.replace(stamp, "20200101T000000Z"))
    assert [p for p in tmp_path.iterdir() if ".partial" in p.name]          # there were leftovers to clean
    keep = ["epochs.sqlite.pre-v1-backup-20200101T000000Z.sqlite", "other.sqlite.pre-v1-backup-20200101T000000Z.sqlite.partial",
            "notes.partial"]
    for name in keep:
        (tmp_path / name).write_bytes(b"keep")
    store = SqliteEpochStore(db)                                  # the next start migrates, with exactly one real backup
    try:
        assert store.schema_status["result"] == "migrated"
    finally:
        store.close()
    (only,) = [p for p in backups(db) if p.read_bytes() != b"keep"]
    assert digest(only) == before and user_version(db) == 1
    assert sorted(p.name for p in tmp_path.iterdir() if ".partial" in p.name) == sorted(keep[1:])      # the stale ones are gone ...
    assert all((tmp_path / n).read_bytes() == b"keep" for n in keep)                                   # ... and nothing else was touched


def test_when_the_rollback_does_nothing_at_all_the_transaction_is_still_ended_and_the_backup_kept(tmp_path, monkeypatch):
    """Opus review F3: the earlier rollback test makes rollback() raise; this one makes it silently do nothing. The failed
    migration's connection must still be discarded (closing it ends the open transaction), or its write lock would outlive the
    failure and the half-done migration would wait for the agent's next commit."""
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    columns_before, rows_before = epoch_columns(db)
    before = digest(db)

    class RollbackDoesNothing(sqlite3.Connection):
        def rollback(self):
            return None

    real_connect = sqlite3.connect

    def connect(path, *args, **kwargs):
        if str(path) == str(db) and "check_same_thread" in kwargs:
            return real_connect(path, *args, factory=RollbackDoesNothing, **kwargs)
        return real_connect(path, *args, **kwargs)

    monkeypatch.setattr(SqliteEpochStore, "_migration_checkpoint",
                        lambda self, name: (_ for _ in ()).throw(RuntimeError("injected")) if name == "after_views" else None)
    monkeypatch.setattr(sqlite_store, "sqlite3", type("S", (), {**vars(sqlite3), "connect": staticmethod(connect)}))
    store = SqliteEpochStore(db)
    try:
        assert store.schema_status["result"] == "failed"
        kept = backups(db)
        assert len(kept) == 1 and digest(kept[0]) == before
        other = real_connect(str(db), timeout=0)                  # no waiting: the write lock must already be free
        try:
            other.execute("BEGIN IMMEDIATE")
            other.rollback()
        finally:
            other.close()
        store.set_client_state("after_failure", "1")             # the agent goes on writing on a fresh connection
    finally:
        store.close()
    assert user_version(db) == 0 and objects(db, "view") == set()
    columns_now, rows_now = epoch_columns(db)
    assert columns_now == columns_before and rows_now == rows_before
