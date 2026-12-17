"""Project tests: keyboard capture in protected contexts - the final checks of finding N6 (mandate 2026-10-22, section 4).

What these tests ARE:
  1. the PRODUCTION Win32Inspector reading REAL Win32 controls (an off-screen EDIT with ES_PASSWORD, a plain EDIT, a
     BUTTON that has the same style bit) created in this process - no hook, no foreground change, no input, nothing typed;
  2. the pause as a participant's minute: a real CollectorSession, the real protected-context monitor (a scripted focus
     instead of a real desktop), the real keyboard hook function, the real queue, the real epoch maths and a real sealed
     buffer, read back through the read-only reader the manual procedure uses;
  3. the documented limits, pinned so a change to them is a decision and not an accident.

What they are NOT: proof that the real low-level hook, the real foreground window and a real password field behave this
way on a real desktop. The foreground window here is substituted (the one thing replaced in part 1), the focus in part 2 is
scripted, and no OS hook is installed (the suite's no-hook plugin). The real thing is the manual procedure in
KEYBOARD_PROTECTED_FIELD_TEST.md on a dedicated Windows account (policy P17) - until it is run, N6 is OPEN.
"""

import hashlib
import re
import sys

import pytest

import agent.src.collector as collector_module
import agent.src.hooks.event_queue as event_queue_module
from agent.src import logsafe
from agent.src.buffer.sealed_store import SealedEpochStore
from agent.src.collector import CollectorSession
from agent.src.hooks.event_queue import EventQueue
from agent.src.hooks.keyboard import VK_PACKET, WM_KEYDOWN, WM_KEYUP, KeyboardHook
from agent.src.platform import protected_context as pc
from agent.src.ui import notify
from agent.tests.test_n9_integrity_facts import _Clock

win32_only = pytest.mark.skipif(sys.platform != "win32", reason="real Win32 controls")

PASSWORD = pc.Snapshot(has_foreground=True, process_name="synthetic", foreground_class="synthetic form",
                       focus_class="windowsforms10.edit.app.0.1", focus_style=pc.ES_PASSWORD)
PLAIN = pc.Snapshot(has_foreground=True, process_name="synthetic", foreground_class="synthetic form",
                    focus_class="windowsforms10.edit.app.0.1", focus_style=0)


_FOCUS_PROBE_CODE = """
import ctypes
from ctypes import wintypes
u = ctypes.WinDLL("user32")
u.CreateWindowExW.restype = ctypes.c_void_p
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
u.SetFocus.argtypes = [ctypes.c_void_p]
top = u.CreateWindowExW(0x08000080, "STATIC", "", 0x90000000, -32000, -32000, 10, 10, None, None, None, None)
child = u.CreateWindowExW(0, "EDIT", "", 0x50000020, 0, 0, 10, 10, top, None, None, None)
u.SetFocus(child)
"""
_focus_probe_result = []          # [True/False] once measured: the answer is a property of the Windows session


def _password_focus_returns(timeout_s=15):
    """True when SetFocus on an off-screen ES_PASSWORD edit control returns in this Windows session.

    Measured in a CHILD process with a timeout, because when the session's text-input services are wedged (seen 2026-10-23:
    ctfmon.exe and TextInputHost.exe busy; reproduced with a bare ctypes script, no GuardianX code involved) the call spins
    at full CPU and never returns, and a suite that hangs is worse than one that skips with a stated reason. A skip is
    reported by pytest (-rs) and must be named in the evidence; it is never a pass.
    """
    if not _focus_probe_result:
        import subprocess

        try:
            done = subprocess.run([sys.executable, "-B", "-c", _FOCUS_PROBE_CODE], timeout=timeout_s, capture_output=True)
            _focus_probe_result.append(done.returncode == 0)
        except subprocess.TimeoutExpired:
            _focus_probe_result.append(False)
    return _focus_probe_result[0]


