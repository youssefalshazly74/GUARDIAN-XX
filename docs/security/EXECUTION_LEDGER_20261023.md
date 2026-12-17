# Execution ledger — MASTER EXECUTION DIRECTIVE (2026-10-23)

*Working record, updated as the work proceeds (directive section 3.2). The authoritative result is the primary artifact named at the end of this file once it exists. Status words: OPEN · IN PROGRESS · VERIFIED · BLOCKED · DEFERRED.*

## Baseline (inspected before any edit)

| Fact | Value | Source |
|---|---|---|
| Repository root | `Data Collection Final System/` (non-ASCII path), branch `master`, **no commits, no remote** | `git status`, `git remote -v` |
| Starting candidate | `0.3.0-rc.4` build 3 (installer SHA-256 `9635f2aa…8c96`), installed by the owner on a dedicated account (owner-reported); never installed or launched by the assistant | `release/0.3.0-rc.4.build3/distribution/BUILD_IDENTITY.txt` |
| Findings report | `GuardianX_Build4_Findings_Report.pdf` (project root) is **byte-identical** to `…(1).pdf` in Downloads (same SHA-256 `541d7846…1093`): one report, 16 findings N1–N16, 6 High | `sha256sum` |
| Target repository | `seifalaa111/GuardianX_GradProject`, **PRIVATE**, one branch `docs/organize-data-collection-system` (default), last push 2026-10-09 ("Add GuardianX Stage 1 data collection system, organised"), content under `Data Collection System/`, no `.env` / executables / databases in its tree | `gh repo view`, `gh api …/git/trees` |
| Why the owner reopened N8 | The signup page lost the three password conditions (10 characters + a number + a symbol) and the three recovery questions. Both were removed on 2026-10-21 under finding N8 / Policy P06 (decision O-5) and the owner had not seen the screens | `validation.py` history, `04_OWNER_DECISIONS_AND_O9_AUTOSTART.md` |
| Original code recovered | Without git history, from the 2026-10-21 edit scripts and tool results (exact text of `RecoveryQuestionsPage`, `recovery_errors`, `password_checks`, the payload field) | scratch only; restoration reverses each recorded edit |

## Requirements — actual results (updated at the end of the pass)

