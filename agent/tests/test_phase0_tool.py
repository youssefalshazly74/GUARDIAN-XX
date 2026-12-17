"""Tests for the Phase 0 validation runner's own logic.

The Phase 0 review flagged that this file had no tests at all — including
percent_error() and report_tolerance(), which are the arithmetic that decides
whether the ±5% gate passes. An untested gate calculator is the same failure
as a gate reported without a number behind it: the verdict looks authoritative
and nothing has checked it.

The interactive routines are not tested here — they require a human at a
keyboard by design. What is tested is everything around them that decides a
verdict or shapes captured data.
"""

import ast
import importlib.util
import re
import signal
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "agent" / "tools" / "phase0_sensor_validation.py"


# Loads the Phase 0 runner as a module.
# Takes nothing; returns the loaded module. Loaded by path because the tool
# lives outside the agent.src package tree.
def load_tool():
    spec = importlib.util.spec_from_file_location("phase0_tool", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = load_tool()

from agent.src.features.integrity import evaluate_epoch_integrity  # noqa: E402
from agent.src.features.keystrokes import KeyEvent  # noqa: E402


# --- the gate arithmetic ----------------------------------------------------


def test_percent_error_of_an_exact_match_is_zero():
    assert tool.percent_error(60.0, 60.0) == 0.0


def test_percent_error_worked_by_hand():
    # |57 - 60| / 60 = 0.05 = 5%.
    assert tool.percent_error(57.0, 60.0) == pytest.approx(5.0)
    # |63 - 60| / 60 = 0.05 = 5%.
    assert tool.percent_error(63.0, 60.0) == pytest.approx(5.0)
    # |45 - 60| / 60 = 0.25 = 25%.
    assert tool.percent_error(45.0, 60.0) == pytest.approx(25.0)


def test_percent_error_is_symmetric_in_direction():
    # Over-reporting and under-reporting by the same amount are equally wrong.
    assert tool.percent_error(55.0, 60.0) == pytest.approx(tool.percent_error(65.0, 60.0))


def test_percent_error_against_zero_baseline_is_infinite_not_zero():
    # If the manual count is 0 and we measured something, that is a total
    # miscount. Returning 0.0 here would let it sail through the gate.
    assert tool.percent_error(1.0, 0.0) == float("inf")
    assert tool.percent_error(0.0, 0.0) == 0.0


def test_gate_tolerance_is_five_percent():
    assert tool.GATE_TOLERANCE_PCT == 5.0


def test_tolerance_boundary_is_inclusive(capsys):
    # "within ±5%" includes exactly 5%. A stricter reading would fail a
    # measurement the Directive calls passing.
    assert tool.report_tolerance("exactly at bound", 57.0, 60.0) is True
    assert tool.report_tolerance("just past bound", 56.9, 60.0) is False
    capsys.readouterr()


def test_report_tolerance_prints_the_actual_number(capsys):
    # The Directive bans reporting a gate without the figure behind it, so the
    # reporter must always print measured, manual and the error.
    tool.report_tolerance("wpm", 61.0, 60.0)
    out = capsys.readouterr().out
    assert "61.00" in out and "60.00" in out and "1.67%" in out


def test_report_exact_has_no_tolerance(capsys):
    # Reconciliation identities are exact; off-by-one is a failure.
    assert tool.report_exact("identity", 20, 20) is True
    assert tool.report_exact("identity", 19, 20) is False
    capsys.readouterr()


# --- the prompt-Enter artefact ---------------------------------------------


def test_prompt_enter_is_dropped():
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=50.0, key="a", is_down=False),
        KeyEvent(seq=2, t_ms=9000.0, key="enter", is_down=True),
        KeyEvent(seq=3, t_ms=9050.0, key="enter", is_down=False),
    ]
    kept = tool.drop_prompt_enter(events)
    assert [e.key for e in kept] == ["a", "a"]


def test_dropping_enter_protects_the_active_time_span():
    # The real damage was not the phantom character, it was the span: the
    # operator's pause before reaching for Enter stretched first-to-last and
    # depressed WPM.
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=1000.0, key="b", is_down=True),
        KeyEvent(seq=2, t_ms=9000.0, key="enter", is_down=True),
    ]
    kept = [e for e in tool.drop_prompt_enter(events) if e.is_down]
    span_s = (kept[-1].t_ms - kept[0].t_ms) / 1000.0
    assert span_s == 1.0  # not 9.0


def test_drop_prompt_enter_on_empty_list():
    assert tool.drop_prompt_enter([]) == []


# --- the capture layer ------------------------------------------------------


def test_recorder_preserves_sequence_order_under_contention():
    # Sequence numbering and enqueueing happen under one lock precisely so
    # queue order cannot disagree with sequence order for reasons that are not
    # event loss.
    recorder = tool.EventRecorder()

    def hammer_keys():
        for _ in range(2000):
            recorder._on_key("a", True)

    def hammer_clicks():
        for i in range(2000):
            recorder._on_click(i, i, "left", True)

    threads = [threading.Thread(target=hammer_keys), threading.Thread(target=hammer_clicks)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    _keys, _clicks, seqs, _enqueued = recorder.drain()
    assert seqs == list(range(4000))


def test_recorder_counts_enqueued_events_hook_side():
    # This counter is the only number in the tool sourced from somewhere other
    # than the drained list, which is what lets the reconciliation fail at all.
    recorder = tool.EventRecorder()
    for _ in range(7):
        recorder._on_key("a", True)
        recorder._on_key("a", False)
    for i in range(3):
        recorder._on_click(i, i, "left", True)
        recorder._on_click(i, i, "left", False)

    _keys, _clicks, _seqs, (key_downs, click_downs) = recorder.drain()
    assert key_downs == 7  # key-ups are not counted
    assert click_downs == 3  # button releases are not counted


def test_draining_resets_the_enqueued_counters():
    # The bug this guards against: a discard-drain that throws events away but
    # leaves their counter increments behind. Every routine begins with one, so
    # the next reconciliation saw more enqueued than drained and raised
    # sensor_integrity_flag on a healthy sensor.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    _k, _c, _s, first = recorder.drain()
    assert first == (1, 0)
    _k, _c, _s, second = recorder.drain()
    assert second == (0, 0)


def test_discard_drain_does_not_inflate_the_next_reconciliation():
    # Exactly the sequence every routine performs: prompt, discard-drain,
    # capture, drain-and-reconcile.
    recorder = tool.EventRecorder()
    for _ in range(5):  # noise from the previous prompt
        recorder._on_key("x", True)
    recorder.drain()  # the discard

    for _ in range(4):  # the routine's real input
        recorder._on_key("a", True)
    keys, _clicks, _seqs, (enqueued_key_downs, _c) = recorder.drain()

    drained_downs = sum(1 for e in keys if e.is_down)
    assert enqueued_key_downs == drained_downs == 4  # not 9 vs 4


def test_recorder_drops_click_releases_but_keeps_key_releases():
    # A double click is defined by presses, so only click presses are kept.
    # Key releases must survive — dwell time needs them.
    recorder = tool.EventRecorder()
    recorder._on_click(5, 5, "left", True)
    recorder._on_click(5, 5, "left", False)
    recorder._on_key("a", True)
    recorder._on_key("a", False)

    keys, clicks, seqs, _enqueued = recorder.drain()
    assert len(clicks) == 1
    assert len(keys) == 2
    assert len(seqs) == 4  # every raw event still got a sequence number


def test_drain_empties_the_queue():
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    recorder.drain()
    keys, clicks, seqs, enqueued = recorder.drain()
    assert (keys, clicks, seqs) == ([], [], [])
    assert enqueued == (0, 0)


def test_test_paragraph_is_typable_without_modifiers():
    # The paragraph is deliberately lowercase: a capital would add shift
    # presses and change what the character-count ground truth means.
    assert tool.TEST_PARAGRAPH == tool.TEST_PARAGRAPH.lower()
    assert len(tool.TEST_PARAGRAPH) > 100


def test_prompt_enter_does_not_break_the_keystroke_reconciliation():
    # Regression guard for a real off-by-one. The hook-side counter sees the
    # Enter that submits the console prompt; drop_prompt_enter removes it for
    # feature computation. If a routine reassigns its raw event list to the
    # dropped version, the two sides of the reconciliation permanently differ
    # by exactly one and sensor_integrity_flag fires on a healthy sensor, every
    # single run. Reconciliation compares the two RAW streams; only the feature
    # path drops Enter.
    from agent.src.features.integrity import evaluate_epoch_integrity
    from agent.src.features.keystrokes import count_keydowns

    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    for _ in range(90):  # auto-repeats of a held key
        recorder._on_key("a", True)
    recorder._on_key("a", False)
    recorder._on_key("enter", True)  # the Enter that submits the prompt
    recorder._on_key("enter", False)

    key_events, _clicks, seqs, (enqueued_key_downs, _c) = recorder.drain()

    # Reconciliation: raw against raw.
    assert enqueued_key_downs == tool.count_keydowns(key_events) == 92
    result = evaluate_epoch_integrity(
        seqs=seqs,
        raw_click_count=0,
        singles=0,
        doubles=0,
        captured_keydown_count=enqueued_key_downs,
        computed_from_count=tool.count_keydowns(key_events),
    )
    assert result.flag is False, result.reasons

    # Features: Enter excluded, and the held key still collapses to one press.
    from agent.src.features.keystrokes import exclude_auto_repeat

    typed = tool.drop_prompt_enter(key_events)
    assert count_keydowns(typed) == 91
    assert count_keydowns(exclude_auto_repeat(typed)) == 1


# --- structural guards, checked against the AST rather than the source text --
#
# These replace a single-substring assertion that guarded exactly one spelling
# of the defect. Renaming the variable, or removing the space around the "=",
# defeated it completely -- the whole suite stayed green against a routine
# broken in precisely the way the guard was written to prevent. A structural
# check cannot be dodged by formatting.


# Parses the tool. Takes nothing; returns its AST module node.
def _tool_ast():
    return ast.parse(TOOL_PATH.read_text(encoding="utf-8"))


# Finds the seven interactive routines. Takes the tool AST; returns the
# FunctionDef nodes whose names begin with "routine_".
def _routine_functions(tree):
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name.startswith("routine_")
    ]


