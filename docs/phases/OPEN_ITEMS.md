# OPEN_ITEMS — authoritative list of unresolved Phase 2 issues

Statuses: OPEN · IN PROGRESS · FIXED · VERIFIED · NON-GATING LIMITATION (and NOT A DEFECT
where proven). Only MATERIAL items not yet VERIFIED block closure. Never delete an item;
move it forward and append evidence. Plan of record: `PLAN.md`.

MATERIAL OPEN COUNT: 14 + 1 conditional + 1 TBD + 2 candidates
(MATERIAL: OI-01, 02, 04–11, 15, 16, 21; CONDITIONAL: OI-03; TBD: OI-18;
MATERIAL candidates: OI-19, OI-20; NON-GATING: OI-13, OI-14, OI-17 (candidate),
OI-22 (candidate); NOT A DEFECT: OI-12). VERIFIED: 0.
Last updated: 2026-10-08, Step 4b clean-rerun evidence inspection.

---

### OI-01 — No visible normal state after onboarding or on launch
- SEVERITY: MATERIAL
- STATUS: IN PROGRESS — mechanism reproduced on host (Step 3, F2 P1); root cause NOT yet
  marked proven: VM confirmation (F4) and tray visibility (U2) outstanding.
- STEP 3 EVIDENCE: enrolled frozen launch → `tray loop starting`, resident, 0 visible
  windows (`MainWindowHandle 0`), no error; Explorer tray record has no `IsPromoted`
  (consistent with overflow, not visually confirmed). FORENSIC_REPORT "F2".
- ROOT CAUSE: Hypothesis only — after Finish, the parent process becomes tray-only
  (`agent/src/main.py:211`, `TrayApp(...).run()`); nothing opens although the button says
  "Finish & Open GuardianX" (`ready.py:112`); Windows 11 places new notification-area icons
  in the hidden overflow. To be proven by F2/F4.
- AFFECTED COMPONENTS: main.py, ui/tray.py, ui/onboarding/ready.py, flow.py
- EVIDENCE: user VM run (observed: app closed at end of onboarding). Source trace.
- NEXT ACTION: Step 3 (F2 host reproduction, P1 approved) — record processes, windows,
  scratch agent.log lifecycle lines.

### OI-02 — No agent single-instance guard; duplicate agents; possible duplicate collection
- SEVERITY: MATERIAL (relaunch reliability + data integrity)
- STATUS: OPEN
- ROOT CAUSE: Hypothesis — `run()` has no instance guard (only Settings has one,
  `main.py:95`); every launch of an enrolled install starts another agent + tray with no
  window; Windows shows the app-starting cursor ("keeps loading"). Two agents can each
  Start Session → two active `local_sessions` rows, same input collected twice.
- AFFECTED COMPONENTS: main.py, ui/tray.py, buffer/sqlite_store.py (local_sessions)
- EVIDENCE: user VM run (observed: relaunch "keeps loading", UI never opens). Source trace.
  STEP 3: host F2 — 3 launches → 3 resident agents (1→2→3), each with its own tray-icon
  window, 0 visible windows, no errors. F3 — two agents on one buffer: collectors
  running [True, True], active local sessions 2 (strict-xfail test
  `test_duplicate_collection.py`).
- STATUS DETAIL: duplicate agents PROVEN on host; duplicate collection PROVEN at unit
  level; same-input double recording by two real hooks INFERRED, not measured; link to
  the "keeps loading" cursor NOT observed.
- NEXT ACTION: F4 (VM) + FORENSIC ENGINEER challenge (Step 4); fix in Step 6 (L1), after
  D5. Remove the xfail marker only when the fix's regression test drives the invariant
  through the real guard (ledger entry).

### OI-03 — Terminal window appeared and closed on one relaunch
- SEVERITY: MATERIAL if GuardianX caused it; NOT A DEFECT otherwise (must be proven)
- STATUS: OPEN
- ROOT CAUSE: Unknown. Source shows no console path: `guardianx.spec` `console=False`;
  only child process is `sys.executable` with `--onboarding`/`--settings`.
- AFFECTED COMPONENTS: unknown
- EVIDENCE: user VM observation only. STEP 3: not reproduced on host — across 4 frozen
  launches no console window and no non-GuardianX child process was observed.
