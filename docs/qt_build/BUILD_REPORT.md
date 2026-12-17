# Qt build: final report (branch `redesign/qt-build`, local only, never pushed)

> **2026-11-17, later: build 6 supersedes build 5.** `release/0.3.0-rc.5.build6/installer/GuardianX_Setup_v0.3.0-rc.5.exe`,
> 34,685,465 bytes, SHA-256 `19821bffb4efc79697a193d2dc9951c2f88e34e6ac8027cee60e42c44b803816`, from commit `6a4be4b` (1,277 files
> signed and verified, package_check PASS, tamper tests refused). It fixes typing in a setup field losing the keyboard focus when
> the window updates (found by a new end-to-end check; build 5 had it). Do not install build 5 (`…build5-SUPERSEDED`).
>
> **2026-11-17: build 5 supersedes build 4.** `release/0.3.0-rc.5.build5/installer/GuardianX_Setup_v0.3.0-rc.5.exe`, 34,681,774
> bytes, SHA-256 `cc56b29e23fe62d82c4079c64d9bafa8d994cc60338ff526607dcbbceba5c84f`, built by `build_dev.py --build 5` from commit
> `64b0f18`: package_check PASS, manifest signed with the owner's development key and verified (1,276 files), the three tamper
> tests refused, Inno Setup. It adds the UI refinement (welcome, agreement, details, one centred column on every page at full
> screen, icons clipped in scrolling pages) and the redesign's app icon on the program, installer and shortcuts (checked by
> extracting the icon from the built exe and installer). Record: `refine_20261117/REFINEMENT_REPORT.md`. Build 4's folder is
> renamed `…build4-SUPERSEDED`. Sections 1-9 below describe build 4 and stay as written.

The owner's directive of 2026-11-15 is the contract. This report covers Steps 1-3 (B1-B5), shutdown/exit, packaging and the final
verification. Owner-only items: `RELEASE_CHECKLIST.md`.

## 1. What you can install

`release/0.3.0-rc.5.build4/installer/GuardianX_Setup_v0.3.0-rc.5.exe`: 34,650,125 bytes, SHA-256
`c97a26070b1223b037d28546fec125e2341e26e50259df48a4790ab2baf06021`, built by `agent/tools/build_dev.py --build 4` from commit
`506a4cc`.
* **The new window opens by default** in this packaged build (owner decision 2026-11-16, commit `edd5867`; `GX_UI=old` brings
  back the old window, and a source run still defaults to the old one).
* Build pipeline: `package_check` PASS; program manifest signed with the owner's development key and verified (1,266 files);
  tamper tests: a modified exe, a deleted DLL and a planted DLL are each refused; Inno Setup installer. Not Authenticode-signed.
* Internal development build: synthetic/throwaway data only, not for participants (CLAUDE.md: distribution not authorised).
* Builds 2 and 3 of the same day are superseded (`release/…build2-SUPERSEDED`, `…build3-SUPERSEDED`).

**Incident (reported, not hidden):** after a launch check of the build, the assistant's cleanup command `taskkill /IM GuardianX.exe`
also force-closed the owner's **installed** GuardianX, which was running at the time. If a session was open, its last partial
minute may be lost; GuardianX closes a stale session at its next start. The assistant did not relaunch it. Later checks stop only
their own process id (FIXLOG 28).

## 2. Gate results

