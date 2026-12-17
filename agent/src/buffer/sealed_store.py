"""The buffer encrypted at rest (finding N4; Policy P08/P15 "the local database, its backups and any upload buffer SHALL
be encrypted with a key protected by the operating system key store"; owner decision O-7, 2026-10-21).

WHY IN MEMORY. Python's sqlite3 cannot encrypt a database file, and decrypting to a plaintext working file would put the
data on disk in clear for as long as GuardianX runs (and after any crash). So the buffer lives in an in-memory SQLite
database for the life of the process: it is decrypted from the sealed file at open, and after every committed write the
whole database is serialised, sealed (AES-256-GCM, Windows CNG) and atomically replaces the sealed file (write to a
.partial file, fsync, os.replace). A crash therefore costs at most the write in flight -- the same promise the WAL buffer
made ("a crash costs at most the last minute"). The store is a subclass of SqliteEpochStore, so the schema, the RC3
migration (with its verified pre-migration backup, now sealed), the N7 consent-deferred open and the N9 integrity
columns are the same code.

STORAGE FORMAT (sealed-v1). File = HEADER + envelope:
    HEADER   b"GXSB" | format byte 0x01 | key version (4 bytes, big-endian)
    envelope platform/cng_aead.seal(): b"GXE1" | 12-byte random nonce | 16-byte tag | ciphertext
The associated data authenticates the whole header plus the storage context, so a buffer sealed as a backup cannot be
opened as the buffer (or the reverse), and a changed format byte or key version fails the tag check:
    buffer  : b"guardianx/buffer/sealed-v1/" + header
    backup  : b"guardianx/backup/sealed-v1/" + header + b"/" + backup file name
Files: epochs.gxdb (the buffer), epochs.gxdb.pre-v1-backup-<UTC>.gxbak (RC3 pre-migration copy),
epochs.gxdb.pre-seal-backup-<UTC>.gxbak (the plaintext buffer's content, sealed, written before the plaintext is
removed), epochs.gxdb.daily-<YYYYMMDD>.gxbak (one operational copy per UTC day). Keys: keys/data_key.v<N>.json
(platform/data_key.py; DPAPI-protected, never in the sealed files, logs or support files).

RETENTION (O-7): operational backups -- a seven-day rolling window. Pre-upgrade backups (pre-v1, pre-seal) -- kept until
the upgrade they protect has been verified AND seven days have passed; after a failed or incomplete migration they are
never pruned. Legacy PLAINTEXT backups from earlier builds (epochs.sqlite.pre-v1-backup-*.sqlite) are NOT touched by
this code (owner instruction: no automated deletion of existing copies); the uninstaller's deletion offer covers them.

FAILURE AND TAMPER BEHAVIOUR: a sealed file that does not authenticate (tampered, truncated, wrong key, another
Windows account) raises SealedStoreError at open; nothing is read and nothing is overwritten -- the sealed file and its
backups stay as they are for recovery. A failed persist leaves the previous sealed file in place (atomic replace) and
raises to the caller, exactly as a failed SQLite commit would.

CONSENT (N7): a deferred open (agreement not valid) decrypts into memory to let the participant agree again, writes
nothing (no persist, no key creation, no conversion, no backup) until complete_upgrade().
"""

import datetime
import glob
import os
import re
import sqlite3
import struct
import threading
from pathlib import Path

from ..platform import cng_aead, data_key, folder_acl
from .sqlite_store import BUFFER_SCHEMA_VERSION, SqliteEpochStore

SEALED_SUFFIX = ".gxdb"
BACKUP_SUFFIX = ".gxbak"
MAGIC = b"GXSB"
FORMAT_V1 = 1
_HEADER = struct.Struct(">4sBI")
BUFFER_CONTEXT = b"guardianx/buffer/sealed-v1/"
BACKUP_CONTEXT = b"guardianx/backup/sealed-v1/"
RETENTION_DAYS = 7
_STAMP_FULL = re.compile(r"-(\d{8}T\d{6}Z)")
_STAMP_DAY = re.compile(r"\.daily-(\d{8})")


