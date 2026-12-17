"""Mouse hook — timestamp and enqueue only (Build Spec §07).

Feeds three of the twelve features: click_rate_single/double (clicks),
scroll_px_s (scroll deltas) and mouse_idle_s plus heatmap_grid (movement).
Like the keyboard hook it does no interpretation whatsoever.

A note on movement volume: pointer movement fires far more often than any
other event — easily a hundred times a second while the hand is moving. That
is exactly why the callback must stay trivial, and why the queue is bounded.
Movement is still sequence-numbered like everything else, because §07 says
every raw event is, and because mouse_idle_s is defined by the gaps between
these events.

Coordinates are captured raw here and converted to relative grid cells later
(features/heatmap.py). Agent Briefing §4 forbids raw pixels LEAVING the
device; they exist in memory only long enough to be binned.

SCROLL (RC3, 2026-10-19). Wheel input no longer comes from pynput's on_scroll.
pynput's Windows listener reduces every wheel message to
`SHORT(mouseData >> 16) // 120` (floor division, pynput 1.8.2
mouse/_win32.py). A message whose delta is SMALLER than one notch (120) - which a
precision touchpad can send - was therefore distorted: +40 became 0 (lost) and -40
became -1 (a whole notch), so scrolling down or left was over-counted by up to
120x per message and scrolling up or right was lost, the sign of the delta deciding
which. (Whether a given touchpad and application deliver such messages is decided by
Windows and the driver; only agent/tools/probe_wheel_messages.py confirms it on real
hardware.) Whole-notch wheel deltas (multiples of 120) were exact either way. The raw signed delta is now read from the same
low-level hook message through pynput's documented `win32_event_filter` and
enqueued as FRACTIONAL NOTCHES (raw / 120) in the existing `dx` / `dy` payload,
so the payload contract that features/epoch.py reads - dx and dy are wheel
notches, summed as abs(dx) + abs(dy) - is unchanged, and so is scroll_px_s's
unit and formula; only the notch count is now right for sub-notch deltas. The
filter returns False for wheel messages only so pynput does not also dispatch
them (nothing is counted twice); it does NOT suppress anything - the message
still reaches every other application, and the hook still calls CallNextHookEx.

This measures only wheel messages (WM_MOUSEWHEEL / WM_MOUSEHWHEEL) that the
system low-level mouse hook sees. Dragging an application's scrollbar is a
pointer drag, not a wheel message, and is not measured; whether a given
application receives touchpad gestures as wheel messages is decided by Windows
and that application, not by GuardianX.
"""

from .event_queue import KIND_CLICK, KIND_MOVE, KIND_SCROLL

# Windows messages and constant (WinUser.h). One physical wheel notch is 120.
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
WHEEL_DELTA = 120

# MSLLHOOKSTRUCT.flags bits (WinUser.h). Applied 2026-10-21 (N9, Policy v1.1 P09; O-1): pynput 1.8.2
# treats either bit as "injected" and passes that to on_click / on_move as their last argument
# (mouse/_win32.py); the wheel filter reads the same bits itself. An injected event is still
# enqueued (never dropped, never corrected): its payload gains "injected": True and the queue
# counts it, so the epoch it lands in is marked. Real input keeps exactly the payload it had.
LLMHF_INJECTED = 0x00000001
LLMHF_LOWER_IL_INJECTED = 0x00000002
_INJECTED_FLAGS = LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED


# Decodes the signed wheel delta of a WM_MOUSEWHEEL / WM_MOUSEHWHEEL message.
# Takes the message id and MSLLHOOKSTRUCT.mouseData; returns the raw signed 16-bit
# delta (120 = one notch, may be smaller from a touchpad), or None when the message
# is not a wheel message. Pure integer arithmetic: no ctypes, no division, no loss.
def decode_wheel(msg, mouse_data):
    if msg != WM_MOUSEWHEEL and msg != WM_MOUSEHWHEEL:
        return None
    raw = (int(mouse_data) >> 16) & 0xFFFF
    if raw >= 0x8000:
        raw -= 0x10000
    return raw