# Finds a self-reassignment through a call: X = callee(X, ...) for any name X.
# Takes the AST and the callee name; returns a list of (variable, line number).
#
# Matching on the shape rather than on one variable name is the entire point.
# The original defect was written with key_events; the same defect written with
# any other name is identical, and the old guard could not see it.
def _self_reassignments_through(tree, callee_name):
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not isinstance(target, ast.Name) or not isinstance(value, ast.Call):
            continue
        called = value.func
        name = called.id if isinstance(called, ast.Name) else getattr(called, "attr", None)
        if name != callee_name or not value.args:
            continue
        first = value.args[0]
        if isinstance(first, ast.Name) and first.id == target.id:
            hits.append((target.id, node.lineno))
    return hits


def test_no_routine_reassigns_its_raw_event_list():
    # The original defect: two of seven routines reassigned the drained event
    # list to its Enter-stripped version, then reconciled a hook-side count
    # that still included that Enter against a feature-side count that no
    # longer did. The two sides differed by exactly 1 on a healthy sensor and
    # raised sensor_integrity_flag on every live run.
    hits = _self_reassignments_through(_tool_ast(), "drop_prompt_enter")
    assert hits == [], (
        "a routine reassigns its raw event list through drop_prompt_enter(); "
        "keep the drained list under its own name for the reconciliation and "
        f"use a separate name for the filtered list. Found: {hits}"
    )


def test_every_routine_routes_its_integrity_check_through_the_funnel():
    # evaluate_routine_integrity() is what adds the hook-side drop count that
    # evaluate_epoch_integrity() cannot see. A routine calling the latter
    # directly is silently exempt from overflow detection -- which is how all
    # seven came to be exempt.
    offenders = []
    for function in _routine_functions(_tool_ast()):
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "evaluate_epoch_integrity"
            ):
                offenders.append((function.name, node.lineno))
    assert offenders == [], (
        "a routine calls evaluate_epoch_integrity() directly and so cannot "
        f"detect a dropped event; call evaluate_routine_integrity(). {offenders}"
    )


def test_every_routine_actually_runs_an_integrity_check():
    # routine_heatmap ran no integrity check at all until the Phase 0 review
    # found it. Absence is as much a defect as a wrong check.
    missing = [
        function.name
        for function in _routine_functions(_tool_ast())
        if not [
            node
            for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "evaluate_routine_integrity"
        ]
    ]
    assert missing == [], f"routine(s) run no integrity check at all: {missing}"


def test_enqueue_side_counts_are_never_derived_from_the_drained_list():
    # raw_click_count and captured_keydown_count are the independent,
    # hook-side halves of the section 07 reconciliations. Passing a computed
    # expression -- len(clicks), tool.count_keydowns(key_events) -- makes the check
    # compare the classifier against the very list it partitioned, which is an
    # identity that holds by construction and can never fail. That tautology
    # has now appeared three times in this codebase, in three different files,
    # so it is worth a structural guard rather than a comment.
    offenders = []
    for function in _routine_functions(_tool_ast()):
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                if keyword.arg not in ("raw_click_count", "captured_keydown_count"):
                    continue
                if not isinstance(keyword.value, (ast.Name, ast.Constant)):
                    offenders.append(
                        (function.name, keyword.arg, ast.unparse(keyword.value), node.lineno)
                    )
    assert offenders == [], (
        "an enqueue-side count is a computed expression, which makes the "
        f"reconciliation a tautology: {offenders}"
    )


# --- queue overflow must reach sensor_integrity_flag ------------------------


def test_a_queue_overflow_is_now_visible_to_section_07s_reconciliation():
    # REPLACES a characterisation test that recorded the OPPOSITE and was
    # correct when written: before the 2026-09-06 counter hoist (Build Spec §07
    # dated note) a dropped event was missing from the drained list AND from
    # the hook-side counter, so the two sides of the reconciliation agreed with
    # each other and were both wrong, and §07's own check was blind.
    #
    # The old test asserted `blind.flag is False` — "15 events lost, nothing
    # raised". That blindness has been removed, so the characterisation is
    # obsolete and is replaced rather than deleted, with its finding kept as
    # the sequence-contiguity assertion below.
    recorder = tool.EventRecorder(max_events=10)
    for i in range(25):
        recorder._on_click(i, i, "left", True)

    _keys, clicks, seqs, (_key_downs, enqueued_clicks) = recorder.drain()

    assert recorder.dropped_last_drain() == 15
    # Raw is what the OS delivered; drained is what survived. They now differ.
    assert enqueued_clicks == 25
    assert len(clicks) == 10
    # STILL TRUE, and still the reason the explicit drop check has to exist:
    # a TAIL drop leaves the surviving sequence numbers contiguous, so the gap
    # check has nothing to find. Measured, not assumed.
    assert seqs == list(range(10))

    caught = evaluate_epoch_integrity(
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=len(clicks),
        doubles=0,
        captured_keydown_count=0,
        computed_from_count=0,
    )
    assert caught.flag is True
    assert any("click reconciliation failed" in r for r in caught.reasons)


def test_a_queue_overflow_sets_the_integrity_flag():
    recorder = tool.EventRecorder(max_events=10)
    for i in range(25):
        recorder._on_click(i, i, "left", True)

    _keys, _clicks, seqs, (_key_downs, enqueued_clicks) = recorder.drain()

    integrity = tool.evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=enqueued_clicks,
        doubles=0,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=tool.NO_KEYBOARD_INPUT,
    )
    assert integrity.flag is True
    assert any("15 event(s) dropped at the hook" in reason for reason in integrity.reasons)


def test_a_clean_drain_leaves_the_integrity_flag_false():
    # The same call shape with nothing dropped must stay quiet, or the check
    # would fail every healthy gate run -- the exact fault the prompt-Enter
    # regression caused.
    recorder = tool.EventRecorder(max_events=100)
    for i in range(25):
        recorder._on_click(i, i, "left", True)

    _keys, _clicks, seqs, (_key_downs, enqueued_clicks) = recorder.drain()

    assert recorder.dropped_last_drain() == 0
    integrity = tool.evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=enqueued_clicks,
        doubles=0,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=tool.NO_KEYBOARD_INPUT,
    )
    assert integrity.flag is False
    assert integrity.reasons == []


def test_the_drop_count_is_scoped_to_one_drain_window():
    # A discard-drain must not carry its drops into the measured window, and a
    # clean measured window must not inherit the previous one's.
    recorder = tool.EventRecorder(max_events=5)
    for i in range(12):
        recorder._on_click(i, i, "left", True)
    recorder.drain()  # the discard every routine begins with
    assert recorder.dropped_last_drain() == 7

    for i in range(3):
        recorder._on_click(i, i, "left", True)
    recorder.drain()
    assert recorder.dropped_last_drain() == 0


# --- a click lost after enqueue must break the reconciliation ---------------


