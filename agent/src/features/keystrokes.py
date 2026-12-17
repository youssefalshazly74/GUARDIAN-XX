"""Keystroke-list preparation and keyboard timing (Build Spec §06, §07).

Everything keyboard-derived — typing_wpm, typing_error_rate, and
keyboard_latency_ms — depends on one thing happening first: OS auto-repeat
key-down events have to be removed. Windows fires repeated key-down events for
a held key at roughly 30/second, so a key held for two seconds looks like ~60
keystrokes, which is ~12 words, from a single physical press. Left in, that
inflates WPM enormously and drags keyboard latency toward zero.

A NOTE ON THE MECHANISM, because it differs from the Build Spec's wording
-------------------------------------------------------------------------
Build Spec §07 says to detect auto-repeat by "check[ing] the repeat flag in
the raw OS message (bit 30 of lParam on the Win32 low-level keyboard hook)".
Bit 30 of lParam is the previous-key-state bit, and it is real — but it is a
property of the WM_KEYDOWN message delivered to a *window procedure*. A
WH_KEYBOARD_LL hook does not receive that lParam; it receives a pointer to a
KBDLLHOOKSTRUCT, whose `flags` field carries only LLKHF_EXTENDED,
LLKHF_INJECTED, LLKHF_LOWER_IL_INJECTED, LLKHF_ALTDOWN and LLKHF_UP. There is
no previous-key-state bit in that struct.

The spec's *intent* is unambiguous and is implemented exactly: "drop anything
but the first key-down of a held key. Only the up/down pair from an actual
physical press-and-release counts." The mechanism used to achieve it here is
key-state tracking — a key-down for a key already held down is, by definition,
a repeat. An explicit `is_repeat` flag is still honoured when the capture layer
can supply one, so both routes converge on the same result.

See PHASE_LOG.md and REVIEW_LOG.md for this being raised as a Build Spec
correction rather than silently worked around.
"""

from dataclasses import dataclass

# Keys excluded from the WPM character count (Build Spec §07's MODIFIER_KEYS).
#
# WHY THIS SET IS WHAT IT IS — decided by the user on 2026-08-29, not by the
# implementer. Build Spec §07's formula filters MODIFIER_KEYS but the spec
# never defines the set anywhere, and the choice re-values every WPM number in
# a dataset that trains a model exactly once. Escalated per Agent Briefing §6
# and resolved as: exclude everything that produces no character, not merely
# the four literal modifier keys.
#
# The reason a narrow "true modifiers only" reading was rejected: WPM means
# characters per minute, and under the narrow set a participant who spent
# thirty seconds arrowing around a document registered as typing that whole
# time. Navigation is not typing.
#
# DELIBERATELY STILL COUNTED as characters:
#   - backspace and delete, because Build Spec §06 puts them in
#     typing_error_rate's "total keystrokes" denominator, so the spec
#     demonstrably treats them as real keystrokes;
#   - space and enter, which do produce characters.
#
# Names are lowercase and match pynput's Key enum naming.
MODIFIER_KEYS = frozenset(
    {
        # True modifiers.
        "shift", "shift_l", "shift_r",
        "ctrl", "ctrl_l", "ctrl_r",
        "alt", "alt_l", "alt_r", "alt_gr",
        "cmd", "cmd_l", "cmd_r",
        "caps_lock",
        # Navigation — the high-volume case that distorted WPM most.
        "up", "down", "left", "right",
        "home", "end", "page_up", "page_down",
        # Editing and mode keys that emit nothing.
        "insert", "tab", "esc", "menu",
        "num_lock", "scroll_lock", "pause", "print_screen",
        # Function keys.
        *(f"f{n}" for n in range(1, 21)),
        # Media keys, which emit no character either.
        "media_play_pause", "media_volume_mute", "media_volume_up",
        "media_volume_down", "media_previous", "media_next",
    }
)


# One keyboard event as it left the OS hook. `seq` is the monotonic sequence
# number the hook assigned at enqueue time (Build Spec §07) — gaps in it mean
# events were dropped between the OS and the buffer. `t_ms` is a monotonic
# millisecond timestamp. `is_repeat` is whatever explicit repeat flag the
# capture layer could supply, and is False when it could not supply one.
@dataclass(frozen=True)
class KeyEvent:
    seq: int
    t_ms: float
    key: str
    is_down: bool
    is_repeat: bool = False
    # True when this event was a Ctrl+letter chord, whose key name arrived as
    # an ASCII control character and was normalised to its letter. Build Spec
    # §06's dated note of 2026-09-05 excludes chords from typing_wpm's
    # numerator: copy, paste, save and undo are commands, not typed
    # characters. Everything that counts KEYSTROKES rather than characters —
    # count_keydowns(), §07's reconciliation, typing_error_rate's denominator
    # — still counts them.
    is_chord: bool = False


