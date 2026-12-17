# Risk-acceptance register — GuardianX `0.3.0-rc.5` (2026-10-27)

*The exceptions register required by Policy P01 and section 4 of the Policy Set ("Exceptions must be requested in writing, approved by the Security & GRC Lead, time-limited and recorded in the exceptions register"). Each record below closes a finding on basis C3 in `FINDINGS_REGISTER_20261027.md`. Prepared by the Security & GRC Lead (Cyber Security team). Scope: a graduation project; development build, synthetic data only, no server.*

**Status of every record: ACCEPTED BY THE SECURITY & GRC LEAD — PENDING SUPERVISOR SIGN-OFF.** A record that the supervisor refuses is withdrawn and its finding reopens.

**Validity:** each record is valid until the earliest of (a) a participant release, (b) the review trigger it names, or (c) the end of the graduation project. None of them permits collecting data from real volunteers on its own; the participant-release gate in the findings register still applies.

## Summary

| Record | Finding | What is accepted | Policy departed from |
|---|---|---|---|
| RA-1 | N8 | Security questions and a composition rule for passwords | P06; NIST SP 800-63B-4 |
| RA-2 | N7 | Development and synthetic-data testing before ethics approval and signed consent | P04 |
| RA-3 | N2 | The two exposed development secrets are not rotated | P08 |
| RA-4 | N5 | Installer and executable are not Authenticode-signed | P08, P14, P15 |
| RA-5 | N6 | Password fields outside Win32 controls are not detected | P15 |
| RA-6 | N9 | Provisional clock tolerance; accessibility input excluded; sensor gates from Build 4 | P09, P10 |
| RA-7 | N11 | Server rules exist only as documents and a tested reference library | P04, P06 |
| RA-8 | N15 | Collected fields carry draft purposes only | P02 |
| RA-9 | V3 | A developer's user name stays in superseded history documents | P12, P14 |
| RA-10 | — | The installer and source zip are attached to a draft Release of the private repository | P17 |

---

## RA-1 — Security questions and password composition rule (N8)

- **Risk.** Security questions are weak authentication: answers can be guessed or found on social media. The number-and-symbol rule pushes people toward predictable passwords. Both depart from Policy P06 and NIST SP 800-63B-4 §3.1.1.2.
- **Why accepted.** The project lead decided on 2026-10-23 to keep participant-written recovery questions as part of the project's design. The client never checks them: it sends them to a development stub that discards them. No server or sign-in exists, so no account can be recovered with them today.
- **Compensating controls (verified in code).** Minimum 15 characters, at most 256. No name or e-mail inside the password. Answers of at least 4 characters, never the password, the name, the e-mail or part of the question. NFKC normalisation and invisible-character rejection. Server reference: Argon2id with a pepper of at least 32 bytes held outside the database, uniform failure responses, a cooldown that doubles up to 24 hours and is never permanent, and a single-use reset grant (`server/app/services/`).
- **Conditions.** (1) Answers are stored only as Argon2id hashes with the pepper, never in plain text or in logs. (2) Recovery always requires something else as well: a second factor or a supervised reset, never questions alone. (3) The server rejects passwords on a breached-password list (`BACKEND_SECURITY_REQUIREMENTS.md` §3). (4) Participants are told that the questions are a recovery aid only.
- **Review trigger.** Building the real server or sign-in journey; any account takeover; the project being used outside the graduation study.

## RA-2 — Development before ethics approval and signed consent (N7)

- **Risk.** Consent on the participant's computer is three local rows that anyone using the account can forge. The agreement is marked DRAFT — NOT APPROVED. No ethics approval, signed consent form, approved agreement or ROPA exists.
- **Why accepted.** Only development and synthetic-data testing by team members happen today. The program shows the draft banner, and the README forbids participant use.
- **Compensating controls (verified in code).** Consent is read without writing before any data is opened. A session stops when consent lapses. A new agreement version forces re-consent before the buffer is touched. The withdrawal check runs before data access.
- **Conditions.** (1) **No real volunteer installs or runs GuardianX** until ethics approval or exemption is granted, the agreement text is approved (including the shared-account notice, N16), and the signed consent form held by the study team is in place. (2) Team members test only with synthetic data on dedicated accounts. (3) The supervisor is asked to start the ethics request.
- **Review trigger.** Any plan to involve a person outside the project team.

## RA-3 — Exposed development secrets not rotated (N2)

- **Risk.** A `SESSION_SECRET` and a `PII_ENCRYPTION_KEY` were in a `.env` file while the repository was reported public. A secret that was ever public stays compromised.
- **Why accepted.** Neither secret has protected any real data: no server exists and the client never reads them in a packaged build. The repository is now private (anonymous clone refused, 2026-10-25), and no secret is in the current tree (gitleaks and detect-secrets, 2026-10-25).
- **Compensating controls.** `.env` is read only through an explicit development switch; ignore rules, a pre-commit guard and the package check keep secrets out; the test suite refuses any open of `.env`.
- **Conditions.** (1) The two old values are **never** used by any server, staging or demonstration instance. (2) The backend generates new secrets of its own (`SECRET_ROTATION_PROCEDURE.md`). (3) The repository stays private.
- **Review trigger.** Creating any server or database that would use these settings.

