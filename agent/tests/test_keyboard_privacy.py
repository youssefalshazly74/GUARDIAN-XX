"""Keyboard privacy (Policy v1.1 P15, finding N6) and feature parity - project tests, applied 2026-10-21 (owner decision O-1).

Project tests, not the security team's X1-X9. Proposed location: agent/tests/test_keyboard_privacy.py.
They drive the hook's win32_event_filter directly with fake KBDLLHOOKSTRUCTs; no OS hook
is installed (and the suite's no-hook plugin replaces pynput's listeners anyway).

PRIVACY: the property tested is NON-INTERFERENCE - what the hook enqueues is a function of the key
CLASS sequence and timing only. Two keystroke scripts that differ only in WHICH letter / digit /
symbol was pressed produce byte-identical queue payloads. That is the precise meaning of "no typed
character exists beyond the hook" that a test can check. (The proposed labels do contain printable
characters - "letter#41" - so "no printable character in any payload" is not the property; "nothing
that depends on which key" is.)

PARITY: a physical keystroke script (virtual-key code, down/up, time) is rendered twice:
  * OLD - what the current hook enqueued: pynput 1.8.2's key name for named keys, otherwise the
    character pynput's KeyTranslator produced from the US layout for the modifier state AT THAT
    EVENT (control character under Ctrl, capital under Shift; pynput _util/win32.py
    KeyTranslator.__call__ / _modifier_state). The model covers only the cases written below;
  * NEW - what the hook enqueues for the same script;
and both go through the same build_epoch(). On every script where the old naming identified each
physical press consistently (the old name of a press is the same on its down, its repeats and its
up, and no two presses held at once share an old name), all three keyboard features, the flag and
the reasons must be IDENTICAL. Where that condition fails, the old naming itself mis-paired the
press; test_divergence_* pins the documented behaviour change by hand-derived values.
"""

import ast
import inspect
import random
import re

import pytest

from agent.src.features.epoch import build_epoch
from agent.src.features.keystrokes import normalize_key_name
from agent.src.hooks import keyboard as kb
from agent.src.hooks.event_queue import KIND_KEY, EventQueue, RawEvent
from agent.src.hooks.keyboard import (
    CHARACTER_CLASSES,
    VK_CONTROL,
    VK_MENU,
    VK_PACKET,
    WM_KEYDOWN,
    WM_KEYUP,
    WM_SYSKEYDOWN,
    WM_SYSKEYUP,
    KeyboardHook,
    named_key_table,
)

NAMED = named_key_table()
LABEL = re.compile(r"^\^?(" + "|".join(CHARACTER_CLASSES) + r")#\d+$")
EPOCH_MS = 60_000.0
SCREEN_W, SCREEN_H = 2880, 1800

VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL, VK_LMENU, VK_RMENU = 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5
SHIFTS, CTRLS, ALTS = {VK_LSHIFT, VK_RSHIFT}, {VK_LCONTROL, VK_RCONTROL}, {VK_LMENU, VK_RMENU}
LETTERS = list(range(0x41, 0x5B))
DIGITS = list(range(0x30, 0x3A))
OEM = {0xBA: (";", ":"), 0xBC: (",", "<"), 0xBD: ("-", "_"), 0xBE: (".", ">"), 0xBF: ("/", "?")}
SHIFTED_DIGITS = ")!@#$%^&*("
VK_SPACE, VK_RETURN, VK_BACK, VK_DELETE, VK_TAB, VK_LEFT = 0x20, 0x0D, 0x08, 0x2E, 0x09, 0x25


class Data:
    """A fake KBDLLHOOKSTRUCT. Reading scanCode is a test failure: for VK_PACKET it IS the character."""

    def __init__(self, vk, flags=0):
        self.vkCode = vk
        self.flags = flags

    @property
    def scanCode(self):
        raise AssertionError("the hook read scanCode")