# One completed physical key press: a key-down paired with its key-up.
# `dwell_ms` is up time minus down time, which is the keyboard_latency_ms
# input from Build Spec §06.
@dataclass(frozen=True)
class KeyPress:
    key: str
    down_t_ms: float
    up_t_ms: float
    dwell_ms: float
    # Carried so keyboard_latency_ms can exclude command presses without
    # re-deriving what a chord is. Build Spec §06, dated note 2026-09-07.
    is_chord: bool = False


# Removes OS auto-repeat key-down events from a keyboard event list.
# Takes events in capture order; returns a new list with repeats dropped.
#
# A key-down is a repeat if the capture layer flagged it as one, or if that
# key is already held down with no intervening key-up. Key-up events are never
# dropped. The input is NOT sorted: events arrive in hook order, and silently
# re-sorting them would hide the out-of-order condition that Build Spec §07's
# sequence-gap check exists to detect.
def exclude_auto_repeat(events):
    kept = []
    held_keys = set()
    for event in events:
        if not event.is_down:
            held_keys.discard(event.key)
            kept.append(event)
            continue
        if event.is_repeat or event.key in held_keys:
            continue
        held_keys.add(event.key)
        kept.append(event)
    return kept


# Removes auto-repeat key-downs and reports how many it removed.
# Takes events in capture order; returns (kept, removed_count).
#
# The count is tallied AS the filter runs, not derived afterwards by
# subtracting the two lengths — a derived figure would satisfy any check made
# against it by construction. This count is what lets
# check_auto_repeat_accounting() — the auto-repeat half of Build Spec §07 step
# 3's keystroke reconciliation, raw - removed == filtered — fail: it catches a
# filter that drops an event without accounting for it, a filter applied twice,
# or a loop that exited early. The other half, the hook's count against the
# drained count, is check_keystroke_reconciliation(); §07 dated note 2026-09-14.
#
# Stated honestly, because it bounds what this buys: no arithmetic can verify
# that the DEFINITION of "repeat" is right. A filter that wrongly classifies a
# real keystroke as a repeat would count it as removed and reconcile perfectly.
# That correctness is covered by the unit tests in test_keystrokes.py, not here.
def exclude_auto_repeat_with_count(events, held_keys=None):
    kept = []
    # Seeded from the keys already held when the previous window ended. Without
    # it this set starts empty at every epoch, so the first auto-repeat
    # key-down after a boundary has nothing to match against and is promoted to
    # a real key-down. Measured through the real collector, that costs two
    # things at every boundary a held key crosses: the pairing then reports
    # `key-down while already down` and flags an ordinary Ctrl hold, and a held
    # CHARACTER key gains a keystroke the participant never typed — one held
    # 'a' produced typing_wpm 12.0 in an epoch with no typing in it at all.
    # Same cross-window state the pairing carries; see find_key_press_pairs().
    held_keys = set(held_keys or ())
    removed = 0
    for event in events:
        if not event.is_down:
            held_keys.discard(event.key)
            kept.append(event)
            continue
        if event.is_repeat or event.key in held_keys:
            removed += 1
            continue
        held_keys.add(event.key)
        kept.append(event)
    return kept, removed


