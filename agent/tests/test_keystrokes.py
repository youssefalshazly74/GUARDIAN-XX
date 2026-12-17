"""Tests for auto-repeat exclusion and keyboard_latency_ms (Build Spec §07).

The auto-repeat case is the one Build Spec §07 documents as a real bug that
already happened once: a key held for two seconds registering as ~60 "words".
Held-key behaviour is therefore tested at the actual OS repeat rate, not with
a token two-event fixture.
"""

import math

import pytest

from agent.src.features.keystrokes import (
    MODIFIER_KEYS,
    KeyEvent,
    compute_keyboard_latency_ms,
    count_character_keydowns,
    count_keydowns,
    exclude_auto_repeat,
    find_key_press_pairs,
    normalize_key_name,
)

# Windows repeats a held key at roughly 30/second (Build Spec §07).
OS_REPEAT_RATE_HZ = 30


# Builds a down/up event pair for one physical key press.
# Takes a starting sequence number, a start time in ms, the key name and the
# dwell time in ms; returns a list of two KeyEvent.
def press(seq, t_ms, key, dwell_ms=90.0):
    return [
        KeyEvent(seq=seq, t_ms=t_ms, key=key, is_down=True),
        KeyEvent(seq=seq + 1, t_ms=t_ms + dwell_ms, key=key, is_down=False),
    ]


# Builds the event stream Windows produces for one key held down.
# Takes the key name, the hold duration in seconds and a starting sequence
# number; returns a list of KeyEvent: one real key-down, many auto-repeat
# key-downs, then one key-up.
def held_key(key, hold_s, start_seq=0):
    events = [KeyEvent(seq=start_seq, t_ms=0.0, key=key, is_down=True)]
    interval_ms = 1000.0 / OS_REPEAT_RATE_HZ
    repeat_count = int(hold_s * OS_REPEAT_RATE_HZ)
    for n in range(1, repeat_count + 1):
        events.append(
            KeyEvent(seq=start_seq + n, t_ms=n * interval_ms, key=key, is_down=True, is_repeat=True)
        )
    events.append(
        KeyEvent(seq=start_seq + repeat_count + 1, t_ms=hold_s * 1000.0, key=key, is_down=False)
    )
    return events


def test_empty_event_list_stays_empty():
    assert exclude_auto_repeat([]) == []


def test_normal_typing_passes_through_untouched():
    events = press(0, 0.0, "a") + press(2, 200.0, "b") + press(4, 400.0, "c")
    assert exclude_auto_repeat(events) == events


def test_explicit_repeat_flag_is_dropped():
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=33.0, key="a", is_down=True, is_repeat=True),
        KeyEvent(seq=2, t_ms=66.0, key="a", is_down=True, is_repeat=True),
        KeyEvent(seq=3, t_ms=99.0, key="a", is_down=False),
    ]
    kept = exclude_auto_repeat(events)
    assert [e.seq for e in kept] == [0, 3]


def test_repeat_detected_by_key_state_without_any_flag():
    # The capture layer could not supply a repeat flag — WH_KEYBOARD_LL does
    # not carry one. Key-state tracking must still catch the repeats.
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=33.0, key="a", is_down=True),
        KeyEvent(seq=2, t_ms=66.0, key="a", is_down=True),
        KeyEvent(seq=3, t_ms=99.0, key="a", is_down=False),
    ]
    kept = exclude_auto_repeat(events)
    assert [e.seq for e in kept] == [0, 3]


def test_three_second_held_key_collapses_to_one_press():
    # Build Spec §07 stress fixture: one key held for 3 seconds.
    events = held_key("a", hold_s=3.0)
    assert count_keydowns(events) == 1 + 3 * OS_REPEAT_RATE_HZ  # 91 raw key-downs

    kept = exclude_auto_repeat(events)
    assert count_keydowns(kept) == 1
    assert count_character_keydowns(kept) == 1


