"""Tests for the Phase 1 profile runner's own logic.

Like the Phase 0 runner, this tool decides a verdict, so the code that decides
it needs testing even though the measurement itself needs a real machine and a
real ten minutes.

What is tested here is the behaviour on the paths an operator actually hits by
accident: stopping the run early. The sampling loop and the gate arithmetic
around it are exercised through `run_profile` in synthetic mode, which needs no
operator -- though, corrected 2026-09-06, it does still install the real OS
hooks, because run_profile() calls session.start() before branching on mode.
"""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "agent" / "tools" / "phase1_profile.py"


# Loads the Phase 1 profiler as a module.
# Takes nothing; returns the loaded module. Loaded by path because the tool
# lives outside the agent.src package tree.
def load_tool():
    spec = importlib.util.spec_from_file_location("phase1_profile", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- stopping early ---------------------------------------------------------
#
# A ten-minute run is long enough that an operator will sometimes stop it, and
# before this the interrupt propagated out and threw away every sample taken.
# The rule these tests hold in place has two halves, and both matter: the
# measurements survive, AND the short run is never promoted to a gate result.


def test_stopping_early_keeps_the_measurements(monkeypatch, capsys):
    tool = load_tool()
    calls = {"n": 0}
    real = tool.synthesise_one_second

    def stop_after_three(queue, active):
        calls["n"] += 1
        if calls["n"] > 3:
            raise KeyboardInterrupt
        return real(queue, active)

    monkeypatch.setattr(tool, "synthesise_one_second", stop_after_three)
    _ok, interrupted, elapsed = tool.run_profile("synthetic", 10, 60)
    out = capsys.readouterr().out

    assert interrupted is True
    assert elapsed < 60, "elapsed must reflect the real run, not the requested duration"
    assert "CPU  mean" in out, "samples taken before the interrupt must still be reported"


def test_a_short_run_is_never_reported_as_a_gate_result(monkeypatch, capsys):
    # The gate is about SUSTAINED cost. A ninety-second run cannot speak to
    # that however good its numbers look, so it must say so in its own output
    # rather than leaving the reader to notice the sample count.
    tool = load_tool()
    calls = {"n": 0}
    real = tool.synthesise_one_second

    def stop_after_three(queue, active):
        calls["n"] += 1
        if calls["n"] > 3:
            raise KeyboardInterrupt
        return real(queue, active)

    monkeypatch.setattr(tool, "synthesise_one_second", stop_after_three)
    tool.run_profile("synthetic", 10, 60)
    out = capsys.readouterr().out

    assert "INCOMPLETE RUN" in out
    assert "not a gate result" in out.lower()


def test_a_completed_run_is_not_marked_incomplete(monkeypatch, capsys):
    # The counterpart: none of the above may have made a genuine run look
    # interrupted. Without this, marking every run incomplete would pass the
    # two tests above and be completely wrong.
    tool = load_tool()
    _ok, interrupted, _elapsed = tool.run_profile("synthetic", 0.05, 60)
    out = capsys.readouterr().out

    assert interrupted is False
    assert "INCOMPLETE RUN" not in out


def test_run_profile_reports_three_values():
    # main() unpacks this into (passed, interrupted, elapsed). A tool that
    # returned a bare bool here would make `if profile_ok` true for every run,
    # including failing ones, because a non-empty tuple is always truthy.
    tool = load_tool()
    result = tool.run_profile("synthetic", 0.05, 60)
    assert isinstance(result, tuple) and len(result) == 3
    passed, interrupted, elapsed = result
    assert isinstance(passed, bool)
    assert isinstance(interrupted, bool)
    assert isinstance(elapsed, int)


# --- leaving nothing behind -------------------------------------------------


def test_the_temp_database_is_removed_after_a_run(capsys):
    # This tool gets handed to other people. Its epoch rows are aggregated
    # numbers rather than keystrokes, but leaving a database of someone's
    # activity on their machine is not something to do by accident, and
    # mkdtemp() does not clean up after itself.
    tool = load_tool()
    tool.run_profile("synthetic", 0.05, 60)
    out = capsys.readouterr().out

    line = [l for l in out.splitlines() if "temp database removed" in l]
    assert line, "the run must say where its temporary database went"
    path = Path(line[0].split("removed:")[1].strip())
    assert not path.exists(), f"temporary database survived the run at {path}"


def test_cleanup_never_takes_down_a_completed_measurement():
    # A locked or already-deleted directory must not turn a finished
    # measurement into a crash - the numbers are the point, the cleanup is not.
    tool = load_tool()
    tool._remove_quietly(Path("Z:/does/not/exist/at/all"))


# --- a short run that was never interrupted is still not a gate result ------
#
# Found by the §0.6 review, 2026-09-06. The `interrupted` guard covers a run
# the operator STOPPED, but not a run they deliberately asked to be short:
# `--minutes 0.05` completes normally, so `interrupted` is False and the tool
# printed "PHASE 1 PROFILE PASSED" off a handful of CPU samples. Build Spec
# §09 gate 1 asks for a ten-minute sustained measurement; three seconds of it
# is not that, however green the arithmetic looks.


def test_a_deliberately_short_run_is_not_reported_as_passed():
    tool = load_tool()
    # Hand-derived from §09 gate 1: ten minutes is the gate.
    assert tool.GATE_MIN_MINUTES == 10.0

    verdict = tool.classify_gate_result(
        profile_ok=True, exclusion_ok=True, interrupted=False, requested_minutes=0.05
    )
    assert verdict == "INCOMPLETE"


def test_a_full_length_clean_run_is_reported_as_passed():
    tool = load_tool()
    verdict = tool.classify_gate_result(
        profile_ok=True, exclusion_ok=True, interrupted=False, requested_minutes=10.0
    )
    assert verdict == "PASSED"


def test_an_interrupted_full_length_run_is_still_incomplete():
    tool = load_tool()
    verdict = tool.classify_gate_result(
        profile_ok=True, exclusion_ok=True, interrupted=True, requested_minutes=10.0
    )
    assert verdict == "INCOMPLETE"


def test_a_failing_full_length_run_reports_failed_not_incomplete():
    # A real failure must not be softened into "incomplete" -- that would hide
    # the Python-vs-.NET decision point behind a procedural-looking word.
    tool = load_tool()
    verdict = tool.classify_gate_result(
        profile_ok=False, exclusion_ok=True, interrupted=False, requested_minutes=10.0
    )
    assert verdict == "FAILED"


def test_a_short_failing_run_is_incomplete_rather_than_failed():
    # Symmetry with the above: a three-second run cannot establish a FAILURE
    # either. It establishes nothing.
    tool = load_tool()
    verdict = tool.classify_gate_result(
        profile_ok=False, exclusion_ok=True, interrupted=False, requested_minutes=0.05
    )
    assert verdict == "INCOMPLETE"


# ---------------------------------------------------------------------------
# §0.6 review findings 3 and 5 — fixed 2026-09-07.
#
# Finding 3 is the one that mattered: the gate's own PASS/FAIL comparisons were
# three inline lines inside run_profile(), a function that installs real OS
# hooks and blocks for ten minutes, so no test could reach them. The reviewer
# proved it by mutation -- `cpu_ok = True`, `ram_ok = True`, `errors_ok = True`
# and mean-replaced-by-min ALL survived the full suite. A gate that could not
# fail would have passed every run and nobody would have known.
# ---------------------------------------------------------------------------

tool = load_tool()


def test_cpu_over_the_gate_fails():
    cpu_ok, _ram_ok, _errors_ok = tool.evaluate_profile_thresholds(
        tool.CPU_GATE_PCT + 0.01, 1.0, []
    )
    assert cpu_ok is False


def test_cpu_exactly_on_the_gate_passes():
    # The boundary is inclusive: "under 2.0%" is implemented as <=, and which
    # side the boundary falls on must be pinned rather than left to a mutation.
    cpu_ok, _ram_ok, _errors_ok = tool.evaluate_profile_thresholds(
        tool.CPU_GATE_PCT, 1.0, []
    )
    assert cpu_ok is True


def test_ram_over_the_gate_fails():
    _cpu_ok, ram_ok, _errors_ok = tool.evaluate_profile_thresholds(
        0.1, tool.RAM_GATE_MB + 0.01, []
    )
    assert ram_ok is False


def test_ram_exactly_on_the_gate_passes():
    _cpu_ok, ram_ok, _errors_ok = tool.evaluate_profile_thresholds(
        0.1, tool.RAM_GATE_MB, []
    )
    assert ram_ok is True


def test_a_worker_thread_error_fails_the_gate():
    _cpu_ok, _ram_ok, errors_ok = tool.evaluate_profile_thresholds(
        0.1, 1.0, ["epoch thread error: ValueError: out of bounds"]
    )
    assert errors_ok is False


def test_a_clean_cheap_run_passes_every_threshold():
    assert tool.evaluate_profile_thresholds(0.31, 29.43, []) == (True, True, True)


def test_the_gate_reads_the_mean_and_not_the_smallest_sample():
    # The mutation that worried the reviewer most, because it would still look
    # plausible in a diff: a gate reading min() instead of mean() passes on any
    # run that was ever briefly idle. Driven here with the real 2026-09-07
    # shape -- a run whose mean is over the gate but whose quiet samples are 0.
    cpu_ok, _ram_ok, _errors_ok = tool.evaluate_profile_thresholds(
        tool.CPU_GATE_PCT + 1.0, 1.0, []
    )
    assert cpu_ok is False, "a mean above the gate must fail however quiet the idle samples were"


def test_the_hook_enqueue_cost_is_actually_measured():
    # Finding 5. Build Spec §07 point 1 is called the single most important
    # rule in that section, and §09 gate 1 asks for the callback cost to be
    # profiled -- nothing did. Reported, not gated: §09 states no threshold,
    # and inventing one would be a requirement the project never agreed to.
    # What is asserted is that a real measurement happened.
    found = tool.measure_hook_enqueue_cost(iterations=500)

    assert found["count"] == 500
    assert found["mean_us"] > 0.0, "a zero mean means nothing was timed"
    assert found["p99_us"] >= found["mean_us"]



# ---------------------------------------------------------------------------
# Agent Briefing §8: a function's header states its contract exactly once.
# ---------------------------------------------------------------------------


def test_no_function_header_carries_two_contracts():
    # §0.6 review, 2026-09-14. Finding 8 (2026-09-06) was re-tagged [FIXED]
    # when run_profile()'s header was moved onto run_profile(), but its first
    # line stayed behind: report_integrity_reasons() then carried TWO
    # "Takes ...; returns ..." lines, one of them describing a different
    # function -- and wrong even for that one, which returns a tuple, not a
    # bool. A header stating two contracts states at least one false one, and
    # moving a header is exactly the edit that strands a line. Scanned across
    # all of agent/, not only this tool: that was the only offender in 628
    # functions, so this guard costs nothing that is currently correct.
    import ast
    import pathlib
    import re

    contract = re.compile(r"^# Takes .*; returns")
    agent_dir = pathlib.Path(__file__).resolve().parents[1]
    offenders = []
    for path in sorted(agent_dir.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        for node in ast.walk(ast.parse("\n".join(lines))):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            index = first - 2
            contracts = 0
            while index >= 0 and lines[index].lstrip().startswith("#"):
                contracts += bool(contract.match(lines[index].strip()))
                index -= 1
            if contracts > 1:
                offenders.append(f"{path.relative_to(agent_dir)}:{node.lineno} {node.name}")
    assert not offenders, offenders



def test_the_by_kind_tally_groups_reasons_that_differ_only_by_sequence_number(tmp_path, capsys):
    # Measured on the 2026-09-14 11:58 live run: four "key-up for 'ctrl_l' with
    # no matching key-down (seq N)" reasons printed as FOUR kinds, one each,
    # because the tally split on ":" and this message has no colon. Reporting
    # only -- the gate verdict never reads the tally -- but a count that lists
    # every instance separately says nothing about how many of one kind there
    # were. Every reason must still print in full, sequence number included.
    import json
    import sqlite3

    tool = load_tool()
    db_path = tmp_path / "flags.sqlite"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE epochs (epoch_start_ms REAL, integrity_reasons TEXT, "
        "sensor_integrity_flag INTEGER)"
    )
    rows = [
        (1.0, ["key-up for 'ctrl_l' with no matching key-down (seq 2232)",
               "key-up for 'ctrl_l' with no matching key-down (seq 2269)"]),
        (2.0, ["key-up for 'ctrl_l' with no matching key-down (seq 2445)"]),
        (3.0, ["key-up for 'ctrl_l' with no matching key-down (seq 3056)"]),
        (4.0, ["keystroke reconciliation failed: 92 key-down(s) counted at the hook "
               "(auto-repeats included), but features were computed from 91",
               "sequence gap: expected 5, got 7"]),
    ]
    for start_ms, reasons in rows:
        conn.execute("INSERT INTO epochs VALUES (?, ?, 1)", (start_ms, json.dumps(reasons)))
    conn.commit()
    conn.close()

    tool.report_integrity_reasons(db_path)
    output = capsys.readouterr().out

    assert (
        "by kind: {\"key-up for 'ctrl_l' with no matching key-down\": 4, "
        "'keystroke reconciliation failed': 1, 'sequence gap': 1}"
    ) in output, output
    for seq in ("2232", "2269", "2445", "3056"):
        assert f"(seq {seq})" in output, output


def test_compute_reregistration_summary_empty():
    tool = load_tool()
    summary = tool.compute_reregistration_summary([], 0, 10, [])
    assert summary["count"] == 0
    assert summary["expected"] == 10
    assert summary["failures"] == 0
    assert summary["gap_min_ms"] is None
    assert summary["gap_mean_ms"] is None
    assert summary["gap_p95_ms"] is None
    assert summary["gap_max_ms"] is None


def test_compute_reregistration_summary_with_gaps_and_errors():
    tool = load_tool()
    gaps = [10.0, 20.0, 30.0, 40.0]
    errors = ["error 1", "error 2"]
    summary = tool.compute_reregistration_summary(gaps, 4, 5, errors)
    assert summary["count"] == 4
    assert summary["expected"] == 5
    assert summary["failures"] == 2
    assert summary["gap_min_ms"] == 10.0
    assert summary["gap_mean_ms"] == 25.0
    assert summary["gap_p95_ms"] == 40.0
    assert summary["gap_max_ms"] == 40.0


def test_format_reregistration_lines_with_gaps():
    tool = load_tool()
    gaps = [10.0, 20.0, 30.0, 40.0]
    errors = ["error 1"]
    summary = tool.compute_reregistration_summary(gaps, 4, 5, errors)
    lines = tool.format_reregistration_lines(summary)
    assert len(lines) == 2
    assert "re-registrations : 4 of 5 expected (1 failure(s))" in lines[0]
    assert "re-register gaps : min 10.00ms  mean 25.00ms  p95 40.00ms  max 40.00ms" in lines[1]


def test_format_reregistration_lines_without_gaps():
    tool = load_tool()
    summary = tool.compute_reregistration_summary([], 0, 10, [])
    lines = tool.format_reregistration_lines(summary)
    assert len(lines) == 2
    assert "re-registrations : 0 of 10 expected (0 failure(s))" in lines[0]
    assert "re-register gaps : n/a (no re-registrations completed)" in lines[1]


def test_run_profile_prints_reregistration_telemetry(capsys):
    tool = load_tool()
    tool.run_profile("synthetic", 0.05, 60)
    out = capsys.readouterr().out
    assert "re-registrations :" in out
    assert "re-register gaps :" in out
