"""Project tests: the buffer encrypted at rest (security remediation 2026-10-21; finding N4; Policy P08/P15; owner
decision O-7). Synthetic disposable buffers in pytest's temporary folder only -- no real profile is read. Covers:
format and no plaintext on disk, round trip, corrupted ciphertext, altered tag, wrong key, truncation, context
binding (a backup cannot be opened as the buffer), conversion of a plaintext buffer (with an interrupted conversion),
the consent-deferred open writing nothing, retention boundaries, key rotation, ACL, the N7 probe and the startup path.
Source-level: the ACL check is on a temporary folder, not the live profile; nothing here is an installed-build test.
"""

import datetime
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from agent.src.buffer import sealed_store as ss
from agent.src.buffer.sealed_store import SealedEpochStore, SealedStoreError
from agent.src.platform import data_key, folder_acl
from agent.tests.test_buffer_migration import build_rc2_buffer, digest

UTC = datetime.timezone.utc


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _clock(day):
    return lambda: datetime.datetime(2026, 10, day, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / ".guardianx"
    d.mkdir()
    return d


def test_a_new_buffer_is_sealed_and_nothing_readable_is_on_disk(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.close()
    sealed = folder / "epochs.gxdb"
    blob = sealed.read_bytes()
    assert blob[:4] == b"GXSB" and b"SQLite format 3" not in blob and b"dev-stub" not in blob
    assert not (folder / "epochs.sqlite").exists()
    assert data_key.versions(folder) == [1]
    key = data_key.load(folder, 1)
    assert key not in blob and key not in (folder / "keys" / "data_key.v1.json").read_bytes()


def test_writes_survive_a_reopen_and_each_commit_reseals_the_file(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    before = _sha(folder / "epochs.gxdb")
    store.set_client_state("k", "v1")
    after = _sha(folder / "epochs.gxdb")
    assert before != after                                          # persisted at the write, not only at close
    store.close()
    again = SealedEpochStore(folder / "epochs.sqlite")
    try:
        assert again.get_client_state("k") == "v1"
    finally:
        again.close()


@pytest.mark.parametrize("where", ["body", "tag", "nonce", "header-key-version", "truncate"])
def test_a_changed_or_damaged_buffer_is_refused_and_left_as_it_is(folder, where):
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.set_client_state("k", "v")
    store.close()
    path = folder / "epochs.gxdb"
    blob = bytearray(path.read_bytes())
    if where == "truncate":
        blob = blob[:20]
    else:
        index = {"body": len(blob) - 5, "tag": 9 + 4 + 12 + 3, "nonce": 9 + 6, "header-key-version": 8}[where]
        blob[index] ^= 0x01
    path.write_bytes(bytes(blob))
    tampered = _sha(path)
    with pytest.raises(SealedStoreError):
        SealedEpochStore(folder / "epochs.sqlite")
    assert _sha(path) == tampered                                   # nothing overwritten


def test_another_key_cannot_open_it(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.close()
    key_file = folder / "keys" / "data_key.v1.json"
    key_file.unlink()
    data_key._create(folder, 1)                                     # a different key under the same version
    with pytest.raises(SealedStoreError):
        SealedEpochStore(folder / "epochs.sqlite")


def test_a_backup_cannot_be_opened_as_the_buffer(folder):
    store = SealedEpochStore(folder / "epochs.sqlite", now=_clock(21))
    store.close()
    backup = next(folder.glob("epochs.gxdb.daily-*.gxbak"))
    (folder / "epochs.gxdb").write_bytes(backup.read_bytes())       # context binding: backup bytes in the buffer's place
    with pytest.raises(SealedStoreError):
        SealedEpochStore(folder / "epochs.sqlite")


def test_a_plaintext_buffer_is_converted_backed_up_sealed_and_then_removed(folder):
    legacy = folder / "epochs.sqlite"
    build_rc2_buffer(legacy)
    legacy_backup = folder / "epochs.sqlite.pre-v1-backup-20261001T000000Z.sqlite"
    legacy_backup.write_bytes(b"an earlier build's plaintext backup (synthetic)")
    original = digest(legacy)
    store = SealedEpochStore(legacy, now=_clock(21))
    try:
        assert store.seal_status["converted_from_plaintext"] and store.schema_status["result"] == "migrated"
        assert store.get_client_state("enrollment") == "dev-stub"
    finally:
        store.close()
    assert not legacy.exists() and not Path(str(legacy) + "-wal").exists()
    assert legacy_backup.exists()                                    # earlier plaintext backups are never touched
    pre_seal = next(folder.glob("epochs.gxdb.pre-seal-backup-*.gxbak"))
    plain, _v = ss.unseal_bytes(pre_seal.read_bytes(), folder, backup_name=pre_seal.name)
    check = ss._deserialize(plain)
    try:
        assert ss.SqliteEpochStore._logical_digest(check) == original  # the pre-seal copy is the original, exactly
    finally:
        check.close()
    assert list(folder.glob("epochs.gxdb.pre-v1-backup-*.gxbak"))   # the RC3 pre-migration copy, sealed


def test_an_interrupted_conversion_keeps_the_plaintext_and_reports(folder, monkeypatch):
    legacy = folder / "epochs.sqlite"
    build_rc2_buffer(legacy)
    before = _sha(legacy)

    def fail(self, plain, name):
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(SealedEpochStore, "_write_sealed_backup", fail)
    with pytest.raises(OSError):
        SealedEpochStore(legacy, now=_clock(21))
    assert legacy.exists() and _sha(legacy) == before                # the recovery copy is the untouched original


def test_a_deferred_open_writes_nothing_until_the_agreement_is_valid(folder):
    legacy = folder / "epochs.sqlite"
    build_rc2_buffer(legacy)
    before = _sha(legacy)
    store = SealedEpochStore(legacy, defer_upgrade=True, now=_clock(21))
    try:
        assert store.upgrade_deferred and store.get_client_state("enrollment") == "dev-stub"
        store.set_client_state("consent_version", "x")              # agreeing again: memory only until complete
        assert not (folder / "epochs.gxdb").exists() and data_key.versions(folder) == []
        assert _sha(legacy) == before and not list(folder.glob("*.gxbak"))
        store.complete_upgrade()
        assert (folder / "epochs.gxdb").exists() and not legacy.exists()
        assert store.get_client_state("consent_version") == "x"
    finally:
        store.close()


def test_the_n7_probe_reads_the_sealed_agreement_without_writing(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.set_client_state("consent_version", "2026-10-21.v6")
    store.close()
    before = _sha(folder / "epochs.gxdb")
    files_before = sorted(p.name for p in folder.iterdir())
    facts = ss.probe_sealed_client_state(folder / "epochs.sqlite", ("consent_version", "enrollment"))
    assert facts == {"consent_version": "2026-10-21.v6"}
    assert _sha(folder / "epochs.gxdb") == before and sorted(p.name for p in folder.iterdir()) == files_before


def test_retention_keeps_seven_days_and_never_prunes_unverified_pre_upgrade_copies(folder, monkeypatch):
    store = SealedEpochStore(folder / "epochs.sqlite", now=_clock(1))
    store.close()
    key_v, key = data_key.current(folder)

    def put(name):
        (folder / name).write_bytes(ss.seal_bytes(b"x", key_v, key, backup_name=name))

    put("epochs.gxdb.daily-20261013.gxbak")                          # 8 days before the 21st, 12:00 -> pruned
    put("epochs.gxdb.daily-20261015.gxbak")                          # 6 days -> kept
    put("epochs.gxdb.pre-v1-backup-20261013T000000Z.gxbak")          # old, but verified upgrade -> pruned
    put("epochs.gxdb.pre-v1-backup-20261014T120000Z.gxbak")          # exactly 7 days -> kept (boundary)
    store = SealedEpochStore(folder / "epochs.sqlite", now=_clock(21))
    store.close()
    names = {p.name for p in folder.glob("*.gxbak")}
    assert "epochs.gxdb.daily-20261013.gxbak" not in names and "epochs.gxdb.daily-20261015.gxbak" in names
    assert "epochs.gxdb.pre-v1-backup-20261013T000000Z.gxbak" not in names
    assert "epochs.gxdb.pre-v1-backup-20261014T120000Z.gxbak" in names
    # a failed or incomplete migration: its pre-upgrade copy is never pruned by the timer
    store = SealedEpochStore(folder / "epochs.sqlite", now=_clock(21))
    put("epochs.gxdb.pre-v1-backup-20261001T000000Z.gxbak")
    try:
        store.schema_status = {"result": "failed"}
        store._prune_backups()
        assert (folder / "epochs.gxdb.pre-v1-backup-20261001T000000Z.gxbak").exists()
    finally:
        store.close()


def test_key_rotation_reseals_everything_then_retires_the_old_key(folder):
    store = SealedEpochStore(folder / "epochs.sqlite", now=_clock(21))
    store.set_client_state("k", "v")
    assert store.rotate_key() == 2
    store.close()
    assert data_key.versions(folder) == [2]
    for path in folder.glob("*.gxbak"):
        assert ss._HEADER.unpack_from(path.read_bytes())[2] == 2
    again = SealedEpochStore(folder / "epochs.sqlite")
    try:
        assert again.get_client_state("k") == "v" and again.seal_status["key_version"] == 2
    finally:
        again.close()


def test_the_data_folder_becomes_user_only(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.close()
    assert store.seal_status["acl"] == "user-only"
    sddl = folder_acl.dacl_sddl(folder)
    assert sddl.startswith("D:P") and sddl.count("(A;") == 1


def test_the_readable_export_is_on_request_only_and_never_overwrites(folder, tmp_path):
    store = SealedEpochStore(folder / "epochs.sqlite")
    try:
        store.set_client_state("k", "v")
        out = store.export_plaintext(tmp_path / "export.sqlite")
        con = sqlite3.connect(str(out))
        assert con.execute("SELECT value FROM client_state WHERE key='k'").fetchone()[0] == "v"
        con.close()
        with pytest.raises(FileExistsError):
            store.export_plaintext(out)
    finally:
        store.close()


def test_startup_seals_the_buffer_and_a_tampered_one_refuses_to_start(tmp_path, monkeypatch):
    import agent.src.main as main_mod
    from agent.src import consent_gate
    from agent.src.ui import notify

    db = tmp_path / "profile" / ".guardianx" / "epochs.sqlite"
    monkeypatch.setattr(main_mod, "SEAL_BUFFER", True)
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(main_mod, "read_install_id", lambda: "INSTALL-N4")
    monkeypatch.setattr(consent_gate, "read_install_id", lambda: "INSTALL-N4")
    monkeypatch.setattr(main_mod.sys, "argv", ["GuardianX.exe"])
    shown = []
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: shown.append(a))
    assert main_mod.main() == 0
    sealed = db.with_suffix(".gxdb")
    assert sealed.exists() and not db.exists()
    blob = bytearray(sealed.read_bytes())
    blob[-3] ^= 0xFF
    sealed.write_bytes(bytes(blob))
    tampered = _sha(sealed)
    from agent.src.platform import single_instance

    for handle in list(single_instance._held):                       # the first start holds the agent lock for life
        single_instance.release(handle)
    assert main_mod.main() == 1
    assert shown and "could not open its saved data" in shown[-1][0]
    assert _sha(sealed) == tampered


def test_r1_an_ambiguous_migration_failure_during_conversion_never_seals_an_empty_buffer(folder, monkeypatch):
    # Review R-1: a plaintext rc.2 buffer whose RC3 migration COMMIT reports an error (the ambiguous case, which makes
    # the store discard and rebuild its connection). Before the fix the rebuilt database was empty, was sealed, and
    # every later start opened that empty buffer. Now the sealed buffer holds every original row.
    import sqlite3 as _sqlite3

    legacy = folder / "epochs.sqlite"
    build_rc2_buffer(legacy)
    original = digest(legacy)
    real_deserialize = ss._deserialize
    calls = {"n": 0}

    class FailingCommit:
        """Forwards everything to the real in-memory connection; the migration's commit reports an error once."""

        def __init__(self, conn):
            self._c, self._armed = conn, False

        def execute(self, sql, *args):
            if "PRAGMA user_version = " in sql:
                self._armed = True
            return self._c.execute(sql, *args)

        def commit(self):
            if self._armed:
                self._armed = False
                raise _sqlite3.OperationalError("disk I/O error (simulated commit failure)")
            return self._c.commit()

        def __getattr__(self, name):
            return getattr(self._c, name)

    def first_one_fails(plain):
        calls["n"] += 1
        conn = real_deserialize(plain)
        return FailingCommit(conn) if calls["n"] == 1 else conn

    monkeypatch.setattr(ss, "_deserialize", first_one_fails)
    store = SealedEpochStore(legacy, now=_clock(21))
    try:
        assert store.schema_status["result"] == "failed" and calls["n"] >= 2   # the connection WAS rebuilt
        assert ss.SqliteEpochStore._logical_digest(store._conn) == original
    finally:
        store.close()
    # The next start retries the migration (RC3 rule) and now succeeds: every row is kept (values rounded), and the
    # sealed pre-v1 copy it writes first holds exactly the original data.
    monkeypatch.setattr(ss, "_deserialize", real_deserialize)
    reopened = SealedEpochStore(legacy, now=_clock(21))
    try:
        assert reopened.schema_status["result"] == "migrated"
        assert reopened.counts()["total"] == 6
    finally:
        reopened.close()
    backup = sorted(folder.glob("epochs.gxdb.pre-v1-backup-*.gxbak"))[-1]
    plain, _v = ss.unseal_bytes(backup.read_bytes(), folder, backup_name=backup.name)
    check = ss._deserialize(plain)
    try:
        assert ss.SqliteEpochStore._logical_digest(check) == original
    finally:
        check.close()
