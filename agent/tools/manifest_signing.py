"""Signs and checks the program manifest of a GuardianX build (finding N5; Policy P15 "verify its own program files
against a signed manifest at launch"). Build-time tool: it is NOT part of the application package and holds no key
material in the repository.

The key is a development integrity key, not a code-signing certificate and not a trusted publisher identity (owner
decision 2026-10-22: a production certificate programme is deferred). It is an ECDSA P-256 key created by Windows CNG in
the current user's key store (Microsoft Software Key Storage Provider), NON-EXPORTABLE: the private half never exists
as a file or in this process's memory. Only the 64-byte public half is read out, and it is compiled into
`agent/src/platform/program_integrity.py` (PUBLIC_KEY_HEX) so the source handed over is the source that was built.

Commands (from the repository root; none launches GuardianX):
  python agent/tools/manifest_signing.py selftest                    throwaway in-memory key; proves sign -> verify -> tamper
  python agent/tools/manifest_signing.py create-key [--name N]       creates the persisted key; refuses if the name exists
  python agent/tools/manifest_signing.py public-key [--name N]       prints the public half (hex)
  python agent/tools/manifest_signing.py set-public-key [--name N] [--replace]
                                                                     writes PUBLIC_KEY_HEX into program_integrity.py
  python agent/tools/manifest_signing.py sign --app-dir DIR [--name N]
                                                                     writes program_manifest.json + .sig into DIR and
                                                                     verifies them with the compiled-in key
  python agent/tools/manifest_signing.py verify --app-dir DIR [--public-key HEX]
  python agent/tools/manifest_signing.py delete-key --name N         removes a persisted key (rollback / throwaway)

Rollback of the development key: delete-key, then set-public-key --replace with a new key and rebuild; the old
installer then fails its own launch check by design.
"""

import argparse
import ctypes
import hashlib
import re
import sys
from ctypes import wintypes
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.src.platform import program_integrity as integrity  # noqa: E402

DEFAULT_KEY_NAME = "GuardianX-DevManifest-v1"
PROVIDER = "Microsoft Software Key Storage Provider"
INTEGRITY_SOURCE = REPO_ROOT / "agent" / "src" / "platform" / "program_integrity.py"
_NTE_EXISTS = 0x8009000F
_NTE_BAD_KEYSET = 0x80090016


class SigningError(Exception):
    pass


def _check(status, what):
    if (status & 0xFFFFFFFF) != 0:
        raise SigningError(f"{what} failed with status 0x{status & 0xFFFFFFFF:08X}")


def _public_from_blob(blob):
    # BCRYPT_ECCKEY_BLOB: magic(4) cbKey(4) X(cbKey) Y(cbKey)
    if len(blob) != 72 or int.from_bytes(blob[:4], "little") != integrity._BCRYPT_ECDSA_PUBLIC_P256_MAGIC:
        raise SigningError("unexpected public key blob")
    return bytes(blob[8:72])


class _Key:
    """A CNG ECDSA P-256 key behind either BCrypt (ephemeral, in memory) or NCrypt (persisted in the user store)."""

    def __init__(self, lib, handle, closers, sign_fn, export_fn):
        self._lib, self._handle, self._closers = lib, handle, closers
        self._sign_fn, self._export_fn = sign_fn, export_fn

    # Returns the 64-byte signature (r||s, IEEE P1363) of SHA-256(message).
    def sign(self, message):
        return self._sign_fn(self._handle, hashlib.sha256(message).digest())

    def public(self):
        return self._export_fn(self._handle)

    def close(self):
        for fn in self._closers:
            fn()
        self._closers = []


def _ncrypt():
    lib = ctypes.WinDLL("ncrypt.dll")
    vp, ul, ws = ctypes.c_void_p, wintypes.ULONG, wintypes.LPCWSTR
    lib.NCryptOpenStorageProvider.argtypes = [ctypes.POINTER(vp), ws, ul]
    lib.NCryptCreatePersistedKey.argtypes = [vp, ctypes.POINTER(vp), ws, ws, ul, ul]
    lib.NCryptFinalizeKey.argtypes = [vp, ul]
    lib.NCryptOpenKey.argtypes = [vp, ctypes.POINTER(vp), ws, ul, ul]
    lib.NCryptExportKey.argtypes = [vp, vp, ws, vp, vp, ul, ctypes.POINTER(ul), ul]
    lib.NCryptSignHash.argtypes = [vp, vp, vp, ul, vp, ul, ctypes.POINTER(ul), ul]
    lib.NCryptDeleteKey.argtypes = [vp, ul]
    lib.NCryptFreeObject.argtypes = [vp]
    for n in ("NCryptOpenStorageProvider", "NCryptCreatePersistedKey", "NCryptFinalizeKey", "NCryptOpenKey",
              "NCryptExportKey", "NCryptSignHash", "NCryptDeleteKey", "NCryptFreeObject"):
        getattr(lib, n).restype = ctypes.c_long
    return lib


