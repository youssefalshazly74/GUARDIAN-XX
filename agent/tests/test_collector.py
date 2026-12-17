"""Tests for the collection session, including the forced-gap integrity test.

The Directive's Phase 1 step 8 is explicit: "Test the integrity mechanism
itself, not just assume it exists: artificially delay the queue consumer during
a scripted burst of input and confirm sensor_integrity_flag actually gets set
on the affected epoch, rather than the epoch just quietly reporting a lower
number." Its shortcut trap adds that "the code that sets it looks right" is not
the same as watching it get set under a real dropped-event condition.

These tests drive the collector with synthetic events rather than OS input, so
they are deterministic and need no human. The live version — real hooks, real
hands — is the Phase 1 gate run in agent/tools/phase1_profile.py.
"""

import tempfile
import threading
import time
from pathlib import Path

import pytest

from agent.src.collector import CollectorSession, open_store
from agent.src.hooks.event_queue import KIND_CLICK, KIND_KEY, KIND_MOVE

SCREEN_W, SCREEN_H = 2880, 1800


# Builds a collector writing to a throwaway database.
# Takes the tmp_path fixture and optional overrides; returns (session, store).
def make_session(tmp_path, epoch_length_s=1, max_queue_events=None):
    store = open_store(Path(tmp_path) / "epochs.sqlite")
    session = CollectorSession(
        store=store,
        session_id="TEST-SESSION",
        epoch_length_s=epoch_length_s,
        sample_interval_s=1,
        double_click_ms=500,
        screen_w=SCREEN_W,
        screen_h=SCREEN_H,
        max_queue_events=max_queue_events,
    )
    return session, store


# --- the forced-gap test the Phase 1 gate requires --------------------------


def test_a_stalled_consumer_sets_the_integrity_flag(tmp_path):
    # The queue is deliberately tiny, standing in for a consumer that cannot
    # keep up. The burst overflows it; the dropped events have already consumed
    # their sequence numbers, so the loss is visible rather than showing up as
    # a merely low count.
    session, store = make_session(tmp_path, max_queue_events=10)
    try:
        for i in range(60):  # 50 of these cannot fit
            session._queue.stamp_and_enqueue(
                KIND_CLICK, {"x_px": 300, "y_px": 400, "button": "left", "is_down": True}
            )
        row = session._flush_epoch(partial=True)

        assert row is not None
        assert row.sensor_integrity_flag is True
        assert any("overflow" in r for r in row.integrity_reasons), row.integrity_reasons
    finally:
        store.close()


def test_the_flagged_epoch_would_otherwise_have_reported_a_plausible_number(tmp_path):
    # The point of the flag. Without it this epoch reports 10 clicks — a
    # perfectly believable figure for a minute of work — when 60 happened.
    session, store = make_session(tmp_path, max_queue_events=10)
    try:
        for _ in range(60):
            session._queue.stamp_and_enqueue(
                KIND_CLICK, {"x_px": 300, "y_px": 400, "button": "left", "is_down": True}
            )
        row = session._flush_epoch(partial=True)
        observed_clicks = row.click_rate_single + 2 * row.click_rate_double
        assert observed_clicks == 10  # plausible, and wrong
        assert row.sensor_integrity_flag is True  # which is why it is flagged
    finally:
        store.close()


def test_a_healthy_burst_does_not_set_the_flag(tmp_path):
    # The counterpart that stops the test above from passing vacuously: the
    # same volume through a queue that can hold it must stay clean.
    session, store = make_session(tmp_path, max_queue_events=10_000)
    try:
        for _ in range(60):
            session._queue.stamp_and_enqueue(
                KIND_CLICK, {"x_px": 300, "y_px": 400, "button": "left", "is_down": True}
            )
        row = session._flush_epoch(partial=True)
        assert row.sensor_integrity_flag is False, row.integrity_reasons
    finally:
        store.close()


# --- session lifecycle ------------------------------------------------------


def test_a_new_session_is_not_collecting(tmp_path):
    # Nothing is measured until Start is pressed — Agent Briefing §4.
    session, store = make_session(tmp_path)
    try:
        assert session.is_running() is False
        assert session.epochs_written() == 0
    finally:
        store.close()


def test_start_and_stop_are_idempotent(tmp_path):
    session, store = make_session(tmp_path, epoch_length_s=30)
    try:
        session.start()
        session.start()  # must not start a second set of threads
        assert session.is_running() is True
        session.stop()
        session.stop()
        assert session.is_running() is False
        assert session.thread_errors() == []
    finally:
        store.close()


def test_stopping_flushes_the_partial_epoch(tmp_path):
    # PROJECT_CONTEXT §5: ending a session must not discard the minute already
    # collected. The epoch length is long enough that no timed flush can fire.
    session, store = make_session(tmp_path, epoch_length_s=300)
    try:
        session.start()
        for _ in range(10):
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        session.stop()
        assert session.epochs_written() == 1
        assert store.counts()["unsent"] == 1
    finally:
        store.close()