def _reader():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "tools" / "read_sealed_epochs.py"
    spec = importlib.util.spec_from_file_location("read_sealed_epochs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# =========================================================================== 1. real Win32 controls, production code
@pytest.fixture
def controls():
    """Makes off-screen windows with real child controls and gives each input focus inside this thread only. The
    system foreground window is never touched (asserted); the windows are destroyed afterwards."""
    import ctypes
    from ctypes import wintypes

    if sys.platform != "win32":
        pytest.skip("real Win32 controls")
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.CreateWindowExW.restype = ctypes.c_void_p
    u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_void_p, ctypes.c_void_p]
    u.SetFocus.argtypes = [ctypes.c_void_p]
    u.SetFocus.restype = ctypes.c_void_p
    u.GetFocus.restype = ctypes.c_void_p
    u.DestroyWindow.argtypes = [ctypes.c_void_p]
    u.GetForegroundWindow.restype = ctypes.c_void_p
    WS_POPUP, WS_CHILD, WS_VISIBLE = 0x80000000, 0x40000000, 0x10000000
    WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = 0x08000000, 0x00000080
    foreground_before = u.GetForegroundWindow()
    made = []

    def make(window_class, style):
        top = u.CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, "STATIC", "", WS_POPUP | WS_VISIBLE,
                                -32000, -32000, 10, 10, None, None, None, None)
        child = u.CreateWindowExW(0, window_class, "", WS_CHILD | WS_VISIBLE | style, 0, 0, 10, 10, top, None, None,
                                  None)
        made.append(top)
        if style & pc.ES_PASSWORD and not _password_focus_returns():
            pytest.skip("this Windows session's text-input service does not return from SetFocus on a password control "
                        "(an environment fault, reproduced without GuardianX code): the real-control check was SKIPPED, "
                        "not passed")
        u.SetFocus(child)
        if not top or not child or u.GetFocus() != child:
            pytest.skip("this session could not give an off-screen window input focus")
        inspector = pc.Win32Inspector(process_name_of=lambda pid: "synthetic")
        inspector._GetForegroundWindow = lambda: top          # the one substitution: which window counts as foreground
        return inspector

    yield make
    for top in made:
        u.DestroyWindow(top)
    assert u.GetForegroundWindow() == foreground_before


@win32_only
def test_a_real_win32_password_edit_is_found_by_the_production_inspector(controls):
    snap = controls("EDIT", pc.ES_PASSWORD).snapshot()
    assert snap.focus_class == "edit" and snap.focus_style & pc.ES_PASSWORD
    assert pc.classify(snap) == pc.REASON_PASSWORD_FIELD


@win32_only
def test_a_real_plain_edit_is_not_protected(controls):
    snap = controls("EDIT", 0).snapshot()
    assert snap.focus_class == "edit" and not snap.focus_style & pc.ES_PASSWORD
    assert pc.classify(snap) is None


@win32_only
def test_the_password_bit_on_a_real_button_is_not_a_password_field(controls):
    # 0x20 is ES_PASSWORD on an edit control and BS_LEFTTEXT on a button; the style is read only for edit-family classes.
    snap = controls("BUTTON", 0x3 | 0x20).snapshot()
    assert snap.focus_class == "button" and snap.focus_style is None
    assert pc.classify(snap) is None


@win32_only
def test_KNOWN_LIMITATION_a_failed_focus_lookup_is_not_a_pause_even_with_a_real_password_field_focused(controls):
    """Documented and deliberate to pin: an exception in the inspector fails CLOSED (paused), but a Win32 call that
    merely RETURNS failure (GetGUIThreadInfo FALSE, GetClassName 0) leaves the focus unknown, and unknown is not
    protected. Changing this is a keyboard-capture behaviour change that needs the owner's decision."""
    inspector = controls("EDIT", pc.ES_PASSWORD)
    inspector._GetGUIThreadInfo = lambda *args: 0
    snap = inspector.snapshot()
    assert snap.has_foreground and snap.focus_class is None
    assert pc.classify(snap) is None
    inspector2 = controls("EDIT", pc.ES_PASSWORD)
    inspector2._GetClassNameW = lambda *args: 0
    assert pc.classify(inspector2.snapshot()) is None


@win32_only
def test_a_real_inspector_that_raises_pauses_the_queue(controls):
    inspector = controls("EDIT", pc.ES_PASSWORD)

    def boom(*args):
        raise OSError("simulated ctypes failure")

    inspector._GetGUIThreadInfo = boom
    queue = EventQueue()
    monitor = pc.ProtectedContextMonitor(inspector, queue.set_paused)
    assert monitor.evaluate() == pc.REASON_INSPECTION_FAILED
    assert queue.is_paused()


