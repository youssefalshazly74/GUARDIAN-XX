"""Diagnostic: where does an unmatched Ctrl key-up come from? (2026-09-14)

DIAGNOSTIC ONLY. It changes nothing in GuardianX and is never shipped.

The 2026-09-14 11:58 Phase 1 live run flagged three epochs with
"key-up for 'ctrl_l' with no matching key-down". Simulation through the real
feature code ruled out the operator's Ctrl-held-across-commands habit and left
two explanations the saved evidence cannot separate:

  1. the Ctrl key-DOWN was never delivered to GuardianX's hook, or
  2. a Ctrl key-UP was delivered with no press behind it -- a synthetic event.

GuardianX's hook cannot tell those apart by design: pynput passes an
`injected` argument, and hooks/keyboard.py's one-argument callbacks let
pynput's wrapper drop it. This tool leaves that hook exactly as it is and runs
it, unchanged, beside a SECOND low-level keyboard hook -- the witness -- which
records the raw KBDLLHOOKSTRUCT flags Windows attaches to every Ctrl event
(LLKHF_INJECTED, LLKHF_LOWER_IL_INJECTED, LLKHF_EXTENDED) and dwExtraInfo.

The production side is not re-implemented. EventQueue, KeyboardHook, MouseHook
and build_epoch() are imported and called the way collector.py calls them --
chained epoch boundaries, carried key-downs, max_key_hold_ms equal to the epoch
length -- so a flag raised here is the flag the agent raises. Nothing in
agent/src is patched, wrapped or reassigned, and a test enforces that.

Each unmatched Ctrl key-up the production pipeline flags is classified:

  CARRY_BOUND_EXCEEDED               the key-up releases a press GuardianX's hook
                                     captured, and production itself dropped THAT
                                     press at an epoch boundary ("key-up presumed
                                     lost", the designed carry bound). Designed
                                     behaviour, not a defect.
  DOWN_DELIVERED_NOT_PAIRED          GuardianX's hook DID capture the press within
                                     one epoch, and the feature layer still failed
                                     to pair it. That would be a production defect.
  DOWN_MISSED_BY_PRODUCTION_HOOK     the witness hook received a press and
                                     GuardianX's hook did not: delivery loss at
                                     our hook (Build Spec 00b entry A class),
                                     whether or not the release was injected.
  SYNTHETIC_KEYUP                    the witness saw the key-up marked injected,
                                     and no press preceded it at either hook:
                                     software sent a release.
  NAME_MISMATCH                      the key-up releases no press, and a press of
                                     another Ctrl key is open at that moment and is
                                     never released under its own name.
  DOWN_NOT_DELIVERED_TO_EITHER_HOOK  a physical release with no matching press at
                                     either hook. A press lost below both hooks
                                     and a release generated below them cannot be
                                     told apart from here.
  UNCORRELATED                       the witness has no matching key-up, so this
                                     one cannot be answered.

PRESS IDENTITY. Every Ctrl event either hook observed is paired across the two
hooks, then grouped key by key into physical presses: a key-down opens a press, a
key-down within AUTO_REPEAT_MAX_GAP_MS of that press's latest key-down is its
auto-repeat, a later key-down is a new press, and a key-up releases only the press
open at that moment. An unmatched key-up is classified by the press it releases,
if any. Production's carry drop explains only the release of the very press it
dropped: a later, separate Ctrl event is never credited to an earlier press because
that press outlived the carry bound.

LIMITATIONS (non-gating; recorded in the Phase 1 final closure pass, 2026-09-15). They
bound how far a classification from THIS version can be trusted. None affects
GuardianX, its gates or its accepted evidence, and no Phase 1 conclusion rests on
this version's output: every saved diagnostic artifact was written by an earlier
version, whose own run-time classification is what the record relies on.
  - Correlation is by timestamp alone. correlate() gives each GuardianX event the
    nearest unused witness record within CORRELATE_MS, which does not preserve
    order. When GuardianX's hook lags the witness by more than about half the
    spacing between consecutive events of the same key and direction (16.5 ms at
    30 repeats a second), or stalls once by that much on a single event, events
    can pair crosswise, and a finding's class can then be wrong in more than one
    direction:
      a press production dropped at its carry bound, or a press GuardianX's hook
      missed, can be reported DOWN_DELIVERED_NOT_PAIRED, with its "PRODUCTION
      CODE CHANGE IS INDICATED" line;
      a press GuardianX's hook captured and left unpaired can be reported
      DOWN_MISSED_BY_PRODUCTION_HOOK;
      a press GuardianX's hook missed can be reported UNCORRELATED.
    No report from this version can show that a finding is free of crosswise
    pairing. A witness dt is printed only for SYNTHETIC_KEYUP, NAME_MISMATCH and
    DOWN_NOT_DELIVERED_TO_EITHER_HOOK findings, and for
    DOWN_MISSED_BY_PRODUCTION_HOOK findings whose key-up was paired; never for
    CARRY_BOUND_EXCEEDED, DOWN_DELIVERED_NOT_PAIRED or UNCORRELATED. That dt is
    the key-up's alone, and a stall on any other event leaves no trace in the
    report. (Corrected in the final closure pass: this bullet previously ended
    "Each finding prints its witness dt", as though the dt were a check for this
    condition. It is not.) The saved artifacts were written by an earlier version
    that has no correlate(); their two findings printed key-up dts of -0.2 ms and
    -0.1 ms.
  - NAME_MISMATCH looks back over the whole session for an unreleased press of
    another Ctrl key, but the report prints only the Ctrl events from 3 s before
    to 0.5 s after each finding. A saved report therefore cannot show, by itself,
    whether this version would assign NAME_MISMATCH or
    DOWN_NOT_DELIVERED_TO_EITHER_HOOK to a finding.
  - AUTO_REPEAT_MAX_GAP_MS assumes Windows typematic timing. A first repeat later
    than 1.5 s after the press, outside the documented delay range, or FilterKeys'
    own delay and repeat settings when FilterKeys is on, can split one press into
    two.

PRIVACY. Key identities are held in memory only. The artifact names modifier
keys and nothing else: every other key is written as '<key>'. Worker errors are
recorded by exception type only, never by message. The foreground process name
is recorded only for an unmatched Ctrl key-up, because "what sent this?" needs it.

Run:  python agent/tools/diagnose_ctrl_keyup_origin.py              (15 minutes)
      python agent/tools/diagnose_ctrl_keyup_origin.py --minutes 30
      python agent/tools/diagnose_ctrl_keyup_origin.py --self-test  (about 10s)
Writes ~/.guardianx/diagnose_ctrl_keyup_origin_<timestamp>.txt itself, in
UTF-8 with ASCII-only content, so no console code page can garble it.
"""