class Recorder:
    """Stands in for EventQueue, recording payloads; implements the proposed pause API."""

    def __init__(self):
        self.payloads = []
        self.paused = False
        self.suppressed = 0

    def is_paused(self):
        return self.paused

    def note_suppressed(self):
        self.suppressed += 1

    def stamp_and_enqueue(self, kind, payload, honour_pause=True):
        assert kind == KIND_KEY
        self.payloads.append(payload)
        return True


def new_hook(state=None):
    held = set() if state is None else state
    rec = Recorder()
    hook = KeyboardHook(rec, key_state=lambda vk: (
        bool(held & CTRLS) if vk == VK_CONTROL else bool(held & ALTS) if vk == VK_MENU else False))
    return hook, rec, held


def press(hook, held, vk, is_down, flags=0):
    if is_down:
        held.add(vk)
    msg = WM_KEYDOWN if is_down else WM_KEYUP
    assert hook._key_filter(msg, Data(vk, flags)) is False
    if not is_down:
        held.discard(vk)


# =============================================================================== privacy
def test_every_virtual_key_yields_only_a_name_or_a_class_label():
    hook, rec, held = new_hook()
    for vk in range(256):
        press(hook, held, vk, True)
        press(hook, held, vk, False)
    assert len(rec.payloads) == 512
    for p in rec.payloads:
        assert set(p) == {"key", "is_down"}
        assert p["key"] in NAMED.values() or LABEL.match(p["key"]), p
    # Named keys are exactly pynput's non-character keys: none is a single character.
    assert all(len(name) > 1 for name in NAMED.values())


def _render(vks_with_timing):
    hook, rec, held = new_hook()
    for vk, is_down in vks_with_timing:
        press(hook, held, vk, is_down)
    return rec.payloads


def test_non_interference_which_letter_digit_or_symbol_was_typed_changes_nothing():
    rng = random.Random(20261021)
    for _ in range(200):
        script = []
        for _ in range(rng.randint(5, 60)):
            pool = rng.choice([LETTERS, DIGITS, list(OEM), [VK_SPACE, VK_BACK, VK_RETURN]])
            vk = rng.choice(pool)
            script.append((vk, True))
            script.append((vk, False))
        # Substitute every letter by another letter, digit by digit, symbol by symbol - with a
        # random permutation per class, so different keys stay different.
        perm = {}
        for pool in (LETTERS, DIGITS, list(OEM)):
            shuffled = pool[:]
            rng.shuffle(shuffled)
            perm.update(zip(pool, shuffled))
        other = [(perm.get(vk, vk), d) for vk, d in script]
        assert _render(script) == _render(other)


def test_overlapping_presses_of_one_key_class_are_still_told_apart():
    # Rollover: t down, h down (t still held), t up, h up. With a bare class label, h would look
    # like an auto-repeat of t and be dropped. Distinct press ids keep them apart.
    hook, rec, held = new_hook()
    press(hook, held, 0x54, True)
    press(hook, held, 0x48, True)
    press(hook, held, 0x54, False)
    press(hook, held, 0x48, False)
    keys = [p["key"] for p in rec.payloads]
    assert keys[0] != keys[1] and keys[2] == keys[0] and keys[3] == keys[1]


def test_two_presses_of_the_same_key_get_different_ids():
    hook, rec, held = new_hook()
    for _ in range(2):
        press(hook, held, 0x45, True)
        press(hook, held, 0x45, False)
    assert rec.payloads[0]["key"] != rec.payloads[2]["key"]


def test_auto_repeat_key_downs_keep_the_label_of_their_press():
    hook, rec, held = new_hook()
    press(hook, held, 0x41, True)
    for _ in range(5):
        hook._key_filter(WM_KEYDOWN, Data(0x41))
    press(hook, held, 0x41, False)
    assert len({p["key"] for p in rec.payloads}) == 1


def test_a_unicode_packet_is_classified_without_reading_its_character():
    # Data.scanCode raises if read; a read would make the filter swallow the event and the
    # assertion on the payload count below would fail.
    hook, rec, held = new_hook()
    press(hook, held, VK_PACKET, True)
    press(hook, held, VK_PACKET, False)
    assert [p["key"].split("#")[0] for p in rec.payloads] == ["packet", "packet"]


