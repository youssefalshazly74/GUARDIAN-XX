"""Phase 0 sensor validation — the standalone routine, run against real input.

Implementation Directive, Phase 0: "No UI, no server. A standalone script
only." This is that script. It captures real keyboard and mouse input while a
person performs a fixed routine, computes the Phase 0 features from what it
captured, and compares each one against a ground truth that did NOT come out
of this program.

WHY THE GROUND TRUTH IS BUILT THE WAY IT IS
-------------------------------------------
A gate of "within +/-5% of the manual measurement" is worthless if the
"manual" number is something this script also computed. That is not a check,
it is the same arithmetic run twice. So every expected value below comes from
outside the measurement path:

  * character count  -> the length of a paragraph supplied BEFORE typing
                        starts. The operator is told not to correct typos, so
                        the count is known in advance and does not depend on
                        anything the hook saw.
  * elapsed time     -> a wall-clock stopwatch the operator reads and types
                        in. Not the hook's own timestamps.
  * click counts     -> the operator is told how many clicks to perform.
  * held-key dwell   -> a stopwatch-timed 3-second hold.
  * heatmap cells    -> clicks aimed at named screen corners, whose expected
                        cell indices are fixed by the 10x10 grid definition.

Where the script's own timestamps ARE used (active_seconds for WPM), that is
deliberate and stated: comparing hook-derived timing against stopwatch timing
is what makes a timing fault visible instead of cancelling out.

HOOK DISCIPLINE
---------------
Build Spec §07's most important rule is that the OS hook callback does nothing
but timestamp, sequence-number and enqueue. Phase 0 is only a script, but it
honours that rule anyway, because Phase 1 inherits this capture layer and a
callback that does feature math here would be rewritten there rather than
reused.

Run:  python agent/tools/phase0_sensor_validation.py
"""

import argparse
import queue
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src.config import get_double_click_ms  # noqa: E402
from agent.src.features.click_classify import (  # noqa: E402
    ClickEvent,
    classify_clicks_with_integrity,
)
from agent.src.features.heatmap import bin_cell, build_heatmap_grid  # noqa: E402
from agent.src.features.integrity import (  # noqa: E402
    check_auto_repeat_accounting,
    evaluate_epoch_integrity,
)
from agent.src.features.keystrokes import (  # noqa: E402
    KeyEvent,
    compute_keyboard_latency_ms,
    count_character_keydowns,
    count_keydowns,
    exclude_auto_repeat,
    exclude_auto_repeat_with_count,
    find_key_press_pairs,
    normalize_key_name,
)
from agent.src.features.wpm import compute_wpm  # noqa: E402
from agent.src.hooks.event_queue import KIND_CLICK, KIND_KEY, EventQueue  # noqa: E402
from agent.src.hooks.keyboard import KeyboardHook  # noqa: E402
from agent.src.hooks.mouse import MouseHook  # noqa: E402
from agent.src.platform.dpi import (  # noqa: E402
    dpi_awareness_looks_correct,
    enable_dpi_awareness,
    get_physical_screen_size,
)

# The Phase 0 gate from the Implementation Directive and Build Spec §09.
GATE_TOLERANCE_PCT = 5.0

# Advisory target for the rapid-double-click fixture, in seconds.
#
# BUILD SPEC §07 SAYS "10 double-clicks fired in under 2 seconds" AND THAT IS
# NOT HUMANLY REACHABLE. Ten double-clicks is 20 physical clicks, so 2 seconds
# demands a sustained 10 clicks/second while every pair also lands within the
# OS double-click window and within 4 pixels. That is competitive
# click-speed-test territory with a gaming mouse, and simply impossible on a
# laptop trackpad — which is what the operator running this actually has.
#
# The fixture's PURPOSE, stated in §07 itself, is unaffected: "10 double-clicks
# performed, 1 recorded" must be caught by the reconciliation
# 2*doubles + singles == raw_click_count. That check is on the counts, not the
# clock, and it is gated. The span has never been gated here and still is not.
#
# 15 seconds, on the user's decision of 2026-09-09. The history matters here,
# because this number has now been wrong twice for the SAME reason.
#
# §07's original 2.0s was written without being tried against a person. The
# 2026-08-30 note replaced it with 4.0s and called that "actually achievable"
# — but that was asserted, not measured, which is the very defect the note was
# raised to fix. The only span ever MEASURED on real hardware is the 9.62s of
# the 2026-09-08 sitting, so 4.0s was never demonstrated reachable at all.
#
# The operator's point, which the two earlier numbers both ignored: a mouse and
# a trackpad are not the same instrument. Double-click rate on a trackpad is
# bounded by the pad's own tap detection, and GuardianX is meant to run on both.
# A gate that a laptop cannot pass would fail the machine, not the sensor.
#
# What this costs, stated plainly rather than buried: 20 clicks over 15s is
# 1.3 clicks/second, against R2's deliberate-clicking routine at 1.0. As a
# STRESS fixture the span check is now close to vestigial, and the 9.62s run
# that the 2026-09-08 review flagged as "stressing nothing" would pass.
#
# What still carries the fixture's purpose, unchanged: §07 states its own aim as
# catching "10 double-clicks performed, 1 recorded", and that is the count
# reconciliation 2*doubles + singles == raw_click_count against the hook-side
# tally — on the counts, not the clock, and gated. The burst character of each
# pair is also still gated independently of this span: doubles == 10 can only
# hold if every pair landed inside the OS double-click window (500ms here) and
# within 4 pixels. This constant bounds the IDLE time between pairs, which was
# always the weakest part of the signal.
BURST_ADVISORY_S = 15.0

# R1's measured typing_wpm, kept so S-B can require that the "maximum speed"
# burst actually beats the SAME operator's comfortable pace. Build Spec §07
# dated note, 2026-09-08: §07 says "at maximum physical speed" and gives no
# number, so a fixed span would be invented; the operator's own R1 is a real
# measurement and self-calibrates. Reset per run by _run(), never module state
# that survives a second run in one interpreter.
_R1_COMFORTABLE_WPM = None


# Records R1's measured pace. Takes a WPM float; returns nothing.
def set_r1_comfortable_wpm(wpm):
    global _R1_COMFORTABLE_WPM
    _R1_COMFORTABLE_WPM = wpm


# Returns R1's measured pace, or None when R1 has not produced one this run.
# None is NOT "no constraint": S-B fails the pace check rather than skipping
# it, because a check that cannot be evaluated has not been satisfied.
def r1_comfortable_wpm():
    return _R1_COMFORTABLE_WPM

# Typed with no corrections, so its length is a ground truth known in advance.
# Lowercase and plain punctuation only: capitals would add shift presses, and
# the point of a validation routine is to control the variables, not to be
# representative typing.
TEST_PARAGRAPH = (
    "the quick brown fox jumps over the lazy dog while the calm night air "
    "settles over the quiet street outside and the old clock keeps its "
    "steady time against the wall."
)


# ---------------------------------------------------------------------------
# Capture layer
# ---------------------------------------------------------------------------


