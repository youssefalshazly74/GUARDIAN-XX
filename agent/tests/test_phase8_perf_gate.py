"""Tests for the Phase 8 performance gate sampler (`agent/tools/phase8_perf_gate.py`).

Passing these tests is NOT a performance result. Every test drives the sampler against a FAKE psutil and an
INJECTED clock (so nothing waits ten minutes and no packaged exe is needed), except one clearly labelled self-test
that points the REAL psutil at a harmless child process to check units and process-identity plumbing. A run made with
any fake is recorded as 'synthetic' and can never print PASS; the tests prove that too.

Requirements are derived from the owner's Phase 8 directives (2026-10-17, and 2026-10-18 for the unit) and the
historical profiler (`phase1_profile.py:90,134-135,309,332-376`), never from running the tool and copying its output:
CPU mean <= 2.0 %, RAM mean <= 200,000,000 bytes (200 MB DECIMAL, not 200 MiB; 100,000,000 until the owner's decision of
2026-11-15), duration >= 600 s, equality passes.
"""

import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import types
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO / "agent" / "tools" / "phase8_perf_gate.py"
MIB = 1024 ** 2


def load_tool():
    spec = importlib.util.spec_from_file_location("phase8_perf_gate_under_test", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


T = load_tool()


# ----------------------------------------------------------------------------------------------- fakes
class NoSuchProcess(Exception):
    pass


class AccessDenied(Exception):
    pass


class FakeClock:
    """Monotonic + wall clock that only move when the sampler sleeps. `ticks` counts sleeps (= sampling ticks)."""

    def __init__(self):
        self.m, self.w, self.ticks, self.on_sleep = 5000.0, 1_790_000_000.0, 0, None

    def mono(self):
        return self.m

    def wall(self):
        return self.w

    def sleep(self, dt):
        self.ticks += 1
        if self.on_sleep:
            self.on_sleep(self, dt)
        self.m += dt
        self.w += dt


class Mem:
    def __init__(self, rss):
        self.rss, self.private, self.peak_wset = rss, rss - MIB, rss + MIB


class Times:
    def __init__(self, t):
        self.user, self.system = t, 0.0


class FakeProc:
    def __init__(self, ps, pid, name="GuardianX.exe", exe=None, create=1_789_999_000.0):
        self.ps, self.pid, self._name, self._exe, self._create = ps, pid, name, exe, create
        self.cpu_calls = 0
        self.cpu_acc = 0.0           # cumulative CPU seconds, consistent with what cpu_percent reported (1 s per tick)
        self.cpu_fn = lambda tick: 0.5
        self.rss_fn = lambda tick: 60 * MIB
        self.fail = {}           # method name -> function(tick) -> exception or None
        self.kids = []

    def _maybe(self, method):
        rule = self.fail.get(method)
        exc = rule(self.ps.clock.ticks) if rule else None
        if exc is not None:
            raise exc

    def name(self):
        self._maybe("name")
        return self._name

    def exe(self):
        self._maybe("exe")
        return self._exe

    def create_time(self):
        self._maybe("create_time")
        return self._create

    def cpu_percent(self, interval=None):
        self.cpu_calls += 1
        if self.cpu_calls == 1:
            return 0.0           # the priming call, by definition
        self._maybe("cpu_percent")
        v = self.cpu_fn(self.ps.clock.ticks)
        if isinstance(v, Exception):
            raise v
        self.cpu_acc += v / 100.0
        return v

    def memory_info(self):
        self._maybe("memory_info")
        return Mem(self.rss_fn(self.ps.clock.ticks))

    def num_threads(self):
        return 12

    def num_handles(self):
        self._maybe("num_handles")
        return 300

    def cpu_times(self):
        return Times(self.cpu_acc)

    def children(self, recursive=False):
        return list(self.kids)


class FakePsutil:
    NoSuchProcess = NoSuchProcess
    AccessDenied = AccessDenied
    __version__ = "fake-1.0"

    def __init__(self, clock):
        self.clock = clock
        self.procs = {}

    def add(self, proc):
        self.procs[proc.pid] = proc
        return proc

    def Process(self, pid):
        if pid not in self.procs:
            raise NoSuchProcess(pid)
        return self.procs[pid]

    def process_iter(self):
        return list(self.procs.values())

    def cpu_count(self, logical=True):
        return 8 if logical else 4

    def sensors_battery(self):
        return None

    def cpu_freq(self):
        return None

    def cpu_percent(self, interval=None):
        return 3.0


class World:
    """One fake machine: an 'installed' GuardianX.exe on disk, a clock, a fake psutil, providers, and a sampler pid."""

    def __init__(self, tmp_path, content=b"MZ-fake-guardianx-exe"):
        self.tmp = tmp_path
        self.exe = tmp_path / "Programs" / "GuardianX" / "GuardianX.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(content)
        self.sha = hashlib.sha256(content).hexdigest()
        self.clock = FakeClock()
        self.ps = FakePsutil(self.clock)
        self.sampler_pid = 4242
        self.ps.add(FakeProc(self.ps, self.sampler_pid, name="python.exe", exe=str(Path(sys.executable))))
        self.target = self.ps.add(FakeProc(self.ps, 1001, exe=str(self.exe)))
        self.manifest = tmp_path / "package_files_sha256.txt"
        self.manifest.write_text(f"{self.sha}  ./GuardianX.exe\n", encoding="utf-8")
        self.hash_calls = 0
        self.hash_fn = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
        self.prov = T.Providers(self.ps, self.clock.mono, self.clock.wall, self.clock.sleep, lambda p: self.hash_fn(p), self.sampler_pid)
        self.home = tmp_path / "fakehome"
        self.home.mkdir()

    def cfg(self, **kw):
        base = dict(expected_exe=self.exe, pid=None, expected_sha256=self.sha, duration_s=600.0, out_parent=self.tmp / "runs",
                    official=True, attest_session=True, attest_human=True, note="test", home=self.home,
                    package_manifest=self.manifest, expected_name="GuardianX.exe")
        base.update(kw)
        return T.RunConfig(**base)

    def run(self, **kw):
        return T.run_gate(self.prov, self.cfg(**kw), tool_path=TOOL_PATH)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def make_rows(n, cpu=1.0, rss=60 * MIB, start_idx=1):
    return [{"idx": start_idx + i, "mono_s": float(start_idx + i), "wall_utc": "x", "cpu_pct": cpu if not callable(cpu) else cpu(i),
             "rss_bytes": int(rss if not callable(rss) else rss(i)), "private_bytes": int(rss - MIB) if not callable(rss) else None,
             "cpu_time_s": None, "status": "ok"} for i in range(n)]


def official_ready(world):
    """Test-only: mark the providers as the real thing so the OFFICIAL decision logic can be exercised with fakes."""
    world.prov._real = True
    T_installed = lambda env=None: world.exe
    return T_installed


# ======================================================================================= metric and gate logic
@pytest.mark.parametrize("cpu, expected", [(1.999999, "PASS"), (2.0, "PASS"), (2.0000001, "FAIL"), (5.0, "FAIL")])
def test_cpu_gate_boundary_equality_passes_and_the_smallest_excess_fails(cpu, expected):
    rows = make_rows(600, cpu=cpu)
    result = T.evaluate(T.summarise(rows), [])
    assert result["outcome"] == expected
    assert result["cpu_strictly_below"] == (cpu < 2.0)


LIMIT = 200_000_000          # the owner's 200 MB (2026-11-15), decimal, typed here independently of the tool's constant


@pytest.mark.parametrize("rss, expected", [
    (LIMIT - 1, "PASS"), (LIMIT, "PASS"), (LIMIT + 1, "FAIL"),
    (199_229_440, "PASS"),                   # 190 MiB: under the decimal limit
    (200 * MIB - 1, "FAIL"), (200 * MIB, "FAIL"),   # 200 MiB = 209,715,200 bytes is OVER 200 MB: a MiB gate would pass it
    (201 * MIB, "FAIL"), (60_000_000, "PASS")])
def test_ram_gate_boundary_is_exactly_200_000_000_bytes_and_equality_passes(rss, expected):
    summary = T.summarise(make_rows(600, rss=rss))
    result = T.evaluate(summary, [])
    assert result["outcome"] == expected
    assert result["ram_ok"] is (rss <= LIMIT) and result["ram_strictly_below"] is (rss < LIMIT)
    assert summary["mean_ram_mb"] == pytest.approx(rss / 1e6) and summary["mean_rss_bytes"] == rss
    assert summary["mean_ram_mib"] == pytest.approx(rss / MIB)           # information only


def test_ram_gate_compares_the_exact_mean_not_a_rounded_one():
    # 598 used samples alternating LIMIT+1 / LIMIT-1: the mean is exactly LIMIT -> passes; one byte more in total -> fails.
    at_limit = T.summarise(make_rows(600, rss=lambda i: LIMIT + 1 if i % 2 == 0 else LIMIT - 1))
    assert at_limit["sum_rss_bytes"] == LIMIT * at_limit["used_samples"] and at_limit["mean_rss_bytes"] == LIMIT
    assert T.evaluate(at_limit, [])["outcome"] == "PASS"
    one_over = T.summarise(make_rows(600, rss=lambda i: LIMIT if i == 599 else (LIMIT + 1 if i % 2 == 0 else LIMIT - 1)))
    assert one_over["sum_rss_bytes"] == LIMIT * one_over["used_samples"] + 1
    result = T.evaluate(one_over, [])
    assert result["outcome"] == "FAIL" and result["ram_ok"] is False and "bytes" in result["reason"]
    one_under = T.summarise(make_rows(600, rss=lambda i: LIMIT - 1 if i == 599 else (LIMIT + 1 if i % 2 == 0 else LIMIT - 1)))
    assert T.evaluate(one_under, [])["outcome"] == "PASS"


def test_ram_is_reported_in_decimal_megabytes_without_a_contradictory_warning():
    rss = int(199.9 * MIB)                                 # 209.610 decimal MB: over the owner's limit
    s = T.summarise(make_rows(600, rss=rss))
    result = T.evaluate(s, [])
    assert result["outcome"] == "FAIL" and "MB" in result["reason"] and "MiB" not in result["reason"]
    assert result["ram_limit_bytes"] == LIMIT and result["ram_limit_mb"] == 200.0
    assert not [k for k in result if "decimal" in k]                         # the retired MiB-vs-MB flag is gone
    assert not [k for k in s if k.endswith("_mib") and k != "mean_ram_mib"]   # only one MiB figure, labelled information


def test_duration_exactly_600_passes_599_999_is_inconclusive_never_fail():
    ok = T.summarise(make_rows(600))                       # last tick at 600.0 s
    assert ok["elapsed_s"] == 600.0 and T.evaluate(ok, [])["outcome"] == "PASS"
    short = T.summarise(make_rows(600))
    short["elapsed_s"] = 599.999
    r = T.evaluate(short, [])
    assert r["outcome"] == "INCONCLUSIVE" and not r["duration_ok"] and "599.999" in r["reason"]


def test_warmup_samples_are_discarded_from_the_mean_like_the_historical_tool():
    rows = make_rows(600, cpu=lambda i: {0: 9.0, 1: 9.0}.get(i, 1.0))          # two big first samples, then 1.0
    s = T.summarise(rows)
    assert s["discarded_warmup"] == 2 and s["used_samples"] == 598 and s["mean_cpu_pct"] == pytest.approx(1.0)
    # the arithmetic of the discard itself: [9, 9, 1, 3] -> mean(1, 3) = 2.0 exactly, which PASSES
    four = T.summarise(make_rows(4, cpu=lambda i: [9.0, 9.0, 1.0, 3.0][i]))
    assert four["mean_cpu_pct"] == 2.0 and four["used_samples"] == 2


def test_no_samples_and_only_warmup_samples_are_inconclusive():
    for rows in ([], make_rows(2)):
        s = T.summarise(rows)
        r = T.evaluate(s, [])
        assert r["outcome"] == "INCONCLUSIVE" and r["cpu_ok"] == "not_evaluated" and r["gate_evaluated"] is False
    assert T.summarise([])["mean_cpu_pct"] is None


def test_missing_samples_are_counted_never_averaged_away():
    rows = make_rows(600, cpu=1.0)
    for i in (10, 20, 30):
        rows[i].update(status="missing:AccessDenied", cpu_pct=None, rss_bytes=None, private_bytes=None)
    s = T.summarise(rows)
    assert s["missing_samples"] == 3 and s["ok_samples"] == 597 and s["used_samples"] == 595
    assert T.validity_findings(s, None, "a", "a", 600) == []                # 0.5 % <= 2 %


@pytest.mark.parametrize("missing, valid", [(12, True), (13, False)])      # 2 % of 600 = 12
def test_missing_fraction_boundary(missing, valid):
    rows = make_rows(600)
    for i in range(missing):
        rows[5 + i * 3].update(status="missing:OSError", cpu_pct=None, rss_bytes=None, private_bytes=None)
    findings = T.validity_findings(T.summarise(rows), None, "a", "a", 600)
    assert (findings == []) is valid


@pytest.mark.parametrize("gap, valid", [(5.0, True), (5.001, False), (30.0, False)])
def test_gap_boundary(gap, valid):
    rows = make_rows(600)
    for r in rows[300:]:
        r["mono_s"] += gap - 1.0
    s = T.summarise(rows)
    assert (T.validity_findings(s, None, "a", "a", 600) == []) is valid


def test_duplicated_and_nonmonotonic_timestamps_invalidate_the_run():
    rows = make_rows(600)
    rows[100]["mono_s"] = rows[99]["mono_s"]                  # duplicate
    assert any("non-monotonic" in f for f in T.validity_findings(T.summarise(rows), None, "a", "a", 600))
    rows = make_rows(600)
    rows[200]["mono_s"] = 50.0                                # goes backwards
    assert T.summarise(rows)["ordering_violations"] >= 1
    rows = make_rows(600)
    rows[300]["idx"] = 999                                    # index jump
    assert T.summarise(rows)["ordering_violations"] >= 1


def test_invalid_run_with_an_over_threshold_mean_is_inconclusive_not_fail_and_gates_are_not_evaluated():
    s = T.summarise(make_rows(600, cpu=50.0, rss=500 * MIB))
    r = T.evaluate(s, ["aborted: target_exited (pid 1 exited during the run)"])
    assert r["outcome"] == "INCONCLUSIVE" and r["cpu_ok"] == "not_evaluated" and r["ram_ok"] == "not_evaluated"


@pytest.mark.parametrize("mode, outcome, code", [("official", "PASS", 0), ("official", "FAIL", 10), ("official", "INCONCLUSIVE", 20),
                                                 ("diagnostic", "PASS", 40), ("synthetic", "PASS", 40), ("synthetic", "FAIL", 40)])
def test_exit_codes_are_distinct_and_only_official_runs_can_pass_or_fail(mode, outcome, code):
    assert T.exit_code_for(mode, outcome) == code
    assert len({T.EXIT_PASS, T.EXIT_FAIL, T.EXIT_INCONCLUSIVE, T.EXIT_ATTACH_FAILED, T.EXIT_NOT_OFFICIAL,
                T.EXIT_VERIFY_MISMATCH, T.EXIT_OUTPUT_ERROR, T.EXIT_USAGE}) == 8


def test_acceptance_constants_are_the_owner_decision_and_the_protected_tools_are_untouched():
    assert (T.CPU_GATE_PCT, T.RAM_GATE_BYTES, T.RAM_GATE_MB, T.MIN_DURATION_S, T.DISCARD_SAMPLES, T.SAMPLE_INTERVAL_S) == \
        (2.0, 200_000_000, 200.0, 600.0, 2, 1.0)
    assert not hasattr(T, "RAM_GATE_MIB")                                # the MiB gate cannot come back by accident
    p1 = hashlib.sha256((REPO / "agent" / "tools" / "phase1_profile.py").read_bytes()).hexdigest()
    pp = hashlib.sha256((REPO / "agent" / "tools" / "packaged_profile.py").read_bytes()).hexdigest()
    assert p1.startswith("12c8a6a2954e") and pp.startswith("debbff1c79fb")


def test_percentile_and_slope_helpers():
    assert T.percentile([], 95) is None and T.percentile([5], 95) == 5
    assert T.percentile(list(range(1, 101)), 95) == 95
    assert T.slope([0, 1, 2], [0, 2, 4]) == pytest.approx(2.0) and T.slope([1], [1]) is None and T.slope([1, 1], [1, 2]) is None


def test_memory_trend_and_cpu_crosscheck_are_computed_as_diagnostics_only():
    rows = make_rows(600, rss=lambda i: (50 + i * 0.01) * MIB)
    s = T.summarise(rows)
    assert s["ram_trend_mb_per_min"] == pytest.approx(0.6 * MIB / 1e6, rel=1e-6)
    assert s["ram_last_third_mean_mb"] > s["ram_first_third_mean_mb"]
    assert T.evaluate(s, [])["outcome"] == "PASS"                        # a rising trend adds no threshold
    for i, r in enumerate(rows):
        r["cpu_time_s"] = i * 0.01
    assert T.summarise(rows)["cpu_crosscheck_pct"] == pytest.approx(1.0, rel=1e-3)


# ================================================================================ process identity and lifecycle
def test_target_found_by_discovery_with_matching_path_and_hash(world):
    t = T.resolve_target(world.prov, world.exe, None, world.sha)
    assert t.pid == 1001 and t.sha256 == world.sha and T.canonical_path(t.exe) == T.canonical_path(world.exe)


def test_target_by_pid_still_requires_the_right_path_and_hash(world):
    assert T.resolve_target(world.prov, world.exe, 1001, world.sha).pid == 1001
    other = world.ps.add(FakeProc(world.ps, 2002, name="GuardianX.exe", exe=str(world.tmp / "elsewhere" / "GuardianX.exe")))
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, 2002, world.sha)
    assert e.value.kind == "wrong_path"
    assert other.pid == 2002