def test_key_can_be_pressed_again_after_release():
    events = press(0, 0.0, "a") + press(2, 500.0, "a")
    assert exclude_auto_repeat(events) == events
    assert count_keydowns(exclude_auto_repeat(events)) == 2


def test_chorded_keys_are_tracked_independently():
    # shift down, a down, a up, shift up — no repeats anywhere.
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="shift", is_down=True),
        KeyEvent(seq=1, t_ms=20.0, key="a", is_down=True),
        KeyEvent(seq=2, t_ms=100.0, key="a", is_down=False),
        KeyEvent(seq=3, t_ms=120.0, key="shift", is_down=False),
    ]
    assert exclude_auto_repeat(events) == events


def test_held_modifier_repeats_are_also_dropped():
    events = held_key("shift", hold_s=2.0)
    assert count_keydowns(exclude_auto_repeat(events)) == 1


def test_exclude_auto_repeat_is_idempotent():
    # wpm.compute_wpm_from_events() relies on this: it filters defensively even
    # when the caller already did.
    events = held_key("a", hold_s=3.0) + press(200, 4000.0, "b")
    once = exclude_auto_repeat(events)
    twice = exclude_auto_repeat(once)
    assert once == twice


def test_out_of_order_events_are_not_silently_sorted():
    # Repairing order here would hide the fault that sequence-gap detection
    # exists to catch.
    events = [
        KeyEvent(seq=1, t_ms=500.0, key="b", is_down=True),
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
    ]
    kept = exclude_auto_repeat(events)
    assert [e.seq for e in kept] == [1, 0]


def test_modifiers_excluded_from_character_count_but_not_raw_count():
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="shift", is_down=True),
        KeyEvent(seq=1, t_ms=20.0, key="a", is_down=True),
    ]
    assert count_keydowns(events) == 2
    assert count_character_keydowns(events) == 1


def test_modifier_set_excludes_backspace_and_delete():
    # Build Spec §06 counts backspace/delete in typing_error_rate's "total
    # keystrokes" denominator, so the spec treats them as real keystrokes.
    assert "backspace" not in MODIFIER_KEYS
    assert "delete" not in MODIFIER_KEYS


def test_latency_is_mean_dwell_of_completed_presses():
    events = press(0, 0.0, "a", dwell_ms=100.0) + press(2, 500.0, "b", dwell_ms=200.0)
    assert math.isclose(compute_keyboard_latency_ms(events), 150.0)


def test_latency_is_zero_when_nothing_was_pressed():
    assert compute_keyboard_latency_ms([]) == 0.0


def test_latency_ignores_auto_repeat_inflation():
    # 91 raw key-downs, one real press with a 3000ms dwell.
    events = exclude_auto_repeat(held_key("a", hold_s=3.0))
    assert math.isclose(compute_keyboard_latency_ms(events), 3000.0)


def test_keyup_without_keydown_is_reported_not_swallowed():
    events = [KeyEvent(seq=0, t_ms=10.0, key="a", is_down=False)]
    presses, anomalies, _still_held = find_key_press_pairs(events)
    assert presses == []
    assert len(anomalies) == 1
    assert "no matching key-down" in anomalies[0]


def test_key_still_held_at_window_end_is_reported():
    events = [KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True)]
    presses, anomalies, _still_held = find_key_press_pairs(events)
    assert presses == []
    assert any("still held" in a for a in anomalies)


def test_negative_dwell_is_reported_and_not_clamped_to_zero():
    # Clamping would satisfy Build Spec §06's ">= 0" bound while hiding the
    # clock or ordering fault that produced it.
    events = [
        KeyEvent(seq=0, t_ms=500.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=100.0, key="a", is_down=False),
    ]
    presses, anomalies, _still_held = find_key_press_pairs(events)
    assert presses == []
    assert any("negative dwell" in a for a in anomalies)
    assert compute_keyboard_latency_ms(events) == 0.0