def test_an_empty_partial_flush_writes_nothing(tmp_path):
    # An empty trailing fragment is not a minute of observed behaviour, and
    # writing it would put a row of zeros into the training data.
    session, store = make_session(tmp_path, epoch_length_s=300)
    try:
        assert session._flush_epoch(partial=True) is None
        assert store.counts()["total"] == 0
    finally:
        store.close()


def test_events_before_start_are_discarded(tmp_path):
    # Anything captured before Start was pressed must not enter the first epoch.
    session, store = make_session(tmp_path, epoch_length_s=300)
    try:
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "x", "is_down": True})
        session.start()
        row = session._flush_epoch(partial=True)
        session.stop()
        # A row may still be written because the sampler thread produces
        # foreground samples the moment collection starts — that is correct.
        # What must NOT survive is the keystroke captured before Start.
        if row is not None:
            assert row.typing_wpm == 0.0
            assert row.keyboard_latency_ms is None
    finally:
        store.close()


# --- quarantine rather than crash or clamp ----------------------------------


def test_an_out_of_bounds_row_is_quarantined_not_stored(tmp_path):
    # Superhuman typing rates mean something is wrong (injected input, a paste
    # handled as keystrokes). The row must not be clamped into range, must not
    # be silently dropped, and must not kill the epoch thread.
    session, store = make_session(tmp_path, epoch_length_s=300)
    try:
        # Full press/release pairs, not bare key-downs: 200 consecutive downs
        # of one key with no releases is auto-repeat by definition and would be
        # correctly filtered to a single press, testing nothing.
        for i in range(200):
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})
        row = session._flush_epoch(partial=True)

        assert row is None  # not returned as a stored row
        assert session.epochs_rejected() == 1
        assert store.counts()["total"] == 0
        assert store.counts()["rejected"] == 1

        rejected = store.select_rejected()[0]
        assert "typing_wpm" in rejected["reasons"]
        assert rejected["row_json"], "the offending values must be kept as evidence"
    finally:
        store.close()


def test_a_thread_error_is_recorded_rather_than_killing_the_loop(tmp_path):
    # A dead epoch thread loses every later minute with no symptom, which is
    # worse than one bad iteration.
    session, store = make_session(tmp_path)
    try:
        def boom():
            raise RuntimeError("simulated failure")

        result = session._run_guarded(boom, "test")
        assert result is None
        assert len(session.thread_errors()) == 1
        assert "simulated failure" in session.thread_errors()[0]
    finally:
        store.close()


def test_epochs_run_on_the_timer(tmp_path):
    session, store = make_session(tmp_path, epoch_length_s=1)
    try:
        session.start()
        for _ in range(5):
            session._queue.stamp_and_enqueue(KIND_MOVE, {"x_px": 10, "y_px": 10})
        time.sleep(2.3)
        session.stop()
        assert session.epochs_written() >= 2, "the timer should have fired at least twice"
        assert session.thread_errors() == []
    finally:
        store.close()


def test_consecutive_epochs_abut_with_no_unaccounted_gap(tmp_path):
    # The Phase 1 review measured 14-41ms gaps between epochs, because each
    # flush recomputed epoch_start as (now - length) instead of chaining from
    # the previous epoch's end. A slice of every minute belonged to no epoch.
    session, store = make_session(tmp_path, epoch_length_s=1)
    try:
        session.start()
        for _ in range(3):
            session._queue.stamp_and_enqueue(KIND_MOVE, {"x_px": 10, "y_px": 10})
            time.sleep(1.05)
        session.stop()

        rows = store.select_unsent(limit=10)
        assert len(rows) >= 2, "need at least two epochs to check a boundary"
        for earlier, later in zip(rows, rows[1:]):
            gap_ms = later["epoch_start_ms"] - earlier["epoch_end_ms"]
            assert gap_ms == 0, f"{gap_ms:.1f}ms of unaccounted time between epochs"
    finally:
        store.close()


# --- held keys across the epoch boundary (2026-09-05) -----------------------


def test_the_collector_hands_held_keys_to_the_next_epoch(tmp_path):
    # The keystroke and epoch tests thread the carried state by hand, so every
    # one of them passes even if the collector never threads it at all — which
    # is precisely the live behaviour the Phase 1 gate measured (4 of 10 rows
    # flagged). This drives the real collector across a real boundary.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "shift", "is_down": True})
        first = session._flush_epoch(partial=True)

        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "shift", "is_down": False})
        second = session._flush_epoch(partial=True)

        assert first is not None and second is not None
        assert first.sensor_integrity_flag is False, first.integrity_reasons
        assert second.sensor_integrity_flag is False, second.integrity_reasons
        assert list(first.keys_still_held) == ["shift"]
        assert second.keys_still_held == {}
    finally:
        store.close()


