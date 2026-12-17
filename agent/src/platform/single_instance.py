"""Per-user single-instance guard (Phase 2 recovery: OI-02, NEW-A1, OI-13).

WHY THIS EXISTS
---------------
The 2026-10-08 VM runs found 4 (clean rerun) and 19 (run 1) GuardianX agents
alive at once on one participant's buffer. Every launch of an enrolled install
started another agent with its own tray icon, and every agent adopts the newest
active local session when it starts — so a Resume in the second one would run a
second set of input hooks on the same session and record every keystroke twice,
on rows nothing flags. For a dataset that is trained on once, that is not a UX
problem. The guard is the fix: one agent per user session, enforced by the kernel.

HOW
---
A named Win32 mutex in the session-local namespace (`Local\\<name>`). The agent
creates it first thing and holds the handle for the life of the process; the
kernel releases it when the process ends, however it ends, so a crash or a kill
can never leave a stale lock behind (pinned by a test that terminates a holder).
A file lock would not have that property.

The installer declares the same name as Inno Setup's `AppMutex`, so Setup and the
uninstaller can see that GuardianX is running (OI-20). The two names must stay
identical; a test reads installer.iss to make sure they do.

Failure to create the mutex is raised, never swallowed: the caller decides what
"cannot tell whether I am the only copy" means for it.
"""

import ctypes
import sys

# Session-local; Inno Setup's AppMutex resolves an unprefixed name to the same
# object for a per-user install. Keep in sync with agent/installer/installer.iss.
AGENT_MUTEX_NAME = "GuardianX_Agent"
SETTINGS_MUTEX_NAME = "GuardianX_Settings_Instance"
# One onboarding wizard at a time, even when one is started by hand with
# --onboarding while another is open (Phase C, 2026-10-08).
ONBOARDING_MUTEX_NAME = "GuardianX_Onboarding_Instance"

_ERROR_ALREADY_EXISTS = 183

# Handles this process holds on purpose. Kept referenced so they are never
# closed by accident; the kernel releases them at process exit.
_held = []

if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    _kernel32.CreateMutexW.restype = ctypes.c_void_p
    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.CloseHandle.restype = ctypes.c_bool


# Takes the named lock for this user session.
# Takes the mutex name (without the Local\ prefix); returns the handle if this
# process now holds it, or None if another process already does.
# Raises OSError if the mutex cannot be created at all.
#
# use_last_error=True plus ctypes.get_last_error() is what makes the
# ERROR_ALREADY_EXISTS check reliable: windll.kernel32.GetLastError() can read a
# value clobbered by the interpreter between the two calls.
def acquire(name):
    if sys.platform != "win32":
        return object()
    handle = _kernel32.CreateMutexW(None, False, "Local\\" + name)
    error = ctypes.get_last_error()
    if not handle:
        raise OSError(error, f"CreateMutexW failed for Local\\{name}")
    if error == _ERROR_ALREADY_EXISTS:
        _kernel32.CloseHandle(handle)
        return None
    _held.append(handle)
    return handle


# Releases a handle returned by acquire(). Takes the handle; returns nothing.
# Only tests need this: the agent holds its lock until it exits.
def release(handle):
    if sys.platform != "win32" or handle is None:
        return
    if handle in _held:
        _held.remove(handle)
    _kernel32.CloseHandle(handle)
