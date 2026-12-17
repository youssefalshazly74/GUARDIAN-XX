"""Two-decimal storage of measured values (RC3, 2026-10-19; agent/src/buffer/precision.py).

The owner's rule: 0.8473357483 is stored as 0.85, by conventional rounding (half up on the decimal a person
sees), never unconditional rounding upwards. Every expected number is worked out by hand. The reason a helper
exists at all: Python's round() and SQLite's ROUND() work on the exact binary double, so 0.845 (which is stored as
0.84499999999999997) comes out as 0.84, 1.005 as 1.0 and 2.675 as 2.67; the first test class shows both.
"""

import dataclasses
import math
import sqlite3

import pytest

from agent.src.buffer.precision import POLICY, round_half_up, rounded_measurements
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.features.epoch import EpochRow


# ----------------------------------------------------------------------------- the rule


@pytest.mark.parametrize("value,places,expected", [
    (0.8449, 2, 0.84),                 # below the half: down (not "always up")
    (0.845, 2, 0.85),                  # the tie goes up, although the double is 0.84499999999999997
    (0.8473357483, 2, 0.85),           # the owner's example
    (0.855, 2, 0.86),
    (1.005, 2, 1.01),
    (2.675, 2, 2.68),
    (0.125, 2, 0.13),
    (0.135, 2, 0.14),
    (60.0128414, 2, 60.01),            # mouse_idle_s in the evidence database
    (0.3682678, 2, 0.37),              # keyboard_latency_ms in the evidence database
    (137.12345, 2, 137.12),
    (55.384615384615385, 2, 55.38),    # scroll_px_s in the evidence database
    (219.995, 2, 220.0),
    (0.0049, 2, 0.0),
    (0.005, 2, 0.01),
    (52.0, 2, 52.0),
    (0.0, 2, 0.0),
    (1 / 150, 4, 0.0067),              # typing_error_rate keeps four places (see precision.py)
    (1 / 1100, 4, 0.0009),
    (0.12345, 4, 0.1235),
    (-0.845, 2, -0.85),                # negatives (not stored today; the helper is symmetric)
    (-0.8449, 2, -0.84),
])
def test_conventional_rounding(value, places, expected):
    assert round_half_up(value, places) == expected


def test_the_two_builtin_roundings_are_not_conventional_which_is_why_the_helper_exists():
    assert round(0.845, 2) == 0.84 and round(1.005, 2) == 1.0 and round(2.675, 2) == 2.67
    con = sqlite3.connect(":memory:")
    assert con.execute("SELECT round(0.845, 2), round(1.005, 2), round(2.675, 2)").fetchone() == (0.84, 1.0, 2.67)
    assert (round_half_up(0.845, 2), round_half_up(1.005, 2), round_half_up(2.675, 2)) == (0.85, 1.01, 2.68)


def test_a_negative_zero_is_never_produced():
    assert math.copysign(1.0, round_half_up(-0.004, 2)) == 1.0


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), float("-inf"), True, False])
def test_missing_and_non_finite_values_are_returned_unchanged(value):
    result = round_half_up(value, 2)
    assert result is value or (isinstance(value, float) and math.isnan(value) and math.isnan(result))


@pytest.mark.parametrize("value", [1e300, 1.7976931348623157e308, 5e-324, 123456789012345.678])
def test_extreme_magnitudes_do_not_raise_and_stay_finite(value):
    assert math.isfinite(round_half_up(value, 2))


def test_integers_are_accepted():
    assert round_half_up(5, 2) == 5.0 and isinstance(round_half_up(5, 2), float)


def test_the_result_never_has_more_decimals_than_asked():
    for value in (0.8473357483, 60.0128414, 0.3682678, 137.12345, 55.384615384615385, 0.30000000000000004):
        text = repr(round_half_up(value, 2))
        assert len(text.split(".")[1]) <= 2, text


def test_the_policy_covers_exactly_the_continuous_measurements():
    assert POLICY == {
        "scroll_px_s": 2, "typing_wpm": 2, "typing_error_rate": 4, "active_time_s": 2,
        "ram_pct": 2, "keyboard_latency_ms": 2, "mouse_idle_s": 2,
    }
    # identifiers, counts, flags, structure and timestamps are deliberately outside it
    for left_alone in ("batch_id", "session_id", "click_rate_single", "click_rate_double", "app_category", "app_state",
                       "heatmap_grid", "sensor_integrity_flag", "integrity_reasons", "epoch_start_ms", "epoch_end_ms",
                       "epoch_start_wall_ms", "epoch_end_wall_ms", "sent", "dropped_reason"):
        assert left_alone not in POLICY