def test_a_partial_flush_does_not_report_a_carried_key_as_lost(tmp_path):
    # stop() flushes a partial epoch that can be milliseconds long. Bounding
    # the carry by that window instead of the configured epoch length would
    # report every held key as a lost key-up on the way out.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "shift", "is_down": True})
        first = session._flush_epoch(partial=True)
        # An empty partial flush writes nothing, so give the near-zero-length
        # window one unrelated event to make it produce a row at all.
        session._queue.stamp_and_enqueue(KIND_MOVE, {"x_px": 10, "y_px": 10})
        second = session._flush_epoch(partial=True)  # a near-zero-length window

        assert first is not None and second is not None
        assert second.sensor_integrity_flag is False, second.integrity_reasons
        assert list(second.keys_still_held) == ["shift"]  # still carried, not dropped
    finally:
        store.close()


# --- a held key's auto-repeat train across the boundary (2026-09-05) --------
#
# Traced from the Phase 1 live gate's ctrl_l flags. exclude_auto_repeat_with_count()
# keeps its held-key set per call, so it starts EMPTY at every epoch. The first
# auto-repeat key-down after a boundary is therefore promoted to a real
# key-down, and one ordinary Ctrl hold flags a row. Driven through the real
# queue and collector, not by constructing an EpochRow.


def _hold_ctrl(session, repeats):
    for _ in range(repeats):
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "ctrl_l", "is_down": True})


def test_a_ctrl_hold_spanning_an_epoch_does_not_flag_either_epoch(tmp_path):
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "ctrl_l", "is_down": True})
        _hold_ctrl(session, repeats=3)          # OS auto-repeat, same physical press
        first = session._flush_epoch(partial=True)

        _hold_ctrl(session, repeats=3)          # the train continues past the boundary
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "ctrl_l", "is_down": False})
        second = session._flush_epoch(partial=True)

        assert first is not None and second is not None
        assert first.sensor_integrity_flag is False, first.integrity_reasons
        assert second.sensor_integrity_flag is False, second.integrity_reasons
        # One physical press, closing in the epoch where the key-up landed --
        # but it is a MODIFIER, so it contributes no typing latency. NULL, not
        # 0.0: no typing happened, so none was measured, and a false zero would
        # drag session_summary.avg_keyboard_latency_ms while NULL is excluded
        # from SQL AVG(). Build Spec §06, dated note 2026-09-07.
        assert second.keyboard_latency_ms is None
    finally:
        store.close()


def test_a_held_character_key_does_not_gain_a_keystroke_at_each_boundary(tmp_path):
    # The same defect on a character key inflates typing_wpm rather than the
    # integrity flag: every epoch boundary crossed by a held key promotes one
    # auto-repeat into a countable keystroke that the participant never typed.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        for _ in range(5):
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        session._flush_epoch(partial=True)

        for _ in range(5):
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})
        second = session._flush_epoch(partial=True)

        assert second is not None
        # One physical press was still being held; nothing new was typed in
        # this epoch, so the second epoch has no character keystrokes at all.
        assert second.typing_wpm == 0.0, second.typing_wpm
        assert second.sensor_integrity_flag is False, second.integrity_reasons
    finally:
        store.close()


# --- Ctrl+letter chords (Build Spec §06/§07 notes, 2026-09-05) --------------
#
# While Ctrl is held Windows reports the key-DOWN as the ASCII control
# character for the letter and the key-UP as the plain letter, so one physical
# press arrived under two names and could never pair. Every one of these drives
# the real queue and collector; none constructs an EpochRow.

# Ctrl+<letter> is letter - 0x40: 'A' 0x41 -> 0x01, 'V' 0x56 -> 0x16.
CHORDS = {"a": "", "c": "", "v": "", "z": ""}


def _chord(session, letter):
    # One Ctrl+<letter> press exactly as Windows reports it.
    session._queue.stamp_and_enqueue(KIND_KEY, {"key": CHORDS[letter], "is_down": True})
    session._queue.stamp_and_enqueue(KIND_KEY, {"key": letter, "is_down": False})


def _ctrl(session, down):
    session._queue.stamp_and_enqueue(KIND_KEY, {"key": "ctrl_l", "is_down": down})


@pytest.mark.parametrize("letter", ["a", "c", "v", "z"])
def test_a_ctrl_chord_neither_flags_nor_counts_as_typing(tmp_path, letter):
    # Ctrl+A, Ctrl+C, Ctrl+V, Ctrl+Z — each types nothing and loses nothing.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        _ctrl(session, True)
        _chord(session, letter)
        _ctrl(session, False)
        row = session._flush_epoch(partial=True)

        assert row is not None
        assert row.sensor_integrity_flag is False, row.integrity_reasons
        assert row.typing_wpm == 0.0, row.typing_wpm
    finally:
        store.close()


