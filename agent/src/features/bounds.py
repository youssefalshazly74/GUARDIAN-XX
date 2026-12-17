"""Bounds validation against shared/feature_spec.yaml (Build Spec §01, §06).

§01 says feature_spec.yaml exists so the agent and the server read bounds from
one file instead of hardcoding them twice and drifting. This is the agent's
half of that.

WHY VALIDATE LOCALLY AT ALL, when the server rejects bad rows with a 422:
because by the time the sync worker flushes, the events that produced the value
are long gone. Catching it here means the reason can be recorded next to the
row that caused it, while the epoch is still in hand.

WHAT HAPPENS TO AN OUT-OF-BOUNDS VALUE — the important part. It is NOT clamped:
the Directive's banned-shortcuts table treats silently trimming a value into
range as the same failure as deleting the CHECK that would have caught it, and
a clamped row is indistinguishable from a real one in the training set. It is
not silently discarded either. It is quarantined: written to a separate
rejected table with the reason and the offending value intact, so it can be
counted and investigated rather than vanishing.
"""

from .. import config


# Loads the bounds for all 12 features once.
# Takes nothing; returns a dict of feature name -> spec entry.
#
# Read from shared/feature_spec.yaml rather than restated here, so this module
# cannot be the place where the agent and the server drift apart.
def load_bounds():
    spec = config.load_feature_spec()
    return {feature["name"]: feature for feature in spec["features"]}


_BOUNDS = None


# Returns the cached bounds table, loading it on first use.
# Takes nothing; returns a dict of feature name -> spec entry.
def get_bounds():
    global _BOUNDS
    if _BOUNDS is None:
        _BOUNDS = load_bounds()
    return _BOUNDS


# Checks one feature value against its spec entry.
# Takes the feature name and the value; returns a violation string, or None
# when the value is acceptable.
#
# A None value is acceptable only where the spec marks the feature nullable —
# which is how a missing ram_pct or keyboard_latency_ms reading stays distinct
# from a measured zero.
def check_value(name, value):
    spec = get_bounds().get(name)
    if spec is None:
        return f"{name} is not one of the 12 canonical features"

    if value is None:
        if spec.get("nullable"):
            return None
        return f"{name} is null but the spec does not mark it nullable"

    if spec.get("type") == "enum":
        allowed = spec.get("values", [])
        if value not in allowed:
            return f"{name}={value!r} is not one of {allowed}"
        return None

    minimum, maximum = spec.get("min"), spec.get("max")
    if minimum is not None and value < minimum:
        return f"{name}={value} is below the spec minimum of {minimum}"
    if maximum is not None and value > maximum:
        return f"{name}={value} exceeds the spec maximum of {maximum}"
    return None


# Validates a whole epoch row against Build Spec §06.
# Takes an EpochRow; returns a list of violation strings, empty when the row is
# storable.
#
# active_time_s and mouse_idle_s are checked against their lower bound only.
# §06 states an upper bound of 60 for both, but that is correct solely while
# EPOCH_LENGTH_SECONDS is 60, and §08 makes that value configurable and A/B's
# it at 30/60/120 during the pilot. Enforcing 60 here would reject valid rows
# at a 120-second epoch. This is a real §06/§08 conflict, recorded in
# PHASE_LOG for resolution before Phase 3 wires server-side validation, and is
# deliberately not decided by quietly picking one.
UPPER_BOUND_DEFERRED = {"active_time_s", "mouse_idle_s"}


def validate_epoch_row(row):
    violations = []
    checks = (
        ("click_rate_single", row.click_rate_single),
        ("click_rate_double", row.click_rate_double),
        ("scroll_px_s", row.scroll_px_s),
        ("typing_wpm", row.typing_wpm),
        ("typing_error_rate", row.typing_error_rate),
        ("ram_pct", row.ram_pct),
        ("app_category", row.app_category),
        ("app_state", row.app_state),
        ("keyboard_latency_ms", row.keyboard_latency_ms),
    )
    for name, value in checks:
        violation = check_value(name, value)
        if violation is not None:
            violations.append(violation)

    for name, value in (("active_time_s", row.active_time_s), ("mouse_idle_s", row.mouse_idle_s)):
        if value is None:
            violations.append(f"{name} is null but the spec does not mark it nullable")
        elif value < 0:
            violations.append(f"{name}={value} is below the spec minimum of 0")

    for cell in row.heatmap_grid:
        if not 0 <= int(cell) <= 99:
            violations.append(f"heatmap_grid cell {cell} is outside 0-99")

    return violations