def test_wrong_executable_name_missing_file_and_hash_mismatch_are_attach_failures(world, tmp_path):
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, tmp_path / "python.exe", None, world.sha)
    assert e.value.kind == "wrong_name"
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, tmp_path / "nowhere" / "GuardianX.exe", None, world.sha)
    assert e.value.kind == "no_exe"
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, None, "0" * 64)
    assert e.value.kind == "hash_mismatch"


def test_the_sampler_cannot_select_itself_by_pid_or_discovery(world):
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, world.sampler_pid, world.sha)
    assert e.value.kind == "self"
    sneaky = world.ps.procs[world.sampler_pid]                     # a sampler that is named and located like the target
    sneaky._name, sneaky._exe = "GuardianX.exe", str(world.exe)
    del world.ps.procs[1001]
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, None, world.sha)
    assert e.value.kind == "not_running"                           # skipped, not selected


def test_zero_or_multiple_matching_processes_are_rejected_never_silently_chosen(world):
    world.ps.add(FakeProc(world.ps, 1002, exe=str(world.exe)))
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, None, world.sha)
    assert e.value.kind == "ambiguous" and "1001" in e.value.detail and "1002" in e.value.detail
    world.ps.procs.clear()
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, None, world.sha)
    assert e.value.kind == "not_running"


