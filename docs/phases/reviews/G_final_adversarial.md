# G — Final focused adversarial pass: "Are the problems actually solved in the implementation that now exists?"

Auditor: same independent reviewer (A, C, D, E, F). Date: 2026-10-08.
Build under test: source hashes as in F §0; exe **04B03DFA…FD99** (matches the source 47/47 modules);
installer **7C8840A3…4F98**.
Hard rules kept throughout.
- Never run: GuardianX.exe, the installer, the uninstaller, the onboarding wizard.
- Hooks: inert only.
- Never touched: the real `~\.guardianx`, HKCU Run, the real mutex names.
- Python: `-B`, never `-E`.
- Repo mutations: all restored and hash-verified; 0 `__pycache__`.
- No commits.

The historical forensic investigation was not repeated. This pass looks only at the paths the
fixes touch.

## 1. New end-to-end evidence: cross-process lifecycle of the REAL implementation (`scratchpad\phg\lifecycle_e2e.py` + `agent_child.py`)

Each "agent" below is a separate `pythonw.exe` process running the real `main()`.
- **Real:** single-instance lock (unique name), store (scratch home, enrolled), `TrayApp`, pystray
  message loop and `CollectorSession`.
- **Not real:** the icon is never made visible and the hooks are inert.

| # | Step | Checks | Result |
|---|---|---|---|
| 1 | P1 starts, Start Session | reaches tray loop; exactly 1 active row | PASS |
| 2 | P2 launched while P1 collects | exits 0 in 0.4 s; box says "already running" + "setup window"; P1 row still active with reason NULL; P1 alive | PASS ×4 |
| 3 | P1 **killed** (TerminateProcess) | row left active | PASS |
| 4 | P3 starts, Start Session | stale row ended, `ended_at_ms` NULL, explicit reason; only P3's row active; lifecycle line logged | PASS ×4 |
| 5 | **Real `RmShutdown`** of P3 (the Setup/uninstall close path) | result 0, process gone; session ended "closed by Windows to install or remove GuardianX" | PASS ×2 |
| 6 | P4 starts a session, then **Quit** | exits 0 by itself; session ended with a real end time, reason NULL; "tray loop returned" and "process exit exit_code=0" logged | PASS ×3 |
| 7 | P5 normal start | reaches tray; nothing active, nothing adopted; no box | PASS ×3 |
| 8 | buffer + log | `integrity_check` ok; agent.log contains no "password"/"answer"/"@"/enrollment token | PASS ×2 |

**21/21 checks passed.**

## 2. Other final checks
- **Installer ↔ runtime (PROVEN at script and binary level).**
  - The frozen `single_instance` constants are `GuardianX_Agent`, `GuardianX_Settings_Instance`
    and `GuardianX_Onboarding_Instance`; `installer.iss` has `AppMutex=GuardianX_Agent`.
  - An unprefixed name resolves to the agent's `Local\` object (C §F2.4, empirical).
  - Run value ownership: no `[Registry]` write. The app writes only `"<exe>"` or deletes the
    value. Uninstall runs `RegDeleteValue(HKCU…\Run,'GuardianX')` at `usUninstall` (tests pin it
    against `//`, `{}` and `(* *)` comment-outs).
  - Fresh ISCC compile of the current script into scratch: exit 0, **16,656,586 B, identical in
    size to the shipped installer**. The script and the shipped installer were unchanged
    afterwards.
- **Info-box content and logging (security).**
  - Every new box text was reviewed: already running, setup window open, could not start,
    unexpected error.
  - None carries data the participant typed. The FATAL box shows only the log path.
  - New log lines carry only flags, PIDs, exception type/text from SQLite or ctypes, and reasons.
    No secrets were found in the e2e log.
- **Onboarding re-enrol guard.** `--onboarding` refuses when enrolled and refuses a second wizard
  (with a true box). The normal path shows no box and the lock lasts for the wizard's life (all
  pinned by mutants caught in D/E/F).
- **Mutex squatting (accepted limitation, C §F2.4).** Code already running in the participant's
  session can make the agent refuse to start. It fails safe (no collection) and tells the
  participant. Not exploitable for data access.

## 3. FINAL verdicts per fix chain
| Chain | FINAL verdict | Decisive evidence |
|---|---|---|
| **F1** OI-21/OI-03 (no `platform`/shell at startup) + D-1, E-3, Phase F gap | **VERIFIED SOLVED** (host; VM confirmation recommended) | frozen = source; whole-startup trap covers stdlib platform queries, `subprocess`, `os.system/popen/spawn*/exec*/startfile`; MC-1, MD-1b caught; runtime trap 0 calls |
| **F2** OI-02/NEW-A1/OI-13 (single instance) + D-2, D-3, D-4, E-4, Phase F gap | **VERIFIED SOLVED** (host; VM confirmation recommended) | 30-process races ×9 (1 holder each), killed holder → no stale lock; e2e step 2; second wizard refused with a true box; MC-2b, MD-4a, MF-6 caught |
| **F3** NEW-A2 (+OI-20 RM path) + D-5, D-6, D-7, E-1, E-2, NEW-E1, NEW-E2 | **UNPROVEN** (implementation complete and host-proven; no known defect) | real windows ×30, real `RmShutdown` before (351) / after (0), e2e crash→restart, Quit, legacy buffers, locks, read-only. What only a VM can prove: a real sign-out / `shutdown /r` with real hooks inside the OS time budget |
| **F4** OI-19/OI-20 installer + D-8 | **UNPROVEN** (script correct, compiles, name resolution proven; behaviour VM-only) | static tests harden against comment-outs; ISCC exit 0 |
| **F5** OI-01 interim | **PARTIALLY SOLVED** (by design: D5 visible normal state deferred by the user) | label/copy truthful; one notification after onboarding only; notification display VM-only |

