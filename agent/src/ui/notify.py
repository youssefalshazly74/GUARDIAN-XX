"""User-visible messages for a process with no console.

GuardianX is launched from a shortcut, so it runs under `pythonw.exe` with no
console attached. That has one consequence worth stating plainly, because it
turns every error into the same symptom: when there is no console, CPython sets
`sys.stdout` and `sys.stderr` to None, and `print()` to a None stream does not
raise — it silently discards. A startup failure would therefore exit non-zero
having shown the participant nothing at all. They double-click GuardianX,
nothing happens, and there is no way for them to find out why.

So anything the participant must actually see goes through `show_error()` /
`show_info()`, which call the Win32 message box directly. Everything that is
merely diagnostic goes to the log file, which is where a support conversation
during the pilot can ask them to look.

MessageBoxW is called through ctypes rather than through Tk: importing Tk to
report that startup failed can itself fail, and an error reporter that needs
the thing that just broke is not an error reporter.
"""

import sys
import threading
from datetime import datetime
from pathlib import Path

# Absolute, not relative: test_phase6_console_output.py loads this file on its own as a fresh module.
from agent.src import logsafe

_MB_OK = 0x0
_MB_ICONERROR = 0x10
_MB_ICONINFORMATION = 0x40
_MB_SETFOREGROUND = 0x10000
_MB_TOPMOST = 0x40000

LOG_PATH = Path.home() / ".guardianx" / "agent.log"

# Security remediation 2026-10-21 (N10, Policy P12): every record is sanitised (no user name, no full
# folder path, one line), hash-chained, and the file rotates at 1 MB keeping three files (logsafe.py).
# The last hash per log path is cached so a write does not re-read the file; a new process reads it
# from the file's tail once. The lock keeps the chain linear when several threads log at once.
_log_lock = threading.Lock()
_chain_state = {}
# Set by suspend_file_log() after an in-app withdrawal erased the data folder (N1): from then on log() only echoes, so
# no later line can recreate the folder the participant just asked to delete.
_file_log_suspended = {"on": False}


# Stops writing the log file for the rest of this process. Takes nothing; returns nothing.
def suspend_file_log():
    _file_log_suspended["on"] = True


# True when this process has no console, i.e. it was launched from a shortcut
# under pythonw rather than from a terminal. Takes nothing; returns a bool.
# Used to decide whether printing is worth anything, never to decide whether an
# error is worth reporting — it always is.
def is_headless():
    return sys.stdout is None or sys.stderr is None


# print() that can never raise. Takes the text and an optional stream (default: stdout); returns nothing.
#
# A console or redirected handle can refuse text -- a cp1252 stream cannot encode the Arabic characters of an install
# path or Windows user name (FI-07), and a closed pipe raises OSError -- and an echo must not take the agent down
# (Phase 6 smoke launch, 2026-10-15: the packaged exe stopped with a UnicodeEncodeError from a bare print). The log
# FILE is the record; the echo is a convenience. UnicodeError is a ValueError, so (OSError, ValueError) covers both.
def echo(text, stream=None):
    try:
        print(text, file=stream)
    except (OSError, ValueError):
        pass


# Appends one timestamped line to the agent log.
# Takes the message; returns nothing.
#
# Deliberately swallows its own failures: a read-only home directory or a full
# disk must not take the agent down, and there is nowhere to report a logging
# failure to anyway. It never logs anything derived from keystroke content —
# Agent Briefing §4 forbids that leaving the device, and a log file is one
# `Send us your log` away from doing exactly that. Since 2026-10-21 (N10) the record is also
# sanitised, chained and rotated (see _chain_state above); the console echo is sanitised too.
def log(message):
    safe = logsafe.sanitize(message)
    try:
        if _file_log_suspended["on"]:
            raise RuntimeError("file log suspended")
        with _log_lock:
            path = LOG_PATH
            path.parent.mkdir(parents=True, exist_ok=True)
            key = str(path)
            if key not in _chain_state:
                _chain_state[key] = logsafe.last_hash(path)
            stamp = datetime.now().isoformat(timespec="seconds")
            line, new_hash = logsafe.chained_line(_chain_state[key], f"{stamp}  {safe}")
            logsafe.rotate_if_needed(path, len(line.encode("utf-8")) + 1)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
            _chain_state[key] = new_hash
    except Exception:
        pass
    if not is_headless():
        echo(safe)


# Shows a modal error box, and logs the same text.
# Takes the body and an optional title; returns nothing.
def show_error(message, title="GuardianX"):
    log(f"ERROR: {message}")
    _message_box(message, title, _MB_ICONERROR)


# Shows a modal information box, and logs the same text.
# Takes the body and an optional title; returns nothing.
def show_info(message, title="GuardianX"):
    log(message)
    _message_box(message, title, _MB_ICONINFORMATION)


# Calls MessageBoxW. Takes the body, title and icon flags; returns nothing.
# Falls back to stderr on a non-Windows host or if user32 is unavailable, so
# the test suite can import this module on any platform.
def _message_box(message, title, icon):
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None, str(message), str(title), _MB_OK | icon | _MB_SETFOREGROUND | _MB_TOPMOST
        )
    except Exception:
        if sys.stderr is not None:
            echo(f"{title}: {message}", sys.stderr)
