# STATE — GuardianX Phase 2 recovery (read this first every session)

Last updated: 2026-10-08, R1 package (G-2 + NEW-A5) APPROVED and IN PROGRESS.

## Where we are
- Phase: 2 — IN PROGRESS, NOT CLOSED. Phases 0 and 1 CLOSED (unchanged).
- Master directive: `Urgentfixes.md`. Plan of record: `.claude/phase2/PLAN.md` (v3, APPROVED).
- **CURRENT (2026-10-09, newest): R1 = G-2 + NEW-A5 IMPLEMENTED; independent verifier loop
  CONVERGED through four correction rounds.** Suite **626 passed**, Phase 0/1 deterministic
  subset **440 passed**, **59/59 mutants caught** (one excluded as equivalent, named in the fix
  log), 0 `__pycache__`, no commits. Record: the last five sections of `FIX_VERIFICATION_LOG.md`;
  independent review: `reviews/H_r1_adversarial.md`.
  Verifier's final verdicts: **G-2 VERIFIED SOLVED (host)** — real pystray, real pynput hooks and
  the nested modal box still need a human run; **NEW-A5 VERIFIED SOLVED (host)** — the compiled
  Inno marker write, `[UninstallDelete]` and the end-to-end uninstall → reinstall → re-consent
  flow need a VM/human run (checklist V11–V15). The loop found and fixed one MATERIAL defect
  (F-1, a race between Resume and the collector's own Ruling A shutdown) plus N-1, F-2, F-3, F-5
  and part of F-6; four further defects were found by executing failure paths rather than reading
  them. **NEW-B5 (epoch timestamps have no wall-clock anchor) is OPEN and needs the user's
  ruling** — it is a precondition for collecting real participant data, not a Phase 3 nicety.
  **UPDATE 2026-10-09: NEW-B5 APPROVED (with corrections A1-A6) and IMPLEMENTED.** Suite
  **649 passed**, Phase 0/1 subset **440 passed**, **68/68 mutants caught**, 0 `__pycache__`, no
  commits. `features/epoch.py` and `shared/feature_spec.yaml` untouched by design; all five gate
  constants and both accepted gate artifacts unchanged. Independent verification requested
  (`reviews/I_newb5_adversarial.md`). A parallel read-only workstream produced
  `VM_READINESS_AUDIT.md`.
  **NEXT REQUIRED ACTION: the human VM run, and the user's remaining NEW-B5 rulings (retention of
  unplaceable legacy rows; `client_clock_offset_ms` is a Phase 3 spec item).** A release candidate
  must be built AFTER NEW-B5 landed, so any hash recorded before 2026-10-09 is obsolete.
  NEW-B5 design proposal: `.claude/phase2/NEW_B5_PROPOSAL.md` (2026-10-09) — investigated, NOT
  approved, NOT implemented. VM procedure: `.claude/phase2/VM_ACCEPTANCE_V11_V15.md` (2026-10-09)
  — V11–V15 with preconditions, actions, expected results, evidence and pass/fail, plus the build
  that must be made first because `dist/` is pre-R1 and stale. Recommendation recorded there: run
  the VM on the current G-2 + NEW-A5 build rather than waiting for NEW-B5, since NEW-B5 touches
  neither the installer nor the consent path. Phase 2
  is NOT complete. D5 remains DEFERRED and is NOT started; no UX redesign; no commits.
- (Earlier, 2026-10-08) R1 design APPROVED by the user with the exact phrase, decisions D8–D13
  ruled (register below). Investigation and approved design:
  `.claude/phase2/R1_G2_A5_INVESTIGATION.md`. That document carries the runtime proof of G-2
  (previously UNPROVEN at runtime) and of NEW-A5, plus four new findings NEW-B1…NEW-B4.
  Incoming-session handoff of record: `GuardianX_Master_Session_Handoff.md` (verified against the
  repository on 2026-10-08 — all §20 constants/hashes and both accepted gate artifacts unchanged,
  suite 528 passed). **The "Reference hashes" table further down this file is STALE** (it predates
  the Phase B fix loop); use the handoff's §12/§27 values and NEW-B1.
