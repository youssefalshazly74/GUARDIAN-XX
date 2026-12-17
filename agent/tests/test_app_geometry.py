"""Stage 4.1: the DPI scale rule and window geometry (UX_DESIGN_SYSTEM.md §8, §9).

Expected values by hand from the rules:
  S = dpi / 96;  px(n) = round-half-up(n * S);  border = max(1, round-half-up(S))
  96 dpi  (100 %): S = 1.0  -> px(216) = 216, px(32) = 32, border 1
  120 dpi (125 %): S = 1.25 -> px(216) = 270, px(32) = 40, px(2) = 3 (2.5 rounds up), border 1
  144 dpi (150 %): S = 1.5  -> px(216) = 324, px(32) = 48, border 2
  192 dpi (200 %): S = 2.0  -> px(216) = 432, border 2
Window: default 880 x 620, minimum 640 x 480 (logical); on open min(default, work area - 32) per
axis; the minimum is also clamped to the work area; centred in the work area.
"""

import pytest

from agent.src.app import geometry


@pytest.mark.parametrize(
    "dpi, factor, px216, px32, px2, border",
    [
        (96, 1.0, 216, 32, 2, 1),
        (120, 1.25, 270, 40, 3, 1),
        (144, 1.5, 324, 48, 3, 2),
        (192, 2.0, 432, 64, 4, 2),
    ],
)
def test_scale_rule(dpi, factor, px216, px32, px2, border):
    s = geometry.Scale(dpi)
    assert s.factor == factor
    assert s.px(216) == px216
    assert s.px(32) == px32
    assert s.px(2) == px2
    assert s.border == border


def test_px_rounds_half_up_not_to_even():
    # Python's round(2.5) == 2; the design rule needs 3 so 1 px items never vanish at 125 %.
    assert geometry.Scale(120).px(2) == 3
    assert geometry.Scale(120).px(6) == 8      # 7.5 -> 8


def test_default_size_fits_a_large_work_area_at_100_percent():
    g = geometry.initial_geometry(geometry.Scale(96), work_area=(0, 0, 1920, 1040))
    assert (g.width, g.height) == (880, 620)
    assert (g.min_width, g.min_height) == (640, 480)
    assert g.x == (1920 - 880) // 2 and g.y == (1040 - 620) // 2


def test_default_size_scales_at_200_percent():
    g = geometry.initial_geometry(geometry.Scale(192), work_area=(0, 0, 2880, 1728))
    assert (g.width, g.height) == (1760, 1240)
    assert (g.min_width, g.min_height) == (1280, 960)


def test_a_small_work_area_clamps_the_window_and_its_minimum():
    # 1366 x 768 at 150 %: the work area is about 1366 x 728 physical px (design system §8).
    s = geometry.Scale(144)
    g = geometry.initial_geometry(s, work_area=(0, 0, 1366, 728))
    assert g.width == min(s.px(880), 1366 - s.px(32)) == 1318
    assert g.height == min(s.px(620), 728 - s.px(32)) == 680
    assert g.min_width == min(s.px(640), 1366 - s.px(32)) == 960
    assert g.min_height == min(s.px(480), 728 - s.px(32)) == 680
    assert g.x >= 0 and g.y >= 0
    assert g.x + g.width <= 1366 and g.y + g.height <= 728


def test_the_window_is_placed_inside_an_offset_work_area():
    g = geometry.initial_geometry(geometry.Scale(96), work_area=(100, 50, 2020, 1090))
    assert g.x == 100 + (1920 - 880) // 2
    assert g.y == 50 + (1040 - 620) // 2


def test_geometry_string():
    g = geometry.initial_geometry(geometry.Scale(96), work_area=(0, 0, 1920, 1040))
    assert g.tk_geometry() == "880x620+520+210"
