"""Tests for the D7 external sampler's own logic (Workstream B).

`agent/tools/phase1_profile.py` measures its OWN pid and has no attach mode, so
it cannot profile the shipped `GuardianX.exe` -- which is exactly what D7 asks
for (`GuardianX_Master_Session_Handoff.md` §U-6,
`.claude/phase2/VM_READINESS_AUDIT.md` §4). The approved direction is a separate
external sampler, leaving the protected profiler untouched.

The real D7 measurement needs an installed build, an operator at the keyboard
and ten uninterrupted minutes. None of that is testable here and none of it is
attempted: every test below drives the sampler against a FAKE psutil and an
INJECTED clock, so the suite exercises the decision logic without waiting and
without a packaged exe. Passing these tests is NOT a D7 result.

What is tested is the set of ways this tool could produce a fabricated number:
sampling the wrong process, following a recycled pid, truncating a run that
died halfway and calling it a pass, measuring one process of a tree and
presenting it as the whole cost, or overwriting an accepted artifact.
"""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "agent" / "tools" / "packaged_profile.py"
PROTECTED_PATH = REPO_ROOT / "agent" / "tools" / "phase1_profile.py"


# Loads a tool from agent/tools as a module.
# Takes the module name and its path; returns the loaded module.
def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Loads the external sampler under test.
# Takes nothing; returns the loaded module.
def load_tool():
    return load_module("packaged_profile", TOOL_PATH)


# Loads the protected Phase 1 profiler, whose definitions this sampler must match.
# Takes nothing; returns the loaded module.
def load_protected():
    return load_module("phase1_profile_for_comparison", PROTECTED_PATH)


# --- fakes ------------------------------------------------------------------
#
# A unit test must never need the real GuardianX.exe and must never wait ten
# minutes, so psutil and the clock are both fakes. They are deliberately
# permissive: they let the sampler do the wrong thing, so a test can catch it.


class FakeNoSuchProcess(Exception):
    def __init__(self, pid):
        super().__init__(f"no process {pid}")
        self.pid = pid


class FakeAccessDenied(Exception):
    def __init__(self, pid=None):
        super().__init__(f"access denied for {pid}")
        self.pid = pid


class FakeMemInfo:
    def __init__(self, rss):
        self.rss = rss


class FakeProcess:
    """A psutil.Process stand-in whose state the test mutates between ticks."""

    def __init__(self, pid, exe, create_time=1000.0, cpu=0.30, rss_mb=42.0,
                 name="GuardianX.exe", ppid=4, cmdline=None, children=None,
                 exe_error=None):
        self.pid = pid
        self.alive = True
        self.create_time_value = create_time
        self.cpu = cpu
        self.rss_mb = rss_mb
        self.raise_on_sample = None
        self.cpu_percent_calls = 0
        self.child_list = list(children or [])
        self._exe = str(exe)
        self._name = name
        self._ppid = ppid
        self._cmdline = list(cmdline or [str(exe)])
        self._exe_error = exe_error

    def _guard(self):
        if not self.alive:
            raise FakeNoSuchProcess(self.pid)

    def exe(self):
        if self._exe_error is not None:
            raise self._exe_error
        return self._exe

    def name(self):
        return self._name

    def ppid(self):
        return self._ppid

    def cmdline(self):
        return list(self._cmdline)

    def create_time(self):
        self._guard()
        return self.create_time_value

    def is_running(self):
        return self.alive

    def cpu_percent(self, interval=None):
        self._guard()
        self.cpu_percent_calls += 1
        if self.raise_on_sample is not None:
            error = self.raise_on_sample
            self.raise_on_sample = None
            raise error
        return self.cpu

    def memory_info(self):
        self._guard()
        return FakeMemInfo(int(self.rss_mb * 1024 ** 2))

    def children(self, recursive=False):
        return [child for child in self.child_list if child.alive]


