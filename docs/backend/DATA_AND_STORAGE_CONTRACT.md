# GuardianX — data and storage contract (client as implemented; server PROPOSED)

*Draft 2026-10-21, security remediation session. Section A describes the client source as it stands after this session's changes (verified by reading the code and by the tests named). Section B is proposed, awaiting the Security & GRC Lead and the Data Protection Lead.*

## A. Client (implemented)
**Location.** `%USERPROFILE%\.guardianx\` holds, and only holds: `epochs.sqlite` (+ SQLite `-wal`/`-shm` while open), pre-update backups `epochs.sqlite.pre-v1-backup-<UTC>.sqlite`, `agent.log` (+ `agent.log.1`, `agent.log.2`). Deleting the folder (offered by the uninstaller, N1) reaches all of them.

**Buffer schema version 1** (`agent/src/buffer/sqlite_store.py`): tables `epochs`, `rejected_epochs` (quarantined out-of-bounds rows, kept whole as evidence), `client_state` (key/value: `enrollment`, consent facts `consent_version` / `consent_agreed_at` / `consent_install_id`, setup flags, sign-in choice, and since N12 `device_id`), `local_sessions` (created at the first Start); readable views `epochs_readable`, `rejected_epochs_readable`, `local_sessions_readable` (approved database design: `typing_error_rate` four-decimal ratio, `typing_error_pct` numeric, no text-percentage column).

**The 12 features** (`shared/feature_spec.yaml`, the single source of truth): click_rate_single, click_rate_double, scroll_px_s, typing_wpm (0–220), typing_error_rate (0–1), active_time_s (0–60), ram_pct (nullable, 0–100), app_category (enum), app_state (enum), keyboard_latency_ms (nullable), mouse_idle_s (0–60), heatmap_grid (10 × 10 sparse map). Out-of-bounds values are quarantined, never clamped. `sensor_integrity_flag` + `integrity_reasons` record measurement failure.

**What is never stored:** typed characters, pointer paths, exact click coordinates, window titles, file names, URLs, screen content, audio (P03). The typed character still exists in memory between the hook and the feature code (N6; class-at-the-hook change needs owner authorisation O-1).

**Order of access (N7).** At start the stored agreement is read through a read-only probe; only a valid agreement lets the buffer be upgraded or written; otherwise only `client_state` is reachable until the participant agrees again, after which the deferred upgrade runs once (`AppShell.authorize_home`). A session stops, and nothing more is written, as soon as the agreement stops being valid.

**At rest.** NOT encrypted yet. AES-256-GCM (Windows CNG), DPAPI key wrapping and a user-only DACL exist as tested primitives (`agent/src/platform/cng_aead.py`, `dpapi.py`, `folder_acl.py`); how the approved readable database coexists with encryption is owner decision **O-7** (options below), so N4 stays open.

**Log** (N10): sanitised (no user name, no full folder path, one line per record), SHA-256 hash-chained, 1 MB × 3 rotation.

**Identifiers:** device ID random 256-bit (N12); installation marker written by Setup (consent binding).

### Options for O-7 (design only; not decided)
| Option | What stays readable | Cost / risk |
|---|---|---|
| 1. Whole-file envelope: buffer decrypted into memory (`sqlite3` deserialize), written back sealed after each commit | nothing on disk; an in-app or CLI export produces a readable copy on the participant's own account | crash durability of WAL lost unless a sealed journal is designed; rewrite cost grows with the buffer; migration code must change |
| 2. Field-level: feature columns sealed per row, schema and timestamps plaintext | table structure; values only via an export | readable views no longer show values; CHECK constraints cannot run on sealed values |
| 3. Encrypted export only (buffer plaintext under user-only ACL) | everything, to the account | does **not** meet P08/P15 (database encrypted at rest) — would need a registered exception from the Security & GRC Lead |
Backups follow the same choice; P05's 30-day *(proposed)* backup deletion rule is part of O-7.

## B. Server (PROPOSED — awaiting review)
Feature rows keyed by a random pseudonymous participant ID; identity mapping in a separate database with separate credentials (P03); flagged minutes excluded from training exports (P09); retention per P05 *(proposed)*; daily encrypted backups with restore tests (P18). Field list and purposes per the ROPA (P02, N15). See `BACKEND_SECURITY_REQUIREMENTS.md` and `API_ENDPOINT_MATRIX.md`.

## Amendment 2026-10-21 (continuation; owner decisions O-1, O-5, O-7) — section A updated; earlier text kept above
- **At rest: now encrypted (source-level).** The shipped entry point (`main.SEAL_BUFFER = True`) keeps the buffer in `epochs.gxdb`, sealed with AES-256-GCM (Windows CNG) under a DPAPI-wrapped, versioned data key (`keys/data_key.v<N>.json`); the format, AAD binding, rotation, retention and failure behaviour are documented in `agent/src/buffer/sealed_store.py`. The O-7 options table above is superseded by the owner's chosen direction (option 1, whole-database envelope). A plaintext `epochs.sqlite` from an earlier build is converted after a verified sealed copy; earlier plaintext backups are left untouched. Readable copy: an explicit, participant-requested export (`SealedEpochStore.export_plaintext`) — no UI control yet.
- **Backups:** sealed only; one operational copy per UTC day, 7-day rolling retention; pre-upgrade copies kept until the upgrade is verified and 7 days have passed; never pruned after a failed migration.
- **Keyboard (N6):** the hook now enqueues only a key's kind (`letter#<press id>`, `digit#…`, named non-character keys) — no character is derived; collection pauses in recognised protected contexts (Win32 password boxes, password managers, credential prompts; browser password boxes and private windows NOT recognised).
- **Integrity facts (N9):** five nullable columns on both epoch tables — `injected_event_count`, `clock_drift_ms`, `clock_flag`, `protected_pause_ms`, `settings_hash` — plus `measurement_settings` (hash → canonical JSON) and the view `epochs_integrity_readable.training_eligible`. Added only to buffers at the current schema version; NULL means not measured.
- **Withdrawal (N1):** Settings › Withdraw and delete removes the keys first, then the whole folder, and records the disposal outside it.
- **Not verified:** none of this has run in an installed build or on a real desktop (no safe test environment: the VM was cancelled, no dedicated account exists).

