# BUILD_VERIFICATION_REPORT — GuardianX 0.3.0-rc.4, build 3 (2026-10-22, final pass)

**INTERNAL DEVELOPMENT BUILD — SYNTHETIC DATA ONLY — NOT FOR PARTICIPANTS — NOT PRODUCTION-READY — INSTALLER NOT CODE-SIGNED (owner decision).** Made by the main session (Sonnet 5.5, self-reported) with `agent/tools/build_dev.py`; no independent code review has been done. The gate position is `BUILD_AUTHORISATION_REQUEST_rc4.md` (REQUESTED — NOT APPROVED). **Nothing was installed, launched or run from the built folder.** Supersedes `session_20261022/BUILD_VERIFICATION_REPORT.md` (build 2), which is kept.

## 1. Identity
| Item | Value |
|---|---|
| Installer | `release/0.3.0-rc.4.build3/installer/GuardianX_Setup_v0.3.0-rc.4.exe` (identical copy in `.../distribution/`) |
| Installer SHA-256 | `9635f2aa4e648fd41424f155045586f89b2f0ef66d5a825d1039bf924b238c96` — 16,784,113 bytes. Recomputed with `certutil` (both copies) and PowerShell `Get-FileHash` (both copies): identical to the build's Python hash, `SHA256SUMS.txt` and `BUILD_IDENTITY.txt` |
| Executable | `app/GuardianX/GuardianX.exe` SHA-256 `ffe2537b1374cc5cf418e847f717f99a44ed91efab6c15b11c6d13fc0f165a11` (PyInstaller embeds timestamps: not bit-reproducible) |
| Signed manifest | `program_manifest.json` SHA-256 `45b4883819d07f0c8c6ad26169a362b876aa4706e1594547acd1f9fc93204c39` — **names this build** (builds 1–3 share the version text `0.3.0-rc.4`) |
| Program folder | 1,005 files = 1,003 in the signed manifest + `program_manifest.json` + `.sig` |
| Toolchain | Python 3.14.0, PyInstaller 6.22.3 (one-folder, hash-locked build environment), Inno Setup 6 via Python ("exit 0"); built 2026-10-22 17:51 UTC |
| Existing releases | rc.1, rc.2, rc.3 builds, Build 4 and rc.4 builds 1 and 2 hashed before and after: **unchanged** (`build_result.json`: `existing_release_trees_unchanged: true`) |
| Differences from build 2 | `data_withdrawal.py`, `main.py`, `shell.py` (message), `data_key.py`, `sealed_store.py` (see `FINAL_REPORT.md`); the installer script is unchanged; build 3 additionally writes `BUILD_IDENTITY.txt` and `tester_kit/` into `distribution/` |
| Build log | `build3/build_log.txt` (paths scrubbed to `<repo>`, `<scratchpad>`, `<user profile>`) |

## 2. Source state
Inventory **v14** (`hashes_source_inventory_v14.txt`, 187 entries; `check`: drift 0; v13→v14: 7 changed, 4 new, 0 removed). The seven protected files are unchanged (compared with v13). **Packaged code equals source:** all 64 `agent.*` modules in the PYZ equal a fresh compile of their source files (`package_check_final_recheck.json`, run after signing).

## 3. Integrity (N5) — the application's own manifest check, not installer code signing
Development key `GuardianX-DevManifest-v1` (ECDSA P-256, CNG user key store, non-exportable; same key as build 2, so the compiled-in public key is unchanged). 1,003 files verified with the compiled-in key at build; tamper on scratch copies — modified exe, deleted DLL, planted DLL — each **refused**. Authenticode: installer and `GuardianX.exe` **not signed** (project scope decision); 65 of 74 PE files carry vendor signatures (runtime DLLs).

## 4. Package checks (`package_check.py`, before and after signing)
forbidden files 0 · TLS 0 · UPX 0 · Build 4 contact details in the folder or PYZ 0 · e-mail/phone shapes and secret assignments in own modules 0 · source equality 64/64. Package SBOM `sbom_package_rc4_build3_cyclonedx-1.5.json`: 80 components, valid CycloneDX 1.5 (validated against the official schema, locally). `.env` never opened; none in the package. `__pycache__` in the repository: 0.

