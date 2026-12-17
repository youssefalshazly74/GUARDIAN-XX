# GuardianX — Master Engineering Handoff

**Written:** 2026-10-08, by the outgoing owner (previous Claude Code session).
**Updated:** 2026-10-09 by the incoming principal engineer — see the dated **UPDATE 2026-10-09** section immediately below, which supersedes §0, §1, §14, §20's hashes, §28 and §34. The original text is preserved unchanged beneath it.
**For:** the incoming principal engineer (a new Claude Code session with none of the old conversation).
**Status of this document:** reconstructed from the repository as it exists at the time of writing,
cross-checked against the current source, tests, `.claude/phase2/` state, forensic evidence and the
independent-verifier reports. Where something could not be verified it says so. Statuses use only:
PROVEN · PARTIALLY PROVEN · UNPROVEN · HYPOTHESIS · VERIFIED SOLVED · FIXED — AWAITING VM/HUMAN
VERIFICATION · OPEN · DEFERRED · DECISION REQUIRED.

Repository root (non-ASCII path — quote it everywhere):
`C:\أشيائي\Graduation_Project\Data Collection Final System`

---

---

# ■ UPDATE 2026-10-09 — READ THIS BEFORE ANYTHING BELOW IT

Appended by the incoming principal engineer (the session that took ownership on 2026-10-08 and
worked through 2026-10-09). **The body of this document below is preserved exactly as the previous
owner wrote it**, because it is the record of what was known then. Where it now disagrees with
reality, this section wins. Nothing below has been silently rewritten; the sections this section
supersedes are listed in §U-10, and each carries a pointer back here.

**Verified by me, in this session, by re-running — not carried forward from a report:**

| | Value | How |
|---|---|---|
| Full suite | **653 passed**, 0 failed, 4 pre-existing warnings | re-run 2026-10-09 (Appendix C no-hook plugin, fake HOME) |
| "Phase 0/1 subset" | **440 passed** | re-run 2026-10-09 — see the caveat in §U-8, this subset is **not canonically defined anywhere** |
| Mutation battery | **71/71 caught** | re-run 2026-10-09; every file restored to its pre-mutation SHA-256 |
| `__pycache__` under the repo | **0** | re-checked after every run |
| Commits | **none** — `master` has no commits | `git log` |

The suite was 528 when this document was written. It is 653 now.

---

## U-1. Where the project actually is

Phase 0 CLOSED · Phase 1 CLOSED · **Phase 2 IN PROGRESS, NOT CLOSED.** Nothing in this update
closes it. No release has happened, no release candidate exists, and no human-operated acceptance
has been performed.

Two work packages completed since this document was written, both host-verified by independent
adversarial review:

- **R1 = G-2 + NEW-A5** — approved by the user with the exact approval phrase on 2026-10-08.
- **NEW-B5** — approved by the user with corrections A1–A6 on 2026-10-09.

