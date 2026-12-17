"""Tests for the sequence-numbered hook queue (Build Spec §07).

The queue is where event loss becomes either detectable or invisible, so these
tests care most about the losing cases, not the happy path.
"""

import threading

from agent.src.hooks.event_queue import KIND_CLICK, KIND_KEY, KIND_MOVE, EventQueue


def test_empty_queue_drains_to_nothing():
    events, counts = EventQueue().drain()
    assert events == []
    # N6/N9 (2026-10-21, O-1): drain() also reports injected and pause-suppressed events.
    assert counts == {"key_downs": 0, "clicks": 0, "dropped": 0, "injected": 0, "suppressed": 0}


def test_sequence_numbers_are_contiguous_from_zero():
    q = EventQueue()
    for _ in range(10):
        q.stamp_and_enqueue(KIND_MOVE, {"x_px": 1, "y_px": 1})
    events, _counts = q.drain()
    assert [e.seq for e in events] == list(range(10))


def test_queue_order_equals_sequence_order_under_contention():
    # Two hook threads share one counter. If the sequence number and the put
    # were not taken together, thread A could take seq 5, be preempted, and
    # thread B enqueue seq 6 first — apparent disorder that is not event loss.
    q = EventQueue()

    def hammer(kind):
        for i in range(2000):
            q.stamp_and_enqueue(kind, {"key": "a", "is_down": True, "x_px": i, "y_px": i})

    threads = [
        threading.Thread(target=hammer, args=(KIND_KEY,)),
        threading.Thread(target=hammer, args=(KIND_CLICK,)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    events, _counts = q.drain()
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs)
    assert seqs == list(range(4000))


def test_only_presses_are_counted_hook_side():
    q = EventQueue()
    q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
    q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})
    q.stamp_and_enqueue(KIND_CLICK, {"x_px": 1, "y_px": 1, "button": "left", "is_down": True})
    q.stamp_and_enqueue(KIND_CLICK, {"x_px": 1, "y_px": 1, "button": "left", "is_down": False})
    _events, counts = q.drain()
    assert counts["key_downs"] == 1
    assert counts["clicks"] == 1


def test_drain_resets_the_counters():
    # A discard-drain that left counter increments behind would inflate the
    # next reconciliation and flag a healthy sensor.
    q = EventQueue()
    q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
    _events, first = q.drain()
    assert first["key_downs"] == 1
    _events, second = q.drain()
    assert second["key_downs"] == 0


# --- the losing cases: overflow must be visible, never silent ---------------


def test_overflow_drops_the_event_but_consumes_its_sequence_number():
    # This is the property the whole integrity mechanism rests on. A dropped
    # event still burns its sequence number, so the gap is detectable
    # downstream instead of the feature merely being a bit low.
    q = EventQueue(max_events=5)
    for _ in range(8):
        q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0})

    events, counts = q.drain()
    assert len(events) == 5
    assert counts["dropped"] == 3
    # Sequence numbers 0-4 arrived; 5, 6, 7 were allocated and lost.
    assert [e.seq for e in events] == [0, 1, 2, 3, 4]


def test_gap_from_overflow_is_detected_by_the_integrity_check():
    from agent.src.features.integrity import check_sequence_integrity

    q = EventQueue(max_events=3)
    for _ in range(3):
        q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0})
    for _ in range(4):  # these are dropped, burning seq 3,4,5,6
        q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0})
    q.drain()  # clear so the next batch starts at seq 7

    for _ in range(2):
        q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0})
    events, _counts = q.drain()

    # The surviving events start at 7, not 3 — the boundary check sees it.
    anomalies = check_sequence_integrity([e.seq for e in events], expected_first=3)
    assert anomalies, "a four-event hole must not go unreported"
    assert "unaccounted for" in anomalies[0]


def test_stamp_and_enqueue_reports_whether_it_succeeded():
    q = EventQueue(max_events=1)
    assert q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0}) is True
    assert q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0}) is False


