"""AES-256-GCM through Windows CNG (finding N4; Policy P08 "Restricted data at rest SHALL be encrypted with
AES-256-GCM"; "Custom cryptographic algorithms are prohibited").

Security remediation 2026-10-21. The standard library has no AES. Rather than add a third-party package
(which N13 would have to pin and hash and N14 would have to justify in the bundle), this calls the
operating system's own implementation, BCrypt (Cryptography API: Next Generation), through ctypes:
the algorithm, the mode and the tag check are Windows'; this module only marshals bytes.

Envelope (versioned, so a later format can be recognised and refused rather than misread):

    MAGIC (4 bytes, b"GXE1") | nonce (12 bytes, random per message) | tag (16 bytes) | ciphertext

The header (magic) and the caller's context label are authenticated as associated data, so a ciphertext
moved to another purpose, or with its header changed, fails the tag check like any other tamper.

A nonce is drawn from `secrets` for every encryption. With 96-bit random nonces the usual bound is
2**32 messages per key; the agent's volumes are many orders of magnitude below that.

STATUS: primitive only. How the buffer, its backups and the log use it (file- vs field-level, the
approved readable database, C3) is owner decision O-7 and is not decided here.
"""

import ctypes
import secrets
from ctypes import wintypes

KEY_BYTES = 32
NONCE_BYTES = 12
TAG_BYTES = 16
MAGIC = b"GXE1"
HEADER_BYTES = len(MAGIC) + NONCE_BYTES + TAG_BYTES

_STATUS_SUCCESS = 0
_STATUS_AUTH_TAG_MISMATCH = 0xC000A002
_BCRYPT_AUTH_MODE_INFO_VERSION = 1


class DecryptionError(Exception):
    """The envelope is malformed or the tag does not verify (tampered, wrong key or wrong context)."""


class _AuthInfo(ctypes.Structure):
    # BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO (bcrypt.h)
    _fields_ = [
        ("cbSize", wintypes.ULONG),
        ("dwInfoVersion", wintypes.ULONG),
        ("pbNonce", ctypes.c_void_p),
        ("cbNonce", wintypes.ULONG),
        ("pbAuthData", ctypes.c_void_p),
        ("cbAuthData", wintypes.ULONG),
        ("pbTag", ctypes.c_void_p),
        ("cbTag", wintypes.ULONG),
        ("pbMacContext", ctypes.c_void_p),
        ("cbMacContext", wintypes.ULONG),
        ("cbAAD", wintypes.ULONG),
        ("cbData", ctypes.c_ulonglong),
        ("dwFlags", wintypes.ULONG),
    ]


def _bcrypt():
    lib = ctypes.WinDLL("bcrypt.dll")
    lib.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR,
                                                wintypes.LPCWSTR, wintypes.ULONG]
    lib.BCryptSetProperty.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.ULONG,
                                      wintypes.ULONG]
    lib.BCryptGenerateSymmetricKey.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p,
                                               wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG]
    for name in ("BCryptEncrypt", "BCryptDecrypt"):
        getattr(lib, name).argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p,
                                       ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG,
                                       ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
    for name in ("BCryptDestroyKey",):
        getattr(lib, name).argtypes = [ctypes.c_void_p]
    lib.BCryptCloseAlgorithmProvider.argtypes = [ctypes.c_void_p, wintypes.ULONG]
    for name in ("BCryptOpenAlgorithmProvider", "BCryptSetProperty", "BCryptGenerateSymmetricKey",
                 "BCryptEncrypt", "BCryptDecrypt", "BCryptDestroyKey", "BCryptCloseAlgorithmProvider"):
        getattr(lib, name).restype = ctypes.c_ulong      # NTSTATUS, read unsigned
    return lib


def _check(status, what):
    if status != _STATUS_SUCCESS:
        raise OSError(f"{what} failed with NTSTATUS 0x{status:08X}")


