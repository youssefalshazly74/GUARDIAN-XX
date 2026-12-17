# Current status of the 16 findings and of the build — 2026-10-22 (governs `SECURITY_FINDINGS_CLOSURE_REPORT.md` of 2026-10-21 where they differ)

**Build:** `0.3.0-rc.4` **build 2** is the current internal development build (synthetic data only, not for participants, installer not code-signed by owner decision); build 1 is superseded (installer lacked an `[InstallDelete]`, see the build report). Facts and every check: `BUILD_VERIFICATION_REPORT.md`. **Not installed, not launched, no installed-build test run.** The 2026-10-21 statement "gate NOT met — no build" is superseded: the build was made under the project gate's "external-listed" clause (`BUILD_AUTHORISATION_REQUEST_rc4.md`; confirmation REQUESTED — NOT APPROVED; no exception exists). Participant data collection and distribution remain NOT authorised; all High findings must be resolved before either (policy §8).

| Finding | Status now | What changed since 2026-10-21 |
|---|---|---|
| N1 High | code complete; **OPEN — installed verification pending** (uninstall prompt, withdraw on an installed copy; server deletion is backend) | — |
| N2 High | code part **CLOSED — VERIFIED**; **rotation DEFERRED — PROJECT SCOPE** (owner decision 2026-10-22; not performed; old values stay treated as exposed) | `SECRET_ROTATION_PROCEDURE.md` marked deferred |
| N3 High | **CLOSED — VERIFIED** for source, package and handoff tree (the study-team contact route is a placeholder — external) | rc.4 package: 0 contact hits, 0 shape hits |
| N4 High | code complete; **OPEN — installed verification pending** (`icacls`/file inspection on a real profile); plaintext backups of earlier builds stay on upgraded profiles by owner instruction | checker script `installed_checks.ps1` |
| N5 High | launch check operational (two defects fixed: key was None; installer left stale files an upgrade would refuse); installed tamper test pending; **installer code signing DEFERRED — PROJECT SCOPE** | tamper on scratch copies refused ×3; `[InstallDelete]` added (build 2) |
| N6 High | code complete; **OPEN — real-hook verification pending**; gaps documented (browser/UWP password fields, private windows) | — |
| N7 Med | implemented; **open** (ethics, consent forms) | — |
| N8 Med | **closed-verified** (client scope) | — |
| N9 Med | implemented; decisions Q7–Q11 **recorded**; tolerance provisional; open (installed checks) | Q8: unknown (NULL) is excluded — view `training_eligible` = 0 |
| N10 Med | implemented; **open** (installed log grep) | — |
| N11 Med | **open** (no server; documents only) | — |
| N12 Low | **closed-verified** | — |
| N13 Low | locks + SBOM; **open** (CI audit per release) | package SBOM valid (80 components) |
| N14 Low | **package-level evidence** (no TLS, no UPX, minimal native modules) — awaiting acceptance | build report §4 |
| N15 Info | justified (draft); **open** (ROPA by the Data Protection Lead) | decision: keep fields for backend integration |
| N16 Info | implemented; **open** (study-team wording) | — |

Tracked, not findings: C9 (Build 4 on the everyday account; sign-in launch kept deliberately), C10, C11, Q10 (500 ms provisional), Q11 (fairness review deferred). Proposed owners and dates: `FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md`.

---
**Amendment 2026-10-22 (final pass): this table is superseded by `evidence/session_20261022_final/FINDINGS_REGISTER_FINAL.md`.** It is kept unchanged above as the record of the state before the final pass. The build it describes (build 2) is the previous known-good build; the current candidate is build 3.
