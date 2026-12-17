"""Project tests: the built-package checker (owner decision 2026-10-22; findings N3, N14, N2). Synthetic program folders
and synthetic PYZ archives in pytest's temporary directory; the checker itself is exercised so that a check that can
never fail cannot pass unnoticed. The PE-specific checks (UPX, Authenticode) run on the real build only.
"""

import importlib.util
import marshal
import struct
import sys
import zlib
from pathlib import Path

import pytest

from agent.tests import historical_contacts as hc

REPO_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("package_check", REPO_ROOT / "agent" / "tools" / "package_check.py")
pc = importlib.util.module_from_spec(_spec)
sys.modules["package_check"] = pc
_spec.loader.exec_module(pc)


def _pyz(path, sources):
    """A PYZ archive holding the compiled sources {module name: python text} (the layout PyInstaller writes)."""
    body, toc = bytearray(), []
    for name, text in sources.items():
        blob = zlib.compress(marshal.dumps(compile(text, "", "exec", dont_inherit=True)))
        toc.append((name, (0, 12 + len(body), len(blob))))
        body += blob
    data = b"PYZ\x00" + b"\x00\x00\x00\x00" + struct.pack("!i", 12 + len(body)) + bytes(body) + marshal.dumps(toc)
    Path(path).write_bytes(data)
    return path


@pytest.fixture
def tree(tmp_path):
    repo = tmp_path / "repo"
    (repo / "agent" / "src").mkdir(parents=True)
    (repo / "agent" / "src" / "mod.py").write_text("VALUE = 41 + 1\n\ndef f(x):\n    return x * 2\n", encoding="utf-8")
    app = tmp_path / "app"
    (app / "_internal").mkdir(parents=True)
    (app / "GuardianX.exe").write_bytes(b"MZ synthetic")
    pyz = _pyz(tmp_path / "PYZ-00.pyz", {"agent.src.mod": (repo / "agent" / "src" / "mod.py").read_text(encoding="utf-8")})
    return repo, app, pyz


def test_a_clean_package_whose_modules_equal_their_source_passes_every_source_check(tree):
    repo, app, pyz = tree
    modules = pc.read_pyz(pyz)
    assert pc.check_forbidden(app) == [] and pc.check_tls(app, modules) == []
    assert pc.check_shapes_and_secrets(modules) == ({}, {})
    assert pc.check_source_equals(modules, repo) == {"compared": 1, "mismatched": [], "no_source_file": []}


def test_a_module_that_differs_from_its_source_is_reported(tree):
    repo, app, pyz = tree
    (repo / "agent" / "src" / "mod.py").write_text("VALUE = 41 + 2\n\ndef f(x):\n    return x * 2\n", encoding="utf-8")
    assert pc.check_source_equals(pc.read_pyz(pyz), repo)["mismatched"] == ["agent.src.mod"]


def test_a_module_with_no_source_file_is_reported(tree):
    repo, app, pyz = tree
    (repo / "agent" / "src" / "mod.py").unlink()
    assert pc.check_source_equals(pc.read_pyz(pyz), repo)["no_source_file"] == ["agent.src.mod"]


@pytest.mark.parametrize("name", [".env", ".env.local", "agent.log", "epochs.sqlite-wal", "epochs.gxdb", "k.pem", "x.pfx",
                                  "data.csv", "_internal/__pycache__/a.pyc", "manifest_signing.py", "package_check.py"])
def test_every_forbidden_file_kind_is_found_in_the_program_folder(tree, name):
    repo, app, pyz = tree
    target = app / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"x")
    assert pc.check_forbidden(app), name


def test_tls_libraries_and_modules_are_found(tree):
    repo, app, pyz = tree
    (app / "_internal" / "_ssl.pyd").write_bytes(b"x")
    (app / "_internal" / "libssl-3.dll").write_bytes(b"x")
    assert len(pc.check_tls(app, {})) == 2
    assert pc.check_tls(app, {"ssl": None})[-1] == "pyz:ssl" and len(pc.check_tls(app, {"ssl": None})) == 3


def test_a_real_looking_email_phone_or_secret_in_an_own_module_is_found_and_placeholders_are_not(tmp_path):
    # The shapes are assembled at run time so that this test file itself carries no contact-shaped string (N3 scan).
    at, real_mail = "@", "someone" + "@" + "university.edu.eg"
    phone = "0101" + "2345678"
    pyz = _pyz(tmp_path / "p.pyz", {
        "agent.src.a": "\n".join([f"X = {real_mail!r}", f"Y = {'user' + at + 'example.com'!r}",
                                  f"Z = {'dev' + at + 'guardianx.invalid'!r}", ""]),
        "agent.src.b": f"P = {phone!r}" + chr(10),
        "agent.src.c": chr(10).join(["S = 'SESSION_' + 'SECRET=x'", "T = 'SESSION_' + 'SECRET=Abcdefgh12345678'", ""]),
        "thirdparty.d": f"E = {'author' + at + 'somewhere.org'!r}" + chr(10),
    })
    shapes, secrets = pc.check_shapes_and_secrets(pc.read_pyz(pyz))
    assert shapes == {"agent.src.a": 1, "agent.src.b": 1}
    assert secrets == {"agent.src.c": 1}


