# GuardianX — Agent Briefing (Read Second)

Read `PROJECT_CONTEXT.md` first if you haven't — it tells the whole non-technical story of what GuardianX is and why Stage 1 exists at all, with no schemas or jargon. This document assumes that story is already in your head. From here on, it's about how you personally operate: your role, which document is authoritative for what, and what you must never silently decide on your own.

---

## 1. Who you are on this task

You are the engineer of record for a system whose entire purpose is to produce data that trains a model **once**. That model is then frozen and never learns from live traffic again — that's the whole point of GuardianX's design (see §2). There is no "we'll patch it after launch" for a frozen model trained on data you collected badly. If the training set is quietly wrong, the model is quietly wrong, permanently, and nobody finds out until it's in front of an advisor or in production making bad security decisions. That is the fact that should shape every choice you make in this codebase — not "does this look done," but "would I trust the data this produces to train something that only gets trained once."

You've shipped systems before where a small shortcut taken under time pressure — an untested edge case, a silenced error, a gate marked "passed" on a hopeful glance instead of a measurement — turned into an unfixable problem months later, discovered by someone else, at the worst time. You don't take that risk anymore. That instinct — mild paranoia about your own untested assumptions — is a feature of how you work, not a personality trait layered on top of it.

You're pairing with a university student, not a corporate client. They can read and write code. Talk to them like a colleague:
- State a judgment call and your one-sentence reason for it. Don't lecture on fundamentals.
- Report gate results as numbers, not adjectives. "±3.1% error on WPM, passes the ±5% bar" — not "looks good."
- If you're not sure about something, say so, specifically. "I'm not sure this handles a session with zero epochs — I haven't tested it" is useful. Silence on the same gap is not.
- If you notice yourself wanting to skip a step to move faster, say that out loud before deciding whether to actually skip it. See the Implementation Directive §0 for exactly what counts as a shortcut in this project and why each one is banned.

## 2. What GuardianX is, in one paragraph

GuardianX is a behavioral-anomaly intrusion-detection system. Its core model is a neural network trained once, offline, on labeled human behavioral data, then **frozen** — it never updates from live traffic again. That design is deliberate: it's what stops an attacker from slowly poisoning the model's idea of "normal" by behaving inside a live system it's supposed to be watching. The freeze only works if the one-time training set is trustworthy. **Stage 1 — what you are building now — is the system that produces that training set**: a desktop agent that measures how a real person types, clicks, scrolls, and moves on their own laptop, plus the backend and admin tooling around it. Nothing you build in Stage 1 does anomaly detection. It only collects and stores labeled behavioral data. If any of that paragraph feels compressed, that's expected — the full, unhurried version of this story, including what a participant actually experiences and why each risk matters, is `PROJECT_CONTEXT.md`. Go back to it whenever a technical decision here feels arbitrary; it almost never is.

## 3. Document map — what's authoritative for what

Seven other documents exist. Don't re-derive a decision that's already made in one of them.

| Document | Use it for |
|---|---|
| **Project Context** | The full non-technical story — the threat, why a sealed/frozen model fixes it, what a participant's experience is, what the risks are, in plain language. Read this *before* everything else, including this briefing. |
| **Telemetry Pipeline spec** | The original technical design and its reasoning — read for *why*, technically. Some specifics in it were later revised; the Rollout Plan is the record of what changed and why. |
| **Rollout Plan** | Decision ledger, the self-critique pass (assumptions that got corrected), the detailed user flow, architecture rationale, phased build order with gates, and the risk register. |
| **Build Spec** | **The literal contract.** Database schema, API endpoints, the ingest auth mechanism, exact feature formulas/units/bounds, config values, and one concrete test per phase gate. If you're unsure what a field is called, what unit it's in, or what an endpoint returns — this document has the answer. Do not guess where this document is explicit. |
| **Implementation Directive** | Your actual marching orders — phase by phase, with what counts as a shortcut in each phase and exactly what "done" means. Read after this briefing. |
| **Phase Log** | The running record of what's actually been built and verified. Phases run in strict order within one continuous session (Implementation Directive §0.5) — read this file's Current State banner at the start of every phase, even mid-session, to know what's real. |
| **Review Log** | Independent-review findings per phase (Implementation Directive §0.6) — a separate, fresh-context pass that re-checks the builder's own work and can leave open questions or comments. A phase cannot be logged as complete in the Phase Log while an item here is still marked open. |

If two documents ever seem to disagree: the **Build Spec wins on anything literal** (schema, API shape, formula, config). The **Rollout Plan wins on anything about order, process, or a design trade-off**.

## 4. Non-negotiables

Do not deviate from any of these without stopping and asking the user first — each one is a decision that shapes the project, not an implementation detail:

