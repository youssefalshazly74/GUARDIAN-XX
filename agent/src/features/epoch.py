"""Epoch aggregation — turning raw events into one row of 12 features.

This is where Phase 0's functions get used for real. It reads the events the
hooks enqueued during one EPOCH_LENGTH_SECONDS window, computes every feature
in Build Spec §06, runs §07's reconciliation checks, and produces exactly one
row. Nothing here touches the OS or the network.

THE RULE THAT SHAPES THIS FILE: a feature value is never written without the
reconciliation that says whether the events behind it were complete. §07 is
explicit that an undercounted feature "looks completely valid — a low but
plausible number", so every counted feature is checked against the raw count
the hook thread recorded independently, and any mismatch sets
sensor_integrity_flag rather than being smoothed over.

TWO SPEC GAPS, DECIDED HERE AND FLAGGED RATHER THAN BURIED
-----------------------------------------------------------
1. WPM's denominator. §07 defines compute_wpm(keystrokes, active_seconds) and
   §06 separately defines active_time_s as "seconds within the epoch with any
   input event". Those are not stated to be the same quantity, and treating
   them as one has a large effect: a participant who types 60 characters in 12
   seconds while their mouse drifts for the rest of the minute would score 12
   WPM instead of 60, because mouse movement inflated the denominator. That is
   not words per minute of typing. So active_time_s is computed over ALL input
   (it is its own §06 feature and keeps its definition), while WPM uses
   keyboard-active seconds. Phase 0's fixtures cannot distinguish the two —
   during pure typing they coincide — which is exactly why it needs saying.

2. What feeds heatmap_grid. §07's loop says "for event in interactions" without
   defining which events count. Clicks are unambiguously interactions;
   movement is mostly traversal between them. Clicks only, via
   HEATMAP_SOURCE_CLICKS_ONLY below, so the decision is recorded in one
   reviewable place rather than as scattered logic. Decided by the user
   2026-09-06: clicks only, and Phase 0's R3 stays clicks-only to match.
   That constant is NOT a toggle — see its definition below.
"""

from dataclasses import dataclass, field

from ..hooks.app_focus import APP_IDLE_THRESHOLD_S, CATEGORY_OTHER, VALID_CATEGORIES
from ..hooks.event_queue import KIND_CLICK, KIND_KEY, KIND_MOVE, KIND_SCROLL
from .click_classify import ClickEvent, classify_clicks_with_integrity
from .heatmap import build_heatmap_grid
from .integrity import check_auto_repeat_accounting, evaluate_epoch_integrity
from .keystrokes import (
    KeyEvent,
    compute_keyboard_latency_ms,
    mean_dwell_of,
    typing_presses_only,
    normalize_key_name,
    count_character_keydowns,
    count_keydowns,
    exclude_auto_repeat_with_count,
    find_key_press_pairs,
)
from .wpm import compute_wpm

# Keys counted as corrections for typing_error_rate (Build Spec §06:
# "(backspace + delete presses) ÷ total keystrokes").
CORRECTION_KEYS = frozenset({"backspace", "delete"})

# See gap 2 in the module docstring. Clicks only.
#
# This records a scope decision; it is NOT a supported toggle, and build_epoch
# refuses a False value rather than acting on it. Build Spec §07, dated note
# 2026-09-06.
HEATMAP_SOURCE_CLICKS_ONLY = True

# Build Spec §06 gives scroll_px_s in pixels per second, but the OS reports
# wheel movement in NOTCHES, not pixels — there is no pixel figure available at
# the hook layer, and how far one notch scrolls is decided by the application
# doing the scrolling. This converts notches to a nominal pixel distance using
# the participant's real Windows "lines per notch" setting multiplied by a
# nominal line height. FLAGGED: the line height is an assumption, not a
# measurement, and it scales every scroll_px_s value in the dataset. It is a
# single named constant so it can be changed in one place if the user decides
# differently.
NOMINAL_LINE_HEIGHT_PX = 20
DEFAULT_WHEEL_SCROLL_LINES = 3