import argparse
import bisect
import collections
import datetime
import importlib.util
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src.features.epoch import build_epoch  # noqa: E402
from agent.src.hooks.app_focus import sample_foreground_app  # noqa: E402
from agent.src.hooks.event_queue import KIND_KEY, EventQueue  # noqa: E402
from agent.src.hooks.keyboard import KeyboardHook  # noqa: E402
from agent.src.hooks.mouse import MouseHook  # noqa: E402

# Windows virtual-key codes for Ctrl, named exactly as pynput -- and therefore
# hooks/keyboard.py -- names them.
CTRL_VK_NAMES = {0x11: "ctrl", 0xA2: "ctrl_l", 0xA3: "ctrl_r"}
CTRL_NAME_VKS = {name: vk for vk, name in CTRL_VK_NAMES.items()}

# The only key names this tool ever writes to disk.
MODIFIER_NAMES = frozenset({
    "ctrl", "ctrl_l", "ctrl_r", "shift", "shift_l", "shift_r",
    "alt", "alt_l", "alt_r", "alt_gr", "cmd", "cmd_l", "cmd_r",
})

# KBDLLHOOKSTRUCT.flags bits, from the Win32 documentation.
LLKHF_EXTENDED = 0x01
LLKHF_LOWER_IL_INJECTED = 0x02
LLKHF_INJECTED = 0x10
KEY_UP_MESSAGES = (0x0101, 0x0105)  # WM_KEYUP, WM_SYSKEYUP

# Matches the Phase 1 profile's CollectorSession; key pairing never reads it.
DOUBLE_CLICK_MS = 500
# How far apart the two hooks' timestamps for one event may be. The witness
# stamps inside the hook procedure; GuardianX's hook stamps when pynput's
# message loop dispatches, which is later, so the window is generous and the
# nearest candidate wins.
CORRELATE_MS = 250.0
SAMPLE_INTERVAL_S = 1.0

ORPHAN_REASON = re.compile(
    r"^key-up for '(ctrl|ctrl_l|ctrl_r)' with no matching key-down \(seq (\d+)\)$"
)
PRESUMED_LOST_REASON = re.compile(
    r"^key '(ctrl|ctrl_l|ctrl_r)' held \d+ms, longer than one window \(\d+ms\) "
    r"\(seq (\d+)\) - key-up presumed lost$"
)
QUOTED = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"")