**The agreed sequence from here (the user's own ordering, 2026-10-09):** finish the remaining
technical work → resolve the architecture/UX decisions (D5, then the UX gates) → implement the
approved participant experience → complete source-level QA → build a release candidate → conduct VM
acceptance **and** the live performance gate → *then* make the release decision. The release
decision is last, and it is the user's.

**The immediate next milestone** is in §U-9.

---

## U-2. R1 — G-2 + NEW-A5: implemented and host-verified

Design and runtime proof: `.claude/phase2/R1_G2_A5_INVESTIGATION.md` (plus its dated correction at
the end). Fix record: the R1 sections of `.claude/phase2/FIX_VERIFICATION_LOG.md`. Independent
review: `.claude/phase2/reviews/H_r1_adversarial.md`.

**G-2 was PROVEN AT RUNTIME first** (this document had it as inferred-from-code only). With
`store.start_local_session` raising: no exception escaped, `_dispatcher` returned 0, no message box,
and `agent.log` was never even created. Two further defects were found the same way, neither in this
document: a **live OS keyboard hook** left installed while `is_running()` reported False after a
partial `CollectorSession.start()` (no epoch thread draining the bounded queue, and `stop()` unable
to clear it); and **Resume on an `ended` row writing epochs into a finished session**.

**The fix** is a UI-agnostic action layer, `agent/src/session_controller.py`, with `ui/tray.py` as a
thin adapter over it — deliberately not inside the pystray callbacks, so whatever D5 chooses can
drive the same actions with the same guarantees. Three guarantees, each mutation-checked: every
failure is logged **and** shown; transitions are transactional; state is re-derived from the buffer
before every action and the repaint runs in a `finally`.

**NEW-A5 was PROVEN AT RUNTIME** from the preserved VM evidence, reconciled across two independent
files: uninstall 01:01:05 → reinstall 01:01:21 → `enrolled=True` at 01:03:11, straight to the tray
with no consent shown. The deeper finding was worse than the ticket: **consent was recorded nowhere
on the device at all.** `consent_version` and `agreed_at` — both `NOT NULL` in §02's
`consent_records` — existed in no file, so Agent Briefing §4's one test-worthy invariant was
enforced by proxy through a flag that survives an uninstall.

**The fix (decision D8, "option 2a")** binds consent validity to the installation while preserving
participant data: Setup writes a fresh `install_id.txt` per run (`[Code] CurStepChanged`,
`ssPostInstall`), `[UninstallDelete]` removes it, `agent/src/platform/install_id.py` reads it,
`agent/src/consent_gate.py` stores and evaluates the three facts and fails closed on each of D9's
triggers, `review.py` records them at Review→Confirm and no earlier, `main.py` gates startup, and
`agent/src/ui/onboarding/reconsent.py` shows the **existing** `ConsentScreen` alone so an enrolled
participant can agree again. Without that last piece the gate would have bricked the application.

**Four correction rounds followed review H**, which found one MATERIAL defect I had missed: a race
between Resume and the collector's own Ruling A shutdown. Its re-check then showed my first fix was
incomplete, and the final fix needed `collector.py` after all. `collector.py` has therefore had
**four** changes rather than D10's two; each is recorded with the defect that forced it, and the
Phase 0/1 subset was re-run after every one.

---

## U-3. NEW-B5 — wall-clock epoch stamps: implemented and host-verified

Reasoning: `.claude/phase2/NEW_B5_PROPOSAL.md` (now marked SUPERSEDED BY THE IMPLEMENTATION — read
it for the reasoning, not the final shape). What was built: the NEW-B5 sections of
`FIX_VERIFICATION_LOG.md`. Independent review: `.claude/phase2/reviews/I_newb5_adversarial.md`.

**The defect.** Every timestamp on the collection path is `perf_counter()*1000` — correct, because
every feature built from them is a *difference* and a monotonic clock is immune to NTP steps and
DST. But nothing persisted anywhere paired that timeline to a wall-clock instant, so no epoch could
ever become §02's `raw_epochs.epoch_start TIMESTAMPTZ NOT NULL`. Stage 1 buffers offline, so the
local row is the only source. **Rows written before this change can never be placed in time.**

**A measured correction to this document.** §1.4 of `R1_G2_A5_INVESTIGATION.md` and two source
comments said `perf_counter` "restarts per process". It does not on this platform:
`time.get_clock_info('perf_counter')` reports `QueryPerformanceCounter()`, and two separate
processes both returned 15100.7 s while Windows reported 15101.2 s of uptime — it is **boot**
relative. Comparable across processes within one boot; **resets across a reboot**, which is the real
ordering defect. CPython documents the reference point as *undefined*, so boot-origin is an
implementation detail, not a guarantee. The source comments were corrected; the investigation record
received a dated note rather than a rewrite.

### The A1–A6 corrections, and the final design

The user's corrections override the proposal wherever they conflict. They changed it materially:

| | Approved correction | Why it mattered |
|---|---|---|
| **A1** | keep `perf_counter` for every interval; add wall clock as **UTC Unix epoch milliseconds**, never a local-time string | the intervals are the measurement |
| **A2** | sample paired readings at the **real** logical boundaries, including the initial one | the proposal would have derived the first wall start as `end − duration`, which **conceals a clock change inside the first epoch** |
| **A3** | additive nullable migration, idempotent, real cause surfaced for locked/read-only, index redirection done properly | a half-applied migration must converge, not skip |
| **A4** | separate event time from **queue order**; reuse a persistent insertion sequence | a backward clock change must not reorder pending uploads |
| **A5** | `features/epoch.py` and `feature_spec.yaml` untouched; don't invent `client_clock_offset_ms`; don't overload `sensor_integrity_flag`; correct the stale comments | keeps the feature-maths contract and §07's flag single-meaning |
| **A6** | test-first, Phase 0/1 subset after every `collector.py` change, mutation, independent verification | the standing method |

**Final design.** `start()` samples both clocks together to establish the initial boundary and
resets both on every start, so a Pause gap is not absorbed. Each flush samples both at the flush
instant and carries the wall value forward exactly as the monotonic one already was. Every boundary
in the shipped lifecycle is a **directly observed pair**.

**The one synthetic boundary is represented as such, not inferred.**
`_flush_epoch_locked`'s `_next_epoch_start_ms is None` fallback derives its monotonic start from the
nominal epoch length, so there is no observed instant to pair with it. That row stores
`epoch_start_wall_ms = NULL` — never `end − duration`. Unreachable from the shipped lifecycle
(`start()` always establishes a boundary first) and pinned by a test.

### Migration behaviour

`_ensure_wall_clock_columns()` runs from `SqliteEpochStore.__init__`. Four separate
`ALTER TABLE … ADD COLUMN … REAL` statements (two tables × two columns), each tolerating **only**
`duplicate column name` and re-raising everything else — the G-1 rule, so a locked or read-only
buffer surfaces as itself and never resurfaces as "no such column". Attempting each separately is
what makes a half-applied migration converge on the next open. Existing rows keep `NULL`; nothing is
back-filled, interpolated or defaulted. `rejected_epochs` got the same pair, so quarantine evidence
is placeable in time too.

### Legacy-row upload eligibility

Documented in code at `select_upload_candidates()`: a row may be uploaded only when
`sent = 0 AND dropped_reason IS NULL AND epoch_start_wall_ms IS NOT NULL AND epoch_end_wall_ms IS
NOT NULL`. §02 types both server columns `NOT NULL`, so a row with no captured time has no honest
value to send. Such rows are **excluded from candidates** — which also stops them starving an
oldest-first queue — but are **not deleted, not marked dropped and not back-filled**. They stay
visible via `select_unsent()` and are counted by `count_unplaceable_epochs()`, so the retention
decision can be made against a measured number. **No server behaviour was invented**: the Phase 3
upload path does not exist.

### Queue ordering, and a correction to my own first rationale

`select_unsent` orders by SQLite's **`rowid`**, not by either clock: `epoch_start_ms` is
boot-relative so a reboot reorders it, and the wall columns would let a **backward** clock change
move newer rows behind older ones. `idx_epochs_unsent(sent, epoch_start_ms)` was deliberately left
alone — its first column still serves the selective `sent = 0` filter and only the ordering moved,
so there was no index to redirect and no DDL migration to risk.

**My first stated rationale for this was wrong, and review I caught it.** I had written that the
sequence holds "because nothing deletes epoch rows". Verified empirically that this is false:
delete the max-rowid row and insert, and ordering is **preserved** (A,B,C → delete C → insert D
gives 1,2,3), because a reused rowid still exceeds every survivor. The real hazards are
*reassignment*: `INSERT OR REPLACE` moves the replaced row to the **end** (measured: A,B,C →
replace A → **B,C,A**), and an explicit rowid can place a new row at the **front**. The comment now
names those, and the guard test was rewritten as `test_nothing_reassigns_epoch_rowids` — normalising
case and whitespace, accepting either spelling of the replace statement, and scanning `agent/tools`
as well as `agent/src`, because review I showed the old scan missed 12 of 17 phrasings and never
looked at tools.

**§U-7 records that this durability argument still needs re-verifying against the schema whenever it
changes.**

### Clock limitations — stated plainly

1. Comparing the two sampled durations detects a step **between** sampled boundaries. It **cannot**
   guarantee detection of every adjustment: a step and an equal counter-step inside one epoch
   cancels out.
2. It is **blind to a uniformly wrong device clock** (a flat CMOS battery, say) — every stamp is
   wrong by the same offset and nothing on the device can tell. That is what §02's
   `client_clock_offset_ms` and §08's `MAX_CLOCK_SKEW_MS` are for, at upload.
3. **Unmeasured:** whether `QueryPerformanceCounter` advances across S3/S4 sleep on the target
   hardware. The per-epoch design is insensitive to the answer — which is the main reason it was
   chosen over a session-start anchor — but the answer is still unknown, and the verifier could not
   test it either.

### Changed files, and the boundaries that held

| File | Current SHA-256 (first 14) | Change |
|---|---|---|
| `agent/src/collector.py` | `67e7887e2b948c` | paired sampling at `start()` and each flush; NULL for the synthetic boundary; pair passed to both writes |
| `agent/src/buffer/sqlite_store.py` | `8f906fe16c7e4c` | 2 nullable columns on both tables, migration, insert signatures, `rowid` ordering, `select_upload_candidates()`, `count_unplaceable_epochs()` |
| `agent/src/session_controller.py` | `9834b0ef11a873` | comment correction only (NEW-B5 round) |
| `build_spec.html` | `85e80d60cc43b8` | two dated §02 notes |

**Untouched by NEW-B5, verified:** `agent/src/features/epoch.py` `9aa73b86d85e`,
`shared/feature_spec.yaml` `ea3af68f190e`, both gate tools, `hooks/keyboard.py`.

### Test-first evidence

`agent/tests/test_wall_clock_epochs.py` was written from the requirement and run against unmodified
code **first: 22 failed, 1 passed.** The one that passed is the static scan asserting nothing
reassigns epoch rowids — correctly green, and it exists to *keep* that true. After implementation
all pass; the file now holds 27 tests. Nine NEW-B5 mutants (B1–B9) plus three more (B10–B12) closing
review I's F1 gaps, all caught.

**One existing test replaced, strictly stronger.** `test_unsent_rows_come_back_oldest_first` pinned
the old ordering by inserting rows *out of* monotonic order — a scenario the collector never
produces — and sorting by that column, which is not chronological across a reboot. The requirement
is unchanged; the replacement keeps the original case and **adds** the reboot case the old assertion
would have got wrong. Proved by reverting the ordering: both it and the new queue test fail, and the
file restored byte-identically. Logged in the `QA_REPORT.md` ledger.

---

## U-4. Independent verification, and exactly what it does and does not establish

| Review | Subject | Verdict |
|---|---|---|
| `reviews/H_r1_adversarial.md` | R1 (G-2 + NEW-A5) | **G-2 VERIFIED SOLVED (host)** and **NEW-A5 VERIFIED SOLVED (host)** after four correction rounds |
| `reviews/I_newb5_adversarial.md` | NEW-B5 | **VERIFIED SOLVED (host)**, no MATERIAL defect, and explicitly satisfied that **no interval measurement changed** |

Review I's method for the interval question was better than mine: with no git baseline to compare
against, it derived a "legacy" collector by stripping every wall-clock statement from the current
code, then drove both through identical scripted events under a deterministic fake clock across 40
seeds — **327 epoch rows, 73 quarantined rows, re-registration gaps and thread errors identical in
every non-wall column.** It states the limit honestly: that proves the new statements add nothing to
the intervals, **not** that the historical file differed only by them.

**HOST VERIFICATION IS NOT ACCEPTANCE.** Keep these three apart, as this document's §21 already
insists:

- **Host-proven:** everything above. Unit and integration behaviour, real pystray dispatch, real
  Restart Manager paths, cross-process locking, migration on genuine pre-change buffers, mutation.
- **NOT established — needs a human-operated VM:** that the compiled Inno `[Code]` writes a usable
  marker; that `[UninstallDelete]` removes it; uninstall → reinstall → re-consent end to end;
  preservation of `~/.guardianx` across an uninstall; refusal to run with a missing marker in the
  frozen exe; the G-2 message box on a real desktop including the nested-modal case; V3/V4
  (`AppMutex`), **V5 (sign-out and `shutdown /r`, still the only proof for NEW-A2/F3)**, V9
  (notification display), and the icon/DPI items.
- **NOT established — needs the live performance gate:** the D7 10-minute overhead profile of the
  process that actually ships.

Review I could not test: system sleep, a real reboot, a real OS clock change, the historical files
(no version control baseline), the compiled `dist/` build, the tray, the installer, or real pynput
hooks.

---

## U-5. NEW-B6 — a reinstall silently stops honouring the startup choice

**Found 2026-10-09** by the parallel VM-readiness audit, then verified from source. **Not fixed.**

`set_autostart` is called only from `ui/onboarding/review.py` (Review→Confirm) and `ui/settings.py`.
Uninstall deletes the HKCU Run value (`installer.iss`, `CurUninstallStepChanged`). **Nothing in the
reinstall or re-consent path re-applies it** — `main.py` imports `autostart` but never calls
`set_autostart`, and `reconsent.py` does not touch it. So after uninstall → reinstall → re-consent,
GuardianX no longer starts with Windows, while `client_state['autostart']` still reads `"1"`, so the
Settings window would show the box **ticked** while the registry value is absent.

For a study where participants collect over weeks, an agent that quietly stops launching is a
**data-loss path**, and a UI that misreports it is worse.

**APPROVED DIRECTION (user, 2026-10-09) — not yet implemented:**
1. **Ask for the startup preference again during re-consent.**
2. **Default it unchecked.**
3. **Keep the Startup Preference at its approved screen-8 position** (decision D6); do not move it.
4. **Display the actual effective startup state**, not the stored preference — so Settings reads
   what is really in place rather than what was once chosen.

Still a source-based prediction at runtime level: the VM run can confirm it cheaply by checking the
Run value and the Settings checkbox after a reinstall.

---

## U-6. D7 — the live performance gate, and why the protected tool stays untouched

**Blocker found 2026-10-09:** `agent/tools/phase1_profile.py` measures **its own PID** and has no
attach mode, so **it cannot profile the shipped `GuardianX.exe`** — which is precisely what D7
requires ("the final 10-minute profile measures the process that ships").

**APPROVED DIRECTION (user, 2026-10-09) — not yet implemented:**
- **Leave `agent/tools/phase1_profile.py` unchanged** (§20 protected, hash `12c8a6a2954e`).
- Use a **separate sampler** against the actual packaged `GuardianX.exe`.
- Hold the approved thresholds: **CPU mean < 2.0 %**, **RAM mean < 50 MB**, **duration ≥ 10
  minutes** (`GATE_MIN_MINUTES = 10.0`).

Two things to carry into that work:
- **OI-18 makes the outcome genuinely uncertain in advance.** Phase 1's accepted gate measured a
  *source-run* process at CPU mean 0.31 % / RAM mean 29.36 MB, while the frozen agent has been
  observed idling at ~41–44 MB against a 50 MB gate.
- The existing tool compares means with `<=`, not `<`. A new sampler should state which it uses and
  why, rather than inheriting the ambiguity silently.
- It needs an operator at the keyboard; it cannot be automated.

---

## U-7. The VM checklist is DEFECTIVE as written — do not hand it to an operator

Two documents now exist:
- `.claude/phase2/VM_ACCEPTANCE_V11_V15.md` — the V11–V15 procedure I drafted. It carries a
  prominent **"DO NOT HAND THIS TO AN OPERATOR YET"** banner.
- `.claude/phase2/VM_READINESS_AUDIT.md` — a read-only audit of it, which found the defects.

Confirmed against the source afterwards:

| # | Defect | Status |
|---|---|---|
| 1 | **V11 expects `state … consent=valid` in the log. No such line is ever written.** `main.run()` logs the `state` line immediately after `open_store`, *before* the onboarding gate, so a fresh install logs `consent=missing`; the later status is logged **only when it is not valid**. **A correct run would be scored FAIL.** | CONFIRMED from source |
| 2 | V12 asks for a tray screenshot that cannot exist — no tray is built until consent is valid, so the real observable is the **absence** of a shield. No step for *declining* the agreement. | follows from the gate order |
| 3 | **V13's "byte-identical `~/.guardianx`" will falsely fail** — the hashes are taken while the agent runs, and Quit writes `agent.log` and the WAL files. Take them after Quit, before uninstall. | CONFIRMED |
| 4 | V14's precondition is wrong: after V12/V13 a reinstall shows the *agreement*, not the wizard. | follows from the gate order |
| 5 | **V15's "either outcome is a pass" conflates two mechanisms** — a startup failure is caught by `main()`'s FATAL wrapper, not by G-2's action layer. Needs explicit PASS / INCONCLUSIVE / FAIL definitions. | CONFIRMED from source |
| 6 | **The SQL-dump instructions cannot run** — a PyInstaller onedir bundle ships no `python.exe`, and the buffer is in WAL mode, so all three database files must be copied out and queried on the host. | CONFIRMED |
| 7 | §7's claim that V3–V7 "overlap heavily" with V11–V15 is overstated; only V1 overlaps cleanly. V2 is **not** discharged by V12, which uninstalls first. | accepted |
| 8 | Chain of custody is incomplete: the installer is never hashed **inside the guest**; three stale installers share the same file name (`f1e1eb40…`, `703b5a95…`, and the repo-root copy); a kit script hard-codes `703b5a95…`; §0.1 hashes only ten files; no verified-clean snapshot is named. | accepted |
| 9 | Auditing is enabled but never exported, so V8 and the Setup exit codes cannot be proven as written. | accepted |

**Every human-operated acceptance step** is listed in §U-4 and enumerated in the audit. Also still
outstanding from the original checklist era: **V1–V10** (review G §5), of which **V5 is the only
remaining proof for NEW-A2/F3**.

---

## U-8. Outstanding decisions and work

**Decisions the user still owes:**
1. **Legacy-row retention policy** — unplaceable rows are preserved and excluded from upload today.
   Drop them with an explicit `dropped_reason`, or keep them indefinitely? `count_unplaceable_epochs()`
   exists so the call can be made against a measured number.
2. **`client_clock_offset_ms` specification gap** — declared in §02, defined nowhere in
   `build_spec.html`, read by nothing. A dated note now records that and points at
   `telemetry_pipeline_spec.html` §04, whose example payload carries `"client_clock_offset_ms": 120`
   beside an ISO-8601 `epoch_start` — an example value, not a formula, in a document that is history.
   **Phase 3 specification item.**
3. **The canonical Phase 0/1 subset is undefined.** The 440-test figure comes from a **17-file
   selection I made myself**; review I noted it chose the same 17 files *because* they total 440, and
   that no record defines the real subset. D10 requires "the Phase 0/1 regression subset" after every
   `collector.py` change, so the subset needs a definition of record. **Defining it belongs with
   Phase 2 closure.**
4. **NEW-B6's implementation** (direction approved, §U-5).
5. **D7's external sampler** (direction approved, §U-6).

**Remaining test/release blockers:**
- No release candidate exists. `dist/` holds the **pre-R1** build (`GuardianX_Setup_v0.2.0.exe`
  `7c8840a3…`, `GuardianX\GuardianX.exe` `04b03dfa…`) and must not be used. Every hash in the VM
  checklist's §0.1 is already obsolete.
- OI-15: the Phase 2 gate artifacts (clean-VM install, 10-minute profile, DPI 100/125/150, and the
  Directive §0.6 independent review with zero `[OPEN]` in `REVIEW_LOG.md`) do not exist for any
  current build. **`REVIEW_LOG.md` still has no Phase 2 entry** (`d91b603bcb1d`, unchanged).
- D5 is still **DEFERRED** and not started; OI-01's real fix is blocked on it; the UX work
  (OI-04…OI-11) is untouched.

---

## U-9. The immediate next milestone

**Build one release candidate from the current source, then run human acceptance against that exact
build.** In order:

1. Implement NEW-B6 and the D7 sampler (both directions approved, §U-5 and §U-6).
2. Reconcile `VM_ACCEPTANCE_V11_V15.md` against the audit's corrections (§U-7).
3. Build **once** — PyInstaller onedir in a venv outside the repo, then ISCC — and record the
   SHA-256 of both artifacts. Identify builds **only** by hash; the version string `0.2.0` is reused
   by every build.
4. Run the VM acceptance **and** the live performance gate on that same build, with no rebuild in
   between.
5. Then the Directive §0.6 Phase 2 closure review, and only then the release decision.

Do **not** build a release candidate while the collection or storage code is still changing.

---

## U-10. Which sections below this one are superseded

| Section | Status |
|---|---|
| §0 "Read this first", §1 Executive Status | **SUPERSEDED.** They say the current package is G-2 + NEW-A5, not started. Both are done. |
| §14 Current Open Items | **PARTLY SUPERSEDED.** G-2, NEW-A5, G-1 are done; NEW-B5 done; NEW-B6 is new. OI-01/04–11/15/16 and D5 stand. The live register is `.claude/phase2/OPEN_ITEMS.md`. |
| §15 G-2 detail, §16 Start Session, §17 NEW-A5 detail | **SUPERSEDED as "current work"**; still accurate as the investigation that preceded the fix. |
| §20 Protected Invariants | **HASHES PARTLY STALE** — see §U-11. The five gate constants, the two gate-tool hashes, `hooks/keyboard.py`, `feature_spec.yaml` and `REVIEW_LOG.md` are all still correct and still binding. |
| §28 Current Work Package | **SUPERSEDED.** Completed. |
| §29–§30 roadmap (R1–R5) | R1 is **done**. R2–R5 stand, re-stated in §U-1's agreed sequence. |
| §34 Exact First Steps | **SUPERSEDED** by §U-9. |
| Everything else (§2–§13, §18–§27, §31–§33, §35–§36, Appendix) | **STILL ACCURATE AND BINDING**, including the data rules, the environment traps, the verification philosophy, the human/VM boundary, and the list of previously false claims. Two exceptions, both figures rather than rules: §21's suite command correctly says `528 passed` **for its date** — expect **653** now; and §21's accepted-evidence row and §27's build rows carry stale hashes, listed in §U-11. |

---

## U-11. Current hashes — and which of this document's are stale

**STALE in §20 / §27 of this document — do not quote them as current:**

| File | §20/§27 recorded | **Current (2026-10-09)** |
|---|---|---|
| `agent/src/collector.py` | `0b9590fd0008` | **`67e7887e2b948c`** |
| `agent/src/buffer/sqlite_store.py` | `caee372fcae0` | **`8f906fe16c7e4c`** |
| `agent/src/main.py` | `d1fb0b8fa3c9`* | **`1fbf0024ad780a`** |
| `agent/src/ui/tray.py` | `fe4d7d03e28c`* | **`7aad731ed2675f`** |
| `agent/src/ui/onboarding/review.py` | `aa25aa15a839`* | **`0f514b8586d56f`** |
| `agent/installer/installer.iss` | `09caf72213ff`* | **`db610124153172`** |
| `build_spec.html` | — | **`85e80d60cc43b8`** (two dated §02 notes) |
| `dist\GuardianX.exe` `04B03DFA…`, `dist\…Setup…exe` `7C8840A3…` | "current build" | **STALE / PRE-R1. Must not be used.** |

\* values measured during this session, not printed in the original document.

**New files added since this document was written:** `agent/src/session_controller.py`
`9834b0ef11a873`, `agent/src/consent_gate.py` `65c8b33577f0db`,
`agent/src/platform/install_id.py` `50939742c3e745`,
`agent/src/ui/onboarding/reconsent.py` `47f577d656b745`.

**UNCHANGED and still binding (§20):**

| File | Hash |
|---|---|
| `agent/tools/phase0_sensor_validation.py` | `47aed08d3f72` |
| `agent/tools/phase1_profile.py` | `12c8a6a2954e` |
| `agent/src/hooks/keyboard.py` | `f32f27fe73a8` |
| `shared/feature_spec.yaml` | `ea3af68f190e` |
| `agent/src/features/epoch.py` | `9aa73b86d85e` |
| `REVIEW_LOG.md` | `d91b603bcb1d` (append-only; **no Phase 2 entry yet**) |
| `PHASE_LOG.md` | `6858e80b02f7` (banner still dated 2026-09-16 — stale, deliberately not "synchronised") |

**Gate constants, all unchanged and untouchable:** `CPU_GATE_PCT = 2.0`, `RAM_GATE_MB = 50.0`,
`GATE_MIN_MINUTES = 10.0`, `GATE_TOLERANCE_PCT = 5.0`, `BURST_ADVISORY_S = 15.0`.

**Accepted evidence, re-hashed read-only and unchanged:**
`~/.guardianx/phase0_gate_results_2026-09-14_0216.txt` `be98ae28…`,
`~/.guardianx/phase1_gate_results_2026-09-14_1158.txt` `77d3aa82…`,
`~/.guardianx/agent.log` 4,061 bytes dated 2026-09-15. **The real `~/.guardianx` was never used as a
test home and was never written to.**

---

## U-12. Commands to resume work — all verified in this session

```bash
# Full suite. Plain `pytest` INSTALLS REAL OS HOOKS; always use the no-hook plugin
# (PHASE2_SESSION_PROMPT Appendix C) recreated in YOUR scratchpad, never in the repo.
PYTHONDONTWRITEBYTECODE=1 HOME=<scratch fakehome> USERPROFILE=<scratch fakehome> \
  PYTHONPATH=<dir holding nohook_plugin.py> \
  python -m pytest agent/tests -q --no-header -p no:cacheprovider -p nohook_plugin
# -> 653 passed, 4 warnings (verified 2026-10-09)

# The 17-file "Phase 0/1 subset" as currently run -> 440 passed. NOT canonically
# defined; see §U-8 item 3.
#   test_epoch test_integrity test_bounds test_wpm test_keystrokes test_click_classify
#   test_heatmap test_ram_sample test_event_queue test_re_registration test_collector
#   test_sqlite_store test_dpi test_config test_phase0_tool test_phase1_profile
#   test_ctrl_keyup_diagnostic

# Afterwards, always:
find . -name __pycache__ -type d | wc -l    # must be 0
```

The mutation harness lives in the session scratchpad, not the repository (`mutate.py`, 71 mutants).
It records each file's SHA-256, proves every mutant **parses** before counting it, runs the named
tests, restores the file and re-verifies the hash. **Never collect source hashes while it is
running** — it applies mutants in place, and doing so during a run produced a wrong
`collector.py` hash in this very session before it was caught.

Never run `python -E` (it disables `PYTHONDONTWRITEBYTECODE`). Never run anything against the real
`~/.guardianx`. Never use the real mutex names in experiments.

---

## U-13. Changelog of this update

- **2026-10-08** — took ownership; verified this document against the repository (all §20 constants
  and hashes matched then); proved G-2 and NEW-A5 at runtime; proposed the R1 design; user approved
  with the exact phrase; implemented; independent review H; four correction rounds to convergence.
- **2026-10-09** — investigated NEW-B5 and proposed a design; user approved with corrections A1–A6;
  implemented test-first; independent review I returned VERIFIED SOLVED (host) conditional on
  closing its F1 gaps, which were closed; corrected my own wrong `rowid` rationale (F2) and three
  stale documents (F7); cross-referenced `client_clock_offset_ms` (F8). A parallel read-only
  workstream produced `VM_READINESS_AUDIT.md`, which found the V11–V15 defects in §U-7 and surfaced
  NEW-B6. Re-verified 653 / 440 / 71-of-71 and every protected hash. Appended this section.

---

## 0. Read this first (60 seconds)

> **SUPERSEDED 2026-10-09** — this says the current package is G-2 + NEW-A5, not started. Both are implemented and host-verified. See UPDATE 2026-10-09 §U-1 and §U-9.

- **Phase 0 and Phase 1 are CLOSED. Phase 2 is IN PROGRESS — NOT CLOSED.** Nothing in this handoff
  closes it.
- A recovery effort driven by `Urgentfixes.md` (the user's master directive) ran on 2026-10-08. It
  investigated why GuardianX "closed after onboarding and would not reopen", proved the causes, and
  ran a forensic → fix → independent-verification loop that **converged with no material defect open
  in the fixes it made**.
- **CURRENT WORK PACKAGE = G-2 + NEW-A5.** Both must be VERIFIED SOLVED before D5. Neither is started.
  **Do not start implementing.** Investigate → design → get the user's exact approval phrase
  (§34) → implement → independent verification.
- **D5 (the visible Home/Main window architecture) is DEFERRED by the user.** Do not implement it.
- No commits, ever, unless the user explicitly asks. Gate constants are untouchable (§20).
- The repository's own top-level status files are **stale** relative to this recovery (§26 item 1).
  The live engineering state is in `.claude/phase2/` and in this handoff. **Do not update stale
  top-level status documents (`PHASE_LOG.md`, `CLAUDE.md`, `REVIEW_LOG.md`) merely to make them look
  current.** Update them only when the corresponding milestone is actually closed and the
  user-approved workflow calls for it.

---

## 1. Executive Status

> **SUPERSEDED 2026-10-09** — see UPDATE 2026-10-09 §U-1 (state), §U-4 (verification) and §U-9 (next milestone). The build hashes at the end of this section are PRE-R1 and must not be used.

**Two-minute snapshot**

| | |
|---|---|
| **CURRENT** | G-2 + NEW-A5 (not started) |
| **BLOCKERS** | NEW-A5: user ruling on the consent / uninstall / reinstall policy · G-2: design (incl. the Start Session state machine and semantics) + user approval |
| **DEFERRED** | D5 — visible Home/Main window architecture (user decision after an ADR) |
| **NOT RELEASE-READY** | Yes, not release-ready. Material items open; no Phase 2 §0.6 review; no 10-minute profile of the shipped process; no clean-VM verification of the current build |
| **NEXT** | Investigate → design → user approval (exact phrase, §34) → implement → independent verifier loop → STOP |
| **AFTER** | D5 (measure → ADR → user decision → implement) → UX foundation and participant experience → security/QA hardening → final gates (VM, profile, DPI, §0.6 review) |

**Detail**

| Question | Answer |
|---|---|
| Where are we? | Phase 2 (onboarding UI + installer + keyboard-hook re-registration) of a 0–9 phase plan. Within Phase 2 we are executing the user-approved recovery plan (`.claude/phase2/PLAN.md`, "plan v3"). Steps 1–4b done; a fix loop pulled parts of Steps 6–8 forward; Step 5 (D5 ADR) not started. |
| What is solved? | On the host, independently verified: startup stall / shell child (OI-21), duplicate agents and duplicate collection (OI-02, NEW-A1), silent Settings guard (OI-13). Implemented and host-proven but awaiting a human VM run: shutdown/sign-out handling (NEW-A2), installer Run-value + running-app handling (OI-19, OI-20). Interim truthfulness fix for the "Finish & Open GuardianX" button (OI-01 partial). |
| What is open? | G-2 (tray menu actions fail silently), NEW-A5 (uninstall keeps enrollment → reinstall skips consent; needs a product ruling), the whole UX recovery (OI-04…OI-11), D5/OI-16, the Phase 2 gate artifacts (OI-15), plus non-material items (§14). |
| What is blocked? | OI-01's real fix and the Home window → blocked on D5. F3/F4 final verification → blocked on a human VM run. NEW-A5 → blocked on a user ruling. |
| What is deferred? | D5 (user decision, after an ADR with measurements). |
| What is being worked on? | Nothing is in flight. The next package is G-2 + NEW-A5. |
| What happens next? | Incoming engineer: read → verify claims → investigate G-2 + NEW-A5 → propose a design (including the Start Session state machine and the NEW-A5 consent rule) → user approval phrase → implement → independent verifier loop → STOP before D5. |
| Release readiness | **NOT release-ready.** Material items remain; no Phase 2 §0.6 review exists; the 10-minute live profile has not been re-run on the changed process; no clean-VM verification of the current build exists. |

Current build (from current source, `dist\`): `GuardianX.exe` SHA-256
`04B03DFA7EC07C1BB655B617C6DD5AC6B1EFDF40E8D6095E024C5CCACE00FD99` (3,514,802 B);
installer `dist\GuardianX_Setup_v0.2.0.exe`
`7C8840A3E81BCBD527A1C3E97E562526E631BDFDB210A2BB08441209CB7D4F98` (16,656,586 B).
Suite at handoff (re-run while writing this): **528 passed, 0 xfailed, 4 warnings** (pre-existing
Pillow deprecation), `[nohook plugin] … {'keyboard': 49, 'mouse': 32}`, 0 `__pycache__`.

---

## 2. Project Purpose / Product Vision

GuardianX Stage 1 is a **Windows desktop agent** that, with explicit consent, collects
**behavioural timing telemetry** from study participants (Egyptian Chinese University study): keyboard
timing features (never key content), mouse timing/click/scroll features, a relative 10×10 click
heatmap, foreground-app focus, RAM percentage. It aggregates them into 60-second **epochs** in a local
SQLite buffer. From Phase 3 a FastAPI/Postgres server ingests them. Stage 1 **only collects**; it
never scores or detects. Stage 2 (a separate effort) trains an anomaly-detection model **exactly once
on this dataset and then seals it** — which is why this codebase records measurement failure
(`sensor_integrity_flag`, quarantine) instead of correcting values, and why "the code looks right" is
never accepted in place of a measured number.

Participant journey (intended): install → 10-screen onboarding (consent, account, 3 self-written
recovery questions, review/enroll) → GuardianX runs in the background → the participant presses
**Start Session** to begin measurement, Pause/Resume/End as needed → data waits on the device until
(Phase 3+) it is sent.

Product quality bar set by the user in `Urgentfixes.md`: "a serious production-grade desktop system …
deliberate, trustworthy, polished" — not a Tkinter demo, no internal jargon in front of participants.

Read for context: `PROJECT_CONTEXT.md` (plain-language product story), `AGENT_BRIEFING.md` §4
(privacy rules), `CLAUDE.md` (engineering summary — partly stale, see §26).

---

## 3. Current Project Stage

```
Phase 0 Sensor validation ......... CLOSED (2026-09-14)
Phase 1 Local agent MVP ........... CLOSED (2026-09-15)
Phase 2 Onboarding UI + installer . IN PROGRESS — NOT CLOSED
   └─ Urgentfixes recovery plan v3 (approved 2026-10-08)
        Step 1  state files ............................ DONE
        Step 2  F1 lifecycle diagnostics + build ........ DONE
        Step 3  F2 host reproduction + F3 test ......... DONE
        Step 4  F4 VM forensic evidence (run 1) ........ DONE (non-clean baseline)
        Step 4b clean VM rerun ......................... DONE
        Fix loop (Phases A–G, user-approved) ........... DONE, converged
              (pulled forward: L0 = OI-21 fix, L1 = single-instance, end-session,
               installer fixes, OI-01 interim)
        Step 5  D5 spikes + ADR + fresh reviewer ....... NOT STARTED (D5 DEFERRED)
        Steps 6–8 L1 ✓ / L2 BLOCKED on D5 / L3 interim ✓ / VM lifecycle re-test pending
        Steps 9–24 (UX gate, redesign, data/security, packaging, mutation,
                    regression, profile, DPI, final review) .... NOT STARTED
Phases 3–9 ........................ NOT STARTED (server/ has scaffolding; do not touch)
```

---

## 4. Current Architecture

### 4.1 Process model (as implemented now)

```
GuardianX.exe (no args)  = THE AGENT  (one per user session — enforced, §12)
  main.run():
    lifecycle log "process start"
    enable_dpi_awareness()                      (before ANY screen query — Phase 0 lesson)
    argparse: --onboarding / --settings branch out (child processes, below)
    acquire mutex Local\GuardianX_Agent         → held for process life
        None   → info box "already running…" → exit 0
        OSError→ error box → exit 1 (fail CLOSED: no collection)
    dpi_awareness_looks_correct() else error box → exit 1
    open_store(~/.guardianx/epochs.sqlite)
    if not enrolled: spawn child `GuardianX.exe --onboarding`, WAIT (parent keeps the agent lock)
        child closed without enrolling → exit 0
        enrolled → announce = one Windows notification
    end_stale_active_sessions()                 (rows left 'active' by a dead agent)
    get_physical_screen_size(); derive_device_id()   (NO platform.system() any more)
    CollectorSession(...) ; TrayApp(...).run(announce)   ← pystray message loop = main loop

GuardianX.exe --onboarding  = wizard child (Tk). Takes Local\GuardianX_Onboarding_Instance;
    refuses (with a box) if another wizard holds it; refuses silently-logged if already enrolled.
GuardianX.exe --settings    = Settings child (Tk). Local\GuardianX_Settings_Instance.
```

Why separate UI processes: **Ruling C (2026-09-15)** — keep Tk out of the collector process to stay
inside `RAM_GATE_MB = 50.0`. (Caveat: review A found `main.py` imports the Tk-based UI modules at
module level anyway — NEW-A3 — so Tk/Tcl DLLs are loaded in the agent too. Not fixed; relevant to D5
and OI-18.)

### 4.2 Data pipeline (Phase 1, closed — do not disturb)

```
pynput hooks ──┐
               ├─► hooks/event_queue.py (bounded, seq-numbered, drop-not-block)
sampler thread ┘        └─► features/epoch.py ─► features/integrity.py (§07 3 checks)
 (app_focus, ram)                               ─► features/bounds.py (vs shared/feature_spec.yaml)
                                                ─► buffer/sqlite_store.py (epochs | rejected_epochs)
```
`collector.py` owns lifecycle + threads; keyboard hook is re-registered once per epoch boundary
(§00b entry A, Ruling A). See `CLAUDE.md` "Architecture" for the cross-file invariants (they are
correct and still binding).

### 4.3 Local state (SQLite `~/.guardianx/epochs.sqlite`, WAL, one connection per thread)

- `epochs`, `rejected_epochs` (quarantine with reasons — never clamped).
- `client_state(key, value, updated_at)` — **only three keys are written anywhere**:
  `enrollment` (= "dev-stub", written by Review → Confirm), `autostart` ("1"/"0", Review and
  Settings), `onboarding_completed` ("1", Ready → Finish). **Consent version is NOT stored** (§17).
- `local_sessions(session_id, started_at_ms, ended_at_ms, status 'active'|'ended', device_id,
  ended_reason)` — created lazily (in practice by `TrayApp.__init__`, OI-17).
- Passwords and recovery answers: **memory only**, never written locally in any form (Directive
  Phase 2 step 3); cleared after enrollment (`review.py _clear_secrets`). Phase 3 server hashes them
  (Argon2id).
- Enrollment in Phase 2 is a **dev stub** (`sync/enroll_client.py DevStubEnrollmentClient`): mints
  `P-DEV-xxxxxxxx` in memory; the payload (incl. full identity fields, password, answers,
  consent_version) is discarded. Real `/v1/enroll` is Phase 3.

### 4.4 Visible surfaces today

Onboarding wizard (10 screens), Settings dialog, tray icon (pystray) with right-click menu. **There is
no main/Home window** — that is exactly the D5 question. Left-clicking the tray icon does nothing
(PROVEN from code: pystray calls the default menu item; none is defined).

---

## 5. Repository / File Map

### 5.1 Top-level documents (the contract)

| File | Role | Notes |
|---|---|---|
| `build_spec.html` | **The literal contract** (§01–§09, dated notes). Wins over everything else. | 181 KB. Pre-existing unclosed `<p>` at line ~734 (2026-09-06 note) — known, non-gating, leave it. |
| `IMPLEMENTATION_DIRECTIVE.md` | How to operate (§0), phase discipline (§0.5), **§0.6 independent review**, per-phase instructions (Phase 2 at ~line 152, incl. Rulings A–D at ~186). | |
| `PHASE2_SESSION_PROMPT.md` | Phase 2 requirement set, §3.1A UI/UX quality standard, §4 decisions, §5 hard rules (frozen Phase 0/1 baseline), **Appendix C no-hook test plugin (~line 1182)**. | |
| `Urgentfixes.md` | **User's master directive for the recovery** (2026-10-08): materiality gate, agent model, UX/journey/name/password/recovery/jargon/icon requirements, completion rule. | |
| `PROJECT_CONTEXT.md`, `AGENT_BRIEFING.md` | Product story; privacy/data rules (§4), code style. | Contain "first name only" text superseded by D1 (§19). |
| `PHASE_LOG.md` | Official phase record + Current State banner. | **STALE**: banner dated 2026-09-16 (§26). |
| `REVIEW_LOG.md` | §0.6 reviews, append-only, never delete `[OPEN]`. SHA-256 `d91b603bcb1d…`. | **No Phase 2 entry exists.** |
| `CLAUDE.md` | Engineering summary for Claude sessions. | **STALE** in parts (§26). |
| `implementation_plan.html`, `telemetry_pipeline_spec.html` | Reasoning / history (superseded where they conflict). | |
| `GUARDIANX PHASE 2 — FINAL FORENSIC CHECK.txt`, `Phase 2 Final Report.txt` | 2026-09-16 inputs (the report was treated as untrusted; several of its claims were false — §26). | |
| `.env` | **Live `SESSION_SECRET` + `PII_ENCRYPTION_KEY`. Never print, log, package, commit.** | `.env.example` is the template. |

### 5.2 Subsystem map

| Area | Purpose | Requirement | Architecture / decision | Source | Tests | Evidence |
|---|---|---|---|---|---|---|
| Entry / startup | Process start, DPI, single instance, onboarding hand-off, stale sessions, tray | Directive Phase 2; Urgentfixes §14; PLAN §3 | Ruling C; FIX_VERIFICATION_LOG F1/F2 | `agent/src/main.py` | `test_lifecycle_diagnostics.py`, `test_single_instance.py`, `test_no_platform_shell_out.py`, `test_duplicate_collection.py`, `test_finish_flow.py` | `.claude/phase2/evidence/step3_f2`, `step4b_vm` |
| Lifecycle diagnostics | PID-stamped `lifecycle:` lines in agent.log | PLAN §3 F1 | FORENSIC_REPORT F1 | `main.py` `_lifecycle()` | `test_lifecycle_diagnostics.py` | step3/step4/step4b agent logs |
| Single instance | One agent / settings / wizard per user session | OI-02, NEW-A1, OI-13 | FIX_VERIFICATION_LOG F2, D-2…D-4 | `agent/src/platform/single_instance.py`, `main.py` | `test_single_instance.py`, `test_duplicate_collection.py`, `conftest.py` (unique lock names per test) | reviews C, G (6×30 race, kill tests) |
| Onboarding (10 screens) | Consent → account → recovery Qs → review/enroll → instructions → ready | Directive Phase 2 step 2; PHASE2_SESSION_PROMPT §3.1A; Urgentfixes §6–13 | Decisions 1, 2, 17 (code comments) | `agent/src/ui/onboarding/flow.py` + `splash.py startup_pref.py welcome.py instructions.py consent.py account.py security_questions.py review.py session_instructions.py ready.py` | `test_onboarding_invariants.py`, `test_secrets_leak.py`, `test_finish_flow.py` | step4b screenshots |
| Enrollment | Review → Confirm: dev-stub enroll, write `enrollment`, `autostart`, apply Run value | Directive Phase 2 steps 3–4 | Decisions 1, 3 | `review.py _handle_confirm`, `sync/enroll_client.py` | `test_onboarding_invariants.py` (confirm, failure, secrets dropped) | — |
| Consent | Versioned, checkbox-gated | Directive Phase 2 (Consent); AGENT_BRIEFING §4 | CONSENT_VERSION `2026-09-15.v3` ("DRAFT FOR REVIEW") | `consent.py` | `test_onboarding_invariants.py::test_consent_*` | — |
| Participant state | Enrolled? completed? | — | §4.3 | `buffer/sqlite_store.py` (`client_state`, `is_enrolled`) | `test_local_sessions.py`, `test_sqlite_store.py` | — |
| Authentication | Account password (min length `ACCOUNT_PASSWORD_MIN_LENGTH=10`) — **number/symbol rule not yet implemented (D3)** | Urgentfixes §10; D3 | — | `account.py` | `test_onboarding_invariants.py::test_password_below_the_minimum_length_is_rejected` | — |
| Recovery questions | 3 self-written Q/A, min length, duplicates | Urgentfixes §11; D2 | — | `security_questions.py` (answers still masked — OI-09) | `test_onboarding_invariants.py` | step4b screenshot 141207 |
| Session lifecycle | Start / Pause / Resume / End / Quit | Directive Phase 2 step 5 | Decisions 11, 19 | `agent/src/ui/tray.py` (`_start _pause _resume _end_session _quit _stop_and_exit`) | `test_local_sessions.py`, `test_end_session.py`, `test_duplicate_collection.py` | step4b, review G harness |
| Collector | Hooks, threads, epochs, re-registration | Build Spec §06–§07; Phase 1 | Ruling A | `agent/src/collector.py`, `hooks/*`, `features/*` | `test_collector.py`, `test_re_registration.py`, `test_epoch.py`, … | Phase 1 artifacts |
| Persistence / DB | Buffer + client_state + local_sessions | Build Spec §02 mirror | per-thread connections + `_flush_lock` (2026-09-16 fix) | `agent/src/buffer/sqlite_store.py` | `test_sqlite_store.py`, `test_local_sessions.py`, `test_single_instance.py` (stale/legacy) | — |
| Tray | Icon, state colour, menu, end-session handling, one notification | Directive Phase 2; PROJECT_CONTEXT §5 | FIX_VERIFICATION_LOG F3/F5 | `agent/src/ui/tray.py`, `ui/icons.py` | `test_local_sessions.py`, `test_end_session.py`, `test_finish_flow.py` | step4b `141957.png` (overflow) |
| Autostart | HKCU Run value (never HKLM) | Directive Phase 2 Startup Preference | Decisions 2, 17 | `agent/src/platform/autostart.py`, `review.py`, `settings.py` | `test_onboarding_invariants.py` (Run value write/remove/failure), `test_no_platform_shell_out.py` | — |
| Notifications / boxes | Message boxes (MessageBoxW) + agent.log | — | — | `agent/src/ui/notify.py`; `TrayApp.run(announce=…)` | `test_finish_flow.py`, `test_single_instance.py` | — |
| Shutdown / sign-out | WM_QUERYENDSESSION → allow; WM_ENDSESSION → stop+flush+end session | Directive Phase 2 ("shutting the laptop down" ends it) | FIX F3, D-5…D-7 | `tray.py` `_install_end_session_handlers`, `_on_query_end_session`, `_on_end_session` | `test_end_session.py` | reviews C, G (real Restart Manager) |
| Crash / restart recovery | Close stale 'active' rows at start | — | D-6, E-1, NEW-E1/E2 | `sqlite_store.end_stale_active_sessions`, `main.py` | `test_single_instance.py` (stale, legacy, live-agent, ended-row) | review G harness |
| Installer | Inno Setup per-user install | Directive Phase 2 step 1; Decisions 6, 7 | FIX F4 | `agent/installer/installer.iss` (AppMutex, `[Code]` uninstall RegDeleteValue, no `[Registry]`) | `test_installer_script.py` | — (VM pending) |
| Uninstall / reinstall | Remove program + Run value; **leaves ~/.guardianx** | NEW-A5 (ruling needed) | — | `installer.iss` | — | step4_vm run-1 log lines 59–118 |
| Packaging | PyInstaller onedir, allow-list, `.env` excluded | Decisions 6, 15 | packaging risks (PHASE2_SESSION_PROMPT §3.4) | `agent/installer/guardianx.spec`, `icon.ico` | — | build logs (scratch) |
| DPI | Per-monitor awareness before any screen query | Phase 0 finding | Decision 8 | `agent/src/platform/dpi.py` | `test_dpi.py` | — |
| Device id | Salted SHA-256 of MachineGuid (HKLM read-only) | Decision 4 | OI-21 fix | `agent/src/platform/device_id.py` | `test_no_platform_shell_out.py` | — |
| Phase 2 state | Plan, state, open items, reports, log | — | — | `.claude/phase2/*.md` | — | `.claude/phase2/evidence/`, `reviews/` |
| Gate tools | Phase 0 sensor gate, Phase 1 overhead profile | §09 | constants (§20) | `agent/tools/phase0_sensor_validation.py`, `agent/tools/phase1_profile.py` | `test_phase0_tool.py`, `test_phase1_profile.py` | `~/.guardianx/phase0_gate_results_2026-09-14_0216.txt`, `phase1_gate_results_2026-09-14_1158.txt` |
| Forensic evidence | Step 3/4/4b | — | — | — | — | §27 |

### 5.3 `.claude/phase2/` (live engineering state — read in this order)

`STATE.md` (decision register + current state) → `OPEN_ITEMS.md` (read the FINAL STATE table at the
top; older blocks below it are history) → `FIX_VERIFICATION_LOG.md` (every fix, correction, verdict,
VM checklist) → `PLAN.md` (plan v3 + amendments) → `FORENSIC_REPORT.md` → `QA_REPORT.md` (suite
history, mutation logs, **test-change ledger**) → `SECURITY_REPORT.md` → `UX_SPEC.md` (skeleton +
interim copy; Gate 1 not started) → `reviews/A…G_*.md` → `evidence/`.

---

## 6. Requirements / Source of Truth

Hierarchy (use in this order when things conflict):
1. Explicit approved requirements/spec: `build_spec.html`, `IMPLEMENTATION_DIRECTIVE.md`, the user's
   `Urgentfixes.md`, user decisions D1–D7/P1 (§19), user rulings.
2. Approved architecture/product decisions (Rulings A–D, numbered Decisions in code/PHASE2_SESSION_PROMPT §4).
3. Current Phase 2 state/decisions (`.claude/phase2/STATE.md`, `PLAN.md`).
4. Verified forensic/runtime evidence (`.claude/phase2/evidence`, reviews).
5. Tests. 6. Current implementation. 7. Historical reports. 8. Inference.

Known contract conflicts already resolved by the user (do not reopen):
- "First name only" (AGENT_BRIEFING:48, PROJECT_CONTEXT:79, Directive:163) vs Urgentfixes §9
  full name → **D1 APPROVED: one Full Name field.** The dated notes in those documents have **not**
  been written yet (part of the Full Name work, remaining Phase 3).
- Review "never the answers" vs Urgentfixes §13 → **D2 APPROVED.**
- Startup Preference position → **D6 APPROVED** (screen 8, after Review).

---

## 7. Phase 0 Status — CLOSED

- Gate PASSED 2026-09-14: `PHASE 0: 39/39 checks passed (8 of 8 routines run)`, ±5% absolute.
  Artifact `~/.guardianx/phase0_gate_results_2026-09-14_0216.txt` (SHA-256 `be98ae28…`), produced by
  `agent/tools/phase0_sensor_validation.py` `47aed08d3f72…` (unchanged today).
- Independent §0.6 review: may close (`REVIEW_LOG.md`, 2026-09-14).
- Key lesson carried forward: DPI awareness must be set before anything reads a screen dimension.

## 8. Phase 1 Status — CLOSED

- Live overhead gate PASSED 2026-09-14: CPU mean 0.31%, RAM mean 29.36 MB; 3/10 epochs flagged,
  0 quarantined, 0 dropped. Accepted artifact `~/.guardianx/phase1_gate_results_2026-09-14_1158.txt`
  (SHA-256 `77d3aa82…`) by user ruling 2026-09-14.
- Final §0.6 review: MAY CLOSE, zero `[OPEN]`, 2026-09-15.
- **Important:** the Phase 1 gate measured a **source-run** process. The shipped frozen agent idles at
  ~41–44 MB working set (observed on host and VM, single samples — OI-18). D7 requires the Phase 2
  re-profile to measure the shipped process.

## 9. Phase 2 Status — IN PROGRESS, NOT CLOSED

Phase 2 gate (Directive Phase 2 + extensions): close-before-submit test (exists, passes); a clean-
machine install showing the correct icon in exe/Start Menu/taskbar/tray; the keyboard-hook
re-registration overhead profiled by a ≥10-minute `phase1_profile.py --live` run (CPU/RAM gates not
relaxed); UI/UX quality per §3.1A with screenshots of every screen; then §0.6 independent review in
`REVIEW_LOG.md` with zero `[OPEN]`. **None of the gate's closing items exist for the current build.**

---

## 10. Important Historical Findings (that still shape the work)

| # | Problem | Root cause | Fix | Files | Testing / verification | Status | Why you need to know |
|---|---|---|---|---|---|---|---|
| H1 | Onboarding wizard uncompletable at 100% (primary buttons never on screen) | each screen packed an expanding card before its nav bar; window fixed size | nav bar packed first; `ScrollArea`; window resizable, minsize 560×480 | `ui/components.py`, all screens, `flow.py` | `test_every_screen_keeps_its_primary_action_inside_the_window` | FIXED 2026-09-16; DPI 125/150 still NOT VERIFIED | Any redesign must keep "primary action always visible" — the test exists. |
| H2 | Password/Confirm and 3rd recovery Q/A fields absent | same packing defect | as H1 | `account.py`, `security_questions.py` | tests above | FIXED | — |
| H3 | Brand mark only on the exe; tray showed a placeholder circle | tray drew a placeholder | tray draws the shield; window icons set | `ui/tray.py`, `ui/icons.py`, `flow.py` | `test_tray_icon_uses_the_brand_mark_not_a_placeholder`, window-icon test | FIXED; **user rejected the icon design** (OI-11) | Icon redesign is still owed. |
| H4 | Start Menu shortcut icon pointed at a nonexistent path | PyInstaller 6 puts datas under `_internal` | IconFilename → the exe | `installer.iss` | VM run showed correct shortcut targets | FIXED | — |
| H5 | Two live keyboard listeners after a failed re-registration retry | `KeyboardHook.start()` did not stop an existing listener | stop inside `start()` | `hooks/keyboard.py` | `test_start_never_leaves_a_previous_listener_running` etc. | FIXED 2026-09-16 | Double hooks = double-counted keystrokes on unflagged rows. Never reintroduce overlap. |
| H6 | SQLite `OperationalError: not an error` (2/15 flaky) | one connection shared across threads | connection per thread + `_flush_lock` | `buffer/sqlite_store.py`, `collector.py` | 0/40 after | FIXED | Never share a connection across threads again. |
| H7 | "GuardianX closed after onboarding" | **no visible normal state**: after Finish the already-running agent (the onboarding parent) goes tray-only; Win11 hides new tray icons in overflow; no window exists | interim F5 (truthful label + notification); real fix = D5 | `main.py`, `tray.py`, `ready.py` | `test_finish_flow.py`; clean VM rerun proved the mechanism | OI-01 PARTIALLY SOLVED; real fix BLOCKED on D5 | This is the product reason D5 exists. |
| H8 | Relaunch "keeps loading", nothing opens; 4–19 GuardianX processes | no single-instance guard; each launch = another hidden agent | F2 mutex; truthful second-launch box | `single_instance.py`, `main.py` | 6 test files; reviews C–G (real kernel objects) | VERIFIED SOLVED (host) | Duplicate agents could double-collect (NEW-A1). |
| H9 | 22–31 s startup stall + `cmd.exe /c "ver"` child | `platform.system()` → WMI failure → `subprocess.check_output('ver', shell=True)` | `sys.platform` everywhere | `device_id.py`, `autostart.py` | whole-startup trap test; reviews | VERIFIED SOLVED (host) | **Never call stdlib `platform.*` OS queries in agent code**; a test enforces it. Also the most likely source of the original "terminal flash" (not proven visible). |
| H10 | Shutdown/sign-out vetoed; session left active; uninstall/Restart Manager could not close the app | pystray answers unhandled window messages with 0 → `WM_QUERYENDSESSION`=0 = refuse | end-session handlers; isolated closing steps | `tray.py` | `test_end_session.py`; real RmShutdown 351→0 (review C) | FIXED — AWAITING VM/HUMAN VERIFICATION | pystray swallows handler/menu exceptions → G-2 is the same class of problem. |
| H11 | Installer wrote `HKCU Run\GuardianX = ""` on every install | `[Registry] … ValueType: string; ValueData: ""; Flags: dontcreatekey` — dontcreatekey only applies if the KEY is missing | `[Registry]` removed; `[Code]` deletes on uninstall; `AppMutex` | `installer.iss` | `test_installer_script.py`; ISCC compiles | FIXED — AWAITING VM/HUMAN VERIFICATION | The 2026-09-16 fix comment claimed the opposite (§26). |
| H12 | Uninstall succeeded while 7 agents kept running; Setup exited 0x5 while agent ran | no AppMutex; pystray refused RM | F4 + F3 | `installer.iss`, `tray.py` | static + review C/G | FIXED — AWAITING VM/HUMAN VERIFICATION | — |
| H13 | Reinstall skips onboarding and consent | `~/.guardianx` survives uninstall; enrollment flag persists; consent version never stored | — | `installer.iss`, `main.py`, `review.py`, `sqlite_store.py` | — | **OPEN — DECISION REQUIRED (NEW-A5)** | Current work package. |
| H14 | Participant-facing jargon ("Directive Phase 2", "Build Spec §04", "SQLite buffer", "low-level Windows event hooks", "Keeping the Keyboard Hook Fresh", device hash, `scroll_px_s`) | copy written for engineers | — | onboarding screens, `settings.py`, `consent.py` | (jargon sweep test planned, PLAN step 16) | OPEN (OI-06) | Remaining Phase 3. |
| H15 | Verification mistakes (false "verified" claims, flawed probes, wrong-event self-test) | see §26 | rules in §21 | — | — | lessons | Read §26 before trusting any earlier claim. |

---

## 11. Completed Work (this recovery, 2026-10-08)

- `.claude/phase2/` state system created and maintained (PLAN, STATE, OPEN_ITEMS, FORENSIC_REPORT,
  UX_SPEC, SECURITY_REPORT, QA_REPORT, FIX_VERIFICATION_LOG, reviews/, evidence/).
- F1 lifecycle diagnostics (`main.py _lifecycle`).
- Safeguarded host reproduction (real `~/.guardianx` + Run value byte-identical across 7 snapshots).
- Two VM forensic runs (run 1 non-clean; run 2 clean) with Windows process-creation auditing.
- Independent forensic review A; fixes F1–F5; correction phases D, E, F; final adversarial pass G.
- Rebuilt frozen bundle + installer from current source.
- Not done: Step 5 onwards, any UX redesign, D1–D4/D6 implementations, G-2, NEW-A5.

## 12. Fixed + Independently Verified (host)

| ID | Root cause | Fix | Files | Tests | Verification | Status |
|---|---|---|---|---|---|---|
| OI-21 (+ OI-03 mechanism) | `platform.system()` WMI fallback → `cmd /c ver`, blocking | `sys.platform` | `platform/device_id.py`, `platform/autostart.py` | `test_no_platform_shell_out.py` (AST scan; device_id/autostart under trap; **whole `main()` startup** under a trap on platform OS queries, subprocess, `os.system/popen/spawn*/exec*/startfile`) | reviews C–G; frozen bundle contains no such call | **VERIFIED SOLVED (host).** VM confirmation item 8 recommended. OI-03's on-screen flash was never proven visible. |
| OI-02, NEW-A1 | no instance guard; every agent adopts newest active session | mutex `Local\GuardianX_Agent` before store/DPI; second launch → box, exit 0; OSError → exit 1 | `platform/single_instance.py`, `main.py` | `test_single_instance.py`, `test_duplicate_collection.py` | 6×30 concurrent processes → exactly 1 holder; killed holder never stale; Inno unprefixed `OpenMutexW` finds the `Local\` object; cross-process harness 21/21 | **VERIFIED SOLVED (host).** VM items 7, 10. |
| OI-13 | Settings guard used unreliable `GetLastError` and failed open silently | shared helper; failure logged | `main.py acquire_settings_single_instance` | via `test_single_instance.py` helpers | review C/G | **VERIFIED SOLVED (host)** |
| D-3/D-4/E-4 (wizard) | second-launch text untrue during setup; hand-typed `--onboarding` could re-enroll / open a 2nd wizard | truthful wording; onboarding mutex; refuse if enrolled; refused wizard shows a box | `main.py run_onboarding_cli` | `test_single_instance.py` (park-the-wizard, refusal, lifetime, no box on normal path) | review D/E/G | **VERIFIED SOLVED (host)** |
| D-6/E-1/NEW-E1/NEW-E2 (stale sessions) | dead agent's 'active' row was adopted; later: legacy table missing column broke startup; UPDATE took write lock needlessly; blanket `except: pass` masked errors | read-first; migrate only when needed; re-raise non-duplicate ALTER errors; end with NULL `ended_at_ms` (unknown, not invented) | `buffer/sqlite_store.py` (`end_stale_active_sessions`, `_ensure_local_sessions_table`), `main.py` | `test_single_instance.py` (stale, live-agent untouched, ended-row untouched, legacy ×2, held write lock, real-cause, already-migrated) | reviews E/F/G | **VERIFIED SOLVED (host)**; part of F3 chain (VM item 6) |

Note on `sqlite_store.py`: a Phase-1-era file; it now differs from its Phase 1 hash (`1abd1c05976c`
→ `caee372fcae0`) by the new method + the narrowed except. Full Phase 0/1 regression inside the 528 is
green.

## 13. Fixed + Awaiting VM/Human Verification

| ID | What is fixed | Host proof | What only the VM can prove (FIX_VERIFICATION_LOG checklist item) | Status |
|---|---|---|---|---|
| NEW-A2 (F3) | allow shutdown; on end-session stop+flush+end session with reason; each closing step isolated and logged | through pystray's real `_dispatcher`; real hidden windows 30/30; real Restart Manager | real sign-out and `shutdown /r` with **real hooks** within the OS time budget (items 5, 6) | FIXED — AWAITING VM/HUMAN VERIFICATION |
| OI-19 (F4) | Setup never writes the Run value; uninstall deletes it | static tests; ISCC compiles `[Code]` | fresh install / reinstall over existing value (items 1, 2) | FIXED — AWAITING VM/HUMAN VERIFICATION |
| OI-20 (F4) | AppMutex = agent mutex; RM can close the app (F3) | static; RM on a pythonw child | Setup/Uninstall prompt with agent running; nothing left after uninstall (items 3, 4) | FIXED — AWAITING VM/HUMAN VERIFICATION |
| OI-01 interim (F5) | Ready button "Finish"; truthful copy (^ / right-click); one notification after enrollment | `test_finish_flow.py` | toast actually appears within 5 s; not at later logins (item 9) | PARTIALLY SOLVED (interim by design); real fix BLOCKED on D5 |

The 10-item **human VM acceptance checklist** is at the end of `.claude/phase2/FIX_VERIFICATION_LOG.md`
(use exe 04B03DFA… / installer 7C8840A3…, kill old-build agents first, fictional data only).

---

## 14. Current Open Items (reconciled register)

> **PARTLY SUPERSEDED 2026-10-09** — G-2, NEW-A5 and G-1 are done, NEW-B5 is done, NEW-B6 is new. The live register is `.claude/phase2/OPEN_ITEMS.md`. See §U-8.

Material / gating:

| ID | Problem | Status | Root cause | Next action | Blocker | Expected phase (§29) |
|---|---|---|---|---|---|---|
| **G-2** | Tray menu actions (Start Session, Pause, Resume, End Session, Settings) fail silently | OPEN — UNPROVEN at runtime (PROVEN from code that pystray swallows exceptions from menu callbacks) | `pystray._win32._on_notify` → `descriptors[i](icon)` inside `_dispatcher`'s try/except → `icon._log.error` → nothing reads it in the frozen app (no logging handler; `sys.stderr` is None) | §15 | none — authorized next | R1 |
| **NEW-A5** | Uninstall keeps `~/.guardianx`; reinstall skips onboarding + consent; consent version not stored | OPEN — DECISION REQUIRED | §17 | §17 | user ruling | R1 |
| OI-16 / D5 | No visible normal state architecture | DEFERRED (user) | — | Step 5 ADR after R1 | R1 gate + user | R2 |
| OI-01 | "Finish & Open GuardianX" | PARTIALLY SOLVED | no window exists | D5 | D5 | R2/R3 |
| OI-04 | Generic/AI-looking visual design | OPEN | no design system | UX_SPEC Gate 1 | R1, D5 | R2/R3 |
| OI-05 | Journey order/content | OPEN (D6 approved) | engineer-written flow | Gate 1 | — | R3 |
| OI-06 | Participant-facing jargon | OPEN (D4 approved) | §10 H14 | copy deck + sweep test | — | R3 |
| OI-07 | First name only | OPEN (D1 approved) | contract said so | implement Full Name + dated notes | — | R3 |
| OI-08 | Password lacks number/symbol | OPEN (D3 approved) | length-only check | implement | — | R3 |
| OI-09 | Recovery answers masked | OPEN (D2 approved) | `is_password=True` | implement | — | R3 |
| OI-10 | Review screen poor | OPEN (D2 approved) | dumps internals | redesign | — | R3 |
| OI-11 | Icon rejected by user | OPEN | procedural shield | preview sheet → user approval | — | R3 |
| OI-15 | Phase 2 gate artifacts (VM install, 10-min profile, DPI, §0.6 review) | OPEN | never done for current build | R5 | everything before | R5 |

Non-material / recorded:

| ID | Item | Status |
|---|---|---|
| G-1 | test gap: suppressing a held-write-lock ALTER error survives | OPEN, non-gating (fold into R1 test hardening) |
| OI-17 | `local_sessions` created by `TrayApp.__init__`, not at Start Session (contradicts a code comment / Decision 11 wording) | OPEN, non-gating candidate |
| OI-18 | frozen idle agent ~41–44 MB vs Phase 1's 29.36 MB (source run) | TBD — becomes material if the D7 profile fails RAM 50 MB |
| NEW-A3 | Tk/Tcl/PIL.ImageTk imported at module level in the agent (contradicts Ruling C intent) | TBD (with OI-18, D5) |
| OI-22 | near-duplicate recovery questions accepted (casefold-only distinctness) | non-gating candidate (R3) |
| NEW-A4 | Ready "Pin to taskbar" advice refers to the wizard's taskbar button | non-gating (R3) |
| NEW-A6 | first launch after install ≥7 s silent | non-gating |
| NEW-A7 | agent.log contains the Windows username in paths; never rotated | non-gating |
| NEW-A8 | step4b screenshot `141207.png` shows a real-looking personal email | **DECISION REQUIRED** (redact preserved copy?) |
| NEW-D4 | dev-only: `notify.log` `print()` UnicodeEncodeError on cp1252 console | non-gating |
| OI-14 | copy says "sent about once a minute" in an offline build | non-gating limitation |
| OI-12 | taskbar auto-pin | NOT A DEFECT (banned; manual pin only) |
| — | mutex squatting by hostile code in the session; legacy empty Run value on pre-fix installs; old-build agents hold no mutex; version string 0.2.0 reused across builds | accepted limitations (identify builds by hash) |

---

## 15. G-2 Detailed Status (CURRENT WORK PACKAGE, part 1)

**Original finding:** review G (`.claude/phase2/reviews/G_final_adversarial.md`), "inferred from
code": an exception in a tray menu action is swallowed by pystray; no log line, no message. D-5 fixed
this class only for `_stop_and_exit` (Quit and Windows end-session).

**Trace (current code):**
```
Participant right-clicks the shield (or presses its menu)
→ Windows WM_NOTIFY to pystray hwnd → pystray._win32._dispatcher (try/except-all)
→ Icon._on_notify (WM_RBUTTONUP) → TrackPopupMenuEx → descriptors[index-1](icon)
→ pystray MenuItem.__call__ → TrayApp._start / _pause / _resume / _end_session / _settings / _quit
→ store (start_local_session / end_local_session) and CollectorSession (start / stop)
→ TrayApp._refresh() (icon colour + title)       ← feedback today = icon colour + tooltip text only
Exception anywhere above → _dispatcher → icon._log.error(...) → LOST in the frozen app.
Left click → Icon.__call__ → default menu item → none defined → nothing happens.
```
Files: `agent/src/ui/tray.py` (all actions), `agent/src/collector.py` (`start()`, `stop()`),
`agent/src/buffer/sqlite_store.py` (`start_local_session`, `end_local_session`),
`agent/src/main.py` (`launch_settings`, `_launch_ui_subprocess`), `agent/src/ui/notify.py`,
pystray 0.19.5 `_win32.py` (`_dispatcher`, `_on_notify`) and `_base.py` (`MenuItem.__call__`).

**Failure modes (all HYPOTHESIS / inferred from code — reproduce each BEFORE fixing):**
- `_start`: `start_local_session` raises → nothing changes, silent. If `session.start()` raises
  *after* the active row was inserted and `_session_active = True` → an 'active' row with no running
  collector; status text says "paused"; silent; next start closes it as stale.
- `_pause`: `session.stop()` raises → `_refresh` not called; state uncertain; silent.
- `_resume`: `session.start()` raises → stays paused; silent.
- `_end_session`: `stop()` raises → `end_local_session` never called; `_session_active` stays True.
- `_settings`: `Popen` failure → silent.
- `_quit`: isolated + logged (D-5), but no participant-visible message.

**Requirements involved:** Urgentfixes rules 12–13 (no silent failures, no swallowed startup
failures); `CLAUDE.md` "Under pythonw there is no console … fatal paths report through ui/notify.py";
Directive Phase 2 step 5 (wire Start/Pause/End).

**Acceptance (from review G, extend as needed):** with `start_local_session` raising, agent.log names
the error, a message box appears, and the collector is not running. Same pattern for every action;
state must remain consistent (no orphan active row with a stopped collector, no session left
active after a failed End). Tests must drive the real pystray dispatch path (see
`test_end_session.py`'s pattern: real `Icon` from `TrayApp._create_icon()`, fake hwnd in
`Icon._HWND_TO_ICON`, `pystray._win32._dispatcher`), plus mutation checks.

**Compatibility with D5:** put the error handling and state transitions in a single action layer on
`TrayApp` (or a small controller it owns), not inside pystray callbacks, so a future Home window can
call the same actions with the same guarantees. Do **not** build a window to show errors.

**Related lifecycle cases to keep correct:** startup/autostart (`--background` is NOT implemented —
autostart launches open no window today simply because nothing opens a window), second launch (box),
crash/restart (stale close), shutdown/sign-out (F3), duplicate invocation (F2).

---

## 16. Start Session — a Product + State-Machine Question

Do not treat Start Session as "wire a button". The next engineer must **propose** the state machine
and semantics and get them **approved by the user** together with G-2. Nothing in the table below is
an approved product design — it is what the code does today. What the current code does (PROVEN from code, `tray.py`, `collector.py`,
`sqlite_store.py`, `main.py`):

| Question | Current behaviour |
|---|---|
| What does Start Session do? | Creates a **new** local session: id `PHASE2-LOCAL-DEV-SESSION-<unix>-<hex6>`, `started_at_ms = time.perf_counter()*1000` (**monotonic, not wall clock**), `status='active'`; then `CollectorSession.start()` (installs hooks, starts sampler + epoch threads). |
| Resume vs Start | Resume restarts the collector on the **same** session id (Decision 19). Start always makes a new one. |
| Availability | "Start Session" visible/enabled only when no session is active; "Pause" only when active and running; "Resume" only when active and not running; "End Session" only when active. |
| Pause | `collector.stop()` → final partial-epoch flush; session stays 'active' ("paused"). Re-registration never runs while paused (binding requirement). |
| End Session | `collector.stop()` + `end_local_session(reason=None)` → 'ended'. |
| After End | Start creates a new session. |
| Already active | Start is hidden. |
| After restart / crash / kill / power loss | The agent ends any 'active' row at startup with reason "GuardianX stopped without ending the session (found at next start)", `ended_at_ms` NULL. Participant must press Start again. (`TrayApp` still has adoption code, kept because `test_tray_app_recovers_active_session_on_launch` pins it; in production no active row can exist when TrayApp is built.) |
| Shutdown / sign-out | F3: stop+flush+end with reason "Windows signed out or shut down" (or "closed by Windows to install or remove GuardianX"). |
| What the participant sees | Icon core colour (running mint / paused amber / stopped slate) + tooltip/status text. No window, no notification on Start. Errors: nothing (G-2). |
| Consent check at Start | None beyond "enrolled" (ties into NEW-A5). |

Documents to read to define it properly: Directive Phase 2 step 5 and the Session Instructions /
Ready screen requirements; `build_spec.html` §01 (onboarding), §04 (contextual fields captured at
session start — Phase 4), §05 (`/v1/sessions/start`, `/v1/sessions/{id}/end` — Phase 3);
PHASE2_SESSION_PROMPT §3.3 and §4 item 11 ("Mark the session ended"); `session_instructions.py`
(what participants are told); `PROJECT_CONTEXT.md` §5; code comments citing Decisions 11 and 19.
Open questions for the design: wall-clock timestamps for local sessions; whether Start must verify
consent validity (NEW-A5); feedback on success/failure; what "Start" means when collection fails to
start; how the future Home window (D5) shows the same states.

---

## 17. NEW-A5 Detailed Status (CURRENT WORK PACKAGE, part 2)

**Central rule to preserve: PARTICIPANT DATA PERSISTENCE ≠ CONSENT VALIDITY.**

Trace (PROVEN from code unless stated):
```
INSTALL      installer.iss copies program files; writes nothing in ~/.guardianx; no Run value.
ENROLLMENT   first agent start: not enrolled → wizard child → Consent screen (checkbox-gated,
             CONSENT_VERSION "2026-09-15.v3", text marked "DRAFT FOR REVIEW – ECU") → Account →
             Recovery Qs → Review → Confirm: DevStubEnrollmentClient.enroll(payload incl.
             consent_version) — payload DISCARDED (Phase 2 has no server) → client_state:
             enrollment="dev-stub", autostart → Run value (if chosen) → Ready → Finish:
             onboarding_completed="1".
CONSENT      NOT persisted locally: no consent version, no timestamp, no record. Enrollment flag is
             the only gate.
COLLECTION   gated only by is_enrolled() (agent reaches the tray) + participant pressing Start.
UNINSTALL    removes program dir, Start Menu/desktop shortcuts, Run value (F4). Leaves
             ~/.guardianx: epochs.sqlite (buffer incl. any UNSENT epochs, client_state, local_sessions),
             -wal/-shm, agent.log.
REINSTALL    agent start → enrolled=True → straight to tray → Start Session available → collection
             under the OLD enrollment, no consent shown. PROVEN at runtime: VM run 1
             (.claude/phase2/evidence/step4_vm/07_agent.log lines 59–118: every start after
             uninstall + reinstall logs `enrolled=True onboarding_completed=1`).
VERSION CHANGE  a new CONSENT_VERSION in a new build cannot be detected for an enrolled participant
             (nothing to compare against).
```
Files: `agent/installer/installer.iss`, `agent/src/main.py` (enrollment gate), `ui/onboarding/review.py`
(writes), `ui/onboarding/consent.py` (version), `ui/onboarding/flow.py`, `buffer/sqlite_store.py`
(`client_state`, `is_enrolled`), `sync/enroll_client.py`. Requirements: AGENT_BRIEFING §4 (no
collection without consent; PII isolation), Directive Phase 2 Consent + step 4 ("Nothing is written to
consent_records or participants until the participant has passed Consent and confirmed at Review"),
PHASE2_SESSION_PROMPT §4 item 8 (consent version scheme), build_spec §02 (`consent_records`) / §05
(`/v1/enroll`).

**Status: OPEN — DECISION REQUIRED.** The user must rule on: what uninstall means (withdrawal? data
deletion? retention of unsent epochs on the device?); whether reinstall must re-show consent always,
or only when the consent version changed; whether the local agent must persist the accepted consent
version (and timestamp) to gate collection; what happens to an inconsistent state (enrolled but no
consent record; local data present but program reinstalled). Present options with a recommendation;
do not decide silently. Implementation touches the Phase 2 close-before-submit invariant (no rows
before Review confirm) — keep `test_close_before_submit_invariants` green.

---

## 18. D5 — Deferred Decision

- **What:** the visible normal-state architecture — what GuardianX shows when launched, after Finish,
  on second launch; how a Home/Main window relates to the tray; which process owns it.
- **Why deferred:** the user explicitly deferred it on 2026-10-08 ("Do NOT choose the architecture
  yet. Complete the ADR measurements and the F6 architecture review first. Then bring the ADR and
  recommendation to me").
- **Options documented (PLAN §3 F6):** A mutex + notice, tray only (≈ today's interim); B one process —
  Tk Home on the main thread, pystray detached, mutex + named event; C separate Home process + polled
  `client_state` command row; D separate Home process + named pipe + authkey + command whitelist.
- **Measurements required:** throwaway spikes **on the frozen build** (OI-18), Phase-1 sampling
  method, Home shown/hidden/toggled ×50: mean + peak RSS, mean CPU %, thread stability, activation
  latency. Contract gates only: mean RAM < 50 MB, mean CPU < 2.0 %. 37.5 MB is a preferred margin,
  **not** a gate (exceeding it is recorded as risk, not rejection).
- **Process:** MEASURE → DOCUMENT (ADR in FORENSIC_REPORT) → FRESH forensic architecture reviewer
  (not the reviewer who did the forensics) → USER DECISION (D5) → implement (L2) → verify.
- **Interactions:** Option B would amend Ruling C (needs explicit approval). NEW-A3 (Tk already in the
  agent) and OI-18 (frozen ~42 MB idle) affect the memory budget. The single-instance guard (F2) is
  common to all options; second-launch behaviour (today a box) becomes "bring Home forward".
- **G-2 compatibility:** keep actions in a UI-agnostic layer (§15).

## 19. Approved / Deferred Decisions

| ID | Status | Decision (user's words summarized) | Source | Constrains | Changeable? |
|---|---|---|---|---|---|
| D1 | APPROVED | One **Full Name** field, payload `full_name`; no Western first/last assumption; PLAN §7 validation (trim, collapse spaces, 2–100 chars, ≥1 letter any script, reject control/bidi/format chars, allow ZWJ/ZWNJ, hyphens, apostrophes, periods, digits) | STATE.md, PLAN.md §0/§7 | account, review, payload, spec §02/§05, Briefing/Context dated notes | Only by the user |
| D2 | APPROVED | Review shows each recovery question + "Answer set ✓" + Edit; never answers on Review; answers visible only while typed | STATE.md | review, security_questions | user |
| D3 | APPROVED | Keep 10-char minimum; require ≥1 number and ≥1 symbol | STATE.md | account, §05 text | user |
| D4 | APPROVED | Plain-language feature descriptions in consent; strengthen (not weaken) the test | STATE.md | consent.py, `test_consent_and_instructions_disclosures` | user |
| D5 | **DEFERRED** | ADR + measurements + fresh reviewer, then user decides | STATE.md | Home/window/process model; OI-01 | user |
| D6 | APPROVED | Startup Preference → screen 8 after Review; flow stays 10 screens | STATE.md | flow order; autostart write moves to that screen | user |
| D7 | APPROVED | Final 10-min profile measures the process that ships; CPU 2.0 %, RAM 50 MB, 10 min, all other gate rules unchanged | STATE.md | phase1_profile changes only under Ruling B rules | user |
| P1 | APPROVED (used) | Safeguarded host reproduction (scratch USERPROFILE, snapshots, STOP rules) | STATE.md | any future host run of the exe must follow the same safeguards | user |
| §12 | APPROVED | Final-review architecture materiality: MATERIAL only with a concrete failure scenario/contradiction/unjustified risk + named simpler alternative | PLAN.md §12 | final review | user |
| Rulings A–D | APPROVED 2026-09-15 | A hook-restart failure handling; B phase1_profile may report re-registration stats (constants/verdict unchanged); C UI in separate short-lived processes, Settings single-instance; D PyInstaller in a venv outside the repo | IMPLEMENTATION_DIRECTIVE.md ~line 186 | collector, profile tool, process model, build | user |
| Human-gate rule | APPROVED 2026-09-14 | For human-operated gates the operator runs; the reviewer audits the durable artifact and re-runs everything automatable | IMPLEMENTATION_DIRECTIVE.md §0.6 note | all human gates | user |
| Numbered Decisions 1–19 | APPROVED (earlier) | e.g. 1 dev-stub enrollment/markers, 2/17 autostart written only at confirm, 4 device id, 5 Tkinter, 6 Inno per-user, 7 unsigned binary disclosed, 8 DPI, 11 local_sessions, 15 frozen spec path, 16 answer normalisation, 19 Pause/Resume semantics | PHASE2_SESSION_PROMPT.md §4 and code comments | — | user (not individually re-verified for this handoff) |

**Open — DECISION REQUIRED:** NEW-A5 policy; G-2 + Start Session design approval (approval phrase,
§34); NEW-A8 screenshot redaction; when to update the stale `PHASE_LOG.md`/`CLAUDE.md` banners; removal
of transport artifacts and of the `.bat` launchers (CLAUDE.md: "must be deleted or superseded once
Phase 2's installer exists" — ask before deleting).

---

## 20. Protected Invariants — DO NOT BREAK

> **2026-10-09: the CONSTANTS and the gate-tool hashes in this section are still correct and still binding. Several SOURCE hashes are now stale — see §U-11 for the current values.**

| Invariant | Value | Defined in |
|---|---|---|
| CPU gate (mean) | `CPU_GATE_PCT = 2.0` | `agent/tools/phase1_profile.py:64` |
| RAM gate (mean) | `RAM_GATE_MB = 50.0` | `agent/tools/phase1_profile.py:65` |
| Minimum profile duration | `GATE_MIN_MINUTES = 10.0` | `agent/tools/phase1_profile.py:77` |
| Phase 0 tolerance | `GATE_TOLERANCE_PCT = 5.0` | `agent/tools/phase0_sensor_validation.py:82` |
| S-A burst span | `BURST_ADVISORY_S = 15.0` | `agent/tools/phase0_sensor_validation.py:125` |
| Phase 0 tool hash | `47aed08d3f72…` (binds the accepted transcript) | do not edit the tool |
| Phase 1 tool hash | `12c8a6a2954e…` | change only under Ruling B / D7 with tests + recorded hash |
| Accepted evidence | `~/.guardianx/phase0_gate_results_2026-09-14_0216.txt` (`be98ae28…`), `phase1_gate_results_2026-09-14_1158.txt` (`77d3aa82…`) and all other files in the real `~/.guardianx` | never modify; **never let any test or run write to the real ~/.guardianx** |
| Other frozen-baseline files | `collector.py 0b9590fd0008`, `hooks/keyboard.py f32f27fe73a8`, `shared/feature_spec.yaml ea3af68f190e`, `REVIEW_LOG.md d91b603bcb1d` (append-only) | PHASE2_SESSION_PROMPT §5 |

Also: no gate weakening; no test weakening (changes only with a stricter or equivalent replacement,
logged in the QA_REPORT test-change ledger); no integrity-flag suppression; never clamp out-of-bounds
values (quarantine); no false evidence; no edits to accepted historical evidence; never delete an
`[OPEN]` line; no silent scope expansion; **no commits unless the user explicitly asks**; never package,
print or commit `.env`; never write HKLM; never pin to the taskbar programmatically; never inject
synthetic keystrokes; no bare `except: pass`; never call stdlib `platform` OS queries in agent code;
never run the real hooks in tests (Appendix C plugin); never use the real mutex names in experiments.

---

## 21. Verification Philosophy

```
BASELINE → write the test from the requirement → run on current code → FAIL (proves the defect)
→ FIX → PASS → deliberately REVERT/MUTATE the fix → FAIL (proves the test bites)
→ RESTORE → verify the file's SHA-256 equals the pre-mutation hash
→ TARGETED TESTS → FULL REGRESSION (no-hook plugin, fake HOME) → ADVERSARIAL / MUTATION
```
Why: every real defect in this repository was found by executing the broken branch; several earlier
"verified" claims were false (§26). Rules learned the hard way:
- Only **valid** mutants count (a mutant that is a syntax error "fails" at collection — not a catch).
- A test that passes on correct code and is never mutated proves nothing.
- Tests with fakes can miss production paths (D-6 regression was missed because the test used a fake
  TrayApp) — prefer the real object where feasible.
- Expected values are derived from the spec by hand, never captured from output.
- **IMPLEMENTED ≠ VERIFIED SOLVED. SOURCE PROOF ≠ RUNTIME PROOF. HOST PROOF ≠ VM PROOF.
  AUTOMATED PROOF ≠ HUMAN-OPERATED PROOF.**
- Suite command (Appendix C; run from the repo root; plugin file in your session scratchpad, never in
  the repo):
  ```
  PYTHONDONTWRITEBYTECODE=1 HOME=<scratch fake home> USERPROFILE=<scratch fake home> \
  PYTHONPATH=<folder containing nohook_plugin.py> \
  python -m pytest agent/tests -q --no-header -p no:cacheprovider -p nohook_plugin
  ```
  Expect `528 passed` and the `[nohook plugin] inert listeners …` line. Plain `pytest` installs REAL
  OS hooks.
  > **2026-10-09: the command is still exactly right; the FIGURE is historical. Expect `653
  > passed` now (verified 2026-10-09). See §U-12.**

## 22. Independent Verifier Model

MAIN AGENT implements → INDEPENDENT VERIFIER (a subagent with no build context) attacks the actual
implementation (re-runs suite, writes its own mutants, stress-tests with real OS objects where safe) →
defect → MAIN fixes and re-tests → **same** verifier re-checks only the correction and any new issue
→ repeat until convergence → final focused adversarial pass. The main agent must tell the verifier
*how* each fix works (root cause, files, tests, expected behaviour), not just "fixed"; the verifier
must return evidence, never "looks good". Max 2 concurrent specialists, usually 1; reports ≤1,500
tokens; specialists are read-only except their own report file. The 2026-10-08 loop's reports are
`.claude/phase2/reviews/A…G`; the record is `FIX_VERIFICATION_LOG.md`.
**Distinct from §0.6:** these reviews are NOT the Directive §0.6 phase-closure review. That review is
still owed for Phase 2 (REVIEW_LOG.md has no Phase 2 entry) and comes at the end (R5).

## 23. Human / VM Boundary

| Item | Machine (Claude) can verify | User must do | Evidence required |
|---|---|---|---|
| Unit/integration behaviour | yes (suite, mutations, harnesses with inert hooks) | — | test output, hashes |
| Frozen build content | yes (bytecode/module comparison, hashes) | — | hashes |
| Installer script correctness | yes (static, ISCC compile to scratch) | — | — |
| Install / reinstall / uninstall behaviour | prepare kit, analyse evidence | run Setup/uninstall in the VM | registry exports, 4688/4689, screenshots |
| Onboarding interaction | inspect screenshots/logs | click through, fictional data | screenshots per screen, agent.log |
| Manual launches (desktop, Start Menu), tray, overflow | analyse audit/logs | click; hover each tray icon; screenshot **before** focus leaves the flyout | screenshots, 4688, agent.log |
| Shutdown / sign-out with real hooks | — | perform in VM | DB rows after reboot, agent.log |
| DPI 125/150 | — | change scaling, sign out/in, screenshot | `DPI_SCREENSHOT_SHEET.md` set |
| Phase 1 live profile (D7) | audit the artifact | operator at keyboard ≥10 min | `phase1_gate_results*.txt` |
| Phase 0 gate | audit | operator with stopwatch (only if re-run is ever required) | gate artifact |

Claude cannot click in the VM and must never claim a human step happened without the user's report
and evidence. Programmatic launches are allowed only for separately approved forensic tests (P1-style
safeguards), never as a substitute for human verification.

## 24. Build / Release / VM Knowledge

- **Host:** Windows 11 Home Single Language 26200.9550 (`LAPTOP-DTO6PBGC`, user `seif alaa`), Python
  3.14.0 at `C:\Python314`; user site-packages hold the runtime deps (psutil, pynput, pystray 0.19.5,
  Pillow, PyYAML, pytest).
- **Shell quirks:** console is cp1252 → set `PYTHONIOENCODING=utf-8` when printing the Arabic path;
  Windows PowerShell 5.1 misreads BOM-less UTF-8 `.ps1` (write scripts as UTF-8 **with BOM** or pure
  ASCII); never run Python with cwd = `agent/src` (the project's `agent/src/platform` package shadows
  the stdlib `platform`); always `PYTHONDONTWRITEBYTECODE=1` / `python -B` (never `-E`, which disables
  it); line endings are **mixed per file** (e.g. `main.py`, `sqlite_store.py` CRLF; `tray.py`,
  `single_instance.py`, `device_id.py`, `autostart.py` LF) — preserve each file's style; Git-Bash
  `grep $'\r'` line-ending checks are unreliable — check bytes with Python.
- **Build (PyInstaller 6.22.3, onedir):** venv **outside the repo**; `pip install -r requirements.txt
  pyinstaller`; set `PYTHONDONTWRITEBYTECODE=1`; from the repo root run
  `python -m PyInstaller --noconfirm --clean --distpath dist --workpath <outside-repo> agent\installer\guardianx.spec`.
  Then assert: `dist\GuardianX\GuardianX.exe` exists; no `.env`, `.env.example` or `__pycache__` in the
  bundle; `dist\GuardianX\_internal\shared\feature_spec.yaml` hash-identical to `shared\feature_spec.yaml`;
  `_internal\agent\installer\icon.ico` present. The previous session's script
  (`build_guardianx.ps1`) and venv live in a **session-temporary scratchpad that may be gone** — recreate.
  Known benign warnings: missing `collections.abc` (frozen in 3.14), pwd/numpy/olefile/defusedxml/Xlib/
  AppKit/Quartz/evdev, pystray gtk SyntaxWarning; PowerShell's `NativeCommandError` wrapper around
  PyInstaller INFO lines.
- **Installer:** Inno Setup 6.7.3, `C:\Program Files (x86)\Inno Setup 6\ISCC.exe agent\installer\installer.iss`
  → `dist\GuardianX_Setup_v0.2.0.exe`. Per-user (`{localappdata}\Programs\GuardianX`), lowest
  privileges, unsigned (Decision 7 — SmartScreen will warn), "Non-commercial use only" Inno banner.
  **Version string 0.2.0 is reused by every build — identify builds by SHA-256.** Compile-only checks
  should use `/O<scratch dir>`.
- **VM:** VMware Workstation, VM `GuardianX-Win11-Clean`
  (`C:\Users\seif alaa\OneDrive\Documents\Virtual Machines\GuardianX-Win11-Clean\`). **Encrypted**
  (`vmrun` needs a password) → human-operated. Shared folder `VM_FILES` = repo `VM_FILES\` (read/write)
  → guest `\\vmware-host\Shared Folders\VM_FILES`. Guest: `SEIF-LAPTOP`, user `seifa`, Win11 Home
  26200, 1024×768, kit drive `E:` (a local volume). The snapshot named **"GuardianX-Clean-Baseline"
  was NOT clean in run 1** (contained 2026-10-07 GuardianX state); run 2 used a genuinely clean state
  (build 26200.9168, all 9 traces absent) — its snapshot name was not recorded. The VM may still have
  GuardianX agents running from run 2 → revert/kill before any new run. Windows 11 puts new tray icons
  in the overflow by default.
- **Kits:** `VM_FILES\step4b\` (kit v2: clean-baseline check, PID-matched audit self-test, UTF-8,
  calibrated tray probe). Lessons: never instruct the operator to click elsewhere before an overflow
  probe; require hover-tooltip screenshots of tray icons.
- **Transport/stale artifacts (remove at closure, ask first):** repo-root `GuardianX_Setup_v0.2.0.exe`
  and `VM_FILES\GuardianX_Setup_v0.2.0.exe` (2026-09-16 build `F1E1EB40…`, pre-diagnostics);
  `VM_FILES\step4*\GuardianX_Setup_v0.2.0_step2_diagnostic.exe` (`703B5A95…`, diagnostic build);
  `dist\`; root `vm_install_checks.ps1`, `DPI_SCREENSHOT_SHEET.md`; `.pytest_cache` (dated
  2026-08-29, pre-existing); `gitest\` (dated 2026-08-29, origin not established).

## 25. Known Risks / Engineering Landmines

| Risk | Why it matters | What could go wrong | Check | Files |
|---|---|---|---|---|
| pystray swallows exceptions (window procedure) | silent failures | any handler/menu action failing invisibly | G-2; test via `_dispatcher` | `tray.py`, pystray `_win32.py` |
| pystray private `_message_handlers` | end-session handling depends on it | a pystray upgrade silently drops it | `test_end_session.py` drives the real dispatcher; logged if missing | `tray.py` |
| Process duplication | double collection | removing/reordering the lock | `test_single_instance.py`, `test_duplicate_collection.py` | `main.py`, `single_instance.py` |
| Lock held during fatal/DPI error box | a second launch then says "already running" | confusing message (low) | review D note | `main.py` |
| SQLite shared connections | `OperationalError: not an error` | sharing a connection across threads | per-thread connections | `sqlite_store.py` |
| Write locks / busy timeout 30 s | startup abort | adding writes on the startup path | NEW-E1 test | `sqlite_store.py`, `main.py` |
| Legacy buffers | old `local_sessions` without `ended_reason` | migration skipped → crash | legacy tests | `sqlite_store.py` |
| Session timestamps are `perf_counter` | meaningless across reboots | cross-boot arithmetic | §16 design | `tray.py` |
| Consent not persisted | reinstall collects under old consent | NEW-A5 | §17 | `review.py`, `installer.iss` |
| Real ~/.guardianx | holds accepted Phase 0/1 evidence | a test/run writing to it | conftest fake home; P1 safeguards | `conftest.py` |
| Real hooks in tests | captures the developer's input | plain `pytest` | Appendix C plugin | — |
| Frozen vs source differences | Phase 1 measured source | RAM gate on the shipped process | D7 profile on frozen | `phase1_profile.py` |
| Tk in agent (NEW-A3) | memory | D5 option choice | measure | `main.py` imports |
| Non-ASCII repo path | `.lnk` ANSI marshalling, cp1252 consoles, BOM-less PS scripts | broken shortcuts/scripts | quote paths; BOM | everything |
| Installer version reuse | wrong build tested | confusing evidence | compare SHA-256 | `installer.iss` |
| Old-build agents | hold no mutex; Setup can't see them | false VM results | kill before tests | — |
| VM "clean" snapshot | not clean in run 1 | contaminated evidence | kit v2 clean-baseline check | `VM_FILES\step4b` |
| Evidence PII | real-looking email in a preserved screenshot | leakage if `.claude/` is ever committed | NEW-A8 decision | `.claude/phase2/evidence/step4b_vm/screenshots_host/` |
| Stale top-level docs | wrong picture of the project | trusting PHASE_LOG/CLAUDE.md banners | this handoff §26 | `PHASE_LOG.md`, `CLAUDE.md` |

## 26. Previous False / Overconfident Claims (learn from them)

| # | Old claim | Actual result | How discovered | Rule now |
|---|---|---|---|---|
| 1 | `PHASE_LOG.md`/`CLAUDE.md` describe the current state | Both are stale: they still say Inno Setup is not installed / no installer compiled, quote 457/480 tests, and know nothing of the 2026-10-08 recovery | this handoff's inspection | Trust `.claude/phase2/` + this handoff. **Do not "synchronize" stale top-level documents to make them look current**; update them only when the corresponding milestone is actually closed and the user-approved workflow calls for it |
| 2 | "Phase 2 Final Report": 100% scaling verified; `~/.guardianx` untouched; "2 lines" changed in test_collector; `--duration 600` | false / wrong (3 lines; flag is `--minutes 10`) | 2026-09-16 forensic check | Treat reports as untrusted until re-derived |
| 3 | `installer.iss` comment: "`dontcreatekey` means setup never creates it" | Setup wrote `GuardianX=""` on every install | VM run 1 + Inno's own help | Read vendor docs for every flag; verify in a VM |
| 4 | "Source shows no console path" (Steps 2–4) | `platform.system()` can spawn `cmd.exe` | clean rerun 4688 audit | Indirect stdlib behaviour counts |
| 5 | "Participant cannot reach Start Session" | icon was reachable in the overflow | review A, screenshot 141957 | Separate "undiscoverable" from "unreachable" |
| 6 | "Overflow probe blind on build 26200" | unproven — the kit made the operator dismiss the flyout | review A | Kit design is evidence too |
| 7 | Step-4 kit self-test "whoami event found" | matched whoami's conhost event | my own inspection | Match events by exact PID |
| 8 | "02_analysis contains U+FFFD" | console rendering artefact; raw bytes held U+2014 | raw byte check | Check bytes, not rendered text |
| 9 | "python314.dll identical ⇒ platform.py identical" | non sequitur (platform lives in the PYZ) | review A | Compare the actual module |
| 10 | D-6 "verified by tests" | regressed legacy buffers (NEW-D1); tests used a fake TrayApp | review D before/after runs | Prefer the real production object in tests |
| 11 | A D-2 mutant "caught" | it was a syntax error | my own check of the exit code | Only valid (parsing) mutants count; rc 2 ≠ caught |
| 12 | Human report "two launch attempts" (run 1) / "onboarding completed" in the audit window | 17 Explorer launches; no onboarding inside the window | 4688 + agent.log | Human observation ≠ machine evidence; reconcile both |
| 13 | "Finish & Open GuardianX" (UI) | opened nothing | clean rerun | UI text must describe what the code does |
| 14 | Ready copy "near the Windows clock" | hidden in overflow on Win11 | screenshot | Test UX claims on the target OS |
| 15 | A subagent run with `python -E` | created 9 `__pycache__` dirs (removed) | disclosed by the verifier | Never `-E`; check `__pycache__` after every run |

## 27. Evidence / Artifacts

| Artifact | Path | Proves | Status | Protected | Regenerable |
|---|---|---|---|---|---|
| Phase 0 gate | `~/.guardianx/phase0_gate_results_2026-09-14_0216.txt` | Phase 0 PASS | accepted | **yes** | no |
| Phase 1 gate | `~/.guardianx/phase1_gate_results_2026-09-14_1158.txt` | Phase 1 PASS | accepted | **yes** | no |
| Step 3 host repro | `.claude/phase2/evidence/step3_f2/` (+ scripts, manifest) | tray-only agent, accumulation of agents, safe-path proof | proven (host) | keep | partly |
| Step 4 VM run 1 | `.claude/phase2/evidence/step4_vm/` (+ `derived_decoded_utf8/`) | 19 agents, no console from GuardianX, reinstall skips onboarding, empty Run value | non-clean baseline | keep | no |
| Step 4b clean rerun | `.claude/phase2/evidence/step4b_vm/` (`PRESERVED_SHA256.txt`, `kit_as_used/`, `screenshots_host/`) | OI-01 root cause, OI-21 mechanism, overflow icons | high quality | keep (**contains PII screenshot**) | no |
| Kit manifests | `.claude/phase2/evidence/step4_kit_manifest.txt`, `step4b_kit_manifest.txt` | kit integrity | — | keep | — |
| Reviews | `.claude/phase2/reviews/A…G_*.md` | independent findings/verdicts | final | keep | no |
| Fix record | `.claude/phase2/FIX_VERIFICATION_LOG.md` | every fix/verdict, VM checklist | current | keep | — |
| Current build | `dist\GuardianX\GuardianX.exe` `04B03DFA…`, `dist\GuardianX_Setup_v0.2.0.exe` `7C8840A3…` | — | from current source (47/47 modules matched by review G) | no | yes |
| Earlier screenshots | `EVE\Screenshot 2026-09-07 *.png` | earlier UI state | historical | keep | no |
| Stale installers | root + `VM_FILES\` (`F1E1EB40…`), `VM_FILES\step4*\` (`703B5A95…`) | — | stale | no | — |
| Official logs | `PHASE_LOG.md` (stale banner), `REVIEW_LOG.md` (no Phase 2 entry) | phase history | — | append-only | — |

---

## 28. CURRENT WORK PACKAGE — G-2 + NEW-A5

> **COMPLETED 2026-10-09** — implemented, independently verified on the host, and followed by NEW-B5. See §U-2, §U-3 and §U-4.

Scope authorized for the next session (once the user approves the design): G-2; Start Session /
session state-machine behaviour directly needed for G-2; NEW-A5 (per the user's ruling); directly
necessary tests; directly necessary state/doc updates in `.claude/phase2/`; defects the independent
verifier finds that are required to close G-2 or NEW-A5. Fold in G-1 (small related test gap) only if
the user agrees.

**Not authorized:** D5 / Home window; broad UX redesign; D1–D4/D6 implementations; unrelated
refactoring or bug fixes; gate/threshold changes; editing accepted evidence; commits. Unrelated
findings: record in OPEN_ITEMS, classify, do not fix.

**Definition of done (package):** G-2 and NEW-A5 each IMPLEMENTED → TESTED (BEFORE/FAIL/FIX/PASS/
mutate/restore) → INDEPENDENTLY ATTACKED → VERIFIED SOLVED; correction chains converged; targeted
tests + full regression (528 + new) pass; mutation/adversarial checks pass; no material issue open in
the package; protected invariants unchanged (§20 hashes/constants); 0 `__pycache__`; no commits;
`.claude/phase2/` updated. Then **STOP before D5**. Items needing the VM are marked FIXED — AWAITING
VM/HUMAN VERIFICATION and added to the VM checklist.

## 29. Combined Remaining Roadmap (five remaining phases)

> **R1–R5 are a consolidated execution structure for continuity; they do not override or create new
> product requirements. The formal requirements and approved decisions (§6, §19) remain
> authoritative.** The phase labels and their contents are a planning organization of work already
> required elsewhere — if a label or grouping here ever seems to conflict with `build_spec.html`,
> `IMPLEMENTATION_DIRECTIVE.md`, `Urgentfixes.md`, `.claude/phase2/PLAN.md` or a user decision, the
> formal source wins and the conflict is raised with the user.

```
R1 Operational core & lifecycle (G-2 + NEW-A5)  ──► R2 Architecture & UX foundation (D5 + Gate 1/2)
      ──► R3 Application & participant experience ──► R4 Security, QA & release hardening
      ──► R5 Final validation & release gate (Phase 2 closure)
```
Mapping to `PLAN.md` steps: R1 = new package (+ remaining Step 8 VM lifecycle items); R2 = Steps 5,
6–8 (L2), 9, 10; R3 = Steps 11–17; R4 = Steps 18, 20, 21; R5 = Steps 19, 22, 23, 24 + closure.
The human VM checklist (FIX_VERIFICATION_LOG) can run at any time; it must pass before R5 at the
latest — recommended once after R1 so one VM session covers F3/F4/F5 + G-2 + NEW-A5.

## 30. Phase-by-Phase Remaining Work

### R1 — Operational Core & Lifecycle — STATUS: PARTIALLY COMPLETED
- **Problem / why:** GuardianX must behave as a reliable desktop application before UX is built on it;
  silent failures and consent-gating gaps undermine a train-once dataset.
- **Already done:** F1, F2 (+ wizard guards), F3, F4, F5 interim, stale-session recovery — see §12–13.
- **Will design, then (only after approval) implement:** G-2 (action layer, feedback, consistent
  state on failure); **propose and obtain the user's approval for the Start Session state machine and
  semantics** — the *current implementation* semantics are known (§16), the final product design is
  NOT yet approved and still has open questions (consent validity at Start, wall-clock timestamps,
  success/failure feedback, what happens when collection fails to start, compatibility with D5);
  NEW-A5 per the user's ruling (consent persistence/validation, uninstall/reinstall behaviour,
  collection gating); G-1 test gap if approved.
- **Dependencies:** user ruling on NEW-A5; user approval of the Start Session / G-2 design; the
  approval phrase (§34).
- **Requirements:** Urgentfixes rules 12–13, §14; Directive Phase 2 steps 2–6; AGENT_BRIEFING §4.
- **Docs:** this handoff §15–17; `.claude/phase2/FIX_VERIFICATION_LOG.md`, reviews C–G.
- **Source:** `ui/tray.py`, `collector.py` (read-only unless strictly necessary — protected baseline;
  any change requires the Phase 0/1 regression subset and justification), `buffer/sqlite_store.py`,
  `main.py`, `ui/onboarding/review.py`, `consent.py`, `installer.iss`, `ui/notify.py`.
- **Tests:** `test_local_sessions.py`, `test_end_session.py`, `test_single_instance.py`,
  `test_onboarding_invariants.py`, `test_installer_script.py`, new G-2/NEW-A5 tests.
- **Gate:** G-2 = VERIFIED SOLVED and NEW-A5 = VERIFIED SOLVED with verifier convergence. Then STOP.
- **Verification:** BEFORE/FAIL/FIX/PASS + mutation; independent verifier loop; VM checklist items
  added for anything host-unprovable.
- **Next:** R2.

### R2 — Architecture & UX Foundation — STATUS: NOT STARTED (D5 DEFERRED)
- **Problem / why:** there is no deliberate visible application; the visuals are generic. A design
  system must exist before screens are rebuilt (so screen 2–10 are not improvised).
- **Already done:** options A–D documented (PLAN §3 F6); OI-18 observation; UX_SPEC skeleton with
  approved inputs D1–D4, D6 and the interim copy list.
- **Will implement:** Step 5 spikes on the frozen build → ADR → FRESH architecture reviewer → user D5
  decision → L2 implementation (Home/visible normal state, second-launch activation, tray ↔ Home,
  autostart `--background` behaviour). Then UX_SPEC **Gate 1** (complete spec: journey, layout,
  typography, colour tokens ≥4.5:1, 4/8 grid, components with all states, keyboard, every message,
  full copy deck incl. Home/Settings/tray, banned terms, iconography, DPI 100/125/150, annotated
  wireframes) → PRODUCT/UX review → user approval; then tokens + components + gallery → **Gate 2**.
  Arabic/RTL rules belong in Gate 1 (not yet specified anywhere — DECISION REQUIRED with the user).
- **Dependencies:** R1 gate; user D5 decision; user Gate 1 approval.
- **Requirements:** Urgentfixes §5–6, §14–17; PHASE2_SESSION_PROMPT §3.1A; Ruling C (may be amended
  only by approval).
- **Docs:** `PLAN.md` §3 F6 and §5 steps 5–10; `UX_SPEC.md`; `FORENSIC_REPORT.md` (ADR goes here).
- **Source:** `main.py`, `ui/tray.py`, new Home module, `ui/theme.py`, `ui/components.py`, `ui/icons.py`.
- **Tests:** new lifecycle/activation tests; primary-action-visible tests at simulated DPI.
- **Gate:** D5 approved + implemented + verified; Gate 1 and Gate 2 approved.
- **Next:** R3.

### R3 — Application & Participant Experience — STATUS: NOT STARTED (decisions D1–D4, D6 approved; interim OI-01 copy shipped)
- **Problem / why:** screens are technically functional but disconnected, jargon-filled, and
  untruthful in places; identity/password/recovery rules don't meet the approved decisions.
- **Will implement:** application shell + Home (per D5); onboarding shell (4-stage rail); screens in
  flow order from UX_SPEC (Splash, Welcome, How the study works, Consent, Account, Recovery questions,
  Review, Startup preference, Using GuardianX, Ready) + Settings; Full Name (D1, incl. dated notes in
  AGENT_BRIEFING/PROJECT_CONTEXT/Directive/build_spec/.env.example and consent text); password policy
  (D3, live checklist); recovery answers visible while typing + Review "Answer set ✓" + Edit (D2);
  consent plain language (D4, strengthen the test); Startup Preference to screen 8 (D6); jargon sweep
  test; icon preview sheet → user approval → `.ico` + tray glyphs; notifications/feedback; OI-22;
  NEW-A4.
- **Dependencies:** R2 gates.
- **Requirements:** Urgentfixes §6–13, §15–17; PHASE2_SESSION_PROMPT §3.1A; D1–D4, D6.
- **Source:** `ui/onboarding/*.py`, `ui/settings.py`, `ui/components.py`, `ui/theme.py`, `ui/icons.py`,
  `agent/installer/icon.ico`.
- **Tests:** `test_onboarding_invariants.py` (several copy assertions will change — ledger every change),
  `test_secrets_leak.py`, new validation tests (PLAN §7 list), jargon sweep.
- **Gate:** PRODUCT/UX review zero material + user sign-off; conformance table complete.
- **Next:** R4.

### R4 — Security, QA & Release Hardening — STATUS: NOT STARTED
- **Problem / why:** the integrated system must be attacked, not trusted because unit tests pass.
- **Will do:** SECURITY/ADVERSARIAL QA pass (consent bypass, enrollment abuse, credential/recovery
  exposure, logs, persistence, reinstall); mutation battery over all invariants (PLAN §7 list);
  lifecycle/concurrency/crash/shutdown/startup/tray/UI-state attack; full regression; NEW-A7, NEW-D4
  as decided.
- **Docs:** `SECURITY_REPORT.md`, `QA_REPORT.md`, PLAN §5 steps 18, 20, 21.
- **Gate:** zero material findings from independent reviewers.
- **Next:** R5.

### R5 — Final Validation & Release Gate (Phase 2 closure) — STATUS: NOT STARTED (OI-15 OPEN)
- **Problem / why:** readiness cannot be declared from source and unit tests.
- **Will do:** clean build + hashes; human VM install/onboarding/launch/tray/uninstall run with
  screenshots (VM checklist + Phase 2 gate icon checks); **D7 10-minute live profile of the shipped
  process** (constants unchanged); DPI 100/125/150 screenshots (`DPI_SCREENSHOT_SHEET.md`); Phase 0/1
  regression; evidence folder `EVE\<date>_phase2_closure\` with MANIFEST; **Directive §0.6 independent
  review → `REVIEW_LOG.md` Phase 2 entry, zero `[OPEN]`**; `PHASE_LOG.md` Phase 2 entry + banner;
  remove transport artifacts / `.bat` launchers with user approval.
- **Gate:** final reviewer MAY CLOSE with zero `[OPEN]`, distinguishing source/runtime/VM/human proof.

## 31. Dependencies / Sequence

```
User NEW-A5 ruling ─┐
User G-2+A5 design ─┴─► R1 implement ─► verifier loop ─► R1 VERIFIED ─► (VM checklist run, any time)
                                                                         │
R1 gate ─► Step 5 spikes (frozen) ─► ADR ─► fresh reviewer ─► USER D5 ─► L2 ─► Gate 1 ─► Gate 2
      ─► R3 screens/data/icon ─► R4 attack/mutation/regression ─► R5 VM + profile + DPI + §0.6 ─► close
```

## 32. Definition of Done

- **Current package:** §28.
- **Phase 2 (from PLAN §10):** zero MATERIAL OPEN; D1–D7 implemented as decided; ADR + UX_SPEC
  approved with conformance; suite + Phase 0/1 subset green; all mutations caught; VM lifecycle ×3;
  DPI 100/125/150 no material defect; 10-min profile PASS on unchanged constants; Phase 0/1 evidence
  hashes unchanged; final reviewer MAY CLOSE with zero `[OPEN]`; PHASE_LOG banner updated; transport
  artifacts removed; no commits.

## 33. Exact Files the Next Engineer Must Inspect

1. This file. 2. `.claude/phase2/STATE.md`, `OPEN_ITEMS.md` (top table), `FIX_VERIFICATION_LOG.md`,
   `PLAN.md`. 3. `.claude/phase2/reviews/G_final_adversarial.md` (G-2 origin) and
   `A_forensic_register.md` (NEW-A5 origin). 4. `Urgentfixes.md`; `IMPLEMENTATION_DIRECTIVE.md` §0,
   §0.5, §0.6, Phase 2; `PHASE2_SESSION_PROMPT.md` §3.1A, §3.3, §4, §5, Appendix C; `AGENT_BRIEFING.md` §4;
   `build_spec.html` §01, §02, §04, §05. 5. Source: `agent/src/main.py`, `agent/src/ui/tray.py`,
   `agent/src/collector.py` (`start`, `stop`), `agent/src/buffer/sqlite_store.py`,
   `agent/src/ui/notify.py`, `agent/src/ui/onboarding/{flow,consent,review,ready,session_instructions}.py`,
   `agent/src/sync/enroll_client.py`, `agent/src/platform/{single_instance,autostart}.py`,
   `agent/installer/installer.iss`; pystray 0.19.5 `_win32.py` (`_dispatcher`, `_on_notify`) and
   `_base.py` (`MenuItem.__call__`). 6. Tests: `test_local_sessions.py`, `test_end_session.py`,
   `test_single_instance.py`, `test_duplicate_collection.py`, `test_onboarding_invariants.py`,
   `test_installer_script.py`, `test_finish_flow.py`, `conftest.py`. 7. `.claude/phase2/QA_REPORT.md`
   test-change ledger.

## 34. Exact First Steps for the Next Claude Session

> **SUPERSEDED 2026-10-09** — these first steps are done. For what to do now, see §U-9; for the commands, §U-12.

1. **Do not implement anything yet.**
2. Read this handoff, then the files in §33.
3. Verify key claims yourself: re-run the suite (Appendix C plugin recreated in **your** scratchpad;
   fake HOME) → expect 528 passed; check §20 hashes/constants; confirm 0 `__pycache__`; confirm no
   commits (`git log` → "does not have any commits yet").
4. Reconstruct the G-2 path (§15) and reproduce at least one silent failure through pystray's real
   dispatch path in a test (BEFORE → FAIL). Reconstruct the NEW-A5 path (§17).
5. Write `.claude/phase2/` entries: a G-2/NEW-A5 investigation section, the proposed Start Session
   state machine (states, transitions, availability, feedback, failure semantics), and NEW-A5 options
   with a recommendation and the questions the user must rule on.
6. Present the design to the user and **wait**. Required approval phrase:
   **"GO AHEAD — IMPLEMENT THE APPROVED G-2 + NEW-A5 DESIGN"**
7. After approval: implement test-first; mutation checks; full regression; independent verifier loop
   until convergence; update `.claude/phase2/`; STOP before D5.

## 35. What the Next Claude Must NOT Do

- Start implementing before the approval phrase; implement D5 or a Home window; start the UX redesign.
- Change gate constants, the Phase 0 tool, accepted evidence, or `REVIEW_LOG.md` history.
- Weaken or delete tests/assertions (changes only with a stricter equivalent, logged in the ledger).
- Trust PHASE_LOG/CLAUDE.md banners or earlier reports without re-deriving (§26).
- Update stale top-level status documents (`PHASE_LOG.md`, `CLAUDE.md`, `REVIEW_LOG.md`) just to make
  them look current — only when the corresponding milestone is actually closed and the user-approved
  workflow calls for it.
- Treat the R1–R5 labels as requirements, or treat the *current* Start Session behaviour as an
  approved design.
- Run plain `pytest` (real hooks), run anything against the real `~/.guardianx`, write HKLM, or use the
  real mutex names in experiments.
- Launch GuardianX.exe on the host except under an approved P1-style safeguarded procedure.
- Perform or simulate human VM steps; claim human/VM verification without evidence.
- Silently resolve NEW-A5 policy, D5, or any contract conflict.
- Commit, push, or package `.env`.
- Leave `__pycache__` in the repo; change line-ending style of a file.

## 36. What Happens After G-2 + NEW-A5

R1 closes (verifier convergence) → optionally run the human VM checklist with a fresh build (covers
F3/F4/F5 + R1) → **Step 5 / D5**: spikes on the frozen build → ADR → fresh architecture reviewer →
user D5 decision → implement the approved visible Home/Main architecture → UX Gate 1/Gate 2 → R3 → R4
→ R5 (Phase 2 §0.6 closure). Phase 3 (ingestion API) does not start until Phase 2 is logged closed.

---

## Appendix — Verification of this handoff (performed while writing, 2026-10-08)

- Repository inspected: tree, every `agent/src` file hash and line count, every test file, tools,
  installer files, top-level docs, `.claude/phase2/` contents, evidence and review directories,
  `dist\` and transport artifacts (hashes recorded above).
- Suite re-run: 528 passed, 0 xfailed; 0 `__pycache__`; Python 3.14.0; branch `master`, no commits.
- Code paths re-read for this handoff: `tray.py` actions and end-session handling; `client_state`
  writers/readers; `CONSENT_VERSION` usages; `local_sessions` schema; installer user-data handling
  (none); pystray 0.19.5 `_on_notify`/`MenuItem.__call__` dispatch.
- Phase 0/1 accepted artifacts re-hashed read-only: `phase0_gate_results_2026-09-14_0216.txt`
  `be98ae289e170d42…`, `phase1_gate_results_2026-09-14_1158.txt` `77d3aa821975460b…` — match the
  recorded values; real `agent.log` unchanged (4,061 B, 2026-09-15).
- **Not re-verified here (taken from the recorded state):** individual numbered Decisions 1–19 text;
  which VM snapshot name is truly clean; whether the VM still has agents running; origin of `gitest\`.
- No source, test, gate, threshold or evidence file was modified while writing this handoff.