# Windows returns this from SPI_GETWHEELSCROLLLINES when the participant has
# set the wheel to "one screen at a time" rather than a number of lines. It is
# a SENTINEL, not a count. Multiplied through as if it were a count it produced
# scroll_px_s of about 28.6 BILLION px/s from a single notch -- and
# feature_spec gives scroll_px_s `max: null`, so bounds validation could not
# quarantine it and the row shipped unflagged with sensor_integrity_flag false.
# Measured by the §0.6 reviewer, 2026-09-07. Build Spec §06 dated note.
WHEEL_PAGESCROLL = 0xFFFFFFFF


# One epoch's worth of features — the agent-side shape of a raw_epochs row.
# session_id, participant_id and batch_id are attached later by the buffer and
# sync layers; this dataclass holds only what the sensor actually measured.
@dataclass
class EpochRow:
    epoch_start_ms: float
    epoch_end_ms: float
    click_rate_single: int = 0
    click_rate_double: int = 0
    scroll_px_s: float = 0.0
    typing_wpm: float = 0.0
    typing_error_rate: float = 0.0
    active_time_s: float = 0.0
    ram_pct: float = None
    app_category: str = CATEGORY_OTHER
    app_state: str = "idle"
    keyboard_latency_ms: float = None
    mouse_idle_s: float = 0.0
    heatmap_grid: dict = field(default_factory=dict)
    sensor_integrity_flag: bool = False
    integrity_reasons: list = field(default_factory=list)
    # Diagnostic only, not a raw_epochs column: how many pointer positions fell
    # outside the primary monitor. Deliberately NOT an integrity failure — see
    # build_epoch().
    off_screen_points: int = 0
    # Diagnostic only, not a raw_epochs column: key-downs still held when this
    # epoch ended, for the collector to hand to the next one so a press that
    # spans the boundary is counted once, with its true dwell, in the epoch
    # where it completed. Holds KeyEvent objects, which are not JSON
    # serialisable — sqlite_store.insert_rejected() excludes it for that
    # reason, alongside integrity_reasons.
    keys_still_held: dict = field(default_factory=dict)


# Splits a raw event list into per-kind lists.
# Takes RawEvents; returns a dict of kind -> list of events, every kind present
# even when empty so callers never need a .get() with a default.
def partition_events(events):
    buckets = {KIND_KEY: [], KIND_CLICK: [], KIND_SCROLL: [], KIND_MOVE: []}
    for event in events:
        if event.kind in buckets:
            buckets[event.kind].append(event)
    return buckets


# Converts raw keyboard events into KeyEvent objects for the feature layer.
# Takes RawEvents of kind 'key'; returns a list of KeyEvent in capture order.
def to_key_events(raw_key_events):
    events = []
    for e in raw_key_events:
        # Ctrl+letter arrives down as a control character and up as the letter;
        # normalising here is what lets the two halves of one physical press
        # pair at all. See normalize_key_name() and Build Spec §07, 2026-09-05.
        name, is_chord = normalize_key_name(e.payload["key"])
        events.append(
            KeyEvent(seq=e.seq, t_ms=e.t_ms, key=name,
                     is_down=e.payload["is_down"], is_chord=is_chord)
        )
    return events


# Converts raw click-DOWN events into ClickEvent objects.
# Takes RawEvents of kind 'click'; returns a list of ClickEvent in capture
# order. Button releases are excluded: a double click is defined by presses.
def to_click_events(raw_click_events):
    return [
        ClickEvent(
            seq=e.seq,
            t_ms=e.t_ms,
            x_px=e.payload["x_px"],
            y_px=e.payload["y_px"],
            button=e.payload["button"],
        )
        for e in raw_click_events
        if e.payload["is_down"]
    ]


