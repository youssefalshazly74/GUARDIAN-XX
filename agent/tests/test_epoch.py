"""Tests for epoch aggregation (Build Spec §06, §07).

Every expected value here is worked out by hand from the spec's definitions,
never by running build_epoch() and recording what it said.
"""

import math

import pytest

from agent.src.features.epoch import (
    EpochRow,
    build_epoch,
    compute_mouse_idle_s,
    WHEEL_PAGESCROLL,
    compute_scroll_px_s,
    pixels_per_notch,
    compute_typing_error_rate,
    count_active_seconds,
    determine_app_state,
    average_ram_pct,
    plurality_app_category,
)
from agent.src.hooks.event_queue import KIND_CLICK, KIND_KEY, KIND_MOVE, KIND_SCROLL, RawEvent
from agent.src.features.keystrokes import KeyEvent

SCREEN_W, SCREEN_H = 2880, 1800
EPOCH_MS = 60_000.0


# Builds a raw event. Takes seq, time offset in ms, kind and payload; returns
# a RawEvent positioned relative to an epoch starting at t=0.
def ev(seq, t_ms, kind, **payload):
    return RawEvent(seq, t_ms, kind, payload)


# Builds a key press pair as two raw events. Takes seq, time, key and dwell;
# returns a list of two RawEvents.
def key_press(seq, t_ms, key="a", dwell_ms=80.0):
    return [
        ev(seq, t_ms, KIND_KEY, key=key, is_down=True),
        ev(seq + 1, t_ms + dwell_ms, KIND_KEY, key=key, is_down=False),
    ]


# --- active seconds ---------------------------------------------------------


def test_active_seconds_counts_distinct_whole_seconds():
    # Three events inside the same second are one active second, not three.
    events = [ev(0, 100.0, KIND_KEY), ev(1, 400.0, KIND_KEY), ev(2, 900.0, KIND_KEY)]
    assert count_active_seconds(events, 0.0) == 1.0


def test_active_seconds_spans_separate_seconds():
    events = [ev(0, 100.0, KIND_KEY), ev(1, 1_500.0, KIND_KEY), ev(2, 5_200.0, KIND_KEY)]
    assert count_active_seconds(events, 0.0) == 3.0


def test_active_seconds_of_nothing_is_zero():
    assert count_active_seconds([], 0.0) == 0.0


# --- typing_error_rate ------------------------------------------------------


def test_error_rate_is_corrections_over_total_keystrokes():
    # 2 backspaces out of 10 key-downs = 0.2, by hand.
    events = [KeyEvent(i, i * 100.0, "a", True) for i in range(8)]
    events += [KeyEvent(8, 800.0, "backspace", True), KeyEvent(9, 900.0, "delete", True)]
    assert math.isclose(compute_typing_error_rate(events), 0.2)


def test_error_rate_with_no_keystrokes_is_zero_not_a_division_error():
    assert compute_typing_error_rate([]) == 0.0


def test_error_rate_stays_within_its_bound_when_everything_is_a_correction():
    events = [KeyEvent(i, i * 100.0, "backspace", True) for i in range(5)]
    assert compute_typing_error_rate(events) == 1.0


# --- scroll_px_s ------------------------------------------------------------


def test_scroll_uses_absolute_deltas_in_both_axes():
    # 2 notches up + 3 notches left = 5 notches, x3 lines x 20px = 300px
    # over 10 active seconds = 30 px/s, by hand.
    events = [
        ev(0, 0.0, KIND_SCROLL, dx=0, dy=2),
        ev(1, 100.0, KIND_SCROLL, dx=-3, dy=0),
    ]
    assert math.isclose(compute_scroll_px_s(events, 10.0, 3), 30.0)


def test_scroll_with_no_active_time_is_zero_not_a_division_error():
    assert compute_scroll_px_s([ev(0, 0.0, KIND_SCROLL, dx=0, dy=5)], 0.0, 3) == 0.0


# --- mouse_idle_s -----------------------------------------------------------


def test_no_movement_at_all_is_an_idle_gap_of_the_whole_epoch():
    # Not zero. Zero would say the pointer never rested, which is the opposite
    # of the truth.
    assert compute_mouse_idle_s([], 0.0, EPOCH_MS) == 60.0


