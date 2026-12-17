"""typing_wpm — words per minute (Build Spec §06, formula in §07).

The formula is transcribed from Build Spec §07 exactly, including its two
choices that look arbitrary and are not:

  * 5 characters = 1 word. This is the standard convention and is deliberately
    language-agnostic — it does not care what was typed, only how much, which
    is also why it never needs the content of a keystroke.
  * active_seconds < 1 returns 0. Below one second the denominator makes the
    rate meaningless, so the spec pins the degenerate case rather than
    emitting a huge number from a rounding artefact.

This module does NOT clamp the result to Build Spec §06's 0-220 bound. Bounds
are enforced server-side at ingest, where an out-of-bounds value is rejected
with a 422 — a value silently clamped here would be indistinguishable from a
real one in the training set, which is the failure the bound exists to catch.
"""

from .keystrokes import MODIFIER_KEYS, exclude_auto_repeat


# Computes words per minute from a list of keystrokes.
# Takes `keystrokes` (a sequence of key-name strings, already free of OS
# auto-repeat events) and `active_seconds` (float); returns a float WPM.
# Transcribed from Build Spec §07 without alteration.
def compute_wpm(keystrokes, active_seconds):
    if active_seconds < 1:
        return 0.0
    non_modifier = [k for k in keystrokes if k not in MODIFIER_KEYS]
    words = len(non_modifier) / 5
    return words / (active_seconds / 60)


# Computes words per minute directly from raw KeyEvent objects.
# Takes a raw event list in capture order and `active_seconds`; returns a
# float WPM.
#
# This runs exclude_auto_repeat() itself rather than trusting the caller to
# have done it. exclude_auto_repeat() is idempotent, so calling it on an
# already-filtered list is harmless — and "the caller was supposed to filter
# first" is exactly the assumption that produced the inflated-WPM bug Build
# Spec §07 documents.
def compute_wpm_from_events(events, active_seconds):
    filtered = exclude_auto_repeat(events)
    # Chords excluded for the same reason build_epoch() excludes them —
    # Build Spec §06, 2026-09-05. This function has no production caller
    # today, and keeping the two paths in agreement is what stops one
    # appearing later that quietly counts Ctrl+V as typing.
    key_names = [e.key for e in filtered if e.is_down and not e.is_chord]
    return compute_wpm(key_names, active_seconds)
