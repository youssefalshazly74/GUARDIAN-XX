# FORENSIC_REPORT — startup / relaunch investigation and architecture decision

Scope: OI-01, OI-02, OI-03, OI-16. Plan: `PLAN.md` §3. Nothing here is a proven root
cause until marked PROVEN with evidence.

## Source trace (static, 2026-10-08) — HYPOTHESES, not proof

Chain, as written in the code:

1. `main.main()` → `run()`; `enable_dpi_awareness()`; argparse (`--onboarding`, `--settings`).
2. Plain launch: DPI check → `open_store(~/.guardianx/epochs.sqlite)`.
3. Not enrolled → `_launch_ui_subprocess("--onboarding", wait=True)` — a second
   GuardianX.exe runs the wizard; the parent blocks.
4. Wizard: Review's Confirm writes `client_state.enrollment=dev-stub` + autostart; Ready's
   "Finish & Open GuardianX" sets `onboarding_completed=1` and destroys the wizard root →
   child exits 0.
5. Parent: enrolled → builds CollectorSession → `TrayApp(...).run()` — a pystray icon,
   **no window**. Process stays resident.
6. Next manual launch: **no instance guard** → a further agent + tray, again no window.

Hypotheses:
- H1 (OI-01): "app closed" = step 5 — process alive, tray icon hidden in Win11 overflow,
  no window by design, contradicting the button label.
- H2 (OI-02): "keeps loading" = step 6 — new GUI process creates no visible window, so
  Windows shows the app-starting feedback cursor; each relaunch adds a resident agent.
- H3 (OI-03): unexplained by source (`console=False`; children are only `sys.executable`).

## F1 — lifecycle diagnostics (Step 2) — DONE 2026-10-08

Implemented in `agent/src/main.py` (034dbef03c1b) via `_lifecycle(event, **fields)` →
`notify.log("lifecycle: pid=<pid> <event> k=v ...")`. Every process (agent, onboarding
child, settings child) goes through `main()` → `run()`, so each writes its own lines.

| Event | Where | Fields |
|---|---|---|
| `process start` | first statement of `run()` | ppid, argv (flags only), frozen, exe, cwd, home, db (module `DEFAULT_DB_PATH`), log (`notify.LOG_PATH`) |
| `dpi check` | plain launch | awareness_ok |
| `state` | after store opens | enrolled, onboarding_completed |
| `child spawned` | `_launch_ui_subprocess` | flag, child_pid |
| `child exited` | same, when waited | flag, child_pid, exit_code |
| `state after onboarding` | after the child returns | enrolled, onboarding_completed |
| `onboarding window closed` | onboarding child, after mainloop | enrolled, onboarding_completed |
| `tray loop starting` / `tray loop returned` | around `TrayApp.run()` | — |
| `process exit` | end of `main()`, both normal and FATAL paths | exit_code |

Behaviour change: none, except the onboarding child is started with `Popen(...).wait()`
instead of `subprocess.run(...)` so its PID can be logged (same blocking semantics; the
return value was already ignored by the only caller).

The `db=` and `log=` fields log the module-level values the process actually uses — this
is what makes F2 step 3 (frozen-path proof) possible from the scratch log.

Tests: `agent/tests/test_lifecycle_diagnostics.py` (5). Mutations M-F1a–d all caught
(see QA_REPORT). These diagnostics are evidence infrastructure only; they prove nothing
about OI-01/02/03 by themselves.

## Path inventory — every GuardianX persistence path (grep of agent/src, 2026-10-08)