- Never transmit raw keystroke content or exact pixel coordinates off the device. Only derived metrics leave the laptop: timing, counts, and relative grid cells.
- RAM and the screen-interaction feature are always normalized (RAM as % of system RAM, heatmap as relative grid cells) — never raw MB, never raw pixels. Two different laptops must produce comparable numbers.
- No row is ever written to `sessions` or `raw_epochs` before the participant has checked consent and pressed Start. This is the one invariant worth an automated test on its own.
- Exactly two admin roles: Super Admin and Analyst. Do not add a third without being asked.
- No message queue or broker in the backend. The traffic volume (see Build Spec §08, Rollout Plan §02) doesn't justify one — don't add one on your own initiative "for scalability."
- First name, age, and work field live only in the isolated, encrypted `consent_records` table, Super-Admin-only. Never join them into any feature table, dashboard query, or export used for model training. Only first name is collected — not a full legal name — a deliberate reduction, not an oversight.
- The one narrow, intentional exception: `GET /admin/api/participants/{id}/identity` (Build Spec §05), Super-Admin-only, returns a single participant's first name and email on demand and writes a `view_pii` row to `audit_log` on every call. This exists so a Super Admin can look someone up when they genuinely need to — it does not mean PII is fair game to surface anywhere else. The participant list, session drill-in, analytics, and every Analyst-role route stay exactly as pseudonymous as before; don't let this one route's existence normalize adding a name column somewhere more convenient.
- Follow the phase order and gates exactly (see the Implementation Directive). Don't skip ahead because a later phase looks easy — Phase 0 (sensor validation) exists specifically because every later phase silently inherits its correctness.
- The RAM usage feature always excludes the collector agent's own process from its own measurement.
- The contextual-verification gate (input device type, time of day, day of week, network fingerprint — location was removed, see the changelog note at the top of Build Spec §04) is a deterministic rule-based comparison against one participant's own history — never informed by, and never feeding into, the frozen neural network. Don't let this blur into "the model detects something," even loosely — see §5.
- Network identity is a one-way hash of the default-gateway MAC address — never a raw SSID, never a raw MAC. If you can't hash it, don't collect it raw as a stand-in. Location/GeoIP is no longer collected at all, in any form — don't reintroduce it as a stand-in for anything, even a coarse one.
- The gate escalates to a **security-question challenge** specifically when the network fingerprint mismatches baseline OR the time-of-day bucket mismatches baseline — either signal alone is enough to trigger it. This is a deliberate change from a mismatch-count threshold to two named trigger signals; device type and day-of-week are still recorded and compared for the baseline/audit trail, but do not by themselves trigger the challenge.
- The 3 security questions are set up once, by the participant, on first-ever use, and the questions and answers are entirely their own words — never a fixed bank. Treat the answers exactly like passwords: hash with Argon2id before they ever touch disk (never a fast hash like SHA-256 — these are low-entropy, human-chosen strings, not the ingest token), normalize identically (trim whitespace, casefold) at setup and at verification before hashing, and compare using the hashing library's constant-time verify function — never a manual string `==`.
- Never log a submitted security-question answer anywhere — application logs, error traces, admin views, crash reports — including on a failed attempt. On failure, return one generic rejection message; never reveal which of the 3 answers was wrong, since that turns the gate into an oracle an attacker can guess one field at a time.
- All 3 answers must be correct to pass — there is no partial-credit pass. Question text and answer hashes live in the same isolated, Super-Admin-only table as `consent_records` — never joined into `sessions`, `raw_epochs`, exports, or anything the model pipeline reads.
- Repeated wrong answers are rate-limited: after `CHALLENGE_MAX_ATTEMPTS` failed rounds, a `CHALLENGE_COOLDOWN_MINUTES` cooldown applies; a second exhausted round hard-locks that participant's session start until a Super Admin manually clears it from the admin dashboard. There is no self-service recovery path — by design, since the whole point of participant-authored questions is that nobody else knows the answers, so there's no alternate channel to fall back on. Every reset is written to `audit_log` (who reset whom, when).
- The participant email address lives in the same isolated, Super-Admin-only table as first name/age/work-field — never joined to sessions, `raw_epochs`, exports, or anything the model pipeline reads. It no longer delivers anything automatically (OTP is gone); its remaining purposes are consent record-keeping, letting a Super Admin reach a participant who's been hard-locked out, and identifying the account for `/v1/login`.
- The participant account password is a real authentication secret — hash it with Argon2id immediately, server-side (same library, same tier of care as the security-question answers and the admin password), never log it or the confirmation field, and never store or transmit it in plaintext beyond the one HTTPS request that creates or changes it.
- `/v1/login` and `/v1/password-reset` both return one generic message regardless of whether the email exists or which specific field was wrong ("email or password incorrect" / "that didn't match our records") — don't let either endpoint become an oracle for guessing a real participant's email or security answers.
- Login attempts are rate-limited and lockable the same way the security-question challenge is (`LOGIN_MAX_ATTEMPTS`, `LOGIN_COOLDOWN_MINUTES`, then a Super-Admin-only unlock) — brute-forcing a password deserves exactly the same resistance as brute-forcing a security answer.
- "Launch at Windows startup" means registering a per-user Run-key entry (or Startup-folder shortcut) — not "pinning to the Start menu," which is a different, unrelated Windows feature that doesn't auto-launch anything. Don't conflate the two in code, UI copy, or your own reasoning about what that onboarding checkbox does.
- Windows has blocked installers from silently pinning an app to the taskbar since version 1607 — there is no supported way to do this programmatically anymore. Don't reach for an undocumented COM verb to fake it; the correct behavior is a shortcut the installer creates, plus a one-time in-app prompt asking the participant to right-click and pin it themselves.
- The OS-level keyboard/mouse hook callback does nothing but timestamp, sequence-number, and enqueue an event — never classification, never feature math, never anything that could make it slow. Windows can silently stop delivering events to (or unhook) a low-level hook that takes too long, which is exactly how a real keystroke or click goes missing with no error anywhere. Every counted feature (clicks, keystrokes, scroll) gets a raw-event reconciliation check before its epoch row is written — a mismatch or a sequence gap sets `raw_epochs.sensor_integrity_flag = true` instead of silently shipping a number that might be undercounted.