def _n_sign(lib):
    def sign(h, digest):
        d = ctypes.create_string_buffer(digest, len(digest))
        out = ctypes.create_string_buffer(64)
        n = wintypes.ULONG(0)
        _check(lib.NCryptSignHash(h, None, d, len(digest), out, 64, ctypes.byref(n), 0), "NCryptSignHash")
        if n.value != 64:
            raise SigningError("unexpected signature length")
        return out.raw
    return sign


def _n_export(lib):
    def export(h):
        buf = ctypes.create_string_buffer(72)
        n = wintypes.ULONG(0)
        _check(lib.NCryptExportKey(h, None, "ECCPUBLICBLOB", None, buf, 72, ctypes.byref(n), 0), "NCryptExportKey")
        return _public_from_blob(buf.raw[: n.value])
    return export


# A persisted, non-exportable key in the current user's key store. create=True makes it (and refuses an existing
# name -- NCRYPT_OVERWRITE_KEY_FLAG is never passed); create=False opens it.
def persisted_key(name=DEFAULT_KEY_NAME, create=False):
    lib = _ncrypt()
    prov, h = ctypes.c_void_p(), ctypes.c_void_p()
    _check(lib.NCryptOpenStorageProvider(ctypes.byref(prov), PROVIDER, 0), "NCryptOpenStorageProvider")
    try:
        if create:
            st = lib.NCryptCreatePersistedKey(prov, ctypes.byref(h), "ECDSA_P256", name, 0, 0)
            if (st & 0xFFFFFFFF) == _NTE_EXISTS:
                raise SigningError(f"a key named {name} already exists; it is never overwritten")
            _check(st, "NCryptCreatePersistedKey")
            _check(lib.NCryptFinalizeKey(h, 0), "NCryptFinalizeKey")
        else:
            st = lib.NCryptOpenKey(prov, ctypes.byref(h), name, 0, 0)
            if (st & 0xFFFFFFFF) == _NTE_BAD_KEYSET:
                raise SigningError(f"no key named {name} exists in this user's key store")
            _check(st, "NCryptOpenKey")
    except Exception:
        lib.NCryptFreeObject(prov)
        raise
    return _Key(lib, h, [lambda: lib.NCryptFreeObject(h), lambda: lib.NCryptFreeObject(prov)], _n_sign(lib), _n_export(lib))


def delete_persisted_key(name):
    key = persisted_key(name)
    lib = key._lib
    _check(lib.NCryptDeleteKey(key._handle, 0), "NCryptDeleteKey")      # also frees the key handle
    key._closers = key._closers[1:]                                       # the key handle is gone; free the provider
    key.close()


def _bcrypt():
    lib = ctypes.WinDLL("bcrypt.dll")
    vp, ul, ws = ctypes.c_void_p, wintypes.ULONG, wintypes.LPCWSTR
    lib.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(vp), ws, ws, ul]
    lib.BCryptGenerateKeyPair.argtypes = [vp, ctypes.POINTER(vp), ul, ul]
    lib.BCryptFinalizeKeyPair.argtypes = [vp, ul]
    lib.BCryptSignHash.argtypes = [vp, vp, vp, ul, vp, ul, ctypes.POINTER(ul), ul]
    lib.BCryptExportKey.argtypes = [vp, vp, ws, vp, ul, ctypes.POINTER(ul), ul]
    lib.BCryptDestroyKey.argtypes = [vp]
    lib.BCryptCloseAlgorithmProvider.argtypes = [vp, ul]
    for n in ("BCryptOpenAlgorithmProvider", "BCryptGenerateKeyPair", "BCryptFinalizeKeyPair", "BCryptSignHash",
              "BCryptExportKey", "BCryptDestroyKey", "BCryptCloseAlgorithmProvider"):
        getattr(lib, n).restype = ctypes.c_long
    return lib


# A throwaway key that exists only in this process (tests and `selftest`). Nothing is written anywhere.
def ephemeral_key():
    lib = _bcrypt()
    alg, h = ctypes.c_void_p(), ctypes.c_void_p()
    _check(lib.BCryptOpenAlgorithmProvider(ctypes.byref(alg), "ECDSA_P256", None, 0), "BCryptOpenAlgorithmProvider")
    _check(lib.BCryptGenerateKeyPair(alg, ctypes.byref(h), 256, 0), "BCryptGenerateKeyPair")
    _check(lib.BCryptFinalizeKeyPair(h, 0), "BCryptFinalizeKeyPair")

    def sign(handle, digest):
        d = ctypes.create_string_buffer(digest, len(digest))
        out = ctypes.create_string_buffer(64)
        n = wintypes.ULONG(0)
        _check(lib.BCryptSignHash(handle, None, d, len(digest), out, 64, ctypes.byref(n), 0), "BCryptSignHash")
        return out.raw

    def export(handle):
        buf = ctypes.create_string_buffer(72)
        n = wintypes.ULONG(0)
        _check(lib.BCryptExportKey(handle, None, "ECCPUBLICBLOB", buf, 72, ctypes.byref(n), 0), "BCryptExportKey")
        return _public_from_blob(buf.raw[: n.value])

    return _Key(lib, h, [lambda: lib.BCryptDestroyKey(h), lambda: lib.BCryptCloseAlgorithmProvider(alg, 0)], sign, export)


