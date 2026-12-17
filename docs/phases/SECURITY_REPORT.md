# SECURITY_REPORT — threat notes and adversarial QA findings

STATUS: no adversarial pass run yet (first one is Step 8, after L1/L2).

## Standing rules (unchanged by this recovery)
- Password, its confirmation and the 3 recovery answers: memory only, never written to
  disk in any form, never logged (including on failure), cleared after enrollment
  (`review.py` `_clear_secrets`). Hashing (Argon2id) happens server-side in Phase 3.
- Visible answer entry (D2) changes display only, not handling.
- `.env` is never packaged (guardianx.spec FORBIDDEN_IN_BUNDLE + build assertion).
- No HKLM writes; HKCU Run only; uninstall removes it (installer.iss [Registry]).

## Step 2 — F1 diagnostics review (MASTER, self-check)
- Lifecycle log lines contain: PID, parent PID, argv, frozen flag, exe path, cwd, home
  and GuardianX paths, DPI result, enrollment flag, child PID/exit code. No name, email,
  age, work field, password, answer or keystroke-derived data. argv carries only flags.
- Note: paths include the Windows account folder name; the existing agent.log already
  records the buffer path, so this adds no new category of data.

## Step 4b observations (2026-10-08, evidence only — no change made)
- The agent spawns `cmd.exe /c "ver"` (via CPython `platform` WMI fallback) on some starts —
  an unexpected shell child from a telemetry agent is an EDR/AV red flag and a startup stall
  (OI-21).
- Recovery-question distinctness is casefold-only: three near-identical questions were
  accepted (OI-22).
- Evidence-handling: a real-looking personal email appears in a preserved screenshot; test
  runs must use fictional identities (README already says so) — flagged to the user.

## Planned attack surface reviews
- Step 8: single-instance mutex (squatting, second collector), activation path, IPC if
  option D is chosen.
- Step 18: name/password/answer/consent/review bypass; secret leakage to log, DB, payload.

## Fix loop 2026-10-08
- Single-instance mutexes (Local\GuardianX_Agent / _Settings_Instance / _Onboarding_Instance):
  squatting requires hostile code already running in the user session → the agent refuses to run
  (fail closed, visible) or reports "already running"; ACCEPTED limitation. Mutex creation
  failure → agent refuses to collect (exit 1, visible).
- Installer: AppMutex=GuardianX_Agent; Setup never writes HKCU Run; uninstall deletes it via
  [Code] RegDeleteValue (HKCU only; no HKLM).
- Hand-typed `--onboarding` can no longer re-enroll an enrolled participant or open a 2nd wizard.
- No shell children on the startup path (platform.* removed; trap test covers subprocess,
  os.system/popen/spawn*/exec*/startfile).
- Review G: message boxes and new log lines contain no participant-entered data; agent.log
  contains no credentials, answers or email (cross-process harness).
- Open: G-2 (silent menu-action failures — availability/transparency, not confidentiality).