def test_a_click_lost_after_enqueue_fails_the_reconciliation():
    # Build Spec section 07's stated case: 10 double-clicks performed, 1
    # recorded. Here in its mildest form -- 20 clicks enqueued, 19 reaching
    # the feature path. The loss is at the tail, so sequence numbers stay
    # contiguous and the gap check cannot see it either.
    recorder = tool.EventRecorder()
    for _ in range(20):
        recorder._on_click(100, 100, "left", True)

    _keys, clicks, _seqs, (_key_downs, enqueued_clicks) = recorder.drain()
    assert enqueued_clicks == 20

    surviving = clicks[:-1]
    singles, doubles, anomalies = tool.classify_clicks_with_integrity(surviving, 500)
    assert anomalies == []  # so the flag below can only come from the reconciliation
    seqs = [click.seq for click in surviving]

    against_the_hook = tool.evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=singles,
        doubles=doubles,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=tool.NO_KEYBOARD_INPUT,
    )
    assert against_the_hook.flag is True

    # The implementation this replaced reconciled the classifier against the
    # very list it had just partitioned. Same lost click, no complaint.
    against_itself = tool.evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=len(surviving),
        singles=singles,
        doubles=doubles,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=tool.NO_KEYBOARD_INPUT,
    )
    assert against_itself.flag is False


def test_routine_stress_double_clicks_detects_a_click_lost_downstream(monkeypatch):
    # Drives the real routine, not a re-implementation of it, because the
    # defect was in how the routine wired the check -- not in the check.
    recorder = tool.EventRecorder()
    prompts = {"count": 0}

    def scripted_input(_prompt=""):
        prompts["count"] += 1
        if prompts["count"] == 2:  # the "fire the clicks now" prompt
            for _ in range(20):
                recorder._on_click(100, 100, "left", True)
        return ""

    monkeypatch.setattr("builtins.input", scripted_input)

    real_drain = recorder.drain

    def lossy_drain():
        keys, clicks, seqs, enqueued = real_drain()
        if len(clicks) == 20:  # one click vanishes between hook and features
            return keys, clicks[:-1], seqs[:-1], enqueued
        return keys, clicks, seqs, enqueued

    monkeypatch.setattr(recorder, "drain", lossy_drain)

    results = tool.routine_stress_double_clicks(recorder, 500)
    assert results[-1] is False  # sensor_integrity_flag was expected False and was not



# --- the two previously-broken routines, driven behaviourally ---------------
#
# The regression test written when the prompt-Enter bug was fixed asserts over
# its own local variables about EventRecorder -- which was never the broken
# part -- so it passes against a routine broken exactly the old way. These
# drive the real routine functions instead. They are drivable without a human:
# substituting builtins.input is enough, because the routines take their events
# from the recorder rather than from the OS directly.


# Builds a scripted operator for one routine.
# Takes the recorder, the answers to give in order, and a mapping of
# prompt-index -> callable that fires events before that prompt returns.
# Returns the stand-in for builtins.input.
#
# The Enter that submits each prompt is fired as a real event, because on a
# live run the hook captures it and the reconciliation has to survive that.
def _scripted_operator(recorder, answers, actions):
    state = {"n": 0}

    def scripted_input(_prompt=""):
        state["n"] += 1
        action = actions.get(state["n"])
        if action is not None:
            action()
        recorder._on_key("enter", True)  # the operator submitting the prompt
        recorder._on_key("enter", False)
        return answers[state["n"] - 1] if state["n"] <= len(answers) else ""

    return scripted_input


# Fires one physical key press held long enough for the OS to auto-repeat.
# Takes the recorder, the key, and how many repeat key-downs to generate;
# returns nothing.
def _hold_key(recorder, key, repeats):
    recorder._on_key(key, True)
    for _ in range(repeats):
        recorder._on_key(key, True)  # OS auto-repeat: key-downs with no key-up
    recorder._on_key(key, False)


def test_routine_stress_held_key_stays_clean_on_a_healthy_sensor(monkeypatch, capsys):
    # This is the test that fails against the pre-fix implementation. The bug
    # was a false sensor_integrity_flag on a perfectly healthy sensor, every
    # single run, caused by reconciling a hook-side count that included the
    # prompt-terminating Enter against a feature-side count that had had it
    # stripped. Nothing about EventRecorder was wrong, which is why a test at
    # that level could not see it.
    recorder = tool.EventRecorder()
    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder,
            answers=["", "", "3.0"],  # ready, held, stopwatch reading
            actions={2: lambda: _hold_key(recorder, "a", repeats=90)},
        ),
    )

    results = tool.routine_stress_held_key(recorder)
    output = capsys.readouterr().out

    assert all(results), output  # every gate check in the routine passed
    assert "sensor_integrity_flag" in output
    assert "91" in output  # 92 raw downs minus the prompt Enter
    assert "after auto-repeat filtering: 1" in output  # one physical press


def test_routine_stress_held_key_flags_an_event_lost_after_the_hook_counted_it(
    monkeypatch, capsys
):
    # The other half: the check must still be able to fail. One key-down is
    # removed from the drained list after the hook has already counted it --
    # loss between the hook and the feature path, exactly what §07's keystroke
    # reconciliation exists to catch.
    recorder = tool.EventRecorder()
    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder,
            answers=["", "", "3.0"],
            actions={2: lambda: _hold_key(recorder, "a", repeats=90)},
        ),
    )

    real_drain = recorder.drain

    def lossy_drain():
        keys, clicks, seqs, enqueued = real_drain()
        # The loss is simulated by mutating the drained list IN PLACE rather
        # than returning a rebuilt one. That is the faithful model: a routine
        # never rebuilds its stream, so a rebuilt list is a shape the shipped
        # code cannot produce -- and since 2026-09-07 the funnel verifies by
        # IDENTITY that it was handed the object drain() returned, so a
        # substitute list would be rejected as a tool defect instead of
        # exercising the reconciliation this test is about.
        if len(keys) > 10:  # the measured window, not the discard
            del keys[-2]
            return keys, clicks, seqs[:-1], enqueued
        return keys, clicks, seqs, enqueued

    monkeypatch.setattr(recorder, "drain", lossy_drain)

    results = tool.routine_stress_held_key(recorder)
    output = capsys.readouterr().out

    assert results[-1] is False, output  # sensor_integrity_flag was not False
    assert "reconciliation failed" in output

# --- per-routine redo -------------------------------------------------------
#
# These exist because of a real operator run: routine 3 rejects outright on a
# fifth click, and with no way to redo one routine the only recovery was Ctrl+C
# and re-running all seven. Four minutes of correct work was thrown away by a
# single mis-click. The property that matters most is the first test's: a redo
# must REPLACE its attempt, because a redo that appended would let a failed
# first try drag down a gate the sensor actually passed.


# Builds a module whose routines are stubs, with the OS calls neutered.
# Takes the stub specs and the operator's keystrokes; returns the module.
def _tool_with_stub_routines(monkeypatch, specs, answers):
    tool = load_tool()

    class FakeRecorder:
        def start(self):
            pass

        def stop(self):
            pass

        def drain(self):
            return ([], [], [], (0, 0))

    monkeypatch.setattr(tool, "EventRecorder", FakeRecorder)
    monkeypatch.setattr(tool, "enable_dpi_awareness", lambda: True)
    monkeypatch.setattr(tool, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(tool, "get_double_click_ms", lambda: 500)
    monkeypatch.setattr(tool, "screen_size", lambda: (2880, 1800))
    monkeypatch.setattr(tool, "ROUTINE_SPECS", specs)
    monkeypatch.setattr(tool, "ALL_CODES", [code for code, _l, _c in specs])

    replies = iter(answers)
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(replies))
    return tool


def test_a_redo_replaces_the_failed_attempt_rather_than_adding_to_it(monkeypatch, tmp_path):
    calls = {"n": 0}

    def flaky(_rec, _dc):
        calls["n"] += 1
        return [False, True] if calls["n"] == 1 else [True, True]

    # "" at the failure prompt means redo; "" at the pass prompt means continue.
    tool = _tool_with_stub_routines(monkeypatch, [("R1", "flaky", flaky)], ["", ""])
    rc = tool._run(tmp_path / "t.txt", ["R1"], False)

    assert calls["n"] == 2, "the operator's redo did not re-run the routine"
    # 2/2, not 3/4: the discarded attempt must leave no trace in the tally.
    assert rc == 0, "a passing redo should still let the gate pass"


def test_a_crashing_routine_does_not_destroy_the_whole_session(monkeypatch, tmp_path, capsys):
    # Found by the §0.6 reviewer, 2026-09-07. A defect in the gate TOOL used to
    # propagate out of the routine loop and end the process, discarding every
    # routine already completed -- roughly eleven operator minutes lost to a
    # traceback, with none of the tool's own FAIL-and-re-run flow. The routine
    # that crashes must fail; the ones after it must still run.
    calls = {"n": 0}

    def crashes(_rec, _dc):
        calls["n"] += 1
        raise ValueError("a defect in the gate tool, not in the sensor")

    def healthy(_rec, _dc):
        calls["n"] += 1
        return [True]

    tool = _tool_with_stub_routines(
        monkeypatch,
        [("R1", "boom", crashes), ("R2", "ok", healthy)],
        ["k", ""],  # keep the crashed routine as failed, then continue
    )
    rc = tool._run(tmp_path / "t.txt", ["R1", "R2"], False)
    output = capsys.readouterr().out

    assert calls["n"] == 2, "the run stopped at the crash instead of continuing"
    assert rc == 1, "a crashed routine must fail the gate"
    assert "ROUTINE R1 CRASHED" in output
    assert "ValueError" in output
    assert "not in your sensor" in output  # the operator must not misread it


