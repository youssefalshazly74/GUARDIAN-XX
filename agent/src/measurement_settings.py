"""The measurement settings in force for an epoch, and their hash (finding N9; Policy P09 "Measurement settings SHALL
be fixed in each released build, and environment overrides SHALL be ignored. Every stored record SHALL include a hash
of the settings used.").

Security remediation 2026-10-21 (owner decision O-1, N6/N9 proposal `sqlite_store_migration.md` section 3). The
environment-override half is in config.py (a frozen build ignores the environment for the measurement settings).
This module turns every value that changes HOW a feature is computed into one canonical JSON document and a SHA-256
of it. The collector stores the hash on every epoch row and the JSON once per distinct hash in the buffer's
`measurement_settings` table, so a hash in a row can always be read back: that is what makes it evidence rather than
a label.

Clock integrity (P09 "Records SHALL store wall-clock and monotonic time, and records where the two disagree SHALL be
flagged"): CLOCK_DRIFT_TOLERANCE_MS is the disagreement above which an epoch is flagged. 500 ms is the proposal's value
and is UNMEASURED (owner question Q10): Windows Time slews small offsets and steps large ones, and an epoch spans about
60 s. Owner decision 2026-10-22: keep 500 ms PROVISIONALLY for the development version; no empirical calibration
(a one-hour drift recording) has been done and none is claimed. The tolerance is itself part of the hash, so changing
it later is visible in the data.
"""

import hashlib
import json
import sys

SETTINGS_SCHEMA = 1
CLOCK_DRIFT_TOLERANCE_MS = 500.0


def _sha256_json(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


# The canonical text of a JSON-able value: sorted keys, no whitespace. Takes a value; returns a str.
def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


# Collects the settings in force. Takes the values a CollectorSession was built with plus the Windows wheel setting
# read for this epoch; returns a dict. Module constants and the feature spec are read here, not passed in, so a test
# cannot hand in a value the program would not use.
def build_settings(*, epoch_length_s, sample_interval_s, double_click_ms, max_key_hold_ms, screen_w, screen_h,
                   wheel_scroll_lines):
    from . import config
    from .buffer.precision import POLICY
    from .features import epoch as epoch_mod
    from .features import keystrokes
    from .hooks import app_focus
    from .hooks.event_queue import DEFAULT_MAX_EVENTS
    from .platform import protected_context

    feature_spec_sha256 = hashlib.sha256(config.FEATURE_SPEC_PATH.read_bytes()).hexdigest()
    return {
        "settings_schema": SETTINGS_SCHEMA,
        "build_kind": "frozen" if getattr(sys, "frozen", False) else "source",
        "epoch_length_s": epoch_length_s,
        "sample_interval_s": sample_interval_s,
        "double_click_ms": double_click_ms,
        "max_key_hold_ms": max_key_hold_ms,
        "screen_w": screen_w,
        "screen_h": screen_h,
        "wheel_scroll_lines": wheel_scroll_lines,
        "nominal_line_height_px": epoch_mod.NOMINAL_LINE_HEIGHT_PX,
        "wheel_pagescroll": epoch_mod.WHEEL_PAGESCROLL,
        "app_idle_threshold_s": app_focus.APP_IDLE_THRESHOLD_S,
        "event_queue_max": DEFAULT_MAX_EVENTS,
        "feature_spec_sha256": feature_spec_sha256,
        "modifier_keys_sha256": _sha256_json(sorted(keystrokes.MODIFIER_KEYS)),
        "correction_keys": sorted(epoch_mod.CORRECTION_KEYS),
        "precision_policy": dict(sorted(POLICY.items())),
        "clock_drift_tolerance_ms": CLOCK_DRIFT_TOLERANCE_MS,
        "protected_context_rules_sha256": _sha256_json({
            "password_managers": sorted(protected_context.PASSWORD_MANAGER_PROCESSES),
            "credential_prompts": sorted(protected_context.CREDENTIAL_PROMPT_PROCESSES),
            "credential_prompt_classes": sorted(protected_context.CREDENTIAL_PROMPT_WINDOW_CLASSES),
            "banking": sorted(protected_context.BANKING_PROCESSES),
        }),
    }


# The hash stored on every record. Takes a settings dict; returns (hash hex, canonical JSON).
def settings_hash(settings):
    text = canonical_json(settings)
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), text


# Wall-clock minus monotonic duration of an epoch, in ms. Takes the four boundaries; returns a float, or None when the
# wall-clock start was never observed (NULL means "not measured", never a guessed 0).
def clock_drift_ms(epoch_start_ms, epoch_end_ms, epoch_start_wall_ms, epoch_end_wall_ms):
    if epoch_start_wall_ms is None or epoch_end_wall_ms is None:
        return None
    return (epoch_end_wall_ms - epoch_start_wall_ms) - (epoch_end_ms - epoch_start_ms)


# Whether that disagreement is beyond the tolerance. Takes the drift (or None); returns 1, 0 or None.
def clock_flag(drift_ms):
    if drift_ms is None:
        return None
    return 1 if abs(drift_ms) > CLOCK_DRIFT_TOLERANCE_MS else 0
