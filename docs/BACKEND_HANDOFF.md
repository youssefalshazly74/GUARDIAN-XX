# GuardianX — backend handoff (single entry point)

*2026-10-22, final pass for `0.3.0-rc.4` build 3; **amended 2026-10-23 for `0.3.0-rc.5` build 1 (the block below wins where it differs)**. Written from the repository as it is — the code and tests named below were read or run for this document; nothing here is an imagined design. **Internal development baseline: synthetic data only, not for participants, installer not code-signed.** This file is the map; where a topic already has an authoritative document it is linked, not repeated. Anything not implemented is labelled **NOT IMPLEMENTED** or **PROPOSED**.*

**Amendment 2026-10-23 — `0.3.0-rc.5` build 1 (read this block first; where it differs from the text below, this block wins).**
- **Release.** `0.3.0-rc.5` build 1, installer `GuardianX_Setup_v0.3.0-rc.5.exe` (16,791,925 bytes), SHA-256 `92c43966547c4f89f0172b7a655c0fd27702539b18c05f3743e496a5ea6d663e`; signed-manifest SHA-256 `f8dfc49f3c13cb785746c5c1bca27c85b264ea3aa46ad768a59dc5f95217b680`. It supersedes rc.4 build 3 (unchanged, kept). Unsigned by owner decision; handed over directly, never through this repository.
- **What changed.** The owner restored the **three password conditions** (15 characters AND a number AND a symbol, plus NFKC, a 256-character cap, no invisible characters, no name or e-mail inside) and the **three recovery questions** (setup screen 6; ten steps again; agreement `2026-10-23.v7`). The rules are one module shared by client and server — `shared/credential_rules.py`, with hand-written vectors in `shared/credential_vectors.json` — and the server-side logic is a **tested reference library** in `server/app/services/` (Argon2id + pepper, uniform failures, a cooldown that doubles and is capped at 24 h and is never permanent, a single-use reset grant). It is **not a running server**: nothing calls it, and the client still sends the answers to a stub that discards them.
- **Finding N8 is OPEN.** This departs from Policy P06 / NIST SP 800-63B-4 by the owner's explicit directive; registered on 2026-10-27 as exception RA-1 (`docs/security/RISK_ACCEPTANCE_REGISTER_20261027.md`, pending supervisor sign-off). Security questions are weak authentication. N11 keeps its other two fixes (age 18+, no permanent lock).
- **Tests.** Final full no-hook suite (`agent/tests` + `server/tests`): **2,460 passed, 0 failed, 4 skipped** (359 s); clean copy of the tree with only the hash-locked packages: **2,389 passed, 0 failed, 59 skipped**; 37 of 37 deliberate defects caught. The 4 skips on the build machine are real-Win32-password-control checks blocked by a stuck Windows text-input service (environment fault, not a pass; `docs/security/BUILD_REPORT_rc5_build1.md`). Server tests need the locked `argon2-cffi` — there is no skip-if-missing.
- **Where to look.** Primary artifact `docs/GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html`; findings `docs/security/FINDINGS_REGISTER_20261027.md` (current, 2026-10-27; exceptions in `RISK_ACCEPTANCE_REGISTER_20261027.md`); build evidence `docs/security/BUILD_REPORT_rc5_build1.md`; the rc.4 documents are under `docs/security/history/`.
- **Still not done, by anyone:** an installed-build test of rc.5, the real-desktop keyboard test (N6 — **assigned to the testing team**), the in-place upgrade test, the Phase 0 / Phase 8 gates for rc.5, any end-to-end recovery journey (needs a server and a sign-in screen).

**The one fact to start from:** *there is no backend yet.* `server/` holds empty package files and, since 2026-10-23, the recovery **reference library** `server/app/services/{credentials,lockouts,recovery,memory_store}.py` with its tests (no HTTP, no database, nothing wired); an empty `alembic/` folder; `docker-compose.yml` starts Postgres 16 and nothing else; the client has no network code (`agent/src/sync/enroll_client.py` is an offline stub). What exists and is tested is the **Windows client** — and it defines everything the backend must accept. Sections B–D therefore document the client's real boundaries and the real data it will hand over; the server contract is in the linked PROPOSED documents.

---
## A. Project and release status
**Purpose.** GuardianX Stage 1 collects behavioural *timing* telemetry from consenting participants on Windows — 12 features per 60-second epoch (`shared/feature_spec.yaml`) — and never scores, classifies or detects anything. The anomaly model trains on this data exactly once and is then frozen, so the code **records measurement failure instead of hiding it** (flags, quarantine, NULL-means-unknown) and never clamps. University graduation project; the scope is a defensible development baseline, not an enterprise programme.

**Release.** `0.3.0-rc.5` build 1 — see the amendment above. *Previous, superseded:* `0.3.0-rc.4`, **build 3** (builds 1 and 2 are older; their folders are kept untouched). Installer `GuardianX_Setup_v0.3.0-rc.4.exe` — SHA-256 `9635f2aa4e648fd41424f155045586f89b2f0ef66d5a825d1039bf924b238c96`, 16,784,113 bytes; signed-manifest SHA-256 `45b4883819d07f0c8c6ad26169a362b876aa4706e1594547acd1f9fc93204c39` (it names the build; the version text is the same for all three). **Unsigned installer by owner decision.** The installer is handed over directly (USB / in person), never through this repository (policy P17); only hashes are shared.