Corrections D-1…D-8, E-1…E-4 and Phase F (NEW-E1, NEW-E2, gaps): each **VERIFIED SOLVED** on the
host. D-6's earlier REGRESSED status is closed by E-1 and NEW-E1 (F §1, §4).

## 4. NEW issues from this pass
None MATERIAL.
- **G-1 (low, test gap).** MF-3 survives (a migration that also swallows "locked" errors is not
  caught; the read-only cause is pinned).
  - Change: add a held-write-lock variant of the real-cause test.
  - Acceptance: MF-3 caught.
- **G-2 (NON-GATING, outside the fix scope; SUPPORTED INFERENCE from code plus the Phase C proof
  that pystray's dispatcher swallows handler exceptions).**
  - Failure: if a tray **menu** action raises (e.g. `start_local_session` on a locked or
    read-only buffer), the exception is swallowed with no agent.log line and no message.
  - The icon truthfully stays "not collecting", but the participant gets no explanation.
  - This is the same class as the D-5 fix, which covers only `_stop_and_exit`.
  - Change: wrap `_start`/`_pause`/`_resume`/`_end_session` like `_stop_and_exit`, log the
    failure and show a plain box.
  - Acceptance: with `start_local_session` raising, agent.log names the error, a box is shown,
    and the collector is not running.
- Still recorded, unchanged:
  - NEW-D4 (dev-only console print crash).
  - Accepted limitations: mutex squatting, legacy empty Run value, old-build agents without a
    mutex, the same version string for every build.

## 5. VM-only items and exact acceptance criteria
Setup for every item:
- Use a clean Windows 11 VM with process auditing (4688/4689 with command line) on.
- Use build exe 04B03DFA / installer 7C8840A3, with any older-build agents killed first.
- Use fictional data only.

| # | Item | Acceptance |
|---|---|---|
| V1 (F4) | Fresh install | `reg query HKCU\…\Run /v GuardianX` → absent after Setup; present = `"<exe>"` only after onboarding with "start with Windows" chosen |
| V2 (F4) | Reinstall over an enrolled profile whose Run value holds the exe command | Run value byte-identical before/after; Setup exit 0 |
| V3 (F4/F3) | Setup while the agent runs | Inno "GuardianX is currently running" prompt; after tray Quit → OK, install completes, exit 0 (never 0x5) |
| V4 (F4/F3) | Uninstall while the agent runs (with a session active) | same prompt; after Quit → OK: no GuardianX.exe process (4689 present), install folder gone, Run value absent; agent.log shows the session ended by Quit |
| V5 (F3) | Sign-out and `shutdown /r` with a session active, real hooks | no "app is preventing shutdown" screen; after reboot `local_sessions` row ended with "Windows signed out or shut down" and a real `ended_at_ms`; last epoch within one epoch length of the shutdown time; agent.log "Windows is ending the session" line |
| V6 (F3) | Crash path on the VM | TerminateProcess the agent mid-session → next start: row ended with "GuardianX stopped without ending the session (found at next start)", `ended_at_ms` NULL; tray shows not collecting |
| V7 (F2) | 3+ Explorer launches + Start Menu + autostart at login | exactly one GuardianX.exe alive; extras exit 0x0 after the "already running" box; one shield in the overflow |
| V8 (F1) | the same launches under 4688 auditing | 0 GuardianX-parented `cmd.exe`/`conhost.exe`; `state` → `agent starting` < 2 s in agent.log |
| V9 (F5) | Finish on the Ready screen | a Windows notification "GuardianX is running" within 5 s (screenshot); icon visible in the overflow (screenshot taken with the flyout open, before focus leaves it); no notification at a later login |
| V10 (F2/E-4) | Kill the parent while the wizard is open, then launch again | one box "The GuardianX setup window is already open"; no second wizard |

## 6. Answer
The problems the forensic investigation proved are solved in the implementation as it now exists,
for everything that can be proven on this host. That includes the real Windows end-session
dispatch and real Restart Manager paths, real cross-process locking, and crash → restart.

Not proven here:
- Installer behaviour (F4).
- Real shutdown with real hooks (F3).
- The notification display (F5).

These remain UNPROVEN until the VM run above. F5 is interim by the user's D5 deferral. No MATERIAL
defect is open.