def test_a_same_named_process_at_another_path_is_not_a_candidate(world):
    world.ps.add(FakeProc(world.ps, 3003, exe=str(world.tmp / "release" / "app" / "GuardianX.exe")))
    assert T.resolve_target(world.prov, world.exe, None, world.sha).pid == 1001


def test_opaque_processes_are_skipped_but_an_opaque_chosen_pid_is_unusable(world):
    world.ps.add(FakeProc(world.ps, 5005)).fail["exe"] = lambda t: AccessDenied()
    world.ps.procs[5005]._exe = None
    assert T.resolve_target(world.prov, world.exe, None, world.sha).pid == 1001
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, 5005, world.sha)
    assert e.value.kind == "unusable"
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe, 99999, world.sha)
    assert e.value.kind == "unusable"


def test_clean_synthetic_run_records_every_tick_and_is_never_official(world):
    report = world.run()
    assert report["mode"] == "synthetic" and report["verdict"] == "NOT_OFFICIAL" and report["exit_code"] == 40
    assert "synthetic providers" in "; ".join(report["official_requirements_unmet"])
    assert report["metrics"]["ticks"] == 600 and report["metrics"]["elapsed_s"] == 600.0
    assert "PASS" in report["reason"]                              # indicative only, and says so
    assert Path(report["run_dir"]).name.endswith(".NOT_OFFICIAL")