| Area | State | Level of evidence |
|---|---|---|
| Hooks → queue → 12 features → integrity flag → bounds quarantine → sealed local buffer | implemented | VERIFIED BY AUTOMATED TEST (full no-hook suite 2,460 passed, 0 failed, 4 skipped) |
| Consent-before-access, session controller (start/pause/resume/end), Home/Settings window, tray | implemented | VERIFIED BY AUTOMATED TEST; installed behaviour OWNER-REPORTED MANUAL PASS (earlier build) |
| Encryption at rest (AES-256-GCM, DPAPI-wrapped key, user-only folder), sealed backups, withdrawal, uninstall offer | implemented | VERIFIED BY AUTOMATED TEST; installed checks OWNER-REPORTED (12 automated checks + manual rows) — report file not in the repository, build 1/2/3 not distinguishable from it |
| Launch-time signed-manifest check (development key) | implemented | VERIFIED BY AUTOMATED TEST + scratch-copy tamper refusals at build; installed tamper test OWNER-REPORTED |
| Keyboard privacy (class-at-the-hook; pause in protected fields) | implemented | VERIFIED BY AUTOMATED TEST incl. real off-screen Win32 password control; **real desktop / real hook: OPEN — MANUAL VERIFICATION REQUIRED** (`KEYBOARD_PROTECTED_FIELD_TEST.md`) |
| Upload / sync / enrollment against a server | **NOT IMPLEMENTED** | — |
| Server, database schema, API, admin UI | **NOT IMPLEMENTED** (proposals only) | — |
| Authenticode signing, clock-tolerance validation, secret rotation | **OWNER-DEFERRED** (out of project scope by owner decision; not done, not claimed) | — |

Current finding statuses: `docs/security/FINDINGS_REGISTER_20261027.md` (2026-10-27: all items closed, with closure bases, conditions and the participant-release gate; supersedes `FINDINGS_REGISTER_20261023.md`, which superseded `FINDINGS_REGISTER_FINAL.md`); the primary artifact `docs/GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html`; this build's evidence and limits: `docs/security/BUILD_REPORT_rc5_build1.md`. The rc.4 build-3 documents are kept under `docs/security/history/`.

**Architecture overview** (the only runtime that exists):
```
 pynput low-level hooks ──► hooks/keyboard.py, hooks/mouse.py ──┐   (class labels + timing; no characters)
 sampler thread (foreground app, RAM%) ─────────────────────────┤
 protected-context monitor (250 ms poll) ── pause flag ─────────┤
                                                                ▼
                          hooks/event_queue.py  (bounded 100,000; sequence number BEFORE the put; drops are visible)
                                                                ▼   every 60 s (epoch thread)
        features/epoch.py build_epoch ► integrity checks (§07) ► bounds validation ► N9 facts
                                                                ▼
        buffer/sealed_store.py  (in-memory SQLite, re-sealed AES-256-GCM on every commit)  ──►  epochs.gxdb  (sent = 0)
                                                                ✗  nothing leaves the device today
```

