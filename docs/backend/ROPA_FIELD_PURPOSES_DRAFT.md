# Field-by-field purposes — DRAFT input for the Data Protection Lead's ROPA (finding N15; Policy P02)

*2026-10-21. P02: "Every field collected SHALL have a stated purpose in the ROPA. A field with no current use SHALL NOT be collected." Owner decision O-5 approved policy-forced profile-field changes. P02 allows a field to be KEPT when its purpose is stated in the ROPA, and the ROPA belongs to the Data Protection Lead, so this session did not delete any approved field on its own: it states, per field, what the code does today and the purpose that would justify collecting it — or recommends removal. Nothing here is approved.*

| Field (setup screen 5) | Collected today | Used today (client) | Proposed purpose for the ROPA | Recommendation |
|---|---|---|---|---|
| Full name | yes | **no** — held in memory, discarded by the development stub | identifying the participant to match the signed consent form held by the study team (P04) — only if the study's consent process needs it in the app at all | **remove from the client** unless the DPL states this purpose; identity belongs in the separate identity store (P03) |
| Age (18–100) | yes | eligibility check (P04: 18 or over, client and server) | eligibility | **minimise**: replace the number with an "I am 18 or older" confirmation unless age bands are a stated analysis purpose (P10 per-group metrics name language, layout, device and accessibility — not age) |
| Work background (30 options) | yes | **no** — discarded by the stub | stratification of the sample (study design) | keep only if the DPL records the stratification purpose; otherwise remove |
| Email | yes | **no** — discarded by the stub | account contact and recovery (P06: recovery codes + second factor; the server is not built) | keep for the server-backed account once it exists; until then it serves no use in the offline client |
| Password | yes | **no** — discarded by the stub | authentication to the future server (P06) | as email |
| Recovery questions and answers (setup screen 6; restored 2026-10-23 by owner directive, replacing the 2026-10-21 row "removed, N8") | yes — three participant-written questions and answers | **no** — held in memory, discarded by the stub | account recovery by knowledge-based answers (departs from P06; finding N8 OPEN) | DPL to record the purpose or remove; the answers are low-entropy personal data: store only as peppered Argon2id hashes, question text encrypted at rest |

**Status of N15: open-external** — closes when the Data Protection Lead records purposes in the ROPA (or the fields are removed with the owner's go-ahead).
