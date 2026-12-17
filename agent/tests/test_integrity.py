"""Tests for the §07 measurement-integrity checks.

These matter more than they look. Every other test in this directory proves a
formula is right; these prove the system notices when the events feeding a
correct formula were incomplete. Build Spec §07 is explicit that an
undercounted feature "looks completely valid — a low but plausible number",
which is why the flag has to fire rather than the number being trusted.
"""

from agent.src.features.click_classify import ClickEvent, classify_clicks
from agent.src.features.keystrokes import count_keydowns, exclude_auto_repeat
from agent.src.features.integrity import (
    EpochIntegrity,
    check_click_reconciliation,
    check_keystroke_reconciliation,
    check_sequence_integrity,
    evaluate_epoch_integrity,
)

from .test_keystrokes import held_key, press

DOUBLE_CLICK_MS = 500


# --- sequence integrity ----------------------------------------------------


def test_contiguous_sequence_is_clean():
    assert check_sequence_integrity([10, 11, 12, 13]) == []


def test_empty_epoch_is_clean_not_suspicious():
    # A participant who touched nothing for 60 seconds is normal.
    assert check_sequence_integrity([]) == []


def test_single_event_epoch_is_clean():
    assert check_sequence_integrity([7]) == []


def test_gap_is_detected_with_the_number_of_missing_events():
    anomalies = check_sequence_integrity([10, 11, 15, 16])
    assert len(anomalies) == 1
    assert "3 event(s) dropped" in anomalies[0]


def test_multiple_gaps_are_all_reported():
    anomalies = check_sequence_integrity([1, 3, 5])
    assert len(anomalies) == 2


def test_duplicate_sequence_number_is_detected():
    anomalies = check_sequence_integrity([4, 5, 5, 6])
    assert len(anomalies) == 1
    assert "duplicate" in anomalies[0]


def test_backwards_sequence_is_detected():
    anomalies = check_sequence_integrity([4, 5, 3, 6])
    assert any("backwards" in a for a in anomalies)


def test_boundary_with_previous_epoch_is_checked():
    # The previous epoch ended at seq 99, so this one must start at 100.
    assert check_sequence_integrity([100, 101], expected_first=100) == []
    anomalies = check_sequence_integrity([104, 105], expected_first=100)
    assert len(anomalies) == 1
    assert "unaccounted for at the boundary" in anomalies[0]


def test_empty_epoch_does_not_trip_the_boundary_check():
    # No events means nothing to compare, not a missing boundary.
    assert check_sequence_integrity([], expected_first=100) == []


# --- click reconciliation --------------------------------------------------


def test_click_reconciliation_passes_when_exact():
    assert check_click_reconciliation(20, 0, 10) == []
    assert check_click_reconciliation(3, 1, 1) == []
    assert check_click_reconciliation(0, 0, 0) == []


def test_click_reconciliation_fails_on_the_spec_scenario():
    # 20 raw events in, 1 double out.
    anomalies = check_click_reconciliation(20, 0, 1)
    assert len(anomalies) == 1
    assert "20 raw click event(s)" in anomalies[0]


def test_click_reconciliation_is_exact_not_a_tolerance():
    # Off by one is still a failure — there is no "close enough" here.
    assert check_click_reconciliation(21, 0, 10) != []
    assert check_click_reconciliation(19, 0, 10) != []


# --- keystroke reconciliation ----------------------------------------------


def test_keystroke_reconciliation_passes_when_equal():
    assert check_keystroke_reconciliation(120, 120) == []
    assert check_keystroke_reconciliation(0, 0) == []


def test_keystroke_reconciliation_fails_when_features_saw_fewer():
    anomalies = check_keystroke_reconciliation(120, 118)
    assert len(anomalies) == 1
    assert "118" in anomalies[0]


# --- combined epoch evaluation ---------------------------------------------


# Builds a fully clean set of arguments for evaluate_epoch_integrity().
# Takes optional overrides; returns a kwargs dict.
def clean_epoch(**overrides):
    args = {
        "seqs": [0, 1, 2, 3],
        "raw_click_count": 2,
        "singles": 0,
        "doubles": 1,
        "captured_keydown_count": 5,
        "computed_from_count": 5,
    }
    args.update(overrides)
    return args


