# NEW-B5 — epoch timestamps cannot be placed in real time. Investigation + proposed design

Written 2026-10-09. Status: **SUPERSEDED BY THE IMPLEMENTATION, 2026-10-09.** The design below
was APPROVED with the user's corrections A1-A6, which override this text wherever they conflict
-- most importantly: boundaries are sampled at the REAL logical boundaries including the initial
one (§2 here would have derived the first wall start from `end - duration`, which conceals a
clock change inside the first epoch); the one synthetic boundary records NULL; queue ordering
moved to SQLite's rowid rather than to the wall clock; and `rejected_epochs` received the same
pair. What was actually built, and its measured results, are in the NEW-B5 section of
`FIX_VERIFICATION_LOG.md`; the independent review is `reviews/I_newb5_adversarial.md`. Read this
document for the reasoning, not for the final shape.

Origin: review H finding F-A, and its re-check correction of my own reasoning. Recorded as NEW-B5
in `OPEN_ITEMS.md`.

---

## 1. Current representation, and the precise thing that is missing

Every timestamp on the collection path is `time.perf_counter() * 1000`:

| Where | Line | Value |
|---|---|---|
| raw event stamps | `hooks/event_queue.py:88` | `RawEvent.t_ms` |
| foreground samples | `collector.py:470` | `sample["t_ms"]` |
| epoch end | `collector.py:556` | `epoch_end_ms` |
| epoch start | `collector.py:558-563` | the previous epoch's end, so consecutive windows abut; the nominal length is used only for a flush before any boundary existed |
| persisted | `buffer/sqlite_store.py` | `epochs.epoch_start_ms REAL NOT NULL`, `epochs.epoch_end_ms REAL NOT NULL`, `rejected_epochs.epoch_start_ms REAL NOT NULL` |

Consumers:
- **Feature maths**, all differences: `count_active_seconds` (`e.t_ms - epoch_start_ms`),
  `compute_mouse_idle_s` (`epoch_end_ms - epoch_start_ms`), key-dwell windows. These are correct
  and must not change.
- **Ordering**: `select_unsent` is `ORDER BY epoch_start_ms` "so the sync worker preserves
  chronological order, per §07's flush logic", backed by `idx_epochs_unsent(sent, epoch_start_ms)`.
- **Phase 3 upload** (does not exist yet): §02 `raw_epochs.epoch_start TIMESTAMPTZ NOT NULL`,
  `epoch_end TIMESTAMPTZ NOT NULL`.

**What is missing:** nothing persisted anywhere pairs the monotonic timeline to a wall-clock
instant. `local_sessions.started_at_ms` / `ended_at_ms` are wall clock (D12) but are *session*
boundaries recorded by the tray, not samples of the collector's monotonic clock — they cannot be
used to convert an epoch's monotonic value, because the offset between the two clocks is never
captured. So an epoch row stored today can never be converted into §02's `epoch_start`, and that is
irreversible for rows already written: the information was never captured, so it cannot be derived
later.

### A correction to a claim now in the records

Three places — `sqlite_store.py`'s dated note, a comment in `session_controller.py`, and
`R1_G2_A5_INVESTIGATION.md` §1.4 — say `perf_counter` "restarts in every process". **Measured on
this host, that is wrong.** `time.get_clock_info('perf_counter')` reports
`implementation='QueryPerformanceCounter()'`; two separate processes both returned 15100.7 s while
Windows reported 15101.2 s of uptime. It is **boot**-relative here, not process-relative.

This makes the defect narrower but still real:
- Within one boot, values are comparable across processes, so `ORDER BY epoch_start_ms` happens to
  work today.
- **Across a reboot the counter resets**, so a later boot's epochs sort *before* an earlier boot's
  unsent rows — a live ordering defect for the offline buffer the pilot depends on.