Home-derived (the only two): `main.DEFAULT_DB_PATH` = `Path.home()/.guardianx/epochs.sqlite`
(+ SQLite `-wal`/`-shm` beside it, `sqlite_store.py:102` mkdir), `notify.LOG_PATH` =
`Path.home()/.guardianx/agent.log` (`notify.py:52-54`).
Other writes: HKCU `Run\GuardianX` (`autostart.py:72-79`) — only on Review Confirm or
Settings save, neither reachable in F2; `icons.ensure_ico_file` — only under `__main__`.
Read-only, not home-derived: `config.ENV_PATH`, `config.FEATURE_SPEC_PATH`.
Third-party read: tkinter `readprofile` reads `$HOME` or cwd — both set to scratch.
Windows-written (not by GuardianX): Explorer's `HKCU\Control Panel\NotifyIconSettings`
record when any process registers a tray icon.

## F2 — host reproduction (Step 3, P1 APPROVED) — DONE 2026-10-08 10:36–10:38

Scratch home: `<session scratchpad>\f2\home`. Evidence + scripts (SHA-256 manifest):
`.claude/phase2/evidence/step3_f2/` (copied from the scratchpad, 32/32 hashes verified).

| Phase | What | Result |
|---|---|---|
| A | No GuardianX.exe; no GuardianX-owned python/pythonw (none terminated); exe SHA-256 = 2E834CA9…C5BE; snapshot real `~/.guardianx` (20 entries, recursive SHA-256/size/mtime_ns incl. dir mtimes); Run value; tray records | CLEAN. Run\GuardianX absent. 0 GuardianX tray records. |
| B | Source-mode probe, exact exe env + cwd: Path.home(), expanduser, HOME, cwd, DEFAULT_DB_PATH, LOG_PATH | CLEAN — all under scratch home. |
| C | ONE frozen launch (not enrolled) | CLEAN. Both processes' F1 start lines (parent 28484, onboarding child 11148) log `frozen=True` and scratch home/db/log. Real profile + Run value identical immediately after launch. Parent owned 0 visible windows while the wizard was open. WM_CLOSE to wizard → child exit 0 → parent logged `state after onboarding enrolled=False` → exit 0 by itself. |
| D | Seed scratch `enrollment=dev-stub`, `onboarding_completed=1`; launch ×3, 6 s apart | See below. Real profile + Run value identical after each launch and after cleanup. |

Phase D observations (verbatim from evidence):
- After launch #1/#2/#3: **1 / 2 / 3 resident GuardianX.exe processes** (14100; 2112; 32036).
- **Visible top-level windows owned by those processes: 0 / 0 / 0.** `Get-Process`:
  `MainWindowHandle 0`, `MainWindowTitle` empty, `Responding True`, for all three.
- Hidden top-level windows per process: 2 × `guardianx<id>SystemTrayIcon` (pystray's tray
  message windows — a distinct class per process) + 1 × `IME`.
- Scratch log: each PID logs `process start` → `dpi check awareness_ok=True` →
  `state enrolled=True onboarding_completed=1` → `GuardianX agent starting` →
  `tray loop starting`. **No process logged any error, no FATAL, no exit.**
- Working set 42.2–42.3 MB per process (single sample, ~7–20 s after start, not collecting).
- Explorer `NotifyIconSettings`: exactly 1 record for the exe (UID 0, InitialTooltip
  "GuardianX — not collecting", IconSnapshot present); **no `IsPromoted` value**.
- Scratch DB: 0 epochs; `local_sessions` table exists with 0 rows (created by
  `TrayApp.__init__` → `get_active_local_session()` → `_ensure_local_sessions_table()`, not
  at Start Session — see OI-17).
- Terminated: only PIDs 2112, 14100, 32036 (exe == this build). Final snapshots IDENTICAL:
  all 7 real-home snapshots hash `4c9ad384…`; all 7 Run-value snapshots hash `c9007854…`.

## F3 — automated duplicate-collection test — DONE 2026-10-08

`agent/tests/test_duplicate_collection.py::test_two_agents_on_one_buffer_cannot_both_collect`
(851161c8856e). Two SqliteEpochStore connections on ONE database file, two
CollectorSessions, two TrayApps, both `_start()`. Asserts the correct invariant
(≤1 collector running, ≤1 active local session). Marked `xfail(strict=True)`.
Observed with `--runxfail`: `collectors running=[True, True], active local sessions=2`.

