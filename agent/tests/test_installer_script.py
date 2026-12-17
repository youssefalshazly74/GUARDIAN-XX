"""OI-19 / OI-20 — installer.iss must not write the Run value, must remove it on
uninstall, and must refuse to install over or uninstall a running agent.

OI-19: the [Registry] entry `ValueType: string; ValueData: ""; Flags: dontcreatekey
uninsdeletevalue` wrote `GuardianX = ""` into HKCU Run on EVERY install. Inno Setup's
own help (ISetup.chm, [Registry] section): dontcreatekey only suppresses creating a
key "if the key did not already exist"; HKCU Run always exists. VM run 1 found the
empty value; a reinstall would therefore silently overwrite a participant's autostart
command. The comment above that entry claimed the opposite.

OI-20: the uninstaller exited 0 while seven agents kept running (and, had a session
been active, collecting). Inno Setup's AppMutex makes Setup and Uninstall check for a
named mutex at startup; the agent creates exactly that mutex (platform.single_instance).

These are static checks of the script. They prove the script says the right thing;
the behaviour itself is verified by a clean-VM install/uninstall (FIX_VERIFICATION_LOG).
"""

import ast
import re
from pathlib import Path

ISS = Path(__file__).resolve().parents[1] / "installer" / "installer.iss"
SINGLE_INSTANCE = Path(__file__).resolve().parents[1] / "src" / "platform" / "single_instance.py"


