"""Phase 1 gate measurement — agent CPU/RAM overhead and integrity behaviour.

The Directive's Phase 1 gate: "agent overhead stays under ~2% CPU / 50MB RAM
sustained, the RAM-exclusion behaviour is verified by test, and step 8's
forced-gap test confirms sensor_integrity_flag fires correctly." Rollout Plan
§05 states the same figures.

Read any result of this gate with Build Spec §00b entry C: it measures COST,
not data quality, and cannot fail on flagged, quarantined or wrong rows. The
integrity counts it prints are the separate evidence, and must be stated
alongside any PASS.

The profiler measures THIS process, which is the point: the collector runs
in-process, so what is sampled is the real cost of the hooks, the sampling
thread and the epoch thread together — not an estimate of them.

Two modes:

  --synthetic   drives the queue with generated events at human-realistic rates
                and needs nobody present. Repeatable, and what the build uses
                to get a number without occupying an operator for ten minutes.

                NOT hook-free, and NOT fully deterministic. Corrected
                2026-09-06 after the §0.6 review: run_profile() calls
                session.start() BEFORE it branches on mode, and start()
                installs the real pynput hooks. So a synthetic run has live OS
                hooks delivering the machine's actual input into the same queue
                the generated events go into. On an idle machine the difference
                is nil; on a machine somebody is using, the "synthetic" number
                includes their real input. Do not run it while working.
  --live        runs the real OS hooks and measures whatever the operator
                actually does. This is the mode the Directive describes ("a
                10-minute run mixing idle time and active typing") and the one
                whose number should be recorded as the gate result, because
                synthetic input cannot reproduce real hook delivery rates.

Both report the same figures, and the mode is printed alongside them so a
synthetic number can never be mistaken for the live one.

Run:  python agent/tools/phase1_profile.py --synthetic --minutes 10
      python agent/tools/phase1_profile.py --live --minutes 10
"""

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src.collector import CollectorSession, open_store  # noqa: E402
from agent.src.hooks.event_queue import (  # noqa: E402
    KIND_CLICK,
    KIND_KEY,
    KIND_MOVE,
    KIND_SCROLL,
)
from agent.src.hooks.ram_sample import get_own_pids, sample_foreground_ram_pct  # noqa: E402
from agent.src.platform.dpi import enable_dpi_awareness, get_physical_screen_size  # noqa: E402
from agent.src.ui.tray import TrayApp  # noqa: E402

CPU_GATE_PCT = 2.0
RAM_GATE_MB = 50.0

# The shortest run that can settle the gate at all. Build Spec §09 gate 1 asks
# for CPU/RAM "sampled over a 10-minute idle-plus-typing run", so a shorter run
# is not a smaller version of the gate -- it is a different measurement.
#
# Added 2026-09-06 after the §0.6 review found the tool printing "PHASE 1
# PROFILE PASSED" for a three-second run off a handful of CPU samples. The
# existing guard only covered a run the operator INTERRUPTED; a deliberately
# short `--minutes 0.05` completed normally and was promoted to a gate result.
# Short runs stay available and still print their real numbers -- they simply
# can no longer claim to have settled anything.
GATE_MIN_MINUTES = 10.0

# Human-realistic synthetic rates. A fast typist is roughly 8 characters per
# second and pointer movement fires around 60 times a second while the hand is
# moving; both are deliberately at the upper end of normal, not beyond it,
# because a profile run against superhuman input measures nothing real.
SYNTHETIC_CHARS_PER_S = 8
SYNTHETIC_MOVES_PER_S = 60


# Samples this process's CPU and memory.
# Takes a psutil Process; returns (cpu_percent, rss_mb).
def sample_process_cost(process):
    return process.cpu_percent(interval=None), process.memory_info().rss / 1024**2


# Generates one second of human-realistic activity into the queue.
# Takes the event queue and whether this second is an active one; returns
# nothing. Idle seconds enqueue nothing at all, which is what makes the run a
# mix rather than a constant load.
def synthesise_one_second(event_queue, active):
    if not active:
        time.sleep(1.0)
        return

    key_gap = 1.0 / SYNTHETIC_CHARS_PER_S
    moves_per_key = max(1, SYNTHETIC_MOVES_PER_S // SYNTHETIC_CHARS_PER_S)
    for i in range(SYNTHETIC_CHARS_PER_S):
        event_queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        event_queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})
        for m in range(moves_per_key):
            event_queue.stamp_and_enqueue(KIND_MOVE, {"x_px": 400 + m, "y_px": 300 + i})
        if i == 0:
            event_queue.stamp_and_enqueue(
                KIND_CLICK, {"x_px": 500, "y_px": 350, "button": "left", "is_down": True}
            )
            event_queue.stamp_and_enqueue(KIND_SCROLL, {"x_px": 500, "y_px": 350, "dx": 0, "dy": 1})
        time.sleep(key_gap)


