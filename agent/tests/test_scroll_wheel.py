"""Scroll measurement from raw wheel deltas (RC3, 2026-10-19).

What these tests prove, and what they do NOT: they feed SYNTHETIC wheel values (plain integers and
stand-in MSLLHOOKSTRUCT objects) through the decoding, the hook wiring, the queue and the unchanged epoch
maths. They prove the arithmetic and the wiring. They are NOT evidence of how a real laptop touchpad, or any
real driver, delivers scrolling to a Windows low-level hook: that is a property of Windows and of each
application, and only the owner-run probe (agent/tools/probe_wheel_messages.py) on real hardware can show it.
No test here installs an OS hook.

The defect these cover: pynput 1.8.2 turned every wheel message into `SHORT(mouseData >> 16) // 120` (floor
division), so a touchpad delta of +40 became 0 and -40 became -1. Whole-notch (multiple of 120) input was
exact. The fix reads the raw delta in the hook and enqueues FRACTIONAL NOTCHES (raw / 120) in the existing
dx / dy payload; features/epoch.py (a protected file) is unchanged. Every expected value is worked out by hand.
"""

import math
from types import SimpleNamespace

import pytest

from agent.src.features import epoch as epoch_module
from agent.src.features.epoch import WHEEL_PAGESCROLL, build_epoch, compute_scroll_px_s
from agent.src.hooks.event_queue import KIND_CLICK, KIND_MOVE, KIND_SCROLL, EventQueue, RawEvent
from agent.src.hooks.mouse import (
    WHEEL_DELTA,
    WM_MOUSEHWHEEL,
    WM_MOUSEWHEEL,
    MouseHook,
    decode_wheel,
)

WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_XBUTTONDOWN = 0x0200, 0x0201, 0x020B


def packed(raw):
    """The mouseData DWORD a wheel message carries: the signed delta in the high word."""
    return (raw & 0xFFFF) << 16


def old_pynput_notches(raw):
    """What pynput 1.8.2 reported for one wheel message: SHORT(raw) // 120 (floor division)."""
    return raw // 120


def send(hook, raws, msg=WM_MOUSEWHEEL, flags=0):
    for raw in raws:
        hook._wheel_filter(msg, SimpleNamespace(mouseData=packed(raw), flags=flags))


def events_from_hook(raws, msg=WM_MOUSEWHEEL, t0=0.0):
    """Raw deltas -> the real hook filter -> the real queue -> the RawEvents the epoch maths receives."""
    queue = EventQueue()
    send(MouseHook(queue), raws, msg)
    drained, _ = queue.drain()
    return [RawEvent(e.seq, t0 + i, e.kind, e.payload) for i, e in enumerate(drained)]


# ----------------------------------------------------------------------------- decoding


@pytest.mark.parametrize("raw", [120, -120, 240, -240, 40, -40, 1, -1, 0, 32767, -32768])
@pytest.mark.parametrize("msg", [WM_MOUSEWHEEL, WM_MOUSEHWHEEL])
def test_decode_returns_the_signed_delta_unchanged(msg, raw):
    assert decode_wheel(msg, packed(raw)) == raw


def test_decode_ignores_the_low_word():
    # Only the high word is the delta; whatever sits in the low word must not leak in.
    assert decode_wheel(WM_MOUSEWHEEL, packed(-40) | 0xFFFF) == -40
    assert decode_wheel(WM_MOUSEWHEEL, packed(120) | 0x1234) == 120


@pytest.mark.parametrize("msg", [WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_XBUTTONDOWN, 0, 0x020C])
def test_decode_of_a_message_that_is_not_a_wheel_is_none(msg):
    # 0x020B is WM_XBUTTONDOWN, whose mouseData high word is a button number, not a delta.
    assert decode_wheel(msg, packed(120)) is None


def test_the_defect_stated_as_numbers():
    # The rc.2 behaviour, so the reason for this change is a number and not an assertion:
    # small deltas were lost one way and counted as a whole notch the other way.
    assert old_pynput_notches(40) == 0
    assert old_pynput_notches(-40) == -1
    assert old_pynput_notches(119) == 0
    assert old_pynput_notches(-1) == -1
    assert decode_wheel(WM_MOUSEWHEEL, packed(40)) == 40
    assert decode_wheel(WM_MOUSEWHEEL, packed(-40)) == -40


def test_the_constant_is_the_windows_wheel_delta():
    assert WHEEL_DELTA == 120


# ----------------------------------------------------------------------------- the filter


class RecordingQueue:
    def __init__(self):
        self.events = []

    def stamp_and_enqueue(self, kind, payload):
        self.events.append((kind, dict(payload)))
        return True