class FakePsutil:
    """Just enough of the psutil module surface for the sampler."""

    NoSuchProcess = FakeNoSuchProcess
    AccessDenied = FakeAccessDenied
    __version__ = "fake-0"

    def __init__(self, processes):
        self._processes = list(processes)

    def process_iter(self, attrs=None):
        return list(self._processes)

    def Process(self, pid):
        for process in self._processes:
            if process.pid == pid and process.alive:
                return process
        raise FakeNoSuchProcess(pid)

    def cpu_count(self, logical=True):
        return 8 if logical else 4


# Builds an injected clock whose time only moves when the sampler sleeps.
# Takes the seconds each sleep advances, an optional per-tick hook and the
# starting epoch; returns (now, sleep, state).
def make_clock(step=1.0, on_tick=None, start=1_760_000_000.0):
    state = {"t": start, "ticks": 0}

    def now():
        return state["t"]

    def sleep(_seconds):
        state["ticks"] += 1
        state["t"] += step
        if on_tick is not None:
            on_tick(state["ticks"])

    return now, sleep, state


# Writes a stand-in for the packaged executable so its SHA-256 is real.
# Takes a directory and the bytes to write; returns the path.
def write_fake_exe(directory, payload=b"MZ-not-a-real-build"):
    path = Path(directory) / "GuardianX.exe"
    path.write_bytes(payload)
    return path


# Runs the sampler against a fake process for a scripted number of ticks.
# Takes the tool, the root FakeProcess, the requested minutes and the clock
# arguments; returns the report dict.
def run_against(tool, root, minutes=10.0, step=1.0, on_tick=None, extra_processes=()):
    psutil_mod = FakePsutil([root] + list(root.child_list) + list(extra_processes))
    now, sleep, _state = make_clock(step=step, on_tick=on_tick)
    target = tool.resolve_target(psutil_mod, exe_path=root.exe())
    return tool.run_sampler(target, minutes, psutil_mod, now=now, sleep=sleep)


# --- metric equivalence with the protected profiler -------------------------


def test_the_gate_constants_are_the_protected_profilers_own_values():
    tool = load_tool()
    protected = load_protected()
    assert tool.CPU_GATE_PCT == protected.CPU_GATE_PCT == 2.0
    assert tool.RAM_GATE_MB == protected.RAM_GATE_MB == 50.0
    assert tool.GATE_MIN_MINUTES == protected.GATE_MIN_MINUTES == 10.0


def test_cpu_and_ram_come_from_the_same_psutil_calls_as_the_protected_profiler(tmp_path):
    # The whole point of an external sampler is that its number can be compared
    # with the accepted Phase 1 number. Both tools are handed the same process
    # object and must return the same pair.
    tool = load_tool()
    protected = load_protected()
    process = FakeProcess(111, write_fake_exe(tmp_path), cpu=1.25, rss_mb=43.5)

    mine = tool.sample_process_cost(process)
    theirs = protected.sample_process_cost(process)
    assert mine == theirs
    assert mine[0] == 1.25
    assert mine[1] == pytest.approx(43.5, abs=1e-6)


def test_the_mean_discards_the_first_two_samples_like_the_protected_profiler():
    # phase1_profile.py:371-372 -- `cpu_samples[2:] or cpu_samples`. Process CPU
    # percent needs a baseline and the first readings reflect warm-up, not the
    # steady-state cost the gate is about.
    tool = load_tool()
    stats = tool.compute_stats([99.0, 98.0, 1.0, 2.0, 3.0])
    assert stats["samples_used"] == 3
    assert stats["mean"] == pytest.approx(2.0)
    assert stats["peak"] == pytest.approx(3.0)


def test_a_run_too_short_to_discard_two_samples_still_reports_the_ones_it_has():
    tool = load_tool()
    stats = tool.compute_stats([4.0, 6.0])
    assert stats["samples_used"] == 2
    assert stats["mean"] == pytest.approx(5.0)


