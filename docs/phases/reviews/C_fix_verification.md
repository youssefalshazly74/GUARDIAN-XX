# C — Independent audit of main-agent fixes F1–F5 (Phase C)

Auditor: independent forensic engineer (same reviewer as register A; did not write the fixes).
Date: 2026-10-08. Claims audited: `.claude/phase2/FIX_VERIFICATION_LOG.md` § "Phase B".
Not run: GuardianX.exe, the installer, the uninstaller, the onboarding wizard. No real OS
keyboard/mouse hook was installed: every run used the out-of-repo `nohook_plugin` (inert
pynput listeners). The real `~\.guardianx`, HKCU Run and the real mutex name `GuardianX_Agent`
were not touched (all experiments used unique `GX*_<uuid>` names). No commits.

Verdict vocabulary: VERIFIED SOLVED · PARTIALLY SOLVED · NOT SOLVED · REGRESSED · UNPROVEN.
Evidence tags: PROVEN / OBSERVED / SUPPORTED INFERENCE / UNPROVEN.

## 0. Baseline integrity (all PROVEN)

| Item | Result |
|---|---|
| SHA-256 of every file named in Phase B (device_id de0aab40597d, autostart 57d457baef05, single_instance 698b158da336, main 74c34c7183ed, tray 73b9bd685842, installer.iss 09caf72213ff, ready b7d208d09b11, the 7 test files, collector 0b9590fd0008, sqlite_store 1abd1c05976c) | all match the log |
| `dist\GuardianX\GuardianX.exe` / `dist\GuardianX_Setup_v0.2.0.exe` | C078C36D…4DA6 / 7B608D1C…9E27, both as claimed |
| Frozen exe == fixed source: I parsed the CArchive + PYZ and compared code, constants and names of every `agent.*` module and the `main` script against `compile()` of the repo files | **47/47 SAME** (adds `agent.src.platform.single_instance`) |
| Full suite (instructed command, scratch HOME/USERPROFILE, `-p nohook_plugin`) | **510 passed, 0 xfailed**, 4 warnings (3 Pillow deprecations + 1 Tk `Variable.__del__` "main thread is not in main loop"), inert `{'keyboard': 47, 'mouse': 30}` |
| `dist` contains no `.env*`; neither binary contains `SESSION_SECRET` / `PII_ENCRYPTION_KEY` | PROVEN |
| End state: every repo file above back at its baseline hash; 0 `__pycache__` in the repo | PROVEN (re-hashed after all mutations) |

**Procedural incident (disclosed).** One of my trap runs used `python -E`, which disables
`PYTHONDONTWRITEBYTECODE`, and it wrote 9 `__pycache__` directories under `agent/`. Before that
run there were 0 (checked twice). I deleted all 9 immediately and confirmed 0 `__pycache__` / 0
`.pyc` remained. Every later run used `-B`.

---

## F1 — OI-21 / OI-03: no stdlib `platform` OS query → **VERIFIED SOLVED** (host-verifiable mechanism; VM confirmation recommended)

1. **Root cause addressed — PROVEN.** `device_id.py:110` and `autostart.py:40,64` use
   `sys.platform != "win32"`. A grep of agent/src finds no `import platform` / `from platform`.
   In the frozen PYZ, no `agent.*` code object names `system`/`uname`/`win32_ver` any more
   (old build: `device_id.get_machine_guid` and `autostart.*` did). The remaining
   `name platform` hits are `sys.platform` attribute loads. Non-agent bytecode hits are
   identical between the old and new builds.
2. **Reported behaviour solved — PROVEN on the host for the mechanism.** In a runtime trap
   (`phc/trap_startup.py`) I wrapped `platform.uname/system/win32_ver/_syscmd_ver/_wmi_query/
   version/release/machine/platform` and made `subprocess.Popen.__init__` raise. I then ran the
   real `main.main()` through the enrolled startup path with argv `--some-unknown-flag`, plus
   `autostart.is_autostart_enabled()`. Result: **0 trapped calls**, exit 0, path reached `tray
   loop starting` → `process exit 0`. `cmd /c ver` can only be produced by
   `platform._syscmd_ver`, as proven in register A, so the VM stall mechanism can no longer be
   reached from agent code.
