"""Keyboard hook — classify at the hook, timestamp and enqueue (Build Spec §07; Policy v1.1 P15, P09).

APPLIED 2026-10-21 (finding N6/N9) under owner decision O-1, which authorised editing this protected file for
the N6/N9 proposal (.claude/security/evidence/session_20261021/n6_n9_proposal/). Security & GRC rulings Q1-Q6 of
that proposal are still requested, not granted.

WHAT CHANGED AND WHY
--------------------
Policy v1.1 P15: "Each key SHALL be converted to a class (letter, digit, space, modifier,
navigation) at the hook, so no typed character exists beyond it." The previous hook handed
pynput's `key.char` to the queue, so the character a participant typed travelled through the
queue and the feature layer in memory (finding N6).

This hook no longer uses pynput's on_press / on_release at all. It reads the raw
KBDLLHOOKSTRUCT through pynput's documented `win32_event_filter` - the same mechanism the RC3
wheel filter in hooks/mouse.py already uses - and returns False for every key message, so pynput
never dispatches the message and never translates it: NO CHARACTER IS EVER DERIVED FROM A KEY
EVENT. (Stated exactly: pynput's Listener constructor still builds its KeyTranslator layout TABLE -
ToUnicodeEx over every scan code and modifier state, at each listener construction, i.e. at each
re_register(), and again on WM_INPUTLANGCHANGE. That table describes the keyboard layout, not
anything typed, and existed before this change too; no lookup into it is ever made for an event.)
Returning False does not suppress anything:
pynput's SystemHook._handler still calls CallNextHookEx for the message (pynput 1.8.2,
_util/win32.py), so every other application receives the key exactly as before.

What leaves this file, per key event, is:
    {"key": <label>, "is_down": <bool>}            plus "injected": True only when Windows set
                                                     LLKHF_INJECTED / LLKHF_LOWER_IL_INJECTED
where <label> is either
  * the pynput name of a NON-CHARACTER named key (shift, ctrl_l, backspace, delete, enter, space,
    tab, left, f5, media_next, ...): a closed vocabulary of 61 names taken from pynput's own Key
    table, so MODIFIER_KEYS, CORRECTION_KEYS and every diagnostic that names a modifier keep
    working byte-for-byte; or
  * "<class>#<press id>" for every other key, where <class> is one of letter / digit / symbol /
    packet / other (decided from the virtual-key code, never from a character) and <press id> is
    a counter value assigned when the physical press BEGINS. It is not derived from the key: two
    presses of the same key get different ids, so the id carries no key identity. A Ctrl+letter
    command press is marked "^" on its key-down ("^letter#41"), which
    features/keystrokes.normalize_key_name() turns back into (name, is_chord=True) exactly as it
    did for the ASCII control character the old hook delivered.

WHY A PER-PRESS ID AND NOT A CLASS ALONE
----------------------------------------
The feature code identifies a physical press by its key label: auto-repeat filtering (a key-down
for a key already held is a repeat), hold-time pairing for keyboard_latency_ms, the Ctrl-chord
pairing and the carry of a held key across an epoch boundary all depend on it. With a bare class
label, rollover typing - t down, h down (t still held), t up, h up - makes h look like an
auto-repeat of t: it is dropped, typing_wpm undercounts, and the auto-repeat accounting still
reconciles, so nothing flags it. The per-press id keeps the pairing exact while carrying nothing
about which key was pressed.

WHY NOT A STABLE PER-KEY TOKEN (e.g. HMAC of the virtual-key code with a per-process key)
------------------------------------------------------------------------------------------
A token that is the same every time the same key is pressed turns one epoch of queued events
into a simple substitution cipher of the typed text, which frequency analysis recovers. The
per-press id has no such property. (Whether either satisfies P15 is a ruling for the Security &
GRC Lead - see .claude/security/evidence/session_20261021/n6_n9_proposal/PROPOSAL.md section 6.)

HOOK-SIDE STATE, AND WHY IT IS ALLOWED HERE
-------------------------------------------
The previous docstring argued against keeping state on the hook thread. That argument was about
DROPPING repeats here, which would consume no sequence number and so hide loss. Nothing is
dropped here: every key-down and key-up that is not inside a protected-context pause is enqueued
exactly as before. The state is one small dict (virtual-key code -> label) of the keys held right
now - at most a handful of entries - and O(1) work per event, so the hook stays within the
Windows low-level hook timeout by a wide margin. The virtual-key codes in that dict never leave
this object.

The dict lives on the KeyboardHook, not on the pynput listener, so it survives re_register() at
every epoch boundary (Build Spec §07, Ruling A): a key held across the boundary keeps its label
and its key-up still closes its own key-down. start() clears it, mirroring the collector's reset
of carried key-downs on Start/Resume.

PROTECTED-CONTEXT PAUSE (P15) - how this hook cooperates
--------------------------------------------------------
When the shared EventQueue reports that collection is paused (platform/protected_context.py sets
it), a press that BEGINS during the pause is not enqueued and neither is its key-up - even if the
pause has ended by the time the key is released, because a lone key-up would be an orphan that
flags the epoch for nothing. A press that began before the pause still has its key-up enqueued
(typically the Tab or click that moved focus into the password field), so no orphan is created
and nothing typed inside the protected context is enqueued. Suppressed events consume no sequence
number: they are a deliberate pause, not loss, and are counted separately by the queue.
"""