# Decides whether the measured cost clears the gate.
# Takes the mean CPU percentage, the mean RAM in MB and the worker-thread error
# list; returns (cpu_ok, ram_ok, errors_ok).
#
# Extracted 2026-09-07, unchanged in meaning. As three inline comparisons
# buried in run_profile() -- a function that installs real OS hooks and blocks
# for ten minutes -- no test could reach them, and the §0.6 reviewer proved the
# consequence by mutation: `cpu_ok = True`, `ram_ok = True`, `errors_ok = True`
# and mean-replaced-by-min ALL survived the full suite. A gate written
# `mean_cpu <= peak_cpu` would have shipped green and passed every run.
#
# The comparison is against the MEAN, deliberately, and that is not a softer
# reading of the gate: the Directive asks for cost "sampled over a 10-minute
# idle-plus-typing run", which is a sustained figure. A peak above the gate is
# reported alongside it rather than hidden -- the 2026-09-07 run peaked at
# 4.70% against a 2.0% gate and passed on a 0.31% mean.
def evaluate_profile_thresholds(mean_cpu, mean_ram, thread_errors):
    cpu_ok = mean_cpu <= CPU_GATE_PCT
    ram_ok = mean_ram <= RAM_GATE_MB
    errors_ok = not thread_errors
    return cpu_ok, ram_ok, errors_ok


# Aggregates re-registration counts, expected counts, failures and gap stats (Ruling B).
def compute_reregistration_summary(gaps, count, expected_count, thread_errors):
    stats = {
        "count": count,
        "expected": expected_count,
        "failures": len(thread_errors),
        "gap_min_ms": None,
        "gap_mean_ms": None,
        "gap_p95_ms": None,
        "gap_max_ms": None,
    }
    if gaps:
        sorted_gaps = sorted(gaps)
        p95_idx = min(len(sorted_gaps) - 1, int(len(sorted_gaps) * 0.95))
        stats["gap_min_ms"] = min(gaps)
        stats["gap_mean_ms"] = sum(gaps) / len(gaps)
        stats["gap_p95_ms"] = sorted_gaps[p95_idx]
        stats["gap_max_ms"] = max(gaps)
    return stats


# Formats re-registration telemetry lines for profile results.
def format_reregistration_lines(stats):
    lines = [
        f"  re-registrations : {stats['count']} of {stats['expected']} expected ({stats['failures']} failure(s))"
    ]
    if stats["gap_min_ms"] is not None:
        lines.append(
            f"  re-register gaps : min {stats['gap_min_ms']:.2f}ms  "
            f"mean {stats['gap_mean_ms']:.2f}ms  "
            f"p95 {stats['gap_p95_ms']:.2f}ms  "
            f"max {stats['gap_max_ms']:.2f}ms"
        )
    else:
        lines.append("  re-register gaps : n/a (no re-registrations completed)")
    return lines


# Measures what one hook-callback-path enqueue costs.
# Takes the number of iterations; returns a dict with count, mean_us and p99_us.
#
# Build Spec §07 point 1 -- "the OS hook callback does nothing but timestamp and
# enqueue" -- is called the single most important rule in that section, because
# Windows silently unhooks a slow WH_KEYBOARD_LL callback and event loss then
# happens under exactly the rapid input this system exists to measure. §09
# gate 1 asks for that cost to be profiled, and until 2026-09-07 nothing did:
# the property was argued from the shape of the code and never measured. Found
# by the §0.6 reviewer, which measured it ad hoc at 1.65us mean / 3.50us p99.
#
# Reported, not gated. §09 states no threshold, and inventing one here would be
# a requirement this project did not agree to -- but an unmeasured number that
# nobody looks at is how the callback quietly grows a database write in it.
def measure_hook_enqueue_cost(iterations=20000):
    from agent.src.hooks.event_queue import KIND_KEY, EventQueue

    probe = EventQueue(max_events=iterations + 16)
    payload = {"key": "a", "is_down": True}
    samples = []
    for _ in range(iterations):
        start = time.perf_counter()
        probe.stamp_and_enqueue(KIND_KEY, payload)
        samples.append((time.perf_counter() - start) * 1_000_000.0)
    probe.drain()
    samples.sort()
    index = min(len(samples) - 1, int(len(samples) * 0.99))
    return {
        "count": len(samples),
        "mean_us": sum(samples) / len(samples),
        "p99_us": samples[index],
    }