class SealedStoreError(Exception):
    """The sealed buffer cannot be opened (tampered, truncated, wrong key, another account) or written."""


def sealed_path_for(db_path):
    return Path(db_path).with_suffix(SEALED_SUFFIX)


def _header(key_version):
    return _HEADER.pack(MAGIC, FORMAT_V1, key_version)


# Seals bytes. Takes the plaintext, the key version and key, and the context kind (buffer, or a backup's file name);
# returns the file bytes.
def seal_bytes(plain, key_version, key, backup_name=None):
    header = _header(key_version)
    context = BUFFER_CONTEXT + header if backup_name is None else BACKUP_CONTEXT + header + b"/" + backup_name.encode()
    return header + cng_aead.seal(key, plain, context)


# Opens sealed file bytes. Takes the bytes, the data folder (to find the key) and, for a backup, its file name;
# returns (plaintext, key version). Raises SealedStoreError for anything that does not authenticate.
def unseal_bytes(blob, data_dir, backup_name=None):
    if len(blob) < _HEADER.size:
        raise SealedStoreError("the sealed file is truncated")
    magic, fmt, key_version = _HEADER.unpack_from(blob)
    if magic != MAGIC or fmt != FORMAT_V1:
        raise SealedStoreError("not a GuardianX sealed file of a known format")
    header = blob[:_HEADER.size]
    context = BUFFER_CONTEXT + header if backup_name is None else BACKUP_CONTEXT + header + b"/" + backup_name.encode()
    try:
        key = data_key.load(data_dir, key_version)
        return cng_aead.open_sealed(key, blob[_HEADER.size:], context), key_version
    except data_key.DataKeyError as exc:
        raise SealedStoreError(f"the data key cannot be opened: {exc}") from None
    except cng_aead.DecryptionError:
        raise SealedStoreError("the sealed file does not authenticate (changed, damaged or another key)") from None


# Writes bytes to a path atomically: a .partial file, fsync, then replace. Takes the path and the bytes.
def atomic_write(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".partial")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


# An in-memory SQLite database built from serialised bytes. Takes the bytes (or None for an empty one); returns the
# connection. A buffer written by an earlier build is in WAL mode, and its header (bytes 18-19, the file format
# write/read versions) says so; an in-memory database cannot use WAL, so those two bytes are set to 1 (rollback
# journal) in this in-memory copy only -- the database content is unchanged.
def _deserialize(plain):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA temp_store = MEMORY")     # sorts/indexes never spill readable pages to a temp file (N4)
    if plain:
        image = bytearray(plain)
        if len(image) >= 20 and image[18] == 2 and image[19] == 2:
            image[18] = image[19] = 1
        conn.deserialize(bytes(image))
    return conn


# Reads a few client_state facts from the SEALED buffer without writing anything (N7 probe). Takes the plaintext-era
# buffer path (epochs.sqlite) and the keys; returns {key: value}, or None when no sealed buffer exists. Raises
# SealedStoreError when it cannot be opened.
def probe_sealed_client_state(db_path, keys):
    sealed = sealed_path_for(db_path)
    if not sealed.exists():
        return None
    plain, _version = unseal_bytes(sealed.read_bytes(), sealed.parent)
    conn = _deserialize(plain)
    try:
        facts = {}
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_state'").fetchone():
            for key in keys:
                row = conn.execute("SELECT value FROM client_state WHERE key = ?", (str(key),)).fetchone()
                if row is not None:
                    facts[key] = row[0]
        return facts
    finally:
        conn.close()


# The UTC time a sealed backup's name records. Takes the file name; returns an aware datetime, or None (then it is
# never pruned: an unreadable stamp is not evidence of age).
def _stamp_of(name):
    m = _STAMP_FULL.search(name)
    if m:
        return datetime.datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=datetime.timezone.utc)
    m = _STAMP_DAY.search(name)
    if m:
        return datetime.datetime.strptime(m.group(1), "%Y%m%d").replace(tzinfo=datetime.timezone.utc)
    return None


# Public methods that only read, and those that write (persisted afterwards). Every one runs under the store's lock.
_READS = ("select_unsent", "select_upload_candidates", "count_unplaceable_epochs", "select_rejected", "counts",
          "get_local_session", "get_active_local_session", "get_client_state", "is_enrolled",
          "get_measurement_settings")
