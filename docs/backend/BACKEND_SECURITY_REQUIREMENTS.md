# GuardianX backend — security requirements (PROPOSED — awaiting review by the Security & GRC Lead)

*Draft 2026-10-21, security remediation session (finding N11; Policy Set v1.1 P02, P03, P04, P06, P07, P08, P09, P12, P15, P18). **No server exists** (`server/` holds empty package files; `docker-compose.yml` starts Postgres only). Nothing here is implemented, tested or approved. Where `build_spec.html` (the pre-v1.1 server design) disagrees, this document follows the policy and lists the correction in section 9; `build_spec.html` itself is not edited here. The earlier backend guide `.claude/security/reference/guardianx_backend_guide_PRE_V1.1_DRAFT.html` predates v1.1 and is not reused.*

Requirement language follows the policy: **SHALL** = mandatory; values marked *(proposed)* are pending supervisor confirmation.

## 1. What the client does today (implemented, source-verified 2026-10-21)
- No network code at all (0 network imports in `agent/src`; test `test_n14_build_hygiene.py`). Enrollment uses `DevStubEnrollmentClient`, which sends nothing and discards the name, age, work field, email and password (`agent/src/sync/enroll_client.py`).
- The client collects: full name, age (18–100), work background (one of 30 identifiers), email, password (≥ 15 characters, ≥ 64 accepted, no composition rules — N8). It **no longer** collects security questions (N8).
- Device identifier: 64 hex characters, **random** (256 bits), stored in the participant's buffer at the first consent-gated write (N12). It is not hardware-derived.
- Consent: version `2026-10-21.v5` of an **unapproved illustrative draft**; the local record is a technical gate only (P04). Consent is verified before the buffer is upgraded or written, and a session stops when it becomes invalid (N7).
- Telemetry: one aggregated row per minute (12 features, Build Spec §06; `shared/feature_spec.yaml`), held locally; raw input events never leave memory (P03).

## 2. Enrollment and eligibility
1. The server SHALL enforce **age ≥ 18** with the same rule as the client (P04); the spec's 10–100 range is withdrawn (section 9).
2. Every field stored SHALL have a stated purpose in the ROPA (P02). Until the Data Protection Lead records purposes, the proposal is: email (account recovery contact), age (eligibility only — consider storing `is_18_or_over` instead of the number, N15), work background (stratification, only if the ROPA says so); full name only if the ROPA gives a purpose, otherwise not collected (N15 — owner decision O-5).
3. Identity fields SHALL live only in the separate identity store with separate credentials; feature data is keyed by a **random** pseudonymous ID (P03). The device ID SHALL NOT be used as the participant ID.
4. Enrollment SHALL require evidence that ethics approval and the signed written consent exist (P04); the client's local agreement record is not that evidence.
5. Enrollment SHALL be idempotent on the client's idempotency key (`derive_idempotency_key(device_id, install_id)`), and responses SHALL NOT reveal whether an email is already enrolled (P06).