# Normalises a raw key name, resolving the Ctrl+letter representation.
# Takes the name the capture layer produced; returns (name, is_chord).
#
# While Ctrl is held, Windows reports the key-DOWN as the ASCII control
# character for that letter and the key-UP as the plain letter: 'V' is 0x56,
# so Ctrl+V arrives down as '' and up as 'v'. Pairing is by name, so the
# two halves of one physical press could never match — the down was never
# closed, the up was always orphaned, and the unclosed down then swallowed
# every later press of the same key as an "auto-repeat". Build Spec §07 note,
# 2026-09-05.
#
# The test is structural rather than stateful: a control character in
# 0x01-0x1A cannot be produced from a keyboard without Ctrl, so no modifier
# tracking is needed and there is no cross-window state to lose. Named keys
# (backspace, tab, enter, esc) arrive through pynput's Key enum as words, so
# they never collide with the control characters that share their codes.
#
# This lives in the feature layer, never in the hook: the hook timestamps,
# sequence-numbers and enqueues, and nothing else (Build Spec §07).
#
# APPLIED 2026-10-21 (finding N6, Policy v1.1 P15; owner decision O-1). The
# hook no longer delivers characters. A key with no pynput name arrives as
# "<class>#<press id>" (e.g. "letter#41"), and the key-DOWN of a Ctrl+letter
# command press arrives marked: "^letter#41". The mark plays exactly the role the
# control character played: it is stripped, so both halves of the press pair under
# one name, and is_chord is True for the down. The control-character branch is
# kept for every caller that still enqueues names directly (the Phase 1 profiler's
# synthetic "a", the test suite, recorded diagnostics), so old-style input is
# handled exactly as before - the new branch cannot match a one-character name,
# which is why a typed "^" (Shift+6 under the old hook) is still just "^".
CHORD_MARK = "^"
PRESS_ID_SEPARATOR = "#"


def normalize_key_name(name):
    if len(name) > 2 and name[0] == CHORD_MARK and PRESS_ID_SEPARATOR in name:
        return name[1:], True
    if len(name) == 1 and 0x01 <= ord(name) <= 0x1A:
        return chr(ord(name) + 0x40).lower(), True
    return name, False


# Counts key-down events that produce a character, for WPM.
# Takes an auto-repeat-free event list; returns an int.
# Modifiers are excluded per Build Spec §07's MODIFIER_KEYS.
def count_character_keydowns(events):
    return sum(1 for e in events if e.is_down and not e.is_chord and e.key not in MODIFIER_KEYS)


# Counts every key-down event, modifiers included.
# Takes an auto-repeat-free event list; returns an int.
# This is the raw count that Build Spec §07's reconciliation compares against,
# so it deliberately does not filter anything.
def count_keydowns(events):
    return sum(1 for e in events if e.is_down)


# Names a key inside an anomaly string. Takes a key name; returns a string.
#
# Anomaly strings are stored: they become `integrity_reasons` (and, since Phase 5 D-6, part of a
# quarantined row's `row_json`) in the local buffer, which is what a later upload would ship. The
# hook's `key_name()` hands over `key.char` for a character key and `str(key)` for a KeyCode with no
# char -- a virtual-key code such as "<65>" (the letter A) -- so a name's LENGTH says nothing about
# whether it identifies what the participant typed. (2026-10-21, N6: the hook
# delivers "<class>#<press id>" instead, which names no key; the allow-list below is kept unchanged
# as defence in depth and because every older caller still passes characters.) Only an ALLOWLIST is safe (Phase 5 R1-F1): the
# modifier / navigation / function / editing keys of MODIFIER_KEYS (not its media keys or tab: the agreement lists four kinds) and the two correction keys, none of
# which is typed content and all of which an operator needs. Everything else, including a letter, a
# digit, a symbol, space, enter or a virtual-key code, is written as "<other key>". The agreement
# (§3) says exactly this, and test_phase5_privacy.py pins the text and this set together.
# diagnose_ctrl_keyup_origin.py matches `key 'ctrl...'` by the named form, which is unchanged.
_MEDIA_AND_WHITESPACE_KEYS = frozenset({"media_play_pause", "media_volume_mute", "media_volume_up",
                                        "media_volume_down", "media_previous", "media_next", "tab"})
_NAMEABLE_KEYS = (MODIFIER_KEYS - _MEDIA_AND_WHITESPACE_KEYS) | {"backspace", "delete"}


def _key_label(key):
    return repr(key) if key in _NAMEABLE_KEYS else "<other key>"