CARRY_BOUND_EXCEEDED = "CARRY_BOUND_EXCEEDED"
DOWN_DELIVERED_NOT_PAIRED = "DOWN_DELIVERED_NOT_PAIRED"
SYNTHETIC_KEYUP = "SYNTHETIC_KEYUP"
DOWN_MISSED_BY_PRODUCTION_HOOK = "DOWN_MISSED_BY_PRODUCTION_HOOK"
NAME_MISMATCH = "NAME_MISMATCH"
DOWN_NOT_DELIVERED_TO_EITHER_HOOK = "DOWN_NOT_DELIVERED_TO_EITHER_HOOK"
UNCORRELATED = "UNCORRELATED"

MEANINGS = {
    CARRY_BOUND_EXCEEDED:
        "The key-up releases a press GuardianX's hook captured, and production itself dropped "
        "that press at an epoch boundary as 'key-up presumed lost' (the designed carry bound). "
        "Designed behaviour, not a defect.",
    DOWN_DELIVERED_NOT_PAIRED:
        "GuardianX's hook captured the press and the feature layer failed to pair it. "
        "PRODUCTION DEFECT.",
    SYNTHETIC_KEYUP:
        "Windows marked this key-up injected, and no press preceded it at either hook: "
        "software sent a Ctrl release.",
    DOWN_MISSED_BY_PRODUCTION_HOOK:
        "The witness hook received the press; GuardianX's hook did not. "
        "Delivery loss at GuardianX's hook.",
    NAME_MISMATCH:
        "The key-up releases no press, and a press of another Ctrl key was open at that moment "
        "and was never released under its own name.",
    DOWN_NOT_DELIVERED_TO_EITHER_HOOK:
        "A physical (non-injected) release with no matching press at either hook. A press lost "
        "below both hooks and a release generated below them cannot be told apart from here.",
    UNCORRELATED:
        "The witness has no matching key-up, so the cause cannot be determined.",
}

INJECTOR_SOURCE = (
    "import time\n"
    "from pynput.keyboard import Controller, Key\n"
    "time.sleep(3.0)\n"
    "Controller().release(Key.ctrl_l)\n"
)

KeyRecord = collections.namedtuple("KeyRecord", ["seq", "t_ms", "key", "is_down"])


# One Ctrl event exactly as the witness hook received it from Windows.
class WitnessRecord:
    __slots__ = ("t_ms", "vk", "is_up", "flags", "extra")

    # Takes the timestamp, the vk code, whether it is a release, the raw flags and dwExtraInfo; returns nothing.
    def __init__(self, t_ms, vk, is_up, flags, extra):
        self.t_ms = t_ms
        self.vk = vk
        self.is_up = is_up
        self.flags = flags
        self.extra = extra

    # Takes nothing; returns True if Windows marked the event injected.
    @property
    def injected(self):
        return bool(self.flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED))


# The second, independent low-level keyboard hook.
#
# It uses pynput's documented win32_event_filter, which receives the raw
# KBDLLHOOKSTRUCT before pynput translates anything. The filter only appends a
# record. It must return True: pynput's hook procedure calls CallNextHookEx
# unless the listener is in suppress mode, so no return value here can hide an
# event from GuardianX's hook -- but returning anything else would stop this
# listener's own dispatch, and a witness that behaves differently from the
# hook it is watching is not a witness.
class Witness:
    # Takes nothing; returns nothing.
    def __init__(self):
        self.records = []
        self.total_events = 0
        self._listener = None

    # Takes the window message and the KBDLLHOOKSTRUCT; returns True.
    def _filter(self, msg, data):
        self.total_events += 1
        if data.vkCode in CTRL_VK_NAMES:
            self.records.append(WitnessRecord(
                time.perf_counter() * 1000.0, data.vkCode, msg in KEY_UP_MESSAGES,
                data.flags, data.dwExtraInfo or 0,
            ))
        return True  # never False: see the class header

    # Takes nothing; returns nothing. Installs the witness hook.
    def start(self):
        from pynput import keyboard

        self._listener = keyboard.Listener(win32_event_filter=self._filter)
        self._listener.start()

    # Takes nothing; returns nothing. Removes the witness hook.
    def stop(self):
        if self._listener is not None:
            self._listener.stop()
            self._listener = None


