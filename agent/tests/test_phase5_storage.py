"""Phase 5 (A4): participant-data and storage integrity — failure paths of the local buffer.

Requirements (derived, not recorded from output):
- The buffer is where a participant's measurements live and "preservation" is its purpose
  (sqlite_store.py: WAL "survives a process kill better"; commits immediately so a minute is not lost).
  A damaged buffer must therefore (a) never be overwritten, truncated or "repaired" silently, and
  (b) be reported to the participant as a visible message, not a silent exit (CLAUDE.md "Environment
  traps": under pythonw there is no console).
- A row that was committed before a hard kill must be there after the next open (WAL durability).
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import agent.src.main as main_mod
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.ui import notify

ROOT = Path(__file__).resolve().parents[2]


def _isolate(monkeypatch, tmp_path):
    log_path, db_path = tmp_path / "agent.log", tmp_path / "epochs.sqlite"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(main_mod, "read_install_id", lambda: "20261015000000-is-TESTTEST.tmp")
    shown = []
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: shown.append(a))
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])
    return log_path, db_path, shown


@pytest.mark.parametrize("payload", [b"this is not a database" * 100, os.urandom(4096)])
def test_p5_a_damaged_buffer_is_reported_and_left_untouched(tmp_path, monkeypatch, payload):
    log_path, db_path, shown = _isolate(monkeypatch, tmp_path)
    db_path.write_bytes(payload)

    assert main_mod.main() == 1

    assert db_path.read_bytes() == payload, "a damaged buffer must never be overwritten or repaired silently"
    assert len(shown) == 1, "the participant must be told (no console under pythonw)"
    assert "DatabaseError" in log_path.read_text(encoding="utf-8")


def test_p5_a_row_committed_before_a_hard_kill_is_there_after_reopening(tmp_path):
    db = tmp_path / "killed.sqlite"
    child = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {str(ROOT)!r})
        from agent.src.buffer.sqlite_store import SqliteEpochStore
        from agent.src.features.epoch import EpochRow
        import dataclasses
        names = {{f.name for f in dataclasses.fields(EpochRow) if f.default is dataclasses.MISSING
                  and f.default_factory is dataclasses.MISSING}}
        fill = {{"app_category": "other", "app_state": "idle", "heatmap_grid": {{}}}}
        row = EpochRow(**{{n: fill.get(n, 0.0) for n in names}})
        store = SqliteEpochStore({str(db)!r})
        for i in range(3):
            store.insert_epoch(row, "S-KILL", epoch_start_wall_ms=1.0 + i, epoch_end_wall_ms=2.0 + i)
        os._exit(0)   # a hard kill: no close(), no checkpoint, no atexit
    """)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run([sys.executable, "-c", child], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr

    reopened = SqliteEpochStore(db)
    rows = reopened.select_unsent(limit=10)
    reopened.close()
    assert [r["session_id"] for r in rows] == ["S-KILL"] * 3
    assert all(r["sent"] == 0 for r in rows)


def test_p5_the_buffer_is_in_wal_mode_with_full_synchronous(tmp_path):
    """The documented reason for WAL ('survives a process kill') only holds if the pragmas are really set."""
    store = SqliteEpochStore(tmp_path / "wal.sqlite")
    conn = store._conn
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2     # FULL
    store.close()


# ---------------------------------------------------------------- the agreement's "not saved" sentence
def test_p5_no_personal_detail_reaches_the_buffer_files_or_the_log_after_a_full_enrollment(tmp_path, monkeypatch):
    """Agreement section 5 says name, age, work field, email, password and recovery answers are 'not saved on
    this computer'. This scans the raw bytes of the database, its WAL and the log for each of them."""
    from agent.src import consent_gate, enrollment_controller as ec

    log = []
    monkeypatch.setattr(notify, "log", lambda m: log.append(m))
    canaries = {
        "full_name": "Canary Zaynab Nofal", "email": "canary.zaynab@example.org",
        "password": "ZEBRA-PW-7391-xq#", "q1": "CANARY-QUESTION-ONE-4417?",
        "a1": "CANARY-ANSWER-ONE-8842", "a2": "CANARY-ANSWER-TWO-1903", "a3": "CANARY-ANSWER-THREE-5560",
    }
    db = tmp_path / "epochs.sqlite"
    store = SqliteEpochStore(db)
    controller = ec.EnrollmentController(store, "20261015000000-is-TESTTEST.tmp", "DEVICE-ID",
                                         clock=lambda: "2026-10-15T10:00:00+00:00")
    d = controller.draft
    d.full_name, d.age, d.work_field, d.email = canaries["full_name"], "31", "accounting_audit_tax", canaries["email"]
    d.password = d.confirm_password = canaries["password"]
    d.questions = [canaries["q1"], "Q two?", "Q three?"]
    d.answers = [canaries["a1"], canaries["a2"], canaries["a3"]]
    d.agreed, d.agreed_version = True, consent_gate.CONSENT_VERSION
    try:
        assert controller.confirm_enrollment() == ec.OK
    finally:
        store.close()

    blobs = [p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith("epochs.sqlite")]
    blobs.append("\n".join(log).encode("utf-8"))
    for name, value in canaries.items():
        for blob in blobs:
            assert value.encode("utf-8") not in blob, name


# ---------------------------------------------------------------- FI-07 at source level: a non-ASCII path
ARABIC = "أشيائي éü"      # أشيائي éü, with a space


def test_p5_fi07_the_buffer_the_log_the_marker_and_the_env_file_work_under_a_non_ascii_path(tmp_path, monkeypatch):
    """CLAUDE.md 'Environment traps': the repository path is non-ASCII and the .lnk shortcut broke on it.
    Source-level readiness only; the packaged exe under a non-ASCII install path is the Phase 7 FI-07 check."""
    from agent.src import config
    from agent.src.platform import install_id as iid

    root = tmp_path / ARABIC
    root.mkdir()
    # buffer + WAL
    store = SqliteEpochStore(root / ".guardianx" / "epochs.sqlite")
    store.set_client_state("k", "v")
    assert store.get_client_state("k") == "v"
    store.close()
    assert SqliteEpochStore(root / ".guardianx" / "epochs.sqlite").get_client_state("k") == "v"
    # log (log() swallows its own failures, so check the line really landed)
    monkeypatch.setattr(notify, "LOG_PATH", root / ".guardianx" / "agent.log")
    notify.log("non-ascii path check")
    assert "non-ascii path check" in (root / ".guardianx" / "agent.log").read_text(encoding="utf-8")
    # install marker next to a frozen exe in a non-ASCII folder
    exe = root / "GuardianX.exe"
    exe.write_bytes(b"")
    (root / iid.INSTALL_ID_FILENAME).write_text("20261015000000-is-ABCDEFGH.tmp", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert iid.read_install_id() == "20261015000000-is-ABCDEFGH.tmp"
    # .env parsing
    env = root / ".env"
    env.write_text("EPOCH_LENGTH_SECONDS=60\n", encoding="utf-8")
    assert config.parse_env_file(env) == {"EPOCH_LENGTH_SECONDS": "60"}


# ---------------------------------------------------------------- D-6: quarantine must keep the whole row as evidence
def _row_with(**changes):
    import dataclasses
    from agent.src.features.epoch import EpochRow
    names = {f.name for f in dataclasses.fields(EpochRow)
             if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING}
    fill = {"app_category": "other", "app_state": "idle", "heatmap_grid": {}}
    row = EpochRow(**{n: fill.get(n, 0.0) for n in names})
    for k, v in changes.items():
        setattr(row, k, v)
    return row


def test_p5_a_quarantined_row_keeps_its_integrity_reasons_not_only_the_flag(tmp_path):
    """sqlite_store.py's own schema comment: 'the whole row is kept as JSON alongside the reason, because a rejected
    row with no evidence is the same as a row that vanished'; PHASE_LOG records only `keys_still_held` as excluded
    (it is not JSON serialisable). A row that fails bounds AND the §07 integrity checks must still say why the sensor
    was flagged — the central idea of the project is recording measurement failure, not just that it happened."""
    import json
    store = SqliteEpochStore(tmp_path / "q.sqlite")
    reasons = ["sequence gap: 4 -> 9 (4 event(s) dropped)", "key-up with no matching key-down (seq 5)"]
    store.insert_rejected(_row_with(typing_wpm=400.0, sensor_integrity_flag=True, integrity_reasons=reasons),
                          "S-Q", ["typing_wpm=400.0 exceeds the spec maximum of 220"])
    stored = json.loads(store.select_rejected()[0]["row_json"])
    store.close()
    assert stored["sensor_integrity_flag"] is True
    assert stored["integrity_reasons"] == reasons
    assert "keys_still_held" not in stored            # still excluded: KeyEvent objects, not JSON