from .event_queue import KIND_KEY

# Windows messages (WinUser.h).
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
_DOWN_MESSAGES = frozenset({WM_KEYDOWN, WM_SYSKEYDOWN})
_UP_MESSAGES = frozenset({WM_KEYUP, WM_SYSKEYUP})

# KBDLLHOOKSTRUCT.flags bits (WinUser.h). pynput 1.8.2 treats either as "injected", and so do we.
LLKHF_LOWER_IL_INJECTED = 0x00000002
LLKHF_INJECTED = 0x00000010
_INJECTED_FLAGS = LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED

# Virtual-key codes used for classification (WinUser.h).
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_PACKET = 0xE7          # a SendInput KEYEVENTF_UNICODE character; its scanCode IS the character
_VK_LETTERS = range(0x41, 0x5B)                  # 'A'..'Z' key positions
_VK_DIGITS = frozenset(range(0x30, 0x3A)) | frozenset(range(0x60, 0x6A))   # top row, numpad
_VK_SYMBOLS = (frozenset(range(0x6A, 0x70))      # numpad * + separator - . /
               | frozenset(range(0xBA, 0xC1))    # OEM_1 .. OEM_3
               | frozenset(range(0xDB, 0xE0))    # OEM_4 .. OEM_8
               | frozenset({0xE2}))              # OEM_102

CLASS_LETTER = "letter"
CLASS_DIGIT = "digit"
CLASS_SYMBOL = "symbol"
CLASS_PACKET = "packet"
CLASS_OTHER = "other"
CHARACTER_CLASSES = (CLASS_LETTER, CLASS_DIGIT, CLASS_SYMBOL, CLASS_PACKET, CLASS_OTHER)

# Marks the key-down of a Ctrl+letter command press. Must match features/keystrokes.CHORD_MARK.
CHORD_MARK = "^"
PRESS_ID_SEPARATOR = "#"


# Builds the virtual-key-code -> name table for NON-CHARACTER named keys.
# Takes nothing; returns a dict.
#
# Built from pynput's own Key enum with the same comprehension pynput uses for its
# _SPECIAL_KEYS (keyboard/_win32.py), so a named key is called exactly what the previous hook
# called it - including pynput's last-wins choice for the one shared code (0xA5 -> alt_gr).
# The feature layer's MODIFIER_KEYS, CORRECTION_KEYS and the anomaly-label allow-list are all
# written against these names.
def named_key_table():
    from pynput.keyboard import Key

    return {key.value.vk: key.name for key in Key}


