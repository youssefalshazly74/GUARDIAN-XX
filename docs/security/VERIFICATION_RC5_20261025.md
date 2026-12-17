# Independent re-test of `0.3.0-rc.5` (2026-10-25)

*Security & GRC Lead (Cyber Security team). Report: `GuardianX_rc5_Security_Verification_Results.pdf` in this folder. The closure of each finding is in `FINDINGS_REGISTER_20261027.md`.*

## What was tested

- **Tree:** branch `docs/organize-data-collection-system`, 307 files (the commit before `5ce3640`). Every file matched its SHA-256 in `MANIFEST.sha256`; one file name was changed by the zip tool (an em dash), and its content hash still matched.
- **Machine:** Linux, Python 3.12 with Tk, under a virtual display. Throw-away `HOME`, `USERPROFILE` and `LOCALAPPDATA`. The no-hook plugin was used, so no real keyboard or mouse hook was installed. Nothing ran on an everyday account (P17).
- **Not tested:** anything that needs Windows APIs (DPAPI, CNG, folder ACL, registry, named events) or an installed program. These are the Windows re-runs W1–W5 in the findings register.

## Results

| Test | Tool or method | Result |
|---|---|---|
| Source integrity | SHA-256 against `MANIFEST.sha256` | 307 of 307 match |
| Secrets | gitleaks 8.21.2; detect-secrets | No real secret. gitleaks: 4 hits, all test fixtures. detect-secrets: all hits are fixtures, message labels, enum names or the manifest's public key. No `.env`, database, log, installer or private key in the tree. |
| Personal data | pattern search for e-mail addresses and Egyptian phone numbers | 0 real e-mail addresses (example domains only); 0 phone numbers; support contacts absent. 7 superseded history files hold a developer's user-folder path (V3). |
| Repository visibility | anonymous `git clone` | refused: the repository is private |
| Dependencies | pip-audit 2.10.1 on the four lock files | runtime, development, server: 0 known vulnerabilities; build: setuptools 84.0.0, GHSA-xmj3-9gf7-h52w (V1, fixed in `5ce3640`: 84.1.0, 0 vulnerabilities) |
| Static analysis | Bandit 1.9.4 on `agent/src`, `server/app`, `shared` | 36 notes, 0 real issues. The three medium notes are SQL over a fixed table list (`_DUMP_TABLES`) and a Tk parameter. |
| Automated suite | pytest, per file, no-hook plugin, 240 s limit per file | 80 files: 2,013 passed, 81 failed, 38 errors, 124 skipped; 2 GUI files timed out under the virtual display. Every failure and error traced to a Windows-only API (`ctypes.windll`/`WinDLL`, `winreg`, named events), Windows key codes or path conventions, or the root account of the test machine. None pointed to a security defect. Team's Windows run: 2,460 passed, 0 failed, 4 skipped. |
| N1 withdrawal | direct run of `data_withdrawal.erase_local_data` and `resume_pending_erase` | folder and keys deleted; disposal record written; no marker left; an interrupted withdrawal completed at the next start |
| N6 keyboard | code review of `hooks/keyboard.py`; replay of the protected-field scenario | keys become classes at the hook; `scanCode` and characters never read; in a simulated Win32 password field, 10 of 10 key events suppressed, no letter class in the queue |
| N8 password rules | direct calls to `shared/credential_rules.py` | 15-character lowercase passphrase refused (rules); 64 and 100 characters accepted; 300 refused (too long); "Password123!" refused (12 characters); "Password1234567!" accepted; 3 recovery questions required |
| N10 log | direct calls to `logsafe.sanitize` | user name, profile folders, an 8.3 short name and a UNC path removed in 5 of 5 sample lines; multi-line records joined into one |
| N12 device ID | code review of `platform/device_id.py` | 256 random bits from `secrets`; no hardware read |
| N14 compose | review of `docker-compose.yml` | binds `127.0.0.1:5432`; refuses to start without `POSTGRES_PASSWORD` |
| V2 | review of `.env.example` against the code | stated minimum 10 and a hard lock; fixed in `5ce3640` (15; capped cooldown); `test_config` updated, 43 tests in the two affected files pass |