# GuardianX's own capture and epoch pipeline, driven the way collector.py
# drives it, without a database and without RAM or app sampling -- neither of
# which touches key pairing.
class ProductionPipeline:
    # Takes the epoch length in seconds and the screen size; returns nothing.
    def __init__(self, epoch_length_s, screen_w, screen_h):
        self.queue = EventQueue()
        self._keyboard = KeyboardHook(self.queue)
        self._mouse = MouseHook(self.queue)
        self.epoch_length_s = epoch_length_s
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.expected_first_seq = 0
        self.carried = {}
        self.next_epoch_start_ms = None
        self.key_events = []
        self.flags = []
        self.epochs = 0
        self.flagged_epochs = 0
        self._lock = threading.Lock()

    # Takes nothing; returns nothing. Mirrors CollectorSession.start().
    def start(self):
        discarded, _counts = self.queue.drain()
        if discarded:
            self.expected_first_seq = discarded[-1].seq + 1
        self.carried = {}
        self.next_epoch_start_ms = time.perf_counter() * 1000.0
        self._keyboard.start()
        self._mouse.start()

    # Takes nothing; returns nothing. Mirrors CollectorSession.stop().
    def stop(self):
        self._keyboard.stop()
        self._mouse.stop()
        self.flush(partial=True)
        self.carried = {}

    # Takes whether this is the end-of-session partial flush; returns the EpochRow or None.
    def flush(self, partial):
        events, hook_counts = self.queue.drain()
        return self.build(events, hook_counts, time.perf_counter() * 1000.0, partial)

    # Takes drained events, the hook-side counts, the epoch end and partial; returns the EpochRow or None.
    def build(self, events, hook_counts, epoch_end_ms, partial):
        with self._lock:
            if partial and not events:
                return None
            if self.next_epoch_start_ms is None:
                epoch_start_ms = epoch_end_ms - self.epoch_length_s * 1000.0
            else:
                epoch_start_ms = self.next_epoch_start_ms
            self.next_epoch_start_ms = epoch_end_ms
            row = build_epoch(
                events=events,
                hook_counts=hook_counts,
                samples=[],
                epoch_start_ms=epoch_start_ms,
                epoch_end_ms=epoch_end_ms,
                double_click_ms=DOUBLE_CLICK_MS,
                screen_w=self.screen_w,
                screen_h=self.screen_h,
                expected_first_seq=self.expected_first_seq,
                carried_key_downs=self.carried,
                max_key_hold_ms=self.epoch_length_s * 1000.0,
            )
            self.carried = row.keys_still_held
            if events:
                self.expected_first_seq = events[-1].seq + 1
            self.epochs += 1
            self.key_events.extend(
                KeyRecord(e.seq, e.t_ms, e.payload["key"], e.payload["is_down"])
                for e in events if e.kind == KIND_KEY
            )
            if row.sensor_integrity_flag:
                self.flagged_epochs += 1
                self.flags.extend((self.epochs, reason) for reason in row.integrity_reasons)
            return row


# Takes (epoch, reason) flags; returns the set of (ctrl key name, seq) presses production dropped at its carry bound.
def presumed_lost_presses(flags):
    dropped = set()
    for _epoch, reason in flags:
        match = PRESUMED_LOST_REASON.match(reason)
        if match is not None:
            dropped.add((match.group(1), int(match.group(2))))
    return dropped


# Takes one integrity reason; returns (ctrl key name, seq) for an unmatched Ctrl key-up, else None.
def parse_orphan(reason):
    match = ORPHAN_REASON.match(reason)
    if match is None:
        return None
    return match.group(1), int(match.group(2))


# The longest gap, in ms, between two key-downs of ONE continuous physical press.
#
# A held key's key-downs after the first are Windows auto-repeat: the first repeat
# follows the keyboard delay (SPI_GETKEYBOARDDELAY 0-3, about 250 ms to 1 s) and
# the rest the keyboard speed (SPI_GETKEYBOARDSPEED 0-31, about 2.5 to 30 a
# second, so at most ~400 ms apart). Repeat also stops for good once another key
# is pressed, so a held key never emits a key-down after a longer silence. A
# key-down later than this after the latest key-down of an open press is
# therefore a NEW press, and the earlier press's release was never observed.
# 1.5 s is the documented 1 s maximum delay with margin; the development machine
# reads delay 1 (~500 ms) and speed 31 (~33 ms). Diagnostic-only: it decides
# press identity inside this tool and nothing else.
AUTO_REPEAT_MAX_GAP_MS = 1500.0


# One Ctrl key event as observed by GuardianX's hook, the witness hook, or both.
class CtrlObservation:
    __slots__ = ("vk", "is_down", "t_ms", "production", "witness")

    # Takes the vk code, the direction, the time, the production KeyRecord and the WitnessRecord (either may be None); returns nothing.
    def __init__(self, vk, is_down, t_ms, production, witness):
        self.vk = vk
        self.is_down = is_down
        self.t_ms = t_ms
        self.production = production
        self.witness = witness


# One physical Ctrl press: its key-down, its auto-repeats, and its release.
class CtrlPress:
    __slots__ = ("vk", "downs", "release", "superseded_at")

    # Takes the vk code and the press's first key-down observation; returns nothing.
    def __init__(self, vk, first_down):
        self.vk = vk
        self.downs = [first_down]
        self.release = None
        self.superseded_at = None

    # Takes nothing; returns the seq of this press's first key-down GuardianX's hook captured, or None.
    #
    # The FIRST, because that is the key-down production's auto-repeat filter
    # keeps and carries, and so the one a "key-up presumed lost" reason names.
    @property
    def production_first_seq(self):
        return next((d.production.seq for d in self.downs if d.production is not None), None)


