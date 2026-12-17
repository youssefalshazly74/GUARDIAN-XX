"""NEW-B5 round-2 independent audit (Workstream D) — regression tests and hazard demos.

Written by an auditor who did not implement NEW-B5 and who changed no production file.
Three kinds of test live here, and each is labelled in its own name and docstring:

  * CONFIRMS   — a property the implementation claims, re-verified here at RUNTIME rather
                 than by reading the source, because the project's rule is
                 SOURCE PROOF != RUNTIME PROOF. These pass today.
  * HAZARD     — a demonstration that some statement really would corrupt queue order or
                 fabricate a timestamp, so the guards that forbid it are justified by
                 measurement rather than by assertion. These pass today. It is the same
                 pattern as test_wall_clock_epochs.py::test_replacing_a_row_would_reorder_the_queue.
  * EXPECTED-FAILING — a defect this audit found, demonstrated test-first. It is expected
                 to FAIL until the defect is fixed, and says so in its name. Do not delete
                 or weaken it; fix what it points at, then it goes green on its own.

Scope note: `epochs` has no `INTEGER PRIMARY KEY`, so its `rowid` is SQLite's bare
implicit rowid and the documentation permits `VACUUM` to renumber it. That is the single
load-bearing assumption behind `select_unsent`/`select_upload_candidates` ordering, so it
is measured here across close/reopen, VACUUM, both auto_vacuum modes, VACUUM INTO, the
backup API and a plain file copy, instead of being trusted.
"""

import ast
import os
import random
import sqlite3
import stat
import sys
import threading
import time
import types
import uuid
from pathlib import Path

import pytest

from agent.src.buffer.sqlite_store import SCHEMA, SqliteEpochStore
import agent.src.collector as collector_module
from agent.src.collector import CollectorSession, open_store

SCREEN_W, SCREEN_H = 1920, 1080
WALL_CLOCK_FLOOR_MS = 1_600_000_000_000.0

AGENT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = AGENT_DIR.parent
COLLECTOR_PATH = AGENT_DIR / "src" / "collector.py"

# Every column of `epochs` except the two NEW-B5 added, in schema order. Used wherever a
# raw INSERT is needed without going through insert_epoch().
_INSERT_COLS = (
    "batch_id, session_id, epoch_start_ms, epoch_end_ms, epoch_start_wall_ms, "
    "epoch_end_wall_ms, click_rate_single, click_rate_double, scroll_px_s, typing_wpm, "
    "typing_error_rate, active_time_s, app_category, app_state, mouse_idle_s, heatmap_grid"
)
_INSERT_VALS = "?,?,?,?,?,?,0,0,0,0,0,0,'other','idle',0,'{}'"


def _insert(conn, batch_id, i=0, start_wall=1.7e12, end_wall=1.7e12 + 60_000.0, rowid=None):
    """One minimal valid epochs row. Returns its batch_id."""
    if rowid is None:
        conn.execute(
            f"INSERT INTO epochs ({_INSERT_COLS}) VALUES ({_INSERT_VALS})",
            (batch_id, "AUDIT-S1", float(i), float(i + 1), start_wall, end_wall),
        )
    else:
        conn.execute(
            f"INSERT INTO epochs (rowid, {_INSERT_COLS}) VALUES (?,{_INSERT_VALS})",
            (rowid, batch_id, "AUDIT-S1", float(i), float(i + 1), start_wall, end_wall),
        )
    conn.commit()
    return batch_id


def _queue_order(conn):
    return [r[0] for r in conn.execute("SELECT batch_id FROM epochs ORDER BY rowid")]


def _rowids(conn):
    return [(r[0], r[1]) for r in conn.execute("SELECT rowid, batch_id FROM epochs ORDER BY rowid")]


def make_session(tmp_path, epoch_length_s=60, sample_interval_s=3600):
    """A real CollectorSession on a real store.

    sample_interval_s defaults past any test's lifetime so the sampler thread takes one
    sample and then waits: these tests are about timestamps, and a sampler firing on a
    real-time cadence makes row membership nondeterministic.
    """
    store = open_store(Path(tmp_path) / "epochs.sqlite")
    session = CollectorSession(
        store=store,
        session_id="AUDIT-SESSION",
        epoch_length_s=epoch_length_s,
        sample_interval_s=sample_interval_s,
        double_click_ms=500,
        screen_w=SCREEN_W,
        screen_h=SCREEN_H,
    )
    return session, store


def epoch_rows(store):
    return store._conn.execute(
        "SELECT rowid, batch_id, epoch_start_ms, epoch_end_ms, epoch_start_wall_ms, "
        "epoch_end_wall_ms FROM epochs ORDER BY rowid"
    ).fetchall()


def assert_placeable(rows, what):
    """Every row carries a full wall pair, and the values are wall clock, not uptime."""
    assert rows, f"{what} wrote no row at all, so this assertion would prove nothing"
    for row in rows:
        for column in ("epoch_start_wall_ms", "epoch_end_wall_ms"):
            value = row[column]
            assert value is not None, (
                f"{what} wrote a row with {column} NULL, so that epoch can never be "
                f"placed in real time and can never be uploaded (row {dict(row)!r})"
            )
            assert value > WALL_CLOCK_FLOOR_MS, (
                f"{what} stored {value!r} in {column}; that is not a wall-clock instant "
                "(a monotonic reading on this host is ~1.5e10 ms of uptime)"
            )


# ============================================================ Q1: rowid durability


def test_audit_confirms_epochs_rowid_is_bare_and_rejected_epochs_rowid_is_aliased(tmp_path):
    """CONFIRMS the premise of every ordering test below, and names the risk it carries.

    `epochs` is keyed on `batch_id TEXT PRIMARY KEY`, so its rowid is SQLite's implicit
    one and the VACUUM documentation permits renumbering it. `rejected_epochs` declares
    `id INTEGER PRIMARY KEY AUTOINCREMENT`, which aliases rowid and makes it stable by
    contract. If `epochs` ever gains an INTEGER PRIMARY KEY this test should be updated
    deliberately, because the ordering guarantee would then be stronger than it is now.
    """
    store = SqliteEpochStore(tmp_path / "shape.sqlite")
    try:
        conn = store._conn
        epochs_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'epochs'"
        ).fetchone()[0]
        rejected_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'rejected_epochs'"
        ).fetchone()[0]

        assert "WITHOUT ROWID" not in epochs_sql.upper(), (
            "epochs has become a WITHOUT ROWID table; it then has no rowid at all and "
            "select_unsent()'s ORDER BY rowid would be a hard error"
        )
        assert "INTEGER PRIMARY KEY" not in epochs_sql.upper(), (
            "epochs now declares an INTEGER PRIMARY KEY. That is an IMPROVEMENT -- rowid "
            "becomes an alias and is stable across VACUUM by contract -- but this audit's "
            "reasoning assumed a bare implicit rowid, so update it rather than ignoring it"
        )
        assert "INTEGER PRIMARY KEY" in rejected_sql.upper()
        pk_columns = [
            (r["name"], r["type"]) for r in conn.execute("PRAGMA table_info(epochs)") if r["pk"]
        ]
        assert pk_columns == [("batch_id", "TEXT")], pk_columns
    finally:
        store.close()


