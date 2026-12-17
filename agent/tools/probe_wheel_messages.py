"""Records which WHEEL messages Windows delivers to a low-level mouse hook while the owner scrolls
in different ways, so the scroll measurement can be explained from evidence (RC3, 2026-10-19).

WHY. GuardianX measures scrolling from WM_MOUSEWHEEL / WM_MOUSEHWHEEL messages seen by the system
low-level mouse hook (agent/src/hooks/mouse.py). Whether a laptop touchpad gesture, in a given
application, becomes such a message - and with what delta - is decided by Windows, the touchpad
driver and the application. It cannot be established from source or from a synthetic test. This probe
asks the person at the keyboard to scroll in labelled phases and reports what the hook saw.

WHAT IT RECORDS, per phase: the number of wheel messages (vertical / horizontal), each message's
signed delta (120 = one notch), whether the injected flags were set, and COUNTS of button presses and
pointer movements. WHAT IT DOES NOT RECORD: coordinates, window titles, the foreground application,
keystrokes, or any content. It does not suppress or alter any input (every message is passed on), and
it installs no hook other than WH_MOUSE_LL for about two minutes.

HOW. Close GuardianX (or leave it running when you want the end-to-end comparison: both hooks chain
through CallNextHookEx). Open Notepad with some non-sensitive text, a browser page and a File Explorer
window with many files. Run:   python agent\\tools\\probe_wheel_messages.py
and follow the prompts. Use ONLY the laptop touchpad (and its two-finger scroll) unless a prompt says
otherwise. Output goes to the console and to --out (default .claude/rc3/evidence/).

READING THE RESULT (also printed at the end): "sub-notch deltas" present means pynput's floor
division (the rc.2 behaviour) distorted that input, and the "rc.2 would have counted" column shows by
how much. No wheel messages in a phase means that gesture/application never reached a low-level hook
as a wheel message, which no measurement change in GuardianX can recover.
"""

import argparse
import datetime
import json
import sys
import threading
import time
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

WM_MOUSEMOVE = 0x0200
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
BUTTON_DOWN = {0x0201: "left", 0x0204: "right", 0x0207: "middle", 0x020B: "x"}
BUTTON_UP = {0x0202, 0x0205, 0x0208, 0x020C}
LLMHF_INJECTED = 0x1
LLMHF_LOWER_IL_INJECTED = 0x2
WHEEL_DELTA = 120

# (key, what the person is asked to do)
PHASES = (
    ("rest_baseline", "Rest: hands off the touchpad."),
    ("notepad_down", "NOTEPAD: two-finger scroll DOWN (content moving up), steadily."),
    ("notepad_up", "NOTEPAD: two-finger scroll UP, steadily."),
    ("horizontal", "NOTEPAD (word wrap off) or a wide page: two-finger scroll LEFT then RIGHT."),
    ("browser", "BROWSER page: two-finger scroll down then up."),
    ("explorer", "FILE EXPLORER with many files: two-finger scroll down then up."),
    ("guardianx_window", "GUARDIANX window (any page with a scroll bar): two-finger scroll down then up."),
    ("scrollbar_drag", "Any window: DRAG a scroll bar thumb with the touchpad button (no two-finger scroll)."),
    ("clicks_only", "Any window: a few ordinary touchpad clicks (no scrolling)."),
)
PHASE_SECONDS = 10
REST_SECONDS = 4


