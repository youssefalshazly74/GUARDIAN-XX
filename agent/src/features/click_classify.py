"""click_rate_single / click_rate_double — double-click classification.

Two separate features, never one (Build Spec §06). The classifier is
transcribed from Build Spec §07 exactly, including its greedy left-to-right
pairing and its inclusive thresholds.

The greedy pairing has one consequence worth stating plainly, because it looks
like a bug and is not: three rapid clicks in the same spot classify as one
double plus one single, not as a "triple click". That is what the spec's
algorithm does, and the reconciliation identity still holds for it
(2*1 + 1 == 3). It is transcribed as written rather than "improved", because
a classifier that disagrees with the spec produces training data that
disagrees with the spec.

The thresholds are INCLUSIVE — `dt <= OS_DOUBLE_CLICK_MS` and `dist <= 4`.
Writing `<` instead would silently misclassify exactly at the boundary, in the
direction of undercounting doubles, so both boundaries are covered by tests.
"""

import math
from dataclasses import dataclass

# Maximum euclidean pixel distance between two clicks for them to be a double
# (Build Spec §07). Fixed at 4 by the spec. Note for the record: Windows also
# exposes SM_CXDOUBLECLK/SM_CYDOUBLECLK, and the spec chooses to read the OS
# setting for the *time* threshold but pins the *distance* one. That is the
# spec's call and is implemented as written, not second-guessed here.
DOUBLE_CLICK_MAX_DISTANCE_PX = 4


# One mouse click as it left the OS hook. `seq` is the monotonic sequence
# number assigned at enqueue time (Build Spec §07). `t_ms` is a monotonic
# millisecond timestamp; `button` is the button name, since a left click
# followed by a right click is never a double.
@dataclass(frozen=True)
class ClickEvent:
    seq: int
    t_ms: float
    x_px: int
    y_px: int
    button: str

    # Returns the click position as an (x, y) pixel pair.
    @property
    def xy(self):
        return (self.x_px, self.y_px)


# Euclidean distance between two (x, y) pixel points.
# Takes two coordinate pairs; returns a float in pixels.
def euclidean(point_a, point_b):
    return math.hypot(point_a[0] - point_b[0], point_a[1] - point_b[1])


# Classifies a click stream into singles and doubles.
# Takes `clicks` (a list of ClickEvent, sorted by t_ms) and the double-click
# time threshold in ms; returns the tuple (singles, doubles).
#
# The algorithm is transcribed from Build Spec §07 unaltered. ONE deliberate
# difference from the spec's listing: the spec reads OS_DOUBLE_CLICK_MS as an
# ambient constant, and here it is an explicit parameter. That is not a change
# of behaviour — §07 itself requires the value to come from the participant's
# real OS setting, which makes it per-machine data, not a constant — and it is
# what allows both threshold boundaries to be tested directly.
#
# The invariant 2*doubles + singles == len(clicks) holds for every possible
# input, and is checked separately by integrity.check_click_reconciliation().
def classify_clicks(clicks, double_click_ms):
    singles, doubles, i = 0, 0, 0
    while i < len(clicks):
        if i + 1 < len(clicks):
            dt = clicks[i + 1].t_ms - clicks[i].t_ms
            dist = euclidean(clicks[i].xy, clicks[i + 1].xy)
            if (
                dt <= double_click_ms
                and dist <= DOUBLE_CLICK_MAX_DISTANCE_PX
                and clicks[i].button == clicks[i + 1].button
            ):
                doubles += 1
                i += 2
                continue
        singles += 1
        i += 1
    return singles, doubles


# Classifies clicks and additionally reports precondition violations.
# Takes the same arguments as classify_clicks(); returns
# (singles, doubles, anomalies) where anomalies is a list of strings.
#
# classify_clicks() documents "sorted by t" as a precondition but cannot
# enforce it: an out-of-order pair produces a NEGATIVE dt, which passes the
# `dt <= double_click_ms` test and is silently counted as a double. That is a
# real miscount with no error anywhere — precisely the class of fault Build
# Spec §07's integrity rules exist for — so it is detected and reported here
# rather than repaired by sorting, which would hide it.
def classify_clicks_with_integrity(clicks, double_click_ms):
    anomalies = []
    for i in range(len(clicks) - 1):
        if clicks[i + 1].t_ms < clicks[i].t_ms:
            anomalies.append(
                f"clicks out of time order at index {i} "
                f"(seq {clicks[i].seq} t={clicks[i].t_ms}ms -> "
                f"seq {clicks[i + 1].seq} t={clicks[i + 1].t_ms}ms)"
            )
    singles, doubles = classify_clicks(clicks, double_click_ms)
    return singles, doubles, anomalies
