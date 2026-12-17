# Request: confirmation of an internal, synthetic-data-only development build (0.3.0-rc.4, build 1)

**Status: REQUESTED — NOT APPROVED.** Prepared 2026-10-22 for the supervisors and, once assigned, the Security & GRC Lead. No approval, ruling or exception exists; none is claimed anywhere in this project.

## What is being asked (one paragraph)
GuardianX `0.3.0-rc.4` build 2 (build 1 superseded) is an **internal development build for the backend team: synthetic/test data only, not for participants, not signed with a code-signing certificate, with the open findings below listed on its label.** The project owner has decided to build and hand it over and accepts the project-level residual risks. The supervisors are asked to (1) **assign the Security & GRC Lead role** (no record assigns it), and (2) have that role **confirm in writing** that such a build, with the findings below recorded under policy §8, is permitted — or issue a time-limited exception. Suggested reply: *"Confirmed: GuardianX 0.3.0-rc.4 may be used internally with synthetic data until <date>, with findings N… tracked."*

## Why the build was made before this confirmation (stated plainly, not hidden)
The policy bars **participant data collection** until High findings are resolved (§8); it does not name a development build. The project's own pre-build gate (`SECURITY_REMEDIATION_AND_DEV_BUILD_HANDOFF.md` §5 "Blocks: D…" lines and §10) says a package with "external-listed" items **may be built as a labelled synthetic-data-only artifact with those items listed as open**. Each finding's D-requirement against the source, 2026-10-22:

| Finding | D requirement | State |
|---|---|---|
| N1 | fix required (client) | in-app withdraw + delete, uninstall offer, sealed backups — implemented, source-tested; installed test pending |
| N2 | no (client carries no secrets) | client never reads `.env`; `.env` excluded from every package; rotation record pending (owner/Platform Lead) |
| N3 | fix required | contacts removed from source/tests; package scan runs at build |
| N4 | fix required | AES-256-GCM sealed buffer + backups, DPAPI key, user-only folder — implemented, source-tested |
| N5 | external-listed | launch-time manifest check works with a development key; **no Authenticode certificate** (listed open) |
| N6 | fix required | class-at-the-hook + protected-context pause — implemented; gaps listed (browser/UWP password fields, private windows) |
| N7 | fix required (ordering) | consent verified before any file access — implemented |
| N8 | fix required | rules + question removal — implemented |
| N9 | fix required (client) | dedicated columns, settings hash, clock flag — implemented; owner decisions Q7–Q11 recorded 2026-10-22 |
| N10 | fix required | sanitised, chained, rotated log — implemented |
| N11 | no (document only) | backend contracts written; no server exists |
| N12–N14 | fix required | implemented; N14 package check runs at build |
| N15 | decision (remove or justify) | **justified** by `ROPA_FIELD_PURPOSES_DRAFT.md` (proposed purposes; the Data Protection Lead confirms before any participant collection) |
| N16 | fix (text) | agreement v6 notice — implemented |

This is the project owner's reading of a project-authored gate, **not an approval by the Security & GRC Lead.** If that role rules otherwise, the build is withdrawn from backend use and the findings stay as recorded.

## Findings left open on the label
N1 (installed uninstall test), N2 (rotation record), N3 (contact route), N4 (installed encryption check), N5 (certificate), N6 (rulings Q1–Q6; gaps), N7 (ethics, consent forms), N9 (clock tolerance provisional), N10, N11, N13, N14, N15 (ROPA), N16. Proposed owners and dates: `FINDINGS_OWNERS_AND_TARGET_DATES_PROPOSED.md`.

## Conditions of use (compensating controls)
Synthetic data only · dedicated Windows account or disposable VM only (P17) · installer handed over directly, hashes shared in writing, never uploaded (P17) · the client has no network code (tested) · fail-closed signed-manifest launch check · expiry proposed: **60 days or the first step towards participant data, whichever is first**.

**Amendment 2026-10-22 (final pass).** Build 3 (installer SHA-256 `9635f2aa4e648fd41424f155045586f89b2f0ef66d5a825d1039bf924b238c96`) replaces build 2 as the internal development candidate under this same request: still synthetic-data-only, not for participants, unsigned installer, same conditions of use. Changes since build 2: interrupted-withdrawal completion (N1), stale key-file handling and in-memory SQLite temporary storage (N4), a clearer withdrawal-failure message. **Status unchanged: REQUESTED — NOT APPROVED**; no exception exists; no approval is claimed.