def test_keeping_a_failed_routine_keeps_it_failed(monkeypatch, tmp_path):
    calls = {"n": 0}

    def always_fails(_rec, _dc):
        calls["n"] += 1
        return [False, True]

    tool = _tool_with_stub_routines(monkeypatch, [("R1", "bad", always_fails)], ["k"])
    rc = tool._run(tmp_path / "t.txt", ["R1"], False)

    assert calls["n"] == 1, "'keep' must not silently re-run the routine"
    assert rc == 1, "a kept failure must still fail the gate"


def test_stopping_early_is_never_reported_as_a_gate_verdict(monkeypatch, tmp_path, capsys):
    specs = [("R1", "a", lambda _r, _d: [True]), ("R2", "b", lambda _r, _d: [True])]
    tool = _tool_with_stub_routines(monkeypatch, specs, ["a"])
    rc = tool._run(tmp_path / "t.txt", ["R1", "R2"], False)
    out = capsys.readouterr().out

    assert rc == 1
    assert "NOT A GATE RESULT" in out
    assert "R2" in out, "the routines that never ran must be named"
    assert "Gate PASSED" not in out


def test_a_partial_run_never_claims_the_gate(monkeypatch, tmp_path, capsys):
    # --only exists to recheck one routine. Build Spec §09 wants all seven in
    # one run, so a partial run that printed "PASSED" would be a claim nobody
    # is entitled to make.
    specs = [("R1", "a", lambda _r, _d: [True]), ("R2", "b", lambda _r, _d: [True])]
    tool = _tool_with_stub_routines(monkeypatch, specs, [""])
    rc = tool._run(tmp_path / "t.txt", ["R1"], True)
    out = capsys.readouterr().out

    assert rc == 1
    assert "NOT A GATE RESULT" in out
    assert "Gate PASSED" not in out


def test_a_clean_full_run_still_passes(monkeypatch, tmp_path, capsys):
    # The counterpart to the four tests above: none of this may have made a
    # genuinely good run unable to pass.
    specs = [("R1", "a", lambda _r, _d: [True, True]), ("R2", "b", lambda _r, _d: [True])]
    tool = _tool_with_stub_routines(monkeypatch, specs, ["", ""])
    rc = tool._run(tmp_path / "t.txt", ["R1", "R2"], False)

    assert rc == 0
    assert "Gate PASSED" in capsys.readouterr().out


def test_every_routine_code_is_unique_and_ordered():
    # The codes are how the operator names a routine to redo, so a duplicate
    # would make --only ambiguous, and ALL_CODES must match the specs exactly
    # or the "not run" list would name routines that do not exist.
    tool = load_tool()
    codes = [code for code, _label, _call in tool.ROUTINE_SPECS]
    assert len(codes) == len(set(codes)), "duplicate routine code"
    assert codes == tool.ALL_CODES
    # 7 until 2026-09-07, when §09 gained R5 (Ctrl held across shortcuts) by
    # dated note. Pinned deliberately: a routine silently dropped from the
    # table would shrink the gate without failing anything.
    assert len(codes) == 8, "Build Spec §09 requires eight routines"
    assert "R5" in codes, "R5 (Ctrl held across shortcuts) must be in the gate"


# --- auto-repeat accounting in the Phase 0 gate (Build Spec §09, 2026-09-07) --
#
# check_auto_repeat_accounting() runs on every epoch in the agent and ran
# nowhere in agent/tools/, so the gate checked strictly less than the agent did
# and a Phase 0 PASS covered less than it appeared to.


def test_every_routine_supplies_the_accounting_stream():
    # Structural, not by convention. The parameter is required, so a routine
    # that forgot it would raise -- but only when that routine actually RUNS,
    # which for a live gate means in front of an operator, mid-sitting. This
    # catches it at test time instead.
    #
    # PRESENCE IS ALL THIS PROVES, deliberately, since 2026-09-07. Four
    # stronger versions tried to prove from the SOURCE that the argument is
    # the stream the recorder handed over, and the §0.6 reviewer defeated
    # every one -- an aliased local, a tuple-destructuring rebind, and a
    # single WRONG binding that satisfied an exactly-one-binding rule while
    # the drain's real output was bound to another name. That property now
    # lives in the runtime identity check in evaluate_routine_integrity(),
    # where no binding form can defeat it.
    #
    # The stronger version also had the wrong failure mode once identity was
    # authoritative: "must be spelled `key_events`" enforced a NAMING
    # CONVENTION rather than a correctness property, and it rejected a safe
    # refactor (`stream_for_accounting = key_events`) that the runtime check
    # rightly accepts. A test that fails on correct code teaches people to
    # edit the test until it passes. What survives here is the one thing AST
    # can still prove and runtime cannot: that a routine did not simply
    # FORGET the argument.
    offenders = []
    for function in _routine_functions(_tool_ast()):
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "evaluate_routine_integrity"
            ):
                names = {kw.arg for kw in node.keywords}
                if "accounting_stream" not in names:
                    offenders.append(function.name)
    assert not offenders, (
        "these routines call the integrity funnel without stating their "
        f"auto-repeat accounting: {offenders}"
    )


def test_accounting_stream_has_no_default_value():
    # The property that makes the rest of this safe. With a default, a routine
    # that forgot the argument would silently inherit whatever the default
    # said instead of failing -- which is exactly how §07's keystroke
    # reconciliation was disarmed into X == X and survived four review passes.
    # Pinned structurally so it cannot be "tidied" back into a default.
    import inspect

    sig = inspect.signature(tool.evaluate_routine_integrity)
    parameter = sig.parameters["accounting_stream"]
    assert parameter.default is inspect.Parameter.empty, (
        "accounting_stream must stay required; a default turns the check into "
        "something a routine can skip by omission"
    )


def test_a_routine_cannot_use_the_sentinel_to_skip_the_check():
    # The sentinel means "this routine receives no keyboard input". If the hook
    # counted key-downs that claim is false, and allowing it would turn the
    # sentinel into a quiet opt-out -- the same shape of hole as the .get()
    # fallback that disarmed §07's keystroke reconciliation into X == X.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    recorder._on_key("a", False)
    _keys, _clicks, seqs, (key_downs, _clicks_n) = recorder.drain()
    assert key_downs == 1

    with pytest.raises(ValueError) as excinfo:
        tool.evaluate_routine_integrity(
            recorder,
            seqs=seqs,
            raw_click_count=0,
            singles=0,
            doubles=0,
            captured_keydown_count=key_downs,
            computed_from_count=key_downs,
            accounting_stream=tool.NO_KEYBOARD_INPUT,
        )
    assert "cannot be skipped" in str(excinfo.value)




def _ctrl_held_shortcuts(recorder, repeats_between=30):
    # A / X / E, not A / C / V / Z. Ctrl+C cancels a console read, Ctrl+Z is
    # end-of-file, and Ctrl+V is console paste, so instructing any of them made
    # R5 unrunnable at the gate's own prompt -- all three measured by the
    # operator, 2026-09-07. A TEST-HARNESS constraint only: Ctrl+C and Ctrl+V
    # stay fully supported by the agent, pinned by the A-Z sweep in
    # test_keystrokes.py and the a/c/v/z collector parametrisation.
    # build_spec §09.
    recorder._on_key("ctrl_l", True)
    for down_char, up_letter in (("\x01", "a"), ("\x18", "x"),
                                 ("\x05", "e")):
        for _ in range(repeats_between):
            recorder._on_key("ctrl_l", True)  # OS auto-repeat, no key-up
        recorder._on_key(down_char, True)
        recorder._on_key(up_letter, False)
    recorder._on_key("ctrl_l", False)


def test_routine_ctrl_shortcuts_produces_no_phantom_typing(monkeypatch, capsys):
    # Hand-derived from the fixture above, not read back from the run:
    #   raw key-downs   = 1 Ctrl + (3 x 30) repeats + 3 chord downs = 94
    #   removed         = 90 (every Ctrl key-down after the first)
    #   surviving downs = 1 Ctrl + 3 chords                         = 4
    #   94 - 90 == 4, so the accounting invariant holds exactly.
    # characters counted toward WPM must be 0: chords are commands and Ctrl is
    # a modifier, so neither reaches typing_wpm's numerator.
    recorder = tool.EventRecorder()
    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder,
            answers=["", ""],  # ready, performed
            actions={2: lambda: _ctrl_held_shortcuts(recorder, repeats_between=30)},
        ),
    )

    results = tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out

    assert all(results), output
    assert "Characters counted toward typing_wpm: 0" in output
    assert "Chord presses detected: 3" in output
    assert "Ctrl physical presses: 1" in output
    assert "repeats removed: 90" in output