# Counts the distinct whole seconds of an epoch containing at least one event.
# Takes the events to consider and the epoch start in ms; returns a float
# number of seconds.
#
# Bucketing by whole second is what Build Spec §06's "seconds within the epoch
# with any input event" describes. The result is bounded by the epoch length by
# construction — there is no clamp, because there is nothing to clamp.
def count_active_seconds(events, epoch_start_ms):
    return float(len({int((e.t_ms - epoch_start_ms) / 1000.0) for e in events}))


# Computes typing_error_rate.
# Takes an auto-repeat-free key event list; returns a float in 0..1.
#
# Zero keystrokes gives 0.0: no typing means no errors, and it keeps the value
# inside §06's 0-1 bound rather than producing a division by zero.
def compute_typing_error_rate(filtered_key_events):
    total = count_keydowns(filtered_key_events)
    if total == 0:
        return 0.0
    corrections = sum(
        1 for e in filtered_key_events if e.is_down and e.key in CORRECTION_KEYS
    )
    return corrections / total


# Returns the Windows "lines scrolled per wheel notch" setting.
# Takes nothing; returns an int, falling back to the Windows default of 3 when
# the setting cannot be read.
def get_wheel_scroll_lines():
    import ctypes

    SPI_GETWHEELSCROLLLINES = 0x0068
    try:
        lines = ctypes.c_uint()
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETWHEELSCROLLLINES, 0, ctypes.byref(lines), 0
        )
        if ok and lines.value > 0:
            return int(lines.value)
    except (AttributeError, OSError):
        pass
    return DEFAULT_WHEEL_SCROLL_LINES


# Computes scroll_px_s.
# Takes the raw scroll events, the active seconds and the lines-per-notch
# setting; returns a float in pixels per second.
#
# Returns 0.0 when nothing was active, rather than dividing by zero.
def compute_scroll_px_s(raw_scroll_events, active_seconds, wheel_scroll_lines,
                        screen_height_px=None):
    if active_seconds <= 0:
        return 0.0
    notches = sum(
        abs(e.payload["dx"]) + abs(e.payload["dy"]) for e in raw_scroll_events
    )
    pixels = notches * pixels_per_notch(wheel_scroll_lines, screen_height_px)
    return pixels / active_seconds


# Converts one wheel notch to a nominal pixel distance.
# Takes the lines-per-notch setting and an optional screen height; returns a
# float number of pixels.
#
# Two settings exist, and only one of them is a line count. When the wheel is
# set to "one screen at a time" Windows reports WHEEL_PAGESCROLL, which is
# 0xFFFFFFFF and means exactly what it says: one notch scrolls one screen. That
# is the participant's screen height, so that is what a notch is worth. The
# alternative -- treating the sentinel as a line count -- is what produced
# ~28.6 billion px/s, and the alternative of falling back to the 3-line default
# would silently record a page-scrolling participant as a line-scrolling one.
def pixels_per_notch(wheel_scroll_lines, screen_height_px=None):
    if wheel_scroll_lines == WHEEL_PAGESCROLL:
        if screen_height_px is None:
            from ..platform.dpi import get_physical_screen_size

            screen_height_px = get_physical_screen_size()[1]
        return float(screen_height_px)
    return float(wheel_scroll_lines * NOMINAL_LINE_HEIGHT_PX)


# Computes mouse_idle_s: the longest run with no pointer movement.
# Takes the raw movement events and the epoch start/end in ms; returns a float
# number of seconds.
#
# The epoch boundaries count as gap edges, which matters for the two cases that
# would otherwise be wrong: no movement at all is a gap of the whole epoch (not
# zero), and movement that stops halfway through has its trailing silence
# counted (not ignored because no later event bounds it).
def compute_mouse_idle_s(raw_move_events, epoch_start_ms, epoch_end_ms):
    epoch_length_s = (epoch_end_ms - epoch_start_ms) / 1000.0
    if not raw_move_events:
        return max(0.0, epoch_length_s)

    timestamps = [e.t_ms for e in raw_move_events]
    longest_ms = timestamps[0] - epoch_start_ms
    for earlier, later in zip(timestamps, timestamps[1:]):
        longest_ms = max(longest_ms, later - earlier)
    longest_ms = max(longest_ms, epoch_end_ms - timestamps[-1])
    return max(0.0, longest_ms / 1000.0)


