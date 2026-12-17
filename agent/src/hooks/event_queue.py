"""The sequence-numbered event queue every OS hook writes into (Build Spec §07).

This is the single most safety-critical piece of the agent, and §07 states the
rule plainly: the hook callback does nothing but timestamp, sequence-number and
enqueue. Windows' WH_KEYBOARD_LL / WH_MOUSE_LL hooks have a timeout — a
callback that takes too long stops receiving events, or gets unhooked outright,
and real keystrokes go missing with no error anywhere. All classification and
feature maths happens later, off this thread.

WHY THE QUEUE IS BOUNDED, AND WHY OVERFLOW DROPS RATHER THAN BLOCKS
-------------------------------------------------------------------
Blocking a full queue is not an option: blocking happens on the hook thread,
which is precisely what Windows punishes. Growing without limit is not an
option either — a stalled consumer would consume memory until the agent became
the problem it is supposed to measure.

So the queue is bounded and overflow drops the event. What makes that safe
rather than silent is the ordering: the sequence number is allocated BEFORE the
put is attempted, so a dropped event still consumes its number and leaves a
hole the epoch aggregator can see. Loss becomes a detectable fact
(`sensor_integrity_flag`) instead of a feature value that is merely a bit low.
This is also what makes the Directive's Phase 1 step 8 test possible at all: a
deliberately stalled consumer produces real, observable gaps.

APPLIED 2026-10-21 (findings N6 / N9 / P15 pause; owner decision O-1)
-----------------------------------------------------------------
Two additions, both counted on the hook thread like the raw counts:
  * INJECTED INPUT (Policy v1.1 P09). A hook marks an event Windows flagged as
    injected by adding "injected": True to its payload (absent for real input,
    so payloads of real input are unchanged). The count is taken before the put,
    for the same reason as the raw counts, and drain() reports it as "injected".
  * PROTECTED-CONTEXT PAUSE (Policy v1.1 P15). While set_paused(True) is in
    force, stamp_and_enqueue() refuses events BEFORE a sequence number is
    allocated and counts them as "suppressed". This is deliberately the opposite
    of overflow: a pause is a decision, not loss, so it must not leave a hole
    that the sequence-gap check would report as dropped events. The keyboard
    hook decides per physical press (see hooks/keyboard.py) and passes
    honour_pause=False, reporting its own suppressions through note_suppressed().
"""

import itertools
import queue
import threading
import time

# Room for far more events than one epoch can produce — a 60s window of heavy
# mouse movement is a few thousand events — while still bounding memory if the
# consumer stalls.
DEFAULT_MAX_EVENTS = 100_000

KIND_KEY = "key"
KIND_CLICK = "click"
KIND_SCROLL = "scroll"
KIND_MOVE = "move"


# A raw OS event, stamped at the moment the hook handed it over.
# `seq` is the monotonic sequence number; a gap in it means events were lost
# between the OS and the buffer. `t_ms` is a monotonic millisecond timestamp.
# `payload` is whatever the specific hook captured, uninterpreted.
class RawEvent:
    __slots__ = ("seq", "t_ms", "kind", "payload")

    def __init__(self, seq, t_ms, kind, payload):
        self.seq = seq
        self.t_ms = t_ms
        self.kind = kind
        self.payload = payload

    def __repr__(self):
        return f"RawEvent(seq={self.seq}, t_ms={self.t_ms:.1f}, kind={self.kind!r})"