# Pairs key-down events with their matching key-up events.
# Takes an auto-repeat-free event list in capture order and, optionally, the
# keys left held at the end of the previous window; returns
# (presses, anomalies, still_held) where presses is a list of KeyPress,
# anomalies is a list of human-readable strings describing events that could
# not be paired sanely, and still_held is the dict of key -> key-down to hand
# to the next window.
#
# CARRYING ACROSS WINDOW BOUNDARIES (added 2026-09-05; Build Spec §07 note of
# the same date). A key held when the window ends is not a sensor fault -- it
# is a person still pressing the key. Measured on the Phase 1 live gate,
# treating it as one flagged 4 of 10 epochs in ten minutes of ordinary typing:
# a single physical Shift press split across a boundary flagged BOTH epochs
# (seq 651 down, seq 654 up), and contributed its dwell to neither, so
# keyboard_latency_ms silently excluded its own upper tail. Pass window_end_ms
# to carry instead -- the down comes back in still_held, matches its own
# key-up in the next window, and yields one press with its true dwell.
#
# The max_hold_ms bound is load-bearing, not defensive. Without it a genuinely
# lost key-up leaves its down carried indefinitely, and a later press of the
# same key closes it with a dwell of tens of seconds -- which feature_spec
# gives `max: null`, so it would be written as an ordinary row rather than
# quarantined. Past the bound the down is dropped with an anomaly naming the
# cause, so a lost key-up still sets sensor_integrity_flag. Detection is
# preserved; only the benign boundary case stops flagging.
#
# Anomalies are returned rather than raised or silently dropped, because they
# are exactly what Build Spec §07 wants recorded as sensor_integrity_flag
# instead of quietly folded into a feature value:
#   - a key-up with no matching key-down (hook attached mid-press)
#   - a key-down still held when the epoch ends (press spans the boundary)
#   - a negative dwell time, which means the timestamps are out of order
# A negative dwell is NOT clamped to zero. keyboard_latency_ms is bounded >= 0
# by Build Spec §06, and clamping would satisfy that bound while hiding the
# clock or ordering fault that produced it.
def find_key_press_pairs(events, carried_downs=None, window_end_ms=None, max_hold_ms=None):
    # Carrying without a bound is the failure described above, so the two
    # arguments are required together rather than independently optional.
    if window_end_ms is not None and max_hold_ms is None:
        raise ValueError("max_hold_ms is required when window_end_ms is given")

    presses = []
    anomalies = []
    open_downs = dict(carried_downs or {})

    for event in events:
        if event.is_down:
            if event.key in open_downs:
                # Keep the FIRST key-down. Overwriting would measure dwell from
                # the second press, understating the latency of a key that was
                # genuinely held — and this branch is reachable whenever a
                # caller passes unfiltered input.
                anomalies.append(f"key-down for {_key_label(event.key)} while already down (seq {event.seq})")
                continue
            open_downs[event.key] = event
            continue

        down = open_downs.pop(event.key, None)
        if down is None:
            anomalies.append(f"key-up for {_key_label(event.key)} with no matching key-down (seq {event.seq})")
            continue

        dwell_ms = event.t_ms - down.t_ms
        if dwell_ms < 0:
            anomalies.append(
                f"negative dwell {dwell_ms:.1f}ms for {_key_label(event.key)} (seq {down.seq} -> {event.seq})"
            )
            continue

        # The bound applies to the dwell that actually gets WRITTEN, not only
        # to whether a down is carried forward (Build Spec §07, dated note
        # 2026-09-06). Bounding only the carry let a down carried at exactly
        # the bound close a full window later and write 2x the bound, and let a
        # key held across a pause write a dwell spanning the entire pause -- in
        # both cases with no anomaly, on a row that bounds validation cannot
        # reject because keyboard_latency_ms has `max: null`.
        #
        # No KeyPress is emitted for such a press. A fabricated dwell is worse
        # than a missing one: keyboard_latency_ms is nullable precisely so a
        # value the agent cannot honestly supply becomes NULL, and NULL is
        # excluded from SQL AVG() while a wrong number is not.
        if max_hold_ms is not None and dwell_ms > max_hold_ms:
            # NOT "key-up presumed lost". The key-up demonstrably arrived --
            # this branch only runs because it did, and the message prints its
            # sequence number. Borrowing the still_held loop's wording here
            # produced an anomaly that contradicted itself (2026-09-06, found
            # by the §0.6 verification pass), and these strings are what the
            # live gate prints for an operator to act on.
            #
            # What actually happened: the press is longer than the carry
            # contract allows, so the pairing spans more than one boundary and
            # the dwell cannot be trusted -- most often someone leaning on a
            # key. Nothing was lost; the value is simply unusable.
            anomalies.append(
                f"key {_key_label(event.key)} dwell {dwell_ms:.0f}ms exceeds one window "
                f"({max_hold_ms:.0f}ms) (seq {down.seq} -> {event.seq}) - press "
                f"exceeded maximum hold duration; dwell discarded"
            )
            continue

        # is_chord comes from the DOWN event: that is the half that arrived as
        # an ASCII control character and was normalised. The key-UP arrives as
        # the plain letter and carries no such mark.
        presses.append(
            KeyPress(event.key, down.t_ms, event.t_ms, dwell_ms,
                     is_chord=getattr(down, "is_chord", False))
        )

    still_held = {}
    for key, down in open_downs.items():
        if window_end_ms is None:
            # Carrying not configured: the caller has no next window to hand
            # this to, so an unclosed press is all it can report.
            anomalies.append(f"key {_key_label(key)} still held at end of window (seq {down.seq})")
            continue
        held_ms = window_end_ms - down.t_ms
        if held_ms > max_hold_ms:
            anomalies.append(
                f"key {_key_label(key)} held {held_ms:.0f}ms, longer than one window "
                f"({max_hold_ms:.0f}ms) (seq {down.seq}) - key-up presumed lost"
            )
            continue
        still_held[key] = down

    return presses, anomalies, still_held


