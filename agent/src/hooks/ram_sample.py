"""ram_pct sampling — foreground app memory, never our own (§06, §07).

Build Spec §06 defines ram_pct as the foreground app's working set as a
percentage of system RAM, with the collector's own process ALWAYS excluded
from its own measurement. Agent Briefing §4 lists that exclusion as a
non-negotiable, and the Directive's Phase 1 gate requires it be proven by an
assertion rather than by reading the code and agreeing with it.

Two reasons the exclusion matters more than it sounds:

  * Measuring ourselves would be circular. The agent's own memory footprint is
    an artefact of the measuring apparatus, not behaviour of the participant,
    and it would appear in the training set as if it were the latter.
  * The agent can legitimately be the foreground window — its tray menu, and
    in Phase 2 its onboarding screens. That is not a rare edge case, it is a
    normal thing a participant does.

A percentage, never raw megabytes: Agent Briefing §4 requires RAM be
normalised so two laptops with different amounts of memory produce comparable
numbers. Raw MB from a 8GB machine and a 32GB machine mean different things.

The value is nullable by design. When the foreground app is us, or cannot be
read, this returns None — which §02 permits for this column — rather than 0.0.
Zero would be a measurement claiming the app used no memory; None correctly
says no measurement was taken, and SQL AVG() skips it instead of dragging the
session average toward zero.
"""

import os


# Returns the set of process ids belonging to this agent.
# Takes nothing; returns a set of ints: our own pid plus every descendant.
#
# Descendants are included because a helper we spawned is still us. The set is
# rebuilt on each call rather than cached, since children come and go.
def get_own_pids():
    import psutil

    own = {os.getpid()}
    try:
        for child in psutil.Process(os.getpid()).children(recursive=True):
            own.add(child.pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        # A child exiting mid-enumeration is normal operation, not an error to
        # fix. Narrow on purpose: a broad `except Exception` here would be the
        # banned bare-except wearing a comment, and would hide a real psutil
        # failure behind "we still returned our own pid".
        pass
    return own


# Returns total physical system RAM in bytes.
# Takes nothing; returns an int.
def get_total_system_ram_bytes():
    import psutil

    return int(psutil.virtual_memory().total)


# Samples the foreground application's memory as a percentage of system RAM.
# Takes the foreground pid and optionally a set of pids to treat as our own
# (defaulting to this agent's); returns a float percentage, or None when no
# measurement should be recorded.
#
# Returns None when: there is no foreground window, the foreground process is
# this agent or one of its children, or the process cannot be read. None means
# "not measured" and is written to a nullable column as NULL — deliberately not
# 0.0, which would be a false measurement.
#
# The value is NOT clamped to §06's 0-100 bound. A figure outside it would mean
# something is genuinely wrong with the reading, and the server's CHECK
# constraint should reject it visibly rather than have it quietly trimmed into
# range here.
def sample_foreground_ram_pct(foreground_pid, own_pids=None):
    import psutil

    if foreground_pid is None:
        return None

    if own_pids is None:
        own_pids = get_own_pids()
    if foreground_pid in own_pids:
        return None

    try:
        working_set_bytes = psutil.Process(foreground_pid).memory_info().rss
    except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError):
        return None

    total_bytes = get_total_system_ram_bytes()
    if total_bytes <= 0:
        return None

    return working_set_bytes / total_bytes * 100.0


# Takes one combined foreground sample: app identity plus its memory.
# Takes optionally a set of our own pids; returns a dict with pid,
# process_name, category and ram_pct.
#
# Combined into one call so the pid used for the memory reading is guaranteed
# to be the same pid that was classified — sampling them separately would let
# the foreground window change in between and attribute one app's memory to
# another app's category.
def sample_foreground(own_pids=None):
    from .app_focus import sample_foreground_app

    sample = sample_foreground_app()
    sample["ram_pct"] = sample_foreground_ram_pct(sample["pid"], own_pids)
    return sample
