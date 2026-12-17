"""Diagnostic for unmatched modifier key-ups (Phase 1, 2026-09-05).

The Phase 1 live gate reported `key-up for 'ctrl_l' with no matching key-down`
on two separate runs, never accompanied by a matching "still held" on the
previous epoch. Reading the code rules out every downstream cause:
exclude_auto_repeat_with_count() keeps the FIRST key-down of each key and can
only drop later ones; MODIFIER_KEYS affects the WPM character count, not the
pairing list; and hooks/keyboard.py enqueues every key-down unconditionally,
naming press and release through the same key_name().

That leaves exactly one question, which no amount of reading settles: does the
key-down reach the hook at all? This prints the RAW event stream -- what the
OS actually delivered -- so the answer is observed rather than inferred.

Nothing here writes to a database or touches the collector. Run it, exercise
the modifier keys, press Enter.

Run:  python agent/tools/diagnose_modifier_keys.py
      python agent/tools/diagnose_modifier_keys.py --seconds 30
"""

import argparse
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src.features.epoch import to_key_events  # noqa: E402
from agent.src.features.keystrokes import (  # noqa: E402
    exclude_auto_repeat_with_count,
    find_key_press_pairs,
)
from agent.src.hooks.event_queue import KIND_KEY, EventQueue  # noqa: E402
from agent.src.hooks.keyboard import KeyboardHook  # noqa: E402

WATCH = ("ctrl", "alt", "shift", "cmd")


def is_watched(name):
    return any(name.startswith(prefix) for prefix in WATCH)