# Counts what the hook saw during one phase. Pure: no ctypes, so it can be tested without a hook.
class PhaseStats:
    def __init__(self, key, prompt):
        self.key = key
        self.prompt = prompt
        self.vertical = []              # signed deltas, WM_MOUSEWHEEL
        self.horizontal = []            # signed deltas, WM_MOUSEHWHEEL
        self.injected = 0               # wheel messages with LLMHF_INJECTED or LLMHF_LOWER_IL_INJECTED
        self.button_downs = 0
        self.button_ups = 0
        self.moves = 0

    # Takes the message id, the raw signed delta and the MSLLHOOKSTRUCT flags; returns nothing.
    def add_wheel(self, msg, raw_delta, flags=0):
        (self.vertical if msg == WM_MOUSEWHEEL else self.horizontal).append(int(raw_delta))
        if flags & (LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED):
            self.injected += 1

    # Takes a non-wheel message id; counts presses, releases and movement only.
    def add_other(self, msg):
        if msg == WM_MOUSEMOVE:
            self.moves += 1
        elif msg in BUTTON_DOWN:
            self.button_downs += 1
        elif msg in BUTTON_UP:
            self.button_ups += 1

    # Returns a plain dict of the figures the report needs.
    def summary(self):
        deltas = self.vertical + self.horizontal
        raw_total = sum(abs(d) for d in deltas)
        return {
            "phase": self.key,
            "prompt": self.prompt,
            "wheel_messages_vertical": len(self.vertical),
            "wheel_messages_horizontal": len(self.horizontal),
            "positive_deltas": sum(1 for d in deltas if d > 0),
            "negative_deltas": sum(1 for d in deltas if d < 0),
            "zero_deltas": sum(1 for d in deltas if d == 0),
            "sub_notch_deltas": sum(1 for d in deltas if d != 0 and abs(d) < WHEEL_DELTA),
            "non_multiple_of_120_deltas": sum(1 for d in deltas if d % WHEEL_DELTA != 0),
            "delta_histogram": {str(k): v for k, v in sorted(Counter(deltas).items())},
            # RC3 measurement: sum(|raw|) / 120
            "notches_rc3": round(raw_total / WHEEL_DELTA, 4),
            # What pynput 1.8.2 reported (and rc.2 stored): sum(|raw // 120|), floor division on signed values
            "notches_rc2_would_have_counted": sum(abs(d // WHEEL_DELTA) for d in deltas),
            "injected_wheel_messages": self.injected,
            "button_downs": self.button_downs,
            "button_ups": self.button_ups,
            "pointer_moves": self.moves,
        }


# Turns the per-phase summaries into the closing interpretation lines. Pure.
def interpret(summaries):
    by = {s["phase"]: s for s in summaries}
    lines = []

    def wheel(s):
        return s["wheel_messages_vertical"] + s["wheel_messages_horizontal"]

    scrolling = [s for s in summaries if s["phase"] not in ("rest_baseline", "scrollbar_drag", "clicks_only")]
    if not any(wheel(s) for s in scrolling):
        lines.append("NO wheel messages in any scrolling phase: touchpad scrolling never reached the low-level "
                     "hook as a wheel message on this laptop in these applications. Stop and investigate before "
                     "changing anything else.")
    for s in scrolling:
        if wheel(s) == 0:
            lines.append(f"{s['phase']}: NO wheel messages (that gesture/application delivers nothing a "
                         f"low-level hook can see).")
    if any(s["sub_notch_deltas"] for s in summaries):
        lines.append("Sub-notch deltas (|delta| < 120) were delivered: pynput's floor division (rc.2) mis-counted this "
                     "input - compare 'notches_rc3' with 'notches_rc2_would_have_counted' per phase.")
    elif any(wheel(s) for s in summaries):
        lines.append("Every wheel delta was a whole multiple of 120: the rc.2 floor division was exact on this input.")
    if any(s["injected_wheel_messages"] for s in summaries):
        lines.append("Wheel messages carried the injected flag: filtering injected events would have discarded "
                     "genuine touchpad scrolling (GuardianX does not filter them).")
    drag = by.get("scrollbar_drag")
    if drag is not None and wheel(drag) == 0:
        lines.append("Scroll-bar dragging produced no wheel messages (only presses/moves), as expected: it is not "
                     "measured by scroll_px_s.")
    elif drag is not None:
        lines.append("Scroll-bar dragging produced wheel messages in this application - unexpected; examine.")
    return lines


# ------------------------------------------------------------------------------ the hook (Windows only)


# Runs the probe. Takes the parsed arguments; returns the process exit code.
def run(args):
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]

    LRESULT = ctypes.c_ssize_t
    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = LRESULT
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    state = {"phase": None, "hook": None, "thread_id": None, "error": None}
    ready = threading.Event()

    def proc(code, wparam, lparam):
        # Never raises and always passes the message on. Only the message id, the delta and the flags
        # are read; the point (coordinates) is never touched.
        try:
            phase = state["phase"]
            if code == 0 and phase is not None:
                msg = int(wparam)
                if msg == WM_MOUSEWHEEL or msg == WM_MOUSEHWHEEL:
                    data = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    raw = (int(data.mouseData) >> 16) & 0xFFFF
                    if raw >= 0x8000:
                        raw -= 0x10000
                    phase.add_wheel(msg, raw, int(data.flags))
                else:
                    phase.add_other(msg)
        except Exception:
            pass
        return user32.CallNextHookEx(state["hook"], code, wparam, lparam)

    callback = HOOKPROC(proc)

    def hook_thread():
        state["thread_id"] = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(14, callback, None, 0)     # WH_MOUSE_LL
        if not hook:
            state["error"] = ctypes.get_last_error()
            ready.set()
            return
        state["hook"] = hook
        ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            user32.UnhookWindowsHookEx(hook)

    thread = threading.Thread(target=hook_thread, daemon=True)
    thread.start()
    ready.wait(5)
    if state["error"] is not None or state["hook"] is None:
        print(f"Could not install the probe hook (Win32 error {state['error']}).")
        return 2

    stats = []
    try:
        print("\nWheel-message probe. Follow each prompt. Each phase lasts "
              f"{PHASE_SECONDS} s with a {REST_SECONDS} s pause before it.\n")
        for key, prompt in PHASES:
            print(f"--- next: {prompt}")
            for remaining in range(REST_SECONDS, 0, -1):
                print(f"    starting in {remaining} ...", end="\r", flush=True)
                time.sleep(1)
            current = PhaseStats(key, prompt)
            state["phase"] = current
            print(f"    GO ({PHASE_SECONDS} s)                 ")
            time.sleep(PHASE_SECONDS)
            state["phase"] = None
            stats.append(current)
    finally:
        state["phase"] = None
        user32.PostThreadMessageW(state["thread_id"], 0x0012, 0, 0)       # WM_QUIT: the thread unhooks
        thread.join(5)

    summaries = [s.summary() for s in stats]
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from agent.src.features.epoch import get_wheel_scroll_lines
        lines_setting = get_wheel_scroll_lines()
    except Exception:                                   # the setting is context only
        lines_setting = None
    report = {
        "tool": "agent/tools/probe_wheel_messages.py",
        "run_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "phase_seconds": PHASE_SECONDS,
        "SPI_GETWHEELSCROLLLINES": lines_setting,
        "records_coordinates": False,
        "phases": summaries,
        "interpretation": interpret(summaries),
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    path = out_dir / f"wheel_probe_{stamp}.json"
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print("\n" + text)
    print(f"\nSaved: {path}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", default=str(REPO_ROOT / ".claude" / "rc3" / "evidence"),
                        help="folder for the JSON report (default .claude/rc3/evidence)")
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