# Computes keyboard_latency_ms: the mean dwell time of completed key presses.
# Takes an auto-repeat-free event list; returns a float in milliseconds.
#
# Returns 0.0 when there are no completed TYPING presses -- which is NOT what
# the agent ships for that case. keyboard_latency_ms is NULLABLE:
# shared/feature_spec.yaml says so, following Build Spec §02's DDL (no NOT
# NULL), and §06's dated note of 2026-09-07 and §00b entry E rule that an
# epoch with no typing reports NULL. build_epoch() writes exactly that. This
# helper is the Phase 0 gate's path to the number, and 0.0 fails closed there:
# R4 (routine_keyboard_latency) gates it against a positive stopwatch reading,
# where 0.0 is a 100% error; S-C only reports it. Callers that need to tell
# "no typing happened" apart from "typing with zero dwell" should use
# find_key_press_pairs() and check the press count.
def compute_keyboard_latency_ms(events):
    presses, _anomalies, _still_held = find_key_press_pairs(events)
    # TYPING presses only, exactly as build_epoch() computes the shipped value
    # (Build Spec §06, dated note 2026-09-07). This function is the Phase 0
    # gate's path to the same number; before 2026-09-07 it filtered nothing,
    # so the GATE was validating a different formula from the one the agent
    # ships. No fixture could expose it today -- both callers hold an ordinary
    # character key, which is neither a chord nor a modifier -- but two
    # independently maintained copies of one formula is exactly how they drift,
    # and this project bans that everywhere else. Found by the §0.6 reviewer.
    return mean_dwell_of(typing_presses_only(presses))


# Keeps only the presses that represent TYPING, for keyboard_latency_ms.
# Takes a list of KeyPress; returns a new list.
#
# Build Spec §06, dated note 2026-09-07. A modifier hold is not keystroke
# latency and neither is a Ctrl+letter command: measured before this existed, a
# four-second Ctrl hold reported keyboard_latency_ms = 4000.0 on an unflagged
# row, and ~833.0 when four brief chord dwells diluted it. §06 had already
# ruled a chord is a command rather than a typed character for typing_wpm; the
# same reasoning simply had never been applied here.
#
# Deliberately narrow: this filters ONLY the latency feature. Everything that
# counts KEYSTROKES rather than typed characters -- count_keydowns(), §07's
# reconciliation, typing_error_rate's denominator -- still counts these
# presses, because they are real keystrokes. They are just not typing.
def typing_presses_only(presses):
    return [
        p for p in presses
        if not p.is_chord and p.key not in MODIFIER_KEYS
    ]


# Computes the mean dwell of an already-paired press list.
# Takes a list of KeyPress; returns a float in milliseconds, 0.0 when empty.
#
# Split out on 2026-09-05. build_epoch() pairs once, with the previous epoch's
# held keys carried in, and must report the latency of THAT pairing — calling
# compute_keyboard_latency_ms() there would re-pair the same events without
# the carry and silently disagree with the presses the row was built from. A
# press completing across an epoch boundary read as 0.0ms that way, which is
# a measurement claiming an instantaneous keypress.
def mean_dwell_of(presses):
    if not presses:
        return 0.0
    return sum(p.dwell_ms for p in presses) / len(presses)