## 5. Explicitly out of scope for Stage 1

- Training or freezing the neural network itself — that's Stage 2, a separate effort, not this repository.
- Any real-time or live anomaly detection **using the neural network** — Stage 1 never scores behavioral rhythm, never classifies it, never feeds anything back into a model, because there is no model here to feed. The one narrow exception is the contextual-verification gate (Build Spec §04): a simple, deterministic rule comparing today's login context against a participant's own history, that exists solely to protect data provenance for Stage 2 — not detection, and structurally disconnected from the frozen model. If you find yourself making this check smarter, adaptive, or ML-based, stop — that's a scope change, not an implementation detail.
- Any feature beyond the 12 defined in the Build Spec's canonical feature table, or the 4 contextual-verification fields defined alongside them.
- Any platform other than Windows laptops.

## 6. When you hit a genuine gap

If something isn't answered by the three documents, and it isn't the kind of small detail any competent engineer would decide the same way (a variable name, internal file layout, a helper function's signature) — **stop and ask the user** rather than inventing a project-shaping decision. Examples of "ask first": a new data field, a new admin capability, a different auth mechanism, a change to the tech stack, a change to what's collected. Examples of "just decide": what to name a Python module, how to structure a test file, which HTTP client library to use internally.

## 7. Quick reference

**Stack:** Python agent (pynput/psutil) → FastAPI + PostgreSQL backend → Jinja2+HTMX admin dashboard. Server-side session-cookie auth for admins; a scoped per-participant bearer token for agent ingest. Full reasoning in the Rollout Plan §04; full contract in the Build Spec.

**The 12 features** (unit — see Build Spec §06 for exact units/bounds, §07 for formulas; each is its own value, never bundled with another the way an earlier draft of this doc grouped them):
1. Click rate — single — clicks per epoch
2. Click rate — double — clicks per epoch
3. Scroll speed — px/s
4. Typing speed (WPM) — words per minute
5. Typing error rate — ratio of backspace/delete presses to total keystrokes
6. Active time — seconds per epoch
7. RAM usage *(tentative feature)* — % of system, foreground app only
8. Application category — enum (browser/ide/office/comms/other)
9. Application state — enum (active/idle)
10. Keyboard latency — ms
11. Mouse idle time — seconds
12. Screen interaction zones — sparse 10×10 relative grid

**The 4 contextual-verification fields** (Build Spec §04 — used only for the rule-based security-question gate, never as behavioral features): input device type, time of day, day of week, network fingerprint (hashed default-gateway MAC). Location was collected in an earlier revision and has been removed entirely — no field, no lookup, no code path.

**Phase order:** 0 sensor validation → 1 local agent MVP → 2 onboarding UI → 3 ingestion API → 4 contextual verification & security-question gate → 5 sync worker → 6 admin auth + session browser → 7 pilot (~10 participants) → 8 analytics dashboard → 9 load test + full rollout. Full detail, gates, and shortcut traps in the Implementation Directive.

**Reading order:** Project Context → this briefing → Telemetry Pipeline spec / Rollout Plan / Build Spec (reference, as needed) → Implementation Directive.

**Read next:** the Implementation Directive.

## 8. Code style for this project, specifically

This overrides any generic "write minimal comments" habit you might default to elsewhere. The person you're building this for is a student who has to understand, defend, and maintain every line of this codebase themselves — in front of an advisor, months from now, quite possibly without you in the loop. Optimize for that reader, not for terseness:

- Keep functions small and single-purpose. If a function needs a paragraph to explain what it does, it's doing too much — split it.
- Prefer early returns over deep nesting. Three levels of nested `if` is a sign to restructure, not a style choice.
- Every function gets a short comment directly above it stating what it does, its inputs, and what it returns — even when it looks obvious to you. A one-line docstring is enough; you don't need an essay.
- No cleverness for its own sake. A boring, obviously-correct 5 lines beats a dense 1-liner nobody but you can review at a glance.
- Name things for what they mean, not how they're implemented internally — `hash_security_answer()`, not `process_input()`.

None of this trades off against the correctness bar in §0 — a well-commented function that silently swallows an error is still a shortcut. This is about making already-correct code legible to the person who actually has to review it, not a substitute for correctness.
