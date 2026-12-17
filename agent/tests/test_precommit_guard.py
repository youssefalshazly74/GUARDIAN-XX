"""Project tests for agent/tools/precommit_guard.py (security remediation 2026-10-21; N2, N3; P14).

Every synthetic secret, address and number below is assembled at run time from fragments, so this
file itself passes the guard and contains no complete value of any kind.
"""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("precommit_guard", REPO_ROOT / "agent" / "tools" / "precommit_guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

AT = "@"
SYN_EMAIL = "someone" + AT + "mail" + "box" + ".com"
SYN_PHONE = "01" + "0" + "1234" + "5678"
SYN_SECRET = "SESSION" + "_SECRET=" + "Q" * 24


@pytest.mark.parametrize("path", [
    ".env", ".env.local", "sub/.env.production", "epochs.sqlite", "x/epochs.sqlite-wal", "a.sqlite3",
    "data.db", "agent.log", "epochs.csv", "GuardianX.exe", "rc2_uninstall_key.reg",
    "release/0.3.0-rc.4.build1/README.txt", "dist/x.txt", "build/y.txt", ".claude/anything.md",
    "VM_FILES/a.txt", "gitest/foo", ".\\release\\x.txt",
])
def test_forbidden_paths_are_refused(path):
    assert guard.path_violation(path) is not None


@pytest.mark.parametrize("path", [
    ".env.example", "agent/src/config.py", "README.md", "shared/feature_spec.yaml", "docs/release_notes.md",
    "agent/tests/test_db_helpers.py",
])
def test_ordinary_paths_are_allowed(path):
    assert guard.path_violation(path) is None


def test_secret_assignment_is_found_without_printing_it(capsys, tmp_path):
    f = tmp_path / "settings.py"
    f.write_text("x = 1\n" + SYN_SECRET + "\n", encoding="utf-8")
    assert guard.main([str(f)]) == 1
    out = capsys.readouterr().out
    assert "named-secret-with-value" in out and ":2:" in out
    assert "Q" * 24 not in out


def test_a_value_marked_synthetic_is_a_fixture_and_a_look_alike_real_value_is_still_found():
    assert guard.content_violations("SESSION_SECRET=synthetic-not-a-secret\n") == []
    assert guard.content_violations('PII_ENCRYPTION_KEY = "Synthetic-fixture-value-123"\n') == []
    assert guard.content_violations("SESSION_" + "SECRET=Abcdefgh12345678xyz" + chr(10)) == [(1, "named-secret-with-value")]
    assert guard.content_violations("SESSION_" + "SECRET=notsynthetic0123456789" + chr(10)) == [(1, "named-secret-with-value")]


def test_empty_secret_placeholder_is_allowed():
    assert guard.content_violations("SESSION_SECRET=\nPII_ENCRYPTION_KEY=\n") == []


def test_private_key_block_is_found():
    block = "-----BEGIN " + "EC PRIVATE KEY-----"
    assert guard.content_violations(block) == [(1, "private-key-block")]


def test_url_with_a_real_password_is_found_and_a_placeholder_is_not():
    real = "postgresql://" + "user:" + "s3cr3t" + "Pw" + AT + "localhost/db"
    assert guard.content_violations(real) == [(1, "url-with-password")]
    placeholder = "postgresql://" + "guardianx:${POSTGRES_PASSWORD}" + AT + "localhost/db"
    assert guard.content_violations(placeholder) == []


def test_contact_shaped_data_is_found_without_printing_it(capsys, tmp_path):
    f = tmp_path / "tokens.py"
    f.write_text('A = "' + SYN_EMAIL + '"\nB = "' + SYN_PHONE + '"\n', encoding="utf-8")
    assert guard.main([str(f)]) == 1
    out = capsys.readouterr().out
    assert "email-address" in out and "phone-number" in out
    assert SYN_EMAIL not in out and SYN_PHONE not in out


@pytest.mark.parametrize("text", [
    "role" + AT + "example.org", "x" + AT + "study.invalid", "dev" + AT + "host.test",
])
def test_placeholder_email_domains_are_allowed(text):
    assert guard.content_violations(text) == []


@pytest.mark.parametrize("text", [
    "+20 1" + "0 1234 5678", "+20" + "1012345678", "01" + "5-1234-5678",
])
def test_phone_shapes_with_country_code_and_separators_are_found(text):
    assert guard.content_violations(text) == [(1, "phone-number")]


def test_numbers_that_are_not_phone_shaped_are_allowed():
    assert guard.content_violations("seq = 1012345678901\nhash = 0a01012345678\nv = 0.1012345678") == []


def test_binary_file_is_skipped_for_content(tmp_path):
    f = tmp_path / "icon.png"
    f.write_bytes(b"\x89PNG\x00\x00" + SYN_EMAIL.encode())
    assert guard.main([str(f)]) == 0


def test_the_repository_config_points_at_this_guard():
    cfg = (REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "entry: python -B agent/tools/precommit_guard.py" in cfg
    assert "repo: local" in cfg


def test_gitignore_covers_every_p14_pattern():
    rules = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for needed in (".env*", "*.sqlite*", "*.log", "*.csv", "*.exe", "release/", "dist/", ".claude/"):
        assert needed in rules, needed
    assert "!.env.example" in rules
