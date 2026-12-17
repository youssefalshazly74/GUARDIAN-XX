# Finding owners and target dates — PROPOSED (2026-10-22), pending confirmation by the Security & GRC Lead

*Policy §8: non-compliance "SHALL be recorded as a finding with an owner and a target date". These are proposals by the working session on the owner's instruction (decision 14). Nothing here is marked closed that is not; no role holder is invented — "owner" is a role or the project owner until the role is assigned.*

| Finding | Status (2026-10-22) | Proposed owner | Proposed target | Needed to close |
|---|---|---|---|---|
| N1 High | implemented in source; installed test not run | project owner (client); backend team (server deletion) | 2026-10-29 / 2026-11-30 | uninstall Yes/No/silent + withdraw on a dedicated account; server erase endpoint |
| N2 High | code part closed-verified; **rotation DEFERRED — PROJECT SCOPE (owner decision 2026-10-22), not performed** | project owner | no date set by the owner; revisit before any shared server exists | `SECRET_ROTATION_PROCEDURE.md` completed; scanning/push-protection screenshot |
| N3 High | source and rc.4 package scan clean (see build report); route pending | study team | 2026-11-15 | named study-team contact route; scan of every future package |
| N4 High | implemented in source; installed check not run | project owner | 2026-10-29; Phase 8 2026-11-05 | `icacls` on a dedicated account; tamper refusal on installed files; Phase 8 for rc.4 |
| N5 High | launch check works with a development key (two defects fixed 2026-10-22); **installer code signing DEFERRED — PROJECT SCOPE (owner decision)** | project owner | installed tamper test 2026-10-29 | installed tamper test; (certificate only if the scope decision is ever reversed) |
| N6 High | implemented; gaps listed | Security & GRC Lead (rulings); project owner (checks) | rulings 2026-11-05; real-hook checks + Phase 0 re-run 2026-11-12 | Q1–Q6 rulings; Ctrl+Shift+letter / Arabic layout check; Phase 0 gate |
| N7 Med | implemented | study team / ethics committee | before any participant collection | ethics approval, controller confirmation, approved agreement, signed forms |
| N8 Med | **closed-verified (client scope)** | backend team (server side) | 2026-11-30 | breached-password check and Argon2id on the server |
| N9 Med | implemented; decisions Q7–Q11 recorded; tolerance provisional | project owner | clock calibration OUT OF SCOPE (owner decision); installed tests 2026-11-05 | clock-step and SendInput checks; optional one-hour drift recording |
| N10 Med | implemented | project owner | 2026-10-29 | log grep from an isolated installed run |
| N11 Med | documents only | backend team; Security & GRC Lead reviews | review 2026-11-15; implement 2026-12-31 | server built to `BACKEND_SECURITY_REQUIREMENTS.md`; SV1–SV12 |
| N12 Low | **closed-verified** | — | — | — |
| N13 Low | locks + source SBOM; rc.4 package SBOM at build | Platform Lead | CI dependency audit 2026-11-30 | CI with `pip-audit` and SBOM per release |
| N14 Low | package check evidence at build (see build report) | project owner | accept 2026-10-29 | Security & GRC acceptance of the package check |
| N15 Info | justified in draft; fields kept for backend integration | Data Protection Lead | 2026-11-30 | ROPA entry per field (or removal) |
| N16 Info | implemented (agreement v6) | study team | 2026-11-30 | reviewed information-sheet wording |

**Not findings but tracked:** C9 (Build 4 installed on the everyday account; its sign-in launch is kept deliberately — owner product requirement), C10 (real-data copies in the project folder), C11 (the older GitHub copy was public; contents never scanned), Q11 (accessibility-tool input excluded from training — fairness review deferred to the study-procedure stage), Q10 (500 ms clock tolerance provisional, not empirically validated).

**Amendment 2026-10-22 (final pass).** Current statuses and the evidence behind them are in `evidence/session_20261022_final/FINDINGS_REGISTER_FINAL.md`; the owners and dates above remain **proposals** pending the Security & GRC Lead. N1, N4, N5 now read "installed checks owner-reported on the previous build; repeat rows 10–12 on build 3"; N6 "real-desktop test prepared (`KEYBOARD_PROTECTED_FIELD_TEST.md`), not run".