def test_routine_ctrl_shortcuts_flags_an_event_lost_after_the_hook_counted_it(
    monkeypatch, capsys
):
    # The control that proves the routine can still FAIL. One event is removed
    # from the drained list after the hook has already counted it, which is
    # what a real downstream loss looks like: the hook-side count and the
    # feature-side count disagree, and §07's reconciliation is what catches it.
    recorder = tool.EventRecorder()
    real_drain = recorder.drain
    state = {"n": 0}

    def lossy_drain():
        state["n"] += 1
        key_events, clicks, seqs, enqueued = real_drain()
        if state["n"] == 2 and key_events:
            # Drop a key-DOWN, not simply the last event. The last event is a
            # key-UP, and losing a key-up changes no key-down count, so both
            # sides of the reconciliation still agree and nothing fires --
            # measured, and a useful reminder that "an event went missing" and
            # "a check can see it" are different claims.
            for i in range(len(key_events) - 1, -1, -1):
                if key_events[i].is_down:
                    # In place: see the note in the held-key test above.
                    del key_events[i]
                    break
        return key_events, clicks, seqs, enqueued

    monkeypatch.setattr(recorder, "drain", lossy_drain)
    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder,
            answers=["", ""],
            actions={2: lambda: _ctrl_held_shortcuts(recorder, repeats_between=30)},
        ),
    )

    results = tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out

    assert not all(results), output  # the routine must not pass
    assert "sensor_integrity_flag" in output


def test_routine_ctrl_shortcuts_rejects_actual_phantom_typing(monkeypatch, capsys):
    # The failure R5 exists to catch, and the one the other two R5 tests do NOT
    # cover: they only ever see a healthy stream, so a broken phantom-typing
    # assertion would pass both. Found by mutation M15.
    #
    # Here the Ctrl+letter chords arrive as PLAIN letters rather than ASCII
    # control characters -- what happens if normalize_key_name() stops marking
    # them as chords. Nothing then identifies them as commands, and four
    # shortcuts read as three typed characters that inflate typing_wpm.
    #
    # The assertion is on the phantom-typing check SPECIFICALLY, not on
    # all(results): the chord-count check also fails on this fixture, so
    # `not all(results)` would still hold with the phantom check disabled.
    recorder = tool.EventRecorder()

    def unnormalised_shortcuts():
        recorder._on_key("ctrl_l", True)
        for letter in ("a", "x", "e"):
            for _ in range(30):
                recorder._on_key("ctrl_l", True)
            recorder._on_key(letter, True)   # plain 'a', not \x01
            recorder._on_key(letter, False)
        recorder._on_key("ctrl_l", False)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", ""], actions={2: unnormalised_shortcuts}
        ),
    )

    results = tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out

    assert not all(results), output
    # Hand-derived: three letters, none marked as a chord, none a modifier ->
    # three characters counted toward WPM where zero were typed.
    assert "Characters counted toward typing_wpm: 3" in output
    assert "[FAIL] characters counted toward WPM (phantom typing)" in output


# --- R5's remaining checks, each driven by a fixture that MAKES IT FAIL -------
#
# Found by the §0.6 reviewer, 2026-09-07. Three of R5's four checks could be
# replaced by a tautology (`report_exact(x, 4, 4)`) or disabled (`if False:`)
# and the whole suite still passed, because every R5 test drove only a HEALTHY
# stream. That is the same hole as M15 and the fourth instance of it this
# phase. Each test below asserts on its own check's [FAIL] line rather than on
# all(results), because several checks fail together on these fixtures and
# all(results) would mask which one did the work.


def test_r5_detects_a_chord_that_was_not_recognised_as_a_chord(monkeypatch, capsys):
    # One of the three shortcuts arrives as a plain letter, so only two are
    # marked as chords. Hand-derived: chord_downs = 2, expected 3.
    recorder = tool.EventRecorder()

    def half_unnormalised():
        recorder._on_key("ctrl_l", True)
        for down_key, up_letter in (("\x01", "a"), ("x", "x"),
                                    ("\x05", "e")):
            for _ in range(30):
                recorder._on_key("ctrl_l", True)
            recorder._on_key(down_key, True)
            recorder._on_key(up_letter, False)
        recorder._on_key("ctrl_l", False)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""], actions={2: half_unnormalised}),
    )
    tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out
    assert "[FAIL] Ctrl+letter chords detected" in output
    assert "got=               2" in output or "got=2" in output


def test_r5_detects_ctrl_being_released_and_repressed(monkeypatch, capsys):
    # Ctrl released and pressed again between the shortcuts. That is not the
    # behaviour the routine is measuring -- the whole point is ONE continuous
    # hold -- and it must be caught rather than averaged over.
    # Hand-derived: 3 separate Ctrl presses survive filtering, expected 1.
    recorder = tool.EventRecorder()

    def repressed():
        for down_char, up_letter in (("\x01", "a"), ("\x18", "x"),
                                     ("\x05", "e")):
            recorder._on_key("ctrl_l", True)
            for _ in range(30):
                recorder._on_key("ctrl_l", True)
            recorder._on_key(down_char, True)
            recorder._on_key(up_letter, False)
            recorder._on_key("ctrl_l", False)   # released between each one

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""], actions={2: repressed}),
    )
    tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out
    assert "[FAIL] Ctrl counted as one physical press" in output


def test_r5_rejects_a_run_where_ctrl_was_tapped_rather_than_held(monkeypatch, capsys):
    # No auto-repeat at all: either the operator tapped Ctrl for each shortcut
    # or key repeat is disabled on the machine. Either way the routine measured
    # nothing about auto-repeat and must not be allowed to PASS on that basis.
    recorder = tool.EventRecorder()

    def no_repeats():
        recorder._on_key("ctrl_l", True)
        for down_char, up_letter in (("\x01", "a"), ("\x18", "x"),
                                     ("\x05", "e")):
            recorder._on_key(down_char, True)      # no ctrl repeats fired
            recorder._on_key(up_letter, False)
        recorder._on_key("ctrl_l", False)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""], actions={2: no_repeats}),
    )
    results = tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out
    assert not all(results), output
    assert "no CTRL auto-repeat was captured at all" in output
    # The number, not just the message. Since 2026-09-07 R5 attributes the
    # repeats to Ctrl specifically -- the earlier form only proved SOME key
    # repeated, which a run that leaned on a letter and tapped Ctrl would
    # satisfy while measuring nothing R5 exists for.
    assert "Ctrl auto-repeats removed: 0" in output


def test_r5_rejects_a_run_where_ctrl_was_never_released(monkeypatch, capsys):
    # Ctrl still down when the operator came back to the prompt. The press has
    # no key-up, so its dwell is unmeasured -- a PASS here would report on a
    # press that never finished.
    recorder = tool.EventRecorder()

    def never_released():
        recorder._on_key("ctrl_l", True)
        for down_char, up_letter in (("\x01", "a"), ("\x18", "x"),
                                     ("\x05", "e")):
            for _ in range(30):
                recorder._on_key("ctrl_l", True)
            recorder._on_key(down_char, True)
            recorder._on_key(up_letter, False)
        # no ctrl key-up

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""], actions={2: never_released}),
    )
    results = tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out
    assert not all(results), output
    assert "released before you came back here" in output
    assert "still held at end of window" in output


# --- the auto_repeat_counts tuple cannot be fabricated ------------------------


# --- the accounting check after the stream redesign ---------------------------
#
# The funnel takes the routine's EVENT STREAM and derives raw/removed/filtered
# itself. The first design took three numbers from the routine and the §0.6
# reviewer defeated it with (0, 0, 0); the guard added against that could not
# tell an honest zero from a dishonest one and crashed the gate on an ordinary
# operator mistake. Deriving the counts removes the class: a routine cannot
# misreport what it does not report.


def test_the_funnel_derives_the_counts_and_does_not_take_them_from_the_routine():
    # Structural. If these ever become caller-supplied numbers again, the
    # forgery hole and the false-positive crash both come back.
    import inspect

    sig = inspect.signature(tool.evaluate_routine_integrity)
    assert "accounting_stream" in sig.parameters
    assert "auto_repeat_counts" not in sig.parameters
    source = inspect.getsource(tool.evaluate_routine_integrity)
    assert "count_keydowns(accounting_stream)" in source
    assert "exclude_auto_repeat_with_count(accounting_stream)" in source


