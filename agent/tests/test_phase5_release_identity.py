"""Phase 5 closure / Phase 6 preparation (PD-3): the release-candidate identity is `0.3.0-rc.1` and cannot be mistaken
for the stale 0.2.0 artifacts.

Requirement (the user's PD-3 decision, 2026-10-15; `.claude/phase3/UX_DECISIONS_AND_GAPS.md` r6.14), derived by hand:
- The first release candidate is named `0.3.0-rc.1` wherever a name or text version is carried.
- Windows file/product versions are four 16-bit numbers and cannot hold `-rc.1`. The mapping is documented in
  `installer.iss`: `0.3.0-rc.N` -> `0.3.0.N` (N = 1..999) and the final `0.3.0` -> `0.3.0.1000`, so the final release
  sorts ABOVE every candidate, as SemVer requires of a pre-release.
- Nothing is built from or written into `dist/` or `VM_FILES/` (stale 0.2.0 artifacts live there; bootstrap §3.5): the
  candidate has its own `release/0.3.0-rc.1/` folder.
- The identity is configuration only here. No artifact exists; this test file asserts nothing about a build.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ISS = (ROOT / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8")
# Directive lines only: comments (`;` and `//`) may name the stale version and folders to say why they are avoided.
ISS_CODE = chr(10).join(l for l in ISS.splitlines() if not l.lstrip().startswith((";", "//")))
SPEC = (ROOT / "agent" / "installer" / "guardianx.spec").read_text(encoding="utf-8")
VERSION_FILE = ROOT / "agent" / "installer" / "version_info.txt"

# 2026-10-18: the candidate was 0.3.0-rc.2 (rc.1 + the OB-10 development-marker fix). 2026-10-19: it is 0.3.0-rc.3 (the approved
# UI, the scroll correction, the readable database). The mapping tests below are unchanged; only the candidate identity
# moved. rc.1 and rc.2 artifacts stay under release/0.3.0-rc.1/ and release/0.3.0-rc.2/.
# 2026-10-22: the candidate is 0.3.0-rc.4 (security remediation; internal development build, release/0.3.0-rc.4.build1/).
# 2026-10-23: it is 0.3.0-rc.5 (rc.4 + the owner-directed restoration of the password conditions and the recovery questions;
# internal development build). rc.4 builds 1-3 stay under release/0.3.0-rc.4.build1/ ... build3/.
TEXT_VERSION = "0.3.0-rc.5"
NUMERIC = (0, 3, 0, 5)


def _define(name):
    m = re.search(rf'^#define {name} "([^"]*)"', ISS, re.M)
    assert m, name
    return m.group(1)


def _numeric_for(text_version):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?", text_version)
    assert m, text_version
    major, minor, patch, rc = m.groups()
    return (int(major), int(minor), int(patch), int(rc) if rc is not None else 1000)


def test_p5_the_installer_declares_the_candidate_text_version():
    assert _define("MyAppVersion") == TEXT_VERSION


def test_p5_the_installer_numeric_version_is_the_documented_mapping_of_the_text_version():
    assert _define("MyAppNumericVersion") == ".".join(map(str, NUMERIC))
    assert _numeric_for(TEXT_VERSION) == NUMERIC


def test_p5_the_final_release_sorts_above_every_candidate():
    assert _numeric_for("0.3.0") > _numeric_for("0.3.0-rc.999") > _numeric_for("0.3.0-rc.5") > _numeric_for("0.3.0-rc.4") > _numeric_for("0.3.0-rc.3") > _numeric_for("0.3.0-rc.2") > _numeric_for("0.3.0-rc.1")
    assert _numeric_for("0.3.0-rc.1") > _numeric_for("0.2.0")


def test_p5_the_installer_writes_the_version_resource_in_both_forms():
    for directive, value in (("VersionInfoVersion", "{#MyAppNumericVersion}"),
                             ("VersionInfoProductVersion", "{#MyAppNumericVersion}"),
                             ("VersionInfoTextVersion", "{#MyAppVersion}"),
                             ("VersionInfoProductTextVersion", "{#MyAppVersion}")):
        assert re.search(rf"^{directive}={re.escape(value)}$", ISS, re.M), directive


def test_p5_the_installer_file_name_carries_the_candidate_identity_not_the_stale_one():
    assert re.search(r"^OutputBaseFilename=GuardianX_Setup_v\{#MyAppVersion\}$", ISS, re.M)
    assert "0.2.0" not in ISS_CODE


def test_p5_nothing_is_written_to_or_read_from_the_stale_dist_or_vm_files_folders():
    assert "dist" not in ISS_CODE.lower()
    assert "VM_FILES" not in ISS_CODE
    assert re.search(r'^#define ReleaseDir "\.\.\\\.\.\\release\\" \+ MyAppVersion$', ISS, re.M)
    assert re.search(r"^OutputDir=\{#ReleaseDir\}\\installer$", ISS, re.M)
    assert re.search(r'^Source: "\{#ReleaseDir\}\\app\\GuardianX\\\*"', ISS, re.M)


def test_p5_the_release_folder_can_be_overridden_from_the_command_line_but_defaults_to_the_version_folder():
    """2026-10-20: rc.3 build 4 is built with ISCC /DReleaseDir=... so that build 3's folder is not touched; with no
    override the folder is still release\\<version>, exactly as for rc.1 - rc.3 build 3."""
    assert re.search(r'^#ifndef ReleaseDir\n#define ReleaseDir "\.\.\\\.\.\\release\\" \+ MyAppVersion\n#endif$', ISS, re.M)


def test_p5_the_executable_carries_the_same_version_resource():
    assert "version=str(SPEC_DIR / \"version_info.txt\")" in SPEC
    text = VERSION_FILE.read_text(encoding="utf-8")
    assert f"filevers={NUMERIC}" in text and f"prodvers={NUMERIC}" in text
    assert text.count(f"u'{TEXT_VERSION}'") >= 2                                   # FileVersion and ProductVersion
    assert "0.2.0" not in text


def test_p5_the_version_resource_does_not_present_the_candidate_as_ready_for_participants():
    text = VERSION_FILE.read_text(encoding="utf-8").lower()
    assert "internal" in text and "not for participants" in text


def test_p5_the_installer_file_itself_says_it_is_not_for_participants_and_refuses_a_machine_it_cannot_run_on():
    # rc.3: the status must not live only in the executable (the installer is what gets copied around).
    m = re.search(r"^VersionInfoDescription=(.*)$", ISS, re.M)
    assert m and "not for participants" in m.group(1)
    assert len(m.group(1)) <= 60, "Inno Setup keeps 60 characters of the description and cuts the rest"
    assert re.search(r"^ArchitecturesAllowed=x64compatible$", ISS, re.M)


def test_p5_the_spec_still_refuses_to_bundle_secrets():
    assert 'FORBIDDEN_IN_BUNDLE = (".env", ".env.example", ".git", "__pycache__")' in SPEC


# ------------------------------------------------------- packaging input: the unreachable legacy wizard (Phase 6 check)
# `agent/src/ui/onboarding/*` is the retired Phase 2 wizard (STAGE_LOG 4.4: "RETAINED, unreachable"). Its `review.py` and
# `reconsent.py` are the only HKCU Run writers outside `enrollment_controller`, and its screens carry the old step order.
# PyInstaller follows function-level imports, so main.py's two lazy forwarders would pull all of it into the candidate.
# Policy (r6.14): the source stays (seven test files import it); the PACKAGE leaves it out, and only those two
# forwarders may name it, so excluding it cannot break the product path.

import ast

LEGACY = "agent.src.ui.onboarding"


def test_p5_the_spec_leaves_the_legacy_wizard_out_of_the_bundle():
    m = re.search(r"excludes=\[(.*?)\]", SPEC, re.S)
    assert m and f'"{LEGACY}"' in m.group(1)


def _importers_of_the_legacy_wizard():
    found = set()
    for path in sorted((ROOT / "agent" / "src").rglob("*.py")):
        rel = path.relative_to(ROOT / "agent" / "src")
        if rel.parts[:2] == ("ui", "onboarding"):
            continue                                                    # the wizard's own modules
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:                                          # a relative import: resolve it to a module name
                    package = ["agent", "src", *rel.parts[:-1]]
                    package = package[:len(package) - (node.level - 1)]
                    base = ".".join(package + ([node.module] if node.module else []))
                names = [base] + [f"{base}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                names = []
            if any(n.startswith(LEGACY) for n in names):
                enclosing = node
                while enclosing in parent and not isinstance(enclosing, ast.FunctionDef):
                    enclosing = parent[enclosing]
                found.add((str(rel), enclosing.name if isinstance(enclosing, ast.FunctionDef) else "<module>"))
    return sorted(found)


def test_p5_only_the_two_unreachable_forwarders_in_main_name_the_legacy_wizard():
    assert _importers_of_the_legacy_wizard() == [("main.py", "run_onboarding"), ("main.py", "run_reconsent")]


def test_p5_the_two_forwarders_are_called_only_from_the_unreachable_cli_functions():
    tree = ast.parse((ROOT / "agent" / "src" / "main.py").read_text(encoding="utf-8"))
    callers = set()
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in ("run_onboarding", "run_reconsent"):
                callers.add((fn.name, node.func.id))
    assert callers == {("run_onboarding_cli", "run_onboarding"), ("run_reconsent_cli", "run_reconsent")}
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "run"]:
        called = {n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not called & {"run_onboarding_cli", "run_reconsent_cli", "run_onboarding", "run_reconsent"}


# -------------------------------------------- stray control bytes (a heredoc accident wrote BEL, CR and BACKSPACE bytes twice)

def test_p5_no_stray_control_bytes_in_the_files_this_phase_wrote():
    """Tab and line feed only. Ctrl-character fixtures that are deliberate live in older files and are not scanned."""
    files = sorted((ROOT / "agent" / "tests").glob("test_phase5_*.py")) + sorted((ROOT / "agent" / "src" / "app").glob("*.py")) + [
        ROOT / "agent" / "installer" / "installer.iss", ROOT / "agent" / "installer" / "guardianx.spec", VERSION_FILE,
        ROOT / "agent" / "src" / "enrollment_controller.py", ROOT / "agent" / "src" / "agreement_draft.py"]
    allowed = {9, 10}
    bad = [(f.name, sorted(set(b for b in f.read_bytes() if b < 32 and b not in allowed))) for f in files]
    assert [x for x in bad if x[1]] == []