| # | Requirement | Components | Action | Verification and actual result | Status |
|---|---|---|---|---|---|
| R1 | Restore the 3 password conditions, strengthen justifiably | `shared/credential_rules.py`, `validation.py`, `setup_pages.py` | ≥15 chars + number + symbol (restored; length kept at P06's 15); NFKC; ≤256; no control/invisible characters; no name/e-mail inside | 20 hand-written vectors; `test_credential_rules.py` (62 tests) and `test_stage42_setup.py` (153); mutants P1–P10 caught | **VERIFIED at source level**; installed check not run |
| R2 | Restore recovery questions as a working workflow | client: OB-6, `enrollment_controller.py`, review page, agreement v7; server reference core `server/app/services/` | reversed the 2026-10-21 removal; hardened answers; Argon2id + pepper, uniform failure, cooldown without permanent lock, single-use reset grant | `server/tests/test_recovery_core.py` (67 tests); mutants Q1–Q12, S1–S15 caught (37 of 37) | client half **VERIFIED at source level**; server half is a **library**; the end-to-end journey is **BLOCKED** (no server, no sign-in screen) |
| R3 | Account for every Build 4 finding | `FINDINGS_REGISTER_20261023.md` (generated from one data file) | per-finding sets re-run on the final source; one status each | 16 findings: FIXED AND VERIFIED 4, FIXED, VERIFICATION INCOMPLETE 4, PARTIALLY FIXED 5, OPEN 3 | **VERIFIED** |
| R4 | One authoritative artifact | `GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html` | generated from facts.json + the findings data; two link layouts | read back, links resolved, counts script-checked | see the artifact's own section 1 |
| R5 | New build | `release/0.3.0-rc.5.build1/` | `build_dev.py --build 1` with the hash-locked build interpreter | package check PASS (66 of 66 modules equal source), tamper ×3 refused, SBOM valid (80 components), audit clean, installer hash recomputed 3 ways | **VERIFIED**; not installed |
| R6 | N6 stays with the testing team | tester kit + handoff tree for rc.5 | kit regenerated for this build; keyboard code proven byte-identical to build 3; N6 **OPEN — not run by design** | `BUILD_IDENTITY.txt`, row I6; inventory diff | **handoff prepared**; N6 OPEN |
| R7 | Publish the latest relevant files | clone of the existing private repository, folder `Data Collection System/` | regenerated scanned handoff tree; no installer; normal push, no force | outcome recorded in the primary artifact, section 11 | recorded in the artifact |
| R8 | Keep documents consistent | handoff, contract, matrix, requirements, ROPA, backlog, data contract, PHASE_LOG, CLAUDE.md, build_spec note, WHICH_FOLDER, tester docs | dated amendments; numbers read from facts.json | control-character and path checks; link check of the artifact in both layouts | **VERIFIED** |

**Test totals of this pass:** final full no-hook suite 2,460 passed / 0 failed / 4 skipped (the 4 skips are an environment fault, not passes); clean tree 2,389 / 0 / 59; mutation 37 of 37.

**Things that went wrong on the way (kept honestly):** a leftover pytest process from an aborted baseline run shared a profile folder with the next run and froze it; four `\uXXXX` escapes in my new test file and vectors file had been turned into literal invisible characters by the tooling (found by an existing test, fixed); one older storage test used a password containing the test person's name (the new rule rightly refused it); the first mutation run missed one control (a try refused during a cooldown must not be counted) — a test was added and the battery re-run; my first `installed_checks` invocation used a relative folder and an empty data folder (kept under its own name, re-run correctly); on the build machine the Windows text-input service stopped answering a password-box focus call, so four real-control tests were skipped.

## Decisions taken (and why)

| Decision | Reason |
|---|---|
| N8 is **OPEN**, never FIXED | The owner's directive reverses a policy-forced removal (P06, NIST SP 800-63B-4). No exception is registered; the Security & GRC Lead role is unassigned. |
| N11 keeps its other two fixes (age ≥ 18, no permanent administrator-release lock) | Only the questions come back; restoring the spec's `hard_locked` would reopen a separate finding. |
| Version `0.3.0-rc.5`, installer file name changes | rc.4 builds 1–3 shared one file name; a new version removes the ambiguity and avoids "Build 4" (= rc.3 build 4, the assessed build). |
| Agreement `2026-10-23.v7` | The v6 text lists what setup asks for without the answers; it must say what the software does. Banner unchanged. |
| Answers are never hashed or stored on the client | There is nothing on the device to verify against; client-side hashing would make the hash the credential. The server (reference core) normalises and hashes. |
| Password rule lives in `shared/credential_rules.py` | One source for client and server, as `feature_spec.yaml` is for the features. |
| Server core is a library, not a service | No server exists; a reference with injected store/hasher/clock/pepper is the most that can be tested honestly. |

## Not done by design

N6 manual test (testing team) · installed-build tests (dedicated account only) · installer signing (owner) · secret rotation (owner) · clock tolerance (owner) · `.env` never opened.

## Amendment 2026-10-23 (later) - GitHub Release with the installer and the source
Owner request: push the latest build to GitHub; then add all the source files of the build next to the installer so that testers can edit it.
- The code, tests, documents and artifact were already on the branch (head `f9333c2bb1341d6a56a7fd3faa8b2fd5b61dd2bc`); the installer was held back by P17. The owner chose, from three options, a **private draft Release asset** (not a commit; a commit would stay in the history).
- Release `v0.3.0-rc.5.build1` (a DRAFT and pre-release on the private repository `seifalaa111/GuardianX_GradProject`; GitHub creates the git tag only when the owner publishes it): installer, SOURCE zip, DISTRIBUTION zip, `BUILD_IDENTITY.txt`. Hashes, sizes and the checks made are in the artifact (section 11) and in `HANDOFF_REPOSITORY_INSTRUCTIONS.md`.
- **P17 departure:** owner decision, no exception (role unassigned, register empty). The earlier statements "the installer is never uploaded" in the artifact, README, tester guide and repository instructions were amended with dated lines; the build's own frozen files (`INSTALLER_TRANSFER.txt`, the tester kit's guide) were not changed.
- **Not done:** a rebuild from the source zip (it needs the tester's own signing key). **Not changed:** any source file, the installer, the evidence of the build, the protected files. `.env` was not opened.
- Superseded under `superseded_20261023_release_upload/` (kept, not deleted): the previous artifact, `facts.json` and the evidence manifest; the new manifest is `EVIDENCE_MANIFEST_20261023_rev2.txt`.

## Update 2026-10-23 (same day, after the Release) - rebuild from the source zip
The statement above that a rebuild from the source zip was "not done" is superseded: it was run once in a throw-away folder with the owner's key (build 99, deleted afterwards) and completed; see `REBUILD_FROM_SOURCE_ZIP_20261023.md`. It showed that the zip needs an empty `release/` folder and four tester-kit documents under `.claude/security/` before `build_dev.py` runs (the tool is frozen, so the instructions carry the fix), and that the extracted folder's path must stay under about 130 characters. Still not run: the tester's own key steps and the venv install. Fixed in the Release text, the artifact and the repository instructions; the earlier artifact, facts and manifest are kept under `superseded_20261023_release_upload/`.
