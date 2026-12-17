"""Protected-context pause (Policy v1.1 P15, finding N6 second half).

APPLIED 2026-10-21 under owner decision O-1 (scope of the N6/N9 proposal in
.claude/security/evidence/session_20261021/n6_n9_proposal/). The lists and rules below await the Security & GRC Lead's
rulings Q4-Q6; nothing here is approved by them. WinEventDriver is present but NOT wired and has never been executed
(it would observe the real desktop, P17); the collector uses the monitor's 250 ms poll.

P15: "Collection SHALL pause automatically in password fields, password managers, banking
applications, private browsing windows and operating-system credential prompts."

WHAT THIS MODULE DOES
---------------------
* classify(snapshot) - a pure function - decides whether the foreground context is protected and
  returns a short REASON CODE (never an application name) or None.
* Win32Inspector takes a snapshot of the foreground context with a handful of cheap Win32 calls:
  the foreground window's class name, the foreground process's executable name, and the class and
  style of the control that has keyboard focus in the foreground thread.
* ProtectedContextMonitor applies the decision to the shared EventQueue (set_paused) and keeps the
  pause intervals (monotonic ms) so the collector can report, per epoch, how long collection was
  paused. It never stores or reports which application or window caused a pause.
* WinEventDriver re-evaluates immediately on foreground and focus changes (SetWinEventHook,
  out-of-context), so a pause starts within milliseconds of focus entering a password field rather
  than at the next poll. The monitor's own poll (default 250 ms) is the safety net.

WHAT IT NEVER DOES
------------------
* It never reads a window title, a document name, a URL or any text from any window
  (no GetWindowText, no WM_GETTEXT, no UI Automation Name/Value). test_protected_context.py checks
  the source for those calls.
* It never logs or stores the process name, the class names or the reason. The only values that
  leave the monitor are a bool (paused) and per-epoch paused milliseconds.

DETECTION COVERAGE, STATED HONESTLY
-----------------------------------
* Password managers, banking applications, OS credential prompts: by executable name and by
  window class. The lists below are a STARTING POINT for the Security & GRC Lead to approve and
  extend; BANKING_PROCESSES is empty because no reliable generic list exists and web banking runs
  inside a browser, where an executable name says nothing.
* Password fields: Win32 Edit-family controls with the ES_PASSWORD style (classic Win32,
  WinForms UseSystemPasswordChar, Delphi TEdit with PasswordChar). Browser (Chromium, Firefox,
  Edge) and UWP/WinUI password fields are NOT Win32 edit controls and are NOT detected here. UI
  Automation's IsPassword would detect them, but querying UIA from another process switches
  Chromium's accessibility mode on, with a CPU and memory cost inside the browser that has not
  been measured (and which ram_pct would then partly measure). That is an open decision, not an
  oversight.
* Private browsing windows: NOT detected. Every title-free signal tested on paper (window class,
  process, command line) is identical for private and normal windows; the reliable signal is the
  window title, which this module will not read without a ruling (n6_n9_proposal/PROPOSAL.md section 6, Q4).
* The secure desktop (UAC consent, Ctrl+Alt+Del, the lock screen's sign-in) is never heard by
  the low-level hooks at all (threat guide M6), so it needs no pause; the processes are listed
  anyway for the cases where they run on the normal desktop.

COST
----
One snapshot is ~6 user32 calls (each a few microseconds) plus, only when the foreground process
changes, one psutil name lookup (~0.1 ms). At 4 polls per second plus a few focus events per
second this is well under 0.1 % of one core; it adds no per-keystroke work at all - the hooks read
one bool. No new dependency.
"""

import ctypes
import threading
import time
from dataclasses import dataclass

