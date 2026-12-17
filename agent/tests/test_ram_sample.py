"""Tests for ram_pct sampling and the agent's self-exclusion (§06, §07).

The Directive's Phase 1 gate names this specifically: "Confirm — with a test,
not a read-through — that the ram_pct feature calculation explicitly excludes
the agent's own process by name/PID", and its shortcut trap says not to assume
the logic works because it was written correctly-looking.

Agent Briefing §4 lists the exclusion as a non-negotiable. It matters because
the agent's own memory footprint is an artefact of the measuring apparatus, and
because the agent legitimately IS the foreground window sometimes — its tray
menu now, its onboarding screens in Phase 2.
"""

import os

import psutil
import pytest

from agent.src.hooks.ram_sample import (
    get_own_pids,
    get_total_system_ram_bytes,
    sample_foreground,
    sample_foreground_ram_pct,
)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows-only process behaviour")


# Returns a pid that is definitely not ours. Takes nothing; returns an int.
def some_other_pid():
    own = get_own_pids()
    for process in psutil.process_iter(["pid"]):
        pid = process.info["pid"]
        if pid not in own and pid > 4:
            try:
                psutil.Process(pid).memory_info()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            return pid
    pytest.skip("no readable foreign process available")


# --- the exclusion, asserted rather than inspected --------------------------


def test_our_own_pid_is_in_the_own_pids_set():
    assert os.getpid() in get_own_pids()


def test_sampling_our_own_process_returns_none():
    # The core assertion of the Phase 1 gate.
    assert sample_foreground_ram_pct(os.getpid()) is None


def test_sampling_our_own_process_returns_none_even_when_named_explicitly():
    own = get_own_pids()
    assert sample_foreground_ram_pct(os.getpid(), own_pids=own) is None


def test_a_child_process_is_also_excluded():
    # A helper we spawned is still us. Excluding only os.getpid() would let a
    # child's memory be reported as if it were a participant's application.
    import subprocess
    import sys
    import time

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        time.sleep(0.4)
        own = get_own_pids()
        assert child.pid in own, "children must be part of our own pid set"
        assert sample_foreground_ram_pct(child.pid, own_pids=own) is None
    finally:
        child.kill()
        child.wait(timeout=5)


def test_a_foreign_process_does_produce_a_reading():
    # The exclusion must not be so broad that nothing is ever measured.
    value = sample_foreground_ram_pct(some_other_pid())
    assert value is not None
    assert 0.0 <= value <= 100.0


def test_the_agents_own_pid_never_appears_in_a_live_combined_sample():
    # End-to-end version of the gate's requirement: whatever the foreground
    # happens to be, our pid is never the one whose memory got reported.
    sample = sample_foreground()
    if sample["pid"] in get_own_pids():
        assert sample["ram_pct"] is None


# --- the unmeasurable cases report None, never a false zero -----------------


def test_no_foreground_window_returns_none():
    assert sample_foreground_ram_pct(None) is None


def test_a_dead_pid_returns_none():
    assert sample_foreground_ram_pct(2_147_483_646) is None


def test_none_is_used_rather_than_zero_for_unmeasurable():
    # 0.0 would be a measurement claiming the app used no memory. None says no
    # measurement was taken, which is what the nullable column records.
    assert sample_foreground_ram_pct(os.getpid()) is not 0.0  # noqa: F632
    assert sample_foreground_ram_pct(os.getpid()) is None


# --- normalisation ----------------------------------------------------------


def test_value_is_a_percentage_of_system_ram_not_raw_megabytes():
    # Agent Briefing §4: two laptops with different amounts of memory must
    # produce comparable numbers.
    pid = some_other_pid()
    value = sample_foreground_ram_pct(pid)
    total = get_total_system_ram_bytes()
    rss = psutil.Process(pid).memory_info().rss
    expected = rss / total * 100.0
    assert value == pytest.approx(expected, rel=0.5)  # process memory moves
    assert value < 100.0


def test_total_system_ram_is_plausible():
    total_gb = get_total_system_ram_bytes() / 1024**3
    assert 0.5 < total_gb < 4096