def test_clean_epoch_leaves_the_flag_false():
    result = evaluate_epoch_integrity(**clean_epoch())
    assert result.flag is False
    assert result.reasons == []


def test_sequence_gap_alone_sets_the_flag():
    result = evaluate_epoch_integrity(**clean_epoch(seqs=[0, 1, 9]))
    assert result.flag is True
    assert any("dropped" in r for r in result.reasons)


def test_click_mismatch_alone_sets_the_flag():
    result = evaluate_epoch_integrity(**clean_epoch(raw_click_count=20, singles=0, doubles=1))
    assert result.flag is True


def test_keystroke_mismatch_alone_sets_the_flag():
    result = evaluate_epoch_integrity(**clean_epoch(computed_from_count=3))
    assert result.flag is True


def test_feature_anomalies_are_carried_through():
    result = evaluate_epoch_integrity(
        **clean_epoch(feature_anomalies=["negative dwell -400.0ms for 'a' (seq 2 -> 3)"])
    )
    assert result.flag is True
    assert any("negative dwell" in r for r in result.reasons)


def test_every_failure_is_reported_not_just_the_first():
    result = evaluate_epoch_integrity(
        **clean_epoch(seqs=[0, 1, 9], raw_click_count=20, computed_from_count=3)
    )
    assert result.flag is True
    assert len(result.reasons) == 3


def test_flag_and_reason_cannot_diverge():
    # There is no way to raise the flag without recording why.
    result = EpochIntegrity()
    assert result.flag is False and result.reasons == []
    result.fail("something went wrong")
    assert result.flag is True and len(result.reasons) == 1


def test_epoch_starting_before_expected_is_reported_as_overlap_not_loss():
    # The message used to read "-2 event(s) unaccounted for", describing an
    # overlap as if it were data loss. Opposite faults deserve opposite words.
    anomalies = check_sequence_integrity([98, 99], expected_first=100)
    assert len(anomalies) == 1
    assert "overlap" in anomalies[0]
    assert "-" not in anomalies[0].split("(")[1]


# --- Build Spec §09, Phase 0 row: the three stress fixtures must each run
# --- through the integrity evaluation with sensor_integrity_flag staying
# --- false. These build real event streams and put them through the real
# --- classifiers, then feed the classifier OUTPUT into the reconciliation.
# --- An earlier version of these tests passed hand-typed literals, which meant
# --- they would have passed even if classify_clicks() were completely broken.


def test_stress_fixture_ten_double_clicks_end_to_end():
    # 10 double-clicks fired in under 2 seconds: 20 raw events in, and §07
    # requires singles=0, doubles=10 out.
    clicks = []
    for pair in range(10):
        base_t = pair * 190.0
        clicks.append(ClickEvent(seq=pair * 2, t_ms=base_t, x_px=100, y_px=100, button="left"))
        clicks.append(
            ClickEvent(seq=pair * 2 + 1, t_ms=base_t + 50.0, x_px=100, y_px=100, button="left")
        )

    singles, doubles = classify_clicks(clicks, DOUBLE_CLICK_MS)
    assert (singles, doubles) == (0, 10)  # the classifier really ran

    result = evaluate_epoch_integrity(
        seqs=[c.seq for c in clicks],
        # 20, hand-derived (10 pairs x 2 raw events), NOT len(clicks). Production
        # passes hook_counts["clicks"] -- a counter incremented in the hook,
        # independent of the list being classified. Deriving it from that same
        # list made `2*doubles + singles == raw` an identity of the classifier's
        # own loop, so this assertion could not fail. (Phase 0 review, [OPEN]
        # carried five passes; fixed 2026-09-06.)
        raw_click_count=20,
        singles=singles,
        doubles=doubles,
        captured_keydown_count=0,
        computed_from_count=0,
    )
    assert result.flag is False, result.reasons