# Captures raw keyboard and mouse events with a monotonic sequence number.
#
# The listener callbacks do exactly three things: read a monotonic timestamp,
# take the next sequence number, and put a record on a queue. No
# classification, no feature math, nothing that could make the callback slow
# enough for Windows to unhook it (Build Spec §07).
class EventRecorder:
    """Phase 0's capture layer, now a thin adapter over the shared hooks.

    This used to be a second, independent implementation of the
    sequence-numbered queue. It is now a wrapper around
    agent/src/hooks/event_queue.py and the KeyboardHook/MouseHook the Phase 1
    agent uses, so the two phases cannot drift: a fix to the capture layer
    repairs Phase 0's gate run and Phase 1's collector at once, and there is
    only one place where the "timestamp, sequence-number, enqueue, nothing
    else" rule has to hold.
    """

    def __init__(self, max_events=None):
        queue_kwargs = {} if max_events is None else {"max_events": max_events}
        self._queue = EventQueue(**queue_kwargs)
        self._keyboard = KeyboardHook(self._queue)
        self._mouse = MouseHook(self._queue)
        # Events the hook had to drop during the window the last drain()
        # covered. Only evaluate_routine_integrity() reads it, because the
        # value is meaningful only immediately after a drain.
        self._dropped_last_drain = 0
        # The exact key-event LIST OBJECT the last drain() returned. Held so
        # evaluate_routine_integrity() can verify by identity that a routine
        # handed back the stream it was actually given, rather than inferring
        # that from the source text. See the note there.
        self._last_drained_key_events = None

    # Keyboard hook callback. Takes the key name and whether it went down;
    # returns nothing. Kept as a named method so the tests can drive the
    # recorder without an OS hook attached.
    def _on_key(self, key, is_down):
        self._queue.stamp_and_enqueue(KIND_KEY, {"key": key, "is_down": is_down})

    # Mouse hook callback. Takes position, button and press state; returns
    # nothing.
    def _on_click(self, x_px, y_px, button, is_down):
        self._queue.stamp_and_enqueue(
            KIND_CLICK, {"x_px": x_px, "y_px": y_px, "button": button, "is_down": is_down}
        )

    # Starts both OS listeners. Takes nothing; returns nothing.
    def start(self):
        self._keyboard.start()
        self._mouse.start()

    # Stops both OS listeners. Takes nothing; returns nothing.
    def stop(self):
        self._keyboard.stop()
        self._mouse.stop()

    # Drains everything captured so far and resets the hook-side counters.
    # Takes nothing; returns (key_events, click_events, seqs, enqueued) where
    # click_events holds only button presses and enqueued is
    # (key_down_count, click_down_count) counted on the hook thread.
    #
    # The queue's drop count is kept on the recorder rather than returned,
    # because it is not part of the reconciliation pair and adding it to this
    # tuple would change every call site. Read it with dropped_last_drain().
    #
    # Not sorted: the shared queue guarantees queue order already equals
    # sequence order, so any disorder here is a real fault and must reach
    # check_sequence_integrity() intact.
    def drain(self):
        raw_events, counts = self._queue.drain()
        self._dropped_last_drain = counts["dropped"]
        key_events, click_events, seqs = [], [], []
        for event in raw_events:
            seqs.append(event.seq)
            if event.kind == KIND_KEY:
                # Same Ctrl+letter normalisation the epoch path applies; this
                # tool builds KeyEvents itself rather than through
                # to_key_events(), so the rule has to be applied here too or
                # the two would disagree about what a key is called.
                name, is_chord = normalize_key_name(event.payload["key"])
                key_events.append(
                    KeyEvent(
                        seq=event.seq,
                        t_ms=event.t_ms,
                        key=name,
                        is_down=event.payload["is_down"],
                        is_chord=is_chord,
                    )
                )
            elif event.kind == KIND_CLICK and event.payload["is_down"]:
                click_events.append(
                    ClickEvent(
                        seq=event.seq,
                        t_ms=event.t_ms,
                        x_px=event.payload["x_px"],
                        y_px=event.payload["y_px"],
                        button=event.payload["button"],
                    )
                )
        self._last_drained_key_events = key_events
        return key_events, click_events, seqs, (counts["key_downs"], counts["clicks"])

    # Returns the exact key-event list object the last drain() handed out.
    # Takes nothing; returns that list, or None before the first drain.
    def last_drained_key_events(self):
        return self._last_drained_key_events

    # Returns how many events the hook dropped during the window the last
    # drain() covered. Takes nothing; returns an int.
    #
    # This number cannot be recovered from anything drain() returns, which is
    # the whole reason it exists. A dropped event never enters the queue, so it
    # is missing from the drained list AND from the hook-side enqueued counter
    # alike -- both sides of the §07 reconciliation agree with each other, and
    # both are wrong. If the drop is at the tail of the window the surviving
    # sequence numbers stay contiguous, so check_sequence_integrity() sees
    # nothing either. This counter is the only evidence the loss happened.
    def dropped_last_drain(self):
        return self._dropped_last_drain


# Sentinel for a routine that receives no keyboard input at all, so the
# auto-repeat accounting check has nothing to verify. Passed explicitly rather
# than defaulted, so "this routine has no keyboard events" is a stated claim
# that evaluate_routine_integrity() then verifies, not an omission it assumes.
# Every other routine passes its key-event stream and the funnel derives the
# counts itself -- see the note in evaluate_routine_integrity().
NO_KEYBOARD_INPUT = "no-keyboard-input"


# Runs Build Spec §07's integrity checks for one routine.
# Takes the recorder plus everything evaluate_epoch_integrity() takes; returns
# an EpochIntegrity.
#
# Every routine calls this instead of evaluate_epoch_integrity() directly, and
# test_phase0_tool.py enforces that structurally rather than by convention.
# The reason is the hole this closes: a queue overflow is invisible to all
# three §07 checks at once. A dropped event never entered the queue, so it is
# absent from the drained list and from the hook-side enqueued counter alike --
# the two sides of the reconciliation agree with each other and are both wrong
# -- and a drop at the tail of the window leaves the surviving sequence numbers
# contiguous, so the gap check stays quiet too. The drop counter is the only
# witness. Seven routines each remembering to wire that in by hand is exactly
# how it came to be missing from all seven.
def evaluate_routine_integrity(
    recorder,
    seqs,
    raw_click_count,
    singles,
    doubles,
    captured_keydown_count,
    computed_from_count,
    accounting_stream,
    expected_first_seq=None,
    feature_anomalies=None,
):
    anomalies = list(feature_anomalies or [])
    dropped = recorder.dropped_last_drain()
    if dropped:
        anomalies.append(f"event queue overflowed: {dropped} event(s) dropped at the hook")

    # Build Spec §09 dated note, 2026-09-07. The agent runs this check on every
    # epoch; the Phase 0 gate ran it nowhere, so the gate checked strictly less
    # than the agent did and a PASS covered less than it appeared to.
    #
    # `accounting_stream` has NO DEFAULT on purpose. A routine with no keyboard
    # input must say so with the NO_KEYBOARD_INPUT sentinel, and a routine that
    # simply forgets gets a TypeError at the call. An optional argument with a
    # quiet fallback is precisely how §07's keystroke reconciliation was
    # disarmed into `X == X` and stayed that way through four review passes.
    if accounting_stream is NO_KEYBOARD_INPUT:
        # A routine cannot claim to have no keyboard input while the hook
        # counted key-downs. That would be the sentinel used as an opt-out.
        if captured_keydown_count:
            raise ValueError(
                f"routine passed NO_KEYBOARD_INPUT but {captured_keydown_count} "
                f"key-down(s) were captured; the auto-repeat accounting check "
                f"cannot be skipped for a routine that received keyboard input"
            )
    else:
        # The routine hands over its RAW DRAINED EVENT STREAM -- always
        # `key_events`, never a local it chose -- and never three numbers it
        # calculated. This is deliberate and it is the second design here: the
        # first version took a (raw, removed, filtered) tuple, and the §0.6
        # reviewer defeated it with (0, 0, 0) -- internally consistent, so
        # `raw - removed == filtered` held trivially while the hook had counted
        # 50 key-downs. Measured: flag False, reasons empty.
        #
        # The attempted patch, a guard rejecting a zero raw count against a
        # non-zero hook count, was WORSE than the hole it closed. It cannot
        # distinguish an honest zero from a dishonest one, because the
        # prompt-terminating Enter means an operator who does nothing at all
        # leaves captured_keydown_count == 1 and a truthful raw count of 0. It
        # fired on that ordinary mistake in three routines and, being a raise,
        # destroyed the whole gate session. Measured before being replaced.
        #
        # Deriving the counts here removes most of the class: a routine cannot
        # misreport what it does not report. It could still misreport by
        # handing over the WRONG list, and the third design closes that by
        # removing the choice -- every routine passes `key_events` itself, so
        # there is no local to get wrong. The §0.6 reviewer defeated the
        # earlier AST provenance check by assigning an allowed source and then
        # reassigning the name, which that check could not see; uniformity is
        # checkable where provenance was not.
        #
        # Stated honestly, because it bounds what this buys: a routine that
        # deliberately hands over fabricated data is a code defect, and no
        # runtime parameter check can catch that. What is closed is the
        # realistic mistake -- copy-pasting one of five near-identical routine
        # bodies and pointing the stream at the wrong variable. This is also
        # exactly what build_epoch() does in the agent, so the gate and the
        # agent now compute this the same way instead of merely agreeing.
        # IDENTITY, not provenance. A routine must hand back the very list
        # object the recorder gave it -- not an equal one, not a rebuilt one.
        #
        # This replaces four successive attempts to prove the same property by
        # reading the source, each of which the §0.6 reviewer defeated with a
        # differently-shaped binding: an aliased local, a tuple-destructuring
        # rebind, and finally a single WRONG binding that satisfied an
        # exactly-one-binding rule while the drain's real output was bound to
        # another name entirely. The reviewer's own conclusion, which is
        # correct: static analysis is trying to prove "this identifier holds
        # the object the drain produced" against Python's open-ended set of
        # binding constructs, and there will always be another shape.
        #
        # `is` cannot be defeated by any binding form, rename, or decoy,
        # because it never infers anything from source text. It raises rather
        # than flags for the reason the other structural failures do: a routine
        # passing the wrong object is a defect in the GATE TOOL, and recording
        # it as sensor_integrity_flag would file a tool bug as a sensor fault.
        if accounting_stream is not recorder.last_drained_key_events():
            raise ValueError(
                "accounting_stream is not the list object the last drain() "
                "returned; a routine has passed a rebuilt, filtered or "
                "unrelated stream, so the auto-repeat accounting would "
                "describe data the hook never captured"
            )
        raw_keydowns = count_keydowns(accounting_stream)
        if raw_keydowns > captured_keydown_count:
            raise ValueError(
                f"the accounting stream holds {raw_keydowns} key-down(s) but the "
                f"hook counted only {captured_keydown_count}; a routine has "
                f"passed a stream that does not belong to this capture window"
            )
        filtered, repeats_removed = exclude_auto_repeat_with_count(accounting_stream)
        anomalies.extend(
            check_auto_repeat_accounting(
                raw_keydowns, repeats_removed, count_keydowns(filtered)
            )
        )
    return evaluate_epoch_integrity(
        seqs=seqs,
        raw_click_count=raw_click_count,
        singles=singles,
        doubles=doubles,
        captured_keydown_count=captured_keydown_count,
        computed_from_count=computed_from_count,
        expected_first_seq=expected_first_seq,
        feature_anomalies=anomalies,
    )


