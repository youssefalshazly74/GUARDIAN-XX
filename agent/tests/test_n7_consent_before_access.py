"""Project tests: consent is verified before the participant's buffer is upgraded or written, and a session stops
when consent becomes invalid (security remediation 2026-10-21; finding N7; Policy P04 "The software SHALL verify
consent before touching any participant file, including database upgrades. It SHALL stop a session immediately if
consent becomes invalid.").

Every buffer here is a disposable synthetic copy in pytest's temporary folder, built by test_buffer_migration's
rc.2 builder (version 0, WAL, real-shaped but synthetic rows). No real profile is read. A local consent record is a
technical gate only; nothing here is evidence of written study consent.
"""

import hashlib
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

import agent.src.main as main_mod
from agent.src import consent_gate
from agent.src.buffer import sqlite_store
from agent.src.buffer.sqlite_store import SqliteEpochStore, probe_client_state
from agent.src.collector import CollectorSession
from agent.tests.test_buffer_migration import backups, build_rc2_buffer, digest, user_version

INSTALL = "20261021000000-is-SYNTHETIC.tmp"


def _file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _companions(path):
    return sorted(p.name for p in Path(path).parent.iterdir() if p.name.startswith(Path(path).name + "-"))


def _write_consent(path, version, install_id=INSTALL):
    con = sqlite3.connect(str(path))
    for key, value in ((consent_gate.CONSENT_VERSION_KEY, version), (consent_gate.CONSENT_AGREED_AT_KEY,
                       "2026-10-20T10:00:00+00:00"), (consent_gate.CONSENT_INSTALL_ID_KEY, install_id)):
        con.execute("INSERT OR REPLACE INTO client_state (key, value) VALUES (?, ?)", (key, value))
    con.commit()
    con.close()


# ------------------------------------------------------------------------------------------- the read-only probe

def test_no_buffer_means_nothing_to_probe(tmp_path):
    assert probe_client_state(tmp_path / "epochs.sqlite") is None
    assert not (tmp_path / "epochs.sqlite").exists()                 # the probe created nothing


