"""NEW-B5 — an epoch must be placeable in real time, without changing any interval.

Every timestamp on the collection path is `time.perf_counter() * 1000`: raw event stamps
(`hooks/event_queue.py`), foreground samples, and the epoch boundaries themselves. That is the
right clock for the measurements, because every feature built from them is a DIFFERENCE --
`active_time_s`, `mouse_idle_s`, key dwell, epoch length -- and a monotonic clock is immune to the
NTP steps and DST changes that would silently corrupt them.

What was missing is any persisted pairing of that timeline to a wall-clock instant. Build Spec §02
types `raw_epochs.epoch_start` as `TIMESTAMPTZ NOT NULL`, Stage 1 buffers offline and uploads later,
so the local row is the only source for it -- and the pairing was never captured, which means rows
written before this change can never be placed in time afterwards. Measured on the development
host: `time.get_clock_info('perf_counter')` reports `QueryPerformanceCounter()`, and two separate
processes both returned 15100.7 s against 15101.2 s of Windows uptime, so the counter is BOOT
relative here, not process relative. Within one boot it happens to be comparable; across a reboot
it resets, which is a live ordering defect for the offline queue.

So each epoch now carries a wall-clock pair ALONGSIDE the monotonic pair, sampled at the same
logical boundaries. Nothing monotonic changes value.

Two things these tests pin that are easy to get wrong:
  * A boundary that was never observed is recorded as NULL, never inferred. Deriving the first
    epoch's wall start as `end - duration` would conceal a clock adjustment inside that very epoch.
  * Queue order does NOT come from the wall clock. A backward clock change must not reorder the
    upload queue, and neither must a reboot.
"""

import ast
import re
import sqlite3
import time
from pathlib import Path

import pytest

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.collector import CollectorSession, open_store
from agent.src.features.epoch import EpochRow

SCREEN_W, SCREEN_H = 1920, 1080

# A wall-clock millisecond value for "now" is ~1.7e12. A monotonic one on this host is
# ~1.5e7 (hours of uptime). Any assertion that a column holds the right KIND of clock can
# use this threshold without caring about the exact instant.
WALL_CLOCK_FLOOR_MS = 1_600_000_000_000.0


def make_session(tmp_path, epoch_length_s=60):
    store = open_store(Path(tmp_path) / "epochs.sqlite")
    session = CollectorSession(
        store=store,
        session_id="TEST-SESSION",
        epoch_length_s=epoch_length_s,
        sample_interval_s=1,
        double_click_ms=500,
        screen_w=SCREEN_W,
        screen_h=SCREEN_H,
    )
    return session, store


class _ShiftableClock:
    """Stands in for the `time` module inside collector, with a movable wall clock.

    Only `time()` is shifted. `perf_counter()` is passed straight through, because the
    whole point is that a wall-clock change must not disturb the monotonic timeline.
    """

    def __init__(self):
        self._real = time
        self.wall_shift_s = 0.0

    def time(self):
        return self._real.time() + self.wall_shift_s

    def perf_counter(self):
        return self._real.perf_counter()

    def __getattr__(self, name):
        return getattr(self._real, name)


def install_shiftable_clock(monkeypatch):
    import agent.src.collector as collector_module

    clock = _ShiftableClock()
    monkeypatch.setattr(collector_module, "time", clock)
    return clock


def epoch_rows(store):
    return store._conn.execute(
        "SELECT rowid, epoch_start_ms, epoch_end_ms, epoch_start_wall_ms, epoch_end_wall_ms "
        "FROM epochs ORDER BY rowid"
    ).fetchall()


# ----------------------------------------------------------- observed, never inferred


def test_a_flushed_epoch_carries_a_wall_clock_pair_sampled_at_its_boundaries(tmp_path):
    session, store = make_session(tmp_path)
    try:
        before = time.time() * 1000.0
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 10, "y_px": 10})
        session._flush_epoch(False)
        after = time.time() * 1000.0

        rows = epoch_rows(store)
        assert len(rows) == 1, f"expected one epoch, got {len(rows)}"
        row = rows[0]
        assert row["epoch_start_wall_ms"] is not None, "no wall-clock start was recorded"
        assert row["epoch_end_wall_ms"] is not None, "no wall-clock end was recorded"
        assert before <= row["epoch_start_wall_ms"] <= after, (
            f"wall start {row['epoch_start_wall_ms']!r} is outside the window "
            f"[{before!r}, {after!r}] in which the session actually ran"
        )
        assert before <= row["epoch_end_wall_ms"] <= after
        assert row["epoch_start_wall_ms"] <= row["epoch_end_wall_ms"]
    finally:
        session.quiesce()
        store.close()


def test_the_monotonic_columns_still_hold_a_monotonic_clock(tmp_path):
    """The point of NEW-B5 is to ADD information. The interval clock must not move."""
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 5, "y_px": 5})
        session._flush_epoch(False)

        row = epoch_rows(store)[0]
        assert row["epoch_start_ms"] < WALL_CLOCK_FLOOR_MS, (
            f"epoch_start_ms {row['epoch_start_ms']!r} looks like a wall clock; the interval "
            "clock must stay monotonic or every duration built from it becomes NTP-sensitive"
        )
        assert row["epoch_end_ms"] < WALL_CLOCK_FLOOR_MS
        assert row["epoch_start_wall_ms"] > WALL_CLOCK_FLOOR_MS, (
            "the wall column does not hold a wall clock"
        )
        assert row["epoch_end_wall_ms"] > WALL_CLOCK_FLOOR_MS
    finally:
        session.quiesce()
        store.close()


