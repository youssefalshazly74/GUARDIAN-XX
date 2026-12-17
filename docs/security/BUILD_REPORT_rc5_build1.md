# Build report — GuardianX 0.3.0-rc.5 build 1 (2026-10-23)

**INTERNAL DEVELOPMENT BUILD — SYNTHETIC DATA ONLY — NOT FOR PARTICIPANTS — NOT PRODUCTION-READY — INSTALLER NOT CODE-SIGNED (owner decision).** Made by the main session (Sonnet 5.5, self-reported) with `agent/tools/build_dev.py` from the hash-locked build interpreter (PyInstaller 6.22.3, Python 3.14, Inno Setup 6). No independent reviewer saw it; the advisor tool (model not identified) reviewed the plan before work started — that is not an independent review. The primary artifact is `GuardianX_0.3.0-rc.5_SECURITY_REMEDIATION_AND_RELEASE_HANDOFF.html`; this report holds the build evidence it summarises.

## 1. Identity
| Item | Value |
|---|---|
| Version / build | 0.3.0-rc.5 / 1 (built 2026-10-23T14:43:50Z) |
| Installer | `release/0.3.0-rc.5.build1/installer/GuardianX_Setup_v0.3.0-rc.5.exe` — 16,791,925 bytes |
| Installer SHA-256 | `92c43966547c4f89f0172b7a655c0fd27702539b18c05f3743e496a5ea6d663e` — recomputed with Python, `certutil` and `Get-FileHash` on both copies (release and distribution); all equal each other, `SHA256SUMS.txt` and `BUILD_IDENTITY.txt` |
| `GuardianX.exe` SHA-256 | `a4bf38794364ad7df162fde99b4a21707ad7e72d49f02964937509f53bf34fc1` |
| Signed manifest SHA-256 (names this build) | `f8dfc49f3c13cb785746c5c1bca27c85b264ea3aa46ad768a59dc5f95217b680` |
| Program folder | 1,005 files, 1,003 listed in the signed manifest |
| Authenticode | installer: False · executable: False (`False` = not signed; owner decision) |
| Installation status | **not installed, not launched** by the assistant |

## 2. What this build contains (against rc.4 build 3)
Source inventory v16 (205 files) against v15: 166 unchanged, 21 changed, 18 new, 0 removed (`inventory_v15_to_v16_diff.txt`). The seven protected files and the keyboard / protected-context / collector / queue modules are byte-identical to build 3. What changed: the restored password conditions and recovery questions (`shared/credential_rules.py`, `agent/src/app/validation.py`, `setup_pages.py`, `enrollment_controller.py`, agreement `2026-10-23.v7`), the version, and the reader tool; the server reference core is **not** in the build (a package check proves it). After the inventory was frozen and the build made, `inventory_v16.py check` reports exactly one drifted file, `build_spec.html` (a dated documentation callout added afterwards); no packaged module, test or tool changed.

## 3. Integrity (N5) — the application's own manifest check, not installer signing
The manifest is signed with the development key `GuardianX-DevManifest-v1` (ECDSA P-256, CNG user key store, non-exportable; the same key as rc.4, so the compiled-in public key is unchanged). Tamper on scratch copies of the signed folder: modified exe — refused: a program file was changed: GuardianX.exe; deleted DLL — refused: a program file is missing: api-ms-win-core-console-l1-1-0.dll; planted DLL — refused: an unexpected program file is present: planted.dll.

## 4. Package checks (`package_check.py`, at build time and again afterwards)
forbidden files 0 · TLS libraries 0 · UPX 0 · **server-only code or packages in the client build 0** (new check: argon2, cffi, pycparser, `server.*`) · Build 4 contact details 0 · e-mail/phone shapes and secret assignments in own modules 0 · **66 of 66 packaged modules equal a fresh compile of their source** (0 mismatched). Package SBOM `sbom_package_rc5_build1_cyclonedx-1.5.json`: 80 components, valid CycloneDX 1.5 = True. Dependency audit (`pip_audit_rc5.txt`): no known vulnerabilities in `requirements.lock`, `requirements-build.lock`, `requirements-dev.lock` and `server/requirements.lock`.