## 3. Authentication and credentials (P06)
1. Passwords: Argon2id, unique random salt ≥ 16 bytes, **server-side pepper** held in a secrets manager / OS key store, never in the database (P06, P08). bcrypt ≥ 12 only as a documented fallback.
2. Length ≥ 15 when used alone (≥ 8 only with a second factor); ≥ 64 accepted; **no composition rules**; **reject passwords on a breached-password list** (the offline client cannot do this — it is a server duty).
3. **No security questions or other knowledge-based authentication.** Recovery = single-use, hashed recovery codes **plus** a bound second authenticator (passkey or TOTP).
4. Session/API tokens ≥ 128 bits of randomness; stored **hashed** with expiry and revocation; rotated at login and step-up; sent only in `Secure; HttpOnly; SameSite` cookies (browser) — for the agent, see section 5.
5. Sessions expire after 1 h inactivity and 24 h overall; sensitive operations re-authenticate after 15 min inactivity.
6. Failures return **identical responses** whether or not the account exists; throttling is risk-based per account and per source address and **SHALL NOT allow permanent lockout by a third party** (the spec's `hard_locked` is withdrawn); administrators use MFA.

## 4. Consent, withdrawal, retention and deletion (P02, P04, P05)
1. Consent records server-side reference the signed form held by the study team; separate opt-ins (behavioural, voice, shared dataset).
2. Withdrawal possible at any time; deletion within 30 days *(proposed)*; every request logged and answered (P02).
3. Deletion SHALL reach the database, its backups, logs and any team copies; disposal by crypto-shredding or secure deletion; every disposal logged (P05). The client's uninstaller already offers local deletion (N1); server-side deletion is the backend's.
4. Retention per the P05 table *(proposed)*: identity mapping destroyed at project close; features until thesis defence + 12 months unless dataset consent.

## 5. Telemetry ingest (P08, P09, P15, P18)
1. Transport: TLS 1.3 (1.2 minimum), full certificate validation; **mutual TLS** agent ↔ backend (P08).
2. Each batch SHALL be signed with a **device-bound key** and carry a sequence number and timestamp; the server SHALL reject replayed or out-of-window batches (P15). (The agent has no device key yet; generating and protecting it with DPAPI is client work that depends on O-7.)
3. Rows flagged as injected input, settings-hash mismatch or clock disagreement (N9, once O-1 permits the client change) SHALL be **excluded from training** (P09); `sensor_integrity_flag` rows are kept and flagged, never silently corrected.
4. Request size limits and per-client rate limits (P18).

## 6. Access control and audit (P07, P12)
1. Roles as P07 lists; only the Data Protection Lead reads the identity mapping; object-level authorisation on every route; per-service database roles.
2. Logs: authentication events, step-ups, admin actions and every access to Restricted data; **no** passwords, tokens, keys, raw input, feature vectors, user names, full paths or command-line values; hash-chained; rotated; reviewed weekly during experiments; retained 12 months *(proposed)*.
3. `GET /admin/api/participants/{id}/identity` SHALL write a `view_pii` audit row (CLAUDE.md) — kept.

## 7. Error handling and fail-safe (P18)
Errors return no stack traces or internal identifiers; fail closed on authentication and authorisation errors; encrypted daily backups with a restore test at each phase gate.

## 8. Infrastructure (P08, P14)
Secrets in a secrets manager; development databases on localhost only with development-only credentials (client repo: compose fixed, N14); repositories private with secret scanning and push protection; dependencies hash-pinned with an SBOM per release.

## 9. Corrections to `build_spec.html` (pre-v1.1) — dated 2026-10-21, proposed
| Spec item | Correction | Policy |
|---|---|---|
| `participants.age CHECK (age BETWEEN 10 AND 100)` | 18 or over on both client and server | P04 |
| `/v1/security-questions/setup`, `/v1/security-questions/verify`, `/v1/password-reset` via security answers, admin `reset-security-questions` | withdrawn; recovery codes + passkey/TOTP | P06 |
| `login_lockouts.hard_locked` (administrator release) | withdrawn; risk-based throttling without permanent lockout | P06 |
| `device_id = HMAC-SHA256(salt, MachineGuid)` | random device ID (client already changed, N12) | P03 |
| ingest authentication without batch signatures / mTLS | signed batches with sequence numbers; mutual TLS | P08, P15 |

## Amendment 2026-10-23 — password rule and recovery questions (owner directive R1/R2)
**This is an owner-directed departure from Policy P06 / NIST SP 800-63B-4, not a fix:** security questions are weak authentication (guessable or discoverable), finding N8 is OPEN, and no exception is registered (the Security & GRC Lead role is unassigned).
1. §3 item 2 (length ≥ 15, no composition rules) is superseded: the server SHALL require ≥ 15 characters AND a number AND a symbol, ≤ 256 characters accepted (≥ 64 as P06 requires), no control / invisible characters, and no word of the participant's name or e-mail — **by calling the same function the client calls** (`shared/credential_rules.py`; vectors in `shared/credential_vectors.json`). The breached-password list remains the server's duty.
2. §3 item 3 ("no security questions") is superseded by the owner's decision, with these controls: answers normalised once (`normalise_answer`) and stored only as peppered Argon2id hashes (RFC 9106 low-memory profile or stronger, parameters inside the hash, re-hash on use when raised); question text encrypted at rest; all three answers checked every time; identical failure for unknown account / no questions / wrong answer; per-e-mail throttling with a capped, doubling cooldown and **no permanent lock-out** (the spec's `hard_locked` stays withdrawn — finding N11); a single-use, 10-minute, SHA-256-at-rest reset grant that only sets a new password and ends all earlier sessions; no answer, password, grant, pepper or e-mail in any log or response; the pepper comes from the secrets manager, never from `.env` or the database.
3. The Security & GRC Lead SHALL record a documented exception for this departure before any participant data is collected; none exists.
4. A per-address limiter and monitoring on the verify endpoint are the API layer's job: an attacker who keeps trying after every cooldown can keep a victim's *recovery* (not sign-in) blocked.