# Removes the Enter keypress that terminated a console prompt.
# Takes a key event list; returns a new list with 'enter' events dropped.
#
# The typing routines use input() to know when the operator has finished, so
# the Enter that submits the prompt is captured along with the paragraph. Left
# in, it adds a phantom character AND — much worse — extends the first-to-last
# keystroke span by however long the operator paused before reaching for it,
# which depresses the computed WPM and could fail the gate for a reason that
# has nothing to do with the sensor. Enter is not part of any supplied fixture
# text, so dropping it is unambiguous.
def drop_prompt_enter(events):
    return [e for e in events if e.key != "enter"]


# Returns the primary screen size in physical pixels.
# Takes nothing; returns (w, h).
#
# Delegates to the platform helper so this script and the Phase 1 agent read
# the screen the same way. Meaningful only after enable_dpi_awareness().
def screen_size():
    return get_physical_screen_size()


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


# Computes percentage error of a measured value against a manual one.
# Takes the measured and manual values; returns a float percentage.
# Returns 0.0 when both are zero, and infinity when only the manual value is
# zero — an "error" against a zero baseline is undefined, and returning 0
# there would let a real miscount pass the gate.
def percent_error(measured, manual):
    if manual == 0:
        return 0.0 if measured == 0 else float("inf")
    return abs(measured - manual) / abs(manual) * 100.0


# Prints one gate line and reports whether it passed.
# Takes a label, the measured value, the manual value and a unit string;
# returns True if within GATE_TOLERANCE_PCT, else False.
def report_tolerance(label, measured, manual, unit=""):
    error = percent_error(measured, manual)
    passed = error <= GATE_TOLERANCE_PCT
    status = "PASS" if passed else "FAIL"
    shown = "inf" if error == float("inf") else f"{error:5.2f}%"
    print(f"  [{status}] {label:<34} measured={measured:>9.2f}{unit}  "
          f"manual={manual:>9.2f}{unit}  error={shown}")
    return passed


# Prints one exact-match line and reports whether it passed.
# Takes a label, the measured value and the expected value; returns a bool.
# Used for the reconciliation identities, which are exact and have no
# tolerance at all.
def report_exact(label, measured, expected):
    passed = measured == expected
    status = "PASS" if passed else "FAIL"
    print(f"  [{status}] {label:<34} got={measured!r:>16}  expected={expected!r}")
    return passed


# Waits for the operator to press Enter. Takes a prompt; returns nothing.
#
# EOFError is treated as an ordinary completion, and that is not defensive
# habit: R5 asks the operator to press Ctrl+Z, and Ctrl+Z is END-OF-FILE in a
# Windows console. It reaches this input() as EOFError, which uncaught is a
# crash inside the capture window of the routine that requested the keystroke.
# Measured by the operator on the first live R5 run, 2026-09-07 -- see the
# build_spec §09 note. The key is still seen by the low-level hook, which runs
# before console line discipline, so swallowing it here costs no measurement.
def wait(prompt):
    try:
        input(f"\n>>> {prompt}\n    Press Enter when ready... ")
    except EOFError:
        print("")


# Reads a positive float from the operator. Takes a prompt; returns a float.
# Re-asks on bad input rather than defaulting, because a silently defaulted
# stopwatch reading would corrupt the ground truth this whole script exists
# to keep independent.
def ask_float(prompt, allow_zero=False):
    while True:
        raw = input(f"    {prompt}: ").strip()
        try:
            value = float(raw)
        except ValueError:
            print("    Not a number — try again.")
            continue
        if value < 0:
            print("    Must not be negative — try again.")
            continue
        # A COUNT can honestly be zero; a stopwatch reading cannot. Rejecting
        # zero everywhere trapped an operator who really had performed nothing
        # in an unbreakable retry loop -- and the only way out was to type a
        # number they had not measured, corrupting the independent manual
        # ground truth this prompt exists to collect. Found by the §0.6
        # reviewer's degenerate-input sweep, 2026-09-07.
        #
        # Accepting zero is only half the fix. The caller must then REJECT the
        # run: with a zero ground truth every comparison in the routine passes
        # trivially (percent_error returns 0.0 for 0 vs 0), so a routine in
        # which nothing happened would otherwise report a clean PASS having
        # measured nothing at all. See routine_single_clicks / the burst
        # routine, which reject explicitly.
        if value == 0 and not allow_zero:
            print("    Must be greater than zero — try again.")
            continue
        return value


# ---------------------------------------------------------------------------
# Routines
# ---------------------------------------------------------------------------


# Runs the normal-paced typing routine and checks WPM.
# Takes the recorder; returns a list of booleans, one per gate check.
def routine_typing(recorder):
    print("\n" + "=" * 78)
    print("ROUTINE 1 — normal-paced typing")
    print("=" * 78)
    print(f"\nType this paragraph exactly, at a comfortable pace ({len(TEST_PARAGRAPH)} characters):\n")
    print(f"    {TEST_PARAGRAPH}\n")
    print("  Do NOT correct typos — if you mistype, keep going. A backspace")
    print("  invalidates the known character count and the run will be rejected.")
    print("  Start your stopwatch as you press the first key, stop it on the last.")

    wait("Ready to type? Focus this window, then start.")
    recorder.drain()
    wait("Type the paragraph now, then come back here.")

    key_events, _clicks, seqs, (enqueued_key_downs, _enqueued_clicks) = recorder.drain()
    stopwatch_s = ask_float("Stopwatch reading in seconds")

    kept, _repeats_removed = exclude_auto_repeat_with_count(key_events)
    filtered = drop_prompt_enter(kept)
    backspaces = sum(1 for e in filtered if e.is_down and e.key in ("backspace", "delete"))
    if backspaces:
        print(f"\n  REJECTED: {backspaces} backspace/delete press(es) detected.")
        print("  The known-character-count ground truth no longer holds. Re-run this routine.")
        return [False]

    captured_chars = count_character_keydowns(filtered)
    manual_chars = len(TEST_PARAGRAPH)

    # Hook-derived active time: the span from first to last keystroke.
    downs = [e for e in filtered if e.is_down]
    if len(downs) < 2:
        print("\n  REJECTED: fewer than two keystrokes captured.")
        return [False]
    hook_active_s = (downs[-1].t_ms - downs[0].t_ms) / 1000.0

    measured_wpm = compute_wpm([e.key for e in downs], hook_active_s)
    manual_wpm = (manual_chars / 5) / (stopwatch_s / 60)
    # Published for S-B's pace check. The HOOK-measured value, not the
    # stopwatch-derived one: S-B's burst figure is hook-measured too, so
    # comparing like with like keeps the operator's reaction time out of it.
    set_r1_comfortable_wpm(measured_wpm)

    print(f"\n  Captured {captured_chars} character keystrokes over "
          f"{hook_active_s:.2f}s (stopwatch: {stopwatch_s:.2f}s)")
    results = [
        report_tolerance("character count", captured_chars, manual_chars, ""),
        report_tolerance("active time", hook_active_s, stopwatch_s, "s"),
        report_tolerance("typing_wpm", measured_wpm, manual_wpm, ""),
    ]

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=0,
        singles=0,
        doubles=0,
        captured_keydown_count=enqueued_key_downs,
        computed_from_count=count_keydowns(key_events),
        accounting_stream=key_events,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the slow single-click routine.
