# GuardianX Phase 2 Recovery — FINAL Implementation Plan (v3, APPROVED)

Approved by the user on 2026-10-08, with two documentation corrections applied
(OI-01 status wording; F2 process precondition). This file is the plan of record.
Master directive: `Urgentfixes.md`. Working state: `STATE.md`, `OPEN_ITEMS.md`.

## 0. Decision rule

No recommendation becomes an implementation decision through silence, absence of
objection, or continuation of the session. Every decision is recorded as APPROVED /
REJECTED / MODIFIED / DEFERRED by the user, verbatim, in `STATE.md`. No step that
depends on an unresolved decision may begin.

| # | Topic | Decision (2026-10-08) | Blocks steps |
|---|---|---|---|
| D1 | One Full Name field, payload `full_name`, §7 validation | APPROVED | 9, 12, 13 |
| D2 | Review: question + "Answer set ✓" + Edit; answers never on Review; visible only while entered | APPROVED | 9, 12, 15 |
| D3 | Keep 10-char minimum; require ≥1 number and ≥1 symbol | APPROVED | 9, 14 |
| D4 | Plain-language feature descriptions in consent; strengthen the test | APPROVED | 9, 12 |
| D5 | Visible-normal-state architecture | DEFERRED — ADR + fresh F6 review first, then explicit user approval | 6–8 |
| D6 | Startup Preference moves to screen 8, after Review; 10 screens | APPROVED | 9, 12 |
| D7 | Profile measures the process that ships; constants + verdict logic unchanged | APPROVED | 22 |
| P1 | Safeguarded F2 host reproduction | APPROVED | 3 |

## 1. Current state (at approval)

Working: installer compiles/installs; desktop-icon option; 10 screens completable;
480 tests green; Phase 0/1 evidence + 5 constants intact; secrets memory-only and
cleared; close-before-submit tested.

Broken (VM-observed and source-confirmed):
1. No visible normal state: after Finish the parent becomes tray-only (`main.py:211`)
   while the button says "Finish & Open GuardianX" (`ready.py:112`); Win11 hides new
   tray icons in overflow.
2. No agent single-instance guard (only Settings, `main.py:95`): each launch adds a
   hidden agent; duplicate active sessions possible.
3. Internal language: "(Directive Phase 2)" `account.py:285`; "(Build Spec §04)"
   `security_questions.py:513`; "SQLite buffer" `welcome.py:47`; "low-level Windows
   event hooks" `instructions.py:43`; "Keeping the Keyboard Hook Fresh"
   `session_instructions.py:66`; device hash on Review `review.py:74` and Settings;
   `scroll_px_s` in consent; "DRAFT FOR REVIEW"; "Local Development Build".
4. First name only; answers masked (`security_questions.py:582`); password length-only.
5. Generic visuals: dark slate/mint card stacks, emoji glyphs, identical cards.

Uncertain: U1 terminal flash; U2 tray present-but-hidden; U3 FATAL in VM agent.log.

## 2. Materiality — see `OPEN_ITEMS.md` (OI-01 … OI-16).

## 3. Root-cause investigation, then architecture decision

- F1 lifecycle diagnostics (only code change before proof): PID-stamped log lines at
  process start (argv, frozen, exe, cwd, Path.home(), DB path, log path), DPI result,
  is_enrolled(), onboarding child spawn + exit code, tray enter/exit, process exit.
  No PII, no secrets; permanent.