def test_repeated_ctrl_v_while_ctrl_stays_held(tmp_path):
    # Three real pastes. Before normalisation the first  never received a
    # key-up, so it stayed in the auto-repeat filter's held-key set and the
    # second and third pastes were silently discarded as repeats — real
    # keystrokes deleted, reconciling perfectly because the filter tallies its
    # own removals.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        _ctrl(session, True)
        for _ in range(3):
            _chord(session, "v")
        _ctrl(session, False)
        row = session._flush_epoch(partial=True)

        assert row.sensor_integrity_flag is False, row.integrity_reasons
        assert row.typing_wpm == 0.0
        # All three are real keystrokes -- they still count in count_keydowns(),
        # in §07's reconciliation and in typing_error_rate's denominator -- but
        # none of them is TYPING, so none contributes to keyboard_latency_ms.
        # A Ctrl hold and its Ctrl+V commands are not keystroke latency.
        # Build Spec §06, dated note 2026-09-07.
        assert row.keyboard_latency_ms is None
    finally:
        store.close()


def test_ctrl_chords_spanning_an_epoch_boundary(tmp_path):
    # The operator's actual interaction: Ctrl down, Ctrl+A, boundary, Ctrl+V,
    # Ctrl up — one continuous Ctrl hold across two epochs.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        _ctrl(session, True)
        _chord(session, "a")
        first = session._flush_epoch(partial=True)
        _chord(session, "v")
        _ctrl(session, False)
        second = session._flush_epoch(partial=True)

        assert first is not None and second is not None
        assert first.sensor_integrity_flag is False, first.integrity_reasons
        assert second.sensor_integrity_flag is False, second.integrity_reasons
        assert first.typing_wpm == 0.0 and second.typing_wpm == 0.0
    finally:
        store.close()


def test_typing_v_without_ctrl_still_counts_as_a_character(tmp_path):
    # The exclusion is about the chord, not about the letter. A participant
    # typing "vvvvv" is typing, and must still register as typing.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        for _ in range(5):
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "v", "is_down": True})
            session._queue.stamp_and_enqueue(KIND_KEY, {"key": "v", "is_down": False})
        row = session._flush_epoch(partial=True)

        assert row.sensor_integrity_flag is False, row.integrity_reasons
        assert row.typing_wpm > 0.0, "real typing must still count"
        assert row.keyboard_latency_ms is not None
    finally:
        store.close()


def test_a_genuinely_lost_key_down_still_flags_after_normalisation(tmp_path):
    # The point of the change was to stop calling a naming mismatch event
    # loss — NOT to stop detecting event loss. This key-up has no key-down
    # under any name, which is exactly what §07 exists to catch.
    session, store = make_session(tmp_path, epoch_length_s=60)
    try:
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "v", "is_down": False})
        row = session._flush_epoch(partial=True)

        assert row.sensor_integrity_flag is True
        assert any("no matching key-down" in r for r in row.integrity_reasons),             row.integrity_reasons
    finally:
        store.close()


# --- carried key-down state must not survive a pause ------------------------
#
# Build Spec §07, dated note 2026-09-06. The tray's Stop/Start is the
# participant-facing Pause, and it calls stop()/start() on the SAME session.
# start() reset _next_epoch_start_ms but never _carried_key_downs, while
# perf_counter() keeps running across the pause — so a key held at Stop and
# released after Start wrote a dwell spanning the entire pause onto an
# unflagged row. feature_spec gives keyboard_latency_ms `max: null`, so bounds
# quarantine could not catch it either.
#
# These drive the REAL collector through the REAL queue. No epoch state is
# constructed by hand, because the previous round of carry fixes was very
# nearly shipped inert: every keystroke and epoch test threaded the carried
# state manually, so the production wiring could have been broken with a green
# suite. The wait is a real sleep against the real clock rather than a patched
# perf_counter, so the test exercises the same time source the agent uses.


class _StubHook:
    # Stands in for KeyboardHook/MouseHook so start() exercises the real
    # collector lifecycle without installing a real OS hook.
    #
    # This is not laziness. session.start() installs a GLOBAL pynput listener,
    # so a test that calls it captures whatever is typed on the machine while
    # it runs -- observed here as a stray "key-up for 'g' with no matching
    # key-down" in an epoch that only ever sent 'a', which made the assertion
    # on the dwell VALUE non-deterministic. The unit under test is the
    # collector's carried-state lifecycle, not pynput's ability to hook
    # Windows; the real hooks are exercised by the live gate, which is where
    # real input belongs.
    def __init__(self):
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    def re_register(self):
        return 0.0


def isolate_from_real_input(session):
    # Takes a session; returns it with both OS hooks replaced by stubs.
    session._keyboard = _StubHook()
    session._mouse = _StubHook()
    return session


