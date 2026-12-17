# VM readiness audit — V11–V15 (R1) and the V1–V10 backlog

Written 2026-10-09. READ-ONLY audit: the only file created is this one. **No installer, uninstaller,
`GuardianX.exe`, `ISCC.exe`, PyInstaller or test was run, and nothing was tested on a VM.** Nothing
below is a measured result of any run. Every statement is (a) read from a file named beside it,
(b) labelled as inference, or (c) labelled as unknown.

Caveats that apply throughout:
- `agent/src/collector.py`, `agent/src/buffer/sqlite_store.py`, `agent/src/session_controller.py` and
  `agent/tests/*` are being edited by another agent (NEW-B5). I read them for context only and cite
  **functions, never line numbers**. When I hashed them mid-audit they equalled the checklist's §0.1
  values, but that is a snapshot with no weight: the §0.1 table is **stale on arrival for the final
  build** (NEW-B5 changes `collector.py` and `sqlite_store.py` by design).
- Suite and mutant figures quoted from the project records (626 passed, 440 Phase 0/1 subset,
  59/59 mutants, review H's own 609/617 runs and 23/24 mutants) are **reported, not re-run here**.
- Audited checklist: `.claude/phase2/VM_ACCEPTANCE_V11_V15.md`. Backlog:
  `.claude/phase2/reviews/G_final_adversarial.md` §5. Neither was edited; all corrections are proposed
  here (mainly §6).

---

## 1. Source-backed checks required for V11–V15

Gate order in `main.run()` (read in full): `process start` log → `enable_dpi_awareness()` → child-mode
dispatch (`--onboarding` / `--settings` / `--reconsent` return before anything below) →
`single_instance.acquire(AGENT_MUTEX_NAME)` → `dpi_awareness_looks_correct()` →
**`read_install_id()`; `None` ⇒ `show_error(explain(INSTALL_UNVERIFIABLE))` and `return 1`, before the
buffer is opened** → `open_store()` + the `state` lifecycle line → onboarding child if not enrolled →
`consent_gate.evaluate()`; if not VALID and in `RECONSENTABLE`, a `--reconsent` child is spawned with
`wait=True` → if still not VALID, log "not accepted… Exiting." and `return 0` → close stale active
sessions → build `CollectorSession` → build `TrayApp` → `tray.run()`.

Two consequences the checklist does not use: **the tray does not exist at all until consent is VALID**
(the parent is blocked in `proc.wait()` during re-consent), and **a declined re-consent exits silently**
(log line only, no box).

### Building blocks (what the source implements)

| Construct | File | Behaviour |
|---|---|---|
| `[Code] CurStepChanged(ssPostInstall)` | `agent/installer/installer.iss` | writes `{app}\install_id.txt` = `GetDateTimeString('yyyymmddhhnnss')` + `'-'` + `ExtractFileName({tmp})` via `SaveStringToFile(..., False)`; on failure logs and shows a box, installation continues. Runs on every Setup run, including an in-place upgrade. |
| `[UninstallDelete]` | same | `Type: files; Name: "{app}\install_id.txt"` (needed because `[Code]` wrote the file, not `[Files]`). |
| `CurUninstallStepChanged(usUninstall)` | same | `RegDeleteValue(HKCU…\Run, 'GuardianX')`. Setup itself never writes the Run value. |
| `AppMutex=GuardianX_Agent` | same | Setup and uninstall refuse while the agent holds that mutex (OI-20). Pre-R1 agents hold no mutex. |
| `read_install_id()` | `agent/src/platform/install_id.py` | not frozen ⇒ `"source-run"`. Frozen ⇒ reads `<dir of sys.executable>\install_id.txt` (UTF-8, ≤256 chars, stripped). **Returns `None`** on: file missing, any read exception, empty/whitespace, or longer than 256 chars. |
| `consent_gate.evaluate()` | `agent/src/consent_gate.py` | `MISSING` (no store, or any of the 3 facts absent) → `INSTALL_UNVERIFIABLE` (current id falsy) → `VERSION_CHANGED` → `INSTALL_CHANGED` → `VALID`. `RECONSENTABLE = (MISSING, VERSION_CHANGED, INSTALL_CHANGED)`; `INSTALL_UNVERIFIABLE` is deliberately excluded so a damaged install does not loop through the consent screen. |
| `consent_gate.record()` | same | writes `consent_version`, `consent_agreed_at` (`datetime.now(timezone.utc).isoformat(timespec="seconds")`, ends `+00:00`), `consent_install_id`. Called from Review→Confirm (`ui/onboarding/review.py`) and `ui/onboarding/reconsent.py::_handle_agreed`. |
| `SessionController._perform` | `agent/src/session_controller.py` | G-2: logs `"<label> failed: <ExcType>: <msg>"` and calls `notify.show_error`, which itself logs `ERROR: <message>`. Start's label is `"starting a session"`. |
| `SqliteEpochStore._conn` | `agent/src/buffer/sqlite_store.py` | **one connection per thread, opened lazily**, `timeout=30.0`, `journal_mode=WAL`. The tray loop is `icon.run()` on the main thread, so menu actions reuse the connection the agent opened at startup. |

### Per-test reading

| V | What the source implements | What the VM step genuinely proves | Expectations the source does NOT support |
|---|---|---|---|
| **V11** fresh install | Marker written at `ssPostInstall`, i.e. before the `[Run] postinstall` launch. Review→Confirm records the three consent keys and calls `autostart.set_autostart`, so the Run value appears **at Confirm**, before the Session-Instructions and Ready screens. `onboarding_completed` is set at Finish (`ui/onboarding/flow.py`). `local_sessions` times come from the controller's clock (D12 wall clock). Epoch times are still `perf_counter` (NEW-B5). | That the compiled Pascal Script creates the file with the expected content and encoding in a real Setup; that the frozen exe finds it via `sys.executable`; that the frozen console-less process reaches a consented tray; that the Run value is absent after Setup. | (a) **`agent.log` will NOT show `state … consent=valid` on this launch.** The `state` line is logged right after `open_store`, before onboarding, so a fresh install logs `consent=missing`; nothing logs "valid" afterwards (only an invalid result is logged). `consent=valid` appears only on a **later** launch. (b) The "1.7–1.8 × 10¹²" magnitude test stops being true on 2027-01-15 (1.8e12 ms). (c) No step queries the Run value *between Confirm and Finish*, though the bullet claims it. (d) `COUNT(*) ≥ 2` would pass for epochs of pure zeros; nothing shows the frozen hooks captured anything. |
| **V12** uninstall → reinstall → re-consent | Reinstall ⇒ new marker ⇒ `INSTALL_CHANGED` ⇒ `--reconsent` child (`ReconsentFlow`, the same `ConsentScreen`) ⇒ `record()` ⇒ VALID ⇒ tray. Expected log sequence: `state … consent=install_changed`; `consent is not valid for this installation consent=install_changed`; `child spawned flag=--reconsent`; child `process start`; `reconsent window closed agreed=True consent=valid`; `child exited … exit_code=0`; `state after reconsent consent=valid`. Nothing here touches `enrollment` or the buffer. | That a real uninstall leaves `~/.guardianx`; that a second Setup run yields a different marker; that the real Tk agreement window appears unprompted on a real desktop; that re-consent restores collection. | (a) **"Screenshot of the tray state before accepting" cannot exist**: no `TrayApp` is built until consent is VALID; the observable is the *absence* of any shield. "FAIL if the tray offers Start Session" is vacuous for the shipped path: the tray's `CONSENT_REQUIRED` branch and `session_controller._require_consent` are reachable only from tests or a future Home window, so they are **host-only**. (b) No decline step: closing the agreement window must end with `reconsent window closed agreed=False`, `state after reconsent consent=install_changed`, "The study agreement was not accepted… Exiting.", exit 0, no box, no shield, no new row. (c) The Run value after reinstall is never asked for (§6 item 5). |
| **V13** uninstall alone | `[UninstallDelete]` removes the marker so Inno can remove `{app}`; `CurUninstallStepChanged` removes the Run value; nothing in `[Files]/[Dirs]/[Run]/[UninstallDelete]/[Code]` names `.guardianx` or `{userprofile}` (`test_setup_still_does_not_touch_the_participants_data_directory`). | That the real uninstaller leaves the home folder alone and removes `{app}` completely. | **"Byte-identical to the precondition hashes" is a false-fail trap** as written: the hashes are recorded while the agent is still running, and Quit appends lifecycle lines to `agent.log` and closes the last SQLite connection (a WAL checkpoint is SQLite's documented behaviour — not measured here), which changes `epochs.sqlite`. Record after Quit, before uninstall. |
| **V14** unidentifiable install | `read_install_id()` ⇒ `None` ⇒ `explain(INSTALL_UNVERIFIABLE)` box, `return 1`, before `open_store` and before any child spawn. The **box title "GuardianX — cannot start safely" is also the DPI-failure title** in `main.run()`, so the log line `install check install_id_known=False` is what disambiguates. | Only the **missing-file** case. The empty, >256-char and unreadable cases are pinned by host tests (`test_a_frozen_install_with_an_unusable_marker_cannot_identify_itself`, mutant M11) and need no VM. | (a) "Repeat the launch a second time" is ambiguous unless the first box has been dismissed and the process confirmed gone: an open first box still holds the agent mutex, so the second launch would show **"already running"**. (b) The precondition "reinstall (repeat V11 briefly)" is wrong: after V12/V13 the buffer is still enrolled, so a reinstall shows the **agreement** (V12 steps 3–4), not the wizard. (c) Step 5 never asks to confirm the marker was recreated and `consent_install_id` updated. |
| **V15** G-2 in the frozen build | `_start` → `store.start_local_session()` is the first write; `_perform_locked` catches, logs, shows the box. The first connection is opened in `SqliteEpochStore.__init__` (main thread) and the tray's menu callbacks run on that same thread. | At best: that an exception inside a real pystray handler in a console-less frozen process reaches a visible `MessageBoxW`. | (a) **"Either outcome is a pass" is wrong.** A failure at startup goes through `main()`'s FATAL wrapper (pre-existing, not G-2); only "tray reached, Start Session clicked, box shown, log line present" exercises G-2. (b) **Whether a deny-write ACL on `epochs.sqlite` fails at startup, fails at the click, or is silently survived (an already-open handle is unaffected by a later ACL change) cannot be settled from source.** SQLite may fall back to a read-only open; I do not know which branch occurs. (c) The precondition says "agent running"; step 1 says "Quit". (d) The closing "menu shows exactly one of Start Session / (Pause\|Resume) / End Session" is wrong: `build_menu` shows Start Session when idle, Pause **and** End Session when collecting, Resume **and** End Session when paused. |

Observation, not part of any test: `install_id.py`'s module docstring still says "the installer has no
`[UninstallDelete]`". It now has one. Stale comment only.

---

## 2. Reconciliation with V1–V10

V1–V10 are `G_final_adversarial.md` §5. Checklist §7 says V3–V7 "overlap heavily" with V11–V15.
**The source-level reading says that is false**: V11–V15 quit the agent before every Setup and every
uninstall, never uninstall with a session active, never sign out or reboot, and never kill the agent.
Only V1 overlaps cleanly.

| Backlog | Relation to V11–V15 | Can one action discharge both? | Note |
|---|---|---|---|
| **V1** fresh install, Run value | **Subset of V11** | Yes — V11 steps 1–3, **if** the Run value is queried after Setup and again after Confirm | Only the fresh-install half of OI-19. |
| **V2** reinstall over an enrolled profile with Run present: value byte-identical, Setup exit 0 | **Independent — NOT discharged by V12** | Only via an *in-place* Setup over a live install while the Run value exists (before V12, or V14 step 5 if autostart is still set) | V12 uninstalls first, which deletes the Run value. Needs the Setup **exit code**, which nothing in V11–V15 captures. The same run tests "an in-place upgrade re-asks consent". |
| **V3** Setup while agent runs → Inno prompt | **Independent** | Yes with V2 (one Setup over a running agent with Run present) | |
| **V4** uninstall while agent runs with an active session | **Independent** | Could replace V12 steps 1–2 | Contaminates V12 if it fails; snapshot first. |
| **V5** sign-out + `shutdown /r` with session active, real hooks | **Independent** | No — needs a reboot | Needs a session active and no "app is preventing shutdown" screen. |
| **V6** TerminateProcess mid-session → next start | **Independent**; host e2e exists | Yes with V11 (kill during the V11 session) | The relaunch is also the missing "same install, no re-consent" control (§6 item 3). |
| **V7** 3+ Explorer launches + Start Menu + autostart at login | **Independent** | Yes, after the V11/V6 relaunch | Autostart leg works only **before** V12: uninstall removes the Run value and nothing re-adds it. |
| **V8** same launches under 4688 | **Independent** | Same session as V7 | Unprovable as written: checklist §0.3 enables auditing but no step exports 4688/4689. |
| **V9** Finish → toast within 5 s; overflow screenshot with flyout open; no toast at later login | **Partial overlap with V11** | Yes if V11 also captures the toast timing | `announce` is set only on the launch that ran onboarding. |
| **V10** kill the wizard's parent, relaunch → "setup window already open" | **Independent** | Possible as a prelude to V11 | Changes which process owns the tray and suppresses the V9 toast on that run; do it first, then do the real V11 path. |

### Items that are the ONLY remaining proof for a given fix

| Fix / claim | Sole remaining proof | Why nothing else can substitute |
|---|---|---|
| NEW-A2 / F3 shutdown + sign-out handling | **V5** | needs the real OS end-session path with real hooks inside the OS time budget |
| OI-20 (Setup/uninstall refuse while running) | **V3 + V4** | host proves mutex-name resolution and script text only; nothing shows Inno honours `AppMutex` |
| OI-19, reinstall half (Run value preserved) | **V2** | host proves script text; the fresh-install half is V1/V11 |
| F5 notification display | **V9** | shell behaviour |
| NEW-A5, Inno side (marker created and removed, `{app}` removed, data kept) | **V11–V14** | host tests are regexes over the `.iss` plus an ISCC compile; the `[Code]` was never *executed* |
| G-2 visible box in the frozen console-less process | **V15** | host used the real pystray dispatcher but no real desktop; the nested-modal case is untested |
| Finding 3 (partial `start()` hook cleanup) | **none** | host-proven only; no VM action can raise its status (checklist §6 is right) |

V6, V7, V8 and V10 are VM confirmation of chains already verified on the host, not sole proof.

### Not covered by either set

| Gap | Why it matters |
|---|---|
| Icon correct in exe, Start Menu shortcut, taskbar (after pin) and tray | Directive Phase 2 gate; `PHASE2_SESSION_PROMPT.md` §3.5(b). Repo-root `vm_install_checks.ps1` covers shortcut `IconLocation` only. OI-11 (icon) is still open. |
| Full Splash→Ready screenshots, a validation/error state, operator hesitation record | §3.5(b), §3.1A. UI items OI-04…OI-10 are open. |
| DPI 100/125/150 | OI-15; `DPI_SCREENSHOT_SHEET.md` exists. |
| Non-ASCII Windows user name (marker path, `Path.home()`) | `PHASE2_SESSION_PROMPT.md` §3.4 risk 2. The VM user `seifa` is ASCII. |
| Pause → Resume in the frozen build | V11 uses only Start/End. |
| Evidence that the frozen hooks capture real input | `COUNT(*)` alone cannot distinguish zeros from data. |
| Decline of the agreement; `VERSION_CHANGED` | Decline is VM-observable (add it). `VERSION_CHANGED` needs a second build; host-tested only. |
| Unsigned-installer SmartScreen behaviour (Decision 7) | Files arriving over the VMware share carry no Mark-of-the-Web, so the VM cannot show it. |
| D7 10-minute live profile of the shipped process | §4. |

---

## 3. Checks that require a human-operated VM

Standing rule (`GuardianX_Master_Session_Handoff.md` §23, `PHASE2_SESSION_PROMPT.md` §5): Claude never
performs or simulates install, onboarding, Finish, shortcut launches or screenshots, and never marks a
human step done without the user's report plus evidence. The VM is encrypted (`vmrun` needs a password),
so snapshot revert is also human.

| Check | Why it cannot come from source or tests |
|---|---|
| **Setup actually writes a usable marker** | Host tests regex the `.iss` text (`test_setup_writes_a_fresh_installation_marker`, `…differs_between_two_runs…`); ISCC only *compiles* the Pascal Script. Nobody has observed `{tmp}` expansion, `ExtractFileName`, `GetDateTimeString` or `SaveStringToFile`'s encoding. A BOM or NUL bytes would make `read_install_id()` return `None` and the installed product would refuse every start. Only a real Setup run shows the file. |
| **Uninstall removes the marker, `{app}` and the Run value** | The uninstaller is a separate compiled program driven by Inno's own install log. Files it does not know about can leave `{app}` behind; only an observed uninstall shows the folder is gone. Running it on the host would change the real `%LOCALAPPDATA%` and HKCU, which `PHASE2_SESSION_PROMPT.md` §5 forbids without confirmation, and the host `~/.guardianx` holds the accepted Phase 0/1 evidence. |
| **Uninstall → reinstall → re-consent** | It chains three different executables (Setup, the uninstaller, the agent) and two Setup runs on a real filesystem, ends in a Tk window that needs a click on a real desktop, and depends on the frozen exe resolving `install_root()` through `sys.executable`. Host tests (`isolated_main`, `reconsent_cli`) write different marker strings to a temp dir and call `evaluate()`/`main.run()` with monkeypatches. They prove the logic; they cannot prove that Setup *produces* the difference. |
| **`~/.guardianx` survives uninstall** | D8's guarantee rests on the *absence* of a delete instruction. The test asserts the `.iss` text never mentions the folder; it cannot observe Inno leaving unregistered files alone, nor the "Settings → Apps" route. |
| **Fail-closed on a missing marker in the frozen exe** | Host tests monkeypatch `sys.frozen` and `sys.executable`; the real bundle path is untested. |
| **G-2 box on a real desktop** | Real pystray, a real shell, a console-less frozen process, and a modal `MessageBoxW` raised inside a window procedure (the nested-modal case the verifier could not test). |
| **V3/V4 (`AppMutex`), V5 (sign-out/shutdown), V6–V10** | Real Inno prompts, real OS end-session with real hooks, Explorer launches, the notification area. |
| **Clean-state verification and snapshot work** | The "GuardianX-Clean-Baseline" snapshot was not clean in run 1; the VM may still hold agents from 2026-10-08; the VM is encrypted. |
| **Icon, DPI, full-flow screenshots, hesitation record** | Visual judgement of a running UI (§3.1A). |
| **D7 live profile** | §4: an operator at the keyboard under real hooks for ≥10 minutes. |

---

## 4. The 10-minute live performance gate

**Invocation** (`agent/tools/phase1_profile.py` docstring, `CLAUDE.md`, `TEST Phase 1 - Agent Overhead.bat`):

```
python agent/tools/phase1_profile.py --live --minutes 10        # default --epoch-length 60
```

The tool prints to stdout and **writes no file itself**. The `.bat` pipes it through
`Tee-Object` to `%USERPROFILE%\.guardianx\phase1_gate_results.txt` (Windows PowerShell 5.1, so the
file is UTF-16; the accepted `phase1_gate_results_2026-09-14_1158.txt` is UTF-16 and is hashed as raw
bytes). On the host that folder is the protected evidence folder, so the final run belongs on the
VM/dedicated machine, never the host `~/.guardianx`. Ruling B keeps the artifact filename unchanged.

**Constants that must not change** (tests pin them): `CPU_GATE_PCT = 2.0`, `RAM_GATE_MB = 50.0`,
`GATE_MIN_MINUTES = 10.0` in `phase1_profile.py` (hash `12c8a6a2954e…`, protected until D7 work);
`GATE_TOLERANCE_PCT = 5.0` and `BURST_ADVISORY_S = 15.0` in `phase0_sensor_validation.py`
(`47aed08d3f72…`). Note the code compares **`mean <= gate`** (`evaluate_profile_thresholds`; a test pins
"exactly on the gate passes"), not the strict "<" in the brief. The verdict compares **means**, drops
the first two samples, and `classify_gate_result` returns INCOMPLETE for an interrupt or fewer than 10
requested minutes.

**What D7 requires that the accepted artifact does not give.** The accepted Phase 1 run (CPU mean
0.31 %, peak 6.20 %; RAM mean 29.36 MB; 10 epochs, 3 flagged; screen 2880×1800) measured
`psutil.Process(os.getpid())` — the *profiler's own* source-run Python process, with `CollectorSession`
and `TrayApp` in-process. D7 (STATE decision register) requires the final profile to measure **the
process that ships**: the frozen `GuardianX.exe` installed from the final installer.

**The tool as written cannot do that.** There is no attach/PID mode; `check_ram_exclusion()` also
concerns the profiler's own pid; the per-epoch and re-registration counts come from in-process
`session.*` accessors. This is a **decision for the user, not a recommendation of mine**, because it
touches a protected tool: (a) extend `phase1_profile.py` under Ruling B/D7 rules (tests, new recorded
hash, constants and verdict logic untouched), or (b) use a separate external sampler of the installed
exe. Under (b) the re-registration count and gaps required by `PHASE2_SESSION_PROMPT.md` §3.5(c) would
have to be recovered from `agent.log` (the frozen agent logs `Keyboard hook re-registered (gap: … ms,
count: …)`), and integrity counts from the `epochs` table. Checklist §8 ("run it on the same build so
one set of hashes covers both") presumes a capability that does not exist yet.

**Why the result is uncertain in advance (OI-18).** Single idle samples of the frozen agent showed
42.2–42.3 MB on the host and 41.8–43.9 MB on 19 VM agents (not collecting, 1024×768, not a gate
measurement) against a 50.0 MB gate, and the ADR's 37.5 MB *preferred* margin is already exceeded. The
Phase 1 source run rose by about 1.6 MB over ten minutes of collection (27.97 → 29.62 MB); extrapolating
that gives roughly 43–46 MB, but frozen-vs-source behaviour under collection is unmeasured, so this is
illustration, not a prediction. It might pass narrowly; it might not. A Home window inside the agent
process (D5, deferred) would consume the remaining margin. CPU is not a concern on current evidence
but is equally unmeasured for the frozen process.

**Operator at the keyboard; cannot be automated.** `--live` measures real hook delivery while the
operator types, clicks and idles in stretches. `--synthetic` is not a substitute: it still installs the
real hooks (`start()` precedes the mode branch), captures whoever is using the machine, and the tool
itself says the gate result must come from `--live`. A session must be active in the shipped agent for
the whole ten minutes (Start Session via the tray, no Pause), and the run must be one uninterrupted
≥600 s.

**Open choices for the user** (not decided here): which machine (the accepted run was the 2880×1800
host; the VM is 1024×768 under virtualised timers, and §3.5(c) says "dedicated machine"); whether to
extend the tool or sample externally; and timing. PLAN step 22 (D7) is ordered **after** the D5/UX work
(steps 6–18). A run on a build before those lands is interim evidence unless the user rules that no
further agent-process change is coming. Independently of that, `PHASE2_SESSION_PROMPT.md` §5 rule 6
already requires the profile to be re-run because `collector.py` has changed.

---

## 5. Build artifacts and hashes to capture from the eventual final build

**Sequencing.** The final build must come **after the NEW-B5 work lands** (and, per PLAN, after the
remaining UI/D5 work if the evidence is to count toward Phase 2 closure). **Any hash recorded now would
be obsolete**: NEW-B5 changes `collector.py` and `sqlite_store.py`, which are in every frozen build and
are two of the ten rows in checklist §0.1. Checklist §0 ("The build must be made first") and the
`STATE.md` recommendation to run the VM now are superseded by the instruction not to build a release
candidate yet. The user may still choose a rehearsal build, but its hashes then identify a rehearsal,
and the consent/installer subset must be repeated on the final build.

| Artifact | Path | Capture |
|---|---|---|
| Installer | `dist\GuardianX_Setup_v0.2.0.exe` | SHA-256, size, mtime |
| Agent exe | `dist\GuardianX\GuardianX.exe` | SHA-256, size |
| Bundled spec | `dist\GuardianX\_internal\shared\feature_spec.yaml` | SHA-256 must equal `shared\feature_spec.yaml` (`ea3af68f190e…`) |
| Bundled icon | `dist\GuardianX\_internal\agent\installer\icon.ico` | present, SHA-256 equals `agent\installer\icon.ico` |
| Bundle manifest | whole `dist\GuardianX\` tree | file count and per-file SHA-256 (the stale pre-R1 tree has 1,006 files) |
| Source manifest | every file the build reads (`agent/src/**`, `shared/`, `agent/installer/*`) | SHA-256 list taken before **and after** the build; the repo has no commits, so this is the only source identity |
| Toolchain | PyInstaller 6.22.3, Python 3.14.0, Inno Setup 6.7.3 | versions, `pip freeze`, the PyInstaller and ISCC logs |
| In-guest copy | the installer as it lands in the VM | SHA-256 computed **inside the guest** |
| Installed exe | `%LOCALAPPDATA%\Programs\GuardianX\GuardianX.exe` | SHA-256 equals the `dist` exe |
| Marker | `%LOCALAPPDATA%\Programs\GuardianX\install_id.txt` | raw bytes (hex), after Setup |

**Bundle assertions.** No `.env`, `.env.example`, `.git`, `__pycache__` anywhere in `dist\GuardianX\`;
no `install_id.txt` in the bundle; `feature_spec.yaml` and `icon.ico` as above. Add a **frozen-vs-source
module comparison** (the method reviews A, C, F, G used on the pre-R1 build: parse the CArchive and PYZ
and compare code, constants and names of every `agent.*` module with `compile()` of the repo files; it
was 47/47 for that build, and R1 adds several modules). "Differs from the stale hash" proves nothing
about which source was built. I confirmed by listing that the current stale `dist\GuardianX` contains no
`python*.exe`, no `.env*`, no `__pycache__` and no marker.

**Why SHA-256 and not the version string.** `AppVersion`/`OutputBaseFilename` are `0.2.0` for every
build, so Add/Remove Programs, the installer file name and the Inno version field are identical across
builds, and three stale installers carry the same file name: `dist\…` pre-R1 (`7c8840a3…`), the
repo-root and `VM_FILES\GuardianX_Setup_v0.2.0.exe` copies (`f1e1eb40…`, 2026-09-16), plus
`VM_FILES\step4b\…_step2_diagnostic.exe` (`703b5a95…`). Chain of custody must be
**dist → in-guest copy → installed exe**, hashed at each hop. **Do not rebuild between the VM run and the
profile run**: I have no evidence that an identical source tree reproduces an identical hash, so a
rebuild must be treated as a different artifact and all evidence for the old hash is for something else.

---

## 6. Contradictions, missing evidence steps and prerequisites

Where the checklist is right, briefly: the stale-`dist` warning and the 7c8840a3/04b03dfa identifiers;
killing pre-R1 agents first (they hold no mutex); fictional data only and never the host
`~/.guardianx`; the `[UninstallDelete]` check, including "folder remains only because the marker
survived"; V14's non-looping requirement; V12's "new row appears, old rows unchanged"; "a test with no
evidence is not a pass"; and §6's honest statement that Finding 3 is host-proven only.

| # | Where | Problem (with source basis) | Proposed correction |
|---|---|---|---|
| 1 | V11 Expected, last bullet | Expects `state … consent=valid`. `main.run()` logs `state` right after `open_store`, before onboarding, so a first launch logs `consent=missing`; "valid" is never logged afterwards. An operator will score a correct run as FAIL. | Expect `state enrolled=False … consent=missing` on launch 1, valid consent proven by the `client_state` dump, and add a step V11b (below). |
| 2 | V11 Expected, timestamps | The "≈1.7–1.8 × 10¹²" test expires 2027-01-15 and trusts the VM clock. | Record UTC ms (`[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()`) just before Start and just after End; require `started_at_ms`/`ended_at_ms` inside those brackets. Record VM time zone and sync state. |
| 3 | V11 missing steps | (i) no Run query between Confirm and Finish; (ii) no marker byte dump (BOM/NUL would be invisible to `type`); (iii) no relaunch of the **same** install, the control that proves re-consent is not simply always-on (V12 would pass if the agent always re-asked); (iv) no Pause/Resume; (v) no check that the frozen hooks captured input. | Add: query Run while on the Session-Instructions screen; `Format-Hex` the marker; **V11b** = Quit, relaunch, expect `state enrolled=True … consent=valid`, no `--reconsent` child, tray appears (the V6 kill/relaunch gives this for free); Pause→Resume once; type a known sentence for ~30 s and dump `typing_wpm`, `sensor_integrity_flag`, `integrity_reasons`. |
| 4 | V12 evidence, expected, fail rule | "Tray state before accepting" cannot exist (no `TrayApp` before consent is VALID); "FAIL if the tray offers Start Session" can never trigger on the shipped path; no decline step. | Evidence = screenshot of the agreement window with **no shield visible**, plus the log sequence in §1. Add a decline run: close the window → "not accepted… Exiting.", exit 0, no box, no row; relaunch → agreement again. |
| 5 | V12 | Uninstall deletes the Run value; reinstall and re-consent never re-apply it (`main.py` imports `autostart` but never calls it; only Review-confirm and Settings-save do). So the Run value should be **absent** after reinstall while `client_state.autostart` stays `"1"`, and Settings reads the stored preference first (`settings.py`) and would show it ticked. The checklist neither asks nor says what is expected. | Ask for `reg query … /v GuardianX` and a Settings screenshot after the reinstall. Record it as a **source-predicted observation**, not pass/fail, and let the user classify it (candidate NON-GATING, not an OPEN_ITEMS entry yet). |
| 6 | §0.4 SQL | "Use the installed bundle's Python": the bundle holds `_sqlite3.pyd` but no `python.exe` (listed). There is no sqlite3 CLI either. The store is WAL, so copying `epochs.sqlite` alone while the agent runs loses data (SQLite documented behaviour; not run here). | Quit the agent, copy `epochs.sqlite`, `-wal` and `-shm` together to the share, query on the host. Hash the copies. |
| 7 | V13 preconditions | Hashes recorded while the agent runs; Quit then changes `agent.log` and the DB, so "byte-identical" false-fails. | Quit, wait for exit, **then** record the `~/.guardianx` listing and SHA-256 (including `-wal`/`-shm` if present), then uninstall, then compare. |
| 8 | V14 | Precondition wrong (see §1); second launch ambiguous (open first box ⇒ "already running"); step 5 omits marker/`consent_install_id` verification. | Precondition: "reinstall and accept (V12 steps 3–4)". Dismiss the box, confirm no `GuardianX.exe`, then launch again. After step 5 compare the new marker and `consent_install_id`. Note the box title also appears for the DPI failure; the log line decides. |
| 9 | V15 | See §1: unspecified branch, "either is a pass", precondition contradiction, the deny-ACL may not reach the Start path at all. | Define outcomes: **PASS** = tray reached, Start clicked, box shown, log has `starting a session failed: <ExcType>: …` and `ERROR:`, no new row; **INCONCLUSIVE for G-2** = startup FATAL box, or Start succeeds silently; **FAIL** = Start does nothing and logs nothing. While the box is up, hover and right-click the tray (nested-modal case), then confirm normal operation after restoring. Before spending VM time, ask the user whether a scratch-host dry run of the chosen injection is wanted (outside the repo, never the real home); I cannot predict the branch from source. If ACLs do not reach the Start path, a write lock held by another process for >30 s (the connection's busy timeout) is the closer analogue but needs a sqlite tool copied into the VM. |
| 10 | §7 overlap claim; V2; sequencing | See §2. V2 is not discharged; autostart is lost after V12, so V7's autostart leg and V5's reboot need to run before V12; no Setup exit codes are captured. | Propose order: S0 verified-clean → V11 (+V1, V9 toast, V10 prelude optional) → V11b/V6/V7/V8 → V5 reboot → **snapshot S1** → V3+V2 (one in-place Setup over a running agent with Run present, capturing exit code) → V4/V12 (uninstall with a live session) → V13 → reinstall+accept → **snapshot S2** → V14 → restore S2 → V15. |
| 11 | §0.3 auditing | 4688/4689 enabled but never exported. | Add `wevtutil epl Security <file>.evtx "/q:*[System[(EventID=4688 or EventID=4689)]]"` after each phase, hashed. Use `start /wait` + `echo %errorlevel%` for Setup/uninstall exit codes. |
| 12 | Build/chain of custody | The checklist hashes only on the host; never says how the installer reaches the guest; never hashes it in the guest. `VM_FILES` (the shared folder) and the repo root both hold stale `f1e1eb40…` copies with the same file name. The kit script `VM_FILES\step4b\step4b_1_prepare.ps1` hard-codes the `703b5a95…` installer hash and STOPs on any other. The clean-baseline list is 5 items; the kit's is 9 (adds the HKCU Uninstall entry, `NotifyIconSettings` records, shortcuts), and stale `NotifyIconSettings` records can change whether the icon appears promoted or hidden. | Copy the final installer to a **fresh, empty** share folder; compute the hash in the guest and compare with the recorded value; hash the installed exe too. Reuse the kit's 9-trace check (edit the hard-coded hash) rather than the 5-item list. Record how the build reached the guest and that the snapshot was restored afterwards (`PHASE2_SESSION_PROMPT.md` §3.5(b)). |
| 13 | §0.1 / §0.2 | Ten files hashed, but a build contains the whole `agent.*` tree; "differs from the stale hash" is satisfied by any build. Another agent is editing during the build window. `set PYTHONDONTWRITEBYTECODE=1` is cmd syntax while the handoff's script is PowerShell. | Whole-tree source manifest before and after the build (any difference ⇒ discard the build); the frozen-vs-source comparison (§5); state the shell. |
| 14 | §0.3 | No clean snapshot is named, and V11–V15 chain, so one failure contaminates the rest. "GuardianX-Clean-Baseline" is known to have been dirty; the run-2 snapshot name was not recorded. | Name a verified-clean S0 (run the 9-trace check on it and record its name); take S1/S2 as in item 10 so V14/V15 can start independently. |
| 15 | §0 vs instruction; §8 | §0 and the `STATE.md` recommendation say to build now; the instruction is not to build a release candidate yet. §8 asserts the D7 profile "should be run on the same build", which the tool cannot do (§4). | Treat §0 as superseded until NEW-B5 lands; make the profile-tool decision before promising "one set of hashes covers both". |
| 16 | §8 wording and evidence handling | "Would move to VERIFIED": under Directive §0.6's human-gate note the operator's run produces a durable artifact and the **independent reviewer audits it**; the operator cannot verify their own run. The checklist names no storage location or manifest, and screenshots can contain personal data (NEW-A8, screenshot 141207). | Say "would give the independent reviewer evidence to audit". Store under `.claude/phase2/evidence/<dated folder>/` with a `99_MANIFEST_SHA256.txt` as steps 4/4b did, after a privacy check of every screenshot. |
| 17 | After NEW-B5 (conditional on its design being approved) | V11 only reads `local_sessions` for time. If per-epoch wall stamps are added, the frozen build must show them populated and consistent. | Add: new epoch columns non-NULL, inside the session brackets, `(end_wall − start_wall) ≈ (epoch_end_ms − epoch_start_ms)`; the V5 reboot (session before and after) is the natural cross-boot ordering check. Rows from older buffers should be NULL, never fabricated. |
| 18 | Minor | `install_id.py` docstring says the installer has no `[UninstallDelete]` (stale). `OPEN_ITEMS.md` header says "Last updated 2026-10-08". The marker format `yyyymmddhhnnss-is-XXXX.tmp` is inference from Inno's documented behaviour, never observed (no run of Setup is recorded anywhere; review H states it from the script). | Record the real marker as the first observation. |

---

## 7. Claude-verified versus human-only

### Established by source inspection and automated tests (reported; no test re-run by this audit)

- `main.run()` gate order as in §1, including that the install-id check precedes `open_store` and
  that no tray exists until consent is VALID (read in this audit).
- `read_install_id()` returns `None` for a missing, unreadable, empty or oversized marker when frozen
  (read; host-pinned by `test_consent_gate.py`, mutant M11).
- `consent_gate.evaluate()`/`record()` outcomes and that `INSTALL_UNVERIFIABLE` is not re-consentable
  (read; host-tested).
- `installer.iss` contains the marker write at `ssPostInstall`, `[UninstallDelete]` for it, the Run
  value deletion at `usUninstall`, `AppMutex=GuardianX_Agent`, and no reference to `.guardianx`
  (read; `test_installer_script.py` regexes; ISCC compile success is reported by review G and the R1 log).
- The marker file name matches on both sides; the marker value contains a time part and `{tmp}`.
- G-2 behaviour on the host with the real pystray dispatcher, the action layer's rollback/consent
  guarantees, review H's findings F-1…F-6/N-1/N-2 as resolved, 626-test suite and 59/59 mutants
  (all as reported by the project records and review H, not re-run here).
- The pre-R1 `dist` build contains no `.env*`, `__pycache__`, `python*.exe` or marker (listed by this
  audit); frozen = source was shown for the **pre-R1** build only. No R1 build exists.

### Only a human-operated run can establish

- That the compiled `[Code]` writes the marker with the right bytes, and that uninstall removes the
  marker, `{app}` and the Run value while leaving `~/.guardianx`.
- That uninstall → reinstall → re-consent works end to end in the frozen build, and that the agreement
  window appears unprompted with no shield.
- That a missing marker is refused in the frozen build, with the right box and log line.
- That a failing tray action produces a visible box in the frozen console-less process, including the
  nested-modal behaviour.
- `AppMutex` behaviour for Setup and uninstall (V3/V4), sign-out/shutdown with real hooks (V5), the
  toast (V9), and VM confirmation of V6–V8 and V10.
- That frozen hooks capture real input, and the Run value and Settings state after a reinstall.
- Icon, DPI, full-flow screenshots and the hesitation record.
- The D7 10-minute live profile of the shipped process, whose outcome against 50 MB is uncertain
  (OI-18) and which needs a decision on the tool or sampler first.
- Every step that depends on the VM being clean; no clean snapshot is currently verified.

Not established by anyone yet: that any of the above passes. This audit ran no installer and tested
nothing on a VM.
