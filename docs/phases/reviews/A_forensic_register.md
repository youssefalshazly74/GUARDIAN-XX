# A — Independent forensic issue register (Phase 2, Step 4 / 4b evidence)

Reviewer: independent forensic engineer (fresh context, read-only). Date: 2026-10-08.
Scope: claims C1–C6 plus any additional material issue. Nothing was executed against the
product: no GuardianX.exe, installer, uninstaller, wizard or test suite run; no registry or
`~\.guardianx` access on the host. Python was run only from the scratchpad with `-I` and
`PYTHONDONTWRITEBYTECODE=1`; no repo module was imported.

Tag vocabulary: **PROVEN** (primary evidence or code, re-derived here) · **OBSERVED** (seen in
a primary artefact, no causal claim) · **SUPPORTED INFERENCE** (best explanation consistent with
all evidence, not directly demonstrated) · **UNPROVEN/UNKNOWN**.

---

## 0. What I verified independently before relying on anything

| Check | Result | Tag |
|---|---|---|
| step4b_vm: SHA-256 of all 9 files vs `99_MANIFEST_SHA256.txt`; manifest itself vs `PRESERVED_SHA256.txt` (E916B641…); 4 screenshots + 4 kit files vs `PRESERVED_SHA256.txt` | all match | PROVEN |
| step4_vm: SHA-256 of 7 files vs its `99_MANIFEST_SHA256.txt` | all match | PROVEN |
| Raw EVTX parsed myself (`Get-WinEvent -Path`, EventData XML), not the kit CSVs | step4b: 287 events (140×4688, 147×4689), 14:04:29.910–14:19:34.687. step4: 151 events (87×4688, 64×4689), 00:50:55.846–01:08:38.056 | PROVEN |
| Collector summary `02_collect_summary.txt` (step4b) rows used below, cross-checked against my EVTX parse (GuardianX creations, cmd/conhost children, setup exit codes, counts) | no discrepancy found | PROVEN |
| `dist\GuardianX\GuardianX.exe` SHA-256 | `2E834CA9…C5BE` = hash the VM collectors reported for the installed exe (collector-reported, both runs) | PROVEN (host file) / OBSERVED (VM side) |
| Frozen code == current source: I parsed the exe's CArchive + PYZ and compared bytecode, constants and names of **every** `agent.*` module (45) and the `main` script against a fresh `compile()` of the repo files | 46/46 SAME | PROVEN |
| Bundled stdlib `platform` == `C:\Python314\Lib\platform.py` (3.14.0): bytecode + non-code constants of all 63 functions compared | 63/63 identical; `_syscmd_ver` carries `('ver','command /c ver','cmd /c ver')` | PROVEN |

The source read in this register is therefore exactly the code that ran in both VM runs.

---

## 1. Claims C1–C6 — verdicts

### C1 / OI-01 — "Finish & Open GuardianX" opens nothing — **CONFIRMED (with one correction)**

**Observed behaviour (clean rerun, VM clock).**
- 14:08:57.918 GuardianX **2956** created by Setup helper `is-8NQFAH0Z3I.tmp` (PID 4652) — EVTX 4688. PROVEN.
- 14:09:05.325 2956 creates **PID 8** `GuardianX.exe --onboarding` — EVTX 4688; `09_agent.log` l.5–6. PROVEN.
- Screenshot `141220.png` (≈14:12:20): Step 10/10 "Setup Complete!", button "Finish & Open GuardianX". OBSERVED.
- 14:12:27 PID 8 logs `onboarding window closed enrolled=True onboarding_completed=1`, `process exit exit_code=0` (log l.7–8); 14:12:28.402 EVTX 4689 PID 8 Status 0x0. PROVEN.
  `onboarding_completed` is written **only** at `flow.py:154` inside `_finish` (grep of agent/src), so the Finish handler ran. PROVEN.
- 14:12:28 2956: `child exited … exit_code=0` → `state after onboarding enrolled=True` → `agent starting` → `tray loop starting` (log l.9–12); never logs `tray loop returned`/exit; alive at 14:19:27 (`03_live_guardianx_processes.csv` row 2, MainWindowHandle 0); owns only hidden windows (`04_guardianx_windows.txt` l.3–4, 10). PROVEN.
- No process created by PID 8 at all, and no GuardianX-parented creation between 14:09:05.325 and 14:16:30.805 (the first `cmd.exe`); no GuardianX.exe creation between 14:09:05.325 and 14:16:27.082 (EVTX). PROVEN.