def test_audit_confirms_rowid_order_survives_reopen_vacuum_autovacuum_and_backup(tmp_path):
    """CONFIRMS, by measurement, that the queue's ordering identifier is durable.

    `select_unsent`/`select_upload_candidates` order by rowid, which the store's own
    comment calls "the one genuinely persistent insertion sequence available here". VACUUM
    is the documented hazard: SQLite MAY renumber the rowids of a table with no explicit
    INTEGER PRIMARY KEY, and epochs is exactly such a table. Rowid GAPS are created first
    (by deleting rows) because a gapless table cannot show renumbering even if it happened.

    What this pins is the ORDER, and -- separately -- the exact rowid values, because the
    weaker of those two is what the queue needs and the stronger is what was measured.
    """
    db = tmp_path / "durable.sqlite"
    store = SqliteEpochStore(db)
    try:
        for i in range(7):
            _insert(store._conn, f"D{i}", i)
        # Gaps, so a compacting VACUUM would be visible.
        store._conn.execute("DELETE FROM epochs WHERE batch_id IN ('D1','D3')")
        store._conn.commit()
        baseline = _rowids(store._conn)
        assert [r for r, _ in baseline] == [1, 3, 5, 6, 7], baseline
    finally:
        store.close()

    reopened = SqliteEpochStore(db)
    try:
        assert _rowids(reopened._conn) == baseline, "close and reopen changed rowids"
        reopened._conn.execute("VACUUM")
        assert _rowids(reopened._conn) == baseline, (
            "VACUUM renumbered the epochs rowids. SQLite permits this for a table with no "
            "INTEGER PRIMARY KEY. Queue ORDER may still be intact, but any code that has "
            "remembered a rowid is now pointing at a different epoch"
        )

        backup_path = tmp_path / "durable_backup.sqlite"
        target = sqlite3.connect(str(backup_path))
        try:
            reopened._conn.backup(target)
            restored = [
                (r[0], r[1])
                for r in target.execute("SELECT rowid, batch_id FROM epochs ORDER BY rowid")
            ]
        finally:
            target.close()
        assert restored == baseline, "the sqlite3 backup API changed rowids"

        into_path = tmp_path / "durable_vacinto.sqlite"
        reopened._conn.execute("VACUUM INTO ?", (str(into_path),))
    finally:
        reopened.close()

    into = sqlite3.connect(str(into_path))
    try:
        assert [
            (r[0], r[1]) for r in into.execute("SELECT rowid, batch_id FROM epochs ORDER BY rowid")
        ] == baseline, "VACUUM INTO changed rowids"
    finally:
        into.close()

    # auto_vacuum must be set BEFORE any table exists, so these buffers are built from the
    # project's real SCHEMA rather than through the store.
    for mode in (1, 2):
        path = tmp_path / f"auto{mode}.sqlite"
        conn = sqlite3.connect(str(path))
        try:
            conn.execute(f"PRAGMA auto_vacuum={mode}")
            conn.executescript(SCHEMA)
            assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == mode
            for i in range(7):
                _insert(conn, f"A{i}", i)
            conn.execute("DELETE FROM epochs WHERE batch_id IN ('A1','A3')")
            conn.commit()
            before = _rowids(conn)
            if mode == 2:
                conn.execute("PRAGMA incremental_vacuum")
                conn.commit()
                assert _rowids(conn) == before, "incremental_vacuum changed rowids"
            conn.execute("VACUUM")
            assert _rowids(conn) == before, f"VACUUM under auto_vacuum={mode} changed rowids"
            # And the next insert still lands at the BACK of the queue.
            _insert(conn, "ALAST", 99)
            assert _queue_order(conn)[-1] == "ALAST"
        finally:
            conn.close()


def test_audit_confirms_a_rebuild_that_does_renumber_still_preserves_queue_order(tmp_path):
    """CONFIRMS that even a renumbering rebuild cannot reorder the queue.

    This is the reason a VACUUM-induced renumbering would not be a data defect today: no
    rowid is ever stored outside the table, so only the ORDER matters. A `.dump` and
    reload is used because it definitely renumbers -- the dumped INSERT statements carry
    no rowid at all -- which VACUUM did not do on this SQLite build.
    """
    source = sqlite3.connect(":memory:")
    try:
        source.executescript(SCHEMA)
        # Deliberately out of insertion order, so "preserved order" cannot be confused
        # with "re-inserted in the order I happened to write them".
        for rowid, i in ((100, 0), (5, 1), (50, 2), (7, 3)):
            _insert(source, f"R{i}", i, rowid=rowid)
        before = _rowids(source)
        assert [r for r, _ in before] == [5, 7, 50, 100]
        script = "\n".join(source.iterdump())
    finally:
        source.close()

    restored = sqlite3.connect(":memory:")
    try:
        restored.executescript(script)
        restored.commit()
        after = _rowids(restored)
        assert [r for r, _ in after] != [r for r, _ in before], (
            "the dump/reload did not renumber, so this test no longer demonstrates what "
            "it claims and the renumbering question needs another probe"
        )
        assert [b for _, b in after] == [b for _, b in before], (
            f"a renumbering rebuild REORDERED the upload queue: {before!r} became {after!r}"
        )
    finally:
        restored.close()


def test_audit_confirms_nothing_in_the_product_or_its_operator_scripts_runs_vacuum(tmp_path):
    """CONFIRMS that the one documented rowid hazard is never triggered by this product.

    VACUUM is permitted to renumber `epochs.rowid`. Measured on this build it does not,
    but that is an observation and not a guarantee, so the defence that actually holds is
    that nothing runs it. This scans production Python AND the operator-facing scripts,
    which is where a "compact the database" step would most plausibly be added.
    """
    scanned = []
    offenders = []
    targets = []
    for sub in ("agent/src", "agent/tools", "server"):
        base = REPO_DIR / sub
        if base.exists():
            targets.extend(sorted(base.rglob("*.py")))
    for pattern in ("*.ps1", "*.bat", "*.cmd", "*.vbs", "*.iss", "*.sql"):
        targets.extend(sorted(REPO_DIR.glob(pattern)))
        targets.extend(sorted(REPO_DIR.glob(f"agent/**/{pattern}")))
    for path in targets:
        scanned.append(path)
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        if "vacuum" in text:
            offenders.append(path.relative_to(REPO_DIR).as_posix())
    assert scanned, "the scan found no files, so a clean result would be meaningless"
    assert offenders == [], (
        f"VACUUM appears in {offenders}. SQLite permits VACUUM to renumber the rowids of "
        "epochs (no INTEGER PRIMARY KEY), which is the column select_unsent() and "
        "select_upload_candidates() order the upload queue by"
    )


# ============================= Q2: statements that could reassign a row identifier

# Spellings that SQLite accepts and that really do move an existing epoch row within the
# queue. Each is proved to reorder at runtime by the test below before it is used as a
# yardstick for the guard scan.
_REORDERING_SPELLINGS = (
    ("INSERT OR REPLACE INTO epochs", "replace_front"),
    ("REPLACE INTO epochs", "replace_front"),
    ("INSERT INTO epochs (rowid, ...)", "explicit_rowid"),
    ("INSERT INTO epochs (_rowid_, ...)", "explicit_rowid"),
    ("INSERT INTO epochs (oid, ...)", "explicit_rowid"),
    ("UPDATE epochs SET rowid = ...", "update_alias"),
    ("UPDATE epochs SET _rowid_ = ...", "update_alias"),
    ("UPDATE epochs SET oid = ...", "update_alias"),
    ("UPDATE epochs SET sent = 1, rowid = ...", "update_alias_not_first"),
)


def _snippet_for(spelling):
    """A one-line module whose only statement is that spelling, for the AST scan."""
    if spelling == "INSERT OR REPLACE INTO epochs":
        return 'c.execute("INSERT OR REPLACE INTO epochs (batch_id) VALUES (?)", (b,))'
    if spelling == "REPLACE INTO epochs":
        return 'c.execute("REPLACE INTO epochs (batch_id) VALUES (?)", (b,))'
    if spelling.startswith("INSERT INTO epochs ("):
        alias = spelling.split("(")[1].split(",")[0]
        return f'c.execute("INSERT INTO epochs ({alias}, batch_id) VALUES (?,?)", (0, b))'
    if spelling == "UPDATE epochs SET sent = 1, rowid = ...":
        return 'c.execute("UPDATE epochs SET sent = 1, rowid = 0 WHERE batch_id = ?", (b,))'
    alias = spelling.split("SET ")[1].split(" ")[0]
    return f'c.execute("UPDATE epochs SET {alias} = 0 WHERE batch_id = ?", (b,))'


