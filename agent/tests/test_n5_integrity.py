"""Project tests: launch-time verification of program files against a signed manifest (security remediation
2026-10-21; finding N5; Policy P15). Simulated program folders in pytest's temporary directory; the signing keys are
generated INSIDE each test with the `cryptography` package (a test-only tool, never bundled) and discarded -- no key
is written to the repository or shipped. These are source-level tests; the tamper test on an installed build
(guide P7) needs a dedicated account or VM (P17, O-2) and has not been run.
"""

import json

import pytest

from agent.src.platform import program_integrity as integrity

ec = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ec")
hashes = pytest.importorskip("cryptography.hazmat.primitives.hashes")
utils = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.utils")


def _keypair():
    private = ec.generate_private_key(ec.SECP256R1())
    nums = private.public_key().public_numbers()
    return private, nums.x.to_bytes(32, "big") + nums.y.to_bytes(32, "big")


def _sign(private, data):
    r, s = utils.decode_dss_signature(private.sign(data, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


@pytest.fixture
def program(tmp_path):
    app = tmp_path / "GuardianX"
    (app / "_internal").mkdir(parents=True)
    (app / "GuardianX.exe").write_bytes(b"MZ synthetic exe")
    (app / "_internal" / "python314.dll").write_bytes(b"synthetic dll")
    (app / "_internal" / "base_library.zip").write_bytes(b"synthetic zip")
    private, public = _keypair()
    manifest = integrity.build_manifest(app)
    (app / integrity.MANIFEST_NAME).write_bytes(manifest)
    (app / integrity.SIGNATURE_NAME).write_bytes(_sign(private, manifest))
    (app / "install_id.txt").write_text("20261021-is-SYNTH.tmp", encoding="utf-8")      # installer-written
    return app, public


def test_an_intact_program_verifies(program):
    app, public = program
    assert integrity.verify_program_files(app, public) == 3


def test_cng_verification_agrees_with_an_independent_implementation():
    private, public = _keypair()
    assert integrity.verify_p256(public, b"message", _sign(private, b"message"))
    assert not integrity.verify_p256(public, b"message!", _sign(private, b"message"))


def test_a_changed_file_is_refused(program):
    app, public = program
    (app / "_internal" / "python314.dll").write_bytes(b"synthetic dll, patched")
    with pytest.raises(integrity.IntegrityError, match="changed: python314.dll"):
        integrity.verify_program_files(app, public)


def test_a_missing_file_is_refused(program):
    app, public = program
    (app / "_internal" / "base_library.zip").unlink()
    with pytest.raises(integrity.IntegrityError, match="missing: base_library.zip"):
        integrity.verify_program_files(app, public)


@pytest.mark.parametrize("name", ["evil.dll", "_internal/injected.pyd", "_internal/helper.EXE"])
def test_a_planted_code_file_is_refused(program, name):
    app, public = program
    (app / name).write_bytes(b"planted")
    with pytest.raises(integrity.IntegrityError, match="unexpected program file"):
        integrity.verify_program_files(app, public)


def test_an_edited_manifest_is_refused(program):
    app, public = program
    doc = json.loads((app / integrity.MANIFEST_NAME).read_text(encoding="utf-8"))
    doc["files"]["_internal/python314.dll"] = "0" * 64
    (app / integrity.MANIFEST_NAME).write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(integrity.IntegrityError, match="signature does not verify"):
        integrity.verify_program_files(app, public)


def test_a_manifest_signed_by_another_key_is_refused(program):
    app, _public = program
    _other_private, other_public = _keypair()
    with pytest.raises(integrity.IntegrityError, match="signature does not verify"):
        integrity.verify_program_files(app, other_public)


@pytest.mark.parametrize("remove", [integrity.MANIFEST_NAME, integrity.SIGNATURE_NAME])
def test_a_missing_manifest_or_signature_is_refused(program, remove):
    app, public = program
    (app / remove).unlink()
    with pytest.raises(integrity.IntegrityError, match="missing"):
        integrity.verify_program_files(app, public)


def test_no_compiled_in_key_is_a_refusal_not_a_pass(program, monkeypatch):
    app, _public = program
    monkeypatch.setattr(integrity, "PUBLIC_KEY_HEX", None)
    with pytest.raises(integrity.IntegrityError, match="no manifest-signing public key"):
        integrity.verify_program_files(app)


def test_refusal_messages_never_carry_a_full_path(program):
    app, public = program
    (app / "_internal" / "python314.dll").write_bytes(b"x")
    with pytest.raises(integrity.IntegrityError) as exc:
        integrity.verify_program_files(app, public)
    assert str(app) not in str(exc.value) and "\\" not in str(exc.value)


def test_the_source_tree_ships_no_private_key_and_only_a_well_formed_public_key():
    # 2026-10-22: the development build sets the public half (a 64-byte P-256 point, hex) in source; the private half
    # lives only in the building user's key store. Source before the key is generated still has None.
    import pathlib
    import re

    src = pathlib.Path(integrity.__file__).read_text(encoding="utf-8")
    assert "PRIVATE KEY" not in src
    assert integrity.PUBLIC_KEY_HEX is None or re.fullmatch(r"[0-9a-f]{128}", integrity.PUBLIC_KEY_HEX)


# ----------------------------------------------------------------------------------------- wired into startup

def _frozen_main(monkeypatch, tmp_path, app):
    import sys as _sys

    import agent.src.main as main_mod
    from agent.src.ui import notify

    shown = []
    monkeypatch.setattr(_sys, "frozen", True, raising=False)
    monkeypatch.setattr(_sys, "executable", str(app / "GuardianX.exe"))
    monkeypatch.setattr(_sys, "argv", ["GuardianX.exe"])
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "profile" / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: shown.append(a))
    return main_mod, shown


def test_a_frozen_start_with_a_changed_program_file_refuses_before_touching_any_data(program, monkeypatch, tmp_path):
    app, public = program
    monkeypatch.setattr(integrity, "PUBLIC_KEY_HEX", public.hex())
    (app / "_internal" / "python314.dll").write_bytes(b"tampered")
    main_mod, shown = _frozen_main(monkeypatch, tmp_path, app)
    assert main_mod.main() == 1
    assert len(shown) == 1 and "integrity check" in shown[0][0]
    assert not (tmp_path / "profile").exists()                      # no buffer was created or opened


def test_a_frozen_start_without_a_compiled_in_key_refuses(program, monkeypatch, tmp_path):
    app, _public = program
    monkeypatch.setattr(integrity, "PUBLIC_KEY_HEX", None)
    main_mod, shown = _frozen_main(monkeypatch, tmp_path, app)
    assert main_mod.main() == 1 and len(shown) == 1


def test_a_frozen_start_with_intact_signed_files_passes_the_check(program, monkeypatch, tmp_path):
    app, public = program
    monkeypatch.setattr(integrity, "PUBLIC_KEY_HEX", public.hex())
    import agent.src.main as main_mod

    assert main_mod._program_files_refusal(app) is None