**Root cause (PROVEN, code).** `ready.py:111-113` `PrimaryButton(text="Finish & Open GuardianX", command=self._on_finish)` → `flow._mount_step` passes `on_finish=self._finish` (`flow.py:119-126`) → `_finish` (`flow.py:152-157`) sets `onboarding_completed`, calls `_on_completed` which is `None` because `run_onboarding_cli` calls `run_onboarding(store=store)` with no callback (`main.py:137`, `flow.py:170-173`), then `close()` → `root.destroy()` → mainloop returns → `run_onboarding_cli` returns 0 (`main.py:134-145`). The parent, blocked in `_launch_ui_subprocess(..., wait=True)` (`main.py:223`, `87-91`), continues to `TrayApp(...).run()` (`main.py:262-270`), which only creates a pystray icon (`tray.py:204-225`). The agent has **no window of any kind** to open: the only `Popen` in agent/src is `main.py:87` (`--onboarding`/`--settings`). The label promises an action the product does not implement, and the same screen's body says "It will reside in your system tray" (`ready.py:66-70`).

**Correction to the existing conclusion.** OPEN_ITEMS OI-01 Step-4b says the participant "cannot reach Start Session from the promised UI". The tray icon **was** reachable: screenshot `141957.png` shows the overflow flyout open with four GuardianX shield icons (see C4). Start Session is reachable but undiscoverable (hidden overflow, no window, no notification). Severity unchanged.

- Affected requirement: Directive Phase 2 — Ready screen "tray icon live, app enrolled, not yet collecting" and "check the icon actually shows up in taskbar, tray and Start Menu" (IMPLEMENTATION_DIRECTIVE.md:167,173); PROJECT_CONTEXT §5 "a small tray icon shows whether it's currently running".
- Severity: **MATERIAL**.
- Fix direction: decide the visible normal state (OI-16/D5); either implement an actual "open" target and route Finish + every relaunch to it, or relabel Finish and the Ready copy so that they describe a tray-only product truthfully, and tell the participant where the icon is.
- Verification: clean VM, human-operated; 4688 auditing + screenshot at Finish+5 s and +60 s; assert the promised surface is visible (window enumerated **visible**, or icon enumerated in the visible tray); and a unit test that Finish invokes the open action.

### C2 / OI-21 (and OI-03) — 22–31 s stall + `cmd.exe /c "ver"` child — **CONFIRMED, with a precision on where the time goes**

**Observed (EVTX step4b, 4688/4689; log second resolution):**

| Agent | created | `state` log | `cmd /c "ver"` created → ended (lifetime) | conhost (parent = cmd) | `agent starting` | state→agent starting |
|---|---|---|---|---|---|---|
| 6696 | 14:16:27.082 | 14:16:29 | 8152: 14:16:30.805 → 14:16:59.492 (28.7 s), 0x0 | 10688: 14:16:37.033 → 14:17:02.073 | 14:17:00 | 31 s |
| 3852 | 14:16:31.652 | 14:16:32 | 5488: 14:16:33.493 → 14:17:02.742 (29.2 s), 0x0 | 10352: 14:16:36.234 → 14:17:05.562 | 14:17:03 | 31 s |
| 4756 | 14:16:44.141 | 14:16:44 | 6856: 14:16:45.898 → 14:17:07.642 (21.7 s), 0x0 | 3560: 14:16:47.202 → 14:17:10.004 | 14:17:07 | 23 s |

All PROVEN. Not observed for 2956 or PID 8 (step4b), for any of the 19 agents in run 1 (0 GuardianX-parented processes in its EVTX; every run-1 agent logged `state`→`agent starting` within ≤1 s, `07_agent.log` l.24–118), nor on the host (step3_f2 `D_scratch_agent_log.txt`, same-second). So "some launches" is accurate: 3 of 3 Explorer launches in the clean rerun, 0 of 26 other observed starts.

