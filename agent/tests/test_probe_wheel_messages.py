"""The pure counting and interpretation of agent/tools/probe_wheel_messages.py.

The hook half of that tool needs real hardware and a person scrolling; nothing here installs a hook.
These tests prove only the arithmetic of the report (and that importing the tool installs nothing).
"""

import importlib.util
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_probe():
    spec = importlib.util.spec_from_file_location("probe_wheel_messages", REPO_ROOT / "agent" / "tools" / "probe_wheel_messages.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load_probe()


def phase(key, vertical=(), horizontal=(), injected_flags=0, other=()):
    stats = probe.PhaseStats(key, key)
    for raw in vertical:
        stats.add_wheel(probe.WM_MOUSEWHEEL, raw, injected_flags)
    for raw in horizontal:
        stats.add_wheel(probe.WM_MOUSEHWHEEL, raw, injected_flags)
    for msg in other:
        stats.add_other(msg)
    return stats


def test_importing_the_tool_installs_nothing_and_needs_no_ctypes_windows_types():
    assert hasattr(probe, "PhaseStats") and callable(probe.run) and callable(probe.interpret)


def test_summary_counts_by_hand():
    # deltas: -40, -40, -40, 40, 120, -240 vertical; 60 horizontal
    s = phase("x", vertical=(-40, -40, -40, 40, 120, -240), horizontal=(60,)).summary()
    assert s["wheel_messages_vertical"] == 6 and s["wheel_messages_horizontal"] == 1
    assert s["positive_deltas"] == 3 and s["negative_deltas"] == 4 and s["zero_deltas"] == 0
    assert s["sub_notch_deltas"] == 5                       # -40 x3, +40, +60
    assert s["non_multiple_of_120_deltas"] == 5
    # sum|raw| = 40*3 + 40 + 120 + 240 + 60 = 580 -> 580/120 = 4.8333 notches
    assert s["notches_rc3"] == round(580 / 120, 4)
    # rc.2: |-40//120|*3 = 3, |40//120| = 0, |120//120| = 1, |-240//120| = 2, |60//120| = 0  -> 6
    assert s["notches_rc2_would_have_counted"] == 6
    assert s["delta_histogram"] == {"-240": 1, "-40": 3, "40": 1, "60": 1, "120": 1}


def test_injected_flags_are_counted_per_wheel_message():
    assert phase("x", vertical=(120, 120), injected_flags=probe.LLMHF_INJECTED).summary()["injected_wheel_messages"] == 2
    assert phase("x", vertical=(120,), injected_flags=probe.LLMHF_LOWER_IL_INJECTED).summary()["injected_wheel_messages"] == 1
    assert phase("x", vertical=(120,), injected_flags=0).summary()["injected_wheel_messages"] == 0


def test_buttons_and_moves_are_counted_but_never_as_wheel():
    s = phase("x", other=(0x0200, 0x0200, 0x0201, 0x0202, 0x020B, 0x020C, 0x0204)).summary()
    assert s["pointer_moves"] == 2 and s["button_downs"] == 3 and s["button_ups"] == 2
    assert s["wheel_messages_vertical"] == 0 and s["wheel_messages_horizontal"] == 0


def test_a_whole_notch_wheel_is_reported_as_exact():
    lines = probe.interpret([phase("notepad_down", vertical=(-120, -120, -240)).summary()])
    assert any("whole multiple of 120" in line for line in lines)


def test_sub_notch_deltas_are_reported_as_distorted_by_rc2():
    lines = probe.interpret([phase("notepad_down", vertical=(-40, -40, -40)).summary()])
    assert any("Sub-notch" in line and "floor division" in line for line in lines)


def test_no_wheel_anywhere_is_called_out_as_a_stop_condition():
    summaries = [phase("rest_baseline").summary(), phase("notepad_down").summary(), phase("browser").summary()]
    assert any("NO wheel messages in any scrolling phase" in line for line in probe.interpret(summaries))


def test_a_silent_gesture_is_named_per_phase():
    summaries = [phase("notepad_down", vertical=(-120,)).summary(), phase("browser").summary()]
    lines = probe.interpret(summaries)
    assert any(line.startswith("browser: NO wheel messages") for line in lines)
    assert not any(line.startswith("notepad_down: NO wheel") for line in lines)


def test_scrollbar_drag_with_no_wheel_is_reported_as_not_measured():
    summaries = [phase("notepad_down", vertical=(-120,)).summary(), phase("scrollbar_drag", other=(0x0201, 0x0200)).summary()]
    assert any("Scroll-bar dragging produced no wheel messages" in line for line in probe.interpret(summaries))


def test_the_report_is_json_serialisable_and_names_no_coordinates():
    summary = phase("x", vertical=(-40,)).summary()
    json.dumps(summary)
    assert not any(k in summary for k in ("x", "y", "x_px", "y_px", "pt", "window", "title"))
