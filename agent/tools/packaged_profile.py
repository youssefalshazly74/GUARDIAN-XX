"""D7 external sampler — CPU/RAM of the PACKAGED GuardianX.exe (Workstream B).

Why this tool exists, and why it is not an edit to `phase1_profile.py`:

  `agent/tools/phase1_profile.py` profiles `psutil.Process(os.getpid())` — its
  OWN pid (phase1_profile.py:308). That is correct for what it was built for:
  the collector runs in-process there, so the number is the real cost of the
  hooks, the sampling thread and the epoch thread. It has no attach mode, so it
  CANNOT profile the frozen `GuardianX.exe`, which is exactly what D7 asks for
  ("the final 10-minute profile measures the process that ships" —
  `GuardianX_Master_Session_Handoff.md` §U-6,
  `.claude/phase2/VM_READINESS_AUDIT.md` §4). The user's approved direction is a
  SEPARATE external sampler, leaving that tool byte-for-byte unchanged.

What is reused, deliberately and without re-deriving it:

  CPU         `psutil.Process.cpu_percent(interval=None)` — phase1_profile.py:90.
              Primed once before the loop (phase1_profile.py:309) because the
              first call for a process returns 0.0. NOT normalised per core.
  RAM         `psutil.Process.memory_info().rss / 1024**2` — phase1_profile.py:90.
              On Windows psutil maps rss to the Win32 WorkingSetSize.
  cadence     one sample per second, taken after the sleep — :332-344.
  mean/peak   mean and max of the samples after discarding the first two — :371-376.
  gates       CPU 2.0 %, RAM 50.0 MB, minimum 10.0 minutes — :64-77.
  comparison  `mean <= gate` — :134-135. See the note on `<=` below.

The `<=` versus "below" discrepancy. Build Spec §09 gate 1 says cost "stays
under" the Phase 1 gate; `evaluate_profile_thresholds` implements that as
`mean <= gate`, and a test in `test_phase1_profile.py` pins "exactly on the gate
passes". This sampler inherits the inclusive comparison UNCHANGED, so the two
tools can never disagree about a borderline run — equivalence with the accepted
measurement is the whole point of the tool, and a stricter comparison here would
silently redefine the gate. Every result additionally records
`cpu_strictly_below` / `ram_strictly_below`, so a reader can see what a strict
"<" reading would have said without the tool choosing for them.

Multi-process reality. `GuardianX.exe` DOES spawn children: `_launch_ui_subprocess`
(agent/src/main.py:84-93) runs `sys.executable` — the exe itself, when frozen —
with `--onboarding`, `--reconsent` or `--settings`. Onboarding and reconsent are
`wait=True` and finish before the tray loop; Settings is on-demand. The split is
deliberate (main.py:343-346: onboarding runs in its own process "so Tkinter
memory is released before the background collector runs (maintains the 50.0 MB
RAM gate per Decision 5)"). So the gate verdict here is computed on the ROOT
process, which is the collector — and the whole process tree is measured and
reported alongside it, labelled, every run. If the tree total breaches a gate the
root clears, the verdict is INCONCLUSIVE: picking the flattering number would be
a fabrication and picking the harsh one would redefine the gate.

What this tool does NOT do. It does not read epochs, integrity counts or
re-registration telemetry — those live inside the agent and must be recovered
from the agent's own log and epoch rows (`PHASE2_SESSION_PROMPT.md` §3.5(c)).
A verdict here is one input to D7, never D7 itself.

Run:  python agent/tools/packaged_profile.py --minutes 10 --out run.json
      python agent/tools/packaged_profile.py --pid 1234 --minutes 10 --out run.json
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
import time
from collections import namedtuple
from pathlib import Path

# The protected profiler's constants, re-stated rather than imported: importing
# phase1_profile.py pulls in CollectorSession, TrayApp and the real pynput hooks
# at module scope, which an external sampler must never install. The values are
# pinned equal to it by test_packaged_profile.py, so a drift fails the suite.
CPU_GATE_PCT = 2.0          # phase1_profile.py:64
RAM_GATE_MB = 50.0          # phase1_profile.py:65
GATE_MIN_MINUTES = 10.0     # phase1_profile.py:77

# phase1_profile.py samples once per second (:332-344) and drops the first two
# samples (:371-372) on top of priming the CPU counter.
SAMPLE_INTERVAL_S = 1.0
DISCARD_SAMPLES = 2

PROGRESS_EVERY_SAMPLES = 30
HASH_CHUNK_BYTES = 1024 * 1024

# Exactly where each definition came from, carried in every artifact. A number
# whose definition is not traceable cannot be compared with the accepted Phase 1
# result, which is the only reason this tool exists.
METRIC_DEFINITIONS = {
    "cpu_percent": (
        "psutil.Process.cpu_percent(interval=None), as "
        "agent/tools/phase1_profile.py:90 (sample_process_cost). Primed once "
        "before the loop, as phase1_profile.py:309, because the first call for a "
        "process returns 0.0. NOT divided by the core count: 100 means one "
        "logical core fully busy, so cpu_count must be read with the figure."
    ),
    "ram_mb": (
        "psutil.Process.memory_info().rss / 1024**2, as "
        "agent/tools/phase1_profile.py:90. On Windows psutil maps rss to the "
        "Win32 WorkingSetSize (what Get-Process reports as WS). It is not "
        "private bytes and not the commit charge."
    ),
    "cadence": (
        "one sample per second (SAMPLE_INTERVAL_S), taken after the sleep, as "
        "agent/tools/phase1_profile.py:332-344."
    ),
    "mean_and_peak": (
        "arithmetic mean and max of the samples after discarding the first "
        "DISCARD_SAMPLES=2, as agent/tools/phase1_profile.py:371-376 "
        "(`cpu_samples[2:] or cpu_samples`)."
    ),
    "duration": (
        "GATE_MIN_MINUTES = 10.0, agent/tools/phase1_profile.py:77. The "
        "protected tool checks the REQUESTED minutes (phase1_profile.py:459); "
        "this sampler checks the request AND the measured elapsed time, because "
        "an external target can die halfway and leave a short run looking whole."
    ),
    "comparison": (
        "mean <= gate, as agent/tools/phase1_profile.py:134-135 "
        "(evaluate_profile_thresholds), although Build Spec §09 gate 1 words it "
        "'stays under'. Inherited unchanged so the two tools cannot disagree on "
        "a borderline run; every result also records whether the mean was "
        "strictly below the gate."
    ),
    "scope": (
        "The gate verdict is the ROOT process. The process-tree total is "
        "measured and reported beside it; see tree.definition."
    ),
}

TREE_DEFINITION = (
    "Sum of per-process RSS and cpu_percent over the root and every descendant. "
    "The RSS sum DOUBLE-COUNTS pages shared between the processes of one "
    "PyInstaller bundle, so it is an upper bound rather than an exact footprint. "
    "A child's first cpu_percent reading is 0.0 by definition, so the sample in "
    "which a child first appears understates its CPU by one interval."
)


# Raised when the process to measure cannot be identified unambiguously.
class TargetError(Exception):
    pass


# Raised rather than replacing a file that already exists.
class ReportExistsError(OSError):
    pass


Target = namedtuple("Target", "process pid create_time exe")


# Imports psutil at call time so tests can substitute a fake.
# Takes nothing; returns the psutil module.
def load_psutil():
    import psutil

    return psutil


# Calls a psutil accessor that is allowed to fail because a process vanished or
# is opaque.
# Takes the psutil module, a zero-argument callable and the fallback value;
# returns the value, or the fallback.
def read_or(psutil_mod, call, fallback):
    try:
        return call()
    except (psutil_mod.NoSuchProcess, psutil_mod.AccessDenied, OSError):
        return fallback


# Normalises a path for comparison between what was asked for and what a process
# reports.
# Takes a path-like value; returns the comparable string form.
def normalise_path(value):
    return os.path.normcase(os.path.abspath(str(value)))


# Names the installed executable.
# Takes nothing; returns the Path the Inno script installs the exe to.
#
# installer.iss: DefaultDirName={localappdata}\Programs\{#MyAppName},
# MyAppName "GuardianX", MyAppExeName "GuardianX.exe". The PyInstaller build is
# ONEDIR (guardianx.spec COLLECT), so the exe sits directly in {app} beside
# _internal\ and there is no python.exe anywhere in the bundle.
def default_exe_path():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Programs" / "GuardianX" / "GuardianX.exe"


# Renders an epoch timestamp as UTC text.
# Takes seconds since the epoch; returns an ISO-8601 string, or None.
def utc_text(epoch_s):
    if epoch_s is None:
        return None
    moment = datetime.datetime.fromtimestamp(epoch_s, datetime.timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


# Names a default artifact path in the current directory.
# Takes a clock callable; returns the Path.
#
# Deliberately NOT the agent's own evidence folder. `phase1_profile.py` writes no
# file at all -- it prints, and `TEST Phase 1 - Agent Overhead.bat` tees stdout
# into the evidence folder. That folder holds the ACCEPTED Phase 0/1 artifacts on
# the development host, so this tool defaults beside the operator's shell and
# never writes there unless the operator names the path themselves.
def default_report_path(now=time.time):
    stamp = datetime.datetime.fromtimestamp(now(), datetime.timezone.utc)
    return Path.cwd().resolve() / f"packaged_profile_{stamp.strftime('%Y-%m-%d_%H%M%SZ')}.json"


# Hashes a file.
# Takes a path and the read block size; returns the lowercase hex SHA-256.
def sha256_file(path, chunk=HASH_CHUNK_BYTES):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


# Samples one process's CPU and memory.
# Takes a psutil Process; returns (cpu_percent, rss_mb).
#
# Character-for-character the body of phase1_profile.py:89-90. The equivalence
# test hands the same process object to both and compares the pairs.
def sample_process_cost(process):
    return process.cpu_percent(interval=None), process.memory_info().rss / 1024**2


# States which process a measurement belongs to.
# Takes a psutil Process; returns the (pid, create_time) identity pair.
#
# Windows reuses pids. The pid alone is not an identity, and a sampler that
# followed a recycled one would average the agent's first seconds together with
# whatever inherited the number -- a fabricated result that looks like a clean run.
def identity_of(process):
    return (process.pid, process.create_time())


# Finds the process to measure.
# Takes the psutil module, an executable path and an optional explicit pid;
# returns a Target, or raises TargetError.
def resolve_target(psutil_mod, exe_path=None, pid=None):
    if pid is not None:
        try:
            process = psutil_mod.Process(pid)
            process_exe = process.exe()
            created = process.create_time()
        except (psutil_mod.NoSuchProcess, psutil_mod.AccessDenied, OSError) as error:
            raise TargetError(
                f"pid {pid} is not a usable target: {type(error).__name__}: {error}"
            )
        if exe_path is not None and normalise_path(process_exe) != normalise_path(exe_path):
            raise TargetError(
                f"pid {pid} is running {process_exe!r}, not the requested "
                f"{str(exe_path)!r} -- refusing to measure the wrong program"
            )
        return Target(process, process.pid, created, process_exe)

    wanted = normalise_path(exe_path if exe_path is not None else default_exe_path())
    candidates = []
    for process in psutil_mod.process_iter():
        # Most processes on a Windows box deny exe(); letting that propagate
        # would mean the target is never found on a real machine.
        process_exe = read_or(psutil_mod, process.exe, None)
        if process_exe is not None and normalise_path(process_exe) == wanted:
            candidates.append(process)

    if not candidates:
        raise TargetError(
            f"the target is not running: no process is executing {wanted}. "
            "Start the installed GuardianX before sampling, or pass --exe/--pid."
        )

    candidate_pids = {process.pid for process in candidates}
    roots = [
        process
        for process in candidates
        if read_or(psutil_mod, process.ppid, None) not in candidate_pids
    ]
    if len(roots) != 1:
        raise TargetError(
            f"ambiguous target: {len(roots)} independent root process(es) are "
            f"running {wanted} ({sorted(process.pid for process in roots)}). "
            "Measuring either silently would say nothing about the shipped "
            "agent -- close the extras, or name one with --pid."
        )

    root = roots[0]
    return Target(root, root.pid, root.create_time(), root.exe())


# Builds one entry for the run's error list.
# Takes the wall clock value, the elapsed seconds, a kind and a detail string;
# returns the record dict.
def error_record(wall_s, elapsed_s, kind, detail):
    return {
        "kind": kind,
        "detail": detail,
        "at_elapsed_s": round(elapsed_s, 3),
        "at_utc": utc_text(wall_s),
    }


# Reduces a sample series to the figures the gate reads.
# Takes the list of samples; returns a dict of mean, peak, min and the counts.
#
# phase1_profile.py:371-376. The first two samples are discarded because process
# CPU percent needs a baseline and the first readings after startup reflect
# warm-up rather than the steady-state cost the gate is about. `[2:] or samples`
# keeps a run too short to discard from reporting nothing at all.
def compute_stats(samples):
    steady = samples[DISCARD_SAMPLES:] or samples
    if not steady:
        return {"samples_raw": 0, "samples_used": 0, "mean": None, "peak": None, "min": None}
    return {
        "samples_raw": len(samples),
        "samples_used": len(steady),
        "mean": sum(steady) / len(steady),
        "peak": max(steady),
        "min": min(steady),
    }


# Decides whether the measured cost clears the gate.
# Takes the mean CPU percentage, the mean RAM in MB and the error list; returns
# (cpu_ok, ram_ok, errors_ok).
#
# Byte-for-byte the comparisons of phase1_profile.py:133-137, including the
# inclusive `<=`. Pinned against that function by the equivalence test.
def evaluate_thresholds(mean_cpu, mean_ram, errors):
    cpu_ok = mean_cpu <= CPU_GATE_PCT
    ram_ok = mean_ram <= RAM_GATE_MB
    errors_ok = not errors
    return cpu_ok, ram_ok, errors_ok


# Decides what a run is allowed to claim.
# Takes the three threshold outcomes, whether the operator interrupted, the
# requested minutes, the measured elapsed seconds and whether the tree total
# agrees with the root; returns one of INVALID, INCOMPLETE, FAILED,
# INCONCLUSIVE or PASSED.
#
# The order is the point. A run whose measurement is untrustworthy cannot be
# read as a failure of the agent, and a run too short to settle a sustained cost
# cannot establish a pass OR a failure -- phase1_profile.py:449-463 makes the
# same distinction with INCOMPLETE, and reporting FAILED for either would point
# at the Python-vs-.NET decision (Rollout Plan §04) on nothing.
def classify_run(cpu_ok, ram_ok, errors_ok, interrupted, requested_minutes, elapsed_s,
                 tree_agrees):
    if not errors_ok:
        return "INVALID"
    if interrupted or requested_minutes < GATE_MIN_MINUTES:
        return "INCOMPLETE"
    if elapsed_s < GATE_MIN_MINUTES * 60.0:
        return "INCOMPLETE"
    if not (cpu_ok and ram_ok):
        return "FAILED"
    if not tree_agrees:
        return "INCONCLUSIVE"
    return "PASSED"


# Explains a verdict in one sentence, for the artifact and the operator.
# Takes the verdict, the requested minutes and the measured elapsed seconds;
# returns the sentence.
def verdict_reason(verdict, requested_minutes, elapsed_s):
    if verdict == "INVALID":
        return (
            "the measurement itself cannot be trusted -- see errors[]. This says "
            "nothing about the agent's cost either way."
        )
    if verdict == "INCOMPLETE":
        return (
            f"{requested_minutes} minute(s) requested, {elapsed_s:.1f}s measured; "
            f"the gate needs {GATE_MIN_MINUTES} uninterrupted minutes. Not a gate "
            "result either way."
        )
    if verdict == "FAILED":
        return "the run completed and a root mean exceeded its gate."
    if verdict == "INCONCLUSIVE":
        return (
            "the root process is within both gates but the process-tree total is "
            "not, or the tree total is incomplete. Neither number may be reported "
            "alone."
        )
    return (
        "the run completed, both root means are within their gates with no "
        "sampling error, and the tree total does not contradict them."
    )


# Describes the machine the sample was taken on.
# Takes the psutil module; returns the environment dict.
#
# The core count is not optional context: psutil's process CPU percent is not
# normalised, so 2.0 % means a different amount of work on 4 cores than on 16.
# `sys.platform` rather than the stdlib platform module (OI-21: platform.system()
# can shell out to `cmd /c ver`).
def describe_environment(psutil_mod):
    return {
        "sys_platform": sys.platform,
        "python_version": sys.version.split()[0],
        "psutil_version": getattr(psutil_mod, "__version__", None),
        "cpu_count_logical": read_or(psutil_mod, lambda: psutil_mod.cpu_count(logical=True), None),
        "cpu_count_physical": read_or(psutil_mod, lambda: psutil_mod.cpu_count(logical=False), None),
        "sampler_pid": os.getpid(),
        "sampler_cwd": str(Path.cwd()),
    }


# States the gate this run was measured against.
# Takes nothing; returns the gate dict.
def describe_gate():
    return {
        "cpu_gate_pct": CPU_GATE_PCT,
        "ram_gate_mb": RAM_GATE_MB,
        "gate_min_minutes": GATE_MIN_MINUTES,
        "comparison": "mean <= gate",
        "comparison_note": (
            "Build Spec §09 gate 1 says 'stays under'; phase1_profile.py:134-135 "
            "implements <=. The inclusive form is inherited unchanged."
        ),
        "cpu_normalisation": "none",
        "source": "agent/tools/phase1_profile.py:64-77 and :133-137, unmodified",
    }


# Summarises one process's series against the gate.
# Takes the CPU and RAM stat dicts; returns the result block.
def summarise(cpu_stats, ram_stats):
    mean_cpu, mean_ram = cpu_stats["mean"], ram_stats["mean"]
    if mean_cpu is None or mean_ram is None:
        cpu_ok = ram_ok = None
        cpu_below = ram_below = None
    else:
        cpu_ok, ram_ok, _ = evaluate_thresholds(mean_cpu, mean_ram, [])
        cpu_below = mean_cpu < CPU_GATE_PCT
        ram_below = mean_ram < RAM_GATE_MB
    return {
        "cpu": cpu_stats,
        "ram_mb": ram_stats,
        "cpu_ok": cpu_ok,
        "ram_ok": ram_ok,
        "cpu_strictly_below": cpu_below,
        "ram_strictly_below": ram_below,
    }


# Adds one descendant's cost to a tree sample.
# Takes the psutil module, the child process, the per-identity cache, the seen
# register, the tree-error list and the sample's elapsed seconds and wall clock;
# returns (cpu_percent, rss_mb).
def accumulate_child(psutil_mod, child, cache, seen, tree_errors, elapsed_s, wall_s):
    key = read_or(psutil_mod, lambda: (child.pid, child.create_time()), None)
    if key is None:
        tree_errors.append(error_record(
            wall_s, elapsed_s, "child_vanished",
            f"a descendant of the target disappeared while being sampled (pid {child.pid})",
        ))
        return 0.0, 0.0

    if key not in cache:
        cache[key] = child
        seen[key] = {
            "pid": key[0],
            "create_time": key[1],
            "create_time_utc": utc_text(key[1]),
            "name": read_or(psutil_mod, child.name, None),
            "cmdline": read_or(psutil_mod, child.cmdline, None),
            "first_seen_elapsed_s": round(elapsed_s, 3),
            "last_seen_elapsed_s": round(elapsed_s, 3),
            "first_cpu_sample_counted_as_zero": True,
        }
        # psutil returns 0.0 for a process's first cpu_percent call, so the
        # child is primed here and contributes 0.0 to this one sample. Recorded
        # above rather than hidden, because it understates the sample it lands in.
        read_or(psutil_mod, lambda: child.cpu_percent(interval=None), None)
        child_cpu = 0.0
    else:
        seen[key]["last_seen_elapsed_s"] = round(elapsed_s, 3)
        child_cpu = read_or(psutil_mod, lambda: child.cpu_percent(interval=None), None)
        if child_cpu is None:
            tree_errors.append(error_record(
                wall_s, elapsed_s, "child_cpu_unreadable",
                f"cpu_percent failed for descendant pid {key[0]}",
            ))
            child_cpu = 0.0

    child_ram = read_or(psutil_mod, lambda: child.memory_info().rss / 1024**2, None)
    if child_ram is None:
        tree_errors.append(error_record(
            wall_s, elapsed_s, "child_ram_unreadable",
            f"memory_info failed for descendant pid {key[0]}",
        ))
        child_ram = 0.0
    return child_cpu, child_ram


# Samples the packaged process for the requested duration.
# Takes the Target, the requested minutes, the psutil module, the clock and
# sleep callables and an optional line printer; returns the report dict.
#
# The clock and sleep are injected so the duration rules can be tested without
# waiting ten minutes. A real run passes the real ones.
def run_sampler(target, requested_minutes, psutil_mod, now=time.time, sleep=time.sleep,
                echo=None):
    speak = echo if echo is not None else (lambda _line: None)
    process = target.process
    pinned = (target.pid, target.create_time)

    errors, tree_errors, raw_samples = [], [], []
    root_cpu_series, root_ram_series = [], []
    tree_cpu_series, tree_ram_series = [], []
    child_cache, children_seen = {}, {}
    max_children = 0

    exe_sha256, exe_size = None, None
    try:
        exe_sha256 = sha256_file(target.exe)
        exe_size = os.path.getsize(target.exe)
    except OSError as error:
        # The exe hash is the only thing tying a number to a build, so a run
        # without it is not D7 evidence however good the figures look.
        errors.append(error_record(
            now(), 0.0, "exe_hash_unreadable",
            f"{type(error).__name__}: {error} (path {target.exe!r})",
        ))

    # phase1_profile.py:309 -- prime the counter; the first call is meaningless.
    try:
        process.cpu_percent(interval=None)
    except (psutil_mod.NoSuchProcess, psutil_mod.AccessDenied, OSError) as error:
        errors.append(error_record(
            now(), 0.0, "prime_failed", f"{type(error).__name__}: {error}",
        ))

    total_seconds = int(requested_minutes * 60)
    started = now()
    interrupted = False

    try:
        for _second in range(total_seconds):
            sleep(SAMPLE_INTERVAL_S)
            wall = now()
            elapsed = wall - started

            # Identity first, before anything is read as a measurement.
            alive = read_or(psutil_mod, process.is_running, False)
            current_create = read_or(psutil_mod, process.create_time, None)
            if not alive or current_create is None:
                errors.append(error_record(
                    wall, elapsed, "process_exited",
                    f"pid {target.pid} is gone after {len(raw_samples)} sample(s); "
                    "a run that lost its target is not a shorter successful run",
                ))
                break
            if (process.pid, current_create) != pinned:
                errors.append(error_record(
                    wall, elapsed, "identity_changed",
                    f"pid {target.pid} now reports create_time {current_create!r} "
                    f"but was pinned to {pinned[1]!r}: the pid was reused and this "
                    "is a different process. Refusing to keep sampling it",
                ))
                break

            try:
                root_cpu, root_ram = sample_process_cost(process)
            except psutil_mod.NoSuchProcess as error:
                errors.append(error_record(
                    wall, elapsed, "process_exited",
                    f"{type(error).__name__}: {error} after {len(raw_samples)} sample(s)",
                ))
                break
            except (psutil_mod.AccessDenied, OSError) as error:
                errors.append(error_record(
                    wall, elapsed, "sample_failed", f"{type(error).__name__}: {error}",
                ))
                continue

            children = read_or(psutil_mod, lambda: process.children(recursive=True), None)
            if children is None:
                tree_errors.append(error_record(
                    wall, elapsed, "children_unreadable",
                    "children(recursive=True) failed; this sample's tree total "
                    "covers the root only",
                ))
                children = []
            max_children = max(max_children, len(children))

            tree_cpu, tree_ram = root_cpu, root_ram
            for child in children:
                child_cpu, child_ram = accumulate_child(
                    psutil_mod, child, child_cache, children_seen, tree_errors,
                    elapsed, wall,
                )
                tree_cpu += child_cpu
                tree_ram += child_ram

            root_cpu_series.append(root_cpu)
            root_ram_series.append(root_ram)
            tree_cpu_series.append(tree_cpu)
            tree_ram_series.append(tree_ram)
            raw_samples.append({
                "index": len(raw_samples),
                "elapsed_s": round(elapsed, 3),
                "wall_utc": utc_text(wall),
                "root_cpu_pct": root_cpu,
                "root_rss_mb": root_ram,
                "tree_cpu_pct": tree_cpu,
                "tree_rss_mb": tree_ram,
                "children": len(children),
            })

            if len(raw_samples) % PROGRESS_EVERY_SAMPLES == 0:
                speak(
                    f"  [{int(elapsed):4d}s] root cpu={root_cpu:5.2f}%  "
                    f"ram={root_ram:6.2f}MB   tree cpu={tree_cpu:5.2f}%  "
                    f"ram={tree_ram:6.2f}MB  children={len(children)}"
                )
    except KeyboardInterrupt:
        # Stopping early costs the operator the run, not the measurements: the
        # samples taken are real and worth keeping, and the short run is marked
        # rather than promoted (phase1_profile.py:350-357).
        interrupted = True
        speak("")
        speak("  Stopped early by the operator.")

    ended = now()
    elapsed_s = ended - started

    root = summarise(compute_stats(root_cpu_series), compute_stats(root_ram_series))
    tree = summarise(compute_stats(tree_cpu_series), compute_stats(tree_ram_series))

    if root["cpu_ok"] is None:
        errors.append(error_record(
            ended, elapsed_s, "no_samples",
            "the run produced no usable sample, so there is nothing to compare",
        ))
        cpu_ok = ram_ok = False
    else:
        cpu_ok, ram_ok = root["cpu_ok"], root["ram_ok"]
    errors_ok = not errors

    tree_agrees = (
        tree["cpu_ok"] is not False and tree["ram_ok"] is not False and not tree_errors
    )
    verdict = classify_run(
        cpu_ok, ram_ok, errors_ok, interrupted, requested_minutes, elapsed_s, tree_agrees
    )

    tree.update({
        "gate_applies_to": "root",
        "definition": TREE_DEFINITION,
        "agrees_with_root": tree_agrees,
        "complete": not tree_errors,
        "max_children_seen": max_children,
        "children_seen": [children_seen[key] for key in sorted(children_seen)],
    })

    return {
        "tool": "agent/tools/packaged_profile.py",
        "purpose": (
            "D7 external sample of the packaged GuardianX.exe. One input to the "
            "Phase 1 overhead gate, not the gate itself."
        ),
        "verdict": verdict,
        "verdict_reason": verdict_reason(verdict, requested_minutes, elapsed_s),
        "gate": describe_gate(),
        "metric_definitions": METRIC_DEFINITIONS,
        "target": {
            "exe": str(target.exe),
            "exe_sha256": exe_sha256,
            "exe_size_bytes": exe_size,
            "pid": target.pid,
            "create_time": target.create_time,
            "create_time_utc": utc_text(target.create_time),
            "name": read_or(psutil_mod, process.name, None),
            "ppid": read_or(psutil_mod, process.ppid, None),
            "cmdline": read_or(psutil_mod, process.cmdline, None),
            "identity_pinned_by": "(pid, create_time)",
        },
        "environment": describe_environment(psutil_mod),
        "run": {
            "requested_minutes": requested_minutes,
            "samples_requested": total_seconds,
            "samples_taken": len(raw_samples),
            "samples_discarded": min(DISCARD_SAMPLES, len(raw_samples)),
            "sample_interval_s": SAMPLE_INTERVAL_S,
            "started_utc": utc_text(started),
            "ended_utc": utc_text(ended),
            "elapsed_s": elapsed_s,
            "interrupted": interrupted,
        },
        "root": root,
        "tree": tree,
        "errors": errors,
        "tree_errors": tree_errors,
        "raw_samples": raw_samples,
    }


# Saves a run to disk.
# Takes the report dict and the destination path; returns the path written, or
# raises ReportExistsError.
#
# No overwrite, ever, and no --force to add one. The accepted Phase 0/1 gate
# artifacts live in a folder an operator can easily name by habit, and a tool
# that can replace a file can replace that one.
def write_report(report, out_path):
    path = Path(out_path)
    if path.exists():
        raise ReportExistsError(
            f"{path} already exists and this tool never overwrites an artifact. "
            "Choose another --out path."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return path


# Builds a report for a run that never started.
# Takes the failure reason, the requested minutes, the psutil module and the
# clock; returns the report dict.
def unresolved_report(reason, requested_minutes, psutil_mod, now):
    moment = now()
    return {
        "tool": "agent/tools/packaged_profile.py",
        "purpose": (
            "D7 external sample of the packaged GuardianX.exe. One input to the "
            "Phase 1 overhead gate, not the gate itself."
        ),
        "verdict": "INVALID",
        "verdict_reason": "the process to measure could not be identified; nothing was sampled.",
        "gate": describe_gate(),
        "metric_definitions": METRIC_DEFINITIONS,
        "target": None,
        "environment": describe_environment(psutil_mod),
        "run": {
            "requested_minutes": requested_minutes,
            "samples_requested": int(requested_minutes * 60),
            "samples_taken": 0,
            "samples_discarded": 0,
            "sample_interval_s": SAMPLE_INTERVAL_S,
            "started_utc": utc_text(moment),
            "ended_utc": utc_text(moment),
            "elapsed_s": 0.0,
            "interrupted": False,
        },
        "root": None,
        "tree": None,
        "errors": [error_record(moment, 0.0, "target_unresolved", reason)],
        "tree_errors": [],
        "raw_samples": [],
    }


# Prints a run the way an operator reads it.
# Takes the report dict; returns nothing.
def print_report(report):
    run, target = report["run"], report["target"]
    environment = report["environment"]
    print()
    print("=" * 78)
    print("GuardianX D7 - external sample of the PACKAGED process")
    print("=" * 78)
    if target is not None:
        print(f"  exe            : {target['exe']}")
        print(f"  exe sha256     : {target['exe_sha256']}")
        print(f"  identity       : pid {target['pid']} created {target['create_time_utc']}")
    print(f"  cores          : {environment['cpu_count_logical']} logical / "
          f"{environment['cpu_count_physical']} physical "
          "(cpu_percent is NOT normalised per core)")
    print(f"  window         : {run['started_utc']} -> {run['ended_utc']}  "
          f"({run['elapsed_s']:.1f}s of {run['requested_minutes']} minute(s) requested)")
    print(f"  samples        : {run['samples_taken']} taken, "
          f"{run['samples_discarded']} discarded (warm-up)")
    print(f"  gate           : mean <= {CPU_GATE_PCT}% CPU / mean <= {RAM_GATE_MB}MB RAM, "
          f"minimum {GATE_MIN_MINUTES} minutes")

    for label, block in (("root", report["root"]), ("tree", report["tree"])):
        if block is None or block["cpu"]["mean"] is None:
            print(f"  {label:<14} : no usable samples")
            continue
        print(f"  {label:<14} : CPU mean {block['cpu']['mean']:6.2f}%  "
              f"peak {block['cpu']['peak']:6.2f}%   "
              f"RAM mean {block['ram_mb']['mean']:6.2f}MB  "
              f"peak {block['ram_mb']['peak']:6.2f}MB")

    if report["tree"] is not None:
        print(f"  children seen  : {report['tree']['max_children_seen']} at most; "
              f"tree total is an upper bound (shared pages double-counted)")

    for name, block in (("CPU", "cpu_ok"), ("RAM", "ram_ok")):
        value = (report["root"] or {}).get(block)
        mark = "PASS" if value else "FAIL"
        print(f"  [{mark}] sustained {name} (root process)")
    print(f"  [{'PASS' if not report['errors'] else 'FAIL'}] no sampling errors")

    for error in report["errors"]:
        print(f"    ERROR {error['kind']} at {error['at_elapsed_s']}s: {error['detail']}")
    for error in report["tree_errors"]:
        print(f"    TREE  {error['kind']} at {error['at_elapsed_s']}s: {error['detail']}")

    print()
    print(f"  VERDICT: {report['verdict']} - {report['verdict_reason']}")
    print("  NOTE: this samples COST only. A verdict here is not a Phase 1 gate "
          "result on its own:")
    print("        it must be read with the integrity counts and the keyboard-hook")
    print("        re-registration telemetry recovered from the agent's own log and")
    print("        epoch rows (PHASE2_SESSION_PROMPT.md section 3.5(c)).")


# Entry point. Takes the argument list and the clock callables; returns an int
# exit code.
def main(argv=None, now=time.time, sleep=time.sleep):
    parser = argparse.ArgumentParser(
        description="External CPU/RAM sampler for the packaged GuardianX.exe (D7)",
    )
    parser.add_argument("--exe", default=None,
                        help="path to the packaged executable (default: the installed location)")
    parser.add_argument("--pid", type=int, default=None,
                        help="measure this pid instead of resolving one by executable path")
    parser.add_argument("--minutes", type=float, default=10.0,
                        help=f"sampling duration; under {GATE_MIN_MINUTES} can never pass")
    parser.add_argument("--out", default=None,
                        help="artifact path (default: packaged_profile_<utc>.json here)")
    args = parser.parse_args(argv)

    psutil_mod = load_psutil()
    out_path = Path(args.out) if args.out else default_report_path(now=now)
    exe_path = args.exe
    if exe_path is None and args.pid is None:
        exe_path = str(default_exe_path())

    try:
        target = resolve_target(psutil_mod, exe_path=exe_path, pid=args.pid)
    except TargetError as error:
        report = unresolved_report(str(error), args.minutes, psutil_mod, now)
        print(f"  VERDICT: INVALID - {error}")
        _save(report, out_path)
        return 2

    print("=" * 78)
    print("GuardianX D7 - external sampler")
    print("=" * 78)
    print(f"  target         : pid {target.pid}  {target.exe}")
    print(f"  duration       : {args.minutes} minute(s) at {SAMPLE_INTERVAL_S}s per sample")
    print("  Leave this machine to the operator's normal work. Do not open the")
    print("  agent's Settings window: it is a child process and changes what is")
    print("  being measured.")
    print()

    report = run_sampler(target, args.minutes, psutil_mod, now=now, sleep=sleep, echo=print)
    print_report(report)
    if not _save(report, out_path):
        return 3
    return 0 if report["verdict"] == "PASSED" else 1


# Writes an artifact and says where it went.
# Takes the report dict and the destination; returns True when it was written.
def _save(report, out_path):
    try:
        written = write_report(report, out_path)
    except ReportExistsError as error:
        print(f"  ARTIFACT NOT WRITTEN: {error}")
        return False
    print(f"  artifact       : {written}")
    return True


if __name__ == "__main__":
    sys.exit(main())