def hook_and_queue():
    queue = RecordingQueue()
    return MouseHook(queue), queue


def test_a_vertical_message_is_enqueued_as_fractional_notches_and_not_passed_on():
    hook, queue = hook_and_queue()
    assert hook._wheel_filter(WM_MOUSEWHEEL, SimpleNamespace(mouseData=packed(-40), flags=0)) is False
    [(kind, payload)] = queue.events
    assert kind == KIND_SCROLL and payload["dx"] == 0.0
    assert math.isclose(payload["dy"], -40 / 120)           # a third of a notch - not -1 as in rc.2


def test_a_positive_small_delta_is_kept_not_floored_to_zero():
    hook, queue = hook_and_queue()
    hook._wheel_filter(WM_MOUSEWHEEL, SimpleNamespace(mouseData=packed(40), flags=0))
    assert math.isclose(queue.events[0][1]["dy"], 1 / 3)    # rc.2 recorded 0


@pytest.mark.parametrize("raw,notches", [(120, 1.0), (-120, -1.0), (240, 2.0), (-240, -2.0), (360, 3.0)])
def test_whole_notches_are_exactly_whole_so_wheel_input_is_unchanged_from_rc2(raw, notches):
    hook, queue = hook_and_queue()
    hook._wheel_filter(WM_MOUSEWHEEL, SimpleNamespace(mouseData=packed(raw), flags=0))
    assert queue.events[0][1]["dy"] == notches              # exact equality: k*120 / 120.0 == k
    assert old_pynput_notches(raw) == notches


def test_a_horizontal_message_is_enqueued_on_dx_only():
    hook, queue = hook_and_queue()
    assert hook._wheel_filter(WM_MOUSEHWHEEL, SimpleNamespace(mouseData=packed(240), flags=0)) is False
    assert queue.events == [(KIND_SCROLL, {"dx": 2.0, "dy": 0.0})]


@pytest.mark.parametrize("msg", [WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_XBUTTONDOWN])
def test_every_other_message_is_left_to_pynput_and_nothing_is_enqueued(msg):
    hook, queue = hook_and_queue()
    assert hook._wheel_filter(msg, SimpleNamespace(mouseData=packed(120), flags=0)) is True
    assert queue.events == []


def test_the_scroll_payload_carries_no_position():
    hook, queue = hook_and_queue()
    hook._wheel_filter(WM_MOUSEWHEEL, SimpleNamespace(mouseData=packed(120), flags=0, pt=SimpleNamespace(x=5, y=6)))
    assert set(queue.events[0][1]) == {"dx", "dy"}


def test_a_zero_delta_message_is_still_enqueued_so_active_time_is_unchanged():
    hook, queue = hook_and_queue()
    hook._wheel_filter(WM_MOUSEWHEEL, SimpleNamespace(mouseData=packed(0), flags=0))
    assert queue.events == [(KIND_SCROLL, {"dx": 0.0, "dy": 0.0})]
    assert math.copysign(1.0, queue.events[0][1]["dy"]) == 1.0      # never -0.0


def test_injected_wheel_messages_are_counted_like_injected_clicks_and_keys():
    # LLMHF_INJECTED = 1, LLMHF_LOWER_IL_INJECTED = 2. Some touchpad drivers inject wheel input, so
    # filtering would zero genuine scrolling; the flag is not read at all.
    hook, queue = hook_and_queue()
    for flags in (0x1, 0x2, 0x3):
        hook._wheel_filter(WM_MOUSEWHEEL, SimpleNamespace(mouseData=packed(120), flags=flags))
    assert len(queue.events) == 3


def test_a_message_that_cannot_be_read_is_dropped_and_never_raises():
    # pynput turns an exception in a listener callback into a stopped listener, ending ALL mouse
    # measurement. A broken struct must cost one event, not the hook.
    class Broken:
        @property
        def mouseData(self):
            raise OSError("bad pointer")

    hook, queue = hook_and_queue()
    assert hook._wheel_filter(WM_MOUSEWHEEL, Broken()) is False
    assert queue.events == []


def test_a_full_queue_costs_the_event_not_the_hook():
    queue = EventQueue(max_events=1)
    hook = MouseHook(queue)
    send(hook, [-120, -120, -120])                          # two are dropped by the bounded queue; none raises
    events, counts = queue.drain()
    assert len(events) == 1 and counts["dropped"] == 2