def test_longest_gap_between_movements():
    events = [ev(0, 1_000.0, KIND_MOVE), ev(1, 3_000.0, KIND_MOVE), ev(2, 40_000.0, KIND_MOVE)]
    # Gaps: 1s (start->first), 2s, 37s, 20s (last->end). Longest is 37s.
    assert math.isclose(compute_mouse_idle_s(events, 0.0, EPOCH_MS), 37.0)


def test_trailing_silence_counts():
    # Movement that stops early must have its trailing silence counted, not
    # ignored for want of a later event to bound it.
    events = [ev(0, 500.0, KIND_MOVE), ev(1, 1_000.0, KIND_MOVE)]
    assert math.isclose(compute_mouse_idle_s(events, 0.0, EPOCH_MS), 59.0)


def test_leading_silence_counts():
    events = [ev(0, 45_000.0, KIND_MOVE)]
    assert math.isclose(compute_mouse_idle_s(events, 0.0, EPOCH_MS), 45.0)


# --- sampled features -------------------------------------------------------


def test_ram_is_averaged_across_samples_not_a_single_read():
    samples = [{"ram_pct": 10.0}, {"ram_pct": 20.0}, {"ram_pct": 30.0}]
    assert math.isclose(average_ram_pct(samples), 20.0)


def test_ram_ignores_unmeasurable_samples():
    # A sample where the foreground app was us reports None and must not be
    # averaged in as a zero.
    samples = [{"ram_pct": 10.0}, {"ram_pct": None}, {"ram_pct": 30.0}]
    assert math.isclose(average_ram_pct(samples), 20.0)


def test_ram_with_no_measurable_samples_is_none_not_zero():
    assert average_ram_pct([{"ram_pct": None}]) is None
    assert average_ram_pct([]) is None


def test_app_category_is_the_plurality_not_the_last_sample():
    samples = [{"category": "browser"}, {"category": "browser"}, {"category": "ide"}]
    assert plurality_app_category(samples) == "browser"


def test_app_category_with_no_samples_is_other():
    assert plurality_app_category([]) == "other"


def test_app_state_is_active_when_most_samples_follow_recent_input():
    samples = [{"t_ms": 1_000.0}, {"t_ms": 2_000.0}, {"t_ms": 3_000.0}]
    assert determine_app_state(samples, [900.0, 1_900.0, 2_900.0]) == "active"


def test_app_state_is_idle_when_input_is_older_than_the_threshold():
    # Input at t=0, samples at 10s+ — more than the 5s idle threshold.
    samples = [{"t_ms": 10_000.0}, {"t_ms": 20_000.0}]
    assert determine_app_state(samples, [0.0]) == "idle"


def test_app_state_with_no_input_at_all_is_idle():
    assert determine_app_state([{"t_ms": 1_000.0}], []) == "idle"


# --- the whole row ----------------------------------------------------------


def test_empty_epoch_produces_a_valid_idle_row():
    row = build_epoch(
        events=[], hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0}, samples=[],
        epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.typing_wpm == 0.0
    assert row.typing_error_rate == 0.0
    assert row.active_time_s == 0.0
    assert row.mouse_idle_s == 60.0
    assert row.keyboard_latency_ms is None  # not measured, not "zero latency"
    assert row.ram_pct is None
    assert row.heatmap_grid == {}
    assert row.sensor_integrity_flag is False, row.integrity_reasons


