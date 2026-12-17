"""Tests for heatmap_grid (Build Spec §06, §07).

The property that actually matters is resolution independence: the same
relative position on a 1366x768 laptop and a 3840x2160 display must produce
the same cell index, or the feature is not comparable across participants and
Agent Briefing §4's "two different laptops must produce comparable numbers"
is violated.
"""

import pytest

from agent.src.features.heatmap import (
    MAX_CELL_INDEX,
    bin_cell,
    build_heatmap_grid,
    is_on_screen,
)

SCREEN_W, SCREEN_H = 1920, 1080


def test_top_left_corner_is_cell_zero():
    assert bin_cell(0, 0, SCREEN_W, SCREEN_H) == 0


def test_bottom_right_pixel_is_cell_ninety_nine():
    assert bin_cell(SCREEN_W - 1, SCREEN_H - 1, SCREEN_W, SCREEN_H) == MAX_CELL_INDEX


def test_coordinate_exactly_at_screen_width_is_clamped():
    # Without the min(9, ...) this would be column 10 and index 100+.
    assert bin_cell(SCREEN_W, SCREEN_H, SCREEN_W, SCREEN_H) == MAX_CELL_INDEX


def test_row_major_ordering():
    # Second column of the first row is index 1; first column of the second
    # row is index 10.
    assert bin_cell(int(SCREEN_W * 0.15), 0, SCREEN_W, SCREEN_H) == 1
    assert bin_cell(0, int(SCREEN_H * 0.15), SCREEN_W, SCREEN_H) == 10


def test_centre_of_screen():
    # 0.5 * 10 = 5 for both axes -> row 5, col 5 -> 55.
    assert bin_cell(SCREEN_W // 2, SCREEN_H // 2, SCREEN_W, SCREEN_H) == 55


def test_same_relative_position_bins_identically_across_resolutions():
    resolutions = [(1366, 768), (1920, 1080), (2560, 1440), (3840, 2160)]
    for fraction_x, fraction_y in [(0.05, 0.05), (0.33, 0.71), (0.5, 0.5), (0.99, 0.99)]:
        cells = {
            bin_cell(int(w * fraction_x), int(h * fraction_y), w, h) for w, h in resolutions
        }
        assert len(cells) == 1, f"({fraction_x}, {fraction_y}) binned to {cells}"


def test_every_cell_index_is_reachable_and_in_range():
    seen = set()
    for row in range(10):
        for col in range(10):
            x_px = int((col + 0.5) / 10 * SCREEN_W)
            y_px = int((row + 0.5) / 10 * SCREEN_H)
            cell = bin_cell(x_px, y_px, SCREEN_W, SCREEN_H)
            assert 0 <= cell <= MAX_CELL_INDEX
            seen.add(cell)
    assert len(seen) == 100


def test_zero_screen_dimension_raises_rather_than_dividing_by_zero():
    with pytest.raises(ValueError):
        bin_cell(10, 10, 0, 1080)
    with pytest.raises(ValueError):
        bin_cell(10, 10, 1920, 0)


def test_negative_screen_dimension_raises():
    with pytest.raises(ValueError):
        bin_cell(10, 10, -1920, 1080)


def test_grid_is_sparse_and_counts_accumulate():
    points = [(0, 0), (0, 0), (0, 0), (SCREEN_W // 2, SCREEN_H // 2)]
    grid, anomalies = build_heatmap_grid(points, SCREEN_W, SCREEN_H)
    assert grid == {0: 3, 55: 1}
    assert len(grid) == 2  # only touched cells, not all 100
    assert anomalies == []


def test_empty_point_list_gives_empty_grid():
    grid, anomalies = build_heatmap_grid([], SCREEN_W, SCREEN_H)
    assert grid == {}
    assert anomalies == []


def test_bin_cell_rejects_negative_coordinates():
    # int() truncates toward zero rather than flooring, so a negative x does
    # NOT land in cell 0 — bin_cell(-500, 100, 1920, 1080) is -2, outside the
    # 0-99 bound Build Spec §06 states. The function must refuse to return it.
    with pytest.raises(ValueError) as exc:
        bin_cell(-500, 100, SCREEN_W, SCREEN_H)
    assert "col=-2" in str(exc.value)


def test_bin_cell_rejects_a_negative_column_hidden_by_a_positive_row():
    # The subtle one. Validating only the combined index leaves a hole: col=-2
    # with row=4 gives cell 38, which is inside 0-99 and looks like an ordinary
    # mid-screen click. A coordinate 500px off the left of the display must not
    # be recorded as mid-screen.
    with pytest.raises(ValueError) as exc:
        bin_cell(-500, 500, SCREEN_W, SCREEN_H)
    assert "col=-2" in str(exc.value) and "row=4" in str(exc.value)


def test_the_mixed_sign_case_would_otherwise_look_valid():
    # Demonstrates why the separate check is needed: the arithmetic really does
    # land back in range.
    col = min(9, int((-500 / SCREEN_W) * 10))
    row = min(9, int((500 / SCREEN_H) * 10))
    assert col == -2 and row == 4
    assert 0 <= row * 10 + col <= 99  # 38 — indistinguishable from a real cell


def test_bin_cell_rejects_large_negative_y():
    with pytest.raises(ValueError):
        bin_cell(100, -5000, SCREEN_W, SCREEN_H)


def test_small_negative_coordinate_still_bins_in_range():
    # -1 truncates to column 0, which is in range and therefore allowed
    # through. Documenting the real boundary of the guard, not a rounded idea
    # of it: the guard is on the OUTPUT being in 0-99, not on the input sign.
    assert bin_cell(-1, 100, SCREEN_W, SCREEN_H) == 0


def test_negative_coordinate_is_flagged_by_the_grid_builder():
    # A second monitor to the left of the primary really does produce negative
    # x on Windows. The builder screens points before binning so one stray
    # coordinate records an anomaly instead of killing the whole epoch.
    assert not is_on_screen(-500, 100, SCREEN_W, SCREEN_H)
    grid, anomalies = build_heatmap_grid([(-500, 100)], SCREEN_W, SCREEN_H)
    assert grid == {}
    assert len(anomalies) == 1
    assert "outside" in anomalies[0]


def test_coordinate_past_screen_edge_is_flagged():
    grid, anomalies = build_heatmap_grid([(SCREEN_W + 10, 100)], SCREEN_W, SCREEN_H)
    assert grid == {}
    assert len(anomalies) == 1


def test_on_screen_bounds_are_half_open():
    assert is_on_screen(0, 0, SCREEN_W, SCREEN_H)
    assert is_on_screen(SCREEN_W - 1, SCREEN_H - 1, SCREEN_W, SCREEN_H)
    assert not is_on_screen(SCREEN_W, SCREEN_H - 1, SCREEN_W, SCREEN_H)
    assert not is_on_screen(SCREEN_W - 1, SCREEN_H, SCREEN_W, SCREEN_H)