# ---------------------------------------------------------------------------- decision tables
# Lower-case executable names without ".exe" - the form hooks/app_focus.get_process_name returns.
# STARTING POINT, to be approved by the Security & GRC Lead (n6_n9_proposal/PROPOSAL.md Q5).
PASSWORD_MANAGER_PROCESSES = frozenset({
    "keepass", "keepassxc", "1password", "bitwarden", "dashlane", "nordpass", "roboform",
    "enpass", "keeper", "keeperpasswordmanager", "lastpass", "protonpass", "proton pass",
    "pwsafe", "stpass",
})
CREDENTIAL_PROMPT_PROCESSES = frozenset({
    "credentialuibroker",   # Windows Security credential / Windows Hello prompt
    "consent",              # UAC (normally on the secure desktop)
    "logonui",              # sign-in UI
    "lockapp",              # lock screen
    "credwiz",              # stored-credentials backup/restore wizard
})
CREDENTIAL_PROMPT_WINDOW_CLASSES = frozenset({
    "credential dialog xaml host",      # CredUIPromptForWindowsCredentials host window
})
# Empty on purpose: see the module docstring. Filled only from a list the study approves.
BANKING_PROCESSES = frozenset()

# Edit-family window classes whose ES_PASSWORD style bit means "password field". The bit is
# class-specific (0x20 is BS_LEFTTEXT on a button), so the style is only read for these classes.
PASSWORD_EDIT_CLASS_PREFIXES = (
    "edit", "richedit20w", "richedit20a", "richedit50w", "windowsforms10.edit", "tedit",
    "tmaskedit",
)
ES_PASSWORD = 0x0020
GWL_STYLE = -16

REASON_CREDENTIAL_PROMPT = "credential_prompt"
REASON_PASSWORD_MANAGER = "password_manager"
REASON_BANKING_APP = "banking_app"
REASON_PASSWORD_FIELD = "password_field"
REASON_INSPECTION_FAILED = "inspection_failed"
REASONS = (REASON_CREDENTIAL_PROMPT, REASON_PASSWORD_MANAGER, REASON_BANKING_APP,
           REASON_PASSWORD_FIELD, REASON_INSPECTION_FAILED)


# What one look at the foreground context found. Class names are lower-cased. Every field may be
# None when the corresponding call failed or there is no foreground window.
@dataclass(frozen=True)
class Snapshot:
    has_foreground: bool
    process_name: str = None
    foreground_class: str = None
    focus_class: str = None
    focus_style: int = None


# Decides whether a context is protected. Takes a Snapshot and, optionally, the banking list;
# returns a REASON_* code or None.
#
# No foreground window (secure-desktop switch, a window losing activation) is NOT a pause: the
# hooks hear nothing from the secure desktop anyway, and treating the brief NULL that Windows
# reports during ordinary activation changes as protected would mark ordinary epochs as paused.
def classify(snapshot, banking_processes=BANKING_PROCESSES):
    if not snapshot.has_foreground:
        return None
    process = snapshot.process_name or ""
    if (snapshot.foreground_class or "") in CREDENTIAL_PROMPT_WINDOW_CLASSES:
        return REASON_CREDENTIAL_PROMPT
    if process in CREDENTIAL_PROMPT_PROCESSES:
        return REASON_CREDENTIAL_PROMPT
    if process in PASSWORD_MANAGER_PROCESSES:
        return REASON_PASSWORD_MANAGER
    if process in banking_processes:
        return REASON_BANKING_APP
    focus_class = snapshot.focus_class or ""
    if (snapshot.focus_style is not None
            and focus_class.startswith(PASSWORD_EDIT_CLASS_PREFIXES)
            and snapshot.focus_style & ES_PASSWORD):
        return REASON_PASSWORD_FIELD
    return None


# ---------------------------------------------------------------------------- Win32 inspector
class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                ("hwndActive", ctypes.c_void_p), ("hwndFocus", ctypes.c_void_p),
                ("hwndCapture", ctypes.c_void_p), ("hwndMenuOwner", ctypes.c_void_p),
                ("hwndMoveSize", ctypes.c_void_p), ("hwndCaret", ctypes.c_void_p),
                ("rcCaret", _RECT)]