# Pairs each production Ctrl event with the witness record of the same key, direction and moment.
# Takes production key records, witness records and the correlation window; returns observations in time order.
#
# One-to-one: each production event takes the nearest unused witness record within
# the window. Whatever neither pairing claims is kept as a one-sided observation,
# so an event only one hook saw still takes part in press identity.
def correlate(key_records, witness_records, correlate_ms=CORRELATE_MS):
    pools = {}
    for record in sorted(witness_records, key=lambda w: w.t_ms):
        pools.setdefault((record.vk, not record.is_up), []).append(record)
    pool_times = {key: [w.t_ms for w in pool] for key, pool in pools.items()}
    used = set()
    observations = []
    for k in sorted((r for r in key_records if r.key in CTRL_NAME_VKS), key=lambda r: r.seq):
        vk = CTRL_NAME_VKS[k.key]
        pool = pools.get((vk, k.is_down), [])
        times = pool_times.get((vk, k.is_down), [])
        low = bisect.bisect_left(times, k.t_ms - correlate_ms)
        high = bisect.bisect_right(times, k.t_ms + correlate_ms)
        best = None
        for w in pool[low:high]:
            if id(w) not in used and (best is None or abs(w.t_ms - k.t_ms) < abs(best.t_ms - k.t_ms)):
                best = w
        if best is not None:
            used.add(id(best))
        observations.append(CtrlObservation(vk, k.is_down, k.t_ms if best is None else best.t_ms, k, best))
    for pool in pools.values():
        for w in pool:
            if id(w) not in used:
                observations.append(CtrlObservation(w.vk, not w.is_up, w.t_ms, None, w))
    observations.sort(key=lambda o: o.t_ms)
    return observations


# Groups Ctrl observations into physical presses, key by key.
# Takes observations in time order; returns (presses, owner) where owner maps id() of each key-up observation to the press it releases, or None.
#
# Identity is fixed when an event is observed and never revised later:
#   - a key-down opens a press when none is open for that key;
#   - a key-down within AUTO_REPEAT_MAX_GAP_MS of the open press's latest key-down
#     is that press's auto-repeat;
#   - a later key-down is a NEW press, and the open press is marked superseded:
#     its release was never observed;
#   - a key-up releases the press open at that moment, and no other.
# Production's carry drop does not end a press here. The drop is GuardianX's
# bookkeeping, not a key release, and treating it as one would split a
# continuous hold into two presses.
def build_presses(observations):
    presses, owner, open_press = [], {}, {}
    for obs in observations:
        current = open_press.get(obs.vk)
        if obs.is_down:
            if current is not None and obs.t_ms - current.downs[-1].t_ms <= AUTO_REPEAT_MAX_GAP_MS:
                current.downs.append(obs)
                continue
            if current is not None:
                current.superseded_at = obs.t_ms
            press = CtrlPress(obs.vk, obs)
            presses.append(press)
            open_press[obs.vk] = press
        elif current is not None:
            current.release = obs
            owner[id(obs)] = current
            open_press[obs.vk] = None
        else:
            owner[id(obs)] = None
    return presses, owner