def _shipped_agent_mutex_name():
    # Read from the source text, not the imported module: conftest gives every
    # test its own lock names so tests never take the real lock, and this test
    # must compare the installer against what actually ships.
    tree = ast.parse(SINGLE_INSTANCE.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "AGENT_MUTEX_NAME" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("AGENT_MUTEX_NAME not found in single_instance.py")


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _strip_pascal_comments(text):
    # [Code] is Pascal Script: { ... } and (* ... *) blocks and // line comments.
    # Phase C showed that a delete line commented out with // still satisfied
    # these tests, because only ';' comments were being stripped.
    #
    # String literals are left alone (2026-10-08). Stripping `{...}` blindly also
    # removed Inno constants inside quoted strings -- ExpandConstant('{tmp}'),
    # ExpandConstant('{app}\...') -- so a test asserting what Setup writes was reading
    # text with the interesting part deleted. Pascal has no escape inside a single
    # quoted string other than a doubled quote, which this handles by simply toggling.
    out = []
    i = 0
    in_string = False
    length = len(text)
    while i < length:
        char = text[i]
        if in_string:
            out.append(char)
            if char == "'":
                in_string = False
            i += 1
            continue
        if char == "'":
            in_string = True
            out.append(char)
            i += 1
            continue
        if char == "{":
            end = text.find("}", i)
            i = length if end == -1 else end + 1
            continue
        if text.startswith("(*", i):
            end = text.find("*)", i + 2)
            i = length if end == -1 else end + 2
            continue
        if text.startswith("//", i):
            end = text.find("\n", i)
            i = length if end == -1 else end
            continue
        out.append(char)
        i += 1
    return "".join(out)


# installer.iss names the marker through a #define; resolve it the way ISCC does so a
# test can match the literal file name wherever it is used.
def _resolved_script():
    text = ISS.read_text(encoding="utf-8")
    for name, value in re.findall(r'#define\s+(\w+)\s+"([^"]*)"', text):
        text = text.replace("{#" + name + "}", value)
    return text


def _sections(text):
    # Returns {section_name_lower: [non-comment, non-blank lines]}.
    sections, current = {}, None
    head, sep, code = text.partition("\n[Code]")
    if sep:
        text = head + sep + _strip_pascal_comments(code)
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        header = re.fullmatch(r"\[(\w+)\]", line)
        if header:
            current = header.group(1).lower()
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def _script():
    return ISS.read_text(encoding="utf-8")


def test_setup_never_writes_the_run_value():
    sections = _sections(_script())
    offending = [
        line for line in sections.get("registry", [])
        if "currentversion\\run" in line.lower() and "guardianx" in line.lower()
        and not re.search(r"ValueType:\s*none\b", line, re.IGNORECASE)
    ]
    assert offending == [], (
        "a [Registry] entry would write HKCU Run\\GuardianX at install time and "
        f"overwrite the participant's own startup choice (OI-19): {offending}"
    )


def test_uninstall_removes_the_run_value_explicitly():
    code = "\n".join(_sections(_script()).get("code", []))
    assert re.search(r"procedure\s+CurUninstallStepChanged\s*\(", code), "no uninstall hook"
    assert re.search(r"CurUninstallStep\s*=\s*usUninstall", code)
    call = re.search(r"RegDeleteValue\s*\(\s*HKEY_CURRENT_USER\s*,\s*'([^']+)'\s*,\s*'([^']+)'\s*\)", code)
    assert call, "uninstall does not delete the Run value"
    assert call.group(1) == RUN_KEY and call.group(2) == "GuardianX"


def test_setup_and_uninstall_check_the_agents_own_mutex():
    setup = _sections(_script()).get("setup", [])
    values = [
        line.split("=", 1)[1].strip() for line in setup
        if line.lower().startswith("appmutex=")
    ]
    assert values, "no AppMutex: Setup and Uninstall cannot see a running agent (OI-20)"
    names = [n.strip() for n in values[0].split(",")]
    shipped = _shipped_agent_mutex_name()
    assert shipped in names, (
        f"AppMutex {names} does not name the agent's mutex {shipped!r}; "
        "the two must be identical"
    )


def test_the_agent_mutex_name_is_the_one_the_installer_was_written_for():
    # Guards the other direction: renaming the constant without the installer
    # (or vice versa) must fail here, not silently in the field.
    assert _shipped_agent_mutex_name() == "GuardianX_Agent"


# ---------------------------------------------------------------------------------
# NEW-A5 / decisions D8, D9 — Setup must give every installation its own identity.
#
# Uninstall deliberately leaves ~\.guardianx alone (D8): it holds epochs collected
# under a consent that was valid at the time. The consequence proved on the VM on
# 2026-10-08 was that `enrollment=dev-stub` survived in that buffer, so a reinstalled
# agent went straight to the tray and offered Start Session having shown no consent.
# Consent is therefore bound to the installation: Setup writes a fresh marker, the
# agent stores the value current when the participant agreed, and the two are compared
# at startup (agent/src/consent_gate.py, agent/src/platform/install_id.py).
#
# Static checks, like the ones above. The behaviour itself needs a clean-VM
# install -> consent -> uninstall -> reinstall run (FIX_VERIFICATION_LOG).
# ---------------------------------------------------------------------------------

INSTALL_ID_MODULE = (
    Path(__file__).resolve().parents[1] / "src" / "platform" / "install_id.py"
)


def _shipped_install_id_filename():
    # From the source text, for the same reason as the mutex name above: this must
    # compare the installer against what actually ships.
    tree = ast.parse(INSTALL_ID_MODULE.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "INSTALL_ID_FILENAME" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("INSTALL_ID_FILENAME not found in platform/install_id.py")


def _declared_install_id_file():
    define = re.search(r'#define\s+InstallIdFile\s+"([^"]+)"', ISS.read_text(encoding="utf-8"))
    assert define, "installer.iss does not define InstallIdFile"
    return define.group(1)


def test_the_marker_file_name_is_the_same_on_both_sides():
    shipped = _shipped_install_id_filename()
    assert _declared_install_id_file() == shipped, (
        "installer.iss and platform/install_id.py disagree about the marker file name; "
        "Setup would write one path and the agent would look at another, which fails "
        "closed and makes every install ask for consent again"
    )
    assert shipped, "the marker file name is empty"


def test_setup_writes_a_fresh_installation_marker():
    code = "\n".join(_sections(_script()).get("code", []))
    assert re.search(r"procedure\s+CurStepChanged\s*\(", code), (
        "Setup has no post-install hook, so no installation marker is ever written and "
        "the agent cannot tell one installation from another (NEW-A5)"
    )
    assert re.search(r"CurStep\s*=\s*ssPostInstall", code), (
        "the marker is not written at ssPostInstall, so it may not exist by the time "
        "[Run] starts the agent"
    )
    assert re.search(r"SaveStringToFile\s*\(", code), "nothing writes the marker"
    # False = overwrite. Appending would keep the previous installation's value in the
    # file, and the agent reads the whole file -- so a reinstall would still look like
    # the installation that consented.
    save = re.search(r"SaveStringToFile\s*\([^;]*?\)\s*(?:then|do|;|\))", code, re.DOTALL)
    assert save and re.search(r",\s*False\s*\)", save.group(0)), (
        f"the marker is not written with Append=False: {save.group(0) if save else None!r}"
    )


def test_the_marker_value_differs_between_two_runs_of_setup():
    code = "\n".join(_sections(_script()).get("code", []))
    marker = re.search(r"MarkerValue\s*:=(.+?);", code, re.DOTALL)
    assert marker, "the marker value is not computed anywhere"
    expression = marker.group(1)
    # A constant would make every installation look like the same one, which is the
    # whole defect. The value must vary per Setup run: the timestamp alone repeats
    # within a second, so {tmp} -- the per-run temporary folder Inno creates -- is
    # what distinguishes two installs made in the same second.
    assert "GetDateTimeString" in expression, f"no time component: {expression!r}"
    assert "{tmp}" in expression, (
        f"nothing distinguishes two installs within the same second: {expression!r}"
    )
    assert not re.fullmatch(r"\s*'[^']*'\s*", expression), (
        f"the marker value is a constant: {expression!r}"
    )


def test_uninstall_removes_the_marker():
    sections = _sections(_resolved_script())
    deletes = [
        line for line in sections.get("uninstalldelete", [])
        if _declared_install_id_file() in line
    ]
    assert deletes, (
        "uninstall does not delete the installation marker. It is written by [Code] "
        "rather than [Files], so Inno does not know about it: the file would survive, "
        "{app} could not be removed, and a reinstall could inherit the old identity"
    )
    assert any(re.search(r"Type:\s*files", line, re.IGNORECASE) for line in deletes)


def test_setup_still_does_not_touch_the_participants_data_directory():
    # D8: ~\.guardianx and its unsent epochs are PRESERVED by Setup. Consent is revoked by the
    # installation identity changing, never by deleting the participant's data -- which
    # on a developer machine also holds the accepted Phase 0/1 gate artifacts.
    #
    # Amended 2026-10-21 (security remediation, finding N1; Policy P05 "Uninstalling the agent SHALL offer to
    # delete the participant's data"): the ONE place allowed to reach the data folder is the uninstaller's
    # OfferDataDeletion procedure, which deletes only after an explicit Yes (default No) or /DELETEDATA=yes
    # (test_n1_uninstall_offer.py). Every declarative section and every other [Code] procedure -- Setup's own
    # install path included -- must still never refer to it.
    sections = _sections(_resolved_script())
    code = "\n".join(sections.get("code", []))
    offer_start = code.index("procedure OfferDataDeletion")
    offer_end = code.index("\nend;", offer_start) + len("\nend;")
    outside_offer = (code[:offer_start] + code[offer_end:]).splitlines()
    for name in ("uninstalldelete", "files", "dirs", "code", "run", "uninstallrun"):
        lines = outside_offer if name == "code" else sections.get(name, [])
        for line in lines:
            lowered = line.lower()
            if name == "code" and lowered.lstrip().startswith("//"):
                continue                                        # comments describing the rule
            if name == "code" and "gx_data_folder = '.guardianx';" in lowered:
                continue                                        # the constant the offer uses
            assert ".guardianx" not in lowered, (
                f"[{name}] refers to the participant's data directory: {line!r}"
            )
            assert "{userprofile}" not in lowered and "getenv('userprofile')" not in lowered, (
                f"[{name}] reaches into the user profile: {line!r}"
            )