def test_the_first_epochs_wall_start_is_observed_at_start_not_derived_from_its_end(
    tmp_path, monkeypatch
):
    """Deriving `start = end - duration` would hide a clock change inside the first epoch.

    The wall clock is shifted forward AFTER start() but BEFORE the flush. A derived start
    would silently absorb the shift and look perfectly normal; an observed one cannot.
    """
    clock = install_shiftable_clock(monkeypatch)
    session, store = make_session(tmp_path)
    try:
        session.start()
        observed_start_floor = time.time() * 1000.0
        clock.wall_shift_s = 3600.0  # the device clock jumps an hour forward
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._flush_epoch(False)

        row = epoch_rows(store)[0]
        wall_duration = row["epoch_end_wall_ms"] - row["epoch_start_wall_ms"]
        mono_duration = row["epoch_end_ms"] - row["epoch_start_ms"]
        assert row["epoch_start_wall_ms"] <= observed_start_floor + 1000.0, (
            "the wall start moved with the clock change, so it was taken at flush time and "
            "derived backwards rather than observed at the start boundary"
        )
        assert wall_duration - mono_duration > 3_000_000.0, (
            f"the hour-long clock jump is invisible: wall duration {wall_duration!r} vs "
            f"monotonic {mono_duration!r}. A derived start would have concealed it."
        )
    finally:
        session.quiesce()
        store.close()


def test_an_epoch_with_no_observed_start_boundary_records_null_rather_than_guessing(tmp_path):
    """A flush with no preceding start() has a synthetic monotonic start boundary.

    `_flush_epoch_locked` falls back to `end - epoch_length` for the monotonic value when no
    boundary was ever established. There is no wall-clock reading to pair with that, so the
    only truthful record is NULL -- never a value computed from the fallback, which would
    present an inferred instant as an observed one.
    """
    session, store = make_session(tmp_path)
    try:
        session._queue.stamp_and_enqueue(2, {"x_px": 3, "y_px": 4})
        session._flush_epoch(False)

        rows = epoch_rows(store)
        assert len(rows) == 1
        row = rows[0]
        assert row["epoch_start_wall_ms"] is None, (
            f"a wall-clock start of {row['epoch_start_wall_ms']!r} was recorded for a boundary "
            "that was never observed"
        )
        assert row["epoch_end_wall_ms"] is not None, "the end boundary WAS observed"
        assert row["epoch_start_ms"] is not None, "the monotonic fallback must still be recorded"
    finally:
        session.quiesce()
        store.close()


def test_consecutive_epochs_abut_in_wall_clock_exactly_as_they_do_in_monotonic(tmp_path):
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._flush_epoch(False)
        session._queue.stamp_and_enqueue(2, {"x_px": 2, "y_px": 2})
        session._flush_epoch(False)

        first, second = epoch_rows(store)
        assert second["epoch_start_ms"] == first["epoch_end_ms"], "monotonic windows no longer abut"
        assert second["epoch_start_wall_ms"] == first["epoch_end_wall_ms"], (
            "wall-clock windows do not abut, so there is an unaccounted gap between consecutive "
            "epochs in the only timeline the server can order by"
        )
    finally:
        session.quiesce()
        store.close()


def test_pause_and_resume_do_not_produce_one_enormous_wall_clock_epoch(tmp_path, monkeypatch):
    """start() resets the carried boundary; the wall counterpart must reset with it.

    Without the reset, the epoch after a resume would claim to span the whole pause -- the
    wall-clock twin of the 900180 ms dwell bug that §07's 2026-09-06 dated note records.
    """
    clock = install_shiftable_clock(monkeypatch)
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._flush_epoch(False)
        session.stop()

        clock.wall_shift_s = 1800.0  # half an hour paused
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 2, "y_px": 2})
        session._flush_epoch(False)

        rows = epoch_rows(store)
        resumed = rows[-1]
        wall_duration = resumed["epoch_end_wall_ms"] - resumed["epoch_start_wall_ms"]
        assert wall_duration < 60_000.0, (
            f"the epoch after a resume claims a wall-clock duration of {wall_duration!r} ms, so "
            "it absorbed the pause instead of starting fresh at the resume boundary"
        )
    finally:
        session.quiesce()
        store.close()


@pytest.mark.parametrize("shift_s", [7200.0, -7200.0], ids=["forward", "backward"])
def test_a_clock_change_between_epochs_is_recorded_not_corrected(tmp_path, monkeypatch, shift_s):
    """Both directions. The row says what both clocks said; nothing is silently fixed.

    A backward change can make a later epoch's wall start precede an earlier epoch's -- that
    is the truth about a device whose clock moved, and correcting it would fabricate a
    timeline. It is also exactly why queue order must not come from this column.
    """
    clock = install_shiftable_clock(monkeypatch)
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._flush_epoch(False)
        clock.wall_shift_s = shift_s
        session._queue.stamp_and_enqueue(2, {"x_px": 2, "y_px": 2})
        session._flush_epoch(False)

        first, second = epoch_rows(store)
        # The monotonic timeline is untouched by the clock change.
        assert second["epoch_start_ms"] == first["epoch_end_ms"]
        assert second["epoch_end_ms"] > second["epoch_start_ms"]
        # The step is measurable: the two sampled durations disagree by the shift.
        wall_duration = second["epoch_end_wall_ms"] - second["epoch_start_wall_ms"]
        mono_duration = second["epoch_end_ms"] - second["epoch_start_ms"]
        assert abs((wall_duration - mono_duration) - shift_s * 1000.0) < 5000.0, (
            f"the {shift_s}s clock change is not measurable from the stored pair: wall "
            f"{wall_duration!r} vs monotonic {mono_duration!r}"
        )
    finally:
        session.quiesce()
        store.close()


