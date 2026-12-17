"""Identity of this installation of GuardianX (NEW-A5, decisions D8/D9, 2026-10-08).

WHY THIS EXISTS
---------------
Uninstalling GuardianX leaves `~/.guardianx` untouched: nothing in the uninstaller
touches participant data. Its one `[UninstallDelete]` entry (`installer.iss:61-66`)
removes the installation marker inside the program folder and nothing else -- which is
the mechanism this module depends on, not an exception to it: deleting the marker is
exactly what makes a later reinstall a DIFFERENT installation. (Corrected 2026-10-10;
this docstring previously said the installer had no `[UninstallDelete]` at all, which
denied the mechanism it relies on. Found by the VM acceptance correction workstream.)
Leaving the buffer is deliberate and approved (D8) — the buffer holds epochs that were collected under a consent that was
valid at the time, and the study is entitled to them. What was NOT acceptable is the
consequence proved on the VM on 2026-10-08: uninstall, reinstall, and the agent read
`enrollment=dev-stub` straight out of the surviving buffer and went to the tray with
Start Session enabled, having shown the participant no consent at all.

So consent validity is bound to the installation rather than to the data (D8):

    PARTICIPANT DATA PERSISTENCE != CONSENT VALIDITY

Setup writes a fresh identifier into the program directory on every run. The consent
fact recorded at enrollment stores the identifier that was current when the participant
agreed. Uninstall removes the program directory, and the next Setup writes a different
identifier, so a reinstalled GuardianX cannot match a consent given to the installation
before it — and must ask again (`consent_gate`).

Why not have the uninstaller revoke consent instead: an uninstaller can be killed, and
a program directory can simply be deleted by hand. Both leave a revoke step unrun, and
a missed revoke step fails OPEN — it would keep collecting. Deriving the answer from
what is present fails CLOSED without needing the uninstaller to succeed at all, which
is what D9 requires.

The identifier is not a secret and not an identity: it says nothing about the machine or
the participant, only "this is a different installation than the one that consented".
Nothing is sent anywhere; it never leaves this module and `client_state`.
"""

import sys
from pathlib import Path

# Written by Setup into the application directory; see agent/installer/installer.iss,
# which must keep this exact file name. agent/tests/test_installer_script.py reads both.
INSTALL_ID_FILENAME = "install_id.txt"

# A source checkout is a real, stable "installation" for development purposes: the
# agent is run as `python agent/src/main.py` and there is no Setup to write a marker.
# Giving it a constant of its own keeps development usable while guaranteeing that a
# consent given in a source run can never satisfy a frozen install, or the reverse.
SOURCE_RUN_ID = "source-run"

# A marker file should hold a short token. The cap exists so that a corrupt or hostile
# file cannot be read into memory wholesale on the startup path.
_MAX_ID_CHARS = 256


# Returns the directory this installation lives in, or None when not frozen.
# Takes nothing; returns a Path or None.
def install_root():
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


# Returns the identity of this installation, or None if it cannot be established.
# Takes nothing; returns a str or None.
#
# None is not "no installation" — it is "this question has no trustworthy answer",
# and every caller must treat it as a reason to refuse to collect (D9, fail closed).
# It happens when the agent is frozen but the marker is missing, empty or unreadable:
# a build made before this mechanism existed, a program folder copied by hand, or a
# damaged install. In each case the installation GuardianX is running from is not the
# one Setup created, so no consent can honestly be attributed to it.
def read_install_id():
    root = install_root()
    if root is None:
        return SOURCE_RUN_ID
    marker = root / INSTALL_ID_FILENAME
    try:
        with open(marker, "r", encoding="utf-8") as handle:
            raw = handle.read(_MAX_ID_CHARS + 1)
    except Exception:  # noqa: BLE001 - any unreadable marker means "cannot establish"
        return None
    value = raw.strip()
    if not value or len(value) > _MAX_ID_CHARS:
        return None
    return value
