"""Windows HKCU Run registry key management for autostart (Decisions 2, 17).

Stores startup preference in memory during onboarding; only written to HKCU Run
upon final enrollment confirmation on Review screen.
"""

import os
import sys

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "GuardianX"

# Windows' own Startup apps setting (UXD-25, P3-F14; Phase 4 Stage 4.2 carry-forward A, F9). It is
# READ ONLY here: nothing in GuardianX ever writes, deletes or re-enables this value, and nothing
# touches HKLM (SI-14).
STARTUP_APPROVED_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

# Test injection hooks for isolating tests from the real host registry. Both keys are faked
# together: set_registry_override() replaces the Run key AND the StartupApproved key, so a test
# can never read the real StartupApproved value while faking the Run value.
_REG_OVERRIDE = None
_APPROVED_OVERRIDE = None

# What Windows will actually do at the next login, as far as it can be read. Three
# outcomes, not two, because `is_autostart_enabled()` answers False both when autostart
# is off and when the key could not be read at all -- and a checkbox cannot say "I do
# not know". NEW-B6 (found 2026-10-09, fixed 2026-10-10) made that distinction
# load-bearing: after a reinstall
# had removed the Run value, Settings still showed the box ticked from the saved
# preference, so the one screen a participant can check was the one place that could not
# be trusted.
EFFECTIVE_ENABLED = "enabled"
EFFECTIVE_DISABLED = "disabled"
EFFECTIVE_UNKNOWN = "unknown"
# The Run value exists, but Windows' Startup apps setting has turned GuardianX off (UXD-25,
# journeys §2.6 "off in Windows settings"). Never shown or routed as "on", and nothing offers a
# write in this state (SI-14).
EFFECTIVE_DISABLED_IN_WINDOWS = "disabled_in_windows"

# Windows' approval of the Run value, read from StartupApproved\Run (journeys §2.9 "Windows
# approval": enabled / disabled / no record / unreadable).
APPROVAL_ENABLED = "approved"
APPROVAL_DISABLED = "disabled_by_windows"
APPROVAL_NO_RECORD = "no_record"
APPROVAL_UNKNOWN = "unknown"

# How the StartupApproved value's bytes are read. UNVERIFIED until the Phase 7 VM check (UXD-25,
# plan §6): the records define the four approval states but not the byte layout, so only the two
# first-byte values commonly documented for Task Manager's Startup toggle are interpreted (0x02
# enabled, 0x03 disabled). Anything else -- another first byte, an empty value, a value that is
# not binary -- is "can't tell", never "on", so a wrong guess can only withhold, not grant.
_APPROVED_FIRST_BYTE = {0x02: APPROVAL_ENABLED, 0x03: APPROVAL_DISABLED}

# Outcomes of apply_autostart(). A write that returned is not a write that took effect.
APPLIED = "applied"
REFUSED = "refused"
NOT_IN_EFFECT = "not_in_effect"
UNVERIFIED = "unverified"


def set_registry_override(mock_dict, startup_approved=None):
    """Overrides registry access for unit testing.

    `mock_dict` stands in for the Run key; `startup_approved` for StartupApproved\\Run (no record
    when not given). Passing None for `mock_dict` restores BOTH real keys.
    """
    global _REG_OVERRIDE, _APPROVED_OVERRIDE
    _REG_OVERRIDE = mock_dict
    if mock_dict is None:
        _APPROVED_OVERRIDE = None
    else:
        _APPROVED_OVERRIDE = {} if startup_approved is None else startup_approved