def test_the_threshold_comparison_matches_the_protected_profiler_exactly():
    # The protected tool compares `mean <= gate` while the brief says "below".
    # This sampler inherits the inclusive comparison deliberately, so the two
    # tools cannot disagree about a borderline run; the discrepancy is recorded
    # in .claude/phase2/D7_SAMPLER_PROCEDURE.md.
    tool = load_tool()
    protected = load_protected()
    for cpu, ram in ((2.0, 50.0), (2.01, 50.0), (0.3, 50.01), (0.31, 29.36)):
        assert tool.evaluate_thresholds(cpu, ram, []) == \
            protected.evaluate_profile_thresholds(cpu, ram, [])


def test_exactly_on_the_gate_passes_and_a_hair_over_fails():
    tool = load_tool()
    assert tool.evaluate_thresholds(2.0, 50.0, []) == (True, True, True)
    assert tool.evaluate_thresholds(2.0001, 50.0, [])[0] is False
    assert tool.evaluate_thresholds(2.0, 50.0001, [])[1] is False


def test_any_sampling_error_fails_the_error_check():
    tool = load_tool()
    assert tool.evaluate_thresholds(0.3, 42.0, [{"kind": "process_exited"}])[2] is False


def test_the_report_cites_where_each_definition_came_from(tmp_path):
    # A number whose definition is not traceable cannot be compared with the
    # accepted Phase 1 artifact, which is the only reason this tool exists.
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path))
    report = run_against(tool, root, minutes=0.05)
    text = json.dumps(report["metric_definitions"])
    assert "phase1_profile.py" in text
    assert "cpu_percent" in text
    assert "rss" in text.lower()
    assert report["gate"]["comparison"] == "mean <= gate"


# --- target resolution ------------------------------------------------------


def test_the_default_executable_path_is_the_installed_location(monkeypatch):
    # Derived from agent/installer/installer.iss, not guessed: onedir build, so
    # the exe sits directly in {app}.
    tool = load_tool()
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\someone\AppData\Local")
    expected = Path(r"C:\Users\someone\AppData\Local") / "Programs" / "GuardianX" / "GuardianX.exe"
    assert tool.default_exe_path() == expected


def test_the_installed_location_still_matches_the_inno_script():
    # If the installer moves, this fails and the default above gets fixed with
    # it, rather than the sampler quietly profiling nothing.
    text = (REPO_ROOT / "agent" / "installer" / "installer.iss").read_text(
        encoding="utf-8", errors="replace"
    )
    assert r"DefaultDirName={localappdata}\Programs\{#MyAppName}" in text
    assert '#define MyAppName "GuardianX"' in text
    assert '#define MyAppExeName "GuardianX.exe"' in text


def test_resolution_picks_the_root_process_of_the_tree(tmp_path):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    child = FakeProcess(222, exe, ppid=111, cmdline=[str(exe), "--settings"])
    root = FakeProcess(111, exe, ppid=4, children=[child])
    psutil_mod = FakePsutil([child, root])

    target = tool.resolve_target(psutil_mod, exe_path=str(exe))
    assert target.pid == 111
    assert target.create_time == 1000.0


def test_resolution_ignores_processes_whose_executable_cannot_be_read(tmp_path):
    # Most processes on a Windows box deny exe(). A sampler that let that
    # propagate would never find its target on a real machine.
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    opaque = FakeProcess(999, "C:/Windows/System32/lsass.exe", exe_error=FakeAccessDenied(999))
    gone = FakeProcess(998, "C:/gone.exe", exe_error=FakeNoSuchProcess(998))
    root = FakeProcess(111, exe)
    psutil_mod = FakePsutil([opaque, gone, root])

    assert tool.resolve_target(psutil_mod, exe_path=str(exe)).pid == 111