# =========================================================================== 2. a participant's minute, end to end
class Focus:
    def __init__(self, snapshot=PLAIN):
        self.current = snapshot

    def snapshot(self):
        return self.current


class Data:
    def __init__(self, vk):
        self.vkCode, self.flags = vk, 0

    @property
    def scanCode(self):
        raise AssertionError("the hook read scanCode (for VK_PACKET it is the typed character)")


@pytest.fixture
def scripted(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(collector_module, "time", clock)
    monkeypatch.setattr(event_queue_module, "time", clock)
    monkeypatch.setattr(collector_module, "sample_foreground", lambda own_pids: {"app_category": "browser",
                                                                                  "ram_pct": 1.0})
    monkeypatch.setattr(collector_module, "get_own_pids", lambda: frozenset())
    return clock


@pytest.fixture
def sealed(tmp_path):
    folder = tmp_path / "profile" / ".guardianx"
    store = SealedEpochStore(folder / "epochs.sqlite")
    yield folder, store
    store.close()


def _session(store, focus, clock, session_id="S-N6"):
    def factory(set_paused):
        return pc.ProtectedContextMonitor(focus, set_paused, clock_ms=lambda: clock.mono_s * 1000.0,
                                          poll_interval_s=3600)

    session = CollectorSession(store=store, session_id=session_id, epoch_length_s=60, sample_interval_s=3600,
                               double_click_ms=500, screen_w=1920, screen_h=1080, protected_context_factory=factory)
    session._keyboard._key_state = lambda vk: False         # never read the developer's real Ctrl/Alt state
    return session


def _type(session, clock, count, first_vk=0x41):
    for i in range(count):
        vk = first_vk + (i % 26)
        clock.advance(0.2)
        session._keyboard._key_filter(WM_KEYDOWN, Data(vk))
        clock.advance(0.1)
        session._keyboard._key_filter(WM_KEYUP, Data(vk))


def _minute(store, focus, clock, script, session_id="S-N6"):
    """One session of one flushed epoch. script(session) types and moves the focus; then 10 quiet seconds."""
    session = _session(store, focus, clock, session_id)
    try:
        session.start()
        script(session)
        clock.advance(10.0)
        session._flush_epoch(False)
        session.stop()
    finally:
        session.quiesce()


def test_a_minute_typed_in_a_password_field_is_empty_of_typing_and_visible_as_pause(sealed, scripted):
    """The pass criterion of the manual procedure, in automated form. A: 20 keys in a plain box. B: the same 20 keys
    in a password box. C: 3 keys in a plain box, then the focus enters a password box and 17 more are typed, the 'reference'
    having the same 3 keys and the same quiet time."""
    folder, store = sealed
    focus = Focus(PLAIN)
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 20))                       # A
    focus.current = PASSWORD
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 20))                       # B
    focus.current = PLAIN

    def three_then_password(session):                                                        # C
        _type(session, scripted, 3)
        focus.current = PASSWORD
        session._monitor.evaluate()
        _type(session, scripted, 17)

    _minute(store, focus, scripted, three_then_password)
    focus.current = PLAIN
    _minute(store, focus, scripted, lambda s: (_type(s, scripted, 3), scripted.advance(0.3 * 17)))   # C reference

    rows = _reader().read_epochs(folder)
    a, b, c, ref = rows
    assert a["typing_wpm"] > 0 and a["protected_pause_ms"] == 0 and a["training_eligible"] == 1
    assert b["typing_wpm"] == 0.0                                                            # nothing counted from the field
    assert b["protected_pause_ms"] == pytest.approx((20 * 0.3 + 10.0) * 1000.0, abs=1.0)      # paused for the whole minute
    assert b["training_eligible"] == 0 and b["sensor_integrity_flag"] == 0                   # a pause is not loss
    assert c["typing_wpm"] == ref["typing_wpm"] > 0                                          # only the first 3 keys counted
    assert c["protected_pause_ms"] > 0 and c["training_eligible"] == 0 and ref["training_eligible"] == 1