# Deletes a directory, ignoring any failure.
# Takes a Path; returns nothing. A locked file must not turn a completed
# measurement into a crash, and there is nothing useful to do about it here.
def _remove_quietly(path):
    import shutil

    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


# Names the KIND of an integrity reason, for the flagged-row tally.
# Takes one reason string; returns it with its instance-specific parts removed.
#
# Reporting only: nothing here reads a flag, a count or a threshold, so no gate
# verdict can change. Splitting on ":" alone -- the old form -- grouped reasons
# such as "sequence gap: expected 5, got 7" but left every reason without a
# colon as a kind of its own. Measured on the 2026-09-14 11:58 live run: four
# "key-up for 'ctrl_l' with no matching key-down (seq N)" reasons were tallied
# as four kinds, one each. The "(seq ...)" suffix and any remaining numbers are
# what differ between instances of one kind, so they are removed. Every reason
# is still printed in full above the tally, sequence numbers included.
def integrity_reason_kind(reason):
    import re

    without_seq = re.sub(r"\s*\(seq [^)]*\)", "", reason)
    head = without_seq.split(":")[0]
    return re.sub(r"\d+(?:\.\d+)?", "N", head).strip()


# Reads back WHY rows were flagged, so the gate reports a cause and not just a
# count. `flagged: 4` on its own says integrity failed and then throws away
# what failed, which is the one thing this project exists not to do.
#
# The reasons are aggregate strings ("sequence gap: expected 5, got 7"), never
# event content, so printing them discloses nothing about what the operator
# typed -- and the database is still deleted afterwards, unchanged.
#
# Takes the database path; returns nothing.
def report_integrity_reasons(db_path):
    import json
    import sqlite3
    from collections import Counter

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT epoch_start_ms, integrity_reasons FROM epochs "
            "WHERE sensor_integrity_flag = 1 ORDER BY epoch_start_ms"
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return

    print()
    print("  WHY THOSE ROWS WERE FLAGGED")
    tally = Counter()
    for index, (_start_ms, reasons_json) in enumerate(rows, start=1):
        reasons = json.loads(reasons_json)
        print(f"    flagged row {index}: {len(reasons)} reason(s)")
        for reason in reasons:
            print(f"      - {reason}")
            tally[integrity_reason_kind(reason)] += 1
    print(f"    by kind: {dict(tally)}")


