"""Measures which Ctrl+letter chords a Windows console lets through to the
Phase 0 gate's own prompt, so routine R5's key set is chosen from evidence.

Why this exists. R5 holds Ctrl across several shortcuts, and its capture window
IS a blocking input() in the gate's console. Some Ctrl+letters are console
verbs rather than ordinary keys, and each one costs the routine differently:

    Ctrl+C  cancels the pending read. MEASURED 2026-09-07: with SIGINT ignored
            it no longer aborts the sitting, but Windows still cancels the
            read, which reaches Python as a zero-length read and therefore
            EOFError. The prompt returned AT THE C, with 2 chords of 4
            captured. Ignoring a signal does not reopen a closed read.
    Ctrl+Z  is end-of-file, so it ends the read too.
    Ctrl+V  is PASTE. MEASURED 2026-09-07 by the operator: with an empty
            clipboard it produces no observable effect at the prompt, and with
            a non-empty one it would inject text nobody typed. Neither is a
            measurement, so V is unusable here -- and deliberately NOT worked
            around by putting something in the clipboard.

None of that is a sensor property. It is the console, and the letters R5 asks
for are not part of R5's contract: Build Spec §09 requires "a MODIFIER held
across several commands", not any particular command. So the letters are free,
and this probe measures which ones survive.

What it does NOT do: touch the clipboard, type any character, or gate anything.
Chords are excluded from typing_wpm by is_chord, and 'alt' and 'tab' are both
in MODIFIER_KEYS, so nothing here can contaminate a character or WPM count --
verified by execution, not assumed.

Run it in the same window you will run the sitting in; a different terminal is
a different measurement. Takes about twenty seconds.
"""
import datetime
import importlib.util
import signal
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

# Candidates, in the order the operator is asked to press them.
#
# A and X are first because they are already MEASURED to insert literally on
# the operator's console (they echoed as ^A^X). The rest are chosen for having
# no console line-editing binding: C/Z/S/Q are console verbs, H/I/J/M collide
# with backspace/tab/linefeed/return at 0x08-0x0D, V is paste, and G rings the
# bell. Every remaining candidate is an ordinary control character the console
# has no reason to intercept -- which is the hypothesis being tested here, not
# a claim being made.
CANDIDATES = ("a", "x", "e", "r", "t")

# How many R5 needs. Three keeps the routine at roughly one operator minute.
NEEDED = 3