def _guard_predicate(source):
    """Runs the SHIPPED guard over one snippet. IMPORTED, not copied.

    The first version of this audit copied the predicate verbatim, because the shipped
    test hard-coded the directories it scanned and could not be pointed at a snippet. The
    copy carried its own warning -- "if the real scan is strengthened, strengthen this
    copy to match" -- which is exactly the duplication that goes stale and then measures
    the wrong thing.

    Closing findings D-1 and D-2 (2026-10-10) extracted the guard into
    `guard_flags(source)`, covering both halves: a reassignment spelled in a string
    literal, and a row-mutating statement assembled at runtime. This now measures the
    real guard, so these tests cannot pass while the shipped scan is weak.
    """
    from agent.tests.test_wall_clock_epochs import guard_flags

    return guard_flags(source)


def test_audit_hazard_every_listed_spelling_really_does_reorder_the_upload_queue(tmp_path):
    """HAZARD. Proves at runtime that each spelling below is a genuine ordering hazard.

    The project already demonstrates `INSERT OR REPLACE` this way
    (test_replacing_a_row_would_reorder_the_queue). This extends the same measurement to
    `_rowid_` and `oid` -- SQLite's other two names for the same column -- and to an
    UPDATE in which the alias is not the first assignment. Without this, the
    EXPECTED-FAILING test that follows would be an opinion about a scan rather than
    evidence about SQLite.
    """
    outcomes = {}
    for spelling, kind in _REORDERING_SPELLINGS:
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(SCHEMA)
            for i in range(3):
                _insert(conn, f"Q{i}", i)
            before = _queue_order(conn)
            assert before == ["Q0", "Q1", "Q2"]

            if kind == "replace_front":
                verb = spelling.replace(" INTO epochs", "")
                conn.execute(
                    f"{verb} INTO epochs ({_INSERT_COLS}) VALUES ({_INSERT_VALS})",
                    ("Q0", "AUDIT-S1", 0.0, 1.0, 1.7e12, 1.7e12 + 60_000.0),
                )
            elif kind == "explicit_rowid":
                alias = spelling.split("(")[1].split(",")[0]
                conn.execute(
                    f"INSERT INTO epochs ({alias}, {_INSERT_COLS}) VALUES (?,{_INSERT_VALS})",
                    (0, "QFRONT", "AUDIT-S1", 9.0, 10.0, 1.7e12, 1.7e12 + 60_000.0),
                )
            elif kind == "update_alias":
                alias = spelling.split("SET ")[1].split(" ")[0]
                conn.execute(f"UPDATE epochs SET {alias} = 99 WHERE batch_id = 'Q0'")
            else:
                conn.execute(
                    "UPDATE epochs SET sent = 1, rowid = 99 WHERE batch_id = 'Q0'"
                )
            conn.commit()
            after = _queue_order(conn)
            outcomes[spelling] = (before, after)
            assert after != before, (
                f"{spelling!r} no longer reorders the queue on this SQLite build; if that "
                "is true of every spelling, the guard it justifies can be relaxed "
                "deliberately rather than by assumption"
            )
        finally:
            conn.close()

    # Named outcomes, so the failure message of the next test can be read without rerunning.
    assert outcomes["INSERT OR REPLACE INTO epochs"][1] == ["Q1", "Q2", "Q0"]
    assert outcomes["INSERT INTO epochs (oid, ...)"][1] == ["QFRONT", "Q0", "Q1", "Q2"]
    assert outcomes["UPDATE epochs SET sent = 1, rowid = ..."][1] == ["Q1", "Q2", "Q0"]


def test_audit_closed_D1_the_rowid_guard_catches_every_alias_and_set_position(
    tmp_path,
):
    """CLOSED 2026-10-10. Audit round 2, finding D-1 -- was EXPECTED-FAILING.

    `sqlite_store.py` says of the two statements that can reassign an epoch's rowid:
    "Neither is used here, and test_nothing_reassigns_epoch_rowids pins that." The scan
    in that test matches four fixed substrings, so it does not pin the claim: the test
    above proves at runtime that `oid`, `_rowid_` in an UPDATE, and an UPDATE whose alias
    assignment is not the first one all reorder the queue, and the scan sees none of them.

    Concrete failure: Phase 3's uploader is given an idempotent retry and someone writes
    `UPDATE epochs SET sent = 0, rowid = (SELECT MIN(rowid)-1 FROM epochs) WHERE ...` to
    push a failed epoch back to the head of the queue. The suite stays green, and from
    then on `select_upload_candidates()` returns that one row first forever while every
    epoch behind it waits.

    FIXED as described: `test_wall_clock_epochs.py` now normalises case, whitespace,
    identifier quoting and schema qualification, matches all three rowid alias names as
    whole identifiers, and accepts the alias in any SET position. This test went green
    without being touched, which is the only reason to trust that the fix is the fix.
    """
    missed = [
        spelling
        for spelling, _ in _REORDERING_SPELLINGS
        if not _guard_predicate(_snippet_for(spelling))
    ]
    assert missed == [], (
        "test_nothing_reassigns_epoch_rowids does not catch these spellings, each of "
        f"which test_audit_hazard_every_listed_spelling_really_does_reorder... measured "
        f"to reorder the queue: {missed}"
    )


def test_audit_closed_D2_the_rowid_guard_sees_through_quoting_and_interpolation(tmp_path):
    """CLOSED 2026-10-10. Audit round 2, finding D-2 -- was EXPECTED-FAILING.

    The same scan matches the table name as a bare substring of one string literal, so it
    is blind to every ordinary SQL spelling of the same table and to any statement built
    from more than one literal. Review I reported this class in round 1 (F2) and listed
    the quoted, bracketed, schema-qualified and f-string forms; the round-2 scan added the
    replace and rowid phrasings but kept the substring matching, so the evasions are
    unchanged.

    Concrete failure: a developer writes `INSERT OR REPLACE INTO main.epochs (...)` -- the
    schema-qualified form that SQLite accepts and that a tool-generated statement often
    uses -- and the re-written epoch silently moves to the back of the upload queue with
    the suite green.
    """
    evasions = {
        "schema-qualified": 'c.execute("INSERT OR REPLACE INTO main.epochs (b) VALUES (?)")',
        "quoted identifier": "c.execute('INSERT OR REPLACE INTO \"epochs\" (b) VALUES (?)')",
        "bracket identifier": 'c.execute("INSERT OR REPLACE INTO [epochs] (b) VALUES (?)")',
        "table name interpolated": (
            't = "epochs"\nc.execute(f"INSERT OR REPLACE INTO {t} (b) VALUES (?)")'
        ),
        "statement concatenated": (
            'c.execute("INSERT OR REPLACE INTO " + "epochs" + " (b) VALUES (?)")'
        ),
    }
    missed = sorted(label for label, src in evasions.items() if not _guard_predicate(src))
    assert missed == [], (
        "test_nothing_reassigns_epoch_rowids is blind to these spellings of a statement "
        f"that moves an existing epoch to the back of the upload queue: {missed}"
    )


# ========================= Q3/Q4: production paths that reach a row write


