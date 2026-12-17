# Final report — GuardianX 0.3.0-rc.4 build 3, 2026-10-22 (mandate sections 8–10)

*What was done, what was verified, what was not. Facts only; every number below was produced in this pass and is in this folder. Nothing was committed, pushed, published, distributed, installed or launched by the assistant; `.env` was never opened. This is **not** an independent review and not an approval.*

## 13. The deliverable (first, because it is what you carry)
| Item | Value |
|---|---|
| Installer | `release/0.3.0-rc.4.build3/installer/GuardianX_Setup_v0.3.0-rc.4.exe` — identical copy in `release/0.3.0-rc.4.build3/distribution/` |
| Version / build | `0.3.0-rc.4`, **build 3** (the file name is the same as builds 1 and 2; the build is named by `BUILD_IDENTITY.txt`) |
| SHA-256 (installer) | `9635f2aa4e648fd41424f155045586f89b2f0ef66d5a825d1039bf924b238c96` — 16,784,113 bytes. **Recomputed independently** with Python (the build), `certutil` (installer and distribution copy) and PowerShell `Get-FileHash` (both): all identical, and equal to `SHA256SUMS.txt` and `BUILD_IDENTITY.txt` |
| SHA-256 (signed manifest, names the build) | `45b4883819d07f0c8c6ad26169a362b876aa4706e1594547acd1f9fc93204c39` |
| Code signing | installer and `GuardianX.exe` **not Authenticode-signed** (owner decision); the program verifies its own 1,003 files against a signed manifest (development key) at every start |
| Previous known-good build | `release/0.3.0-rc.4.build2` (installer SHA-256 `af15b0c5…b6ff`) — unchanged; builds 1 and 2 and every earlier release tree were hashed before and after the build: unchanged |
| Transfer | direct only — USB or in person; never a cloud upload (P17). Send the receiver only the hash line, in writing. `distribution/INSTALLER_TRANSFER.txt` has the exact text; the whole `distribution/` folder (installer + `BUILD_IDENTITY.txt` + `PACKAGE_MANIFEST.txt` + `SHA256SUMS.txt` + `README.txt` + `tester_kit/`) is the hand-over, **plus the text-only handoff tree** (no installer in it) for the keyboard test's reader |

## 1. Initial state and evidence reviewed
`BASELINE_ASSESSMENT.md`. In short: build 2 existed and was verified at package level; the owner reports nine manual checks passed and an automated installed report of `PASS=12 FAIL=0 WARN=0 NA=0` (OWNER-REPORTED; the report file is not in the repository and cannot be bound to a specific build); the keyboard test in real password fields had not been run.