# Takes the recorder and the double-click threshold; returns a list of bools.
def routine_single_clicks(recorder, double_click_ms):
    print("\n" + "=" * 78)
    print("ROUTINE 2 — 10 deliberate single clicks")
    print("=" * 78)
    print("\n  Left-click 10 times, at least 1 second apart, anywhere on screen.")
    print("  Count them out loud so the manual count is genuinely yours.")

    wait("Ready?")
    recorder.drain()
    wait("Perform the 10 single clicks now, then come back here.")

    _keys, clicks, seqs, (_enqueued_keys, enqueued_clicks) = recorder.drain()
    manual_count = ask_float("How many clicks did you actually perform", allow_zero=True)
    if manual_count == 0:
        print("\n  REJECTED: you performed no clicks, so there is no ground truth to")
        print("  compare against. This is not a sensor failure and not a gate result --")
        print("  the routine simply did not happen. Re-run it.")
        return [False]

    singles, doubles, anomalies = classify_clicks_with_integrity(clicks, double_click_ms)
    print(f"\n  Captured {len(clicks)} raw click events -> singles={singles}, doubles={doubles}")

    results = [
        report_tolerance("raw click count", len(clicks), manual_count),
        report_exact("singles", singles, int(manual_count)),
        report_exact("doubles", doubles, 0),
        # Against the HOOK-SIDE counter, not len(clicks). §07's reconciliation
        # is only evidence if its two sides come from different places: the
        # classifier consumed `clicks`, so `2*doubles + singles == len(clicks)`
        # is an identity of its own loop and cannot fail. Reproduced by the
        # §0.6 reviewer, 2026-09-07 — 10 clicks enqueued, 6 lost, and that line
        # still printed PASS. This is the THIRD time this exact tautology has
        # been found in this codebase; the sibling routine at S-A already had
        # it right, which is what made the inconsistency findable.
        report_exact("2*doubles + singles == raw", 2 * doubles + singles, enqueued_clicks),
        report_exact("hook enqueued == drained", enqueued_clicks, len(clicks)),
    ]

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=singles,
        doubles=doubles,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=NO_KEYBOARD_INPUT,
        feature_anomalies=anomalies,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the screen-corner click routine and checks heatmap binning.
# Takes the recorder; returns a list of bools.
def routine_heatmap(recorder):
    screen_w, screen_h = screen_size()
    print("\n" + "=" * 78)
    print("ROUTINE 3 — screen corner clicks (heatmap binning)")
    print("=" * 78)
    # Build Spec §09 dated note, 2026-09-07. The scope is stated to the operator
    # rather than left implicit, so a PASS here is not read as covering more
    # than it does.
    print("")
    print("  SCOPE: this routine covers CLICK binning only, matching")
    print("         HEATMAP_SOURCE_CLICKS_ONLY. Mouse MOVEMENT is not part of")
    print("         heatmap_grid and is not measured here. A PASS says clicks")
    print("         bin to the right cell; it says nothing about movement.")
    print(f"\n  Screen detected as {screen_w}x{screen_h} (physical pixels).")
    if not dpi_awareness_looks_correct():
        print("  WARNING: DPI awareness does not look correct. The reported screen size may")
        print("           be scaled while hook coordinates are physical, which makes every")
        print("           corner click bin wrongly. Do not trust this routine's result.")
    print("  Click ONCE in each corner, in this order, well inside the corner:")
    print("    1. top-left      -> expected cell 0")
    print("    2. top-right     -> expected cell 9")
    print("    3. bottom-left   -> expected cell 90")
    print("    4. bottom-right  -> expected cell 99")

    wait("Ready?")
    recorder.drain()
    wait("Perform the 4 corner clicks now, then come back here.")

    _keys, clicks, seqs, (_enqueued_keys, enqueued_clicks) = recorder.drain()
    expected_cells = [0, 9, 90, 99]

    if len(clicks) != 4:
        print(f"\n  REJECTED: expected exactly 4 clicks, captured {len(clicks)}.")
        return [False]

    results = []
    for click, expected in zip(clicks, expected_cells):
        # bin_cell() raises on a coordinate that would bin outside the grid,
        # and this is its only caller that has not already screened its input.
        # An uncaught ValueError here would abort the whole session and throw
        # away every routine already completed, so it is caught and reported as
        # a failed check like any other.
        try:
            cell = bin_cell(click.x_px, click.y_px, screen_w, screen_h)
        except ValueError as exc:
            print(f"  [FAIL] cell for ({click.x_px},{click.y_px}): {exc}")
            results.append(False)
            continue
        results.append(
            report_exact(f"cell for ({click.x_px},{click.y_px})", cell, expected)
        )

    grid, anomalies = build_heatmap_grid([c.xy for c in clicks], screen_w, screen_h)
    results.append(report_exact("sparse grid cell count", len(grid), 4))
    results.append(report_exact("off-screen anomalies", len(anomalies), 0))

    # This routine ran no integrity check at all until the Phase 0 review
    # pointed it out — the other five had one, which is what made the omission
    # easy to miss rather than obvious.
    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=len(clicks),
        doubles=0,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=NO_KEYBOARD_INPUT,
        feature_anomalies=anomalies,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the 10-rapid-double-clicks stress fixture (Build Spec §07).
# Takes the recorder and the double-click threshold; returns a list of bools.
def routine_stress_double_clicks(recorder, double_click_ms):
    print("\n" + "=" * 78)
    print("STRESS FIXTURE A — 10 double-clicks in under 2 seconds")
    print("=" * 78)
    print("\n  Double-click 10 times as fast as you comfortably can, keeping the")
    print("  mouse still in one spot rather than re-aiming between them.")
    print("  Build Spec §07 requires exactly: singles=0, doubles=10, from 20 raw events.")
    print(f"  Those counts are gated, AND so is the pace: under {BURST_ADVISORY_S:.0f}s.")
    print("  (§07 says 'under 2 seconds'. That is 10 clicks/second, was measured as not")
    print(f"   humanly reachable, and is NOT what is enforced. {BURST_ADVISORY_S:.0f}s is "
          f"{20 / BURST_ADVISORY_S:.1f} clicks/s,")
    print("   set so a trackpad can pass it as well as a mouse. See §07's dated notes.)")

    wait("Ready?")
    recorder.drain()
    wait("Fire the 10 rapid double-clicks now, then come back here.")

    _keys, clicks, seqs, (_enqueued_keys, enqueued_clicks) = recorder.drain()
    singles, doubles, anomalies = classify_clicks_with_integrity(clicks, double_click_ms)

    span_s = (clicks[-1].t_ms - clicks[0].t_ms) / 1000.0 if len(clicks) > 1 else 0.0
    rate = (len(clicks) / span_s) if span_s > 0 else 0.0
    print(f"\n  Captured {len(clicks)} raw click events over {span_s:.2f}s "
          f"({rate:.1f} clicks/s) -> singles={singles}, doubles={doubles}")
    # GATED since 2026-09-08, not advisory — the 2026-08-30 note's "the span was
    # never gated and still is not" is superseded for that half. The VALUE moved
    # 4.0 -> 15.0 on 2026-09-09 for hardware reachability across mouse and
    # trackpad; see BURST_ADVISORY_S, which records what that costs. The count
    # checks below are untouched by both changes and remain the real gate.
    if span_s > BURST_ADVISORY_S:
        print(f"  {span_s:.1f}s is slower than the {BURST_ADVISORY_S:.0f}s limit, which is")
        print("        deliberate-clicking speed. Re-run the fixture as a burst.")

    # `enqueued_clicks` is counted on the hook thread at the moment of the put;
    # `len(clicks)` is counted after draining. Reconciling against the second
    # one is a tautology -- classify_clicks() partitions exactly that list, so
    # 2*doubles + singles == len(clicks) holds by construction and cannot fail,
    # including in the "10 double-clicks performed, 1 recorded" case §07 wrote
    # this fixture for. The hook-side count is the only independent witness.
    results = [
        report_exact("raw click events captured", len(clicks), 20),
        report_exact("doubles", doubles, 10),
        report_exact("singles", singles, 0),
        report_exact("hook enqueued == drained", enqueued_clicks, len(clicks)),
        report_exact("2*doubles + singles == raw", 2 * doubles + singles, enqueued_clicks),
        report_exact(f"burst pace under {BURST_ADVISORY_S:.0f}s",
                     span_s <= BURST_ADVISORY_S, True),
    ]

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=enqueued_clicks,
        singles=singles,
        doubles=doubles,
        captured_keydown_count=0,
        computed_from_count=0,
        accounting_stream=NO_KEYBOARD_INPUT,
        feature_anomalies=anomalies,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the 60-character max-speed typing burst (Build Spec §07).