def test_ctrl_letter_is_marked_as_a_command_on_its_key_down_only():
    hook, rec, held = new_hook()
    press(hook, held, VK_LCONTROL, True)
    press(hook, held, 0x56, True)
    press(hook, held, 0x56, False)
    press(hook, held, VK_LCONTROL, False)
    down, up = rec.payloads[1]["key"], rec.payloads[2]["key"]
    assert down == "^" + up
    assert normalize_key_name(down) == (up, True)
    assert normalize_key_name(up) == (up, False)


def test_altgr_and_ctrl_with_a_non_letter_are_not_commands():
    hook, rec, held = new_hook()
    for vk in (VK_LCONTROL, VK_RMENU):           # AltGr = LCtrl + RAlt
        press(hook, held, vk, True)
    press(hook, held, 0x45, True)
    press(hook, held, 0x45, False)
    for vk in (VK_RMENU, VK_LCONTROL):
        press(hook, held, vk, False)
    press(hook, held, VK_LCONTROL, True)
    press(hook, held, 0x31, True)                # Ctrl+1
    press(hook, held, 0x31, False)
    press(hook, held, VK_LCONTROL, False)
    assert not any(p["key"].startswith("^") for p in rec.payloads)


def test_a_typed_caret_under_the_old_hook_is_not_mistaken_for_the_new_chord_mark():
    assert normalize_key_name("^") == ("^", False)


def test_injected_input_is_marked_and_real_input_is_unchanged():
    hook, rec, held = new_hook()
    press(hook, held, 0x41, True, flags=0x10)    # LLKHF_INJECTED
    press(hook, held, 0x41, False, flags=0x02)   # LLKHF_LOWER_IL_INJECTED
    press(hook, held, 0x42, True)
    press(hook, held, 0x42, False)
    assert [p.get("injected") for p in rec.payloads] == [True, True, None, None]


def test_the_real_queue_counts_injected_events():
    queue = EventQueue()
    hook = KeyboardHook(queue, key_state=lambda vk: False)
    hook._key_filter(WM_SYSKEYDOWN, Data(0x41, 0x10))
    hook._key_filter(WM_SYSKEYUP, Data(0x41, 0x10))
    hook._key_filter(WM_KEYDOWN, Data(0x42))
    events, counts = queue.drain()
    assert len(events) == 3 and counts["injected"] == 2 and counts["key_downs"] == 2


def test_non_key_messages_are_passed_on_to_pynput_and_garbage_never_raises():
    hook, rec, held = new_hook()
    assert hook._key_filter(0x0051, Data(0x41)) is True          # WM_INPUTLANGCHANGE
    assert hook._key_filter(WM_KEYDOWN, object()) is False       # no vkCode: swallowed, no raise
    assert rec.payloads == []


def test_held_labels_survive_re_registration_and_are_cleared_by_start():
    hook, rec, held = new_hook()
    hook.start()
    press(hook, held, 0x41, True)
    hook.re_register()                                           # epoch boundary (Ruling A)
    press(hook, held, 0x41, False)
    assert rec.payloads[0]["key"] == rec.payloads[1]["key"]
    press(hook, held, 0x42, True)
    hook.start()                                                 # Pause/Resume
    press(hook, held, 0x42, False)
    assert rec.payloads[2]["key"] != rec.payloads[3]["key"]      # orphan, exactly as before
    hook.stop()


def test_a_queue_without_the_pause_api_is_refused_loudly():
    class OldQueue:
        def stamp_and_enqueue(self, kind, payload):
            pass

    with pytest.raises(TypeError):
        KeyboardHook(OldQueue())


def test_a_feature_layer_without_the_chord_branch_is_refused_loudly(monkeypatch):
    # Applying keyboard.py without keystrokes.py would count every Ctrl+C / Ctrl+V as typing.
    import agent.src.features.keystrokes as ks

    monkeypatch.setattr(ks, "normalize_key_name", lambda name: (name, False))
    with pytest.raises(TypeError):
        KeyboardHook(Recorder())