# Classifies one unmatched Ctrl key-up the production pipeline flagged.
# Takes its seq, every production key record, every witness record, the correlation window and the (name, seq) presses production dropped at its carry bound; returns (class, detail dict).
#
# The key-up is classified by the physical press it RELEASES, found by identity
# (correlate() then build_presses()), never by matching names across time:
#   - a press GuardianX's hook captured: CARRY_BOUND_EXCEEDED if production dropped
#     exactly that press (a "key-up presumed lost" reason naming its first captured
#     key-down), otherwise DOWN_DELIVERED_NOT_PAIRED;
#   - a press only the witness saw: DOWN_MISSED_BY_PRODUCTION_HOOK, even when the
#     release itself was injected (final §0.6 review, E1);
#   - no press: SYNTHETIC_KEYUP if the release was injected; NAME_MISMATCH if a
#     press of another Ctrl key was open at that moment and never released;
#     otherwise DOWN_NOT_DELIVERED_TO_EITHER_HOOK.
# A later Ctrl event is never credited to an earlier press because that press
# outlived the carry bound.
def classify_orphan(up_seq, key_records, witness_records, correlate_ms=CORRELATE_MS,
                    dropped_presses=frozenset()):
    by_seq = {k.seq: k for k in key_records}
    up = by_seq.get(up_seq)
    if up is None or up.is_down or up.key not in CTRL_NAME_VKS:
        return UNCORRELATED, {"why": "production key-up not found"}

    observations = correlate(key_records, witness_records, correlate_ms)
    presses, owner = build_presses(observations)
    released = next(o for o in observations if o.production is up)
    press = owner[id(released)]
    detail = {}
    if released.witness is not None:
        detail = {"up": released.witness, "dt_ms": released.witness.t_ms - up.t_ms}

    if press is not None:
        seq = press.production_first_seq
        if seq is not None:
            if (CTRL_VK_NAMES[press.vk], seq) in dropped_presses:
                return CARRY_BOUND_EXCEEDED, {"held_ms": up.t_ms - press.downs[0].t_ms}
            return DOWN_DELIVERED_NOT_PAIRED, {}
        detail["down"] = press.downs[0].witness
        return DOWN_MISSED_BY_PRODUCTION_HOOK, detail

    if released.witness is None:
        return UNCORRELATED, {"why": "witness saw no matching key-up"}
    if released.witness.injected:
        return SYNTHETIC_KEYUP, detail
    unreleased_elsewhere = [
        other for other in presses
        if other.vk != released.vk
        and other.downs[0].t_ms < released.t_ms
        and other.release is None
        and (other.superseded_at is None or other.superseded_at > released.t_ms)
    ]
    if unreleased_elsewhere:
        return NAME_MISMATCH, detail
    return DOWN_NOT_DELIVERED_TO_EITHER_HOOK, detail


# Takes the witness records; returns a dict of counts that need no production stream.
def witness_scan(records):
    open_vks = set()
    summary = {"ctrl_events": 0, "injected_downs": 0, "injected_ups": 0,
               "orphan_ups_physical": 0, "orphan_ups_injected": 0}
    for w in sorted(records, key=lambda r: r.t_ms):
        summary["ctrl_events"] += 1
        if w.is_up:
            summary["injected_ups"] += w.injected
            if w.vk in open_vks:
                open_vks.discard(w.vk)
            elif w.injected:
                summary["orphan_ups_injected"] += 1
            else:
                summary["orphan_ups_physical"] += 1
        else:
            summary["injected_downs"] += w.injected
            open_vks.add(w.vk)
    return summary


# Takes the foreground samples, a timestamp and a maximum gap; returns the nearest process name or None.
def nearest_foreground(samples, t_ms, max_gap_ms=2000.0):
    best = None
    for sample_t, name in samples:
        gap = abs(sample_t - t_ms)
        if gap <= max_gap_ms and (best is None or gap < best[0]):
            best = (gap, name)
    return None if best is None else best[1]


# Takes (epoch, reason) flags, key records, witness records and foreground samples; returns a list of finding dicts.
#
# Which presses production dropped at its carry bound is read from its own
# "key-up presumed lost" reasons in the same flags, never inferred from time.
def classify_all(flags, key_records, witness_records, samples):
    dropped = presumed_lost_presses(flags)
    by_seq = {k.seq: k for k in key_records}
    findings = []
    for epoch, reason in flags:
        parsed = parse_orphan(reason)
        if parsed is None:
            continue
        name, seq = parsed
        cls, detail = classify_orphan(seq, key_records, witness_records,
                                      dropped_presses=dropped)
        up = by_seq.get(seq)
        t_ms = up.t_ms if up is not None else None
        findings.append({
            "epoch": epoch, "key": name, "seq": seq, "cls": cls, "detail": detail,
            "t_ms": t_ms,
            "foreground": None if t_ms is None else nearest_foreground(samples, t_ms),
        })
    return findings


# Takes one integrity reason; returns it with every non-modifier key name replaced by '<key>'.
def redact_reason(reason):
    def swap(match):
        inner = match.group(1) if match.group(1) is not None else match.group(2)
        return f"'{inner}'" if inner in MODIFIER_NAMES else "'<key>'"

    return QUOTED.sub(swap, reason)


# Takes a WitnessRecord and the time origin in ms; returns a one-line ASCII description of it.
def describe_witness(w, origin_ms):
    return (f"t={w.t_ms - origin_ms:10.1f}ms  {CTRL_VK_NAMES[w.vk]:<6} "
            f"{'UP  ' if w.is_up else 'DOWN'}  injected={'yes' if w.injected else 'no '} "
            f"lower_il={'yes' if w.flags & LLKHF_LOWER_IL_INJECTED else 'no '} "
            f"extended={'yes' if w.flags & LLKHF_EXTENDED else 'no '} "
            f"extra=0x{w.extra:x}")


