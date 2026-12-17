# GuardianX — API endpoint matrix (PROPOSED — awaiting review by the Security & GRC Lead)

*Draft 2026-10-21 (finding N11). **No endpoint is implemented**: the client is offline (`DevStubEnrollmentClient` makes no call) and `server/` is empty. "Spec" = `build_spec.html` §03–§05 (pre-v1.1). "Status" says what the policy does to each spec endpoint. Every row is **proposed**; none is approved. Requirements referenced: `BACKEND_SECURITY_REQUIREMENTS.md`.*

| # | Method & path | Origin | Status | Caller | Auth | Notes (policy) |
|---|---|---|---|---|---|---|
| 1 | `POST /v1/enroll` | spec | **kept, changed** | agent | mTLS + enrollment proof | 18+ enforced server-side (P04); fields only with a ROPA purpose (P02/N15); no `security_questions`; idempotency key honoured; identical response for existing email (P06) |
| 2 | `POST /v1/login` | spec | **kept, changed** | agent / participant | password (+2FA) | Argon2id + pepper; identical failures; risk-based throttling, no permanent lock (P06) |
| 3 | `POST /v1/security-questions/setup` | spec | **withdrawn** | — | — | knowledge-based authentication SHALL NOT be used (P06) |
| 4 | `POST /v1/security-questions/verify` | spec | **withdrawn** | — | — | as above |
| 5 | `POST /v1/password-reset` | spec | **replaced** by #12/#13 | — | — | recovery codes + passkey/TOTP (P06) |
| 6 | `POST /v1/sessions/start` | spec | **kept, changed** | agent | session token (hashed at rest, ≥128 bits) | requires valid consent record server-side (P04) |
| 7 | `POST /v1/sessions/{id}/end` | spec | kept | agent | session token | object-level authorisation (P07) |
| 8 | `POST /v1/ingest/batch` | spec | **kept, changed** | agent | mTLS + device-bound batch signature | sequence number + timestamp; replay / out-of-window rejection (P15); flagged minutes stored but excluded from training (P09); size and rate limits (P18) |
| 9 | `POST /v1/consent/withdraw` | **new** | proposed | participant | authenticated | withdrawal at any time; deletion within 30 days *(proposed)*; logged (P02/P04/P05) |
| 10 | `POST /v1/data/erase` | **new** | proposed | participant / DPL | authenticated + step-up | erasure reaching DB, backups, logs, team copies; disposal logged (P05) |
| 11 | `GET /v1/data/export` | **new** | proposed | participant | authenticated + step-up | data-subject access (P02) |
| 12 | `POST /v1/recovery/codes` | **new** | proposed | participant | authenticated + step-up | single-use hashed codes (P06) |
| 13 | `POST /v1/recovery/verify` | **new** | proposed | participant | recovery code + passkey/TOTP | identical failures (P06) |
| 14 | `POST /admin/login` | spec | kept, changed | admin | password + **MFA** | P06/P07 |
| 15 | `GET /admin/api/participants` | spec | kept | admin (role) | admin session | pseudonymous IDs only (P07) |
| 16 | `GET /admin/api/participants/{id}/identity` | spec | kept | **Data Protection Lead only** | admin session + MFA | `view_pii` audit row (P07, P12) |
| 17 | `POST /admin/api/participants/{id}/delete` | spec | kept, changed | DPL | admin session + MFA | reaches backups/logs; disposal logged (P05) |
| 18 | `POST /admin/api/participants/{id}/reset-security-questions` | spec | **withdrawn** | — | — | P06 |
| 19 | `GET /admin/api/sessions/{id}/epochs`, `/admin/api/export`, analytics, live | spec | kept, changed | analyst roles | admin session | no identity join; exports exclude flagged minutes from training sets (P09); bulk-read alerts (P12) |

## Amendment 2026-10-23 — recovery-question endpoints RESTORED as PROPOSED (owner directive R2)
**This is an owner-directed departure from Policy P06 / NIST SP 800-63B-4, not a fix:** security questions are weak authentication (guessable or discoverable), finding N8 is OPEN, and no exception is registered (the Security & GRC Lead role is unassigned). Rows 3, 4, 5 and 18 above say "withdrawn" or "replaced"; for the questions-based flow they are superseded by this table. Recovery codes + passkey/TOTP (rows 12 and 13) remain the recommended path and may run beside it. **Every row is PROPOSED — awaiting review by the Security & GRC Lead.**

| # | Endpoint | Auth | Contract (see `server/app/services/recovery.py`) |
|---|---|---|---|
| 3 | `POST /v1/security-questions/setup` | ingest token | three `{question, answer}` pairs; answers normalised (`normalise_answer`) then Argon2id+pepper; **409** when the participant already has questions; **422** with per-field problem codes (never an answer) for short, repeated, personal or in-question answers |
| 4 | `POST /v1/security-questions/verify` | ingest token **or** e-mail + all three answers (reset) | all three answers are always checked (no early exit); **one** generic failure for wrong answer / unknown e-mail / no questions on file, equal in time (decoy verification); throttled per e-mail key with a cooldown that doubles per exhausted round, capped at 24 h, **never permanent** (replaces `hard_locked`); a refused try is not counted; success returns a single-use, 10-minute reset grant |
| 5 | `POST /v1/password-reset` | reset grant | grant + new password; the new password must pass `shared/credential_rules.password_problem` with the participant's name and e-mail; success hashes it, bumps the account's `token_epoch` (all earlier tokens stop working), burns the grant, clears the throttle; five weak tries burn the grant; unknown / expired / used / replaced grants answer identically |
| 18 | `POST /admin/api/participants/{id}/reset-security-questions` | super_admin | writes the audit row FIRST, then deletes the questions, burns grants and clears the throttle; the only way to set new questions |
