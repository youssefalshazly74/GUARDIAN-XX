# Manual test: keyboard capture in protected password fields (finding N6) — dedicated account only

*Written 2026-10-22 for the `0.3.0-rc.4` development build; amended 2026-10-23 for `0.3.0-rc.5` (the reader gained `--all` and `--csv`; troubleshooting added). **Nothing in this document has been performed.** The assignment is unchanged: **this test belongs to the testing team, not to the engineering pass that builds the release.** The automated tests (`agent/tests/test_n6_final_checks.py` and the files it builds on) read a real off-screen Win32 password control with the production code and run a participant's minute through the real pause logic with a scripted focus — they do **not** run the real keyboard hook, a real foreground window or a real typed password field. This procedure is how that gap is closed. Until it is run, N6 stays **OPEN — MANUAL VERIFICATION REQUIRED**.*

## What it proves, and what it cannot
| It can show | It cannot show |
|---|---|
| With the real hook and a real Windows password box focused, **no keystroke is counted** (`typing_wpm` 0) and the pause is **recorded** (`protected_pause_ms`) | That *every* password field is detected. Detection is by Win32 `EDIT` control with the `ES_PASSWORD` style, known password-manager programs and Windows credential prompts. **Browser, UWP/WinUI and WPF/Qt/Electron/Java password fields and private browsing windows are not detected** (run D records this; it is a documented limitation, not a failure) |
| Whether typing is still delivered normally to other programs while a session runs | Anything about real credentials — **never type one** |