def press_key_down(session, key="a"):
    session._queue.stamp_and_enqueue(KIND_KEY, {"key": key, "is_down": True})


def release_key(session, key="a"):
    session._queue.stamp_and_enqueue(KIND_KEY, {"key": key, "is_down": False})


def test_a_key_held_across_a_pause_does_not_write_a_dwell_spanning_the_pause(tmp_path):
    # epoch_length_s=1 makes max_hold_ms 1000ms, so a 2.5s pause is
    # unambiguously past the bound without making the suite slow.
    session, store = make_session(tmp_path, epoch_length_s=1)
    isolate_from_real_input(session)
    try:
        session.start()
        press_key_down(session)
        session.stop()          # Pause, with the key still down

        time.sleep(2.5)         # longer than one configured epoch length

        session.start()         # Resume
        release_key(session)
        row = session._flush_epoch(partial=True)
        session.stop()

        assert row is not None
        # The pause is not a keypress. Nothing may be reported for it.
        assert row.keyboard_latency_ms is None, (
            f"a dwell of {row.keyboard_latency_ms}ms was written across a pause"
        )
        # The orphan key-up is a real anomaly and must still be visible.
        assert row.sensor_integrity_flag is True
        assert any("no matching key-down" in r for r in row.integrity_reasons)
    finally:
        store.close()


def test_stop_also_clears_carried_state(tmp_path):
    # stop() clears as well as start(), so a session object reused after an
    # End Session cannot inherit a held key from the session before it.
    session, store = make_session(tmp_path, epoch_length_s=1)
    isolate_from_real_input(session)
    try:
        session.start()
        press_key_down(session)
        session.stop()
        assert session._carried_key_downs == {}
    finally:
        store.close()


def test_a_key_held_across_an_epoch_boundary_within_one_session_still_works(tmp_path):
    # The sibling case, so the fix cannot pass by discarding every carry. A
    # press spanning one boundary inside a running session is exactly what the
    # 2026-09-05 carry note exists to preserve, and it must still report its
    # true dwell on the epoch containing the key-UP (§06 note, 2026-09-06).
    session, store = make_session(tmp_path, epoch_length_s=1)
    isolate_from_real_input(session)
    try:
        session.start()
        press_key_down(session)
        session._flush_epoch(partial=False)   # boundary crossed, key still down
        assert "a" in session._carried_key_downs      # the carry really happened
        time.sleep(0.25)
        release_key(session)
        row = session._flush_epoch(partial=True)
        session.stop()

        assert row is not None
        assert row.integrity_reasons == []
        assert row.keyboard_latency_ms is not None
        # A real press of at least the 250ms slept, and well inside the 1000ms
        # bound. The upper bound is loose only to absorb scheduler jitter.
        assert 250.0 <= row.keyboard_latency_ms <= 900.0
    finally:
        store.close()


# --- §07 step 3 must have TWO independent witnesses to event loss -----------
#
# Build Spec §07, dated note 2026-09-06. Before the counter hoist, the click
# reconciliation could not fail for event loss at all: the raw count equalled
# the drained list by construction, and 2*doubles + singles == len(clicks) is
# an identity of the classifier's loop for every possible input. The loss was
# caught only by the explicit dropped-event check.
#
# Required by the user: prove the dropped-event check STILL fires
# independently after the hoist, and that the reconciliation is a second
# witness rather than a replacement for it. Two witnesses or it is not a fix.


def test_event_loss_is_caught_by_both_the_reconciliation_and_the_drop_check(tmp_path):
    session, store = make_session(tmp_path, epoch_length_s=1, max_queue_events=4)
    try:
        for _ in range(20):
            session._queue.stamp_and_enqueue(
                KIND_CLICK, {"x_px": 300, "y_px": 400, "button": "left", "is_down": True}
            )
        row = session._flush_epoch(partial=True)

        assert row is not None
        assert row.sensor_integrity_flag is True

        reasons = row.integrity_reasons
        # Witness 1 -- section 07 step 3's named reconciliation. This is the
        # one that was structurally incapable of firing before the hoist.
        assert any("click reconciliation failed" in r for r in reasons), (
            f"the reconciliation did not fire; reasons were {reasons}"
        )
        # Witness 2 -- the explicit dropped-event anomaly, which must NOT have
        # been replaced or absorbed by witness 1.
        assert any("event queue overflowed" in r for r in reasons), (
            f"the dropped-event check stopped firing; reasons were {reasons}"
        )
        # They are genuinely two, not one reason matched twice.
        assert len([r for r in reasons if "click reconciliation failed" in r]) == 1
        assert len([r for r in reasons if "event queue overflowed" in r]) == 1
    finally:
        store.close()