def test_resolution_refuses_when_the_target_is_not_running(tmp_path):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    psutil_mod = FakePsutil([FakeProcess(999, "C:/Windows/explorer.exe")])
    with pytest.raises(tool.TargetError) as caught:
        tool.resolve_target(psutil_mod, exe_path=str(exe))
    assert "not running" in str(caught.value).lower()


def test_resolution_refuses_two_independent_instances(tmp_path):
    # Two unrelated GuardianX roots means the operator has to say which one;
    # picking either silently would make the measurement meaningless.
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    psutil_mod = FakePsutil([
        FakeProcess(111, exe, ppid=4),
        FakeProcess(333, exe, ppid=8, create_time=2000.0),
    ])
    with pytest.raises(tool.TargetError) as caught:
        tool.resolve_target(psutil_mod, exe_path=str(exe))
    assert "2" in str(caught.value)


def test_an_explicit_pid_is_accepted_and_its_own_executable_is_used(tmp_path):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    psutil_mod = FakePsutil([FakeProcess(111, exe), FakeProcess(222, exe, ppid=111)])
    target = tool.resolve_target(psutil_mod, exe_path=None, pid=222)
    assert target.pid == 222
    assert Path(target.exe) == exe


def test_an_explicit_pid_that_is_not_the_named_executable_is_refused(tmp_path):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    psutil_mod = FakePsutil([FakeProcess(111, "C:/Windows/notepad.exe")])
    with pytest.raises(tool.TargetError):
        tool.resolve_target(psutil_mod, exe_path=str(exe), pid=111)


# --- identity, exit and pid reuse -------------------------------------------


def test_process_identity_is_pinned_by_pid_and_create_time(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path), create_time=1234.5)
    assert tool.identity_of(root) == (111, 1234.5)

    report = run_against(tool, root, minutes=0.05)
    assert report["target"]["pid"] == 111
    assert report["target"]["create_time"] == 1234.5
    assert report["target"]["create_time_utc"]


def test_a_recycled_pid_is_detected_and_the_run_refused(tmp_path):
    # Windows reuses pids. A sampler that kept going would average the agent's
    # first four seconds together with some other program's -- a fabricated
    # measurement that looks like a clean pass.
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path))

    def on_tick(tick):
        if tick == 5:
            root.create_time_value = 9999.0
            root.rss_mb = 4.0

    report = run_against(tool, root, minutes=10.0, on_tick=on_tick)

    assert report["verdict"] == "INVALID"
    kinds = [error["kind"] for error in report["errors"]]
    assert "identity_changed" in kinds
    assert len(report["raw_samples"]) == 4, "sampling must stop at the identity change"


def test_the_process_exiting_mid_run_is_an_error_and_never_a_pass(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path))

    def on_tick(tick):
        if tick == 7:
            root.alive = False

    report = run_against(tool, root, minutes=10.0, on_tick=on_tick)

    assert report["verdict"] == "INVALID"
    assert [error["kind"] for error in report["errors"]] == ["process_exited"]
    assert len(report["raw_samples"]) == 6
    assert report["run"]["elapsed_s"] < tool.GATE_MIN_MINUTES * 60


def test_a_mid_run_sampling_failure_is_recorded_not_swallowed(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path))

    def on_tick(tick):
        if tick == 3:
            root.raise_on_sample = FakeAccessDenied(111)

    report = run_against(tool, root, minutes=0.2, on_tick=on_tick)

    kinds = [error["kind"] for error in report["errors"]]
    assert "sample_failed" in kinds
    assert report["verdict"] != "PASSED"
    assert any("AccessDenied" in error["detail"] for error in report["errors"])


def test_an_unreadable_executable_invalidates_the_run(tmp_path):
    # The exe hash is the only thing tying the number to a build. Without it
    # the run cannot be D7 evidence, however good the figures look.
    tool = load_tool()
    root = FakeProcess(111, tmp_path / "never-written" / "GuardianX.exe")
    report = run_against(tool, root, minutes=0.05)

    assert report["target"]["exe_sha256"] is None
    assert "exe_hash_unreadable" in [error["kind"] for error in report["errors"]]
    assert report["verdict"] == "INVALID"