def test_audit_confirms_only_one_function_in_the_collector_writes_an_epoch_row(tmp_path):
    """CONFIRMS the structural reason every collection path is stamped.

    There are many ways to END a session -- the epoch timer, Pause, End Session, quiesce,
    Ruling A's hook-failure shutdown thread, the inline shutdown when no thread can be
    created -- but if they all funnel into one flush, then stamping that one flush stamps
    all of them. This pins that funnel, and pins that both wall arguments are passed at
    each of its two write calls, so a later edit cannot reintroduce the defect round 1
    found on the quarantine path (review I, F1/P1).
    """
    tree = ast.parse(COLLECTOR_PATH.read_text(encoding="utf-8"))
    functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

    def enclosing(lineno):
        owners = [f for f in functions if f.lineno <= lineno <= (f.end_lineno or f.lineno)]
        return min(owners, key=lambda f: (f.end_lineno or f.lineno) - f.lineno).name

    writes = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("insert_epoch", "insert_rejected")
        ):
            writes.append((node.func.attr, enclosing(node.lineno), node.lineno,
                           {kw.arg for kw in node.keywords}))

    assert {w[0] for w in writes} == {"insert_epoch", "insert_rejected"}, writes
    owners = {w[1] for w in writes}
    assert owners == {"_flush_epoch_locked"}, (
        f"an epoch row is now written from {sorted(owners)}, not only from "
        "_flush_epoch_locked. Every other path (stop, quiesce, _shutdown_on_hook_failure, "
        "_shut_down_inline, _abandon_partial_start) reaches a write only through that one "
        "function, which is what makes one pair of wall-clock samples cover all of them"
    )
    for name, owner, lineno, kwargs in writes:
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= kwargs, (
            f"{name} at collector.py:{lineno} does not pass both wall-clock arguments "
            f"(it passes {sorted(kwargs)}). Both default to None in the store, so the row "
            "would be written unplaceable in time and silently excluded from upload"
        )


def test_audit_confirms_the_two_boundary_fields_are_only_assigned_together(tmp_path):
    """CONFIRMS why a half-stamped row cannot be produced by the collector.

    `_flush_epoch_locked` decides to write NULL by testing the MONOTONIC field alone
    (`if self._next_epoch_start_ms is None`). That is only safe because the two fields are
    always assigned as a pair, so the wall field is None exactly when the monotonic one
    is. This pins the pairing structurally; nothing else in the file does.
    """
    source = COLLECTOR_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    mono, wall = [], []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                if target.value.id != "self":
                    continue
                if target.attr == "_next_epoch_start_ms":
                    mono.append(node.lineno)
                elif target.attr == "_next_epoch_start_wall_ms":
                    wall.append(node.lineno)
    assert len(mono) >= 3 and len(wall) >= 3, (mono, wall)
    assert len(mono) == len(wall), (
        f"_next_epoch_start_ms is assigned at lines {mono} but its wall counterpart at "
        f"{wall}. An unpaired assignment is how a row gets a monotonic start boundary "
        "with no wall boundary, which _flush_epoch_locked's NULL test cannot detect"
    )
    for m, w in zip(sorted(mono), sorted(wall)):
        assert abs(m - w) == 1, (
            f"the assignment at line {m} and its wall counterpart at line {w} are not "
            "adjacent; the two clocks must be carried forward together, with nothing "
            "between them that could fail and leave the pair inconsistent"
        )


@pytest.mark.parametrize("partial", [False, True], ids=["timer flush", "final flush"])
def test_audit_confirms_the_ordinary_and_final_flush_paths_both_stamp_the_pair(tmp_path, partial):
    """CONFIRMS the two everyday write paths, driven through the real collector."""
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 10, "y_px": 10})
        if partial:
            session.stop()  # End Session / Pause: flushes the partial epoch
        else:
            session._flush_epoch(False)
        assert_placeable(epoch_rows(store), "the final flush" if partial else "a timer flush")
    finally:
        session.quiesce()
        store.close()


def test_audit_confirms_pause_and_resume_stamp_every_resulting_row(tmp_path):
    """CONFIRMS the Pause/Resume path: the tray's Stop/Start on one session object.

    Each resumed epoch must carry its OWN observed start, not one inherited from before
    the pause and not a NULL.
    """
    session, store = make_session(tmp_path)
    try:
        for cycle in range(3):
            session.start()
            session._queue.stamp_and_enqueue(2, {"x_px": cycle, "y_px": cycle})
            session._flush_epoch(False)
            session.stop()
        rows = epoch_rows(store)
        assert len(rows) >= 3, f"only {len(rows)} rows written across three cycles"
        assert_placeable(rows, "pause and resume")
        # And no resumed epoch inherited the previous cycle's start boundary.
        starts = [r["epoch_start_wall_ms"] for r in rows]
        assert len(set(starts)) == len(starts), f"two epochs share a wall start: {starts}"
    finally:
        session.quiesce()
        store.close()


def test_audit_confirms_the_quarantine_path_stamps_the_pair_through_the_real_collector(
    tmp_path, monkeypatch
):
    """CONFIRMS, independently of the record, that review I's F1/P1 defect is closed.

    Re-verified rather than trusted: round 1 found that nothing in the suite would notice
    the collector dropping the wall pair when quarantining, and the fix is a test in a
    file this audit does not own. This drives the real flush with validation forced to
    fail, on BOTH the timer path and the final-flush path, and reads the quarantine row.
    """
    import agent.src.collector as collector_module

    session, store = make_session(tmp_path)
    try:
        monkeypatch.setattr(
            collector_module, "validate_epoch_row", lambda row: ["typing_wpm out of bounds"]
        )
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 3, "y_px": 3})
        session._flush_epoch(False)
        session._queue.stamp_and_enqueue(2, {"x_px": 4, "y_px": 4})
        session.stop()

        assert epoch_rows(store) == [], "a failing row reached the epochs table"
        rejected = store.select_rejected()
        assert len(rejected) >= 2, f"expected both flushes quarantined, got {len(rejected)}"
        assert_placeable(rejected, "the quarantine path")
        assert session.epochs_rejected() >= 2
    finally:
        session.quiesce()
        store.close()


def test_audit_confirms_ruling_a_hook_failure_shutdown_stamps_its_flagged_row(
    tmp_path, monkeypatch
):
    """CONFIRMS the Ruling A path: a hook that cannot be restarted ends the session, and
    the flagged partial epoch it writes must still be placeable in time.

    This is the one path that writes a row with NO events, because
    `_failure_integrity_reason` defeats the empty-partial rule. It runs on the
    hook-failure shutdown THREAD, not the epoch thread, so it is also the path where an
    unsynchronised wall sample would show up first.
    """
    session, store = make_session(tmp_path)
    try:
        def broken(*args, **kwargs):
            raise RuntimeError("WH_KEYBOARD_LL could not be re-registered")

        session.start()
        monkeypatch.setattr(session._keyboard, "re_register", broken)
        monkeypatch.setattr(session._keyboard, "start", broken)
        session._re_register_keyboard()
        session.wait_for_shutdown(timeout=10)

        assert session.thread_errors(), "the hook failure was not recorded at all"
        rows = epoch_rows(store)
        assert_placeable(rows, "Ruling A's hook-failure shutdown")
        flagged = store._conn.execute(
            "SELECT sensor_integrity_flag, integrity_reasons FROM epochs ORDER BY rowid"
        ).fetchall()
        assert any(r["sensor_integrity_flag"] for r in flagged), (
            f"no row was flagged for the hook failure: {[dict(r) for r in flagged]}"
        )
    finally:
        session.quiesce()
        store.close()


def test_audit_confirms_the_paths_that_write_nothing_write_nothing(tmp_path):
    """CONFIRMS that the remaining lifecycle paths cannot produce an unstamped row.

    `_abandon_partial_start` (a Start that raised half-way) and `_shut_down_inline` (the
    shutdown used when no thread can be created) both deliberately skip the flush. An
    unstamped row cannot come from a path that writes no row, and these two are where an
    "emergency, just save something" edit would most plausibly be added.
    """
    session, store = make_session(tmp_path)
    try:
        session._mouse.start = lambda: (_ for _ in ()).throw(RuntimeError("WH_MOUSE_LL"))
        with pytest.raises(RuntimeError):
            session.start()
        assert epoch_rows(store) == [], "a Start that failed half-way wrote an epoch row"
    finally:
        session.quiesce()
        store.close()

    session, store = make_session(tmp_path / "inline")
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._shut_down_inline("keyboard hook failed to restart")
        # Documented, not asserted as desirable: this path loses the partial epoch, which
        # predates NEW-B5 and is out of its scope. What matters here is that it writes no
        # row at all, so it cannot write an unplaceable one.
        assert epoch_rows(store) == [], (
            "_shut_down_inline now writes an epoch row. If that is intended, it must pass "
            "a wall-clock pair the way _flush_epoch_locked does"
        )
    finally:
        session.quiesce()
        store.close()