---
## B. Backend architecture and module boundaries
**B.1 Runtime / process boundaries.** One per-user Windows process, `GuardianX.exe` (PyInstaller one-folder, no console), installed to `%LOCALAPPDATA%\Programs\GuardianX` with no administrator rights (Inno Setup, `agent/installer/installer.iss`). One agent per Windows session (named mutex, `platform/single_instance.py`; a second launch signals the first to show its window, `app/activation.py`). Data lives in `%USERPROFILE%\.guardianx\`; the disposal log and the withdrawal-pending marker live in `%LOCALAPPDATA%\GuardianX\`. There is **no IPC, no service, no queue broker, no network socket**.

**B.2 Threads** (all in that one process): Tk UI thread (`app/shell.py`); single-slot worker `guardianx-worker` and a UI queue so no other thread touches Tk (`app/runtime.py`); pystray tray thread (`ui/tray.py`); `guardianx-activation` listener; while a session records — pynput keyboard and mouse listener threads, the *sampler* thread (foreground app category and RAM %, every `SAMPLE_INTERVAL_S`, default 5 s, which also re-checks consent), the *epoch* thread (every `EPOCH_LENGTH_SECONDS`, default 60 s: drain → build → validate → store), and the `protected-context` poll thread. `WinEventDriver` (event-driven pause) exists in `platform/protected_context.py` but is **not wired and has never been run**.

**B.3 Module map** (what depends on what; `agent/src/…`):
| Module | Responsibility | Depends on |
|---|---|---|
| `main.py` | start-up sequence, wiring, exit codes | everything below |
| `hooks/keyboard.py`, `hooks/mouse.py`, `hooks/app_focus.py`, `hooks/ram_sample.py` | OS input → labelled events; foreground/RAM samples | `hooks/event_queue.py` |
| `hooks/event_queue.py` | bounded, sequence-numbered queue; pause flag; raw counters | stdlib |
| `platform/protected_context.py` | decides "protected context" (Win32 password edit, password managers, credential prompts); pause intervals | user32 via ctypes |
| `collector.py` | owns the session threads; epoch build/validate/store; consent re-check; hook-failure shutdown | hooks, features, buffer |
| `features/` (`epoch.py`, `keystrokes.py`, `wpm.py`, `click_classify.py`, `heatmap.py`, `bounds.py`, `integrity.py`) | the 12 features and §07 checks; bounds from `shared/feature_spec.yaml` | `config.py` |
| `buffer/sqlite_store.py` | schema, migration, readable views, upload-side queries | sqlite3 |
| `buffer/sealed_store.py` | the same store held sealed at rest; backups; retention; rotation | `platform/cng_aead.py`, `dpapi.py`, `data_key.py`, `folder_acl.py` |
| `session_controller.py` | the only place a session starts/pauses/resumes/ends; state derived from the buffer before every action | `consent_gate.py`, `collector.py` |
| `consent_gate.py`, `enrollment_controller.py`, `sync/enroll_client.py` | consent validity; enrollment payload; **offline stub** client | store |
| `app/*`, `ui/*` | the window (Home, Settings, setup flow), tray, message boxes | session controller |
| `platform/program_integrity.py` | launch check of program files against the signed manifest | CNG via ctypes |
| `data_withdrawal.py` | withdraw-and-delete; resume of an interrupted withdrawal | `platform/data_key.py` |
| `logsafe.py`, `ui/notify.py` | sanitised, hash-chained, rotated log; support-file text; message boxes | stdlib |
| `config.py`, `measurement_settings.py` | env/`.env` (dev only), feature spec; fixed measurement settings and their hash | `shared/feature_spec.yaml` |

**B.4 Data flow, input → storage.** Key down/up → `KeyboardHook._key_filter` classifies at the hook (`letter#17`, `digit#18`, … or a named non-character key such as `shift`/`backspace`) and drops the event if the press began inside a protected pause → `EventQueue.stamp_and_enqueue` (sequence number allocated first, counters kept on the hook side) → epoch thread drains each 60 s → `build_epoch` computes the 12 features and the three §07 checks → `validate_epoch_row` (out-of-bounds ⇒ `rejected_epochs`, never clamped) → N9 facts (`injected_event_count`, `clock_drift_ms`, `clock_flag`, `protected_pause_ms`, `settings_hash`) → `store.insert_epoch(...)` with `sent = 0` → the sealed file is rewritten atomically. Mouse: relative 10 × 10 heat-map cell, never pixels.

**B.5 Session lifecycle.** States (`session_controller.py`): `not_enrolled → consent_required → idle ⇄ active_collecting ⇄ active_paused`.
| Action | From | Effect |
|---|---|---|
| Start | `idle` (consent valid, start guard passes) | insert `local_sessions` row (`active`), start monitor then hooks then threads; fully started or nothing started (rolled back) |
| Pause | `active_collecting` | collector stopped (**hooks removed outright**); row stays `active` |
| Resume | `active_paused` | collector restarted under the same session id, after re-reading the row (never resumes a finished session) |
| End | any active | collector stopped, partial epoch flushed (only if it holds events/samples), row marked `ended` |
| Collector-initiated end | — | hook restart failure (Ruling A) ⇒ session ended, the participant told, and the final partial epoch is flagged with the reason; consent lapse ⇒ collection stops and nothing more is written |
A Windows sign-in launch opens the window only; **nothing records until the participant presses Start Session.** At the next start, any `active` row left by a dead process is closed with an explicit reason (not adopted).

**B.6 Error propagation and recovery.** Worker iterations are wrapped so one bad epoch cannot kill a thread (`_run_guarded` ⇒ log line + in-memory error list). Buffer problems are **fail-closed**: a sealed file that does not authenticate (another account, damage, missing key) ⇒ "could not open saved data" message and exit; nothing read, nothing overwritten. A program file that fails the manifest check ⇒ refuse to start before any data is touched. An interrupted withdrawal is finished at the next start (message, exit). A crash costs at most the commit in flight (the sealed file is replaced atomically).

**B.7 Start-up and shutdown order** (`main.run`): process-start log line → [frozen] manifest check (refuse on any mismatch) → DPI awareness → single-instance lock → **finish an interrupted withdrawal (exit)** → DPI check → installation-id check → read-only consent probe → open sealed buffer (upgrade/stale-session clean-up deferred until the agreement is valid) → window starts, nothing recording. Quit: tray stop → collector `stop()` flushes the partial epoch → store closed.

**B.8 Operating-system integrations.** Low-level keyboard/mouse hooks (pynput 1.8.2, `WH_KEYBOARD_LL`/`WH_MOUSE_LL`; a low-level hook never hears the secure desktop — UAC, Ctrl+Alt+Del, the lock screen); `user32` foreground/focus inspection; CNG `BCrypt` (AES-256-GCM seal/unseal, ECDSA P-256 verify); DPAPI (current user); folder DACL via SDDL; `HKCU\…\Run` start-up value; per-user Inno uninstall entry; named mutexes; DPI awareness; `MessageBoxW`.

**B.9 Existing contracts.** Only in-process Python interfaces (section D). No HTTP, IPC or file-exchange contract exists.

---
## C. Data model and persistence
**C.1 Files** in `%USERPROFILE%\.guardianx\`: `epochs.gxdb` (the sealed buffer); `epochs.gxdb.daily-<YYYYMMDD>.gxbak` (one per UTC day, 7-day retention); `epochs.gxdb.pre-v1-backup-<UTC>.gxbak` and `…pre-seal-backup-<UTC>.gxbak` (pre-upgrade copies, kept until the upgrade is verified and 7 days passed); `keys/data_key.v<N>.json`; `agent.log` (+ `.1`, `.2`). A plaintext `epochs.sqlite` and its backups exist only on a profile that ran an earlier build (not touched automatically).

**C.2 Sealed format** (`sealed_store.py`): `b"GXSB"` + format byte `0x01` + key version (4 bytes, big-endian) + envelope `b"GXE1"` + 12-byte random nonce + 16-byte tag + ciphertext. AES-256-GCM through Windows CNG; the associated data binds the header and the context (buffer vs backup file name), so a backup cannot be opened as the buffer. The database is an in-memory SQLite database, re-serialised and re-sealed after every commit (`.partial` → fsync → `os.replace`); temporary storage is forced into memory (`PRAGMA temp_store = MEMORY`).

**C.3 Key handling** (`platform/data_key.py`): a random 32-byte key, DPAPI(CurrentUser)-wrapped into `keys/data_key.v<N>.json` (`dpapi_blob_b64`); the highest `N` is current; created on first use; never written to a log, support file, backup or the database; rotation (`rotate_key`) re-seals everything then retires the old key (no schedule calls it yet). Failure ⇒ `DataKeyError` ⇒ the fail-closed message. A stale `.partial` from a killed first-key creation is cleaned (fixed this pass).

**C.4 Schema (buffer version 1)** — `agent/src/buffer/sqlite_store.py`; bounds in `shared/feature_spec.yaml`:
| Table | Key columns | Notes |
|---|---|---|
| `epochs` | `batch_id` (UUID, PK — the **idempotency key** a server should dedupe on), `session_id`, `epoch_start_ms`/`epoch_end_ms` (monotonic, boot-relative — **not dates**), `epoch_start_wall_ms`/`epoch_end_wall_ms` (UTC Unix ms; NULL = never observed), the 12 features (`click_rate_single`, `click_rate_double`, `scroll_px_s`, `typing_wpm` 0–220, `typing_error_rate` 0–1 ratio, `active_time_s` 0–60, `ram_pct` nullable, `app_category` ∈ browser/ide/office/comms/other, `app_state` ∈ active/idle, `keyboard_latency_ms` nullable, `mouse_idle_s` 0–60, `heatmap_grid` sparse map of cells 0–99), `sensor_integrity_flag`, `integrity_reasons` (JSON list), `sent`, `dropped_reason`, and the five N9 columns (nullable) | CHECK constraints mirror the spec: a row the server would reject cannot be stored |
| `rejected_epochs` | `id`, `session_id`, `reasons`, `row_json` | quarantine: whole row kept as evidence, never clamped, never dropped; carries the N9 columns too |
| `client_state` | `key` → `value` | enrollment flag, consent facts (`consent_version`, `consent_agreed_at`, `consent_install_id`), setup flags, start-up choice, `device_id` (random 64 hex) |
| `local_sessions` | `session_id`, `started_at_ms`/`ended_at_ms` (wall-clock UTC ms), `status` active/ended, `device_id`, `ended_reason` | created at the first Start; `session_id` format is `PHASE2-LOCAL-DEV-SESSION-<unix>-<6 hex>` — treat as opaque |
| `measurement_settings` | `settings_hash` → `settings_json` | canonical JSON of the fixed settings; hash is stored on every epoch |
Views for people and BI tools: `epochs_readable`, `rejected_epochs_readable`, `local_sessions_readable`, `epochs_integrity_readable` (with `training_eligible`). **No link joins identity to features**: names, e-mail, age and work field are never stored in the buffer (the stub discards them).

**C.5 Ownership and lifecycle.** The participant's device owns the buffer until upload exists. A row is written once per epoch with `sent = 0` and is marked `sent` only after a server acknowledgement (`mark_sent`), or `dropped` with a reason (`mark_dropped`). Withdrawal and uninstall-with-deletion remove the keys, then the folder; a server-side copy is out of the client's reach (policy P05 assigns it to the study team's process).

**C.6 Retention, withdrawal, deletion.** Backups: 7-day rolling. **Withdraw and delete** (Settings): stop measuring → write the withdrawal-pending marker (outside the data folder) → destroy `keys/` (crypto-shredding) → delete the folder → verify → clear the marker → append a path-free line to `%LOCALAPPDATA%\GuardianX\disposal-log.txt`. If anything is interrupted or blocked, the marker survives and **the next start finishes the erase** before opening anything. Uninstall offers the same deletion (default **No**; silent uninstall deletes only with `/DELETEDATA=yes`). Plaintext copies from earlier builds are removed by the deletion but are not securely wiped (stated limit).

**C.7 Migration / upgrade.** Buffer schema 0→1 on open (verified sealed backup first, one transaction); N9 columns and the view are additive/idempotent; a view of an older definition is replaced on open (only when it differs). Plaintext `epochs.sqlite` ⇒ sealed once the agreement is valid (verified sealed copy first). Agreement version `2026-10-21.v6`: an older stored agreement forces re-consent before the buffer is touched. The installer clears `{app}\_internal` before copying, because the launch check refuses stale program files; **an in-place upgrade over an older build has not been tested on a real machine.**

**C.8 Invariants the backend must preserve.**
1. Bounds and nullability come from `shared/feature_spec.yaml` only; a row outside them is **quarantined**, never clamped.
2. `NULL` = *unknown*, never zero. `training_eligible` is `1` only when `sensor_integrity_flag = 0`, `injected_event_count = 0`, `clock_flag = 0`, `protected_pause_ms = 0` **and none of the five facts is NULL** (owner decision Q8); anything else is `0`. Apply the same rule to uploaded fields.
3. Flagged minutes are stored, not deleted; they are excluded from training exports.
4. `epoch_start_ms` is boot-relative monotonic time; place epochs in time with the wall-clock columns (NULL ⇒ cannot be placed).
5. `batch_id` is the idempotency key; a retry must not create a second row.
6. `settings_hash` accompanies the row; **do not hard-code 500 ms** — the tolerance is provisional and travels in the stored settings JSON.
7. Never accept or store keystroke content, window titles, URLs, file names or exact coordinates; the client does not produce them.
8. The server must re-verify consent (18+, signed consent held by the study team) — the client's gate is local.
No real or sensitive sample values appear in these documents.

---
## D. API and interface contracts
**D.1 What exists: in-process interfaces only.** Each row: name · input → output · location · tests.
| Interface | Contract | Where | Tests |
|---|---|---|---|
| `EnrollmentClient.enroll(payload: dict) -> EnrollmentResult` | payload keys the client builds: `full_name`, `age`, `work_field` (one of 30 ids), `email`, `password`, `security_questions` (three `{question, answer}` pairs — restored 2026-10-23), `consent_version` (`2026-10-23.v7`), `device_id`, `idempotency_key`; result `status, participant_id, device_id, mode, enrolled_at`. The only implementation, `DevStubEnrollmentClient`, makes **no call**, discards the payload and mints `P-DEV-<8 hex>`; `effects_outside_this_computer = False` | `sync/enroll_client.py`, `enrollment_controller.py` | `test_stage42_*`, `test_n14_build_hygiene.py` (no network imports) |
| Store: `insert_epoch(epoch_row, session_id, epoch_start_wall_ms, epoch_end_wall_ms, integrity_facts)`, `insert_rejected(...)`, `select_unsent(limit=50)`, `select_upload_candidates(limit=50)` (adds: wall-clock bounds present), `count_unplaceable_epochs()`, `mark_sent(batch_id)`, `mark_dropped(batch_id, reason)`, `counts()`, `start_local_session / end_local_session / get_local_session / end_stale_active_sessions`, `set_client_state / get_client_state / is_enrolled`, `record_measurement_settings / get_measurement_settings` | the **upload-side surface a sync client would use**: select candidates → send → `mark_sent` / `mark_dropped` | `buffer/sqlite_store.py`, `buffer/sealed_store.py` (same API) | `test_buffer_*`, `test_n4_sealed_store.py`, `test_n9_integrity_facts.py` |
| `EventQueue.stamp_and_enqueue(kind, payload, honour_pause=True)`, `set_paused`, `is_paused`, `note_suppressed`, `drain() -> (events, counts)` | counts: `key_downs, clicks, dropped, injected, suppressed` | `hooks/event_queue.py` | `test_event_queue.py` |
| `build_epoch(events, hook_counts, samples, epoch_start_ms, epoch_end_ms, double_click_ms, screen_w, screen_h, expected_first_seq, carried_key_downs, max_key_hold_ms) -> EpochRow` | the feature maths (**protected file**) | `features/epoch.py` | `test_epoch.py`, `test_keystrokes.py`, `test_integrity.py` |
| `SessionController.start / pause / resume / end / observe` → `ActionResult(ok, state, message)` | states above; consent re-checked on start/resume | `session_controller.py` | `test_session_actions.py` |
| `consent_gate.evaluate / record / explain` | outcomes `valid`, `missing`, `version_changed`, `install_changed`, `install_unverifiable` | `consent_gate.py` | `test_consent_gate.py` |
| `program_integrity.verify_program_files(app_dir)` | raises `IntegrityError` on any changed/missing/unlisted code file | `platform/program_integrity.py` | `test_n5_integrity.py` |
| `data_withdrawal.erase_local_data`, `resume_pending_erase` | `{"deleted","keys_shredded","remaining"}`; resume returns `none/completed/incomplete/marker_stuck` | `data_withdrawal.py` | `test_o5_*`, `test_n1_n4_failure_paths.py` |
| `agent/tools/read_sealed_epochs.py` | read-only per-epoch numbers from a sealed buffer (same Windows account); `--last-session`, `--all` (every column, no ids), `--csv` | tools | `test_n6_final_checks.py` |

**D.2 Gaps, and the smallest compatible resolution** (nothing below exists; each is a decision for the backend and owner):
| Gap | Smallest resolution |
|---|---|
| No upload client; `agent/src/sync/` holds only the enroll stub | add `sync/upload_client.py` built on `select_upload_candidates` / `mark_sent` / `mark_dropped` — no change to the store |
| No batch payload schema | derive it from the `epochs` columns (list in C.4) plus `settings_hash`; send `batch_id` as the idempotency key; version it (`schema: 1`) |
| `build_spec.html` §03/§05 predate policy v1.1 (security questions, plain endpoints) | follow `docs/backend/API_ENDPOINT_MATRIX.md` (every row PROPOSED); mark the spec endpoints it withdraws |
| Device-bound batch signatures (policy P15) need a client key | generate a per-device key, DPAPI-protect it as `data_key.py` does; not started |
| Retention/deletion periods are placeholders | supervisors set them (open decision, section I) |

**D.3 Proposed server contract** (all PROPOSED — awaiting the Security & GRC Lead): `docs/backend/API_ENDPOINT_MATRIX.md`, `docs/backend/BACKEND_INTEGRATION_CONTRACT.md`, `docs/backend/BACKEND_SECURITY_REQUIREMENTS.md`, `docs/backend/BACKEND_TEAM_BACKLOG.md` (B-1 … B-11). Retry/timeout/idempotency/versioning beyond `batch_id` are not specified yet.

---
## E. Configuration and environment
| Name | Used by | Purpose | Required | Packaged build |
|---|---|---|---|---|
| `GUARDIANX_DEV_DOTENV` | `config.py` | set to `1` to load a project-root `.env` in a **source** run | no (default: `.env` never read) | ignored — a frozen build never reads `.env` |
| `EPOCH_LENGTH_SECONDS` (60), `SAMPLE_INTERVAL_S` (5), `OS_DOUBLE_CLICK_MS` | `config.py` | measurement settings | no | **ignored** — fixed in the build (policy P09), their hash is stored on every row |
| `USERPROFILE` / `HOME` | agent | data folder `…\.guardianx` | OS-set | same |
| `LOCALAPPDATA` | `data_withdrawal.py`, Inno | disposal log, withdrawal-pending marker | OS-set | same |
| installer `/DELETEDATA=yes`, `/SILENT` | Inno | silent uninstall deletes data only on explicit request | no | — |
| `POSTGRES_PASSWORD` | `docker-compose.yml` | development database password — **compose refuses to start without it** (verified: `docker compose config` fails without, passes with a synthetic value) | yes for the database | — |
| Server names defined in `.env.example` (placeholders only): `DATABASE_URL`, `SESSION_SECRET`, `PII_ENCRYPTION_KEY`, `LIVE_HEARTBEAT_WINDOW_S`, `ADMIN_LIVE_POLL_SECONDS`, `MAX_CLOCK_SKEW_MS`, `MIN_SESSION_DURATION_S`, `BASELINE_MIN_SESSIONS`, `ACCOUNT_PASSWORD_MIN_LENGTH`, `LOGIN_MAX_ATTEMPTS`, `LOGIN_COOLDOWN_MINUTES` | the planned server | **no code reads them yet.** `SECURITY_ANSWER_MIN_LENGTH` (4), `CHALLENGE_MAX_ATTEMPTS` (5) and `CHALLENGE_COOLDOWN_MINUTES` (15) belong to the security-question design the owner **restored on 2026-10-23** (they match `ANSWER_MIN`, `lockouts.MAX_ATTEMPTS`, `lockouts.BASE_COOLDOWN_S`; the hard lock stays withdrawn); `ACCOUNT_PASSWORD_MIN_LENGTH` is **15** (not 10) and the full rule is `shared/credential_rules.py` | **generate your own development secrets** | — |
Never reuse or request the old `SESSION_SECRET` / `PII_ENCRYPTION_KEY` (treated as exposed; rotation is OWNER-DEFERRED). `.env` is not in this repository and the guard (`.gitignore`, `.pre-commit-config.yaml`, `agent/tools/precommit_guard.py`) refuses to commit it. Tests refuse to open the project-root `.env`.

---
## F. Security and privacy requirements
| Control | What actually exists | Evidence | Limit |
|---|---|---|---|
| Encryption at rest | AES-256-GCM sealed buffer + backups; DPAPI-wrapped, versioned key; per-seal random nonce | `test_n4_*` (tamper at 5 positions, wrong key, context binding, rotation); installed: OWNER-REPORTED | plaintext of **earlier builds'** backups stays on an upgraded profile until deleted; the live database is plaintext in process memory; DPAPI protects against other accounts, not against malware running as the same user |
| Access control | folder DACL protected and user-only | `test_n4_primitives.py`; `D5` in `installed_checks.ps1` OWNER-REPORTED | best effort; a refusal is reported, the data is encrypted anyway |
| Program integrity | signed manifest (ECDSA P-256, development key) verified at every start; any changed/missing/unlisted `.exe/.dll/.pyd` ⇒ refuse | `test_n5_integrity.py`; tamper on scratch copies at build; installed tamper OWNER-REPORTED | **not Authenticode** (owner-deferred); an attacker who can replace the executable can replace the check; unlisted non-code files are not refused |
| Logging / support export | sanitised (no user name, no full path, one line), SHA-256 hash-chained, 1 MB × 3; support file re-sanitised, no database content | `test_logsafe.py`, `test_n6_final_checks.py` (no key label reaches log or support text) | a chained log detects edits, it does not prevent them |
| Keyboard-capture privacy | no character is ever derived: the hook turns a key into a class label at the event; pynput's translation step is never reached; protected-context pause for Win32 password edits, known password managers, Windows credential prompts | `test_keyboard_privacy.py`, `test_protected_context.py`, `test_n6_final_checks.py` (real off-screen EDIT control) | **not detected:** browser, UWP/WinUI, WPF/Qt/Electron/Java password fields, private windows, web banking; a **250 ms** poll window; a Win32 call that *returns failure* leaves the context unknown = not paused (pinned); real desktop OPEN |
| Session controls | nothing records until Start Session; Pause removes the hooks; consent re-checked every 5 s and at every epoch | `test_session_actions.py`, `test_n7_*` | — |
| Withdrawal / deletion / retention | section C.6 | `test_o5_*`, `test_n1_*`; installed uninstall prompt OWNER-REPORTED | server-side deletion is the backend's job; the start-up entry is not removed by a withdrawal |
| Input validation | bounds CHECKs + quarantine; password ≥ 15 characters AND a number AND a symbol, ≤ 256, no invisible characters, no name/e-mail inside (restored 2026-10-23; `shared/credential_rules.py`); three recovery questions with the answer rules in the same module; 18+ | `test_epoch.py`, `test_credential_rules.py`, `test_stage42_*`, `server/tests/test_recovery_core.py` | client-side only; **N8 OPEN** (departure from P06) |
| Failure handling | fail-closed on buffer/key/integrity errors; thread errors logged | `test_n4_*`, `test_n1_n4_failure_paths.py` | — |
**Operational precautions:** synthetic data only; dedicated Windows account or VM; installer by direct transfer; press Pause before typing a password outside a Win32 password box; do not install over an account holding data you care about.

---
## G. Backend integration and developer setup
**Tools (as built):** Windows 10/11 · Python **3.14.0** · hash-locked requirements — `requirements.lock` (runtime), `requirements-dev.lock` (tests), `requirements-build.lock` (PyInstaller 6.22.3, only to build) · Inno Setup 6 (only to build the installer) · Docker (only for Postgres).
| Step | Command (from the repository root) | Status |
|---|---|---|
| clean test environment | `python -m pip install --require-hashes --target deps -r requirements-dev.lock` (the 16 locked packages go into `deps\`; **avoid a `python -m venv` for the full suite** — see "Common errors") | **verified** this pass: exit 0 (a venv install from the same lock also works, exit 0) |
| run the tests | `set PYTHONPATH=deps;agent\tools` · `python -s -B -m pytest agent/tests server/tests -q -p no:cacheprovider -p nohook_plugin` (use throw-away `HOME`, `USERPROFILE` and `LOCALAPPDATA` folders; **never plain `pytest`** — it installs real keyboard/mouse hooks) | **verified** — 2,389 passed, 0 failed, 59 skipped on a clean copy of this tree (section H) |
| database | `set POSTGRES_PASSWORD=<your dev value>` · `docker compose up -d postgres` | `docker compose config` **verified** (guard works); `up` **not run** (no server code to use it) |
| server migrations | none exist (`server/alembic/` is empty) | — |
| run the client from source | `python agent\src\main.py` — **only on a dedicated account**: starting a session installs real OS hooks | **not run** (policy P17) |
| read a sealed buffer | `python agent\tools\read_sealed_epochs.py` (as the account that ran GuardianX) | verified by `test_n6_final_checks.py` |
**Expected local behaviour:** tests pass (a handful skip with a stated reason, section H); the client creates `%USERPROFILE%\.guardianx` on first run and nothing in it is readable. **Verify setup:** the suite is green. **Building the installer is the owner's job, not yours:** `agent\tools\build_dev.py` needs Inno Setup 6, the locked build environment (`requirements-build.lock`) and the development manifest-signing key, which lives in the owner's Windows key store (the build refuses to run on a machine whose key store does not hold it); `package_check.py` needs that build environment too. `installed_checks.ps1` is for an installed build on a dedicated account.
**Common errors:** *"could not open saved data"* — the data came from another Windows account/computer or is damaged (nothing is changed); *"files did not pass the integrity check"* — a program file was edited, reinstall; *a test refuses `.env`* — by design; *two tests fail inside a `python -m venv`* (`test_single_instance.py::test_lock_is_released_by_the_kernel_when_the_holder_dies` and `test_phase8_perf_gate.py::test_real_psutil_self_test_on_a_sleeping_and_a_busy_child_is_never_official`) — on Windows a venv's `python.exe` is a launcher stub that starts the real interpreter as a child process (verified), so killing the spawned process or measuring its CPU does not reach the interpreter doing the work; not a GuardianX defect, both pass on the base interpreter — use the `--target` install above; *`skipped` in the summary* — run with `-rs`: three skips need the unlocked, test-only `cryptography` package (one of them skips the whole N5 launch-check module `test_n5_integrity.py`; `pip install cryptography` to run them), the rest need local history that is not in this repository (Build 4's archive, the UX artwork folder); *pytest freezes the keyboard* — you ran plain pytest, stop it and use the plugin.
**Avoiding real data:** the client and tests use synthetic values; the enrollment stub discards what is typed; never copy a real participant's folder into a development profile.

---
## H. Testing and acceptance criteria
**Locations:** `agent/tests/` and `server/tests/` (the latter: `test_recovery_core.py`, the recovery reference library) — feature maths (`test_epoch.py`, `test_keystrokes.py`, `test_integrity.py`), keyboard/N6 (`test_keyboard_privacy.py`, `test_protected_context.py`, `test_n6_final_checks.py`), storage/N4 (`test_n4_primitives.py`, `test_n4_sealed_store.py`, `test_buffer_*`), withdrawal/N1 (`test_o5_withdrawal_and_uninstall.py`, `test_n1_uninstall_offer.py`, `test_n1_n4_failure_paths.py`, `test_installer_script.py`), integrity/N5 (`test_n5_integrity.py`, `test_manifest_signing.py`, `test_package_check.py`), config/N2 (`test_config.py`, `test_precommit_guard.py`, `test_secrets_leak.py`), consent/N7 (`test_n7_consent_before_access.py`, `test_consent_gate.py`), log/N10 (`test_logsafe.py`, `test_lifecycle_diagnostics.py`), integrity facts/N9 (`test_n9_integrity_facts.py`).
**Actual results (rc.5 build 1, 2026-10-23).** Host, full no-hook suite (`agent/tests` + `server/tests`) on the final source: **2,460 passed, 0 failed, 4 skipped** in 359 s (the guard refused 0 opens of `.env`; the 4 skips are the real-Win32-password-control checks, blocked on the build machine by a stuck Windows text-input service — see `BUILD_REPORT_rc5_build1.md`). Clean copy of the handoff tree with only the hash-locked packages: **2,389 passed, 0 failed, 59 skipped** in 373 s. Mutation battery for the restored rules and the server core: **37 of 37 caught**. *Earlier (rc.4 build 3):* host 2,308 passed, 0 failed, 0 skipped; clean copy 2,237 passed, 0 failed, 55 skipped (3 skips need `cryptography` — they hide the N5 launch-check module and two cross-checks —, 47 need the UX artwork folder, 5 need Build 4's archive or rc.2 evidence). The same lock inside a `python -m venv` (measured on a trial copy, before three tests were added): 2,232 passed, **2 failed (launcher-stub artefacts, section G)**, 55 skipped. Mutation battery of that pass: 14/14 (`docs/security/history/FINAL_REPORT_20261022.md`).
**Fixtures and the synthetic-data policy.** Every test uses pytest temporary folders; `conftest.py` redirects HOME/USERPROFILE/log/registry/mutex names per test, stubs file dialogs and message boxes, and refuses any open of the project-root `.env`. `agent/tools/nohook_plugin.py` replaces pynput's listeners with inert ones; the only real OS interaction in the suite is Windows crypto/ACL on temporary folders and one **off-screen** test window that is never foreground and never receives input.
**Critical invariants (each pinned):** no character derived from a key; nothing recorded before consent + Start; bounds never clamped; unknown ≠ eligible; sealed file tamper ⇒ refuse, never overwrite; withdrawal destroys keys first and is finished after interruption; stale `.partial` key files do not block start; the program refuses any changed program file.
**Acceptance checks before a backend change counts as complete:** (1) the full suite is green in a clean tree and clean environment with no new skips; (2) a contract test exists for every field the server accepts, with the bounds from `feature_spec.yaml`; (3) the server applies the `training_eligible` rule (C.8-2) to uploaded fields and a test shows NULL facts are excluded; (4) idempotent ingest on `batch_id`; (5) no endpoint, log line or export carries keystroke content, titles, URLs or coordinates; (6) P14 Cyber Security review before merge.
**Outstanding Windows-specific checks (OPEN — MANUAL VERIFICATION REQUIRED):** keyboard in a real password field (`KEYBOARD_PROTECTED_FIELD_TEST.md`); in-place upgrade over an older build; Phase 0 (±5 %) and Phase 8 (overhead) gates for rc.4 (measured only on Build 4); installed checks for this exact build.

---
## I. Open decisions and ownership
| Decision | Impact | Who decides |
|---|---|---|
| Assign the Security & GRC Lead; confirm the internal-build position (`BUILD_AUTHORISATION_REQUEST_rc4.md` is REQUESTED — NOT APPROVED; no exception exists) | gate for any participant data | supervisors |
| **N8:** register a documented exception for the restored security questions and number-and-symbol rule, or reverse the decision (P06 forbids both; finding N8 OPEN) | gate for any participant data | owner · Security & GRC Lead |
| Rulings Q1–Q6 on the keyboard design (class labels satisfy P15? lists of protected programs; browser password fields via UI Automation?) | N6 closure | Security & GRC Lead |
| Retention and deletion periods (backups 30 days *(proposed)*, server logs 12 months *(proposed)*) | P05 | supervisors / Data Protection Lead |
| ROPA per field; ethics approval; signed consent forms; approved agreement text; Tech Support contact route | N7, N15, N16, N3 | study team / ethics committee / DPL |
| Server design review (B-1) before implementation | N11 | Security & GRC Lead + backend team |
| Fairness review of excluding accessibility-tool input (Q11) | training-set composition | study-procedure stage |
**OWNER-DEFERRED (decided, not open):** installer code signing; the 500 ms clock tolerance stays provisional (no calibration, no one-hour drift run); secret rotation (`SESSION_SECRET`, `PII_ENCRYPTION_KEY`). Proposed owners and dates for every finding: `docs/security/FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md`.

---
## J. Change and release process
- **Review:** policy P14 — a Cyber Security review before any merge into the shared repository; no builds or installers in a repository; secret scanning and push protection on; the pre-commit guard installed per clone. The tree is published in the owner's existing private repository (branch `docs/organize-data-collection-system`, folder `Data Collection System/`); the commit that carries a build's source is named in the primary artifact, section 11 (`docs/GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html`).
- **Protected files** (change only with the owner's authorisation and a re-baseline): `agent/src/features/epoch.py`, `shared/feature_spec.yaml`, `agent/tools/phase1_profile.py`, `phase0_sensor_validation.py`, `phase8_perf_gate.py`, `agent/tests/test_phase8_perf_gate.py`; `hooks/keyboard.py` was edited once under owner approval (O-1).
- **Versioning:** the version is `#define MyAppVersion` in `agent/installer/installer.iss` (with `version_info.txt`); each build is `release/<version>.build<N>`, never overwritten; `BUILD_IDENTITY.txt` carries the installer and signed-manifest hashes; `agent/tools/build_dev.py` is the only build entry point.
- **Compatibility rules:** schema changes are additive and idempotent (bump `BUFFER_SCHEMA_VERSION` for anything else); a new consent version forces re-consent; a change to `feature_spec.yaml` bounds or the 60-second epoch must be mirrored in the server in the same release; the `training_eligible` rule is shared by client and server.
- **Incompatible changes that need coordination:** feature set or bounds; epoch length; consent/agreement version; any new field in the upload payload; the eligibility rule; the sealed-file header (`GXSB` format byte).
- **Validate a change against the package:** full suite (clean tree, clean environment) → `package_check.py` on a build → `installed_checks.ps1` bound to the build (`I6`) on a dedicated account → the keyboard test when hooks, the queue or protected-context rules change.