def test_dwell_is_measured_from_the_first_key_down_not_the_second():
    # If a caller passes unfiltered input, a key can go down twice before its
    # up. Dwell must be measured from the FIRST down — the physical press
    # start — or a held key's latency is understated.
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=10.0, key="a", is_down=True),
        KeyEvent(seq=2, t_ms=20.0, key="a", is_down=False),
    ]
    presses, anomalies, _still_held = find_key_press_pairs(events)
    assert len(presses) == 1
    assert presses[0].dwell_ms == 20.0  # not 10.0
    assert any("while already down" in a for a in anomalies)


# --- MODIFIER_KEYS, as decided by the user on 2026-08-29 --------------------
# Build Spec §07 references the set but never defines it. The decision was to
# exclude everything that produces no character, because WPM means characters
# per minute and navigation is not typing.


def test_navigation_keys_do_not_count_as_characters():
    # The case that motivated widening the set: thirty seconds of arrowing
    # around a document used to register as thirty seconds of typing.
    for key in ("up", "down", "left", "right", "home", "end", "page_up", "page_down"):
        assert key in MODIFIER_KEYS, key


def test_function_keys_do_not_count_as_characters():
    for n in range(1, 21):
        assert f"f{n}" in MODIFIER_KEYS


def test_mode_and_editing_keys_that_emit_nothing_are_excluded():
    for key in ("tab", "esc", "insert", "menu", "num_lock", "scroll_lock",
                "pause", "print_screen"):
        assert key in MODIFIER_KEYS, key


def test_true_modifiers_are_still_excluded():
    for key in ("shift", "shift_l", "shift_r", "ctrl", "ctrl_l", "ctrl_r",
                "alt", "alt_l", "alt_r", "alt_gr", "cmd", "cmd_l", "cmd_r",
                "caps_lock"):
        assert key in MODIFIER_KEYS, key


def test_character_producing_keys_are_still_counted():
    # backspace/delete because Build Spec §06 puts them in typing_error_rate's
    # "total keystrokes" denominator; space and enter because they are
    # characters. Letters and digits obviously.
    for key in ("backspace", "delete", "space", "enter", "a", "z", "0", "9", ".", ","):
        assert key not in MODIFIER_KEYS, key


def test_navigation_burst_now_yields_zero_wpm():
    # 40 arrow presses over 60 seconds: no characters, so 0 WPM. Under the
    # narrow set this was 40/5 = 8 words = 8 WPM of phantom typing.
    events = []
    for n in range(40):
        events.extend(press(n * 2, n * 100.0, "right"))
    assert count_character_keydowns(exclude_auto_repeat(events)) == 0


def test_arrowing_between_words_does_not_inflate_a_real_measurement():
    # 20 real characters plus 20 arrow presses in 60s. Only the characters
    # count: 20/5 = 4 words in 1 minute = 4 WPM, by hand.
    import math

    from agent.src.features.wpm import compute_wpm_from_events

    events = []
    seq = 0
    for n in range(20):
        events.extend(press(seq, n * 100.0, "a"))
        seq += 2
    for n in range(20):
        events.extend(press(seq, 2000.0 + n * 100.0, "left"))
        seq += 2
    assert math.isclose(compute_wpm_from_events(events, 60.0), 4.0)


# --- Carrying a held key across the window boundary (2026-09-05) ------------
#
# Found by the Phase 1 live gate, not by reading: one physical Shift press
# split across an epoch boundary set sensor_integrity_flag on BOTH epochs
# (seq 651 down, seq 654 up) and contributed its dwell to neither, so
# keyboard_latency_ms quietly excluded its own upper tail. Expected values
# below are derived by hand from the change's spec, never from running it.