3. **Requirement — met.** The agent no longer spawns a shell or blocks on WMI at startup.
4. **Other paths.** Onboarding (`review.py` → `derive_device_id`) and Settings (`autostart`,
   `derive_device_id`) go through the fixed functions. The only `Popen` in agent/src is
   `main._launch_ui_subprocess` (own exe, no shell). No third-party package on these paths
   calls `platform.system/uname` (register A scan).
5. **Regressions** — none found.
6. **Tests prove less than claimed — test gap (not a defect).** My mutation **MC-1** re-adds
   `__import__('platform').system()` inside `main.run()`. It **SURVIVED** all 21 tests in the
   five relevant files: the AST scan only sees `import platform` and `platform.X(` spelled with
   that exact name, and the runtime tests cover only `device_id` and `autostart`, never
   `main.run()` as a whole.
   - **Required hardening:** run `main.main()` (enrolled path, and the `--settings`/onboarding
     entry points with UI stubbed) under the trap fixture so that any stdlib-platform OS query
     or any `subprocess.Popen` other than the expected own-exe child fails.
   - **Acceptance:** MC-1 caught.
7. **Remains for the VM (confirmation only).** Clean VM, 4688 auditing, ≥3 Explorer launches
   of the C078C36D build. Acceptance: 0 GuardianX-parented `cmd.exe`/`conhost.exe`, and
   `state` → `agent starting` < 2 s for every launch.

## F2 — OI-02 / NEW-A1 / OI-13: single-instance guard → **VERIFIED SOLVED** for the invariant on the host (low-severity residuals and a test gap listed; VM confirmation recommended)

1. **Root cause addressed — PROVEN (code).** `main.run()` takes `Local\GuardianX_Agent`
   (`main.py:200-225`) before `dpi_awareness_looks_correct`, before `open_store` and before the
   onboarding launch. The handle stays in `single_instance._held` for the life of the process.
   `WinDLL(use_last_error=True)` + `ctypes.get_last_error()` make the `ERROR_ALREADY_EXISTS`
   read reliable. A `CreateMutexW` failure raises; the caller fails closed (exit 1 + error box
   + lifecycle line).
2. **Behaviour — PROVEN with real kernel objects (my stress tests):**
   - **Race:** 6 rounds × 30 concurrent `python -I -B` processes, released simultaneously on a
     wall-clock barrier, each calling the REAL `single_instance.acquire(name)`. Every round:
     `HELD 1 / BUSY 29`.
   - **Killed holder:** 3 rounds. The holder acquires and is `TerminateProcess`-ed, then 30
     contenders race. Every round: `HELD 1 / BUSY 29`, so no stale lock.
   - **Second launch during onboarding** (real `main.main()` in two threads, onboarding child
     faked and parked): exit 0, info box shown, **no second `--onboarding` child spawned**.
   - Suite: `test_single_instance.py` (real mutex, real holder process terminated) and
     `test_duplicate_collection.py` (two real `main()` runs, real collector, ≤1 running and ≤1
     active session) both pass.
3. **Requirement — met:** one agent per user session; duplicate collection through a second
   agent is impossible while the first lives.