- F2 host reproduction (P1 APPROVED), safeguards non-negotiable:
  1. Preconditions: no GuardianX.exe process is running, and no GuardianX-owned
     pythonw.exe process is running. Do not terminate unrelated pythonw.exe processes
     belonging to other applications. Snapshot real `~/.guardianx` recursively
     (SHA-256, size, mtime) and HKCU `Run\GuardianX`.
  2. Source-mode path proof under the exe's exact environment: `Path.home()`,
     `main.DEFAULT_DB_PATH`, `notify.LOG_PATH`, every `Path.home()`-derived path (grep
     list in FORENSIC_REPORT). Any path outside scratch → STOP.
  3. Frozen proof: launch once; F1 start line must appear in the SCRATCH agent.log with
     scratch paths; re-snapshot real home + registry. Any difference → STOP
     IMMEDIATELY, terminate GuardianX-owned processes, record exactly what changed, do
     not continue.
  4. Only then: pre-seed `enrollment=dev-stub`, launch ×3, record `Get-Process
     GuardianX`, scratch log, tray overflow; kill; re-snapshot (must be identical).
  No Start Session (no hooks); no onboarding (no Run value).
  Expected if hypothesis holds: 3 resident processes, 3 start lines, 0 windows.
- F3 automated duplicate-collection test (two TrayApps, one store, both Start → 2
  active `local_sessions` rows).
- F4 VM: process-creation auditing with command lines; repeat exact click path;
  export 4688 + agent.log.
- F5 rule out DB lock, DPI failure, frozen paths, cwd.
- FORENSIC ENGINEER (read-only, one): does evidence prove OI-01/02/03?
- F6 ADR: options A (mutex + notice), B (one process: Tk Home main thread, pystray
  detached, mutex + named event), C (separate Home process + polled client_state
  command row), D (separate Home process + named pipe + authkey + whitelist).
  Throwaway spikes in scratchpad, Phase-1 sampling method, Home shown/hidden/toggled
  ×50: mean + peak RSS, mean CPU %, thread stability, activation latency.
  Contractual criteria (only gates, unchanged): mean RAM < 50 MB, mean CPU < 2.0 %.
  Preferred margin (NOT a gate): mean RAM ≤ 37.5 MB — exceeding it records margin and
  risk; no automatic rejection. Simplest option passing every contractual criterion
  with measured evidence wins. FRESH forensic architecture reviewer (not the F4 agent):
  "Could a simpler process model meet the same reliability and contractual RAM/CPU
  requirements? Are measurements valid and comparable?" Then ADR to user (D5).
- Fix per ADR: L1 single-instance mutex (shared helper also replaces the fail-open
  Settings guard); L2 Home + `--background` autostart launch; L3 one-time tray notice.

## 4. Architecture impact — see v3 table (main.py, new platform/single_instance.py,
ui/home.py, tray.py, autostart.py [+ ipc.py only if D]; theme/components/icons; all
screens, flow.py, settings.py; validation.py; icon.ico). collector.py, gate constants,
Phase 0 tool untouched. Phase 0/1 subset before/after shared-behaviour changes.

## 5. Order (strict; suite green before each next step; ⛔ = user decision gate)

1. `.claude/phase2/` state files. 2. F1 diagnostics + build. → STOP, report.
3. ⛔P1 F2 + F3. 4. F4 VM + FORENSIC ENGINEER. 5. F6 spikes + ADR + FRESH reviewer → ⛔D5.
6. L1. 7. L2. 8. L3 + rebuild + lifecycle re-test (host w/ F2 safeguards, VM).
9. ⛔ UX_SPEC.md HARD GATE 1 (journey, layout, type, colour ≥4.5:1, 4/8 grid, components
   all states, keyboard, every message verbatim, full copy deck incl. Home/Settings/tray,
   banned terms, iconography, DPI 100/125/150, annotated wireframe per surface) →
   PRODUCT/UX zero MATERIAL → user approval. No screen code before this.
10. Tokens + components + gallery; GATE 2 gallery vs spec.
11. Shell. 12. Screens in flow order, then Home, Settings; conformance per screen.
13. Full Name. 14. Password policy. 15. Recovery answers. 16. Jargon sweep test.
17. ⛔ Icon preview sheet → .ico + tray glyphs. 18. PRODUCT/UX then SECURITY/QA review.
19. Build + installer + VM packaged-runtime cycle. 20. Mutation battery.
21. Full regression + Phase 0/1 subset. 22. ⛔D7 live 10-min profile (user).
23. DPI VM (user). 24. Final independent review.