# Takes snapshots of the real foreground context. Windows only.
class Win32Inspector:
    def __init__(self, process_name_of=None):
        from ctypes import wintypes

        # A private handle: argtypes/restype set below must not change the shared ctypes.windll.user32 objects that
        # other modules (pynput, pystray) may declare differently.
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._GetForegroundWindow = user32.GetForegroundWindow
        self._GetForegroundWindow.restype = ctypes.c_void_p
        self._GetWindowThreadProcessId = user32.GetWindowThreadProcessId
        self._GetWindowThreadProcessId.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))
        self._GetWindowThreadProcessId.restype = wintypes.DWORD
        self._GetGUIThreadInfo = user32.GetGUIThreadInfo
        self._GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(_GUITHREADINFO))
        self._GetGUIThreadInfo.restype = wintypes.BOOL
        self._GetClassNameW = user32.GetClassNameW
        self._GetClassNameW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
        self._GetClassNameW.restype = ctypes.c_int
        self._GetWindowLongW = user32.GetWindowLongW
        self._GetWindowLongW.argtypes = (ctypes.c_void_p, ctypes.c_int)
        self._GetWindowLongW.restype = ctypes.c_long
        self._dword = wintypes.DWORD
        if process_name_of is None:
            from ..hooks.app_focus import get_process_name as process_name_of
        self._process_name_of = process_name_of
        self._cached_pid = None
        self._cached_name = None
        self._class_buffer = ctypes.create_unicode_buffer(256)

    def _class_name(self, hwnd):
        n = self._GetClassNameW(hwnd, self._class_buffer, 256)
        return self._class_buffer.value[:n].lower() if n > 0 else None

    def _process_name(self, pid):
        # One-entry cache: the name is looked up only when the foreground process changes. A pid
        # cannot be reused while it stays the foreground process, so the cache cannot go stale.
        if pid != self._cached_pid:
            self._cached_name = self._process_name_of(pid) if pid else None
            self._cached_pid = pid
        return self._cached_name

    # Takes nothing; returns a Snapshot. Raises only on a ctypes-level failure, which the monitor
    # treats as REASON_INSPECTION_FAILED (fail closed).
    def snapshot(self):
        fg = self._GetForegroundWindow()
        if not fg:
            return Snapshot(has_foreground=False)
        pid = self._dword()
        tid = self._GetWindowThreadProcessId(fg, ctypes.byref(pid))
        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(_GUITHREADINFO)
        focus = info.hwndFocus if (tid and self._GetGUIThreadInfo(tid, ctypes.byref(info))) else None
        focus_class = self._class_name(focus) if focus else None
        focus_style = None
        if focus and focus_class and focus_class.startswith(PASSWORD_EDIT_CLASS_PREFIXES):
            focus_style = self._GetWindowLongW(focus, GWL_STYLE) & 0xFFFFFFFF
        return Snapshot(
            has_foreground=True,
            process_name=self._process_name(int(pid.value)),
            foreground_class=self._class_name(fg),
            focus_class=focus_class,
            focus_style=focus_style,
        )