- NEXT ACTION: F4 — VM process-creation auditing (4688 with command line), repeat exact
  click path. Kit staged in `VM_FILES\step4\` (2026-10-08); awaiting the user's VM run.

### OI-04 — System-wide visual design is generic / looks AI-generated
- SEVERITY: MATERIAL (Directive Phase 2 extension 2026-09-15: UI quality is part of the gate)
- STATUS: OPEN
- ROOT CAUSE: no real design system; dark slate + mint card stack repeated on every screen;
  emoji glyphs (🔒 📌 ✓ ℹ) Tk 8.6 renders inconsistently; ui/theme.py, ui/components.py.
- AFFECTED COMPONENTS: ui/theme.py, ui/components.py, every screen, settings.py
- EVIDENCE: user VM observation; source.
- NEXT ACTION: Step 9 UX_SPEC (HARD GATE 1) — blocked until Steps 3–8 complete.

### OI-05 — Participant journey order and content
- SEVERITY: MATERIAL (§3.1A)
- STATUS: OPEN (D6 APPROVED: Startup Preference → screen 8)
- ROOT CAUSE: Startup Preference asked before the study is explained; Welcome and
  Instructions written from the engineer's point of view.
- AFFECTED COMPONENTS: flow.py, all screens
- EVIDENCE: user VM observation (items 10, 12, 13).
- NEXT ACTION: Step 9.

### OI-06 — Technical / internal language exposed to participants
- SEVERITY: MATERIAL (named in the materiality gate)
- STATUS: OPEN (D4 APPROVED)
- ROOT CAUSE: copy written for engineers. Known instances: account.py:285 "(Directive
  Phase 2)"; security_questions.py:513 "(Build Spec §04)"; welcome.py:47 "SQLite buffer";
  instructions.py:43 "low-level Windows event hooks"; session_instructions.py:66 "Keeping
  the Keyboard Hook Fresh"; review.py:74 device hash; settings.py device ID + "diagnostic";
  consent `scroll_px_s`/`mouse_idle_s`, "DRAFT FOR REVIEW"; ready.py:55 "Local Development
  Build". Full audit list goes in UX_SPEC.md.
- AFFECTED COMPONENTS: all screens, settings.py, consent.py
- EVIDENCE: source.
- NEXT ACTION: Step 9 (copy deck + banned-term list), Step 16 (automated sweep).

### OI-07 — Full name not collected (first name only)
- SEVERITY: MATERIAL
- STATUS: OPEN (D1 APPROVED: one Full Name field, payload `full_name`, PLAN §7 rules)
- ROOT CAUSE: contract specified first name only (Directive:163, AGENT_BRIEFING:48,
  PROJECT_CONTEXT:79) — contract change approved 2026-10-08; dated notes required.
- AFFECTED COMPONENTS: account.py, review.py, flow.py state, enrollment payload,
  test_secrets_leak.py, build_spec §02/§05, AGENT_BRIEFING, PROJECT_CONTEXT, Directive,
  .env.example comment, consent text.
- EVIDENCE: source; user requirement.
- NEXT ACTION: Step 13 (after UX gate).

### OI-08 — Password policy lacks number and symbol rules
- SEVERITY: MATERIAL
- STATUS: OPEN (D3 APPROVED: min 10 + ≥1 number + ≥1 symbol)
- ROOT CAUSE: account.py:395 checks length only.
- AFFECTED COMPONENTS: account.py, new ui/validation.py, build_spec §05 text
- EVIDENCE: source.
- NEXT ACTION: Step 14.

### OI-09 — Recovery answers masked during entry
- SEVERITY: MATERIAL (participant cannot verify answers → later lockout risk)
- STATUS: OPEN (D2 APPROVED)
- ROOT CAUSE: security_questions.py:582 `is_password=True`.
- AFFECTED COMPONENTS: security_questions.py, review.py
- EVIDENCE: user VM observation; source.
- NEXT ACTION: Step 15.

### OI-10 — Review / confirmation screen
- SEVERITY: MATERIAL (submission step)
- STATUS: OPEN (D2 APPROVED)
- ROOT CAUSE: shows device hash, autostart internals, emoji notice; no Edit actions;
  not grouped.
- AFFECTED COMPONENTS: review.py
- EVIDENCE: user VM observation; source.
- NEXT ACTION: Steps 9, 12.

### OI-11 — Icon / branding
- SEVERITY: MATERIAL (gate requires correct icon everywhere; user rejected current mark)
- STATUS: OPEN
- ROOT CAUSE: procedural shield (ui/icons.py) shrunk for tray; no small-size glyph.
- AFFECTED COMPONENTS: ui/icons.py, agent/installer/icon.ico, ui/tray.py
- EVIDENCE: user VM observation.
- NEXT ACTION: Step 17 (preview sheet → user approval).

### OI-12 — Taskbar pinning
- SEVERITY: —
- STATUS: NOT A DEFECT (not required; Directive bans programmatic pinning). A visible
  window (OI-01) makes manual pinning possible; Ready copy to be rewritten in Step 9.

### OI-13 — Settings single-instance guard fails open on exception (`main.py:111`)
- SEVERITY: NON-GATING
- STATUS: OPEN
- ROOT CAUSE: `except Exception: return True` with no log.
- NEXT ACTION: replaced by the shared single-instance helper in Step 6 (L1).

### OI-14 — Copy states data is "sent about once a minute" in an offline Phase 2 build
- SEVERITY: NON-GATING LIMITATION (accurate for the study; pilot badge discloses)
- STATUS: NON-GATING LIMITATION — recorded only.

### OI-15 — Phase 2 gate artifacts outstanding
- SEVERITY: MATERIAL
- STATUS: OPEN
- ROOT CAUSE: clean-VM install verification, 10-min live profile (D7), DPI 100/125/150,
  §0.6 review never completed. The 2026-09-16 installer (SHA-256 F1E1EB40…1473) is
  OBSOLETE as of Step 2 — it predates F1 and every later change.
- NEXT ACTION: Steps 19–24.
- NOTE 2026-10-08 (Step 2): diagnostic build produced — exe `2E834CA9…C5BE`, installer
  `703B5A95…1673`. This is an investigation build for F2/F4, NOT a release candidate; it
  will itself be superseded by later steps. Stale 2026-09-16 installer copies remain at the
  repo root, in `VM_FILES\` and in `C:\GuardianX_VM_Test\` — must not be used for F4.

### STEP 4 STATUS (2026-10-08, evidence inspection; vocabulary: PROVEN / PARTIALLY PROVEN /
### NOT PROVEN / NOT A DEFECT / INSUFFICIENT EVIDENCE) — nothing VERIFIED
- OI-01: PARTIALLY PROVEN — in VM and host, every enrolled launch reaches `tray loop starting`
  and creates no visible window (VM: 19/19, MainWindowHandle 0, 0 visible windows). NOT
  proven: post-Finish transition (no onboarding in the audit window), tray visibility.
- OI-02: PARTIALLY PROVEN — coexisting agents PROVEN (VM: 19 alive at once, same
  home/db; host: 3). Duplicate collection proven only at unit level (F3); not in VM (no
  session started). Loading cursor: INSUFFICIENT EVIDENCE.
- OI-03: INSUFFICIENT EVIDENCE — not reproduced; in the audited window GuardianX created
  no process at all and no console-type process was created by anyone except the
  collector. The original incident was not audited.

### NEW-B6 — a reinstall silently stops honouring the participant's startup choice (new 2026-10-09)
- SEVERITY: **MATERIAL candidate. DECISION REQUIRED.** Found by the parallel VM readiness audit,
  then verified from source. Outside both R1 and NEW-B5; deliberately NOT fixed.
- OBSERVED (source): the HKCU Run value is written only by `ui/onboarding/review.py:238` (Review ->
  Confirm) and `ui/settings.py:180`. Uninstall deletes it (`installer.iss:136`,
  `CurUninstallStepChanged`). Nothing in the reinstall or re-consent path re-applies it: `main.py`
  imports `autostart` but never calls `set_autostart`, and `reconsent.py` does not touch it.
- CONSEQUENCE: after uninstall -> reinstall -> re-consent, GuardianX no longer starts with Windows,
  while `client_state['autostart']` still reads "1" -- so the Settings window would show the box
  ticked while the registry value is absent. The participant's stated preference is silently
  dropped, and the UI misreports it. For a study that depends on participants collecting over
  weeks, an agent that quietly stops launching is a data-loss path, not a cosmetic one.
- NOT YET PROVEN AT RUNTIME: this is a source-based prediction. The VM run can confirm it cheaply
  (check the Run value and the Settings checkbox after a reinstall).
- POSSIBLE DIRECTIONS (not chosen): re-apply the stored preference once consent is re-established;
  or have Settings read the registry as the source of truth rather than `client_state`; or ask again
  during re-consent. Each has different participant-consent implications, so it needs a ruling.

### NEW-B5 — epoch timestamps have no wall-clock anchor (new 2026-10-09, review H finding F-A)
- SEVERITY: **MATERIAL for Phase 3 ingestion. DECISION REQUIRED from the user.** Not a Phase 2
  collection defect, and deliberately NOT changed in the R1 package.
- OBSERVED: `epochs.epoch_start_ms` / `epoch_end_ms` hold `time.perf_counter() * 1000`
  (`collector.py`, the epoch-start assignment in `start()` and the epoch-end in `_flush_epoch`).
  Build Spec §02 types `raw_epochs.epoch_start` as `TIMESTAMPTZ NOT NULL`, and the §05 uploader
  orders by it, and `select_unsent` is `ORDER BY epoch_start_ms` behind
  `idx_epochs_unsent(sent, epoch_start_ms)`. No epoch can be placed in real time, because nothing
  persisted anywhere pairs the monotonic timeline to a wall-clock instant.
- WHY THE OBVIOUS FIX IS WRONG: `perf_counter` is the correct clock *there*. Those values measure
  intervals — epoch length, key dwell, idle gaps — and a monotonic clock is immune to the NTP steps
  and DST changes that would silently corrupt a wall clock. Replacing it would degrade accuracy on
  the one path this project exists to measure accurately, for a dataset trained on once. This is
  NOT the same defect as D12, which concerned `local_sessions` rows that are themselves the only
  source for §05's `started_at` / `ended_at`.
- RECOMMENDED DIRECTION (not applied, needs the user's ruling): keep `perf_counter` for all
  interval arithmetic and **add** one wall-plus-monotonic anchor captured on the collection path,
  from which `epoch_start` is derived later. The fix is an addition, not a change of clock.
- **CORRECTION 2026-10-09 (review H re-check), and it moves the urgency:** I first recorded this as
  a Phase 3 ingestion question that could wait. It cannot. Nothing on the device records the
  `perf_counter` value at session or process start, and `local_sessions` holds wall time only — so
  **no epoch collected today can ever be placed in real time later**. The anchor has to exist on
  the collection path BEFORE real participant data is collected; it cannot be reconstructed
  afterwards for data already gathered. For a dataset that is trained on once, that makes this a
  precondition for the pilot, not a Phase 3 nicety.
- **MEASURED CORRECTION 2026-10-09 — an earlier claim of mine was wrong.** The text above (and a
  dated note in `buffer/sqlite_store.py`, a comment in `session_controller.py`, and
  `R1_G2_A5_INVESTIGATION.md` §1.4) says `perf_counter` "restarts per process". On this host it does
  not: `time.get_clock_info('perf_counter')` reports `QueryPerformanceCounter()`, and two separate
  processes both returned 15100.7 s while Windows reported 15101.2 s of uptime — it is **boot**
  relative. The defect is therefore narrower than recorded but still real: ordering happens to work
  within one boot and **breaks across a reboot** (a later boot's epochs sort before an earlier
  boot's unsent rows), CPython documents the reference point as *undefined* so boot-origin is an
  implementation detail rather than a guarantee, and in every case the wall-clock mapping — the part
  that cannot be recovered afterwards — is absent. The three inaccurate comments are a **pending
  one-line documentation correction** -- **APPLIED 2026-10-09** in `buffer/sqlite_store.py` and
  `session_controller.py` as part of the NEW-B5 implementation (instruction A5), each now stating the
  measured behaviour and keeping the unchanged conclusion for `local_sessions`. Review I noted that
  `R1_G2_A5_INVESTIGATION.md` still carried the same wrong claim; a dated correction was appended
  there rather than rewriting that historical record.
- **TWO CONTRACT SLOTS ALREADY EXIST AND ARE UNDEFINED:** §02 `raw_epochs.client_clock_offset_ms
  INT NOT NULL` appears exactly once in `build_spec.html` (in the `CREATE TABLE`) with no prose
  definition anywhere, and nothing in the repository reads or writes it; §08 sets
  `MAX_CLOCK_SKEW_MS 5000` ("batches outside this vs. server receipt time are flagged, not silently
  trusted"). Both are a *client-vs-server* concern computable only once the device talks to the
  server, and neither substitutes for the anchor — NEW-B5 is their prerequisite, because without a
  wall-clock epoch time there is nothing for the skew check to check.
- **PROPOSAL (2026-10-09): `.claude/phase2/NEW_B5_PROPOSAL.md`.** Recommends per-epoch wall-clock
  stamps (two nullable columns stamped at flush, beside the monotonic values) over a session-start
  anchor, because it removes the need for a boot id, a re-anchoring schedule, and any dependency on
  whether QPC advances across system sleep. Minimal boundary: `collector.py` and
  `buffer/sqlite_store.py` only — `features/epoch.py` and `shared/feature_spec.yaml` are untouched,
  so the feature maths and the §20 protected hash `ea3af68f190e` are unaffected. Six product
  decisions are listed there, unresolved.
- STATUS 2026-10-09: **DESIGN APPROVED with the user's corrections A1-A6 (which override the
  proposal where they conflict) and IMPLEMENTED.** Suite 649 passed, Phase 0/1 deterministic subset
  440 passed, 68/68 mutants caught, 0 `__pycache__`, no commits. Record: the NEW-B5 section of
  `FIX_VERIFICATION_LOG.md`; ledger entry in `QA_REPORT.md`. Independent verification was requested
  and is recorded in `reviews/I_newb5_adversarial.md`.
  What the user's corrections changed from the proposal: boundaries are sampled at the REAL logical
  boundaries including the initial one (the proposal would have derived the first wall start from
  `end - duration`, which conceals a clock change inside the first epoch); the one synthetic
  boundary records NULL rather than an inferred value; queue ordering moved to SQLite's `rowid`
  rather than to the wall clock, because a backward clock change must not reorder pending uploads;
  `rejected_epochs` got the same pair; and the stale `perf_counter` comments were corrected in the
  same work.
  **Still open after implementation:** clock-step detection is measurable between sampled
  boundaries but not guaranteed for every adjustment and blind to a uniformly wrong device clock;
  whether QPC advances across S3/S4 sleep is unmeasured (the design is insensitive to it);
  `client_clock_offset_ms` remains an undefined Phase 3 specification item; and the retention
  ruling for unplaceable legacy rows is **still the user's decision** -- they are preserved,
  excluded from upload candidates, never deleted, never marked dropped and never back-filled, and
  `count_unplaceable_epochs()` exists so the decision can be made against a measured number.
- OUT OF SCOPE for R1 nonetheless: D12 as approved says "persisted local session timestamps", this
  touches the frozen Phase 1 epoch path, and the standing instruction is no unrelated changes.
  Raised with the user for a ruling instead of being fixed or dismissed.

### R1 PACKAGE APPROVED (2026-10-08) — authoritative; supersedes the table below for these items
Design approved by the user with the exact phrase; decisions D8–D13 in `STATE.md`. Investigation,
runtime proof and approved design: `R1_G2_A5_INVESTIGATION.md`. Plan: `PLAN.md` amendment 2026-10-08.

| Item | State | Basis |
|---|---|---|
| G-2 (tray menu actions fail silently) | **PROVEN AT RUNTIME** (was: inferred from code) → IN PROGRESS, approved for fix | R1_G2_A5_INVESTIGATION §1.2 cases 1–2, real pystray `_dispatcher` + real menu descriptors |
| NEW-A5 (uninstall keeps enrollment; reinstall skips consent) | **PROVEN AT RUNTIME** → IN PROGRESS, ruling given (D8 = Option 2a, D9 triggers, fail closed) | §2.1: uninstall 01:01:05 → reinstall 01:01:21 → `enrolled=True` 01:03:11, reconciled across `03_events_4688…csv` + `07_agent.log:61`; plus `installer.iss` has no `[UninstallDelete]` |
| NEW-B2 (Resume on an `ended` row writes epochs into a finished session) | **NEW — MATERIAL, data integrity; PROVEN AT RUNTIME**; in scope for R1 under guarantee 3 | §1.2 case 3, real Ruling A path |
| NEW-B3 (icon colour + tooltip only refresh on a menu action, so the collector can change state and leave both stale) | **NEW** — in scope for R1 at action time; prompt refresh optional under D10 | §1.2 case 3 |
| Finding 3 (partial `start()` leaves a live OS keyboard hook while every surface says "not collecting"; `stop()` cannot clean it up) | **NEW — MATERIAL, correctness + privacy/integrity; PROVEN AT RUNTIME.** Fix approved under D10 | §1.2 case 2b |
| Finding 5 (session timestamps are `perf_counter`, not wall clock) | **NEW — MATERIAL for §02/§05 forward compatibility; PROVEN AT RUNTIME.** Fix approved under D12 | §1.4; measured `1348278610.06` |
| NEW-B1 (`STATE.md` Reference hashes table is stale) | NEW — NON-GATING, documentation | §0 |
| NEW-B4 (`session_instructions.py` claims the icon is always honest) | NEW — copy is R3; the behaviour is R1 | §1.2 cases 2–3 |
| G-1 (test gap: locked ALTER) | OPEN — NON-GATING, **folded into R1** per D13 | review G |
| Withdrawal: there is no in-app way to withdraw (Settings has only autostart/device ID/enrollment) | OPEN — **deferred to R3 per D11**; state reserved and documented in R1 | §2.4 |

### FINAL STATE AFTER THE FIX LOOP (2026-10-08) — authoritative; supersedes the blocks below
| Item | State | Basis |
|---|---|---|
| OI-21 (startup stall / cmd.exe child) | VERIFIED (host, independent) — VM confirmation item 8 | F1 chain, reviews C–G |
| OI-03 (terminal flash) | mechanism VERIFIED removed (host); original on-screen flash never proven visible | F1 |
| OI-02 (duplicate agents) | VERIFIED (host, independent) — VM items 7, 10 | F2 chain |
| NEW-A1 (shared active session) | VERIFIED (host) | F2 + D-6/E-1 |
| OI-13 (Settings guard fail-open, silent) | VERIFIED (host) | F2 |
| NEW-A2 (shutdown/sign-out) | BLOCKED on human VM run (items 5, 6); host-complete, no known defect | F3 chain |
| OI-19 (installer empty Run value) | BLOCKED on human VM run (items 1, 2) | F4 |
| OI-20 (install/uninstall while running) | BLOCKED on human VM run (items 3, 4) | F4 + F3 RM path |
| OI-01 (Finish opens nothing) | PARTIALLY SOLVED (truthful + discoverable, VM item 9); visible normal state BLOCKED on D5 | F5 |
| OI-16 (D5 architecture) | OPEN — MATERIAL; ADR (Step 5) not started; user-deferred | — |
| G-1 (test gap: locked ALTER) | OPEN — NON-GATING | review G |
| G-2 (tray menu actions fail silently) | OPEN — recommended next fix (no-silent-failure rule) | review G |
| NEW-A5 (data dir survives uninstall) | OPEN — NEEDS USER RULING | review A |
| NEW-D4, mutex squatting, legacy empty Run value, old-build agents, version string | NON-GATING LIMITATION (recorded) | reviews D–G |
| OI-04…OI-11, OI-15, OI-18, OI-22, NEW-A3/A4/A6/A7/A8 | unchanged (see entries below) | — |
Phase 2 is NOT complete: material items OI-01 (D5), OI-04…OI-11, OI-15, OI-16 remain, and the
BLOCKED items need the human VM run.

### FIX LOOP STATUS (2026-10-08 15:20) — superseded by the table above
- OI-21, OI-03 (console mechanism): FIXED by main agent (F1) — awaiting subagent verdict.
- OI-02, NEW-A1, OI-13: FIXED by main agent (F2) — awaiting subagent verdict.
- NEW-A2 (shutdown/sign-out; PROVEN before fix: pystray vetoes WM_QUERYENDSESSION): FIXED (F3)
  — awaiting verdict; real shutdown needs a VM run.
- OI-19, OI-20: FIXED in installer.iss (F4) — awaiting verdict; install/uninstall behaviour
  needs a human VM run.
- OI-01: INTERIM truthfulness/discoverability fix (F5); the visible normal state remains
  BLOCKED on D5 (user-deferred ADR).
- Corrections accepted from review A: OI-01 "cannot reach Start Session" → reachable but
  hidden; FORENSIC_REPORT F4b "probe blind on 26200" → UNPROVEN (kit dismissed the flyout).
- New from review A, not in this loop: NEW-A3 (Tk in agent, TBD with OI-18), NEW-A4
  (non-gating), NEW-A5 (data dir survives uninstall → NEEDS USER RULING), NEW-A6, NEW-A7,
  NEW-A8 (evidence PII — screenshot still unredacted).

### STEP 4b STATUS — CLEAN RERUN (2026-10-08) — supersedes the Step 4 status above; nothing VERIFIED
- OI-01: **ROOT CAUSE PROVEN** (clean install, human-operated): Finish handler ran
  (`onboarding_completed=1`), wizard exited 0, the already-running agent (2956, started by
  Setup) entered tray-only mode with no window; Finish launches nothing because no "open"
  action exists in code; GuardianX icon absent from the visible tray (calibrated probe).
  STATUS stays **OPEN — MATERIAL BLOCKER** (participant cannot reach Start Session from the
  promised UI; button label false). Fix = L2/L3 after D5 ADR.
- OI-02: **PARTIALLY PROVEN** — 4 coexisting agents (clean run), 19 (run 1); duplicate
  collection only at unit level (F3); NEW contributing mechanism proven: each explorer launch
  stalled 22–31 s before reaching the tray (OI-21). Loading cursor still not recorded.
- OI-03: **PARTIALLY PROVEN** — GuardianX DOES spawn `cmd.exe /c "ver"` + conhost (3/3
  explorer launches this run) via `platform.system()`'s WMI fallback; on-screen visibility NOT
  proven (`SW_HIDE` requested; user saw no terminal this run); link to the original
  "terminal appeared" incident = SUPPORTED INFERENCE only. Corrects the earlier "no console
  path in source" statement.

### OI-21 — Startup stall + console child process from `platform.system()` (new, Step 4b)
- SEVERITY: MATERIAL (startup reliability/latency: agent unreachable for 22–31 s with no
  window; spawns cmd.exe/conhost from a telemetry agent; likely contributor to OI-02/OI-03)
- STATUS: OPEN — mechanism PROVEN (audit + log timing + CPython source); trigger (WMI
  failure) UNKNOWN.
- ROOT CAUSE: `device_id.get_machine_guid()` (and `autostart.*`) call `platform.system()`;
  on WMI `OSError` CPython falls back to `subprocess.check_output('ver', shell=True)`.
- AFFECTED: agent/src/platform/device_id.py:24, agent/src/platform/autostart.py:41,65
- RECOMMENDED FIX DIRECTION (not applied): use `sys.platform == "win32"` (no WMI, no
  subprocess) for the OS check; regression test asserting no `platform.system/uname` call
  and no subprocess on the startup path; mutation-check it. Independent of D5.
- EVIDENCE: FORENSIC_REPORT "F4b".

### OI-22 — Near-duplicate recovery questions accepted (new, Step 4b)
- SEVERITY: NON-GATING candidate (security-question quality; to be weighed in Step 9/15)
- STATUS: OPEN — observed only.
- OBSERVATION: "whats my firstname" / "what's my first name?" / "what's my first namee" passed
  the distinct-questions check (casefold-only comparison).

### OI-19 — HKCU Run\GuardianX present with EMPTY data after install (new, Step 4)
- STEP 4b NOTE: in the clean rerun the value was non-empty (the app wrote the exe path when
  the participant confirmed "Autostart Enabled"); consistent with the hypothesis (installer
  writes "", app overwrites at Confirm) but does not prove it. Still OPEN.
- SEVERITY: MATERIAL candidate (installer behaviour + a recorded fix claim contradicted)
- STATUS: OPEN — observed; cause is a LIKELY HYPOTHESIS, not proven.
- OBSERVATION: VM collection shows `HKCU Run\GuardianX: PRESENT -> ` (empty).
- LIKELY CAUSE: `installer.iss` [Registry] `ValueData: ""` with `dontcreatekey
  uninsdeletevalue`; `dontcreatekey` suppresses creating a missing KEY, not the value, and
  HKCU Run normally exists → Setup writes an empty value on every install, which would also
  overwrite a participant's autostart command on reinstall. The app itself never writes an
  empty value (`autostart.set_autostart` writes the quoted exe or deletes).
- CONTRADICTS: 2026-09-16 Blocker-4 note "setup never creates it".
- NEXT ACTION: prove with a controlled install (registry before/after) before any fix.

### OI-20 — Uninstall/reinstall with GuardianX running (new, Step 4)
- SEVERITY: MATERIAL candidate (an uninstalled agent keeps running; if a session were active it
  would keep collecting after the participant uninstalled)
- STATUS: OPEN — observed.
- OBSERVATION: uninstall (01:01:05, exit 0x0) while 7 C:-install agents ran; none terminated;
  C:\…\GuardianX.exe still present at collection. Setup run #2 exited 0x5 while agent 8680
  ran (cause NOT proven; consistent with Abort on a locked file).
- NEXT ACTION: design together with L1 (a named instance mutex enables Inno `AppMutex` /
  close-on-uninstall); prove in Step 8 VM lifecycle.

### OI-17 — `local_sessions` table created at tray start, not at Start Session
- SEVERITY: NON-GATING candidate (pending check against Decision 11's exact wording)
- STATUS: OPEN — recorded only; NOT in Step 3 scope; no code change made.
- ROOT CAUSE: `TrayApp.__init__` calls `store.get_active_local_session()`, which calls
  `_ensure_local_sessions_table()` (`sqlite_store.py:267-322`), so the table is created
  on every enrolled launch. The code comment says "created lazily on Start Session per
  Decision 11". 0 rows are written. Also: `_ensure_local_sessions_table` swallows every
  `sqlite3.OperationalError` from its ALTER TABLE (intended for "duplicate column") with
  `pass` — a broader catch than intended.
- AFFECTED COMPONENTS: buffer/sqlite_store.py, ui/tray.py
- EVIDENCE: Step 3 F2 Phase D scratch DB tables list.
- NEXT ACTION: classify against Decision 11 text when touching tray/store in Step 6–7; do
  not expand scope before then.

### OI-18 — Memory headroom of the shipped (frozen) agent process
- SEVERITY: TO BE DETERMINED (becomes MATERIAL if the D7 profile of the shipped process
  fails RAM_GATE_MB = 50.0)
- STATUS: OPEN — observation only.
- OBSERVATION: idle, not-collecting frozen agent showed working set 42.2–42.3 MB
  (single `Get-Process` sample, 7–20 s after start; not a gate measurement). The Phase 1
  gate's mean was 29.36 MB measured from source Python by `phase1_profile.py`. The
  shipped process is therefore ~13 MB heavier at idle than what the gate measured, and
  already above the ADR's 37.5 MB *preferred* margin before any Home window exists.
- AFFECTED COMPONENTS: packaging (PyInstaller bundle), D5 ADR option comparison, D7 profile.
- NEXT ACTION: Step 5 spikes must measure the frozen build, not source, for every option;
  D7 profile measures the shipped process. No gate constant changes.
- STEP 4 (VM): 19 idle frozen agents at WS 41.8–43.9 MB each (single sample at collection,
  not collecting, 1024×768 screen) — same order as the host observation.

### OI-16 — Architecture of the visible-normal-state solution
- SEVERITY: MATERIAL until the ADR is approved
- STATUS: OPEN (D5 DEFERRED by user)
- ROOT CAUSE: n/a — decision record.
- NEXT ACTION: Step 5 (spikes, ADR, FRESH architecture reviewer, user approval).