# Takes the classified findings; returns the verdict as a list of ASCII lines.
def verdict_lines(findings):
    if not findings:
        return [
            "No unmatched Ctrl key-up occurred during this session.",
            "This run therefore proves NOTHING about the cause of the 2026-09-14 flags.",
            "The witness counts above still show whether anything injected Ctrl at all.",
        ]
    counts = collections.Counter(f["cls"] for f in findings)
    lines = [f"{cls}: {n}" for cls, n in sorted(counts.items())]
    lines.append("")
    for cls in sorted(counts):
        lines.append(f"{cls} -- {MEANINGS[cls]}")
    if counts[DOWN_DELIVERED_NOT_PAIRED]:
        lines.append("")
        lines.append("A PRODUCTION CODE CHANGE IS INDICATED: the press was captured and not paired.")
    elif set(counts) == {SYNTHETIC_KEYUP}:
        lines.append("")
        lines.append("Every unmatched Ctrl key-up in this session was a synthetic release:")
        lines.append("software sent it, and no press preceded it at either hook. The integrity")
        lines.append("flag fired on a stream that really held an unpaired key-up.")
    return lines


# Renders the whole report.
# Takes the run facts, the integrity flags, the key-event count, the witness, the findings and the time origin in ms; returns ASCII lines.
def render_report(meta, flags, key_event_count, witness, findings, origin_ms):
    lines = ["", "=" * 78, "RESULT", "=" * 78]
    lines.append(f"  duration            : {meta['seconds']:.0f}s ({'interrupted' if meta['interrupted'] else 'completed'})")
    lines.append(f"  epochs built        : {meta['epochs']}   flagged: {meta['flagged_epochs']}")
    lines.append(f"  production key events captured : {key_event_count}")
    lines.append(f"  witness key events seen        : {witness.total_events}")
    summary = witness_scan(witness.records)
    lines.append(f"  witness Ctrl events            : {summary['ctrl_events']}")
    lines.append(f"  witness injected Ctrl downs/ups: {summary['injected_downs']} / {summary['injected_ups']}")
    lines.append(f"  witness unmatched Ctrl key-ups : physical {summary['orphan_ups_physical']}, "
                 f"injected {summary['orphan_ups_injected']}")
    if meta["errors"]:
        lines.append("  worker errors:")
        lines.extend(f"    - {e}" for e in meta["errors"])

    lines += ["", "  ALL INTEGRITY REASONS FROM THE PRODUCTION PIPELINE (non-modifier keys redacted)"]
    if not flags:
        lines.append("    none")
    for epoch, reason in flags:
        lines.append(f"    epoch {epoch}: {redact_reason(reason)}")

    lines += ["", f"  UNMATCHED CTRL KEY-UPS FLAGGED BY THE PRODUCTION PIPELINE: {len(findings)}"]
    for index, f in enumerate(findings, start=1):
        lines.append(f"  #{index}  epoch {f['epoch']}  {f['key']}  seq {f['seq']}  ->  {f['cls']}")
        if f["t_ms"] is not None:
            lines.append(f"       at t={f['t_ms'] - origin_ms:.1f}ms   foreground: {f['foreground']}")
        if "held_ms" in f["detail"]:
            lines.append(f"       held {f['detail']['held_ms']:.0f}ms before release "
                         f"(longer than one epoch)")
        up = f["detail"].get("up")
        if up is not None:
            lines.append(f"       witness key-up : {describe_witness(up, origin_ms)}  (dt {f['detail']['dt_ms']:+.1f}ms)")
        down = f["detail"].get("down")
        if down is not None:
            lines.append(f"       witness key-down: {describe_witness(down, origin_ms)}")
        if f["t_ms"] is not None:
            nearby = [w for w in witness.records if f["t_ms"] - 3000.0 <= w.t_ms <= f["t_ms"] + 500.0]
            lines.append(f"       witness Ctrl events from 3s before to 0.5s after: {len(nearby)}")
            lines.extend(f"         {describe_witness(w, origin_ms)}" for w in nearby[-12:])
        lines.append(f"       meaning: {MEANINGS[f['cls']]}")

    lines += ["", "=" * 78, "VERDICT", "=" * 78]
    lines.extend(f"  {line}" if line else "" for line in verdict_lines(findings))
    return [line.encode("ascii", "replace").decode("ascii") for line in lines]


# Takes the findings and the injector's exit code; returns True only if an injected release was classified synthetic.
def self_test_passed(findings, injector_returncode):
    return injector_returncode == 0 and any(f["cls"] == SYNTHETIC_KEYUP for f in findings)