# Runs the profile and prints the gate figures.
# Takes the mode ("live" or "synthetic"), the duration in minutes and the epoch
# length in seconds; returns (profile_ok, interrupted, elapsed_s).
def run_profile(mode, minutes, epoch_length_s):
    import psutil

    enable_dpi_awareness()
    screen_w, screen_h = get_physical_screen_size()
    # Temporary by design: the profile only needs somewhere to write epochs so
    # the storage half of the cost is measured. The directory is removed at the
    # end of the run, because this tool gets handed to other people and leaving
    # a database of their activity behind on their machine is not something to
    # do by accident, however aggregated its contents are.
    temp_dir = Path(tempfile.mkdtemp())
    db_path = temp_dir / "phase1_profile.sqlite"
    store = open_store(db_path)

    session = CollectorSession(
        store=store,
        session_id="PHASE1-PROFILE-NOT-A-REAL-SESSION",
        epoch_length_s=epoch_length_s,
        sample_interval_s=5,
        double_click_ms=500,
        screen_w=screen_w,
        screen_h=screen_h,
    )

    process = psutil.Process(os.getpid())
    process.cpu_percent(interval=None)  # prime the counter; first call is meaningless

    print("=" * 78)
    print(f"GuardianX Phase 1 — overhead profile ({mode.upper()} mode)")
    print("=" * 78)
    print(f"  duration      : {minutes} minute(s)")
    print(f"  epoch length  : {epoch_length_s}s")
    print(f"  screen        : {screen_w}x{screen_h}")
    print(f"  gate          : under {CPU_GATE_PCT}% CPU / {RAM_GATE_MB}MB RAM sustained")
    if mode == "live":
        print("\n  LIVE MODE: use this machine normally — type, click, scroll, and")
        print("  leave it idle for stretches. Real hook delivery is what is measured.")
    print()

    tray = TrayApp(session, store=store)
    tray.run_detached()
    session.start()
    cpu_samples, ram_samples = [], []
    total_seconds = int(minutes * 60)
    started = time.time()

    interrupted = False
    try:
        for second in range(total_seconds):
            # Alternate 20s of activity with 10s of idle, so the run is the
            # "idle-plus-typing" mix the Directive asks for rather than a
            # constant load that flatters or punishes the average.
            active = (second % 30) < 20
            if mode == "synthetic":
                synthesise_one_second(session._queue, active)
            else:
                time.sleep(1.0)

            cpu, ram = sample_process_cost(process)
            cpu_samples.append(cpu)
            ram_samples.append(ram)

            if second % 30 == 29:
                elapsed = int(time.time() - started)
                print(f"  [{elapsed:4d}s] cpu={cpu:5.2f}%  ram={ram:6.2f}MB  "
                      f"epochs={session.epochs_written()}  queue={session._queue.pending()}")
    except KeyboardInterrupt:
        # Stopping early must cost the operator the run, not the measurement.
        # The samples taken so far are real and worth printing; what they are
        # not is a gate result, because the gate is about SUSTAINED cost and a
        # ninety-second run cannot speak to that. Marked, never silently
        # promoted.
        interrupted = True
        print("\n\n  Stopped early by the operator.")
    finally:
        session.stop()
        tray.stop()

    if not cpu_samples:
        print("\n  No samples were taken - nothing to report.")
        store.close()
        _remove_quietly(temp_dir)
        return False, True, 0

    # Discard the first two samples: process CPU percent needs a baseline and
    # the first readings after startup reflect interpreter warm-up, not the
    # steady-state cost the gate is about.
    cpu_steady = cpu_samples[2:] or cpu_samples
    ram_steady = ram_samples[2:] or ram_samples

    mean_cpu = sum(cpu_steady) / len(cpu_steady)
    peak_cpu = max(cpu_steady)
    mean_ram = sum(ram_steady) / len(ram_steady)
    peak_ram = max(ram_steady)

    print()
    print("=" * 78)
    elapsed_s = int(time.time() - started)
    print(f"RESULTS ({mode} mode — {len(cpu_steady)} samples over {elapsed_s}s "
          f"of {total_seconds}s requested)")
    print("=" * 78)
    print(f"  CPU  mean {mean_cpu:6.2f}%   peak {peak_cpu:6.2f}%   gate: under {CPU_GATE_PCT}%")
    print(f"  RAM  mean {mean_ram:6.2f}MB  peak {peak_ram:6.2f}MB  gate: under {RAM_GATE_MB}MB")
    print(f"  epochs written   : {session.epochs_written()}")
    print(f"  epochs quarantined: {session.epochs_rejected()}")
    print(f"  thread errors    : {session.thread_errors() or 'none'}")
    print(f"  store            : {store.counts()}")
    report_integrity_reasons(db_path)
    expected_rereg = max(0, int(elapsed_s // epoch_length_s))
    rereg_stats = compute_reregistration_summary(
        session.re_registration_gaps_ms(),
        session.re_registration_count(),
        expected_rereg,
        session.thread_errors(),
    )
    for line in format_reregistration_lines(rereg_stats):
        print(line)

    cpu_ok, ram_ok, errors_ok = evaluate_profile_thresholds(
        mean_cpu, mean_ram, session.thread_errors()
    )

    print()
    hook_cost = measure_hook_enqueue_cost()
    print()
    print("  HOOK CALLBACK COST (Build Spec §07 point 1, §09 gate 1)")
    print(f"    {hook_cost['count']} enqueues: mean {hook_cost['mean_us']:.2f}us  "
          f"p99 {hook_cost['p99_us']:.2f}us")
    print("    Reported, not gated — §09 states no threshold. What it is here")
    print("    for is to make the callback's cost a number somebody can watch,")
    print("    because Windows unhooks a slow one with no error anywhere.")
    print()
    print(f"  [{'PASS' if cpu_ok else 'FAIL'}] sustained CPU")
    print(f"  [{'PASS' if ram_ok else 'FAIL'}] sustained RAM")
    print(f"  [{'PASS' if errors_ok else 'FAIL'}] no worker-thread errors")

    if interrupted:
        print()
        print("  INCOMPLETE RUN - not a gate result. The gate asks for sustained cost")
        print(f"  over {total_seconds // 60} minutes; this ran {elapsed_s}s. The numbers above are")
        print("  real, but they do not settle the gate. Re-run it to completion.")

    store.close()
    _remove_quietly(temp_dir)
    print(f"  temp database removed: {temp_dir}")
    return cpu_ok and ram_ok and errors_ok, interrupted, elapsed_s


# Verifies the agent never reports its own memory as a feature value.
# Takes nothing; returns True when the exclusion holds.
def check_ram_exclusion():
    print()
    print("=" * 78)
    print("RAM SELF-EXCLUSION (Directive Phase 1 step 7)")
    print("=" * 78)
    own = get_own_pids()
    own_reading = sample_foreground_ram_pct(os.getpid(), own_pids=own)
    print(f"  our pid            : {os.getpid()}")
    print(f"  own pid set        : {sorted(own)}")
    print(f"  ram_pct for our pid: {own_reading}  (must be None)")
    passed = own_reading is None
    print(f"  [{'PASS' if passed else 'FAIL'}] the agent's own process is excluded")
    return passed


# Decides what a run is allowed to claim.
# Takes whether the CPU/RAM/thread checks passed, whether the RAM self-exclusion
# passed, whether the operator interrupted the run, and the duration that was
# REQUESTED in minutes; returns "PASSED", "FAILED" or "INCOMPLETE".
#
# Duration is checked before the measurements, and deliberately so: a run too
# short to settle the gate cannot establish a pass OR a failure. Reporting a
# three-second run as FAILED would point at the Python-vs-.NET decision
# (Rollout Plan §04) on the strength of a measurement that says nothing.
def classify_gate_result(profile_ok, exclusion_ok, interrupted, requested_minutes):
    if interrupted or requested_minutes < GATE_MIN_MINUTES:
        return "INCOMPLETE"
    if profile_ok and exclusion_ok:
        return "PASSED"
    return "FAILED"


# Entry point. Takes nothing; returns an int exit code.
def main():
    parser = argparse.ArgumentParser(description="GuardianX Phase 1 overhead profile")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--synthetic", action="store_true",
        help="generated events, no operator (real OS hooks still installed)")
    mode.add_argument("--live", action="store_true", help="real OS hooks, operator present")
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--epoch-length", type=int, default=60)
    args = parser.parse_args()

    mode_name = "synthetic" if args.synthetic else "live"
    profile_ok, interrupted, _elapsed = run_profile(
        mode_name, args.minutes, args.epoch_length
    )
    exclusion_ok = check_ram_exclusion()

    print()
    print("=" * 78)
    verdict = classify_gate_result(profile_ok, exclusion_ok, interrupted, args.minutes)
    if verdict == "INCOMPLETE":
        # Deliberately neither PASSED nor FAILED. Such a run says nothing about
        # the agent's overhead, and printing FAILED here would point at the
        # Python-vs-.NET decision on the strength of a measurement that
        # establishes nothing.
        reason = (
            "stopped early"
            if interrupted
            else f"{args.minutes} minute(s) requested, gate needs {GATE_MIN_MINUTES}"
        )
        print(f"PHASE 1 PROFILE INCOMPLETE ({mode_name} mode) - {reason}.")
        print("Not a gate result either way. Re-run it to completion.")
        return 1
    if verdict == "PASSED":
        print(f"PHASE 1 PROFILE PASSED ({mode_name} mode).")
        # What "PASSED" does and does not mean. This gate measures COST, not
        # data quality: it cannot fail because of flagged, quarantined or wrong
        # rows. The 2026-09-05 run passed while writing 4 flagged rows. See the
        # Known Limitations register in Build Spec §00.
        print("NOTE: this gate measures CPU/RAM cost only. It cannot fail on data")
        print("      quality - read the integrity counts above alongside it.")
        if mode_name == "synthetic":
            print("NOTE: synthetic input cannot reproduce real hook delivery rates.")
            print("      The gate result must come from a --live run.")
        return 0
    print(f"PHASE 1 PROFILE FAILED ({mode_name} mode) — see the FAIL lines above.")
    print("Rollout Plan §04: high overhead is the Python-vs-.NET decision point.")
    print("Report the numbers to the user before deciding anything.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
