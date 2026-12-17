"""Windows DPAPI key protection (finding N4; Policy P08 "On participants' computers the database and its
backups SHALL be encrypted with a key protected by Windows DPAPI"; "Keys ... SHALL NOT be kept ... in the
database they protect").

Security remediation 2026-10-21. `protect()` / `unprotect()` call CryptProtectData / CryptUnprotectData
(crypt32.dll) for the CURRENT USER (no CRYPTPROTECT_LOCAL_MACHINE flag), with the UI forbidden. A
blob protected here can be opened only by the same Windows account on the same machine (or the same
roaming profile), which is what binds the data key to the participant's account.

The data key itself (random, 32 bytes, see cng_aead.new_key) is what encrypts data; DPAPI only wraps it.
Destroying the wrapped key file is the crypto-shredding path P05 names for disposal.

Residual (documented, not preventable here): any program running as the same user can call DPAPI too
(guide test D4). Same-user isolation is not what DPAPI provides.

STATUS: primitive only. Where the wrapped key lives and how it is rotated is part of owner decision O-7.
"""

import ctypes
from ctypes import wintypes

_CRYPTPROTECT_UI_FORBIDDEN = 0x1
ENTROPY = b"GuardianX data key v1"     # not a secret: binds blobs to this purpose (a blob for another purpose fails)


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(bytes(data), max(1, len(data)))
    blob = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _take(blob):
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))


# Wraps bytes for the current Windows user. Takes the secret and optional entropy; returns the blob.
def protect(secret, entropy=ENTROPY):
    crypt32 = ctypes.windll.crypt32
    data_in, _keep1 = _blob(secret)
    ent, _keep2 = _blob(entropy)
    out = _Blob()
    ok = crypt32.CryptProtectData(ctypes.byref(data_in), "GuardianX", ctypes.byref(ent), None, None,
                                  _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError(ctypes.get_last_error() or "CryptProtectData failed")
    return _take(out)


# Unwraps a blob made by protect() for this user. Takes the blob and the same entropy; returns the
# secret. Raises OSError when the blob is damaged, belongs to another user, or the entropy differs.
def unprotect(blob, entropy=ENTROPY):
    crypt32 = ctypes.windll.crypt32
    data_in, _keep1 = _blob(blob)
    ent, _keep2 = _blob(entropy)
    out = _Blob()
    ok = crypt32.CryptUnprotectData(ctypes.byref(data_in), None, ctypes.byref(ent), None, None,
                                    _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError("CryptUnprotectData refused the blob (damaged, another user, or another purpose)")
    return _take(out)