# Writes program_manifest.json and program_manifest.sig into the program folder, then verifies them with the public
# half of the SAME key exactly as the launch check will. Takes the folder and a key; returns the number of files listed.
def sign_app_dir(app_dir, key):
    app_dir = Path(app_dir)
    for name in (integrity.MANIFEST_NAME, integrity.SIGNATURE_NAME):
        (app_dir / name).unlink(missing_ok=True)
    manifest = integrity.build_manifest(app_dir)
    signature = key.sign(manifest)
    public = key.public()
    if not integrity.verify_p256(public, manifest, signature):
        raise SigningError("the fresh signature does not verify; nothing was written")
    (app_dir / integrity.MANIFEST_NAME).write_bytes(manifest)
    (app_dir / integrity.SIGNATURE_NAME).write_bytes(signature)
    return integrity.verify_program_files(app_dir, public)


# Writes the public half into program_integrity.py. Takes the 64-byte key and replace; refuses to replace a key that
# is already set unless replace is True. Returns True when the file changed.
def set_public_key_in_source(public, replace=False, source=INTEGRITY_SOURCE):
    raw = Path(source).read_bytes()
    if b"\r\n" in raw:
        raise SigningError("program_integrity.py has CRLF line endings; refusing to edit blindly")
    text = raw.decode("utf-8")
    pattern = re.compile(r'^PUBLIC_KEY_HEX = (None|"[0-9a-f]{128}")$', re.M)
    m = pattern.search(text)
    if not m or len(pattern.findall(text)) != 1:
        raise SigningError("PUBLIC_KEY_HEX line not found exactly once")
    new_line = f'PUBLIC_KEY_HEX = "{public.hex()}"'
    if m.group(0) == new_line:
        return False
    if m.group(1) != "None" and not replace:
        raise SigningError("a public key is already set; pass --replace to change it")
    Path(source).write_bytes((text[: m.start()] + new_line + text[m.end():]).encode("utf-8"))
    return True


def _selftest():
    import shutil
    import tempfile

    key = ephemeral_key()
    tmp = Path(tempfile.mkdtemp(prefix="gx_selftest_"))
    try:
        (tmp / "_internal").mkdir()
        (tmp / "GuardianX.exe").write_bytes(b"MZ throwaway")
        (tmp / "_internal" / "a.dll").write_bytes(b"throwaway dll")
        n = sign_app_dir(tmp, key)
        print(f"signed and verified {n} files with a throwaway key")
        (tmp / "_internal" / "a.dll").write_bytes(b"patched")
        try:
            integrity.verify_program_files(tmp, key.public())
        except integrity.IntegrityError as exc:
            print(f"tamper refused as designed: {exc}")
            return 0
        print("TAMPER NOT DETECTED")
        return 1
    finally:
        key.close()
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("selftest", "create-key", "public-key", "set-public-key", "sign", "verify", "delete-key"):
        sp = sub.add_parser(cmd)
        if cmd not in ("selftest", "verify"):
            sp.add_argument("--name", default=DEFAULT_KEY_NAME)
        if cmd in ("sign", "verify"):
            sp.add_argument("--app-dir", required=True)
        if cmd == "verify":
            sp.add_argument("--public-key", default=None)
        if cmd == "set-public-key":
            sp.add_argument("--replace", action="store_true")
    a = p.parse_args(argv)
    try:
        if a.cmd == "selftest":
            return _selftest()
        if a.cmd == "create-key":
            key = persisted_key(a.name, create=True)
            try:
                print(f"created non-exportable key {a.name}; public half: {key.public().hex()}")
            finally:
                key.close()
        elif a.cmd == "public-key":
            key = persisted_key(a.name)
            try:
                print(key.public().hex())
            finally:
                key.close()
        elif a.cmd == "set-public-key":
            key = persisted_key(a.name)
            try:
                changed = set_public_key_in_source(key.public(), a.replace)
            finally:
                key.close()
            print("PUBLIC_KEY_HEX written into program_integrity.py" if changed else "already set to this key")
        elif a.cmd == "sign":
            key = persisted_key(a.name)
            try:
                if integrity.PUBLIC_KEY_HEX and bytes.fromhex(integrity.PUBLIC_KEY_HEX) != key.public():
                    raise SigningError("the compiled-in public key is not this key's; run set-public-key first")
                n = sign_app_dir(a.app_dir, key)
            finally:
                key.close()
            print(f"manifest signed and verified: {n} files")
        elif a.cmd == "verify":
            public = bytes.fromhex(a.public_key) if a.public_key else None
            print(f"verified {integrity.verify_program_files(a.app_dir, public)} files")
        elif a.cmd == "delete-key":
            delete_persisted_key(a.name)
            print(f"deleted {a.name}")
    except (SigningError, integrity.IntegrityError) as exc:
        print(f"FAILED: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