# Takes the recorder; returns a list of bools.
def routine_stress_typing_burst(recorder):
    burst_text = "asdfghjklasdfghjklasdfghjklasdfghjklasdfghjklasdfghjklasdfgh"
    print("\n" + "=" * 78)
    print("STRESS FIXTURE B — 60-character burst at maximum speed")
    print("=" * 78)
    print(f"\n  Type these {len(burst_text)} characters as fast as you physically can:\n")
    print(f"    {burst_text}\n")
    print("  Accuracy does not matter here — speed does.")
    print("  Do NOT correct typos — if you mistype, keep going. A backspace")
    print("  invalidates the known character count and the run will be rejected.")
    print("  This fixture exists to see whether rapid input drops events, so it")
    print("  must be FASTER than your comfortable pace in Routine 1.")

    wait("Ready?")
    recorder.drain()
    wait("Type the burst now, then come back here.")

    key_events, _clicks, seqs, (enqueued_key_downs, _enqueued_clicks) = recorder.drain()

    kept, _repeats_removed = exclude_auto_repeat_with_count(key_events)
    filtered = drop_prompt_enter(kept)

    # R1's protection, which this routine lacked until 2026-09-08. Measured
    # that day: the operator's count is of the VISIBLE line while
    # count_character_keydowns() counts backspace and delete as characters
    # (deliberately -- §06 puts them in typing_error_rate's denominator), so
    # the two agree only when nothing was corrected. The gap is exactly
    # 2 x backspaces, and one attempt reported 102 captured against 60 typed.
    backspaces = sum(
        1 for e in filtered if e.is_down and e.key in ("backspace", "delete")
    )
    if backspaces:
        print(f"\n  REJECTED: {backspaces} backspace/delete press(es) detected.")
        print("  The known-character-count ground truth no longer holds. Re-run this routine.")
        return [False]

    downs = [e for e in filtered if e.is_down]
    if len(downs) < 2:
        print("\n  REJECTED: fewer than two keystrokes captured, so there is no burst")
        print("  to measure. This is not a sensor failure and not a gate result -- the")
        print("  routine simply did not happen. Re-run it.")
        return [False]

    captured = count_character_keydowns(filtered)
    # The KNOWN length of the supplied text, exactly as R1 uses
    # len(TEST_PARAGRAPH). Until 2026-09-08 this was an operator eyeball count,
    # which is both the wrong quantity (above) and no minimum at all: a
    # 2-character burst reported 2 vs 2 and PASSED 3/3 over 0.13s. Against 60
    # -- §07's own figure, so nothing is invented here -- 2 characters is a
    # 96.7% error and the minimum length falls out of the comparison.
    expected_chars = len(burst_text)

    span_s = (downs[-1].t_ms - downs[0].t_ms) / 1000.0
    burst_wpm = compute_wpm([e.key for e in downs], span_s)
    baseline_wpm = r1_comfortable_wpm()

    print(f"\n  Captured {captured} character keystrokes over {span_s:.2f}s "
          f"({len(key_events)} raw events before auto-repeat filtering)")
    print(f"  Burst pace: {burst_wpm:.2f} WPM"
          + (f"   R1 comfortable pace: {baseline_wpm:.2f} WPM"
             if baseline_wpm is not None else "   R1 pace: NOT MEASURED"))

    results = [
        report_tolerance("captured character count", captured, expected_chars),
        report_exact("hook enqueued == drained", enqueued_key_downs, count_keydowns(key_events)),
    ]

    # §07 says "at maximum physical speed" and names no number, so the bar is
    # the operator's OWN comfortable pace from R1 rather than an invented
    # span. Measured 2026-09-08: this fixture ran at ~25 WPM against the same
    # operator's 49.94 WPM in R1 and still passed, which is a "stress" fixture
    # applying half the load of the leisurely one. Approved by the user.
    if baseline_wpm is None:
        print("  NOTE: R1 produced no pace baseline this run, so 'faster than")
        print("        comfortable' cannot be evaluated. A check that cannot be")
        print("        evaluated has not been satisfied, so this FAILS rather")
        print("        than being skipped. Run the full gate, not --only S-B.")
        results.append(False)
    else:
        results.append(
            report_exact("burst faster than R1's pace", burst_wpm > baseline_wpm, True)
        )

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=0,
        singles=0,
        doubles=0,
        captured_keydown_count=enqueued_key_downs,
        computed_from_count=count_keydowns(key_events),
        accounting_stream=key_events,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the 3-second held-key fixture (Build Spec §07).
# Takes the recorder; returns a list of bools.
#
# This fixture does double duty: it proves auto-repeat never inflates the WPM
# count, and its stopwatch-timed hold is the only manual ground truth
# available for keyboard_latency_ms.
def routine_stress_held_key(recorder):
    print("\n" + "=" * 78)
    print("STRESS FIXTURE C — one key held for 3 seconds")
    print("=" * 78)
    print("\n  Press and HOLD the 'a' key for about 3 seconds, then release.")
    print("  Time the hold with your stopwatch as accurately as you can.")
    print("  Windows will fire ~30 repeat key-downs per second; all but the")
    print("  first must be discarded, or one physical press reads as ~12 words.")

    wait("Ready?")
    recorder.drain()
    wait("Hold the key for ~3 seconds now, then come back here.")

    key_events, _clicks, seqs, (enqueued_key_downs, _enqueued_clicks) = recorder.drain()
    stopwatch_s = ask_float("Stopwatch reading for the hold, in seconds")

    # Do NOT reassign key_events here. `enqueued_key_downs` was counted on the
    # hook thread and includes the Enter that submitted the prompt above;
    # reconciliation compares the two RAW streams, so the drained list has to
    # stay raw. Feature computation works from a separate name, exactly as the
    # other routines do. Reassigning made the two sides differ by exactly one
    # Enter and raised sensor_integrity_flag on a healthy sensor, every run.
    typed_events = drop_prompt_enter(key_events)
    raw_downs = count_keydowns(typed_events)
    filtered, repeats_removed = exclude_auto_repeat_with_count(typed_events)
    filtered_downs = count_keydowns(filtered)

    presses, anomalies, _still_held = find_key_press_pairs(filtered)
    latency_ms = compute_keyboard_latency_ms(filtered)

    # Unfiltered WPM, purely to show the size of the bug being prevented.
    unfiltered_wpm = compute_wpm([e.key for e in typed_events if e.is_down], stopwatch_s)
    filtered_wpm = compute_wpm([e.key for e in filtered if e.is_down], stopwatch_s)

    print(f"\n  Raw key-downs captured: {raw_downs}   after auto-repeat filtering: {filtered_downs}")
    print(f"  WPM if repeats were NOT filtered: {unfiltered_wpm:.1f}   filtered: {filtered_wpm:.1f}")

    # NOTE ON WHAT IS AND IS NOT GATED HERE.
    # The §07 fixture is a 3-second hold, and its purpose is auto-repeat
    # exclusion, which is checked exactly: one physical press, one pair.
    # Dwell is reported but NOT gated at +/-5% on this fixture, because 5% of
    # 3000ms is 150ms — inside human stopwatch reaction time, so the tolerance
    # would be tighter than the precision of the ground truth it is compared
    # against, and the check would measure the operator's reflexes rather than
    # the sensor. keyboard_latency_ms is gated on the longer hold in
    # routine_keyboard_latency() instead, where the window is wide enough to
    # mean something. The fixture itself is unchanged from what §07 specifies.
    dwell_error = percent_error(latency_ms, stopwatch_s * 1000.0)
    print(f"  dwell measured {latency_ms:.0f}ms vs stopwatch {stopwatch_s * 1000.0:.0f}ms "
          f"({dwell_error:.2f}% — informational, not gated; see routine_keyboard_latency)")

    results = [
        report_exact("physical presses after filtering", filtered_downs, 1),
        report_exact("completed press pairs", len(presses), 1),
    ]
    if raw_downs <= 1:
        print("  NOTE: no auto-repeat events were captured at all — either the key")
        print("        was tapped rather than held, or repeat is disabled. Re-run it.")
        results.append(False)

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=0,
        singles=0,
        doubles=0,
        # Was filtered_downs on BOTH sides — the identical tautology the first
        # review flagged elsewhere, which survived here because this routine
        # was fixed by hand rather than by the same rule as the others.
        captured_keydown_count=enqueued_key_downs,
        computed_from_count=count_keydowns(key_events),
        accounting_stream=key_events,
        feature_anomalies=anomalies,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the Ctrl-held shortcut routine.