def test_dropped_events_are_counted_as_raw():
    # CORRECTED 2026-09-06 (Build Spec §07 dated note). This test previously
    # asserted the opposite -- `counts["key_downs"] == len(events) == 2` -- on
    # the stated rationale that "counting a dropped event hook-side would hide
    # the loss by making the two sides of the reconciliation agree."
    #
    # That rationale is exactly inverted, and the inversion is why the defect
    # survived four review passes. Counting the drop is what makes the two
    # sides DISAGREE (5 raw vs 2 computed-from). NOT counting it is what makes
    # them agree (2 == 2) and hides the loss. The test was locking in the bug.
    #
    # §07 step 3 reconciles against "total RAW key-down events" -- what the OS
    # delivered, counted before the put is attempted.
    q = EventQueue(max_events=2)
    for _ in range(5):
        q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
    events, counts = q.drain()

    # Hand-derived: 5 offered, 2 fit, 3 dropped. Raw is 5; drained is 2.
    assert counts["key_downs"] == 5
    assert len(events) == 2
    assert counts["dropped"] == 3
    # The point of the whole change, stated as an assertion: the two sides of
    # §07's reconciliation now differ by exactly the number lost.
    assert counts["key_downs"] - len(events) == counts["dropped"]


def test_pending_reports_queue_depth():
    q = EventQueue()
    assert q.pending() == 0
    q.stamp_and_enqueue(KIND_MOVE, {"x_px": 0, "y_px": 0})
    assert q.pending() == 1


def test_counters_and_events_always_describe_the_same_set(tmp_path=None):
    # The race the Phase 1 review flagged: emptying the queue first and taking
    # the counters afterwards leaves a window where an event is counted but not
    # drained, producing a false sensor_integrity_flag on a healthy sensor.
    # drain() now swaps the queue and reads the counters in one locked step.
    import threading
    import time as _time

    q = EventQueue()
    stop = threading.Event()
    mismatches = []

    def producer():
        while not stop.is_set():
            q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})

    def drainer():
        while not stop.is_set():
            events, counts = q.drain()
            drained = sum(1 for e in events if e.payload.get("is_down"))
            if drained != counts["key_downs"]:
                mismatches.append((drained, counts["key_downs"]))

    threads = [threading.Thread(target=producer), threading.Thread(target=drainer)]
    for t in threads:
        t.start()
    _time.sleep(1.5)
    stop.set()
    for t in threads:
        t.join()

    assert mismatches == [], f"{len(mismatches)} counter/event mismatches under contention"


# --- "raw" means counted before the put, not after --------------------------
#
# Build Spec §07, dated note 2026-09-06. The hook-side counters were
# incremented only after put_nowait() succeeded, so they counted successful
# puts -- which is exactly the set drain() returns. §07 step 3 reconciles
# against "total RAW click events", meaning what the OS delivered.


def test_the_raw_click_counter_counts_dropped_events_too():
    # §07's own headline scenario: 10 double-clicks performed, few recorded.
    q = EventQueue(max_events=4)
    for _ in range(20):
        q.stamp_and_enqueue(
            KIND_CLICK, {"x_px": 10, "y_px": 10, "button": "left", "is_down": True}
        )

    events, counts = q.drain()

    # Hand-derived: 20 clicks offered, 4 fit, 16 dropped. "Raw" is 20.
    assert counts["clicks"] == 20, "raw click count must include dropped events"
    assert counts["dropped"] == 16
    assert len(events) == 4


def test_the_raw_keydown_counter_counts_dropped_events_too():
    q = EventQueue(max_events=3)
    for _ in range(12):
        q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})

    events, counts = q.drain()

    assert counts["key_downs"] == 12
    assert counts["dropped"] == 9
    assert len(events) == 3


def test_a_key_up_is_never_counted_as_a_raw_key_down():
    # The counter must key off is_down, not merely off the event kind --
    # otherwise the hoist would inflate the raw count with key-ups and flag
    # every healthy epoch.
    q = EventQueue(max_events=100)
    q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": True})
    q.stamp_and_enqueue(KIND_KEY, {"key": "a", "is_down": False})

    _events, counts = q.drain()
    assert counts["key_downs"] == 1
