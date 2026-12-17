# Findings register — closure of N1–N16 and V1–V3 at `0.3.0-rc.5` (2026-10-27)

*Supersedes `FINDINGS_REGISTER_20261023.md` (kept, unchanged apart from a pointer). Prepared by the Security & GRC Lead (Cyber Security team) after the independent re-test of 2026-10-25 (`VERIFICATION_RC5_20261025.md`, report `GuardianX_rc5_Security_Verification_Results.pdf`). Scope: a graduation project; the client is a development build with synthetic data only and no server.*

## 1. Result

**All 19 items are CLOSED** (16 findings N1–N16 from the Build 4 review, 3 new items V1–V3 from the re-test). Each one closes on one of three bases, and each base carries the condition stated for it. **No item is closed for participant use**: the participant-release gate in section 4 must be passed before any real volunteer runs GuardianX.

| Closure basis | Items | Count |
|---|---|---|
| **C1 — CLOSED, VERIFIED** | N3, N12, N13, N14, V1, V2 | 6 |
| **C2 — CLOSED, VERIFIED AT SOURCE LEVEL** (condition: Windows re-run W1–W5 before participants) | N1, N4, N6, N10, N16 | 5 |
| **C3 — CLOSED BY RISK ACCEPTANCE** (record in `RISK_ACCEPTANCE_REGISTER_20261027.md`, pending supervisor sign-off) | N2, N5, N7, N8, N9, N11, N15, V3 | 8 |
| **Total** | | **19** |

N6 is closed on basis C2 for the part that was verified and is also covered by RA-5 for the browser and UWP fields it does not detect by design.

## 2. The closure bases

| Basis | Meaning | Evidence required | Condition attached |
|---|---|---|---|
| **C1 — CLOSED, VERIFIED** | The defect is removed, and an independent re-test confirmed it. | The team's tests pass AND the 2026-10-25 re-test confirmed the result by a separate method (scan, audit, code review or direct run). | None. |
| **C2 — CLOSED, VERIFIED AT SOURCE LEVEL** | The fix is in the code, the team's tests pass on Windows, and the security logic was run directly in the re-test. Only the check on an *installed* Windows program is missing, because it cannot be run on the reviewer's machine (Policy P17: never on an everyday account). | Team's Windows suite (2,460 passed, 0 failed) AND a direct source-level run or code review in the re-test. | The named Windows test (W1–W5, section 4) SHALL pass before any participant release. A failure reopens the finding. |
| **C3 — CLOSED BY RISK ACCEPTANCE** | The gap is not (fully) fixed, but the team accepts it for this graduation project, with compensating controls and conditions. | A numbered record (RA-1 … RA-10) stating the risk, why it is accepted, the compensating controls, the conditions and the review trigger. | The record's conditions. The record is **pending sign-off** by the project supervisor; a refused sign-off reopens the finding. |

## 3. Item-by-item closure