def test_audit_hazard_the_start_boundary_pair_is_not_sampled_atomically(tmp_path):
    """HAZARD. The two clocks are read as two statements under two different locks.

    `start()` assigns `_next_epoch_start_ms` and then `_next_epoch_start_wall_ms` while
    holding `_hook_lock`; `_flush_epoch_locked` reads both while holding `_flush_lock`.
    Nothing excludes the two. A flush that lands between the two assignments reads the NEW
    monotonic boundary and the PREVIOUS session's wall boundary, and the resulting row
    passes both NOT NULL checks, so `select_upload_candidates()` offers a fabricated
    instant as an observed one -- the single thing NEW-B5 promises never happens.

    The interleaving is forced here rather than raced for, because it is narrow: the
    action layer serialises Start/Pause/Resume/End under `SessionController._action_lock`,
    and `start()` refuses while `_shutting_down`, so no SHIPPED caller can reach it today.
    What remains is `stop()` joining the epoch thread with a 5 s timeout: if that join
    times out while a flush is in progress, the next Resume reopens this window. Treat
    this as the reason to sample the pair once, together, rather than as a live defect.
    """
    import agent.src.collector as collector_module

    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(2, {"x_px": 1, "y_px": 1})
        session._flush_epoch(False)
        first = epoch_rows(store)[0]
        session.stop()

        # The precondition is SET, not inherited. This demonstration first triggered on
        # `_next_epoch_start_wall_ms == first["epoch_end_wall_ms"]`, which holds only if
        # stop() wrote no final row of its own -- and whether it does depends on what the
        # epoch thread happened to enqueue first, so the trigger fired only sometimes and
        # the test failed at random. A hazard demonstration that fires intermittently is
        # worse than none: it teaches a reader to re-run the suite instead of reading it.
        #
        # The stale wall boundary is therefore a value nothing in this run can produce,
        # so the tear is unmistakable and the trigger cannot miss it.
        STALE_WALL_MS = 1_600_000_000_123.0
        session._next_epoch_start_ms = None
        session._next_epoch_start_wall_ms = STALE_WALL_MS
        rows_before = len(epoch_rows(store))

        # Stand in for the other thread: run a flush at the instant start() has set the
        # monotonic boundary (collector.py:211) and has not yet set its wall counterpart
        # (collector.py:212).
        real_time = collector_module.time
        state = {"fired": False}

        class _InterleavingClock:
            def perf_counter(self):
                return real_time.perf_counter()

            def time(self):
                if (
                    not state["fired"]
                    and session._next_epoch_start_ms is not None
                    and session._next_epoch_start_wall_ms == STALE_WALL_MS
                ):
                    state["fired"] = True
                    session._queue.stamp_and_enqueue(2, {"x_px": 2, "y_px": 2})
                    session._flush_epoch(False)
                return real_time.time()

            def __getattr__(self, name):
                return getattr(real_time, name)

        try:
            collector_module.time = _InterleavingClock()
            session.start()
        finally:
            collector_module.time = real_time
        assert state["fired"], "the interleaving never happened; this test proves nothing"

        rows_after = epoch_rows(store)
        assert len(rows_after) > rows_before, "the interleaved flush wrote no row"
        torn = rows_after[rows_before]
        assert torn["epoch_start_wall_ms"] is not None
        assert torn["epoch_end_wall_ms"] is not None
        # The monotonic start came from the NEW start(); the wall start is the stale one
        # the previous session left behind, which is the tear.
        assert torn["epoch_start_wall_ms"] == STALE_WALL_MS, (
            "the pair did not tear, so the two reads are now atomic and this hazard "
            "demonstration should be removed deliberately rather than left as noise"
        )
        assert first["epoch_end_wall_ms"] != STALE_WALL_MS  # the sentinel really is foreign
        mono_span = torn["epoch_end_ms"] - torn["epoch_start_ms"]
        wall_span = torn["epoch_end_wall_ms"] - torn["epoch_start_wall_ms"]
        assert wall_span >= mono_span, (mono_span, wall_span)
        # And SQLite will hand that row to the uploader as a placeable epoch.
        candidates = [r["batch_id"] for r in store.select_upload_candidates()]
        assert torn["batch_id"] in candidates, (
            "the torn row was excluded from upload candidates, which would mean the "
            "NOT NULL filter catches a torn pair -- it does not, by construction"
        )
    finally:
        session.quiesce()
        store.close()


# ================================ Q5: migration and legacy-row compatibility

# The pre-NEW-B5 `epochs` and `rejected_epochs`, i.e. the current SCHEMA with exactly the
# two wall-clock columns removed. This is what an agent built before 2026-10-09 wrote.
_OLD_EPOCH_COLS = (
    "batch_id, session_id, epoch_start_ms, epoch_end_ms, click_rate_single, "
    "click_rate_double, scroll_px_s, typing_wpm, typing_error_rate, active_time_s, "
    "ram_pct, app_category, app_state, keyboard_latency_ms, mouse_idle_s, heatmap_grid, "
    "sensor_integrity_flag, integrity_reasons, sent, dropped_reason"
)


def _build_legacy_buffer(path, epochs=4, rejected=2):
    """An OLD-schema buffer with real rows in it. Returns a verbatim snapshot."""
    old_schema = SCHEMA
    for line in list(old_schema.splitlines()):
        if "wall_ms" in line:
            old_schema = old_schema.replace(line + "\n", "")
    assert "wall_ms" not in old_schema, "could not derive the pre-NEW-B5 schema from SCHEMA"
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(old_schema)
        for i in range(epochs):
            conn.execute(
                f"INSERT INTO epochs ({_OLD_EPOCH_COLS}) VALUES "
                "(?,?,?,?,1.5,0.5,120.0,45.0,0.02,42.0,61.5,'browser','active',88.0,3.5,"
                "'{\"12\": 3}',0,'[]',?,?)",
                (str(uuid.uuid4()), "LEGACY-S1", 1000.0 + i * 60_000, 61_000.0 + i * 60_000,
                 1 if i == 2 else 0, "server said 422" if i == 3 else None),
            )
        for i in range(rejected):
            conn.execute(
                "INSERT INTO rejected_epochs (session_id, epoch_start_ms, reasons, row_json) "
                "VALUES (?,?,?,?)",
                ("LEGACY-S1", 2000.0 + i, '["typing_wpm out of bounds"]', '{"typing_wpm": 999}'),
            )
        conn.commit()
        return _legacy_snapshot(conn)
    finally:
        conn.close()


def _legacy_snapshot(conn):
    return (
        [tuple(r) for r in conn.execute(f"SELECT rowid, {_OLD_EPOCH_COLS} FROM epochs ORDER BY rowid")],
        [tuple(r) for r in conn.execute(
            "SELECT id, session_id, epoch_start_ms, reasons, row_json, rejected_at "
            "FROM rejected_epochs ORDER BY id")],
    )