def test_the_probe_reads_the_agreement_and_leaves_the_file_and_folder_as_they_were(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    _write_consent(db, "2026-10-15.v4")
    before_sha, before_files = _file_sha(db), _companions(db)
    facts = probe_client_state(db)
    assert facts == {"consent_version": "2026-10-15.v4", "consent_agreed_at": "2026-10-20T10:00:00+00:00",
                     "consent_install_id": INSTALL, "enrollment": "dev-stub"}
    assert _file_sha(db) == before_sha                                # not one byte of the buffer changed
    assert _companions(db) == before_files                            # no -wal/-shm left behind


def test_the_probe_works_under_a_non_ascii_path_with_spaces(tmp_path):
    folder = tmp_path / "أشيائي éü" / ".guardianx"
    folder.mkdir(parents=True)
    db = folder / "epochs.sqlite"
    build_rc2_buffer(db)
    assert probe_client_state(db)["enrollment"] == "dev-stub"


def test_a_damaged_file_makes_the_probe_raise_not_guess(tmp_path):
    db = tmp_path / "epochs.sqlite"
    db.write_bytes(b"this is not a database" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        probe_client_state(db)


# ------------------------------------------------------------------------------------------- the deferred open

def test_a_deferred_open_upgrades_nothing_backs_up_nothing_and_changes_no_data(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    before = digest(db)
    store = SqliteEpochStore(db, defer_upgrade=True)
    try:
        assert store.upgrade_deferred and store.schema_status["result"] == "deferred"
        assert store.get_client_state("enrollment") == "dev-stub"
    finally:
        store.close()
    assert user_version(db) == 0 and backups(db) == []
    assert digest(db) == before


def test_recording_a_new_agreement_in_a_deferred_buffer_then_completing_runs_the_upgrade_once(tmp_path):
    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    _write_consent(db, "2026-10-15.v4")                              # CN-05: stored under the previous version
    store = SqliteEpochStore(db, defer_upgrade=True)
    try:
        assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VERSION_CHANGED
        consent_gate.record(store, install_id=INSTALL)               # the participant agrees again
        assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VALID
        assert user_version(db) == 0 and backups(db) == []           # agreeing alone upgraded nothing
        status = store.complete_upgrade()
        assert status["result"] == "migrated" and not store.upgrade_deferred
        assert store.complete_upgrade() is status                    # idempotent
    finally:
        store.close()
    assert user_version(db) == sqlite_store.BUFFER_SCHEMA_VERSION and len(backups(db)) == 1


def test_a_new_buffer_is_created_normally_even_when_deferral_is_asked(tmp_path):
    store = SqliteEpochStore(tmp_path / "epochs.sqlite", defer_upgrade=True)
    try:
        assert not store.upgrade_deferred and store.schema_status["result"] == "created"
    finally:
        store.close()


# ------------------------------------------------------------------------------------------- the startup order

@pytest.fixture
def isolated_main(tmp_path, monkeypatch):
    db = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(main_mod, "read_install_id", lambda: INSTALL)
    monkeypatch.setattr(consent_gate, "read_install_id", lambda: INSTALL)
    monkeypatch.setattr(main_mod.sys, "argv", ["GuardianX.exe"])
    return db


def _stale_rows(db):
    con = sqlite3.connect(str(db))
    try:
        return con.execute("SELECT session_id FROM local_sessions WHERE status = 'active'").fetchall()
    finally:
        con.close()


@pytest.mark.parametrize("stored", ["2026-10-15.v4", None])          # version changed / never agreed
def test_startup_without_a_valid_agreement_leaves_an_old_buffer_untouched(isolated_main, stored):
    db = isolated_main
    build_rc2_buffer(db)
    if stored:
        _write_consent(db, stored)
    before = digest(db)
    assert main_mod.main() == 0
    assert user_version(db) == 0 and backups(db) == []               # no upgrade, no backup
    assert _stale_rows(db) == [("S-B",)]                             # not even the stale-session clean-up
    assert digest(db) == before


def test_startup_with_a_valid_agreement_upgrades_as_before(isolated_main):
    db = isolated_main
    build_rc2_buffer(db)
    _write_consent(db, consent_gate.CONSENT_VERSION)
    assert main_mod.main() == 0
    assert user_version(db) == sqlite_store.BUFFER_SCHEMA_VERSION and len(backups(db)) == 1
    assert _stale_rows(db) == []


def test_an_unreadable_buffer_is_treated_as_not_verified(isolated_main, monkeypatch):
    db = isolated_main
    build_rc2_buffer(db)
    _write_consent(db, consent_gate.CONSENT_VERSION)

    def boom(_path):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(sqlite_store, "probe_client_state", boom)
    assert main_mod._consent_before_opening(db, INSTALL) == "unreadable"


def test_the_consent_probe_comes_before_the_store_is_opened(isolated_main, monkeypatch):
    db = isolated_main
    build_rc2_buffer(db)
    order = []
    real_probe, real_open = sqlite_store.probe_client_state, main_mod.open_store
    monkeypatch.setattr(sqlite_store, "probe_client_state", lambda p: order.append("probe") or real_probe(p))
    monkeypatch.setattr(main_mod, "open_store", lambda p, **k: order.append(("open", k)) or real_open(p, **k))
    assert main_mod.main() == 0
    # sealed=False: conftest turns sealing off for this plaintext-file test (the sealed path: test_n4_sealed_store.py)
    assert order[0] == "probe" and order[1] == ("open", {"defer_upgrade": True, "sealed": False})


# ------------------------------------------------------------------------------------------- mid-session stop

def _session(store, check, sample_interval_s=0.05):
    return CollectorSession(store=store, session_id="S-N7", epoch_length_s=60, sample_interval_s=sample_interval_s,
                            double_click_ms=500, screen_w=1920, screen_h=1080, consent_check=check)


def _wait(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.02)
    return predicate()


def _join_consent_threads():
    for t in threading.enumerate():
        if t.name == "consent-invalid-shutdown":
            t.join(timeout=5)


def test_measuring_stops_within_a_sampler_tick_once_consent_becomes_invalid(tmp_path, monkeypatch):
    from agent.src.ui import notify

    shown = []
    monkeypatch.setattr(notify, "show_error", lambda *a, **k: shown.append(a))
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    valid = {"now": True}
    session = _session(store, lambda: valid["now"])
    try:
        session.start()
        assert session.is_running()
        valid["now"] = False
        assert _wait(lambda: session.consent_revoked and not session.is_running())
        _join_consent_threads()
        assert session.epochs_written() == 0
        con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
        assert con.execute("SELECT COUNT(*) FROM epochs").fetchone()[0] == 0
        con.close()
        assert len(shown) == 1 and "agreement" in shown[0][0]
    finally:
        session.quiesce()
        _join_consent_threads()
        store.close()


def test_no_epoch_is_written_after_consent_becomes_invalid_not_even_the_final_one(tmp_path, monkeypatch):
    from agent.src.ui import notify

    monkeypatch.setattr(notify, "show_error", lambda *a, **k: None)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    session = _session(store, lambda: False, sample_interval_s=3600)    # only the flush path checks here
    try:
        assert session._flush_epoch(True) is None and session._flush_epoch(False) is None
        assert session.consent_revoked and session.epochs_written() == 0
        con = sqlite3.connect(str(tmp_path / "epochs.sqlite"))
        assert con.execute("SELECT COUNT(*) FROM epochs").fetchone()[0] == 0
        con.close()
    finally:
        session.quiesce()
        _join_consent_threads()
        store.close()


def test_a_consent_check_that_raises_counts_as_invalid(tmp_path, monkeypatch):
    from agent.src.ui import notify

    monkeypatch.setattr(notify, "show_error", lambda *a, **k: None)
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")

    def broken():
        raise RuntimeError("cannot read the agreement")

    session = _session(store, broken)
    try:
        assert session._consent_still_valid() is False
    finally:
        session.quiesce()
        _join_consent_threads()
        store.close()


def test_main_wires_the_consent_check_into_every_session(isolated_main, monkeypatch):
    built = {}

    class Spy:
        def __init__(self, **kwargs):
            built.update(kwargs)

    monkeypatch.setattr(main_mod, "CollectorSession", Spy)
    from agent.tests.conftest import RecordingShell

    RecordingShell.on_run = lambda shell: shell.kwargs["session_factory"]() and 0
    assert main_mod.main() == 0
    assert callable(built.get("consent_check"))


# ------------------------------------------------------------------------------- the deferred upgrade runs at Home

def test_the_deferred_upgrade_runs_when_home_is_authorized_after_the_agreement(tmp_path, tk_root):
    # An old (version 0) buffer of an enrolled participant whose agreement is out of date opens deferred; once the
    # agreement is valid again, authorize_home() -- the only way into Home -- runs the upgrade and the stale-session
    # clean-up exactly once.
    from agent.src.platform import autostart
    from agent.tests.stage42_helpers import INSTALL as H_INSTALL, Harness
    from agent.tests.test_stage42_setup import _seed

    db = tmp_path / "epochs.sqlite"
    build_rc2_buffer(db)
    store = SqliteEpochStore(db, defer_upgrade=True)
    autostart.set_registry_override({})
    h = None
    try:
        assert store.upgrade_deferred
        _seed(store, m1=True, agreement="valid", m3="off", m4=True)   # the participant agreed again (test helper)
        assert consent_gate.evaluate(store, current_install_id=H_INSTALL) == consent_gate.VALID
        assert user_version(db) == 0 and backups(db) == []           # agreeing upgraded nothing by itself
        h = Harness(tk_root, store)
        assert h.shell.authorize_home("test") is True
        assert not store.upgrade_deferred
        assert user_version(db) == sqlite_store.BUFFER_SCHEMA_VERSION and len(backups(db)) == 1
        assert _stale_rows(db) == []                                 # the dead agent's session was closed
        assert h.shell.authorize_home("test again") is True          # idempotent: no second backup
        assert len(backups(db)) == 1
    finally:
        if h is not None:
            h.close()
        store.close()
