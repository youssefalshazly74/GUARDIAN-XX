"""Phase 8 performance gate sampler -- CPU/RAM of the INSTALLED, frozen GuardianX.exe.

A measurement system whose job is to be able to say FAIL. It never relaunches, re-prioritises or otherwise touches the
target, it fails closed, and a run that is not an official, complete, identity-verified observation of the installed
executable can never print PASS.

Why a new tool (owner directive 2026-10-17, `.claude/phase8/PHASE8_THRESHOLD_DECISION.md`): `agent/tools/phase1_profile.py`
(protected) measures its OWN pid; `agent/tools/packaged_profile.py` (protected, Phase 4.0b) pins RAM 50 MB in constants
that its tests pin, writes JSON only and carries process-tree logic for the retired multi-process design. Both stay
byte-for-byte unchanged.

Acceptance (owner decisions 2026-10-17 and 2026-10-18, RAM limit raised by the owner 2026-11-15; equality PASSES): mean
process CPU <= 2.0 %, mean process resident memory <= 200 MB DECIMAL = 200,000,000 bytes (NOT 200 MiB), continuous
observation >= 600 s. CPU and duration are unchanged from the historical gate. The RAM limit was 100,000,000 bytes until
2026-11-15 (guardianx_redesign_for_claude_code/GATE_DECISION.md).

Metric semantics, taken from `phase1_profile.py` (lines 90, 134-135, 309, 332-376) and kept comparable:
  CPU     `psutil.Process.cpu_percent(interval=None)` of the target; NOT divided by the core count (100 = one logical
          core busy); the counter is primed before the first sample (the first call always returns 0.0); 1 Hz.
  RAM     `memory_info().rss` = the Windows working set. The gate is the mean in BYTES <= 200,000,000 (= rss/1e6 <= 200.0
          decimal MB), compared exactly in integers. The historical tool divided by 1024**2 and called it "MB"; that MiB
          figure is recorded as `mean_ram_mib` for comparison only and is never gated. See METRIC_DEFINITIONS.
  mean    arithmetic mean of the per-sample values after discarding the first DISCARD_SAMPLES (2) samples.
  elapsed monotonic seconds from the start of sampling (CPU counter primed) to the last tick. The historical tool only
          checked the REQUESTED minutes; this one checks the OBSERVED time, because a target can die halfway.
  missing samples are recorded and counted, never averaged away; too many (or a long gap) invalidate the run.

Operator commands (physical host, real session active, a human providing the activity -- never synthetic input):
  python agent/tools/phase8_perf_gate.py preflight --expected-sha256 <hash> --package-manifest <package_files_sha256.txt>
  python agent/tools/phase8_perf_gate.py run --official --expected-sha256 <hash> --package-manifest <package_files_sha256.txt>
         --attest-session-active --attest-human-input --duration-s 630
  python agent/tools/phase8_perf_gate.py verify <run folder> --session-db <COPY of epochs.sqlite>
(--official is refused before any sampling when a requirement is unmet. The GuardianX dashboard must stay visible and not
minimized: a minimized or hidden window has its working set trimmed, so such a run is INCONCLUSIVE.)

Exit codes: 0 PASS | 10 FAIL (a complete valid official run breached a threshold) | 20 INCONCLUSIVE (the run started but is
not a valid complete observation) | 30 ATTACH_FAILED (target not identified; NOTHING was measured) | 40 NOT_OFFICIAL
(diagnostic/synthetic run; indicative only) | 50 VERIFY_MISMATCH | 60 OUTPUT_ERROR | 2 usage error.
"""

import argparse
import csv
import datetime
import decimal
import hashlib
import json
import math
import os
import re
import secrets
import sqlite3
import sys
import time
from collections import namedtuple
from pathlib import Path

# ---- acceptance criteria (owner decision 2026-10-17). Equality PASSES for all three. ------------------------
CPU_GATE_PCT = 2.0
RAM_GATE_BYTES = 200_000_000   # owner decision 2026-11-15: 200 MB DECIMAL (not 200 MiB = 209,715,200 bytes); was 100_000_000 (2026-10-18)
RAM_GATE_MB = RAM_GATE_BYTES / 1e6   # 200.0, for display only; the comparison is done in integer bytes
MIN_DURATION_S = 600.0
LATE_RESYNC_S = 0.5            # a tick this late re-anchors the 1 Hz grid instead of firing back-to-back to catch up
MIN_ACTIVE_EPOCH_FRACTION = 0.4   # verify --session-db: at least this share of the epochs in the window shows input

# ---- sampling ----------------------------------------------------------------------------------------------
SAMPLE_INTERVAL_S = 1.0
DISCARD_SAMPLES = 2            # phase1_profile.py:371-372
PATH_RECHECK_EVERY = 30        # samples between exe-path and child-process re-checks
PROGRESS_EVERY = 30
HASH_CHUNK = 1024 * 1024

# ---- validity criteria (data completeness; they are NOT performance thresholds) ----------------------------
MAX_GAP_S = 5.0                # largest allowed interval between consecutive ticks
MAX_MISSING_FRACTION = 0.02    # missing ticks / all ticks
MAX_CONSECUTIVE_MISSING = 10   # then the target is declared unsampleable
MAX_WALL_MONO_DRIFT_S = 2.0    # wall clock vs monotonic clock divergence (suspend, clock step)

EXPECTED_EXE_NAME = "GuardianX.exe"
SCHEMA_VERSION = 1
INSTALLER_WRITTEN = {"install_id.txt", "unins000.exe", "unins000.dat", "unins000.msg"}   # not part of the package manifest

EXIT_PASS, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_ATTACH_FAILED, EXIT_NOT_OFFICIAL = 0, 10, 20, 30, 40
EXIT_VERIFY_MISMATCH, EXIT_OUTPUT_ERROR, EXIT_USAGE = 50, 60, 2

CSV_COLUMNS = ["idx", "wall_utc", "mono_s", "cpu_pct", "rss_bytes", "private_bytes", "peak_wset_bytes", "threads", "handles",
               "cpu_time_s", "sampler_cpu_pct", "sampler_rss_bytes", "status"]

METRIC_DEFINITIONS = {
    "cpu": ("psutil.Process.cpu_percent(interval=None) of the target, as phase1_profile.py:90. Primed once before the "
            "first sample (the first call returns 0.0), one sample per second. NOT divided by the logical core count: "
            "100 means one logical core fully busy, so the core count is recorded with the figure."),
    "ram": ("psutil.Process.memory_info().rss of the target = the Windows working set. The gate is the mean rss in bytes "
            "<= 200,000,000 (decimal 200 MB, owner decision 2026-11-15; 100 MB before), compared exactly: sum(rss) <= 200,000,000 * "
            "samples. Every RAM figure is reported in decimal MB (rss / 1e6) except `mean_ram_mib` (rss / 1024**2, the "
            "unit phase1_profile.py:90 computed and called 'MB'), which is context only and is never gated."),
    "mean": ("arithmetic mean of the per-sample values after discarding the first 2 samples (warm-up), as "
             "phase1_profile.py:371-376; every sample, the discarded ones included, is in samples.csv."),
    "elapsed": "monotonic seconds from the start of sampling (CPU counter primed) to the last tick.",
    "comparison": ("mean <= limit for CPU and RAM and elapsed >= limit for duration: equality passes (owner decision "
                   "2026-10-17). `strictly_below` is recorded as information only."),
}