def test_a_miscounting_auto_repeat_filter_sets_the_integrity_flag(monkeypatch):
    # The fault this check exists to catch, injected where it really lives: a
    # filter that discards a key-down without counting it as discarded. Held
    # key -> 1 initial down + 30 repeats = 31 raw; an honest filter reports
    # removed=30, filtered=1. This one under-reports by 5, so 31 - 25 = 6 != 1.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    for _ in range(30):
        recorder._on_key("a", True)
    recorder._on_key("a", False)
    key_events, _c, seqs, (key_downs, _n) = recorder.drain()
    assert tool.count_keydowns(key_events) == 31  # the fixture is the real shape

    real = tool.exclude_auto_repeat_with_count

    def undercounting(events, held_keys=None):
        kept, removed = real(events, held_keys=held_keys)
        return kept, removed - 5

    monkeypatch.setattr(tool, "exclude_auto_repeat_with_count", undercounting)
    integrity = tool.evaluate_routine_integrity(
        recorder, seqs=seqs, raw_click_count=0, singles=0, doubles=0,
        captured_keydown_count=key_downs, computed_from_count=tool.count_keydowns(key_events),
        accounting_stream=key_events,
    )
    assert integrity.flag is True
    assert any("auto-repeat accounting failed" in r for r in integrity.reasons)


def test_a_healthy_held_key_stream_leaves_the_integrity_flag_false():
    # The control for the test above, with the real filter in place.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    for _ in range(30):
        recorder._on_key("a", True)
    recorder._on_key("a", False)
    key_events, _c, seqs, (key_downs, _n) = recorder.drain()

    integrity = tool.evaluate_routine_integrity(
        recorder, seqs=seqs, raw_click_count=0, singles=0, doubles=0,
        captured_keydown_count=key_downs, computed_from_count=tool.count_keydowns(key_events),
        accounting_stream=key_events,
    )
    assert integrity.flag is False, integrity.reasons


def test_a_stream_that_does_not_belong_to_this_window_is_refused():
    # The one sanity bound kept from the tuple design, and the only one that
    # can be checked without seeing the stream twice: the routine cannot hand
    # over more key-downs than the hook ever counted.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    recorder._on_key("a", False)
    key_events, _c, seqs, (key_downs, _n) = recorder.drain()

    with pytest.raises(ValueError) as excinfo:
        tool.evaluate_routine_integrity(
            recorder, seqs=seqs, raw_click_count=0, singles=0, doubles=0,
            captured_keydown_count=0,  # hook saw nothing, stream holds a key-down
            computed_from_count=0,
            accounting_stream=key_events,
        )
    assert "does not belong to this capture window" in str(excinfo.value)


# --- the operator who does nothing at all -------------------------------------


@pytest.mark.parametrize(
    "routine_name, answers",
    [
        ("routine_ctrl_shortcuts", ["", ""]),
        ("routine_stress_held_key", ["", "", "3.0"]),
        ("routine_keyboard_latency", ["", "", "10.0"]),
    ],
)
def test_a_routine_survives_an_operator_who_produces_no_input(
    routine_name, answers, monkeypatch, capsys
):
    # Found by the §0.6 reviewer, 2026-09-07. These three routines strip the
    # prompt-terminating Enter before counting, so an operator who hesitates or
    # misreads leaves the hook counting 1 key-down and the feature side an
    # honest 0. A guard that treated that as a forged count raised ValueError
    # here, and because the routine loop had no handler it destroyed the whole
    # ~11-minute session -- every completed routine discarded, with a raw
    # traceback instead of the tool's own FAIL-and-re-run flow.
    #
    # The routine must FAIL (nothing was measured) and must not raise.
    recorder = tool.EventRecorder()
    monkeypatch.setattr(
        "builtins.input", _scripted_operator(recorder, answers=answers, actions={}),
    )
    results = getattr(tool, routine_name)(recorder)
    output = capsys.readouterr().out
    assert not all(results), output  # nothing happened, so nothing passed


# --- an honest operator who performed nothing ---------------------------------
#
# Found by the §0.6 reviewer's degenerate-input sweep, 2026-09-07. ask_float()
# rejected every value <= 0, including on the two COUNT prompts where zero is a
# truthful answer. The operator could not submit it and could not proceed: an
# unbreakable retry loop whose only exit was to type a number they had not
# measured -- corrupting the independent manual ground truth the prompt exists
# to collect. Not a crash; worse in one way, because nothing reports it.


def test_ask_float_accepts_an_honest_zero_on_a_count_prompt(monkeypatch):
    replies = iter(["0"])
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(replies))
    assert tool.ask_float("how many", allow_zero=True) == 0.0


def test_ask_float_still_refuses_zero_for_a_stopwatch_reading(monkeypatch):
    # A duration of zero is not a truthful answer, it is a mis-key. The default
    # stays strict; only the count prompts opt in.
    replies = iter(["0", "3.0"])
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(replies))
    assert tool.ask_float("stopwatch seconds") == 3.0


def test_ask_float_always_refuses_a_negative(monkeypatch):
    replies = iter(["-1", "0"])
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(replies))
    assert tool.ask_float("how many", allow_zero=True) == 0.0


def test_a_click_routine_with_a_zero_ground_truth_is_rejected_not_passed(
    monkeypatch, capsys
):
    # Accepting zero is only half the fix, and this is the other half. With a
    # zero ground truth EVERY comparison in the routine passes trivially --
    # percent_error(0, 0) is 0.0, singles 0 == 0, doubles 0 == 0, and so on --
    # so a routine in which nothing happened would report a clean PASS having
    # measured nothing. That is a worse outcome than the retry loop it replaced.
    recorder = tool.EventRecorder()
    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", "", "0"], actions={}),
    )
    results = tool.routine_single_clicks(recorder, 500)
    output = capsys.readouterr().out
    assert results == [False], output
    assert "REJECTED" in output
    assert "did not happen" in output


def test_a_typing_burst_with_a_zero_ground_truth_is_rejected_not_passed(
    monkeypatch, capsys
):
    recorder = tool.EventRecorder()
    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", "", "0"], actions={}),
    )
    results = tool.routine_stress_typing_burst(recorder)
    output = capsys.readouterr().out
    assert results == [False], output
    assert "REJECTED" in output


# --- the accounting stream must be the routine's own drained stream -----------
# --- the accounting stream is verified by IDENTITY ----------------------------
#
# Four successive versions of a static check tried to prove that the stream a
# routine hands over is the one the recorder gave it, and the §0.6 reviewer
# defeated every one with a differently-shaped binding: an aliased local, a
# tuple-destructuring rebind, and finally a single WRONG binding that satisfied
# an exactly-one-binding rule while the drain's real output was bound to
# another name. Its own conclusion was correct -- static analysis cannot win
# against Python's open-ended set of binding constructs -- so the property is
# now checked at runtime, where it cannot be defeated by any binding form.


def test_a_rebuilt_stream_is_refused_even_when_its_contents_are_equal():
    # The general case. An EQUAL list is not the SAME list, and only identity
    # proves the routine handed back what it was given.
    recorder = tool.EventRecorder()
    for _ in range(5):
        recorder._on_key("a", True)
        recorder._on_key("a", False)
    key_events, _c, seqs, (key_downs, _n) = recorder.drain()

    with pytest.raises(ValueError) as excinfo:
        tool.evaluate_routine_integrity(
            recorder, seqs=seqs, raw_click_count=0, singles=0, doubles=0,
            captured_keydown_count=key_downs,
            computed_from_count=tool.count_keydowns(key_events),
            accounting_stream=list(key_events),  # equal contents, different object
        )
    assert "not the list object the last drain() returned" in str(excinfo.value)


def test_the_reviewers_wrong_single_binding_defeat_is_refused():
    # The exact shape that defeated the last static check: the drain's output
    # bound to another name, and `key_events` given one single, wrong binding.
    # Source analysis saw one binding of the right name and was satisfied.
    # Identity is not fooled, because the object is simply not the same one.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    recorder._on_key("a", False)
    _wrong_name_events, _c, seqs, (key_downs, _n) = recorder.drain()
    key_events = []  # exactly one binding of the expected name -- and wrong

    with pytest.raises(ValueError) as excinfo:
        tool.evaluate_routine_integrity(
            recorder, seqs=seqs, raw_click_count=0, singles=0, doubles=0,
            captured_keydown_count=key_downs, computed_from_count=0,
            accounting_stream=key_events,
        )
    assert "a routine has passed a rebuilt, filtered or unrelated stream" in str(
        excinfo.value
    )


def test_the_honest_stream_is_accepted():
    # The control. Without this, a check that refused everything would pass
    # both tests above.
    recorder = tool.EventRecorder()
    recorder._on_key("a", True)
    recorder._on_key("a", False)
    key_events, _c, seqs, (key_downs, _n) = recorder.drain()

    integrity = tool.evaluate_routine_integrity(
        recorder, seqs=seqs, raw_click_count=0, singles=0, doubles=0,
        captured_keydown_count=key_downs,
        computed_from_count=tool.count_keydowns(key_events),
        accounting_stream=key_events,
    )
    assert integrity.flag is False, integrity.reasons


