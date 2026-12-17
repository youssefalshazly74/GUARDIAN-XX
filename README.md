# GuardianX — developer / backend-team handoff (rc.5 development baseline, 2026-10-23)

**Read `docs/GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html` first for the one-page status of this release, then `docs/BACKEND_HANDOFF.md`** — it is the single entry point (status, architecture, data model, interfaces, configuration, security controls, setup, tests, open decisions, change process). This README is the short version and the document index.

This repository is the client-side baseline for backend development: the Windows agent source (`agent/`), the shared feature spec (`shared/feature_spec.yaml`), and the contracts below. It is an **internal development build — synthetic/test data only, not for participants, installer not code-signed, not production-ready.** Nothing in it is approved for participant data collection.

## State in one paragraph
Version `0.3.0-rc.5`, **build 1** (installer `GuardianX_Setup_v0.3.0-rc.5.exe`, SHA-256 `92c43966547c4f89f0172b7a655c0fd27702539b18c05f3743e496a5ea6d663e`; `0.3.0-rc.4` builds 1–3 are earlier and superseded; the installer is handed over directly — never through this repository; its SHA-256, the signed-manifest SHA-256 and the exact file size are in `BUILD_IDENTITY.txt` and are sent to you in writing). The client has **no network code** (tested) and its enrollment step is a **development stub that discards everything**; `server/` contains empty package files only. Everything about the server in these documents is **PROPOSED — awaiting review**. The client is functional and tested at source level (full no-hook suite: 2,460 passed, 0 failed, 4 skipped; see `docs/BACKEND_HANDOFF.md` section H). An earlier build was installed and smoke-tested by the owner on a dedicated account (owner-reported); **rc.5 itself has not been installed by anyone, and the keyboard-in-a-password-field test (N6, the testing team's) and an in-place upgrade test have not been run.** On 2026-10-23 the owner restored the three password conditions and the three recovery questions (finding **N8 stays OPEN** — a departure from Policy P06); `server/app/services/` is a tested **reference library** for the server half, not a service.

## Documents
| Document | What it is |
|---|---|
| `docs/BACKEND_HANDOFF.md` | **start here**: A status · B architecture · C data model · D interfaces · E configuration · F security · G setup · H tests · I decisions · J change process |
| `docs/TESTER_GUIDE.md` | if you are testing: rules, checklist, how to report a problem |
| `docs/KEYBOARD_PROTECTED_FIELD_TEST.md` | the safe manual test for protected password fields (probe window, pass/fail criteria) |
| `docs/GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html` | **the primary artifact**: status, identity, findings ledger, security posture, test guide for testers, developer guide, file map, roadmap (open it in any browser; no network needed) |
| `docs/security/FINDINGS_REGISTER_20261027.md` | **current** status: all 19 items (N1–N16, V1–V3) CLOSED, each with its closure basis and condition, plus the participant-release gate (*added 2026-10-27*) |
| `docs/security/RISK_ACCEPTANCE_REGISTER_20261027.md` | the exceptions register: RA-1 … RA-10, accepted by the Security & GRC Lead, pending supervisor sign-off (*added 2026-10-27*) |
| `docs/security/VERIFICATION_RC5_20261025.md` | the independent re-test of rc.5 (method and results); report `GuardianX_rc5_Security_Verification_Results.pdf` (*added 2026-10-27*) |
| `docs/security/FINDINGS_REGISTER_20261023.md` | the previous status of N1–N16 (superseded by the 2026-10-27 register) |
| `docs/security/BUILD_REPORT_rc5_build1.md` | what was checked on this build, and what was NOT |
| `docs/security/EXECUTION_LEDGER_20261023.md` | the working ledger of this pass |
| `docs/security/N1_N6_REMEDIATION_RECORD.md` | the six High findings: actual defect, fix, tests, status (with amendments) |
| `docs/security/history/` | the rc.4 build-3 register, reports and SBOM, and the first mutation run (kept, superseded) |
| `docs/phases/`, `docs/history/`, `docs/handoff/`, `specifications/`, `scripts/` *(in the repository only)* | the **2026-10-09 snapshot** of the project's records, specifications and pre-installer launchers — kept for history and **superseded** by this README and the primary artifact; each folder carries a `SUPERSEDED_SNAPSHOT_NOTICE.md`. The current build specification is `docs/build_spec.html` (with dated notes) |
| `docs/backend/BACKEND_INTEGRATION_CONTRACT.md` | what the client sends today (nothing — offline) and the payloads it will send |
| `docs/backend/API_ENDPOINT_MATRIX.md` | every planned endpoint — all PROPOSED |
| `docs/backend/DATA_AND_STORAGE_CONTRACT.md` | the client's storage; dated amendments supersede the older paragraphs |
| `docs/backend/BACKEND_SECURITY_REQUIREMENTS.md` | server rules from the policy (P04, P06, P08, P12, P15, P18) |
| `docs/backend/BACKEND_TEAM_BACKLOG.md` | ordered work items for you (B-1 … B-11) |
| `docs/backend/ROPA_FIELD_PURPOSES_DRAFT.md` | per-field purposes for the Data Protection Lead |
| `docs/security/DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` | how to install and smoke-test safely |
| `docs/security/FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md`, `BUILD_AUTHORISATION_REQUEST_rc4.md`, `SECRET_ROTATION_PROCEDURE.md`, `HANDOFF_REPOSITORY_INSTRUCTIONS.md`, `REVIEW_REQUEST_rc4.md` | owners/dates (unconfirmed), the authorisation request (REQUESTED — NOT APPROVED), the deferred rotation procedure, how this repository was made |
| `docs/build_spec.html` | the original contract (§02 schema, §03 API, §06 features); the backend documents correct it where the policy changed it |

## Rules for using this baseline
1. **Synthetic data only.** Never type real personal data into the client or the dev server.
2. **Run the client only on a dedicated Windows account or a disposable VM** (policy P17), never an everyday account.
3. **Generate your own development secrets.** Never reuse or ask for the old `SESSION_SECRET` / `PII_ENCRYPTION_KEY`; `.env` is not in this repository and must never be committed (`.gitignore` and the pre-commit guard enforce it).
4. Do not upload the installer anywhere (P17); share hashes only. *(Amendment 2026-10-23: at the owner's request the installer, a source zip and the distribution files are also attached to a draft Release of this private repository, an owner decision that departs from P17, registered on 2026-10-27 as exception RA-10 (pending supervisor sign-off). Download them only there or by USB and never re-upload them.)*
5. **Run the tests with the no-hook plugin** (`BACKEND_HANDOFF.md` section G): plain `pytest` installs real keyboard and mouse hooks.

## Known limitations (what the baseline does NOT do or has not proven)
- **No server, no sync:** enrollment/sessions/telemetry never leave the device; the stub accepts anything.
- **Installer and executable are not code-signed** (owner decision). The program verifies its own files against a signed manifest at every start (development key, not a publisher identity); an attacker who can replace the executable can replace that check.
- **Password rules and recovery questions (N8 — closed 2026-10-27 by risk acceptance RA-1, pending supervisor sign-off; see `docs/security/RISK_ACCEPTANCE_REGISTER_20261027.md`):** restored by the owner's directive, against Policy P06 / NIST SP 800-63B-4; registered on 2026-10-27 as exception RA-1 by the Security & GRC Lead (pending supervisor sign-off). Security questions are weak authentication. The server half exists only as a tested library (`server/app/services/`); the client sends the answers to a stub that discards them, so no recovery journey can be tested end to end.
- **Keyboard privacy gaps (N6):** collection pauses for Win32 password boxes, known password managers and credential prompts only; browser, UWP/WPF/Qt/Electron/Java password fields, private browsing windows and web banking are **not** detected (timing and key *classes* are still collected there — never characters), and the pause is decided by a 250 ms poll. Real-desktop verification of the pause is **open**.
- **Clock tolerance 500 ms is provisional** and unmeasured (owner-deferred); **accessibility-tool input is excluded** as injected input and the fairness review is deferred (Q10, Q11).
- **Sensor accuracy:** the Phase 0 (±5 %) and Phase 8 (overhead) gates were measured on Build 4, not on rc.4; they must be re-run before any participant release.
- Agreement text is an **illustrative draft**; ethics approval, signed consent forms, ROPA and DPIA do not exist yet; the Tech Support contact route is a placeholder.

## Migration notes
- **Local storage:** a fresh install writes `%USERPROFILE%\.guardianx\epochs.gxdb` (AES-256-GCM, DPAPI-wrapped versioned key under `keys\`, user-only folder). Backups are sealed (`.gxbak`), one per UTC day, 7-day rolling retention; a pre-upgrade copy is kept until the upgrade is verified and 7 days have passed; a failed migration keeps its recovery copy.
- **Withdrawal:** Settings › Withdraw and delete destroys the keys, then the folder. A *pending* marker in `%LOCALAPPDATA%\GuardianX\` makes an interrupted withdrawal finish at the next start (final pass).
- **Installing rc.4 over Build 4 (`0.3.0-rc.3`):** at the first launch where the stored agreement is valid, the plaintext `epochs.sqlite` is converted to the sealed format (a verified backup first, then the plaintext is removed). Do this **only on a throw-away profile**. Build 4 rows have NULL integrity facts, so they are **ineligible for training** (Q8). The installer clears `{app}\_internal` first; this upgrade path is **untested on a real machine**.
- **Agreement version** is `2026-10-23.v7` (the recovery questions are asked again): an older stored agreement forces re-consent before the buffer is touched. A profile that already finished setup is never asked the questions again.
- **Schema:** buffer schema version 1 plus five nullable integrity columns on both epoch tables, the `measurement_settings` table and the `epochs_integrity_readable` view.

## Tests (how to reproduce)
From the repository root: `python -m pip install --require-hashes --target deps -r requirements-dev.lock`, then `set PYTHONPATH=deps;agent\tools` and `python -s -B -m pytest agent/tests server/tests -q -p no:cacheprovider -p nohook_plugin -rs`, with throw-away `HOME`, `USERPROFILE` and `LOCALAPPDATA` folders (the no-hook plugin is `agent/tools/nohook_plugin.py`; **plain `pytest` installs real hooks**). Verified on a clean copy of this tree: **2,389 passed, 0 failed, 59 skipped**. Skips carry a stated reason: three need the unlocked, test-only `cryptography` package (one hides the whole N5 launch-check module — `pip install cryptography` to run them), the rest need local history that is not in this repository (UX artwork folder, Build 4 archive). **Do not use a `python -m venv` for the full suite:** on Windows its interpreter is a launcher stub and two tests that kill or measure a spawned interpreter fail there (details in `docs/BACKEND_HANDOFF.md` G).

**Every proposed endpoint and server rule is "PROPOSED — awaiting review by the Security & GRC Lead"** (the role is now held by the Cyber Security team, 2026-10-27; the review is a condition of RA-7 before the server stores real data).