## 5. Tests actually run
| Run | Result |
|---|---|
| Full no-hook suite, final source (`agent/tests` + `server/tests`) | **2,460 passed, 0 failed, 4 skipped** in 359 s — the guard refused 0 opens of `.env` (`full_suite_final_source_rc5.txt`) |
| Clean copy of the handoff tree, only the hash-locked packages | **2,389 passed, 0 failed, 59 skipped** in 373 s (`clean_tree_suite_rc5.txt`). Run on a trial tree made by the same tool before the register, build report, ledger and evidence logs existed; the published tree differs from it **only in documents** (every non-document file is byte-identical — compared by hash). The skips: 55 carry stated reasons (three tests need the unlocked, test-only `cryptography` package, the rest need local history that is not in the repository) and 4 are the environment-blocked Win32 checks described below |
| Per-finding sets, re-run on the final source | N1 63 passed; N2 74 passed; N3 37 passed; N4 55 passed; N5 54 passed; N6 57 passed, 4 skipped; N7 112 passed; N8 625 passed; N9 69 passed; N10 24 passed; N11 67 passed; N12 334 passed; N14 26 passed; N16 53 passed (`per_finding_sets_rc5.txt`) |
| Mutation battery (restored rules, client flow, server core) | **37 of 37 caught**, survivors: none. The first run caught 36 of 37 and exposed a missing pin (a try refused during a cooldown must not be counted); a test was added and the whole battery re-run (`mutation_auth_restore.json`, first run kept as `mutation_auth_restore_run1_36_of_37_one_gap_found.json` in the working project, published as `history/mutation_run1_36_of_37.json`) |
| `installed_checks.ps1` against the **built, NOT installed** folder (read-only) | PASS=5 FAIL=2 WARN=0 NA=5: I1–I4 and I6 PASS; I5/S1 read the everyday account's real registry (Build 4 is still installed there) and FAIL by design; D1–D5 NA (nothing installed or run). A first attempt with wrong arguments is kept as `installed_checks_FIRST_ATTEMPT_wrong_arguments…txt` |

### The 4 skipped tests — an environment fault, not a pass
The four tests in `agent/tests/test_n6_final_checks.py` that read a **real off-screen Win32 password control** with the production inspector were skipped in the session where this pass ran. On that machine `SetFocus` on an `ES_PASSWORD` edit box never returned (full CPU, no result) — reproduced with a 15-line ctypes script that contains no GuardianX code; plain edit boxes, buttons and static controls returned in 20 ms; `ctfmon.exe` and `TextInputHost.exe` (the Windows text-input services) were running with large accumulated CPU. They passed earlier the same day, so the session's input state changed. Before this pass a hang in that call would have frozen the whole suite; the test now probes in a child process with a 15 s timeout and **skips with that reason** (visible with `-rs`). **They are not claimed as passed** and must be re-run on a healthy session. This also matters for N6: a tester whose probe window freezes on the password box should sign out and in and record the fault as "environment".

## 6. NOT done (and by whom it can be)
Installing or launching any build; every installed-build check (rows 4–12 of the smoke test); the real-desktop keyboard test (**N6, testing team**); the in-place upgrade test; Phase 0 and Phase 8 gates for rc.5; any end-to-end recovery journey (no server exists); installer signing, secret rotation and clock-tolerance work (owner-deferred); a publisher-grade review by the Security & GRC Lead (role unassigned; no exception exists for the restored security questions — finding N8 is OPEN).

## 7. Reproduce
From the repository root, with the build interpreter: `python -B agent/tools/build_dev.py --build 1 --evidence-dir <new empty folder>` (a build never overwrites a release folder). Tests: see the primary artifact, section 9.
