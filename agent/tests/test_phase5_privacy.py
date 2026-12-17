"""Phase 5 (A3, security/privacy): a typed character must never reach a stored integrity reason.

Requirements, not output (derived by hand):
- CLAUDE.md "Data rules": raw keystroke content is never transmitted off the device, and the
  agreement's "never recorded" list says GuardianX does not record what you type.
- `epochs.integrity_reasons` and `rejected_epochs.row_json` are written to the local buffer and are
  what a later upload would ship, so any text in a reason is stored text.
- A reason may name a NAMED key (ctrl, shift, backspace ...): those are not typed content, and
  `agent/tools/diagnose_ctrl_keyup_origin.py` matches `key 'ctrl'` reasons by that wording. It may
  not name a one-character key: that is the character the participant typed (or the letter of a
  Ctrl+letter chord, which is a command but still identifies the key).
"""

import pytest

from agent.src.features.epoch import build_epoch
from agent.src.features.keystrokes import KeyEvent, find_key_press_pairs
from agent.src.hooks.event_queue import KIND_KEY, RawEvent

SCREEN_W, SCREEN_H = 2880, 1800
EPOCH_MS = 60_000.0

# Key names the hook can hand over that are NOT a named non-content key: a letter, a capital, a digit, a
# symbol; what `key_name()` falls back to (`str(key)`) for a KeyCode without a char -- a virtual-key code that
# identifies the physical key ('<65>' is the letter A, '<96>' numpad 0); a two-character dead-key char; and
# named keys that are characters or commands (space, enter).
UNNAMED = ["q", "Z", "7", "@", "<65>", "<96>", "´a", "space", "enter",
           # R-12 (Phase 5 closure): this user types Arabic; a letter, an Arabic-Indic digit and an accented letter are
           # content exactly like "q", and must not be stored either.
           "ش", "٣", "é"]
# Named keys that carry no typed content and that an operator needs (and agent/tools/diagnose_ctrl_keyup_origin.py
# matches by name): the modifiers/navigation/function keys of MODIFIER_KEYS plus the two correction keys.
NAMED = ["ctrl", "ctrl_l", "shift", "alt_gr", "backspace", "delete", "f5", "caps_lock", "left"]
OTHER = "<other key>"


def _down(seq, t, key):
    return KeyEvent(seq=seq, t_ms=t, key=key, is_down=True)


def _up(seq, t, key):
    return KeyEvent(seq=seq, t_ms=t, key=key, is_down=False)


def _scenarios(k):
    """Every way keystrokes.find_key_press_pairs names a key in an anomaly string, for key `k`."""
    out = {}
    # key-down for k while already down
    out["down_while_down"] = find_key_press_pairs([_down(1, 0.0, k), _down(2, 10.0, k)])[1]
    # key-up with no matching key-down
    out["up_without_down"] = find_key_press_pairs([_up(1, 5.0, k)])[1]
    # negative dwell (up stamped before its down)
    out["negative_dwell"] = find_key_press_pairs([_down(2, 50.0, k), _up(3, 10.0, k)])[1]
    # a carried press closing past one window
    out["dwell_exceeds_window"] = find_key_press_pairs(
        [_up(2, 119_999.0, k)], carried_downs={k: _down(1, 0.0, k)},
        window_end_ms=120_000.0, max_hold_ms=EPOCH_MS)[1]
    # a key still held at the end of a window with no carrying configured
    out["still_held_unbounded"] = find_key_press_pairs([_down(1, 0.0, k)])[1]
    # a key held longer than one window at the end of the window
    out["held_longer_than_window"] = find_key_press_pairs(
        [], carried_downs={k: _down(1, 0.0, k)}, window_end_ms=EPOCH_MS * 2, max_hold_ms=EPOCH_MS)[1]
    return out


@pytest.mark.parametrize("k", UNNAMED)
def test_p5_stored_anomaly_text_does_not_depend_on_which_unnamed_key_was_pressed(k):
    """The requirement is 'what you type is not stored', so the stored text must be IDENTICAL whichever character
    (or virtual-key code) was pressed — a property that holds however the key is spelled (quoted or not)."""
    reference = _scenarios("q")
    got = _scenarios(k)
    assert got.keys() == reference.keys()
    for name in got:
        assert got[name], f"{name}: the scenario must produce an anomaly or it proves nothing"
        assert got[name] == reference[name], (name, got[name])
        assert all(OTHER in text for text in got[name]), (name, got[name])