# Runs one GCM operation. Takes encrypt flag, key, nonce, associated data, input, tag (decrypt) ;
# returns (output bytes, tag bytes). Raises DecryptionError on a tag mismatch.
def _gcm(encrypt, key, nonce, aad, data, tag=None):
    if len(key) != KEY_BYTES:
        raise ValueError("AES-256-GCM needs a 32-byte key")
    if len(nonce) != NONCE_BYTES:
        raise ValueError("the nonce must be 12 bytes")
    lib = _bcrypt()
    h_alg = ctypes.c_void_p()
    h_key = ctypes.c_void_p()
    _check(lib.BCryptOpenAlgorithmProvider(ctypes.byref(h_alg), "AES", None, 0), "BCryptOpenAlgorithmProvider")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        _check(lib.BCryptSetProperty(h_alg, "ChainingMode", mode, ctypes.sizeof(mode), 0), "BCryptSetProperty")
        key_buf = ctypes.create_string_buffer(bytes(key), len(key))
        _check(lib.BCryptGenerateSymmetricKey(h_alg, ctypes.byref(h_key), None, 0, key_buf, len(key), 0),
               "BCryptGenerateSymmetricKey")
        try:
            nonce_buf = ctypes.create_string_buffer(bytes(nonce), len(nonce))
            aad_buf = ctypes.create_string_buffer(bytes(aad), max(1, len(aad)))
            tag_buf = ctypes.create_string_buffer(bytes(tag) if tag is not None else b"\x00" * TAG_BYTES, TAG_BYTES)
            info = _AuthInfo()
            info.cbSize = ctypes.sizeof(_AuthInfo)
            info.dwInfoVersion = _BCRYPT_AUTH_MODE_INFO_VERSION
            info.pbNonce = ctypes.cast(nonce_buf, ctypes.c_void_p)
            info.cbNonce = len(nonce)
            info.pbAuthData = ctypes.cast(aad_buf, ctypes.c_void_p) if aad else None
            info.cbAuthData = len(aad)
            info.pbTag = ctypes.cast(tag_buf, ctypes.c_void_p)
            info.cbTag = TAG_BYTES
            in_buf = ctypes.create_string_buffer(bytes(data), max(1, len(data)))
            out_buf = ctypes.create_string_buffer(max(1, len(data)))
            written = wintypes.ULONG(0)
            fn = lib.BCryptEncrypt if encrypt else lib.BCryptDecrypt
            status = fn(h_key, in_buf if data else None, len(data), ctypes.byref(info), None, 0,
                        out_buf if data else None, len(data), ctypes.byref(written), 0)
            if not encrypt and status == _STATUS_AUTH_TAG_MISMATCH:
                raise DecryptionError("authentication tag mismatch")
            _check(status, "BCryptEncrypt" if encrypt else "BCryptDecrypt")
            return out_buf.raw[: written.value], tag_buf.raw
        finally:
            lib.BCryptDestroyKey(h_key)
    finally:
        lib.BCryptCloseAlgorithmProvider(h_alg, 0)


# Raw AES-256-GCM, for known-answer tests. Takes key, nonce, plaintext and associated data; returns
# (ciphertext, tag).
def encrypt_raw(key, nonce, plaintext, aad=b""):
    return _gcm(True, key, nonce, aad, plaintext)


# Raw AES-256-GCM decryption. Takes key, nonce, ciphertext, tag and associated data; returns the
# plaintext. Raises DecryptionError when the tag does not verify.
def decrypt_raw(key, nonce, ciphertext, tag, aad=b""):
    plaintext, _ = _gcm(False, key, nonce, aad, ciphertext, tag)
    return plaintext


# A new random data key. Takes nothing; returns 32 bytes.
def new_key():
    return secrets.token_bytes(KEY_BYTES)


# Seals bytes into the versioned envelope. Takes key, plaintext and a context label (bytes) that names
# what the data is (for example b"guardianx/buffer/v1"); returns the envelope bytes.
def seal(key, plaintext, context):
    nonce = secrets.token_bytes(NONCE_BYTES)
    ciphertext, tag = _gcm(True, key, nonce, MAGIC + bytes(context), plaintext)
    return MAGIC + nonce + tag + ciphertext


# Opens an envelope made by seal(). Takes key, envelope and the same context label; returns the
# plaintext. Raises DecryptionError for anything that is not an intact envelope for this key and context.
def open_sealed(key, envelope, context):
    envelope = bytes(envelope)
    if len(envelope) < HEADER_BYTES or envelope[: len(MAGIC)] != MAGIC:
        raise DecryptionError("not a GuardianX envelope")
    nonce = envelope[len(MAGIC): len(MAGIC) + NONCE_BYTES]
    tag = envelope[len(MAGIC) + NONCE_BYTES: HEADER_BYTES]
    plaintext, _ = _gcm(False, key, nonce, MAGIC + bytes(context), envelope[HEADER_BYTES:], tag)
    return plaintext
