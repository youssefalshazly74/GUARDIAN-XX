"""Measurement integrity — catching dropped or undercounted events (§07).

This module exists because of one specific failure: a hook that silently
misses events produces a feature value that looks completely valid — a low but
plausible number — with nothing anywhere flagging that it is wrong. Build Spec
§07 puts it bluntly: that is worse than a crash, because a crash gets noticed.
The concrete case it names is 10 double-clicks performed and 1 recorded, which
enters the training set as "this participant barely double-clicks".

Three checks, all run before an epoch row is written:

  1. Sequence integrity — every raw event carries a monotonic sequence number
     assigned at enqueue time. A gap means events were dropped between the OS
     and the buffer.
  2. Click reconciliation — 2*doubles + singles must equal the raw click
     count, exactly.
  3. Keystroke reconciliation — the key-downs the hook counted must equal the
     key-downs that reached feature computation. BOTH counts include
     auto-repeats; the repeats the filter then removes are accounted for by
     check_auto_repeat_accounting(). Together those two checks are Build Spec
     §07 step 3's comparison — see its dated note of 2026-09-14.

A failure of any of them sets sensor_integrity_flag = true on the epoch row
instead of shipping a number that might be wrong. Nothing here silently
corrects a value: the point is to record the fact, not to paper over it.
"""

from dataclasses import dataclass, field


# The outcome of the integrity checks for one epoch. `flag` is the value that
# goes into raw_epochs.sensor_integrity_flag; `reasons` explains why it is set
# and is empty when it is False.
@dataclass
class EpochIntegrity:
    flag: bool = False
    reasons: list = field(default_factory=list)

    # Records one integrity failure. Takes a human-readable reason; returns
    # nothing. Setting the flag and recording the reason always happen
    # together, so there is no way to raise the flag without saying why.
    def fail(self, reason):
        self.flag = True
        self.reasons.append(reason)


# Checks a list of event sequence numbers for gaps, duplicates and reordering.
# Takes `seqs` (the sequence numbers of this epoch's raw events, in capture
# order) and optionally `expected_first` (the sequence number this epoch
# should begin at, i.e. one past the previous epoch's last); returns a list of
# anomaly strings, empty when the sequence is clean.
#
# An empty epoch is clean, not suspicious: a participant who did not touch the
# keyboard or mouse for 60 seconds legitimately produces no events.
def check_sequence_integrity(seqs, expected_first=None):
    anomalies = []
    if not seqs:
        return anomalies

    if expected_first is not None and seqs[0] > expected_first:
        missing = seqs[0] - expected_first
        anomalies.append(
            f"epoch starts at seq {seqs[0]}, expected {expected_first} "
            f"({missing} event(s) unaccounted for at the boundary)"
        )
    elif expected_first is not None and seqs[0] < expected_first:
        # The other direction is not a dropped event — it is an epoch
        # replaying sequence numbers a previous epoch already consumed, which
        # would double-count them. Saying "-2 event(s) unaccounted for" would
        # have described this as data loss, which it is not.
        overlap = expected_first - seqs[0]
        anomalies.append(
            f"epoch starts at seq {seqs[0]}, before the expected {expected_first} "
            f"({overlap} event(s) overlap the previous epoch)"
        )

    for i in range(1, len(seqs)):
        previous, current = seqs[i - 1], seqs[i]
        if current == previous:
            anomalies.append(f"duplicate sequence number {current} at index {i}")
        elif current < previous:
            anomalies.append(f"sequence went backwards: {previous} -> {current} at index {i}")
        elif current > previous + 1:
            missing = current - previous - 1
            anomalies.append(f"sequence gap: {previous} -> {current} ({missing} event(s) dropped)")

    return anomalies


# Checks Build Spec §07's click reconciliation identity.
# Takes the raw click event count and the classifier's singles/doubles output;
# returns a list of anomaly strings, empty when it reconciles.
#
# The identity is 2*doubles + singles == raw_click_count, and it is EXACT —
# not a tolerance. 10 rapid double-clicks is 20 raw events in and must produce
# singles=0, doubles=10 out; if it produces one double, 2*1 + 0 = 2 != 20 and
# the epoch is flagged rather than shipped.
def check_click_reconciliation(raw_click_count, singles, doubles):
    reconciled = 2 * doubles + singles
    if reconciled == raw_click_count:
        return []
    return [
        f"click reconciliation failed: 2*{doubles} + {singles} = {reconciled}, "
        f"but {raw_click_count} raw click event(s) were captured"
    ]


# Checks the loss half of Build Spec §07 step 3's keystroke reconciliation.
# Takes the key-down count the hook counted for the epoch and the key-down
# count of the drained events the features were computed from; returns a list
# of anomaly strings, empty when they match.
#
# BOTH counts include auto-repeats (§07 dated note, 2026-09-14). Every caller
# passes raw counts: epoch.py passes hook_counts["key_downs"] against
# count_keydowns() of the unfiltered events, and each Phase 0 keyboard routine
# does the same. The message used to call the first figure "non-auto-repeat",
# which was false whenever a key was held; it is the string a tester reads
# while deciding whether their sensor is broken. The auto-repeat half is
# check_auto_repeat_accounting(), below.
#
# These can diverge without any error being raised — a filter applied twice, a
# list sliced somewhere, an auto-repeat rule that dropped a real press — and
# the result is a WPM that is simply too low, which looks like a slow typist.
def check_keystroke_reconciliation(captured_keydown_count, computed_from_count):
    if captured_keydown_count == computed_from_count:
        return []
    return [
        f"keystroke reconciliation failed: {captured_keydown_count} key-down(s) "
        f"counted at the hook (auto-repeats included), but features were computed "
        f"from {computed_from_count}"
    ]


# Checks that the auto-repeat filter accounted for everything it removed.
# Takes the raw key-down count, the number the filter reported removing, and
# the post-filter key-down count; returns a list of anomaly strings.
#
# The invariant is raw - removed == filtered. It catches a filter that dropped
# an event without counting it, one applied twice, or a loop that exited early
# — all of which show up as a WPM that is simply too low, which reads as a slow
# typist rather than a fault.
def check_auto_repeat_accounting(raw_keydowns, removed, filtered_keydowns):
    if raw_keydowns - removed == filtered_keydowns:
        return []
    return [
        f"auto-repeat accounting failed: {raw_keydowns} raw key-down(s) minus "
        f"{removed} removed = {raw_keydowns - removed}, but {filtered_keydowns} "
        f"survived the filter"
    ]


# Runs every integrity check for one epoch and returns the combined result.
# Takes the epoch's event sequence numbers, the raw click count, the
# classifier's singles/doubles, the captured and computed keystroke counts,
# an optional expected first sequence number, and an optional list of
# already-collected anomalies from the feature functions themselves
# (out-of-order clicks, negative key dwell, off-screen heatmap points).
# Returns an EpochIntegrity.
#
# This is the single place that decides sensor_integrity_flag, so an epoch
# cannot be written with the flag left False because one caller forgot a check.
def evaluate_epoch_integrity(
    seqs,
    raw_click_count,
    singles,
    doubles,
    captured_keydown_count,
    computed_from_count,
    expected_first_seq=None,
    feature_anomalies=None,
):
    result = EpochIntegrity()

    for reason in check_sequence_integrity(seqs, expected_first_seq):
        result.fail(reason)
    for reason in check_click_reconciliation(raw_click_count, singles, doubles):
        result.fail(reason)
    for reason in check_keystroke_reconciliation(captured_keydown_count, computed_from_count):
        result.fail(reason)
    for reason in feature_anomalies or []:
        result.fail(reason)

    return result