# The bounded, sequence-numbered queue shared by every hook.
#
# One instance is shared across the keyboard and mouse hook threads, so a
# single counter orders all raw events against each other. Both the Phase 0
# validation tool and the Phase 1 agent use this same class — there is
# deliberately not a second implementation to drift from it.
class EventQueue:
    def __init__(self, max_events=DEFAULT_MAX_EVENTS):
        self._max_events = max_events
        self._queue = queue.Queue(maxsize=max_events)
        self._counter = itertools.count()
        self._lock = threading.Lock()
        self._enqueued_key_downs = 0
        self._enqueued_clicks = 0
        self._dropped = 0
        self._injected = 0
        self._suppressed = 0
        # Written by the protected-context monitor, read on the hook threads. A
        # plain bool: one attribute read is the whole cost on the hook thread.
        self._paused = False

    # Sets or clears the protected-context pause. Takes a bool; returns nothing.
    def set_paused(self, paused):
        self._paused = bool(paused)

    # Reports whether collection is paused. Takes nothing; returns a bool.
    def is_paused(self):
        return self._paused

    # Counts one event a hook chose not to enqueue because of the pause. Takes
    # nothing; returns nothing.
    def note_suppressed(self):
        with self._lock:
            self._suppressed += 1

    # Stamps an event and enqueues it. Takes the event kind, its payload and
    # whether the protected-context pause applies; returns True if it was
    # enqueued, False if it was suppressed or the queue was full and it was
    # dropped.
    #
    # Sequence allocation and the put happen under one lock so queue order
    # always equals sequence order — otherwise two hook threads could interleave
    # and produce apparent disorder that is not event loss at all. The put is
    # non-blocking: on a full queue the event is dropped, having already
    # consumed its sequence number, which is what makes the loss visible
    # downstream instead of silent.
    def stamp_and_enqueue(self, kind, payload, honour_pause=True):
        with self._lock:
            if honour_pause and self._paused:
                # Before the sequence number: a pause is not loss (module docstring).
                self._suppressed += 1
                return False
            seq = next(self._counter)
            event = RawEvent(seq, time.perf_counter() * 1000.0, kind, payload)
            # Counted BEFORE the put is attempted, alongside the sequence
            # number, and for the same reason (Build Spec §07, dated note
            # 2026-09-06). §07 step 3 reconciles against "total RAW click
            # events" -- what the OS delivered. Counting after a successful put
            # made these counters describe the drained list instead, so
            # `2*doubles + singles == raw` compared the drained list against
            # itself and could not fail for the event loss it exists to catch.
            # Measured: 20 clicks into a queue bounded at 4 reconciled True.
            #
            # A dropped event therefore now consumes its sequence number AND
            # its raw count, leaving two independent witnesses to the loss --
            # this reconciliation and the explicit dropped-event anomaly.
            if kind == KIND_KEY and payload.get("is_down"):
                self._enqueued_key_downs += 1
            elif kind == KIND_CLICK and payload.get("is_down"):
                self._enqueued_clicks += 1
            # Injected input is counted whether or not the put succeeds: an
            # injected event that overflowed was still injected (Policy P09).
            if payload.get("injected"):
                self._injected += 1
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                self._dropped += 1
                return False
            return True

    # Drains every queued event and resets the hook-side counters.
    # Takes nothing; returns (events, counts) where counts is a dict with
    # key_downs, clicks, dropped, injected and suppressed, all counted on the
    # hook thread.
    #
    # Draining and resetting the counters together is deliberate. When they were
    # separate operations, a discard-drain threw events away while leaving their
    # increments behind, so the next reconciliation saw more enqueued than
    # drained and raised sensor_integrity_flag on a healthy sensor.
    def drain(self):
        # Swap the queue and read the counters in ONE locked step, then empty
        # the old queue at leisure outside the lock.
        #
        # Emptying the live queue first and taking the counters afterwards
        # leaves a window: an event enqueued between the last get_nowait() and
        # the lock has its counter incremented but its event not drained, so
        # the reconciliation sees one more enqueued than drained and flags a
        # healthy sensor. Swapping the reference is O(1), so the hook thread is
        # never blocked for more than a pointer assignment — which matters,
        # because blocking the hook thread is what Windows punishes by
        # unhooking. Counters and events now always describe the same set.
        with self._lock:
            drained_queue = self._queue
            self._queue = queue.Queue(maxsize=self._max_events)
            counts = {
                "key_downs": self._enqueued_key_downs,
                "clicks": self._enqueued_clicks,
                "dropped": self._dropped,
                "injected": self._injected,
                "suppressed": self._suppressed,
            }
            self._enqueued_key_downs = 0
            self._enqueued_clicks = 0
            self._dropped = 0
            self._injected = 0
            self._suppressed = 0

        events = []
        while True:
            try:
                events.append(drained_queue.get_nowait())
            except queue.Empty:
                break
        return events, counts

    # Returns how many events are currently waiting. Takes nothing; returns an
    # int. Used by the profiler and the forced-gap test, not by feature code.
    def pending(self):
        return self._queue.qsize()