- **CURRENT (2026-10-08, loop CONVERGED): FORENSIC → FIX → INDEPENDENT VERIFICATION LOOP done
  through Phase G; the final adversarial pass found NO material defect open.** Full record:
  FIX_VERIFICATION_LOG.md (final verdict table + 10-item human VM checklist). Reviews A, C, D, E,
  F, G in `.claude/phase2/reviews/`.
  Final verdicts: F1 (OI-21/OI-03) VERIFIED SOLVED (host); F2 (OI-02/NEW-A1/OI-13) VERIFIED SOLVED
  (host); F3 (NEW-A2) UNPROVEN — host-complete, BLOCKED on VM; F4 (OI-19/OI-20) UNPROVEN —
  BLOCKED on VM; F5 (OI-01 interim) PARTIALLY SOLVED — full fix BLOCKED on D5.
  Suite **528 passed, 0 xfailed**; 0 `__pycache__`; protected hashes + 5 constants unchanged; real
  ~/.guardianx unchanged. Build: GuardianX.exe 04B03DFA7EC07C1B…FD99, installer 7C8840A3E81BCBD5…4F98
  (dist\). Open, not material: G-1 (test gap), G-2 (tray menu actions fail silently — recommended
  next fix). Needs user: D5 ADR approval; NEW-A5 ruling (data dir survives uninstall); human VM
  run (checklist); redaction decision for screenshot 141207 (real-looking email).
  NEXT REQUIRED ACTION: user decision on (a) running the VM checklist and/or (b) fixing G-2 and
  (c) proceeding to Step 5 (ADR/D5). Do not mark Phase 2 complete.
- (Superseded) **UPDATE 2026-10-08 15:20 — FORENSIC → FIX → INDEPENDENT VERIFICATION LOOP (user-approved).**
  Phase A done (reviews/A_forensic_register.md). Phase B done by MAIN agent: F1 OI-21/OI-03,
  F2 OI-02/NEW-A1/OI-13, F3 NEW-A2, F4 OI-19/OI-20, F5 OI-01 INTERIM (D5 still deferred →
  real OI-01 fix BLOCKED). Suite 510 passed / 0 xfailed; protected hashes + constants
  unchanged; new build exe C078C36D…, installer 7B608D1C…. Phase C (same subagent auditing
  the fixes) RUNNING → reviews/C_fix_verification.md. Record: FIX_VERIFICATION_LOG.md.
  Nothing VERIFIED yet. Source files changed in Phase B: main.py, platform/single_instance.py
  (new), platform/device_id.py, platform/autostart.py, ui/tray.py, ui/onboarding/ready.py,
  installer/installer.iss; tests: conftest.py + 6 test files (see log).
- (Earlier) **UPDATE 2026-10-08 (newest): Step 4b CLEAN RERUN — human portion performed BY THE USER and
  reported; evidence (`D:\step4b\evidence` + 4 host screenshots) FULLY INSPECTED; preserved at
  `.claude/phase2/evidence/step4b_vm/`. Verdict: the clean rerun did NOT pass the user
  journey — "Finish & Open GuardianX" opens nothing. ROOT CAUSE PROVEN (OI-01): no open
  action exists; agent continues tray-only; icon not in visible tray. New OI-21 (startup stall
  + cmd.exe child via platform.system() WMI fallback) and OI-22 (near-duplicate questions).
  Earlier "no console path in source" claim corrected. No code changed. NEXT: the single
  fresh read-only FORENSIC ENGINEER challenge on Step 4 + 4b evidence (Step 4's remaining
  item), then Step 5 (ADR). No further human rerun needed for OI-01's root cause.
  PRIVACY: screenshot 141207 contains what appears to be a real personal email — user to
  decide on redaction of the preserved copy.**
  Human steps H1–H9 of the clean rerun: reported complete by the user (2026-10-08).
