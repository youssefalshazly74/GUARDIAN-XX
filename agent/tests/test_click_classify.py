"""Tests for click_rate_single / click_rate_double (Build Spec §06, §07).

The threshold comparisons are inclusive (`<=`) in the spec. Writing `<`
instead would misclassify exactly at the boundary, in the direction of
undercounting doubles, and no leisurely-paced test would ever notice — so both
boundaries are asserted directly.
"""

import random

from agent.src.features.click_classify import (
    DOUBLE_CLICK_MAX_DISTANCE_PX,
    ClickEvent,
    classify_clicks,
    classify_clicks_with_integrity,
    euclidean,
)
from agent.src.features.integrity import check_click_reconciliation

DOUBLE_CLICK_MS = 500


# Builds a click event. Takes a sequence number, time in ms, position and
# button; returns a ClickEvent.
def click(seq, t_ms, x_px=100, y_px=100, button="left"):
    return ClickEvent(seq=seq, t_ms=t_ms, x_px=x_px, y_px=y_px, button=button)


def test_empty_click_list():
    assert classify_clicks([], DOUBLE_CLICK_MS) == (0, 0)


def test_single_click():
    assert classify_clicks([click(0, 0.0)], DOUBLE_CLICK_MS) == (1, 0)


def test_two_slow_clicks_are_two_singles():
    clicks = [click(0, 0.0), click(1, 5000.0)]
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (2, 0)


def test_two_fast_clicks_in_place_are_one_double():
    clicks = [click(0, 0.0), click(1, 80.0)]
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (0, 1)


def test_ten_rapid_double_clicks_stress_fixture():
    # Build Spec §07 stress fixture: 10 double-clicks fired in under 2 seconds.
    # 20 raw events in; the spec states the required output explicitly:
    # singles=0, doubles=10.
    clicks = []
    seq = 0
    for pair in range(10):
        base_t = pair * 190.0
        clicks.append(click(seq, base_t))
        clicks.append(click(seq + 1, base_t + 50.0))
        seq += 2

    assert clicks[-1].t_ms < 2000.0  # the fixture really is "under 2 seconds"
    assert len(clicks) == 20

    singles, doubles = classify_clicks(clicks, DOUBLE_CLICK_MS)
    assert (singles, doubles) == (0, 10)
    assert check_click_reconciliation(len(clicks), singles, doubles) == []


def test_the_failure_case_the_spec_describes_is_caught():
    # Build Spec §07: "10 double-clicks performed, 1 recorded". If the
    # classifier (or a dropped-event hook) produced doubles=1 from 20 raw
    # events, 2*1 + 0 = 2 != 20 and the epoch must be flagged.
    anomalies = check_click_reconciliation(20, 0, 1)
    assert len(anomalies) == 1
    assert "reconciliation failed" in anomalies[0]


def test_dt_exactly_at_threshold_is_a_double():
    clicks = [click(0, 0.0), click(1, float(DOUBLE_CLICK_MS))]
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (0, 1)


def test_dt_one_ms_past_threshold_is_two_singles():
    clicks = [click(0, 0.0), click(1, float(DOUBLE_CLICK_MS) + 1.0)]
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (2, 0)


def test_distance_exactly_at_threshold_is_a_double():
    clicks = [click(0, 0.0, x_px=100, y_px=100), click(1, 80.0, x_px=100, y_px=104)]
    assert euclidean(clicks[0].xy, clicks[1].xy) == DOUBLE_CLICK_MAX_DISTANCE_PX
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (0, 1)


def test_distance_past_threshold_is_two_singles():
    clicks = [click(0, 0.0, x_px=100, y_px=100), click(1, 80.0, x_px=100, y_px=105)]
    assert euclidean(clicks[0].xy, clicks[1].xy) > DOUBLE_CLICK_MAX_DISTANCE_PX
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (2, 0)


def test_diagonal_distance_just_past_threshold_is_two_singles():
    # (3,3) is 4.24px away — inside a naive per-axis check, outside the
    # euclidean one the spec specifies.
    clicks = [click(0, 0.0, x_px=100, y_px=100), click(1, 80.0, x_px=103, y_px=103)]
    assert euclidean(clicks[0].xy, clicks[1].xy) > DOUBLE_CLICK_MAX_DISTANCE_PX
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (2, 0)


def test_different_buttons_are_never_a_double():
    clicks = [click(0, 0.0, button="left"), click(1, 50.0, button="right")]
    assert classify_clicks(clicks, DOUBLE_CLICK_MS) == (2, 0)


def test_three_rapid_clicks_are_one_double_plus_one_single():
    # Documented consequence of the spec's greedy pairing — not a bug.
    clicks = [click(0, 0.0), click(1, 60.0), click(2, 120.0)]
    singles, doubles = classify_clicks(clicks, DOUBLE_CLICK_MS)
    assert (singles, doubles) == (1, 1)
    assert check_click_reconciliation(3, singles, doubles) == []


def test_reconciliation_identity_holds_for_random_streams():
    # 2*doubles + singles == raw count, for every input, always.
    rng = random.Random(20260829)
    for _ in range(500):
        count = rng.randint(0, 40)
        clicks = []
        t_ms = 0.0
        for seq in range(count):
            t_ms += rng.choice([20.0, 90.0, 400.0, 501.0, 1500.0])
            clicks.append(
                click(
                    seq,
                    t_ms,
                    x_px=rng.randint(0, 300),
                    y_px=rng.randint(0, 300),
                    button=rng.choice(["left", "right", "middle"]),
                )
            )
        singles, doubles = classify_clicks(clicks, DOUBLE_CLICK_MS)
        assert 2 * doubles + singles == len(clicks)
        assert check_click_reconciliation(len(clicks), singles, doubles) == []


def test_out_of_order_clicks_are_reported_as_an_anomaly():
    # A negative dt passes `dt <= double_click_ms` and would be silently
    # counted as a double. The integrity wrapper must catch the precondition
    # violation instead.
    clicks = [click(0, 500.0), click(1, 0.0)]
    singles, doubles, anomalies = classify_clicks_with_integrity(clicks, DOUBLE_CLICK_MS)
    assert (singles, doubles) == (0, 1)  # the spec's algorithm, unaltered
    assert len(anomalies) == 1
    assert "out of time order" in anomalies[0]


def test_in_order_clicks_produce_no_anomalies():
    clicks = [click(0, 0.0), click(1, 80.0), click(2, 5000.0)]
    _singles, _doubles, anomalies = classify_clicks_with_integrity(clicks, DOUBLE_CLICK_MS)
    assert anomalies == []