def test_the_hook_source_never_touches_a_character():
    tree = ast.parse(inspect.getsource(kb))
    doc = tree.body[0]
    names = set()
    for node in ast.walk(tree):
        if node is doc or node is getattr(doc, "value", None):
            continue
        if isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.keyword) and node.arg:
            names.add(node.arg)
    for forbidden in ("char", "scanCode", "KeyTranslator", "ToUnicodeEx", "on_press",
                      "on_release", "from_char", "_translate"):
        assert forbidden not in names, forbidden


# =============================================================================== parity
def old_name(vk, held):
    """What the CURRENT hook enqueued for this vk with these keys held (pynput 1.8.2, US layout)."""
    if vk in NAMED:
        return NAMED[vk]
    shift, ctrl, alt = bool(held & SHIFTS), bool(held & CTRLS), bool(held & ALTS)
    char = None
    if 0x41 <= vk <= 0x5A:
        if ctrl and not alt:
            char = chr(vk - 0x40)
        elif not ctrl and not alt:
            char = chr(vk) if shift else chr(vk).lower()
    elif 0x30 <= vk <= 0x39 and not ctrl and not alt:
        char = SHIFTED_DIGITS[vk - 0x30] if shift else chr(vk)
    elif vk in OEM and not ctrl and not alt:
        char = OEM[vk][1] if shift else OEM[vk][0]
    return char if char is not None else f"<{vk}>"


def render_old_and_new(script):
    """script: list of (t_ms, vk, is_down). Returns (old_payloads, new_payloads, consistent)."""
    hook, rec, held = new_hook()
    old, held_old = [], set()
    press_names = {}          # vk -> set of normalised old names over the press
    open_names = {}
    consistent = True
    for t, vk, is_down in script:
        if is_down:
            held_old.add(vk)
        name = old_name(vk, held_old)
        norm = normalize_key_name(name)[0]
        if is_down and vk not in press_names:
            press_names[vk] = {norm}
            if norm in open_names.values():
                consistent = False                    # two held presses share an old name
            open_names[vk] = norm
        elif vk in press_names:
            press_names[vk].add(norm)
        if not is_down:
            if len(press_names.pop(vk, {norm})) != 1:
                consistent = False                    # the old name changed during the press
            open_names.pop(vk, None)
            held_old.discard(vk)
        old.append({"key": name, "is_down": is_down})
        press(hook, held, vk, is_down)
    return old, rec.payloads, consistent


def features(script, payloads):
    """Runs build_epoch over 60 s windows with the collector's carry; returns per-epoch tuples."""
    raw = [RawEvent(i, t, KIND_KEY, p) for i, ((t, _vk, _d), p) in enumerate(zip(script, payloads))]
    end = max(t for t, _, _ in script)
    out, carried, start, expected_seq = [], {}, 0.0, 0
    while start <= end:
        window = [e for e in raw if start <= e.t_ms < start + EPOCH_MS]
        counts = {"key_downs": sum(1 for e in window if e.payload["is_down"]), "clicks": 0, "dropped": 0}
        row = build_epoch(window, counts, [], start, start + EPOCH_MS, 500, SCREEN_W, SCREEN_H,
                          expected_first_seq=expected_seq, carried_key_downs=carried,
                          max_key_hold_ms=EPOCH_MS)
        carried = row.keys_still_held
        if window:
            expected_seq = window[-1].seq + 1
        out.append((row.typing_wpm, row.typing_error_rate, row.keyboard_latency_ms,
                    row.sensor_integrity_flag, list(row.integrity_reasons)))
        start += EPOCH_MS
    return out


