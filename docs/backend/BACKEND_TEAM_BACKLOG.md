# GuardianX — backend team backlog (DRAFT, 2026-10-21; every item PROPOSED, awaiting the Security & GRC Lead)

| # | Item | Policy / finding | Depends on |
|---|---|---|---|
| B-1 | Get the server design in `BACKEND_SECURITY_REQUIREMENTS.md` and `API_ENDPOINT_MATRIX.md` reviewed by the Security & GRC Lead (role holder to be confirmed, O-3) | N11, P01 | owner names the role |
| B-2 | Identity store separate from feature data, separate credentials; random pseudonymous participant ID | P03, P07 | B-1 |
| B-3 | Enrollment endpoint with 18+ rule, ROPA-justified fields only, idempotency, identical responses | P02, P04, P06; N15 | ROPA (DPL) |
| B-4 | Authentication: Argon2id + pepper (secrets manager), breached-password list, recovery codes + passkey/TOTP, session/token rules, risk-based throttling without permanent lockout, admin MFA | P06, P07, P08 | B-1 |
| B-5 | Ingest: mTLS, device-bound batch signatures (client key generation + DPAPI protection to be added in the client), sequence numbers, replay/window rejection, size and rate limits | P08, P15, P18 | B-1; client work item |
| B-6 | Training-export rule: exclude rows with injected input, clock flag, protected-pause time or sensor flag, **and rows whose integrity facts are NULL/unknown (owner decision Q8, 2026-10-22)** | P09 | — |
| B-7 | Withdrawal / erasure / export endpoints reaching backups, logs and team copies; disposal log | P02, P04, P05 | retention values (supervisors) |
| B-8 | Server logging: content rules, hash chain, rotation, weekly review, 12-month retention (proposed) | P12 | B-1 |
| B-9 | Encrypted daily backups with restore test at each phase gate | P18 | infrastructure |
| B-10 | Secret handling: replace the exposed `SESSION_SECRET` / `PII_ENCRYPTION_KEY` (owner/Platform Lead), secrets manager, private repository with secret scanning and push protection, CI with dependency audit and SBOM | P08, P13, P14; N2, N13 | owner |
| B-11 | Server tests SV1–SV12 (security team's guide) and the API Security Top 10 checks | P14 | X1–X9 / guide from the security team (O-10) |

**Amendment 2026-10-23 (owner directive):** B-4 now also covers recovery questions. Start from the tested reference core in `server/app/services/` (credentials, lockouts, recovery, memory_store) and port `server/tests/test_recovery_core.py` as the acceptance tests; apply `shared/credential_rules.py` to every password and answer and check the vectors in `shared/credential_vectors.json`. The restoration departs from P06: before participant data, the Security & GRC Lead registers a documented exception (none exists) or the owner reverses the decision (finding N8, OPEN).
