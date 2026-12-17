# Procedure: replace `SESSION_SECRET` and `PII_ENCRYPTION_KEY` (finding N2) — NOT YET PERFORMED

**Status: DEFERRED — PROJECT SCOPE (owner decision 2026-10-22: out of scope for this remediation). NOT performed; nobody has rotated these; no AI session may do it.** The residual risk is unchanged: both values must be treated as exposed, must never be reused, and the backend team creates its own. Policy P08: a secret that appeared in a public repository "SHALL be treated as compromised and replaced within 24 hours". The older GitHub copy was public until 2026-10-21 and its contents were never scanned, so treat both values in the existing local `.env` as compromised.

**Who / where.** Platform Lead (the project owner until the role is assigned), on the machine that holds the backend development environment. Scope: **development** values only — no production or participant system exists. The desktop client never reads `.env` and the package excludes it, so this does not block the client build.

## Steps (the values must never be typed into a chat, a document, a ticket or a terminal that is logged)
1. Stop anything using the old values (the development server / compose stack).
2. Generate new values directly into a NEW file, without printing them. PowerShell, current folder, a file outside any repository:
   `python -c "import secrets,sys; sys.stdout.write('SESSION_SECRET=' + secrets.token_urlsafe(48) + '\nPII_ENCRYPTION_KEY=' + secrets.token_urlsafe(32) + '\n')" > $env:USERPROFILE\guardianx-dev-secrets.new`
   (check the key format the server expects in `docs/backend/BACKEND_SECURITY_REQUIREMENTS.md` before using it; a different format only changes the generator line).
3. Put the new values where the server reads them (a new local `.env` that is **never** committed: `.gitignore` and the pre-commit guard already refuse it). Move the old `.env` out of the project folder to a location you control, or delete it once step 5 confirms nothing needs it.
4. **Data encrypted under the old `PII_ENCRYPTION_KEY`:** any development rows the old key protected must be re-encrypted with a one-off script, or discarded if they are synthetic. Do not delete the old key until this is settled.
5. Restart the development stack and check that a login and a read still work.
6. Overwrite the temporary `guardianx-dev-secrets.new` and delete it.
7. In the (private) repository settings turn on **secret scanning and push protection**; screenshot the settings page.
8. Record below — the date, who, the environment, and "old values retired", **never the values**.

## Record (fill in when done)
| Item | Value |
|---|---|
| Rotation date | _not yet performed_ |
| Performed by (role) | |
| Environment | development |
| Old values retired / discarded | |
| Re-encryption or discard of data under the old key | |
| Secret scanning + push protection enabled (date, evidence file name) | |