# ---------------------------------------------------------------------------- monitor
# Applies the decision to the queue and keeps the pause intervals.
#
# set_paused: callable(bool) - normally EventQueue.set_paused.
# clock_ms:   callable() -> monotonic ms on the SAME clock as epoch boundaries (perf_counter * 1000).
class ProtectedContextMonitor:
    def __init__(self, inspector, set_paused, clock_ms=None, poll_interval_s=0.25,
                 banking_processes=BANKING_PROCESSES):
        self._inspector = inspector
        self._set_paused = set_paused
        self._clock_ms = clock_ms or (lambda: time.perf_counter() * 1000.0)
        self._poll_interval_s = poll_interval_s
        self._banking = banking_processes
        self._lock = threading.Lock()
        # Serialises whole evaluations (snapshot -> classify -> apply). The poll thread and the
        # WinEvent thread both evaluate; without this, a snapshot taken BEFORE focus moved into a
        # password field could be applied AFTER the newer "password field" result and lift the
        # pause, and the two threads would share the inspector's class buffer and pid cache.
        self._eval_lock = threading.Lock()
        self._paused = False
        self._pause_started_ms = None
        self._intervals = []            # closed (start_ms, end_ms) pairs
        self._last_reason = None        # in memory only, for tests; never logged or stored
        self._stop = threading.Event()
        self._thread = None

    def is_paused(self):
        return self._paused

    def last_reason(self):
        return self._last_reason

    # Looks once and applies the result. Takes nothing; returns the reason or None. Never raises.
    def evaluate(self):
        with self._eval_lock:
            try:
                reason = classify(self._inspector.snapshot(), self._banking)
            except Exception:
                reason = REASON_INSPECTION_FAILED   # fail closed: an unknown context is not collected
            self._apply(reason)
            return reason

    def _apply(self, reason):
        with self._lock:
            self._last_reason = reason
            paused = reason is not None
            if paused == self._paused:
                return
            if paused:
                # Suppress first, then record: input in the gap is lost to collection, not leaked.
                self._set_paused(True)
                self._pause_started_ms = self._clock_ms()
                self._paused = True
            else:
                now = self._clock_ms()
                self._intervals.append((self._pause_started_ms, now))
                self._pause_started_ms = None
                self._paused = False
                self._set_paused(False)

    # Milliseconds of pause overlapping [start_ms, end_ms]. Takes the epoch boundaries (monotonic
    # ms); returns a float >= 0. An open pause counts up to now.
    def paused_ms_between(self, start_ms, end_ms):
        with self._lock:
            intervals = list(self._intervals)
            if self._paused and self._pause_started_ms is not None:
                intervals.append((self._pause_started_ms, self._clock_ms()))
        total = 0.0
        for a, b in intervals:
            lo, hi = max(a, start_ms), min(b, end_ms)
            if hi > lo:
                total += hi - lo
        return total

    # Forgets closed intervals that ended before before_ms. Takes ms; returns nothing.
    def prune(self, before_ms):
        with self._lock:
            self._intervals = [(a, b) for a, b in self._intervals if b >= before_ms]

    # Starts monitoring. The first evaluation runs on the caller's thread BEFORE returning, so the
    # queue is already paused if the session starts inside a protected context and the hooks are
    # installed after this call.
    def start(self):
        self._stop.clear()
        self.evaluate()
        self._thread = threading.Thread(target=self._loop, name="protected-context", daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.wait(self._poll_interval_s):
            self.evaluate()

    # Stops monitoring and lifts the pause (the hooks are stopped by the collector anyway).
    def stop(self):
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._apply(None)


# ---------------------------------------------------------------------------- event driver
# Re-evaluates on every foreground or keyboard-focus change, from a dedicated thread with its own
# message loop. WINEVENT_OUTOFCONTEXT: no DLL is injected into any process; Windows queues the
# event to this thread. WINEVENT_SKIPOWNPROCESS: GuardianX's own windows are ignored.
#
# NOT EXECUTED IN THIS SESSION: running it observes the owner's real desktop (Policy P17 requires
# a dedicated account or VM). Only the pure parts above are covered by tests.
EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_OBJECT_FOCUS = 0x8005
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
WM_QUIT = 0x0012


class WinEventDriver:
    def __init__(self, monitor):
        self._monitor = monitor
        self._thread = None
        self._thread_id = None
        self._ready = threading.Event()
        self._proc = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name="protected-context-events",
                                        daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def _run(self):
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        WINEVENTPROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                          ctypes.c_long, ctypes.c_long, wintypes.DWORD,
                                          wintypes.DWORD)
        user32.SetWinEventHook.restype = ctypes.c_void_p
        user32.SetWinEventHook.argtypes = (wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                           WINEVENTPROC, wintypes.DWORD, wintypes.DWORD,
                                           wintypes.DWORD)
        user32.UnhookWinEvent.argtypes = (ctypes.c_void_p,)

        def on_event(_hook, _event, _hwnd, _obj, _child, _thread, _time):
            self._monitor.evaluate()        # never raises

        self._proc = WINEVENTPROC(on_event)     # kept referenced for the hook's lifetime
        flags = WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS
        hooks = [
            user32.SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None,
                                   self._proc, 0, 0, flags),
            user32.SetWinEventHook(EVENT_OBJECT_FOCUS, EVENT_OBJECT_FOCUS, None,
                                   self._proc, 0, 0, flags),
        ]
        self._thread_id = kernel32.GetCurrentThreadId()
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            for hook in hooks:
                if hook:
                    user32.UnhookWinEvent(hook)

    def stop(self):
        if self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._thread = None
        self._thread_id = None