def test_every_official_requirement_is_enforced(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True                                        # test-only: pretend these are the real providers
    ok_cfg = world.cfg()
    assert T.decide_mode(world.prov, ok_cfg) == ("official", [])
    cases = {"official": False, "expected_sha256": None, "package_manifest": None, "duration_s": 599.0, "attest_session": False, "attest_human": False,
             "expected_name": "python.exe", "expected_exe": world.tmp / "other" / "GuardianX.exe"}
    for field, value in cases.items():
        mode, unmet = T.decide_mode(world.prov, world.cfg(**{field: value}))
        assert mode == "diagnostic" and unmet, field
    world.prov._real = False
    assert T.decide_mode(world.prov, ok_cfg)[0] == "synthetic"


def test_a_complete_official_run_passes_and_a_breach_fails(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True
    good = world.run()
    assert good["mode"] == "official" and good["verdict"] == "PASS" and good["exit_code"] == 0 and good["valid"] is True
    assert Path(good["run_dir"]).name.endswith(".PASS")
    world.target.cpu_fn = lambda tick: 2.5
    bad = world.run()
    assert bad["verdict"] == "FAIL" and bad["exit_code"] == 10 and "mean CPU" in bad["reason"]
    world.target.cpu_fn = lambda tick: 0.5
    world.target.rss_fn = lambda tick: 240 * MIB
    assert world.run()["verdict"] == "FAIL"
    world.target.rss_fn = lambda tick: 200 * MIB                    # 209,715,200 bytes: over 200 MB, a MiB gate would pass it
    over = world.run()
    assert over["verdict"] == "FAIL" and over["exit_code"] == 10 and "MB" in over["reason"]
    world.target.rss_fn = lambda tick: LIMIT                        # exactly 200,000,000 bytes: equality passes end to end
    equal = world.run()
    assert equal["verdict"] == "PASS" and equal["metrics"]["mean_rss_bytes"] == LIMIT
    world.target.rss_fn = lambda tick: LIMIT + 1
    assert world.run()["verdict"] == "FAIL"


def test_a_complete_run_shorter_than_600_s_is_inconclusive_even_if_official_otherwise(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True
    r = world.run(duration_s=599.0)                                # also fails the official requirement -> not official
    assert r["mode"] == "diagnostic" and r["exit_code"] == 40
    # an official-length request cut short by the target is INCONCLUSIVE (next test); here the equality case:
    world2 = World(world.tmp / "w2")
    world2.prov._real = True
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world2.exe)
    r2 = world2.run(duration_s=600.0)
    assert r2["metrics"]["elapsed_s"] == 600.0 and r2["verdict"] == "PASS"


def test_target_exit_mid_run_is_inconclusive_with_the_partial_rows_kept(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True
    world.target.fail["create_time"] = lambda tick: NoSuchProcess(1001) if tick >= 100 else None
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and r["exit_code"] == 20 and r["valid"] is False
    assert any("target_exited" in f for f in r["validity_findings"]) and r["metrics"]["ticks"] == 100
    assert r["evaluation"]["cpu_ok"] == "not_evaluated"
    assert Path(r["run_dir"]).name.endswith(".INCONCLUSIVE")


def test_pid_reuse_is_detected_by_a_changed_creation_time(world):
    calls = {"n": 0}
    base = world.target.create_time

    def changing():
        calls["n"] += 1
        return base() if world.clock.ticks < 50 else base() + 7.0
    world.target.create_time = changing
    r = world.run()
    assert r["verdict"] == "NOT_OFFICIAL" and "pid_reused" in " ".join(r["validity_findings"])
    assert r["evaluation"]["outcome"] == "INCONCLUSIVE"


def test_access_denied_on_one_metric_is_a_missing_sample_and_on_an_optional_field_only_an_empty_cell(world):
    world.target.fail["cpu_percent"] = lambda t: AccessDenied() if t in (10, 11, 12) else None
    world.target.fail["num_handles"] = lambda t: AccessDenied()
    r = world.run()
    assert r["metrics"]["missing_samples"] == 3 and r["metrics"]["ok_samples"] == 597
    rows = T.load_rows(Path(r["run_dir"]) / "samples.csv")
    assert rows[9]["status"].startswith("missing:") and rows[0]["status"] == "ok"
    assert "AccessDenied" in rows[9]["status"]


def test_ten_consecutive_unreadable_samples_declare_the_target_unsampleable(world):
    world.target.fail["memory_info"] = lambda t: OSError("denied") if t >= 20 else None
    r = world.run()
    assert any("cannot_sample" in f for f in r["validity_findings"]) and r["metrics"]["ticks"] == 29


def test_unexpected_exception_never_falls_through_to_a_passing_verdict(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True
    world.target.cpu_fn = lambda tick: ValueError("boom") if tick == 30 else 0.5
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("internal_error" in f for f in r["validity_findings"])
    assert (Path(r["run_dir"]) / "SHA256SUMS.txt").exists()


def test_operator_interrupt_keeps_partial_evidence_and_is_inconclusive(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True

    def interrupt(clock, dt):
        if clock.ticks == 77:
            raise KeyboardInterrupt
    world.clock.on_sleep = interrupt
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("interrupted" in f for f in r["validity_findings"])
    assert r["metrics"]["ticks"] == 76


def test_exe_path_change_and_hash_change_are_detected(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True
    world.target.fail["exe"] = lambda t: None
    original_exe = world.target.exe

    def moved():
        return original_exe() if world.clock.ticks < 100 else str(world.tmp / "moved" / "GuardianX.exe")
    world.target.exe = moved
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("path_changed" in f for f in r["validity_findings"])
    world2 = World(world.tmp / "w3")
    world2.prov._real = True
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world2.exe)
    seen = {"n": 0}
    real_hash = world2.hash_fn

    def flip(path):
        seen["n"] += 1
        return real_hash(path) if seen["n"] <= 2 else "f" * 64      # call 1: attach, call 2: package manifest
    world2.hash_fn = flip
    r2 = world2.run()
    assert r2["verdict"] == "INCONCLUSIVE" and any("SHA-256 changed" in f for f in r2["validity_findings"])


def test_child_processes_invalidate_a_root_only_measurement(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True
    world.target.kids = [FakeProc(world.ps, 9009, name="GuardianX.exe", exe=str(world.exe))]
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("child process" in f for f in r["validity_findings"])
    assert r["target"]["children_seen"] == ["GuardianX.exe"]


def test_a_suspend_or_clock_step_between_clocks_is_detected(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True

    def suspend(clock, dt):
        if clock.ticks == 200:
            clock.w += 3600.0                                     # wall clock jumps, monotonic does not
    world.clock.on_sleep = suspend
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("wall_mono_drift" in f for f in r["validity_findings"])


def test_a_stall_longer_than_five_seconds_invalidates_continuity(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True

    def stall(clock, dt):
        if clock.ticks == 300:
            clock.m += 30.0
            clock.w += 30.0                                        # both clocks agree: a real stall, not a clock step
    world.clock.on_sleep = stall
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("largest gap" in f for f in r["validity_findings"])


def test_attach_failure_is_a_distinct_outcome_and_leaves_no_evidence_folder(world):
    world.ps.procs.clear()
    with pytest.raises(T.TargetError):
        world.run()
    assert not (world.tmp / "runs").exists()
    assert T.main(["preflight", "--exe", str(world.exe)], prov=world.prov) == 30


def test_package_manifest_mismatch_blocks_the_run(world):
    other = world.exe.parent / "lib.dll"
    other.write_bytes(b"dll")
    manifest = world.tmp / "m.txt"
    good = hashlib.sha256(b"dll").hexdigest()
    manifest.write_text(f"{good}  ./lib.dll\n{world.sha}  ./GuardianX.exe\n{'0' * 64}  ./install_id.txt\n", encoding="utf-8")
    assert T.check_package_manifest(world.exe.parent, manifest) == []                        # installer-written file ignored
    other.write_bytes(b"tampered")
    assert T.check_package_manifest(world.exe.parent, manifest) == ["differs: lib.dll"]
    other.unlink()
    assert T.check_package_manifest(world.exe.parent, manifest) == ["missing: lib.dll"]
    with pytest.raises(T.TargetError) as e:
        world.run(package_manifest=manifest)
    assert e.value.kind == "package_mismatch"


# ================================================================================================ evidence integrity
def test_evidence_files_hashes_and_report_agree_with_the_raw_samples(world):
    r = world.run()
    run_dir = Path(r["run_dir"])
    assert sorted(p.name for p in run_dir.iterdir()) == ["SHA256SUMS.txt", "report.json", "samples.csv", "summary.txt"]
    lines = (run_dir / "samples.csv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 + r["metrics"]["ticks"] and lines[0].split(",") == T.CSV_COLUMNS
    ok, findings, confirmed = T.verify_run(run_dir)
    assert ok and findings == [] and confirmed is False                        # coverage was not checked -> not confirmed
    saved = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert saved["tool"]["sha256"] == hashlib.sha256(TOOL_PATH.read_bytes()).hexdigest()
    assert saved["target"]["sha256_start"] == world.sha and saved["thresholds"]["ram_max_bytes"] == 200_000_000
    assert "200,000,000" in saved["semantics"]["ram"] and "equality" in saved["thresholds"]
    assert saved["thresholds"]["ram_max_mb"] == 200.0 and "decimal" in saved["thresholds"]["ram_unit"]
    assert "NOT AN OFFICIAL MEASUREMENT" in (run_dir / "summary.txt").read_text(encoding="utf-8")


def test_report_schema_top_level_keys(world):
    saved = json.loads((Path(world.run()["run_dir"]) / "report.json").read_text(encoding="utf-8"))
    assert set(saved) == {"schema_version", "run_id", "mode", "official_requirements_unmet", "verdict", "reason", "exit_code", "valid",
                          "started_utc", "ended_utc", "tool", "command_line", "system_awake_requested", "target", "environment",
                          "config", "thresholds", "semantics", "attestations", "metrics", "evaluation", "validity_findings",
                          "warnings", "files", "observations"}


def test_verify_detects_tampering_in_samples_report_and_hash_list(world):
    base = Path(world.run()["run_dir"])
    for name, mutate in (("samples.csv", lambda s: s.replace(",0.5,", ",0.4,", 1)),
                         ("report.json", lambda s: s.replace('"verdict": "NOT_OFFICIAL"', '"verdict": "PASS"')),
                         ("summary.txt", lambda s: s + "edited afterwards\n"),          # only the hash list can catch this one
                         ("SHA256SUMS.txt", lambda s: "\n".join(s.splitlines()[1:]))):
        copy = world.tmp / ("tamper-" + name) / base.name            # same folder name as the original: the name check must not mask the tamper
        copy.mkdir(parents=True)
        for f in base.iterdir():
            (copy / f.name).write_bytes(f.read_bytes())
        text = (copy / name).read_text(encoding="utf-8")
        (copy / name).write_text(mutate(text), encoding="utf-8")
        ok, findings, _ = T.verify_run(copy)
        assert not ok and findings, name


def test_verify_recomputes_metrics_even_when_the_hashes_are_regenerated(world):
    base = Path(world.run()["run_dir"])
    copy = world.tmp / "forged" / base.name
    copy.mkdir(parents=True)
    for f in base.iterdir():
        (copy / f.name).write_bytes(f.read_bytes())
    rep = json.loads((copy / "report.json").read_text(encoding="utf-8"))
    rep["metrics"]["mean_cpu_pct"] = 0.001
    (copy / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    (copy / "SHA256SUMS.txt").unlink()
    T.write_hashes(copy, rep["files"])                                          # a forger who also fixes the hash list
    ok, findings, _ = T.verify_run(copy)
    assert not ok and any("mean_cpu_pct" in f for f in findings)


def test_repeated_runs_get_unique_ids_and_collisions_never_overwrite(world, monkeypatch):
    ids = {world.run()["run_id"] for _ in range(3)}
    assert len(ids) == 3
    monkeypatch.setattr(T, "new_run_id", lambda wall: "p8-fixed")
    first = world.run()
    marker = Path(first["run_dir"]) / "samples.csv"
    before = marker.read_bytes()
    with pytest.raises(T.OutputError):
        world.run()
    assert marker.read_bytes() == before


def test_output_inside_the_participant_data_folder_is_refused(world):
    guarded = world.home / ".guardianx" / "perf"
    with pytest.raises(T.OutputError):
        world.run(out_parent=guarded)
    assert not guarded.exists()
    assert T.inside_guardianx_home(world.home / ".guardianx", world.home) and not T.inside_guardianx_home(world.tmp, world.home)


def test_a_failure_while_writing_evidence_leaves_a_partial_folder_and_an_output_error(world, monkeypatch):
    monkeypatch.setattr(T, "write_hashes", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(T.OutputError):
        world.run()
    runs = list((world.tmp / "runs").iterdir())
    assert len(runs) == 1 and runs[0].name.endswith(".partial") and not (runs[0] / "SHA256SUMS.txt").exists()


def test_non_ascii_output_path_round_trips(world):
    r = world.run(out_parent=world.tmp / "نتائج الأداء")
    assert T.verify_run(r["run_dir"])[0]


def test_session_coverage_check_on_a_copy_of_the_buffer(world):
    r = world.run()
    report = json.loads((Path(r["run_dir"]) / "report.json").read_text(encoding="utf-8"))
    start, end = T.parse_utc(report["started_utc"]) * 1000, T.parse_utc(report["ended_utc"]) * 1000

    def make_db(path, session=(None, None), epochs=None, typing=40.0):
        con = sqlite3.connect(path)
        con.execute("create table local_sessions(session_id text, started_at_ms real, ended_at_ms real)")
        con.execute("create table epochs(session_id text, epoch_start_wall_ms real, epoch_end_wall_ms real, typing_wpm real, "
                    "click_rate_single real, click_rate_double real, scroll_px_s real)")
        con.execute("create table rejected_epochs(session_id text, epoch_start_wall_ms real, epoch_end_wall_ms real)")
        con.execute("insert into local_sessions values('s', ?, ?)", (start - 30_000 if session[0] is None else session[0], session[1]))
        t = start - 20_000
        for _ in range(11) if epochs is None else epochs:
            con.execute("insert into epochs values('s', ?, ?, ?, 1, 0, 0)", (t, t + 60_000, typing))
            t += 60_000
        con.commit()
        con.close()

    good = world.tmp / "good.sqlite"
    make_db(good)
    assert T.check_session_coverage(good, report, world.home) == []
    ok, findings, confirmed = T.verify_run(r["run_dir"], good, world.home)
    assert ok and confirmed
    gap = world.tmp / "gap.sqlite"
    make_db(gap, epochs=[])
    con = sqlite3.connect(gap)
    for a in (start - 20_000, start + 100_000):                                   # a hole between the two epochs
        con.execute("insert into epochs values('s', ?, ?, 40, 1, 0, 0)", (a, a + 60_000))
    for a in (start + 220_000, start + 280_000, start + 340_000, start + 400_000, start + 460_000, start + 520_000, start + 580_000):
        con.execute("insert into epochs values('s', ?, ?, 40, 1, 0, 0)", (a, a + 60_000))
    con.commit(); con.close()
    assert any("gap of" in f for f in T.check_session_coverage(gap, report, world.home))
    idle = world.tmp / "idle.sqlite"
    make_db(idle, typing=0.0)
    con = sqlite3.connect(idle); con.execute("update epochs set click_rate_single=0"); con.commit(); con.close()
    assert any("epochs recorded any typing" in f for f in T.check_session_coverage(idle, report, world.home))
    ended = world.tmp / "ended.sqlite"
    make_db(ended, session=(start - 30_000, start + 100_000))
    assert any("spans the whole" in f for f in T.check_session_coverage(ended, report, world.home))
    live = world.home / ".guardianx" / "epochs.sqlite"
    assert any("COPY" in f for f in T.check_session_coverage(live, report, world.home))


# ======================================================================= expert-review hardening (2026-10-18)
def _official(world, monkeypatch):
    monkeypatch.setattr(T, "installed_exe_path", lambda env=None: world.exe)
    world.prov._real = True


def test_pid_reuse_is_detected_even_when_psutil_caches_create_time_on_the_attached_object(world, monkeypatch):
    # psutil 7.2.2 caches Process.create_time(); only a FRESH lookup can see a reused PID. Mimic exactly that.
    _official(world, monkeypatch)
    attached = world.target
    cached = attached._create
    attached.create_time = lambda: cached                              # the attached object never changes its answer
    original = world.ps.Process

    def fresh_lookup(pid):
        if pid == 1001:
            return types.SimpleNamespace(pid=pid, create_time=lambda: attached._create)    # what a new Process(pid) reports
        return original(pid)
    world.ps.Process = fresh_lookup
    world.clock.on_sleep = lambda clock, dt: setattr(attached, "_create", cached + 9.0) if clock.ticks == 120 else None
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("pid_reused" in f for f in r["validity_findings"])
    assert r["metrics"]["ticks"] == 120


def test_a_failed_memory_read_does_not_consume_the_cpu_interval(world):
    world.target.fail["memory_info"] = lambda t: AccessDenied() if t in (10, 11, 12) else None
    r = world.run()
    assert r["metrics"]["missing_samples"] == 3
    assert world.target.cpu_calls == 1 + 600 - 3                         # priming + one read per readable tick only


def test_after_a_short_stall_the_one_hertz_grid_restarts_instead_of_catching_up_back_to_back(world):
    def stall(clock, dt):
        if clock.ticks == 100:
            clock.m += 3.0
            clock.w += 3.0
    world.clock.on_sleep = stall
    r = world.run()
    rows = T.load_rows(Path(r["run_dir"]) / "samples.csv")
    gaps = [b["mono_s"] - a["mono_s"] for a, b in zip(rows, rows[1:])]
    assert max(gaps) == pytest.approx(4.0, abs=0.01) and min(gaps) > 0.99      # no burst of near-zero intervals
    assert r["metrics"]["max_gap_s"] < T.MAX_GAP_S and not r["validity_findings"]


@pytest.mark.parametrize("snapshot, valid", [([(True, False)], True), ([(True, True)], False), ([(False, False)], False), ([], False),
                                             ([(False, False), (True, False)], True)])
def test_a_minimized_or_hidden_window_invalidates_the_run_because_windows_trims_its_working_set(world, monkeypatch, snapshot, valid):
    _official(world, monkeypatch)
    world.prov.windows = lambda pid: snapshot
    r = world.run()
    assert (r["verdict"] == "PASS") is valid and (r["verdict"] == "INCONCLUSIVE") is (not valid)
    assert r["observations"]["window_snapshots"] and (valid or any("minimized or hidden" in f for f in r["validity_findings"]))


def test_a_window_state_that_can_never_be_read_invalidates_the_run_but_an_absent_provider_does_not(world, monkeypatch):
    _official(world, monkeypatch)

    def broken(pid):
        raise OSError("EnumWindows failed")
    world.prov.windows = broken
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("could not be read" in f for f in r["validity_findings"])
    world.prov.windows = None
    assert world.run()["verdict"] == "PASS"


def test_a_failed_child_process_check_means_children_cannot_be_ruled_out(world, monkeypatch):
    _official(world, monkeypatch)

    def denied(recursive=False):
        raise AccessDenied()
    world.target.children = denied
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("child-process check failed" in f for f in r["validity_findings"])


def test_cpu_equality_is_exact_decimal_not_a_float_mean(world):
    series = lambda a, b: T.summarise(make_rows(600, cpu=lambda i: a if i % 2 == 0 else b))
    assert T.evaluate(series(1.9, 2.1), [])["outcome"] == "PASS"                  # exactly 2.0 on average
    s = T.summarise(make_rows(600, cpu=2.0))
    assert s["sum_cpu_pct"] == "1196.0" and T.evaluate(s, [])["outcome"] == "PASS"
    over = T.summarise(make_rows(600, cpu=lambda i: 2.1 if i == 599 else 2.0))      # one tenth over in total
    assert T.evaluate(over, [])["outcome"] == "FAIL" and T.evaluate(over, [])["cpu_strictly_below"] is False


def test_two_independent_cpu_measurements_that_straddle_the_limit_make_the_run_inconclusive(world, monkeypatch):
    _official(world, monkeypatch)
    world.target.cpu_fn = lambda tick: 1.5                                        # sampled mean 1.5 -> would PASS
    world.target.cpu_times = lambda: Times(world.clock.ticks * 0.03)               # cpu_times says 3.0 %
    r = world.run()
    assert r["verdict"] == "INCONCLUSIVE" and any("disagree across the 2" in f for f in r["validity_findings"])
    world.target.cpu_times = lambda: Times(world.clock.ticks * 0.015)              # consistent: 1.5 %
    assert world.run()["verdict"] == "PASS"


def test_official_cli_refuses_before_sampling_when_a_requirement_is_unmet(world, monkeypatch, capsys):
    _official(world, monkeypatch)
    out = world.tmp / "refused"
    code = T.main(["run", "--official", "--exe", str(world.exe), "--expected-sha256", world.sha, "--out-dir", str(out)], prov=world.prov)
    err = capsys.readouterr().err
    assert code == T.EXIT_USAGE and "REFUSED BEFORE SAMPLING" in err and "--package-manifest" in err and "attest" in err
    assert not out.exists() and world.target.cpu_calls == 0                       # nothing was measured, no folder created


def test_official_cli_runs_when_every_requirement_is_met(world, monkeypatch, capsys):
    _official(world, monkeypatch)
    code = T.main(["run", "--official", "--exe", str(world.exe), "--expected-sha256", world.sha, "--package-manifest", str(world.manifest),
                   "--attest-session-active", "--attest-human-input", "--duration-s", "600", "--out-dir", str(world.tmp / "ok")], prov=world.prov)
    assert code == 0 and "OFFICIAL RESULT: PASS" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["nan", "inf", "-5", "0"])
def test_duration_must_be_a_finite_positive_number(bad):
    with pytest.raises(SystemExit):
        T.build_parser().parse_args(["run", "--duration-s", bad])


def test_verify_checks_the_folder_name_exit_code_and_valid_flag_and_survives_a_malformed_report(world, capsys):
    base = Path(world.run()["run_dir"])
    renamed = base.with_name(base.name.replace(".NOT_OFFICIAL", ".PASS"))
    base.rename(renamed)
    ok, findings, _ = T.verify_run(renamed)
    assert not ok and any("folder name" in f for f in findings)
    (renamed / "report.json").write_text("{not json", encoding="utf-8")
    assert T.main(["verify", str(renamed)]) == T.EXIT_VERIFY_MISMATCH
    assert "could not be verified" in capsys.readouterr().out


def test_manifest_accepts_text_and_binary_mode_lines_and_flags_garbage(world):
    (world.exe.parent / "lib.dll").write_bytes(b"x")
    good = hashlib.sha256(b"x").hexdigest()
    manifest = world.tmp / "m2.txt"
    manifest.write_text(f"{good} *lib.dll\n{good}  ./lib.dll\n{world.sha}  ./GuardianX.exe\n", encoding="utf-8")
    assert T.check_package_manifest(world.exe.parent, manifest) == []
    manifest.write_text("garbage line\n", encoding="utf-8")
    assert T.check_package_manifest(world.exe.parent, manifest)[0].startswith("unparseable manifest line")


def test_an_unreadable_exe_path_is_reported_as_access_denied_not_as_not_running(world):
    world.target.fail["exe"] = lambda t: AccessDenied()
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(world.prov, world.exe)
    assert e.value.kind == "access_denied"


def test_a_row_cut_short_by_an_interrupt_is_dropped_but_earlier_corruption_is_not_hidden(tmp_path):
    f = tmp_path / "s.csv"
    header = ",".join(T.CSV_COLUMNS)
    f.write_text(header + "\n1,x,1.0,0.5,100,,,,,,,,ok\n2,x,2.0,0.5,10", encoding="utf-8")
    assert len(T.load_rows(f, tolerate_tail=True)) == 1
    with pytest.raises(ValueError):
        T.load_rows(f)
    f.write_text(header + "\n1,x,notanumber,0.5,100,,,,,,,,ok\n2,x,2.0,0.5,100,,,,,,,,ok\n", encoding="utf-8")
    with pytest.raises(ValueError):
        T.load_rows(f, tolerate_tail=True)


def test_session_coverage_handles_rejected_epochs_a_damaged_copy_and_a_mostly_idle_run(world):
    r = world.run()
    report = json.loads((Path(r["run_dir"]) / "report.json").read_text(encoding="utf-8"))
    start = T.parse_utc(report["started_utc"]) * 1000

    def make(path, active_epochs, reject_middle=False, drop_rejected_table=False):
        con = sqlite3.connect(path)
        con.execute("create table local_sessions(session_id text, started_at_ms real, ended_at_ms real)")
        con.execute("create table epochs(session_id text, epoch_start_wall_ms real, epoch_end_wall_ms real, typing_wpm real, "
                    "click_rate_single real, click_rate_double real, scroll_px_s real)")
        if not drop_rejected_table:
            con.execute("create table rejected_epochs(session_id text, epoch_start_wall_ms real, epoch_end_wall_ms real)")
        con.execute("insert into local_sessions values('s', ?, NULL)", (start - 30_000,))
        t = start - 20_000
        for i in range(11):
            if reject_middle and i == 5:
                con.execute("insert into rejected_epochs values('s', ?, ?)", (t, t + 60_000))
            else:
                con.execute("insert into epochs values('s', ?, ?, ?, 0, 0, 0)", (t, t + 60_000, 40.0 if i < active_epochs else 0.0))
            t += 60_000
        con.commit()
        con.close()

    quarantined = world.tmp / "q.sqlite"
    make(quarantined, 11, reject_middle=True)
    found = T.check_session_coverage(quarantined, report, world.home)
    assert found and all(f.startswith("NOTE:") for f in found)                      # the gap is explained, only noted
    ok, findings, confirmed = T.verify_run(r["run_dir"], quarantined, world.home)
    assert ok and confirmed and any(f.startswith("NOTE:") for f in findings)
    few, enough = world.tmp / "few.sqlite", world.tmp / "enough.sqlite"
    make(few, 4)                                                                     # 4 of 11 = 36 % < 40 %
    make(enough, 5)                                                                  # 5 of 11 = 45 %
    assert any("epochs recorded any typing" in f for f in T.check_session_coverage(few, report, world.home))
    assert T.check_session_coverage(enough, report, world.home) == []
    damaged = world.tmp / "damaged.sqlite"
    make(damaged, 11, drop_rejected_table=True)
    assert any("could not read the buffer copy" in f for f in T.check_session_coverage(damaged, report, world.home))


def test_the_real_windows_helpers_have_working_signatures():
    windows = T.top_level_windows(os.getpid())                                       # read-only Win32 calls on this very process
    assert isinstance(windows, list) and all(len(w) == 2 for w in windows)
    restore = T.disable_console_quick_edit()                                         # no console under pytest: must not raise
    assert restore is None or callable(restore)
    if restore:
        restore()


def test_a_battery_run_and_high_private_bytes_are_warned_about_but_never_gated(world, monkeypatch):
    world.ps.sensors_battery = lambda: types.SimpleNamespace(power_plugged=False)
    world.target.rss_fn = lambda tick: 90_000_000
    r = world.run()
    assert any("battery" in w for w in r["warnings"])


def test_cli_exit_codes_and_usage(world, capsys, monkeypatch):
    assert T.main(["run", "--exe", str(world.exe), "--duration-s", "12", "--out-dir", str(world.tmp / "cli"),
                   "--expected-sha256", world.sha], prov=world.prov) == 40         # fakes: never official
    assert "NOT AN OFFICIAL MEASUREMENT" in capsys.readouterr().out
    assert T.main(["run", "--exe", str(world.exe), "--expected-sha256", "xyz"], prov=world.prov) == 2
    run_dir = next((world.tmp / "cli").iterdir())
    assert T.main(["verify", str(run_dir)]) == 0
    (run_dir / "samples.csv").write_text("tampered", encoding="utf-8")
    assert T.main(["verify", str(run_dir)]) == 50
    with pytest.raises(SystemExit) as e:
        T.main(["--help"])
    assert e.value.code == 0
    assert "200" in capsys.readouterr().out and "equality" in T.build_parser().format_help()


def test_the_default_target_is_the_installed_path_and_the_default_output_is_not_the_participant_folder():
    assert T.installed_exe_path({"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}) == Path(r"C:\Users\x\AppData\Local\Programs\GuardianX\GuardianX.exe")
    assert not T.inside_guardianx_home(REPO / ".claude" / "phase8" / "runs")


def test_the_tool_never_changes_the_target_process():
    source = TOOL_PATH.read_text(encoding="utf-8")
    for forbidden in ("nice(", "cpu_affinity", "set_nice", "ionice", ".kill(", ".terminate(", ".suspend(", "subprocess", "Popen", "os.startfile",
                      "ShellExecute", "winreg", "set_client_state", ".guardianx\\\\"):
        assert forbidden not in source, forbidden


# ================================================ real-psutil self-test against a harmless child process (diagnostic)
@pytest.mark.skipif(sys.platform != "win32", reason="Windows psutil semantics")
def test_real_psutil_self_test_on_a_sleeping_and_a_busy_child_is_never_official(tmp_path):
    import psutil

    exe = Path(sys.executable)
    results = {}
    for label, code in (("sleeper", "import time; time.sleep(40)"),
                        ("busy", "import time\nwhile True:\n    t=time.perf_counter()\n    while time.perf_counter()-t<0.05: pass\n    time.sleep(0.05)")):
        child = subprocess.Popen([str(exe), "-c", code])
        try:
            time.sleep(0.8)
            prov = T.Providers.real()
            cfg = T.RunConfig(exe, child.pid, None, 8.0, tmp_path / label, False, False, False, "selftest", tmp_path,
                              None, exe.name)
            report = T.run_gate(prov, cfg, tool_path=TOOL_PATH)
            results[label] = report
        finally:
            child.kill()
            child.wait(10)
    for label, report in results.items():
        assert report["mode"] == "diagnostic" and report["verdict"] == "NOT_OFFICIAL" and report["exit_code"] == 40
        assert report["metrics"]["ticks"] >= 7 and report["metrics"]["ok_samples"] >= 7
        assert 3 < report["metrics"]["mean_ram_mb"] < 300                            # a real working set, in decimal MB
        assert report["metrics"]["mean_ram_mb"] > report["metrics"]["mean_ram_mib"]      # decimal MB figure > MiB figure
        assert report["metrics"]["mean_ram_mb"] == pytest.approx(report["metrics"]["mean_rss_bytes"] / 1e6)
        assert T.verify_run(report["run_dir"])[0]
    assert results["sleeper"]["metrics"]["mean_cpu_pct"] < 5.0
    assert results["busy"]["metrics"]["mean_cpu_pct"] > results["sleeper"]["metrics"]["mean_cpu_pct"] + 10.0   # not normalised per core
    with pytest.raises(T.TargetError) as e:
        T.resolve_target(T.Providers.real(), exe, os.getpid(), None, exe.name)
    assert e.value.kind == "self"
    assert psutil.pid_exists(os.getpid())


# ================================================================================ additional adversarial guards
def test_the_cpu_counter_is_primed_before_the_first_sample_like_the_historical_tool(world):
    seen = {}

    def first_sleep(clock, dt):
        if clock.ticks == 1:
            seen["calls_before_first_sample"] = world.target.cpu_calls
    world.clock.on_sleep = first_sleep
    world.run(duration_s=5.0)
    assert seen["calls_before_first_sample"] == 1                      # exactly the priming call


def test_the_sampling_grid_is_monotonic_and_does_not_drift(world):
    def slow_sleep(clock, dt):
        clock.m += 0.01                                                # every sleep overshoots by 10 ms
        clock.w += 0.01
    world.clock.on_sleep = slow_sleep
    r = world.run(duration_s=100.0)
    rows = T.load_rows(Path(r["run_dir"]) / "samples.csv")
    assert rows[-1]["mono_s"] == pytest.approx(100.0, abs=0.05)         # no accumulated drift (100 x 10 ms would be +1 s)
    assert all(b["mono_s"] > a["mono_s"] for a, b in zip(rows, rows[1:]))


def test_unreadable_metric_values_are_never_replaced_by_zero(world):
    world.target.fail["memory_info"] = lambda t: AccessDenied() if t == 40 else None
    r = world.run(duration_s=100.0)
    row = T.load_rows(Path(r["run_dir"]) / "samples.csv")[39]
    assert row["status"].startswith("missing:") and row["cpu_pct"] is None and row["rss_bytes"] is None


def test_a_nonofficial_run_cannot_be_turned_official_by_flags_alone(world):
    r = world.run()                                                    # all attestations given, hash given, 600 s, fake providers
    assert r["mode"] == "synthetic" and r["exit_code"] == 40 and r["verdict"] != "PASS"