# Reduces the foreground samples to one ram_pct value.
# Takes the sample dicts; returns a float percentage, or None when no sample
# produced a reading.
#
# Averaged across samples per Build Spec §07 point 4, never a single snapshot.
# None rather than 0.0 when nothing was measurable, so the nullable column
# records "not measured" instead of a false zero.
def average_ram_pct(samples):
    values = [s["ram_pct"] for s in samples if s.get("ram_pct") is not None]
    if not values:
        return None
    return sum(values) / len(values)


# Reduces the foreground samples to one app_category.
# Takes the sample dicts; returns one of Build Spec §06's five categories.
# Plurality across the epoch per §07 point 4; 'other' when there are no samples.
def plurality_app_category(samples):
    if not samples:
        return CATEGORY_OTHER
    counts = {}
    for sample in samples:
        category = sample.get("category", CATEGORY_OTHER)
        counts[category] = counts.get(category, 0) + 1
    winner = max(counts, key=lambda c: (counts[c], c))
    return winner if winner in VALID_CATEGORIES else CATEGORY_OTHER


# Determines app_state across the epoch.
# Takes the sample dicts, the input event timestamps in ms and the epoch start;
# returns 'active' or 'idle'.
#
# Build Spec §06: idle if there was no input for more than
# APP_IDLE_THRESHOLD_S while this app was foreground. Evaluated per sample and
# reduced by plurality, matching how app_category is handled — a single check
# at one instant would label a whole minute from one moment.
def determine_app_state(samples, input_timestamps_ms):
    if not samples:
        return "idle"
    threshold_ms = APP_IDLE_THRESHOLD_S * 1000.0
    active_samples = 0
    for sample in samples:
        sample_t = sample.get("t_ms")
        if sample_t is None:
            continue
        recent = any(0 <= sample_t - t <= threshold_ms for t in input_timestamps_ms)
        if recent:
            active_samples += 1
    return "active" if active_samples * 2 > len(samples) else "idle"