**Exact call site (PROVEN).** On the agent path the only `platform.system()` call between the `state` log (`main.py:212`) and `agent starting` (`main.py:247`) is `derive_device_id()` (`main.py:235`) → `get_machine_guid()` → `platform.system()` (`device_id.py:24`). `get_physical_screen_size`, `config.*` and `CollectorSession.__init__` make no `platform`/subprocess call (grep). Other callers: `autostart.py:41,65` (Settings / Review only), `review.py:71,145` and `settings.py:136` via `derive_device_id` (UI processes only).

**Exact stdlib path (PROVEN, C:\Python314\Lib\platform.py, identical to the frozen copy):** `system()` (l.1083) → `uname()` (l.985; `os.uname` absent on Windows → `system='win32'`) → `win32_ver()` (l.464) → `_win32_ver()` (l.405) → `_wmi_query('OS', …)` (l.338) raises `OSError` → `_syscmd_ver()` (l.283) → `subprocess.check_output('ver', …, shell=True)` (l.303-309) → `subprocess.py:1523-1543` builds `'{ComSpec} /c "{args}"'` = `C:\WINDOWS\system32\cmd.exe /c "ver"`, character-identical to the audited command line. `check_output` blocks until cmd exits, which is why each `agent starting` follows its cmd exit within ≤1 s. `_wmi_query` sets `_wmi=None` on failure and `uname()` caches, so exactly one `ver` per process — matches 1 cmd per agent. The `_syscmd_ver` path is reachable **only** if `_wmi_query` raised `OSError` (with WMI success `version` and `release` are non-empty, so `uname()`'s own `_syscmd_ver` fallback is skipped). `_wmi.pyd` is present in `dist\GuardianX\_internal`.

**Could anything else produce it? — NO (PROVEN for Python code; SUPPORTED INFERENCE for native code).** I scanned the constants of all 361 code objects in the frozen exe (PYZ + CArchive scripts): the only `ver` strings are in `platform`; the only ComSpec use is `subprocess`. No third-party package in the build site-packages (pystray 0.19.5, pynput 1.8.2, Pillow 12.1.0, psutil 7.2.2, PyYAML 6.0.3, six) calls `platform.system/uname/win32_ver` outside tests; Pillow's `ImageShow` shell=True path runs only on `Image.show()`. Among bundled native binaries only `tcl86t.dll` contains "cmd.exe /c" (Tcl `exec`), never invoked by the agent and not in Python's `/c "…"` quoting form.

**Precision the existing record lacks.** The WMI failure is the *trigger*; it is not where the time went. State→cmd creation is ≤1.9 s in all three cases (this bounds the WMI attempt plus screen query); 21.7–29.3 s is spent inside `cmd.exe`'s own lifetime, with its conhost created 2.6–6.2 s after cmd. Why `cmd /c ver` took that long, and why WMI failed only for these three, are **UNKNOWN**. Leads, not conclusions: TrustedInstaller/TiWorker servicing (14:14:36/14:14:42) and Defender MpCmdRun activity (14:12–14:14) in the window; the last WmiPrvSE.exe in the window (9884) exited at 14:15:40.730 and **no WmiPrvSE.exe was created** between then and the collector's at 14:19:28, i.e. none was spawned in response to the three agents' queries.

**Console window visibility — UNKNOWN (SUPPORTED INFERENCE: not visible).** `subprocess.py:1523-1525` sets `STARTF_USESHOWWINDOW` + `SW_HIDE` for shell=True; no `CREATE_NO_WINDOW`, so a console (conhost) is still allocated, as observed. No WindowsTerminal.exe/OpenConsole.exe was created in either audit window, so no default-terminal handoff occurred. No screen capture exists for 14:16:30–14:17:10, and the operator reported nothing visible in this run. Whether SW_HIDE fully suppresses a flash on this build cannot be settled from the evidence.

- Affected requirement: startup reliability / "every failure visible" (main.py docstring, notify.py); PROJECT_CONTEXT §9 AV risk (a hook-installing agent spawning `cmd.exe` is a heuristic red flag).
- Severity: **MATERIAL** (agent silently unreachable 22–31 s; spawns shell; drives repeated launches → C3).
- Fix direction: replace every `platform.system()` with `sys.platform == "win32"` / `os.name`; forbid `platform.system/uname/win32_ver/platform()` in agent/src by test.
- Verification: unit test that patches `subprocess.Popen` and `platform.uname/system` to raise during `run()` startup and `derive_device_id()`; mutation check; then a VM rerun under 4688 auditing showing 0 GuardianX-parented processes across ≥3 Explorer launches, plus `state`→`agent starting` < 2 s.

### C3 / OI-02 — Multiple agents coexist; each has its own tray window — **CONFIRMED**

- Step4b: 4 agents alive at 14:19:27 (2956, 6696, 3852, 4756), same exe, same home/db (`03_live…csv`; log l.1,13,16,19). PROVEN. Each owns **two** hidden `guardianx<id>SystemTrayIcon` windows + one IME window; 0 visible (`04_guardianx_windows.txt`). PROVEN. Four identical shields in the overflow (`141957.png`). OBSERVED.
- Run 1: 19 agents alive at once, two install paths (C:\…\Programs and E:\step4), 0 terminated in the window, 57 hidden windows (`02_analysis.txt` decoded l.43–168; EVTX shows no 4689 for any of them). PROVEN. Host: 3 launches → 3 agents (`D_timeline.json`). OBSERVED.
- Root cause (PROVEN, code): `run()` (`main.py:168-273`) has no instance guard; the only mutex is `Local\GuardianX_Settings_Instance` for Settings (`main.py:114-131`). Explorer keeps one NotifyIconSettings record per exe path, not per process (1 record for 4 processes), so the registry view under-counts instances.
- Consequences (SUPPORTED INFERENCE from code, not exercised in the VM — no Start Session was pressed): all instances share one SQLite buffer and one `local_sessions` table with no uniqueness on `status='active'` (`sqlite_store.py:77-81,278-322`). A later instance adopts an existing active session at construction (`tray.py:76-80`); pressing Resume there runs a second collector with real hooks on the same session_id → the same input recorded twice; Quit in any instance ends the shared session (`tray.py:135-148`) while another keeps writing. Two un-enrolled launches would open two onboarding wizards. Autostart at login + a shortcut click guarantees two agents.
- Severity: **MATERIAL** (data integrity of a train-once dataset).
- Fix direction: per-user named mutex acquired first thing in `run()`; second launch signals the first (bring its surface forward) and exits 0; same mutex name declared as Inno `AppMutex`.
- Verification: unit test through the real guard (second `run()` exits without starting a collector); VM: ≥3 launches → exactly 1 GuardianX.exe, 4688 shows the extras exiting; duplicate-collection xfail turned into a passing regression.

### C4 — Tray icon not in the visible notification area; whether in the overflow — **PARTLY CONFIRMED; the "not in overflow" reading is REFUTED**

- Visible area: UIA probe [A] enumerated 24 named taskbar elements (OneDrive, input indicator, network, volume, clock, running apps…) and no GuardianX (`08_tray_probe.txt` l.3-33); screenshot `141957.png` shows no GuardianX in the visible tray or as a taskbar button. PROVEN (calibrated negative).
- Overflow: screenshot `141957.png` (14:19:57, during the collector's pause) shows the overflow flyout **open with four green shield icons** matching the GuardianX mark, plus a Windows-Security shield and a removable-hardware icon. OBSERVED. That the four shields are the four agents' icons: SUPPORTED INFERENCE (4 icons = 4 live processes with own tray windows; same mark as `tray.make_icon_image`).
- The kit's automated overflow result ([B] 0 new windows; [C] list identical to [A], "GuardianX-named = 0") is **not valid evidence of absence**. The kit's own human step (`step4b_2_collect.ps1` l.166-169) tells the operator to open the flyout, then "click back into THIS window … and press Enter"; Windows light-dismisses the overflow flyout when focus moves, so [B]/[C] most likely ran with the flyout already closed (SUPPORTED INFERENCE); [C] also searches only the `Shell_TrayWnd` subtree, while the Win11 flyout is a separate top-level window. FORENSIC_REPORT F4b's explanation "probe [B] is blind to the overflow flyout on build 26200" is UNPROVEN; either way the probe proves nothing about the overflow.
- Cause of hiding: NotifyIconSettings record `IsPromoted=absent` (step4b collector §3; run 1 likewise). Windows 11 places non-promoted icons in the overflow by default. SUPPORTED INFERENCE (OS behaviour, consistent with the screenshot).
- Affected requirement: Directive Phase 2 l.167/173; Ready copy "near the Windows clock" (`ready.py:66-68`) is inaccurate on Win11 defaults.
- Severity: **MATERIAL** as part of OI-01 (the only UI is hidden by default); an app cannot programmatically promote its icon, so this is solved by product design (OI-16), not a tray tweak.
- Verification: screenshot with overflow open taken **before** focus leaves the flyout, or a UIA probe that enumerates the flyout window itself with a positive control (another known overflow icon).

### C5 / OI-19 — HKCU Run\GuardianX empty in run 1, non-empty in clean rerun; installer writes "" — **CONFIRMED: mechanism PROVEN by vendor documentation; the actual write remains SUPPORTED INFERENCE**

- Observed: run 1 at 01:08:40 `HKCU Run\GuardianX: PRESENT -> ` (empty or whitespace-only data) (`02_analysis.txt` decoded l.185; script `VM_FILES\step4\step4_2_collect.ps1` l.211-212 prints `$run.GuardianX`). OBSERVED. Clean rerun: baseline ABSENT at 14:04 (`01_prepare.txt` l.15); at 14:19 PRESENT, length 63, `"C:\Users\seifa\AppData\Local\Programs\GuardianX\GuardianX.exe"` (`02_collect_summary.txt` l.83); Review screen shows "Windows Autostart: Enabled" (`141207.png`). OBSERVED.
- Script: `installer.iss` l.56 `Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "GuardianX"; ValueData: ""; Flags: dontcreatekey uninsdeletevalue`. PROVEN.
- Inno Setup 6 documentation (local `C:\Program Files (x86)\Inno Setup 6\ISetup.chm`, topic `topic_registrysection.htm`, decompiled to scratch): *"dontcreatekey — Setup will not attempt to create the key or any value **if the key did not already exist**"*; *"If none (the default setting) is specified [ValueType], Setup will create the key but not a value."* With `ValueType: string` and the Run key present (it is a standard per-user key; OneDrive is installed on this VM), Setup writes `GuardianX = ""` (REG_SZ) on every install. PROVEN (documented semantics).
- The application cannot write an empty value: `set_autostart(True)` writes `command or get_default_command()` and `get_default_command()` returns `'"<sys.executable>"'` when frozen (`autostart.py:24-33`, `56-81`, write at l.71); `set_autostart(False)` deletes. PROVEN (code).
- Sequence consistency: run 1 — install #1 (00:52:39, exit 0) over an already-enrolled profile writes ""; no onboarding follows (enrolled) so nothing rewrites it; uninstall (01:01:05, exit 0) deletes it (`uninsdeletevalue`); install #3 (01:01:21, exit 0) re-creates ""; collector sees "" at 01:08. Clean rerun — Setup (14:07–14:09) writes "", then Review→Confirm in PID 8 overwrites it with the exe path before 14:12:27. Both SUPPORTED INFERENCE: there is no registry audit trail of the writes themselves, and run 1's pre-install Run value was not recorded.
- Consequences (PROVEN by code): any reinstall/upgrade of an enrolled participant silently replaces their autostart command with "" (onboarding does not re-run), so autostart stops; `is_autostart_enabled()` returns `bool("") == False` (`autostart.py:49`) while `client_state.autostart` stays `"1"` (`review.py:195`) — Settings and store disagree. A participant who opted **out** still gets an empty Run value from Setup until onboarding deletes it.
- Also contradicts the comment at `installer.iss:50-55` ("`dontcreatekey` means setup never creates it"). PROVEN.
- Severity: **MATERIAL** (silently overrides a recorded participant choice on every upgrade; Phase 3 will ship updates).
- Fix direction: declare the entry with `ValueType: none` (no value created at install) keeping `uninsdeletevalue`; or move Run-value removal into `[UninstallDelete]`-equivalent `[Code]`. Correct the misleading comment.
- Verification: controlled VM install over (a) no value, (b) a participant-written command; export the Run key before/after each install and uninstall; expect: (a) still absent, (b) unchanged, uninstall removes it.

### C6 / OI-20 — Uninstall left agents running and the exe on disk; setup #2 exit 0x5 — **CONFIRMED as observed; cause of 0x5 remains UNPROVEN**

- `installer.iss` has **no** `AppMutex`, no `CloseApplications` (so the default `yes` applies), no `[UninstallRun]`, no `[Code]`, no `[UninstallDelete]`. PROVEN (file read, 59 lines).
- Uninstall: `unins000.exe` PID 7000 (parent sihost.exe — i.e. Settings › Apps) 01:01:05.006 → 0x0 at 01:01:09.636; clone `_unins.tmp` 3868 → 0x0 at 01:01:16.347 (EVTX). PROVEN. The 7 agents from the C:\ install created before it (8680, 1212, 8728, 8376, 4556, 7540, 2984) have no 4689 and are listed alive at 01:08:40 (`02_analysis.txt` l.71-86). PROVEN.
- Exe on disk: the run-1 collector hashes `%LOCALAPPDATA%\Programs\GuardianX\GuardianX.exe` (`step4_2_collect.ps1` l.199-201) and printed a hash at 01:08:40 rather than "NOT FOUND"; install #3 targeted `E:\step4\GuardianX` (its agent 8040 runs from there; shortcuts repointed to E:), so the C:\ file is a leftover of the uninstall. PROVEN (path + timing) / OBSERVED (collector-reported).
- Setup #2: `GuardianX_Setup…exe` PID 9184 00:55:00.643 and helper 5624 → both **0x5** at 00:55:25.7 while 8680 was running (EVTX). PROVEN. Inno docs (`topic_setupexitcodes.htm`): 5 = *"The user clicked Cancel during the actual installation process, or chose Abort at an Abort-Retry-Ignore box"*; a Preparing-to-Install refusal would be 7/8. So Setup passed Preparing-to-Install and was cancelled/aborted during installation. PROVEN (semantics). Whether it was an Abort on the locked `GuardianX.exe` (vs a user Cancel) is UNPROVEN: no `/LOG`, no screenshot. SUPPORTED INFERENCE only.
- Why Restart Manager could not help (SUPPORTED INFERENCE, not executed): pystray's window procedure handles only WM_DISPLAYCHANGE, its private WM_STOP, its notify message and WM_TASKBARCREATED (`site-packages/pystray/_win32.py:42-46`); WM_QUERYENDSESSION/WM_ENDSESSION/WM_CLOSE fall to DefWindowProc, and agent/src registers no shutdown/console-ctrl/atexit handler (grep). An RM "graceful" shutdown therefore does not end the process. The Inno uninstaller has no Restart Manager step and, without `AppMutex`, no running-instance check.
- Affected requirement: consent withdrawal by uninstall (AGENT_BRIEFING §4 spirit: no collection without consent); clean-VM install/uninstall gate.
- Severity: **MATERIAL** (an "uninstalled" agent keeps running with input hooks if a session was active; upgrade fails while running).
- Fix direction: instance mutex (C3) + `AppMutex` with the same name (Setup and Uninstall then refuse while running); and/or a `[Code]` step that asks the running agent to quit cleanly (flush + end session) before files are replaced/removed; handle WM_QUERYENDSESSION/WM_ENDSESSION in the agent (see NEW-A2).
- Verification: VM with an agent running **and a session active**: run Setup (expect the AppMutex prompt or a clean stop, then success, exit 0) and Uninstall (expect no GuardianX.exe afterwards, install dir gone, final epoch flushed, session ended); 4688/4689 + Setup `/LOG`.

---

## 2. Additional issues

### NEW-A1 — Duplicate collection path through shared session state (extends OI-02)
- Observed/Root cause: see C3 consequences. `local_sessions` has no guard against two `active` rows or two writers; `TrayApp.__init__` adopts the newest active session in every new instance (`tray.py:76-80`). SUPPORTED INFERENCE (code; unit-level F3 evidence exists per OPEN_ITEMS, not re-run by me).
- Severity: MATERIAL (folds into OI-02's fix, but must have its own regression test).
- Verification: two-process test with real store: second instance must not start a collector; DB invariant "≤1 active session".

### NEW-A2 — No OS shutdown/logoff handling: final partial epoch lost and the session left `active`
- Code (PROVEN): no WM_QUERYENDSESSION/WM_ENDSESSION, `SetConsoleCtrlHandler` or atexit path in agent/src; pystray's window does not translate end-session into `icon.stop()` (`_win32.py:42-46`); worker threads are daemons (`collector.py:182-183`). `stop()`'s final flush (`collector.py:193-204`) is reachable only from tray actions and the hook-failure path.
- Effect (SUPPORTED INFERENCE, not executed): shutting the laptop down mid-session — which PROJECT_CONTEXT l.51 names as a normal way to end a session — terminates the process without flushing up to one epoch and without `end_local_session`; on next launch the stale `active` row is adopted and Resume continues the pre-reboot session_id (with `started_at_ms` from a previous boot's `perf_counter` base).
- Severity: MATERIAL candidate (data loss + session-boundary corruption in a train-once dataset).
- Fix direction: handle end-session in the agent's message loop (stop collector, flush, end session within the OS time budget); on startup, close any `active` session left by a dead process with an explicit reason.
- Verification: VM, session active, `shutdown /r`; after reboot inspect `epochs` (last row timestamp vs shutdown time) and `local_sessions` (status/ended_reason).

### NEW-A3 — Tkinter/Tcl/PIL.ImageTk are loaded in the steady-state tray agent (relates to OI-18)
- PROVEN (code): `main.py:50-52` imports `ui.onboarding.flow` (`import tkinter` l.8, all ten screens), `ui.settings` (`import tkinter`, `ttk`) and, via `ui.components`, `PIL.ImageTk` at module level, so `_tkinter.pyd` + `tcl86t.dll` + `tk86t.dll` are loaded in every agent process, including tray-only ones. Build Spec §03 note 2026-09-15 (Ruling C) states steady-state collection runs "with only CPython, Win32 DPI, collector hooks, and the Pystray tray icon".
- Effect on RSS: UNKNOWN magnitude; a plausible part of the 42 MB frozen idle vs 29.36 MB gate gap (OI-18).
- Severity: NON-GATING now; becomes MATERIAL if the D7 frozen profile fails RAM_GATE_MB.
- Fix direction: import UI modules lazily inside `run_onboarding_cli`/`run_settings_cli`.
- Verification: `sys.modules` assertion test on the agent path; frozen-process profile.

### NEW-A4 — Ready-screen pinning guidance points at a taskbar button that disappears on Finish (refines OI-12)
- OBSERVED: the only GuardianX taskbar button is the wizard window (`140917.png`, `141220.png`); after Finish no GuardianX taskbar button exists (`141957.png`; `08_tray_probe.txt` running-apps list). PROVEN (code: no window after Finish). Pinning is possible only while screen 10 is open, and the pinned button then launches another tray-only agent (C1 + C3).
- Severity: NON-GATING by itself (OI-12 classification stands), but the Ready copy and the Phase 6 "taskbar-pin prompt works" check (Directive l.264) depend on the OI-01 decision.

### NEW-A5 — Uninstall leaves `~\.guardianx` (enrollment state, buffer, log); reinstall skips onboarding/consent
- OBSERVED: run 1 — after uninstall + reinstall every agent logs `state enrolled=True onboarding_completed=1` (`07_agent.log` l.59-118); the installer has no data cleanup. Whether this is intended is not specified (build_spec has no uninstall clause; grep).
- Severity: UNPROVEN as a defect — needs a ruling (retention vs. consent re-confirmation on reinstall; what uninstall means for withdrawal).

### NEW-A6 — First launch after install took ≥7 s before any Python code ran, with no feedback
- OBSERVED: 2956 created 14:08:57.918; first log line 14:09:05 (`09_agent.log` l.1); wizard visible by ≈14:09:17 (`140917.png`). Later Explorer launches reached their first log line in ~1 s. Cause UNKNOWN (first-run Defender scan of new binaries is plausible, not shown).
- Severity: NON-GATING (contributes to "nothing happened" perception); record in the clean-VM checklist.

### NEW-A7 — `agent.log` contents and growth
- OBSERVED: lifecycle lines record the Windows profile path/username (`home=C:\Users\seifa`, host: `C:\Users\seif alaa`) and are appended on every start with no rotation (`notify.py:50-57`). No password, answer, email or keystroke content is logged anywhere (all `notify.log` call sites reviewed; `DevStubEnrollmentClient` cannot raise with payload data).
- Severity: NON-GATING (local file; becomes relevant if logs are ever collected for support — strip the user path, cap size).

### NEW-A8 — Evidence-handling / kit defects (not product defects)
- `141207.png` shows what appears to be a real personal email address despite the kit's "FICTIONAL data only" rule (README_STEP4B.txt l.14); the evidence sits in an untracked `.claude/` folder that could be committed. Already flagged in FORENSIC_REPORT; still unredacted.
- Overflow probe design (C4) invalid; run-1 install #3 went to `E:\step4\GuardianX` (the kit drive) — reason UNKNOWN (operator choice is the only mechanism I can see: the uninstall had removed the uninstall entry so `UsePreviousAppDir` could not apply); run-1 `01_prepare` did not record the pre-install Run value, so C5's run-1 sequence cannot be fully proven.

---

## 3. Corrections to existing conclusions (OPEN_ITEMS.md / FORENSIC_REPORT.md)

1. **OI-01 "participant cannot reach Start Session from the promised UI"**: overstated. The icon was in the overflow (`141957.png`); Start Session is reachable but hidden/undiscoverable. Severity unchanged.
2. **F4b "Probe [B] is blind to the overflow flyout on build 26200"**: UNPROVEN. The kit instruction itself moves focus away before [B]/[C] run, which dismisses the flyout. Treat [B]/[C] as void, not as a platform limitation.
3. **F4b "bundled python314.dll is byte-identical"** is not evidence about `platform.py`, which lives in the PYZ, not in the DLL. The stronger fact now holds: all 63 functions of the frozen `platform` module match `C:\Python314\Lib\platform.py`, and all 46 frozen `agent` modules/scripts match the current source.
4. **OI-21 wording "stall caused by WMI failure"**: WMI failure is the trigger only. ≤1.9 s precedes cmd creation; 21.7–29.3 s is spent inside `cmd.exe`. The fix (`sys.platform`) removes both. Also note: no WmiPrvSE.exe was spawned for those queries (lead only).
5. **OI-19 "LIKELY HYPOTHESIS, not proven"**: the installer behaviour is PROVEN by Inno's own documentation plus the app being unable to write "". What is still SUPPORTED INFERENCE is the actual run-1 write order. A controlled install remains the right *verification of the fix*, not a precondition for classifying the cause.
6. **OI-20 "consistent with Abort on a locked file"**: exit 5 rules out a Preparing-to-Install refusal (7/8). Setup was cancelled or aborted *during installation*. Cancel and Abort are not distinguishable without `/LOG` or operator testimony.
7. **OPEN_ITEMS OI-21 "AFFECTED: … autostart.py:41,65"**: correct, but those calls run only in the Review/Settings processes. The agent-path stall is `device_id.py:24` via `main.py:235`. Review (`review.py:71`) also calls `derive_device_id()` while building the screen, so the wizard can hit the same stall (not observed in this run).

## 4. Summary table

| ID | Verdict / status | Severity |
|---|---|---|
| OI-01 (C1) | CONFIRMED, root cause PROVEN (code + runtime); "cannot reach" corrected | MATERIAL |
| OI-21 / OI-03 (C2) | CONFIRMED; call site and stdlib path PROVEN; no other producer; time is in cmd.exe; visibility UNKNOWN (likely hidden) | MATERIAL |
| OI-02 (C3) | CONFIRMED (PROVEN); duplicate collection SUPPORTED INFERENCE in VM | MATERIAL |
| C4 | Visible-tray absence PROVEN; overflow presence OBSERVED (screenshot); "not in overflow" REFUTED | MATERIAL (part of OI-01) |
| OI-19 (C5) | Mechanism PROVEN (docs + code); write order SUPPORTED INFERENCE | MATERIAL |
| OI-20 (C6) | Observations PROVEN; no AppMutex/handling PROVEN; cause of 0x5 UNPROVEN | MATERIAL |
| NEW-A1 | Shared active session across instances | MATERIAL (with OI-02) |
| NEW-A2 | No shutdown/logoff flush; stale active session | MATERIAL candidate |
| NEW-A3 | Tk/Tcl loaded in tray agent | NON-GATING / TBD (OI-18) |
| NEW-A4 | Pin guidance vs no taskbar button | NON-GATING |
| NEW-A5 | Data dir survives uninstall; reinstall skips consent | needs ruling |
| NEW-A6 | ≥7 s silent first launch | NON-GATING |
| NEW-A7 | Log contains user path, no rotation | NON-GATING |
| NEW-A8 | Evidence PII / kit probe defects | evidence handling |