# ---------------------------------------------------------------------------
# Ctrl+C at the console -- the keystroke R5 itself asks for.
#
# Reported by the operator on the first live R5 run, 2026-09-07: R5 says "hold
# Ctrl, then press A, C, V, Z", the gate banner says keep this window focused,
# and doing both sends Ctrl+C to the gate's own console. The sitting ended at
# R5 with every earlier routine already paid for.
#
# R5's two existing tests drive synthetic event streams and never touch a
# terminal, which is exactly why the suite was green while the routine was
# unrunnable. These tests raise the signal for real instead.
# ---------------------------------------------------------------------------


def test_a_ctrl_c_inside_a_routine_no_longer_ends_the_sitting(monkeypatch, tmp_path):
    ran = []

    def presses_ctrl_c(_rec, _dc):
        ran.append("R1")
        # The operator's Ctrl+C, delivered for real. raise_signal() runs the
        # C-level handler and then checks signals before returning, so if the
        # handler were still Python's default this line would raise
        # KeyboardInterrupt here, inside the routine.
        signal.raise_signal(signal.SIGINT)
        return [True]

    def later(_rec, _dc):
        ran.append("R2")
        return [True]

    tool = _tool_with_stub_routines(
        monkeypatch,
        [("R1", "ctrl+c", presses_ctrl_c), ("R2", "after", later)],
        ["", ""],
    )
    rc = tool._run(tmp_path / "t.txt", ["R1", "R2"], False)

    assert ran == ["R1", "R2"], (
        "Ctrl+C during a routine ended the sitting: the routines after it "
        f"never ran (ran={ran})"
    )
    assert rc == 0, "a gate whose checks all passed must still pass"


def test_without_the_fix_that_same_ctrl_c_destroys_the_run(monkeypatch, tmp_path):
    # The defect itself, executed rather than described. The routine restores
    # the handler the fix removed, so this measures the code as it behaved
    # before 2026-09-07: the interrupt propagates out of the routine, _run's
    # except KeyboardInterrupt sets stopped_early, and everything after is lost.
    ran = []

    def presses_ctrl_c(_rec, _dc):
        ran.append("R1")
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.raise_signal(signal.SIGINT)
        return [True]

    def later(_rec, _dc):
        ran.append("R2")
        return [True]

    tool = _tool_with_stub_routines(
        monkeypatch,
        [("R1", "ctrl+c", presses_ctrl_c), ("R2", "after", later)],
        ["", ""],
    )
    rc = tool._run(tmp_path / "t.txt", ["R1", "R2"], False)

    assert ran == ["R1"], (
        "this test no longer reproduces the defect it is guarding; if the "
        "console path changed, rewrite it rather than deleting it"
    )
    assert rc != 0, "an aborted sitting must never report a passing gate"


def test_the_interrupt_handler_is_restored_when_the_run_ends(monkeypatch, tmp_path):
    # An ignored SIGINT that outlived the routine loop would leave the whole
    # interpreter -- including a second gate run, or anything importing this
    # tool -- unable to be interrupted at all.
    before = signal.getsignal(signal.SIGINT)
    tool = _tool_with_stub_routines(
        monkeypatch, [("R1", "ok", lambda _r, _d: [True])], [""]
    )
    tool._run(tmp_path / "t.txt", ["R1"], False)

    assert signal.getsignal(signal.SIGINT) is before, (
        "SIGINT was left ignored after the run"
    )


def test_the_interrupt_handler_is_restored_even_when_a_routine_crashes(
    monkeypatch, tmp_path
):
    before = signal.getsignal(signal.SIGINT)

    def crashes(_rec, _dc):
        raise RuntimeError("tool defect")

    # "k" keeps the failed result and moves on; "" at a FAILED prompt means
    # redo, which would loop on a routine that crashes every time.
    tool = _tool_with_stub_routines(
        monkeypatch, [("R1", "crash", crashes)], ["k"]
    )
    tool._run(tmp_path / "t.txt", ["R1"], False)

    assert signal.getsignal(signal.SIGINT) is before, (
        "a crashing routine left SIGINT ignored"
    )


def test_the_prompt_survives_the_ctrl_z_that_r5_asks_for(monkeypatch, capsys):
    # Ctrl+Z is end-of-file in a Windows console, and R5 instructs the operator
    # to press it. Uncaught, EOFError crashes the routine mid-capture.
    tool = load_tool()

    def console_eof(*_a, **_k):
        raise EOFError

    monkeypatch.setattr("builtins.input", console_eof)
    tool.wait("Perform the four shortcuts now")  # must not raise


# ---------------------------------------------------------------------------
# §0.6 review findings 2, 7 and 9 — fixed 2026-09-07.
# Each fixture MAKES THE CHECK FAIL. A fixture that only drives the healthy
# path is how all three of these survived: the assertion could be gutted and
# the suite stayed green.
# ---------------------------------------------------------------------------


def test_r2_reconciliation_catches_clicks_lost_after_the_hook_counted_them(
    monkeypatch, capsys
):
    # Finding 2, reproduced then fixed. §07's reconciliation is only evidence
    # if its two sides come from different places. It compared the classifier's
    # output against the very list the classifier consumed, so it was an
    # identity of its own loop: 10 clicks enqueued and 6 lost still printed
    # PASS. Now compared against the hook-side counter.
    recorder = tool.EventRecorder()
    real_drain = recorder.drain

    def lossy_drain():
        keys, clicks, seqs, enqueued = real_drain()
        if len(clicks) >= 10:
            # Lost BETWEEN hook and drain: the enqueued counter still says 10.
            del clicks[4:]
        return keys, clicks, seqs, enqueued

    monkeypatch.setattr(recorder, "drain", lossy_drain)

    def ten_single_clicks():
        for i in range(10):
            recorder._on_click(100 + i * 40, 100, "left", True)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", "", "10"], actions={2: ten_single_clicks}
        ),
    )

    tool.routine_single_clicks(recorder, 500)
    output = capsys.readouterr().out

    assert "[FAIL] 2*doubles + singles == raw" in output, (
        "the reconciliation passed while 6 of 10 clicks were lost; it is "
        "comparing the classifier's output against its own input again\n" + output
    )


def test_r5_rejects_a_letter_repeating_while_ctrl_was_only_tapped(
    monkeypatch, capsys
):
    # Finding 7. `raw_downs > filtered_downs` only proves SOME key repeated.
    # Here a LETTER is held while Ctrl is tapped for each shortcut -- the loose
    # form saw repeats and was satisfied, while R5's actual subject, a
    # continuously held modifier, never happened.
    recorder = tool.EventRecorder()

    def letter_repeats_not_ctrl():
        recorder._on_key("ctrl_l", True)
        for down_char, up_letter in (("\x01", "a"), ("\x18", "x"),
                                     ("\x05", "e")):
            recorder._on_key(down_char, True)
            recorder._on_key(up_letter, False)
        recorder._on_key("ctrl_l", False)
        # A held 'q' supplies the auto-repeat the old check was happy with.
        _hold_key(recorder, "q", 40)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", ""], actions={2: letter_repeats_not_ctrl}
        ),
    )

    results = tool.routine_ctrl_shortcuts(recorder)
    output = capsys.readouterr().out

    assert "Ctrl auto-repeats removed: 0" in output, output
    assert "no CTRL auto-repeat was captured at all" in output, output
    assert not all(results), (
        "R5 accepted a run where a letter auto-repeated and Ctrl was tapped, "
        "which measures nothing R5 exists for\n" + output
    )


def test_r1_rejects_a_run_where_the_operator_used_backspace(monkeypatch, capsys):
    # Finding 9. R1's ground truth is a KNOWN character count; a backspace
    # destroys it. The rejection existed but no test drove it, so a mutation
    # removing it survived the whole suite.
    recorder = tool.EventRecorder()

    def typed_with_a_correction():
        for ch in "the quick brown":
            recorder._on_key(ch, True)
            recorder._on_key(ch, False)
        recorder._on_key("backspace", True)
        recorder._on_key("backspace", False)
        for ch in "fox":
            recorder._on_key(ch, True)
            recorder._on_key(ch, False)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", "", "12.0"], actions={2: typed_with_a_correction}
        ),
    )

    results = tool.routine_typing(recorder)
    output = capsys.readouterr().out

    assert results == [False], (
        "R1 accepted a run containing a backspace, so its known-character "
        "ground truth no longer holds\n" + output
    )
    assert "REJECTED" in output and "backspace" in output.lower(), output


# ---------------------------------------------------------------------------
# The 2026-09-08 sitting's findings. Build Spec §07 dated note, same date.
#
# Every fixture here MAKES A CHECK FAIL. All three defects below survived
# because S-A and S-B were only ever driven with healthy, instantaneous
# streams: the pace was never wrong in a test, and the character count was
# never derived from anything but agreement.
# ---------------------------------------------------------------------------


