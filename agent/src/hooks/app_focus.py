"""Foreground application sampling — app_category and app_state (§06, §07).

Two of the twelve features come from here, and both are point-in-time reads
rather than counted events, so Build Spec §07 point 4 requires them to be
SAMPLED on a cadence and reduced across the epoch — plurality for the
category — never read once at an arbitrary moment. A single read would happily
catch a 50ms window switch and label the whole minute with it.

Only the process NAME is ever looked at, and only to map it to one of the five
categories §06 fixes. No window titles, no document names, no URLs — those are
content, and Agent Briefing §4 keeps content off the device's outbound path
entirely. The category is the only thing that survives this module.

THE LOOKUP TABLE IS A JUDGMENT CALL, flagged rather than buried: §06 says the
foreground process name is "mapped via a static lookup table" and fixes the
five category names, but the spec does not enumerate which process belongs to
which category. The mapping below is mine. Anything unrecognised becomes
'other' rather than being guessed at.
"""

import ctypes
from ctypes import wintypes

# Build Spec §06: idle if no input for more than this while the app is
# foreground. Used by features/epoch.py, which owns the input timings.
APP_IDLE_THRESHOLD_S = 5

CATEGORY_BROWSER = "browser"
CATEGORY_IDE = "ide"
CATEGORY_OFFICE = "office"
CATEGORY_COMMS = "comms"
CATEGORY_OTHER = "other"

VALID_CATEGORIES = (
    CATEGORY_BROWSER,
    CATEGORY_IDE,
    CATEGORY_OFFICE,
    CATEGORY_COMMS,
    CATEGORY_OTHER,
)

# Windows executable names, lowercased, without the .exe suffix.
APP_CATEGORY_LOOKUP = {
    # browser
    "chrome": CATEGORY_BROWSER, "msedge": CATEGORY_BROWSER, "firefox": CATEGORY_BROWSER,
    "opera": CATEGORY_BROWSER, "brave": CATEGORY_BROWSER, "vivaldi": CATEGORY_BROWSER,
    "iexplore": CATEGORY_BROWSER, "arc": CATEGORY_BROWSER,
    # ide / editors
    "code": CATEGORY_IDE, "devenv": CATEGORY_IDE, "pycharm64": CATEGORY_IDE,
    "pycharm": CATEGORY_IDE, "idea64": CATEGORY_IDE, "webstorm64": CATEGORY_IDE,
    "clion64": CATEGORY_IDE, "rider64": CATEGORY_IDE, "studio64": CATEGORY_IDE,
    "sublime_text": CATEGORY_IDE, "notepad++": CATEGORY_IDE, "atom": CATEGORY_IDE,
    "eclipse": CATEGORY_IDE, "cursor": CATEGORY_IDE, "windowsterminal": CATEGORY_IDE,
    "powershell": CATEGORY_IDE, "cmd": CATEGORY_IDE, "wt": CATEGORY_IDE,
    # office / documents
    "winword": CATEGORY_OFFICE, "excel": CATEGORY_OFFICE, "powerpnt": CATEGORY_OFFICE,
    "onenote": CATEGORY_OFFICE, "acrobat": CATEGORY_OFFICE, "acrord32": CATEGORY_OFFICE,
    "soffice": CATEGORY_OFFICE, "wps": CATEGORY_OFFICE, "notepad": CATEGORY_OFFICE,
    # communications
    "teams": CATEGORY_COMMS, "ms-teams": CATEGORY_COMMS, "slack": CATEGORY_COMMS,
    "discord": CATEGORY_COMMS, "zoom": CATEGORY_COMMS, "skype": CATEGORY_COMMS,
    "telegram": CATEGORY_COMMS, "whatsapp": CATEGORY_COMMS, "outlook": CATEGORY_COMMS,
    "thunderbird": CATEGORY_COMMS,
}


# Returns the process id of the current foreground window.
# Takes nothing; returns an int pid, or None if there is no foreground window
# (which really happens — during a lock screen, or between window switches).
def get_foreground_pid():
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    return int(pid.value)


# Returns the executable name for a pid, lowercased and without ".exe".
# Takes a pid; returns a string, or None if the process is gone or unreadable.
#
# A process can exit between being named as foreground and being inspected, so
# the "no longer exists" and "access denied" cases are normal operation here,
# not errors worth failing an epoch over.
def get_process_name(pid):
    import psutil

    if pid is None:
        return None
    try:
        name = psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError):
        return None
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name.lower()


# Maps a process name to one of Build Spec §06's five categories.
# Takes a lowercased process name (or None); returns a category string.
# Anything unrecognised — including None — is 'other', never a guess.
def classify_app(process_name):
    if not process_name:
        return CATEGORY_OTHER
    return APP_CATEGORY_LOOKUP.get(process_name, CATEGORY_OTHER)


# Takes one foreground sample.
# Takes nothing; returns a dict with pid, process_name and category.
# Never raises: a failed sample reports pid None and category 'other' so the
# sampling thread cannot die and silently stop feeding the epoch.
def sample_foreground_app():
    pid = get_foreground_pid()
    name = get_process_name(pid)
    return {"pid": pid, "process_name": name, "category": classify_app(name)}