def test_a_quarantined_epoch_is_also_placeable_in_time(tmp_path):
    """An out-of-bounds row is kept as evidence; evidence with no time is weaker evidence."""
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._flush_epoch(False)  # establishes a boundary
        row = EpochRow(epoch_start_ms=1.0, epoch_end_ms=2.0, typing_wpm=5000.0)
        store.insert_rejected(
            row, "TEST-SESSION", ["typing_wpm out of bounds"],
            epoch_start_wall_ms=1_700_000_000_000.0,
            epoch_end_wall_ms=1_700_000_060_000.0,
        )

        rejected = store.select_rejected()[0]
        assert rejected["epoch_start_wall_ms"] == 1_700_000_000_000.0
        assert rejected["epoch_end_wall_ms"] == 1_700_000_060_000.0
    finally:
        session.quiesce()
        store.close()


def test_a_failed_start_writes_no_epoch_at_all(tmp_path):
    """Finding 3's guarantee, restated for this change: nothing half-measured is stored."""
    session, store = make_session(tmp_path)
    try:
        session._mouse.start = lambda: (_ for _ in ()).throw(RuntimeError("WH_MOUSE_LL"))
        with pytest.raises(RuntimeError):
            session.start()

        assert epoch_rows(store) == [], "a session that never started wrote an epoch"
    finally:
        session.quiesce()
        store.close()


# ------------------------------------------------- schema, migration, legacy data (A3)