| Item | Severity | Basis | Why it is closed (evidence) | Condition |
|---|---|---|---|---|
| **N1** No withdrawal, deletion or retention | High | C2 | Withdraw-and-delete run directly on sample data: data and keys deleted, disposal record written, no marker left; an interrupted withdrawal finished at the next start. Uninstall prompt (default No) in `installer.iss`; 7-day sealed backup retention. Team tests `test_o5_withdrawal_and_uninstall`, `test_n1_uninstall_offer`, `test_n1_n4_failure_paths` pass on Windows. | **W3**: installed uninstall prompt and in-app withdrawal on Windows. |
| **N2** Live secrets in `.env`, repository once public | High | C3 (RA-3) | No secret in the tree (gitleaks: 4 hits, detect-secrets: all hits = fixtures, labels or the public manifest key); no `.env`; repository private (anonymous clone refused, 2026-10-25). Rotation not done. | RA-3: the old `SESSION_SECRET` and `PII_ENCRYPTION_KEY` are never used by any server; the backend generates new secrets. |
| **N3** Support contacts compiled into the build | High | C1 | Removed from source and build; re-test found 0 real e-mail addresses (example domains only) and 0 Egyptian phone numbers in 307 files. | None (the study team still supplies a real contact route before participants — gate G4). |
| **N4** Data, backup and log unencrypted; no permissions | High | C2 | AES-256-GCM sealed store via CNG, DPAPI-wrapped versioned key, user-only folder ACL, sealed 7-day backups — present in `sealed_store.py`, `cng_aead.py`, `dpapi.py`, `folder_acl.py`; `test_n4_primitives`, `test_n4_sealed_store` pass on Windows. | **W2**: installed checks D1–D5 (sealed header, no plaintext, DPAPI key, user-only folder). |
| **N5** Unsigned installer, no launch integrity check | High | C3 (RA-4) | Signed-manifest check (ECDSA P-256) at every start present in `program_integrity.py`; source tree: 307 of 307 files match `MANIFEST.sha256`. Authenticode signing not done. | RA-4 conditions; **W5**: a changed file in a copy of the installed folder is refused. |
| **N6** Keyboard hook passes characters; no pause in password fields | High | C2 + RA-5 | Code review: every key becomes a class at the hook (`letter#n` …); `scanCode` and the character are never read. Direct run: in a simulated Win32 password field all 10 key events were suppressed and none reached the queue. `test_keyboard_privacy`, `test_protected_context` pass on Windows. | **W1**: `KEYBOARD_PROTECTED_FIELD_TEST.md` run B on a dedicated Windows account. RA-5 for browser, UWP, WPF, Qt, Electron and Java fields (not detected; classes only, never characters). |
| **N7** Consent forgeable locally; agreement unapproved | Medium | C3 (RA-2) | Code: consent is probed read-only before any data is opened; a session stops when consent lapses; new agreement version forces re-consent. Ethics approval and signed forms do not exist. | RA-2: no real volunteer before ethics approval, an approved agreement and signed consent forms (gate G2). |
| **N8** Security questions and composition rule | Medium | C3 (RA-1) | Confirmed by direct run: ≥ 15 characters with a number and a symbol, ≤ 256 accepted, 3 participant-written recovery questions. Server reference: Argon2id with a ≥ 32-byte pepper, uniform failures, cooldown capped at 24 h, single-use reset grant. | RA-1 conditions (owner-directed departure from P06 / NIST SP 800-63B-4). |
| **N9** Injected input, environment settings, clock | Medium | C3 (RA-6) | Five integrity facts per epoch, environment overrides ignored in the packaged program, accessibility input excluded as injected (`integrity.py`, `measurement_settings.py`); `test_n9_integrity_facts` passes on Windows. Tolerance 500 ms unmeasured. | RA-6: Phase 0 and Phase 8 gates re-run on rc.5 and the tolerance measured before participants (gate G3). |
| **N10** Log holds user name, paths, command line | Medium | C2 | Direct run: the sanitiser removed the user name and every folder path in 5 of 5 sample lines (including an 8.3 short name and a UNC path); lines are hash-chained and rotate at about 1 MB × 3; support file is sanitised. `test_logsafe` passes on Windows. | **W4**: installed log and the Settings › Save a support file export contain no user name or path. |
| **N11** Planned server: age 10, permanent lock, questions | Medium | C3 (RA-7) | `BACKEND_SECURITY_REQUIREMENTS.md`: age ≥ 18; reference `lockouts.py`: cooldown doubles, capped at 24 h, never permanent (verified in code). Questions: see N8 / RA-1. No server exists. | RA-7: the server is built to `BACKEND_SECURITY_REQUIREMENTS.md` and reviewed by the Security & GRC Lead before it holds real data. |
| **N12** Device ID linkable to the machine | Low | C1 | Code review: 256 random bits from `secrets`, no registry, MAC or hardware read; stored only after consent. | None. |
| **N13** Dependencies not hash-pinned, no SBOM | Low | C1 | All four lock files hash-pinned; CycloneDX SBOM for the build; pip-audit (2026-10-25): 0 known vulnerabilities in runtime, development and server locks; build lock clean after V1. | None. |
| **N14** Unused SSL/network modules, UPX, dev database exposed | Low | C1 | `docker-compose.yml` binds `127.0.0.1:5432` and refuses to start without `POSTGRES_PASSWORD`; spec excludes ssl and disables UPX (team package check: TLS 0, UPX 0). | None. |
| **N15** Fields collected without a stated purpose | Info | C3 (RA-8) | Each field has a draft purpose in `docs/backend/ROPA_FIELD_PURPOSES_DRAFT.md`. | RA-8: the Data Protection Lead confirms or removes each field before participants (gate G2). |
| **N16** Shared-computer use not explained | Info | C2 | The agreement draft carries the shared-account notice and advises a separate Windows account (`agreement_draft.py`); `test_n16_shared_account` passes. | The wording is reviewed as part of the agreement approval (gate G2). |
| **V1** setuptools 84.0.0 advisory GHSA-xmj3-9gf7-h52w | Low | C1 | Fixed in commit `5ce3640`: build lock pins setuptools 84.1.0 (hash checked against PyPI); pip-audit on the build lock: no known vulnerabilities. | None. |
| **V2** `.env.example` said minimum 10 and hard lock | Low | C1 | Fixed in commit `5ce3640`: minimum 15 with the number-and-symbol rule documented; cooldown doubles, capped at 24 h, never permanent; `test_config` updated and passing. | None. |
| **V3** Developer's Windows user name in superseded history documents | Info | C3 (RA-9) | Seven superseded files under `docs/phases/`, `docs/history/`, `docs/handoff/` contain a developer's user-folder path. The repository is private. | RA-9: the repository stays private; the files are not published outside the team. |