## Amendment 2026-10-22 (owner decisions Q7–Q11, startup behaviour) — governs where it differs
- **Q7:** injected-input, clock and pause facts live in their dedicated columns only; they do **not** raise `sensor_integrity_flag`.
- **Q8:** `epochs_integrity_readable.training_eligible` is `1` only when all four facts are measured and clean (`sensor_integrity_flag = 0`, `injected_event_count = 0`, `clock_flag = 0`, `protected_pause_ms = 0`) and `0` in every other case — **including unknown (any fact NULL)**. The view keeps the same column set; the NULL facts stay visible in the other columns, so "unknown" can still be told apart from "disqualified". The view is dropped and re-created on every open so older definitions cannot persist.
- **Q9:** accepted — Shift/Ctrl released before the character key now pairs normally (no orphan key-up, epoch not flagged).
- **Q10:** the clock tolerance is **500 ms, provisional**; it is part of `measurement_settings` (hash-bound), has **not** been empirically validated, and calibration is deferred.
- **Q11:** input injected by accessibility tools (on-screen keyboard, dictation, remapping, password-manager auto-type) is flagged and excluded like any injected input; the fairness review of that exclusion is deferred to the study-procedure stage and is **not** resolved.
- **Startup:** the Windows sign-in entry (HKCU Run) starts the application with no arguments; the window opens and **no session starts** until the participant presses Start Session.

## Amendment 2026-10-23 (rc.5)
- **Recovery answers are never stored on the device, in any form** (not plaintext, not hashed, not in the sealed buffer, the log or a support file). The three questions and answers exist only in the setup draft in memory, are wiped from the Tk variables when their screen is left, and are cleared when the enroll call returns a result. The sealed buffer's schema is unchanged by this release (buffer schema version 1).
- The setup draft holds the password, the confirmation and the answers only until Confirm returns; the enrollment stub discards them.
- A profile that has already finished setup is never asked the questions again.
