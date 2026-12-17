"""Local durable epoch buffer (Build Spec §01, §07).

Every epoch is written here the moment it is computed, with `sent = 0`, and is
only marked sent once the server has acknowledged it. That ordering is the
whole point: PROJECT_CONTEXT §5 promises that a crash or a closed laptop lid
costs at most the last minute of data, and that promise is only kept if the row
reaches durable storage before anything is attempted over the network.

Columns mirror `raw_epochs` in Build Spec §02, plus the two the agent needs
locally: `batch_id` (the idempotency key the server dedupes on, §07) and
`sent`. Nullability follows §02 exactly — `ram_pct` and `keyboard_latency_ms`
are nullable, everything else is not — so a value that could not legally be
stored server-side cannot be stored here either and quietly ship later.

The bounds CHECKs from §02 are deliberately mirrored as SQLite CHECK
constraints. The Directive's banned-shortcuts table calls removing a CHECK to
unblock testing a way of making it enforced nowhere; the same reasoning says
the local buffer should refuse a row the server would reject, at the moment it
is produced, rather than at flush time when the context is gone.
"""

import datetime
import glob
import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from .precision import POLICY, round_half_up, rounded_measurements
from ..session_ids import batch_id_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS epochs (
    batch_id            TEXT PRIMARY KEY,
    session_id          TEXT NOT NULL,
    -- Monotonic (perf_counter) boundaries. Every feature built from them is a
    -- DIFFERENCE, so this clock must stay monotonic (NEW-B5, 2026-10-09).
    epoch_start_ms      REAL NOT NULL,
    epoch_end_ms        REAL NOT NULL,
    -- Wall clock sampled at the SAME logical boundaries, as UTC Unix epoch
    -- milliseconds, so an epoch can be placed in real time (§02 raw_epochs
    -- epoch_start/epoch_end are TIMESTAMPTZ). Nullable on purpose: NULL means the
    -- boundary was never observed, and is never replaced by an inferred value.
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

-- Quarantine for epochs that failed bounds validation, so an out-of-spec value
-- is neither clamped into range nor silently dropped. The whole row is kept as
-- JSON alongside the reason, because a rejected row with no evidence is the
-- same as a row that vanished.
CREATE TABLE IF NOT EXISTS rejected_epochs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     TEXT NOT NULL,
    epoch_start_ms REAL NOT NULL,
    -- Same pair as epochs, same nullability, same reason: quarantine evidence
    -- that cannot be placed in time is weaker evidence (NEW-B5).
    epoch_start_wall_ms REAL,
    epoch_end_wall_ms   REAL,
    reasons        TEXT NOT NULL,
    row_json       TEXT NOT NULL,
    rejected_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Key-value store for client lifecycle state (enrollment, preferences).
-- Persists flags across agent restarts.
CREATE TABLE IF NOT EXISTS client_state (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# Created lazily only at Start Session (Decision 11).
# Never named 'sessions' to avoid colliding with the server-side table in §02.
#
# Dated note 2026-10-08 (decision D12): started_at_ms and ended_at_ms hold WALL-CLOCK
# Unix epoch milliseconds. They held time.perf_counter() * 1000 until this date, which
# is uptime and not a time at all -- it measured 1348278610.06 on the development host.
# Two things made that wrong rather than merely odd: §02 types sessions.started_at as
# TIMESTAMPTZ and §05's POST /v1/sessions/start takes started_at (and /{id}/end takes
# ended_at), and Stage 1 buffers on the device and ships later, so this row is the only
# source for both. Rows written before this date carry the old meaning; they are Phase 2
# development rows that were never sent anywhere.
#
# Corrected 2026-10-09 (NEW-B5): this note used to add that perf_counter "restarts in
# every process", which made ORDER BY started_at_ms meaningless across restarts.
# Measured, that is wrong -- time.get_clock_info('perf_counter') reports
# QueryPerformanceCounter() and two separate processes returned 15100.7 s against
# 15101.2 s of system uptime, so the counter is BOOT relative on this platform, not
# process relative. It is comparable across processes within one boot and resets across
# a reboot, and CPython documents the reference point as undefined, so boot-origin is an
# implementation detail rather than a guarantee. The conclusion for these two columns is
# unchanged; see select_unsent() for the ordering consequence, which is real.
LOCAL_SESSIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS local_sessions (
    session_id      TEXT PRIMARY KEY,
    started_at_ms   REAL NOT NULL,
    ended_at_ms     REAL,
    status          TEXT NOT NULL CHECK (status IN ('active', 'ended')),
    device_id       TEXT,
    ended_reason    TEXT
);
"""

# RC3 (2026-10-19): the buffer carries a schema version in PRAGMA user_version.
#   0  rc.2 and every earlier buffer (unversioned): long float tails, no readable views.
#   1  rc.3: measured values stored to the places in precision.POLICY, and the readable views below.
#   >1 written by a newer agent: left alone.
# Rounded numbers are stored (not only displayed) because the owner wants the database itself to be
# readable. Timestamps are NOT rounded; the views turn them into dates and durations. The migration
# from 0 to 1 rounds the existing rows once, after a verified backup, in one transaction.
BUFFER_SCHEMA_VERSION = 1

# Plain SQLite only (no user functions, no JSON1), so any database viewer can open them.
#   buffer_seq        the row's position in the upload queue (rowid)
#   epoch_*_utc       the epoch's start / end as UTC ISO-8601, from the WALL-CLOCK columns (NULL if never observed)
#   wall_duration_s   end - start of those wall-clock instants, seconds
#   epoch_duration_s  end - start of the MONOTONIC columns, seconds (the duration the features were built from)
#   session_offset_s  seconds from the session's first stored epoch (monotonic clock) - NOT a date; epoch_start_ms
#                     is perf_counter time, boot-relative, and means nothing as a date
#   clicks_*          counts (stored as REAL 5.0, shown as whole numbers)
#   typing_error_pct  typing_error_rate (a 0-1 fraction) as a percentage, two decimals
#   upload_state      'pending' / 'sent' / 'dropped'
# Column notes the names do not carry: ram_pct is the FOREGROUND APP's share of system memory, not total memory use;
# keyboard_latency_ms is the mean key HOLD time (key-up minus key-down); mouse_idle_s is the longest gap without
# pointer movement and can be a little over 60 because an epoch lasts about 60.03 s; scroll_px_s is nominal pixels
# (wheel notches x lines per notch x 20 px) per second of input-active time.
EPOCHS_VIEW = """
CREATE VIEW IF NOT EXISTS epochs_readable AS
SELECT
    e.rowid AS buffer_seq,
    e.batch_id,
    e.session_id,
    strftime('%Y-%m-%dT%H:%M:%fZ', e.epoch_start_wall_ms / 1000.0, 'unixepoch') AS epoch_start_utc,
    strftime('%Y-%m-%dT%H:%M:%fZ', e.epoch_end_wall_ms / 1000.0, 'unixepoch') AS epoch_end_utc,
    round((e.epoch_end_wall_ms - e.epoch_start_wall_ms) / 1000.0, 2) AS wall_duration_s,
    round((e.epoch_end_ms - e.epoch_start_ms) / 1000.0, 2) AS epoch_duration_s,
    round((e.epoch_start_ms - MIN(e.epoch_start_ms) OVER (PARTITION BY e.session_id)) / 1000.0, 2) AS session_offset_s,
    CAST(e.click_rate_single AS INTEGER) AS clicks_single,
    CAST(e.click_rate_double AS INTEGER) AS clicks_double,
    round(e.scroll_px_s, 2) AS scroll_px_s,
    round(e.typing_wpm, 2) AS typing_wpm,
    round(e.typing_error_rate * 100.0, 2) AS typing_error_pct,
    round(e.active_time_s, 2) AS active_time_s,
    round(e.ram_pct, 2) AS ram_pct,
    e.app_category,
    e.app_state,
    round(e.keyboard_latency_ms, 2) AS keyboard_latency_ms,
    round(e.mouse_idle_s, 2) AS mouse_idle_s,
    e.heatmap_grid,
    e.sensor_integrity_flag,
    e.integrity_reasons,
    CASE WHEN e.dropped_reason IS NOT NULL THEN 'dropped' WHEN e.sent = 1 THEN 'sent' ELSE 'pending' END AS upload_state,
    e.dropped_reason
FROM epochs e
"""

# rejected_epochs.rejected_at is SQLite's datetime('now'): UTC, with no zone marker in the text.
REJECTED_VIEW = """
CREATE VIEW IF NOT EXISTS rejected_epochs_readable AS
SELECT
    r.id,
    r.session_id,
    strftime('%Y-%m-%dT%H:%M:%SZ', r.rejected_at) AS rejected_at_utc,
    strftime('%Y-%m-%dT%H:%M:%fZ', r.epoch_start_wall_ms / 1000.0, 'unixepoch') AS epoch_start_utc,
    strftime('%Y-%m-%dT%H:%M:%fZ', r.epoch_end_wall_ms / 1000.0, 'unixepoch') AS epoch_end_utc,
    r.reasons,
    r.row_json
FROM rejected_epochs r
"""

# Created together with the local_sessions table (which exists only after the first Start Session, Decision 11).
# Rows written before decision D12 hold perf_counter time, not Unix time; a value below the year 2000 in Unix
# milliseconds is treated as that, shown as NULL, and labelled in time_basis.
SESSIONS_VIEW = """
CREATE VIEW IF NOT EXISTS local_sessions_readable AS
SELECT
    s.session_id,
    CASE WHEN s.started_at_ms >= 946684800000 THEN strftime('%Y-%m-%dT%H:%M:%fZ', s.started_at_ms / 1000.0, 'unixepoch') END AS started_utc,
    CASE WHEN s.ended_at_ms >= 946684800000 THEN strftime('%Y-%m-%dT%H:%M:%fZ', s.ended_at_ms / 1000.0, 'unixepoch') END AS ended_utc,
    CASE WHEN s.started_at_ms >= 946684800000 AND s.ended_at_ms >= 946684800000
         THEN round((s.ended_at_ms - s.started_at_ms) / 1000.0, 2) END AS duration_s,
    CASE WHEN s.started_at_ms >= 946684800000 THEN 'wall_clock' ELSE 'legacy_monotonic_pre_D12' END AS time_basis,
    s.status,
    s.ended_reason,
    s.device_id
FROM local_sessions s
"""

# Tables whose content the migration must leave exactly as it found it (epochs is checked column by column).
_DUMP_TABLES = ("epochs", "rejected_epochs", "client_state", "local_sessions")

# N9 (security remediation 2026-10-21, owner decision O-1; Policy P09 and P15): per-epoch integrity facts, in their
# own nullable columns on BOTH epoch tables ("every stored record"). Added the way the NEW-B5 wall-clock columns were
# (additive, idempotent, no schema-version bump, nothing back-filled): NULL means "not measured", which is the truthful
# value for every row written before these columns existed. They are not features (feature_spec.yaml is unchanged)
# and they do NOT raise sensor_integrity_flag, whose documented meaning stays "events were lost or miscounted"
# (proposal question Q7, recommendation applied). The training rule over them is the epochs_integrity_readable view.
#   injected_event_count  events Windows marked injected (LLKHF_/LLMHF_INJECTED), counted at enqueue
#   clock_drift_ms        (wall-clock duration - monotonic duration) of the epoch; NULL if the wall start was not observed
#   clock_flag            1 when |clock_drift_ms| > measurement_settings.CLOCK_DRIFT_TOLERANCE_MS
#   protected_pause_ms    how long collection was paused for a protected context (P15) during the epoch
#   settings_hash         SHA-256 of the canonical measurement settings; the JSON is in measurement_settings
INTEGRITY_COLUMNS = (
    ("injected_event_count", "INTEGER CHECK (injected_event_count >= 0)"),
    ("clock_drift_ms", "REAL"),
    ("clock_flag", "INTEGER CHECK (clock_flag IN (0, 1))"),
    ("protected_pause_ms", "REAL CHECK (protected_pause_ms >= 0)"),
    ("settings_hash", "TEXT"),
)
INTEGRITY_COLUMN_NAMES = tuple(name for name, _decl in INTEGRITY_COLUMNS)

MEASUREMENT_SETTINGS_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS measurement_settings ("
    "settings_hash TEXT PRIMARY KEY, settings_json TEXT NOT NULL, first_seen_wall_ms REAL)"
)

# training_eligible: 1 only when every fact was measured and none disqualifies the minute (P09: injected input and
# clock disagreement excluded; P15 pauses excluded; sensor faults excluded as before). 0 otherwise -- INCLUDING when
# any fact is NULL ("not measured", e.g. every row written before the N9 columns existed): owner decision Q8,
# 2026-10-22, unknown is excluded from training. The NULL facts stay visible in the other columns, so "unknown" can
# still be told apart from "disqualified" by whoever reads the view.
INTEGRITY_VIEW = """
CREATE VIEW IF NOT EXISTS epochs_integrity_readable AS
SELECT
    e.rowid AS buffer_seq,
    e.batch_id,
    e.session_id,
    e.sensor_integrity_flag,
    e.injected_event_count,
    round(e.clock_drift_ms, 2) AS clock_drift_ms,
    e.clock_flag,
    round(e.protected_pause_ms, 2) AS protected_pause_ms,
    e.settings_hash,
    CASE
        WHEN e.injected_event_count IS NULL OR e.clock_flag IS NULL OR e.protected_pause_ms IS NULL
             OR e.settings_hash IS NULL THEN 0
        WHEN e.sensor_integrity_flag = 0 AND e.injected_event_count = 0 AND e.clock_flag = 0
             AND e.protected_pause_ms = 0 THEN 1
        ELSE 0
    END AS training_eligible
FROM epochs e
"""


# The SELECT of a CREATE VIEW statement with whitespace collapsed, so a stored definition and the code's can be compared.
# Takes the statement text; returns a str.
def _view_body(create_sql):
    return " ".join(create_sql.split("epochs_integrity_readable AS", 1)[-1].split())


# The agent's local epoch buffer, backed by SQLite.
#
# Note on the 0-60 bounds: Build Spec §06 bounds active_time_s and mouse_idle_s
# at 0-60, which is only correct while EPOCH_LENGTH_SECONDS is 60, and §08
# calls that value configurable and A/B's it at 30/60/120 during the pilot.
# The local CHECKs therefore enforce ">= 0" only. The upper bound is a real
# unresolved conflict between §06 and §08 and is recorded in PHASE_LOG for
# resolution before Phase 3 wires server-side validation — it is not quietly
# decided here.
# Security remediation 2026-10-21 (finding N7; Policy P04 "The software SHALL verify consent before touching any
# participant file, including database upgrades"). The consent facts live in this buffer's client_state, so they
# are read FIRST through probe_client_state() -- a read-only connection that writes nothing to the buffer -- and
# only a buffer whose consent is valid is opened normally (schema script, wall-clock columns, the v0 -> v1
# migration and its backup). A buffer whose consent is not valid is opened with defer_upgrade=True: client_state
# can be read and the new agreement written, nothing else is created, altered, migrated or backed up, and
# complete_upgrade() runs the deferred work once the agreement is valid (AppShell.authorize_home). A new buffer
# (no file yet) holds no participant data and is created normally.
CONSENT_PROBE_KEYS = ("consent_version", "consent_agreed_at", "consent_install_id", "enrollment")


# Reads a few client_state facts without opening the buffer for writing (N7). Takes the buffer path and the keys;
# returns {key: value} for the keys present, or None when no buffer file exists. Raises sqlite3.Error when the file
# cannot be read (the caller treats that as "consent not verifiable"). The main file is opened with SQLite's
# read-only URI mode, so it is never written; SQLite may create its -wal/-shm companion files to read a WAL
# buffer, and any it created empty for this read are removed again.
def probe_client_state(db_path, keys=CONSENT_PROBE_KEYS):
    path = Path(db_path)
    if not path.exists():
        return None
    companions = [Path(str(path) + suffix) for suffix in ("-wal", "-shm")]
    existed = {c: c.exists() for c in companions}
    facts = {}
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
        try:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'client_state'"
            ).fetchone()
            if has_table:
                for key in keys:
                    row = conn.execute("SELECT value FROM client_state WHERE key = ?", (str(key),)).fetchone()
                    if row is not None:
                        facts[key] = row[0]
        finally:
            conn.close()
    finally:
        wal = companions[0]
        if not existed[wal] and wal.exists():
            try:
                created_empty = wal.stat().st_size == 0
            except OSError:
                created_empty = False
            if created_empty:
                for companion in companions:
                    if not existed[companion]:
                        try:
                            companion.unlink()
                        except OSError:
                            pass
    return facts


# The five N9 values in INTEGRITY_COLUMNS order. Takes the facts dict or None; returns a tuple (missing = None).
def _integrity_values(facts):
    facts = facts or {}
    return tuple(facts.get(name) for name in INTEGRITY_COLUMN_NAMES)


class SqliteEpochStore:
    def __init__(self, db_path, defer_upgrade=False):
        from pathlib import Path

        self._db_path = str(db_path)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        # N7: deferral only means something for a buffer that already exists; a new one holds no participant data.
        self.upgrade_deferred = bool(defer_upgrade) and Path(self._db_path).exists()
        # One connection PER THREAD, not one shared connection.
        #
        # This used to be a single sqlite3 connection opened with
        # check_same_thread=False and used from every thread that writes: the
        # epoch thread inserting rows, the tray thread ending a session on End
        # Session or Quit, and the Ruling A shutdown thread flushing the final
        # partial epoch. Two of those committing at once on one connection
        # raises `sqlite3.OperationalError: not an error` from commit() --
        # observed on 2026-09-16 in roughly one run in seven of
        # test_re_registration_retry_fails_ends_session_and_flags_epoch, which
        # is the same collision the participant would hit at the moment a
        # session ends, costing the final epoch. WAL handles concurrent
        # connections properly; one connection used concurrently is simply
        # misuse of the driver.
        self._local = threading.local()
        self._connections = []
        self._connections_lock = threading.Lock()
        if self.upgrade_deferred:
            # N7: only client_state is reachable until the agreement is valid. Every buffer since 2026-10-08 has
            # the table, so this normally creates nothing; it exists so that recording a new agreement works on
            # an older one. No other table, column, view, migration or backup is touched here.
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS client_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, "
                "updated_at TEXT NOT NULL DEFAULT (datetime('now')))"
            )
            self.schema_status = {"from": None, "to": BUFFER_SCHEMA_VERSION, "result": "deferred", "backup": None,
                                  "error": None, "seconds": None}
            return
        self._open_fully()

    # Runs the work deferred by defer_upgrade=True, once the agreement is valid (N7). Takes nothing; returns the
    # schema status dict. Idempotent: on a store that was opened normally it only returns the existing status.
    def complete_upgrade(self):
        if self.upgrade_deferred:
            self._open_fully()
            self.upgrade_deferred = False
        return self.schema_status

    # The normal open: schema, wall-clock columns, migration (and its backup). Takes nothing; returns nothing.
    def _open_fully(self):
        # Was there already an epochs table (an rc.2 or earlier buffer) before this open created one?
        self._preexisting = (
            self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'epochs'"
            ).fetchone()
            is not None
        )
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._ensure_wall_clock_columns()
        # What the schema migration did, for the lifecycle log: {"from", "to", "result", "backup", "error"}.
        self.schema_status = self._migrate()
        # N9 (2026-10-21): the integrity columns are added only to a buffer at the current schema version -- never
        # before the RC3 migration (whose verification and failure guarantees cover the buffer exactly as found) and
        # never to a buffer a failed migration left at version 0 (it keeps collecting through the original INSERT, and
        # its integrity facts are simply not stored there: NULL-equivalent, "not measured").
        self._has_integrity_columns = False
        if self._conn.execute("PRAGMA user_version").fetchone()[0] == BUFFER_SCHEMA_VERSION:
            self._ensure_integrity_columns()
            self._has_integrity_columns = True

    # Returns this thread's connection, opening it on first use.
    # Takes nothing; returns a sqlite3.Connection.
    @property
    def _conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        # timeout leaves SQLite's own busy handler to wait out a concurrent
        # writer rather than raising immediately.
        conn = sqlite3.connect(self._db_path, check_same_thread=False, timeout=30.0)
        conn.row_factory = sqlite3.Row
        # WAL survives a process kill better than the default rollback journal,
        # which is the failure this buffer exists for.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        self._local.conn = conn
        with self._connections_lock:
            self._connections.append(conn)
        return conn

    # Writes one epoch row, unsent. Takes an EpochRow and the session id;
    # returns the generated batch_id string.
    #
    # Commits immediately. Batching commits would be faster and would also mean
    # losing the very minute this buffer exists to protect.
    #
    # integrity_facts (N9, 2026-10-21): an optional dict over INTEGRITY_COLUMN_NAMES; a missing key is stored as NULL
    # ("not measured"). Passed in, like the wall-clock values, because EpochRow is the feature-maths contract.
    def insert_epoch(
        self, epoch_row, session_id, epoch_start_wall_ms=None, epoch_end_wall_ms=None, integrity_facts=None
    ):
        batch_id = self._next_batch_id(session_id)
        # Continuous measurements are stored to the places in precision.POLICY (RC3). Validation has
        # already run on the raw values, and the caller's EpochRow is not changed.
        measured = rounded_measurements(epoch_row)
        if not getattr(self, "_has_integrity_columns", False):
            return self._insert_epoch_without_integrity(batch_id, epoch_row, session_id, epoch_start_wall_ms,
                                                        epoch_end_wall_ms, measured)
        self._conn.execute(
            """
            INSERT INTO epochs (
                batch_id, session_id, epoch_start_ms, epoch_end_ms,
                epoch_start_wall_ms, epoch_end_wall_ms,
                click_rate_single, click_rate_double, scroll_px_s, typing_wpm,
                typing_error_rate, active_time_s, ram_pct, app_category,
                app_state, keyboard_latency_ms, mouse_idle_s, heatmap_grid,
                sensor_integrity_flag, integrity_reasons, sent,
                injected_event_count, clock_drift_ms, clock_flag, protected_pause_ms, settings_hash
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?)
            """,
            (
                batch_id,
                str(session_id),
                epoch_row.epoch_start_ms,
                epoch_row.epoch_end_ms,
                # Passed in rather than read off epoch_row, deliberately: EpochRow and
                # features/epoch.py are the feature-maths contract and stay untouched by
                # NEW-B5. None means the boundary was never observed.
                epoch_start_wall_ms,
                epoch_end_wall_ms,
                epoch_row.click_rate_single,
                epoch_row.click_rate_double,
                measured["scroll_px_s"],
                measured["typing_wpm"],
                measured["typing_error_rate"],
                measured["active_time_s"],
                measured["ram_pct"],
                epoch_row.app_category,
                epoch_row.app_state,
                measured["keyboard_latency_ms"],
                measured["mouse_idle_s"],
                # Sparse encoding preserved: only non-zero cells, JSON object
                # keyed by cell index, matching §02's JSONB column.
                json.dumps({str(k): v for k, v in epoch_row.heatmap_grid.items()}),
                1 if epoch_row.sensor_integrity_flag else 0,
                json.dumps(epoch_row.integrity_reasons),
                *_integrity_values(integrity_facts),
            ),
        )
        self._conn.commit()
        return batch_id

    # The original (pre-N9) INSERT, for a buffer without the integrity columns (left at version 0 by a failed
    # migration). Takes what insert_epoch computed; returns the batch_id.
    # The next batch id of a session (owner decision 2026-12-03): "<session id>-M<minute number>", the number being one
    # more than the minutes already saved for that session, moved on past any id already present (rows are never
    # deleted one by one, but the PRIMARY KEY must not be the thing that catches a repeat: a failed insert loses the
    # minute). Takes the session id; returns a str. Runs on the epoch thread, the buffer's only writer of epochs.
    def _next_batch_id(self, session_id):
        sid = str(session_id)
        number = self._conn.execute("SELECT COUNT(*) FROM epochs WHERE session_id = ?", (sid,)).fetchone()[0] + 1
        while self._conn.execute("SELECT 1 FROM epochs WHERE batch_id = ?", (batch_id_for(sid, number),)).fetchone():
            number += 1
        return batch_id_for(sid, number)

    def _insert_epoch_without_integrity(self, batch_id, epoch_row, session_id, epoch_start_wall_ms,
                                        epoch_end_wall_ms, measured):
        self._conn.execute(
            """
            INSERT INTO epochs (
                batch_id, session_id, epoch_start_ms, epoch_end_ms,
                epoch_start_wall_ms, epoch_end_wall_ms,
                click_rate_single, click_rate_double, scroll_px_s, typing_wpm,
                typing_error_rate, active_time_s, ram_pct, app_category,
                app_state, keyboard_latency_ms, mouse_idle_s, heatmap_grid,
                sensor_integrity_flag, integrity_reasons, sent
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)
            """,
            (
                batch_id, str(session_id), epoch_row.epoch_start_ms, epoch_row.epoch_end_ms,
                epoch_start_wall_ms, epoch_end_wall_ms,
                epoch_row.click_rate_single, epoch_row.click_rate_double, measured["scroll_px_s"],
                measured["typing_wpm"], measured["typing_error_rate"], measured["active_time_s"],
                measured["ram_pct"], epoch_row.app_category, epoch_row.app_state,
                measured["keyboard_latency_ms"], measured["mouse_idle_s"],
                json.dumps({str(k): v for k, v in epoch_row.heatmap_grid.items()}),
                1 if epoch_row.sensor_integrity_flag else 0,
                json.dumps(epoch_row.integrity_reasons),
            ),
        )
        self._conn.commit()
        return batch_id

    # Returns unsent rows in the order they were written. Takes an optional limit;
    # returns a list of sqlite3.Row.
    #
    # ORDERED BY rowid, NOT BY EITHER CLOCK (NEW-B5, 2026-10-09). This was
    # `ORDER BY epoch_start_ms`, which is wrong both ways round:
    #   * epoch_start_ms is monotonic and, measured on the development host, BOOT
    #     relative (QueryPerformanceCounter). After a reboot it restarts near zero, so a
    #     later boot's rows sort ahead of an earlier boot's rows that are still waiting
    #     to be sent.
    #   * the wall-clock columns cannot order the queue either: a backward clock change
    #     would move newer rows behind older ones.
    # SQLite's implicit rowid is the one genuinely persistent insertion sequence
    # available here, and it survives reboots and clock changes.
    #
    # Corrected 2026-10-09 after review I: this comment used to say the sequence holds
    # "because nothing deletes epoch rows". That reasoning is wrong, and measured so --
    # deleting a row and inserting another cannot reorder the queue, because a reused
    # rowid is still greater than every surviving row (A,B,C -> delete C -> insert D
    # gives rowids 1,2,3 in that order). What DOES reorder it is any statement that
    # gives an EXISTING row a new rowid, or sets one explicitly:
    #   * INSERT OR REPLACE / REPLACE INTO on a conflicting batch_id moves that row to
    #     the END of the queue (A,B,C -> replace A -> B,C,A), so a re-sent epoch would
    #     silently jump behind everything pending;
    #   * an explicit `INSERT INTO epochs (rowid, ...)` can place a new row at the FRONT.
    #
    # Neither is used here. What pins that, and how far it goes, corrected 2026-10-10
    # after the NEW-B5 round-2 audit (findings D-1, D-2) measured this comment claiming
    # more than it had:
    #   * test_the_public_api_never_changes_an_existing_epoch_rowid drives this class's
    #     whole public surface, plus a close and reopen, and asserts that every row
    #     already in the buffer keeps the rowid it was given. That is the guarantee, and
    #     it depends on no spelling.
    #   * test_nothing_reassigns_epoch_rowids is a static scan of agent/src and
    #     agent/tools, as defence in depth against a statement added later. It used to
    #     match four fixed substrings, which caught 2 of the 9 spellings SQLite was
    #     measured to honour -- `oid` and `_rowid_` are the same column, an alias in any
    #     SET position counts, and `[epochs]`, `"epochs"` and `main.epochs` are the same
    #     table. It now normalises all of those.
    #   * A scan of string literals cannot read SQL assembled at runtime, so
    #     test_the_scan_refuses_sql_it_cannot_read refuses row-mutating SQL built from an
    #     f-string or a concatenation outright rather than passing over what it cannot
    #     see. There is none in either tree today.
    #
    # idx_epochs_unsent(sent, epoch_start_ms) is deliberately left as it is: its first
    # column still serves the `sent = 0` filter, which is the selective part. Only the
    # ordering moved, so there is no index to redirect and no DDL migration to risk.
    #
    # This returns EVERY unsent row, including rows whose time was never captured. For
    # the rows that may actually be uploaded, use select_upload_candidates().
    def select_unsent(self, limit=50):
        cursor = self._conn.execute(
            "SELECT * FROM epochs WHERE sent = 0 AND dropped_reason IS NULL "
            "ORDER BY rowid LIMIT ?",
            (limit,),
        )
        return cursor.fetchall()

    # Returns the unsent rows that may be uploaded, oldest first.
    # Takes an optional limit; returns a list of sqlite3.Row.
    #
    # THE LEGACY ELIGIBILITY RULE (NEW-B5). Build Spec §02 types raw_epochs.epoch_start
    # and epoch_end as TIMESTAMPTZ NOT NULL, so a row whose wall-clock boundaries were
    # never captured cannot be sent: there is no honest value to send, and inventing one
    # would put a fabricated instant into the training table. Such rows are therefore
    # excluded here -- but they are NOT deleted, NOT marked dropped, and NOT back-filled.
    # They stay in the buffer exactly as they were written and remain visible through
    # select_unsent() and count_unplaceable_epochs().
    #
    # Excluding them is also what stops them blocking the queue: ordering by rowid means
    # the oldest rows come first, so a permanently un-sendable row at the head would
    # otherwise be retried forever and starve everything behind it.
    #
    # What the server then does with them is NOT decided here. The Phase 3 upload path
    # does not exist yet, and whether these rows are eventually discarded with an
    # explicit dropped_reason or kept indefinitely is an open product decision recorded
    # as NEW-B5 in .claude/phase2/OPEN_ITEMS.md.
    def select_upload_candidates(self, limit=50):
        cursor = self._conn.execute(
            "SELECT * FROM epochs WHERE sent = 0 AND dropped_reason IS NULL "
            "AND epoch_start_wall_ms IS NOT NULL AND epoch_end_wall_ms IS NOT NULL "
            "ORDER BY rowid LIMIT ?",
            (limit,),
        )
        return cursor.fetchall()

    # Counts unsent rows that cannot be placed in real time. Takes nothing; returns an
    # int. Exists so the size of the legacy problem is a measured number rather than an
    # assumption when the retention decision is made.
    def count_unplaceable_epochs(self):
        row = self._conn.execute(
            "SELECT COUNT(*) FROM epochs WHERE sent = 0 AND dropped_reason IS NULL "
            "AND (epoch_start_wall_ms IS NULL OR epoch_end_wall_ms IS NULL)"
        ).fetchone()
        return int(row[0])

    # Marks one row as delivered. Takes a batch_id; returns nothing.
    def mark_sent(self, batch_id):
        self._conn.execute("UPDATE epochs SET sent = 1 WHERE batch_id = ?", (str(batch_id),))
        self._conn.commit()

    # Marks one row as permanently undeliverable. Takes a batch_id and the
    # server's reason; returns nothing.
    #
    # Used for the 422 case in §07: data the server rejected as invalid must
    # not be retried forever. The reason is kept rather than discarded, because
    # a row dropped without a recorded cause is indistinguishable from a row
    # that vanished.
    def mark_dropped(self, batch_id, reason):
        self._conn.execute(
            "UPDATE epochs SET dropped_reason = ? WHERE batch_id = ?",
            (str(reason), str(batch_id)),
        )
        self._conn.commit()

    # Quarantines an epoch that failed bounds validation.
    # Takes the EpochRow, the session id and the list of violation strings;
    # returns nothing.
    #
    # Deliberately a separate table, not the epochs table with a flag: nothing
    # downstream should ever be able to pick this row up and ship it. It exists
    # to be counted and read by a human, not to be synced.
    def insert_rejected(
        self, epoch_row, session_id, reasons,
        epoch_start_wall_ms=None, epoch_end_wall_ms=None, integrity_facts=None,
    ):
        payload = {
            key: value
            for key, value in vars(epoch_row).items()
            # keys_still_held holds KeyEvent objects and is not JSON
            # serialisable; excluding it here keeps a quarantine write from
            # raising at exactly the moment something has already gone wrong.
            #
            # integrity_reasons is NOT excluded (Phase 5 D-6, 2026-10-15). It was, without a
            # recorded reason, so a row that failed bounds AND the §07 checks kept its flag but lost
            # WHY it was flagged -- a rejected row with no evidence. It is a list of strings, so it
            # serialises, and since D-1 it can no longer carry a typed character.
            if key != "keys_still_held"
        }
        payload["heatmap_grid"] = {str(k): v for k, v in epoch_row.heatmap_grid.items()}
        if not getattr(self, "_has_integrity_columns", False):
            self._conn.execute(
                "INSERT INTO rejected_epochs (session_id, epoch_start_ms, "
                "epoch_start_wall_ms, epoch_end_wall_ms, reasons, row_json) "
                "VALUES (?,?,?,?,?,?)",
                (str(session_id), epoch_row.epoch_start_ms, epoch_start_wall_ms, epoch_end_wall_ms,
                 json.dumps(reasons), json.dumps(payload)),
            )
            self._conn.commit()
            return
        self._conn.execute(
            "INSERT INTO rejected_epochs (session_id, epoch_start_ms, "
            "epoch_start_wall_ms, epoch_end_wall_ms, reasons, row_json, "
            "injected_event_count, clock_drift_ms, clock_flag, protected_pause_ms, settings_hash) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(session_id),
                epoch_row.epoch_start_ms,
                epoch_start_wall_ms,
                epoch_end_wall_ms,
                json.dumps(reasons),
                json.dumps(payload),
                *_integrity_values(integrity_facts),
            ),
        )
        self._conn.commit()

    # Returns quarantined rows. Takes an optional limit; returns a list of
    # sqlite3.Row, newest first.
    def select_rejected(self, limit=50):
        return self._conn.execute(
            "SELECT * FROM rejected_epochs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()

    # Counts rows by state. Takes nothing; returns a dict with total, unsent,
    # sent, dropped and flagged counts.
    def counts(self):
        row = self._conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN sent = 0 AND dropped_reason IS NULL THEN 1 ELSE 0 END) AS unsent,
                   SUM(CASE WHEN sent = 1 THEN 1 ELSE 0 END) AS sent,
                   SUM(CASE WHEN dropped_reason IS NOT NULL THEN 1 ELSE 0 END) AS dropped,
                   SUM(sensor_integrity_flag) AS flagged
            FROM epochs
            """
        ).fetchone()
        counts = {key: (row[key] or 0) for key in ("total", "unsent", "sent", "dropped", "flagged")}
        counts["rejected"] = self._conn.execute(
            "SELECT COUNT(*) FROM rejected_epochs"
        ).fetchone()[0]
        return counts

    # Adds the NEW-B5 wall-clock columns to a buffer written before they existed.
    # Takes nothing; returns nothing. Idempotent, and safe to call on a fresh buffer.
    #
    # Additive and nullable, so an older agent reading a migrated buffer is unaffected
    # and a newer agent reading an older buffer sees NULL -- which is the truthful value
    # for a boundary that was never captured. Nothing is back-filled: a timestamp that
    # was not observed cannot be recovered, and inventing one would put a fabricated
    # instant into the table a model trains on exactly once.
    #
    # Only "the column is already there" is tolerated. A locked or read-only buffer is a
    # real failure and must surface as itself, not later as a misleading
    # "no such column: epoch_start_wall_ms" -- the same rule G-1 established for
    # _ensure_local_sessions_table, and the reason each ALTER is attempted separately:
    # a half-applied migration (one column added, then the disk went away) must still
    # converge on the next open rather than skipping the column that is missing.
    def _ensure_wall_clock_columns(self):
        for table in ("epochs", "rejected_epochs"):
            for column in ("epoch_start_wall_ms", "epoch_end_wall_ms"):
                try:
                    self._conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} REAL"
                    )
                    self._conn.commit()
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc).lower():
                        raise

    # Adds the N9 integrity columns, the measurement_settings table and the integrity view (2026-10-21). Takes nothing;
    # returns nothing. Idempotent and additive, with the same per-column error rule as _ensure_wall_clock_columns: only
    # "the column is already there" is tolerated, so a half-applied run converges on the next open.
    def _ensure_integrity_columns(self):
        for table in ("epochs", "rejected_epochs"):
            for column, decl in INTEGRITY_COLUMNS:
                try:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                    self._conn.commit()
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc).lower():
                        raise
        self._conn.execute(MEASUREMENT_SETTINGS_SCHEMA)
        # CREATE VIEW IF NOT EXISTS never replaces a view, so a buffer that carries an older definition (the NULL
        # = "unknown" version of 2026-10-21) would keep it. Read the stored definition and replace it ONLY when it
        # differs: an unconditional drop-and-create needs the write lock on every open, and a buffer that is locked
        # or read-only must keep opening (test_newb5_audit, test_single_instance).
        row = self._conn.execute("SELECT sql FROM sqlite_master WHERE type = 'view' AND name = 'epochs_integrity_readable'").fetchone()
        if row is None or _view_body(row[0]) != _view_body(INTEGRITY_VIEW):
            self._conn.execute("DROP VIEW IF EXISTS epochs_integrity_readable")
            self._conn.execute(INTEGRITY_VIEW)
        self._conn.commit()

    # Records the canonical settings JSON for a hash, once (N9). Takes the hash and the JSON; returns nothing.
    def record_measurement_settings(self, settings_hash, settings_json):
        if not getattr(self, "_has_integrity_columns", False):
            return
        self._conn.execute(
            "INSERT OR IGNORE INTO measurement_settings (settings_hash, settings_json, first_seen_wall_ms) "
            "VALUES (?, ?, ?)",
            (str(settings_hash), str(settings_json), time.time() * 1000.0),
        )
        self._conn.commit()

    # Reads the JSON stored for a settings hash. Takes the hash; returns the JSON text or None.
    def get_measurement_settings(self, settings_hash):
        if not getattr(self, "_has_integrity_columns", False):
            return None
        row = self._conn.execute(
            "SELECT settings_json FROM measurement_settings WHERE settings_hash = ?", (str(settings_hash),)
        ).fetchone()
        return None if row is None else row[0]

    # ------------------------------------------------------------------ schema migration (RC3, 2026-10-19)
    #
    # Moves a buffer from user_version 0 (rc.2 and earlier) to 1: the existing measured values are rounded to
    # the places in precision.POLICY and the readable views are created. The whole change is ONE transaction
    # (DDL and the user_version pragma are transactional in SQLite), so it either happened completely or not
    # at all; a failure or a kill leaves the buffer at version 0 with its data untouched and the next start
    # tries again. Nothing about the epochs' identity changes: rowids (the upload queue order), batch ids,
    # session ids, timestamps, flags and every other column are left as they were, and the migration checks that
    # before it commits.
    #
    # Rounding cannot be undone, so before the first write a verified copy of the whole buffer is made next to it
    # (epochs.sqlite.pre-v1-backup-<UTC time>.sqlite) and kept. Restoring it is: quit GuardianX, delete
    # epochs.sqlite (and its -wal and -shm), and copy the backup over as epochs.sqlite.
    #
    # Never raises: a failed migration is reported in self.schema_status and collection carries on at version 0
    # (rounding at insert does not depend on the version). A buffer that fails an integrity check is not touched.
    # A damaged file never gets this far: opening it already failed, so no backup is ever written beside it.

    # Test seam: called at named points inside the migration transaction. Does nothing.
    def _migration_checkpoint(self, name):
        return None

    # Takes nothing; returns the status dict (also kept as self.schema_status).
    def _migrate(self):
        status = {"from": None, "to": BUFFER_SCHEMA_VERSION, "result": None, "backup": None, "error": None, "seconds": None}
        conn = self._conn
        backup_path = None
        commit_attempted = False        # a commit that reported an error may still have reached the disk (Opus review F1)
        started = time.perf_counter()
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            status["from"] = version
            if version == BUFFER_SCHEMA_VERSION:
                status["result"] = "current"
                return status
            if version > BUFFER_SCHEMA_VERSION:
                status["result"] = "newer"      # written by a newer agent: not ours to change
                return status
            if self._preexisting and not self._integrity_ok(conn):
                status["result"] = "skipped:integrity"
                return status
            # Waiting for the write lock is short on purpose (NEW-E1): a launch must not stall for the 30 s
            # busy timeout behind another writer. If it cannot be had, the migration is simply retried on the
            # next start; collection is unaffected (rounding at insert does not depend on the version).
            conn.execute("PRAGMA busy_timeout = 1500")
            conn.execute("BEGIN IMMEDIATE")
            # Re-read under the write lock: another process may have finished this migration while we waited.
            if conn.execute("PRAGMA user_version").fetchone()[0] != 0:
                conn.rollback()
                status["result"] = "current"
                return status
            before = None
            if self._preexisting:
                backup_path = self._write_verified_backup(conn)
                status["backup"] = str(backup_path)
                before = self._snapshot(conn)
                self._round_existing_rows(conn)
                self._migration_checkpoint("after_update")
            self._create_views(conn)
            self._migration_checkpoint("after_views")
            if before is not None:
                self._verify_migration(conn, before)
            conn.execute(f"PRAGMA user_version = {BUFFER_SCHEMA_VERSION}")
            commit_attempted = True
            conn.commit()
            status["result"] = "migrated" if self._preexisting else "created"
        except Exception as exc:        # reported, not raised: see above
            rolled_back = True
            try:
                conn.rollback()
            except sqlite3.Error:
                rolled_back = False
            if not rolled_back or conn.in_transaction or commit_attempted:
                # After a commit that reported an error the outcome is not known (an fsync error is ambiguous), so the backup is
                # kept then too. Otherwise: the transaction may still be open. The agent keeps using this connection, and its next commit would then
                # commit the half-done migration (rounded values, views) at version 0 - while the backup, the only copy of
                # the original values, had been deleted. So the backup is KEPT, and the connection is discarded: closing it
                # rolls the open transaction back, and the next use opens a fresh one.
                self._discard_connection(conn)
            elif backup_path is not None:
                try:
                    Path(backup_path).unlink()      # the buffer is unchanged, so this attempt's copy is redundant
                    status["backup"] = None
                except OSError:
                    pass
            status["result"] = "failed"
            status["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            status["seconds"] = round(time.perf_counter() - started, 2)     # a long migration is visible in the log
            try:
                conn.execute("PRAGMA busy_timeout = 30000")      # the connection's normal wait (see _conn)
            except sqlite3.Error:
                pass
        return status

    # Whether SQLite's own integrity check passes. Takes a connection; returns a bool. A buffer that does not pass is
    # never migrated or backed up: copying damage would only add a second damaged file.
    @staticmethod
    def _integrity_ok(conn):
        return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    # Closes one of this store's connections and forgets it, so that the next use of the store opens a new one. Closing rolls
    # back anything still open. Takes the connection; returns nothing.
    def _discard_connection(self, conn):
        try:
            conn.close()
        except sqlite3.Error:
            pass
        with self._connections_lock:
            if conn in self._connections:
                self._connections.remove(conn)
        if getattr(self._local, "conn", None) is conn:
            self._local.conn = None

    # Names of the tables of _DUMP_TABLES that exist. Takes a connection; returns a list.
    @staticmethod
    def _tables_present(conn):
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        return [t for t in _DUMP_TABLES if t in names]

    # Row counts of every table that matters. Takes a connection; returns {table: count}.
    @classmethod
    def _row_counts(cls, conn):
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in cls._tables_present(conn)}

    # SHA-256 over every row of every table, in rowid order, with the rowid, exactly as stored (repr of each value).
    # Two buffers with the same digest hold the same data. Takes a connection; returns a hex string.
    @classmethod
    def _logical_digest(cls, conn):
        digest = hashlib.sha256()
        for table in cls._tables_present(conn):
            digest.update(table.encode("utf-8"))
            for row in conn.execute(f"SELECT rowid, * FROM {table} ORDER BY rowid"):
                digest.update(repr(tuple(row)).encode("utf-8"))
        return digest.hexdigest()

    # Writes and verifies the pre-migration copy. Called with the write lock held and nothing changed yet.
    # Takes the migrating connection; returns the Path of the verified copy, or raises.
    #
    # A SEPARATE connection reads the live file (a WAL reader sees the committed state, which is the
    # pre-migration state, and nothing can write while we hold the lock), so the copy includes anything still
    # in the -wal file. The copy is converted to a single self-contained file and then checked: integrity,
    # version 0, the same row counts and the same row-for-row digest as the live buffer.
    def _write_verified_backup(self, conn):
        db = Path(self._db_path)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = db.with_name(f"{db.name}.pre-v{BUFFER_SCHEMA_VERSION}-backup-{stamp}.sqlite")
        n = 1
        while path.exists():
            path = db.with_name(f"{db.name}.pre-v{BUFFER_SCHEMA_VERSION}-backup-{stamp}-{n}.sqlite")
            n += 1
        # Copied under a temporary name and renamed only once verified (Opus review F2, 2026-10-20): a file that carries the
        # backup name is always a complete, verified copy, even after a kill or a power cut in the middle of the copy - the
        # documented restore ("copy the backup over the buffer") relies on that.
        partial = path.with_name(path.name + ".partial")
        for stale in db.parent.glob(glob.escape(db.name) + f".pre-v{BUFFER_SCHEMA_VERSION}-backup-*.sqlite.partial*"):
            try:
                stale.unlink(missing_ok=True)       # left by an earlier attempt that was killed (any stamp)
            except OSError:
                pass
        try:
            reader = sqlite3.connect(self._db_path, timeout=30.0)
            target = sqlite3.connect(str(partial))
            try:
                reader.backup(target)
                target.execute("PRAGMA journal_mode=DELETE")
                target.commit()
            finally:
                reader.close()
                target.close()
            check = sqlite3.connect(str(partial))
            try:
                if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("the pre-migration backup failed its integrity check")
                if check.execute("PRAGMA user_version").fetchone()[0] != 0:
                    raise RuntimeError("the pre-migration backup is not at schema version 0")
                if self._row_counts(check) != self._row_counts(conn):
                    raise RuntimeError("the pre-migration backup has different row counts")
                if self._logical_digest(check) != self._logical_digest(conn):
                    raise RuntimeError("the pre-migration backup does not match the buffer row for row")
            finally:
                check.close()
            partial.replace(path)
        except Exception:
            # An unfinished or unverified copy is not a backup: whatever stage failed (the copy itself, a full disk, the
            # verification), do not leave it lying beside the buffer, where every later start would add another.
            for suffix in ("", "-journal", "-wal", "-shm"):
                try:
                    Path(str(partial) + suffix).unlink(missing_ok=True)
                except OSError:
                    pass        # e.g. a scanner briefly holding the file: never let the clean-up hide the real failure
            raise
        return path

    # Streams every epochs row (with its rowid) once, before anything changes, into a digest of what the rows MUST look like
    # afterwards: every value exactly as stored, except the policy columns, which are replaced by their rounded values. Rows
    # are never held in memory (a long-running buffer must not need a second copy of itself to migrate), yet the later
    # comparison is as strict as a column-by-column one: any rowid, id, timestamp, flag, JSON, type or rounded value that
    # differs changes the digest. Takes the connection; returns (column names, expected digest, table counts).
    def _snapshot(self, conn):
        cursor = conn.execute("SELECT rowid, * FROM epochs ORDER BY rowid")
        columns = [d[0] for d in cursor.description]
        places = {i: POLICY[name] for i, name in enumerate(columns) if name in POLICY}
        digest = hashlib.sha256()
        for row in cursor:
            values = list(row)
            for i, n in places.items():
                values[i] = round_half_up(values[i], n)
            digest.update(repr(tuple(values)).encode("utf-8"))
        return columns, digest.hexdigest(), self._row_counts(conn)

    # Rounds the existing rows. ONE statement from a string literal: the repository's SQL guards read literals only and
    # refuse row-mutating SQL assembled at run time. The places written here must equal precision.POLICY; the
    # verification below compares every value with round_half_up(old, POLICY[column]) and fails on any difference.
    # The helper is registered on this connection only; no view, trigger or constraint refers to it.
    def _round_existing_rows(self, conn):
        conn.create_function("gx_round_half_up", 2, round_half_up, deterministic=True)
        conn.execute(
            "UPDATE epochs SET scroll_px_s = gx_round_half_up(scroll_px_s, 2), "
            "typing_wpm = gx_round_half_up(typing_wpm, 2), "
            "typing_error_rate = gx_round_half_up(typing_error_rate, 4), "
            "active_time_s = gx_round_half_up(active_time_s, 2), "
            "ram_pct = gx_round_half_up(ram_pct, 2), "
            "keyboard_latency_ms = gx_round_half_up(keyboard_latency_ms, 2), "
            "mouse_idle_s = gx_round_half_up(mouse_idle_s, 2)"
        )

    # Creates the readable views (one execute each: a script would commit the open transaction).
    def _create_views(self, conn):
        conn.execute(EPOCHS_VIEW)
        conn.execute(REJECTED_VIEW)
        if "local_sessions" in self._tables_present(conn):
            # The view reads ended_reason, which a very old table lacks, and SQLite does not check a view's columns when it is
            # created. So it is created here only when the column is there; otherwise _ensure_local_sessions_table creates it
            # right after it adds the column (which this migration deliberately does not do: that method owns that change).
            if "ended_reason" in {r[1] for r in conn.execute("PRAGMA table_info(local_sessions)")}:
                conn.execute(SESSIONS_VIEW)

    # Raises unless the migrated epochs are exactly the old epochs with only the policy columns rounded.
    def _verify_migration(self, conn, before):
        columns, expected_digest, old_counts = before
        cursor = conn.execute("SELECT rowid, * FROM epochs ORDER BY rowid")
        if [d[0] for d in cursor.description] != columns:
            raise RuntimeError("the epochs columns changed")
        actual = hashlib.sha256()
        for row in cursor:
            actual.update(repr(tuple(row)).encode("utf-8"))
        if actual.hexdigest() != expected_digest:
            raise RuntimeError("the migrated epochs are not exactly the old epochs with the policy columns rounded "
                               "(a value, a rowid, a type or a row differs)")
        if self._row_counts(conn) != old_counts:
            raise RuntimeError("a table row count changed")
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("the migrated buffer failed its integrity check")

    # Ensures local_sessions table exists (created lazily on Start Session per Decision 11).
    def _ensure_local_sessions_table(self):
        self._conn.executescript(LOCAL_SESSIONS_SCHEMA)
        try:
            self._conn.execute("ALTER TABLE local_sessions ADD COLUMN ended_reason TEXT")
            self._conn.commit()
        except sqlite3.OperationalError as exc:
            # Only "the column is already there" is expected. Anything else — a
            # locked or read-only buffer — is a real failure and must surface as
            # itself, not later as a misleading "no such column: ended_reason"
            # (Phase E, NEW-E2).
            if "duplicate column name" not in str(exc).lower():
                raise
        self._conn.commit()
        # The readable view of this table can only exist once the table does. Read first, so the common
        # case (already there) takes no write lock.
        if self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = 'local_sessions_readable'"
        ).fetchone() is None:
            self._conn.execute(SESSIONS_VIEW)
            self._conn.commit()

    # Records the start of a local collection session (Decision 11).
    # Takes session_id, started_at_ms and optional device_id; returns nothing.
    def start_local_session(self, session_id, started_at_ms, device_id=None):
        self._ensure_local_sessions_table()
        self._conn.execute(
            "INSERT INTO local_sessions (session_id, started_at_ms, status, device_id) VALUES (?, ?, 'active', ?)",
            (str(session_id), float(started_at_ms), str(device_id) if device_id else None),
        )
        self._conn.commit()

    # Marks an active local collection session as ended (Decision 19, Ruling A).
    # Takes session_id, ended_at_ms, and optional reason; returns nothing.
    def end_local_session(self, session_id, ended_at_ms, reason=None):
        self._ensure_local_sessions_table()
        if reason is not None:
            self._conn.execute(
                "UPDATE local_sessions SET ended_at_ms = ?, status = 'ended', ended_reason = ? WHERE session_id = ?",
                (float(ended_at_ms), str(reason), str(session_id)),
            )
        else:
            self._conn.execute(
                "UPDATE local_sessions SET ended_at_ms = ?, status = 'ended' WHERE session_id = ? AND ended_reason IS NULL",
                (float(ended_at_ms), str(session_id)),
            )
            self._conn.execute(
                "UPDATE local_sessions SET status = 'ended' WHERE session_id = ?",
                (str(session_id),),
            )
        self._conn.commit()

    # Retrieves a local session record by session_id.
    # Takes session_id; returns sqlite3.Row or None.
    def get_local_session(self, session_id):
        self._ensure_local_sessions_table()
        cursor = self._conn.execute(
            "SELECT * FROM local_sessions WHERE session_id = ?", (str(session_id),)
        )
        return cursor.fetchone()

    # Marks every 'active' local session ended, with the given reason, and
    # returns how many there were. Called by the agent at startup, after it
    # holds the single-instance lock — at that point no living agent can own an
    # active row, so any such row was left by a process that died (crash, kill,
    # power cut, or a shutdown it could not finish).
    #
    # ended_at_ms is left NULL on purpose: when that session really ended is not
    # known, and an invented time would read as a real one (the same reason
    # keyboard_latency_ms is nullable). Creates no table on a buffer that never
    # had a session (Decision 11).
    def end_stale_active_sessions(self, reason):
        exists = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'local_sessions'"
        ).fetchone()
        if exists is None:
            return 0
        # Read first. An UPDATE needs the write lock even when it matches no
        # row, so a write transaction held by anything else made every start
        # wait out the 30 s busy timeout and abort, although nothing was stale
        # (Phase E, NEW-E1). `status` exists in every version of this table.
        stale = self._conn.execute(
            "SELECT 1 FROM local_sessions WHERE status = 'active' LIMIT 1"
        ).fetchone()
        if stale is None:
            return 0
        # The table exists, so this creates nothing; it adds the ended_reason
        # column to a table made before that column existed. Skipping it made
        # every launch fail on such a buffer with "no such column:
        # ended_reason" (Phase D, NEW-D1) — TrayApp used to run this migration,
        # but this method now runs before TrayApp is built.
        self._ensure_local_sessions_table()
        cursor = self._conn.execute(
            "UPDATE local_sessions SET status = 'ended', ended_reason = ? WHERE status = 'active'",
            (str(reason),),
        )
        self._conn.commit()
        return cursor.rowcount

    # Retrieves the latest active local session, if any.
    # Takes nothing; returns sqlite3.Row or None.
    def get_active_local_session(self):
        self._ensure_local_sessions_table()
        cursor = self._conn.execute(
            "SELECT * FROM local_sessions WHERE status = 'active' ORDER BY started_at_ms DESC LIMIT 1"
        )
        return cursor.fetchone()

    # Sets a key-value pair in client_state (e.g. enrollment=dev-stub, Decision 1).
    def set_client_state(self, key, value):
        self._conn.execute(
            "INSERT OR REPLACE INTO client_state (key, value, updated_at) VALUES (?, ?, datetime('now'))",
            (str(key), str(value)),
        )
        self._conn.commit()

    # Gets a value from client_state by key.
    # Takes key and optional default; returns str or default.
    def get_client_state(self, key, default=None):
        cursor = self._conn.execute("SELECT value FROM client_state WHERE key = ?", (str(key),))
        row = cursor.fetchone()
        return row["value"] if row is not None else default

    # Reports whether client onboarding has completed and enrolled (Decision 1).
    def is_enrolled(self):
        return self.get_client_state("enrollment") is not None

    # Closes every connection this store opened, on whichever thread opened it.
    # Takes nothing; returns nothing.
    #
    # Closing only the calling thread's connection would leave the epoch
    # thread's and the tray thread's handles open until the process exited,
    # which on Windows keeps the database file locked.
    def close(self):
        with self._connections_lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                # Already closed, or closed from another thread; nothing to do
                # and nothing worth failing a shutdown over.
                pass
        self._local = threading.local()
