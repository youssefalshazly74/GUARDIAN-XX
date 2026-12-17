"""Launch-time check of the program's own files against a signed manifest (finding N5; Policy P15 "The agent SHALL
verify its own program files against a signed manifest at launch and refuse to start on a mismatch").

Security remediation 2026-10-21. The build writes `program_manifest.json` (SHA-256 of every program file) and a
detached signature `program_manifest.sig` next to the executable. At launch a frozen GuardianX:
  1. verifies the signature over the manifest bytes with the public key compiled into this module
     (ECDSA P-256 over SHA-256, verified by Windows CNG -- no third-party library, no custom cryptography);
  2. re-hashes every listed file and refuses on any missing or changed one;
  3. refuses on any executable-code file (.exe, .dll, .pyd) present in the program folder but not listed.
Anything else -- no manifest, no signature, no public key compiled in, an unreadable file -- is also a refusal:
the check fails closed. A source (not frozen) run has no manifest and skips the check by design.

What this is and is not, stated plainly:
- It detects modified, replaced or planted program files. It is NOT Authenticode code signing (P08 "Installers,
  executables ... SHALL be digitally signed"): that needs an approved certificate (owner decision O-4) and stays
  open-external. Until then the manifest key is a development integrity key, not a trusted publisher identity.
- An attacker able to replace the executable itself can replace this check with it; the check raises the bar,
  Authenticode plus SmartScreen reputation is what anchors trust in the executable.
- Files written by the installer after the build (the installation marker, the uninstaller) are not program
  files and are listed in INSTALLER_WRITTEN; they are ignored, not trusted.
"""

import ctypes
import hashlib
import json
from ctypes import wintypes
from pathlib import Path

MANIFEST_NAME = "program_manifest.json"
SIGNATURE_NAME = "program_manifest.sig"
MANIFEST_FORMAT = "guardianx-program-manifest-v1"
CODE_SUFFIXES = (".exe", ".dll", ".pyd")
# Written into {app} by the installer, after the build -- never part of the signed set.
INSTALLER_WRITTEN = frozenset({"install_id.txt", "unins000.exe", "unins000.dat", "unins000.msg"})

# The public half of the manifest-signing key, as 64 bytes X||Y (uncompressed P-256 point without the 0x04 prefix),
# hex. Set by the release build for that build's key; None in source, which a frozen build treats as a refusal.
PUBLIC_KEY_HEX = "ec6c7016f6fb865892d296db075400a2cc347096ff1863decda592aa3c66f258025b84f73e5d1371f3447ac4282df29643ae9950a79efd8c253066f2246c0c44"

_STATUS_SUCCESS = 0
_STATUS_INVALID_SIGNATURE = 0xC000A000
_BCRYPT_ECDSA_PUBLIC_P256_MAGIC = 0x31534345


class IntegrityError(Exception):
    """The program files do not match the signed manifest, or the manifest cannot be trusted. The message names the
    reason and at most a relative file name -- never a full path."""


def _bcrypt():
    lib = ctypes.WinDLL("bcrypt.dll")
    lib.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR,
                                                wintypes.LPCWSTR, wintypes.ULONG]
    lib.BCryptImportKeyPair.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR,
                                        ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, wintypes.ULONG,
                                        wintypes.ULONG]
    lib.BCryptVerifySignature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG,
                                          ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG]
    lib.BCryptDestroyKey.argtypes = [ctypes.c_void_p]
    lib.BCryptCloseAlgorithmProvider.argtypes = [ctypes.c_void_p, wintypes.ULONG]
    for name in ("BCryptOpenAlgorithmProvider", "BCryptImportKeyPair", "BCryptVerifySignature",
                 "BCryptDestroyKey", "BCryptCloseAlgorithmProvider"):
        getattr(lib, name).restype = ctypes.c_ulong
    return lib


