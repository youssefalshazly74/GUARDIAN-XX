# Dedicated Windows account: setup and smoke test for the rc.5 development build

*Policy P17: any test that runs GuardianX uses a disposable VM or a dedicated local account, never an everyday account. The VM route was cancelled by the owner, so this uses a dedicated standard account. Amended 2026-10-22 (final pass): the owner reported rows 1–12 (the earlier build) as passed; they must be repeated on any later build — see the build's `BUILD_IDENTITY.txt`. Do not run GuardianX on the everyday account.*

*Amended 2026-10-23 (`0.3.0-rc.5`): the owner restored the three password conditions and the three recovery questions, so setup has **ten steps** again and rows 1, 1a and 1b changed. **A profile that has already finished setup is never asked the questions again** — to see steps 5–6 use a fresh `gx-test` profile, or run row 10 (Withdraw and delete) and start GuardianX again. Everything below is NOT YET PERFORMED on rc.5 by anyone; rows 1–12 earlier reported as passed were on an earlier build.*

## A. Create the account (5 minutes, administrator, once)
1. Settings → Accounts → Other users → **Add account** → "I don't have this person's sign-in information" → "Add a user without a Microsoft account". Name it `gx-test`, give it a password, leave it a **Standard user** (not Administrator).
2. Sign in as `gx-test` once so its profile exists, then sign out.
3. Do **not** sign in to any personal service in this account; keep personal files out of it.

## B. Install (as `gx-test`)
1. Get the distribution folder (`GuardianX_Setup_v0.3.0-rc.5.exe`, `BUILD_IDENTITY.txt`, `PACKAGE_MANIFEST.txt`, `SHA256SUMS.txt`, `tester_kit\`) by **direct transfer** (USB/in person; never a cloud upload, P17) — for row 13 also the **text-only handoff tree** `guardianx-dev-baseline-0.3.0-rc.5` (it holds the reader script; no installer in it) — and check the hash: `Get-FileHash .\GuardianX_Setup_v0.3.0-rc.5.exe -Algorithm SHA256` must equal the `Installer SHA-256` line of `BUILD_IDENTITY.txt`, the `SHA256SUMS.txt` line and the message the owner sent.
2. Run the installer. It is per-user and needs no administrator. Windows may warn because the build is not Authenticode-signed (expected, listed as open finding N5).
3. In the final page leave "launch GuardianX" ticked.

## C. Smoke test (15 minutes; use synthetic text only)
| # | Do | Expected | Pass/fail |
|---|---|---|---|
| 1 | Complete setup with an invented name/email (e.g. `test@example.com`), a valid password (15 or more characters with a number and a symbol — invent one; never a real password), three invented recovery questions and answers, agree to the (draft) agreement | ten setup steps ("Step n of 10"); step 6 asks for three questions and answers; Review lists all three as "Answer entered ✓" and shows no answer text; reaches Home | |
| 1a | On step 5 type, one after another: a 14-character password with a number and a symbol; 15 letters only; 15 characters with a number but no symbol; 15 with a symbol but no number; a valid password that contains your invented name; then a valid one | the first five are refused ("Your password needs all three things listed below it." — or "can't contain your name or your email address" for the name case) and the three-line checklist ticks each condition live; the valid one is accepted | |
| 1b | On step 6 try: an answer of 3 characters; the same answer twice; two questions that differ only by capitals or punctuation; an answer equal to your password; an answer that is part of its own question | each is refused with its own message under the field; correct input continues to Review | |
| 2 | Look at Home | the window is open; **no session is running** until you press Start Session | |
| 3 | Press Start Session, type a few sentences in Notepad, move/click the mouse for 2–3 minutes, Pause, Resume, Stop | status indicator follows each action; no error box | |
| 4 | PowerShell (as `gx-test`): `Get-ChildItem $env:USERPROFILE\.guardianx -Recurse -Force \| Select Name,Length` | `epochs.gxdb` (not `epochs.sqlite`), a `keys` folder, `agent.log`; **no** readable database | |
| 5 | `icacls $env:USERPROFILE\.guardianx` | only `gx-test` (and SYSTEM/Administrators if listed by Windows) — no `Users`/`Everyone` | |
| 6 | `Select-String -Path $env:USERPROFILE\.guardianx\agent.log -Pattern 'gx-test','Users\\'` | no match (no user name, no full paths) | |
| 7 | Sign out and in again | the GuardianX window opens at sign-in and **does not start recording** | |
| 8 | Settings → "Save a support file…" | a file you choose is written; it contains no user name or path | |
| 9 | Tamper check: close GuardianX; as `gx-test` append one byte to a copy of a DLL **inside a copy** of the install folder (never the real one) and start that copy | refuses to start with the "files were changed" message | |
| 10 | Settings → Withdraw and delete my data → confirm | the `.guardianx` folder is gone; `%LOCALAPPDATA%\GuardianX\disposal-log.txt` has a line without a path; `%LOCALAPPDATA%\GuardianX\withdrawal-pending.txt` is gone | |
| 11 | Uninstall (Settings → Apps) | asks whether to delete your GuardianX data; default is **No** | |
| 12 | After row 3 and again after row 7: `powershell -ExecutionPolicy Bypass -File tester_kit\installed_checks.ps1 -PackageManifest PACKAGE_MANIFEST.txt -ExpectedManifestSha256 <Signed manifest SHA-256 from BUILD_IDENTITY.txt> -Out result.txt` | no `FAIL`, **including `I6`** (it ties the result to this build); `D1…D5`, `L1`, `I4`, `S1` are the automated form of rows 4–7 (read-only; `NA` is not a pass) | |
| 13 | **Keyboard in a password field:** `KEYBOARD_PROTECTED_FIELD_TEST.md` runs A–F (about 40 minutes; probe window from `tester_kit\`; synthetic text only; reading the numbers needs the handoff tree and Python 3.14 on this account) | run B passes; C–E recorded. **This is finding N6 and it stays OPEN until a tester records run B as passed** | |
| 14 | *Optional upgrade test, on a throw-away account:* install the previous build first, launch it once, then run this build's installer over it | installs without error; this build starts (no "files were changed" refusal) | |

Record the results (counts and names only — no screenshots of personal content) in `.claude/security/evidence/` and tell the owner; rows 4–11 are the installed-build evidence for findings N1, N4, N5, N9, N10 listed in `FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md`, row 13 for N6.

## D. Remove everything afterwards
Uninstall GuardianX in `gx-test`, delete the account (Settings → Accounts → Other users → Remove → Delete account and data). The everyday account is never touched.