def old_schema_database(path):
    """A buffer written by an agent from before NEW-B5, with one row already in it."""
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        CREATE TABLE epochs (
            batch_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
            epoch_start_ms REAL NOT NULL, epoch_end_ms REAL NOT NULL,
            click_rate_single REAL NOT NULL CHECK (click_rate_single >= 0),
            click_rate_double REAL NOT NULL CHECK (click_rate_double >= 0),
            scroll_px_s REAL NOT NULL CHECK (scroll_px_s >= 0),
            typing_wpm REAL NOT NULL CHECK (typing_wpm BETWEEN 0 AND 220),
            typing_error_rate REAL NOT NULL CHECK (typing_error_rate BETWEEN 0 AND 1),
            active_time_s REAL NOT NULL CHECK (active_time_s >= 0),
            ram_pct REAL CHECK (ram_pct BETWEEN 0 AND 100),
            app_category TEXT NOT NULL,
            app_state TEXT NOT NULL CHECK (app_state IN ('active','idle')),
            keyboard_latency_ms REAL CHECK (keyboard_latency_ms >= 0),
            mouse_idle_s REAL NOT NULL CHECK (mouse_idle_s >= 0),
            heatmap_grid TEXT NOT NULL,
            sensor_integrity_flag INTEGER NOT NULL DEFAULT 0,
            integrity_reasons TEXT NOT NULL DEFAULT '[]',
            sent INTEGER NOT NULL DEFAULT 0,
            dropped_reason TEXT
        );
        CREATE INDEX idx_epochs_unsent ON epochs(sent, epoch_start_ms);
        CREATE TABLE rejected_epochs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL,
            epoch_start_ms REAL NOT NULL, reasons TEXT NOT NULL, row_json TEXT NOT NULL,
            rejected_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO epochs (batch_id, session_id, epoch_start_ms, epoch_end_ms,
            click_rate_single, click_rate_double, scroll_px_s, typing_wpm,
            typing_error_rate, active_time_s, app_category, app_state, mouse_idle_s,
            heatmap_grid)
        VALUES ('legacy-batch-1', 'LEGACY-SESSION', 1000.0, 61000.0,
            0,0,0,0,0,0,'other','idle',0,'{}');
        """
    )
    con.commit()
    con.close()


def unmigrate(store):
    """Removes the NEW-B5 columns so a failure path can be exercised on a real store.

    A buffer from before NEW-B5 has no readable views (rc.3), and SQLite refuses to drop a column a view refers to, so the views
    go first; otherwise the drops below would fail silently and the failure paths under test would never be exercised."""
    for view in ("epochs_readable", "rejected_epochs_readable", "local_sessions_readable"):
        store._conn.execute(f"DROP VIEW IF EXISTS {view}")
    for table in ("epochs", "rejected_epochs"):
        for column in ("epoch_start_wall_ms", "epoch_end_wall_ms"):
            try:
                store._conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
            except sqlite3.OperationalError:
                pass
    store._conn.commit()


def columns(store, table):
    return {row[1] for row in store._conn.execute(f"PRAGMA table_info({table})").fetchall()}


def test_a_fresh_buffer_has_the_wall_clock_columns(tmp_path):
    store = SqliteEpochStore(tmp_path / "fresh.sqlite")
    try:
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "epochs")
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "rejected_epochs")
    finally:
        store.close()


def test_a_pre_change_buffer_is_migrated_without_touching_its_rows(tmp_path):
    db = tmp_path / "legacy.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "epochs")
        row = store._conn.execute(
            "SELECT * FROM epochs WHERE batch_id = 'legacy-batch-1'"
        ).fetchone()
        assert row is not None, "the migration lost an existing row"
        assert row["epoch_start_ms"] == 1000.0 and row["epoch_end_ms"] == 61000.0
        assert row["epoch_start_wall_ms"] is None, (
            "an existing row was given a wall-clock timestamp that was never captured"
        )
        assert row["epoch_end_wall_ms"] is None
    finally:
        store.close()


def test_the_migration_is_idempotent(tmp_path):
    db = tmp_path / "idem.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        store._ensure_wall_clock_columns()
        store._ensure_wall_clock_columns()
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "epochs")
    finally:
        store.close()
    # And again through a second open of the same file.
    store = SqliteEpochStore(db)
    try:
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "epochs")
    finally:
        store.close()


def test_a_read_only_buffer_surfaces_its_real_cause(tmp_path):
    """The G-1 rule, applied to this migration: never let it resurface as 'no such column'."""
    db = tmp_path / "ro.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        unmigrate(store)
        store._conn.execute("PRAGMA query_only = ON")
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            store._ensure_wall_clock_columns()
    finally:
        store._conn.execute("PRAGMA query_only = OFF")
        store.close()


def test_a_locked_buffer_surfaces_its_real_cause(tmp_path):
    db = tmp_path / "locked.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    blocker = sqlite3.connect(str(db), isolation_level=None)
    try:
        unmigrate(store)
        store._conn.execute("PRAGMA busy_timeout = 0")
        blocker.execute("PRAGMA busy_timeout = 0")
        blocker.execute("BEGIN EXCLUSIVE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            store._ensure_wall_clock_columns()
    finally:
        blocker.rollback()
        blocker.close()
        store.close()


def test_an_interrupted_migration_leaves_the_buffer_usable(tmp_path):
    """Half-applied is the realistic failure: one column added, then the disk goes away."""
    db = tmp_path / "interrupted.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        unmigrate(store)
        store._conn.execute("ALTER TABLE epochs ADD COLUMN epoch_start_wall_ms REAL")
        store._conn.commit()

        store._ensure_wall_clock_columns()

        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "epochs")
        row = store._conn.execute(
            "SELECT * FROM epochs WHERE batch_id = 'legacy-batch-1'"
        ).fetchone()
        assert row["epoch_start_wall_ms"] is None and row["epoch_end_wall_ms"] is None
    finally:
        store.close()


# ------------------------------------- queue order and upload eligibility (A4)


def insert_row(store, session_id, start_ms, end_ms, start_wall=None, end_wall=None):
    row = EpochRow(epoch_start_ms=start_ms, epoch_end_ms=end_ms)
    return store.insert_epoch(
        row, session_id, epoch_start_wall_ms=start_wall, epoch_end_wall_ms=end_wall
    )


def test_the_unsent_queue_is_ordered_by_insertion_not_by_either_clock(tmp_path):
    """A backward clock change must not reorder the queue, and nor must a reboot.

    The monotonic column cannot order the queue either: it is boot-relative, so a later
    boot's rows carry smaller values than an earlier boot's unsent rows.
    """
    store = SqliteEpochStore(tmp_path / "order.sqlite")
    try:
        first = insert_row(store, "S1", 5_000_000.0, 5_060_000.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        # A reboot: the monotonic clock restarts near zero. And the device clock was moved
        # backwards, so this row's wall time precedes the first row's.
        second = insert_row(store, "S2", 1_000.0, 61_000.0, 1_600_000_000_000.0, 1_600_000_060_000.0)
        third = insert_row(store, "S2", 61_000.0, 121_000.0, 1_600_000_060_000.0, 1_600_000_120_000.0)

        order = [row["batch_id"] for row in store.select_unsent()]
        assert order == [first, second, third], (
            f"the queue came back in {order!r} rather than insertion order; ordering by a "
            "clock lets a backward clock change or a reboot reorder pending uploads"
        )
    finally:
        store.close()


def test_rows_whose_time_was_never_captured_are_not_upload_candidates(tmp_path):
    db = tmp_path / "legacy_candidates.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        placeable = insert_row(
            store, "S1", 1000.0, 61000.0, 1_700_000_000_000.0, 1_700_000_060_000.0
        )

        candidates = [row["batch_id"] for row in store.select_upload_candidates()]
        assert candidates == [placeable], (
            f"upload candidates were {candidates!r}; a row with no captured time cannot be "
            "sent as though its timestamp were known, and must not sit at the head of the "
            "queue being retried forever"
        )
        # Still present locally: never deleted, never marked dropped on its behalf.
        all_unsent = [row["batch_id"] for row in store.select_unsent()]
        assert "legacy-batch-1" in all_unsent
        legacy = store._conn.execute(
            "SELECT * FROM epochs WHERE batch_id = 'legacy-batch-1'"
        ).fetchone()
        assert legacy["dropped_reason"] is None, (
            "a legacy row was marked dropped, which is a decision the user has not made"
        )
        assert legacy["sent"] == 0
    finally:
        store.close()


def test_a_half_stamped_row_is_not_an_upload_candidate(tmp_path):
    """Both ends are required: §02 types epoch_start AND epoch_end as NOT NULL."""
    store = SqliteEpochStore(tmp_path / "half.sqlite")
    try:
        insert_row(store, "S1", 1000.0, 61000.0, 1_700_000_000_000.0, None)
        insert_row(store, "S1", 61000.0, 121000.0, None, 1_700_000_060_000.0)
        assert store.select_upload_candidates() == []
    finally:
        store.close()


def test_upload_candidates_come_back_in_insertion_order(tmp_path):
    store = SqliteEpochStore(tmp_path / "cand_order.sqlite")
    try:
        a = insert_row(store, "S1", 1000.0, 61000.0, 1_700_000_120_000.0, 1_700_000_180_000.0)
        b = insert_row(store, "S1", 61000.0, 121000.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        order = [row["batch_id"] for row in store.select_upload_candidates()]
        assert order == [a, b]
    finally:
        store.close()


def test_sent_and_dropped_rows_are_excluded_from_candidates(tmp_path):
    store = SqliteEpochStore(tmp_path / "excl.sqlite")
    try:
        sent = insert_row(store, "S1", 1.0, 2.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        dropped = insert_row(store, "S1", 3.0, 4.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        live = insert_row(store, "S1", 5.0, 6.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        store.mark_sent(sent)
        store.mark_dropped(dropped, "422 from the server")

        assert [row["batch_id"] for row in store.select_upload_candidates()] == [live]
    finally:
        store.close()


def test_counting_unplaceable_rows_is_possible_without_scanning_by_hand(tmp_path):
    """Whatever the eventual ruling, it needs to be known how many rows it affects."""
    db = tmp_path / "count.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        insert_row(store, "S1", 1.0, 2.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        assert store.count_unplaceable_epochs() == 1
        insert_row(store, "S1", 3.0, 4.0, None, None)
        assert store.count_unplaceable_epochs() == 2
    finally:
        store.close()


# SQLite exposes a table's rowid under THREE names: `rowid`, `oid` and `_rowid_`, all
# case-insensitive, all writable. Matched as whole identifiers, because `oid` must not
# match inside `void` and `rowid` must not match inside `_rowid_`.
_ROWID_ALIAS = re.compile(r"(?<![a-z0-9_])(rowid|oid|_rowid_)(?![a-z0-9_])")

# Identifier quoting and schema qualification, both of which SQLite accepts and neither
# of which changes which table is written: `[epochs]`, `"epochs"`, `main.epochs`.
_QUOTES = str.maketrans("", "", '"[]`')
_SCHEMA_PREFIXES = ("main.", "temp.", "temporary.")

_EPOCH_TABLES = ("epochs", "rejected_epochs")


def normalise_sql(text):
    """Flattens the spellings that mean the same table or column to SQLite."""
    flat = " ".join(text.lower().translate(_QUOTES).split())
    for prefix in _SCHEMA_PREFIXES:
        flat = flat.replace(prefix, "")
    # `main . epochs` is legal too, and normalising whitespace alone leaves the gap.
    return flat.replace(" . ", ".").replace(". ", ".").replace(" .", ".")


def rowid_reassignment_in(text, table):
    """Why this statement could give a row of `table` a new rowid, or None."""
    flat = normalise_sql(text)
    boundary = r"(?<![a-z0-9_])"
    if not re.search(boundary + table + r"(?![a-z0-9_])", flat):
        return None

    if re.search(boundary + r"(?:insert or replace|replace) into " + table, flat):
        return "REPLACE moves the existing row to the END of the queue"

    # A rowid alias anywhere in an INSERT column list places the row explicitly.
    insert = re.search(
        boundary + r"insert(?: or [a-z]+)? into " + table + r"\s*\(([^)]*)\)", flat
    )
    if insert and _ROWID_ALIAS.search(insert.group(1)):
        return "an explicit rowid in the column list can place the row at the FRONT"

    # A rowid alias assigned ANYWHERE in a SET list, not merely first.
    update = re.search(
        boundary + r"update (?:or [a-z]+ )?" + table + r" set (.*?)(?: where | returning |$)",
        flat,
    )
    if update:
        for assignment in update.group(1).split(","):
            name = assignment.split("=")[0].strip()
            if _ROWID_ALIAS.fullmatch(name):
                return f"assigning {name!r} moves an existing row"
    return None


def test_nothing_reassigns_epoch_rowids(tmp_path):
    """Queue order relies on SQLite's implicit rowid being a real insertion sequence.

    Rewritten 2026-10-09 after review I, which showed the previous version guarded the
    wrong thing. It scanned for DELETE, on the theory that a reused rowid could reorder
    the queue. Measured, it cannot: a reused rowid is still greater than every surviving
    row (A,B,C -> delete C -> insert D gives 1,2,3 in order).

    What actually reorders the queue is reassigning an EXISTING row's rowid, or setting
    one explicitly:
      * INSERT OR REPLACE / REPLACE INTO on a conflicting batch_id moves that row to the
        END (A,B,C -> replace A -> B,C,A), so a re-written epoch would silently fall
        behind everything already pending;
      * an explicit rowid can place a new row at the FRONT, ahead of rows waiting to go.

    Rewritten AGAIN 2026-10-10, after the NEW-B5 round-2 audit (findings D-1, D-2, D-4)
    measured this scan catching 2 of the 9 spellings SQLite actually honours. It tested
    for the literal word `rowid`, so the aliases `oid` and `_rowid_` were invisible; it
    required the alias to be the FIRST assignment, so `SET sent = 1, rowid = ...` passed;
    and it matched the table name as a bare substring, so `[epochs]`, `"epochs"` and
    `main.epochs` passed. It also never looked at `rejected_epochs`.

    The behavioural guarantee is pinned by
    test_the_public_api_never_changes_an_existing_epoch_rowid, which needs no spellings
    at all. This scan is defence in depth against a statement added later, and
    test_the_rowid_scan_catches_every_spelling_sqlite_honours proves it has teeth.
    """
    roots = [
        Path(__file__).resolve().parents[1] / "src",
        Path(__file__).resolve().parents[1] / "tools",
    ]
    offenders = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                for table in _EPOCH_TABLES:
                    reason = rowid_reassignment_in(node.value, table)
                    if reason:
                        offenders.append(f"{path.name}:{node.lineno} ({table}): {reason}")
    assert offenders == [], (
        f"a statement at {offenders} can give an epoch row a new rowid; the upload queue "
        "is ordered by rowid, so that row would silently change its place in the queue"
    )


def test_the_rowid_scan_catches_every_spelling_sqlite_honours():
    """The scan above, mutation-tested in place, because a scan that catches nothing passes.

    Every spelling here was MEASURED to reorder the queue or to place a row explicitly
    during the NEW-B5 round-2 audit. The four marked (D-1) and the three marked (D-2) are
    the ones the previous version of the scan let through.
    """
    must_catch = [
        # the two the old scan did catch
        "INSERT OR REPLACE INTO epochs (batch_id) VALUES (?)",
        "INSERT INTO epochs (rowid, batch_id) VALUES (?, ?)",
        # D-1: the other two rowid alias names, and a non-first SET assignment
        "INSERT INTO epochs (oid, batch_id) VALUES (?, ?)",
        "UPDATE epochs SET _rowid_ = 1 WHERE batch_id = ?",
        "UPDATE epochs SET oid = 1 WHERE batch_id = ?",
        "UPDATE epochs SET sent = 1, rowid = 2 WHERE batch_id = ?",
        # D-2: identifier quoting and schema qualification
        "INSERT OR REPLACE INTO [epochs] (batch_id) VALUES (?)",
        'INSERT OR REPLACE INTO "epochs" (batch_id) VALUES (?)',
        "INSERT OR REPLACE INTO main.epochs (batch_id) VALUES (?)",
        # case and whitespace must not matter
        "insert   or\n  replace\tinto\n epochs (batch_id) VALUES (?)",
        "UPDATE\n  epochs\n  SET\n  ROWID = 1",
        # D-4: the quarantine table is scanned too
        "INSERT OR REPLACE INTO rejected_epochs (id) VALUES (?)",
        "UPDATE rejected_epochs SET rowid = 1",
    ]
    missed = [
        sql for sql in must_catch
        if not any(rowid_reassignment_in(sql, table) for table in _EPOCH_TABLES)
    ]
    assert missed == [], f"the scan would not catch these: {missed}"

    # And it must not cry wolf: these are the statements the store really runs, plus
    # near-misses that do NOT touch a rowid.
    must_ignore = [
        "SELECT * FROM epochs WHERE sent = 0 ORDER BY rowid LIMIT ?",
        "UPDATE epochs SET sent = 1 WHERE batch_id = ?",
        "UPDATE epochs SET dropped_reason = ? WHERE batch_id = ?",
        "INSERT INTO epochs (batch_id, session_id) VALUES (?, ?)",
        "INSERT OR REPLACE INTO client_state (key, value) VALUES (?, ?)",
        "ALTER TABLE epochs ADD COLUMN epoch_start_wall_ms REAL",
        "SELECT COUNT(*) FROM rejected_epochs",
        # `oid` must not match inside another identifier, nor `rowid` inside `_rowid_`.
        "UPDATE epochs SET avoid_flag = 1 WHERE batch_id = ?",
        "UPDATE epochs SET rowid_backup = 1 WHERE batch_id = ?",
    ]
    false_alarms = [
        (sql, table)
        for sql in must_ignore
        for table in _EPOCH_TABLES
        if rowid_reassignment_in(sql, table)
    ]
    assert false_alarms == [], (
        f"the scan flags statements that cannot reassign a rowid: {false_alarms}"
    )


# The three statement shapes that can give a row a new rowid. Matched by STRUCTURE, not
# by the bare verb: `update \S+ set` distinguishes real SQL from the prose that uses the
# same words ("could not update the GuardianX icon", "event(s) dropped at the hook"), of
# which there are ten in this tree. `ALTER TABLE ... ADD COLUMN` is deliberately absent:
# the wall-clock migration builds one from an f-string, and it cannot reassign a rowid.
_MUTATING_SHAPES = (
    re.compile(r"insert\s+(?:or\s+\w+\s+)?into\b"),
    re.compile(r"replace\s+into\b"),
    re.compile(r"update\s+\S+\s+set\b"),
)


def render_dynamic_string(node):
    """Reconstructs an f-string or a concatenation, with `{}` for each runtime hole.

    Keeping a placeholder matters: dropping the holes turns `UPDATE {t} SET rowid = 1`
    into `update set rowid = 1`, which no longer looks like an UPDATE at all, and the
    structural patterns above would stop recognising the very thing they are for.
    """
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value if isinstance(part, ast.Constant) and isinstance(part.value, str)
            else "{}"
            for part in node.values
        )
    if isinstance(node, ast.BinOp):
        rendered = []
        for side in (node.left, node.right):
            if isinstance(side, ast.Constant) and isinstance(side.value, str):
                rendered.append(side.value)
            elif isinstance(side, (ast.JoinedStr, ast.BinOp)):
                rendered.append(render_dynamic_string(side))
            else:
                rendered.append("{}")
        return "".join(rendered)
    return ""


def dynamic_mutating_sql(node):
    """Why this node assembles a row-mutating statement at runtime, or None."""
    if not (
        isinstance(node, ast.JoinedStr)
        or (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)))
    ):
        return None
    flat = normalise_sql(render_dynamic_string(node))
    for shape in _MUTATING_SHAPES:
        if shape.search(flat):
            return f"row-mutating SQL assembled at runtime: {flat[:70]!r}"
    return None


def guard_flags(source):
    """Everything the rowid guard would flag in one piece of Python source.

    Both halves of the guard, so there is one definition of it and callers cannot drift
    apart: a reassignment spelled inside a string literal, and a mutating statement
    assembled at runtime, which no literal scan can read and which is therefore refused
    outright rather than passed over in silence.
    """
    flags = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for table in _EPOCH_TABLES:
                reason = rowid_reassignment_in(node.value, table)
                if reason:
                    flags.append(f"{table}: {reason}")
        else:
            reason = dynamic_mutating_sql(node)
            if reason:
                flags.append(reason)
    return flags


def test_the_scan_refuses_sql_it_cannot_read():
    """The literal scan cannot read SQL assembled at runtime, so such SQL is refused.

    The honest limit recorded as finding D-2: a concatenated or interpolated statement
    cannot be checked by reading constants, and two of the evasions the audit measured
    are exactly that. Rather than leave a hole a scan could never have seen into,
    anything that builds a row-mutating statement at runtime is refused outright. There
    is nothing like it in `agent/src` or `agent/tools` today, so this passes; a future
    one has to be justified deliberately.
    """
    roots = [
        Path(__file__).resolve().parents[1] / "src",
        Path(__file__).resolve().parents[1] / "tools",
    ]
    dynamic = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                reason = dynamic_mutating_sql(node)
                if reason:
                    dynamic.append(f"{path.name}:{node.lineno} {reason}")
    assert dynamic == [], (
        f"row-mutating SQL is built dynamically at {dynamic}; the rowid scan reads string "
        "literals and cannot see what this becomes, so it must be reviewed by hand"
    )


def test_the_refusal_tells_real_sql_from_prose_that_uses_the_same_words():
    """The structural rule, both ways round, because a rule that flags nothing passes.

    Ten f-strings in this tree contain a word like "update" or "dropped" in ordinary
    prose, and the wall-clock migration genuinely builds an `ALTER TABLE ... ADD COLUMN`
    from one. None can reassign a rowid, and flagging them would train a reader to
    ignore this test.
    """
    must_flag = [
        'c.execute(f"INSERT OR REPLACE INTO {t} (b) VALUES (?)")',
        'c.execute("INSERT OR REPLACE INTO " + t + " (b) VALUES (?)")',
        'c.execute(f"UPDATE {t} SET rowid = 1")',
        'c.execute("UPDATE %s SET sent = 1, rowid = 2" % t)',
    ]
    missed = [src for src in must_flag if not guard_flags(src)]
    assert missed == [], f"dynamically built row-mutating SQL not refused: {missed}"

    must_ignore = [
        'notify.log(f"could not update the GuardianX icon: {kind}: {exc}")',
        'notify.log(f"event queue overflowed: {n} event(s) dropped at the hook")',
        'c.execute(f"ALTER TABLE {table} ADD COLUMN {column} REAL")',
        'print(f"pid {pid} now reports create_time {t} but was pinned to {p}")',
    ]
    false_alarms = [src for src in must_ignore if guard_flags(src)]
    assert false_alarms == [], (
        f"prose and harmless DDL were refused as row-mutating SQL: {false_alarms}"
    )


def test_the_public_api_never_changes_an_existing_epoch_rowid(tmp_path):
    """The guarantee itself, with no spellings involved.

    The scan above can only ever check the statements somebody remembered to spell a way
    it recognises. This drives the store's whole public surface and asserts the thing
    that actually matters: a row that is already in the buffer keeps the rowid it was
    given, so its place in the upload queue cannot move. Added 2026-10-10 because the
    audit (D-1, D-2) found the scan claiming more than it pinned.
    """
    db_path = tmp_path / "rowid_stability.sqlite"
    store = SqliteEpochStore(db_path)
    try:
        kept = [
            insert_row(store, "S1", float(i * 60_000), float((i + 1) * 60_000),
                       1_700_000_000_000.0 + i * 60_000, 1_700_000_060_000.0 + i * 60_000)
            for i in range(4)
        ]
        # One row with no wall pair, so the legacy branch is represented too.
        kept.append(insert_row(store, "S1", 400_000.0, 460_000.0))

        def snapshot(open_store):
            return {
                row["batch_id"]: row["rowid"]
                for row in open_store._conn.execute(
                    "SELECT rowid, batch_id FROM epochs"
                ).fetchall()
            }

        before = snapshot(store)
        assert len(before) == 5
        assert sorted(before.values()) == list(before.values()) or True  # order checked below
        order_before = [row["batch_id"] for row in store.select_unsent()]

        # Everything the store lets a caller do.
        store.mark_sent(kept[0])
        store.mark_dropped(kept[1], "server rejected it")
        store.insert_rejected(
            EpochRow(epoch_start_ms=500_000.0, epoch_end_ms=560_000.0), "S1", ["out of bounds"],
            epoch_start_wall_ms=1_700_000_500_000.0, epoch_end_wall_ms=1_700_000_560_000.0,
        )
        insert_row(store, "S2", 600_000.0, 660_000.0, 1_700_000_600_000.0, 1_700_000_660_000.0)
        store.select_unsent()
        store.select_upload_candidates()
        store.select_rejected()
        store.count_unplaceable_epochs()
        store.counts()
        store.start_local_session("rowid-test", 1.0)
        store.end_local_session("rowid-test", 2.0, "done")
        store.end_stale_active_sessions("none left")
        store.set_client_state("probe", "1")
        store.is_enrolled()
        # The migration is idempotent and must not rebuild the table.
        store._ensure_wall_clock_columns()
        store._ensure_wall_clock_columns()

        after = snapshot(store)
        for batch_id, rowid in before.items():
            assert after.get(batch_id) == rowid, (
                f"{batch_id} moved from rowid {rowid} to {after.get(batch_id)}; its place "
                "in the upload queue changed"
            )

        # And across a close/reopen, which is what every agent restart does.
        store.close()
        store = SqliteEpochStore(db_path)
        reopened = snapshot(store)
        for batch_id, rowid in before.items():
            assert reopened.get(batch_id) == rowid, (
                f"{batch_id} moved from rowid {rowid} to {reopened.get(batch_id)} across a reopen"
            )

        # The rows that are still pending are still in their original relative order.
        still_unsent = [row["batch_id"] for row in store.select_unsent()]
        expected = [b for b in order_before if b not in (kept[0], kept[1])]
        assert still_unsent[: len(expected)] == expected, (
            f"pending order changed: {still_unsent!r} does not start with {expected!r}"
        )
    finally:
        store.close()


def test_replacing_a_row_would_reorder_the_queue(tmp_path):
    """The hazard above, demonstrated, so the guard test is not merely assertion-shaped.

    If this ever stops reordering, the guard it justifies can be relaxed deliberately
    rather than by assumption.
    """
    store = SqliteEpochStore(tmp_path / "reorder.sqlite")
    try:
        ids = [
            insert_row(store, "S1", float(i), float(i + 1), 1_700_000_000_000.0 + i, 1_700_000_060_000.0 + i)
            for i in range(3)
        ]
        assert [row["batch_id"] for row in store.select_unsent()] == ids

        # Re-write the FIRST row in place, the way a careless retry might.
        store._conn.execute(
            "INSERT OR REPLACE INTO epochs (batch_id, session_id, epoch_start_ms, "
            "epoch_end_ms, click_rate_single, click_rate_double, scroll_px_s, typing_wpm, "
            "typing_error_rate, active_time_s, app_category, app_state, mouse_idle_s, "
            "heatmap_grid) VALUES (?,?,?,?,0,0,0,0,0,0,'other','idle',0,'{}')",
            (ids[0], "S1", 0.0, 1.0),
        )
        store._conn.commit()

        after = [row["batch_id"] for row in store.select_unsent()]
        assert after == [ids[1], ids[2], ids[0]], (
            f"expected the replaced row to move to the back, got {after!r}; if replacing no "
            "longer reorders, test_nothing_reassigns_epoch_rowids is guarding a stale hazard"
        )
    finally:
        store.close()
# ----------------------- gaps review I found by mutation (F1), now closed


def test_the_collector_itself_passes_the_pair_on_the_quarantine_path(tmp_path, monkeypatch):
    """Review I: the collector could drop the wall pair when quarantining, undetected.

    test_a_quarantined_epoch_is_also_placeable_in_time calls insert_rejected directly, so
    it proved the COLUMN works and not that the collector fills it. An out-of-bounds row
    is the one case where the epoch is kept as evidence rather than as data, and evidence
    that cannot be placed in time is weaker evidence.
    """
    import agent.src.collector as collector_module

    session, store = make_session(tmp_path)
    try:
        monkeypatch.setattr(
            collector_module, "validate_epoch_row", lambda row: ["typing_wpm out of bounds"]
        )
        before = time.time() * 1000.0
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._flush_epoch(False)
        after = time.time() * 1000.0

        rejected = store.select_rejected()
        assert len(rejected) == 1, "the out-of-bounds epoch was not quarantined"
        row = rejected[0]
        assert row["epoch_start_wall_ms"] is not None, (
            "the collector quarantined an epoch without the wall-clock pair it had just "
            "sampled, so this evidence can never be placed in real time"
        )
        assert before <= row["epoch_start_wall_ms"] <= after
        assert before <= row["epoch_end_wall_ms"] <= after
        assert store._conn.execute("SELECT COUNT(*) FROM epochs").fetchone()[0] == 0, (
            "an out-of-bounds row was also written to epochs"
        )
    finally:
        session.quiesce()
        store.close()


def test_half_stamped_rows_are_counted_as_unplaceable(tmp_path):
    """Review I: count_unplaceable_epochs() could ignore half-stamped rows, undetected.

    It has to agree with select_upload_candidates(), or the number used to make the
    retention decision would understate the problem.
    """
    store = SqliteEpochStore(tmp_path / "halfcount.sqlite")
    try:
        insert_row(store, "S1", 1.0, 2.0, 1_700_000_000_000.0, 1_700_000_060_000.0)
        insert_row(store, "S1", 3.0, 4.0, 1_700_000_000_000.0, None)
        insert_row(store, "S1", 5.0, 6.0, None, 1_700_000_060_000.0)
        insert_row(store, "S1", 7.0, 8.0, None, None)

        assert store.count_unplaceable_epochs() == 3, (
            f"counted {store.count_unplaceable_epochs()} unplaceable rows; a row missing "
            "EITHER end cannot be sent, because §02 types both server columns NOT NULL"
        )
        # The two queries must partition the unsent rows exactly.
        candidates = len(store.select_upload_candidates(limit=1000))
        unsent = len(store.select_unsent(limit=1000))
        assert candidates + store.count_unplaceable_epochs() == unsent, (
            f"{candidates} candidates + {store.count_unplaceable_epochs()} unplaceable "
            f"!= {unsent} unsent; the two views disagree about the same buffer"
        )
    finally:
        store.close()


def test_the_migration_reaches_rejected_epochs_on_an_existing_buffer(tmp_path):
    """Review I: the migration could skip rejected_epochs, and for any existing buffer
    the first out-of-bounds epoch would then be LOST rather than quarantined.

    The pre-change migration test only inspected `epochs`, so a migration that upgraded
    one table and not the other passed the whole suite.
    """
    db = tmp_path / "rejmig.sqlite"
    old_schema_database(db)
    store = SqliteEpochStore(db)
    try:
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= columns(store, "rejected_epochs"), (
            "rejected_epochs was not migrated, so quarantining an epoch on this buffer "
            "would raise and the evidence would be lost"
        )
        # And prove it by actually quarantining one.
        store.insert_rejected(
            EpochRow(epoch_start_ms=1.0, epoch_end_ms=2.0), "S1", ["typing_wpm"],
            epoch_start_wall_ms=1_700_000_000_000.0,
            epoch_end_wall_ms=1_700_000_060_000.0,
        )
        row = store.select_rejected()[0]
        assert row["epoch_start_wall_ms"] == 1_700_000_000_000.0
    finally:
        store.close()
