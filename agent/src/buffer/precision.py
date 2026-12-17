"""Decimal places for the measured values the local buffer stores (RC3, 2026-10-19).

The owner asked for the database to be readable: a continuous measurement such as 0.8473357483 is stored
as 0.85, not with ten digits of floating-point tail. This module is the one place that decides which
column is rounded, to how many places, and by what rule.

THE RULE: conventional "round half up" on the DECIMAL value a person sees, not on the binary double.
Python's round() and SQLite's ROUND() both work on the exact binary value, so a number that is written
0.845 but stored as 0.84499999999999997 rounds DOWN to 0.84 (and 1.005 -> 1.0, 2.675 -> 2.67). Here the
shortest decimal string of the float (repr) is rounded with ROUND_HALF_UP, so 0.845 -> 0.85,
1.005 -> 1.01, 2.675 -> 2.68. Ties go away from zero (for negative numbers too: -0.845 -> -0.85).
Not unconditional rounding up: 0.8449 -> 0.84.

WHAT IS NOT ROUNDED, on purpose (see UX_DECISIONS_AND_GAPS / PHASE_LOG, 2026-10-19):
  * timestamps (epoch_start_ms, epoch_end_ms, *_wall_ms, local_sessions.*_at_ms): the application's
    interval arithmetic and the Phase 8 session verifier read them; they are shown readably through the
    views instead;
  * counts, flags, identifiers, JSON (heatmap_grid, integrity_reasons), client_state;
  * rejected_epochs.row_json and its reasons: that is evidence of what was REJECTED, quoted raw.

ONE DELIBERATE EXCEPTION to "two decimal places": typing_error_rate is a fraction between 0 and 1.
At two places a single correction in 150 keystrokes (0.0067) would be stored as 0.01 - a 50% error -
and 1 in 250 (0.004) would be stored as 0.0, "no errors". It is stored at four places and shown as a
percentage to two places (typing_error_pct in the epochs_readable view), which is the same
information at the precision the owner asked for. One constant changes it.

Values that are None, NaN or infinite are returned unchanged, which is exactly what rc.2 stored.
"""

import decimal
import math

# Enough digits for any finite double (up to 1.8e308 plus the places kept).
_CONTEXT = decimal.Context(prec=400, rounding=decimal.ROUND_HALF_UP)

# column -> decimal places. Everything in epochs that is a continuous measurement.
POLICY = {
    "scroll_px_s": 2,
    "typing_wpm": 2,
    "typing_error_rate": 4,
    "active_time_s": 2,
    "ram_pct": 2,
    "keyboard_latency_ms": 2,
    "mouse_idle_s": 2,
}


# Rounds half up on the decimal representation. Takes a number (or None) and the places to keep;
# returns a float, or the input unchanged for None / bool / NaN / infinity.
def round_half_up(value, places):
    if value is None or isinstance(value, bool):
        return value
    if not math.isfinite(value):
        return value
    quantum = decimal.Decimal(1).scaleb(-places)
    rounded = _CONTEXT.quantize(decimal.Decimal(repr(value)), quantum)
    result = float(rounded)
    return 0.0 if result == 0 else result       # never "-0.0"


# Returns {column: rounded value} for every policy column of an EpochRow, without changing the row.
def rounded_measurements(epoch_row):
    return {name: round_half_up(getattr(epoch_row, name), places) for name, places in POLICY.items()}