## Step 3 conclusions — kept separate on purpose

PROVEN (by runtime evidence on this host, frozen diagnostic build):
- P1. An enrolled launch reaches `tray loop starting` and stays resident with **no visible
  window** (MainWindowHandle 0) and no error. This is the designed behaviour of
  `main.py` (TrayApp only) — not a crash.
- P2. **Repeated launches accumulate resident agents** (1→2→3); no instance guard exists;
  each process creates its own tray-icon window.
- P3. Two agents on one buffer **both** start collecting and **both** open active local
  sessions (F3, at the TrayApp/CollectorSession level).
- P4. Onboarding hand-off works when the wizard closes: child exit code returns, parent
  re-reads state and proceeds/exits as coded.
- P5. The frozen build resolves all persistence paths from USERPROFILE (F2 safety basis).

NOT PROVEN / UNCERTAIN:
- U2: whether the tray icon was visible or in the overflow. `IsPromoted` absent is
  *consistent with* the default "hidden in overflow" state but was not visually confirmed;
  the number of icons Explorer actually displays for 3 processes was not observed.
- The "app-starting / loading" cursor: Windows feedback-cursor behaviour for a GUI process
  that shows no window is the leading explanation but was **not observed** here (launches
  were via CreateProcess from Python, not an Explorer double-click).
- That two *real* processes with *real* hooks would each record the same physical input:
  P3 shows both collectors start and both sessions are active; double recording of the
  same keystrokes by two OS hooks is inferred from Windows low-level hook semantics, not
  measured (hooks were inert by design).
- OI-03 (terminal flash): nothing in F2 created a console (no console window classes among
  owned windows; no non-GuardianX child process seen). Not reproduced; not explained.
- Whether the VM run matched this host behaviour (VM agent.log not yet seen) — F4.

CONTRADICTING EVIDENCE: none found. One refinement: the observed hand-off shows the
wizard's close and the agent's continuation are correct mechanically; "the application
closed" is therefore a *visibility* failure (H1), not a process exit — consistent with H1.

ROOT-CAUSE STATUS (per OI): OI-01 — mechanism proven on host (P1), VM confirmation and
tray-visibility (U2) pending → NOT YET marked proven. OI-02 — duplicate agents proven on
host (P2) and duplicate collection proven at unit level (P3); the "keeps loading" symptom
link is not observed → partially proven. OI-03 — no root cause.

## F4 — VM process-creation audit — IN PROGRESS (kit staged 2026-10-08, awaiting user run)