def _columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def test_audit_confirms_a_legacy_buffer_is_migrated_additively_and_never_backfilled(tmp_path):
    """CONFIRMS the whole legacy contract on a real OLD-schema buffer with rows in it.

    Every clause the implementation claims, checked in one place against one buffer: both
    tables gain both columns; every pre-existing value AND every rowid is byte-identical
    afterwards; nothing is back-filled; nothing is deleted; legacy rows are excluded from
    upload candidates but still visible through select_unsent(); and the migration is
    idempotent across repeated opens AND repeated direct calls.
    """
    db = tmp_path / "legacy.sqlite"
    before = _build_legacy_buffer(db)

    probe = sqlite3.connect(str(db))
    try:
        assert "epoch_start_wall_ms" not in _columns(probe, "epochs")
        assert "epoch_start_wall_ms" not in _columns(probe, "rejected_epochs")
    finally:
        probe.close()

    for opening in (1, 2, 3):
        store = SqliteEpochStore(db)
        try:
            conn = store._conn
            for table in ("epochs", "rejected_epochs"):
                assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= set(_columns(conn, table)), (
                    f"open #{opening}: {table} did not gain the NEW-B5 columns. On an "
                    "un-migrated buffer the first quarantined epoch would then raise "
                    "'table rejected_epochs has no column named epoch_start_wall_ms' and "
                    "the evidence would be lost to thread_errors"
                )
            assert _legacy_snapshot(conn) == before, (
                f"open #{opening} changed a pre-existing value or a rowid; the migration "
                "must be additive only"
            )
            assert conn.execute("SELECT COUNT(*) FROM epochs").fetchone()[0] == 4
            assert conn.execute("SELECT COUNT(*) FROM rejected_epochs").fetchone()[0] == 2
            assert conn.execute(
                "SELECT COUNT(*) FROM epochs WHERE epoch_start_wall_ms IS NULL "
                "AND epoch_end_wall_ms IS NULL"
            ).fetchone()[0] == 4, "a legacy row was back-filled with an invented instant"
            assert conn.execute(
                "SELECT COUNT(*) FROM rejected_epochs WHERE epoch_start_wall_ms IS NULL"
            ).fetchone()[0] == 2

            assert store.select_upload_candidates() == [], (
                "a legacy row with no observed wall boundary became an upload candidate; "
                "Build Spec 02 types raw_epochs.epoch_start as TIMESTAMPTZ NOT NULL, so "
                "there is no honest value to send for it"
            )
            # Still present, still countable, not dropped and not marked dropped.
            assert len(store.select_unsent()) == 2, [dict(r) for r in store.select_unsent()]
            assert store.count_unplaceable_epochs() == 2
            assert dict(store.counts()) == {
                "total": 4, "unsent": 2, "sent": 1, "dropped": 1, "flagged": 0, "rejected": 2,
            }

            # Idempotent when called directly, twice more, on an already-migrated buffer.
            store._ensure_wall_clock_columns()
            store._ensure_wall_clock_columns()
            assert _legacy_snapshot(conn) == before
            assert len(_columns(conn, "epochs")) == 22 + 5      # N9 (2026-10-21): + the five integrity columns
            assert len(_columns(conn, "rejected_epochs")) == 8 + 5     # N9 (2026-10-21): + the five integrity columns
        finally:
            store.close()


def test_audit_confirms_a_half_applied_migration_converges_on_the_next_open(tmp_path):
    """CONFIRMS the reason each ALTER is attempted separately.

    One column added and then the disk going away is the realistic interruption. The next
    open must add the three that are missing rather than seeing the first one and
    concluding the migration had already run.
    """
    db = tmp_path / "half.sqlite"
    before = _build_legacy_buffer(db, epochs=2, rejected=1)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("ALTER TABLE epochs ADD COLUMN epoch_start_wall_ms REAL")
        conn.commit()
    finally:
        conn.close()

    store = SqliteEpochStore(db)
    try:
        for table in ("epochs", "rejected_epochs"):
            assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= set(
                _columns(store._conn, table)
            ), f"{table} was left half-migrated"
        assert _legacy_snapshot(store._conn) == before
    finally:
        store.close()


def test_audit_confirms_half_stamped_rows_are_counted_and_never_upload_candidates(tmp_path):
    """CONFIRMS both directions of a half-stamped row, which is the shape a future partial
    write or a hand-edited buffer would produce. Build Spec 02 types BOTH boundaries NOT
    NULL, so one of two is not enough, and such a row must still be COUNTED -- round 1
    found that nothing in the suite would have noticed if it were not (review I, F1/P2).
    """
    store = SqliteEpochStore(tmp_path / "half_stamped.sqlite")
    try:
        cases = {
            "both": (1.7e12, 1.7e12 + 60_000.0),
            "start only": (1.7e12, None),
            "end only": (None, 1.7e12 + 60_000.0),
            "neither": (None, None),
        }
        for label, (start, end) in cases.items():
            _insert(store._conn, label, 0, start_wall=start, end_wall=end)
        candidates = {r["batch_id"] for r in store.select_upload_candidates()}
        assert candidates == {"both"}, (
            f"upload candidates were {sorted(candidates)}; a row missing either boundary "
            "has no honest value to send for that boundary"
        )
        assert store.count_unplaceable_epochs() == 3, (
            "count_unplaceable_epochs() must include half-stamped rows, or the retention "
            "decision would be made against an understated number"
        )
    finally:
        store.close()


def test_audit_confirms_a_read_only_buffer_surfaces_its_real_cause_only_when_it_must(
    tmp_path,
):
    """CONFIRMS the G-1 rule AND that it does not misfire.

    An un-migrated read-only buffer must fail with the real cause rather than resurfacing
    later as "no such column". But an ALREADY-migrated read-only buffer must still OPEN:
    SQLite rejects a duplicate ADD COLUMN before it needs the write lock, so the tolerated
    error arrives first. If that order ever changed, a buffer on read-only media would
    stop opening although no migration was needed.
    """
    def make_read_only(path):
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(path) + suffix)
            if candidate.exists():
                os.chmod(candidate, stat.S_IREAD)

    def make_writable(path):
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(path) + suffix)
            if candidate.exists():
                os.chmod(candidate, stat.S_IWRITE | stat.S_IREAD)

    un_migrated = tmp_path / "ro_legacy.sqlite"
    _build_legacy_buffer(un_migrated, epochs=1, rejected=1)
    make_read_only(un_migrated)
    try:
        with pytest.raises(sqlite3.OperationalError) as caught:
            SqliteEpochStore(un_migrated)
        message = str(caught.value).lower()
        assert "readonly" in message or "read-only" in message, (
            f"the real cause was masked; got {caught.value!r}. A migration that cannot "
            "write must say so, not resurface as 'no such column: epoch_start_wall_ms' "
            "at the first insert"
        )
        assert "no such column" not in message
    finally:
        make_writable(un_migrated)

    already = tmp_path / "ro_migrated.sqlite"
    _build_legacy_buffer(already, epochs=1, rejected=1)
    SqliteEpochStore(already).close()
    make_read_only(already)
    try:
        store = SqliteEpochStore(already)
        try:
            assert len(_columns(store._conn, "epochs")) == 22 + 5      # N9 (2026-10-21): + the five integrity columns
        finally:
            store.close()
    finally:
        make_writable(already)


def test_audit_confirms_a_locked_already_migrated_buffer_opens_without_waiting(tmp_path):
    """CONFIRMS the NEW-E1 property for THIS migration: the four ALTERs that will all fail
    as duplicates do not need the write lock, so the common case -- every launch after the
    first -- cannot stall behind another writer.

    The un-migrated case is deliberately NOT asserted here. Measured separately, it waits
    out the full 30 s busy timeout and then fails, which is reported as finding D-3; a
    test that waited 30 s has no place in the suite.
    """
    db = tmp_path / "locked.sqlite"
    _build_legacy_buffer(db, epochs=1, rejected=1)
    SqliteEpochStore(db).close()

    holder = sqlite3.connect(str(db), isolation_level=None, timeout=1.0)
    try:
        holder.execute("PRAGMA journal_mode=WAL")
        holder.execute("BEGIN EXCLUSIVE")
        started = time.perf_counter()
        store = SqliteEpochStore(db)
        elapsed = time.perf_counter() - started
        try:
            assert len(_columns(store._conn, "epochs")) == 22 + 5      # N9 (2026-10-21): + the five integrity columns
        finally:
            store.close()
        assert elapsed < 5.0, (
            f"opening an already-migrated buffer behind a write transaction took "
            f"{elapsed:.2f} s. The duplicate-column failures must not need the write "
            "lock, or every launch stalls behind any other writer (Phase E, NEW-E1)"
        )
    finally:
        try:
            holder.execute("ROLLBACK")
        except sqlite3.OperationalError:
            pass
        holder.close()