## 4. Participant-release gate (not a closure condition for development)

Development, demonstration and synthetic-data testing may continue now. **Before any real volunteer installs GuardianX**, every line below SHALL be ticked and recorded in this folder:

**Windows re-run (dedicated Windows account or disposable VM, never an everyday account):**
- [ ] **W1 (N6):** `docs/KEYBOARD_PROTECTED_FIELD_TEST.md`, run B passes.
- [ ] **W2 (N4):** installed checks D1–D5 pass (`agent/tools/installed_checks.ps1`).
- [ ] **W3 (N1):** uninstall prompt (default No, data deleted on Yes) and Settings › Withdraw and delete pass.
- [ ] **W4 (N10):** installed `agent.log` and the support-file export hold no user name or folder path.
- [ ] **W5 (N5):** a changed or planted file in a copy of the installed folder makes the program refuse to start.

**Governance:**
- [ ] **G1:** the project supervisor signs RA-1 … RA-10 (`RISK_ACCEPTANCE_REGISTER_20261027.md`).
- [ ] **G2:** ethics approval or exemption; approved agreement text (including the shared-account notice); signed consent forms; ROPA purposes confirmed (N7, N15, N16).
- [ ] **G3:** Phase 0 (sensor accuracy) and Phase 8 (overhead) gates re-run on the release build; clock tolerance measured (N9).
- [ ] **G4:** a real study contact route replaces the placeholder (N3).

A failed W-test reopens its finding. A refused sign-off reopens the findings covered by that record.

## 5. Evidence

| Evidence | Where |
|---|---|
| Independent re-test of rc.5 (method, numbers, per-finding results) | `VERIFICATION_RC5_20261025.md`; report `GuardianX_rc5_Security_Verification_Results.pdf` |
| Risk-acceptance records RA-1 … RA-10 | `RISK_ACCEPTANCE_REGISTER_20261027.md` |
| Team's Windows test run | `full_suite_final_source_rc5.txt` (2,460 passed, 0 failed, 4 skipped) |
| Previous register and remediation records | `FINDINGS_REGISTER_20261023.md`, `N1_N6_REMEDIATION_RECORD.md`, `BUILD_REPORT_rc5_build1.md` |
| V1 and V2 fix | commit `5ce3640` on `docs/organize-data-collection-system` |