def test_a_contact_detail_planted_in_a_file_or_a_module_is_found(tree, tmp_path):
    rows = hc.build4_contact_rows()
    if rows is None:
        pytest.skip("Build 4's archive is not on this machine")
    repo, app, pyz = tree
    modules = pc.read_pyz(pyz)
    assert pc.check_contacts(app, modules) == {"files": {}, "pyz": {}}
    (app / "_internal" / "notes.txt").write_text(f"x {rows[0][2]}", encoding="utf-8")
    planted = pc.read_pyz(_pyz(tmp_path / "q.pyz", {"agent.src.leak": f"V = {rows[1][2]!r}\n"}))
    got = pc.check_contacts(app, planted)
    assert list(got["files"]) == [str((app / "_internal" / "notes.txt").name)] or len(got["files"]) == 1
    assert got["pyz"] == {"pyz:agent.src.leak": got["pyz"]["pyz:agent.src.leak"]} and got["pyz"]["pyz:agent.src.leak"] >= 1


def test_a_single_name_word_matches_only_as_a_whole_word_and_a_full_value_matches_anywhere():
    rows = hc.build4_contact_rows()
    if rows is None:
        pytest.skip("Build 4's archive is not on this machine")
    nd = hc.needles(rows)
    word = next(x for x in nd if x.isalpha() and len(x) >= 4)
    email = rows[0][2].lower()
    assert pc._needle_hits("prefix" + word + "suffix and " + word + "s are common", nd) == 0       # inside other words
    assert pc._needle_hits("text " + word + " text", nd) >= 1                                     # standalone
    assert pc._needle_hits("xx" + email + "yy", nd) >= 1                                          # a full value anywhere


# ------------------------------------------------------------------------------------ server-only code stays out (2026-10-23)
def test_the_server_reference_core_and_its_packages_in_the_client_build_are_found(tree, tmp_path):
    repo, app, pyz = tree
    assert pc.check_server_only(app, pc.read_pyz(pyz)) == []                     # a clean client build has none
    for name in ("argon2", "argon2.low_level", "_argon2_cffi_bindings", "cffi", "_cffi_backend", "pycparser", "server",
                 "server.app.services.recovery"):
        planted = _pyz(tmp_path / f"P-{name}.pyz", {name: "X = 1\n"})
        assert pc.check_server_only(app, pc.read_pyz(planted)) == [f"pyz:{name}"], name
    (app / "_internal" / "argon2").mkdir()
    (app / "_internal" / "_cffi_backend.cp314-win_amd64.pyd").write_bytes(b"MZ")
    (app / "_internal" / "cffi-2.1.1.dist-info").mkdir()
    found = pc.check_server_only(app, pc.read_pyz(pyz))
    assert sorted(found) == ["_internal/_cffi_backend.cp314-win_amd64.pyd", "_internal/argon2", "_internal/cffi-2.1.1.dist-info"]


def test_a_name_that_only_starts_like_a_server_package_is_not_flagged(tree, tmp_path):
    repo, app, pyz = tree
    for name in ("serverless_helper", "argon", "cffilike", "pycparsers"):
        assert pc.check_server_only(app, pc.read_pyz(_pyz(tmp_path / f"{name}.pyz", {name: "X = 1\n"}))) == [], name


def test_the_overall_verdict_fails_when_a_server_package_is_in_the_client_build(tree, tmp_path, monkeypatch):
    repo, app, pyz = tree
    monkeypatch.setattr(pc, "check_upx", lambda _app: [])                    # the PE checks run on the real build only
    monkeypatch.setattr(pc, "signature_report", lambda _app: {})
    monkeypatch.setattr(pc, "check_contacts", lambda _app, _modules: None)
    monkeypatch.setattr(pc, "check_source_equals",
                        lambda _modules, repo_root=None: {"compared": 1, "mismatched": [], "no_source_file": []})
    clean = pc.run_all(app, pyz)
    assert clean["server_only_in_client"] == [] and clean["PASS"] is True
    planted = _pyz(tmp_path / "P.pyz", {"argon2": "X = 1\n"})
    report = pc.run_all(app, planted)
    assert report["server_only_in_client"] == ["pyz:argon2"] and report["PASS"] is False