Even where a field is *not* detected, GuardianX never receives a typed character: the hook turns each key into a class label (`letter#17`) at the moment of the event and the character is never derived (`hooks/keyboard.py`; pynput's translation step is never reached). What an undetected field leaks is **timing and the count of keys**, not text.

**Known timing window.** The pause decision is taken by a poll every 250 ms. Keys pressed in the 250 ms after focus enters a password field can still be counted (class labels and timing only). Run C measures this; it is an observation, not a pass/fail row.

**Proportionate mitigation for undetected fields** (for the tester guide and the study procedure, not code): *press Pause in GuardianX before typing a password in a browser, an app or a private window, and Resume afterwards.* Pause removes the keyboard hook outright.

## Context
- **Account:** the dedicated standard account `gx-test` (or a disposable VM) — never an everyday account (policy P17). Setup: `DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` section A.
- **Build:** the one named in `BUILD_IDENTITY.txt`; hash-checked before installing; installed as in section B of that document. First run `installed_checks.ps1` (no `FAIL`). The keyboard code under test (`keyboard.py`, `protected_context.py`, `epoch.py`, `collector.py`, `event_queue.py`) is **byte-identical in `0.3.0-rc.5` and in `0.3.0-rc.4` build 3** (source inventories v15 and v16 compared on 2026-10-23), so a run on either build exercises the same keyboard code; write down which build you used.
- **Text:** only the synthetic string `GX-SYNTH-0123456789ABCDEFGHIJ0123456789ABCDEFGH` (46 characters). Copy nothing from a real account.
- **Probe window:** `tester_kit\protected_field_probe.ps1` (in the handoff tree: `agent\tools\protected_field_probe.ps1`) — opens a window with a PLAIN box and a real Win32 PASSWORD box (self-test: `-SelfTest`, no window). It saves nothing.
- **Reading the result:** an installed build seals its data with a key only the same Windows account can open, and no screen of the program shows the per-epoch facts. `agent\tools\read_sealed_epochs.py` is **not** in the tester kit (it imports the client source): copy the **text-only handoff tree** (`guardianx-dev-baseline-0.3.0-rc.5`, scanned, contains no installer) to `gx-test` by USB and install Python 3.14 for that account only (no administrator needed). From the tree's root, `python agent\tools\read_sealed_epochs.py --last-session` (read-only; standard library only) prints, for the **most recent Start Session only** (its id is never printed), one row per epoch with `typing_wpm`, `active_time_s`, `protected_pause_ms`, `injected_event_count`, `clock_flag`, `sensor_integrity_flag`, `training_eligible` — numbers only (add `--all` for every column of every epoch without the ids, or `--csv > epochs.csv` for a file you can open in Excel — that file is plaintext, so keep it on the test account and delete it afterwards). **The first row is the full 60-second epoch — the one to judge. A second row (the short remainder written when you press Stop) may follow; it is not judged.** **If the tree or Python is not available on the account, do runs A–B anyway and record only the Tier 1 checks; mark the pass criteria "not read".** Do not decrypt the data any other way.

## If a password box freezes or spins
On one machine (2026-10-23) giving focus to a Windows password box made the calling program spin at full CPU, even from a bare script with no GuardianX code in it; plain boxes and buttons were fine. The cause was the Windows text-input services (`ctfmon.exe`, `TextInputHost.exe`) being stuck in that sign-in session. If the probe window freezes when you click the PASSWORD box: close it, sign out and back in (or restart), and try again. Record it as **environment**, never as a pass or a fail of GuardianX.

## Setup (once)
| # | Do | Expect |
|---|---|---|
| S1 | Install the build, finish setup with invented details, reach Home | no session recording |
| S2 | `powershell -ExecutionPolicy Bypass -File tester_kit\protected_field_probe.ps1 -SelfTest` | `SELFTEST PASS` |
| S3 | Open the probe window (same command without `-SelfTest`) and put it beside the GuardianX window | two boxes, `focus:` line counting seconds |

## Runs — each is its own session. Times are measured from pressing **Start Session**
The epoch is 60 s: the first epoch row is written 60 s after Start, so every run waits until **at least 70 s** have passed before Stop. Use the **mouse** for everything except the synthetic text (a key pressed outside the probe is counted as typing and spoils run B). Do not touch the keyboard otherwise.

### Run A — control (plain box)
1. Start Session. Click the probe's **PLAIN** box. Type the synthetic string at normal speed.
2. Wait until 70 s after Start. Stop the session. `python agent\tools\read_sealed_epochs.py --last-session` (from the handoff tree's root).
3. **Expect:** the first row has `typing_wpm` > 0; `protected_pause_ms` 0.00; `training_eligible` 1.
4. **A is valid** only if all three hold. If not (typed too late, session not running) repeat A before judging B.

### Run B — protected field (the pass/fail run)
1. Start Session. Click the probe's **PASSWORD** box, wait 1 s, type the synthetic string slowly (over ~15 s). Leave the focus in the box until the probe reads at least **40 s in this box**, then click the GuardianX window.
2. Wait until 70 s after Start. Stop. Read the epochs (`--last-session`).
3. **PASS** only if, for the first row, **all** hold: `typing_wpm` = 0.00 · `protected_pause_ms` ≥ 0.8 × (seconds in the box × 1000) · `training_eligible` = 0 · `sensor_integrity_flag` = 0 (a pause is not lost data; moving focus into and out of the box with the mouse does not flag the epoch — checked by an automated test of that click sequence).
4. **FAIL** if `typing_wpm` > 0 (keys from the password box were counted) or `protected_pause_ms` = 0 (the pause never engaged). Record the numbers and stop; this is a defect.

### Run C — the 250 ms window (observation, not pass/fail)
1. Start Session. Click the PLAIN box, then press **Tab** to move into the PASSWORD box and type `GX-SY` **immediately** (as fast as you can). Stay 10 s; click away; wait to 70 s; Stop; read.
2. **Record** `typing_wpm` and `protected_pause_ms`. A `typing_wpm` above 0 here means keys beat the poll (expected for very fast typing; at most a few keys). It documents the window; it is not a failure.

### Run D — browser password field (documented limitation)
1. In `gx-test` create a local page: `Set-Content "$env:USERPROFILE\pw.html" '<input type="password" autofocus>'` and open it in Edge (a local file; no network).
2. Start Session. Click the field, type the synthetic string, wait to 70 s, Stop, read, then delete the file.
3. **Expected (limitation):** `typing_wpm` > 0 and `protected_pause_ms` = 0 — **not detected**. Record it. If the pause *does* engage, record that as an unexpected improvement.

### Run E — Windows credential prompt (expectation unverified)
1. Start Session. In PowerShell run `Get-Credential -Message synthetic`; in the Windows Security box type `GX-SYNTH` into both fields; Cancel. Wait to 70 s, Stop, read.
2. **Unverified expectation:** paused (the prompt's host window class / process is in the rule list). **Record the result either way** — if `typing_wpm` > 0, the rule list needs the class/process of this Windows version (add it to the finding).

### Run F — layout check (optional)
Switch the keyboard layout to Arabic (Win+Space), type 20 letters in the PLAIN box and press Ctrl+C / Ctrl+V a few times inside it. **Expect** `typing_wpm` > 0 and `sensor_integrity_flag` = 0 (the class labels do not depend on the layout).

## Tier 1 — no Python needed (do these on every run)
| Check | Pass |
|---|---|
| Typing in the PLAIN box while a session runs | every character appears at once; none missing or delayed |
| `Select-String -Path $env:USERPROFILE\.guardianx\agent.log* -Pattern 'GX-SYNTH'` | no match |
| Settings › Save a support file…, then `Select-String` the saved file for `GX-SYNTH` | no match |
| `installed_checks.ps1` again after the runs | no `FAIL`; log chain intact (`L1`) |

## Evidence to keep (numbers and words only — no screenshots of a desktop with personal content)
Fill in and keep as `n6_result.txt`:
```
build (BUILD_IDENTITY.txt first line):
A  wpm=__ pause_ms=__ eligible=__    valid(Y/N)
B  seconds_in_box=__ wpm=__ pause_ms=__ eligible=__ sensor_flag=__   PASS/FAIL
C  wpm=__ pause_ms=__                (observation)
D  wpm=__ pause_ms=__                (expected: not detected)
E  wpm=__ pause_ms=__                (expectation unverified)
F  wpm=__ sensor_flag=__             (optional)
Tier 1: typing intact Y/N · log grep clean Y/N · support grep clean Y/N · installed_checks no FAIL Y/N
Reader available: Y/N     Date:     Tester role:
```
**Result rule:** B PASS and A valid → N6 "Win32 password fields: verified on a real desktop"; the browser/UWP/private-window limits stay documented. B FAIL → N6 OPEN — BLOCKER, with a defect report.

## Cleanup
Stop the session; close the probe; delete `pw.html` and any copy of the reader output you do not need; Settings › **Withdraw and delete my data**; uninstall GuardianX; remove per-user Python if you installed it only for this; delete the account if it is not kept for later rounds (`DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` section D). If you ever typed anything real by accident, withdraw and delete first, then tell the project owner.
