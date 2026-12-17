"""Project tests for the N4 primitives (security remediation 2026-10-21; Policy P08, P07, P15).

AES-256-GCM through Windows CNG, DPAPI key wrapping and the user-only folder DACL. Expected values come from
published test vectors and from the policy text, never from running the code first:
- GCM: "The Galois/Counter Mode of Operation (GCM)", McGrew & Viega, test cases 13 and 14 (AES-256,
  all-zero key and 96-bit zero IV): empty plaintext -> tag 530f8afbc74536b9a963b4f1c4cb738b; 16 zero bytes ->
  ciphertext cea7403d4d606b6e074ec5d3baf39d18, tag d0d1c8a799996bf0265b98b5d48ab919.
- an independent cross-check against the `cryptography` package when it is installed in the test Python
  (it is NOT an agent dependency and is never bundled).
All data here is synthetic. These are source-level tests on temporary files; they do not prove the live
data folder's permissions (that is the dedicated-account `icacls` check, P17).
"""

import os

import pytest

from agent.src.platform import cng_aead, dpapi, folder_acl

ZERO_KEY = bytes(32)
ZERO_IV = bytes(12)


def test_gcm_known_answer_empty_plaintext():
    ct, tag = cng_aead.encrypt_raw(ZERO_KEY, ZERO_IV, b"")
    assert ct == b"" and tag.hex() == "530f8afbc74536b9a963b4f1c4cb738b"


def test_gcm_known_answer_one_zero_block():
    ct, tag = cng_aead.encrypt_raw(ZERO_KEY, ZERO_IV, bytes(16))
    assert ct.hex() == "cea7403d4d606b6e074ec5d3baf39d18"
    assert tag.hex() == "d0d1c8a799996bf0265b98b5d48ab919"
    assert cng_aead.decrypt_raw(ZERO_KEY, ZERO_IV, ct, tag) == bytes(16)


def test_gcm_matches_an_independent_implementation_with_associated_data():
    aesgcm_mod = pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead")
    key, nonce = os.urandom(32), os.urandom(12)
    pt, aad = os.urandom(1000), b"guardianx/test"
    ct, tag = cng_aead.encrypt_raw(key, nonce, pt, aad)
    assert aesgcm_mod.AESGCM(key).encrypt(nonce, pt, aad) == ct + tag


def test_seal_round_trip_and_the_envelope_is_not_plaintext():
    key = cng_aead.new_key()
    payload = b"SQLite format 3\x00" + b"synthetic epoch rows" * 50
    env = cng_aead.seal(key, payload, b"guardianx/buffer/v1")
    assert env[:4] == cng_aead.MAGIC and b"SQLite format 3" not in env and b"synthetic" not in env
    assert cng_aead.open_sealed(key, env, b"guardianx/buffer/v1") == payload


def test_every_seal_uses_a_fresh_nonce():
    key = cng_aead.new_key()
    a = cng_aead.seal(key, b"same", b"c")
    b = cng_aead.seal(key, b"same", b"c")
    assert a[4:16] != b[4:16] and a != b


@pytest.mark.parametrize("where", ["magic", "nonce", "tag", "body"])
def test_any_tampered_byte_is_rejected(where):
    key = cng_aead.new_key()
    env = bytearray(cng_aead.seal(key, b"x" * 64, b"ctx"))
    index = {"magic": 1, "nonce": 6, "tag": 20, "body": 40}[where]
    env[index] ^= 0x01
    with pytest.raises(cng_aead.DecryptionError):
        cng_aead.open_sealed(key, bytes(env), b"ctx")


def test_a_wrong_key_or_a_wrong_context_is_rejected():
    key = cng_aead.new_key()
    env = cng_aead.seal(key, b"data", b"guardianx/buffer/v1")
    with pytest.raises(cng_aead.DecryptionError):
        cng_aead.open_sealed(cng_aead.new_key(), env, b"guardianx/buffer/v1")
    with pytest.raises(cng_aead.DecryptionError):
        cng_aead.open_sealed(key, env, b"guardianx/backup/v1")
    with pytest.raises(cng_aead.DecryptionError):
        cng_aead.open_sealed(key, env[:20], b"guardianx/buffer/v1")


def test_bad_key_and_nonce_lengths_are_refused():
    with pytest.raises(ValueError):
        cng_aead.encrypt_raw(bytes(16), ZERO_IV, b"x")
    with pytest.raises(ValueError):
        cng_aead.encrypt_raw(ZERO_KEY, bytes(8), b"x")


def test_dpapi_round_trip_and_the_blob_does_not_hold_the_key():
    key = cng_aead.new_key()
    blob = dpapi.protect(key)
    assert key not in blob
    assert dpapi.unprotect(blob) == key


def test_dpapi_refuses_another_purpose_and_a_damaged_blob():
    blob = dpapi.protect(b"synthetic secret")
    with pytest.raises(OSError):
        dpapi.unprotect(blob, entropy=b"another purpose")
    damaged = bytearray(blob)
    damaged[len(damaged) // 2] ^= 0xFF
    with pytest.raises(OSError):
        dpapi.unprotect(bytes(damaged))


def test_the_folder_dacl_becomes_protected_and_user_only(tmp_path):
    folder = tmp_path / "gx"
    folder.mkdir()
    before = folder_acl.dacl_sddl(folder)
    sid = folder_acl.current_user_sid()
    assert sid.startswith("S-1-")
    applied = folder_acl.restrict_to_current_user(folder)
    after = folder_acl.dacl_sddl(folder)
    assert applied == f"D:P(A;OICI;FA;;;{sid})"
    assert after.startswith("D:P") and after.count("(A;") == 1 and sid in after
    assert before != after
    # A file created afterwards inherits the single user entry and nothing else.
    f = folder / "epochs.sqlite"
    f.write_bytes(b"synthetic")
    child = folder_acl.dacl_sddl(f)
    assert child.count("(A;") == 1 and sid in child
    assert "BA" not in child and "SY" not in child          # no Administrators, no SYSTEM entry