- CPython documents the reference point as **undefined** ("only the difference between the results
  of two calls is valid"), so boot-origin is an implementation detail, not a guarantee.
- Either way, no wall-clock mapping exists, which is the part that cannot be recovered afterwards.

The D12 reasoning for `local_sessions` is unaffected: those columns are the only source for §05's
`started_at` / `ended_at` and genuinely needed wall clock.

### Two existing, undefined contract slots

- §02 `raw_epochs.client_clock_offset_ms INT NOT NULL` — declared in the schema and **defined
  nowhere in the spec** (one occurrence in the whole document, in the `CREATE TABLE`). Nothing in
  the repository reads or writes it.
- §08 `MAX_CLOCK_SKEW_MS 5000` — "Batches outside this vs. server receipt time are flagged, not
  silently trusted."

These are a *client-vs-server* concern and are **not** a substitute for the anchor: they can only
be computed once the device talks to the server (Phase 3), and they record how wrong the device
clock was, not how to convert a monotonic value. The two are complementary, and NEW-B5 is the
prerequisite: without a wall-clock epoch time there is nothing for `MAX_CLOCK_SKEW_MS` to check.

---

## 2. Proposed design — per-epoch wall-clock stamps (recommended)

**Stamp each epoch with wall clock at the moment it is flushed, beside the monotonic value it
already records.** Two nullable columns; no anchor table; no re-anchoring logic.

`_flush_epoch_locked` already takes `epoch_end_ms = perf_counter()*1000` at the flush instant. It
additionally takes `time.time()*1000` at the same instant, and carries it forward exactly as
`_next_epoch_start_ms` is already carried, so wall-clock windows abut the same way monotonic ones
do:

```
epoch_end_wall_ms   = time.time() * 1000            # taken at the flush
epoch_start_wall_ms = carried from the previous flush
                      (first flush: epoch_end_wall_ms - (epoch_end_ms - epoch_start_ms))
```

Reconstruction after offline storage and delayed upload is then **no arithmetic at all** — the row
already carries the wall-clock pair. `epoch_start = epoch_start_wall_ms`, `epoch_end =
epoch_end_wall_ms`, converted to `TIMESTAMPTZ`.

### Why this rather than a session-start anchor

A session-start anchor (`captured_wall_ms`, `captured_mono_ms`, derive each epoch by offset) needs
a rule for how long the anchor stays valid, a re-anchoring schedule, a way to identify the
monotonic timeline (a boot id), and a policy for anchors invalidated by a clock step. Per-epoch
stamping dissolves every one of those questions:

| Question | Per-epoch stamps |
|---|---|
| When must the anchor be captured? | At every flush. There is no separate anchor. |
| Are more anchors needed in a long session? | No. Each epoch is independently anchored. |
| What identifies the monotonic timeline? | Nothing needs to: the two stamps are taken microseconds apart in one process, so they can never span a reboot. |
| What happens after a clock adjustment? | Only epochs flushed after it are affected, and the step is **visible**: compare `(end_wall - start_wall)` against `(end_ms - start_ms)`. A healthy row agrees to within milliseconds. |
| What happens after system sleep? | Same detection. Whether `QueryPerformanceCounter` advances across S3/S4 sleep is platform-dependent and **I have not measured it** (it would require sleeping the machine); the design does not depend on the answer, because the wall stamp is independent of it. With an anchor-based design the answer would matter a great deal. |

Cost of the per-epoch choice: a row whose window straddles a clock step has a wall-clock duration
that disagrees with its monotonic duration. That is the **honest** record — the row says what both
clocks said — and it is exactly this project's "record measurement failure rather than correct it"
rule. Whether such a row should additionally be marked is a product decision (§6 below).

### What must NOT change

`perf_counter` stays the clock for every interval: event stamps, `active_time_s`, `mouse_idle_s`,
key dwell, epoch length, re-registration gaps. A monotonic clock is immune to the NTP steps and DST
changes that would silently corrupt those numbers, and they are the measurements this project
exists to make accurately. **This proposal adds information; it changes no existing value.**

---

## 3. Pause / Resume, multiple sessions, crash, restart, sleep, clock changes

| Case | Behaviour under the proposal |
|---|---|
| **Pause → Resume** | `start()` resets `_next_epoch_start_ms` today; the wall counterpart is reset in the same place, so the paused gap does not appear as one enormous epoch. Symmetric with the existing logic — and the existing reset is already load-bearing (the 900180 ms dwell bug, §07's 2026-09-06 dated note). |
| **Multiple sessions** | Each row already carries `session_id` and now carries its own stamps. No cross-session arithmetic. |
| **Crash / kill / power loss** | Rows already flushed keep their stamps. The in-flight partial epoch is lost exactly as it is today — unchanged. |
| **Restart / reboot** | The ordering defect is fixed: ordering moves to the wall-clock column, which is comparable across boots. This is the one behavioural improvement beyond "information preserved". |
| **System sleep** | Detectable as a monotonic/wall disagreement; no design dependency (see §2). |
| **System-clock change (NTP, DST, manual)** | Affects only epochs flushed afterwards. Visible as a per-row disagreement. Never silently corrected. DST is irrelevant if the stored value is Unix epoch milliseconds (UTC), which it is. |
| **Device clock simply wrong** (hours off, e.g. a flat CMOS battery) | Not detectable on the device at all. Every stamp is wrong by the same offset. This is what §02's `client_clock_offset_ms` and §08's `MAX_CLOCK_SKEW_MS` exist for, at upload. Worth stating plainly: **the anchor makes epochs placeable in time; it cannot make a wrong device clock right.** |

---

## 4. Legacy rows, without fabricating anything

New columns are **nullable**. A row written before the change gets `NULL`, which says "this was
never captured" — the only truthful value. Nothing is back-filled, interpolated from
`local_sessions`, or defaulted to a plausible time.

Consequence to rule on: §02's `epoch_start` is `NOT NULL`, so a `NULL`-stamped row **cannot be
uploaded**. Options are to exclude such rows from upload, or to drop them with an explicit
`dropped_reason` (the existing mechanism). In practice every local row today is Phase 2
development data that was never going to be sent, but that must be checked against the actual
buffers rather than assumed. Product decision, §6.

---

## 5. Schema, migration, compatibility — and the minimal safe boundary

```sql
ALTER TABLE epochs ADD COLUMN epoch_start_wall_ms REAL;   -- nullable
ALTER TABLE epochs ADD COLUMN epoch_end_wall_ms   REAL;   -- nullable
```
Additive and nullable, so an older buffer opens unchanged and a newer agent reading an older
buffer sees `NULL`. It follows the existing `_ensure_local_sessions_table` migration idiom,
including the narrowed `except` that G-1 hardened — a locked or read-only buffer must surface as
itself, not later as "no such column". `rejected_epochs` gets the same treatment only if the user
wants quarantined rows placeable in time too (§6).

Ordering: `select_unsent` and `idx_epochs_unsent` move to the wall column, with a documented
tie-break on the monotonic column so same-millisecond rows stay deterministically ordered.

### Minimal safe boundary — deliberately keeping the feature maths out

The stamps do **not** need to pass through `build_epoch`. The collector can hand them straight to
`insert_epoch`, so:

| File | Change | Frozen-baseline impact |
|---|---|---|
| `agent/src/collector.py` | capture + carry the two wall values; reset on `start()`; pass to the insert | Already changed in R1 (hash `1534925f95377c`); needs the Phase 0/1 subset again |
| `agent/src/buffer/sqlite_store.py` | 2 columns, migration, insert signature, ordering | Already changed in R1 |
| `agent/src/features/epoch.py` | **untouched** | the feature-maths module stays out of it entirely |
| `shared/feature_spec.yaml` | **untouched** | these are metadata, not features; the §20 protected hash `ea3af68f190e` is preserved |
| `agent/tools/phase1_profile.py`, `phase0_sensor_validation.py` | **untouched** | §20 protected hashes preserved |
| `build_spec.html` | a dated note in §02 defining the local columns, and recording that `client_clock_offset_ms` is currently undefined | spec-and-code-in-one-edit rule |

Keeping `EpochRow` and `features/epoch.py` unchanged is the single biggest risk reduction available
here, and it is why I recommend this shape over threading the values through the epoch builder.

---

## 6. Assumptions and unresolved product decisions

1. **Legacy rows** — exclude from upload, or drop with a reason? (§4)
2. **Clock-step rows** — leave the disagreement implicit in the two column pairs, or mark them? I
   recommend **not** reusing `sensor_integrity_flag`: §07 defines it for three specific sensor
   reconciliations, and overloading it would make flagged rows mean two different things in the one
   table a model trains on.
3. **`rejected_epochs`** — stamp quarantined rows too? Cheap, and it keeps quarantine evidence
   placeable in time.
4. **`client_clock_offset_ms`** — its semantics are undefined in the spec. Defining it is Phase 3
   work, but the definition should be written while this is fresh.
5. **Assumed, not verified:** that every local buffer currently holding rows is development data.
   To be checked against the real `~/.guardianx` and the VM before any upload path exists.
6. **Not measured:** whether QPC advances across S3/S4 sleep on the target hardware. The design is
   insensitive to it; an anchor-based design would not be.

---

## 7. Verification plan if approved

- Requirement-first tests, run before the fix to prove they fail: a flushed epoch carries a
  wall-clock pair within tolerance of `time.time()` at flush; consecutive epochs abut in wall clock
  as they do in monotonic; Pause/Resume does not produce a giant wall-clock window; a simulated
  clock step shows up as a monotonic/wall disagreement and is not corrected; legacy rows read back
  `NULL` and are never fabricated; a migration on a pre-change buffer succeeds, and on a
  locked/read-only buffer surfaces its real cause (the G-1 pattern); ordering is correct across a
  simulated boot reset.
- **Phase 0/1 deterministic regression subset** (currently 440) after every `collector.py` touch,
  per D10's standing condition.
- Full suite (currently 626) plus the new tests.
- Mutation battery extended: dropping either column, stamping both from the same carried value,
  forgetting the Pause reset, back-filling `NULL`, reverting the ordering change.
- Independent verifier, attacking: clock steps mid-epoch, sleep, Pause/Resume, reboot ordering,
  migration on legacy and read-only buffers, and whether any monotonic interval value changed.
- Explicit check that `shared/feature_spec.yaml` and both gate tools keep their §20 hashes, and
  that no feature value in the Phase 0/1 subset moved.

## 8. Recommendation

Implement the per-epoch wall-clock stamps (§2) with the boundary in §5 — two nullable columns, two
files, no change to the feature maths, no change to any monotonic value. It is the smallest change
that preserves information which is otherwise lost forever, and it removes the reboot ordering
defect as a side effect.

**It should be done before any real participant data is collected**, because an epoch stored
without a stamp can never be placed in time afterwards. It is not urgent relative to the VM run
(§VM), which touches entirely different files.