def test_a_healthy_epoch_gains_no_new_flag_from_the_hoist(tmp_path):
    # The hoist must be strictly additive. With no drops, raw == drained and
    # the reconciliation is silent, so an ordinary epoch stays unflagged.
    session, store = make_session(tmp_path, epoch_length_s=1)
    try:
        for i in range(8):
            session._queue.stamp_and_enqueue(
                KIND_CLICK,
                {"x_px": 300 + i * 30, "y_px": 400, "button": "left", "is_down": True},
            )
        row = session._flush_epoch(partial=True)

        assert row is not None
        assert row.sensor_integrity_flag is False, f"reasons: {row.integrity_reasons}"
        assert row.integrity_reasons == []
    finally:
        store.close()


def test_even_a_SHORT_pause_is_not_counted_as_part_of_a_keypress(tmp_path):
    # The discriminating case for the start() clear, and the reason the
    # 2.5-second test above is not sufficient on its own.
    #
    # Found by the adversarial pass, 2026-09-06: removing the carried-state
    # clear from start() did NOT make the 2.5s test fail, because a 2.5s gap
    # exceeds max_hold_ms and the dwell bound catches it anyway. That test was
    # passing for the wrong reason.
    #
    # A pause SHORTER than one epoch length is the case only the clear can
    # catch, and it is the more insidious one: it yields a plausible
    # sub-second dwell that passes every bound and looks like a real keypress
    # while actually measuring the participant's coffee break.
    session, store = make_session(tmp_path, epoch_length_s=1)
    isolate_from_real_input(session)
    try:
        session.start()
        press_key_down(session)
        session.stop()

        time.sleep(0.3)         # WELL INSIDE the 1000ms bound

        session.start()
        release_key(session)
        row = session._flush_epoch(partial=True)
        session.stop()

        assert row is not None
        # A pause is not a keypress, however short. There is no honest dwell
        # to report here, so the value must be NULL rather than ~300ms.
        assert row.keyboard_latency_ms is None, (
            f"{row.keyboard_latency_ms}ms was reported for a key released after a pause"
        )
        assert row.sensor_integrity_flag is True
        assert any("no matching key-down" in r for r in row.integrity_reasons)
    finally:
        store.close()


def test_start_clears_carried_state_as_defence_in_depth(tmp_path):
    # A CONTRACT test, and labelled as one deliberately.
    #
    # The adversarial pass of 2026-09-06 could not catch the removal of the
    # clear in start() with any behavioural test, and the reason is worth
    # recording rather than papering over: stop() clears too, and stop()
    # always runs first on the tray's Pause path, so by the time start() runs
    # the state is already empty. The start() clear is therefore NOT
    # independently reachable through the UI today.
    #
    # It is required by the §07 note and kept as defence in depth -- against a
    # future caller that reaches start() without a preceding stop(), which is
    # exactly the kind of path Phase 2's Pause/Resume wiring may introduce.
    # This test seeds the state directly because there is no honest way to
    # reach it through the collector, and says so rather than dressing a
    # hand-constructed fixture up as a regression test.
    session, store = make_session(tmp_path, epoch_length_s=1)
    isolate_from_real_input(session)
    try:
        session._carried_key_downs = {"a": "sentinel-not-a-real-key-event"}
        session.start()
        assert session._carried_key_downs == {}
        session.stop()
    finally:
        store.close()


def test_an_event_discarded_at_start_does_not_flag_the_resumed_epoch(tmp_path):
    # Found by the §0.6 verification pass, 2026-09-06. start() drains the queue
    # to discard anything captured before Start was pressed, and those events
    # have already consumed their sequence numbers -- but _expected_first_seq
    # was not resynced, so the resumed epoch reported
    # "N event(s) unaccounted for at the boundary" on a perfectly healthy row.
    #
    # Reachable in production: a pynput callback already in flight when Pause
    # stops the hooks lands in the queue and is discarded by the next start().
    #
    # This is a DELIBERATE discard, not loss. Resyncing tells the truth about
    # it; it does not weaken gap detection, which still fires for any event
    # that goes missing between the hook and the drain -- asserted below.
    session, store = make_session(tmp_path, epoch_length_s=1)
    isolate_from_real_input(session)
    try:
        session.start()
        press_key_down(session)
        release_key(session)
        session._flush_epoch(partial=True)
        session.stop()

        # A straggler callback lands after the hooks were told to stop.
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "z", "is_down": True})

        session.start()   # discards the straggler, consuming its seq number
        press_key_down(session, "b")
        release_key(session, "b")
        row = session._flush_epoch(partial=True)
        session.stop()

        assert row is not None
        assert not any("unaccounted for at the boundary" in r for r in row.integrity_reasons), (
            f"a deliberately discarded event flagged a healthy epoch: {row.integrity_reasons}"
        )
        assert row.sensor_integrity_flag is False, row.integrity_reasons
    finally:
        store.close()


