"""Tests for bounds validation against shared/feature_spec.yaml (§01, §06).

Build Spec §01 says both the agent and the server read bounds from that one
file so they cannot drift. These tests check the agent actually does, and that
an out-of-spec value is refused rather than trimmed into range — the
banned-shortcuts table treats a silent clamp as the same failure as deleting
the CHECK that would have caught it.
"""

import pytest

from agent.src.features.bounds import check_value, load_bounds, validate_epoch_row
from agent.src.features.epoch import EpochRow


# Builds a valid epoch row. Takes optional overrides; returns an EpochRow.
def make_row(**overrides):
    row = EpochRow(
        epoch_start_ms=0.0, epoch_end_ms=60_000.0,
        click_rate_single=3, click_rate_double=1, scroll_px_s=42.0,
        typing_wpm=65.0, typing_error_rate=0.05, active_time_s=48.0,
        ram_pct=12.5, app_category="ide", app_state="active",
        keyboard_latency_ms=88.0, mouse_idle_s=7.5, heatmap_grid={21: 4},
    )
    for key, value in overrides.items():
        setattr(row, key, value)
    return row


def test_bounds_come_from_the_shared_spec_file():
    bounds = load_bounds()
    assert len(bounds) == 12
    assert bounds["typing_wpm"]["max"] == 220
    assert bounds["typing_error_rate"]["max"] == 1


def test_a_valid_row_has_no_violations():
    assert validate_epoch_row(make_row()) == []


def test_wpm_above_the_spec_maximum_is_reported():
    violations = validate_epoch_row(make_row(typing_wpm=240.0))
    assert len(violations) == 1
    assert "exceeds the spec maximum of 220" in violations[0]


def test_the_value_is_reported_not_clamped():
    # The violation names the offending figure, so it can be investigated
    # rather than trimmed into range and forgotten.
    violations = validate_epoch_row(make_row(typing_wpm=240.0))
    assert "240" in violations[0]


def test_negative_values_are_reported():
    assert validate_epoch_row(make_row(scroll_px_s=-1.0))
    assert validate_epoch_row(make_row(click_rate_single=-1))


def test_error_rate_outside_zero_to_one_is_reported():
    assert validate_epoch_row(make_row(typing_error_rate=1.2))
    assert validate_epoch_row(make_row(typing_error_rate=-0.1))


def test_ram_outside_zero_to_one_hundred_is_reported():
    assert validate_epoch_row(make_row(ram_pct=101.0))


def test_an_unknown_app_category_is_reported():
    violations = validate_epoch_row(make_row(app_category="games"))
    assert any("app_category" in v for v in violations)


def test_an_unknown_app_state_is_reported():
    assert validate_epoch_row(make_row(app_state="dozing"))


def test_nullable_features_accept_none():
    # ram_pct and keyboard_latency_ms are nullable per §02's DDL. None means
    # "not measured" and must not be treated as a violation.
    assert validate_epoch_row(make_row(ram_pct=None)) == []
    assert validate_epoch_row(make_row(keyboard_latency_ms=None)) == []


def test_non_nullable_features_reject_none():
    assert validate_epoch_row(make_row(typing_wpm=None))
    assert validate_epoch_row(make_row(active_time_s=None))


def test_heatmap_cells_outside_the_grid_are_reported():
    assert validate_epoch_row(make_row(heatmap_grid={100: 1}))
    assert validate_epoch_row(make_row(heatmap_grid={-1: 1}))


def test_every_violation_is_reported_not_just_the_first():
    violations = validate_epoch_row(
        make_row(typing_wpm=400.0, typing_error_rate=2.0, app_state="dozing")
    )
    assert len(violations) == 3


def test_active_time_upper_bound_is_deferred_not_silently_chosen():
    # §06 says 0-60; §08 makes EPOCH_LENGTH_SECONDS configurable and A/B's it
    # at 30/60/120. Enforcing 60 would reject valid rows at a 120s epoch, so
    # only the lower bound is enforced and the conflict is recorded in
    # PHASE_LOG rather than quietly resolved here.
    assert validate_epoch_row(make_row(active_time_s=110.0)) == []
    assert validate_epoch_row(make_row(mouse_idle_s=110.0)) == []
    assert validate_epoch_row(make_row(active_time_s=-1.0))


def test_unknown_feature_names_are_rejected():
    assert check_value("not_a_feature", 1) is not None