# Decides the class of a key that has no pynput name. Takes a virtual-key code; returns one of
# CHARACTER_CLASSES.
#
# From the virtual-key code only - no character is derived. On non-US layouts a key's
# class can differ from what it types (an AZERTY digit-row key types 'é' unshifted; an Arabic
# letter can sit on an OEM key): the class is informational, and none of typing_wpm,
# typing_error_rate or keyboard_latency_ms reads it - all three treat every non-named key alike.
def classify_vk(vk):
    if vk in _VK_LETTERS:
        return CLASS_LETTER
    if vk in _VK_DIGITS:
        return CLASS_DIGIT
    if vk in _VK_SYMBOLS:
        return CLASS_SYMBOL
    if vk == VK_PACKET:
        return CLASS_PACKET
    return CLASS_OTHER


# Reads whether a key is down right now, from the OS. Takes a virtual-key code; returns a bool.
#
# The same source pynput's KeyTranslator used to decide the Ctrl state that produced a control
# character (GetAsyncKeyState, pynput 1.8.2 _util/win32.py _modifier_state), so a chord is
# recognised under the same condition as before, and a Ctrl key-up lost to the secure desktop
# cannot leave a stale "Ctrl held" behind (state derived from our own event stream could).
def _make_async_key_state():
    import ctypes

    # Review R-3 (2026-10-21): a private handle, so the argtypes/restype below never change the shared
    # ctypes.windll.user32 object that pynput declares for itself.
    get_async_key_state = ctypes.WinDLL("user32").GetAsyncKeyState
    get_async_key_state.argtypes = (ctypes.c_int,)
    get_async_key_state.restype = ctypes.c_short

    def is_down(vk):
        return bool(get_async_key_state(vk) & 0x8000)

    return is_down