def test_the_real_queue_orders_scroll_events_without_special_handling():
    queue = EventQueue()
    send(MouseHook(queue), [-40, 40, 120])
    events, counts = queue.drain()
    assert [round(e.payload["dy"] * 120) for e in events] == [-40, 40, 120]
    assert [e.seq for e in events] == [0, 1, 2]
    assert counts == {"key_downs": 0, "clicks": 0, "dropped": 0, "injected": 0, "suppressed": 0}   # N6/N9 (O-1)


# ----------------------------------------------------------------------------- the wiring


def test_start_registers_the_filter_and_no_scroll_callback(monkeypatch):
    """Guards against counting every scroll twice, and against the old pynput path returning."""
    import pynput.mouse

    seen = {}

    class Recorder:
        def __init__(self, *args, **kwargs):
            seen["args"], seen["kwargs"] = args, kwargs

        def start(self):
            seen["started"] = True

        def stop(self):
            pass

        def is_alive(self):
            return False

    monkeypatch.setattr(pynput.mouse, "Listener", Recorder)
    hook = MouseHook(RecordingQueue())
    hook.start()
    assert seen["started"] is True
    assert "on_scroll" not in seen["kwargs"], "on_scroll would count wheel messages a second time"
    assert seen["kwargs"]["win32_event_filter"] == hook._wheel_filter
    assert callable(seen["kwargs"]["on_click"]) and callable(seen["kwargs"]["on_move"])
    assert not hasattr(hook, "_on_scroll")


def test_movement_and_clicks_are_enqueued_as_before():
    hook, queue = hook_and_queue()
    hook._on_move(10, 20)
    hook._on_click(1, 2, SimpleNamespace(name="left"), True)
    assert queue.events == [
        (KIND_MOVE, {"x_px": 10, "y_px": 20}),
        (KIND_CLICK, {"x_px": 1, "y_px": 2, "button": "left", "is_down": True}),
    ]


# ----------------------------------------------------------------------------- the maths, end to end
# 3 lines per notch x 20 px = 60 px per notch (pixels_per_notch); the formula in features/epoch.py is unchanged.


def test_three_small_negative_deltas_are_one_notch_not_three():
    # -40 x 3 = -120 = exactly one notch = 60 px over 10 s = 6.0 px/s. rc.2 reported 3 notches (18.0 px/s).
    assert math.isclose(compute_scroll_px_s(events_from_hook([-40] * 3), 10.0, 3), 6.0)
    assert 3 * abs(old_pynput_notches(-40)) * 60.0 / 10.0 == 18.0


def test_three_small_positive_deltas_are_one_notch_not_zero():
    # rc.2 floored +40 to 0 and reported 0.0 px/s for this input.
    assert math.isclose(compute_scroll_px_s(events_from_hook([40] * 3), 10.0, 3), 6.0)
    assert sum(abs(old_pynput_notches(40)) for _ in range(3)) == 0


def test_opposite_directions_of_the_same_size_measure_the_same():
    up = compute_scroll_px_s(events_from_hook([40] * 6), 10.0, 3)
    down = compute_scroll_px_s(events_from_hook([-40] * 6), 10.0, 3)
    assert math.isclose(up, down) and math.isclose(up, 12.0)


@pytest.mark.parametrize("raw,notches", [(120, 1), (-120, 1), (240, 2), (-240, 2), (360, 3)])
def test_whole_notch_input_matches_the_previous_behaviour_exactly(raw, notches):
    # For multiples of 120 the old floor division was exact, so values are identical - with exact equality.
    assert compute_scroll_px_s(events_from_hook([raw]), 10.0, 3) == notches * 60.0 / 10.0


def test_both_axes_add_and_direction_is_ignored():
    # |-240| + |120| vertical + |-360| horizontal = 720 raw = 6 notches = 360 px over 12 s = 30.0.
    events = events_from_hook([-240, 120]) + events_from_hook([-360], msg=WM_MOUSEHWHEEL, t0=10.0)
    assert math.isclose(compute_scroll_px_s(events, 12.0, 3), 30.0)


def test_a_long_run_of_sub_notch_deltas_adds_up_to_the_right_total():
    # 300 x (-40) = -12000 = 100 notches = 6000 px over 60 s = 100.0 px/s (floating-point sums stay within 1e-9).
    assert math.isclose(compute_scroll_px_s(events_from_hook([-40] * 300), 60.0, 3), 100.0, rel_tol=1e-9)


def test_a_mixed_run_matches_the_integer_total_over_120():
    raws = [-40, 17, 120, -3, 59, -240, 1, 33] * 25
    expected = sum(abs(r) for r in raws) / 120 * 60.0 / 60.0
    assert math.isclose(compute_scroll_px_s(events_from_hook(raws), 60.0, 3), expected, rel_tol=1e-9)