@pytest.mark.parametrize("k", UNNAMED)
def test_p5_the_anomaly_still_says_what_happened_without_the_key(k):
    """The reason must stay useful to an operator: kind of fault and sequence numbers survive."""
    s = _scenarios(k)
    assert "while already down" in s["down_while_down"][0] and "seq 2" in s["down_while_down"][0]
    assert "no matching key-down" in s["up_without_down"][0] and "seq 1" in s["up_without_down"][0]
    assert "negative dwell" in s["negative_dwell"][0]
    assert "press exceeded maximum hold duration" in s["dwell_exceeds_window"][0]
    assert "still held at end of window" in s["still_held_unbounded"][0]
    assert "key-up presumed lost" in s["held_longer_than_window"][0]


@pytest.mark.parametrize("named", NAMED)
def test_p5_a_named_non_content_key_is_still_named(named):
    """Not typed content, and an existing tool matches `key 'ctrl...'` — the wording must not change."""
    for name, anomalies in _scenarios(named).items():
        assert anomalies and any(repr(named) in text for text in anomalies), (name, anomalies)
        assert all(OTHER not in text for text in anomalies), (name, anomalies)


def test_p5_the_agreement_says_exactly_what_the_stored_notes_can_name():
    """Agreement §3 must match `_key_label`: no letters, numbers or symbols; modifier and editing keys may be named."""
    from agent.src.agreement_draft import CONSENT_TEXT
    low = CONSENT_TEXT.lower()
    # Agreement v6 (2026-10-21, N6): the hook now never derives the character at all -- a stronger statement.
    assert "never works out which letter, number or symbol you typed" in low
    assert "does not save, keep or send what you type" in low
    assert "modifier, navigation, function or editing key such as shift, ctrl, an arrow key or backspace" in low
    assert "never a letter, number or symbol" in low
    from agent.src.features.keystrokes import _NAMEABLE_KEYS
    # The agreement names four kinds: modifier, navigation, function and editing keys. The set the code may name is
    # typed here from those words (review F5) and must equal `_NAMEABLE_KEYS` exactly -- no media keys, no tab/space/enter.
    modifiers = {"shift", "shift_l", "shift_r", "ctrl", "ctrl_l", "ctrl_r", "alt", "alt_l", "alt_r", "alt_gr",
                 "cmd", "cmd_l", "cmd_r", "caps_lock"}
    navigation = {"up", "down", "left", "right", "home", "end", "page_up", "page_down"}
    function = {f"f{n}" for n in range(1, 21)}
    editing = {"insert", "esc", "menu", "num_lock", "scroll_lock", "pause", "print_screen", "backspace", "delete"}
    assert set(_NAMEABLE_KEYS) == modifiers | navigation | function | editing
    assert not any(len(k) == 1 or k.startswith("<") or k.startswith("media_") for k in _NAMEABLE_KEYS)
    assert not {"space", "enter", "tab"} & set(_NAMEABLE_KEYS)


def _raw(seq, t, key, is_down):
    return RawEvent(seq=seq, t_ms=t, kind=KIND_KEY, payload={"key": key, "is_down": is_down})


def _epoch_reasons(k):
    row = build_epoch(
        events=[_raw(5, 1_000.0, k, False)],          # a key-up whose key-down was never seen
        hook_counts={"key_downs": 0, "clicks": 0, "dropped": 0},
        samples=[], epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500,
        screen_w=SCREEN_W, screen_h=SCREEN_H, expected_first_seq=5,
    )
    assert row.sensor_integrity_flag is True
    assert any("no matching key-down" in r for r in row.integrity_reasons)
    return row.integrity_reasons


@pytest.mark.parametrize("k", UNNAMED)
def test_p5_a_stored_epoch_row_does_not_depend_on_the_key_pressed(k):
    """End to end through build_epoch: the flagged row's reasons are what the buffer stores."""
    assert _epoch_reasons(k) == _epoch_reasons("q")



def test_p5_an_off_screen_click_never_puts_pixel_coordinates_into_the_row():
    """CLAUDE.md: never exact pixel coordinates off the device. `heatmap.build_heatmap_grid` builds anomaly strings
    that contain them ('point (x, y) outside …'); epoch.py must keep only their COUNT. Pinned on the row that is
    stored: no field, reason or grid key may carry the coordinates."""
    from agent.src.hooks.event_queue import KIND_CLICK
    clicks = [RawEvent(0, 100.0, KIND_CLICK, {"x_px": 99_137, "y_px": 88_241, "button": "left", "is_down": True}),
              RawEvent(1, 150.0, KIND_CLICK, {"x_px": 99_137, "y_px": 88_241, "button": "left", "is_down": False})]
    row = build_epoch(
        events=clicks, hook_counts={"key_downs": 0, "clicks": 2, "dropped": 0}, samples=[],
        epoch_start_ms=0.0, epoch_end_ms=EPOCH_MS, double_click_ms=500, screen_w=SCREEN_W, screen_h=SCREEN_H,
    )
    assert row.off_screen_points >= 1
    text = repr(row.__dict__ if hasattr(row, "__dict__") else row)
    assert "99137" not in text and "88241" not in text