def test_audit_confirms_a_buffer_predating_the_quarantine_table_still_opens(tmp_path):
    """CONFIRMS that the migration's ALTER on `rejected_epochs` cannot be reached before
    that table exists.

    `_ensure_wall_clock_columns` tolerates only "duplicate column name", so an ALTER on a
    missing table would raise "no such table" and the buffer could never be opened again.
    What prevents it is that __init__ runs the CREATE TABLE IF NOT EXISTS script first.
    This pins that ordering, which is invisible in the migration method itself.
    """
    db = tmp_path / "no_quarantine.sqlite"
    _build_legacy_buffer(db, epochs=1, rejected=1)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("DROP TABLE rejected_epochs")
        conn.commit()
    finally:
        conn.close()

    store = SqliteEpochStore(db)
    try:
        assert {"epoch_start_wall_ms", "epoch_end_wall_ms"} <= set(
            _columns(store._conn, "rejected_epochs")
        )
        assert store._conn.execute("SELECT COUNT(*) FROM epochs").fetchone()[0] == 1
    finally:
        store.close()


def test_audit_hazard_a_same_named_column_of_the_wrong_type_is_accepted_silently(tmp_path):
    """HAZARD, re-verifying review I's F5 observation independently.

    "duplicate column name" is tolerated whatever the existing column's type, and nothing
    checks it afterwards. A buffer whose wall columns are TEXT keeps them, stores the
    stamp as a string, and still satisfies `IS NOT NULL` -- so it is offered for upload.
    It needs a foreign or hand-edited schema to arise and no build of this project creates
    one, which is why this is recorded rather than raised as a defect.
    """
    db = tmp_path / "wrong_type.sqlite"
    _build_legacy_buffer(db, epochs=0, rejected=0)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("ALTER TABLE epochs ADD COLUMN epoch_start_wall_ms TEXT")
        conn.execute("ALTER TABLE epochs ADD COLUMN epoch_end_wall_ms TEXT")
        conn.commit()
    finally:
        conn.close()

    store = SqliteEpochStore(db)
    try:
        types = {
            r[1]: r[2] for r in store._conn.execute("PRAGMA table_info(epochs)") if "wall" in r[1]
        }
        assert types == {"epoch_start_wall_ms": "TEXT", "epoch_end_wall_ms": "TEXT"}, types
        _insert(store._conn, "W0", 0)
        stored = store._conn.execute(
            "SELECT epoch_start_wall_ms, typeof(epoch_start_wall_ms) FROM epochs"
        ).fetchone()
        assert stored[1] == "text", stored
        assert len(store.select_upload_candidates()) == 1, (
            "if this row is no longer an upload candidate, eligibility has gained a type "
            "check and this hazard note is stale"
        )
    finally:
        store.close()


# ============ Q6: the wall-clock change must not alter any interval calculation

# `epochs` minus the two NEW-B5 columns and minus `batch_id` (a fresh uuid4 on every
# insert, so it can never match across two runs). Everything a feature calculation can
# reach is in here, including both monotonic boundaries.
_NON_WALL_EPOCH_COLS = (
    "session_id", "epoch_start_ms", "epoch_end_ms", "click_rate_single",
    "click_rate_double", "scroll_px_s", "typing_wpm", "typing_error_rate",
    "active_time_s", "ram_pct", "app_category", "app_state", "keyboard_latency_ms",
    "mouse_idle_s", "heatmap_grid", "sensor_integrity_flag", "integrity_reasons",
    "sent", "dropped_reason",
)

_LEGACY_MODULE_NAME = "agent.src._audit_legacy_collector"

# A fixed foreground sample, so ram_pct/app_category/app_state cannot differ between the
# two runs for a reason that has nothing to do with NEW-B5.
_FIXED_SAMPLE = {"app_category": "ide", "ram_pct": 41.5, "input_near": True}


class _ScriptedClock:
    """perf_counter() and time() return whatever was last assigned.

    Deliberately NOT auto-advancing. The live collector calls `time.time()` more often
    than the derived legacy collector does, so a clock that advanced per call would hand
    the two runs different `perf_counter` sequences and the comparison would be measuring
    the harness. A clock that only moves when this test moves it makes the call COUNT
    irrelevant, which is what makes the two runs comparable at all.
    """

    def __init__(self, real):
        self._real = real
        self.t = 10_000.0  # "uptime" seconds
        self.w = 1_700_000_000.0  # "wall clock" seconds

    def perf_counter(self):
        return self.t

    def time(self):
        return self.w

    def advance(self, ms):
        self.t += ms / 1000.0
        self.w += ms / 1000.0

    def __getattr__(self, name):
        return getattr(self._real, name)


def _derive_legacy_collector():
    """A pre-NEW-B5 collector, derived from the shipped one by deletion.

    There is no git baseline in this repository (no commits), and review I recorded that
    no baseline for this question exists, so the comparison subject has to be built. Every
    source line containing the identifier fragment `wall_ms` is deleted -- which is exactly
    the ten statements NEW-B5 added to this file and nothing else, because the surrounding
    comments do not contain that fragment. The result is exec'd as its own module with
    `__package__` set, so its relative imports bind to the same shared modules the real
    collector uses.

    Returns (module, dropped_lines). The caller must pop it from sys.modules.
    """
    source = COLLECTOR_PATH.read_text(encoding="utf-8")
    kept, dropped = [], []
    for line in source.splitlines():
        (dropped if "wall_ms" in line else kept).append(line)
    legacy_source = "\n".join(kept) + "\n"
    assert "wall_ms" not in legacy_source, "the strip left a wall_ms statement behind"
    assert 8 <= len(dropped) <= 24, (
        f"deleting every line containing 'wall_ms' removed {len(dropped)} lines, which is "
        f"outside the expected range for NEW-B5's additions to this file: {dropped}"
    )
    for line in dropped:
        assert not line.strip().startswith("#"), (
            f"a COMMENT was deleted as well as the statements, so the derived collector "
            f"differs from the shipped one by more than NEW-B5's code: {line!r}"
        )
    module = types.ModuleType(_LEGACY_MODULE_NAME)
    module.__file__ = str(COLLECTOR_PATH)
    module.__package__ = "agent.src"
    sys.modules[_LEGACY_MODULE_NAME] = module
    exec(compile(legacy_source, "<derived legacy collector>", "exec"), module.__dict__)
    return module, dropped


def _event_script(seed):
    """A deterministic (dt_ms, kind, payload) list for one epoch."""
    rng = random.Random(seed)
    out = []
    keys = ["a", "b", "c", "e", "space", "shift", "backspace", "t", "h", "i"]
    for _ in range(rng.randint(8, 50)):
        dt = rng.choice([1.0, 5.0, 17.0, 40.0, 120.0, 350.0])
        pick = rng.random()
        if pick < 0.45:
            key = rng.choice(keys)
            out.append((dt, "key", {"key": key, "is_down": True}))
            out.append((rng.choice([8.0, 30.0, 90.0]), "key", {"key": key, "is_down": False}))
        elif pick < 0.65:
            x, y = rng.randint(0, SCREEN_W - 1), rng.randint(0, SCREEN_H - 1)
            out.append((dt, "click", {"x_px": x, "y_px": y, "button": "left", "is_down": True}))
            out.append((6.0, "click", {"x_px": x, "y_px": y, "button": "left", "is_down": False}))
        elif pick < 0.8:
            out.append((dt, "scroll", {"x_px": rng.randint(0, SCREEN_W - 1),
                                       "y_px": rng.randint(0, SCREEN_H - 1),
                                       "dx": 0, "dy": rng.choice([-3, -1, 1, 2])}))
        else:
            out.append((dt, "move", {"x_px": rng.randint(0, SCREEN_W - 1),
                                     "y_px": rng.randint(0, SCREEN_H - 1)}))
    return out