def test_no_wheel_events_is_exactly_zero_not_invented():
    assert compute_scroll_px_s([], 30.0, 3) == 0.0


def test_events_that_are_all_zero_deltas_are_zero():
    assert compute_scroll_px_s(events_from_hook([0, 0]), 30.0, 3) == 0.0


def test_no_active_time_is_zero_not_a_division_error():
    assert compute_scroll_px_s(events_from_hook([120]), 0.0, 3) == 0.0


def test_the_largest_possible_single_delta_stays_finite_and_bounded():
    # A signed 16-bit delta cannot exceed 32768/120 = 273.07 notches; the maths stays finite.
    value = compute_scroll_px_s(events_from_hook([-32768]), 1.0, 3)
    assert math.isfinite(value) and math.isclose(value, 32768 / 120 * 60.0)


def test_page_scroll_uses_a_fractional_notch_times_the_screen_height():
    # Raw 60 = half a notch; one screen = 1800 px -> 900 px over 3 s = 300.0 px/s.
    value = compute_scroll_px_s(events_from_hook([60]), 3.0, WHEEL_PAGESCROLL, screen_height_px=1800)
    assert math.isclose(value, 300.0)


# ----------------------------------------------------------------------------- epochs and lifecycle


def build(events, start=0.0, end=60_000.0):
    return build_epoch(
        events=events, hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0}, samples=[],
        epoch_start_ms=start, epoch_end_ms=end, double_click_ms=500, screen_w=2880, screen_h=1800,
    )


@pytest.fixture
def three_lines(monkeypatch):
    # The row builder asks Windows for the wheel setting; pin it so the expected numbers are exact.
    monkeypatch.setattr(epoch_module, "get_wheel_scroll_lines", lambda: 3)


def at_seconds(events, seconds):
    return [RawEvent(e.seq, 1_000.0 * s, e.kind, e.payload) for e, s in zip(events, seconds)]


def test_an_epoch_row_reports_the_fractional_notches(three_lines):
    # 3 x -40 at distinct seconds 1, 2, 3 -> 3 active seconds; 1 notch = 60 px -> 20.0 px/s.
    row = build(at_seconds(events_from_hook([-40] * 3), (1, 2, 3)))
    assert row.active_time_s == 3.0
    assert math.isclose(row.scroll_px_s, 20.0)


def test_an_epoch_with_no_scroll_has_zero_scroll_and_unchanged_active_time(three_lines):
    quiet = build([RawEvent(0, 1_000.0, KIND_MOVE, {"x_px": 1, "y_px": 1})])
    assert quiet.scroll_px_s == 0.0 and quiet.active_time_s == 1.0


def test_a_wheel_message_with_delta_zero_still_counts_toward_active_time_only(three_lines):
    # rc.2 enqueued dx=dy=0 for floored deltas and they made their second "active"; that is kept.
    row = build(at_seconds(events_from_hook([0]), (1,)))
    assert row.active_time_s == 1.0 and row.scroll_px_s == 0.0


def test_events_are_counted_in_the_epoch_that_drained_them_and_never_twice(three_lines):
    queue = EventQueue()
    hook = MouseHook(queue)

    send(hook, [-120, -120])
    first, _ = queue.drain()
    send(hook, [120])
    second, _ = queue.drain()
    third, _ = queue.drain()

    a, b, c = (build(at_seconds(ev, [1] * len(ev))) for ev in (first, second, third))
    assert math.isclose(a.scroll_px_s, 2 * 60.0 / 1.0)      # 2 notches in 1 active second
    assert math.isclose(b.scroll_px_s, 1 * 60.0 / 1.0)      # only the event sent after the drain
    assert c.scroll_px_s == 0.0                             # nothing leaks into the next epoch


def test_events_discarded_before_a_start_do_not_count(three_lines):
    # The collector drains and throws away anything queued before Start/Resume; those events must
    # not appear in the first epoch. Same call the collector makes: drain, ignore the result.
    queue = EventQueue()
    send(MouseHook(queue), [-360])
    queue.drain()
    events, _ = queue.drain()
    assert build(events).scroll_px_s == 0.0


def test_a_partial_final_epoch_counts_only_its_own_events(three_lines):
    # The stop() flush covers a shorter window; scroll there is divided by that window's active time.
    row = build(at_seconds(events_from_hook([-120]), (0.5,)), start=0.0, end=12_000.0)
    assert row.active_time_s == 1.0 and math.isclose(row.scroll_px_s, 60.0)