# Renders a key name so a control character is visible rather than invisible.
# Takes the name; returns a display string.
#
# ASCII control characters are what Windows produces for Ctrl+<letter>:
# 'V' is 0x56, and Ctrl+V is 0x56 - 0x40 = 0x16. Printed raw they are either
# invisible or mojibake, which is how a key named "" sat in the capture
# unnoticed until it appeared in an integrity reason.
def show(name):
    if len(name) == 1 and ord(name) < 0x20:
        return f"{name!r} = Ctrl+{chr(ord(name) + 0x40)}"
    return repr(name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=60.0)
    args = parser.parse_args()

    queue = EventQueue()
    hook = KeyboardHook(queue)

    print("=" * 78)
    print("MODIFIER KEY DIAGNOSTIC — raw hook stream, nothing filtered")
    print("=" * 78)
    print(f"  Recording for up to {args.seconds:.0f}s. Press Enter to stop early.")
    print()
    print("  IMPORTANT: click into ANOTHER window first — Notepad, a browser,")
    print("  anything — and do the key work there. The hook is global and sees")
    print("  it regardless of focus, but a shortcut aimed at this console does")
    print("  nothing useful. Ctrl+C is NOT needed: Ctrl+A, Ctrl+V and a held")
    print("  Ctrl exercise the same ctrl_l key. If you do press Ctrl+C here it")
    print("  simply stops recording and the report still prints.")
    print()
    print("  Please exercise the modifiers deliberately, in that other window:")
    print("    1. Ctrl+A, then Ctrl+V, a few times")
    print("    2. hold Ctrl for ~3 seconds, then release")
    print("    3. Ctrl+click something")
    print("    4. Alt+Tab away to another window and back")
    print("    5. AltGr, if your keyboard layout has one")
    print("    6. Shift for a few capitals")
    print()
    print("  Then come back here and press Enter.")
    print()

    collected = []
    stop = threading.Event()
    threading.Thread(target=lambda: (input(), stop.set()), daemon=True).start()

    hook.start()
    started = time.time()
    # KeyboardInterrupt is caught rather than allowed to propagate. Ctrl+C is
    # one of the very key combinations under investigation, and a diagnostic
    # that discards its findings the moment the operator presses the key it is
    # diagnosing is worse than useless -- it loses the evidence at exactly the
    # moment it was collected.
    interrupted = False
    try:
        while not stop.is_set() and time.time() - started < args.seconds:
            time.sleep(0.5)
            raw, _counts = queue.drain()
            collected.extend(e for e in raw if e.kind == KIND_KEY)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        hook.stop()
        raw, _counts = queue.drain()
        collected.extend(e for e in raw if e.kind == KIND_KEY)

    if interrupted:
        print()
        print("  (Ctrl+C received — recording stopped, report follows. Note that")
        print("   the key-up for that Ctrl may land after the last drain, so a")
        print("   trailing unmatched key-DOWN here is this tool's own artifact.")
        print("   The unmatched key-UP case below is unaffected by it.)")

    events = to_key_events(collected)
    watched = [e for e in events if is_watched(e.key) or True]

    print()
    print("=" * 78)
    print(f"RAW STREAM — {len(events)} key event(s), {len(watched)} on a modifier")
    print("=" * 78)
    if not watched:
        print("  No modifier events captured. Re-run and press Ctrl/Alt/Shift.")
        return 1

    t0 = watched[0].t_ms
    for e in watched:
        print(f"  seq {e.seq:<6} t+{e.t_ms - t0:8.1f}ms  {show(e.key):<26} "
              f"{'DOWN' if e.is_down else 'UP'}")

    # The decisive comparison: does every key-up have a key-down BEFORE it in
    # the raw stream? This is asked of the raw list, before auto-repeat
    # exclusion, so a downstream filter cannot be blamed for the answer.
    print()
    print("=" * 78)
    print("UNMATCHED KEY-UPS IN THE RAW STREAM")
    print("=" * 78)
    open_raw = set()
    orphan_ups = []
    for e in events:
        if e.is_down:
            open_raw.add(e.key)
        elif e.key in open_raw:
            open_raw.discard(e.key)
        else:
            orphan_ups.append(e)

    if orphan_ups:
        for e in orphan_ups:
            print(f"  seq {e.seq:<6} {show(e.key):<26} UP with no preceding DOWN in the raw stream")
        print()
        print("  => No key-down under THAT NAME preceded these. Read the")
        print("     control-character check below before concluding the event was")
        print("     lost: Windows renames a letter while Ctrl is held, so the same")
        print("     physical key can arrive down and up under two different names.")
    else:
        print("  None. Every key-up in the raw stream had a preceding key-down.")
        print()
        print("  => The loss is DOWNSTREAM of the hook. That is our defect, and")
        print("     the filtered comparison below narrows where.")

    print()
    print("=" * 78)
    print("CONTROL-CHARACTER NAME MISMATCH")
    print("=" * 78)
    downs = {}
    for e in events:
        if e.is_down:
            downs.setdefault(e.key, []).append(e.seq)
    mismatches = []
    for e in orphan_ups:
        if len(e.key) == 1 and e.key.isalpha():
            ctrl_name = chr(ord(e.key.upper()) - 0x40)
            if ctrl_name in downs:
                mismatches.append((e, ctrl_name, downs[ctrl_name]))
    if mismatches:
        for e, ctrl_name, seqs in mismatches:
            print(f"  key-up {e.key!r} (seq {e.seq}) has no DOWN under that name,")
            print(f"    but {show(ctrl_name)} was pressed at seq {seqs}")
        print()
        print("  => The physical key was captured on both edges. The DOWN is named")
        print("     by the control character Windows produces while Ctrl is held,")
        print("     the UP by the plain letter. They cannot pair because the")
        print("     pairing is by NAME. No event was lost; the naming is wrong.")
    else:
        print("  None found.")

    filtered, removed = exclude_auto_repeat_with_count(events)
    _presses, anomalies, _still = find_key_press_pairs(filtered)
    print()
    print("=" * 78)
    print("AFTER AUTO-REPEAT EXCLUSION")
    print("=" * 78)
    print(f"  raw key events      : {len(events)}")
    print(f"  auto-repeats removed: {removed}")
    print(f"  kept                : {len(filtered)}")
    print(f"  pairing anomalies   : {len(anomalies)}")
    for a in anomalies:
        print(f"    - {a}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