## RA-4 — No Authenticode code signing (N5)

- **Risk.** Windows shows an "unknown publisher" warning, and a look-alike installer cannot be told apart by the signature.
- **Why accepted.** A commercial code-signing certificate is not available to a student project. The program verifies its own files at every start against a signed manifest (ECDSA P-256), and the re-test found all 307 source files matching `MANIFEST.sha256`.
- **Conditions.** (1) The installer is handed over only by the project lead, directly or by USB, never through public channels. (2) Its SHA-256 is sent by a second channel and checked by the recipient before running it. (3) Windows test W5 passes before participants.
- **Review trigger.** Any distribution beyond the project team.

## RA-5 — Password fields outside Win32 controls not detected (N6, residual)

- **Risk.** Collection pauses for Win32 password boxes, known password managers and credential prompts. Browser, UWP/WinUI, WPF, Qt, Electron and Java password fields, private browsing windows and web banking are not detected, and the pause is decided by a 250 ms poll.
- **Why accepted.** In those fields the agent still records only timing and key **classes**, never characters (verified in code: the hook never reads the character or the scan code).
- **Conditions.** (1) The agreement tells participants that typing rhythm is measured in every program, and advises them to press Pause before typing passwords in a browser. (2) Windows test W1 passes before participants.
- **Review trigger.** Evidence that a character or a password can be recovered from stored data.

## RA-6 — Provisional integrity settings (N9)

- **Risk.** The 500 ms clock-disagreement tolerance is unmeasured. Excluding accessibility-tool input as "injected" may under-represent some participants (fairness, P10). The sensor-accuracy and overhead gates were last measured on Build 4.
- **Why accepted.** Rows with unknown integrity are excluded from training ("unknown ⇒ excluded"), so a wrong tolerance loses data rather than admitting false data.
- **Conditions.** Before participants: the tolerance is measured, the Phase 0 and Phase 8 gates are re-run on the release build, and the fairness effect of excluding accessibility input is written down in the thesis.
- **Review trigger.** The first participant release.

## RA-7 — Server rules only on paper (N11)

- **Risk.** The planned server's age limit, lockout and recovery rules exist only in `BACKEND_SECURITY_REQUIREMENTS.md` and a tested reference library; no server has been built or reviewed.
- **Why accepted.** No server exists, so nothing is exposed.
- **Conditions.** The server is built to `BACKEND_SECURITY_REQUIREMENTS.md` (age ≥ 18, no permanent lock, Argon2id with pepper) and reviewed by the Security & GRC Lead before it stores any real data. Server tests SV1–SV12 run on a team-owned staging instance with synthetic accounts.
- **Review trigger.** The first server commit that handles enrollment.

## RA-8 — Draft field purposes (N15)

- **Risk.** Full name, age and work field are collected with purposes that the Data Protection Lead has not confirmed (data minimisation, P02).
- **Why accepted.** The client discards every enrollment field today (development stub), so nothing is retained.
- **Conditions.** Before participants, the Data Protection Lead confirms or removes each field in `ROPA_FIELD_PURPOSES_DRAFT.md`. Where only eligibility is needed, an "18 or over" fact replaces the age.
- **Review trigger.** The first enrollment that is stored anywhere.

## RA-9 — Developer user name in superseded history documents (V3)

- **Risk.** Seven superseded files under `docs/phases/`, `docs/history/` and `docs/handoff/` contain a developer's Windows user-folder path, which includes a personal user name.
- **Why accepted.** The files are historical records that the project keeps unchanged; the repository is private.
- **Conditions.** The repository stays private, and these folders are excluded from anything published outside the team (thesis appendices, public mirrors).
- **Review trigger.** Making the repository or any of these files public.

## RA-10 — Installer attached to a draft Release (P17 departure)

- **Risk.** The README records that the installer, a source zip and the distribution files are attached to a draft Release of the repository, while Policy P17 says installers are never uploaded to cloud services.
- **Why accepted.** The Release is a draft in a private repository, used only for hand-over between team members.
- **Conditions.** The Release stays a draft in a private repository; the files are never re-uploaded elsewhere; recipients check the SHA-256 against the value sent by a second channel.
- **Review trigger.** Publishing the Release or making the repository public.

---

## Sign-off

| Role | Decision | Signature | Date |
|---|---|---|---|
| Security & GRC Lead (Cyber Security team) | Accepted RA-1 … RA-10 | | 2026-10-27 |
| Project lead | | | |
| Project supervisor (Cyber Security) | | | |