# Runs the OS mouse hook, forwarding clicks, scrolls and movement to a queue.
class MouseHook:
    def __init__(self, event_queue):
        self._event_queue = event_queue
        self._listener = None

    # Click callback. Takes position, button and press state; returns nothing.
    # Releases are enqueued too and filtered later, so the callback stays a
    # straight enqueue rather than a conditional one.
    def _on_click(self, x_px, y_px, button, is_down, injected=False):
        payload = {"x_px": x_px, "y_px": y_px, "button": _button_name(button), "is_down": is_down}
        if injected:
            payload["injected"] = True
        self._event_queue.stamp_and_enqueue(KIND_CLICK, payload)

    # pynput win32_event_filter. Takes the message id and the MSLLHOOKSTRUCT; returns
    # True for every message that is not a wheel message (so pynput carries on exactly
    # as before) and False for wheel messages, which are enqueued here instead.
    #
    # Runs on the hook thread for EVERY mouse message, including the highest-frequency
    # movement, so the first statement rejects everything else. It must never raise:
    # pynput turns an exception in a listener callback into a stopped listener, which
    # would silently end all mouse measurement. A wheel message that cannot be decoded
    # is dropped, not invented. Plain ints are copied out; the ctypes struct is not
    # kept. Injected events are enqueued like clicks and keys are (not filtered), and since the
    # N9 proposal they are MARKED: "injected": True in the payload, counted by the queue.
    #
    # Payload (RC3): {"dx": ..., "dy": ...} in wheel notches as floats (raw delta / 120:
    # a whole notch is exactly +-1.0, a touchpad's 40 is 0.3333...). Positions are not
    # kept: nothing reads them for scroll. A message with a zero delta is still
    # enqueued as 0.0 / 0.0 so it still counts toward active_time_s, as before.
    def _wheel_filter(self, msg, data):
        if msg != WM_MOUSEWHEEL and msg != WM_MOUSEHWHEEL:
            return True
        try:
            raw = decode_wheel(msg, data.mouseData)
            if raw is not None:
                notches = raw / WHEEL_DELTA
                vertical = msg == WM_MOUSEWHEEL
                payload = {"dx": 0.0 if vertical else notches, "dy": notches if vertical else 0.0}
                if int(data.flags) & _INJECTED_FLAGS:
                    payload["injected"] = True
                self._event_queue.stamp_and_enqueue(KIND_SCROLL, payload)
        except Exception:
            pass
        return False

    # Movement callback. Takes the pointer position; returns nothing.
    # The highest-frequency callback in the agent, so it does the least.
    def _on_move(self, x_px, y_px, injected=False):
        if injected:
            self._event_queue.stamp_and_enqueue(
                KIND_MOVE, {"x_px": x_px, "y_px": y_px, "injected": True})
            return
        self._event_queue.stamp_and_enqueue(KIND_MOVE, {"x_px": x_px, "y_px": y_px})

    # Starts the OS hook. Takes nothing; returns nothing.
    def start(self):
        from pynput import mouse

        self._listener = mouse.Listener(
            # pynput 1.8.2 passes `injected` as the last argument when the callback accepts it.
            on_click=lambda x, y, b, pressed, injected=False: self._on_click(
                x, y, b, pressed, injected),
            # No on_scroll: wheel messages are taken from win32_event_filter (see the module
            # docstring), and passing both would count every scroll twice.
            on_move=self._on_move,
            win32_event_filter=self._wheel_filter,
        )
        self._listener.start()

    # Stops the OS hook. Takes nothing; returns nothing.
    def stop(self):
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    # Reports whether the hook thread is running. Takes nothing; returns a bool.
    def is_alive(self):
        return self._listener is not None and self._listener.is_alive()


# Converts a pynput Button to a stable name. Takes the button; returns a string.
def _button_name(button):
    return getattr(button, "name", str(button))