def test_the_executable_sha256_is_the_real_digest_of_the_file(tmp_path):
    tool = load_tool()
    payload = b"pretend this is a 12 MB PyInstaller bootloader"
    exe = write_fake_exe(tmp_path, payload)
    report = run_against(tool, FakeProcess(111, exe), minutes=0.05)

    assert report["target"]["exe_sha256"] == hashlib.sha256(payload).hexdigest()
    assert report["target"]["exe_size_bytes"] == len(payload)


# --- duration enforcement ---------------------------------------------------


def test_a_request_shorter_than_ten_minutes_can_never_pass():
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=True, ram_ok=True, errors_ok=True, interrupted=False,
        requested_minutes=9.99, elapsed_s=600.0, tree_agrees=True,
    ) == "INCOMPLETE"


def test_duration_is_enforced_on_elapsed_time_and_not_only_on_the_request():
    # A ten-minute request that ran five minutes is not a ten-minute run.
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=True, ram_ok=True, errors_ok=True, interrupted=False,
        requested_minutes=10.0, elapsed_s=599.0, tree_agrees=True,
    ) == "INCOMPLETE"


def test_a_short_run_is_incomplete_even_when_the_numbers_are_bad():
    # Symmetry with the protected profiler: a short run establishes nothing,
    # neither a pass nor a failure.
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=False, ram_ok=False, errors_ok=True, interrupted=False,
        requested_minutes=0.05, elapsed_s=3.0, tree_agrees=True,
    ) == "INCOMPLETE"


def test_an_interrupted_full_length_run_is_incomplete():
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=True, ram_ok=True, errors_ok=True, interrupted=True,
        requested_minutes=10.0, elapsed_s=620.0, tree_agrees=True,
    ) == "INCOMPLETE"


def test_errors_outrank_everything_and_make_the_run_invalid():
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=True, ram_ok=True, errors_ok=False, interrupted=False,
        requested_minutes=10.0, elapsed_s=620.0, tree_agrees=True,
    ) == "INVALID"


def test_a_clean_full_length_run_within_the_gates_passes():
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=True, ram_ok=True, errors_ok=True, interrupted=False,
        requested_minutes=10.0, elapsed_s=600.0, tree_agrees=True,
    ) == "PASSED"


def test_a_full_length_run_over_a_gate_is_failed_not_incomplete():
    tool = load_tool()
    assert tool.classify_run(
        cpu_ok=True, ram_ok=False, errors_ok=True, interrupted=False,
        requested_minutes=10.0, elapsed_s=620.0, tree_agrees=True,
    ) == "FAILED"


# --- a whole simulated ten-minute run ---------------------------------------


def test_ten_simulated_minutes_within_the_gates_pass_without_waiting(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path), cpu=0.31, rss_mb=43.2)
    report = run_against(tool, root, minutes=10.0)

    assert report["run"]["samples_taken"] == 600
    assert report["run"]["elapsed_s"] == pytest.approx(600.0)
    assert report["root"]["cpu"]["mean"] == pytest.approx(0.31)
    assert report["root"]["ram_mb"]["mean"] == pytest.approx(43.2, abs=1e-6)
    assert report["verdict"] == "PASSED"


def test_a_frozen_agent_over_the_ram_gate_fails_the_run(tmp_path):
    # OI-18: the frozen agent idles at 41.8-44 MB against a 50 MB gate, so this
    # is the outcome the project has to be able to report honestly.
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path), cpu=0.4, rss_mb=55.0)
    report = run_against(tool, root, minutes=10.0)

    assert report["root"]["ram_mb"]["mean"] == pytest.approx(55.0, abs=1e-6)
    assert report["root"]["ram_ok"] is False
    assert report["verdict"] == "FAILED"