### Amendment 2026-10-08 (after Step 4b clean rerun) — recorded, order otherwise unchanged
- Step 4 is completed by ONE fresh read-only FORENSIC ENGINEER challenge that receives BOTH
  evidence sets (step4_vm and step4b_vm) and FORENSIC_REPORT F4/F4b. No further human rerun
  is required for OI-01's root cause.
- New OI-21 (startup stall / cmd.exe child from `platform.system()`) is independent of D5.
  It is scheduled as **L0, the first item of Step 6, before L1**, with its own
  BEFORE→FAIL→FIX→PASS→REGRESSION test and mutation check. It does not move any gate.
- Residual unknowns (overflow icon identity by tooltip, loading cursor, console-window
  visibility) are carried into the Step 8 VM lifecycle re-test, not a separate rerun.
- Kit lesson for Step 8/19 VM runs: overflow detection by window diff is blind on build 26200;
  require a hover-tooltip screenshot of each tray icon instead.

### Amendment 2026-10-08 (user-approved forensic → fix → verification loop) — executed
- Pulled forward and DONE (host-verified by an independent subagent): L0 = OI-21 fix; L1 = the
  single-instance guard (OI-02/NEW-A1; agent, Settings and onboarding mutexes); NEW-A2
  end-session handling; OI-19/OI-20 installer fixes; OI-01 INTERIM (truthful Finish + one
  notification). L2 (visible normal state) is still BLOCKED on D5 → Step 5 ADR unchanged.
- The second-launch behaviour is interim (a truthful info box); D5 decides what a second launch
  brings forward.
- Step 8's VM lifecycle re-test now uses the 10-item checklist in FIX_VERIFICATION_LOG.md.
- Next fix candidate before Step 5: G-2 (tray menu actions fail silently).

## 6. Agents (max 2 concurrent, usually 1, fresh, read-only, ≤1,500-token reports)

Step 4 FORENSIC ENGINEER; step 5 FRESH FORENSIC ARCHITECTURE REVIEWER (different
agent); step 8 SECURITY/QA; step 9 PRODUCT/UX (spec only); step 18 PRODUCT/UX then
SECURITY/QA; step 24 FINAL INDEPENDENT REVIEWER. Every brief: QUESTION / SCOPE / FILES /
EXPECTED OUTPUT. MASTER is the only implementation authority.

## 7. Testing — Full Name rule

Trim; collapse internal whitespace; 2–100 characters; ≥1 letter (any script); reject
control chars, bidi overrides/isolates (U+202A–202E, U+2066–2069), other invisible
format chars; allow ZWJ/ZWNJ, hyphens, ' and ’, periods, digits, any order,
single-word names. Pass: "محمد عبد الله", "Jean-Luc O'Neil", "María José García
López", "Nguyễn Văn A", "Mary-Jane D’Arcy", single word, exactly 2, exactly 100.
Reject: empty, whitespace-only, 1 char, 101 chars, U+202E, tab/newline, "12345", "!!!".
Password: 9 rejected; 10, 11 accepted; no digit; no symbol; whitespace-only; Unicode
symbol counts; mismatch; live checklist. Answers: plain-text entry, min length,
dup after trim+casefold, none on Review, cleared after enroll, secrets-leak extended.
Lifecycle, onboarding, ledger, mutation battery and regression as in v3 (QA_REPORT.md).

## 8. Evidence — see `OPEN_ITEMS.md` per item. Nothing VERIFIED from source alone
when the claim is runtime behaviour. F2 safety snapshots kept in FORENSIC_REPORT.md.