# Takes the recorder; returns a list of booleans, one per gate check.
#
# Build Spec §09 dated note, 2026-09-07. §09 three stress fixtures all hold a
# single ordinary key; none covers a MODIFIER held across several commands,
# which is ordinary participant behaviour. Three things happen at once here
# and no other routine produces the combination:
#
#   1. Windows auto-repeats the held Ctrl (~30/s) for as long as it is down,
#      so a five-second hold generates ~150 key-downs from ONE physical press.
#   2. The letter presses interleave BETWEEN those repeats, so the repeated
#      key-downs are not consecutive. A filter collapsing only ADJACENT
#      duplicates would pass every other fixture and fail here.
#   3. Each Ctrl+letter key-DOWN arrives as an ASCII control character while
#      its key-UP arrives as the plain letter, so the two halves of one
#      physical press only pair after normalisation.
#
# If any of that goes wrong the failure is silent and looks like data: the
# participant appears to have typed a burst of characters they never typed.
# A continuously held modifier is NORMAL and must never raise
# sensor_integrity_flag.
#
# THE LETTERS ARE A TEST-HARNESS CONSTRAINT, NOT A STATEMENT ABOUT GUARDIANX.
#
# This routine asked for A, C, V, Z until 2026-09-07. Three console facts were
# then measured on a real operator console, and not one of them is a property
# of the sensor:
#
#   Ctrl+C cancels a pending console read. Even with SIGINT ignored, Windows
#          still cancels it -- a zero-length read, surfacing as EOFError -- so
#          the capture window closed AT THE C: 2 chords of 4, the operator
#          never reaching V or Z. Ignoring a signal does not reopen a read the
#          console has already closed.
#   Ctrl+Z is end-of-file, so it ends the read as well.
#   Ctrl+V is console PASTE. With an empty clipboard there is nothing to
#          observe; with a full one it injects text nobody typed. Neither is a
#          measurement, and stuffing the clipboard to manufacture one would put
#          fabricated characters into a validation run.
#
# This routine's capture window IS a blocking input(), so those keys cannot be
# used HERE. A, X and E were measured on the same console and all three arrive
# intact, with Ctrl reading as one physical press and zero phantom characters.
#
# NOTHING ABOUT THE DEPLOYED AGENT CHANGES, and nothing here special-cases a
# key. Ctrl+C and Ctrl+V remain fully supported and fully detectable:
# normalize_key_name() resolves the whole 0x01-0x1A range, so a participant's
# real Ctrl+C or Ctrl+V is still a chord, still counted as a keystroke by §07's
# reconciliation, and still excluded from typing_wpm and keyboard_latency_ms.
# That guarantee is pinned by tests on the PRODUCTION path, which no edit to
# this file can reach: the A-Z sweep in test_keystrokes.py and the a/c/v/z
# collector parametrisation in test_collector.py, which drives the real queue.
#
# §09 requires "a MODIFIER held across several commands" and names no letters,
# so A/X/E exercise exactly the contract A/C/V/Z did. They are safe
# REPRESENTATIVES, not a reduced claim.
def routine_ctrl_shortcuts(recorder):
    print("")
    print("=" * 78)
    print("ROUTINE 5 — Ctrl held across several shortcuts")
    print("=" * 78)
    print("")
    print("  Press and HOLD the Ctrl key, and keep holding it throughout.")
    print("  While still holding Ctrl, press and release each of these once:")
    print("      A , then X , then E")
    print("  THEN release Ctrl, and only then press Enter.")
    print("")
    print("  Do not release Ctrl between the letters - holding it is the point.")
    print("  Windows fires ~30 Ctrl repeats per second the whole time; all but")
    print("  the first must be discarded, and none of the three shortcuts may be")
    print("  counted as a typed character.")

    wait("Ready?")
    recorder.drain()
    wait("Perform the three shortcuts now, then come back here.")

    key_events, _clicks, seqs, (enqueued_key_downs, _enqueued_clicks) = recorder.drain()

    # key_events must stay raw: it is reconciled against the hook-side counter,
    # which also saw the Enter that submitted the prompt. Same reason as
    # routine_stress_held_key.
    typed_events = drop_prompt_enter(key_events)
    raw_downs = count_keydowns(typed_events)
    filtered, repeats_removed = exclude_auto_repeat_with_count(typed_events)
    filtered_downs = count_keydowns(filtered)

    presses, anomalies, still_held = find_key_press_pairs(filtered)
    chord_downs = sum(1 for e in filtered if e.is_down and e.is_chord)
    ctrl_downs = sum(
        1 for e in filtered if e.is_down and e.key in ("ctrl", "ctrl_l", "ctrl_r")
    )
    # The whole point: none of this may reach typing_wpm numerator.
    phantom_chars = count_character_keydowns(filtered)

    print("")
    print(f"  Raw key-downs captured: {raw_downs}   after filtering: "
          f"{filtered_downs}   (repeats removed: {repeats_removed})")
    print(f"  Chord presses detected: {chord_downs}   Ctrl physical presses: {ctrl_downs}")
    print(f"  Characters counted toward typing_wpm: {phantom_chars}  (must be 0)")

    results = [
        report_exact("characters counted toward WPM (phantom typing)", phantom_chars, 0),
        report_exact("Ctrl+letter chords detected", chord_downs, 3),
        report_exact("Ctrl counted as one physical press", ctrl_downs, 1),
    ]
    # Attributed to CTRL specifically. `raw_downs > filtered_downs` only says
    # SOME key repeated, and R5's whole subject is a held MODIFIER: a run where
    # the operator leaned on a letter and tapped Ctrl would satisfy the loose
    # form while measuring nothing this routine exists for. Found by the §0.6
    # reviewer, 2026-09-07.
    ctrl_downs_raw = sum(
        1 for e in typed_events
        if e.is_down and e.key in ("ctrl", "ctrl_l", "ctrl_r")
    )
    ctrl_repeats_removed = ctrl_downs_raw - ctrl_downs
    print(f"  Ctrl auto-repeats removed: {ctrl_repeats_removed}  (must be > 0)")
    if ctrl_repeats_removed <= 0:
        print("  NOTE: no CTRL auto-repeat was captured at all - either Ctrl was")
        print("        tapped rather than held, or key repeat is disabled. Re-run.")
        results.append(False)
    # A short chord count can be a console artefact rather than a sensor
    # fault, and the two must not look alike to the operator. MEASURED
    # 2026-09-07: Ctrl+C cancels a pending console read even with SIGINT
    # ignored, so the capture window closed at the C and the routine saw 2 of
    # 4. Ctrl+C and Ctrl+Z are no longer instructed for exactly that reason --
    # but an operator can still press one out of habit, so the explanation
    # stays.
    if 0 < chord_downs < 3:
        print("  NOTE: only some of the three shortcuts were captured. If the")
        print("        prompt above returned by itself -- before you pressed")
        print("        Enter -- the console ended the read and closed this")
        print("        window early. Ctrl+C cancels a console read and Ctrl+Z")
        print("        is end-of-file, so a stray one of those does it. That is")
        print("        a console artefact, not a sensor fault. Redo R5 using")
        print("        A, X and E only, and press Enter yourself after")
        print("        releasing Ctrl.")
    # Read the unclosed press out of the ANOMALIES, not out of still_held.
    # find_key_press_pairs() is called here without window_end_ms, so carrying
    # is not configured -- in that mode an unclosed press is appended to
    # anomalies and still_held is returned EMPTY, always. `if still_held:` was
    # therefore dead code: the case was caught (via sensor_integrity_flag) but
    # this operator-facing message never printed, so the operator saw a sensor
    # fault rather than "you did not let go of Ctrl". Found 2026-09-07 when a
    # §0.6 mutation of the dead branch survived the suite.
    unreleased = [a for a in anomalies if "still held at end of window" in a]
    if unreleased:
        print("  NOTE: a key was still held when you returned - Ctrl was not")
        print("        released before you came back here. Re-run it.")
        for reason in unreleased:
            print(f"        {reason}")
        results.append(False)

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=0,
        singles=0,
        doubles=0,
        captured_keydown_count=enqueued_key_downs,
        computed_from_count=count_keydowns(key_events),
        accounting_stream=key_events,
        feature_anomalies=anomalies,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# Runs the long-hold routine that gates keyboard_latency_ms.
