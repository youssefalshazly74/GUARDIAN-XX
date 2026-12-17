"""Protected-context pause (Policy v1.1 P15) - project tests (not X1-X9), applied 2026-10-21 (owner decision O-1).

Every test uses a FAKE inspector: nothing
here looks at the real desktop. Expected values are derived from the policy text and the Win32
documentation (ES_PASSWORD = 0x20 on Edit controls; the bit means BS_LEFTTEXT on a Button), not
from running the code.
"""

import ast
import inspect
import threading
import time

import pytest

from agent.src.hooks.event_queue import KIND_KEY, EventQueue
from agent.src.hooks.keyboard import WM_KEYDOWN, WM_KEYUP, KeyboardHook
from agent.src.platform import protected_context as pc
from agent.src.platform.protected_context import (
    ES_PASSWORD,
    REASON_BANKING_APP,
    REASON_CREDENTIAL_PROMPT,
    REASON_INSPECTION_FAILED,
    REASON_PASSWORD_FIELD,
    REASON_PASSWORD_MANAGER,
    ProtectedContextMonitor,
    Snapshot,
    classify,
)


def snap(process="notepad", fg_class="notepad", focus_class="edit", focus_style=0):
    return Snapshot(has_foreground=True, process_name=process, foreground_class=fg_class,
                    focus_class=focus_class, focus_style=focus_style)


# ------------------------------------------------------------------------------- classify()
def test_an_ordinary_editor_is_not_protected():
    assert classify(snap()) is None


@pytest.mark.parametrize("process", ["keepass", "keepassxc", "1password", "bitwarden"])
def test_a_password_manager_is_protected(process):
    assert classify(snap(process=process)) == REASON_PASSWORD_MANAGER


def test_the_windows_credential_prompt_is_protected_by_window_class():
    s = snap(process="explorer", fg_class="credential dialog xaml host")
    assert classify(s) == REASON_CREDENTIAL_PROMPT


def test_the_credential_ui_broker_is_protected_by_process():
    assert classify(snap(process="credentialuibroker", fg_class="something")) == REASON_CREDENTIAL_PROMPT


def test_a_win32_password_edit_is_protected():
    assert classify(snap(focus_class="edit", focus_style=0x50010000 | ES_PASSWORD)) == REASON_PASSWORD_FIELD


def test_a_winforms_password_textbox_is_protected():
    s = snap(focus_class="windowsforms10.edit.app.0.141b42a_r6_ad1", focus_style=ES_PASSWORD)
    assert classify(s) == REASON_PASSWORD_FIELD


def test_the_same_edit_without_es_password_is_not_protected():
    assert classify(snap(focus_class="edit", focus_style=0x50010000)) is None


def test_the_style_bit_is_ignored_on_a_class_where_it_means_something_else():
    # 0x20 on a Button is BS_LEFTTEXT, not a password marker.
    assert classify(snap(focus_class="button", focus_style=ES_PASSWORD)) is None


def test_no_foreground_window_is_not_a_pause():
    assert classify(Snapshot(has_foreground=False)) is None


def test_banking_is_empty_by_default_and_honours_an_approved_list():
    s = snap(process="examplebankapp")
    assert classify(s) is None
    assert classify(s, banking_processes=frozenset({"examplebankapp"})) == REASON_BANKING_APP


# ------------------------------------------------------------------------------- monitor
class FakeInspector:
    def __init__(self, snapshot):
        self.snapshot_value = snapshot
        self.raise_next = False

    def snapshot(self):
        if self.raise_next:
            raise OSError("simulated ctypes failure")
        return self.snapshot_value


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make_monitor(initial):
    calls = []
    clock = FakeClock()
    inspector = FakeInspector(initial)
    monitor = ProtectedContextMonitor(inspector, calls.append, clock_ms=clock, poll_interval_s=60)
    return monitor, inspector, clock, calls


def test_the_monitor_pauses_and_resumes_the_queue_on_transitions_only():
    monitor, inspector, clock, calls = make_monitor(snap())
    assert monitor.evaluate() is None and calls == []
    inspector.snapshot_value = snap(process="keepass")
    assert monitor.evaluate() == REASON_PASSWORD_MANAGER
    monitor.evaluate()                      # still protected: no second call
    inspector.snapshot_value = snap()
    monitor.evaluate()
    assert calls == [True, False]


