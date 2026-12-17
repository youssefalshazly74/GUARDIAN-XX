"""Tests for agent/tools/diagnose_ctrl_keyup_origin.py.

The diagnostic exists to answer one question the 2026-09-14 11:58 Phase 1 run
could not: was an unmatched Ctrl key-up a press GuardianX's hook never
received, or a release nobody pressed? Its whole value is in its
CLASSIFICATION, so every class is driven here with a stream that must land in
it, and the one that would demand a production fix is checked first.

None of these tests installs an OS hook.
"""

import ast
import importlib.util
from pathlib import Path

from agent.src.hooks.event_queue import KIND_KEY, RawEvent

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_PATH = REPO_ROOT / "agent" / "tools" / "diagnose_ctrl_keyup_origin.py"


# Takes nothing; returns the diagnostic tool loaded as a module.
def load_tool():
    spec = importlib.util.spec_from_file_location("diagnose_ctrl_keyup_origin", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = load_tool()


# Takes a time, a Ctrl name, whether it is a release and the injection bits; returns a WitnessRecord.
def witness(t_ms, name, is_up, injected=False, lower_il=False):
    flags = ((tool.LLKHF_INJECTED if injected else 0)
             | (tool.LLKHF_LOWER_IL_INJECTED if lower_il else 0)
             | (0x80 if is_up else 0))
    return tool.WitnessRecord(t_ms, tool.CTRL_NAME_VKS[name], is_up, flags, 0)


# Takes a seq, a time, a key name and whether it is a press; returns a KeyRecord.
def key(seq, t_ms, name, is_down):
    return tool.KeyRecord(seq, t_ms, name, is_down)


# The production stream of the operator's habit, with the Ctrl press MISSING:
# Ctrl+C then a Ctrl release. seq 2 is the orphan.
MISSING_PRESS = [
    key(0, 1200.0, "\x03", True),
    key(1, 1290.0, "c", False),
    key(2, 1400.0, "ctrl_l", False),
]


def test_an_injected_ctrl_keyup_is_classified_synthetic():
    records = [
        key(0, 1000.0, "ctrl_l", True), key(1, 1200.0, "\x03", True),
        key(2, 1290.0, "c", False), key(3, 1400.0, "ctrl_l", False),
        key(4, 1405.0, "ctrl_l", False),
    ]
    seen = [witness(998.0, "ctrl_l", False), witness(1398.0, "ctrl_l", True),
            witness(1403.0, "ctrl_l", True, injected=True)]
    cls, detail = tool.classify_orphan(4, records, seen)
    assert cls == tool.SYNTHETIC_KEYUP
    assert detail["up"].injected


def test_a_lower_integrity_injected_keyup_is_also_synthetic():
    # LLKHF_LOWER_IL_INJECTED alone is injection too; pynput's own `injected`
    # argument ORs both bits, and so must the witness.
    seen = [witness(1398.0, "ctrl_l", True, lower_il=True)]
    cls, _detail = tool.classify_orphan(2, MISSING_PRESS, seen)
    assert cls == tool.SYNTHETIC_KEYUP


def test_a_press_seen_only_by_the_witness_is_production_hook_loss():
    seen = [witness(995.0, "ctrl_l", False), witness(1398.0, "ctrl_l", True)]
    cls, detail = tool.classify_orphan(2, MISSING_PRESS, seen)
    assert cls == tool.DOWN_MISSED_BY_PRODUCTION_HOOK
    assert detail["down"].t_ms == 995.0


def test_a_release_with_no_press_at_either_hook():
    seen = [witness(1398.0, "ctrl_l", True)]
    cls, _detail = tool.classify_orphan(2, MISSING_PRESS, seen)
    assert cls == tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK


def test_a_press_captured_by_production_but_unpaired_is_a_feature_layer_defect():
    # Checked BEFORE the witness, and regardless of it: if GuardianX's own hook
    # captured the press, the fault is in pairing, and that is the one outcome
    # that would demand a production change.
    records = [key(0, 1000.0, "ctrl_l", True), key(1, 1400.0, "ctrl_l", False)]
    seen = [witness(1398.0, "ctrl_l", True, injected=True)]
    cls, _detail = tool.classify_orphan(1, records, seen)
    assert cls == tool.DOWN_DELIVERED_NOT_PAIRED


def test_a_press_under_another_open_ctrl_name_is_a_name_mismatch():
    records = [key(0, 1000.0, "ctrl_r", True), key(1, 1400.0, "ctrl_l", False)]
    cls, _detail = tool.classify_orphan(1, records, [witness(1398.0, "ctrl_l", True)])
    assert cls == tool.NAME_MISMATCH


def test_a_closed_ctrl_r_cycle_is_not_a_name_mismatch():
    records = [key(0, 900.0, "ctrl_r", True), key(1, 950.0, "ctrl_r", False),
               key(2, 1400.0, "ctrl_l", False)]
    cls, _detail = tool.classify_orphan(2, records, [witness(1398.0, "ctrl_l", True)])
    assert cls == tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK


def test_no_witness_keyup_nearby_is_uncorrelated():
    cls, _detail = tool.classify_orphan(2, MISSING_PRESS, [witness(1900.0, "ctrl_l", True)])
    assert cls == tool.UNCORRELATED


def test_the_pipeline_flags_a_lone_ctrl_keyup_with_the_production_message():
    # The message is parsed, not re-typed: it comes from the real
    # find_key_press_pairs() through the real build_epoch(), so a change to the
    # production wording breaks this test instead of silently matching nothing.
    pipeline = tool.ProductionPipeline(60, 2880, 1800)
    pipeline.next_epoch_start_ms = 0.0
    lone_up = RawEvent(0, 500.0, KIND_KEY, {"key": "ctrl_l", "is_down": False})
    pipeline.build([lone_up], {"key_downs": 0, "clicks": 0, "dropped": 0}, 60_000.0, False)
    assert pipeline.flags == [(1, "key-up for 'ctrl_l' with no matching key-down (seq 0)")]
    assert tool.parse_orphan(pipeline.flags[0][1]) == ("ctrl_l", 0)


def test_the_pipeline_carries_a_ctrl_hold_across_the_boundary_like_the_collector():
    pipeline = tool.ProductionPipeline(60, 2880, 1800)
    pipeline.next_epoch_start_ms = 0.0
    first = [RawEvent(0, 59_900.0, KIND_KEY, {"key": "ctrl_l", "is_down": True}),
             RawEvent(1, 59_950.0, KIND_KEY, {"key": "ctrl_l", "is_down": True})]
    second = [RawEvent(2, 60_100.0, KIND_KEY, {"key": "\x03", "is_down": True}),
              RawEvent(3, 60_180.0, KIND_KEY, {"key": "c", "is_down": False}),
              RawEvent(4, 60_300.0, KIND_KEY, {"key": "ctrl_l", "is_down": False})]
    pipeline.build(first, {"key_downs": 2, "clicks": 0, "dropped": 0}, 60_000.0, False)
    pipeline.build(second, {"key_downs": 1, "clicks": 0, "dropped": 0}, 120_000.0, False)
    assert pipeline.flags == []


class _FakeHookStruct:
    vkCode = 0xA2
    scanCode = 0x1D
    flags = 0x10 | 0x80
    time = 0
    dwExtraInfo = 0x1234


def test_the_witness_filter_records_injected_flags_and_never_blocks():
    w = tool.Witness()
    assert w._filter(0x0101, _FakeHookStruct()) is True
    other = _FakeHookStruct()
    other.vkCode = 0x41
    assert w._filter(0x0100, other) is True
    assert w.total_events == 2
    assert len(w.records) == 1
    record = w.records[0]
    assert record.is_up and record.injected and record.extra == 0x1234


def test_the_report_privacy_never_names_a_non_modifier_key():
    w = tool.Witness()
    flags = [(1, "key-up for 'q' with no matching key-down (seq 5)"),
             (1, "key '\\x03' still held at end of window (seq 9)"),
             (2, "key-up for 'ctrl_l' with no matching key-down (seq 2)")]
    meta = {"seconds": 60.0, "interrupted": False, "epochs": 2, "flagged_epochs": 2,
            "errors": []}
    text = "\n".join(tool.render_report(meta, flags, 3, w, [], 0.0))
    assert "'q'" not in text
    assert "\\x03" not in text
    assert "'ctrl_l'" in text


def test_the_tool_never_assigns_into_production_modules():
    # "Must never modify the production hook or feature logic": no attribute of
    # anything imported from agent.src may be assigned, deleted or setattr'd.
    tree = ast.parse(TOOL_PATH.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("agent.src"):
            imported.update(alias.asname or alias.name for alias in node.names)
        if isinstance(node, ast.Import):
            imported.update((a.asname or a.name).split(".")[0] for a in node.names
                            if a.name.startswith("agent"))

    def root(node):
        while isinstance(node, ast.Attribute):
            node = node.value
        return node.id if isinstance(node, ast.Name) else None

    offences = []
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, (ast.Assign, ast.Delete)):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        offences += [ast.dump(t) for t in targets
                     if isinstance(t, ast.Attribute) and root(t) in imported]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ("setattr", "delattr"):
            offences.append(ast.dump(node))
    assert imported, "the tool should import the production pipeline"
    assert offences == []


def test_the_verdict_with_no_findings_proves_nothing():
    text = "\n".join(tool.verdict_lines([]))
    assert "proves NOTHING" in text


def test_the_self_test_passes_only_on_a_synthetic_classification():
    synthetic = [{"cls": tool.SYNTHETIC_KEYUP}]
    physical = [{"cls": tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK}]
    assert tool.self_test_passed(synthetic, 0)
    assert not tool.self_test_passed(physical, 0)
    assert not tool.self_test_passed(synthetic, 1)



# ---------------------------------------------------------------------------
# Defects found by the final independent §0.6 review, 2026-09-14. Each test
# drives a stream the tool previously mislabelled.
# ---------------------------------------------------------------------------


def test_a_witness_only_press_then_injected_release_is_production_hook_loss():
    # E1. The witness received a physical press that GuardianX's hook did not,
    # and the release was injected. The press WAS lost at our hook, so this
    # must not be reported as a synthetic release where "no data was lost".
    seen = [witness(995.0, "ctrl_l", False), witness(1398.0, "ctrl_l", True, injected=True)]
    cls, detail = tool.classify_orphan(2, MISSING_PRESS, seen)
    assert cls == tool.DOWN_MISSED_BY_PRODUCTION_HOOK
    assert detail["down"].t_ms == 995.0


def test_a_hold_longer_than_one_epoch_is_the_designed_carry_bound_not_a_defect():
    # E2, through the real build_epoch(). A Ctrl press held across two epoch
    # boundaries is dropped by the designed carry bound ("key-up presumed
    # lost"), and its release is then unmatched. That is designed behaviour and
    # must not be reported as a production defect.
    pipeline = tool.ProductionPipeline(60, 2880, 1800)
    pipeline.next_epoch_start_ms = 0.0

    def counts(key_downs):
        return {"key_downs": key_downs, "clicks": 0, "dropped": 0}

    down = RawEvent(0, 1_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": True})
    up = RawEvent(1, 121_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": False})
    pipeline.build([down], counts(1), 60_000.0, False)
    pipeline.build([], counts(0), 120_000.0, False)
    pipeline.build([up], counts(0), 180_000.0, False)
    reasons = [reason for _epoch, reason in pipeline.flags]
    assert any("presumed lost" in reason for reason in reasons), reasons
    assert any(tool.parse_orphan(reason) for reason in reasons), reasons

    findings = tool.classify_all(pipeline.flags, pipeline.key_events, [], [])
    assert [f["cls"] for f in findings] == [tool.CARRY_BOUND_EXCEEDED]
    assert "PRODUCTION" not in "\n".join(tool.verdict_lines(findings))


def test_a_legitimately_held_ctrl_r_is_not_a_name_mismatch():
    # E3. Right Ctrl is held and released normally under its own name; an
    # unrelated ctrl_l orphan inside that hold is not a name mismatch.
    records = [key(0, 900.0, "ctrl_r", True), key(1, 1400.0, "ctrl_l", False),
               key(2, 2000.0, "ctrl_r", False)]
    cls, _detail = tool.classify_orphan(1, records, [witness(1398.0, "ctrl_l", True)])
    assert cls == tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK


class _RaisingPipeline:
    epochs = 0
    flagged_epochs = 0
    flags = []

    def __init__(self, stop):
        self._stop = stop

    def flush(self, partial):
        self._stop.set()
        raise ValueError("key 'q' -- text that must never reach the artifact")


def test_worker_errors_are_recorded_by_exception_type_only():
    import threading

    stop = threading.Event()
    errors = []
    tool.epoch_loop(stop, _RaisingPipeline(stop), 0.001, errors)
    assert errors == ["epoch: ValueError"]


def test_no_meaning_claims_that_no_data_was_lost_or_that_a_press_existed():
    synthetic = "\n".join(tool.verdict_lines([{"cls": tool.SYNTHETIC_KEYUP}]))
    assert "No data was lost" not in tool.MEANINGS[tool.SYNTHETIC_KEYUP]
    assert "no Ctrl press was lost" not in synthetic
    assert "cannot be told apart" in tool.MEANINGS[tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK]



# ---------------------------------------------------------------------------
# The Phase 1 independent re-review, 2026-09-14. CARRY_BOUND_EXCEEDED and the
# NAME_MISMATCH "never released" test are decided from production's OWN
# "key-up presumed lost" reasons, not inferred; and two wiring paths that no
# test covered now have one each.
# ---------------------------------------------------------------------------


# Takes a key-down count; returns hook-side counts with no clicks and nothing dropped.
def _counts(key_downs):
    return {"key_downs": key_downs, "clicks": 0, "dropped": 0}


def test_a_long_hold_that_production_paired_is_not_the_carry_bound():
    # A hold longer than one epoch that crosses a single boundary is carried and
    # PAIRED by production (with a "dwell exceeds one window" discard), so it
    # never produces an orphan at all. Hold time alone therefore cannot mean
    # "production dropped this press"; without production's own drop reason an
    # orphan after a captured press stays DOWN_DELIVERED_NOT_PAIRED.
    pipeline = tool.ProductionPipeline(60, 2880, 1800)
    pipeline.next_epoch_start_ms = 0.0
    down = RawEvent(0, 30_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": True})
    up = RawEvent(1, 99_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": False})
    pipeline.build([down], _counts(1), 60_000.0, False)
    pipeline.build([up], _counts(0), 120_000.0, False)
    reasons = [reason for _epoch, reason in pipeline.flags]
    assert not any(tool.parse_orphan(reason) for reason in reasons), reasons
    assert not tool.presumed_lost_presses(pipeline.flags), reasons

    records = [key(0, 1_000.0, "ctrl_l", True), key(1, 70_000.0, "ctrl_l", False)]
    cls, _detail = tool.classify_orphan(1, records, [], dropped_presses=set())
    assert cls == tool.DOWN_DELIVERED_NOT_PAIRED


def test_a_never_released_ctrl_r_press_dropped_by_production_is_a_name_mismatch():
    # The re-review's E3 regression, through the real build_epoch(). A ctrl_r
    # press is never released (production drops it: "key-up presumed lost"), a
    # ctrl_l release arrives with no press, and a SEPARATE ctrl_r cycle happens
    # later. That later release belongs to a different press and must not be
    # read as the release of the dropped one.
    pipeline = tool.ProductionPipeline(60, 2880, 1800)
    pipeline.next_epoch_start_ms = 0.0
    first = [RawEvent(0, 1_000.0, KIND_KEY, {"key": "ctrl_r", "is_down": True}),
             RawEvent(1, 2_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": False})]
    later = [RawEvent(2, 125_000.0, KIND_KEY, {"key": "ctrl_r", "is_down": True}),
             RawEvent(3, 125_100.0, KIND_KEY, {"key": "ctrl_r", "is_down": False})]
    pipeline.build(first, _counts(1), 60_000.0, False)
    pipeline.build([], _counts(0), 120_000.0, False)
    pipeline.build(later, _counts(1), 180_000.0, False)
    assert ("ctrl_r", 0) in tool.presumed_lost_presses(pipeline.flags), pipeline.flags

    findings = tool.classify_all(pipeline.flags, pipeline.key_events,
                                 [witness(2_000.0, "ctrl_l", True)], [])
    assert [f["cls"] for f in findings] == [tool.NAME_MISMATCH]


def test_sampler_errors_are_recorded_by_exception_type_only(monkeypatch):
    import threading

    stop = threading.Event()
    errors = []

    def raising_sample():
        stop.set()
        raise ValueError("key 'q' -- text that must never reach the artifact")

    monkeypatch.setattr(tool, "sample_foreground_app", raising_sample)
    tool.sample_loop(stop, [], errors)
    assert errors == ["sampler: ValueError"]


def test_run_classifies_from_the_production_flags(monkeypatch, capsys, tmp_path):
    # run() is what the operator executes, so its wiring into the classifier is
    # driven directly. start/stop of both hooks are replaced, so nothing is
    # installed: the pipeline is fed a press production drops at its carry bound.
    import argparse

    def start_with_a_dropped_press(self):
        self.next_epoch_start_ms = 0.0
        down = RawEvent(0, 1_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": True})
        up = RawEvent(1, 121_000.0, KIND_KEY, {"key": "ctrl_l", "is_down": False})
        self.build([down], _counts(1), 60_000.0, False)
        self.build([], _counts(0), 120_000.0, False)
        self.build([up], _counts(0), 180_000.0, False)

    monkeypatch.setattr(tool.ProductionPipeline, "start", start_with_a_dropped_press)
    monkeypatch.setattr(tool.Witness, "start", lambda self: None)
    monkeypatch.setattr(tool.Witness, "stop", lambda self: None)
    monkeypatch.setattr(tool, "sample_foreground_app", lambda: {"process_name": "test"})
    args = argparse.Namespace(minutes=0.001, epoch_length=60, self_test=False)
    assert tool.run(args, 2880, 1800, tmp_path / "not-written.txt") == 0
    output = capsys.readouterr().out
    assert "#1  epoch 3  ctrl_l  seq 1  ->  CARRY_BOUND_EXCEEDED" in output, output



# ---------------------------------------------------------------------------
# The post-fix independent review, 2026-09-14. Every stream below runs through
# the real ProductionPipeline.build() / build_epoch(), with the witness hook
# seeing what the stream says it sees. The expected class is derived from the
# event sequence itself: which physical press each key-up releases, observed at
# which hook -- never from what an earlier version of the tool returned.
# ---------------------------------------------------------------------------


# Takes a Ctrl name, a start and end time and a step; returns auto-repeat key-downs seen by both hooks.
def _repeats(name, start_ms, end_ms, step_ms=33.0):
    events, t_ms = [], start_ms
    while t_ms < end_ms:
        events.append((t_ms, name, True, "both"))
        t_ms += step_ms
    return events


# Runs (time, name, is_down, where) events through the real pipeline in 60 s epochs; returns (pipeline, witness records).
#
# where: "both" reaches GuardianX's hook and the witness; "wit" only the
# witness; "both_inj" both hooks, with the witness record marked injected.
def _through_pipeline(events, end_ms):
    pipeline = tool.ProductionPipeline(60, 2880, 1800)
    pipeline.next_epoch_start_ms = 0.0
    seen = sorted((e for e in events if e[3] in ("both", "both_inj")), key=lambda e: e[0])
    raw = [RawEvent(i, e[0], KIND_KEY, {"key": e[1], "is_down": e[2]}) for i, e in enumerate(seen)]
    boundary, index = 60_000.0, 0
    while boundary <= end_ms:
        batch = []
        while index < len(raw) and raw[index].t_ms < boundary:
            batch.append(raw[index])
            index += 1
        pipeline.build(batch, _counts(sum(1 for r in batch if r.payload["is_down"])), boundary, False)
        boundary += 60_000.0
    records = [witness(e[0], e[1], not e[2], injected=e[3] == "both_inj")
               for e in events if e[3] in ("both", "wit", "both_inj")]
    return pipeline, records


# Takes (time, name, is_down, where) events and the run length; returns the classes the tool assigns.
def _classes(events, end_ms):
    pipeline, records = _through_pipeline(events, end_ms)
    return [f["cls"] for f in tool.classify_all(pipeline.flags, pipeline.key_events, records, [])]


def test_v1_ctrl_r_held_through_auto_repeat_with_a_ctrl_l_cycle_is_a_name_mismatch():
    # Right Ctrl is pressed at 1,000 ms and auto-repeats; a complete left-Ctrl
    # press and release happens during the hold; a left-Ctrl release with no
    # left-Ctrl press follows at 2,510 ms. No right-Ctrl release ever reaches
    # either hook for that press. 199 s later a right-Ctrl key-down arrives:
    # far outside any auto-repeat cadence, so it is a SEPARATE press, and its
    # release belongs to it, not to the press of 1,000 ms. At 2,510 ms a press of
    # another Ctrl key was open and never released: NAME_MISMATCH.
    events = ([(1000.0, "ctrl_r", True, "both"), (1200.0, "ctrl_l", True, "both"),
               (1300.0, "ctrl_l", False, "both")]
              + _repeats("ctrl_r", 1500.0, 3000.0)
              + [(2510.0, "ctrl_l", False, "both"),
                 (202000.0, "ctrl_r", True, "both"), (202100.0, "ctrl_r", False, "both")])
    assert _classes(events, 240_000.0) == [tool.NAME_MISMATCH]


def test_v2_the_same_hold_with_no_later_ctrl_r_press_is_a_name_mismatch():
    events = ([(1000.0, "ctrl_r", True, "both"), (1200.0, "ctrl_l", True, "both"),
               (1300.0, "ctrl_l", False, "both")]
              + _repeats("ctrl_r", 1500.0, 3000.0)
              + [(2510.0, "ctrl_l", False, "both")])
    assert _classes(events, 240_000.0) == [tool.NAME_MISMATCH]


def test_v3_a_ctrl_r_press_before_the_ctrl_l_cycle_never_released_is_a_name_mismatch():
    # Ordering case, derived from the sequence. The right-Ctrl press at 1,000 ms
    # comes BEFORE the complete left-Ctrl cycle, so it is not inside the window
    # after the last left-Ctrl release; no right-Ctrl key-up ever reaches either
    # hook. The left-Ctrl release at 2,510 ms has no left-Ctrl press, and a press
    # of another Ctrl key is open and never released at that moment.
    events = [(1000.0, "ctrl_r", True, "both"), (1200.0, "ctrl_l", True, "both"),
              (1300.0, "ctrl_l", False, "both"), (2510.0, "ctrl_l", False, "both")]
    assert _classes(events, 180_000.0) == [tool.NAME_MISMATCH]


def test_c1_a_later_press_missed_by_guardianx_is_not_credited_to_the_dropped_press():
    # The press of 1,000 ms reaches both hooks; its release at 1,500 ms reaches
    # only the witness, so production carries the press and drops it. At 130 s a
    # SEPARATE press reaches only the witness, and its release reaches both hooks.
    # The unmatched release belongs to the 130 s press, which GuardianX's hook
    # never saw.
    events = [(1000.0, "ctrl_l", True, "both"), (1500.0, "ctrl_l", False, "wit"),
              (130000.0, "ctrl_l", True, "wit"), (130400.0, "ctrl_l", False, "both")]
    pipeline, records = _through_pipeline(events, 180_000.0)
    assert ("ctrl_l", 0) in tool.presumed_lost_presses(pipeline.flags), pipeline.flags
    findings = tool.classify_all(pipeline.flags, pipeline.key_events, records, [])
    assert [f["cls"] for f in findings] == [tool.DOWN_MISSED_BY_PRODUCTION_HOOK]


def test_c2_a_later_release_with_no_press_is_not_credited_to_the_dropped_press():
    # As C1, but the later release has no press at either hook. The dropped press
    # was already released at 1,500 ms (witness), so nothing is open at 130.4 s.
    events = [(1000.0, "ctrl_l", True, "both"), (1500.0, "ctrl_l", False, "wit"),
              (130400.0, "ctrl_l", False, "both")]
    assert _classes(events, 180_000.0) == [tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK]


def test_c3_an_injected_later_release_is_not_credited_to_the_dropped_press():
    events = [(1000.0, "ctrl_l", True, "both"), (1500.0, "ctrl_l", False, "wit"),
              (130400.0, "ctrl_l", False, "both_inj")]
    assert _classes(events, 180_000.0) == [tool.SYNTHETIC_KEYUP]


def test_c4_a_dropped_press_superseded_by_a_later_cycle_leaves_the_orphan_unexplained():
    # The press of 1,000 ms is never released at either hook and is dropped. A
    # separate press at 130 s is released at 130.1 s. A further release at 131 s
    # has no press at either hook: it is not credited to the dropped press.
    events = [(1000.0, "ctrl_l", True, "both"), (130000.0, "ctrl_l", True, "both"),
              (130100.0, "ctrl_l", False, "both"), (131000.0, "ctrl_l", False, "both")]
    assert _classes(events, 180_000.0) == [tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK]


def test_carry_bound_with_auto_repeat_is_attributed_to_the_first_captured_press():
    # One continuous press: key-down at 1,000 ms, auto-repeat to 50 s, release at
    # 121 s, all at both hooks. Production drops it at the 120 s boundary, naming
    # its FIRST captured key-down (seq 0), not any auto-repeat.
    events = ([(1000.0, "ctrl_l", True, "both")] + _repeats("ctrl_l", 1500.0, 50000.0)
              + [(121000.0, "ctrl_l", False, "both")])
    pipeline, records = _through_pipeline(events, 180_000.0)
    assert tool.presumed_lost_presses(pipeline.flags) == {("ctrl_l", 0)}, pipeline.flags
    assert max(k.seq for k in pipeline.key_events if k.is_down) > 0
    findings = tool.classify_all(pipeline.flags, pipeline.key_events, records, [])
    assert [f["cls"] for f in findings] == [tool.CARRY_BOUND_EXCEEDED]


def test_a_continuous_ctrl_r_hold_across_the_carry_drop_is_not_a_name_mismatch():
    # Right Ctrl is held continuously with auto-repeat from 1 s and released at
    # 130 s; production drops its first key-down at the 120 s boundary purely as
    # bookkeeping. A left-Ctrl release with no press arrives at 2.51 s. The right
    # Ctrl press WAS released under its own name, so this is not a name mismatch:
    # production's carry drop is not a key release and must not split a press.
    events = ([(1000.0, "ctrl_r", True, "both")] + _repeats("ctrl_r", 1100.0, 130000.0, 100.0)
              + [(130000.0, "ctrl_r", False, "both"), (2510.0, "ctrl_l", False, "both")])
    pipeline, records = _through_pipeline(events, 180_000.0)
    assert ("ctrl_r", 0) in tool.presumed_lost_presses(pipeline.flags), pipeline.flags
    findings = tool.classify_all(pipeline.flags, pipeline.key_events, records, [])
    assert [f["cls"] for f in findings] == [tool.DOWN_NOT_DELIVERED_TO_EITHER_HOOK]