# Takes the recorder; returns a list of booleans, one per gate check.
#
# Separate from the §07 3-second fixture on purpose. §07's fixture exists to
# prove auto-repeat exclusion and is left exactly as specified; this one exists
# to give keyboard_latency_ms a manual ground truth whose precision is better
# than the tolerance being applied to it. At a 10-second hold, +/-5% is a
# 500ms window, comfortably outside stopwatch reaction error.
def routine_keyboard_latency(recorder):
    hold_target_s = 10
    print("\n" + "=" * 78)
    print("ROUTINE 4 — long key hold (keyboard_latency_ms gate)")
    print("=" * 78)
    print(f"\n  Press and HOLD the 'a' key for about {hold_target_s} seconds, then release.")
    print("  Time it with your stopwatch: start as you press, stop as you release.")
    print(f"  A {hold_target_s}s hold gives a +/-5% window of "
          f"{hold_target_s * 1000 * 0.05:.0f}ms, which is wider than stopwatch")
    print("  reaction error — so a failure here means the sensor, not your thumb.")

    wait("Ready?")
    recorder.drain()
    wait(f"Hold the key for ~{hold_target_s} seconds now, then come back here.")

    key_events, _clicks, seqs, (enqueued_key_downs, _enqueued_clicks) = recorder.drain()
    stopwatch_s = ask_float("Stopwatch reading for the hold, in seconds")

    # See the note in routine_stress_held_key: key_events must stay raw so it
    # still matches the hook-side count it is reconciled against.
    typed_events = drop_prompt_enter(key_events)
    filtered, _repeats_removed = exclude_auto_repeat_with_count(typed_events)
    presses, anomalies, _still_held = find_key_press_pairs(filtered)
    latency_ms = compute_keyboard_latency_ms(filtered)

    print(f"\n  Raw key-downs: {count_keydowns(typed_events)}  "
          f"after auto-repeat filtering: {count_keydowns(filtered)}")

    results = [
        report_exact("physical presses after filtering", count_keydowns(filtered), 1),
        report_exact("completed press pairs", len(presses), 1),
        report_tolerance("keyboard_latency_ms (dwell)", latency_ms, stopwatch_s * 1000.0, "ms"),
    ]

    integrity = evaluate_routine_integrity(
        recorder,
        seqs=seqs,
        raw_click_count=0,
        singles=0,
        doubles=0,
        captured_keydown_count=enqueued_key_downs,
        computed_from_count=count_keydowns(key_events),
        accounting_stream=key_events,
        feature_anomalies=anomalies,
    )
    results.append(report_exact("sensor_integrity_flag", integrity.flag, False))
    for reason in integrity.reasons:
        print(f"        ! {reason}")
    return results


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


# Mirrors everything printed to a transcript file, so the operator never has to
# copy results out of a console window by hand.
#
# It tees sys.stdout only, which is exactly the right scope: what the operator
# TYPES during a routine is echoed by the console driver, not written through
# sys.stdout, so it cannot land in this file. The routines themselves print
# counts and derived numbers only, never key identities — so the transcript
# holds measurements, never keystroke content. That distinction is the whole
# of Agent Briefing §4 and must not be softened for convenience.
class _Transcript:
    def __init__(self, stream, path):
        self._stream = stream
        self._file = open(path, "w", encoding="utf-8")

    def write(self, text):
        self._stream.write(text)
        self._file.write(text)
        return len(text)

    def flush(self):
        self._stream.flush()
        self._file.flush()

    def close(self):
        self._file.close()


# The routines in gate order, each with a stable code the operator can name.
# Build Spec §09 requires ALL of them for a gate result; the codes exist so a
# single botched routine can be re-run on its own instead of costing the
# operator the others. R5 was added 2026-09-07 (§09 dated note) - do not
# hardcode the count anywhere, use len(ALL_CODES).
ROUTINE_SPECS = [
    ("R1", "normal-paced typing", lambda rec, dc: routine_typing(rec)),
    ("R2", "10 deliberate single clicks", lambda rec, dc: routine_single_clicks(rec, dc)),
    ("R3", "screen corner clicks", lambda rec, dc: routine_heatmap(rec)),
    ("R4", "long key hold (latency gate)", lambda rec, dc: routine_keyboard_latency(rec)),
    ("R5", "Ctrl held across shortcuts", lambda rec, dc: routine_ctrl_shortcuts(rec)),
    ("S-A", "10 rapid double-clicks", lambda rec, dc: routine_stress_double_clicks(rec, dc)),
    ("S-B", "60-character burst", lambda rec, dc: routine_stress_typing_burst(rec)),
    ("S-C", "3-second held key", lambda rec, dc: routine_stress_held_key(rec)),
]

ALL_CODES = [code for code, _label, _call in ROUTINE_SPECS]


# Asks the operator what to do with the routine that just finished.
# Takes the routine code, and how many of its checks passed out of how many;
# returns one of "continue", "redo", "keep" or "abort".
#
# This prompt exists because the first real operator run lost four minutes of
# correct work: routine 3 rejects outright on a fifth click, and the only
# recovery was Ctrl+C and re-running all seven from the start. Operator error
# in one routine says nothing about the six around it, so it must not cost
# them. A redo discards only the attempt it replaces.
def ask_after_routine(code, passed, total):
    if passed == total:
        prompt = (f"\n>>> {code} complete - {passed}/{total} checks passed.\n"
                  f"    [Enter] continue   [r] redo {code}   [a] stop here\n    > ")
        accepted = {"": "continue", "c": "continue", "r": "redo", "a": "abort"}
    else:
        prompt = (f"\n>>> {code} complete - {total - passed} of {total} checks FAILED.\n"
                  f"    [Enter] redo {code} (recommended)   [k] keep this result and go on"
                  f"   [a] stop here\n    > ")
        accepted = {"": "redo", "r": "redo", "k": "keep", "a": "abort"}
    while True:
        choice = accepted.get(input(prompt).strip().lower())
        if choice is not None:
            return choice
        print("    Not one of the options - try again.")