- (Superseded) **UPDATE 2026-10-08 (latest): Step 4 CLEAN RERUN chosen by user. Kit v2 staged in
  `VM_FILES\step4b\` (manifest `.claude/phase2/evidence/step4b_kit_manifest.txt`): prepare
  STOPs unless the VM is clean of every GuardianX trace; self-test matches whoami by PID;
  UTF-8 output; collector hashes every running GuardianX exe, finds the overflow panel by
  visible-window diff, and calibrates the tray probe by listing all named elements.
  HUMAN-OPERATION BOUNDARY (user rule): Claude never performs or simulates install,
  onboarding, Finish, desktop/Start Menu launches, overflow, screenshots; never marks a human
  step done until the user confirms it; no programmatic launch substitutes. Sequence and
  per-step confirmations are tracked in the table below.**

  | # | Human step | Status |
  |---|---|---|
  | H1 | restore clean snapshot | WAITING for user |
  | H2 | run `.\step4b_1_prepare.ps1` (must PASS clean-baseline + self-test) | not started |
  | H3 | install manually (default folder, desktop shortcut ticked, "Launch GuardianX" ticked) | not started |
  | H4 | complete 10 onboarding screens (fictional data) | not started |
  | H5 | click Finish; wait 60 s; screenshot; report | not started |
  | H6 | desktop shortcut once; wait 60 s; screenshot; report | not started |
  | H7 | Start Menu once; wait 60 s; screenshot; report | not started |
  | H8 | user reports observations | not started |
  | H9 | run `.\step4b_2_collect.ps1`; open overflow at its pause; screenshot; copy shots; Enter | not started |
- **UPDATE 2026-10-08 (later): Step 4 VM evidence received (`D:\evidence`) and FULLY
  INSPECTED** (evidence-inspection session; user said do not start the challenge/fixes).
  Preserved: `.claude/phase2/evidence/step4_vm/` (byte-identical, manifest 69B46124…).
  Result + qualifiers: FORENSIC_REPORT "F4 RESULT". OI status: OI-01 PARTIALLY PROVEN,
  OI-02 PARTIALLY PROVEN, OI-03 INSUFFICIENT EVIDENCE. New: OI-19 (empty Run value),
  OI-20 (uninstall with agents running). The FORENSIC ENGINEER challenge has NOT been run.
  Awaiting user decision: (a) clean targeted VM re-run first, or (b) run the challenge on the
  current evidence. VM still has 19 GuardianX agents running — revert before any re-run.
- (Superseded) Current stage: Step 4 IN PROGRESS — kit staged, WAITING for the user's VM run.
  The VM (VMware "GuardianX-Win11-Clean") is encrypted: `vmrun` returns "A password is
  required for this operation", so snapshot revert and the GUI click path are performed
  by the user. Kit: `VM_FILES\step4\` (shared into the guest read/write as
  `\\vmware-host\Shared Folders\VM_FILES`); manifest
  `.claude/phase2/evidence/step4_kit_manifest.txt`.
- Next required action: when the user reports evidence in `VM_FILES\step4\evidence\`:
  verify it against `99_MANIFEST_SHA256.txt`, copy it into
  `.claude/phase2/evidence/step4_vm/`, analyse (A observed / B proven / C uncertain /
  D OI status), THEN launch ONE fresh read-only FORENSIC ENGINEER for the challenge, then
  update STATE/OPEN_ITEMS/FORENSIC_REPORT and STOP. No L1/L2/L3, no D5, no UI work.
- Active problem: OI-01 mechanism reproduced on host, not yet marked proven (VM + tray
  visibility outstanding); OI-02 duplicate agents proven on host + duplicate collection
  proven at unit level; OI-03 unexplained; new OI-18 memory-headroom observation.

## Decision register (user's words, 2026-10-08)
| # | Decision | Status |
|---|---|---|
| D1 | One Full Name field; payload `full_name`; no Western first/last assumption; PLAN §7 rules | APPROVED |
| D2 | Review: each recovery question + "Answer set ✓" + Edit; never answers on Review; answers visible only while entered | APPROVED |
| D3 | Keep 10-char minimum; require ≥1 number and ≥1 symbol | APPROVED |
| D4 | Replace scroll_px_s / mouse_idle_s etc. with plain language; strengthen the test, not weaken | APPROVED |
| D5 | Architecture: "Do NOT choose yet." ADR measurements + F6 fresh review first, then bring ADR to user | DEFERRED |
| D6 | Startup Preference → screen 8 after Review; flow stays 10 screens | APPROVED |
| D7 | Final 10-min profile measures the process that ships; CPU 2.0 %, RAM 50 MB, 10 min min, all other gate rules unchanged | APPROVED |
| P1 | Safeguarded F2 host reproduction exactly as specified (non-negotiable safety list in PLAN §3) | APPROVED |
| §12 | Architecture-materiality wording | APPROVED as part of plan v3 |
| D8 | **NEW-A5 uninstall policy = Option 2a.** Consent validity is bound to the installation. `~/.guardianx` and its participant data / unsent epochs are PRESERVED by uninstall. A fresh installation must not inherit consent from the previous installation. | APPROVED 2026-10-08 |
| D9 | **Re-consent is required when** the consent fact is missing, OR the consent version changes, OR the installation ID changes. **The collection gate must fail closed if consent validity cannot be established.** | APPROVED 2026-10-08 |
| D10 | **`collector.py` may be changed**, narrowly: make `CollectorSession.start()` atomic, and make stop/quiesce able to clean up partially-started hooks/resources. Granted because investigation Finding 3 is a real material runtime correctness and privacy/integrity defect (a live OS keyboard hook while every surface reports "not collecting"). No Phase 1 behaviour may be weakened. Requires the Phase 0/1 regression subset, targeted tests, adversarial + mutation testing, and restoration/hash checks. | APPROVED 2026-10-08 |
| D11 | **Withdrawal UI: R3 planning only.** Do NOT implement it in the G-2 + NEW-A5 package. Reserve and document the withdrawal state; carry it into the later UX/product phase unless this package's requirements prove it necessary. | APPROVED 2026-10-08 (deferred to R3) |
| D12 | **Persisted local session timestamps are wall-clock**, consistent with their intended meaning as actual session timestamps (§02 `sessions.started_at`, §05 `started_at`/`ended_at`). Affected tests and documentation updated without weakening any invariant. | APPROVED 2026-10-08 |
| D13 | **G-1 is folded into R1 hardening** (it is on the SQLite migration / error-handling path being touched). Stays NON-GATING; no scope expansion beyond the concrete test gap. | APPROVED 2026-10-08 |

## Completed
- **Step 1** — `.claude/phase2/` created: PLAN.md, STATE.md, OPEN_ITEMS.md, FORENSIC_REPORT.md,
  UX_SPEC.md (skeleton, Gate 1 not started), SECURITY_REPORT.md, QA_REPORT.md.
- **Step 2** — F1 lifecycle diagnostics in `agent/src/main.py` + 5 tests
  (`agent/tests/test_lifecycle_diagnostics.py`); 4/4 mutations caught; full suite 485 passed;
  frozen bundle + installer rebuilt.

- **Step 3** — F2 safeguarded host reproduction (Phases A–D) all CLEAN: real
  `~/.guardianx` + Run value byte-identical across 7 snapshots each. 3 launches → 3
  resident agents, 0 visible windows. F3 strict-xfail test proves two agents on one buffer
  both collect. Evidence: `.claude/phase2/evidence/step3_f2/` (32 files, hashes verified).
  Details + PROVEN/UNCERTAIN split: FORENSIC_REPORT.md "Step 3 conclusions".

## Latest test status
- Full suite (Appendix C, no-hook, fake home): **485 passed, 1 xfailed** (strict, OI-02),
  4 warnings, 52.22 s, `{'keyboard': 44, 'mouse': 27}`, 0 `__pycache__`.
  (Baseline before Step 2: 480 passed.)

## Latest review status
- No specialist agent used yet. No REVIEW_LOG.md entry for Phase 2 (d91b603bcb1d unchanged).

## Build artifacts (Step 2 — diagnostic build, NOT a release candidate)
- `dist\GuardianX\GuardianX.exe` SHA-256 `2E834CA9E32F051E8A4F2BA9740E1E171AA2DBC3E80C7D11727F1BA09B66C5BE`,
  3,509,083 bytes, 1,006 files, built 2026-10-08 01:01:41 from main.py `034dbef03c1b`.
  PyInstaller 6.22.3 / Python 3.14.0, venv in old scratchpad (see below). Bundle assertions
  passed (.env/.env.example/__pycache__ absent; feature_spec.yaml hash-identical; icon present).
- `dist\GuardianX_Setup_v0.2.0.exe` SHA-256 `703B5A95D759590AD01C8CFB7AA8D3FF8773CDD111A1A9C4833490D6494D1673`,
  16,652,201 bytes, 2026-10-08 01:02:03, ISCC 6.7.3 "Successful compile", exit 0, no warnings.
- **STALE copies of the 2026-09-16 installer (`F1E1EB40…1473`) — do NOT use for F4:**
  repo-root `GuardianX_Setup_v0.2.0.exe`, `VM_FILES\GuardianX_Setup_v0.2.0.exe`,
  `C:\GuardianX_VM_Test\`. They lack F1 diagnostics. Removal is a user decision (transport
  artifacts; PLAN §10 requires removal at closure).

## Reference hashes (first 12 of SHA-256)
| File | Hash | Changed this recovery? |
|---|---|---|
| agent/src/main.py | 034dbef03c1b | YES (Step 2, F1) — was 99f0ed3a7027 |
| agent/tests/test_lifecycle_diagnostics.py | 7eafa3173625 | NEW (Step 2) |
| agent/tests/test_duplicate_collection.py | 851161c8856e | NEW (Step 3, strict xfail) |
| agent/src/collector.py | 0b9590fd0008 | no |
| agent/src/hooks/keyboard.py | f32f27fe73a8 | no |
| agent/src/buffer/sqlite_store.py | 1abd1c05976c | no |
| agent/src/ui/tray.py | 81a033bb7212 | no |
| agent/src/ui/notify.py | 451f424f41cb | no |
| agent/src/ui/onboarding/flow.py | 0956ee022151 | no |
| agent/src/ui/onboarding/review.py | 24fa9ae69e5e | no |
| agent/src/ui/onboarding/account.py | 40fdc107796e | no |
| agent/src/ui/components.py | 40bd6f77606b | no |
| agent/installer/installer.iss | 0e7ac4eadcc2 | no |
| agent/installer/guardianx.spec | 1a3e4094d907 | no |
| agent/tools/phase0_sensor_validation.py | 47aed08d3f72 | no (protected) |
| agent/tools/phase1_profile.py | 12c8a6a2954e | no (protected until D7 work) |
| REVIEW_LOG.md | d91b603bcb1d | no |
| PHASE_LOG.md | 6858e80b02f7 | no |
| shared/feature_spec.yaml | ea3af68f190e | no |
Gate constants unchanged: CPU_GATE_PCT=2.0, RAM_GATE_MB=50.0, GATE_MIN_MINUTES=10.0,
GATE_TOLERANCE_PCT=5.0, BURST_ADVISORY_S=15.0.

## Real ~/.guardianx (must never change during this recovery)
- `agent.log` 4,061 bytes, 2026-09-15 22:36.
- Full recursive snapshot (20 entries: files SHA-256/size/mtime_ns + dir mtimes):
  `.claude/phase2/evidence/step3_f2/A_real_home_snapshot.json` — JSON hash
  `4c9ad384659c74ed…`; identical after every Step 3 launch and after cleanup.
- HKCU Run\GuardianX: ABSENT (snapshot JSON hash `c90078546c4b13dd…`), unchanged.

## Step 3 side effects on the host (honest record)
- Explorer created one `HKCU\Control Panel\NotifyIconSettings\10596504920079245314` record
  for `dist\GuardianX\GuardianX.exe` (Windows' own tray bookkeeping; not GuardianX code;
  not the Run key). Left in place — removing Explorer state was not approved.
- Terminated PIDs 2112, 14100, 32036 (this build only). Their tray icons may linger as
  ghost icons until the mouse passes over the notification area — cosmetic, Windows.
- Scratch home + scripts: `<session scratchpad>\f2\` (outside the repo).

## Tooling locations (outside the repo)
- Old session scratchpad (holds tools):
  `C:\Users\SEIFAL~1\AppData\Local\Temp\claude\C--Users-seif-alaa\0e5cb1c8-02f3-4c59-9ccb-8d5af35d5c41\scratchpad`
  — `nohook_plugin.py`, `venv_pyinstaller\`, `pyi_build\`, `build_guardianx.ps1` (UTF-8 BOM),
  `vm_install_checks.ps1`, `collect_phase2_evidence.ps1`, `build_f1.log`, `iscc_f1.log`,
  `main_f1_backup.py`, `fakehome_step1\`.
- Build: `$env:PYTHONDONTWRITEBYTECODE="1"` then run build_guardianx.ps1; then ISCC
  `C:\Program Files (x86)\Inno Setup 6\ISCC.exe agent\installer\installer.iss`.

## Blockers
- Step 4 needs the user's VM session (use `dist\GuardianX_Setup_v0.2.0.exe` 703B5A95…,
  NOT the stale root/VM_FILES copies). Step 5 ends at D5 (user).
- Note for Step 5: OI-18 — measure spikes on the FROZEN build, not source.

## Standing constraints
No commits. No threshold changes. No test weakening. No deletion of accepted evidence.
Never touch real ~/.guardianx. Never package .env. No HKLM. No programmatic pinning.
Nothing VERIFIED without runtime evidence. Max 2 specialist agents, usually 1.
