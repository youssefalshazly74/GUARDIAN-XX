# FIX VERIFICATION LOG — forensic → fix → independent verification loop

Started 2026-10-08 on the user's approval ("APPROVED — EXECUTE THE FULL FORENSIC → FIX →
INDEPENDENT VERIFICATION LOOP"). One record per issue. A record's final verdict may be
VERIFIED SOLVED only on the independent subagent's evidence (PLAN / user Phase H standard).

Verdict vocabulary (subagent): VERIFIED SOLVED · PARTIALLY SOLVED · NOT SOLVED · REGRESSED · UNPROVEN
Issue state vocabulary: OPEN · BLOCKED · PARTIALLY SOLVED · VERIFIED

Constraint carried into this loop: D5 (visible-normal-state architecture) is DEFERRED by the
user pending the ADR and explicit approval. Any fix whose design IS the D5 choice is BLOCKED on
D5 until approved; D5-independent fixes proceed.

## Phase A — independent forensic review — DONE
- Agent: fresh general-purpose forensic engineer, read-only; report
  `.claude/phase2/reviews/A_forensic_register.md` (it also proved 46/46 frozen agent
  modules == source and 63/63 frozen `platform` functions == C:\Python314\Lib\platform.py).
- MAIN-agent evaluation: accepted C1, C2 (with its precision: WMI failure = trigger, the
  21.7–29.3 s are inside cmd.exe), C3, C5 (mechanism proven by Inno's own help — re-read by
  the main agent from the decompiled ISetup.chm text), C6; accepted two corrections to the
  main agent's own work: (1) "cannot reach Start Session" overstated — the icon was in the
  overflow; (2) "overflow probe blind on build 26200" UNPROVEN — the kit told the operator to
  click back into PowerShell before probing, dismissing the flyout. Accepted NEW-A1. NEW-A2
  upgraded from inference to PROVEN by the main agent: pystray's `_dispatcher` answers every
  unhandled message on the icon window with 0, and 0 in reply to WM_QUERYENDSESSION vetoes
  shutdown/sign-out (reproduced through pystray's real window procedure before the fix).
- Scoped OUT of this loop (not material now / needs ruling): NEW-A3 (Tk loaded in agent —
  OI-18 TBD), NEW-A4 (non-gating), NEW-A5 (needs user ruling), NEW-A6, NEW-A7, NEW-A8.
- BLOCKED on D5 (user-deferred): the real OI-01 fix (a visible normal state). Interim fix
  F5 below does not choose D5.

## Phase B — main-agent fixes (2026-10-08)

Suite before Phase B: 485 passed + 1 strict xfail. After: **510 passed, 0 xfailed**, 4 warnings
(pre-existing Pillow deprecation), `{'keyboard': 47, 'mouse': 30}` inert, 0 `__pycache__`.
Protected unchanged: phase0_sensor_validation 47aed08d3f72, phase1_profile 12c8a6a2954e,
collector 0b9590fd0008, keyboard f32f27fe73a8, sqlite_store 1abd1c05976c, feature_spec
ea3af68f190e, REVIEW_LOG d91b603bcb1d; constants CPU 2.0 / RAM 50.0 / 10.0 min / 5.0 % /
15.0 s unchanged. Real ~/.guardianx agent.log unchanged (4,061 B, 2026-09-15).
Build from fixed source: GuardianX.exe C078C36D70E72433…DA6 (3,513,427 B);
installer GuardianX_Setup_v0.2.0.exe 7B608D1C18C7126A…E27 (16,653,130 B); ISCC exit 0.

### FIX F1 — OI-21 (+ OI-03): startup stall / cmd.exe child from platform.system()
- Original failure: 3/3 Explorer launches (clean rerun) spawned `cmd.exe /c "ver"` + conhost
  and reached the tray only after it exited (22–31 s).
- Root cause: `device_id.get_machine_guid()` (agent startup, main.py) and `autostart.*`
  called `platform.system()` → uname → win32_ver → WMI; on WMI OSError CPython runs
  `subprocess.check_output('ver', shell=True)`.
- Solution: OS check is `sys.platform != "win32"` in device_id.py and autostart.py; stdlib
  `platform` no longer imported anywhere in agent/src.
- Files: agent/src/platform/device_id.py (de0aab40597d), autostart.py (57d457baef05; LF
  endings preserved — original reconstructed to its recorded hash 08758ef519b3).
- Tests: agent/tests/test_no_platform_shell_out.py (11dd2804cefa): AST scan of agent/src for
  any stdlib-platform OS query; runtime tests with platform.uname/system/win32_ver and
  subprocess.Popen/check_output patched to raise.
- Main-agent verification: BEFORE 3 failed (named the 5 offending lines) → AFTER 3 passed.
  Mutations M-21a (device_id back to platform.system), M-21b (autostart), M-21c
  (platform.uname().system) — all CAUGHT; restored hashes verified.
- Subagent verdict: PENDING (Phase C).

### FIX F2 — OI-02 / NEW-A1 / OI-13: single-instance guard
- Original failure: 4 (clean rerun) / 19 (run 1) agents alive at once on one buffer; each
  adopts the newest active session → duplicate collection possible.
- Root cause: no instance guard in `main.run()`; Settings guard used `windll...GetLastError`
  (unreliable) and failed open silently.
- Solution: new agent/src/platform/single_instance.py (698b158da336): `acquire(name)` →
  CreateMutexW("Local\\"+name) via WinDLL(use_last_error=True) + ctypes.get_last_error();
  returns handle / None (ERROR_ALREADY_EXISTS) / raises OSError; handle held for process
  life in `_held` (kernel releases on death). main.run() (74c34c7183ed) acquires
  AGENT_MUTEX_NAME="GuardianX_Agent" after the --onboarding/--settings branches and before
  DPI check/store open: None → lifecycle line + truthful info box ("already running … ^ …
  right-click") + exit 0; OSError → lifecycle line + error box + exit 1 (fail CLOSED: no
  collection when uniqueness cannot be established). Settings guard uses the same helper;
  failure logged (OI-13), still allowed (a 2nd Settings window is harmless).
- Tests: test_single_instance.py (a02cf5c25fb6): real kernel mutex held by raw ctypes →
  main() builds nothing; normal start builds 1/1; lock-creation failure → exit 1, nothing
  built, error shown + logged; holder process TERMINATED → lock acquirable (no stale lock);
  same-process double acquire → None. test_duplicate_collection.py (8091f7a42310) REPLACED
  the strict-xfail TrayApp-level test with the same invariant (≤1 collector, ≤1 active
  session per buffer) driven through two real main() runs + the real mutex.
  conftest.py (0e0dca41624b): every test gets unique lock names (never the real ones;
  acquired handles released after each test).
- Main-agent verification: BEFORE (behavioural, placeholder module without guard): main built
  a collector while another instance held the lock ({'sessions': 1, 'trays': 1}) → AFTER 6/6.
  Mutations M-02a (guard result ignored), M-02b (lock failure fails open), M-02c
  (ERROR_ALREADY_EXISTS check removed) — all CAUGHT; restored hashes verified.
- Subagent verdict: PENDING.

### FIX F3 — NEW-A2 (+ OI-20 Restart Manager path): end-session handling
- Original failure: PROVEN before fix through pystray's real `_dispatcher`:
  WM_QUERYENDSESSION answered 0 (veto); WM_ENDSESSION left the collector running and the
  session active.
- Root cause: pystray routes the icon window's messages via `_message_handlers` and answers
  any unhandled message with 0; TrayApp registered no handler for end-session.
- Solution (agent/src/ui/tray.py 73b9bd685842): `_install_end_session_handlers()` adds
  WM_QUERYENDSESSION → return 1 (allow; nothing stopped yet — another app may still veto)
  and WM_ENDSESSION(wParam≠0) → `_stop_and_exit(icon, reason)` synchronously (collector
  stop + final flush, local session ended with reason "Windows signed out or shut down" /
  "closed by Windows to install or remove GuardianX" for ENDSESSION_CLOSEAPP, buffer closed,
  icon stopped). wParam=0 (cancelled) → nothing. Quit shares `_stop_and_exit` (reason None,
  behaviour unchanged). Missing `_message_handlers` is logged, not silent.
- Tests: test_end_session.py (8772e781346e) — 5 tests through `pystray._win32._dispatcher`.
- Main-agent verification: BEFORE 4 failed / 1 passed (cancelled case) → AFTER 5/5 (+6
  local_sessions tests). Mutations M-A2a (handlers not installed), M-A2b (query → 0),
  M-A2c (wParam ignored), M-A2d (session not ended; first attempt mis-applied, re-applied
  precisely), M-A2e (work done at query time) — all CAUGHT; restored.
- Subagent verdict: PENDING.

### FIX F4 — OI-19 + OI-20: installer
- OI-19 root cause: [Registry] `ValueType: string; ValueData: ""; Flags: dontcreatekey
  uninsdeletevalue` writes `GuardianX=""` on every install (Inno help: dontcreatekey only
  applies "if the key did not already exist").
- OI-20 root cause: no AppMutex/handling; uninstall ran with agents alive.
- Solution (agent/installer/installer.iss 09caf72213ff): [Registry] entry REMOVED (Setup can
  no longer write the Run value at all); `[Code] CurUninstallStepChanged` →
  `RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run',
  'GuardianX')` at usUninstall (documented Pascal Script API); `AppMutex=GuardianX_Agent`
  (Inno help: Setup AND Uninstall check it at startup). Chose explicit [Code] over
  `ValueType: none + uninsdeletevalue` because Inno's help does not document that the
  latter deletes the named value (its NOTE says the old type-none trick is unsupported).
- Tests: test_installer_script.py (f8070d72316c) — no [Registry] Run write; uninstall
  RegDeleteValue on the exact key/value at usUninstall; AppMutex names the agent mutex read
  from single_instance.py SOURCE (conftest renames the module attribute); constant pinned.
- Main-agent verification: BEFORE 3 failed (+ found and fixed a bug in the new test itself:
  it first compared against the conftest-renamed attribute) → AFTER 4/4; ISCC compiles the
  [Code] section (exit 0). Mutations M-19a (old [Registry] line), M-19b (wrong value name),
  M-20a (AppMutex removed), M-20b (wrong mutex name) — all CAUGHT.
- Runtime behaviour (install over a participant's Run value; uninstall with agent running)
  requires a human VM run → cannot be VERIFIED from the host.
- Subagent verdict: PENDING.

### FIX F5 — OI-01 INTERIM (D5 still deferred)
- Original failure: "Finish & Open GuardianX" opens nothing; agent continues tray-only with
  its icon hidden in the overflow.
- Solution: Ready button relabelled "Finish"; Ready copy says GuardianX keeps running with no
  window, the shield is in the notification area, click ^ to show hidden icons, right-click
  to start/end a session (ready.py b7d208d09b11). `TrayApp.run(announce=(title, msg))`
  shows one Windows notification when the icon appears (failure logged, not fatal);
  main.run passes it ONLY when this launch ran onboarding and enrolled (not at every
  start/login). Second-launch notice in F2 uses the same wording.
- Tests: test_finish_flow.py (86c740d0bfb8) — 7 tests. Test fakes of TrayApp.run in
  test_lifecycle_diagnostics / test_single_instance / test_duplicate_collection now accept
  `announce=None` (signature mirror only; no assertion changed).
- Main-agent verification: BEFORE 5 failed / 2 passed (correct quiet baselines) → AFTER 7/7.
  Mutations M-01a (label "Open" again), M-01b (old copy), M-01c (never announced), M-01d
  (announced at every start), M-01e (icon not made visible), M-01f (notify failure
  uncaught) — all CAUGHT; restored hashes verified.
- Status: at best PARTIALLY SOLVED by design — the visible normal state (D5) is BLOCKED.
- Subagent verdict: PENDING.

## Phase C — independent verification of F1–F5 (same forensic engineer) — DONE
Report: `.claude/phase2/reviews/C_fix_verification.md`. It reproduced 510/0, matched the new
exe module-for-module to source (47/47), and stress-tested with real kernel objects, real
pystray windows and real Restart Manager. Disclosed incident: one of its runs used `python -E`
and created 9 `__pycache__` dirs, deleted at once; main agent re-checked: 0 remain and all
fixed-file hashes matched the log.

| Fix | Phase C verdict | Stress tests (subagent) | Defects found in the main agent's solution |
|---|---|---|---|
| F1 | VERIFIED SOLVED (host) | real main.main() startup under a platform/subprocess trap incl. unknown argv → 0 calls; frozen bundle has no system/uname/win32_ver in agent code | TEST GAP: `__import__('platform').system()` in main.run survived 21 tests |
| F2 | VERIFIED SOLVED (host, one-agent invariant) | 6×30 concurrent processes → exactly 1 holder each; 3 killed holders → never stale; OpenMutexW(unprefixed) finds `Local\` object (Inno AppMutex semantics); Setup.e32 imports OpenMutexW | TEST GAP: lock moved after onboarding survived the suite; WRONG WORDING while the wizard is open; hand-typed `--onboarding` unguarded (could re-enroll); squatting = accepted limitation (needs code in the session) |
| F3 | PARTIALLY SOLVED | 30/30 real pystray-window runs timed across epoch writes/re-registration: query→1, stop+flush, session ended, integrity_check ok, 3–24 ms; real RmShutdown: 0 with fix vs 351 + session left active with handlers disabled | DEFECT (a) PROVEN: pystray swallows handler exceptions → one failing step skipped the rest (store open, loop running); DEFECT (b): stale 'active' session adopted at next start after crash/kill/power loss; TEST GAP (c): skipping stop/flush survived |
| F4 | UNPROVEN (needs VM) | ISCC compile ok; script-level correct | TEST GAP: `//`-commented RegDeleteValue survived; legacy empty Run value on old installs not cleaned; old-build agents hold no mutex; same 0.2.0 version string |
| F5 | PARTIALLY SOLVED (by design, D5) | — | toast never exercised on a real shell (VM) |

## Phase D — main-agent corrections (2026-10-08)
| ID | Finding | Correction | Test (BEFORE → AFTER) | Mutation |
|---|---|---|---|---|
| D-1 | F1 test gap | test drives the whole real main() startup with stdlib platform OS queries + subprocess trapped, incl. unknown argv | passes on correct code (guard) | `__import__('platform').system()` in main.run → CAUGHT |
| D-2 | F2 test gap | test parks the first agent's onboarding child and launches again: exactly one wizard | passes on correct code | lock moved after onboarding (valid mutant — first attempt was a syntax error and was NOT counted) → CAUGHT ("a second wizard was spawned") |
| D-3 | wording while wizard open | notice now covers "setup window still open" and the background state | FAIL → PASS | wording removed → CAUGHT |
| D-4 | hand-typed --onboarding | `run_onboarding_cli` takes ONBOARDING_MUTEX_NAME (new, single_instance.py) and refuses when already enrolled; conftest isolates the new name | 2 FAIL → PASS | enrollment check removed → CAUGHT; wizard lock removed → CAUGHT |
| D-5 | F3 defect (a) | `_stop_and_exit` runs each step (stop+flush, end session, close buffer, stop icon) in isolation; every failure logged to agent.log | 2 FAIL → PASS | isolation removed → CAUGHT |
| D-6 | F3 defect (b) | new `SqliteEpochStore.end_stale_active_sessions(reason)` (ended_at_ms left NULL — unknown, not invented; creates no table); main.run calls it after taking the lock, logs a lifecycle line. TrayApp adoption code and its accepted test unchanged | 2 FAIL → PASS | not called → CAUGHT; invented end time → CAUGHT; creates table → CAUGHT |
| D-7 | F3 test gap | shutdown test waits for a sample, asserts the final partial epoch row (epochs+rejected +1) and both hook listeners gone | passes on correct code | stop/flush skipped → CAUGHT |
| D-8 | F4 test gap | installer test strips Pascal `//`, `{ }`, `(* *)` comments in [Code] | passes on correct code | `//` → CAUGHT; `{ }` → CAUGHT |
Mutation battery: scratchpad `mut_phase_d.py` — 12/12 CAUGHT (+ valid D-2 re-run), every
restore SHA-256-identical. NOT changed, with reasons: legacy empty Run value cleanup (no field
installs exist; Phase 2 never shipped — NON-GATING, recorded); old-build agents without mutex
(VM procedure: kill them before testing); version string (hash distinguishes builds; NON-GATING);
mutex squatting (requires hostile code already in the user session; accepted limitation).

Suite after Phase D: **518 passed, 0 xfailed**, 4 warnings (pre-existing), 0 `__pycache__`.
Protected unchanged (phase0 tool 47aed08d3f72, phase1 tool 12c8a6a2954e, collector 0b9590fd0008,
keyboard f32f27fe73a8, feature_spec ea3af68f190e, REVIEW_LOG d91b603bcb1d); 5 constants unchanged.
**Changed vs Phase B:** main.py eca3ba8ecdcb8b92, single_instance.py aae05569dabca5e8,
tray.py fe4d7d03e28c53a3, **sqlite_store.py 40a4c7160aff930e (was 1abd1c05976c — new method
only; full Phase 0/1 regression inside the 518 is green)**, conftest 522af7fa798e8372, tests:
test_no_platform_shell_out 730368f0c649d3f1, test_single_instance db6a700c42af4646,
test_end_session 018bb22320e12e24, test_installer_script c574bbcf1f1dba8a.
installer.iss unchanged since Phase B (09caf72213ff5ab5).
Rebuild: GuardianX.exe 7CFF96203AE40004BC3785BDCD832DB29A657DEACDCB3D3E156DF370389F2EFE
(3,514,569 B); installer 45FEC9FBE102C7F5A632E7A5D659C31759091DECD59C107B544FB034D2735629
(16,658,113 B).
Phase D re-verification by the same subagent: PENDING.

## Phase D re-verification (same subagent) — DONE
Report: `.claude/phase2/reviews/D_correction_verification.md`. D-1, D-2, D-3, D-4, D-5, D-7, D-8:
VERIFIED SOLVED (all four Phase-C surviving mutations now caught; D-7 15/15 under 6 CPU burners).
**D-6: REGRESSED (narrow)** — NEW-D1 PROVEN by before/after runs: a `local_sessions` table made
before the `ended_reason` column made EVERY launch exit 1 ("no such column: ended_reason"),
because `end_stale_active_sessions` skipped the column migration TrayApp used to perform and now
runs before TrayApp. NEW-D2: two surviving mutations (cleanup before the lock — would end the
LIVE agent's session; `WHERE status='active'` dropped). Minor: os.system('ver') survived the D-1
trap; wizard lock released right after acquire survived; a refused wizard child (parent killed,
GuardianX relaunched) exits silently; NEW-D4 (dev-only console UnicodeEncodeError in notify.log's
print under cp1252 — frozen app unaffected). Updated: F1 VERIFIED SOLVED (host), F2 VERIFIED
SOLVED (host), F3 PARTIALLY SOLVED (NEW-D1/D2 open), F4 UNPROVEN (VM), F5 PARTIALLY (D5).

## Phase E — main-agent corrections of the Phase D findings (2026-10-08)
| ID | Correction | BEFORE → AFTER | Mutation (valid, parsed) |
|---|---|---|---|
| E-1 NEW-D1 | `end_stale_active_sessions` calls `_ensure_local_sessions_table()` once the table is known to exist (migrates ended_reason; still creates nothing on a fresh buffer) | legacy-schema test [no active row] and [active row]: both FAIL ("no such column") → PASS | migration removed → CAUGHT |
| E-2 NEW-D2 | tests: live agent holds the lock + active row → second launch leaves it active, reason NULL; an ended row keeps reason + ended_at_ms | guards (pass on correct code) | cleanup before lock → CAUGHT (3 tests); WHERE dropped → CAUGHT (3 tests) |
| E-3 | startup trap also forbids os.system / os.popen | guard | os.system('ver') in main.run → CAUGHT |
| E-4 | wizard-lock lifetime test; refused wizard shows "The GuardianX setup window is already open…" | lifetime: guard; silent: FAIL → PASS | lock released early → CAUGHT; message removed → CAUGHT |
| NEW-D4 | NOT changed: dev-only (terminal runs); recorded NON-GATING | — | — |
Suite: **524 passed, 0 xfailed**, 4 warnings (pre-existing), 0 `__pycache__`; protected hashes +
5 constants unchanged; real ~/.guardianx unchanged. Hashes: main.py d1fb0b8fa3c9fd63,
sqlite_store.py 0a125fb32df67a21, test_single_instance.py 56ae7842545f2c04,
test_no_platform_shell_out.py 0130895b4fddcdc2 (others as in Phase D).
Rebuild: GuardianX.exe 943ECCD2581A0B628414E7A6717CD91E25BA48557D381A8E5A0DB217A19AAF70
(3,514,643 B); installer E20FE717088BBF2ABFA159E6A9637E31E607C3630A07C8180311C95AE7632D9C
(16,657,776 B).
Phase E localized re-verification: PENDING.

## Phase E re-verification (same subagent) — DONE
Report: `.claude/phase2/reviews/E_correction_verification.md`. E-1, E-2, E-3, E-4: VERIFIED SOLVED;
"chain clean of MATERIAL issues". F3 → PARTIALLY SOLVED (host-solved; real shutdown VM-only).
New LOW findings, both from D-6 and proven before/after: NEW-E1 (an external write transaction
held >30 s aborted startup — the cleanup always ran an UPDATE, which needs the write lock even
with no matching row; pre-D-6 code started in 0.0 s), NEW-E2 (legacy buffer read-only/locked
surfaced as "no such column" — `_ensure_local_sessions_table` swallowed EVERY ALTER error).
Residual test gaps: os.spawn*/startfile/exec* not trapped; no assertion that the wizard notice
is absent on the normal path.

## Phase F — main-agent corrections of the Phase E findings (2026-10-08)
| ID | Correction | BEFORE → AFTER | Mutation (valid) |
|---|---|---|---|
| NEW-E1 | `end_stale_active_sessions` READS first (`SELECT 1 … WHERE status='active' LIMIT 1`) and returns 0 without any write when nothing is stale; migration + UPDATE only when something is stale | lock test FAIL (≈30 s wait, abort) → PASS (<5 s, main()=0) | read-first removed → CAUGHT |
| NEW-E2 | `_ensure_local_sessions_table` ignores ONLY "duplicate column name"; any other OperationalError re-raised (real cause surfaces) | FAIL → PASS | blanket pass restored → CAUGHT; always re-raise → CAUGHT (10 tests) |
| gap | startup trap covers every os.spawn*/exec*/startfile | guard | os.spawnv in main.run → CAUGHT |
| gap | test: normal wizard path shows no notice | guard | notice on normal path → CAUGHT |
| test change (ledger) | `test_a_buffer_from_before_ended_reason_still_starts`: since NEW-E1 the cleanup no longer writes when nothing is stale, so the column is added by the production path — TrayApp's constructor. The test now builds the REAL TrayApp (session stub) instead of a fake; the column-present assertion is KEPT and is now satisfied end-to-end | — | TrayApp-path migration removed → CAUGHT |
Suite: **528 passed, 0 xfailed**, 4 warnings (pre-existing), 0 `__pycache__`; protected hashes +
5 constants unchanged; real ~/.guardianx unchanged. sqlite_store.py caee372fcae09d80,
test_single_instance.py 13b14618b2ef9b46, test_no_platform_shell_out.py dc6d43a96ae6ddb3.
Rebuild: GuardianX.exe 04B03DFA7EC07C1BB655B617C6DD5AC6B1EFDF40E8D6095E024C5CCACE00FD99
(3,514,802 B); installer 7C8840A3E81BCBD527A1C3E97E562526E631BDFDB210A2BB08441209CB7D4F98
(16,656,586 B).

## Phase F re-verification + Phase G FINAL adversarial pass (same subagent) — DONE
Reports: `reviews/F_correction_verification.md`, `reviews/G_final_adversarial.md`.
Phase F: NEW-E1 VERIFIED SOLVED (45 s external lock, nothing stale → main()=0 in 0.0 s; three
mutants caught), NEW-E2 VERIFIED SOLVED (real causes surface; duplicate column silent), gap fixes
VERIFIED SOLVED, legacy-test ledger change judged LEGITIMATE (all assertions kept, now via the real
production migrator). Stress matrix: NEW-E2 re-raise does not break starts on migrated buffers
(duplicate-column check needs no lock); only an unwritable LEGACY buffer now fails visibly with its
true cause (accepted); stale row + foreign lock >30 s → visible transient abort, next start closes
the row (accepted; adopting an unclosable session is the bug D-6 removed).
Phase G: cross-process lifecycle harness (separate pythonw processes, real main(), real mutex,
store, TrayApp, pystray loop, collector with inert hooks) 21/21: second launch exits 0 in 0.4 s
with a true message and leaves the first agent + its active session untouched; kill mid-session +
restart → stale row ended (NULL end, explicit reason), nothing adopted; real RmShutdown → 0, session
ended "install or remove"; Quit → exit 0, real end time, clean exit logged; normal start → no box;
PRAGMA integrity_check ok; agent.log free of credentials/answers/email. Frozen exe's agent mutex
name == AppMutex (GuardianX_Agent); fresh ISCC compile size-identical to the shipped installer.

### FINAL VERDICTS
| Chain | Final subagent verdict | Issue state |
|---|---|---|
| F1 + D-1, E-3, F-gap — OI-21, OI-03 mechanism | VERIFIED SOLVED (host) | VERIFIED (host); VM confirmation item 8 |
| F2 + D-2, D-3, D-4, E-4, F-gap — OI-02, NEW-A1, OI-13 | VERIFIED SOLVED (host, real kernel mutexes) | VERIFIED (host); VM confirmation item 7, 10 |
| F3 + D-5, D-6, D-7, E-1, E-2, NEW-E1, NEW-E2 — NEW-A2 | UNPROVEN (complete + proven on host, no known defect; real sign-out/shutdown is VM-only) | BLOCKED on human VM run (items 5, 6) |
| F4 + D-8 — OI-19, OI-20 | UNPROVEN (script correct, compiles; behaviour VM-only) | BLOCKED on human VM run (items 1–4) |
| F5 — OI-01 interim | PARTIALLY SOLVED (by design) | PARTIALLY SOLVED; full fix BLOCKED on D5; VM item 9 |
Every correction D-1…D-8, E-1…E-4 and the Phase F items: VERIFIED SOLVED. D-6's regression closed.

### Remaining after the loop (none MATERIAL per the final pass)
- G-1 (low, test gap): suppressing a held-write-lock ALTER error ("locked") survives — add a
  held-lock variant of the real-cause test. OPEN, NON-GATING.
- G-2 (pre-existing, outside this loop's scope; inferred from code): exceptions in tray MENU
  actions (Start/Pause/Resume/End Session) are swallowed by pystray with no log and no message.
  Recommended next fix (Urgentfixes rule 12/13): wrap them like `_stop_and_exit`, log + show a
  box. Acceptance: with start_local_session raising, agent.log names the error, a box appears,
  collector not running. OPEN.
- Accepted / recorded: NEW-D4 (dev-only console print crash), mutex squatting (needs hostile code
  in the session), legacy empty Run value on pre-fix installs (no field installs exist), old-build
  agents hold no mutex (kill before VM tests), shared 0.2.0 version string.

### HUMAN VM ACCEPTANCE CHECKLIST (exe 04B03DFA…, installer 7C8840A3…, clean Win11 VM,
### process auditing on, old agents killed first, FICTIONAL data only)
1. Fresh install: HKCU Run\GuardianX absent after Setup; present only after onboarding with the
   quoted exe path only.
2. Reinstall over an existing Run command: value byte-identical before/after; Setup exit 0.
3. Setup with the agent running: Inno "currently running" prompt; after tray Quit + OK the install
   completes; never exit 0x5.
4. Uninstall with the agent running and a session active: same prompt; afterwards no GuardianX
   process, install dir gone, Run value absent.
5. Sign-out and `shutdown /r` with real hooks: no "app is preventing shutdown"; after reboot the
   session row is ended "Windows signed out or shut down" with a real end time; last epoch within
   one epoch length of shutdown.
6. Kill the agent mid-session, restart: row ended with the stale reason and NULL end time; tray
   shows not collecting.
7. ≥3 Explorer launches + Start Menu + autostart: exactly one agent alive; extras exit 0 after the
   box; one shield in the overflow.
8. Same under 4688 auditing: no GuardianX-parented cmd/conhost; `state`→`agent starting` < 2 s.
9. Finish: notification within 5 s; icon in overflow (screenshot BEFORE focus leaves the flyout);
   no notification at a later login.
10. Kill the parent while the wizard is open, relaunch: one "setup window is already open" box; no
    second wizard.

---

# R1 PACKAGE — G-2 + NEW-A5 (2026-10-08, after the user's approval phrase)

Design approved with decisions D8–D13 (`STATE.md`). Investigation and runtime proof:
`R1_G2_A5_INVESTIGATION.md`. Plan: `PLAN.md` amendment 2026-10-08.
Status of everything below: IMPLEMENTED · TESTED · MUTATION-CHECKED — **not yet independently
verified** (the verifier runs next), and the install/uninstall/reinstall behaviour is
**AWAITING VM/HUMAN VERIFICATION** (items V11–V15 below).

## Measurements

| | Before | After |
|---|---|---|
| Suite (Appendix C, no-hook, fake HOME) | 528 passed | **603 passed**, 4 warnings (pre-existing Pillow/Tk), 0 xfailed |
| Phase 0/1 deterministic regression subset (required by D10) | — | **440 passed** |
| Mutants | — | **34/34 caught**, every file restored to its pre-mutation SHA-256 |
| `__pycache__` under the repo | 0 | 0 |
| ISCC compile of `installer.iss` | — | Successful compile, exit 0 (to a scratch `/O`, never the repo) |

## Fixes

### R1-A — G-2: a tray action can no longer fail silently or leave a lying state
- Root cause: pystray's window procedure wraps every message in a bare `except:` that hands the
  exception to `icon._log` (`pystray/_win32.py:411-418`); no `logging` handler is configured in
  `agent/src`, so the record falls through to `logging.lastResort` on `sys.stderr`, which is None
  under `pythonw.exe`. Measured: no exception escaped, no box, no log line — `agent.log` was never
  even created.
- Fix: a UI-agnostic action layer, `agent/src/session_controller.py` (`SessionController`).
  `ui/tray.py` is now a thin adapter over it. Three guarantees, each mutation-checked: every
  failure is logged **and** shown; transitions are transactional (`start()` leaves a running
  collector with an `active` row, or neither; `end()` ends the row even when `stop()` raises);
  state is re-derived from the buffer before every action and the repaint runs in a `finally`.
- Files: `session_controller.py` (new), `ui/tray.py`.
- Tests: `agent/tests/test_session_actions.py` (23).
- Status: **FIXED — host-verified by test, pending independent verification.**

### R1-B — Finding 3: a partial `CollectorSession.start()` left a live OS keyboard hook
- Root cause: the keyboard hook is installed before the mouse hook and `_running` is set last, so a
  failure in between left a capturing hook with `is_running()` False, no epoch thread draining the
  bounded queue, and `stop()` unable to clear it (it returns early while `_running` is False).
  Against Agent Briefing §4. Measured; `R1_G2_A5_INVESTIGATION.md` §1.2 case 2b.
- Fix (decision D10, narrow): `start()` is atomic — `_abandon_partial_start()` then re-raise; a new
  public `quiesce()` tears down a session that is running, never started, or half-started.
  **`stop()` is unchanged**, so no Phase 1 behaviour moved.
- Two defects found by executing the failure path rather than reading it: `quiesce()` first
  delegated to the `stop()` that had just failed, leaving the hooks installed; and
  `_abandon_partial_start()` called `join()` on a thread that had never started, raising
  `RuntimeError`. Both fixed and pinned
  (`test_quiesce_releases_the_hooks_even_when_the_clean_stop_fails`,
  `test_a_worker_thread_failure_stops_the_hooks_and_the_other_thread`).
- Files: `agent/src/collector.py` (protected baseline — new hash recorded below).
- Tests: 8 added to `agent/tests/test_collector.py`; Phase 0/1 subset re-run (440 passed).
- Status: **FIXED — host-verified by test, pending independent verification.**

### R1-C — NEW-B2: Resume wrote epochs into a session the buffer had already ended
- Root cause: after the collector's own Ruling A shutdown the row is `ended`, but nothing told the
  tray, which kept `_session_active` True, reported "paused" and offered Resume.
- Fix: `refresh_from_store()` before every action; Resume on a row that is no longer active is
  refused with a plain message, and the menu rebuilds to offer a new session.
- Residual, recorded honestly: pystray evaluates a menu item's visible/enabled callbacks when it
  rebuilds the menu — after each action, not on each right-click — so a session ended behind the
  tray's back still shows Resume until the next action. That action is where it is caught, so no
  collection can enter the finished session. Making the icon update promptly needs a state-change
  callback from the collector, which would run on a background thread and therefore must not touch
  pystray; deliberately not done (NEW-B3 residual, for R2/R3 where D5 owns live state display).
- Status: **FIXED — host-verified by test, pending independent verification.**

### R1-D — NEW-A5: uninstall kept the right to collect (decisions D8/D9, option 2a)
- Root cause: `is_enrolled()` was the only gate and `client_state` survives an uninstall; the
  consent version reached only the in-memory payload the Phase 2 dev stub discards, so
  `consent_version` and `agreed_at` (both NOT NULL in §02 `consent_records`) existed nowhere on the
  device. Proved at runtime on the VM: uninstall 01:01:05 → reinstall 01:01:21 → `enrolled=True`
  01:03:11, straight to the tray with no consent shown.
- Fix: consent validity is bound to the installation; participant data is preserved.
  - Setup writes a fresh marker per run (`agent/installer/installer.iss` `[Code]`
    `CurStepChanged(ssPostInstall)`); `[UninstallDelete]` removes it. **Nothing** in the installer
    touches `~/.guardianx` — asserted by a test, because on a developer machine that directory also
    holds the accepted Phase 0/1 gate artifacts.
  - `agent/src/platform/install_id.py` reads it; a frozen build with a missing, empty, oversized or
    unreadable marker returns None = "cannot establish", never a usable identity.
  - `agent/src/consent_gate.py` stores and evaluates the three facts, failing closed on each of
    D9's triggers (missing fact, version change, installation change) and on an installation that
    cannot identify itself.
  - `review.py` records the fact at Review → Confirm, in the same step as `enrollment` and not
    earlier (`test_close_before_submit_invariants` still green).
  - `main.py` gates startup: an unverifiable installation refuses to start (exit 1, explained, and
    deliberately **not** sent round the consent screen — that would record another unverifiable
    fact and ask again forever); a re-consentable state spawns `--reconsent`; declining means
    nothing is measured and nothing is deleted.
  - `agent/src/ui/onboarding/reconsent.py` shows the **existing** `ConsentScreen` on its own so an
    enrolled participant can agree again. Without it the gate would brick the application.
- Consequence recorded deliberately: an in-place **upgrade** also re-asks, because every Setup run
  writes a new marker. Intended — a new build may carry a revised agreement.
- Tests: `agent/tests/test_consent_gate.py` (38), `test_installer_script.py` (+6),
  `test_onboarding_invariants.py` (+2 blocks of assertions).
- Status: **FIXED on the host; install/uninstall/reinstall behaviour AWAITING VM/HUMAN
  VERIFICATION (V11–V15).**

### R1-E — D12: local session timestamps are wall clock
- `started_at_ms`/`ended_at_ms` held `perf_counter()*1000` (measured `1348278610.06`). §02 types
  `sessions.started_at` as TIMESTAMPTZ and §05 takes `started_at`/`ended_at`; Stage 1 buffers
  offline, so the row is the only source. Now Unix epoch milliseconds at all four call sites, with
  a dated note in the schema. No test weakened: no test asserted a perf_counter origin.

### R1-F — G-1 (decision D13, non-gating)
- The migration's narrowed `except` was pinned only for the read-only cause, so a mutant that also
  swallowed "database is locked" survived. Verified that the lock failure lands on the ALTER
  statement itself, and added
  `test_a_migration_blocked_by_a_write_lock_also_reports_its_real_cause`. No production change.

## Protected invariants after this package

Unchanged: `phase0_sensor_validation.py 47aed08d3f72`, `phase1_profile.py 12c8a6a2954e`,
`hooks/keyboard.py f32f27fe73a8`, `shared/feature_spec.yaml ea3af68f190e`,
`REVIEW_LOG.md d91b603bcb1d`, `PHASE_LOG.md 6858e80b02f7`; CPU 2.0 / RAM 50.0 /
GATE_MIN_MINUTES 10.0 / GATE_TOLERANCE_PCT 5.0 / BURST_ADVISORY_S 15.0; the accepted gate
artifacts (`be98ae28…`, `77d3aa82…`) and the real `agent.log` (4,061 B, 2026-09-15).

Changed, with new hashes (first 14 of SHA-256):
`collector.py d86aeda0add04f` (was `0b9590fd0008` — a protected baseline file, changed under D10),
`buffer/sqlite_store.py e4f764d48a971c`, `main.py 1fbf0024ad780a`, `ui/tray.py 7aad731ed2675f`,
`ui/onboarding/review.py aa25aa15a83933`, `installer/installer.iss db610124153172`, and the new
`session_controller.py d339bb302e01e3`, `consent_gate.py 65c8b33577f0db`,
`platform/install_id.py 50939742c3e745`, `ui/onboarding/reconsent.py 8a0ecf75ba7c10`.

Line endings were restored to each file's own style after editing (handoff §24/§35): `ui/tray.py`
back to LF, `test_session_actions.py` de-mixed to CRLF.

No commits. The repo's `dist/` was not rebuilt; the ISCC run wrote only into the session
scratchpad and bundled the **pre-R1** PyInstaller output, so it is a compile check and not a
release candidate.

## Added to the human VM acceptance checklist

| # | Item | Acceptance |
|---|---|---|
| V11 | Fresh install → onboarding → Start Session | a session starts; `{app}\install_id.txt` exists and is non-empty |
| V12 | **Uninstall → reinstall → launch** | the agreement is shown again before anything can be measured; `~\.guardianx` still holds the buffer and the enrollment row; after accepting, Start Session works and `local_sessions` gains a NEW session with the old rows intact |
| V13 | Uninstall alone | `{app}` and the marker are gone; `~\.guardianx` untouched; the HKCU Run value is absent |
| V14 | Delete `install_id.txt` by hand, then launch | one box saying GuardianX cannot confirm the installation; the agent exits; no tray icon; nothing collected |
| V15 | A tray action failing in the frozen build | a real message box appears and `agent.log` names the error (G-2 in the shipped process) |

## R1 correction round 1 — 2026-10-09 (self-review, before independent verification)

The first independent verifier run was **terminated by a session rate limit before it produced
any findings** and wrote no report, so nothing below comes from it. Repository integrity was
checked immediately afterwards, because that agent had been authorised to mutate production files
in place and restore them: all ten R1 file hashes, all six §20 protected hashes, both accepted gate
artifacts and the real `agent.log` (4,061 B, 2026-09-15) were byte-identical, 0 `__pycache__`, and
the suite re-ran at 603 passed. Nothing was left mutated.

Two items were then applied that had been queued deliberately rather than changed while a verifier
was running its own suite.

### R1-G — the action layer's consent default was fail-OPEN
- Found by re-reading `session_controller.py`, not by a test failing.
- `__init__` set `self._consent_status = consent_gate.VALID` and then called
  `refresh_from_store()`, which **returns early when `self._store is None`** — so a controller
  built without a buffer kept VALID, and `start()` would have called `session.start()` and
  collected. The `CollectorSession` carries a store of its own, so epochs would really have been
  written.
- Not reachable in production (`main.py:431` and the protected `agent/tools/phase1_profile.py:323`
  both pass a store, and the only no-store construction in the suite uses a stub session that
  never acts), but a fail-open default in the one place decision D9 promises to fail closed is only
  ever a defect waiting to happen.
- Fix: the default is now `consent_gate.MISSING`, relaxed only by actually reading a valid fact out
  of a buffer; `refresh_from_store()` documents that no buffer means consent cannot be established,
  which is a refusal.
- Test: `test_a_controller_with_no_buffer_refuses_to_collect` — Start and Resume both refuse, both
  report, and the collector is never started. Mutant M35 catches a reversion.
- Consequence handled: `test_the_action_layer_quiesces_a_session_that_does_not_clean_up_after_itself`
  had been relying on the old fail-open default to reach the rollback path. Its **setup** now uses
  a real buffer with a real consent fact; every assertion in it is unchanged.

### R1-H — the `--reconsent` child had no coverage of its own
- `main.run()` spawns `GuardianX.exe --reconsent`, but `run_reconsent_cli()` itself was untested,
  and it is the function that actually records a new agreement.
- Five tests added: it records a new agreement and leaves the enrollment alone; it writes nothing
  for someone who never enrolled (it can be typed by hand); it does not reopen on an already-valid
  consent, nor overwrite that agreement's timestamp; declining leaves the gate closed; and a second
  agreement window is refused with a message, since two at once could record two different
  versions. Mutants M36-M38 cover the three guards.
- No production change was needed — the guards were already there, just unverified.

### Measurements after this round

| | |
|---|---|
| Suite | **609 passed**, 0 failed, 4 pre-existing warnings |
| Phase 0/1 deterministic subset (D10) | **440 passed** |
| Mutants | **38/38 caught**, every file restored to its pre-mutation SHA-256 |
| `__pycache__` | 0 |

`session_controller.py` is now `787ccf6c7e194f` (was `d339bb302e01e3`). Every other R1 hash, all six
§20 protected hashes, the five gate constants and the accepted evidence are unchanged.

### Recorded as an OBSERVATION, no change made

`CollectorSession._abandon_partial_start()` joins the two worker threads with `timeout=5` while
holding `_hook_lock`, whereas `stop()` deliberately joins outside it. `_hook_lock` is an `RLock`,
and the only worker code that takes it is `_re_register_keyboard`, which `_epoch_loop` cannot reach
until a full epoch length has elapsed — so during a failed `start()` no worker can be waiting on
it. The worst case is the rare path "`stop()` raised AND the epoch thread is mid-re-registration"
reached through `quiesce()`: a bounded 5-10 s stall, not a deadlock. `quiesce()` is never on the
WM_ENDSESSION path; it was deliberately kept out of `ui/tray.py::_stop_and_exit` to protect F3's
shutdown time budget, and `test_windows_ending_the_session_never_raises_a_message_box` pins the
related promise that no modal box is raised there.

**Still not independently verified.** The verifier loop has not yet produced a verdict, and
NEW-A5's install/uninstall/reinstall behaviour remains AWAITING VM/HUMAN VERIFICATION (V11-V15).

## R1 correction round 2 — 2026-10-09, answering independent review H

Review: `.claude/phase2/reviews/H_r1_adversarial.md` (verifier H, no build context, read-only except
its own report; it verified every mutated file was restored byte-identically and that
`phase1_profile.py` is still `12c8a6a2954e`).

Its verdicts before this round: G-2 VERIFIED SOLVED on host for the failure modes it could inject,
but NOT fully closed for F-1/F-3/F-4; NEW-A5 VERIFIED SOLVED on host at the logic level, with the
installer itself still needing a VM run. One MATERIAL defect survived.

### F-1 (MATERIAL) — FIXED: Resume racing the collector's own Ruling A shutdown
- Confirmed in the code before changing anything. `_shutdown_on_hook_failure`
  (`collector.py`) calls `stop()` and only **then** `end_local_session`, on a background thread
  sharing no lock with the action layer. In that window the row still reads 'active' while the
  collector is already stopped, so `_resume` saw an active row, restarted the collector, and the
  row then turned 'ended' underneath it — epochs written under a finished session, on rows nothing
  flags. My `refresh_from_store` guard closed the *post*-shutdown case (NEW-B2) but not the
  *mid*-shutdown one.
- Worse, and the part I had missed entirely: `_pause` and `_end` both gated on
  `_session_active` (the row), not on the collector. After the race they read an ended row,
  returned "there is no session to pause/end" and left the hooks **live** — so the participant's
  own control for stopping measurement did nothing, and only Quit stopped it. Pause is the
  withdrawal control; that made this material rather than cosmetic.
- Fix, three parts:
  - `_pause` is now gated on `self._session.is_running()`. Whatever the row says, if something is
    being measured, Pause stops it.
  - `_end` does two independent jobs — stop measuring, and mark the session finished — and neither
    is gated on the other. It reports "Measurement was stopped. That session had already
    finished." rather than claiming to have ended a session that no longer existed.
  - `_resume` re-reads the row **after** `session.start()` returns and, if it is no longer
    'active', quiesces, clears the flag and says the session finished while it was starting.
    Reading before is not sufficient; this is a true TOCTOU and only the post-check closes it.
- Tests: `test_resume_does_not_survive_a_session_that_ends_while_it_is_starting` forces the exact
  Ruling A interleaving (the row is ended *during* `session.start()`);
  `test_pause_stops_measurement_even_when_the_row_is_already_ended`;
  `test_end_session_stops_measurement_even_when_the_row_is_already_ended`. Mutants M39-M41.
- `test_resume_refuses_a_session_the_buffer_has_already_ended` was also strengthened to count
  `session.start()` calls, so it pins the pre-start guard specifically. Without that, M13 was
  *masked* by the new post-start check rather than caught — defence in depth hiding a lost test.
  I did not write M13 off as equivalent.

### F-A (MATERIAL per the verifier) — ESCALATED to the user, deliberately NOT changed
The verifier reports that `epochs.epoch_start_ms` / `epoch_end_ms` still hold
`time.perf_counter()*1000` while §02 types `raw_epochs.epoch_start` as `TIMESTAMPTZ NOT NULL`, and
calls it "the same defect D12 cited, left in the table the model trains on".

The gap is real but I do not accept the prescription, and it is outside this package:
- D12 as approved says "persisted **local session** timestamps". Epoch timestamps are a different
  field in a different table, on the frozen Phase 1 measurement path.
- `perf_counter` is the **correct** clock there. Those values measure intervals — epoch length,
  dwell, idle gaps — and a monotonic clock is immune to the NTP steps and DST changes that would
  silently corrupt a wall clock. Replacing it would degrade measurement accuracy on the one path
  this project exists to measure accurately, for a dataset trained on once.
- The honest fix is to store a wall-clock **anchor** per epoch (or per session) and derive
  `epoch_start` at upload, which is Phase 3 ingestion design and has no implementation to attach to
  yet.
Recorded in `OPEN_ITEMS.md` as a Phase 3 blocker with this reasoning, and raised with the user
rather than silently fixed or silently dismissed.

### F-5 (NON-GATING, but G-2's own class, in code I wrote) — FIXED
Nothing installs Tk's `report_callback_exception`, so an exception inside a widget callback is
swallowed exactly as pystray swallows tray actions. `consent_gate.record()` is a database write, so
a locked or read-only buffer made the Continue button do nothing, log nothing and say nothing —
in `reconsent.py::_handle_agreed` and in `review.py::_handle_confirm`. Both are now guarded, logged
and reported, with messages that state the real consequence (the agreement was not saved; nothing
will be measured until it is). It already failed closed, so it was never a consent bypass.
Tests: two in `test_consent_gate.py` (including a partial write that must not satisfy the gate) and
`test_review_confirm_reports_a_consent_fact_it_could_not_record`. Mutants M44-M46.

### F-2 (NON-GATING) — FIXED
The action layer had no mutual exclusion; two concurrent `start()` calls produced two 'active' rows.
Only the pystray thread calls it today, but a second surface calling these same actions is the
entire reason this layer exists outside the tray (D5). `_perform` now takes a re-entrant lock
(re-entrant because an action's own repaint callback runs inside it).
Test: `test_two_threads_starting_at_once_create_only_one_session`. Mutant M43.

### F-3 (NON-GATING) — FIXED (messages)
Two failure messages asserted an outcome the code may not have reached ("Measurement has been
stopped", "the session has been marked finished"). Both now say what was attempted and what to do
if the icon still shows collection, per the rule that UI text must describe what the code does
(§26 item 13). The orphan-row-on-double-fault case keeps its existing behaviour: the row is left
'active' and the next agent closes it as a crash with an explicit reason, which is the designed
recovery, and `FAILED_START_REASON` is still written when that write succeeds.

### F-6 (OBSERVATION) — one part FIXED, the rest recorded
- **Fixed:** `state()` checked consent before `is_running()`, so a collector that was genuinely
  running reported "stopped" whenever consent was not valid — hiding it from the participant and
  removing Pause from the menu, leaving them no way to stop measurement they could see no sign of.
  What is actually happening now comes first; refusing to *start* remains `_require_consent`'s job.
  Test: `test_the_tray_reports_collecting_whenever_the_collector_is_running`. Mutant M42.
- **Recorded, not changed:** `quiesce()` joins workers with `timeout=5` while holding `_hook_lock`
  (bounded stall, never on the WM_ENDSESSION path); the Ruling A thread is unguarded and dies
  unlogged if `stop()` or the row update raises; nothing checks `is_alive()` after `start()`, so a
  dead pynput hook can still read as "collecting". The last two predate this package.

### F-4 (NON-GATING) — unchanged by design, now safe
After a Ruling A shutdown the tooltip and menu can still disagree until the next action, because
pystray only re-evaluates a menu item's callbacks when it rebuilds the menu. The *dangerous* part
is gone: F-1's fix means Resume cannot collect into the ended session and Pause/End always stop
measurement. Making the icon update promptly needs a state-change callback from a background
thread, which must not touch pystray; it stays with D5, which owns live state display.

### Measurements after this round

| | |
|---|---|
| Suite | **617 passed**, 0 failed, 4 pre-existing warnings |
| Phase 0/1 deterministic subset (D10) | **440 passed** |
| Mutants | **46/46 caught**, every file restored to its pre-mutation SHA-256 |
| `__pycache__` | 0 |

Changed this round: `session_controller.py 390a663dc67e56`, `ui/onboarding/review.py 0f514b8586d56f`,
`ui/onboarding/reconsent.py 47f577d656b745`. Unchanged: `collector.py d86aeda0add04f`,
`consent_gate.py 65c8b33577f0db`, `platform/install_id.py 50939742c3e745`, `main.py 1fbf0024ad780a`,
`ui/tray.py 7aad731ed2675f`, `buffer/sqlite_store.py e4f764d48a971c`,
`installer/installer.iss db610124153172`. All six §20 protected hashes, the five gate constants and
the accepted evidence are unchanged. No mixed line endings in any file touched. No commits.

**F-1's fix required no change to `collector.py`** — the race is closed entirely in the action
layer, which keeps the protected baseline file at the two narrow changes D10 authorised.

## R1 correction round 3 — 2026-10-09, answering review H's re-check

Review H re-checked the corrections and resolved F-2, F-3, F-4, F-5 and the F-6 `state()` change,
found **no new defect in them**, and re-derived the suite at 617 passed with 0 `__pycache__`. It did
not re-run the mutants, so it did not confirm the 46/46 figure. Two things stayed open.

### F-1 residual (MATERIAL) — FIXED, and this one did need `collector.py`
Review H was right and my first fix was incomplete. Re-reading the row after `session.start()`
only catches a row that ends *before* the re-read. If the Resume lands **inside**
`end_local_session`, before its UPDATE commits, the re-read still sees 'active', Resume succeeds,
and the row turns 'ended' with the collector running — epochs under a finished session until the
participant pressed Pause. As it put it: no check the action layer can make closes this, because
the row IS 'active' at every moment the action layer can look.

Fixed where the verifier said it belonged, taking its second suggestion (a shutting-down flag that
Start and Resume refuse) over its first (reordering Ruling A), because reordering alone would let a
**new** Start be clobbered by the same shutdown's `stop()`:
- `CollectorSession._shutting_down`, raised in `_handle_hook_failure` — under `_hook_lock`, which
  its only caller already holds, so the gap before the shutdown thread runs is covered too — and
  lowered only once the row has been marked ended, in a `finally`.
- `start()` refuses under the same lock while it is raised, raising a new `SessionEndingError`.
  Checking inside `start()` under the lock is what makes the refusal atomic.
- `is_shutting_down()` is public, so a UI never reads the private.
- The action layer turns that refusal into an explanation rather than an apology: Resume says the
  session has just finished because GuardianX lost its connection to the keyboard and offers Start
  Session; Start says GuardianX is still finishing the previous session and to try again shortly.
- Tests: `test_resume_is_refused_while_the_collector_is_ending_the_session` freezes the real Ruling
  A path *inside* `end_local_session` and clicks Resume in exactly review H's window;
  `test_start_is_refused_in_the_sliver_after_the_row_is_ended`;
  `test_a_session_can_be_started_again_once_the_shutdown_has_finished` (the refusal is a window,
  not a one-way door); `test_the_shutdown_stops_refusing_even_if_ending_the_row_fails`.
  Mutants M47-M50, M53.
- Correction to my own earlier claim: I said F-1 needed no `collector.py` change. That was true of
  the control half (Pause/End) and false of the data-integrity half. This is the third change to
  that protected file, beyond D10's two, and it is in scope under the standing instruction to fix
  defects the verifier finds that are required to close G-2.

### A further defect found while writing those tests (MATERIAL) — FIXED
A pytest thread-exception warning exposed that the Ruling A shutdown thread was unguarded — review
H had listed this as an F-6 observation, and executing it showed it was worse than an observation:
a raise from `stop()` or from the row update killed the thread **before `notify.show_error`**, so
GuardianX losing its connection to the keyboard produced **no visible sign at all**, and the row was
left 'active' for a later agent to mis-record as a crash.
- Each step is now isolated through the existing `_run_guarded` idiom, so one failing neither skips
  the other nor skips the message box, and both land in `agent.log` and `thread_errors()`.
- The first step is now `quiesce()` rather than `stop()`: if the clean stop raises, the hooks are
  still torn down before re-raising, so a hook failure cannot leave an input hook installed — the
  Finding 3 class, on a path that previously had no such guarantee.
- Tests: `test_a_hook_failure_is_still_reported_when_ending_the_row_raises`,
  `test_a_hook_failure_still_ends_the_session_when_stopping_raises`. Mutants M51, M51b, M52.

### F-A (STILL OPEN) — the verifier corrected my reasoning, and it is right
I had said the wall-clock anchor could be derived at upload. It cannot: nothing on the device
records the `perf_counter` value at session or process start, and `local_sessions` holds wall time
only, so **no epoch collected today can ever be placed in real time later**. The anchor has to be
captured on the collection path *before* real participant data exists.

What survives of my position: `perf_counter` is still the right clock for the interval arithmetic,
and D12 as approved does not cover epoch rows — so the fix is to **add** one wall-plus-monotonic
anchor, not to replace the clock. What changes is the urgency: this is not a Phase 3 design
question that can wait, it is a precondition for collecting real data. `OPEN_ITEMS.md` NEW-B5
updated accordingly. Still the user's decision, because it touches the frozen Phase 1 epoch path
and is outside R1's authorised scope.

### Two test-design errors of my own, both corrected
- `test_start_is_refused_while_the_collector_is_ending_the_session` asserted a message box that
  never appears, because in that window the **existing active-row guard** refuses first — the code
  was already right and my premise was wrong. It now asserts the outcome that matters (nothing new
  starts; no second 'active' row) and the flag's own narrower window has its own test.
- `test_a_session_can_be_started_again_once_the_shutdown_has_finished` clicked a menu item that was
  not on the stale menu. It now walks the recovery path a participant actually walks (take the
  stale item, which resyncs, then Start).

### Measurements after this round

| | |
|---|---|
| Suite | **624 passed**, 0 failed, 4 pre-existing warnings |
| Phase 0/1 deterministic subset (D10) | **440 passed** |
| Mutants | **54/54 caught**, every file restored to its pre-mutation SHA-256 |
| `__pycache__` | 0 |

All six §20 protected hashes unchanged, the five gate constants unchanged, both accepted gate
artifacts and the real `agent.log` (4,061 B, 2026-09-15) unchanged. No commits.

## R1 correction round 4 — 2026-10-09, answering review H's round-3 re-check

Review H's round-3 section (in its report) resolved the F-1 residual and the Ruling A thread guard,
found **no new defect in `_start`/`_resume`**, and ran its own 24-mutant battery (23 caught). Its
evidence for F-1:
- h8-A: the original interleaving — Resume clicked *inside* `end_local_session`, before the UPDATE —
  is now refused; it ends with the collector stopped and the row 'ended'.
- h8-C: **25 iterations of a natural Ruling A failure** (re-registration plus retry both failing)
  with a second thread calling Resume and Start every 1 ms: **0 cases of a running collector on an
  ended row, 0 stuck flags, no deadlock**, shutdown completing in ~0.3 s.
- `quiesce()` inside the shutdown thread: HOLDS. It joins the workers under `_hook_lock`, but the
  epoch thread has already returned from `_handle_hook_failure` and does not want that lock again.

It left three things, all now addressed.

### N-1 (DEFECT, narrow) — FIXED: the shutting-down flag could be left raised forever
`_handle_hook_failure` raised the flag **before** `Thread.start()`, and the `finally` that lowers it
lives inside that thread. If the thread could not be created, the flag stayed raised: the collector
kept running with the failed keyboard hook, Resume answered "already finishing", Start answered
"still finishing the previous session", and **no box told the participant anything** — GuardianX
could not be used again without restarting the process. Review H reproduced it.

Fix: the thread start is wrapped. On failure the session is shut down inline by
`_shut_down_inline()`, which runs on the epoch thread and therefore **must not join** — Ruling A
exists precisely because `stop()` joins that thread. It stops the hooks directly (safe from any
thread, and documented safe when never started), sets `_stop_event` so both worker loops end on
their own, sets `_running = False`, ends the row through `_run_guarded`, lowers the flag in a
`finally`, and shows the same hook-error box. Only reachable when the process cannot create a
thread at all, which is also why the shutdown has to finish on the spot rather than be deferred.
Test: `test_a_hook_failure_whose_shutdown_thread_cannot_start_still_ends_the_session`, which also
asserts GuardianX is usable again afterwards. Mutants M55, M58, M59.

### An inaccurate comment of mine (OBSERVATION) — FIXED, and made true
My comment claimed `_handle_hook_failure`'s only caller already holds `_hook_lock`. Review H found
it does not — the `if not retry_ok:` branch sits after that `with` block closes — and I confirmed it
by reading the source. The flag assignment now takes `_hook_lock` itself, so the atomicity claim is
true of the code rather than of a chain of reasoning about the caller. A load-bearing comment that
was wrong once is worth removing the reasoning burden from entirely.

### N-2 (OBSERVATION) — FIXED: `_start`'s refusal explanation was unpinned
Review H's mutant N10 — replacing `_start`'s `SessionEndingError` handler so the exception falls
through to the generic failure branch — **survived its whole suite (228/228)**, because the refusal
and the rollback were tested but not what the participant is actually told. Being refused with
"GuardianX hit a problem" instead of "it is still finishing the previous session, try again in a
moment" is the difference between a participant waiting a second and giving up. Pinned by
`test_start_explains_itself_when_the_previous_session_is_still_finishing`; mutant M54 is that same
mutation, rebuilt from the real source, and it is now caught.

### One mutant classified as EQUIVALENT, not a test gap — and said plainly
M57 removed `with self._hook_lock:` from the flag assignment and **survived**. Reviewed rather than
engineered around, because review H had already established independently that the assignment is
safe without the lock: the flag is raised before the shutdown thread starts, and `start()` can only
reach the flag check after `if self._running: return`, which requires the collector to have already
stopped — something only the shutdown or a participant Pause does. The one remaining interleaving (a
Pause racing the failure, then an immediate Resume in the gap before the store lands) ends with the
shutdown's `quiesce()` stopping that collector and the row ended: a consistent end state either way.
The lock is **kept** for the reason above, and the mutant is removed from the battery with this
reasoning recorded beside it. The battery figure below therefore counts non-equivalent mutants only,
and this is the one exclusion.

### Two of my own mutants were mis-aimed, not my tests
M50 and M52 began passing after `_shut_down_inline` was added, because the new function contains
text identical to the thread body and the harness replaces the **first** match — so both were
silently mutating the inline fallback while being checked against the thread-path tests. Rebuilt
with anchors taken from each owning function and asserted unique in the file, and split into
M50/M52 (thread) and M58/M59 (inline). This is the second time this round that a passing mutant
turned out to be aimed at the wrong code; the anchors are now generated from the source rather than
hand-written.

### Measurements after this round

| | |
|---|---|
| Suite | **626 passed**, 0 failed, 4 pre-existing warnings |
| Phase 0/1 deterministic subset (D10) | **440 passed** |
| Mutants | **59/59 caught** (plus one excluded as equivalent, named above), every file restored to its pre-mutation SHA-256 |
| `__pycache__` | 0 |

Final R1 hashes: `collector.py 1534925f95377c`, `session_controller.py aa8c95431a6ae9`,
`consent_gate.py 65c8b33577f0db`, `platform/install_id.py 50939742c3e745`, `main.py 1fbf0024ad780a`,
`ui/tray.py 7aad731ed2675f`, `ui/onboarding/review.py 0f514b8586d56f`,
`ui/onboarding/reconsent.py 47f577d656b745`, `buffer/sqlite_store.py e4f764d48a971c`,
`installer/installer.iss db610124153172`.

All six §20 protected hashes unchanged (`phase0_sensor_validation.py 47aed08d3f72`,
`phase1_profile.py 12c8a6a2954e`, `hooks/keyboard.py f32f27fe73a8`,
`shared/feature_spec.yaml ea3af68f190e`, `REVIEW_LOG.md d91b603bcb1d`, `PHASE_LOG.md 6858e80b02f7`);
the five gate constants unchanged; both accepted gate artifacts (`be98ae28…`, `77d3aa82…`) and the
real `agent.log` (4,061 B, 2026-09-15) unchanged. No commits.

`collector.py` has now had four changes rather than the two D10 named: `start()` atomicity and
`quiesce()` (D10), the F-1 shutting-down guard, and the N-1 inline fallback plus the isolated
shutdown steps. The last two are under the standing instruction to fix defects the independent
verifier finds that are required to close G-2. Each is recorded above with the defect that forced
it, and the Phase 0/1 deterministic subset was re-run after every one.

### Verifier verdicts at the end of the loop (review H)
- **G-2: VERIFIED SOLVED on host**, with N-1 open at the time of that verdict — now fixed and
  pinned. Real pystray, real pynput hooks and the nested modal message box still need a human run.
- **NEW-A5: VERIFIED SOLVED on host.** The compiled Inno marker write, `[UninstallDelete]`, and the
  end-to-end uninstall → reinstall → re-consent flow need a VM or human run (checklist V11–V15).
- F-A / NEW-B5 remains OPEN and escalated to the user; it is not a Phase 2 collection defect.

---

# NEW-B5 — wall-clock epoch stamps (2026-10-09, approved with corrections A1–A6)

Approved design: `.claude/phase2/NEW_B5_PROPOSAL.md`, with the user's corrections A1–A6 overriding it
where they conflict. Status: **IMPLEMENTED · TESTED (test-first) · MUTATION-CHECKED · independent
verification IN PROGRESS.**

## Measurements

| | Before | After |
|---|---|---|
| Suite (Appendix C, no-hook, fake HOME) | 626 passed | **649 passed**, 0 failed, 4 pre-existing warnings |
| Phase 0/1 deterministic subset (D10, after every `collector.py` change) | 440 passed | **440 passed** |
| Mutants | 59/59 | **68/68 caught** (9 new), every file restored to its pre-mutation SHA-256 |
| `__pycache__` | 0 | 0 |

**Test-first evidence.** `agent/tests/test_wall_clock_epochs.py` (23 tests) was written from the
requirement and run against unmodified code first: **22 failed, 1 passed**. The one that passed is
`test_nothing_deletes_epoch_rows_so_insertion_order_is_stable`, a static scan that is correctly
green because nothing deletes epoch rows today. After the implementation: 23 passed.

## Final design decisions, where they differ from the proposal

### A1 — intervals untouched, wall clock added
`perf_counter` remains the clock for every interval: event stamps (`hooks/event_queue.py`), samples,
epoch boundaries, key dwell, `active_time_s`, `mouse_idle_s`, re-registration gaps. The new columns
hold **UTC Unix epoch milliseconds** as REAL, never a local-time string. `features/epoch.py`
(`9aa73b86d85e…`) and `shared/feature_spec.yaml` (`ea3af68f190e…`) are byte-identical.

### A2 — boundaries are OBSERVED, and the one synthetic boundary is represented as such
The proposal would have derived the first epoch's wall start as `end − duration`. The user's
correction is right: that conceals a clock adjustment occurring **inside** the first epoch. So
`start()` now samples both clocks together, with nothing between the two reads, establishing the
initial boundary; each flush samples both at the flush instant and carries the wall value forward
exactly as the monotonic one already was. Every boundary in the shipped lifecycle is therefore a
directly observed pair.

The one exception is honest rather than hidden: `_flush_epoch_locked`'s
`_next_epoch_start_ms is None` fallback derives its monotonic start from the nominal epoch length,
so there is no observed instant to pair with it. That row stores `epoch_start_wall_ms = NULL` —
never `end − duration`, which would present an inferred time as a measured one. It is unreachable
from the shipped lifecycle (`start()` always establishes a boundary first) and is pinned by
`test_an_epoch_with_no_observed_start_boundary_records_null_rather_than_guessing`.

`test_the_first_epochs_wall_start_is_observed_at_start_not_derived_from_its_end` shifts the wall
clock forward by an hour *after* `start()` and *before* the flush: a derived start would absorb the
shift silently, an observed one cannot, and the test asserts the hour is visible as a
monotonic/wall disagreement.

**Documented limitation (A2, required):** comparing the two sampled durations detects a step
**between** sampled boundaries. It cannot guarantee detection of every adjustment — a step and an
equal counter-step inside one epoch cancels out, and a step is indistinguishable from a device
clock that was simply wrong for the whole session. It also cannot detect a uniformly wrong device
clock at all; that is what §02's `client_clock_offset_ms` and §08's `MAX_CLOCK_SKEW_MS` are for, at
upload, and `client_clock_offset_ms` remains undefined (below).

### A3 — migration
`_ensure_wall_clock_columns()` runs from `__init__` after the schema script. Four separate
`ALTER TABLE … ADD COLUMN … REAL` statements (two tables × two columns), each tolerating **only**
`duplicate column name` and re-raising everything else — the G-1 rule, so a locked or read-only
buffer surfaces as itself and never resurfaces later as "no such column". Attempting each
separately is what makes a **half-applied** migration converge on the next open instead of skipping
the column that is missing; pinned by
`test_an_interrupted_migration_leaves_the_buffer_usable`.

`rejected_epochs` got the same pair: the quarantine path could pass the values without changing
record semantics, so there was no reason to leave quarantine evidence unplaceable in time. The
values are passed as explicit arguments, not read off `EpochRow`, which is what keeps
`features/epoch.py` out of scope.

Existing rows keep `NULL`. Nothing is back-filled, interpolated or defaulted.

### A4 — event time separated from queue order
`select_unsent` now orders by **`rowid`**, not by any clock. Both clocks are unfit for the job:
`epoch_start_ms` is monotonic and boot-relative, so after a reboot a new boot's rows sort ahead of
an earlier boot's unsent rows; and the wall columns would let a **backward** clock change move newer
rows behind older ones. `rowid` is the one genuinely persistent insertion sequence available, it
survives reboots and clock changes, and it is strictly increasing here because nothing deletes
epoch rows — which is now pinned by an AST scan
(`test_nothing_deletes_epoch_rows_so_insertion_order_is_stable`) in the same spirit as
`test_no_platform_shell_out.py`.

`idx_epochs_unsent(sent, epoch_start_ms)` is deliberately **left alone**: its first column still
serves the selective `sent = 0` filter, and only the ordering moved. There is therefore no index
being redirected to the new columns and no DDL index migration to get wrong — which is the hazard
the user's instruction warned about.

**The legacy eligibility rule**, documented in code at `select_upload_candidates()`: a row may be
uploaded only when `sent = 0 AND dropped_reason IS NULL AND epoch_start_wall_ms IS NOT NULL AND
epoch_end_wall_ms IS NOT NULL`. §02 types both server columns `NOT NULL`, so a row with no captured
time has no honest value to send. Such rows are **excluded from candidates** — which is also what
stops them starving the queue, since ordering is oldest-first and a permanently un-sendable row at
the head would otherwise be retried forever — but they are **not deleted, not marked dropped and
not back-filled**. They remain visible via `select_unsent()` and are counted by
`count_unplaceable_epochs()`, so the size of the problem is a measured number when the retention
decision is made. No server behaviour is invented: the Phase 3 upload path does not exist, and what
finally happens to these rows stays an open product decision.

### A5 — specification boundaries
- `features/epoch.py`, `shared/feature_spec.yaml`, both gate tools and all five gate constants:
  **unchanged**, hashes verified.
- `build_spec.html` §02 gained exactly two dated notes: one defining the local wall columns and
  their nullability, one recording that **`client_clock_offset_ms` remains UNDEFINED** — declared in
  the schema, described nowhere, read by nothing — and is an outstanding **Phase 3** specification
  item, deliberately not invented. Verified afterwards that the `raw_epochs` column list is
  unchanged, `client_clock_offset_ms` is still declared, and the file is still CRLF throughout.
- `sensor_integrity_flag` is **not** touched or overloaded. The clock disagreement is measurable
  from the stored pairs instead, so §07's three sensor reconciliations keep their single meaning in
  the table a model trains on once.
- The stale comments were corrected, as instructed, with the exact diff reviewed: the claim that
  `perf_counter` "restarts per process" is wrong on this platform
  (`QueryPerformanceCounter`; 15100.7 s in two processes vs 15101.2 s uptime → **boot** relative).
  Both the `sqlite_store.py` dated note and the `session_controller.py` comment now state the
  measured behaviour and keep the unchanged conclusion for `local_sessions`.

## One existing test replaced, with a stricter version

`test_sqlite_store.py::test_unsent_rows_come_back_oldest_first` pinned the old
`ORDER BY epoch_start_ms` by inserting rows **out of** monotonic order (3000, 1000, 2000) and
asserting they came back sorted. Two problems: the collector never writes epochs out of order
within a session, so the scenario was unreachable; and sorting by that column is **not**
chronological in the one case that matters for an offline buffer, because a reboot resets it.

The requirement ("§07's flush preserves chronological order") is unchanged; the mechanism that
delivers it changed. The replacement keeps the ordinary case and adds the reboot case the old
assertion would have got wrong, so it is strictly stronger. Proved by mutation: reverting
`ORDER BY rowid` to `ORDER BY epoch_start_ms` fails **both** the replacement and the new
`test_the_unsent_queue_is_ordered_by_insertion_not_by_either_clock`, and the file was restored
byte-identically (`93cd1baa10f88823` before and after). Logged in the QA test-change ledger.

## Nine new mutants, all caught

B1 wall end not sampled at the flush · B2 unobserved start inferred instead of NULL · B3 carried
wall boundary never advanced · B4 `start()` does not reset it, so a pause is absorbed · B5 the pair
never reaches `insert_epoch` · B6 queue ordered by the monotonic clock again · B7 unplaceable rows
become upload candidates · B8 the migration swallows a locked/read-only buffer · B9 the migration
never runs. Each anchor was generated from the real source and asserted unique in the file, after
two earlier rounds in this project where a mutant silently targeted the wrong code.

## Hashes

Changed: `collector.py 67e7887e2b948c` (was `1534925f95377c`),
`buffer/sqlite_store.py 93cd1baa10f888` (was `e4f764d48a971c`),
`session_controller.py 9834b0ef11a873` (was `aa8c95431a6ae9`, comment only),
`build_spec.html a7f025694dc72a`.

Unchanged and verified: `agent/src/features/epoch.py 9aa73b86d85e`,
`shared/feature_spec.yaml ea3af68f190e`, `agent/tools/phase0_sensor_validation.py 47aed08d3f72`,
`agent/tools/phase1_profile.py 12c8a6a2954e`, `agent/src/hooks/keyboard.py f32f27fe73a8`,
`REVIEW_LOG.md d91b603bcb1d`, `PHASE_LOG.md 6858e80b02f7`. Gate constants CPU 2.0 / RAM 50.0 /
`GATE_MIN_MINUTES` 10.0 / `GATE_TOLERANCE_PCT` 5.0 / `BURST_ADVISORY_S` 15.0 unchanged. Both
accepted gate artifacts (`be98ae28…`, `77d3aa82…`) and the real `agent.log` (4,061 B, 2026-09-15)
unchanged. No commits. `dist/` not rebuilt.

## Remaining limitations, stated plainly

1. **Clock-step detection is not complete.** See A2 above. Measurable between boundaries; not
   guaranteed for every adjustment; blind to a uniformly wrong device clock.
2. **Not measured:** whether `QueryPerformanceCounter` advances across S3/S4 sleep on the target
   hardware. The per-epoch design is insensitive to the answer, which is the main reason it was
   chosen over a session-start anchor — but the answer is still unknown.
3. **`client_clock_offset_ms` is still undefined** and is an outstanding Phase 3 specification item.
4. **The retention ruling for unplaceable legacy rows is still open.** They are preserved and
   excluded from upload; whether they are eventually dropped with a reason is the user's call.
5. **`rowid` ordering depends on no epoch row ever being deleted.** Pinned by a static scan, but a
   scan can be evaded by a dynamically built statement; the test documents that limit.
6. **No VM or live-gate evidence.** Nothing here was run in the VM, no installer was run, and the
   D7 10-minute live overhead profile has not been re-run on this build.

### Addendum 2026-10-09 (answering independent review I of NEW-B5)

Review I verdict: **NEW-B5 VERIFIED SOLVED (host)**, no MATERIAL defect, and explicitly satisfied
that no interval measurement changed -- established by stripping every wall-clock statement from the
current collector to derive a "legacy" version, then driving both through identical scripted events
under a deterministic fake clock over 40 seeds: all 327 epoch rows, 73 quarantined rows,
re-registration gaps and thread errors identical in every non-wall column. It also re-derived 649
passed, 440 subset, 68/68 mutants, 0 `__pycache__`, and confirmed all 95 files byte-identical after
its own battery. The verdict was conditional on closing F1.

**F1 (three unpinned guarantees) -- CLOSED.** Its mutants survived the whole 649-test suite:
the collector could drop the wall pair on the quarantine path; `count_unplaceable_epochs()` could
ignore half-stamped rows; and the migration could skip `rejected_epochs`, which for any existing
buffer would lose the first out-of-bounds epoch instead of quarantining it. Three tests added, and
three mutants (B10-B12) now catch each. Suite 649 -> **653 passed**, mutants 68 -> **71/71 caught**.

**F2 (the rowid rationale was WRONG) -- CORRECTED.** My comment said the sequence holds "because
nothing deletes epoch rows". Verified empirically that this is wrong: delete the max-rowid row and
insert, and ordering is preserved (A,B,C -> delete C -> insert D gives 1,2,3), because a reused
rowid is still greater than every survivor. The real hazards are reassignment --
`INSERT OR REPLACE` moves the replaced row to the END (measured: A,B,C -> replace A -> B,C,A), and
an explicit rowid can place a new row at the FRONT. The comment now names those, the guard test was
rewritten as `test_nothing_reassigns_epoch_rowids` (normalising case and whitespace, accepting
either spelling of the replace statement, and scanning `agent/tools` as well as `agent/src` --
review I showed the old scan missed 12 of 17 phrasings and never looked at tools), and
`test_replacing_a_row_would_reorder_the_queue` demonstrates the hazard so the guard is not merely
assertion-shaped.

**F7 (stale documents) -- CORRECTED.** `NEW_B5_PROPOSAL.md` now says SUPERSEDED BY THE
IMPLEMENTATION and names the places corrections A1-A6 overrode it; `OPEN_ITEMS.md` records the
comment corrections as APPLIED; and `R1_G2_A5_INVESTIGATION.md` received a dated correction note
rather than a rewrite, since it is the record of what was known at the time.

**F8 -- ACCEPTED and improved.** `client_clock_offset_ms` is indeed discussed outside
`build_spec.html`: `telemetry_pipeline_spec.html` §04 shows an example payload carrying
`"client_clock_offset_ms": 120`. The build_spec note now cross-references it, while recording that
it is an example value and not a formula, and that the document is history.

**F3, F4, F5, F6 -- recorded, not changed.** `select_unsent()` deliberately remains the raw view and
still returns unplaceable rows (only `select_upload_candidates()` filters, and nothing calls either
in production yet); upload eligibility means "captured", not "plausible", and value sanity belongs
with Phase 3 validation; the wall keyword arguments default to `None`, so a future caller that
omits them writes an unplaceable row with no signal; and "nothing between the two reads" is a
comment rather than an enforced property, since the gap is sub-microsecond and a test cannot
meaningfully pin it. Each is in `reviews/I_newb5_adversarial.md`.

**One caveat review I raised about its own method, worth preserving:** it chose a 17-file Phase 0/1
subset because that totals 440, and noted no record defines the canonical subset. That is true --
the subset I have been running is my own selection. Defining it belongs with the Phase 2 closure
work, not here.

Final: suite **653 passed**, Phase 0/1 subset **440 passed**, **71/71 mutants caught**, 0
`__pycache__`, no commits. `buffer/sqlite_store.py 8f906fe16c7e4c`, `build_spec.html 85e80d60cc43b8`;
`collector.py 67e7887e2b948c` and `session_controller.py 9834b0ef11a873` unchanged by this round.
All §20 hashes, the five gate constants, both accepted gate artifacts and `agent.log` unchanged.