_WRITES = ("insert_epoch", "insert_rejected", "mark_sent", "mark_dropped", "set_client_state", "start_local_session",
           "end_local_session", "end_stale_active_sessions", "record_measurement_settings")


class SealedEpochStore(SqliteEpochStore):
    # Opens (or creates) the sealed buffer that belongs beside db_path (epochs.sqlite -> epochs.gxdb). A plaintext
    # buffer from an earlier build at db_path is loaded and, once the agreement is valid, converted. Takes the
    # plaintext-era path and whether to defer the upgrade (N7); raises SealedStoreError if the data cannot be opened.
    def __init__(self, db_path, defer_upgrade=False, now=None):
        self._legacy_path = Path(db_path)
        self._sealed_path = sealed_path_for(db_path)
        self._data_dir = self._legacy_path.parent
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))
        self._lock = threading.RLock()
        self._key_version, self._key = None, None
        self._last_plain = None
        self._pending_conversion = False
        self.seal_status = {"sealed": True, "converted_from_plaintext": False, "key_version": None,
                            "backups_pruned": 0, "daily_backup": None}
        if self._sealed_path.exists():
            plain, version = unseal_bytes(self._sealed_path.read_bytes(), self._data_dir)
            self._key_version, self._key = version, data_key.load(self._data_dir, version)
            self._last_plain = plain
        elif self._legacy_path.exists():
            plain = self._read_plaintext_buffer()
            # Review R-1 (2026-10-21): the original bytes are the state a failed migration must fall back to; without
            # this, _discard_connection would rebuild an EMPTY database that would then be sealed and replace the
            # plaintext original.
            self._last_plain = plain
            self._pending_conversion = True
        else:
            plain = None
        self._mem = _deserialize(plain)
        # The base class's bookkeeping, pointed at the sealed file (backup names derive from it).
        self._db_path = str(self._sealed_path)
        self._local = threading.local()
        self._connections = []
        self._connections_lock = threading.Lock()
        self.upgrade_deferred = bool(defer_upgrade) and plain is not None
        if self.upgrade_deferred:
            self._mem.execute(
                "CREATE TABLE IF NOT EXISTS client_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, "
                "updated_at TEXT NOT NULL DEFAULT (datetime('now')))"
            )
            self.schema_status = {"from": None, "to": BUFFER_SCHEMA_VERSION, "result": "deferred", "backup": None,
                                  "error": None, "seconds": None}
            return
        with self._lock:
            self._open_fully_sealed()

    # ------------------------------------------------------------------------------------------------ plumbing
    @property
    def _conn(self):
        return self._mem

    # Reads the plaintext buffer of an earlier build into bytes, read-only. Takes nothing; returns bytes.
    def _read_plaintext_buffer(self):
        src = sqlite3.connect(self._legacy_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
        mem = sqlite3.connect(":memory:")
        mem.execute("PRAGMA temp_store = MEMORY")
        try:
            src.backup(mem)
            return mem.serialize()
        finally:
            src.close()
            mem.close()

    # The full open: key, schema/migration (base class), conversion, permissions, backups, persist.
    def _open_fully_sealed(self):
        if self._key is None:
            try:
                self._key_version, self._key = data_key.current(self._data_dir, create=True)
            except data_key.DataKeyError as exc:
                raise SealedStoreError(f"no usable data key: {exc}") from None
        self.seal_status["key_version"] = self._key_version
        self._restrict_folder()
        self._open_fully()                       # base: schema, wall clock, RC3 migration (sealed backup), N9 columns
        self._persist(force=True)
        if self._pending_conversion:
            self._convert_plaintext()
        self._daily_backup()
        self._prune_backups()

    # P07/P15: the data folder (buffer, backups, keys, log) readable and writable by this account only. Best effort:
    # a refusal is reported in seal_status and the agent carries on (the data is encrypted either way).
    def _restrict_folder(self):
        try:
            folder_acl.restrict_to_current_user(self._data_dir)
            self.seal_status["acl"] = "user-only"
        except Exception as exc:  # noqa: BLE001 - reported, not fatal
            self.seal_status["acl"] = f"not applied ({type(exc).__name__})"

    # Seals the current database over the sealed file if it changed. Takes force (write even if unchanged).
    def _persist(self, force=False):
        if getattr(self, "_closed", False) or self.upgrade_deferred or self._mem.in_transaction:
            return
        plain = self._mem.serialize()
        if not force and plain == self._last_plain:
            return
        try:
            atomic_write(self._sealed_path, seal_bytes(plain, self._key_version, self._key))
        except OSError as exc:
            raise SealedStoreError(f"the sealed buffer could not be written ({type(exc).__name__})") from None
        self._last_plain = plain

    # A sealed backup of bytes, verified by reading it back. Takes the plaintext and the file name; returns the path.
    def _write_sealed_backup(self, plain, name):
        path = self._data_dir / name
        n = 1
        while path.exists():
            path = self._data_dir / name.replace(BACKUP_SUFFIX, f"-{n}{BACKUP_SUFFIX}")
            n += 1
        blob = seal_bytes(plain, self._key_version, self._key, backup_name=path.name)
        atomic_write(path, blob)
        check, _v = unseal_bytes(path.read_bytes(), self._data_dir, backup_name=path.name)
        if check != plain:
            path.unlink(missing_ok=True)
            raise SealedStoreError("a sealed backup did not read back identically")
        return path

    def _stamp(self):
        return self._now().strftime("%Y%m%dT%H%M%SZ")

    # Converts an earlier build's plaintext buffer: sealed buffer written (done by _persist), a sealed copy of the
    # plaintext's content written and verified, and only then the plaintext file (and its -wal/-shm) removed. Plain
    # file deletion, not secure deletion (recorded residual). Legacy plaintext BACKUPS are left untouched.
    def _convert_plaintext(self):
        original = self._read_plaintext_buffer()
        verify = _deserialize(original)
        try:
            if verify.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise SealedStoreError("the plaintext buffer failed its integrity check; it was not converted")
        finally:
            verify.close()
        self._write_sealed_backup(original, f"{self._sealed_path.name}.pre-seal-backup-{self._stamp()}{BACKUP_SUFFIX}")
        reopened, _v = unseal_bytes(self._sealed_path.read_bytes(), self._data_dir)
        if reopened != self._last_plain:
            raise SealedStoreError("the sealed buffer did not read back identically; the plaintext was kept")
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(self._legacy_path) + suffix).unlink(missing_ok=True)
        self._pending_conversion = False
        self.seal_status["converted_from_plaintext"] = True

    # One operational sealed copy per UTC day (O-7: 7-day rolling retention).
    def _daily_backup(self):
        day = self._now().strftime("%Y%m%d")
        name = f"{self._sealed_path.name}.daily-{day}{BACKUP_SUFFIX}"
        if not (self._data_dir / name).exists():
            self._write_sealed_backup(self._last_plain, name)
        self.seal_status["daily_backup"] = name

    # Applies the retention rule to sealed backups only. Pre-upgrade copies go only when the upgrade is verified
    # (schema result current/migrated) AND seven days have passed; operational copies after seven days.
    def _prune_backups(self):
        cutoff = self._now() - datetime.timedelta(days=RETENTION_DAYS)
        upgrade_verified = (self.schema_status or {}).get("result") in ("current", "migrated", "created")
        pruned = 0
        pattern = glob.escape(self._sealed_path.name) + ".*" + BACKUP_SUFFIX
        for path in self._data_dir.glob(pattern):
            stamp = _stamp_of(path.name)
            if stamp is None or stamp >= cutoff:
                continue
            is_pre_upgrade = ".pre-" in path.name
            if is_pre_upgrade and not upgrade_verified:
                continue
            try:
                path.unlink()
                pruned += 1
            except OSError:
                pass
        self.seal_status["backups_pruned"] = pruned

    # ------------------------------------------------------------------------------------------- base overrides
    # The RC3 pre-migration copy, sealed. Called by the base migration with the write lock held and nothing changed.
    def _write_verified_backup(self, conn):
        plain = conn.serialize()
        check = _deserialize(plain)
        try:
            if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("the pre-migration backup failed its integrity check")
            if check.execute("PRAGMA user_version").fetchone()[0] != 0:
                raise RuntimeError("the pre-migration backup is not at schema version 0")
            if self._logical_digest(check) != self._logical_digest(conn):
                raise RuntimeError("the pre-migration backup does not match the buffer row for row")
        finally:
            check.close()
        return self._write_sealed_backup(plain, f"{self._sealed_path.name}.pre-v{BUFFER_SCHEMA_VERSION}-backup-"
                                                f"{self._stamp()}{BACKUP_SUFFIX}")

    # Closing the in-memory connection would lose the database: instead it is rebuilt from the last sealed state,
    # which is what "discard the connection, the next use opens a fresh one" meant for the file buffer.
    def _discard_connection(self, conn):
        try:
            conn.close()
        except sqlite3.Error:
            pass
        self._mem = _deserialize(self._last_plain)

    # Runs the deferred work once the agreement is valid (N7), sealed.
    def complete_upgrade(self):
        with self._lock:
            if self.upgrade_deferred:
                self.upgrade_deferred = False
                self._open_fully_sealed()
            return self.schema_status

    # Rotates the data key (P08: annually and on suspected compromise). Re-seals the buffer and every sealed backup
    # under the new key, verifies each by reading it back, and only then retires the old key. A failure part-way
    # leaves every file openable (each is re-sealed atomically and the old key still exists). Returns the new version.
    def rotate_key(self):
        with self._lock:
            if self.upgrade_deferred:
                raise SealedStoreError("the key cannot be rotated before the agreement is valid")
            old_version = self._key_version
            new_version, new_key = data_key.rotate(self._data_dir)
            pattern = glob.escape(self._sealed_path.name) + ".*" + BACKUP_SUFFIX
            for path in sorted(self._data_dir.glob(pattern)):
                plain, _v = unseal_bytes(path.read_bytes(), self._data_dir, backup_name=path.name)
                atomic_write(path, seal_bytes(plain, new_version, new_key, backup_name=path.name))
                if unseal_bytes(path.read_bytes(), self._data_dir, backup_name=path.name)[0] != plain:
                    raise SealedStoreError("a re-sealed backup did not read back identically")
            self._key_version, self._key = new_version, new_key
            self._persist(force=True)
            if unseal_bytes(self._sealed_path.read_bytes(), self._data_dir)[0] != self._last_plain:
                raise SealedStoreError("the re-sealed buffer did not read back identically")
            data_key.retire(self._data_dir, old_version)
            self.seal_status["key_version"] = new_version
            return new_version

    # Writes a plaintext copy for the participant's own use (the approved readable database, C3/O-7), only on request,
    # never over an existing file. Takes the destination path; returns it.
    def export_plaintext(self, dest):
        dest = Path(dest)
        with self._lock:
            if dest.exists():
                raise FileExistsError("refusing to overwrite an existing file")
            out = sqlite3.connect(str(dest))
            try:
                self._mem.backup(out)
            finally:
                out.close()
        return dest

    # Idempotent: after the first close nothing is ever persisted again -- a second close (main closes the store when
    # the window has gone) must not recreate a buffer that an in-app withdrawal has just erased (N1).
    def close(self):
        with self._lock:
            if getattr(self, "_closed", False):
                return
            try:
                self._persist()
            finally:
                self._closed = True
                try:
                    self._mem.close()
                except sqlite3.Error:
                    pass


def _locked(method, persist):
    def wrapper(self, *args, **kwargs):
        with self._lock:
            result = method(self, *args, **kwargs)
            if persist:
                self._persist()
            return result

    wrapper.__name__ = method.__name__
    wrapper.__doc__ = method.__doc__
    return wrapper


for _name in _READS:
    setattr(SealedEpochStore, _name, _locked(getattr(SqliteEpochStore, _name), persist=False))
for _name in _WRITES:
    setattr(SealedEpochStore, _name, _locked(getattr(SqliteEpochStore, _name), persist=True))