def test_every_bound_of_the_buffer_lies_on_the_rounding_grid_so_rounding_cannot_cross_one():
    # The CHECKs are >= 0, 0..220, 0..1 and 0..100. Rounding half up is monotonic and each bound is on the grid,
    # so a value inside a bound stays inside it, and a value outside stays outside by at least the grid step
    # except within half a step - which validation (run on the raw value, before insert) has already decided.
    for bound, places in ((0, 2), (220, 2), (100, 2), (1, 4), (0, 4)):
        assert round_half_up(float(bound), places) == float(bound)
    assert round_half_up(219.994999, 2) == 219.99 and round_half_up(219.995, 2) == 220.0
    assert round_half_up(0.99995, 4) == 1.0 and round_half_up(99.995, 2) == 100.0


# ----------------------------------------------------------------------------- the insert path


def make_row(**overrides):
    required = {f.name for f in dataclasses.fields(EpochRow)
                if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING}
    base = {name: 0.0 for name in required}
    base.update(app_category="other", app_state="active", heatmap_grid={"3": 1})
    base.update(overrides)
    return EpochRow(**base)


def test_insert_stores_the_measured_values_to_their_places(tmp_path):
    store = SqliteEpochStore(tmp_path / "b.sqlite")
    try:
        row = make_row(
            epoch_start_ms=1000.123456789, epoch_end_ms=61000.987654321, scroll_px_s=55.384615384615385,
            typing_wpm=137.12345, typing_error_rate=1 / 150, active_time_s=52.0, ram_pct=0.8473357483,
            keyboard_latency_ms=0.3682678, mouse_idle_s=60.0128414, click_rate_single=5.0, click_rate_double=2.0,
        )
        store.insert_epoch(row, "S1", epoch_start_wall_ms=1792251437843.39, epoch_end_wall_ms=1792251497843.4197)
        got = store._conn.execute("SELECT * FROM epochs").fetchone()
        assert got["scroll_px_s"] == 55.38 and got["typing_wpm"] == 137.12 and got["typing_error_rate"] == 0.0067
        assert got["active_time_s"] == 52.0 and got["ram_pct"] == 0.85 and got["keyboard_latency_ms"] == 0.37
        assert got["mouse_idle_s"] == 60.01
        # counts, timestamps (monotonic and wall) are stored exactly as given
        assert got["click_rate_single"] == 5.0 and got["click_rate_double"] == 2.0
        assert got["epoch_start_ms"] == 1000.123456789 and got["epoch_end_ms"] == 61000.987654321
        assert got["epoch_start_wall_ms"] == 1792251437843.39 and got["epoch_end_wall_ms"] == 1792251497843.4197
    finally:
        store.close()


def test_insert_does_not_change_the_callers_row(tmp_path):
    store = SqliteEpochStore(tmp_path / "b.sqlite")
    try:
        row = make_row(mouse_idle_s=60.0128414, typing_wpm=137.12345)
        store.insert_epoch(row, "S1")
        assert row.mouse_idle_s == 60.0128414 and row.typing_wpm == 137.12345
    finally:
        store.close()


def test_a_missing_latency_stays_missing_not_zero(tmp_path):
    store = SqliteEpochStore(tmp_path / "b.sqlite")
    try:
        store.insert_epoch(make_row(keyboard_latency_ms=None, ram_pct=None), "S1")
        got = store._conn.execute("SELECT keyboard_latency_ms, ram_pct FROM epochs").fetchone()
        assert got[0] is None and got[1] is None
    finally:
        store.close()


def test_a_value_rounding_to_the_bound_still_satisfies_the_check(tmp_path):
    # 219.995 passes validation (<= 220) and is stored as 220.0, which the CHECK (BETWEEN 0 AND 220) allows.
    store = SqliteEpochStore(tmp_path / "b.sqlite")
    try:
        store.insert_epoch(make_row(typing_wpm=219.995, ram_pct=99.995, typing_error_rate=0.99995), "S1")
        got = store._conn.execute("SELECT typing_wpm, ram_pct, typing_error_rate FROM epochs").fetchone()
        assert tuple(got) == (220.0, 100.0, 1.0)
    finally:
        store.close()


def test_the_smallest_real_values_the_verifier_looks_at_do_not_round_to_zero():
    # phase8_perf_gate counts an epoch as active when typing_wpm, a click count or scroll_px_s is > 0.
    # One character typed in a whole 60 s epoch is 0.2 wpm; one 20 px line in 60 s is 0.33 px/s; counts are whole.
    assert round_half_up((1 / 5) / (60 / 60.0), 2) == 0.2
    assert round_half_up(20 / 60.0, 2) == 0.33
    assert round_half_up(1.0, 2) == 1.0


def test_rounded_measurements_returns_only_the_policy_columns():
    assert set(rounded_measurements(make_row())) == set(POLICY)
