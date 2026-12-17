"""Tests for the console control-key probe's interpretation of what it measured.

The probe itself cannot be unit-tested end to end -- it exists precisely
because a console does things no test harness reproduces. What CAN be tested,
and is the part that was wrong once already, is how it reads the events it got
back.

The previous version reported an EOFError raised by its own raw input() as
"the fix does not cover this console". That was false: the gate's wait() catches
EOFError, and the probe reads a raw input() deliberately so it can SEE what
wait() hides. A diagnostic that misreads its own measurement is worse than no
diagnostic, because it is believed. These tests pin the readings that matter.

Every fixture is hand-built from the console behaviours already measured on the
operator's machine (build_spec §09, 2026-09-07), not recorded from a run.
"""
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from agent.src.features.keystrokes import KeyEvent, normalize_key_name  # noqa: E402


def _load(name):
    path = REPO_ROOT / "agent" / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = _load("probe_console_ctrl_keys")
tool = _load("phase0_sensor_validation")

CTRL_CHAR = {letter: chr(ord(letter.upper()) - 0x40) for letter in "abcdefghijklmnopqrstuvwxyz"}


# Builds the event stream a console would hand back.
# Takes the letters that actually arrived, whether Ctrl was released, whether
# Enter arrived, and how many Ctrl auto-repeats fired between letters.
def _stream(letters, released=True, enter=True, repeats=30):
    events = []
    seq = [0]

    def add(name, is_down):
        key, is_chord = normalize_key_name(name)
        events.append(
            KeyEvent(seq=seq[0], t_ms=seq[0] * 10.0, key=key,
                     is_down=is_down, is_chord=is_chord)
        )
        seq[0] += 1

    add("ctrl_l", True)
    for letter in letters:
        for _ in range(repeats):
            add("ctrl_l", True)          # OS auto-repeat, no key-up
        add(CTRL_CHAR[letter], True)     # down arrives as the control char
        add(letter, False)               # up arrives as the plain letter
    if released:
        add("ctrl_l", False)
    if enter:
        add("enter", True)
        add("enter", False)
    return events


def test_a_clean_run_names_the_letters_r5_should_use():
    found = probe.summarise(tool, _stream("axert"), probe.CANDIDATES, None)

    assert found["safe"] == ["a", "x", "e", "r", "t"]
    assert found["saw_enter"] is True
    assert found["stopped_after"] is None
    assert found["ctrl_downs"] == 1, "the held Ctrl must read as ONE physical press"
    assert found["phantom"] == 0, "a chord must never count toward typing_wpm"
    assert found["repeats_seen"] is True


def test_a_read_the_console_cut_short_names_where_it_stopped():
    # The measured Ctrl+C case, with C standing in for any console verb: the
    # letters before it arrived, the read ended, and the rest never happened.
    found = probe.summarise(
        tool, _stream("ax", released=False, enter=False),
        ("a", "x", "e", "r", "t"), "EOFError: ",
    )

    assert found["stopped_after"] == "e", (
        "the probe must name the first letter that did not arrive, which is "
        "where the console closed the read"
    )
    assert found["safe"] == ["a", "x"], "letters captured before the cut stay usable"
    assert found["saw_enter"] is False


def test_an_eof_alone_is_not_reported_as_the_signal_fix_failing():
    # The defect this file exists for. EOFError from the probe's RAW input() is
    # a closed read, not a defeated SIGINT fix -- wait() catches EOFError. Only
    # a KeyboardInterrupt means the fix was defeated, and that distinction is
    # made in main() by the exception TYPE, so summarise() must not collapse
    # the two into one "raised" verdict.
    eof = probe.summarise(tool, _stream("ax", released=False, enter=False),
                          probe.CANDIDATES, "EOFError: ")
    interrupt = probe.summarise(tool, _stream("ax", released=False, enter=False),
                                probe.CANDIDATES, "KeyboardInterrupt: ")

    assert eof["stopped_after"] == interrupt["stopped_after"] == "e"
    assert eof["safe"] == interrupt["safe"] == ["a", "x"]


def test_a_complete_run_is_never_blamed_on_a_letter():
    # stopped_after must stay None when nothing stopped anything. An earlier
    # shape of this logic would have named the first missing letter even on a
    # healthy run that simply used fewer candidates, turning a clean result
    # into a false accusation against a key.
    found = probe.summarise(tool, _stream("axe"), ("a", "x", "e", "r", "t"), None)

    assert found["stopped_after"] is None
    assert found["safe"] == ["a", "x", "e"]
    assert found["saw_enter"] is True


def test_a_tapped_ctrl_is_visible_rather_than_passing_quietly():
    # No auto-repeat means Ctrl was tapped per letter, not held. R5 measures a
    # HELD modifier, so a run without repeats measured nothing it exists for.
    found = probe.summarise(tool, _stream("axe", repeats=0), probe.CANDIDATES, None)

    assert found["repeats_seen"] is False
    assert found["ctrl_downs"] == 1


def test_ctrl_released_and_repressed_does_not_read_as_one_press():
    events = []
    seq = [0]

    def add(name, is_down):
        key, is_chord = normalize_key_name(name)
        events.append(KeyEvent(seq=seq[0], t_ms=seq[0] * 10.0, key=key,
                               is_down=is_down, is_chord=is_chord))
        seq[0] += 1

    for letter in "axe":
        add("ctrl_l", True)
        for _ in range(30):
            add("ctrl_l", True)
        add(CTRL_CHAR[letter], True)
        add(letter, False)
        add("ctrl_l", False)          # released between each one
    add("enter", True)
    add("enter", False)

    found = probe.summarise(tool, events, probe.CANDIDATES, None)
    assert found["ctrl_downs"] == 3, (
        "three separate Ctrl presses must not be reported as the single "
        "continuous hold R5 requires"
    )


def test_the_candidate_set_excludes_every_known_console_verb():
    # Structural, and the whole point of the change: C cancels a read, Z is
    # EOF, V is paste, S/Q are flow control, and H/I/J/M collide with
    # backspace/tab/linefeed/return at 0x08-0x0D. G rings the bell.
    forbidden = set("czvsqhijmg")
    assert not (set(probe.CANDIDATES) & forbidden), (
        f"candidate set contains a console verb: "
        f"{sorted(set(probe.CANDIDATES) & forbidden)}"
    )
    assert len(probe.CANDIDATES) >= probe.NEEDED, (
        "there must be at least as many candidates as R5 needs letters"
    )


def test_every_candidate_is_a_real_ctrl_chord_after_normalisation():
    # If a candidate did not normalise to a chord, the probe would report it as
    # "NOT captured" forever and blame the console for a naming mistake.
    for letter in probe.CANDIDATES:
        key, is_chord = normalize_key_name(CTRL_CHAR[letter])
        assert is_chord, f"Ctrl+{letter} does not normalise to a chord"
        assert key == letter, f"Ctrl+{letter} normalised to {key!r}"