Method (kit `VM_FILES\step4\`, hashes in `evidence/step4_kit_manifest.txt`):
- `step4_1_prepare.ps1` (admin, VM): verifies installer SHA-256 703B5A95…1673; enables
  Process Creation (4688, success+failure) and Process Termination (4689) auditing by
  subcategory GUID; sets `ProcessCreationIncludeCmdLine_Enabled=1`; Security log 200 MB;
  SELF-TEST: starts whoami.exe and requires its 4688 event WITH a command line, else STOP.
- User performs the original click path: install (desktop shortcut ticked, "Launch
  GuardianX" left ticked) → complete onboarding with fictional data → Finish → wait 30 s
  → desktop icon once → 30 s → Start Menu once → 30 s; screenshots + observation sheet.
- `step4_2_collect.ps1` (admin, VM): exports 4688/4689 (CSV + .evtx); lists every
  GuardianX.exe creation with parent + command line + termination; attributes a child to
  GuardianX ONLY if created while that GuardianX PID was alive (PID-reuse guard); lists
  console-type processes (conhost/cmd/powershell/pwsh/OpenConsole/WindowsTerminal/
  wscript/cscript/python) both as GuardianX children and from ANY parent; live
  GuardianX processes (MainWindowHandle, WS, cmd); visible/hidden windows per PID;
  Explorer NotifyIconSettings (IsPromoted); UI Automation probe of Shell_TrayWnd and the
  overflow window with overflow CLOSED then OPEN; agent.log; installed exe hash;
  shortcut targets; HKCU Run; Application-log events mentioning GuardianX; SHA-256 manifest.
- Host pre-validation: both scripts parse with 0 errors and are pure ASCII; the C#
  window enumerator compiles; the UIA probe enumerates Shell_TrayWnd on this host.
- Known limit: the user's own admin PowerShell (and its conhost) appear in 4688 with
  explorer.exe ancestry — they are attributed by parent PID, not mistaken for GuardianX.

### F4 RESULT — evidence inspected 2026-10-08 (VM run 2026-10-08 00:50–01:28 VM clock)

Evidence: user-supplied `D:\evidence` → preserved byte-identical at
`.claude/phase2/evidence/step4_vm/` (7 files + manifest, all match `99_MANIFEST_SHA256.txt`,
manifest SHA-256 69B46124…85A2). Origin check: evidence machine `SEIF-LAPTOP`/user `seifa`/
Win11 Home 26200.9457/E: = HarddiskVolume5 ≠ host `LAPTOP-DTO6PBGC`/`seif alaa`/26200.9550/
no E:. Host real ~/.guardianx + Run value re-checked: IDENTICAL to Step 3 Phase A.
NOT supplied: screenshots, observation sheet (manual observations given in chat instead).

EVIDENCE QUALITY (binding qualifiers):
- Q1 NOT pristine: install dir and ~\.guardianx existed before install; agent.log carries 23
  pre-diagnostic lines from 2026-10-07 20:46:45–23:38:13 (the original run). Every Step 4
  launch started already enrolled (`enrolled=True onboarding_completed=1`).
- Q2 NOT one sequence: 3 setup runs (#1 00:52:39 OK → launched 8680; #2 00:55:00 exit 0x5,
  launched nothing; #3 01:01:21 OK → installed to E:\step4\GuardianX, launched 8040), one
  uninstall (01:01:05 via Settings, exit 0x0), two install locations, 17 Explorer launches.
- Q3 NO onboarding inside the audit window: 0 `--onboarding` command lines, 0 GuardianX
  children, no "not enrolled" log line after 2026-10-07 20:46:45. The onboarding the user
  recalls is not in this record (log suggests 2026-10-07).
- Q4 Kit defects (mine): self-test picked whoami's conhost event (still proves command-line
  capture); mixed ANSI/UTF-16 output encoding; UIA probe never found the overflow window on
  build 26200 (probe inconclusive for overflow) and has no positive control; collector hashed
  only the %LOCALAPPDATA% exe, not E:\step4\GuardianX\GuardianX.exe.

MACHINE-PROVEN (4688 CSV = raw EVTX, 0 discrepancies; agent.log PID→PPID map identical):
- 19 GuardianX.exe created (2 by setup [Run], 17 by explorer.exe 4412), all Medium integrity,
  limited token; 0 terminated; all 19 alive at collection, Responding, MainWindowHandle 0,
  WS 41.8–43.9 MB.
- Each logged start → dpi ok → enrolled → agent starting → `tray loop starting`; none logged
  tray loop returned / exit / FATAL / error.
- 57 top-level windows owned, 0 visible: per PID 2 × own `guardianx<id>SystemTrayIcon` + IME.
- 0 processes with a GuardianX parent; 0 conhost/cmd/OpenConsole/WindowsTerminal/pwsh/script
  hosts/python in the whole window (only console-type process: the collector's powershell,
  parent = user's admin powershell).
- Explorer NotifyIconSettings: 1 record per exe path (C:\…\Programs\GuardianX and
  E:\step4\GuardianX), tooltip "GuardianX — not collecting" (U+2014, verified in raw bytes),
  IsPromoted absent.
- Uninstall exited 0 while 7 C:-install agents kept running; C:\…\GuardianX.exe still present
  (hash 2E834CA9…) at collection.
- HKCU Run\GuardianX PRESENT with EMPTY data at collection.
- 0 Application-log events mentioning GuardianX (no WER crash reports).

NOT PROVEN / INSUFFICIENT: tray icon visible to the participant (UIA visible-tray negative is
uncalibrated; overflow probe failed; screenshot not supplied); that Windows hid it
(IsPromoted absent is only consistent with default-hidden); which launches were desktop vs
Start Menu (both parent explorer.exe); loading cursor; terminal flash (not reproduced; the
original run was not audited); the post-Finish transition (not in window); duplicate
collection / duplicate hooks in the VM (no Start Session was pressed).

LIKELY HYPOTHESES (not proven): (a) empty Run value written by installer.iss [Registry]
(`ValueData: ""` + `dontcreatekey` only suppresses KEY creation; HKCU Run exists) — would also
overwrite a participant's autostart command on every reinstall → OI-19; (b) setup #2 exit 0x5
= abort on a file locked by running GuardianX 8680 → OI-20; (c) the 22 old-build "agent
starting" lines in 34 min on 2026-10-07 are the original run's repeated relaunches.

CONTRADICTIONS RECORDED: user obs. 4–6 (onboarding + Finish in this run) vs Q3; user obs. 15
("two launch attempts") vs 17 Explorer launches (incl. pairs 0.4–0.7 s apart, an uninstall and
a reinstall); 2026-09-16 Blocker-4 claim "setup never creates it [Run value]" vs empty Run
value present; my Step-4 statement that 02_analysis contained U+FFFD — RETRACTED (console
rendering artefact; raw bytes hold U+2014).

## F4b — CLEAN VM RERUN (kit v2) — evidence inspected 2026-10-08

Evidence: `D:\step4b\evidence` (9 files, all match `99_MANIFEST_SHA256.txt`, manifest
E916B641…) + kit as used (4/4 byte-identical to the staged kit) + 4 host screenshots (not in
the VM manifest; hashed on receipt). Preserved: `.claude/phase2/evidence/step4b_vm/`
(`PRESERVED_SHA256.txt`). Machine `SEIF-LAPTOP`, user `seifa`, Win11 Home 26200.9168, VM
clock ≈ host clock (screenshot clocks 2:09/2:12/2:19 PM vs host file times 14:09–14:19).
Clean baseline: ALL 9 GuardianX traces ABSENT before install. Auditing self-test matched
whoami.exe's own 4688 by PID 9332 with its command line. 4688/4689 CSV = raw EVTX
(287 events, 0 discrepancies). Human operation performed by the user; Claude did not click,
launch or simulate anything.

### Timeline (VM clock) — source in brackets
| Time | Event | Class |
|---|---|---|
| 14:04:29.411 | collection window starts [01_prepare] | PROVEN |
| 14:07:12.201 | setup started by explorer, PID 10312 → helper .tmp 4652 [4688] | PROVEN |
| 14:08:57.918 | GuardianX **2956** started by setup helper 4652 ("Launch GuardianX" on Setup's last page) [4688] | PROVEN |
| 14:09:01.5–02.4 | setup helper + setup exit 0x0 [4689] | PROVEN |
| 14:09:05 | 2956: dpi ok, `enrolled=False`, spawns `--onboarding` child **PID 8** at 14:09:05.325 [log + 4688] | PROVEN |
| ≈14:09:17 | wizard visible on Splash; taskbar shows GuardianX window button [screenshot 140917] | OBSERVED |
| ≈14:12:07 | wizard on Review & Confirm (Step 8/10) [screenshot 141207] | OBSERVED |
| 14:12:07–14:12:20 | Confirm & Enroll pressed (Ready visible at 14:12:20; `enrolled=True` at 14:12:27) | SUPPORTED INFERENCE |
| ≈14:12:20 | wizard on Ready "Setup Complete!" (Step 10/10), button "Finish & Open GuardianX" [screenshot 141220] | OBSERVED |
| 14:12:27 | PID 8 logs `onboarding window closed enrolled=True onboarding_completed=1` → `process exit 0` [log] — `onboarding_completed=1` is written ONLY by `flow._finish`, i.e. the Finish handler ran | PROVEN |
| 14:12:28.402 | PID 8 terminates, exit 0x0 [4689] | PROVEN |
| 14:12:28 | 2956: `child exited 0` → `state after onboarding enrolled=True` → agent starting → **`tray loop starting`**; never logs return/exit; alive at 14:19:27 with MainWindowHandle 0 [log + 4689 absence + 03 CSV] | PROVEN |
| 14:09:05.325 → 14:16:27.082 | **no GuardianX.exe creation at all** — Finish launched nothing [4688 + EVTX + log] | PROVEN |
| 14:16:27.082 / :31.652 / :44.141 | 3 GuardianX launches by explorer.exe (6696, 3852, 4756) [4688] — which were desktop vs Start Menu: UNKNOWN (both parent explorer) | PROVEN (count/parent) |
| +1.8–3.7 s each | each spawns `C:\WINDOWS\system32\cmd.exe /c "ver"` (8152, 5488, 6856) → each cmd spawns conhost (10688, 10352, 3560); cmd lived 28.7 / 29.2 / 21.7 s, conhost 25.0 / 29.3 / 22.8 s, all exit 0 [4688/4689 + EVTX] | PROVEN |
| 14:17:00 / :03 / :07 | each logs "agent starting" + `tray loop starting` immediately after its cmd exits (gap after `state` = 31 / 31 / 23 s) [log] | PROVEN (timing) |
| 14:19:27 | 4 GuardianX alive (2956, 6696, 3852, 4756), all MainWindowHandle 0, Responding, WS 41.0–44.1 MB; 12 windows all hidden (2 own `…SystemTrayIcon` + IME each) [03, 04] | PROVEN |
| 14:19–14:20 | visible tray (calibrated: OneDrive, input, network, volume, clock all seen by name) has **no GuardianX**; running-apps list has no GuardianX button [08] | PROVEN |
| 14:19:57 | overflow panel open: 4 identical green shields + Windows-Security-style shield + removable-hardware icon [screenshot 141957] | OBSERVED |
| — | the 4 shields are the 4 GuardianX processes' icons (4 = 4 live processes with own tray windows; 1 GuardianX NotifyIconSettings record, IsPromoted absent) | SUPPORTED INFERENCE |
| at collection | HKCU Run\GuardianX = `"C:\…\Programs\GuardianX\GuardianX.exe"` (length 63) — user chose Autostart Enabled (screenshot 141207) | PROVEN (value) |
| window | 0 Application-log events for GuardianX; 0 FATAL/ERROR lines; every GuardianX-related exit 0x0 | PROVEN |

### Central question — why did "Finish & Open GuardianX" appear to do nothing?
- SUPPORTED by evidence: **GuardianX was already running and remained resident with no visible
  UI, in tray-only mode.** The Finish handler ran (PROVEN), closed the wizard process (PID 8,
  exit 0), and the parent agent 2956 — started by Setup at 14:08:57, alive throughout —
  continued into `tray loop starting` (PROVEN). No new process was launched (PROVEN) because
  the code launches none: `ready.py:112` → `flow._finish` → `set_client_state(
  "onboarding_completed")` → `_on_completed` is None (`run_onboarding_cli` passes nothing) →
  `root.destroy()`; `main.py` then runs `TrayApp.run()`, which creates no window
  (`grep`: the only `Popen` in agent/src is `_launch_ui_subprocess`; no Toplevel/deiconify/
  ShellExecute anywhere).
- REJECTED by evidence: never launched (agent 2956 alive); launched-then-exited (no GuardianX
  exit except the wizard's own exit 0); wrong executable/path (no launch attempted); blocked
  (no failure event, no error); missed by audit (auditing proven by self-test + 140 creations
  incl. GuardianX's own; agent.log independently shows no new process).
- ROOT CAUSE (PROVEN, code + runtime): the "Open GuardianX" action is unimplemented — the
  product has no window to open; post-onboarding normal state is a tray icon only, and that
  icon is not in the visible tray (PROVEN at 14:19, calibrated). The button label and the
  screen's own body text ("It will reside in your system tray near the Windows clock")
  contradict each other on the same screen (OBSERVED, screenshot 141220).

### New mechanism — console child + startup stall (OI-03, OI-21)
- PROVEN: 3/3 explorer-launched agents ran `cmd.exe /c "ver"` (+ conhost) and did not reach the
  tray until it exited (22–31 s).
- PROVEN (code): CPython 3.14 `platform.system()` → `uname()` → `win32_ver()` → `_win32_ver()`
  tries WMI (`_wmi_query`); on `OSError` it falls back to `_syscmd_ver()` →
  `subprocess.check_output('ver', shell=True)` → `<ComSpec> /c "ver"` — character-identical to
  the audited command line; bundled python314.dll is byte-identical to the host's
  (F1722BD3…). The only `platform.system()` caller between the `state` and `agent starting`
  log lines is `derive_device_id()` → `get_machine_guid()` (`device_id.py:24`, `main.py:235`);
  pynput/pystray/psutil/PIL/yaml/tkinter make no such call (grep of the build venv).
- UNKNOWN: why WMI failed for these 3 processes but not for 2956, PID 8, or any of run 1's 19
  (WMI busy during Defender/TrustedInstaller activity is plausible, not shown); why `ver` took
  21–29 s (conhost creation itself lagged 2.7–6.2 s, consistent with load, not shown).
- UNKNOWN: whether a console window was visible — `shell=True` sets `STARTF_USESHOWWINDOW`
  + `SW_HIDE` (`subprocess.py:1524-1525`); no WindowsTerminal/OpenConsole process appeared;
  the user reported no terminal in this run.
- CORRECTION: the earlier statement "source shows no console path (console=False; children are
  only sys.executable)" (H3, Steps 2–4) was WRONG — it ignored indirect stdlib subprocess calls.

### Observations for other items (recorded, not acted on)
- OI-06/OI-09/OI-10 visually confirmed on Review (device hash shown; answers masked).
- Near-duplicate security questions accepted ("whats my firstname" / "what's my first name?" /
  "what's my first namee") → OI-22.
- Privacy: screenshot 141207 shows what appears to be a real personal email address (the run
  was meant to use fictional data). Preserved as received; flagged to the user for redaction.
- Probe [B] (window diff) is blind to the overflow flyout on build 26200: it reported 0 new
  windows while screenshot 141957 shows the panel open. Tooling limitation, not a product fact.
- Collector was run as `powershell -File` (elevated), not `.\` — no effect on evidence.

## F5 — rule-outs — NOT STARTED

## Proven root cause — NONE YET

## F6 — Architecture Decision Record (D5 DEFERRED) — NOT STARTED

## Corrections from the fix loop's independent reviews (2026-10-08)
- F4b "participant cannot reach Start Session" → OVERSTATED: icon reachable in the overflow.
- F4b "probe [B] blind to the overflow on build 26200" → UNPROVEN: the kit told the operator to
  click back into PowerShell before probing, which dismisses the flyout.
- F4b "python314.dll byte-identical" says nothing about platform.py (it lives in the PYZ);
  review A proved 63/63 frozen platform functions == C:\Python314\Lib\platform.py.
- OI-21: WMI failure is the trigger; the 21.7–29.3 s are spent inside cmd.exe.
- NEW-A2 PROVEN before fix (pystray answers WM_QUERYENDSESSION with 0 = veto); real Restart
  Manager returned 351 without the fix, 0 with it (review C).