def test_the_mouse_clicks_that_enter_and_leave_a_password_box_do_not_flag_the_epoch(sealed, scripted):
    """The manual procedure moves focus with the MOUSE, so its pass rule includes sensor_integrity_flag = 0. The keyboard hook
    keeps a press that began before the pause whole; the mouse path does not (the queue suppresses any click event that
    arrives while paused). This runs the exact sequence: click-in (down before the pause, up inside it), 20 keys, click-out
    (down inside the pause, up after it) - and shows that nothing is flagged and only the one click that began outside
    the pause is counted."""
    folder, store = sealed
    focus = Focus(PLAIN)

    def clicks_and_keys(session):
        queue = session._queue

        def click(is_down):
            scripted.advance(0.05)
            queue.stamp_and_enqueue("click", {"x_px": 10, "y_px": 10, "button": "left", "is_down": is_down})

        click(True)                                   # mouse down on the password box - focus has not been looked at yet
        focus.current = PASSWORD
        session._monitor.evaluate()                   # the poll now sees the password box
        click(False)                                  # mouse up arrives inside the pause (suppressed)
        _type(session, scripted, 20)                  # suppressed
        click(True)                                   # mouse down to leave, still paused (suppressed)
        focus.current = PLAIN
        session._monitor.evaluate()                   # focus has left
        click(False)                                  # mouse up after the pause ended (enqueued: a lone up)

    _minute(store, focus, scripted, clicks_and_keys)
    flag, reasons, singles, wpm, pause = store._mem.execute(
        "SELECT sensor_integrity_flag, integrity_reasons, click_rate_single, typing_wpm, protected_pause_ms "
        "FROM epochs ORDER BY rowid").fetchone()
    assert flag == 0 and reasons == "[]", (flag, reasons)
    assert singles == 1.0 and wpm == 0.0 and pause > 0


def test_the_reader_can_show_only_the_last_session(sealed, scripted, capsys):
    folder, store = sealed
    focus = Focus(PLAIN)
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 20), session_id="S-FIRST")
    focus.current = PASSWORD
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 20), session_id="S-LAST")
    store.close()
    reader = _reader()
    assert len(reader.read_epochs(folder)) == 2                                   # the whole buffer
    last = reader.read_epochs(folder, last_session=True)
    assert len(last) == 1 and last[0]["typing_wpm"] == 0.0 and last[0]["protected_pause_ms"] > 0
    assert reader.main(["--data-dir", str(folder), "--last-session"]) == 0
    out = capsys.readouterr().out
    assert "epochs: 1" in out and "S-FIRST" not in out and "S-LAST" not in out    # no session id is ever printed


def test_the_last_session_filter_of_an_empty_or_new_session_shows_nothing_rather_than_an_older_one(sealed):
    folder, store = sealed
    store.close()
    assert _reader().read_epochs(folder, last_session=True) == []


def test_KNOWN_LIMITATION_keys_before_the_next_evaluation_are_collected_as_class_labels_only(sealed, scripted):
    """The monitor polls (250 ms by default; the event driver is not wired). Keys pressed after the focus entered a
    password field and before the next evaluation are enqueued - as 'letter#<id>' labels and timing, never characters."""
    folder, store = sealed
    focus = Focus(PLAIN)
    session = _session(store, focus, scripted)
    try:
        session.start()
        focus.current = PASSWORD                                  # the focus moved; the poll has not looked yet
        _type(session, scripted, 2)
        session._monitor.evaluate()                               # the poll catches up
        _type(session, scripted, 5)
        events, counts = session._queue.drain()
    finally:
        session.quiesce()
    labels = [e.payload["key"] for e in events]
    assert len(labels) == 4 and all(re.fullmatch(r"letter#\d+", x) for x in labels)    # 2 presses, down + up
    assert counts["key_downs"] == 2 and counts["suppressed"] == 10


def test_a_unicode_packet_typed_in_a_protected_field_is_suppressed_without_reading_its_character():
    queue = EventQueue()
    hook = KeyboardHook(queue, key_state=lambda vk: False)
    queue.set_paused(True)
    hook._key_filter(WM_KEYDOWN, Data(VK_PACKET))
    hook._key_filter(WM_KEYUP, Data(VK_PACKET))
    events, counts = queue.drain()
    assert events == [] and counts["suppressed"] == 2


def test_an_error_inside_the_hook_is_swallowed_logs_nothing_and_leaks_no_key(monkeypatch):
    queue = EventQueue()
    hook = KeyboardHook(queue, key_state=lambda vk: False)
    logged = []
    monkeypatch.setattr(notify, "log", lambda message: logged.append(message))

    def boom(vk, is_down, injected):
        raise RuntimeError("letter#41 synthetic canary")

    monkeypatch.setattr(hook, "_on_key", boom)
    assert hook._key_filter(WM_KEYDOWN, Data(0x41)) is False       # the message is still passed on, nothing is raised
    assert logged == [] and queue.drain()[0] == []