# Verifies an ECDSA P-256 signature. Takes the 64-byte public key (X||Y), the message bytes and the 64-byte
# signature (r||s, IEEE P1363); returns True or False. Raises OSError only when CNG itself fails.
def verify_p256(public_key, message, signature):
    if len(public_key) != 64 or len(signature) != 64:
        return False
    digest = hashlib.sha256(message).digest()
    lib = _bcrypt()
    h_alg = ctypes.c_void_p()
    h_key = ctypes.c_void_p()
    status = lib.BCryptOpenAlgorithmProvider(ctypes.byref(h_alg), "ECDSA_P256", None, 0)
    if status != _STATUS_SUCCESS:
        raise OSError(f"BCryptOpenAlgorithmProvider failed with NTSTATUS 0x{status:08X}")
    try:
        blob = (_BCRYPT_ECDSA_PUBLIC_P256_MAGIC).to_bytes(4, "little") + (32).to_bytes(4, "little") + bytes(public_key)
        blob_buf = ctypes.create_string_buffer(blob, len(blob))
        status = lib.BCryptImportKeyPair(h_alg, None, "ECCPUBLICBLOB", ctypes.byref(h_key), blob_buf, len(blob), 0)
        if status != _STATUS_SUCCESS:
            return False                      # not a valid point: no key, no trust
        try:
            d_buf = ctypes.create_string_buffer(digest, len(digest))
            s_buf = ctypes.create_string_buffer(bytes(signature), len(signature))
            status = lib.BCryptVerifySignature(h_key, None, d_buf, len(digest), s_buf, len(signature), 0)
            return status == _STATUS_SUCCESS
        finally:
            lib.BCryptDestroyKey(h_key)
    finally:
        lib.BCryptCloseAlgorithmProvider(h_alg, 0)


# Builds the manifest for a program folder (used by the build, and by tests). Takes the folder; returns the
# manifest bytes (canonical JSON). Lists every file except the manifest, its signature and installer-written files.
def build_manifest(app_dir):
    app_dir = Path(app_dir)
    files = {}
    for path in sorted(p for p in app_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(app_dir).as_posix()
        if rel in (MANIFEST_NAME, SIGNATURE_NAME) or rel in INSTALLER_WRITTEN:
            continue
        files[rel] = _sha256_file(path)
    doc = {"format": MANIFEST_FORMAT, "files": files}
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# The launch check. Takes the program folder and the public key (bytes; defaults to the compiled-in key);
# returns the number of files verified. Raises IntegrityError on any mismatch or untrusted manifest.
def verify_program_files(app_dir, public_key=None):
    app_dir = Path(app_dir)
    if public_key is None:
        if not PUBLIC_KEY_HEX:
            raise IntegrityError("no manifest-signing public key is built into this program")
        public_key = bytes.fromhex(PUBLIC_KEY_HEX)
    try:
        manifest = (app_dir / MANIFEST_NAME).read_bytes()
        signature = (app_dir / SIGNATURE_NAME).read_bytes()
    except OSError:
        raise IntegrityError("the signed manifest of the program files is missing") from None
    if not verify_p256(public_key, manifest, signature):
        raise IntegrityError("the manifest signature does not verify")
    try:
        doc = json.loads(manifest.decode("utf-8"))
        listed = doc["files"]
        assert doc.get("format") == MANIFEST_FORMAT and isinstance(listed, dict)
    except (ValueError, KeyError, AssertionError, UnicodeDecodeError):
        raise IntegrityError("the manifest is not in the expected format") from None
    for rel, expected in listed.items():
        path = app_dir / rel
        if ".." in Path(rel).parts or not path.is_file():
            raise IntegrityError(f"a program file is missing: {Path(rel).name}")
        try:
            actual = _sha256_file(path)
        except OSError:
            raise IntegrityError(f"a program file cannot be read: {Path(rel).name}") from None
        if actual != expected:
            raise IntegrityError(f"a program file was changed: {Path(rel).name}")
    for path in app_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in CODE_SUFFIXES:
            rel = path.relative_to(app_dir).as_posix()
            if rel not in listed and rel not in INSTALLER_WRITTEN:
                raise IntegrityError(f"an unexpected program file is present: {path.name}")
    return len(listed)