## 5. Tests actually run
| Run | Result |
|---|---|
| new failure-path tests (N1 D1, N4 D2, temp storage) | 22 passed |
| new N6 final checks (real off-screen Win32 controls, participant's minute, mouse click path, pins, reader incl. `--last-session`) | 15 passed, 0 skipped |
| full no-hook suite after the fixes | 2,305 passed, 0 failed |
| full no-hook suite, source = inventory v14 | 2,305 passed, 0 failed, 0 skipped in 311 s — `full_suite_final_source_v14.txt` |
| **full no-hook suite, final source = inventory v15** | **2,308 passed, 0 failed, 0 skipped** in 318 s (the guard refused 0 opens of `.env`) — `full_suite_final_source_v15.txt` |
| clean handoff-tree copy in a clean hash-locked environment | **2,237 passed, 0 failed, 55 skipped** with only the 12 hash-locked packages (`--target` install, base interpreter; 3 skips need the unlocked `cryptography`, 52 need local history) — `clean_tree_final_suite.txt`; inside a `python -m venv` the same lock gives 2 failures that are launcher-stub artefacts (`clean_tree_dry_run_suite.txt`) |
| mutation battery of this pass | 14/14 killed (`mutation_final.json`) |
| `installed_checks.ps1` (read-only) against the built, **uninstalled** folder | `I1`–`I4` and `I6` PASS (1,005 files match `PACKAGE_MANIFEST.txt`, none unlisted, the manifest is build 3's); `I5`/`S1` FAIL because they read the everyday account's real Build 4 entries; `D1–D5` NA — all expected (`build3/installed_checks_on_built_folder_NOT_INSTALLED.txt`) |
| `protected_field_probe.ps1 -SelfTest` | PASS (the password box is a Win32 EDIT with `ES_PASSWORD`) |
| `docker compose config` | fails without `POSTGRES_PASSWORD`, passes with a synthetic value (no container started) |

## 6. NOT done — do not read this report as proof of any of it
Installing build 3; launching GuardianX; **any** installed-build test (uninstall/withdraw on an installed copy, `icacls`, tamper refusal of an installed copy, the interrupted-withdrawal path on a real machine); the keyboard test in real password fields (`KEYBOARD_PROTECTED_FIELD_TEST.md`); an in-place upgrade over an older build; the Phase 0 (±5 %) and Phase 8 (overhead) gates for rc.4; independent code review; P14 Cyber Security review; installer code signing and secret rotation (owner-deferred); CI. The 500 ms clock tolerance is provisional and unvalidated (owner-deferred).

## 7. Findings
None are closed by the build itself. Current per-finding status: `FINDINGS_REGISTER_FINAL.md`.

## Amendment (same day, after the build): tester-kit documents and the reader corrected; installer unchanged
A review of the manual keyboard procedure found three documentation errors and one gap, all fixed without touching the installer or any packaged file: (1) the reader numbered every epoch of the whole buffer from 1, so a tester's "epoch 1" would have been the wrong row after earlier runs — `read_sealed_epochs.py` gained `--last-session` (only the most recent Start Session; its id is never printed), and the procedure now says "the first row of the last session is the full minute"; (2) the probe window and the reader were cited at `agent\tools\...`, which does not exist in the distribution folder — the procedure now uses `tester_kit\protected_field_probe.ps1` and says the reader runs from the text-only handoff tree (copied by USB, with Python 3.14 for that user); (3) the smoke test and the tester guide now say so; (4) the mouse clicks the procedure uses to move focus into and out of the password box were tested (click-in: down before the pause, up inside it; 20 suppressed keys; click-out: down inside the pause, up after it): `sensor_integrity_flag` stays 0, no reasons, one click counted — so run B's pass rule stands.

`distribution/tester_kit/` was refreshed with the corrected `KEYBOARD_PROTECTED_FIELD_TEST.md`, `DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md` and `TESTER_GUIDE.md`, and only the kit lines of `SHA256SUMS.txt` were recomputed (the installer line, `BUILD_IDENTITY.txt` and `PACKAGE_MANIFEST.txt` are untouched; the installer SHA-256 was recomputed afterwards with certutil and is unchanged). Source inventory v15 records the two amended files (`hashes_source_inventory_v15.txt`, `inventory_v14_to_v15_diff.txt`): `agent/tools/read_sealed_epochs.py` and `agent/tests/test_n6_final_checks.py`. No `agent/src` file changed, so the packaged code is still the code of inventory v14 (64/64 modules equal source).