def get_default_command():
    """Resolves the executable or pythonw command line for autostart."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    # If running from source, point to pythonw and main.py
    main_script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "main.py"))
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable
    return f'"{pythonw}" "{main_script}"'


# Reads what the Run key actually says right now. Takes nothing; returns
# (effective state, error or None).
#
# The error is handed back rather than logged here so this module keeps no dependency on
# the UI, and so the caller can put the real cause in front of the participant instead of
# a confident wrong answer. An absent key and an absent value are the same thing to a
# participant -- nothing will launch -- so both are DISABLED. Anything else is UNKNOWN.
#
# Since Phase 4 Stage 4.2 (carry-forward A, UXD-25) a present Run value is also checked against
# Windows' own Startup apps setting: disabled there -> EFFECTIVE_DISABLED_IN_WINDOWS; no record or
# approved -> ENABLED; unreadable or uninterpretable -> UNKNOWN. Both reads are read-only.
def read_effective_autostart():
    state, error = _read_run_value()
    if state != EFFECTIVE_ENABLED:
        # No Run value means nothing launches, whatever StartupApproved says; an unreadable one
        # is already "can't tell".
        return state, error
    approval, approval_error = read_startup_approval()
    if approval in (APPROVAL_ENABLED, APPROVAL_NO_RECORD):
        return EFFECTIVE_ENABLED, None
    if approval == APPROVAL_DISABLED:
        return EFFECTIVE_DISABLED_IN_WINDOWS, None
    return EFFECTIVE_UNKNOWN, approval_error


def _approval_from_value(value):
    if isinstance(value, (bytes, bytearray)) and len(value) > 0:
        return _APPROVED_FIRST_BYTE.get(value[0], APPROVAL_UNKNOWN)
    return APPROVAL_UNKNOWN


# Reads Windows' approval of the GuardianX Run value from StartupApproved\Run, read-only (KEY_READ).
# Takes nothing; returns (approval, error or None). An absent key or value is "no record": Windows
# has never been asked to disable it, so the Run value runs.
def read_startup_approval():
    if _APPROVED_OVERRIDE is not None:
        try:
            if APP_NAME not in _APPROVED_OVERRIDE:
                return APPROVAL_NO_RECORD, None
            value = _APPROVED_OVERRIDE[APP_NAME]
        except Exception as exc:  # noqa: BLE001 - returned to the caller, never swallowed
            return APPROVAL_UNKNOWN, exc
        approval = _approval_from_value(value)
        return approval, (None if approval != APPROVAL_UNKNOWN else ValueError("uninterpretable value"))

    if sys.platform != "win32":  # never platform.system() (OI-21)
        return APPROVAL_NO_RECORD, None

    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
    except FileNotFoundError:
        return APPROVAL_NO_RECORD, None
    except Exception as exc:  # noqa: BLE001 - returned to the caller, never swallowed
        return APPROVAL_UNKNOWN, exc
    approval = _approval_from_value(value)
    return approval, (None if approval != APPROVAL_UNKNOWN else ValueError("uninterpretable value"))


def _read_run_value():
    if _REG_OVERRIDE is not None:
        try:
            if APP_NAME in _REG_OVERRIDE:
                return EFFECTIVE_ENABLED, None
            return EFFECTIVE_DISABLED, None
        except Exception as exc:  # noqa: BLE001 - returned to the caller, never swallowed
            # A test double standing in for a key that cannot be opened at all.
            return EFFECTIVE_UNKNOWN, exc

    if sys.platform != "win32":  # never platform.system(): it can shell out to `cmd /c ver` (OI-21)
        # There is no Run key to honour, so nothing will launch. This is a fact about
        # the platform, not a failure to read it.
        return EFFECTIVE_DISABLED, None

    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
        return (EFFECTIVE_ENABLED if val else EFFECTIVE_DISABLED), None
    except FileNotFoundError:
        return EFFECTIVE_DISABLED, None
    except Exception as exc:  # noqa: BLE001 - returned to the caller, never swallowed
        return EFFECTIVE_UNKNOWN, exc


# The effective state alone, for callers that only display it.
# Takes nothing; returns one of EFFECTIVE_ENABLED / EFFECTIVE_DISABLED /
# EFFECTIVE_DISABLED_IN_WINDOWS / EFFECTIVE_UNKNOWN.
def effective_autostart_state():
    state, _ = read_effective_autostart()
    return state


def is_autostart_enabled():
    """Checks whether the GuardianX entry exists under HKCU Run.

    Unchanged in meaning: an unreadable key is not an enabled one. Code that has to tell
    "off" apart from "unknown" -- anything that SHOWS the state to a participant -- uses
    read_effective_autostart() instead of this.
    """
    return effective_autostart_state() == EFFECTIVE_ENABLED


def set_autostart(enable, command=None):
    """Sets or deletes the GuardianX entry in HKCU Run."""
    if _REG_OVERRIDE is not None:
        if enable:
            _REG_OVERRIDE[APP_NAME] = command or get_default_command()
        else:
            _REG_OVERRIDE.pop(APP_NAME, None)
        return

    if sys.platform != "win32":  # never platform.system(): it can shell out to `cmd /c ver` (OI-21)
        return

    import winreg

    if enable:
        cmd = command or get_default_command()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
    else:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
# Writes the startup preference and then reads back what is actually in effect.
# Takes the wanted state; returns (outcome, effective state, error or None).
#
# The read-back is the point. `set_autostart()` can return without having changed
# anything: it is a deliberate no-op off Windows, and a policy-managed or redirected Run
# key can accept a write that does not survive. Reporting "saved" in either case is the
# NEW-B6 defect appearing somewhere new -- a participant told their choice was applied
# when GuardianX will not launch at the next login -- so the three ways this can go
# wrong are kept distinct and all of them are reported:
#
#   REFUSED        the write itself raised; nothing changed
#   NOT_IN_EFFECT  the write returned, and the key still disagrees
#   UNVERIFIED     the write returned, and the key cannot be read to check
def apply_autostart(enable):
    try:
        set_autostart(enable)
    except Exception as exc:  # noqa: BLE001 - returned to the caller, never swallowed
        state, _ = read_effective_autostart()
        return REFUSED, state, exc

    state, read_error = read_effective_autostart()
    if state == EFFECTIVE_UNKNOWN:
        return UNVERIFIED, state, read_error
    if state != (EFFECTIVE_ENABLED if enable else EFFECTIVE_DISABLED):
        return NOT_IN_EFFECT, state, None
    return APPLIED, state, None