# Runs the OS keyboard hook, forwarding a class label for every press and release to a queue.
#
# Owns the pynput listener and the small held-key table. Start it, and it feeds the shared
# EventQueue until stopped.
class KeyboardHook:
    # key_state: optional callable(vk) -> bool used to read Ctrl/Alt; tests pass a fake. The
    # default reads GetAsyncKeyState.
    def __init__(self, event_queue, key_state=None):
        # Checked here, loudly, because the filter below swallows exceptions (it must): a queue
        # without the pause API would otherwise lose every key with no error anywhere. This file
        # and hooks/event_queue.py must be applied together.
        for method in ("is_paused", "note_suppressed", "stamp_and_enqueue"):
            if not callable(getattr(event_queue, method, None)):
                raise TypeError(f"KeyboardHook needs an event queue with {method}()")
        # Same reason, for the feature layer: without the chord-mark normalize_key_name() branch a
        # "^letter#41" key-down is NOT recognised as a command, so every Ctrl+C / Ctrl+V would be
        # counted as a typed character in typing_wpm - unflagged. This file,
        # features/keystrokes.py and hooks/event_queue.py are ONE change set.
        from ..features.keystrokes import normalize_key_name

        probe = f"{CLASS_LETTER}{PRESS_ID_SEPARATOR}0"
        if normalize_key_name(CHORD_MARK + probe) != (probe, True):
            raise TypeError("features/keystrokes.normalize_key_name does not understand the chord "
                            "mark; apply keyboard.py and keystrokes.py together")
        self._event_queue = event_queue
        self._listener = None
        self._named = named_key_table()
        self._key_state = key_state
        # vk -> (down_label, base_label, suppressed) for every key held right now.
        self._held = {}
        self._next_press_id = 0

    # Returns a fresh press id. Takes nothing; returns an int. Runs on the hook thread only.
    def _new_press_id(self):
        press_id = self._next_press_id
        self._next_press_id = press_id + 1
        return press_id

    # Decides whether the press beginning now is a Ctrl+letter command. Takes the vk; returns a
    # bool. Ctrl down and Alt up: Ctrl+Alt is AltGr, which types a character, not a command.
    def _is_chord(self, vk):
        if vk not in _VK_LETTERS:
            return False
        key_state = self._key_state
        if key_state is None:
            key_state = self._key_state = _make_async_key_state()
        return key_state(VK_CONTROL) and not key_state(VK_MENU)

    # Turns one key message into at most one queue event. Takes the vk, whether it went down and
    # whether Windows marked it injected; returns nothing.
    def _on_key(self, vk, is_down, injected):
        held = self._held
        name = self._named.get(vk)
        if is_down:
            entry = held.get(vk)
            if entry is None:
                # A new physical press. Auto-repeat key-downs find their entry and reuse it, so
                # they carry the same label and the feature layer recognises them as repeats.
                suppressed = self._event_queue.is_paused()
                if name is not None:
                    base = name
                    down_label = name
                else:
                    base = f"{classify_vk(vk)}{PRESS_ID_SEPARATOR}{self._new_press_id()}"
                    down_label = CHORD_MARK + base if self._is_chord(vk) else base
                entry = (down_label, base, suppressed)
                held[vk] = entry
            label, _base, suppressed = entry
        else:
            entry = held.pop(vk, None)
            if entry is None:
                # A key-up whose key-down this hook never saw (hook attached mid-press, or a
                # press that began before start()). A fresh id keeps it an orphan, exactly as a
                # name with no open key-down was before, and the feature layer reports it.
                suppressed = self._event_queue.is_paused()
                label = name if name is not None else (
                    f"{classify_vk(vk)}{PRESS_ID_SEPARATOR}{self._new_press_id()}")
            else:
                _down_label, label, suppressed = entry
        if suppressed:
            self._event_queue.note_suppressed()
            return
        payload = {"key": label, "is_down": is_down}
        if injected:
            payload["injected"] = True
        self._event_queue.stamp_and_enqueue(KIND_KEY, payload, honour_pause=False)

    # pynput win32_event_filter. Takes the message id and the KBDLLHOOKSTRUCT; returns False for
    # key messages (pynput does not dispatch them, so it never translates them to a character)
    # and True for anything else.
    #
    # Runs inside the low-level hook procedure for every keyboard message. It must never raise:
    # an exception here would be treated by pynput as a listener failure. Only plain ints are
    # read from the struct; scanCode is never read (for VK_PACKET it holds the typed character).
    def _key_filter(self, msg, data):
        if msg in _DOWN_MESSAGES:
            is_down = True
        elif msg in _UP_MESSAGES:
            is_down = False
        else:
            return True
        try:
            vk = int(data.vkCode)
            injected = bool(int(data.flags) & _INJECTED_FLAGS)
            self._on_key(vk, is_down, injected)
        except Exception:
            pass
        return False

    # Installs a pynput listener whose only input path is _key_filter.
    def _install(self):
        from pynput import keyboard

        self._listener = keyboard.Listener(win32_event_filter=self._key_filter)
        self._listener.start()

    # Stops the current listener, if any, without touching the held-key table.
    def _stop_listener(self):
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    # Starts the OS hook. Takes nothing; returns nothing.
    #
    # Stops any listener already installed before creating the replacement (Build Spec §07
    # rejects overlapping hooks; see the history in the previous version of this file). Clears
    # the held-key table: a press that spans a Pause/Resume must not be paired across it, the
    # same rule the collector applies to carried key-downs (Build Spec §07, dated note
    # 2026-09-06).
    def start(self):
        self._stop_listener()
        self._held = {}
        self._install()

    # Stops the OS hook. Takes nothing; returns nothing. Safe when never started.
    def stop(self):
        self._stop_listener()
        self._held = {}

    # Re-registers the OS keyboard hook sequentially. Takes nothing; returns the measured gap in
    # milliseconds (float).
    #
    # Stops and joins the existing listener before installing the replacement, so listeners never
    # overlap (Build Spec §07). The held-key table is deliberately KEPT: a key held across the
    # epoch boundary must keep its label so that its key-up closes its own key-down.
    def re_register(self):
        import time

        t0 = time.perf_counter()
        if self._listener is not None:
            self._listener.stop()
            if hasattr(self._listener, "join"):
                self._listener.join(timeout=2.0)
            self._listener = None
        self._install()
        return (time.perf_counter() - t0) * 1000.0

    # Reports whether the hook thread is running. Takes nothing; returns a bool.
    def is_alive(self):
        return self._listener is not None and self._listener.is_alive()
