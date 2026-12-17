# GuardianX 0.3.0-rc.5 — tester guide (internal development build)

**Read first.** The engineering handoff for this build (what changed, what is verified, what is not, the full findings table, the file map) is `docs/GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html` in the handoff tree — open it in any browser; it needs no network.

**What this is.** The Windows client of a university graduation project, for authorised internal testers and the backend team. It records *timing features only* (never typed characters, window titles or screen content) on the device; it is **not connected to any server** and **not approved for study participants**. Use **synthetic data only**.

**Which build.** The build you hold is named by the first line of `BUILD_IDENTITY.txt` (for example `GuardianX 0.3.0-rc.5 build 1`) together with its installer SHA-256 and its signed-manifest SHA-256. Put those in every report. Earlier builds (`0.3.0-rc.4` builds 1–3 and older) are superseded; if you hold one, ask for the current one before reporting anything about setup, passwords or recovery questions.

## Ground rules (short)
1. Install and run it **only on a dedicated Windows account or a disposable VM** — never your everyday account. Setup of such an account takes five minutes: `DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` section A.
2. You receive the installer **directly** (USB or in person). Never upload it to a chat, cloud drive, scanner site or GitHub; share only its SHA-256. *(Amendment 2026-10-23: for rc.5 build 1 the owner also attached the installer and the source to a draft Release on the private repository. If you were invited and it is published you may download it there; compare the hash all the same and never re-upload it. The copy of this guide inside the build's tester kit predates this note.)* Before running it: `Get-FileHash .\GuardianX_Setup_v0.3.0-rc.5.exe -Algorithm SHA256` must equal the value you were sent (and the `Installer SHA-256` line of `BUILD_IDENTITY.txt`).
3. Windows may warn that the publisher is unknown: the installer is deliberately **not code-signed** (project decision). The program itself checks its own files at every start and refuses to run if one was changed.
4. Do not type real personal data (names, e-mail, passwords you use elsewhere). Use invented values, a throw-away password (15 or more characters, with a number and a symbol) and invented recovery questions and answers. **Never type a real password into the keyboard test; the probe window exists so you never need to.**

## What to test (about 30 minutes, plus 40 for the keyboard test)
| Area | Do | Expect |
|---|---|---|
| Install | run the installer, accept defaults | per-user install, no administrator prompt |
| First launch | complete setup with invented details (password with 15+ characters, a number and a symbol; three invented recovery questions and answers) | ten setup steps; the password checklist ticks live; step 6 asks for three questions and answers; reaches Home; **no session is recording yet**. A profile that has already finished setup is never asked again — use a fresh profile, or Withdraw and delete first |
| Session | Start Session, type and move the mouse for 2–3 minutes, Pause, Resume, Stop | status always matches what you pressed; no error box |
| Sign-in | tick "start with Windows", sign out and in | the window opens; nothing records until you press Start Session |
| Data on disk | run `installed_checks.ps1` (below) | no FAIL lines |
| Settings | "Save a support file…" | a file is written; it holds no user name or path |
| Withdraw | Settings → Withdraw and delete my data → confirm | the program closes and the `.guardianx` folder is gone |
| Uninstall | Settings → Apps → GuardianX → Uninstall | asks whether to delete your GuardianX data; the default is **No** |
| **Keyboard in a password field** | `KEYBOARD_PROTECTED_FIELD_TEST.md` (runs A–F, with the probe window `tester_kit\protected_field_probe.ps1`; reading the numbers needs the handoff tree and Python 3.14 on the test account — without them do only its Tier 1 checks) | run B passes (no keystroke counted, pause recorded); C–E are observations |
| Upgrade (optional) | on a throw-away account that already has an older GuardianX, run the new installer over it | installs; the program starts (the installer clears the old `_internal` folder first) — **not yet tested by anyone** |

**Automatic checks.** After a session, in the test account: `powershell -ExecutionPolicy Bypass -File tester_kit\installed_checks.ps1 -PackageManifest PACKAGE_MANIFEST.txt -ExpectedManifestSha256 <Signed manifest SHA-256 from BUILD_IDENTITY.txt> -Out result.txt` (read-only; it launches nothing and prints names and counts only). `PASS`, `FAIL`, `WARN` and `NA` lines are explained inside the file; `NA` means "not checked", never "passed". The `I6` line passes only if the installed program is the very build named in `BUILD_IDENTITY.txt`.

## Known limitations (not defects)
- Not code-signed; no server; the enrollment step discards what you type.
- **Passwords in browsers, apps built on UWP/WinUI, WPF, Qt, Electron or Java, and in private browsing windows are not detected** as protected; timing and key-class data (never the characters) are still collected there. Collection pauses for standard Windows password boxes, known password managers and Windows credential prompts. **If you must type a password anywhere else while a session runs, press Pause first and Resume afterwards.**
- The protected-field pause is decided by a check every 250 ms: the first few keys typed within a quarter of a second of entering a password box may still be counted as key *classes and timing* (never characters).
- Typing from accessibility tools (on-screen keyboard, dictation, auto-type) is flagged as injected and excluded from training eligibility.
- The 500 ms clock-disagreement tolerance is provisional and unvalidated.
- The agreement text is an illustrative draft; the support-contact line is a placeholder.
- **Recovery questions and the password rules are back by owner decision (2026-10-23) and depart from Policy P06 / NIST SP 800-63B-4** (finding N8 is OPEN). In this build the answers are sent to a stub that discards them: nothing on the device can verify or reset anything. The server-side half is a tested reference library in `server/`, not a running service, so the end-to-end recovery journey cannot be tested yet.
- Installing over an older GuardianX on the same account converts that account's old data; do not do this on an account that holds anything you care about.
- If a withdrawal is interrupted (the program is stopped part-way, or another program holds a file open), GuardianX finishes the deletion the next time it starts, tells you, and closes; start it once more to use it again.
- If the probe window (or any Windows password box) freezes or spins when you click into it, the Windows text-input services (`ctfmon.exe`, `TextInputHost.exe`) are stuck in that session — an environment fault seen on one machine on 2026-10-23, reproducible without GuardianX. Sign out and in (or restart) and try again; record it as "environment", not as a GuardianX result.
- "GuardianX could not open its saved data" means the data was copied from another Windows account or computer, or was damaged. Nothing is changed or deleted; report it.

## How to report a problem
1. Open a **New issue** in the private project repository and choose **Test report** (template `.github/ISSUE_TEMPLATE/test_report.md`).
2. Fill in: the first line of `BUILD_IDENTITY.txt`, the installer SHA-256, what you did, what you expected, what happened, severity (blocker / major / minor).
3. Attach `result.txt` from the checks and, if the program ran, the file from Settings → "Save a support file…". **Never attach screenshots or files that show personal data.**
4. For a security-sensitive problem (a way to read another account's data, or to start recording without pressing Start Session) message the project owner directly instead of opening an issue.

**What happens next.** The project owner triages within a few days: a blocker gets a new build (the next build number) and a note in the issue; everything else is batched into the next build. A fixed build is re-tested with the same checklist; the hash of each new installer is sent with it.
