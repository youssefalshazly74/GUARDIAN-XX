"""Project tests: no real person's contact details in source, tests or shared data (security remediation
2026-10-21; finding N3; Policy P14: "Source code, tests and builds SHALL NOT contain personal data of real
people. Role-based contacts and synthetic test data SHALL be used.").

Two scans:
- value-based: the exact details Build 4 shipped, read at run time from Build 4's immutable archive by
  `historical_contacts.py` (never written to a file, never printed; the assertion message carries file
  names and counts only). Skipped, with the reason, when that local archive is absent.
- shape-based: e-mail addresses and phone numbers, with the pre-commit guard's rules, over every text file
  under agent/ and shared/ (placeholder domains allowed).
"""

from pathlib import Path

import pytest

from agent.tests import historical_contacts as hc

ROOT = Path(__file__).resolve().parents[2]
SCOPES = ("agent", "shared")
EXTRA = ("docker-compose.yml", "requirements.txt", ".pre-commit-config.yaml", ".gitignore", ".env.example")
TEXT_SUFFIXES = {".py", ".yaml", ".yml", ".txt", ".md", ".iss", ".spec", ".json", ".html", ".toml", ".cfg", ".ini"}


def _files(text_only=False):
    out = []
    for scope in SCOPES:
        for p in (ROOT / scope).rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts and (not text_only or p.suffix.lower() in TEXT_SUFFIXES):
                out.append(p)
    out += [ROOT / e for e in EXTRA if (ROOT / e).exists()]
    return out


def test_none_of_the_contact_details_build4_shipped_remain_in_source_tests_or_shared():
    rows = hc.build4_contact_rows()
    if rows is None:
        pytest.skip("Build 4's archive is not on this machine; the shape-based scan below still runs")
    hits = hc.scan_files(_files(), hc.needles(rows))
    assert hits == {}, f"files still holding Build 4's contact details (counts only): {hits}"


def test_the_value_scan_really_finds_the_details_when_they_are_present(tmp_path):
    # Guards the scan itself: a scan that can never hit proves nothing. One detail is written only into
    # pytest's temporary folder (outside the repository), deleted straight after, and never printed.
    rows = hc.build4_contact_rows()
    if rows is None:
        pytest.skip("Build 4's archive is not on this machine")
    planted = tmp_path / "planted.txt"
    try:
        planted.write_text(f"x = {rows[0][2]!r}\n", encoding="utf-8")
        hits = hc.scan_files([planted], hc.needles(rows))
        assert list(hits) == ["planted.txt"] and hits["planted.txt"] >= 1
    finally:
        planted.unlink(missing_ok=True)


def test_no_contact_shaped_strings_in_source_tests_or_shared():
    import importlib.util

    spec = importlib.util.spec_from_file_location("precommit_guard", ROOT / "agent" / "tools" / "precommit_guard.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    found = {}
    for p in _files(text_only=True):
        rules = [rule for _line, rule in guard.content_violations(p.read_text(encoding="utf-8", errors="replace"))
                 if rule in ("email-address", "phone-number")]
        if rules:
            found[p.relative_to(ROOT).as_posix()] = len(rules)
    assert found == {}, f"contact-shaped strings (counts only): {found}"


def test_the_contact_tokens_are_the_role_placeholder():
    from agent.src.ui.design import tokens as T

    assert T.TECH_SUPPORT_CONTACTS == ()
    assert "not yet provided" in T.TECH_SUPPORT_CONTACT_PLACEHOLDER