def test_worked_epoch_matches_hand_arithmetic():
    # 20 characters typed across 4 distinct seconds.
    # 20/5 = 4 words; 4 seconds = 4/60 min; 4 / (4/60) = 60 WPM, by hand.
    events = []
    seq = 0
    for i in range(20):
        t = (i % 4) * 1000.0 + (i // 4) * 50.0
        events.extend(key_press(seq, t))
        seq += 2
    events.sort(key=lambda e: e.seq)

    row = build_epoch(
        events=events,
        hook_counts={"key_downs": 20, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert math.isclose(row.typing_wpm, 60.0)
    assert row.sensor_integrity_flag is False, row.integrity_reasons


def test_double_clicks_reconcile_through_the_full_row():
    # 10 rapid double clicks: 20 raw presses in, singles=0 doubles=10 out.
    events = []
    for pair in range(10):
        base = pair * 190.0
        events.append(ev(pair * 2, base, KIND_CLICK, x_px=300, y_px=400,
                         button="left", is_down=True))
        events.append(ev(pair * 2 + 1, base + 50.0, KIND_CLICK, x_px=300, y_px=400,
                         button="left", is_down=True))

    row = build_epoch(
        events=events, hook_counts={"key_downs": 0, "clicks": 20, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert (row.click_rate_single, row.click_rate_double) == (0, 10)
    assert row.sensor_integrity_flag is False, row.integrity_reasons
    # (300,400) on 2880x1800 -> col 1, row 2 -> cell 21, hit 20 times.
    assert row.heatmap_grid == {21: 20}


def test_dropped_events_set_the_integrity_flag():
    # The hook says it enqueued 20 clicks; only 2 arrived. The row must be
    # flagged, not quietly report "this participant barely clicks".
    events = [
        ev(0, 0.0, KIND_CLICK, x_px=300, y_px=400, button="left", is_down=True),
        ev(1, 50.0, KIND_CLICK, x_px=300, y_px=400, button="left", is_down=True),
    ]
    row = build_epoch(
        events=events, hook_counts={"key_downs": 0, "clicks": 20, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is True
    assert any("reconciliation failed" in r for r in row.integrity_reasons)


def test_queue_overflow_is_named_as_the_cause():
    row = build_epoch(
        events=[], hook_counts={"key_downs": 0, "clicks": 0, "dropped": 7},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is True
    assert any("overflowed" in r and "7" in r for r in row.integrity_reasons)


def test_sequence_gap_sets_the_flag():
    events = [
        ev(0, 0.0, KIND_KEY, key="a", is_down=True),
        ev(9, 100.0, KIND_KEY, key="a", is_down=False),  # 8 events missing
    ]
    row = build_epoch(
        events=events, hook_counts={"key_downs": 1, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is True
    assert any("dropped" in r for r in row.integrity_reasons)


def test_auto_repeat_does_not_inflate_wpm_through_the_full_row():
    # A key held down: 1 real press plus 90 OS repeats, then release.
    events = [ev(0, 0.0, KIND_KEY, key="a", is_down=True)]
    for n in range(1, 91):
        events.append(ev(n, n * 33.3, KIND_KEY, key="a", is_down=True))
    events.append(ev(91, 3_000.0, KIND_KEY, key="a", is_down=False))

    row = build_epoch(
        events=events, hook_counts={"key_downs": 91, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    # One character across 4 distinct seconds: 0.2 words / (4/60) = 3 WPM.
    assert math.isclose(row.typing_wpm, 3.0)
    assert row.sensor_integrity_flag is False, row.integrity_reasons


# --- findings from the Phase 1 independent review ---------------------------


def test_off_screen_points_do_not_set_the_integrity_flag():
    # A participant with a second monitor produces off-primary coordinates on
    # every click over there. sensor_integrity_flag means "events were lost or
    # miscounted"; a click on another monitor is neither, and flagging it would
    # exclude most of a dual-monitor participant's epochs from training.
    events = [
        ev(0, 0.0, KIND_CLICK, x_px=SCREEN_W + 500, y_px=400, button="left", is_down=True),
    ]
    row = build_epoch(
        events=events, hook_counts={"key_downs": 0, "clicks": 1, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is False, row.integrity_reasons
    assert row.off_screen_points == 1  # still counted, for diagnosis
    assert row.heatmap_grid == {}  # and still not binned into a wrong cell


def test_real_event_loss_still_sets_the_flag_alongside_off_screen_points():
    # The counterpart: making off-screen points benign must not make genuine
    # loss benign too.
    events = [
        ev(0, 0.0, KIND_CLICK, x_px=SCREEN_W + 500, y_px=400, button="left", is_down=True),
    ]
    row = build_epoch(
        events=events, hook_counts={"key_downs": 0, "clicks": 20, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is True
    assert any("reconciliation failed" in r for r in row.integrity_reasons)


def test_auto_repeat_accounting_is_wired_into_the_epoch():
    # A held key: 1 real press plus 90 repeats. The filter must account for
    # every one it removed, and the epoch must stay clean.
    events = [ev(0, 0.0, KIND_KEY, key="a", is_down=True)]
    for n in range(1, 91):
        events.append(ev(n, n * 33.3, KIND_KEY, key="a", is_down=True))
    events.append(ev(91, 3_000.0, KIND_KEY, key="a", is_down=False))

    row = build_epoch(
        events=events, hook_counts={"key_downs": 91, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is False, row.integrity_reasons


# --- a press that spans the epoch boundary (2026-09-05) ---------------------
#
# The Phase 1 live gate flagged 4 of 10 rows in ten minutes of ordinary
# typing. The cause was a single Shift press whose key-down landed in one
# epoch and key-up in the next: both epochs reported an anomaly, and the
# press contributed its dwell to neither.


def test_a_shift_press_spanning_two_epochs_flags_neither_and_is_counted_once():
    # Epoch one: 'a' typed cleanly, then shift pressed at 59_900ms and still
    # held when the epoch ends at 60_000ms.
    first_events = key_press(0, 1_000.0, key="a", dwell_ms=80.0)
    first_events.append(ev(2, 59_900.0, KIND_KEY, key="shift", is_down=True))

    first = build_epoch(
        events=first_events,
        hook_counts={"key_downs": 2, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )

    assert first.sensor_integrity_flag is False, first.integrity_reasons
    assert list(first.keys_still_held) == ["shift"]
    # 'a' completed inside this epoch, so its 80ms dwell is this epoch's.
    assert math.isclose(first.keyboard_latency_ms, 80.0)

    # Epoch two receives the carried down and sees the key-up at 60_150ms.
    # Dwell spans the boundary: 60_150 - 59_900 = 250ms, by hand.
    second = build_epoch(
        events=[ev(3, 60_150.0, KIND_KEY, key="shift", is_down=False)],
        hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=EPOCH_MS, epoch_end_ms=EPOCH_MS * 2,
        double_click_ms=500, screen_w=SCREEN_W, screen_h=SCREEN_H,
        expected_first_seq=3,
        carried_key_downs=first.keys_still_held,
    )

    assert second.sensor_integrity_flag is False, second.integrity_reasons
    assert second.keys_still_held == {}
    # Shift is a MODIFIER, so the carried press contributes no typing latency:
    # NULL rather than 250.0. The carry itself still works -- the press was
    # counted once, across the boundary, and neither epoch is flagged. The
    # sibling test below proves an ordinary character key in exactly the same
    # shape DOES report its 250.0ms, so this exclusion is narrow rather than a
    # regression in the carry. Build Spec §06, dated note 2026-09-07.
    assert second.keyboard_latency_ms is None


def test_a_character_press_spanning_two_epochs_still_reports_its_dwell():
    # The positive control for the modifier exclusion above, on the same shape.
    # Hand-derived: down at t=59,900 in epoch one, up at t=150 into epoch two,
    # so the dwell is (60,000 - 59,900) + 150 = 250.0ms.
    first = build_epoch(
        events=[ev(0, 59_900.0, KIND_KEY, key="k", is_down=True)],
        hook_counts={"key_downs": 1, "clicks": 0, "dropped": 0}, samples=[],
        epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H, expected_first_seq=0,
        carried_key_downs={}, max_key_hold_ms=EPOCH_MS,
    )
    assert list(first.keys_still_held) == ["k"]

    second = build_epoch(
        events=[ev(1, EPOCH_MS + 150.0, KIND_KEY, key="k", is_down=False)],
        hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0}, samples=[],
        epoch_start_ms=EPOCH_MS, epoch_end_ms=EPOCH_MS * 2, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H, expected_first_seq=1,
        carried_key_downs=first.keys_still_held, max_key_hold_ms=EPOCH_MS,
    )
    assert second.sensor_integrity_flag is False, second.integrity_reasons
    assert math.isclose(second.keyboard_latency_ms, 250.0)


def test_without_the_carry_that_same_press_flags_both_epochs():
    # The contrast case on identical data: hand epoch two nothing, which is
    # what the collector did before 2026-09-05.
    first = build_epoch(
        events=[ev(2, 59_900.0, KIND_KEY, key="shift", is_down=True)],
        hook_counts={"key_downs": 1, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    second = build_epoch(
        events=[ev(3, 60_150.0, KIND_KEY, key="shift", is_down=False)],
        hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=EPOCH_MS, epoch_end_ms=EPOCH_MS * 2,
        double_click_ms=500, screen_w=SCREEN_W, screen_h=SCREEN_H,
        expected_first_seq=3,
        carried_key_downs=None,
    )

    assert second.sensor_integrity_flag is True
    assert any("no matching key-down" in r for r in second.integrity_reasons)
    # And the press is counted in neither epoch.
    assert first.keyboard_latency_ms is None
    assert second.keyboard_latency_ms is None


def test_a_key_held_past_a_whole_epoch_still_flags():
    # Detection is preserved for the case the carry could have hidden: a
    # key-up genuinely lost. The down is not carried a second time.
    carried = {"a": KeyEvent(seq=1, t_ms=0.0, key="a", is_down=True)}

    row = build_epoch(
        events=[], hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=EPOCH_MS, epoch_end_ms=EPOCH_MS * 2,
        double_click_ms=500, screen_w=SCREEN_W, screen_h=SCREEN_H,
        carried_key_downs=carried,
    )

    assert row.sensor_integrity_flag is True
    assert any("key-up presumed lost" in r for r in row.integrity_reasons)
    assert row.keys_still_held == {}


# --- the reconciliation must not be able to disarm itself -------------------
#
# Build Spec §07. `raw_click_count` and `captured_keydown_count` used to be
# read with .get() and a fallback, and the keystroke fallback was
# character-identical to `computed_from_count` on the line below it -- so any
# caller that omitted hook_counts silently turned §07's reconciliation into
# `X == X`. drain() always supplies both keys, so a caller that does not is a
# caller whose events cannot be reconciled at all, and it must fail loudly.


def test_a_missing_raw_click_count_raises_rather_than_reconciling_with_itself():
    with pytest.raises(KeyError):
        build_epoch(
            events=[], hook_counts={"key_downs": 0, "dropped": 0}, samples=[],
            epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
            screen_w=SCREEN_W, screen_h=SCREEN_H,
        )


def test_a_missing_raw_keydown_count_raises_rather_than_reconciling_with_itself():
    with pytest.raises(KeyError):
        build_epoch(
            events=[], hook_counts={"clicks": 0, "dropped": 0}, samples=[],
            epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
            screen_w=SCREEN_W, screen_h=SCREEN_H,
        )


def test_a_missing_dropped_count_still_defaults_to_zero():
    # The asymmetry is deliberate and is asserted so it cannot be "tidied" into
    # consistency later: a missing `dropped` key under-reports drops but cannot
    # make a check PASS that should have failed, so it stays a default.
    row = build_epoch(
        events=[], hook_counts={"key_downs": 0, "clicks": 0}, samples=[],
        epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is False


# --- heatmap source: a recorded decision, not a toggle -----------------------
#
# Build Spec §07, dated note 2026-09-06. These two run as a pair: the first
# proves the unsupported branch refuses, the second proves the guard did not
# change what the supported branch produces. Without the second, a guard that
# broke the real path would still pass the first.


def test_the_heatmap_source_flag_refuses_its_unimplemented_branch(monkeypatch):
    monkeypatch.setattr("agent.src.features.epoch.HEATMAP_SOURCE_CLICKS_ONLY", False)
    with pytest.raises(NotImplementedError) as excinfo:
        build_epoch(
            events=[
                ev(0, 0.0, KIND_CLICK, x_px=50, y_px=50, button="left", is_down=True),
                ev(1, 40.0, KIND_CLICK, x_px=50, y_px=50, button="left", is_down=False),
            ],
            hook_counts={"key_downs": 0, "clicks": 1, "dropped": 0}, samples=[],
            epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
            screen_w=SCREEN_W, screen_h=SCREEN_H,
        )
    # The message must say it is not a toggle. Measured 2026-09-06: the old
    # code returned an EMPTY grid here, unflagged, for every epoch of a study.
    assert "not a supported toggle" in str(excinfo.value)


def test_the_supported_branch_still_bins_clicks_exactly_as_before(monkeypatch):
    monkeypatch.setattr("agent.src.features.epoch.HEATMAP_SOURCE_CLICKS_ONLY", True)
    events = []
    # Hand-derived from §07 on a 2880x1800 screen, not read back from output:
    #   (50, 50)     -> col int(50/2880*10)=0,   row int(50/1800*10)=0   -> 0
    #   (2830, 50)   -> col int(2830/2880*10)=9, row 0                   -> 9
    #   (50, 1750)   -> col 0, row int(1750/1800*10)=9                   -> 90
    #   (2830, 1750) -> col 9, row 9                                     -> 99
    for i, (x, y) in enumerate([(50, 50), (2830, 50), (50, 1750), (2830, 1750)]):
        events.append(ev(i * 2, i * 5000.0, KIND_CLICK, x_px=x, y_px=y,
                         button="left", is_down=True))
        events.append(ev(i * 2 + 1, i * 5000.0 + 40.0, KIND_CLICK, x_px=x, y_px=y,
                         button="left", is_down=False))
    row = build_epoch(
        events=events, hook_counts={"key_downs": 0, "clicks": 4, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.heatmap_grid == {0: 1, 9: 1, 90: 1, 99: 1}
    assert row.sensor_integrity_flag is False


# ---------------------------------------------------------------------------
# §0.6 review finding 4a — fixed 2026-09-07.
#
# SPI_GETWHEELSCROLLLINES returns WHEEL_PAGESCROLL (0xFFFFFFFF) when the wheel
# is set to "one screen at a time". It is a SENTINEL, not a line count, and
# multiplying it through produced scroll_px_s of about 28.6 BILLION px/s from
# one notch. feature_spec gives scroll_px_s `max: null`, so bounds validation
# could not quarantine it: the row shipped with sensor_integrity_flag false,
# into training data, for any participant who uses page scrolling.
# ---------------------------------------------------------------------------


def test_page_scroll_is_one_screen_per_notch_not_a_line_count():
    # Hand-derived: 4 notches x 1800px screen = 7200px over 4s = 1800.0 px/s.
    events = [ev(0, 0.0, KIND_SCROLL, dx=0, dy=4)]
    measured = compute_scroll_px_s(events, 4.0, WHEEL_PAGESCROLL, screen_height_px=1800)
    assert math.isclose(measured, 1800.0)


def test_the_page_scroll_sentinel_is_never_multiplied_as_a_line_count():
    # The defect itself, stated as the number it produced. 1 notch treated as
    # 4294967295 "lines" x 20px = 85,899,345,900px; over 3s that is ~28.6bn
    # px/s. Anything near that magnitude means the sentinel leaked through.
    events = [ev(0, 0.0, KIND_SCROLL, dx=0, dy=1)]
    measured = compute_scroll_px_s(events, 3.0, WHEEL_PAGESCROLL, screen_height_px=1800)
    assert measured < 1_000_000.0, (
        f"the WHEEL_PAGESCROLL sentinel was multiplied as a line count: "
        f"{measured} px/s"
    )
    assert math.isclose(measured, 1800.0 / 3.0)


def test_an_ordinary_line_count_is_unchanged_by_the_sentinel_handling():
    # The common path must not move: 3 lines x 20px = 60px per notch.
    assert math.isclose(pixels_per_notch(3), 60.0)
    assert math.isclose(compute_scroll_px_s(
        [ev(0, 0.0, KIND_SCROLL, dx=0, dy=5)], 10.0, 3), 30.0)



def test_keystroke_reconciliation_message_reports_counts_that_include_auto_repeats():
    # §0.6 review, 2026-09-14; Build Spec §07 dated note of the same date. The
    # message called the hook-side figure "non-auto-repeat key-down(s)", but
    # every caller passes RAW counts. Here a held key is 1 real press and 90 OS
    # repeats, and one key-down is lost after the hook counted it: the hook
    # counted 92 and 91 were drained. Calling 92 "non-auto-repeat" is wrong by
    # 91 -- only ONE of those presses was real -- and this string is what a
    # tester reads while deciding whether their sensor is broken. Exact text,
    # so a swapped or dropped figure fails as well as the wrong label.
    events = [ev(0, 0.0, KIND_KEY, key="a", is_down=True)]
    for n in range(1, 91):
        events.append(ev(n, n * 33.3, KIND_KEY, key="a", is_down=True))
    events.append(ev(91, 3_000.0, KIND_KEY, key="a", is_down=False))

    row = build_epoch(
        events=events, hook_counts={"key_downs": 92, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.sensor_integrity_flag is True
    reconciliation = [
        r for r in row.integrity_reasons if r.startswith("keystroke reconciliation")
    ]
    assert reconciliation == [
        "keystroke reconciliation failed: 92 key-down(s) counted at the hook "
        "(auto-repeats included), but features were computed from 91"
    ], row.integrity_reasons
