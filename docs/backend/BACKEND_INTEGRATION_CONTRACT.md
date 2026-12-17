# GuardianX — client ↔ backend integration contract (DRAFT, 2026-10-21)

Legend: **[IMPLEMENTED]** in the client source today · **[STUB]** present but does nothing real · **[PROPOSED]** server-side, awaiting the Security & GRC Lead's review — nothing proposed exists.

## 1. Transport
- **[IMPLEMENTED]** none: `agent/src` imports no network module (`test_n14_build_hygiene.py`, `test_phase5_agreement.py` source scans). Nothing leaves the device (P16 met).
- **[PROPOSED]** TLS 1.3 (1.2 minimum) with mutual TLS, device-bound batch signatures, sequence numbers and timestamps; replay and out-of-window rejection (P08, P15).

## 2. Enrollment
- **[STUB]** `DevStubEnrollmentClient.enroll(payload)` (`agent/src/sync/enroll_client.py`) reads only `device_id`, discards everything else, sends nothing.
- **[IMPLEMENTED]** payload the client builds (`enrollment_controller.py`): `full_name`, `age`, `work_field` (one of 30 identifiers), `email`, `password`, `consent_version` (`2026-10-21.v6`), `device_id` (random 64 hex), `idempotency_key` (from device + installation). **No `security_questions`** (N8).
- **[PROPOSED]** `POST /v1/enroll` per `API_ENDPOINT_MATRIX.md` #1; field set subject to the ROPA (N15).

## 3. Consent and eligibility
- **[IMPLEMENTED]** local technical gate: `consent_version`, `consent_agreed_at`, `consent_install_id` in `client_state`; verified (read-only) before the buffer is upgraded or written; session stops when it lapses (N7). 18+ enforced (age 18–100).
- **[PROPOSED]** server verifies the signed written consent held by the study team (P04); same 18+ rule.

## 4. Sessions and telemetry
- **[IMPLEMENTED]** local sessions table; one epoch row per minute with the 12 features plus `sensor_integrity_flag`, `integrity_reasons`, and (N9) `injected_event_count`, `clock_drift_ms`, `clock_flag`, `protected_pause_ms`, `settings_hash`; `measurement_settings` table (hash → canonical JSON); `epochs_integrity_readable.training_eligible`.
- **[PROPOSED]** `POST /v1/sessions/start`, `/end`, `/v1/ingest/batch` (#6–#8). Flagged minutes stored but excluded from training (P09). **Owner decision Q8 (2026-10-22): a row whose integrity facts were not measured (NULL — e.g. every row written before the N9 columns existed) is *unknown* and is excluded; the client view `epochs_integrity_readable.training_eligible` is `1` only when every fact is measured and clean, and `0` otherwise, including unknown.** The server must apply the same rule from the uploaded fields.

## 5. Withdrawal, retention, deletion
- **[IMPLEMENTED]** in-app Withdraw and delete (local data only; keys destroyed first); uninstall deletion offer; local disposal record; sealed backups with 7-day retention.
- **[PROPOSED]** `POST /v1/consent/withdraw`, `POST /v1/data/erase`, `GET /v1/data/export` (#9–#11); deletion reaching server backups, logs and team copies (P05).

## 6. Authentication and recovery
- **[IMPLEMENTED]** client password rule only (≥15, ≥64 accepted, no composition); the password is discarded by the stub.
- **[PROPOSED]** Argon2id + pepper, breached-password rejection, recovery codes + passkey/TOTP, identical failures, no permanent lockout, hashed ≥128-bit tokens (P06; `BACKEND_SECURITY_REQUIREMENTS.md` §3).

## 7. Errors
- **[IMPLEMENTED]** the client's logs are sanitised and chained; a support file is produced only on the participant's request.
- **[PROPOSED]** server errors without internal detail; identical authentication failures (P06, P12, P18).

## Amendment 2026-10-22
- **Eligibility (Q8):** treat `training_eligible = 0` as "do not train", which includes rows with unmeasured (NULL) integrity facts. See `DATA_AND_STORAGE_CONTRACT.md`.
- **Startup:** a Windows sign-in launch opens the application window and starts nothing; a session starts only when the participant presses Start Session (so the server never receives telemetry the participant did not start).
- **Clock tolerance:** 500 ms provisional (`measurement_settings.clock_drift_tolerance_ms`); the server must accept any value that arrives with its `settings_hash` and not hard-code 500.

## Amendment 2026-10-23 (owner directive R1/R2; where this contradicts the statements above it, this wins)
**This is an owner-directed departure from Policy P06 / NIST SP 800-63B-4, not a fix:** security questions are weak authentication (guessable or discoverable), finding N8 is OPEN, and no exception is registered (the Security & GRC Lead role is unassigned).
- **[IMPLEMENTED] enrollment payload (rc.5)** now ALSO carries `security_questions`: exactly three `{"question": <text, trimmed>, "answer": <as typed, not trimmed>}` pairs, in the order the participant wrote them (questions are participant-written free text; answers are shown unmasked on that screen). `consent_version` is `2026-10-23.v7`. The client never hashes or stores the answers: they live in memory only and are cleared when the enroll call returns a result. The development stub discards them.
- **[IMPLEMENTED] password rule.** The client requires at least 15 characters AND a number (0–9) AND a symbol, plus: at most 256 characters, no control / invisible / odd-whitespace character, and no word of the participant's name or e-mail inside it. All of it is judged on the NFKC form. **The server MUST apply the same rule with the same function** — `shared/credential_rules.py` (`password_problem`), checked against `shared/credential_vectors.json` — and hash the NFKC form (Argon2id + pepper).
- **[PROPOSED] answers.** The server MUST normalise each answer with `normalise_answer` (NFKC, casefold, every whitespace character removed — what the setup screen has always promised: capitals and spaces do not matter) before hashing and before verifying, hash with Argon2id and a pepper held outside the database, and store only the hashes (question text encrypted at rest). Hashing the raw text or normalising differently would make a correct answer fail.
- **[REFERENCE CORE, tested, not a running server]** `server/app/services/{credentials,lockouts,recovery,memory_store}.py` implement hashing, throttling and the setup / verify / reset workflow behind injected store, hasher, clock and pepper; `server/tests/test_recovery_core.py` (67 tests) pins them. The backend team wires this behind the endpoints in `API_ENDPOINT_MATRIX.md`.
- **Journey that exists today:** setup screen 6 → enrollment payload → (stub). **Journey that does not exist yet:** challenge at session start, "forgot password", reset — they need the server and a sign-in screen, neither of which exists.