| Check | Result |
|---|---|
| Step 1: RAM constant 200,000,000 bytes | `6b1f89c`; only the assertions that pinned the old number changed (8 parametrised test IDs renamed) |
| Step 2: memory/CPU, 10 min each, against 2.0 % / 200,000,000 bytes (`MEMORY_REPORT.md`) | a old UI 0.512 % / 62.2 MB; b new UI still 0.653 % / 129.7 MB; c 4 fps 1.348 % / 128.8 MB; d 8 fps 1.494 % / 129.3 MB: **all PASS**; 8 fps chosen |
| Baseline suite (`agent/tests` + `server/tests`) | see section 9 (2,460 passed + 4 environment skips at every batch gate; IDs equal to the baseline except the 8 renamed RAM-boundary IDs) |
| Qt tests (`gx_qt/tests`) | 54 passed (engine policy, QML policy, copy table, real-shell walks B1-B5, tray menu, exit codes, default UI) |
| Exit codes (`test_exit_codes.py`, real window + real tray icon) | 6 of 6 exit 0: normal quit, quit while hidden (through the QML tray menu), quit with a session open, Windows ends the session (tray first / window first; both answer "may end" = 1; session ended "Windows signed out or shut down"), Qt's loop ends first (session ended) |
| Sockets, 2 min, integrated new UI | none (B1, B2, B4/B5); Step 2 runs: 0 |
| Frozen smoke (real spec, trimmed Qt) | Home (8 fps), Settings, agreement dialog, tray menu: 0 QML warnings; loaded Qt DLLs: Core, Gui, Network, OpenGL, Qml, QmlMeta, QmlModels, QmlWorkerScript, Quick, QuickShapes + qwindows; no TLS, no debugger. The 16 refused URLs are Qt probing the program folder for QML modules (refused by the bundle-only policy, then found in Qt's own folder) |
| `package_check` on the build | PASS (TLS rule: Qt's TLS plugins and libssl are dropped; gx_qt now compared with its source like every own module) |
| Launch of the signed frozen build (throwaway home) | "program file check passed", DPI awareness ok; from the release folder it then stops at "cannot confirm that it was installed properly" (no installer marker there), as designed |
| **Real Phase 8 gate on the installed frozen build** | **NOT RUN: owner-only.** The gate requires the installed build, a real session and the operator's attestation of human input (`phase8_perf_gate.py run --official --attest-human-input`); see RELEASE_CHECKLIST |

## 3. Fidelity (pass rule `PASS_RULE_BUILD.md`: >= 99.5 % of non-text, non-intentional pixels within 8/255, both sizes)

Sheets (canvas | Qt | diff) for every fixture: `fidelity/B1`, `B2`, `B3`, `B4B5`, each with `as_shipped/` (the app's wording,
privacy strings masked) and `layout_check/` (canvas wording, preview only) and a `summary.md`.

| Batch | As shipped | Layout check | Cells that miss the rule, and why |
|---|---|---|---|
| B1 00-03 | 6 / 8 | 8 / 8 | 00 @ 638, 01: privacy re-flow (the app's longer wording) |
| B2 04-13 | 18 / 20 | 20 / 20 | 01-based re-flow only |
| B3 14-30 (+ Pip cards) | 38 / 42 | 42 / 42 | privacy re-flows (20 @ 878, 26-pip @ 638, 29) |
| B1-B3 regression after the B4 fixes | | 70 / 70 | (button border width, comparison tool) |
| B4/B5 31-59 (+ tray 47-50) | 40 / 50 | 43 / 50 | 41 @ 638: the agreement dialog is taller than a 478 px window; 45/55/56 @ 638: behaviour change 1 adds "I don't want to take part" to the re-consent footer (the canvas frame has no such button; its 04 frame squeezes the same way); 49: Chromium wraps the 12 px band line about 5 % wider and shrinks the icon by 1 px; 58: the app removes the sign-in question after a save failure (the canvas keeps it); as shipped also 40 (on 01's re-flow) and 50 (the app's longer agreement line wraps differently) |

## 4. Files

Added: `gx_qt/` (agreement, app, art, copy, driver, engine, fixtures, port, preview, preview_data, seams, snapshot, tray, vm, win32,
winsettings; `qml/` 32 files; `tests/` 10 files incl. the exit-code child), `devtools/qt_build/` (fidelity, frozen_smoke, make_smoke_spec, run_host,
socket_check, string_table, test_ids). Changed outside gx_qt: `agent/tools/phase8_perf_gate.py` (RAM constant, Step 1),
`agent/src/main.py` (the AppShell forwarder: GX_UI, then the packaged default flip), `agent/installer/guardianx.spec` (QML as files,
gx_qt hidden imports, unused PySide6/dev modules excluded, Qt TLS/debugger/unused files dropped), `agent/tools/package_check.py`
(gx_qt in OWN_MODULE), `requirements.txt` / `requirements.lock` / `requirements-build.lock` (PySide6-Essentials 6.12.0 and
shiboken6 6.12.0, hashed), `agent/tests/test_phase8_perf_gate.py` (the RAM assertions only), `devtools/qt_spike/compare.py`
(text cut by the window edge is text). No other application logic, no consent/agreement/privacy text, no engine accessor and
not `collector.py` were changed.

## 5. Handlers (every control calls what the Tk control called, on the Tk thread)

The table is the code: `gx_qt/driver.py` `ACTIONS` / `PREFIXED`, one comment per name. Summary: setup Back/primary -> `page.back()` /
`page.primary()`; X / Esc / Enter -> `shell.on_close()` / `_on_escape()` / `_on_return()` rules; dialogs -> `Dialog.finish(value)`
for the dialog's own values; banners -> the banner's own action command and `Banner.dismiss`; Home -> `HomePage.act(key)`; the
Settings/About status band -> the Home page's own `act(key)`; Settings switch -> `checkbox.toggle()` (`_toggled`); explicit
choices, Withdraw, Save a support file (on the Tk thread, as before), Read it / Read the agreement -> their buttons' commands;
navigation -> `AppShell._on_rail`; tray menu items -> the pystray item itself, run on the tray thread (`gx_qt/tray.py`). UI-only:
00 Start/Back, Pip's card. Behaviour changes 1 and 2 (own commits): decline on OB-4/RC-1 -> `SetupFlow.exit()`; X on OB-2/OB-3 ->
`SetupFlow.exit()`.

## 6. Strings

One table, `gx_qt/copy.py`, generated view `STRING_TABLE.md` (kinds app / canvas / privacy-app / privacy-new). Every privacy-app
string shows the app's wording and records the canvas alternative "privacy: supervisor approval needed to switch". The two new
"never recorded" rows are not shown (`NOT_ADDED`).

## 7. States with no canvas frame

`Q13_STATES.md`.

## 8. Deviations from the design (all deliberate)

* No live Pip data (Q7): no activity ribbon, ticks, countdown or app category.
* Stepped animation only (8 fps, measured), off when Windows' animation effects are off; the Settings/About band icon is still.
* Privacy/consent text in the app's wording (re-flows recorded above); the agreement is the app's CONSENT_TEXT (41, 04, 55).
* Behaviour changes 1 and 2 (owner-approved), so 45/55/56 have one more footer button than their frames.
* 58: the app's not-saved view has no sign-in question.
* Settings: the app's result banners (support file saved, refusals) appear at the top of the sign-in section; the "separate
  from your agreement" line is shown in every sign-in state (the app showed it only beside the check box).
* Side pages: the status band's buttons are the Home page's actions (the Tk side pages had none).
* The scrollbar is an overlay thumb shown while scrolling (the canvas draws none).
* Dialog 38's safe button reads "Keep session open" (canvas wording; app: "Keep measuring").
* Tray menu: the QML menu replaces the native Win32 menu on right-click only; the icon, tooltip, left click and Windows
  end-session handlers are the TrayApp's own.

## 9. Fix log and the final suite

`FIXLOG.md` (28 entries).

Baseline suite: the last complete run (after the packaging edits, before the default flip) gave **2,460 passed, 4 skipped** (the
known N6 TSF environment skips), IDs equal to `baseline_test_ids.txt` except the 8 renamed RAM-boundary IDs (`B4B5_SUITE_RESULT.txt`).
The default flip (`edd5867`) touches only `main.AppShell`; the tests that exercise it (`test_startup_imports.py`, `test_stage42_cli.py`,
`test_lifecycle_diagnostics.py`) were re-run after it: 22 passed; `gx_qt/tests/test_default_ui.py` covers the flip (6 passed).
**A complete re-run after the flip was started and stopped by Claude Code because the machine ran low on memory; it was not
restarted** (re-run it with the command in `PROGRESS.md` when memory allows).