Target = namedtuple("Target", "process pid create_time exe sha256")


# Raised when the intended process cannot be identified; nothing is measured. Takes a machine-readable kind and a detail.
class TargetError(Exception):
    def __init__(self, kind, detail):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


# Raised when an output location is unsafe or already used.
class OutputError(Exception):
    pass


# ---- small helpers ---------------------------------------------------------------------------------------

# Canonical, case-folded absolute path (resolves 8.3 short names and symlinks). Takes a path-like value.
def canonical_path(value):
    return os.path.normcase(os.path.realpath(os.path.abspath(str(value))))


# SHA-256 of a file. Takes a path; returns the lower-case hex digest.
def sha256_file(path, chunk=HASH_CHUNK):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                return digest.hexdigest()
            digest.update(block)


# The installed executable's location. Takes the environment mapping; returns a Path.
def installed_exe_path(env=None):
    env = os.environ if env is None else env
    base = env.get("LOCALAPPDATA") or str(Path(os.path.expanduser("~")) / "AppData" / "Local")
    return Path(base) / "Programs" / "GuardianX" / EXPECTED_EXE_NAME


# UTC text for an epoch second. Takes seconds; returns ISO-8601 with microseconds and a Z.
def utc_text(epoch_s):
    return datetime.datetime.fromtimestamp(epoch_s, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# Parses utc_text output back to epoch seconds.
def parse_utc(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()


# Runs a psutil accessor that may fail because a process vanished or is opaque. Returns the value or the fallback.
def read_or(psutil_mod, call, fallback=None):
    try:
        return call()
    except (psutil_mod.NoSuchProcess, psutil_mod.AccessDenied, OSError, AttributeError):
        return fallback


# True when `path` is inside the participant data folder, which holds accepted evidence and user data.
def inside_guardianx_home(path, home=None):
    home = Path(os.path.expanduser("~")) if home is None else Path(home)
    root = canonical_path(home / ".guardianx")
    target = canonical_path(path)
    return target == root or target.startswith(root + os.sep)


# Top-level windows owned by a process. Takes the pid; returns a list of (visible, minimized) pairs. Read-only Win32
# calls (EnumWindows / IsWindowVisible / IsIconic); raises OSError when the platform call is unavailable.
def top_level_windows(pid):
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            found.append((bool(user32.IsWindowVisible(hwnd)), bool(user32.IsIconic(hwnd))))
        return True

    if not user32.EnumWindows(enum_proc(visit), 0):
        raise OSError("EnumWindows failed")
    return found


# Stops the console's QuickEdit mode, because a click in the console freezes the next print() and would stall the
# sampler. Best effort; real providers only. Returns a function that restores the previous console mode, or None.
def disable_console_quick_edit():
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        handle = kernel32.GetStdHandle(-10)                # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(ctypes.c_void_p(handle), ctypes.byref(mode)):
            return None
        kernel32.SetConsoleMode(ctypes.c_void_p(handle), (mode.value & ~0x0040) | 0x0080)   # clear QUICK_EDIT, set EXTENDED
        return lambda: kernel32.SetConsoleMode(ctypes.c_void_p(handle), mode.value)
    except Exception:
        return None


# ---- providers: everything that touches the real world, injectable for tests -----------------------------

# Bundles the clock, sleep, hashing and psutil. Only `Providers.real()` yields a real set; anything built through the
# constructor is synthetic, so a run made with fakes can never be recorded as an official measurement.
class Providers:
    def __init__(self, psutil_mod, monotonic, wall, sleep, hasher, self_pid, windows=None):
        self.windows = windows            # callable(pid) -> [(visible, minimized), ...] or None when not observable
        self.psutil = psutil_mod
        self.monotonic = monotonic
        self.wall = wall
        self.sleep = sleep
        self.hasher = hasher
        self.self_pid = self_pid
        self._real = False

    @property
    def is_real(self):
        return self._real

    @classmethod
    def real(cls):
        import psutil

        made = cls(psutil, time.monotonic, time.time, time.sleep, sha256_file, os.getpid(), windows=top_level_windows)
        made._real = True
        return made


# ---- target resolution ------------------------------------------------------------------------------------

# Identifies the one process to measure. Takes providers, the expected executable path, an optional pid, the optional
# expected SHA-256 and the expected image name (overridable only by tests); returns a Target or raises TargetError
# (kinds: self, wrong_name, no_exe, wrong_path, not_running, ambiguous, unusable, hash_mismatch).
def resolve_target(prov, expected_exe, pid=None, expected_sha256=None, expected_name=EXPECTED_EXE_NAME):
    ps = prov.psutil
    expected = canonical_path(expected_exe)
    if os.path.basename(expected).lower() != expected_name.lower():
        raise TargetError("wrong_name", f"the expected executable must be named {expected_name}, not {expected!r}")
    if not Path(expected).is_file():
        raise TargetError("no_exe", f"{expected} does not exist; install the candidate first")

    if pid is not None:
        if pid == prov.self_pid:
            raise TargetError("self", "refusing to measure the sampler's own process")
        try:
            chosen = ps.Process(pid)
            exe = chosen.exe()
            created = chosen.create_time()
        except (ps.NoSuchProcess, ps.AccessDenied, OSError) as error:
            raise TargetError("unusable", f"pid {pid}: {type(error).__name__}: {error}")
    else:
        candidates, unreadable = [], []
        for process in ps.process_iter():
            if process.pid == prov.self_pid:
                continue
            name = read_or(ps, process.name, None)
            if name is None or name.lower() != expected_name.lower():
                continue
            found = read_or(ps, process.exe, None)
            if found is None:
                unreadable.append(process.pid)
            elif canonical_path(found) == expected:
                candidates.append(process)
        if not candidates and unreadable:
            raise TargetError("access_denied", f"{expected_name} process(es) {sorted(unreadable)} exist but their path cannot be "
                                               "read (a different privilege level?); they cannot be verified, so nothing is measured")
        if not candidates:
            raise TargetError("not_running", f"no process is executing {expected}; start the installed GuardianX first")
        if len(candidates) > 1:
            raise TargetError("ambiguous", f"{len(candidates)} processes execute {expected} "
                                           f"({sorted(p.pid for p in candidates)}); close the extras or pass --pid")
        chosen = candidates[0]
        try:
            exe = chosen.exe()
            created = chosen.create_time()
        except (ps.NoSuchProcess, ps.AccessDenied, OSError) as error:
            raise TargetError("unusable", f"pid {chosen.pid}: {type(error).__name__}: {error}")

    if chosen.pid == prov.self_pid:
        raise TargetError("self", "refusing to measure the sampler's own process")
    if canonical_path(exe) != expected:
        raise TargetError("wrong_path", f"pid {chosen.pid} runs {exe!r}, not the installed {expected!r}")
    digest = prov.hasher(expected)
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise TargetError("hash_mismatch", f"executable SHA-256 is {digest}, expected {expected_sha256.lower()}")
    return Target(chosen, chosen.pid, created, expected, digest)


# Compares the installed folder with the build's package manifest (`sha256sum` format: "<hash>  ./relative/path").
# Files the installer itself writes are ignored. Takes the install folder and the manifest path; returns a list of
# mismatch descriptions (empty = every manifest file is present and identical).
def check_package_manifest(install_dir, manifest_path, hasher=sha256_file):
    problems = []
    for line in Path(manifest_path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        match = re.match(r"^([0-9a-fA-F]{64}) [ *](.+)$", line.strip())     # sha256sum text and binary-mode lines
        if not match:
            problems.append(f"unparseable manifest line: {line[:60]!r}")
            continue
        digest, rel = match.group(1), match.group(2)
        rel = rel.strip().lstrip("*").replace("\\", "/")
        rel = rel[2:] if rel.startswith("./") else rel
        if os.path.basename(rel) in INSTALLER_WRITTEN:
            continue
        path = Path(install_dir) / rel
        if not path.is_file():
            problems.append(f"missing: {rel}")
        elif hasher(path) != digest.lower():
            problems.append(f"differs: {rel}")
    return problems


# ---- statistics (pure functions: also used by `verify`) ---------------------------------------------------

# Nearest-rank percentile. Takes a list of numbers and a percentage; returns a number or None.
def percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(1, math.ceil(pct / 100.0 * len(ordered))) - 1]


# Least-squares slope of y against x. Takes two equal lists; returns the slope or None.
def slope(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom


# Computes every figure of a run from its rows. Takes the parsed rows (idx, mono_s, cpu_pct, rss_bytes, private_bytes,
# cpu_time_s, status) and returns the summary dict; pure and deterministic, shared by the live run and by `verify`.
def summarise(rows, discard=DISCARD_SAMPLES):
    ok = [r for r in rows if r["status"] == "ok"]
    missing = [r for r in rows if r["status"] != "ok"]
    used = [r for r in ok if r["idx"] > discard]
    gaps = [b["mono_s"] - a["mono_s"] for a, b in zip(rows, rows[1:])]
    summary = {
        "ticks": len(rows), "ok_samples": len(ok), "missing_samples": len(missing),
        "missing_fraction": (len(missing) / len(rows)) if rows else None,
        "discarded_warmup": len([r for r in ok if r["idx"] <= discard]), "used_samples": len(used),
        "max_gap_s": max(gaps) if gaps else 0.0,
        "ordering_violations": sum(1 for g in gaps if g <= 0) + sum(1 for a, b in zip(rows, rows[1:]) if b["idx"] != a["idx"] + 1),
        "elapsed_s": rows[-1]["mono_s"] if rows else 0.0,
    }
    keys = ("mean_cpu_pct", "sum_cpu_pct", "peak_cpu_pct", "p95_cpu_pct", "sum_rss_bytes", "mean_rss_bytes", "mean_ram_mb", "mean_ram_mib",
            "peak_ram_mb", "min_ram_mb", "p95_ram_mb", "last_ram_mb", "ram_trend_mb_per_min", "ram_first_third_mean_mb",
            "ram_last_third_mean_mb", "mean_private_mb", "private_trend_mb_per_min", "cpu_crosscheck_pct")
    summary.update({k: None for k in keys})
    if not used:
        return summary
    cpu = [r["cpu_pct"] for r in used]
    rss = [r["rss_bytes"] for r in used]
    mb = [v / 1e6 for v in rss]
    mean_rss = sum(rss) / len(rss)
    exact_cpu = sum((decimal.Decimal(repr(v)) for v in cpu), decimal.Decimal(0))   # the values as recorded, summed exactly
    summary.update(mean_cpu_pct=sum(cpu) / len(cpu), sum_cpu_pct=format(exact_cpu, "f"), peak_cpu_pct=max(cpu), p95_cpu_pct=percentile(cpu, 95),
                   sum_rss_bytes=sum(rss), mean_rss_bytes=mean_rss, mean_ram_mb=mean_rss / 1e6, mean_ram_mib=mean_rss / 1024 ** 2,
                   peak_ram_mb=max(mb), min_ram_mb=min(mb), p95_ram_mb=percentile(mb, 95), last_ram_mb=mb[-1])
    times = [r["mono_s"] for r in used]
    if len(used) > 1:
        summary["ram_trend_mb_per_min"] = (slope(times, mb) or 0.0) * 60.0
    third = max(1, len(mb) // 3)
    summary["ram_first_third_mean_mb"] = sum(mb[:third]) / third
    summary["ram_last_third_mean_mb"] = sum(mb[-third:]) / third
    priv = [(r["mono_s"], r["private_bytes"] / 1e6) for r in used if r.get("private_bytes") not in (None, "")]
    if priv:
        summary["mean_private_mb"] = sum(p for _, p in priv) / len(priv)
        if len(priv) > 1:
            summary["private_trend_mb_per_min"] = (slope([t for t, _ in priv], [p for _, p in priv]) or 0.0) * 60.0
    timed = [r for r in ok if r.get("cpu_time_s") not in (None, "")]
    if len(timed) >= 2 and timed[-1]["mono_s"] > timed[0]["mono_s"]:
        summary["cpu_crosscheck_pct"] = (timed[-1]["cpu_time_s"] - timed[0]["cpu_time_s"]) / (timed[-1]["mono_s"] - timed[0]["mono_s"]) * 100.0
    return summary


# Applies the acceptance criteria. Takes the summary, the validity findings (a list; empty = a complete valid
# observation) and the required duration; returns a dict with each criterion and the outcome 'PASS' | 'FAIL' |
# 'INCONCLUSIVE' with its reason. Equality passes. An invalid run does NOT evaluate the gates at all.
def evaluate(summary, invalid_reasons, min_duration_s=MIN_DURATION_S):
    elapsed = summary.get("elapsed_s") or 0.0
    reasons = list(invalid_reasons)
    if elapsed < min_duration_s:
        reasons.append(f"observed {elapsed:.3f} s < required {min_duration_s:.0f} s")
    if summary.get("mean_cpu_pct") is None:
        reasons.append("no valid samples after the warm-up discard")
    base = {"cpu_limit_pct": CPU_GATE_PCT, "ram_limit_mb": RAM_GATE_MB, "ram_limit_bytes": RAM_GATE_BYTES,
            "min_duration_s": min_duration_s,
            "duration_ok": elapsed >= min_duration_s}
    if reasons:
        base.update(gate_evaluated=False, cpu_ok="not_evaluated", ram_ok="not_evaluated", cpu_strictly_below=None,
                    ram_strictly_below=None, outcome="INCONCLUSIVE", reason="; ".join(reasons))
        return base
    cpu, mb = summary["mean_cpu_pct"], summary["mean_ram_mb"]
    total, count = summary["sum_rss_bytes"], summary["used_samples"]      # exact comparisons: mean <= limit, no rounding
    cpu_total, cpu_cap = decimal.Decimal(summary["sum_cpu_pct"]), decimal.Decimal(repr(CPU_GATE_PCT)) * count
    base.update(gate_evaluated=True, cpu_ok=cpu_total <= cpu_cap, ram_ok=total <= RAM_GATE_BYTES * count,
                cpu_strictly_below=cpu_total < cpu_cap, ram_strictly_below=total < RAM_GATE_BYTES * count)
    if base["cpu_ok"] and base["ram_ok"]:
        base["outcome"] = "PASS"
        base["reason"] = (f"mean CPU {cpu:.3f} % <= {CPU_GATE_PCT}, mean RSS {summary['mean_rss_bytes']:,.0f} bytes = {mb:.3f} MB <= {RAM_GATE_MB:g} MB, "
                          f"observed {elapsed:.1f} s >= {min_duration_s:.0f} s")
    else:
        breaches = []
        if not base["cpu_ok"]:
            breaches.append(f"mean CPU {cpu:.3f} % > {CPU_GATE_PCT}")
        if not base["ram_ok"]:
            breaches.append(f"mean RSS {summary['mean_rss_bytes']:,.0f} bytes = {mb:.3f} MB > {RAM_GATE_MB:g} MB")
        base["outcome"], base["reason"] = "FAIL", "; ".join(breaches)
    return base


# Maps an outcome and run mode to the process exit code. Only an official run can exit 0 or 10.
def exit_code_for(mode, outcome):
    if mode != "official":
        return EXIT_NOT_OFFICIAL
    return {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL}.get(outcome, EXIT_INCONCLUSIVE)


# ---- environment description -------------------------------------------------------------------------------

# Describes the machine the run happened on. Takes the psutil module; returns a dict of facts (no gates).
def describe_environment(psutil_mod):
    # sys.platform / env vars only: the stdlib platform module can shell out to `cmd /c ver` mid-measurement (OI-21).
    env = {"platform": sys.platform, "machine": os.environ.get("PROCESSOR_ARCHITECTURE"), "python": sys.version.split()[0],
           "psutil": getattr(psutil_mod, "__version__", None),
           "logical_cpus": read_or(psutil_mod, lambda: psutil_mod.cpu_count(logical=True)),
           "physical_cpus": read_or(psutil_mod, lambda: psutil_mod.cpu_count(logical=False))}
    getwin = getattr(sys, "getwindowsversion", None)
    if getwin:
        v = getwin()
        env["windows_build"] = f"{v.major}.{v.minor}.{v.build}"
    battery = read_or(psutil_mod, lambda: psutil_mod.sensors_battery())
    env["on_ac_power"] = None if battery is None else getattr(battery, "power_plugged", None)
    freq = read_or(psutil_mod, lambda: psutil_mod.cpu_freq())
    env["cpu_mhz_current"] = None if freq is None else getattr(freq, "current", None)
    return env


# Keeps Windows from suspending the machine while sampling (a sleep would invalidate the run). Best effort; real
# providers only; it does not touch the target. Takes True to hold, False to release; returns the previous state flag.
def hold_system_awake(on):
    try:
        import ctypes

        flags = 0x80000001 if on else 0x80000000          # ES_CONTINUOUS (|ES_SYSTEM_REQUIRED)
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except Exception:                                      # not Windows, or denied: the drift check still catches a suspend
        return False


# ---- the measurement loop ---------------------------------------------------------------------------------

# Writes one CSV row and flushes it. Takes the writer, the stream and the row dict.
def write_row(writer, stream, row):
    writer.writerow(["" if row.get(c) is None else row[c] for c in CSV_COLUMNS])
    stream.flush()


# Samples the target once per interval until `duration_s` of monotonic time has been observed or the run is aborted.
# Never relaunches or alters the target. Takes providers, the Target, the duration, the CSV stream and an optional
# progress callback; returns (rows, abort) where abort is None or a (kind, detail) pair.
def sample_target(prov, target, duration_s, csv_stream, progress=None):
    ps = prov.psutil
    obs = {"child_names": set(), "child_check_failures": 0, "window_snapshots": [], "window_unreadable": 0}
    writer = csv.writer(csv_stream, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    csv_stream.flush()
    me = ps.Process(prov.self_pid)
    process = target.process
    rows, abort, consecutive_missing = [], None, 0
    try:
        process.cpu_percent(interval=None)                   # prime: the first call returns 0.0 by definition
        me.cpu_percent(interval=None)
    except (ps.NoSuchProcess, ps.AccessDenied, OSError) as error:
        return rows, ("cannot_sample", f"could not prime the CPU counter: {type(error).__name__}: {error}"), obs
    mono0, wall0 = prov.monotonic(), prov.wall()
    grid0, idx = mono0, 0
    while True:
        idx += 1
        delay = (grid0 + idx * SAMPLE_INTERVAL_S) - prov.monotonic()
        if delay > 0:
            prov.sleep(delay)
        elif delay < -LATE_RESYNC_S:
            # After a stall restart the 1 Hz grid one interval from now, instead of sampling back-to-back to catch up.
            grid0 = prov.monotonic() + SAMPLE_INTERVAL_S - idx * SAMPLE_INTERVAL_S
            prov.sleep(SAMPLE_INTERVAL_S)
        mono, wall = prov.monotonic(), prov.wall()
        row = {"idx": idx, "mono_s": mono - mono0, "wall_utc": utc_text(wall)}
        drift = (wall - wall0) - (mono - mono0)
        if abs(drift) > MAX_WALL_MONO_DRIFT_S:
            row["status"] = "missing:wall_mono_drift"
            rows.append(row); write_row(writer, csv_stream, row)
            abort = ("wall_mono_drift", f"wall clock and monotonic clock diverged by {drift:.1f} s (suspend or clock change)")
            break
        try:
            # A FRESH handle: psutil caches create_time() on the attached object, so only a new lookup can show PID reuse.
            if process.pid != target.pid or ps.Process(target.pid).create_time() != target.create_time:
                row["status"] = "missing:pid_reused"
                rows.append(row); write_row(writer, csv_stream, row)
                abort = ("pid_reused", f"pid {target.pid} no longer belongs to the process that was attached")
                break
            info = process.memory_info()                         # first: a failure here must not consume the CPU interval
            cpu = process.cpu_percent(interval=None)
            row.update(cpu_pct=cpu, rss_bytes=info.rss, status="ok")
            row["private_bytes"] = getattr(info, "private", None)
            row["peak_wset_bytes"] = getattr(info, "peak_wset", None)
            row["threads"] = read_or(ps, process.num_threads)
            row["handles"] = read_or(ps, process.num_handles)
            times = read_or(ps, process.cpu_times)
            row["cpu_time_s"] = None if times is None else times.user + times.system
            row["sampler_cpu_pct"] = read_or(ps, lambda: me.cpu_percent(interval=None))
            mine = read_or(ps, me.memory_info)
            row["sampler_rss_bytes"] = None if mine is None else mine.rss
            consecutive_missing = 0
        except ps.NoSuchProcess:
            row["status"] = "missing:target_exited"
            rows.append(row); write_row(writer, csv_stream, row)
            abort = ("target_exited", f"pid {target.pid} exited during the run")
            break
        except (ps.AccessDenied, OSError) as error:
            row["status"] = f"missing:{type(error).__name__}"
            consecutive_missing += 1
        rows.append(row)
        write_row(writer, csv_stream, row)
        if consecutive_missing >= MAX_CONSECUTIVE_MISSING:
            abort = ("cannot_sample", f"{consecutive_missing} consecutive samples could not be read")
            break
        if idx % PATH_RECHECK_EVERY == 0:
            exe_now = read_or(ps, process.exe, None)
            if exe_now is not None and canonical_path(exe_now) != canonical_path(target.exe):
                abort = ("path_changed", f"the process now reports {exe_now!r}")
                break
            try:
                for child in process.children(recursive=True):
                    obs["child_names"].add(read_or(ps, child.name, "?"))
            except ps.NoSuchProcess:
                pass                                         # the target itself is gone: the next tick reports it
            except (ps.AccessDenied, OSError):
                obs["child_check_failures"] += 1
        if prov.windows is not None and (idx == 1 or idx % PATH_RECHECK_EVERY == 0):
            try:
                shown = [w for w in prov.windows(target.pid) if w[0] and not w[1]]
                obs["window_snapshots"].append((idx, len(shown)))
            except Exception:
                obs["window_unreadable"] += 1
        if progress and idx % PROGRESS_EVERY == 0:
            progress(idx, row, rows)
        if row["mono_s"] >= duration_s:
            break
    return rows, abort, obs


# Reads the validity findings of a finished run. Takes the summary, the abort pair, the executable hashes, the number
# of ticks a complete run would record and the child-process names seen; returns a list of reasons (empty = valid).
def validity_findings(summary, abort, hash_start, hash_end, expected_ticks, child_names=(), observations=None):
    obs = observations or {}
    findings = []
    if abort:
        findings.append(f"aborted: {abort[0]} ({abort[1]})")
    if summary["ordering_violations"]:
        findings.append(f"{summary['ordering_violations']} duplicated, missing-index or non-monotonic timestamps in the samples")
    if summary["max_gap_s"] > MAX_GAP_S:
        findings.append(f"largest gap between samples {summary['max_gap_s']:.1f} s > {MAX_GAP_S:g} s")
    frac = summary["missing_fraction"]
    if frac is not None and frac > MAX_MISSING_FRACTION:
        findings.append(f"{summary['missing_samples']} of {summary['ticks']} samples missing ({frac * 100:.1f} % > {MAX_MISSING_FRACTION * 100:g} %)")
    if summary["ticks"] < expected_ticks * (1 - MAX_MISSING_FRACTION):
        findings.append(f"only {summary['ticks']} ticks recorded, {expected_ticks} expected")
    if hash_start != hash_end:
        findings.append("the executable's SHA-256 changed during the run")
    if child_names:
        findings.append(f"child process(es) {sorted(child_names)} were present: the root-only measurement may understate the cost")
    if obs.get("child_check_failures"):
        findings.append(f"the child-process check failed {obs['child_check_failures']} time(s): children could not be ruled out")
    snaps = obs.get("window_snapshots") or []
    hidden = [i for i, shown in snaps if shown == 0]
    if hidden:
        findings.append(f"no visible, non-minimized GuardianX window at tick(s) {hidden[:5]}: Windows trims the working set of a "
                        "minimized or hidden window, so RSS would be understated (keep the dashboard open)")
    if obs.get("window_unreadable") and not snaps:
        findings.append("the GuardianX window state could not be read at all")
    cross, mean = summary.get("cpu_crosscheck_pct"), summary.get("mean_cpu_pct")
    if cross is not None and mean is not None and (cross > CPU_GATE_PCT) != (mean > CPU_GATE_PCT):
        findings.append(f"the two CPU measurements disagree across the {CPU_GATE_PCT:g} % limit: sampled mean {mean:.3f} % vs "
                        f"cpu_times {cross:.3f} %")
    return findings


# ---- output folder -----------------------------------------------------------------------------------------

# Builds a unique run id. Takes the wall clock value; returns the id string.
def new_run_id(wall_s):
    return "p8-" + datetime.datetime.fromtimestamp(wall_s, datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)


# Creates the in-progress run folder `<id>.partial`, refusing collisions and the participant data folder. A run killed
# before it can rename the folder stays `.partial`, which is unmistakably unfinished. Returns the new folder Path.
def make_run_dir(parent, run_id, home=None):
    parent = Path(parent)
    if inside_guardianx_home(parent, home):
        raise OutputError(f"refusing to write performance evidence inside the participant data folder: {parent}")
    parent.mkdir(parents=True, exist_ok=True)
    taken = [p.name for p in parent.iterdir() if p.name == run_id or p.name.startswith(run_id + ".")]
    if taken:                                              # a finished run's folder was renamed: it still owns the id
        raise OutputError(f"run id already used by {taken[0]}, nothing was overwritten")
    run_dir = parent / (run_id + ".partial")
    try:
        run_dir.mkdir()
    except FileExistsError:
        raise OutputError(f"run folder already exists, nothing was overwritten: {run_dir}")
    return run_dir


# Writes SHA256SUMS.txt for the given artifacts of one run. Takes the run folder and the file names.
def write_hashes(run_dir, names):
    lines = [f"{sha256_file(Path(run_dir) / n)} *{n}\n" for n in names]
    with open(Path(run_dir) / "SHA256SUMS.txt", "x", encoding="utf-8", newline="") as handle:
        handle.writelines(lines)


def _f(value, digits):
    return "n/a" if value is None else f"{value:.{digits}f}"


# The first two console lines of a run: a different first word for invalid, failed, attach-failed and non-official runs.
def banner(report):
    v = report["verdict"]
    if v == "PASS":
        return "OFFICIAL RESULT: PASS (provisional until `verify --session-db` confirms session coverage)\n" + report["reason"]
    if v == "FAIL":
        return "OFFICIAL RESULT: GATE FAILED\n" + report["reason"]
    if v == "INCONCLUSIVE":
        return "RUN INVALID - NOT A PERFORMANCE RESULT\n" + report["reason"]
    return "NOT AN OFFICIAL MEASUREMENT - numbers are indicative only\n" + report["reason"]


# Renders the human-readable summary. Takes the report dict; returns text (ASCII only).
def render_summary(report):
    m, e, t = report["metrics"], report["evaluation"], report["target"]
    lines = [banner(report), "",
             f"run id        : {report['run_id']}    mode: {report['mode']}    exit code {report['exit_code']}",
             f"target        : pid {t['pid']}  created {t['create_time_utc']}",
             f"executable    : {t['exe_path']}",
             f"exe SHA-256   : {t['sha256_start']}" + ("" if t["sha256_start"] == t["sha256_end"] else f"  (END: {t['sha256_end']} -- CHANGED)"),
             f"sampler SHA   : {report['tool']['sha256']}",
             f"started/ended : {report['started_utc']} / {report['ended_utc']}",
             f"observed      : {m['elapsed_s']:.1f} s monotonic; {m['ticks']} ticks, {m['ok_samples']} ok, {m['missing_samples']} missing, "
             f"{m['discarded_warmup']} warm-up discarded, {m['used_samples']} used",
             "",
             f"mean CPU      : {_f(m['mean_cpu_pct'], 3)} %   limit {e['cpu_limit_pct']} (equality passes)   ok={e['cpu_ok']}",
             f"mean RSS      : {_f(m['mean_rss_bytes'], 0)} bytes = {_f(m['mean_ram_mb'], 3)} MB (decimal)   limit {e['ram_limit_bytes']:,} bytes = {e['ram_limit_mb']:g} MB (equality passes)   ok={e['ram_ok']}",
             f"duration      : {m['elapsed_s']:.1f} s   limit >= {e['min_duration_s']:.0f}   ok={e['duration_ok']}",
             "",
             "diagnostics (no gates): " + ", ".join(f"{k}={_f(m[k], 2)}" for k in
                                                    ("peak_cpu_pct", "p95_cpu_pct", "peak_ram_mb", "p95_ram_mb", "ram_trend_mb_per_min",
                                                     "ram_first_third_mean_mb", "ram_last_third_mean_mb", "mean_private_mb", "mean_ram_mib", "cpu_crosscheck_pct"))]
    lines += [f"WARNING: {w}" for w in report["warnings"]]
    return "\n".join(lines) + "\n"


# ---- the run -----------------------------------------------------------------------------------------------

RunConfig = namedtuple("RunConfig", "expected_exe pid expected_sha256 duration_s out_parent official attest_session "
                                    "attest_human note home package_manifest expected_name")


# Decides the mode of a run: only real providers plus every official requirement can produce 'official'.
# Takes the providers and the config; returns (mode, list of unmet official requirements).
def decide_mode(prov, cfg):
    unmet = []
    if not cfg.official:
        unmet.append("--official was not requested")
    if not prov.is_real:
        unmet.append("synthetic providers (fake clock/psutil) were used")
    if cfg.expected_sha256 is None:
        unmet.append("no --expected-sha256 was supplied")
    if not cfg.package_manifest:
        unmet.append("no --package-manifest was supplied")
    if cfg.duration_s < MIN_DURATION_S:
        unmet.append(f"--duration-s {cfg.duration_s:g} < {MIN_DURATION_S:g}")
    if not cfg.attest_session:
        unmet.append("the operator did not attest that a collection session is active")
    if not cfg.attest_human:
        unmet.append("the operator did not attest that a human provides the activity")
    if cfg.expected_name != EXPECTED_EXE_NAME:
        unmet.append(f"the target image name is not {EXPECTED_EXE_NAME}")
    if canonical_path(cfg.expected_exe) != canonical_path(installed_exe_path()):
        unmet.append("the target is not the installed executable path")
    if not unmet:
        return "official", []
    return ("synthetic" if not prov.is_real else "diagnostic"), unmet


# Performs one complete run and writes its evidence. Takes providers and a RunConfig; returns the report dict with
# 'exit_code' and 'run_dir'. Raises TargetError when the target cannot be attached (no evidence folder is created) and
# OutputError when evidence cannot be written safely.
def run_gate(prov, cfg, progress=None, tool_path=None):
    mode, unmet = decide_mode(prov, cfg)
    target = resolve_target(prov, cfg.expected_exe, cfg.pid, cfg.expected_sha256, cfg.expected_name)
    manifest_problems = []
    if cfg.package_manifest:
        manifest_problems = check_package_manifest(Path(target.exe).parent, cfg.package_manifest, prov.hasher)
        if manifest_problems:
            raise TargetError("package_mismatch", f"{len(manifest_problems)} installed file(s) differ from the package manifest, "
                                                  f"first: {manifest_problems[0]}")
    started_wall = prov.wall()
    run_id = new_run_id(started_wall)
    run_dir = make_run_dir(cfg.out_parent, run_id, cfg.home)
    warnings = []
    if mode != "official":
        warnings.append("NOT AN OFFICIAL MEASUREMENT: " + "; ".join(unmet))
    csv_path = run_dir / "samples.csv"
    aborted, obs = None, {"child_names": set()}
    awake = hold_system_awake(True) if prov.is_real else False
    try:
        with open(csv_path, "x", encoding="utf-8", newline="") as stream:
            try:
                rows, aborted, obs = sample_target(prov, target, cfg.duration_s, stream, progress)
            except KeyboardInterrupt:
                rows, aborted = load_rows(csv_path, tolerate_tail=True), ("interrupted", "interrupted by the operator (Ctrl+C)")
            except Exception as error:      # never let an exception fall through to a passing verdict
                rows, aborted = load_rows(csv_path, tolerate_tail=True), ("internal_error", f"{type(error).__name__}: {error}")
    finally:
        if prov.is_real:
            hold_system_awake(False)
    ended_wall = prov.wall()
    hash_end = prov.hasher(target.exe) if Path(target.exe).is_file() else "unreadable"
    summary = summarise(rows)
    child_names = obs.get("child_names", set())
    findings = validity_findings(summary, aborted, target.sha256, hash_end, int(cfg.duration_s / SAMPLE_INTERVAL_S), child_names, obs)
    evaluation = evaluate(summary, findings, MIN_DURATION_S)
    if mode == "official":
        verdict, reason = evaluation["outcome"], evaluation["reason"]
    else:
        verdict, reason = "NOT_OFFICIAL", f"indicative outcome would be {evaluation['outcome']}: {evaluation['reason']}"
    ce = summary.get("cpu_crosscheck_pct")
    if ce is not None and summary.get("mean_cpu_pct") is not None and abs(ce - summary["mean_cpu_pct"]) > 0.5:
        warnings.append(f"CPU cross-check from cpu_times ({ce:.2f} %) differs from the sampled mean ({summary['mean_cpu_pct']:.2f} %)")
    environment = describe_environment(prov.psutil)
    if environment.get("on_ac_power") is False:
        warnings.append("the machine was on battery power: connect AC power for the official run")
    if summary.get("mean_private_mb") is not None and summary["mean_private_mb"] * 1e6 > RAM_GATE_BYTES and evaluation.get("ram_ok") is True:
        warnings.append(f"mean private bytes {summary['mean_private_mb']:.1f} MB exceed 200 MB although the working set passes (not a gate)")
    exit_code = exit_code_for(mode, evaluation["outcome"])
    tool_file = Path(tool_path or __file__)
    exe_stat = Path(target.exe).stat() if Path(target.exe).is_file() else None
    report = {
        "schema_version": SCHEMA_VERSION, "run_id": run_id, "mode": mode, "official_requirements_unmet": unmet,
        "verdict": verdict, "reason": reason, "exit_code": exit_code, "valid": not findings and evaluation["duration_ok"],
        "started_utc": utc_text(started_wall), "ended_utc": utc_text(ended_wall),
        "tool": {"path": str(tool_file), "sha256": sha256_file(tool_file) if tool_file.is_file() else None},
        "command_line": list(sys.argv), "system_awake_requested": awake,
        "target": {"pid": target.pid, "create_time_utc": utc_text(target.create_time), "exe_path": target.exe,
                   "sha256_start": target.sha256, "sha256_end": hash_end, "expected_sha256": cfg.expected_sha256,
                   "exe_size_bytes": None if exe_stat is None else exe_stat.st_size, "children_seen": sorted(child_names),
                   "package_manifest_checked": bool(cfg.package_manifest)},
        "environment": environment,
        "config": {"interval_s": SAMPLE_INTERVAL_S, "duration_s": cfg.duration_s, "discard_samples": DISCARD_SAMPLES,
                   "max_gap_s": MAX_GAP_S, "max_missing_fraction": MAX_MISSING_FRACTION, "note": cfg.note},
        "thresholds": {"cpu_pct_max": CPU_GATE_PCT, "ram_max_bytes": RAM_GATE_BYTES, "ram_max_mb": RAM_GATE_MB, "ram_unit": "decimal MB (rss/1e6); 200 MB = 200,000,000 bytes",
                       "min_duration_s": MIN_DURATION_S, "equality": "passes"},
        "semantics": METRIC_DEFINITIONS,
        "attestations": {"session_active": cfg.attest_session, "human_input": cfg.attest_human,
                         "session_coverage_verified": False},
        "observations": {"child_check_failures": obs.get("child_check_failures", 0), "window_snapshots": obs.get("window_snapshots", []),
                         "window_unreadable": obs.get("window_unreadable", 0)},
        "metrics": summary, "evaluation": evaluation, "validity_findings": findings, "warnings": warnings,
        "files": ["samples.csv", "report.json", "summary.txt"],
    }
    try:
        with open(run_dir / "report.json", "x", encoding="utf-8", newline="") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
        with open(run_dir / "summary.txt", "x", encoding="utf-8", newline="") as handle:
            handle.write(render_summary(report))
        write_hashes(run_dir, report["files"])
    except OSError as error:
        raise OutputError(f"could not write the evidence files ({error}); the folder {run_dir} stays '.partial' and is invalid")
    final_dir = run_dir.with_name(f"{run_id}.{verdict}")
    try:
        run_dir.rename(final_dir)
    except OSError:
        final_dir = run_dir
        report["warnings"].append("the run folder could not be renamed from .partial; its report.json is still complete")
    report["run_dir"] = str(final_dir)
    return report


# Parses samples.csv into row dicts. Takes the path; returns the list (numeric fields converted, '' -> None).
def load_rows(csv_path, tolerate_tail=False):
    rows = []
    with open(csv_path, "r", encoding="utf-8", newline="") as handle:
        records = list(csv.DictReader(handle))
    for position, rec in enumerate(records):
        def num(key, cast=float):
            value = rec.get(key)
            return None if value in (None, "") else cast(value)
        try:
            if rec.get("status") in (None, ""):
                raise ValueError("truncated row")
            rows.append({"idx": int(rec["idx"]), "mono_s": float(rec["mono_s"]), "wall_utc": rec["wall_utc"],
                         "cpu_pct": num("cpu_pct"), "rss_bytes": num("rss_bytes", int), "private_bytes": num("private_bytes", int),
                         "cpu_time_s": num("cpu_time_s"), "status": rec["status"]})
        except (ValueError, TypeError, KeyError):
            if tolerate_tail and position == len(records) - 1:
                break                              # a row cut short by Ctrl+C or a kill: drop it, keep the rest
            raise
    return rows


# ---- verify ------------------------------------------------------------------------------------------------

# Independently recomputes a run from its files. Takes the run folder and an optional COPY of the SQLite buffer;
# returns (ok, findings, confirmed) where `confirmed` is True only when the session coverage was checked and passed.
def verify_run(run_dir, session_db=None, home=None):
    run_dir = Path(run_dir)
    findings = []
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    sums = {}
    for line in (run_dir / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition(" *")
        sums[name] = digest
    for name in report["files"]:
        if name not in sums:
            findings.append(f"{name} is not listed in SHA256SUMS.txt")
        elif sha256_file(run_dir / name) != sums[name]:
            findings.append(f"{name} does not match its recorded SHA-256")
    rows = load_rows(run_dir / "samples.csv")
    summary = summarise(rows)
    for key, value in summary.items():
        recorded = report["metrics"].get(key)
        if isinstance(value, float) or isinstance(recorded, float):
            if value is None or recorded is None or not math.isclose(value, recorded, rel_tol=1e-9, abs_tol=1e-9):
                findings.append(f"metric {key}: recomputed {value!r} != report {recorded!r}")
        elif value != recorded:
            findings.append(f"metric {key}: recomputed {value!r} != report {recorded!r}")
    expected_ticks = int(report["config"]["duration_s"] / SAMPLE_INTERVAL_S)
    aborted = next((f for f in report["validity_findings"] if f.startswith("aborted:")), None)
    children = tuple(report["target"].get("children_seen", []))
    recomputed = evaluate(summary, validity_findings(summary, None if aborted is None else ("recorded", aborted),
                                                     report["target"]["sha256_start"], report["target"]["sha256_end"],
                                                     expected_ticks, children, report.get("observations")))
    if not run_dir.name.endswith("." + str(report["verdict"])):
        findings.append(f"the folder name {run_dir.name!r} does not end in the recorded verdict {report['verdict']!r}")
    if report["exit_code"] != exit_code_for(report["mode"], recomputed["outcome"]):
        findings.append(f"exit code {report['exit_code']} does not match mode {report['mode']!r} and outcome {recomputed['outcome']!r}")
    if report["valid"] != recomputed["gate_evaluated"]:
        findings.append("the recorded 'valid' flag does not match the recomputed validity")
    if recomputed["outcome"] != report["evaluation"]["outcome"]:
        findings.append(f"outcome recomputed {recomputed['outcome']} != report {report['evaluation']['outcome']}")
    if report["mode"] != "official" and report["verdict"] != "NOT_OFFICIAL":
        findings.append("a non-official run carries a verdict other than NOT_OFFICIAL")
    if report["mode"] == "official" and report["verdict"] != report["evaluation"]["outcome"]:
        findings.append("the official verdict differs from the evaluated outcome")
    confirmed = False
    if session_db is not None:
        coverage = check_session_coverage(session_db, report, home)
        findings.extend(coverage)
        confirmed = not [c for c in coverage if not c.startswith("NOTE:")]
    return (not [f for f in findings if not f.startswith("NOTE:")]), findings, confirmed


# Checks, on a COPY of the buffer, that one session covered the whole sampled window without a gap (a Pause or an End
# would show as an epoch gap) and that the hooks recorded input in a fair share of the epochs. Epochs the collector
# quarantined (rejected_epochs) still prove the session was running: they close a gap and are reported as a NOTE.
# Takes the copy's path and the report; returns findings (strings starting 'NOTE:' are information, not failures).
def check_session_coverage(db_copy, report, home=None):
    if inside_guardianx_home(db_copy, home):
        return [f"refusing to open {db_copy}: pass a COPY of the buffer, not the live participant database"]
    start, end = parse_utc(report["started_utc"]) * 1000, parse_utc(report["ended_utc"]) * 1000
    try:
        con = sqlite3.connect("file:" + Path(db_copy).as_posix() + "?mode=ro", uri=True)
        try:
            sessions = con.execute("select session_id, started_at_ms, ended_at_ms from local_sessions").fetchall()
            covering = [s for s in sessions if s[1] <= start + 2000 and (s[2] is None or s[2] >= end - 2000)]
            if not covering:
                return ["no session in the buffer copy spans the whole measured window"]
            epochs = con.execute("select epoch_start_wall_ms, epoch_end_wall_ms, typing_wpm, click_rate_single, click_rate_double, scroll_px_s "
                                 "from epochs where session_id=? order by epoch_start_wall_ms", (covering[0][0],)).fetchall()
            rejected = con.execute("select epoch_start_wall_ms, epoch_end_wall_ms from rejected_epochs where session_id=?",
                                   (covering[0][0],)).fetchall()
        finally:
            con.close()
    except sqlite3.Error as error:
        return [f"could not read the buffer copy ({type(error).__name__}: {error}); was it copied together with its -wal file?"]
    found = []
    inside = [e for e in epochs if e[0] is not None and e[1] is not None and e[1] >= start and e[0] <= end]
    bad = [r for r in rejected if r[0] is not None and r[1] is not None and r[1] >= start and r[0] <= end]
    if not inside:
        return ["the session has no epochs inside the measured window"]
    if bad:
        found.append(f"NOTE: {len(bad)} epoch(s) in the window were quarantined by the collector (rejected_epochs)")
    spans = sorted([(e[0], e[1]) for e in inside] + [(r[0], r[1]) for r in bad])
    if (spans[0][0] - start) > 65_000:
        found.append("the first epoch starts more than 65 s after the measurement began")
    for a, b in zip(spans, spans[1:]):
        if b[0] - a[1] > 2000:
            found.append(f"gap of {(b[0] - a[1]) / 1000:.1f} s between consecutive epochs (a Pause or an interruption?)")
    if (end - spans[-1][1]) > 65_000:
        found.append("the last epoch ends more than 65 s before the measurement ended")
    active = [e for e in inside if (e[2] or 0) > 0 or (e[3] or 0) > 0 or (e[4] or 0) > 0 or (e[5] or 0) > 0]
    if len(active) < MIN_ACTIVE_EPOCH_FRACTION * len(inside):
        found.append(f"only {len(active)} of {len(inside)} epochs recorded any typing, click or scroll "
                     f"(< {MIN_ACTIVE_EPOCH_FRACTION:.0%}): the hooks may be dead or the operator inactive")
    return found


# ---- command line ------------------------------------------------------------------------------------------

def _positive_finite(text):
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than 0")
    return value


def build_parser():
    parser = argparse.ArgumentParser(prog="phase8_perf_gate", description="Phase 8 performance gate sampler for the installed GuardianX.exe",
                                     epilog="Official limits: mean CPU <= 2.0 %%, mean RSS <= 200,000,000 bytes (200 MB decimal, not MiB), "
                                            ">= 600 s observed; equality passes. Exit codes: 0 PASS, 10 FAIL, 20 INCONCLUSIVE, "
                                            "30 ATTACH_FAILED, 40 NOT_OFFICIAL, 50 VERIFY_MISMATCH, 60 OUTPUT_ERROR, 2 usage.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "run"):
        p = sub.add_parser(name, help="attach check only (writes nothing)" if name == "preflight" else "measure the installed GuardianX.exe")
        p.add_argument("--exe", default=None, help="expected executable path (default: %%LOCALAPPDATA%%\\Programs\\GuardianX\\GuardianX.exe)")
        p.add_argument("--pid", type=int, default=None, help="measure this pid (still verified against the expected path and hash)")
        p.add_argument("--expected-sha256", default=None, help="SHA-256 of the final candidate's GuardianX.exe (required for --official)")
        p.add_argument("--package-manifest", default=None, help="the build's package_files_sha256.txt: every installed file must match it")
        if name == "run":
            p.add_argument("--official", action="store_true", help="request an official measurement (every requirement is enforced)")
            p.add_argument("--attest-session-active", action="store_true", help="operator attests a real collection session is active for the whole run")
            p.add_argument("--attest-human-input", action="store_true", help="operator attests real human keyboard/mouse/idle activity, no injected input")
            p.add_argument("--duration-s", type=_positive_finite, default=MIN_DURATION_S, help="observation length in seconds (official: >= 600)")
            p.add_argument("--out-dir", default=None, help="parent folder for the run folder (default: .claude/phase8/runs); never ~/.guardianx")
            p.add_argument("--note", default="", help="free text stored in the report (machine, power plan, operator, window state)")
    v = sub.add_parser("verify", help="recompute a finished run from its raw samples")
    v.add_argument("run_dir")
    v.add_argument("--session-db", default=None, help="a COPY of epochs.sqlite: checks one session covered the whole window")
    return parser


# Entry point. Takes argv and optional providers (tests); returns the process exit code.
def main(argv=None, prov=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    if args.command == "verify":
        try:
            ok, findings, confirmed = verify_run(args.run_dir, args.session_db)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
            print(f"VERIFY MISMATCH:\n  the run folder could not be verified ({type(error).__name__}: {error})")
            return EXIT_VERIFY_MISMATCH
        if not ok:
            print("VERIFY MISMATCH:\n  " + "\n  ".join(findings))
            return EXIT_VERIFY_MISMATCH
        print("".join(f"{f}\n" for f in findings if f.startswith("NOTE:")) + "VERIFY: the report is consistent with its raw samples and hashes."
              + ("\nSESSION COVERAGE: confirmed -- the result is final." if confirmed
                 else "\nSESSION COVERAGE: NOT CHECKED -- an official PASS stays provisional until --session-db passes."))
        return 0
    prov = prov or Providers.real()
    exe = Path(args.exe) if args.exe else installed_exe_path()
    sha = args.expected_sha256.lower() if args.expected_sha256 else None
    if sha is not None and (len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha)):
        print("ERROR: --expected-sha256 must be 64 hex characters", file=sys.stderr)
        return EXIT_USAGE
    if args.command == "preflight":
        try:
            target = resolve_target(prov, exe, args.pid, sha)
            problems = check_package_manifest(Path(target.exe).parent, args.package_manifest, prov.hasher) if args.package_manifest else []
        except TargetError as error:
            print(f"ATTACH_FAILED ({error.kind}): {error.detail}\nNothing was measured; this is NOT a performance result.")
            return EXIT_ATTACH_FAILED
        if problems:
            print(f"ATTACH_FAILED (package_mismatch): {len(problems)} installed file(s) differ from the manifest, first: {problems[0]}")
            return EXIT_ATTACH_FAILED
        print(f"OK: pid {target.pid} created {utc_text(target.create_time)}\n    exe {target.exe}\n    sha256 {target.sha256}"
              + ("" if sha else "\n    (no --expected-sha256 given: an official run requires it)")
              + ("\n    package manifest: every listed file matches" if args.package_manifest else ""))
        if prov.windows is not None:
            try:
                wins = prov.windows(target.pid)
                shown = [w for w in wins if w[0] and not w[1]]
                print(f"    windows: {len(wins)} top-level, {len(shown)} visible and not minimized"
                      + ("" if shown else "  <-- NO usable window: an official run would be INCONCLUSIVE; open the GuardianX dashboard"))
            except Exception as error:
                print(f"    windows: could not be read ({type(error).__name__}: {error})")
        return 0
    out_parent = Path(args.out_dir) if args.out_dir else Path(__file__).resolve().parents[2] / ".claude" / "phase8" / "runs"
    cfg = RunConfig(exe, args.pid, sha, args.duration_s, out_parent, args.official, args.attest_session_active,
                    args.attest_human_input, args.note, None, args.package_manifest, EXPECTED_EXE_NAME)
    if args.official:                                  # fail fast: never spend ten minutes on a run that cannot be official
        mode, unmet = decide_mode(prov, cfg)
        if mode != "official":
            print("OFFICIAL RUN REFUSED BEFORE SAMPLING - nothing was measured:\n  " + "\n  ".join(unmet), file=sys.stderr)
            return EXIT_USAGE

    def progress(idx, row, rows):
        ok = [r for r in rows if r["status"] == "ok" and r["idx"] > DISCARD_SAMPLES]
        mean_cpu = sum(r["cpu_pct"] for r in ok) / len(ok) if ok else 0.0
        miss = sum(1 for r in rows if r["status"] != "ok")
        print(f"  t={row['mono_s']:5.0f}/{args.duration_s:.0f}s  cpu_mean={mean_cpu:.2f}%  rss={_f(None if row.get('rss_bytes') is None else row['rss_bytes'] / 1e6, 1)}MB  missing={miss}", flush=True)

    restore_console = disable_console_quick_edit() if prov.is_real else None
    try:
        report = run_gate(prov, cfg, progress)
    except KeyboardInterrupt:
        print("INTERRUPTED before a run could be recorded - NOT A PERFORMANCE RESULT (an unfinished '.partial' folder may remain)")
        return EXIT_INCONCLUSIVE
    except TargetError as error:
        print(f"ATTACH FAILED - NOTHING WAS MEASURED ({error.kind}): {error.detail}\nThis is NOT a performance result.")
        return EXIT_ATTACH_FAILED
    except OutputError as error:
        print(f"OUTPUT ERROR: {error}", file=sys.stderr)
        return EXIT_OUTPUT_ERROR
    finally:
        if restore_console:
            restore_console()
    print(render_summary(report))
    print(f"evidence: {report['run_dir']}\nSHA256SUMS.txt sha256: {sha256_file(Path(report['run_dir']) / 'SHA256SUMS.txt')}  (note this value)")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
