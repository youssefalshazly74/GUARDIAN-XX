# Baseline assessment — start of the final pass, 2026-10-22 (mandate section 1.3)

*Facts found by inspection before any edit. Labels: `VERIFIED BY AUTOMATED TEST` · `OWNER-REPORTED MANUAL PASS` · `OPEN — MANUAL VERIFICATION REQUIRED` · `OWNER-DEFERRED` · `OPEN — BLOCKER`. No file here contains a secret, a user name or a personal path.*

## What was inspected
The mandate (`# GUARDIANX — FINAL ENGINEERING, SE.txt`; its Stage E list ends mid-word at item 7 — read as "…to the tester(s)"); `CLAUDE.md`; `N1_N6_REMEDIATION_RECORD.md`; `STATUS_20261022.md`; `BUILD_VERIFICATION_REPORT.md` (build 2); `00_OWNER_DECISIONS_20261022.md`; `DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md`; `TESTER_GUIDE.md`; `HANDOFF_REPOSITORY_INSTRUCTIONS.md`; `FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md`; `BUILD_AUTHORISATION_REQUEST_rc4.md`; `agent/tools/installed_checks.ps1`; the build 2 package manifest and `build_dev.py`; the evidence manifest `EVIDENCE_MANIFEST_20261022_B.txt`; the N6, N1, N4, N5 source and their tests; `server/`, `agent/src/sync/`, `docker-compose.yml`, `.env.example` (names only — **`.env` was not opened**). Names in the mandate that differ from the working tree: `docs/TESTER_GUIDE.md` is `.claude/security/TESTER_GUIDE.md` here (it is `docs/TESTER_GUIDE.md` only inside the handoff tree).

## State
| # | Item | Label | Evidence and notes |
|---|---|---|---|
| 1 | Build 2 (`release/0.3.0-rc.4.build2`): identity, hash, 1,003 files signed, tamper refused ×3, package check PASS, SBOM valid | VERIFIED BY AUTOMATED TEST | `BUILD_VERIFICATION_REPORT.md` (build 2); installer SHA-256 `af15b0c5…b6ff` |
| 2 | Source at the start: full no-hook suite 2,271 passed, 0 failed; 59/59 + 7/7 mutants killed | VERIFIED BY AUTOMATED TEST | `final_full_suite_build2.txt` |
| 3 | Owner's automated installed report: `PASS=12 FAIL=0 WARN=0 NA=0`, version `0.3.0-rc.4` | OWNER-REPORTED MANUAL PASS (automated output supplied by the owner) | **The report file is not in the repository or on this computer.** The counts are consistent with the script: exactly 12 rows are emitted when no disposal log exists yet and the start-up value is present (`I1`–`I5`, `S1`, `D1`–`D5`, `L1`; `L2` absent; `NA=0` ⇒ `S1` was PASS). They cannot be bound to build 2 rather than build 1: the version text is identical, and `I4` binds only if that build's own `PACKAGE_MANIFEST.txt` was used. Next step (not a blocker): the owner pastes the saved `result.txt` and the installer SHA-256 into the evidence folder |
| 4 | Nine manual checks — startup, Start/Pause/Resume/Stop, local data protection, log review, restart, support-file export, tamper on a copy, withdrawal and deletion, uninstall prompt and default — all PASS | OWNER-REPORTED MANUAL PASS | not independently witnessed; no dedicated account exists on this computer (only the everyday account and two tool sandbox accounts), so the run took place elsewhere and cannot be inspected from here |
| 5 | Keyboard behaviour in real password fields | OPEN — MANUAL VERIFICATION REQUIRED | highest-priority outstanding check; the owner has not run it |
| 6 | In-place upgrade over an older build (the `[InstallDelete]` fix) | OPEN — MANUAL VERIFICATION REQUIRED | no one has run it; optional row 14 of the smoke test |
| 7 | Phase 0 (±5 %) and Phase 8 (overhead) gates for rc.4 | OPEN — MANUAL VERIFICATION REQUIRED | measured only on Build 4; the hook path changed (N6) |
| 8 | Installer code signing; 500 ms clock tolerance; secret rotation | OWNER-DEFERRED | `00_OWNER_DECISIONS_20261022.md`; not done, not claimed |
| 9 | Participant collection / distribution; Security & GRC Lead; ethics, consent forms, ROPA | OPEN — BLOCKER for *participants only* (policy §8); **not** a blocker for the internal candidate | external, listed in `FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md` |
| 10 | Backend: `server/` is empty package files; the sync module is an offline stub; no network import anywhere in `agent/src` | VERIFIED BY INSPECTION AND TEST (`test_n14_build_hygiene.py`) | the earlier "client has no network code" statement is correct |

## Defects found by executing failure paths (before any fix)
| Id | Finding | Reproduced |
|---|---|---|
| D1 (N1) | A withdrawal interrupted after the keys were destroyed (kill, power loss, a file held open) left sealed files without a key. The next start showed "could not open saved data … contact the Tech Support Team" and exited; nothing finished the deletion the participant had asked for | yes — synthetic profile, `SealedStoreError` on relaunch |
| D2 (N4) | A hard kill during first-key creation left `data_key.v1.json.partial`; the exclusive create then raised `FileExistsError` (not a `SealedStoreError`) at every later start — an unhandled crash on a windowed program | yes — same scratch run |
Both fixed in this pass (see `FINAL_REPORT.md`). Also found and decided: SQLite temporary storage could spill readable pages to a temp file (now `temp_store = MEMORY`).

## Decision gate
Sonnet 5.5 did the routine work. The deletion and key-lifecycle changes, and the N6 approach, were put to the **advisor tool** (a stronger reviewer model that sees the whole transcript) before implementation. The tool does not state which model answers; this record does not claim an "Opus 5.5" review. It is not an independent review.