def test_gap_detection_still_fires_after_the_resync(tmp_path):
    # The control for the test above: resyncing at start() must not blunt the
    # forced-gap detection the Directive's Phase 1 step 8 requires. A drop
    # DURING a running session still leaves a hole and still flags.
    session, store = make_session(tmp_path, epoch_length_s=1, max_queue_events=4)
    isolate_from_real_input(session)
    try:
        session.start()
        for _ in range(20):
            session._queue.stamp_and_enqueue(
                KIND_CLICK, {"x_px": 300, "y_px": 400, "button": "left", "is_down": True}
            )
        row = session._flush_epoch(partial=True)
        session.stop()

        assert row is not None
        assert row.sensor_integrity_flag is True
        assert any("event queue overflowed" in r for r in row.integrity_reasons)
    finally:
        store.close()


# ---------------------------------------------------------------------------
# §0.6 review findings 4b and 11 — fixed 2026-09-07.
# ---------------------------------------------------------------------------


def test_a_worker_thread_error_is_written_to_the_log_not_only_to_a_list(
    tmp_path, monkeypatch
):
    # Finding 4b. The agent ships headless: GuardianX.vbs runs it under
    # pythonw.exe, where sys.stdout and sys.stderr are None, print() discards
    # silently, and traceback.print_exc(file=None) falls back to a sys.stderr
    # that is also None. A dead worker's only symptom was "nothing happened" on
    # exactly the configuration that ships. The in-memory list is readable only
    # by a caller still running and looking; the log survives the process.
    import agent.src.collector as collector_module

    logged = []
    monkeypatch.setattr(collector_module, "notify_log", logged.append)
    monkeypatch.setattr(collector_module.sys, "stderr", None)

    session, store = make_session(tmp_path)
    try:
        def explodes():
            raise ValueError("out of bounds")

        session._run_guarded(explodes, "epoch")

        assert any("out of bounds" in line for line in logged), (
            "a worker error reached nothing durable; under pythonw this is "
            f"invisible. logged={logged}"
        )
        assert any("out of bounds" in e for e in session.thread_errors())
    finally:
        store.close()


def test_the_own_pid_set_is_rebuilt_every_sample_not_once_per_session(
    tmp_path, monkeypatch
):
    # Finding 11. get_own_pids() documents itself as rebuilt per call "since
    # children come and go", and the sampler hoisted it out of its loop, which
    # made that false for the whole session: a helper spawned after start()
    # never entered the set, so its RAM would be sampled as if it were the
    # participant's own foreground app.
    import agent.src.collector as collector_module

    calls = []
    monkeypatch.setattr(collector_module, "get_own_pids", lambda: calls.append(1) or {1})
    monkeypatch.setattr(
        collector_module, "sample_foreground", lambda _pids: {"ram_pct": None}
    )

    session, store = make_session(tmp_path)
    try:
        session._sample_interval_s = 0.01
        thread = threading.Thread(target=session._sample_loop, daemon=True)
        thread.start()
        time.sleep(0.2)
        session._stop_event.set()
        thread.join(timeout=2.0)

        assert len(calls) >= 2, (
            "the own-pid set was derived once for the whole session, so a "
            f"process spawned later could never enter it. calls={len(calls)}"
        )
    finally:
        session._stop_event.set()
        store.close()


# --------------------------------------------------------------------------------
# start() is atomic, and quiesce() can clean up after it (Finding 3, decision D10)
#
# The keyboard hook is installed before the mouse hook, and _running is set only once
# both hooks and both worker threads are up. A failure in between therefore used to
# leave a LIVE keyboard hook behind while is_running() reported False -- an OS input
# hook capturing with every surface saying "not collecting", no epoch thread to drain
# the bounded queue, and stop() unable to clear it because stop() returns early while
# _running is False. Measured on 2026-10-08 (R1_G2_A5_INVESTIGATION.md §1.2 case 2b).
#
# Agent Briefing §4: "nothing is measured until someone deliberately begins." These
# tests pin that a start which did not succeed leaves nothing measuring.
# --------------------------------------------------------------------------------


class _StartBoom(Exception):
    pass


def test_a_mouse_hook_failure_leaves_no_keyboard_hook_installed(tmp_path):
    session, store = make_session(tmp_path)
    try:
        session._mouse.start = lambda: (_ for _ in ()).throw(_StartBoom("WH_MOUSE_LL"))

        with pytest.raises(_StartBoom):
            session.start()

        assert session._keyboard._listener is None, (
            "the keyboard hook is still installed although the session did not start"
        )
        assert session._mouse._listener is None
        assert not session.is_running()
        assert session._sampler_thread is None and session._epoch_thread is None
    finally:
        session._stop_event.set()
        store.close()