def test_a_press_spanning_the_boundary_is_carried_not_flagged():
    # Window one ends at 1000ms with shift pressed at 950ms and not yet
    # released. Nothing was lost or miscounted, so nothing may be reported.
    window_one = [KeyEvent(seq=651, t_ms=950.0, key="shift", is_down=True)]

    presses, anomalies, still_held = find_key_press_pairs(
        window_one, window_end_ms=1000.0, max_hold_ms=1000.0
    )

    assert presses == []
    assert anomalies == []
    assert list(still_held) == ["shift"]
    assert still_held["shift"].seq == 651


def test_the_carried_press_completes_in_the_next_window_with_its_true_dwell():
    # Window two receives that down and sees the key-up at 1120ms. The press
    # is attributed to the window where it completed, and its dwell spans the
    # boundary: 1120 - 950 = 170ms, by hand.
    carried = {"shift": KeyEvent(seq=651, t_ms=950.0, key="shift", is_down=True)}
    window_two = [KeyEvent(seq=654, t_ms=1120.0, key="shift", is_down=False)]

    presses, anomalies, still_held = find_key_press_pairs(
        window_two, carried_downs=carried, window_end_ms=2000.0, max_hold_ms=1000.0
    )

    assert anomalies == []
    assert still_held == {}
    assert len(presses) == 1
    assert presses[0].dwell_ms == 170.0


def test_without_carrying_the_same_press_reports_in_both_windows():
    # The behaviour being replaced, kept as the contrast case on identical
    # data. This is what produced 4 flagged rows in 10 minutes of typing.
    window_one = [KeyEvent(seq=651, t_ms=950.0, key="shift", is_down=True)]
    window_two = [KeyEvent(seq=654, t_ms=1120.0, key="shift", is_down=False)]

    presses_one, anomalies_one, _ = find_key_press_pairs(window_one)
    presses_two, anomalies_two, _ = find_key_press_pairs(window_two)

    assert presses_one == [] and presses_two == []  # the dwell is lost to both
    assert any("still held" in a for a in anomalies_one)
    assert any("no matching key-down" in a for a in anomalies_two)


def test_a_key_up_the_previous_window_never_carried_is_still_reported():
    # The ctrl_l case from the same gate run. Carrying must not silence an
    # unmatched key-up for a key the previous window did not hand over — that
    # one is a genuinely missing key-down, which is what the flag is for.
    carried = {"shift": KeyEvent(seq=1, t_ms=0.0, key="shift", is_down=True)}
    events = [KeyEvent(seq=538, t_ms=100.0, key="ctrl_l", is_down=False)]

    presses, anomalies, _still_held = find_key_press_pairs(
        events, carried_downs=carried, window_end_ms=1000.0, max_hold_ms=1000.0
    )

    assert presses == []
    assert any("no matching key-down" in a and "ctrl_l" in a for a in anomalies)


def test_a_key_held_longer_than_one_window_is_dropped_and_reported():
    # A genuinely lost key-up. Carried indefinitely, its down would close
    # against some later press of the same key and yield a dwell of tens of
    # seconds — which shared/feature_spec.yaml bounds as `max: null`, so it
    # would be written as an ordinary row rather than quarantined. Past one
    # window's length the down is dropped and the fault named instead.
    carried = {"a": KeyEvent(seq=1, t_ms=0.0, key="a", is_down=True)}

    presses, anomalies, still_held = find_key_press_pairs(
        [], carried_downs=carried, window_end_ms=1500.0, max_hold_ms=1000.0
    )

    assert presses == []
    assert still_held == {}  # not carried forward a second time
    assert any("key-up presumed lost" in a for a in anomalies)


def test_carrying_without_a_bound_is_refused():
    # The bound is the only thing standing between a lost key-up and an
    # unbounded dwell, so it cannot be independently optional.
    with pytest.raises(ValueError):
        find_key_press_pairs([], window_end_ms=1000.0)


# --- Ctrl+letter name normalisation (Build Spec §07 note, 2026-09-05) -------