# Builds one epoch row from raw events and foreground samples.
# Takes the drained RawEvents, the hook-side counts dict, the foreground
# samples, the epoch start/end in ms, the double-click threshold, the screen
# size, and optionally the sequence number this epoch should begin at.
# Returns an EpochRow.
#
# This is the only place an EpochRow is constructed, so there is no path that
# writes features without also running the integrity evaluation.
def build_epoch(
    events,
    hook_counts,
    samples,
    epoch_start_ms,
    epoch_end_ms,
    double_click_ms,
    screen_w,
    screen_h,
    expected_first_seq=None,
    carried_key_downs=None,
    max_key_hold_ms=None,
):
    buckets = partition_events(events)
    anomalies = []

    key_events = to_key_events(buckets[KIND_KEY])
    # The keys still down when the previous epoch ended are already held, so
    # their continuing auto-repeat must be recognised as repeat rather than
    # promoted to a fresh key-down. Same carried state the pairing uses.
    filtered_keys, auto_repeats_removed = exclude_auto_repeat_with_count(
        key_events, held_keys=set(carried_key_downs or {})
    )
    clicks = to_click_events(buckets[KIND_CLICK])

    # Input events for active_time_s: everything the participant did.
    input_events = (
        buckets[KIND_KEY] + buckets[KIND_CLICK] + buckets[KIND_SCROLL] + buckets[KIND_MOVE]
    )
    active_time_s = count_active_seconds(input_events, epoch_start_ms)

    # WPM's denominator is keyboard-active seconds, not all-input seconds.
    # See gap 1 in the module docstring.
    typing_active_s = count_active_seconds(buckets[KIND_KEY], epoch_start_ms)

    singles, doubles, click_anomalies = classify_clicks_with_integrity(clicks, double_click_ms)
    anomalies.extend(click_anomalies)

    # A press spanning the epoch boundary is carried rather than flagged — see
    # find_key_press_pairs(). A key held longer than one whole epoch is not
    # typing, it is a lost key-up, and that still flags.
    #
    # The bound is the CONFIGURED epoch length, which the caller supplies, not
    # this window's own duration. A partial flush — the one stop() performs —
    # produces a window of a few milliseconds, and measuring against that would
    # report every carried key as a lost key-up on the way out. Falling back to
    # the window duration keeps the direct callers in the tests honest.
    presses, key_anomalies, keys_still_held = find_key_press_pairs(
        filtered_keys,
        carried_downs=carried_key_downs,
        window_end_ms=epoch_end_ms,
        max_hold_ms=(
            max_key_hold_ms if max_key_hold_ms is not None else epoch_end_ms - epoch_start_ms
        ),
    )
    anomalies.extend(key_anomalies)

    # The False branch of this constant is not implemented, and must fail loudly
    # rather than quietly. Measured 2026-09-06 by execution: with the flag set
    # False, four unambiguous corner clicks produced heatmap_grid = {},
    # sensor_integrity_flag = False and an empty anomaly list — an empty heatmap
    # for every epoch of the study with nothing anywhere reporting it. A reader
    # of the old one-line conditional would reasonably expect False to mean
    # "clicks plus movement"; it meant "no heatmap at all". Adding movement
    # means writing the movement path and its Phase 0 coverage, not changing a
    # constant. Build Spec §07, dated note 2026-09-06.
    if not HEATMAP_SOURCE_CLICKS_ONLY:
        raise NotImplementedError(
            "HEATMAP_SOURCE_CLICKS_ONLY is False, but no movement-inclusive "
            "heatmap path exists. This constant records a scope decision "
            "(Build Spec §07, 2026-09-06); it is not a supported toggle. "
            "Setting it False previously produced an empty heatmap_grid for "
            "every epoch, unflagged."
        )
    heatmap_points = [(c.x_px, c.y_px) for c in clicks]
    heatmap_grid, heatmap_anomalies = build_heatmap_grid(heatmap_points, screen_w, screen_h)

    # Off-screen points are NOT fed into the integrity evaluation, deliberately.
    # A participant with a second monitor produces them constantly: the hooks
    # report virtual-desktop coordinates while screen_w/screen_h describe the
    # primary monitor only, so every click on the external display lands
    # outside those bounds. Treating that as a sensor fault would flag most of
    # a dual-monitor participant's epochs and exclude them from analytics and
    # training — punishing a normal hardware setup for a fault that did not
    # occur. sensor_integrity_flag means "events were lost or miscounted", and
    # a click on another monitor is neither. The count is kept for diagnosis.
    #
    # OPEN QUESTION for the user, recorded in PHASE_LOG: should the 10x10 grid
    # cover the primary monitor (current behaviour, matching §06's singular
    # "screen") or the whole virtual desktop? The second makes the cells mean
    # different things for participants with different monitor counts, which
    # cuts against Agent Briefing §4's comparability requirement. Not decided
    # here.

    # A bounded queue that overflowed dropped real events.
    #
    # This comment used to claim the sequence-gap check "will see it too". That
    # is FALSE for a tail drop, and was measured: 20 clicks into a queue
    # bounded at 4 drops 16 and leaves the surviving sequence numbers [0,1,2,3]
    # — contiguous, no gap to see. A drop in the middle of a window does leave
    # a hole; a drop at the end of one does not, and surfaces (if at all) one
    # epoch later, attributed to the wrong epoch.
    #
    # So this is not a redundant restatement of the gap check. Since the
    # 2026-09-06 counter hoist (§07 note) it is one of two independent
    # witnesses to hook-level loss — this anomaly names the cause, and §07
    # step 3's reconciliation now fails as well because the raw counts include
    # dropped events. Both must fire; neither replaces the other.
    dropped = hook_counts.get("dropped", 0)
    if dropped:
        anomalies.append(f"event queue overflowed: {dropped} event(s) dropped at the hook")

    # The auto-repeat half of Build Spec §07 step 3's keystroke reconciliation:
    # raw key-downs minus the repeats the filter removed must equal what survived
    # the filter. The loss half -- the hook's count against the drained count --
    # is check_keystroke_reconciliation(), inside evaluate_epoch_integrity()
    # below. §07 dated note, 2026-09-14.
    anomalies.extend(
        check_auto_repeat_accounting(
            count_keydowns(key_events), auto_repeats_removed, count_keydowns(filtered_keys)
        )
    )

    integrity = evaluate_epoch_integrity(
        seqs=[e.seq for e in events],
        # Subscripted, not .get()-with-a-fallback. These two used to default to
        # `len(clicks)` and `count_keydowns(key_events)` -- and the second was
        # character-identical to `computed_from_count` on the line below it, so
        # a caller that omitted hook_counts silently turned §07's reconciliation
        # into `X == X` and disarmed the check entirely. drain() always supplies
        # both keys, so a KeyError here means a caller that cannot be reconciled
        # at all, and failing loudly is the honest behaviour.
        #
        # `dropped` above still defaults to 0 deliberately: a missing key there
        # under-reports drops but cannot make a check pass that should fail.
        raw_click_count=hook_counts["clicks"],
        singles=singles,
        doubles=doubles,
        captured_keydown_count=hook_counts["key_downs"],
        computed_from_count=count_keydowns(key_events),
        expected_first_seq=expected_first_seq,
        feature_anomalies=anomalies,
    )

    return EpochRow(
        off_screen_points=len(heatmap_anomalies),
        keys_still_held=keys_still_held,
        epoch_start_ms=epoch_start_ms,
        epoch_end_ms=epoch_end_ms,
        click_rate_single=singles,
        click_rate_double=doubles,
        scroll_px_s=compute_scroll_px_s(
            buckets[KIND_SCROLL], active_time_s, get_wheel_scroll_lines()
        ),
        # Ctrl+letter chords are excluded from the numerator per Build Spec
        # §06's note of 2026-09-05: a chord is a command, not a typed
        # character. compute_wpm() itself is a direct transcription of §07's
        # formula and is deliberately left alone — the change is what is fed
        # to it, not the arithmetic. Chords remain keystrokes everywhere a
        # keystroke is counted, typing_error_rate's denominator included.
        typing_wpm=compute_wpm(
            [e.key for e in filtered_keys if e.is_down and not e.is_chord],
            typing_active_s,
        ),
        typing_error_rate=compute_typing_error_rate(filtered_keys),
        active_time_s=active_time_s,
        ram_pct=average_ram_pct(samples),
        app_category=plurality_app_category(samples),
        app_state=determine_app_state(samples, [e.t_ms for e in input_events]),
        # None, not 0.0, when nothing was typed: §02 makes this column nullable
        # and a false zero would drag session_summary's average toward zero.
        # TYPING presses only -- modifiers and Ctrl+letter commands excluded
        # (Build Spec §06, dated note 2026-09-07). An epoch of nothing but
        # shortcuts therefore reports NULL, not 0.0: no typing happened, so no
        # typing latency was measured, and a false zero would drag
        # session_summary.avg_keyboard_latency_ms down while NULL is excluded
        # from SQL AVG().
        keyboard_latency_ms=(
            mean_dwell_of(typing_presses_only(presses))
            if typing_presses_only(presses) else None
        ),
        mouse_idle_s=compute_mouse_idle_s(buckets[KIND_MOVE], epoch_start_ms, epoch_end_ms),
        heatmap_grid=heatmap_grid,
        sensor_integrity_flag=integrity.flag,
        integrity_reasons=integrity.reasons,
    )
