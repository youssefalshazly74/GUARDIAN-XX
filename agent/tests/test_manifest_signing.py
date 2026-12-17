"""Project tests: the development manifest-signing workflow (owner decision 2026-10-22; finding N5). Signing uses a
throwaway in-memory CNG key created inside each test; the persisted key-store path was exercised once by hand with a
throwaway name that was deleted afterwards (BUILD_VERIFICATION_REPORT). Nothing here touches the user's key store.
"""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from agent.src.platform import program_integrity as integrity

REPO_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("manifest_signing", REPO_ROOT / "agent" / "tools" / "manifest_signing.py")
ms = importlib.util.module_from_spec(_spec)
sys.modules["manifest_signing"] = ms
_spec.loader.exec_module(ms)


@pytest.fixture
def key():
    k = ms.ephemeral_key()
    yield k
    k.close()


@pytest.fixture
def app(tmp_path):
    d = tmp_path / "GuardianX"
    (d / "_internal").mkdir(parents=True)
    (d / "GuardianX.exe").write_bytes(b"MZ synthetic exe")
    (d / "_internal" / "python314.dll").write_bytes(b"synthetic dll")
    (d / "_internal" / "base_library.zip").write_bytes(b"synthetic zip")
    return d


def test_a_signed_program_verifies_with_the_launch_check(app, key):
    assert ms.sign_app_dir(app, key) == 3
    assert integrity.verify_program_files(app, key.public()) == 3


def test_the_signature_is_over_the_exact_manifest_file_bytes(app, key):
    ms.sign_app_dir(app, key)
    manifest = (app / integrity.MANIFEST_NAME).read_bytes()
    signature = (app / integrity.SIGNATURE_NAME).read_bytes()
    assert len(signature) == 64 and integrity.verify_p256(key.public(), manifest, signature)
    assert not integrity.verify_p256(key.public(), manifest + b" ", signature)