def test_stress_fixture_sixty_char_burst_end_to_end():
    # 60 characters typed at speed, no auto-repeat involved.
    events = []
    for n in range(60):
        events.extend(press(n * 2, n * 40.0, "a", dwell_ms=25.0))

    filtered = exclude_auto_repeat(events)
    captured = count_keydowns(filtered)
    assert captured == 60  # the filter really ran and dropped nothing

    result = evaluate_epoch_integrity(
        seqs=[e.seq for e in events],
        raw_click_count=0,
        singles=0,
        doubles=0,
        # 60 hand-derived on one side, the computed count on the other. Both
        # sides were `count_keydowns(filtered)` -- the same expression twice.
        # Production compares hook_counts["key_downs"] against
        # count_keydowns(key_events), and BOTH are pre-auto-repeat-filter
        # counts; auto-repeat is reconciled separately by
        # check_auto_repeat_accounting. This now matches that wiring.
        captured_keydown_count=60,
        computed_from_count=count_keydowns(events),
    )
    assert result.flag is False, result.reasons


def test_stress_fixture_held_key_end_to_end():
    # One key held 3 seconds: 91 raw key-downs collapsing to one physical press.
    events = held_key("a", hold_s=3.0)
    assert count_keydowns(events) == 91  # the fixture is the real shape

    filtered = exclude_auto_repeat(events)
    assert count_keydowns(filtered) == 1  # the filter really ran

    result = evaluate_epoch_integrity(
        seqs=[e.seq for e in events],
        raw_click_count=0,
        singles=0,
        doubles=0,
        # 91, not 1. Both sides used to be count_keydowns(filtered) -- the same
        # expression twice AND the wrong quantity: this check reconciles the
        # hook's RAW key-down count against the raw count the features were
        # built from (epoch.py passes count_keydowns(key_events), the
        # PRE-filter list). Collapsing 91 auto-repeats to 1 is checked by
        # check_auto_repeat_accounting, not here. As written the assertion
        # compared 1 to 1 and could not fail.
        captured_keydown_count=91,
        computed_from_count=count_keydowns(events),
    )
    assert result.flag is False, result.reasons


def test_dropped_double_clicks_in_the_stress_fixture_sets_the_flag():
    # The scenario §07 names: 10 double-clicks performed, 1 recorded. Built by
    # dropping 18 of the 20 raw events before classification, so the classifier
    # genuinely produces the wrong answer rather than being told to.
    clicks = [
        ClickEvent(seq=0, t_ms=0.0, x_px=100, y_px=100, button="left"),
        ClickEvent(seq=1, t_ms=50.0, x_px=100, y_px=100, button="left"),
    ]
    singles, doubles = classify_clicks(clicks, DOUBLE_CLICK_MS)
    assert (singles, doubles) == (0, 1)

    # The hook counted 20 raw clicks; only 2 survived to the classifier.
    result = evaluate_epoch_integrity(
        seqs=[c.seq for c in clicks],
        raw_click_count=20,
        singles=singles,
        doubles=doubles,
        captured_keydown_count=0,
        computed_from_count=0,
    )
    assert result.flag is True
    assert any("reconciliation failed" in r for r in result.reasons)


# --- auto-repeat accounting (Build Spec §07 keystroke reconciliation) -------


def test_auto_repeat_accounting_passes_when_it_balances():
    from agent.src.features.integrity import check_auto_repeat_accounting

    # 91 raw key-downs, 90 removed as repeats, 1 survivor.
    assert check_auto_repeat_accounting(91, 90, 1) == []
    assert check_auto_repeat_accounting(0, 0, 0) == []


def test_auto_repeat_accounting_catches_an_unaccounted_drop():
    from agent.src.features.integrity import check_auto_repeat_accounting

    # The filter removed one more than it admitted to — a keystroke vanished
    # without being counted as a repeat, which shows up downstream as a low WPM
    # and reads as a slow typist rather than a fault.
    anomalies = check_auto_repeat_accounting(91, 90, 0)
    assert len(anomalies) == 1
    assert "auto-repeat accounting failed" in anomalies[0]


def test_auto_repeat_accounting_catches_a_double_applied_filter():
    from agent.src.features.integrity import check_auto_repeat_accounting

    assert check_auto_repeat_accounting(20, 5, 10) != []