def test_a_control_character_normalises_to_its_letter_and_is_marked_a_chord():
    # 'V' is 0x56; Ctrl+V is 0x56 - 0x40 = 0x16. Worked out from the ASCII
    # table, not from running the function.
    assert normalize_key_name("") == ("v", True)
    assert normalize_key_name("") == ("a", True)
    assert normalize_key_name("") == ("c", True)
    assert normalize_key_name("") == ("z", True)


def test_an_ordinary_key_name_is_untouched_and_is_not_a_chord():
    assert normalize_key_name("v") == ("v", False)
    assert normalize_key_name("a") == ("a", False)
    assert normalize_key_name("backspace") == ("backspace", False)
    assert normalize_key_name("ctrl_l") == ("ctrl_l", False)


def test_every_ctrl_letter_including_c_and_v_is_a_chord():
    # The whole A-Z range, swept. Ctrl+C and Ctrl+V are asserted by name on
    # purpose: Phase 0's R5 stopped USING them on 2026-09-07 because a Windows
    # CONSOLE cancels a read on Ctrl+C and pastes on Ctrl+V. That is a property
    # of the gate's terminal harness, not of GuardianX. The deployed agent must
    # keep treating both as ordinary Ctrl+letter chords -- they are among the
    # commonest commands a participant issues -- so the guarantee is pinned
    # here, on the PRODUCTION path, where no edit to a gate tool can reach it.
    #
    # Hand-derived from ASCII: Ctrl+<letter> is <uppercase letter> - 0x40.
    for code in range(0x01, 0x1B):
        letter = chr(code + 0x40).lower()
        assert normalize_key_name(chr(code)) == (letter, True), (
            f"Ctrl+{letter.upper()} (0x{code:02x}) must normalise to a chord"
        )

    assert normalize_key_name("\x03") == ("c", True), "Ctrl+C must stay a chord"
    assert normalize_key_name("\x16") == ("v", True), "Ctrl+V must stay a chord"


def test_the_range_stops_at_the_letters():
    # 0x01-0x1A is exactly A-Z. 0x1B is Ctrl+[ and is not a letter chord;
    # 0x20 is space. Neither may be rewritten into a letter.
    assert normalize_key_name("") == ("", False)
    assert normalize_key_name(" ") == (" ", False)


def test_a_chord_is_a_keystroke_but_not_a_character():
    # §06's note: excluded from typing_wpm's numerator, still counted
    # everywhere a KEYSTROKE is counted — §07's reconciliation included.
    events = [
        KeyEvent(seq=0, t_ms=0.0, key="v", is_down=True, is_chord=True),
        KeyEvent(seq=1, t_ms=10.0, key="a", is_down=True),
    ]
    assert count_character_keydowns(events) == 1   # only the real 'a'
    assert count_keydowns(events) == 2             # both are keystrokes


# --- the carry bound must bound the dwell that is WRITTEN --------------------
#
# Build Spec §07, dated note 2026-09-06. The 2026-09-05 carry note bounds a
# carried key-down at one configured epoch length, but the bound was applied
# only when deciding whether to carry a down FORWARD past a boundary — never
# when a carried down finally closed against its key-up. These tests were
# written from that note and proven to fail against the pre-fix implementation
# before the fix was written.


def test_a_carried_press_closing_past_the_bound_emits_no_keypress():
    # A down carried at exactly the bound, closing one full window later: the
    # completed dwell is 2x the bound. §07 says a press may survive at most one
    # boundary, so this key-up is presumed lost.
    bound_ms = 60000.0
    carried = {"a": KeyEvent(seq=1, t_ms=0.0, key="a", is_down=True)}
    up = KeyEvent(seq=2, t_ms=119999.0, key="a", is_down=False)

    presses, anomalies, still_held = find_key_press_pairs(
        [up], carried_downs=carried, window_end_ms=120000.0, max_hold_ms=bound_ms
    )

    # No fabricated dwell. keyboard_latency_ms is nullable precisely so that a
    # value the agent cannot honestly supply becomes NULL, not a number.
    assert presses == []
    assert still_held == {}
    assert len(anomalies) == 1
    assert "press exceeded maximum hold duration" in anomalies[0]
    # Phase 5 D-1: the anomaly identifies the press by its sequence numbers; the character itself is
    # never written into a stored reason (test_phase5_privacy.py).
    assert "(seq 1 -> 2)" in anomalies[0] and "'a'" not in anomalies[0]
    # The key-up was received, so the anomaly must NOT claim it was lost --
    # the message prints its own sequence number and would contradict itself.
    assert "presumed lost" not in anomalies[0]


