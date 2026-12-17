"""The buffer's data-encryption key: creation, DPAPI protection, versioning and rotation (finding N4; Policy P08
"On participants' computers the database and its backups SHALL be encrypted with a key protected by Windows DPAPI";
"Keys ... SHALL NOT be kept in source code, in repositories, or in the database they protect"; "Keys SHALL be rotated
annually and immediately on suspected compromise"). Owner decision O-7 (2026-10-21) set this design direction.

Layout (inside the data folder, next to -- never inside -- the buffer it protects):
    keys/data_key.v<N>.json   {"format": "guardianx-data-key-v1", "key_version": N, "created_utc": "...",
                               "dpapi_blob_b64": "<DPAPI(CurrentUser) blob of the 32-byte key>"}
The highest N present is the current key. A key file never holds the key in clear: only the DPAPI blob, which only the
same Windows account can open. The key is never logged, never written to a support file, manifest or backup payload.

Rotation: rotate() writes v<N+1>; the caller re-seals every sealed file under the new key and only then calls
retire(old) to delete the old key file -- deleting a key before everything sealed under it is re-sealed would destroy
data (that IS crypto-shredding, which is the disposal path P05 names; it is deliberate only in dispose()).

Failure behaviour: a missing key with sealed data present, a damaged key file or a DPAPI refusal (another account, a
profile restored to another machine) raises DataKeyError. Callers fail closed: no data is read, nothing is
overwritten, and the sealed files stay exactly as they are for recovery.
"""

import base64
import datetime
import json
import os
import re
from pathlib import Path

from . import cng_aead, dpapi

KEY_FORMAT = "guardianx-data-key-v1"
KEY_DIR_NAME = "keys"
_KEY_FILE = re.compile(r"^data_key\.v(\d+)\.json$")


class DataKeyError(Exception):
    """The data key is missing, damaged, or cannot be opened by this Windows account."""


def key_dir(data_dir):
    return Path(data_dir) / KEY_DIR_NAME


# Key versions present. Takes the data folder; returns a sorted list of ints.
def versions(data_dir):
    d = key_dir(data_dir)
    if not d.is_dir():
        return []
    return sorted(int(m.group(1)) for p in d.iterdir() if (m := _KEY_FILE.match(p.name)))


def _path(data_dir, version):
    return key_dir(data_dir) / f"data_key.v{version}.json"


# Opens one key version. Takes the data folder and the version; returns the 32-byte key. Raises DataKeyError.
def load(data_dir, version):
    try:
        doc = json.loads(_path(data_dir, version).read_text(encoding="utf-8"))
        if doc.get("format") != KEY_FORMAT or doc.get("key_version") != version:
            raise ValueError("not a GuardianX data key of this version")
        key = dpapi.unprotect(base64.b64decode(doc["dpapi_blob_b64"], validate=True))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DataKeyError(f"data key v{version} cannot be opened ({type(exc).__name__})") from None
    if len(key) != cng_aead.KEY_BYTES:
        raise DataKeyError(f"data key v{version} has the wrong length")
    return key


# Writes a new key version. Takes the data folder and the version; returns the key. Refuses to overwrite. Raises
# DataKeyError for any failure (a full disk, a refused DPAPI call, an existing key), so that the caller's "could not open
# saved data" path handles it instead of an unhandled exception in a windowed program.
def _create(data_dir, version):
    d = key_dir(data_dir)
    path = _path(data_dir, version)
    tmp = path.with_name(path.name + ".partial")
    try:
        d.mkdir(parents=True, exist_ok=True)
        # A hard kill (power loss, a killed process) between writing the .partial file and removing it leaves one
        # behind. It never became a key -- nothing is sealed until the link below succeeds -- so it is removed here;
        # left alone, the "x" below would fail on it at every later start (found by running the failure path).
        tmp.unlink(missing_ok=True)
        key = cng_aead.new_key()
        doc = {"format": KEY_FORMAT, "key_version": version,
               "created_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "dpapi_blob_b64": base64.b64encode(dpapi.protect(key)).decode("ascii")}
        with open(tmp, "x", encoding="utf-8") as fh:            # "x": never overwrite
            json.dump(doc, fh)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(tmp, path)                                   # fails if the target exists: never overwrite a key
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as exc:
        raise DataKeyError(f"data key v{version} cannot be created ({type(exc).__name__})") from None
    return key


# The current key, creating version 1 when there is none and creation is allowed. Takes the data folder and whether
# a key may be created; returns (version, key). Raises DataKeyError.
def current(data_dir, create=False):
    have = versions(data_dir)
    if have:
        return have[-1], load(data_dir, have[-1])
    if not create:
        raise DataKeyError("no data key exists")
    return 1, _create(data_dir, 1)


# Starts a rotation. Takes the data folder; returns (new version, new key). The old key stays until retire().
def rotate(data_dir):
    have = versions(data_dir)
    if not have:
        raise DataKeyError("nothing to rotate: no data key exists")
    new_version = have[-1] + 1
    return new_version, _create(data_dir, new_version)


# Deletes one old key version after everything sealed under it was re-sealed. Takes the folder and the version.
def retire(data_dir, version):
    have = versions(data_dir)
    if version not in have or version == have[-1]:
        raise DataKeyError("only an older, superseded key version can be retired")
    _path(data_dir, version).unlink()