def test_an_inspection_failure_fails_closed():
    monitor, inspector, clock, calls = make_monitor(snap())
    inspector.raise_next = True
    assert monitor.evaluate() == REASON_INSPECTION_FAILED
    assert monitor.is_paused() and calls == [True]


def test_paused_milliseconds_are_clipped_to_the_epoch():
    monitor, inspector, clock, calls = make_monitor(snap())
    clock.t = 10_000.0
    inspector.snapshot_value = snap(process="keepass")
    monitor.evaluate()                      # pause from 10 000
    clock.t = 14_000.0
    inspector.snapshot_value = snap()
    monitor.evaluate()                      # resume at 14 000
    # Hand-derived: overlap of [10 000, 14 000] with each window.
    assert monitor.paused_ms_between(0.0, 60_000.0) == 4000.0
    assert monitor.paused_ms_between(12_000.0, 60_000.0) == 2000.0
    assert monitor.paused_ms_between(14_000.0, 20_000.0) == 0.0


def test_an_open_pause_counts_up_to_now():
    monitor, inspector, clock, calls = make_monitor(snap())
    clock.t = 50_000.0
    inspector.snapshot_value = snap(process="keepass")
    monitor.evaluate()
    clock.t = 59_000.0
    assert monitor.paused_ms_between(0.0, 60_000.0) == 9000.0


def test_prune_forgets_only_intervals_that_ended_before_the_cut():
    monitor, inspector, clock, calls = make_monitor(snap())
    for start, end in ((1000.0, 2000.0), (5000.0, 7000.0)):
        clock.t = start
        inspector.snapshot_value = snap(process="keepass")
        monitor.evaluate()
        clock.t = end
        inspector.snapshot_value = snap()
        monitor.evaluate()
    monitor.prune(3000.0)
    assert monitor.paused_ms_between(0.0, 10_000.0) == 2000.0


def test_start_evaluates_before_returning_so_the_hooks_install_into_the_right_state():
    monitor, inspector, clock, calls = make_monitor(snap(process="keepass"))
    monitor.start()
    try:
        assert calls == [True]
    finally:
        monitor.stop()
    assert calls == [True, False]           # stop lifts the pause


def test_the_poll_thread_picks_up_a_change():
    calls = []
    inspector = FakeInspector(snap())
    monitor = ProtectedContextMonitor(inspector, calls.append, poll_interval_s=0.01)
    monitor.start()
    try:
        inspector.snapshot_value = snap(focus_class="edit", focus_style=ES_PASSWORD)
        deadline = time.monotonic() + 2.0
        while not monitor.is_paused() and time.monotonic() < deadline:
            time.sleep(0.005)
        assert monitor.is_paused()
    finally:
        monitor.stop()


def test_a_stale_snapshot_cannot_lift_a_newer_pause():
    # The poll thread looks while focus is still in an ordinary field and is slow to finish; focus
    # then moves into a password field and the WinEvent thread evaluates. Without serialisation
    # the poll's stale "not protected" would be applied last and lift the pause.
    entered, release = threading.Event(), threading.Event()

    class SlowFirstInspector:
        def __init__(self):
            self.current = snap()
            self.calls = 0

        def snapshot(self):
            self.calls += 1
            taken = self.current
            if self.calls == 1:
                entered.set()
                release.wait(2.0)
            return taken

    calls = []
    inspector = SlowFirstInspector()
    monitor = ProtectedContextMonitor(inspector, calls.append, poll_interval_s=60)
    poll = threading.Thread(target=monitor.evaluate)
    poll.start()
    assert entered.wait(2.0)
    inspector.current = snap(focus_class="edit", focus_style=ES_PASSWORD)   # focus moves
    event = threading.Thread(target=monitor.evaluate)
    event.start()
    event.join(0.3)          # unserialised, the event thread finishes here; serialised, it waits
    release.set()
    poll.join(2.0)
    event.join(2.0)
    assert monitor.is_paused() and calls == [True]


