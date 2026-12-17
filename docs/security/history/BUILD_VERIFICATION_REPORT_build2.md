# BUILD_VERIFICATION_REPORT — GuardianX 0.3.0-rc.4, build 2 (2026-10-22)

**INTERNAL DEVELOPMENT BUILD — SYNTHETIC DATA ONLY — NOT FOR PARTICIPANTS — NOT PRODUCTION-READY — INSTALLER NOT CODE-SIGNED (owner decision).** Made by the main session (Sonnet 5.5, self-reported) with `agent/tools/build_dev.py`; no independent review of the code has been done (`REVIEW_REQUEST_rc4.md`). The gate position is in `BUILD_AUTHORISATION_REQUEST_rc4.md` (REQUESTED — NOT APPROVED). **Nothing was installed, launched or run from the built folder.**

## 1. Identity
| Item | Value |
|---|---|
| Installer | `release/0.3.0-rc.4.build2/installer/GuardianX_Setup_v0.3.0-rc.4.exe` (identical copy in `.../distribution/`) |
| Installer SHA-256 | `af15b0c587bc71ad26531f9a7362683e57d670b79c7dc1a6f55bc9a7c0e9b6ff` — 16,775,887 bytes |
| Executable | `app/GuardianX/GuardianX.exe` SHA-256 `8c61e6e368cd1f42b4373f35dc468e3d999be71ac174e5c4d9aa36652d395131` (PyInstaller embeds timestamps: not bit-reproducible) |
| Version | exe and installer `0.3.0-rc.4` (Windows numeric `0.3.0.4`) |
| Program folder | 1,005 files = 1,003 in the signed manifest + `program_manifest.json` + `.sig` |
| Toolchain | Python 3.14.0, PyInstaller 6.22.3 (onedir, hash-locked), Inno Setup 6 via Python ("Successful compile") |
| **Build 1 is SUPERSEDED** (`release/0.3.0-rc.4.build1/`, marker file inside; do not use) | its installer lacked an `[InstallDelete]` of `{app}\_internal`: installed over an older GuardianX in the same folder it would have left `_ssl.pyd`, `libssl-3.dll` and one Pillow module, which the launch check refuses, so the upgraded program would never have started. Build 2 differs from build 1 only in the installer script (and a rebuilt, timestamp-different executable) |
| Existing releases | rc.1, rc.2, rc.3 builds and Build 4 hashed before and after (including build 1): **unchanged** |
| Failed attempts | attempt 0 (a log line with the non-ASCII repo path crashed a cp1252 console before PyInstaller ran) and attempt 1 (`package_check` correctly rejected 4-letter name words matching inside Tcl/Tk text; the matching rule was corrected) — logs kept |

## 2. Source state
Inventory **v13** (`hashes_source_inventory_v13.txt`, 183 entries; `check`: drift 0; v12→v13: 4 changed, 1 new). The seven protected files are unchanged (six since v10, `keyboard.py` since the O-1 edit). **Packaged code equals source:** all 64 `agent.*` modules in the PYZ equal a fresh compile of their source files, re-checked after signing.

## 3. Integrity (N5) — the application's own manifest check, not installer code signing
Development key `GuardianX-DevManifest-v1` (ECDSA P-256, CNG user key store, non-exportable); public half compiled in. 1,003 files verified with the compiled-in key; tamper on scratch copies — modified exe, deleted DLL, planted DLL — each **refused**. Authenticode: installer and `GuardianX.exe` are **not signed** (project scope decision); 65 of 74 PE files carry vendor signatures (runtime DLLs).

## 4. Package checks (`package_check.py`)
forbidden files 0 · TLS (`ssl`, `_ssl`, `libssl`) 0 · UPX-packed 0 · Build 4 contact details in the folder or PYZ 0 · e-mail/phone shapes and secret assignments in own modules 0 · source equality 64/64. Package SBOM `sbom_package_rc4_build2_cyclonedx-1.5.json`: 80 components, valid CycloneDX 1.5. `.env` never opened; none in the package. `__pycache__` in the repository: 0.

## 5. Tests actually run
| Run | Result |
|---|---|
| per-finding regression sets (`N1_N6_REMEDIATION_RECORD.md`) | N1 41, N2 73, N3 22, N4 33, N5 33, N6 44 — all passed |
| full no-hook suite, source = inventory v13 | **2,271 passed, 0 failed** |
| full suite inside a copy of the clean handoff tree | see `clean_tree_final_suite_build2.txt` |
| mutation battery | 2026-10-21: 59/59 killed; 2026-10-22 new rules Q1, Q2, Q3, S1–S4: 7/7 killed |
| `installed_checks.ps1` (new, read-only) | exercised against a synthetic sealed profile and the built (uninstalled) program folder: PASS where expected; planted defects (a plaintext `epochs.sqlite`, a log line with user name and drive path) were detected as FAIL. Its `I5`/`S1` failures on this machine are correct: they read the everyday account's real Build 4 entries |

## 6. NOT done — do not read this report as proof of any of it
Installing build 2; launching GuardianX; **any** test on a dedicated account (none exists — creating one needs an administrator and was not assumed): uninstall/withdraw on an installed copy, `icacls`/file inspection of a real profile, tamper refusal of an installed copy, an in-place upgrade over an older build, real-hook keyboard checks, the Phase 0 (±5 %) and Phase 8 (overhead) gates for rc.4; independent code review; P14 Cyber Security review; installer code signing (out of scope); secret rotation (out of scope); CI. The 500 ms clock tolerance is provisional and unvalidated (out of scope).

## 7. Findings
None are closed by the build itself. Current per-finding status: `N1_N6_REMEDIATION_RECORD.md`, `STATUS_20261022.md`.