4. **Other paths (adversarial):**
   - **Inno `AppMutex` unprefixed name.** A process created `Local\GXNS_<uuid>`; from a third
     process `OpenMutexW(SYNCHRONIZE, FALSE, "<unprefixed>")` returned **FOUND**, `Local\…` was
     FOUND, `Global\…` was NOT FOUND (err 2), and after the holder was killed: NOT FOUND.
     PROVEN at the API level. Inno's `Setup.e32` imports `OpenMutexW` (string present), which
     is consistent with this check (Inno's internal call not read: SUPPORTED INFERENCE).
   - **Squatting (low severity; needs code already running in the user's session):**
     - An Event named `Local\<name>` makes `acquire` raise `OSError(6)`, so the agent fails
       closed with "could not start … restart the computer" (exit 1).
     - A mutex with a DACL granting only SYNCHRONIZE makes it raise `OSError(5)`, with the
       same result.
     - A plain mutex squatter makes `acquire` return None, so the agent says "already running"
       and exits 0, indefinitely.
     - A `Global\` squatter has no effect.
     - No data risk (fail closed); recorded as a residual.
   - **Direct `GuardianX.exe --onboarding` while an agent holds the lock:** the wizard runs (my
     probe: `wizard ran: ['wizard shown']`, exit 0). `run_onboarding_cli` takes no lock and does
     not check `is_enrolled()`, so an enrolled participant could be re-enrolled. Reachable only
     by hand-typed argv (no shortcut, Run value or tray path passes flags). Low.
   - **Unknown flags** (`parse_known_args`) go down the agent path and are guarded (trap run
     above).
   - **`--settings` direct:** guarded by its own mutex. A failure is now logged and allowed
     (OI-13 closed as specified).
   - **Same user in two interactive sessions / elevated first instance:**
     - Per-session `Local\` cannot see across sessions (impractical on Windows 11 Home).
     - An elevated first instance's default DACL may deny a standard second instance →
       `OSError(5)` → fail closed. Setup's `OpenMutexW` could then be denied and treat the
       agent as not running.
     - Both UNPROVEN (no elevation used here). Low.
5. **Regressions** — none found (full suite green; Quit unchanged).
6. **Lifecycle:**
   - **Lock held during onboarding:** correct (PROVEN by my probe).
   - **Released early:** no; mutation MC-3 (release right after acquire) was CAUGHT by
     `test_duplicate_collection`.
   - **Exit codes:** 0 already-running, 1 lock failure.
7. **New UX defect (low; introduced by this fix's message):** a second launch while the wizard
   is open shows "It runs in the background, with its icon in the notification area… right-click
   the GuardianX shield". At that moment no tray icon exists yet (the agent only creates it
   after onboarding). Wording should cover "setup is still open".
8. **Tests — gap.** My mutation **MC-2b** moves the whole lock block verbatim to after the
   onboarding block. It **SURVIVED the full suite (510 passed)**. Nothing pins "a second launch
   during onboarding must not start a second wizard"; the current code is right only by
   construction.
   - **Required:** a test that parks the onboarding child and asserts a concurrent `main()`
     exits 0 without spawning `--onboarding`.
   - **Acceptance:** MC-2b caught.
9. **Architecture** — consistent with Ruling C (UI children never take the agent lock; the
   Settings lock is retained). No HKLM.
10. **VM confirmation:** ≥3 Explorer launches plus Start Menu plus autostart at login. Acceptance:
    exactly one GuardianX.exe stays alive (4688/4689: extras exit 0x0 after the info box), and 1
    tray icon in the overflow.

## F3 — NEW-A2 (+ OI-20 Restart Manager path): end-session handling → **PARTIALLY SOLVED**

1. **Root cause addressed — PROVEN.** `TrayApp._create_icon` inserts `0x11` and `0x16` into
   pystray's `_message_handlers` (my trap run printed the live table:
   `['0x11','0x16','0x40a','0x40b','0x7e','0xc0c9']`). WM_QUERYENDSESSION returns 1.
   WM_ENDSESSION with wParam≠0 runs `_stop_and_exit` synchronously: collector stop + final
   flush, `end_local_session(reason)`, `on_quit` (`store.close`), `icon.stop()`.
2. **Behaviour — PROVEN through real Win32, beyond the fake-hwnd unit tests:**
   - **Real windows** (`phc/endsession_real.py`): a real pystray message loop on its own windows
     (icon never made visible, so no tray entry), real `CollectorSession` (1 s epochs, inert
     hooks), real SQLite, messages delivered by `SendMessageTimeoutW`:
     - Idle ×2, active ×20 and ×30 (random 0.2–2.5 s timing, across epoch writes and keyboard
       re-registrations), double-ENDSESSION ×2, Quit-then-ENDSESSION ×2.
     - Every active run (30/30): query → 1 on the icon hwnd; collector stopped; session
       `('ended','Windows signed out or shut down')`; `PRAGMA integrity_check = ok`; no
       `thread_errors`; tray loop returned in ≤2.47 s.
     - Handler time 3.4–24.3 ms (inert hooks).
     - Second (menu) hwnd: not in `_HWND_TO_ICON`, so `DefWindowProc`: query → 1 (no veto),
       ENDSESSION → no action. No double handling.
     - Double ENDSESSION / Quit-then-ENDSESSION: `store.close()` called twice, harmless
       (`close()` is idempotent); `icon.stop()` second call is a no-op.
     - Quit still ends with `ended_reason = NULL` (unchanged).
   - **Real Restart Manager** (`phc/rm_parent.py`): a `pythonw.exe` (GUI subsystem) child hosts
     the real TrayApp loop with an active session; the parent calls `RmStartSession`,
     `RmRegisterResources(pid + start time)`, `RmGetList` (type 2 = RmOtherWindow), then
     `RmShutdown(…, 0)` (graceful only).
     - **AFTER fix:** result 0 in 0.05 s; session `('ended','closed by Windows to install or
       remove GuardianX')`; epochs flushed; integrity ok. Windows then terminated the child
       (exit 1) before `tray loop returned` could be logged, which confirms the work must be
       done inside the handler, as implemented.
     - **BEFORE (my mutation: handler installation replaced by `pass`, then restored, hash
       73b9bd685842 re-verified):** result **351 ERROR_FAIL_SHUTDOWN**; child still running;
       session still `active`; 16 epochs and climbing.
3. **Requirement:** graceful sign-out/shutdown/RM close now ends the session and keeps the last
   partial epoch (host-PROVEN). **Not met for abnormal endings (see 4b).**
4. **Defects / missed paths:**
   - **(a) Silent failure inside WM_ENDSESSION — PROVEN.** pystray's `_dispatcher` wraps every
     handler in `try/except: icon._log.error(...); return 0`. I forced
     `store.end_local_session` to raise `sqlite3.OperationalError` (scratch objects only).
     - The exception was swallowed. Under the windowed exe it goes to Python `logging`'s
       last-resort handler on stderr, which is None, so it is lost.
     - `agent.log` contained only "Windows is ending the session…".
     - The session stayed **`active`**, the store stayed open, `icon.stop()` was never reached,
       and the tray loop kept running (my 20 s watchdog had to stop it).
     - On a real shutdown Windows then kills the process, so the stale-session symptom of
       NEW-A2 returns, with no trace.
     - **Must change:** catch and `notify.log` every exception inside `_on_end_session` and
       `_stop_and_exit`, and run each step (stop/flush, end session, close, icon.stop)
       independently so one failure cannot skip the rest.
     - **Acceptance:** with `end_local_session` raising, the log contains the error, `icon.stop`
       is still called, and the next start does not adopt the session (see b).
   - **(b) No recovery for abnormal termination — PROVEN by code.** Power loss, crash,
     Task-Manager kill, Windows' end-session timeout, or failure (a) all leave a
     `status='active'` row. `TrayApp.__init__` (`tray.py:86-90`) still adopts it as the current
     session at the next start (shown as paused; Resume continues the pre-crash session_id).
     With F2 in force, any active row found at agent start is necessarily left by a dead
     process.
     - Directive/PROJECT_CONTEXT: "shutting the laptop down turns it off".
     - **Must change:** at agent start (after the lock), end any `active` session with an
       explicit reason (e.g. "agent ended abnormally"), timestamped honestly.
     - **Acceptance:** a test that kills a holder mid-session and asserts that the next
       `main()` shows "not collecting" and that the row is ended with that reason.
   - **(c) Test gap — PROVEN by mutation MC-4.** Replacing `self._session.stop()` in
     `_stop_and_exit` with `self._session._running = False` skips the flush and leaves hooks and
     threads alive, yet it **SURVIVED** all 5 `test_end_session.py` tests: no test asserts the
     final partial epoch row was written or that the worker threads/hooks stopped.
     - **Acceptance:** assert the epoch count increases on ENDSESSION, and that listener `stop()`
       was called; MC-4 caught.
5. **Regressions:** none (Quit path identical; suite green).
6. **Races:** WM_ENDSESSION arriving mid-epoch-write or during keyboard re-registration was
   exercised (log shows re-registrations interleaved) — serialised by `_hook_lock` /
   `_flush_lock`, integrity ok in 30/30. `icon.stop()` from inside the handler works (loop
   exits; setup-thread join is bounded).
7. **VM-only (cannot be VERIFIED from the host):** a real sign-out and a real `shutdown /r`
   with a session active and **real** hooks, on the frozen build.
   - **Acceptance:** after reboot the last epoch's end is within one epoch of the shutdown
     time; `local_sessions` row ended with "Windows signed out or shut down"; no "app is
     preventing shutdown" screen; WM_ENDSESSION handling < 5 s with real hooks (log
     timestamps).

## F4 — OI-19 + OI-20: installer → **UNPROVEN** (script-level correct; behaviour needs the VM)

1. **Root cause addressed — PROVEN at script level.**
   - `[Registry]` section removed, so Setup has nothing that can write `HKCU Run\GuardianX`.
   - `[Code] CurUninstallStepChanged`: at `usUninstall` it calls
     `RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'GuardianX')`.
   - `AppMutex=GuardianX_Agent` matches `AGENT_MUTEX_NAME`.
   - **ISCC compile:** `ISCC /Q /O<scratch> /FPHC_compile_check installer.iss` → exit 0, 16,653,130
     B (same size as the shipped installer). installer.iss and the dist installer were unchanged
     afterwards (hashes re-checked).
   - **Name resolution:** the unprefixed AppMutex name resolves to the agent's `Local\` object
     (see F2.4). No HKLM; `.env` not packaged.
2. **Behaviour — UNPROVEN.** Install, upgrade and uninstall were not run (forbidden here, and
   only a VM run proves them).
3. **Defects / missed paths:**
   - **(a) Test gap — PROVEN by mutation MC-5.** Turning the uninstall line into a Pascal comment
     (`// RegDeleteValue(...)`) **SURVIVED** all 4 `test_installer_script.py` tests: `_sections()`
     strips only `;` lines, so the regex matches commented-out Pascal (`//`, `{ }`, `(* *)`).
     MC-6 (`AppMutex=Global\…`) was CAUGHT.
     - **Acceptance:** strip Pascal comments before matching; MC-5 caught.
   - **(b) Migration not handled.** Machines installed with the old script keep `GuardianX=""`
     (or a participant command it overwrote). The new installer neither repairs nor removes an
     empty value on upgrade. Today only test VMs are affected (pilot not started). Clean those
     VMs, or add an install-time "delete the value if its data is empty".
   - **(c) Upgrade from pre-mutex builds is blind.** Agents from builds 2E834CA9 / F1E1EB40 hold
     no mutex, so the new Setup's AppMutex check cannot see them; the old locked-file/0x5 path
     remains for test VMs. Kill old agents before installing the new build.
   - **(d) Traceability.** The diagnostic build and the fixed build both ship as
     `GuardianX_Setup_v0.2.0.exe` with `AppVersion=0.2.0`; only the hash distinguishes them.
     Bump the version or name for VM kits.
   - **(e)** AppMutex is checked when Setup/Uninstall starts (Inno help). An agent launched while
     the Setup wizard is already open falls back to Restart Manager (now handled, F3) or a locked
     file. Low.
4. **VM acceptance criteria (clean VM, 4688/4689 auditing, Setup `/LOG`, `reg export` of HKCU Run
   before/after each step):**
   - (i) Fresh install: Run value **absent** after Setup; present only after onboarding with
     "start with Windows" chosen.
   - (ii) Reinstall over an enrolled profile whose Run value holds the exe command: value
     **unchanged** byte-for-byte.
   - (iii) Uninstall while the agent runs: the Inno "currently running" prompt appears; after
     tray Quit and OK, the uninstall completes; no GuardianX.exe remains; install dir gone; Run
     value absent.
   - (iv) Setup while the agent runs: the same prompt, and no exit 0x5.

## F5 — OI-01 interim → **PARTIALLY SOLVED** (by design; D5 deferred)

1. **Root cause** (no "open" target exists) — **not addressed, by decision** (D5 deferred). The
   false promise is removed:
   - Button label "Finish" (`ready.py`); copy says no window, ^ overflow, right-click.
   - `main.run` passes `announce` only when this launch ran onboarding and enrolled
     (`main.py:251-273`); `TrayApp.run(announce)` makes the icon visible and calls
     `icon.notify` inside `setup`, logging a notification failure (`tray.py:299-314`).
2. **Behaviour:**
   - Label and copy: PROVEN by source and tests.
   - Notification actually displayed on Windows 11 (toast from an icon in the overflow; affected
     by notification and Focus settings): UNPROVEN. All tests use a fake icon; I did not raise a
     real toast on the host.
3. **Requirement** (visible normal state / Ready "tray icon live") — still unmet until D5;
   discoverability improved only by text and one toast.
4. **Residuals:**
   - The "📌 Recommended: Pin to Taskbar" box remains. The pinned button would launch a second
     instance, which now shows the "already running" box (NEW-A4, non-gating, worsened only in
     wording).
   - The F2 second-launch text is wrong while the wizard is open (F2.7).
5. **Tests:** quiet-by-default and announce-once are covered (the main agent's mutations M-01a–f;
   not re-run by me).
6. **VM acceptance:** at Finish, a notification titled "GuardianX is running" appears within 5 s
   (screenshot), and the icon is in the overflow (screenshot with flyout open, taken before focus
   leaves it). No notification at a later login.

---

## Mutation record (mine; all applied by exact single-occurrence replacement, restored in `finally`, hash re-verified)

| ID | Mutation | Tests run | Result | Restored |
|---|---|---|---|---|
| MC-1 | `__import__('platform').system()` inside `main.run()` | 5 F1/F2/F5/lifecycle files (21 tests) | **SURVIVED** | main.py 74c34c7183ed ✓ |
| MC-2 | onboarding launched before the lock (crude) | 4 files | caught incidentally (announce/log order) | ✓ |
| MC-2b | lock block moved verbatim after onboarding | **full suite** | **SURVIVED (510 passed)** | ✓ |
| MC-3 | lock released right after acquire | 2 files | CAUGHT (test_duplicate_collection) | ✓ |
| MC-4 | shutdown marks collector stopped without `stop()`/flush | test_end_session | **SURVIVED** | tray.py 73b9bd685842 ✓ |
| MC-5 | `// RegDeleteValue(...)` | test_installer_script | **SURVIVED** | installer.iss 09caf72213ff ✓ |
| MC-6 | `AppMutex=Global\GuardianX_Agent` | test_installer_script | CAUGHT | ✓ |
| MC-7 | end-session handler installation → `pass` (real RM BEFORE run) | real RmShutdown | 351 / session active | tray.py 73b9bd685842 ✓ |

## Stress-test artefacts (scratchpad `…\scratchpad\phc\`, outside the repo)

- `trap_startup.py`: startup-path platform/subprocess trap.
- `race_driver.py` + `race_child.py`: 30-process races and killed holders.
- `ns_holder.py` + `ns_probe.py`: namespace resolution and squatting.
- `endsession_real.py`: real windows and `SendMessageTimeoutW`.
- `rm_child.py` + `rm_parent.py`: real Restart Manager.
- `onboard_paths.py`: second launch during onboarding; direct `--onboarding`.
- `mutate.py` / `mutate2.py`.
- `iscc_out\`: compile check.

## Summary

| Fix | Verdict | Blocking follow-ups |
|---|---|---|
| F1 | VERIFIED SOLVED (host; VM 4688 confirmation recommended) | test hardening (MC-1) |
| F2 | VERIFIED SOLVED for the one-agent invariant (host, real kernel objects) | test for lock-during-onboarding (MC-2b); second-launch wording; direct `--onboarding` (low) |
| F3 | PARTIALLY SOLVED | (a) silent handler exceptions; (b) stale active session after abnormal end; (c) flush assertion (MC-4); VM shutdown run |
| F4 | UNPROVEN | VM install/uninstall/upgrade run; MC-5 test fix; test-VM migration/version naming |
| F5 | PARTIALLY SOLVED (interim by design) | D5; VM notification check |