def test_cpu_over_the_gate_fails_the_run(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path), cpu=3.5, rss_mb=42.0)
    report = run_against(tool, root, minutes=10.0)
    assert report["root"]["cpu_ok"] is False
    assert report["verdict"] == "FAILED"


def test_a_ten_minute_request_that_only_ran_five_minutes_is_incomplete(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path))
    report = run_against(tool, root, minutes=10.0, step=0.5)
    assert report["run"]["elapsed_s"] == pytest.approx(300.0)
    assert report["verdict"] == "INCOMPLETE"


def test_the_first_cpu_reading_is_primed_away_before_sampling_starts(tmp_path):
    # psutil's cpu_percent(interval=None) returns 0.0 on its first call for a
    # process. phase1_profile.py:309 primes it; so does this, and the first two
    # samples are discarded on top of that.
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path))
    report = run_against(tool, root, minutes=0.1)
    assert root.cpu_percent_calls == report["run"]["samples_taken"] + 1
    assert report["run"]["samples_discarded"] == 2


# --- the process tree -------------------------------------------------------


def test_both_the_root_and_the_whole_tree_are_reported(tmp_path):
    # GuardianX.exe spawns UI children (agent/src/main.py:84-93), so a
    # single-pid figure can understate the footprint. Both are measured and
    # both are labelled; neither is presented as "the" number on its own.
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    child = FakeProcess(222, exe, ppid=111, cpu=0.1, rss_mb=5.0,
                        cmdline=[str(exe), "--settings"])
    root = FakeProcess(111, exe, cpu=0.3, rss_mb=42.0, children=[child])
    report = run_against(tool, root, minutes=10.0)

    assert report["root"]["ram_mb"]["mean"] == pytest.approx(42.0, abs=1e-6)
    assert report["tree"]["ram_mb"]["mean"] == pytest.approx(47.0, abs=1e-6)
    assert report["tree"]["max_children_seen"] == 1
    assert report["tree"]["children_seen"][0]["pid"] == 222
    assert report["tree"]["gate_applies_to"] == "root"


def test_a_tree_total_over_the_gate_is_inconclusive_rather_than_a_pass(tmp_path):
    # The root passes, the tree does not. Reporting PASSED here would be
    # choosing the flattering number; reporting FAILED would be choosing the
    # other one. The run says so instead.
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    child = FakeProcess(222, exe, ppid=111, cpu=0.1, rss_mb=20.0)
    root = FakeProcess(111, exe, cpu=0.3, rss_mb=42.0, children=[child])
    report = run_against(tool, root, minutes=10.0)

    assert report["root"]["ram_ok"] is True
    assert report["tree"]["ram_ok"] is False
    assert report["verdict"] == "INCONCLUSIVE"


def test_a_run_with_no_children_says_so_rather_than_leaving_it_blank(tmp_path):
    tool = load_tool()
    report = run_against(tool, FakeProcess(111, write_fake_exe(tmp_path)), minutes=10.0)
    assert report["tree"]["max_children_seen"] == 0
    assert report["tree"]["children_seen"] == []
    assert report["verdict"] == "PASSED"


def test_the_core_count_is_recorded_because_cpu_percent_is_not_normalised(tmp_path):
    # psutil.Process.cpu_percent() can exceed 100% on a multi-core box; it is
    # not divided by the core count, and neither tool divides it. The number is
    # uninterpretable without knowing how many cores there were.
    tool = load_tool()
    report = run_against(tool, FakeProcess(111, write_fake_exe(tmp_path)), minutes=0.05)
    assert report["environment"]["cpu_count_logical"] == 8
    assert report["environment"]["cpu_count_physical"] == 4
    assert report["gate"]["cpu_normalisation"] == "none"


# --- the artifact -----------------------------------------------------------