def test_the_signature_format_agrees_with_an_independent_implementation(app, key):
    ec = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ec")
    hashes = pytest.importorskip("cryptography.hazmat.primitives.hashes")
    utils = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.utils")
    ms.sign_app_dir(app, key)
    manifest = (app / integrity.MANIFEST_NAME).read_bytes()
    sig = (app / integrity.SIGNATURE_NAME).read_bytes()
    pub = key.public()
    point = ec.EllipticCurvePublicNumbers(int.from_bytes(pub[:32], "big"), int.from_bytes(pub[32:], "big"), ec.SECP256R1())
    point.public_key().verify(utils.encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
                              manifest, ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize("tamper", ["modify", "delete", "add_dll", "add_exe", "swap_manifest"])
def test_every_tamper_of_a_signed_program_is_refused(app, key, tamper):
    ms.sign_app_dir(app, key)
    if tamper == "modify":
        (app / "GuardianX.exe").write_bytes(b"MZ patched")
    elif tamper == "delete":
        (app / "_internal" / "python314.dll").unlink()
    elif tamper == "add_dll":
        (app / "_internal" / "planted.dll").write_bytes(b"x")
    elif tamper == "add_exe":
        (app / "planted.exe").write_bytes(b"x")
    else:                                        # a manifest re-made for the changed tree, signed by another key
        (app / "GuardianX.exe").write_bytes(b"MZ patched")
        other = ms.ephemeral_key()
        try:
            (app / integrity.MANIFEST_NAME).write_bytes(integrity.build_manifest(app))
            (app / integrity.SIGNATURE_NAME).write_bytes(other.sign((app / integrity.MANIFEST_NAME).read_bytes()))
        finally:
            other.close()
    with pytest.raises(integrity.IntegrityError):
        integrity.verify_program_files(app, key.public())


def test_signing_again_replaces_the_old_manifest_and_signature(app, key):
    ms.sign_app_dir(app, key)
    (app / "_internal" / "extra.pyd").write_bytes(b"new module")
    assert ms.sign_app_dir(app, key) == 4


def test_set_public_key_writes_one_line_and_refuses_a_silent_replace(tmp_path, key):
    src = tmp_path / "program_integrity.py"
    src.write_text("A = 1\nPUBLIC_KEY_HEX = None\nB = 2\n", encoding="utf-8", newline="\n")
    assert ms.set_public_key_in_source(key.public(), source=src) is True
    assert f'PUBLIC_KEY_HEX = "{key.public().hex()}"' in src.read_text(encoding="utf-8")
    assert ms.set_public_key_in_source(key.public(), source=src) is False
    other = ms.ephemeral_key()
    try:
        with pytest.raises(ms.SigningError, match="already set"):
            ms.set_public_key_in_source(other.public(), source=src)
        assert ms.set_public_key_in_source(other.public(), replace=True, source=src) is True
    finally:
        other.close()


def test_set_public_key_refuses_a_file_with_crlf_line_endings(tmp_path, key):
    src = tmp_path / "program_integrity.py"
    src.write_bytes(b"PUBLIC_KEY_HEX = None\r\n")
    with pytest.raises(ms.SigningError, match="CRLF"):
        ms.set_public_key_in_source(key.public(), source=src)


def test_the_installer_writes_nothing_into_the_program_folder_that_the_launch_check_would_refuse():
    iss = (REPO_ROOT / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8")
    code = "\n".join(l for l in iss.splitlines() if not l.lstrip().startswith((";", "//")))
    marker = re.search(r'^#define InstallIdFile "([^"]+)"', iss, re.M).group(1)
    assert marker in integrity.INSTALLER_WRITTEN
    # The only things Setup puts into {app} besides the copied program: the marker (SaveStringToFile) and the uninstaller.
    assert len(re.findall(r"SaveStringToFile\(", code)) == 2          # the marker, and the disposal record outside {app}
    assert "MarkerPath := ExpandConstant('{app}\\{#InstallIdFile}')" in code
    # (the one other {app}\ path is the InstallDelete of _internal: a delete, not a write)
    assert not re.search(r"\{app\}\\(?!\{#MyAppExeName\}|\{#InstallIdFile\}|\*|_internal\"$)[\w.]+", code.replace("{#MyAppExeName}", ""), re.M)


def test_the_signing_tool_and_any_key_material_are_not_bundled_into_the_application():
    spec = (REPO_ROOT / "agent" / "installer" / "guardianx.spec").read_text(encoding="utf-8")
    assert "manifest_signing" not in spec and "agent/tools" not in spec.replace("\\", "/")
    assert not any(REPO_ROOT.joinpath("agent", "src").rglob("*.pem")) and not any(REPO_ROOT.joinpath("agent").rglob("*.pfx"))


def test_a_signature_that_does_not_verify_is_never_written(app, key):
    """The tool verifies its own output before writing: a key object that signs wrongly must leave no manifest behind."""

    class BrokenSigner:
        def sign(self, message):
            return bytes(64)

        def public(self):
            return key.public()

    with pytest.raises(ms.SigningError, match="does not verify"):
        ms.sign_app_dir(app, BrokenSigner())
    assert not (app / integrity.MANIFEST_NAME).exists() and not (app / integrity.SIGNATURE_NAME).exists()


def test_setup_clears_the_old_internal_folder_so_an_upgrade_cannot_leave_files_the_launch_check_refuses():
    """2026-10-22: Build 4 had _ssl.pyd / libssl-3.dll that rc.4 does not ship; Setup never deletes leftovers, and the
    launch check refuses any code file the signed manifest does not list. An [InstallDelete] of the old _internal folder, run
    before the files are copied, is what makes an in-place upgrade start."""
    iss = (REPO_ROOT / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8")
    code = "\n".join(l for l in iss.splitlines() if not l.lstrip().startswith((";", "//")))
    assert re.search(r'^\[InstallDelete\]\nType: filesandordirs; Name: "\{app\}\\_internal"$', code, re.M)
    assert code.index("[InstallDelete]") < code.index("[Files]")
    # nothing in {app} that must survive an upgrade is inside _internal: the marker is written in {app} itself
    assert "MarkerPath := ExpandConstant('{app}" + chr(92) + "{#InstallIdFile}')" in code


def test_a_left_behind_code_file_is_exactly_what_the_launch_check_refuses(app, key):
    ms.sign_app_dir(app, key)
    (app / "_internal" / "_ssl.pyd").write_bytes(b"left behind by an older build")
    with pytest.raises(integrity.IntegrityError, match="unexpected program file"):
        integrity.verify_program_files(app, key.public())