# Runs every Phase 0 routine and prints the overall gate verdict.
# Takes nothing; returns 0 if the gate passed, 1 if it did not.
def main():
    parser = argparse.ArgumentParser(
        description="GuardianX Phase 0 sensor validation",
        epilog="With no arguments this runs all seven routines, which is what a "
               "gate result requires. --only re-runs named routines on their own "
               "and is explicitly NOT a gate result.",
    )
    parser.add_argument(
        "--only", nargs="+", metavar="CODE",
        help=f"run only these routines, e.g. --only R3. One of: {', '.join(ALL_CODES)}",
    )
    args = parser.parse_args()

    selected = ALL_CODES
    if args.only:
        wanted = [c.strip().upper() for c in args.only]
        unknown = [c for c in wanted if c not in ALL_CODES]
        if unknown:
            parser.error(f"unknown routine code(s): {', '.join(unknown)}. "
                         f"Valid codes: {', '.join(ALL_CODES)}")
        # Keep gate order regardless of the order they were typed in.
        selected = [c for c in ALL_CODES if c in wanted]

    is_partial = selected != ALL_CODES
    # A partial run must never overwrite a full run's transcript: the file name
    # is the only thing distinguishing "the gate result" from "I rechecked one
    # routine", and a reviewer reading the wrong one would be reading a claim
    # nobody made.
    name = "phase0_partial_results.txt" if is_partial else "phase0_gate_results.txt"
    transcript_path = Path.home() / ".guardianx" / name
    transcript_path.parent.mkdir(parents=True, exist_ok=True)
    tee = _Transcript(sys.stdout, transcript_path)
    sys.stdout = tee
    try:
        return _run(transcript_path, selected, is_partial)
    finally:
        sys.stdout = tee._stream
        tee.close()


def _run(transcript_path, selected, is_partial):
    # Cleared per run. S-B reads R1's measured pace through module state, and a
    # second _run() in one interpreter (every test that drives the loop) must
    # not inherit the previous run's baseline.
    set_r1_comfortable_wpm(None)

    # Must happen before anything reads a screen dimension: Windows caches the
    # process's DPI awareness at first use, so setting it later succeeds
    # without changing values already handed out.
    dpi_ok = enable_dpi_awareness()
    double_click_ms = get_double_click_ms()
    screen_w, screen_h = screen_size()

    print("=" * 78)
    print("GuardianX Phase 0 — sensor validation")
    print("=" * 78)
    print(f"  Screen              : {screen_w}x{screen_h} physical px")
    print(f"  DPI awareness       : {'enabled' if dpi_ok else 'FAILED TO SET'}"
          f"  (metrics look correct: {dpi_awareness_looks_correct()})")
    print(f"  OS double-click time: {double_click_ms} ms")
    print(f"  Gate tolerance      : +/-{GATE_TOLERANCE_PCT}%")
    print(f"  Routines this run   : {', '.join(selected)}"
          f"{'  (PARTIAL — not a gate result)' if is_partial else ''}")
    print("\n  This window must keep keyboard focus for typing routines.")
    print("  After each routine you can redo just that one — a mistake in one")
    print("  routine never costs you the others.")
    # Stated precisely rather than reassuringly. This script does hold key
    # identity in memory for the duration of a routine, because counting
    # characters and excluding modifiers requires knowing which key was
    # pressed. What it does NOT do is write any of it to disk or transmit it
    # anywhere — nothing here persists a keystroke. The shipped agent sends
    # only derived metrics, per Agent Briefing §4.
    print("  Key identity is held in memory during a routine so characters can be")
    print("  counted and modifiers excluded. Nothing typed is written to disk or sent")
    print("  anywhere by this script.")

    specs = [s for s in ROUTINE_SPECS if s[0] in selected]
    results_by_code = {}
    attempts_by_code = {}
    stopped_early = False

    # R5 tells the operator to press Ctrl+C, and the gate's own banner tells
    # them to keep this window focused. Following both instructions raised
    # KeyboardInterrupt and ENDED THE SITTING at R5 -- measured by the operator
    # on the first live run, 2026-09-07, with every earlier routine already
    # paid for. Ignoring SIGINT for the duration of the routine loop is what
    # makes an instructed keystroke stop being fatal.
    #
    # This removes no escape route. `[a] stop here` after every routine is the
    # clean stop, and it prints a verdict; Ctrl+C never did. The handler is
    # restored in the same finally that stops the recorder, so nothing outside
    # this loop -- including a later re-run in the same interpreter -- inherits
    # an ignored SIGINT. signal.signal() is main-thread-only, and this is the
    # main thread: the hooks run on their own.
    previous_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    recorder = EventRecorder()
    recorder.start()
    try:
        for code, _label, call in specs:
            while True:
                attempts_by_code[code] = attempts_by_code.get(code, 0) + 1
                attempt = attempts_by_code[code]
                if attempt > 1:
                    print(f"\n>>> Re-running {code} — attempt {attempt}. "
                          f"The previous attempt is discarded, not averaged in.")
                # A defect in the gate tool must cost ONE routine, never the whole
                # sitting. Until 2026-09-07 an exception here propagated out of the
                # loop and discarded every routine already completed, with a raw
                # traceback in place of the tool's own [FAIL] + re-run flow -- roughly
                # ten operator minutes destroyed by a tool bug. Found by the §0.6
                # reviewer after a guard of mine crashed on an ordinary operator
                # mistake. This is NOT the banned silenced exception: it is printed in
                # full, the routine is recorded as failed, and the run continues.
                try:
                    outcome = call(recorder, double_click_ms)
                except Exception as exc:  # noqa: BLE001 - reported in full, never hidden
                    import traceback

                    print(f"\n  !! ROUTINE {code} CRASHED: {type(exc).__name__}: {exc}")
                    print("     This is a fault in the gate TOOL, not in your sensor and")
                    print("     not something you did. The routine is recorded as FAILED;")
                    print("     the routines you already completed are safe.")
                    traceback.print_exc(file=sys.stdout)
                    outcome = [False]
                # Assignment, never append: a redo replaces its own attempt so
                # a failed first try cannot linger in the final tally.
                results_by_code[code] = outcome
                choice = ask_after_routine(code, sum(1 for r in outcome if r), len(outcome))
                if choice == "redo":
                    continue
                if choice == "abort":
                    stopped_early = True
                break
            if stopped_early:
                break
    except KeyboardInterrupt:
        # Kept as a backstop, and it is no longer the Ctrl+C path: SIGINT is
        # ignored above, so an interrupt reaching here came from somewhere else
        # entirely. It must still not look like a verdict.
        stopped_early = True
        print("\n\n  Interrupted.")
    finally:
        recorder.stop()
        signal.signal(signal.SIGINT, previous_sigint)

    results = [r for code in ALL_CODES if code in results_by_code for r in results_by_code[code]]
    passed = sum(1 for r in results if r)
    total = len(results)
    redone = {c: n for c, n in attempts_by_code.items() if n > 1}

    print("\n" + "=" * 78)
    print(f"PHASE 0: {passed}/{total} checks passed "
          f"({len(results_by_code)} of {len(ALL_CODES)} routines run)")
    print("=" * 78)
    if redone:
        print("  Re-run by the operator: "
              + ", ".join(f"{c} x{n}" for c, n in sorted(redone.items())))
        print("  (Only the final attempt of each counts. Operator error is not sensor error.)")

    ran_everything = len(results_by_code) == len(ALL_CODES) and not stopped_early
    if not ran_everything or is_partial:
        missing = [c for c in ALL_CODES if c not in results_by_code]
        print(f"\n  NOT A GATE RESULT — Build Spec §09 requires all {len(ALL_CODES)} routines in one run.")
        if missing:
            print(f"  Not run: {', '.join(missing)}")
        if is_partial:
            print("  This was a --only run. Re-run with no arguments for the real gate.")
        print(f"\nResults saved to: {transcript_path}")
        return 1

    if passed == total:
        print("Gate PASSED. Record these numbers in PHASE_LOG.md.")
        # §09 dated note 2026-09-07: what a PASS does and does not cover.
        print("")
        print("  SCOPE OF THIS PASS, so it is not read as more than it is:")
        print("    * heatmap coverage is CLICKS ONLY (R3). Mouse movement is not")
        print("      part of heatmap_grid and was not measured.")
        print("    * every keyboard routine also asserted §07 auto-repeat")
        print("      accounting: raw - removed == filtered.")
        print("    * these are +/-5% ABSOLUTE comparisons against operator ground")
        print("      truth. Any future relational check (e.g. a 2:1 weight ratio)")
        print("      is RELATIONAL coverage and is NOT a substitute for one.")
        print(f"\nResults saved to: {transcript_path}")
        return 0
    print("Gate FAILED. Do not proceed to Phase 1 — see the FAIL lines above.")
    print(f"\nResults saved to: {transcript_path}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