def generate(rng, duration_ms=110_000.0):
    """A synthetic typing session with rollover, capitals, Ctrl chords, corrections and held keys.
    Modifier tokens start and end with nothing else held, so the old naming stays consistent."""
    plain = LETTERS + DIGITS + list(OEM) + [VK_SPACE] * 8 + [VK_BACK] * 3 + [VK_DELETE, VK_RETURN,
                                                                             VK_TAB, VK_LEFT]
    events, t, last_release, busy_until = [], 0.0, 0.0, {}
    while t < duration_ms:
        r = rng.random()
        if r < 0.80:                                         # plain key, rollover allowed
            vk = rng.choice(plain)
            dwell = rng.uniform(45, 190)
            if t <= busy_until.get(vk, -1.0):                # that key is still physically down
                t += 40
                continue
            events.append((t, vk, True))
            if rng.random() < 0.03:                          # held long enough to auto-repeat
                dwell = rng.uniform(700, 1500)
                rt = t + 500
                while rt < t + dwell:
                    events.append((rt, vk, True))
                    rt += 33.3
            events.append((t + dwell, vk, False))
            busy_until[vk] = t + dwell
            last_release = max(last_release, t + dwell)
            t += rng.uniform(55, 230)
        else:                                                # capital or Ctrl chord, isolated
            t = max(t, last_release) + rng.uniform(20, 120)
            mod = VK_LSHIFT if r < 0.92 else VK_LCONTROL
            events.append((t, mod, True))
            t += rng.uniform(25, 70)
            for _ in range(1 if mod == VK_LSHIFT else rng.randint(1, 3)):
                vk = rng.choice(LETTERS)
                dwell = rng.uniform(40, 150)
                events.append((t, vk, True))
                events.append((t + dwell, vk, False))
                t += dwell + rng.uniform(30, 90)
            events.append((t, mod, False))
            last_release = t
            t += rng.uniform(60, 200)
    events.sort(key=lambda e: (e[0], not e[2]))      # stable: a down before an up at the same instant
    return events


def test_parity_on_recorded_synthetic_streams():
    rng = random.Random(42)
    compared = consistent_streams = 0
    for _ in range(300):
        script = generate(rng)
        old, new, consistent = render_old_and_new(script)
        if not consistent:
            continue
        consistent_streams += 1
        a, b = features(script, old), features(script, new)
        assert a == b
        compared += len(a)
    assert consistent_streams >= 270, consistent_streams     # the generator stays in-model
    assert compared >= 2 * consistent_streams


def test_parity_holds_when_ctrl_is_released_before_the_letter():
    # Old: down '\x16' (Ctrl held) and up 'v' - normalised to one name, so it paired. New: one id.
    script = [(0.0, VK_LCONTROL, True), (60.0, 0x56, True), (120.0, VK_LCONTROL, False),
              (180.0, 0x56, False), (400.0, 0x41, True), (480.0, 0x41, False)]
    old, new, consistent = render_old_and_new(script)
    assert consistent
    assert features(script, old) == features(script, new)


# =============================================================================== documented divergence
def test_divergence_shift_released_before_the_letter_now_pairs():
    # Shift down 0, A down 50 (old name 'A'), Shift up 120, A up 200 (old name 'a': pynput reads the
    # modifier state at each event). Hand-derived:
    #   old: the 'a' key-up has no matching key-down -> flagged; 'A' stays open and is carried;
    #        keyboard_latency_ms None (the only completed press is Shift, a modifier).
    #   new: one press, dwell 200 - 50 = 150.0 ms, nothing flagged.
    #   both: one character key-down in one active second -> (1 / 5) / (1 / 60) = 12.0 WPM; 0 errors.
    script = [(0.0, VK_LSHIFT, True), (50.0, 0x41, True), (120.0, VK_LSHIFT, False), (200.0, 0x41, False)]
    old, new, consistent = render_old_and_new(script)
    assert not consistent
    (o_wpm, o_err, o_lat, o_flag, o_reasons), = features(script, old)
    (n_wpm, n_err, n_lat, n_flag, n_reasons), = features(script, new)
    assert (o_wpm, o_err, o_lat, o_flag) == (12.0, 0.0, None, True)
    assert any("no matching key-down" in r for r in o_reasons)
    assert (n_wpm, n_err, n_lat, n_flag, n_reasons) == (12.0, 0.0, 150.0, False, [])