# Drives the recorder against a controlled clock, so a span can be asserted.
# Takes the monkeypatch fixture; returns a callable that advances the clock.
def _fake_clock(monkeypatch):
    import agent.src.hooks.event_queue as event_queue

    now = {"t": 1000.0}
    monkeypatch.setattr(event_queue.time, "perf_counter", lambda: now["t"])

    def advance(seconds):
        now["t"] += seconds

    return advance


BURST_TEXT = "asdfghjklasdfghjklasdfghjklasdfghjklasdfghjklasdfghjklasdfgh"


def _type_burst(recorder, advance, text, total_seconds):
    step = total_seconds / max(len(text), 1)
    for ch in text:
        recorder._on_key(ch, True)
        advance(step / 2)
        recorder._on_key(ch, False)
        advance(step / 2)


def test_sb_rejects_a_burst_containing_a_backspace(monkeypatch, capsys):
    # The 2026-09-08 defect. count_character_keydowns() counts backspace as a
    # character (deliberately, §06) while the operator counted the visible
    # line, so captured - visible was exactly 2 x backspaces. R1 always
    # rejected a correction; S-B did not.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()
    tool.set_r1_comfortable_wpm(40.0)

    def typed_with_a_correction():
        _type_burst(recorder, advance, BURST_TEXT[:30], 3.0)
        recorder._on_key("backspace", True)
        recorder._on_key("backspace", False)
        _type_burst(recorder, advance, BURST_TEXT[30:], 3.0)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""],
                           actions={2: typed_with_a_correction}),
    )
    results = tool.routine_stress_typing_burst(recorder)
    output = capsys.readouterr().out

    assert results == [False], output
    assert "REJECTED" in output and "backspace" in output.lower(), output


def test_sb_fails_a_two_character_burst_against_the_known_length(
    monkeypatch, capsys
):
    # Attempt 4 of the 2026-09-08 sitting: captured 2, manual 2, error 0.00%,
    # PASSED 3/3 over 0.13s. Had the operator kept it, the gate would have
    # printed "Gate PASSED" on a two-character burst. The ground truth is now
    # len(burst_text) = 60 -- §07's own figure -- so 2 is a 96.7% error.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()
    tool.set_r1_comfortable_wpm(40.0)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""],
                           actions={2: lambda: _type_burst(recorder, advance, "as", 0.13)}),
    )
    results = tool.routine_stress_typing_burst(recorder)
    output = capsys.readouterr().out

    assert not all(results), output
    assert "[FAIL] captured character count" in output, output


def test_sb_fails_a_burst_slower_than_the_operators_own_r1(monkeypatch, capsys):
    # §07 says "at maximum physical speed". Measured 2026-09-08: the fixture
    # ran at ~25 WPM against the same operator's 49.94 WPM in R1 and passed --
    # a stress fixture applying HALF the load of the leisurely one.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()
    tool.set_r1_comfortable_wpm(49.94)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", ""],
            actions={2: lambda: _type_burst(recorder, advance, BURST_TEXT, 60.0)},
        ),
    )
    results = tool.routine_stress_typing_burst(recorder)
    output = capsys.readouterr().out

    # Hand-derived from the routine's own definition of span, which is
    # t(last key-DOWN) - t(first key-DOWN) -- so n-1 intervals, not n. With
    # 60 characters at 1.000s each: span 59.00s, and (60/5)/(59/60) = 12.20 WPM.
    assert "Burst pace: 12.20 WPM" in output, output
    assert "[FAIL] burst faster than R1's pace" in output, output
    assert not all(results), output


def test_sb_passes_a_burst_faster_than_the_operators_own_r1(monkeypatch, capsys):
    # The healthy path must still pass, or the gate is simply unpassable.
    # Same derivation: 60 characters at 0.100s each is a span of 5.90s, and
    # (60/5)/(5.90/60) = 122.03 WPM.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()
    tool.set_r1_comfortable_wpm(49.94)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", ""],
            actions={2: lambda: _type_burst(recorder, advance, BURST_TEXT, 6.0)},
        ),
    )
    results = tool.routine_stress_typing_burst(recorder)
    output = capsys.readouterr().out

    assert "Burst pace: 122.03 WPM" in output, output
    assert all(results), output


def test_sb_fails_rather_than_skips_when_r1_left_no_baseline(monkeypatch, capsys):
    # An unverifiable check has not been satisfied. Without this, running S-B
    # alone would quietly drop the pace requirement entirely.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()
    tool.set_r1_comfortable_wpm(None)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(
            recorder, answers=["", ""],
            actions={2: lambda: _type_burst(recorder, advance, BURST_TEXT, 6.0)},
        ),
    )
    results = tool.routine_stress_typing_burst(recorder)
    output = capsys.readouterr().out

    assert "R1 pace: NOT MEASURED" in output, output
    assert "has not been satisfied" in output, output
    assert not all(results), output


def test_sa_fails_a_double_click_burst_slower_than_the_gated_pace(
    monkeypatch, capsys
):
    # BURST_ADVISORY_S was a printed NOTE until the user's decision of
    # 2026-09-08 made it a FAIL; on 2026-09-09 the value moved 4.0 -> 15.0 so a
    # trackpad can reach it as well as a mouse. This fixture was retuned with
    # it, and that retune is the point: a threshold test whose fixture is not
    # re-derived from the new number stops testing the number and starts
    # testing the old one.
    #
    # Hand-derived span, first click to last: 10 pairs, 0.05s inside a pair and
    # 2.00s between them, is 9 x 2.05 + 0.05 = 18.50s (1.1 clicks/s), which is
    # slower than deliberate clicking and must fail.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()

    def slow_double_clicks():
        for _ in range(10):
            recorder._on_click(100, 100, "left", True)
            advance(0.05)
            recorder._on_click(100, 100, "left", True)
            advance(2.00)          # 2.05s per pair -> 18.50s overall

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""], actions={2: slow_double_clicks}),
    )
    results = tool.routine_stress_double_clicks(recorder, 500)
    output = capsys.readouterr().out

    assert "Captured 20 raw click events over 18.50s" in output, output
    assert "[FAIL] burst pace under 15s" in output, output
    assert not all(results), output
    # The counts must be UNAFFECTED: the pace gate is strictly additive, and
    # §07's reconciliation is on the counts, which this pace does not change.
    assert "[PASS] doubles" in output and "[PASS] singles" in output, output


def test_sa_still_passes_a_genuine_burst(monkeypatch, capsys):
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()

    def fast_double_clicks():
        for _ in range(10):
            recorder._on_click(100, 100, "left", True)
            advance(0.05)
            recorder._on_click(100, 100, "left", True)
            advance(0.25)          # 0.30s per pair -> 2.75s overall

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", ""], actions={2: fast_double_clicks}),
    )
    results = tool.routine_stress_double_clicks(recorder, 500)
    output = capsys.readouterr().out

    assert "Captured 20 raw click events over 2.75s" in output, output
    assert "[PASS] burst pace under 15s" in output, output
    assert all(results), output


def test_r1_publishes_the_pace_baseline_that_sb_consumes(monkeypatch, capsys):
    # The WIRING between the two routines, which nothing else covers. Every
    # other S-B test sets the baseline directly with set_r1_comfortable_wpm(),
    # so a mutation making R1 publish None survived the whole suite -- caught
    # by the 2026-09-08 adversarial pass, not by the tests.
    #
    # The failure it guards is not a false PASS but an unsatisfiable check: S-B
    # would take the "no baseline" branch and FAIL every run, for a reason no
    # operator could act on. A gate that cannot be passed is as broken as one
    # that cannot be failed, and it looks like operator error from the outside.
    advance = _fake_clock(monkeypatch)
    recorder = tool.EventRecorder()
    tool.set_r1_comfortable_wpm(None)

    paragraph = tool.TEST_PARAGRAPH

    def type_the_paragraph():
        _type_burst(recorder, advance, paragraph, 40.0)

    monkeypatch.setattr(
        "builtins.input",
        _scripted_operator(recorder, answers=["", "", "40.0"],
                           actions={2: type_the_paragraph}),
    )
    tool.routine_typing(recorder)
    output = capsys.readouterr().out

    published = tool.r1_comfortable_wpm()
    assert published is not None, (
        "R1 published no pace baseline, so S-B's 'faster than comfortable' "
        "check can never be evaluated and the gate becomes unpassable\n" + output
    )

    # It must be R1's OWN measured typing_wpm, not some other number: S-B
    # compares its hook-measured burst against this, so the two have to be the
    # same quantity measured the same way.
    match = re.search(r"typing_wpm\s+measured=\s*([0-9.]+)", output)
    assert match, output
    assert abs(published - float(match.group(1))) < 0.01, (
        f"published {published} is not the typing_wpm R1 reported "
        f"({match.group(1)})\n" + output
    )