def test_a_carried_press_closing_within_the_bound_is_kept_with_its_true_dwell():
    # The sibling case, so the fix cannot pass by rejecting every carry. A
    # press that spans one boundary and completes inside the bound is exactly
    # what the 2026-09-05 carry note exists to preserve.
    bound_ms = 60000.0
    carried = {"a": KeyEvent(seq=1, t_ms=59000.0, key="a", is_down=True)}
    up = KeyEvent(seq=2, t_ms=59250.0, key="a", is_down=False)

    presses, anomalies, still_held = find_key_press_pairs(
        [up], carried_downs=carried, window_end_ms=120000.0, max_hold_ms=bound_ms
    )

    assert anomalies == []
    assert still_held == {}
    assert len(presses) == 1
    # Hand-derived: 59250.0 - 59000.0 = 250.0ms.
    assert presses[0].dwell_ms == 250.0


def test_the_dwell_bound_is_inclusive_at_exactly_one_epoch_length():
    # The boundary itself, derived by hand rather than by running the function:
    # "bounded by one configured epoch length" makes a dwell of exactly the
    # bound legal and one millisecond more illegal.
    bound_ms = 60000.0
    carried = {"a": KeyEvent(seq=1, t_ms=0.0, key="a", is_down=True)}

    exact = find_key_press_pairs(
        [KeyEvent(seq=2, t_ms=60000.0, key="a", is_down=False)],
        carried_downs=carried, window_end_ms=60000.0, max_hold_ms=bound_ms,
    )
    assert exact[1] == []
    assert exact[0][0].dwell_ms == 60000.0

    over = find_key_press_pairs(
        [KeyEvent(seq=2, t_ms=60001.0, key="a", is_down=False)],
        carried_downs=carried, window_end_ms=60001.0, max_hold_ms=bound_ms,
    )
    assert over[0] == []
    assert "press exceeded maximum hold duration" in over[1][0]


def test_compute_keyboard_latency_ms_excludes_modifier_holds_like_the_agent_does():
    # The Phase 0 gate reaches keyboard_latency_ms through this function while
    # build_epoch() reaches it through mean_dwell_of(typing_presses_only(...)).
    # Until 2026-09-07 only the second filtered, so the GATE validated a
    # different formula from the one the agent ships. No fixture could expose
    # it -- both gate routines hold an ordinary character key -- but two
    # independently maintained copies of one formula is how they drift, and
    # this project bans that everywhere else. Found by the §0.6 reviewer.
    #
    # Hand-derived: a 4000ms Ctrl hold is not typing, so there is no typing
    # dwell to report and the mean is over an empty list.
    ctrl_hold = [
        KeyEvent(seq=0, t_ms=0.0, key="ctrl_l", is_down=True),
        KeyEvent(seq=1, t_ms=4000.0, key="ctrl_l", is_down=False),
    ]
    assert compute_keyboard_latency_ms(ctrl_hold) == 0.0

    # The control: an ordinary character key of the same shape still reports.
    char_hold = [
        KeyEvent(seq=0, t_ms=0.0, key="a", is_down=True),
        KeyEvent(seq=1, t_ms=250.0, key="a", is_down=False),
    ]
    assert compute_keyboard_latency_ms(char_hold) == 250.0