## 2–3. What changed, and why
| File | Change | Why (evidence) |
|---|---|---|
| `agent/src/data_withdrawal.py` | pending marker written before the keys are destroyed, cleared only after the folder is verified gone; `resume_pending_erase()`; shared `_erase_folder()` | **D1 (N1)**: reproduced — after an interrupted withdrawal the next start refused with "could not open saved data" and never finished the deletion |
| `agent/src/main.py` (CRLF kept) | `_finish_interrupted_withdrawal()` called after the instance lock and before anything opens the data | same; checked on **every** start, not only after a failure |
| `agent/src/app/shell.py` | withdrawal-failure message now says "Start GuardianX again to finish deleting it" | the new recovery path |
| `agent/src/platform/data_key.py` | stale `.partial` removed before key creation; any `OSError` ⇒ `DataKeyError` | **D2 (N4)**: reproduced — `FileExistsError` (not a `SealedStoreError`) at every start after a kill during first-key creation |
| `agent/src/buffer/sealed_store.py` | `PRAGMA temp_store = MEMORY` on the in-memory connections | N4 "temporary files and plaintext remnants": SQLite could spill readable pages to a temp file; decided and pinned |
| `agent/tools/read_sealed_epochs.py` (new) | read-only per-epoch numbers from a sealed buffer | the only objective evidence of an engaged protected-field pause on an installed sealed build |
| `agent/tools/protected_field_probe.ps1` (new) | synthetic-text probe window with a real Win32 password box (`-SelfTest` ran: PASS) | a protected field whose nature is certain, without a real sign-in |
| `agent/tools/installed_checks.ps1` | prints the signed-manifest hash; optional `-ExpectedManifestSha256` ⇒ row `I6` binds a result to ONE build | builds 1–3 share the version text, so `I2` cannot tell them apart |
| `agent/tools/build_dev.py` | writes `BUILD_IDENTITY.txt`; copies the tester kit into `distribution/tester_kit/` | same; a tester holding only the USB stick has everything |
| Tests (new) | `test_n1_n4_failure_paths.py` (22), `test_n6_final_checks.py` (15) | see 5 |
| Docs | `BACKEND_HANDOFF.md` (new), `KEYBOARD_PROTECTED_FIELD_TEST.md` (new), `TESTER_GUIDE.md`, `DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md`, `ISSUE_TEMPLATE_test_report.md`, `README_DEV_HANDOFF.md` rewritten; append-only amendments to the owner-decisions, status, owners/dates, authorisation, N1–N6 and `WHICH_FOLDER` records; `PHASE_LOG.md`, `CLAUDE.md` | mandate sections 6–8 |
**Unchanged, verified against inventory v13:** all seven protected files (`epoch.py`, `feature_spec.yaml`, `phase1_profile.py`, `phase0_sensor_validation.py`, `phase8_perf_gate.py`, `test_phase8_perf_gate.py`, `keyboard.py`). **N6 production code was not changed** — no concrete defect was found in the keyboard path (traced end to end; pynput's event filter was read in its installed source: a filtered event is never translated and is still passed to the next hook).

## 4. Sonnet task assessments and consequential decisions
| Task | Class | Needed the stronger reviewer? | Outcome |
|---|---|---|---|
| Baseline, N2/N3/N5 verification | routine | no | no change needed |
| N1 interrupted-withdrawal marker (deletion, data-loss risk) | **consequential** | **yes** | approved with invariants, all implemented and pinned: marker written *before* keys; if it cannot be written the withdrawal still proceeds; cleared only after verification; checked on every start; after a resumed erase show a message and exit; a stale marker can never erase later data (a "done" overwrite, else refuse to start); *no marker + missing keys* stays fail-closed |
| N4 stale key-creation file (key lifecycle) | **consequential** (small) | **yes** | approved: remove a lone `.partial` (never used to seal anything); map every `OSError` to `DataKeyError`; test rotation too |
| N6 approach (keyboard capture) | **consequential** | **yes** | no production change; add the real-control test, the fail-open limitation pin, the 250 ms window pin, an observable the tester can read; procedure rows as written |
| Evidence attribution; handoff traps (`server/` is empty; sync stub vs "no network code"); SQLite temp storage | decisions | **yes** | applied: owner-reported evidence not bound to a build; handoff written from the code; temp-store decided and pinned |
*The consultation used the session's **advisor tool** (a stronger reviewer that sees the whole transcript). The tool does not say which model answers, so this record does not claim an "Opus 5.5" review. It is **not independent**. Subagents were not used (owner rule).*

## 5–6. Tests added, commands, results
Command (never plain `pytest`): `PYTHONDONTWRITEBYTECODE=1 HOME=<throw-away> USERPROFILE=<throw-away> LOCALAPPDATA=<throw-away> PYTHONPATH=agent/tools python -B -m pytest agent/tests -q -p no:cacheprovider -p nohook_plugin`.
| Run | Result |
|---|---|
| New failure-path tests (D1, D2, temp storage) | 22 passed |
| New N6 final checks (3 real Win32 control tests; 1 limitation pin for a failed focus lookup / failed class lookup; real inspector that raises ⇒ pause; participant's-minute test; 250 ms window pin; Unicode packet; hook error; no key label in log or support text; mouse click path into and out of the box; reader ×2 incl. `--last-session`) | 15 passed, 0 skipped |
| Full no-hook suite after the fixes (host) | 2,305 passed, 0 failed, 0 skipped (2,271 before + 34 new) — `full_suite_run1_after_fixes.txt` |
| Full no-hook suite, source = inventory v14 (host) | 2,305 passed, 0 failed, 0 skipped in 311 s — `full_suite_final_source_v14.txt` |
| **Full no-hook suite, final source = inventory v15 (host)** | **2,308 passed, 0 failed, 0 skipped** in 318 s (2,271 before this pass + 37 new; the guard refused 0 opens of `.env`) — `full_suite_final_source_v15.txt` |
| Handoff tree copy, clean hash-locked virtual environment | **2,237 passed, 0 failed, 55 skipped** with only the 12 hash-locked packages (`--target` install, base interpreter; 3 skips need the unlocked `cryptography`, 52 need local history) — `clean_tree_final_suite.txt`; inside a `python -m venv` the same lock gives 2 failures that are launcher-stub artefacts (`clean_tree_dry_run_suite.txt`; measured on a trial copy before three tests were added: 2,232 passed, 2 failed) |
| Mutation battery (scratch mirror, repository never touched) | **14/14 killed** (marker order ×2, resume ×2, start-up hook, stale partial, error mapping, temp store, marker-write failure, clear fallback, hook suppression, ES_PASSWORD bit, style read on every class, inspector error) — `mutation_final.json` |
| Per-finding sets | N1 63 · N2 74 · N3 37 · N4 55 · N5 51 · N6 59 (re-run after the amendment) — all passed (`per_finding_sets.txt`; supersets of the earlier 41/73/22/33/33/44) |
| Clean environment from the lock — what it taught | `pip install --require-hashes -r requirements-dev.lock` exit 0, 12 packages, in a `venv` and with `--target`. Two **reproducibility findings** for the backend team (documented in `BACKEND_HANDOFF.md` G, not product defects): (1) inside a `python -m venv` two tests fail because the Windows venv interpreter is a launcher stub that starts the real interpreter as a child (verified) — the documented command uses `--target` and the base interpreter, which is fully green; (2) the dev lock omits the test-only `cryptography`, so three skips appear, one of which hides the whole N5 launch-check module — visible with `-rs`, and `pip install cryptography` runs them (they pass on the host). Not changed: no lock edit, no protected test edited |
| Failure paths executed on synthetic data before fixing | D1 and D2 reproduced; the real Win32 password control read by the production inspector (password ⇒ `password_field`; plain ⇒ none; a BUTTON with the same bit ⇒ none) |

## 7. Package contents and integrity (build 3)
`package_check` (before and after signing): forbidden files 0 · TLS (`ssl`, `_ssl`, `libssl`) 0 · UPX 0 · Build 4 contact details 0 · e-mail/phone shapes and secret assignments in own modules 0 · **packaged code equals source: 64/64 modules** · 74 PE files, 65 with vendor Authenticode (runtime DLLs), `GuardianX.exe` and the installer unsigned. Program folder 1,005 files = 1,003 signed + manifest + signature; manifest verified with the compiled-in key; tamper on scratch copies — modified exe, deleted DLL, planted DLL — each **refused**. Package SBOM `sbom_package_rc4_build3_cyclonedx-1.5.json`: 80 components, valid CycloneDX 1.5. No `.env` in the package; no `__pycache__` in the repository. `[InstallDelete]` of `{app}\_internal` is in the installer.

## 8. Installed checks
**Not run by the assistant** (no dedicated account on this computer; nothing installed or launched). Run read-only against the built, uninstalled build 3 folder, `installed_checks.ps1` gave `I1`, `I2`, `I3`, `I4` (1,005 files match the package manifest, none unlisted) and `I6` (the manifest is build 3's) **PASS**; `I5`/`S1` FAIL because they read the everyday account's real Build 4 entries; `D1–D5` NA (no data folder) — expected. The owner's installed results are OWNER-REPORTED for the previous build.

## 9. Manual checks
Completed (owner-reported, previous build): startup; Start/Pause/Resume/Stop; local data protection; log review; restart; support-file export; tamper on a copy; withdrawal and deletion; uninstall prompt and default. **Outstanding:** all of these once on **build 3** (the withdrawal path changed) — `DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` rows 1–12 (about 15 minutes) with `I6`; the keyboard test (row 13, about 40 minutes); the optional upgrade row 14.

## 10. Keyboard-hook findings and limits
Traced end to end (hook → queue → epoch → store → log / support text). **No character is ever derived**: the hook labels a key by class at the event; pynput's filter returns before translation and still forwards the event. Verified here: the production inspector reads a real Win32 password control (and ignores the same style bit on a button); a participant's minute typed into a password box yields `typing_wpm` 0 and a recorded pause, the same keys in a plain box count; no key label reaches the log or the support text; an error inside the hook is swallowed without a log line. **Limits (documented, pinned or open):** browser, UWP/WinUI, WPF/Qt/Electron/Java password fields and private windows are not detected; the pause is decided by a 250 ms poll (class labels and timing of a few keys can be counted — never characters); a Win32 call that merely *returns failure* leaves the context "unknown = not paused" (pinned; changing it is a behaviour decision); the event-driven driver is not wired. **Proportionate mitigation:** press Pause before typing a password anywhere but a Win32 password box. **Real desktop: NOT TESTED** — `KEYBOARD_PROTECTED_FIELD_TEST.md` is the procedure (runs A–F, probe window, synthetic text, pass rule on run B, cleanup).

## 11. Findings register
`FINDINGS_REGISTER_FINAL.md` (all 16, with evidence and a one-line next action each).

## 12. Owner-deferred
Installer code signing · the 500 ms clock tolerance (provisional) · secret rotation. Not done, not claimed, not reopened.

## 14. Backend handoff
`.claude/security/backend/BACKEND_HANDOFF.md` (sections A–J, grounded in the code; **no server exists**, `server/` is empty package files, the sync module is an offline stub) and the documents it links. The clean handoff tree is generated by `make_handoff_tree.py` into `handoff/guardianx-dev-baseline-0.3.0-rc.4-build3/` (allow-list, scanned; the earlier tree is untouched).

## 15. Exact next steps for the final controlled test round
1. Hand the whole `release/0.3.0-rc.4.build3/distribution/` folder, and the text-only handoff tree for the keyboard test, to the tester **by USB or in person**; send the installer hash line in writing.
2. On the dedicated account (`DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` A–C): install, run rows 1–12 with `-ExpectedManifestSha256` from `BUILD_IDENTITY.txt` — **`I6` must PASS**.
3. Run row 13 (`KEYBOARD_PROTECTED_FIELD_TEST.md`): run **B** is the pass/fail; keep `n6_result.txt`. To read the numbers the account needs the **text-only handoff tree** (copied by USB; it holds `read_sealed_epochs.py`, which is not in the tester kit) and Python 3.14 for that user; use `--last-session` and judge the first row. Without them, do the Tier 1 checks and mark the pass rule "not read".
4. Optional row 14 (upgrade over the previous build, throw-away account).
5. Put `result.txt`, `n6_result.txt` and the installer SHA-256 into `.claude/security/evidence/`; also the saved `result.txt` of the earlier run if it exists.
6. Create the private repository from the handoff tree (`HANDOFF_REPOSITORY_INSTRUCTIONS.md`) and give the backend team the installer by direct transfer with its hash.

## Definition of done (mandate section 9)
| Item | Evidence |
|---|---|
| Repository state and decisions inspected | `BASELINE_ASSESSMENT.md` |
| N1–N6 and other findings assessed | `FINDINGS_REGISTER_FINAL.md` |
| In-scope defects fixed, with regression tests | D1, D2, temp storage — sections 2–3, 5 |
| Targeted and full tests recorded | section 6 |
| Packaging and manifest integrity verified | section 7 |
| One final candidate built; hash independently rechecked; previous builds and evidence preserved | section 13 |
| Keyboard behaviour accurately assessed; manual procedure documented | section 10; real-desktop test **OPEN — MANUAL VERIFICATION REQUIRED** |
| All findings have evidence-backed statuses; limitations and deferrals documented | register; section 12 |
| Backend handoff complete and grounded; tester instructions reproducible | section 14; `TESTER_GUIDE.md` |
| Final report says exactly what passed, what remains and why | this file |

---

## Amendment 2026-10-23 - the reader can show the whole epoch (tools and tests only; no rebuild)

The owner asked how an encrypted buffer is to be read. `agent/tools/read_sealed_epochs.py` showed only the seven integrity columns. It now also has `--all` (every column of every epoch except the batch and session ids, plus `training_eligible`) and `--csv` (the same as CSV on screen, to redirect to a file). Still read-only, standard library only, same Windows account only. Two tests were added to `test_n6_final_checks.py` (all-mode shows every column, no id, writes nothing; CSV parses, is complete, honours `--last-session`): that file now passes 17 of 17 with the no-hook plugin. **The full suite was not re-run after this change**, so the 2,308 / 2,237 counts above describe the state before it. The installer, its hash and every packaged file are unchanged (the reader is not packaged). The build-3 handoff tree still holds the earlier version of the reader; copy the one file over it.

- `agent/tools/read_sealed_epochs.py` SHA-256 `2bfd1a312e89216e4a73b0ccb80602fb4ecf3b702436e9decb69ccfc20174c2a`
- `agent/tests/test_n6_final_checks.py` SHA-256 `dc7d96929d08425edb0e144405579865fd85854ee426ca18978e5068e0b2333c`