# Loads the gate tool as a module. Takes nothing; returns the module.
# By path rather than by import, because agent/tools is not a package -- and
# reusing the gate's own EventRecorder is the point: a probe with its own copy
# of the capture path would be measuring something the sitting does not run.
def load_gate_tool():
    path = Path(__file__).resolve().parent / "phase0_sensor_validation.py"
    spec = importlib.util.spec_from_file_location("phase0_gate_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Works out what the console did, from the events the hook captured.
# Takes the gate tool module, the raw key events, the candidate letters and the
# text of whatever the read raised (or None); returns a dict of findings.
#
# Pure and separately testable on purpose. The interesting logic in a probe is
# its INTERPRETATION, and a diagnostic that misreads its own measurement is
# worse than no diagnostic: the previous version of this file reported an
# EOFError from its raw input() as "the fix does not cover this console",
# which was false -- wait() catches exactly that.
def summarise(tool, key_events, candidates, raised):
    filtered, _removed = tool.exclude_auto_repeat_with_count(
        tool.drop_prompt_enter(key_events)
    )
    captured = {
        letter: any(e.is_down and e.is_chord and e.key == letter for e in filtered)
        for letter in candidates
    }
    # The hook sees the Enter key-down whichever way the console handled it, so
    # its absence is the evidence that the console -- not the operator -- closed
    # the prompt.
    saw_enter = any(e.is_down and e.key == "enter" for e in key_events)

    # The first candidate that did NOT arrive is where the read stopped, but
    # only when something actually stopped it. Reported as "stopped_after"
    # rather than "the culprit": a letter missing because the operator skipped
    # it looks identical here, which is why the operator is asked to confirm.
    stopped_after = None
    if not saw_enter or raised is not None:
        for letter in candidates:
            if not captured[letter]:
                stopped_after = letter
                break

    unfiltered_downs = [e for e in tool.drop_prompt_enter(key_events) if e.is_down]
    return {
        "captured": captured,
        "saw_enter": saw_enter,
        "safe": [letter for letter in candidates if captured[letter]],
        "stopped_after": stopped_after,
        "ctrl_downs": sum(
            1 for e in filtered
            if e.is_down and e.key in ("ctrl", "ctrl_l", "ctrl_r")
        ),
        "phantom": tool.count_character_keydowns(filtered),
        "repeats_seen": len(unfiltered_downs)
        > len([e for e in filtered if e.is_down]),
    }


# Runs the probe under its own transcript. Takes nothing; returns the exit
# code.
#
# The probe writes its OWN artifact, for the reason §0.6 finding 6 exists: the
# 2026-09-07 probe run left nothing on disk and survived only as text pasted
# into a log, which is a transcription of a run rather than a record of one.
# The 2026-09-08 sitting then showed the shell-side fix is not enough either --
# PowerShell's Start-Transcript captured only the TAIL of each program, losing
# this probe's first eight lines and every Phase 0 routine before S-C.
#
# So the tool owns its evidence, exactly as phase0_sensor_validation.py does,
# and reuses that tool's _Transcript rather than carrying a second copy of it.
# The filename carries a timestamp, so a re-run can never overwrite the run
# before it.
def main():
    tool = load_gate_tool()
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = Path.home() / ".guardianx" / f"probe_console_ctrl_keys_{stamp}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    tee = tool._Transcript(sys.stdout, path)
    sys.stdout = tee
    try:
        return _run(tool, path)
    finally:
        sys.stdout = tee._stream
        tee.close()


def _run(tool, transcript_path):
    letters = " , ".join(f"Ctrl+{c.upper()}" for c in CANDIDATES)

    print("=" * 78)
    print("Console control-key probe — measures the console, not the sensor")
    print("=" * 78)
    print("")
    print("  Run this in the SAME window you will run the sitting in.")
    print("  The clipboard is never touched and nothing you type is recorded.")
    print(f"  Saving to: {transcript_path}")
    print("")
    print("  Press and HOLD Ctrl, and keep holding it while you press:")
    print(f"      {letters}")
    print("  THEN release Ctrl, and only then press Enter.")
    print("")
    print("  Do NOT press Ctrl+C, Ctrl+Z or Ctrl+V. All three are console")
    print("  commands rather than ordinary keys, and all three are already")
    print("  measured. Re-measuring them tells us nothing new.")
    print("")
    print("  Your line will fill with ^A^X-style marks. That is the console")
    print("  echoing control characters, and it is what should happen.")
    print("")

    recorder = tool.EventRecorder()
    recorder.start()
    previous_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    raised = None
    try:
        recorder.drain()
        try:
            input(">>> Do it now, then press Enter... ")
        except BaseException as exc:  # noqa: BLE001 - the result being measured
            raised = f"{type(exc).__name__}: {exc}"
        key_events, _clicks, _seqs, (enqueued, _c) = recorder.drain()
    finally:
        recorder.stop()
        signal.signal(signal.SIGINT, previous_sigint)

    found = summarise(tool, key_events, CANDIDATES, raised)

    print("")
    print("-" * 78)
    for letter in CANDIDATES:
        mark = "captured" if found["captured"][letter] else "NOT captured"
        print(f"  Ctrl+{letter.upper():<2}                       : {mark}")
    print("")
    print(f"  Enter seen by the hook       : {found['saw_enter']}"
          f"{'' if raised is None else f'   (read raised {raised})'}")
    print(f"  Ctrl physical presses        : {found['ctrl_downs']}   (R5 expects 1)")
    print(f"  Ctrl auto-repeat seen        : {found['repeats_seen']}   (must be True)")
    print(f"  characters counted toward WPM: {found['phantom']}   (must be 0)")
    print(f"  key-downs the hook enqueued  : {enqueued}")
    print("-" * 78)
    print("")

    if isinstance(raised, str) and raised.startswith("KeyboardInterrupt"):
        print("  RESULT: SIGINT was NOT ignored — the interrupt got through. This")
        print("          console defeats the fix outright. Report it before the")
        print("          sitting; do not run Phase 0 until it is understood.")
        print(f"\n  Saved to: {transcript_path}")
        return 2

    if found["stopped_after"] is not None:
        letter = found["stopped_after"].upper()
        print(f"  RESULT: the read ended before Ctrl+{letter} was captured.")
        print(f"          If you did press Ctrl+{letter}, it is a console command on")
        print("          this machine and must not go into R5. The letters captured")
        print("          before it are still usable.")
    elif not found["saw_enter"]:
        print("  RESULT: every candidate was captured, but the hook never saw your")
        print("          Enter. Something closed the prompt at the end. Report it.")

    safe = found["safe"]
    print("")
    print(f"  Chords that survived the console: {len(safe)} — "
          + (", ".join(f"Ctrl+{c.upper()}" for c in safe) if safe else "none"))

    if (len(safe) >= NEEDED and found["saw_enter"] and found["ctrl_downs"] == 1
            and found["phantom"] == 0 and found["repeats_seen"]):
        picked = safe[:NEEDED]
        print("")
        print("  RESULT: clean. The prompt survived every candidate through to your")
        print("          own Enter, Ctrl read as ONE physical press despite the")
        print("          repeats, and nothing counted as typing.")
        print("")
        print("          R5 should use: "
              + " , ".join(f"Ctrl+{c.upper()}" for c in picked))
        print(f"\n  Saved to: {transcript_path}")
        return 0

    if found["ctrl_downs"] != 1:
        print("          Ctrl did not read as one continuous press. If you released")
        print("          and re-pressed it, just run this again.")
    if not found["repeats_seen"]:
        print("          No Ctrl auto-repeat was captured — you tapped Ctrl rather")
        print("          than holding it, or key repeat is off. Run this again.")
    print("")
    print("  RESULT: not enough usable letters yet. Report the table above.")
    print(f"\n  Saved to: {transcript_path}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