def test_a_keyboard_hook_failure_leaves_nothing_running(tmp_path):
    session, store = make_session(tmp_path)
    try:
        session._keyboard.start = lambda: (_ for _ in ()).throw(_StartBoom("WH_KEYBOARD_LL"))

        with pytest.raises(_StartBoom):
            session.start()

        assert session._keyboard._listener is None and session._mouse._listener is None
        assert not session.is_running()
    finally:
        session._stop_event.set()
        store.close()


def test_a_worker_thread_failure_stops_the_hooks_and_the_other_thread(tmp_path):
    # The last step of start() is launching the two workers. If the second cannot
    # start, the first is already running and both hooks are installed.
    session, store = make_session(tmp_path)
    started = []
    real_thread = threading.Thread

    class _OneShotThread(real_thread):
        def start(self):
            started.append(self.name)
            if len(started) > 1:
                raise _StartBoom("cannot create a thread")
            super().start()

    try:
        import agent.src.collector as collector_module

        original = collector_module.threading.Thread
        collector_module.threading.Thread = _OneShotThread
        try:
            with pytest.raises(_StartBoom):
                session.start()
        finally:
            collector_module.threading.Thread = original

        assert len(started) == 2, "the test did not reach the second worker thread"
        assert session._keyboard._listener is None and session._mouse._listener is None
        assert not session.is_running()
        assert session._sampler_thread is None and session._epoch_thread is None
    finally:
        session._stop_event.set()
        store.close()


def test_a_failed_start_can_be_retried_successfully(tmp_path):
    # A torn-down start must leave the session startable, not wedged: _stop_event is
    # set during the teardown and start() clears it again.
    session, store = make_session(tmp_path)
    try:
        boom = {"armed": True}
        real_mouse_start = session._mouse.start

        def flaky():
            if boom["armed"]:
                boom["armed"] = False
                raise _StartBoom("first attempt")
            real_mouse_start()

        session._mouse.start = flaky
        with pytest.raises(_StartBoom):
            session.start()
        assert not session.is_running()

        session.start()
        assert session.is_running()
        assert session._keyboard._listener is not None
        assert session._mouse._listener is not None
    finally:
        session.quiesce()
        store.close()


def test_quiesce_clears_hooks_a_half_started_session_left_behind(tmp_path):
    # Directly pins the gap that made Finding 3 unrecoverable: stop() returns early
    # while _running is False, so it could not release the hook such a start left.
    session, store = make_session(tmp_path)
    try:
        session._mouse.start = lambda: (_ for _ in ()).throw(_StartBoom("WH_MOUSE_LL"))
        with pytest.raises(_StartBoom):
            session.start()
        # Re-create the pre-fix wreckage by hand, so this test still bites if
        # start()'s own teardown is ever removed.
        session._keyboard.start()
        assert session._keyboard._listener is not None
        assert not session.is_running()

        session.stop()
        assert session._keyboard._listener is not None, (
            "stop() is documented to return early while not running; if that changed, "
            "this test is testing the wrong thing"
        )

        session.quiesce()

        assert session._keyboard._listener is None, "quiesce() left an input hook installed"
        assert not session.is_running()
    finally:
        session._stop_event.set()
        store.close()


def test_quiesce_releases_the_hooks_even_when_the_clean_stop_fails(tmp_path):
    # quiesce() used to delegate to stop(); when stop() is the thing that failed, the
    # hooks stayed installed. Found while running these tests, 2026-10-08.
    session, store = make_session(tmp_path)
    try:
        session.start()
        assert session._keyboard._listener is not None
        session.stop = lambda: (_ for _ in ()).throw(_StartBoom("flush failed"))

        with pytest.raises(_StartBoom):
            session.quiesce()

        assert session._keyboard._listener is None, (
            "an input hook survived because the clean stop raised"
        )
        assert session._mouse._listener is None
        assert not session.is_running()
    finally:
        session._stop_event.set()
        store.close()


def test_quiesce_is_safe_on_a_session_that_never_started(tmp_path):
    session, store = make_session(tmp_path)
    try:
        session.quiesce()
        session.quiesce()
        assert not session.is_running()
        assert session._keyboard._listener is None and session._mouse._listener is None
    finally:
        store.close()


def test_quiesce_stops_a_running_session_and_still_flushes(tmp_path):
    # On a running session quiesce() must behave exactly like stop(), final flush
    # included: PROJECT_CONTEXT §5 promises ending a session keeps the minute already
    # collected.
    session, store = make_session(tmp_path)
    try:
        session.start()
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
        session._queue.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})
        before = store.counts()

        session.quiesce()

        assert not session.is_running()
        assert session._keyboard._listener is None and session._mouse._listener is None
        after = store.counts()
        assert after["total"] + after["rejected"] == before["total"] + before["rejected"] + 1, (
            "quiesce() on a running session discarded the partial epoch"
        )
    finally:
        store.close()