def _drive(module, db_path, seeds, quarantine=False, perturb=False):
    """Drives one collector module over `seeds`, one epoch per seed.

    Returns (epoch rows as dicts of the non-wall columns, rejected rows, wall pairs).
    """
    import agent.src.hooks.event_queue as event_queue_module

    clock = _ScriptedClock(module.time)
    saved = {
        "time": module.time,
        "eq_time": event_queue_module.time,
        "sample": module.sample_foreground,
        "pids": module.get_own_pids,
        "validate": module.validate_epoch_row,
    }
    module.time = clock
    event_queue_module.time = clock  # the queue stamps events with perf_counter too
    module.sample_foreground = lambda own_pids: dict(_FIXED_SAMPLE)
    module.get_own_pids = lambda: frozenset()
    if quarantine:
        module.validate_epoch_row = lambda row: ["typing_wpm out of bounds (forced)"]

    store = open_store(db_path)
    session = None
    try:
        session = module.CollectorSession(
            store=store,
            session_id="Q6-SESSION",
            epoch_length_s=60,
            sample_interval_s=3600,
            double_click_ms=500,
            screen_w=SCREEN_W,
            screen_h=SCREEN_H,
        )
        session.start()
        for seed in seeds:
            for dt_ms, kind, payload in _event_script(seed):
                clock.advance(dt_ms)
                session._queue.stamp_and_enqueue(kind, payload)
            if perturb:
                # NEGATIVE CONTROL. One extra click per epoch. If the comparison below
                # cannot see this, then "0 mismatches" would prove nothing at all.
                clock.advance(0.05)
                session._queue.stamp_and_enqueue(
                    "click", {"x_px": 11, "y_px": 11, "button": "left", "is_down": True}
                )
            clock.advance(1000.0)
            session._flush_epoch(False)
        clock.advance(500.0)
        session.stop()
        rows = [
            {column: row[column] for column in _NON_WALL_EPOCH_COLS}
            for row in store._conn.execute("SELECT * FROM epochs ORDER BY rowid")
        ]
        rejected = [
            (row["session_id"], row["epoch_start_ms"], row["reasons"], row["row_json"])
            for row in store._conn.execute("SELECT * FROM rejected_epochs ORDER BY id")
        ]
        wall = [
            (row["epoch_start_wall_ms"], row["epoch_end_wall_ms"])
            for row in store._conn.execute(
                "SELECT epoch_start_wall_ms, epoch_end_wall_ms FROM epochs ORDER BY rowid"
            )
        ]
        return rows, rejected, wall
    finally:
        if session is not None:
            session.quiesce()
        store.close()
        module.time = saved["time"]
        event_queue_module.time = saved["eq_time"]
        module.sample_foreground = saved["sample"]
        module.get_own_pids = saved["pids"]
        module.validate_epoch_row = saved["validate"]


def test_audit_confirms_the_wall_clock_statements_change_no_interval_calculation(tmp_path):
    """CONFIRMS Q6 by differential execution, with a negative control.

    There is no pre-NEW-B5 baseline in this repository to diff against, so one is derived
    by deleting the ten statements that mention `wall_ms` from collector.py, and both
    collectors are driven over the same deterministic event streams under a scripted clock.
    Every non-wall column of every resulting row is compared, including both monotonic
    boundaries, and the quarantine path is compared as well -- `rejected_epochs.row_json`
    carries the whole EpochRow, so that comparison covers every feature value the row held.

    The negative control is the part that makes a clean result mean something: the same
    comparison is re-run with ONE extra click added per epoch to the legacy run, and it
    must report mismatches. A differential test that cannot fail is not evidence.
    """
    legacy, dropped = _derive_legacy_collector()
    try:
        seeds = list(range(1, 31))
        batches = [seeds[i:i + 5] for i in range(0, len(seeds), 5)]
        rows_compared = 0
        values_compared = 0
        mismatches = []
        wall_pairs_present = 0

        for index, batch in enumerate(batches):
            live_rows, live_rejected, live_wall = _drive(
                collector_module, tmp_path / f"live{index}.sqlite", batch
            )
            legacy_rows, legacy_rejected, legacy_wall = _drive(
                legacy, tmp_path / f"legacy{index}.sqlite", batch
            )
            assert len(live_rows) == len(legacy_rows) == len(batch), (
                f"batch {index} wrote {len(live_rows)} live rows and {len(legacy_rows)} "
                f"legacy rows for {len(batch)} epochs"
            )
            # The strip really did remove the stamping, and the shipped one really does
            # stamp -- otherwise the two runs would agree for the wrong reason.
            assert all(s is None and e is None for s, e in legacy_wall), legacy_wall
            assert all(
                s is not None and e is not None and s > WALL_CLOCK_FLOOR_MS
                for s, e in live_wall
            ), live_wall
            wall_pairs_present += len(live_wall)

            for position, (live_row, legacy_row) in enumerate(zip(live_rows, legacy_rows)):
                rows_compared += 1
                for column in _NON_WALL_EPOCH_COLS:
                    values_compared += 1
                    if live_row[column] != legacy_row[column]:
                        mismatches.append(
                            (index, position, column, live_row[column], legacy_row[column])
                        )
            assert live_rejected == legacy_rejected == [], (
                "these streams were not meant to be quarantined; the quarantine "
                "comparison is the separate one below"
            )

        assert mismatches == [], (
            f"the wall-clock statements changed {len(mismatches)} column value(s) across "
            f"{rows_compared} epochs: {mismatches[:10]}"
        )
        assert rows_compared == 30 and values_compared == 30 * len(_NON_WALL_EPOCH_COLS)
        assert wall_pairs_present == 30

        # The quarantine path, same differential. row_json holds the entire EpochRow.
        q_live_rows, q_live_rejected, _ = _drive(
            collector_module, tmp_path / "qlive.sqlite", seeds[:5], quarantine=True
        )
        q_legacy_rows, q_legacy_rejected, _ = _drive(
            legacy, tmp_path / "qlegacy.sqlite", seeds[:5], quarantine=True
        )
        assert len(q_live_rejected) == 5, q_live_rejected
        assert q_live_rows == q_legacy_rows == [], (q_live_rows, q_legacy_rows)
        assert q_live_rejected == q_legacy_rejected, (
            "the wall-clock statements changed a quarantined row's evidence"
        )

        # NEGATIVE CONTROL.
        control_live, _, _ = _drive(collector_module, tmp_path / "clive.sqlite", seeds[:5])
        control_legacy, _, _ = _drive(
            legacy, tmp_path / "clegacy.sqlite", seeds[:5], perturb=True
        )
        control_diffs = [
            column
            for live_row, legacy_row in zip(control_live, control_legacy)
            for column in _NON_WALL_EPOCH_COLS
            if live_row[column] != legacy_row[column]
        ]
        assert control_diffs, (
            "the negative control found NO difference although one extra click was added "
            "to every epoch of the legacy run, so this comparison cannot detect a change "
            "and the clean result above proves nothing"
        )
        # 2026-10-21 (N9, O-1): one more statement uses the wall-clock pair -- `wall_bounds = (...)`, which hands it to
        # the clock-integrity fact. Deleting it leaves `wall_bounds = (None, None)`: the derived collector stays valid
        # and records the clock fact as not measured, which no compared (non-wall) column depends on.
        assert len(dropped) == 11, (
            f"NEW-B5's footprint in collector.py is now {len(dropped)} statements, not the "
            f"10 this audit measured. Re-read them before trusting the result: {dropped}"
        )
    finally:
        sys.modules.pop(_LEGACY_MODULE_NAME, None)