# Takes nothing; returns the Phase 0 gate tool module, for its _Transcript.
def load_gate_tool():
    path = Path(__file__).resolve().parent / "phase0_sensor_validation.py"
    spec = importlib.util.spec_from_file_location("phase0_gate_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Takes the stop event, the sample list and the error list; returns nothing.
# Errors are recorded by exception type only: a message could carry key text.
def sample_loop(stop, samples, errors):
    while not stop.is_set():
        try:
            samples.append((time.perf_counter() * 1000.0,
                            sample_foreground_app().get("process_name")))
        except Exception as exc:  # noqa: BLE001 - recorded and reported
            errors.append(f"sampler: {type(exc).__name__}")
        stop.wait(SAMPLE_INTERVAL_S)


# Takes the stop event, the pipeline, the epoch length and the error list; returns nothing.
# Errors are recorded by exception type only: a message could carry key text.
def epoch_loop(stop, pipeline, epoch_length_s, errors):
    while not stop.wait(epoch_length_s):
        try:
            pipeline.flush(partial=False)
            orphans = sum(1 for _e, r in pipeline.flags if parse_orphan(r))
            print(f"  [epoch {pipeline.epochs}] flagged epochs so far: {pipeline.flagged_epochs}   "
                  f"unmatched Ctrl key-ups so far: {orphans}", flush=True)
        except Exception as exc:  # noqa: BLE001 - recorded and reported
            errors.append(f"epoch: {type(exc).__name__}")


# Takes the parsed arguments, the screen size and the artifact path; returns the exit code.
def run(args, screen_w, screen_h, path):
    seconds = 10.0 if args.self_test else args.minutes * 60.0
    print("=" * 78)
    print("GuardianX Ctrl key-up origin diagnostic -- DIAGNOSTIC ONLY, changes nothing")
    print("=" * 78)
    print(f"  mode       : {'SELF-TEST (one injected Ctrl release)' if args.self_test else 'live'}")
    print(f"  duration   : {seconds:.0f}s   epoch length: {args.epoch_length}s")
    print(f"  artifact   : {path}")
    if not args.self_test:
        print("")
        print("  Do NOT hold Ctrl while this starts. Then use this computer normally for")
        print("  the whole run, including your usual Ctrl-held-across-commands habit.")
    print("", flush=True)

    witness = Witness()
    pipeline = ProductionPipeline(args.epoch_length, screen_w, screen_h)
    samples, errors = [], []
    stop = threading.Event()

    witness.start()
    pipeline.start()
    origin_ms = time.perf_counter() * 1000.0
    threads = [
        threading.Thread(target=sample_loop, args=(stop, samples, errors), daemon=True),
        threading.Thread(target=epoch_loop, args=(stop, pipeline, args.epoch_length, errors),
                         daemon=True),
    ]
    for thread in threads:
        thread.start()
    injector = None
    if args.self_test:
        injector = subprocess.Popen([sys.executable, "-c", INJECTOR_SOURCE])

    interrupted = False
    started = time.monotonic()
    try:
        while time.monotonic() - started < seconds:
            time.sleep(0.5)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=5)
        pipeline.stop()
        time.sleep(0.3)
        witness.stop()

    injector_rc = None
    if injector is not None:
        try:
            injector_rc = injector.wait(timeout=15)
        except subprocess.TimeoutExpired:
            injector.kill()
            injector_rc = -1

    findings = classify_all(pipeline.flags, pipeline.key_events, witness.records, samples)
    meta = {"seconds": time.monotonic() - started, "interrupted": interrupted,
            "epochs": pipeline.epochs, "flagged_epochs": pipeline.flagged_epochs,
            "errors": errors}
    for line in render_report(meta, pipeline.flags, len(pipeline.key_events), witness,
                              findings, origin_ms):
        print(line)

    if args.self_test:
        ok = self_test_passed(findings, injector_rc)
        print("")
        print(f"  SELF-TEST {'PASSED' if ok else 'FAILED'}: injector exit {injector_rc}; "
              f"an injected Ctrl release must be classified {SYNTHETIC_KEYUP}.")
        print(f"\n  Saved to: {path}")
        return 0 if ok else 1
    print(f"\n  Saved to: {path}")
    return 0


# Takes an optional argv list; returns the exit code.
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minutes", type=float, default=15.0)
    parser.add_argument("--epoch-length", type=int, default=60)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    from agent.src.platform.dpi import enable_dpi_awareness, get_physical_screen_size

    enable_dpi_awareness()
    screen_w, screen_h = get_physical_screen_size()
    tool = load_gate_tool()
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    suffix = "_selftest" if args.self_test else ""
    path = Path.home() / ".guardianx" / f"diagnose_ctrl_keyup_origin_{stamp}{suffix}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    tee = tool._Transcript(sys.stdout, path)
    sys.stdout = tee
    try:
        return run(args, screen_w, screen_h, path)
    finally:
        sys.stdout = tee._stream
        tee.close()


if __name__ == "__main__":
    sys.exit(main())