def test_the_report_is_written_with_every_raw_sample(tmp_path):
    tool = load_tool()
    root = FakeProcess(111, write_fake_exe(tmp_path), cpu=0.5, rss_mb=41.0)
    report = run_against(tool, root, minutes=0.5)
    out_path = tmp_path / "out" / "run.json"
    tool.write_report(report, out_path)

    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert len(loaded["raw_samples"]) == loaded["run"]["samples_taken"] == 30
    assert loaded["raw_samples"][0]["root_rss_mb"] == pytest.approx(41.0, abs=1e-6)
    assert loaded["run"]["started_utc"] and loaded["run"]["ended_utc"]
    assert loaded["errors"] == []
    assert loaded["target"]["exe_sha256"]


def test_an_existing_artifact_is_never_overwritten(tmp_path):
    # The real evidence folder holds the ACCEPTED Phase 0/1 results. This tool
    # must be incapable of replacing any artifact, accepted or not.
    tool = load_tool()
    out_path = tmp_path / "phase1_gate_results_2026-09-14_1158.txt"
    out_path.write_bytes(b"accepted evidence")
    report = run_against(tool, FakeProcess(111, write_fake_exe(tmp_path)), minutes=0.05)

    with pytest.raises(tool.ReportExistsError):
        tool.write_report(report, out_path)
    assert out_path.read_bytes() == b"accepted evidence"


def test_the_default_artifact_path_is_outside_the_evidence_folder():
    tool = load_tool()
    default = tool.default_report_path(now=lambda: 1_760_000_000.0)
    assert ".guardianx" not in str(default).lower()
    assert default.is_absolute()
    assert default.name.startswith("packaged_profile_")
    assert default.suffix == ".json"


# --- the command line -------------------------------------------------------


def test_main_refuses_and_reports_when_the_target_is_not_running(tmp_path, monkeypatch, capsys):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    monkeypatch.setattr(tool, "load_psutil", lambda: FakePsutil([]))
    out_path = tmp_path / "invalid.json"

    code = tool.main(["--exe", str(exe), "--minutes", "10", "--out", str(out_path)])

    assert code != 0
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded["verdict"] == "INVALID"
    assert "target_unresolved" in [error["kind"] for error in loaded["errors"]]
    assert "INVALID" in capsys.readouterr().out


def test_main_runs_a_clean_simulated_gate_run_and_returns_zero(tmp_path, monkeypatch, capsys):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    root = FakeProcess(111, exe, cpu=0.31, rss_mb=43.0)
    monkeypatch.setattr(tool, "load_psutil", lambda: FakePsutil([root]))
    now, sleep, _state = make_clock()
    out_path = tmp_path / "clean.json"

    code = tool.main(
        ["--exe", str(exe), "--minutes", "10", "--out", str(out_path)],
        now=now, sleep=sleep,
    )
    out = capsys.readouterr().out

    assert code == 0
    assert json.loads(out_path.read_text(encoding="utf-8"))["verdict"] == "PASSED"
    assert "PASSED" in out
    # The verdict is never allowed to read as "the Phase 1 gate passed" on its own.
    assert "not a Phase 1 gate result on its own" in out


def test_main_never_claims_a_gate_result_for_a_short_run(tmp_path, monkeypatch, capsys):
    tool = load_tool()
    exe = write_fake_exe(tmp_path)
    root = FakeProcess(111, exe)
    monkeypatch.setattr(tool, "load_psutil", lambda: FakePsutil([root]))
    now, sleep, _state = make_clock()

    code = tool.main(
        ["--exe", str(exe), "--minutes", "0.05", "--out", str(tmp_path / "short.json")],
        now=now, sleep=sleep,
    )
    out = capsys.readouterr().out

    assert code != 0
    assert "INCOMPLETE" in out
    assert "PASSED" not in out


def test_the_tool_never_writes_into_the_real_evidence_folder():
    # A static guard: no path literal in the sampler points at the accepted
    # evidence folder.
    source = TOOL_PATH.read_text(encoding="utf-8")
    assert ".guardianx" not in source.lower()