# ------------------------------------------------------------------------------- privacy of the module itself
# Any identifier or string in the CODE (the docstring, which names them to say they are not used,
# is excluded) containing one of these reads text out of a window.
FORBIDDEN_TEXT_APIS = ("GetWindowText", "WM_GETTEXT", "InternalGetWindowText", "CurrentName",
                       "ValuePattern", "LegacyIAccessible")
# Exact names of anything that could write what the module saw somewhere.
FORBIDDEN_OUTPUT = {"print", "logging", "log", "notify", "notify_log", "show_error", "open",
                    "write", "write_text"}


def _code_identifiers_and_strings():
    tree = ast.parse(inspect.getsource(pc))
    docstring_node = tree.body[0] if isinstance(tree.body[0], ast.Expr) else None
    found = []
    for node in ast.walk(tree):
        if node is docstring_node or (docstring_node is not None and node is docstring_node.value):
            continue
        if isinstance(node, ast.Name):
            found.append(node.id)
        elif isinstance(node, ast.Attribute):
            found.append(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found.extend(a.name for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                found.append(node.module)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append(node.value)
    return found


def test_the_module_never_reads_window_text_and_never_logs():
    items = _code_identifiers_and_strings()
    for item in items:
        for word in FORBIDDEN_TEXT_APIS:
            assert word.lower() not in item.lower(), (item, word)
    assert not FORBIDDEN_OUTPUT & set(items), FORBIDDEN_OUTPUT & set(items)


def test_nothing_the_monitor_exposes_names_an_application():
    monitor, inspector, clock, calls = make_monitor(snap(process="keepass", fg_class="kpwindow"))
    monitor.evaluate()
    exposed = [monitor.is_paused(), monitor.last_reason(), monitor.paused_ms_between(0, 1e9), calls]
    assert "keepass" not in repr(exposed) and "kpwindow" not in repr(exposed)


# ------------------------------------------------------------------------------- with the queue and hook
class Data:
    def __init__(self, vk, flags=0):
        self.vkCode = vk
        self.flags = flags
        self.scanCode = 0


def test_keys_typed_in_a_password_field_reach_the_queue_as_nothing():
    queue = EventQueue()
    hook = KeyboardHook(queue, key_state=lambda vk: False)
    monitor, inspector, clock, calls = make_monitor(snap())
    monitor._set_paused = queue.set_paused

    hook._key_filter(WM_KEYDOWN, Data(0x09))            # Tab pressed in the user-name field
    inspector.snapshot_value = snap(focus_class="edit", focus_style=ES_PASSWORD)
    monitor.evaluate()                                  # focus is now in the password field
    hook._key_filter(WM_KEYUP, Data(0x09))              # Tab released: its own press, so enqueued
    for vk in (0x50, 0x41, 0x53, 0x53):                 # four keys typed in the password field
        hook._key_filter(WM_KEYDOWN, Data(vk))
        hook._key_filter(WM_KEYUP, Data(vk))
    hook._key_filter(WM_KEYDOWN, Data(0x0D))            # Enter pressed in the field ...
    inspector.snapshot_value = snap()
    monitor.evaluate()                                  # ... the dialog closes ...
    hook._key_filter(WM_KEYUP, Data(0x0D))              # ... and its key-up is still swallowed

    events, counts = queue.drain()
    assert [(e.payload["key"], e.payload["is_down"]) for e in events] == [("tab", True), ("tab", False)]
    assert [e.seq for e in events] == [0, 1]            # no sequence number consumed by the pause
    assert counts["suppressed"] == 10                   # 8 password-key events + Enter down + up
    assert counts["key_downs"] == 1


def test_mouse_events_are_suppressed_by_the_queue_while_paused():
    queue = EventQueue()
    queue.set_paused(True)
    assert queue.stamp_and_enqueue("move", {"x_px": 1, "y_px": 2}) is False
    queue.set_paused(False)
    assert queue.stamp_and_enqueue("move", {"x_px": 1, "y_px": 2}) is True
    events, counts = queue.drain()
    assert [e.seq for e in events] == [0] and counts["suppressed"] == 1
