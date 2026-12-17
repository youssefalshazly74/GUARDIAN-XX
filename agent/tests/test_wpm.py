"""Tests for typing_wpm (Build Spec §06 bounds, §07 formula).

Every expected value here is worked out by hand from the formula's stated
definition, not obtained by running compute_wpm() and recording what it said.
A test whose expectation came out of the function it is testing proves only
that the function is deterministic.
"""

import math

from agent.src.features.keystrokes import KeyEvent
from agent.src.features.wpm import compute_wpm, compute_wpm_from_events

from .test_keystrokes import held_key, press


def test_worked_example_sixty_characters_in_twelve_seconds():
    # 60 characters / 5 = 12 words. 12 seconds = 0.2 minutes.
    # 12 / 0.2 = 60 WPM, by hand.
    keystrokes = ["a"] * 60
    assert math.isclose(compute_wpm(keystrokes, 12.0), 60.0)


def test_worked_example_two_hundred_characters_in_sixty_seconds():
    # 200 / 5 = 40 words in exactly 1 minute = 40 WPM, by hand.
    keystrokes = ["x"] * 200
    assert math.isclose(compute_wpm(keystrokes, 60.0), 40.0)


def test_below_one_active_second_returns_zero():
    # Build Spec §07 pins this degenerate case explicitly.
    assert compute_wpm(["a"] * 50, 0.999) == 0.0
    assert compute_wpm(["a"] * 50, 0.0) == 0.0


def test_negative_active_seconds_returns_zero():
    assert compute_wpm(["a"] * 50, -5.0) == 0.0


def test_exactly_one_active_second_is_computed_not_short_circuited():
    # The guard is "< 1", so 1.0 must go through the formula:
    # 5 chars / 5 = 1 word, 1s = 1/60 min, 1 / (1/60) = 60 WPM.
    assert math.isclose(compute_wpm(["a"] * 5, 1.0), 60.0)


def test_no_keystrokes_gives_zero_wpm():
    assert compute_wpm([], 60.0) == 0.0


def test_modifiers_do_not_count_as_characters():
    # 10 characters plus 10 shift presses is still 10 characters = 2 words.
    # 2 words in 60s = 2 WPM, by hand.
    keystrokes = ["a"] * 10 + ["shift"] * 10
    assert math.isclose(compute_wpm(keystrokes, 60.0), 2.0)


def test_result_is_not_clamped_to_the_spec_bound():
    # Build Spec §06 bounds typing_wpm at 0-220, but enforcement is the
    # server's job at ingest (422), not a silent clamp here. 1500 chars in
    # 60s = 300 words/min, by hand — the function must return it unaltered so
    # the bound can reject it visibly.
    assert math.isclose(compute_wpm(["a"] * 1500, 60.0), 300.0)


def test_held_key_does_not_inflate_wpm():
    # Build Spec §07's documented bug: a key held 3 seconds is 91 raw
    # key-downs. Left unfiltered that is 91/5 = 18.2 words in 3 seconds =
    # 364 WPM. Filtered it is one character = 0.2 words = 4 WPM, by hand.
    events = held_key("a", hold_s=3.0)

    unfiltered = [e.key for e in events if e.is_down]
    assert math.isclose(compute_wpm(unfiltered, 3.0), 364.0, rel_tol=1e-9)

    assert math.isclose(compute_wpm_from_events(events, 3.0), 4.0)


def test_from_events_filters_even_if_caller_already_did():
    from agent.src.features.keystrokes import exclude_auto_repeat

    events = held_key("a", hold_s=3.0)
    already_filtered = exclude_auto_repeat(events)
    assert math.isclose(compute_wpm_from_events(already_filtered, 3.0), 4.0)


def test_from_events_ignores_key_up_events():
    # 10 presses = 10 down + 10 up events, but only 10 characters = 2 words.
    # 2 words in 60s = 2 WPM, by hand.
    events = []
    for n in range(10):
        events.extend(press(n * 2, n * 100.0, "a"))
    assert math.isclose(compute_wpm_from_events(events, 60.0), 2.0)


def test_from_events_with_no_events():
    assert compute_wpm_from_events([], 60.0) == 0.0


def test_from_events_below_one_second():
    events = [KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True)]
    assert compute_wpm_from_events(events, 0.5) == 0.0