def test_no_key_label_reaches_the_log_or_the_support_text(sealed, scripted):
    folder, store = sealed
    focus = Focus(PLAIN)
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 12))
    focus.current = PASSWORD
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 12))
    label = re.compile(r"\b(letter|digit|symbol|packet|other)#\d+")
    log = notify.LOG_PATH.read_text(encoding="utf-8") if notify.LOG_PATH.exists() else ""
    support = logsafe.support_text(notify.LOG_PATH, "test", facts={})
    assert not label.search(log) and not label.search(support)


# =========================================================================== 3. the reader the manual procedure uses
def test_the_reader_is_read_only_and_prints_only_numbers(sealed, scripted, tmp_path, capsys):
    folder, store = sealed
    focus = Focus(PASSWORD)
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 5))
    store.close()
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}
    reader = _reader()
    assert reader.main(["--data-dir", str(folder)]) == 0
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}
    assert before == after                                         # not one byte written, nothing created
    out = capsys.readouterr().out
    assert "protected_pause_ms" in out and "epochs: 1" in out
    assert "S-N6" not in out and "browser" not in out              # no session id, no application category


def test_the_reader_all_mode_shows_every_column_but_no_ids_and_writes_nothing(sealed, scripted, capsys):
    from agent.src.buffer import sealed_store

    folder, store = sealed
    _minute(store, Focus(PLAIN), scripted, lambda s: _type(s, scripted, 20), session_id="S-ALLMODE")
    store.close()
    conn = sealed_store._deserialize(sealed_store.unseal_bytes((folder / "epochs.gxdb").read_bytes(), folder)[0])
    batch_id, category = conn.execute("SELECT batch_id, app_category FROM epochs").fetchone()
    conn.close()
    capsys.readouterr()                                                          # drop the collector's own log lines
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}
    assert _reader().main(["--data-dir", str(folder), "--all"]) == 0
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}
    assert before == after                                                       # still read-only
    out = capsys.readouterr().out
    for column in ("typing_wpm", "scroll_px_s", "app_category", "heatmap_grid", "epoch_start_wall_ms",
                   "sensor_integrity_flag", "protected_pause_ms", "training_eligible"):
        assert column in out, column
    assert category in out and "epochs: 1" in out                               # the category is shown in this mode
    assert "batch_id" not in out and "session_id" not in out
    assert batch_id not in out and "S-ALLMODE" not in out                        # no identifier is ever printed


def test_the_reader_csv_mode_is_complete_and_parses(sealed, scripted, capsys):
    import csv
    import io

    folder, store = sealed
    focus = Focus(PLAIN)
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 20), session_id="S-ONE")
    _minute(store, focus, scripted, lambda s: _type(s, scripted, 20), session_id="S-TWO")
    store.close()
    capsys.readouterr()                                                          # drop the collector's own log lines
    reader = _reader()
    assert reader.main(["--data-dir", str(folder), "--csv"]) == 0
    table = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    header, body = table[0], table[1:]
    assert len(body) == 2 and all(len(row) == len(header) for row in body)
    assert "session_id" not in header and "batch_id" not in header and "training_eligible" in header
    wpm = reader.read_epochs(folder)[0]["typing_wpm"]
    assert float(body[0][header.index("typing_wpm")]) == wpm
    long_cell = "x" * 50                                                         # a table shortens a long cell, CSV keeps it
    assert long_cell not in reader.format_all(["c"], [(long_cell,)]) and long_cell in reader.format_all(["c"], [(long_cell,)], as_csv=True)
    assert reader.main(["--data-dir", str(folder), "--csv", "--last-session"]) == 0
    assert len(list(csv.reader(io.StringIO(capsys.readouterr().out)))) == 2      # header + the last session's one row


def test_the_reader_refuses_a_missing_buffer_without_creating_one(tmp_path, capsys):
    reader = _reader()
    assert reader.main(["--data-dir", str(tmp_path / "nothing")]) == 2
    assert not (tmp_path / "nothing").exists()