## 10. Definition of done
0 MATERIAL OPEN; §8 evidence for all; D1–D7 explicitly decided; ADR + UX_SPEC approved,
conformance complete; suite + Phase 0/1 subset green; all mutations caught; VM
lifecycle ×3; DPI 100/125/150 no MATERIAL; 10-min profile PASSED on unchanged constants;
Phase 0/1 evidence hashes unchanged; final reviewer MAY CLOSE with 0 [OPEN]; PHASE_LOG
banner updated; transport artifacts removed (root installer copy, VM_FILES/, dist/);
no commits.

## 11. Replan rule
Deeper problem → stop that step, record in OPEN_ITEMS, options in STATE; anything
changing the contract, an approved ADR or approved UX_SPEC goes to the user; update
plan; resume. Gate constants never change.

## 12. Final review
After step 23 and only at 0 MATERIAL OPEN. Fresh agent; receives Directive §0.6 +
Phase 2 with extensions/rulings + Urgentfixes §26, hash manifest, EVE closure evidence,
OPEN_ITEMS, QA_REPORT, ADR, UX_SPEC; no implementation narrative. Re-runs suite +
mutations, re-hashes, writes [OPEN] into REVIEW_LOG.md. Architecture question:
"unnecessarily complex, contradictory or fragile? Would a principal engineer approve?"
MATERIAL architecture finding only with a concrete failure scenario or contradiction:
fragility (plausible event sequence → broken lifecycle, duplicate collection, data
loss, silent failure); contradiction (code vs ADR/UX_SPEC/contract, or component vs
component); unjustified risk surface together with a named simpler alternative meeting
every requirement and the contractual gates. Everything else (shorter code, pattern,
style, refactor without risk) is a NON-GATING recommendation. Any MATERIAL finding →
back to §5 → re-review.

---

## AMENDMENT 2026-10-08 — R1 work package (G-2 + NEW-A5), APPROVED

Supersedes nothing above; it inserts the R1 package ahead of step 5 (D5 ADR), which stays DEFERRED.
Investigation and approved design: `.claude/phase2/R1_G2_A5_INVESTIGATION.md`. User decisions
D8–D13: `STATE.md` register. Approval phrase given 2026-10-08.

**Scope (authorized).** G-2 (silent tray-action failures); the Start Session state machine needed
for it; NEW-A5 per D8/D9; the `collector.py` narrowing per D10; wall-clock session timestamps per
D12; G-1's test gap per D13; the tests and `.claude/phase2/` records those require.

**Not authorized.** D5 / any Home window; the withdrawal UI (D11 defers it to R3); broad UX
redesign; D1–D4/D6; unrelated refactors or bug fixes; gate or threshold changes; edits to accepted
evidence; commits. Unrelated findings go to OPEN_ITEMS classified, not fixed.

**Implementation standard (user-specified, non-negotiable).**
BASELINE -> deliberate break -> FAIL -> FIX -> PASS -> REVERT -> FAIL -> RESTORE -> verify
restoration (SHA-256 equals the pre-mutation hash) -> targeted tests -> full regression ->
mutation/adversarial testing. Then the independent verifier; if it finds a defect, fix and have the
SAME verifier re-check the correction chain, repeating until convergence. `collector.py` additionally
requires the Phase 0/1 deterministic regression subset (D10).

**The verifier must specifically attack:** partial `CollectorSession.start()` failures; hook cleanup
after a partial startup; orphan active sessions; Resume on ended sessions; state/tooltip/menu
contradictions; every tray action; consent bypass; reinstall with a preserved `~/.guardianx`;
installation-ID changes; consent-version changes; missing consent facts; collection before
re-consent; repeated reinstall; timestamp correctness.

**Definition of done.** G-2 and NEW-A5 each VERIFIED SOLVED with verifier convergence; targeted +
full regression (528 + new) green; mutations all caught; no material issue open in the package;
§20 constants unchanged and every protected-hash change recorded with its new value; 0
`__pycache__`; no commits; `.claude/phase2/` updated. Anything host-unprovable is marked
FIXED — AWAITING VM/HUMAN VERIFICATION and added to the FIX_VERIFICATION_LOG checklist. Then STOP
before D5.
