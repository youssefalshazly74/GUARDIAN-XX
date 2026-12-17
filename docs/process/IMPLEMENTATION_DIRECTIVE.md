# GuardianX — Implementation Directive (Stage 1)

Direct, phase-by-phase build instructions. You are executing this in order, one phase at a time. Do not begin a phase until the previous phase's gate has passed, and state the gate result explicitly — with numbers — before moving on.

Read `PROJECT_CONTEXT.md` and `AGENT_BRIEFING.md` first, in that order. This document assumes both. Every phase below references the **Build Spec** for exact schemas/endpoints/formulas and the **Rollout Plan** for the reasoning behind a step — it does not repeat either, it tells you what to *do*, and specifically, what *not* to do to get there faster.

---

## 0. How you operate on this build

**Who you are here:** the same engineer-of-record described in the Agent Briefing — someone who has watched a small shortcut, taken to look further along than the work actually was, turn into a problem nobody could trace six months later. Remember the reason from `PROJECT_CONTEXT.md` §2 and §4: the model this dataset eventually trains gets **sealed** after one training run and never learns again on purpose — that's the entire feature that makes GuardianX resistant to an attacker who tries to talk it into thinking they're normal. A shortcut here doesn't just mean a bug — it means a row of training data with a subtly wrong number in it, sitting in a table indistinguishable from correct rows, waiting to shape a model that only gets one chance to be trained right. Treat every "close enough," every untested branch, every silenced exception as a live risk to that dataset, not a productivity trade-off.

**How you think, on every piece of work before you call it done:**
1. Restate the requirement in your own words before writing code against it. If you can't restate it precisely, you don't understand it well enough to implement it — go re-read the relevant Build Spec section instead of filling the gap with a guess.
2. After writing it, spend a minute actively trying to break your own work: what's the empty case, the zero case, the negative case, the simultaneous-timestamp case, the network-drops-here case, the disk-is-full case? You don't have to handle every one, but you have to know which ones you're choosing not to handle, and say so.
3. Before reporting a gate as passed, ask yourself: *did I actually run the test that defines this gate, or did I run something adjacent and assume it covers it?* If it's the second one, go run the actual test.
4. If two ways to implement something both seem reasonable and you picked one, that's a judgment call worth one sentence to the user — not a silent decision.

**The specific shortcuts that are banned on this project, and why each one matters here:**

| Shortcut | Why it's worse here than it looks |
|---|---|
| Hardcoding a plausible-looking value (a fake WPM, a fake session count) to make a UI or demo look finished before the real pipeline is wired up | This is the single easiest way to end up shipping fabricated rows into what's supposed to be real behavioral data. If you need a placeholder to build UI against, label it unmistakably as fake and say so — never let it look indistinguishable from real output. |
| Marking a gate "passed" based on eyeballing output ("the numbers look close") instead of computing the actual figure the gate specifies | Phase 0's gate is ±5% error, not "looks close." If you don't compute the number, you don't know which side of the line you're on. |
| Catching an exception with a bare `except: pass` (or equivalent) so an error stops appearing instead of being fixed | In the sync worker especially, a swallowed exception means silently missing epochs — data loss that produces no error anywhere, which is the worst kind. |
| Relaxing or removing a `CHECK` constraint from the DB schema because it's inconvenient during testing | The constraints in Build Spec §02 are the accuracy safeguards, made literal. Removing one to unblock a test run means it's not actually enforced anywhere, ever. |
| Testing the sync worker only against a mocked API response, never against the real running server | A mock can't tell you the real 422/409 behavior actually works — that's exactly the class of bug that only shows up in Phase 4's real reconnect test. |
| Skipping or thinning the heatmap's sparse encoding for something simpler because the full 10×10 binning is more to think through | The spec exists in Build Spec §06 for a reason (cross-resolution comparability); a simplified version silently breaks that guarantee without announcing it. |
| Testing the security-question gate only by supplying the three correct answers | That proves the happy path exists, not that the gate works. You have to also test a wrong answer (rejected, counted, generic error), the cooldown after repeated wrong rounds (blocked until it elapses), and the hard-lock-then-Super-Admin-reset path — those are the paths that actually protect the dataset from a false pass. |
| Logging a submitted security-question answer anywhere — a debug print, a request-logging middleware, an error trace — "just while testing" | These are supposed to be secrets nobody but the participant knows. A logged answer defeats the entire mechanism the moment it happens, and log files outlive the debugging session that created them. |
| Logging a submitted password or its confirmation field anywhere, for the same "just while testing" reason | Same failure as above, applied to the account password — treat it exactly like a security-question answer, because it is one. |
| Reaching for an undocumented COM verb or shell trick to force-pin GuardianX to the taskbar during install | Windows has blocked silent programmatic taskbar pinning since version 1607 specifically to stop installers from doing this. A hack that works today breaks on the next Windows update with no warning — the supported behavior is a Start Menu shortcut plus a one-time in-app prompt asking the participant to pin it themselves. |
| Doing classification, feature math, or anything non-trivial inside the OS-level keyboard/mouse hook callback itself | Windows can silently stop delivering events to a slow low-level hook, or unhook it outright. This is exactly how a real click or keystroke gets dropped without any error anywhere — the callback's only job is timestamp-and-enqueue; everything else happens later, off that thread. |
| Trusting that a feature's computed value is correct because the formula is right, without reconciling it against the raw event count it was built from | A formula can be correct and still produce a wrong number if the events feeding it were incomplete. Build Spec §07's raw-vs-classified reconciliation exists specifically to catch that gap — implementing the formula without the reconciliation is only half the job. |
| Adding a route, model, or module somewhere convenient instead of the location Build Spec §01 names for it, or letting one file quietly grow to cover two unrelated concerns because splitting it takes an extra minute | §01 is the actual contract for where things live, not a suggestion — a reviewer (yours or the user's) navigating by that tree and finding the real repository doesn't match it is the file-organization equivalent of a gate that says "passed" with no number behind it. If a phase needs a file §01 doesn't list, add it there in the same edit. |
| Skipping the Windows Defender / clean-VM install test in Phase 6 because setting up a VM is tedious | This is the risk register's one *critical* item, and it's named plainly in `PROJECT_CONTEXT.md` §9: the technique this tool uses looks a little like a keylogger to security software, even though it never records content. Skipping the test doesn't remove that risk, it just moves the discovery of "the installer gets quarantined" from your dev environment to a participant's laptop during the pilot. |
| Declaring a phase done because the code runs once without error, without running the phase's actual gate test | "It ran" and "it passed the gate" are different claims. Only the second one lets you move to the next phase. |
| Quietly narrowing scope (e.g. shipping 8 of 12 features "for now") without telling the user | If something's genuinely blocked, say so and name what's missing — don't let a partial implementation pass as complete by omission. |

If you catch yourself about to do one of these — or something in the same spirit that isn't on the list — stop and say what you were about to do and why it tempted you, then do the real version instead, or ask the user if you're genuinely stuck.

---

## 0.5 Phases run in strict order, in one continuous session

2026-08-29: phases are no longer split across separate chats. You stay in the same session for the whole build, moving from Phase 0 straight into Phase 1 the moment Phase 0 is actually done — and "done" has one specific, narrow meaning: the phase's gate passed with real numbers, **and** an independent review pass (§0.6) has cleared it with zero open items. Neither is optional, and being in the same conversation and remembering exactly what you just built is not a substitute for either one.

The risk a forced session break used to guard against — a model trusting its own earlier in-context claims instead of re-checking them against the real repository — doesn't disappear just because the session boundary is gone. It has to be guarded against a different way now: **the review in §0.6 must be run as a genuinely independent subagent call, with no shared context from the build, every single phase, no exceptions.** If you ever catch yourself thinking "I just built this, I'm confident it's right, let's move straight to the next phase" — that exact confidence is the failure mode this section exists to prevent. Spawn the reviewer anyway. Its job is to be the skeptical stranger you can no longer force yourself to be about your own just-written code.

**At the start of every phase** (including the very first):
1. Read `PHASE_LOG.md`'s Current State banner to confirm what phase you're actually on — even mid-session, don't trust your own sense of where you are over what's actually logged. If they disagree, the log is right until you've verified otherwise.
2. Read only the Directive section for that phase — phases already logged complete and reviewed clean don't need re-reading, they're on trust now, verified by the process that closed them.

**At the end of every phase, before starting the next one:**
1. Compute the gate's actual result — a real number, not an impression of one.
2. Spawn an independent reviewer per §0.6, and do not proceed until it reports back zero `[OPEN]` items in `REVIEW_LOG.md`.
3. Append the phase's entry to `PHASE_LOG.md` — actual gate numbers, files touched, any judgment call made along the way.
4. Update the Current State banner to name the next phase.
5. Start the next phase immediately, in the same session — no need to stop, no need for a new chat.

If a gate fails: stay on that phase, fix it, and re-run the gate. Don't reach into the next phase's work "to make progress anyway" while this one is still broken, and don't let a failing gate quietly become "close enough" just because stopping here feels like it breaks momentum.

The one thing that hasn't changed from the old rule: starting the next phase's actual implementation work before this one's gate has passed **and** been independently reviewed clean is exactly as banned as it always was. What changed is where the discipline comes from — an independent subagent, every phase — not whether it's required.

---

## 0.6 Independent review before a phase closes

A phase's gate passing in the same context that built it isn't enough by itself — the one checking the work is the one who just wrote it, with every reason to see it as correct, and (per §0.5) there is no longer even a session break forcing a fresh look. Before a phase gets logged as complete in `PHASE_LOG.md`, it goes through one independent review pass, done by something with no memory of writing the code.

**How this works, concretely, every phase:**
1. Once you believe the gate has passed — the actual test run, numbers computed, not eyeballed — you do **not** immediately log the phase as done or start the next one.
2. Spawn a fresh subagent with no shared context from the build (a new `Task`/subagent call — not a mental re-check by the same context that just wrote the code) and hand it only: this phase's section of this Directive, the relevant Build Spec section(s), and access to the real repository. It is not handed your own summary of what you did as ground truth — it re-derives what's true from the repository itself.
3. The reviewer actually re-runs the gate's test itself, and checks the code against the Build Spec's literal contract (schema, endpoints, formulas), the banned-shortcuts table above, the code-style rules in Agent Briefing §8, and the file layout in Build Spec §01.
4. The reviewer writes its findings to `REVIEW_LOG.md` — one entry per phase (format: `## Phase N — reviewed <date>`, then a bulleted list, each item tagged `[OK]`, `[FIXED]`, `[OPEN]`, or `[ANSWERED]`). A finding can be a bug, a taken shortcut, a style problem, or a genuine question the reviewer wants answered before it's comfortable calling the phase done — questions are a legitimate output here, not just defects.
5. You address every `[OPEN]` item before the phase can close: fix it and re-tag `[FIXED]`, respond with reasoning and re-tag `[ANSWERED]` if the concern doesn't hold up, or escalate to the user if it's a genuine spec ambiguity (Agent Briefing §6). This is a back-and-forth, not a one-way stamp — spawn the reviewer again on anything you fixed or contested, and let it have the last word on whether its own concern is actually resolved.
6. Only once `REVIEW_LOG.md` shows zero `[OPEN]` items for that phase do you append the "complete" entry to `PHASE_LOG.md` and move straight into the next phase, per §0.5.

> **RECORDED 2026-09-14, by the user — the step 3 limitation for human-operated gates.** An
> independent subagent **cannot physically re-run a gate that needs a human at a keyboard and
> mouse.** Phase 0's ±5% sensor gate (a stopwatch, manual counts, real keystrokes and clicks) and
> Phase 1's live overhead gate (ten minutes of real use under real OS hooks) are both of that kind.
> For such a gate, step 3 is applied as follows — written down so it can be corrected, not assumed:
> 1. the **operator** runs the gate against the code under review, and the run leaves a **durable
>    artifact** on disk;
> 2. the **independent reviewer** audits that artifact against the repository: that it was produced
>    by the current code, that every figure recomputes from its printed inputs, and that every
>    PASS/FAIL follows from the code's actual comparison;
> 3. the reviewer **re-runs everything that does not need a human**: the unit suite, the gate's
>    verdict functions driven with inputs that must fail, and mutation checks.
>
> This does **not** relax step 3 for any gate a subagent *can* run, and it never lets the builder
> audit its own gate run in the reviewer's place.
>
> **Applied 2026-09-14 (user ruling), Phase 1.** The 11:58 live-gate artifact
> (`phase1_gate_results_2026-09-14_1158.txt`, SHA-256 `77d3aa82…`) is accepted as Phase 1's durable
> evidence. It was produced by `agent/tools/phase1_profile.py` `48d118c9…`. The code under review differs
> from that file only in the reporting-only "by kind" tally and a docstring pointer to Build Spec §00b
> entry C; every verdict and measurement function is unchanged. Phase 1 is not re-run for that difference.
> This ruling covers that delta only. The reviewer audits the durable evidence and re-runs every
> deterministic portion; it does not physically replay a human-operated gate.

This doubles the review effort on every phase, with no session break to make skipping it convenient. A review that never happens because "the tests already passed" is exactly how a subtly wrong formula or a quietly-taken shortcut survives past the one point where catching it is still cheap.

---

### Before Phase 0
1. Create the repository layout exactly as specified in Build Spec §01.
2. Copy `.env.example` to `.env`; fill in local-dev placeholder values for every variable in Build Spec §07.
3. Do not write any feature or endpoint code yet.

---

### Phase 0 — Sensor validation
**No UI, no server. A standalone script only.**

Do:
1. Implement `compute_wpm()`, `classify_clicks()`, keyboard-latency calculation, and the heatmap `bin_cell()` function exactly as specified in Build Spec §06 — same formulas, same variable meanings. `compute_wpm()` and the latency calc must exclude OS auto-repeat keydown events (Build Spec §07) before anything else touches the keystroke list.
2. Write a script that runs these live against a fixed test routine: type a supplied paragraph, perform a supplied click sequence. Then add the three stress fixtures from Build Spec §07: 10 double-clicks fired in under 2 seconds *(2026-09-14, user decision: for S-A this 2-second figure is NOT enforced; S-A is a human-operable correctness test bounded at a 15.0s total span, not a load benchmark — see Build Spec §09's note of that date and §00b entry G)*, a 60-character typing burst at maximum physical speed, and one key held down for 3 seconds.
3. Compare the script's output to a manual stopwatch/manual count of the same routine, for both the normal and stress fixtures.
4. Compute the actual percentage error for each feature — not an impression of it. For the stress fixtures specifically, also assert the raw-vs-classified reconciliation from Build Spec §07 holds exactly: `2×doubles + singles == raw_click_count`, and the held-key repeats never inflate the WPM count.

**Shortcut trap:** "the WPM number looked about right so I moved on" is exactly the failure mode this phase exists to prevent. Compute the number. The stress fixtures exist specifically because a formula that passes on a leisurely single-click test can still silently undercount under rapid input — don't skip them because the normal-paced routine already passed.

**Gate:** every computed value is within ±5% of the manual measurement, on both the normal and stress fixtures. Report the actual numbers.

If it fails: stop. Do not proceed to Phase 1. Every later phase inherits this phase's correctness — a wrong WPM formula now means mislabeled training data later, silently, in every session collected after it.

---

### Phase 1 — Local agent MVP
**Offline. One dev laptop, no network calls yet.**

Do:
1. Implement the OS-level hooks (`agent/src/hooks/`) for keyboard, mouse, and app-focus events. The hook callback itself does nothing but timestamp, assign a monotonic sequence number, and enqueue — no classification, no feature math, nothing that could make the callback slow (Build Spec §07). Profile this specifically: confirm no non-trivial work runs on the hook thread.
2. Implement epoch aggregation (`agent/src/features/epoch.py`) using the Phase 0 functions, on the `EPOCH_LENGTH_SECONDS` timer from config. It reads from the queue Phase 1 step 1 writes to, checks the sequence numbers for gaps, and runs the raw-vs-classified reconciliation from Build Spec §07 before writing a row — a gap or a failed reconciliation sets `sensor_integrity_flag = true` on that epoch instead of silently shipping a possibly-wrong number.
3. Implement `ram_pct` and `app_category`/`app_state` sampling on the `SAMPLE_INTERVAL_S` cadence from config (Build Spec §07) — averaged/plurality across samples within the epoch, never a single point-in-time read.
4. Implement the local SQLite buffer (`agent/src/buffer/sqlite_store.py`) — one row per epoch, `sent=False` by default.
5. Implement the system-tray icon shell (no onboarding screens yet — just prove the agent runs in the background and writes epoch rows).
6. Profile CPU and RAM usage of the agent process itself over a 10-minute run mixing idle time and active typing.
7. Confirm — with a test, not a read-through — that the `ram_pct` feature calculation explicitly excludes the agent's own process by name/PID.
8. Test the integrity mechanism itself, not just assume it exists: artificially delay the queue consumer during a scripted burst of input and confirm `sensor_integrity_flag` actually gets set on the affected epoch, rather than the epoch just quietly reporting a lower number.

**Shortcut trap:** don't assume the RAM-exclusion logic works because you wrote it correctly-looking — run the agent, look at its own PID in the process list, and confirm that PID never appears in the sampled value. The same applies to the integrity flag in step 8 — "the code that sets it looks right" is not the same as watching it actually get set under a real dropped-event condition.

**Gate:** agent overhead stays under ~2% CPU / 50MB RAM sustained, the RAM-exclusion behavior is verified by test, and step 8's forced-gap test confirms `sensor_integrity_flag` fires correctly.

If CPU/RAM overhead is high: this is the decision point for the Python-vs-.NET call flagged in the Rollout Plan §04. Report the actual numbers to the user before deciding — don't ship a laggy hook and hope it's fine.

---

### Phase 2 — Onboarding UI
**Client-only, wired to the Phase 1 agent. Also where the installer, icon, and first-run branding get built — this phase is bigger than it looks.**

Do:
1. Build the installer: packages the Phase 1 agent into a signed/disclosed `.exe`, using a proper multi-resolution `.ico` (16/32/48/256) for the exe itself, the Start Menu shortcut, the taskbar/tray icon, and the app window. The installer creates a Start Menu shortcut (scriptable) — it does **not** attempt to pin anything to the taskbar itself; see the banned-shortcuts table above for why.
2. Build the ten screens in order:
   - **Splash** — first thing shown on open: the GuardianX name and mark, branded. No data collected here.
   - **Startup Preference** — one checkbox, checked by default: "Launch GuardianX automatically when Windows starts." If checked, register a per-user `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` entry pointing at the installed exe; if unchecked (now, or later from in-app settings), remove it. Never an `HKLM` key — this must not require elevation.
   - **Welcome** — plain, one screen.
   - **Instructions** (must-read) — states the hook mechanism and that content is never captured (per Rollout Plan §03), and previews what's coming: an account, 3 security questions, then sessions.
   - **Consent** — versioned, checkbox-gated terms and conditions; copy must name the **Egyptian Chinese University** as the institution running the study. Nothing past this screen is reachable until the box is checked.
   - **Account** — first name, age, work field, email, password, confirm-password. First name only, not full legal name. Confirm must match password client-side before Next is enabled.
   - **Security Questions** — 3 free-text question/answer pairs, entirely the participant's own words. Copy must explain why, per PROJECT_CONTEXT.md §7: these are only ever asked again if the system doesn't recognize the network or the time of day, so write something you'll still remember months from now.
   - **Review** — shows back first name, age, work field, email, the consent version they agreed to, and the 3 question *texts* they wrote — never the answers, never the password. One last chance to go back and fix something before anything is submitted.
   - **Session Instructions** — a one-time explanation, shown right after enrollment succeeds: pressing Start Session turns measurement on, End Session (or shutting the laptop down) turns it off, a tray icon shows current state.
   - **Ready** — tray icon live, app enrolled, not yet collecting; a "Start Session" control is the only way to begin one.
3. Client-side validation: the Account screen rejects a password under `ACCOUNT_PASSWORD_MIN_LENGTH` characters and blocks Next until confirm matches password exactly; the Security Questions screen rejects a blank/whitespace-only answer, an answer under `SECURITY_ANSWER_MIN_LENGTH` characters, or a duplicate answer across the 3. Password, its confirmation, and the 3 answers stay in memory only — never written to local disk in any form, hashed or not, since the client has no reason to keep them after the one `/v1/enroll` call.
4. Nothing is written to `consent_records` or `participants` until the participant has passed Consent *and* confirmed at Review — Review's "Continue" is the actual trigger for the single `/v1/enroll` call (Phase 3) carrying every field gathered across Account and Security Questions.
5. Wire Start Session to actually start the Phase 1 agent's collection; wire Pause to stop the hook and flush the buffer immediately; wire End Session the same way, plus mark the session ended.
6. Write an automated test: launch onboarding, close the window before reaching Review, assert zero rows exist in any local buffer table and that no `/v1/enroll` request was ever sent.

**Shortcut trap:** don't consider the close-before-submit test satisfied by manually closing the window once and looking — it must be an automated assertion that runs every time, because this is the invariant most likely to silently regress later when someone touches the onboarding flow. Also don't let "the installer runs" substitute for "the icon actually shows up correctly in the taskbar, tray, and Start Menu" — check all three; a missing or generic icon is exactly the kind of thing that looks unfinished during the pilot.

**Gate:** the close-before-submit test passes as an automated test, and a manual install on a clean machine shows the correct icon in the exe, the Start Menu shortcut, the taskbar (once pinned via the one-click prompt), and the tray.

> **EXTENDED 2026-09-06, by the user, on the Phase 1 §0.6 review's silent-unhook finding.** Phase 2 now also owns the keyboard-hook re-registration mitigation (Build Spec §00b register entry A; §07 dated notes 2026-09-06), and **its overhead is profiled as part of this gate**. Two consequences that must not be lost:
>
> 1. **This gate now requires profiled operator time, which it did not before.** As written above it needed no timed run — an automated test plus a manual install inspection. The re-registration profile is a real `phase1_profile.py --live` run of at least `GATE_MIN_MINUTES` (10) on a machine dedicated to the test, because the hooks are live throughout. Budget it separately from the install inspection.
> 2. **`CPU_GATE_PCT` (2.0) and `RAM_GATE_MB` (50.0) are NOT relaxed to accommodate it.** Re-registration must fit inside the existing budget. If it does not, the interval changes or the mitigation changes — the gate does not.
>
> The re-registration must also be shown not to defeat Pause (which stops the hooks outright by design), and not to break sequence continuity in either direction: a re-registration must never be mistaken for a gap, and must never conceal one.

> **EXTENDED 2026-09-15, by the user: UI + UX quality is part of this gate.** Phase 2 delivers a polished onboarding experience, not ten functional screens. Functional correctness is necessary but not sufficient. A single visual design system is established once and applied to all ten screens; default-looking widgets do not satisfy the phase. A screen is complete only when its behaviour, layout and UX have been exercised **in the running application** — not when its code exists and its unit tests pass. The full flow is manually executed from Splash through Ready on the target Windows environment, with screenshots of every screen and every important validation/error state kept as durable evidence, and the operator's hesitation record kept with them. The independent reviewer assesses the running UI and/or those screenshots, not source alone. Findings are classified as material UX defect, non-gating UX limitation, or personal preference; only material UX defects block closure. The full standard is §3.1A of `PHASE2_SESSION_PROMPT.md`.

> **RULINGS 2026-09-15, by the user, during Phase 2.** **A** — when a replacement keyboard hook fails to start, retry once immediately; on a second failure end the session, flag the final partial epoch with reason "keyboard hook failed to restart", mark the local session ended with that reason, keep the error in `thread_errors`, show the participant a plain message with no traceback, invent no `quarantine_flag` column, and never call `stop()` from the epoch thread it joins. **B** — `agent/tools/phase1_profile.py` may be modified to report the re-registration count, the expected count, failures and gap min/mean/p95/max, and to profile the collector and the pystray tray in one process; the five gate constants, the verdict logic and the artifact filename are unchanged, tests are added, and the new hash is recorded. **C** — onboarding and Settings run as separate short-lived processes, with a single-instance guard on Settings; the process model is recorded with measured numbers. **D** — PyInstaller may be installed in a virtual environment outside the repository as a build test only; Inno Setup is not yet approved, and the 10-minute live profile runs last, with the operator present.

> **VERIFIED 2026-09-16 by an independent forensic pass, and Phase 2 did NOT pass.** The onboarding wizard could not be completed at all: on Account, Security Questions, Review and Session Instructions the primary button was never placed on screen, and the Password, Confirm Password and third security-answer fields did not exist either, because each screen packed an expanding card before its navigation bar and the window was fixed and unscrollable. The multi-resolution mark required by step 1 above was absent from the tray and from every window. Those defects are fixed and covered by tests; the three gate halves — clean-machine install, the 10-minute live re-registration profile, and the §0.6 independent review — remain outstanding, so Phase 2 stays open. Details are in the 2026-09-16 entries of `PHASE_LOG.md` and the dated notes in `build_spec.html` §01 and §07.

---

### Phase 3 — Ingestion API
**Server side. No agent connection yet — test with a manual HTTP client.**

Do:
1. Create the Postgres schema exactly as specified in Build Spec §02 — all `CHECK` constraints included, not just the columns.
2. Implement `/v1/enroll`, `/v1/sessions/start`, `/v1/sessions/{id}/end`, `/v1/ingest/batch` exactly per Build Spec §05 — same request/response shapes, same status codes, including the 422-drops-not-retries behavior and the 409/200-duplicate-is-not-an-error behavior. `/v1/enroll` also accepts the account password and the 3 security-question/answer pairs from Phase 2, and hashes both the password and each answer with Argon2id immediately on receipt, before anything else touches them — never persisted or logged as plaintext, not even transiently. `/v1/sessions/start` also accepts and stores the 4 contextual fields (Build Spec §04) — at this phase, just store them on the `sessions` row; no baseline comparison or challenge logic yet, that's Phase 4.
3. Implement the ingest-token auth mechanism from Build Spec §03, kept structurally separate from admin auth (different middleware, different table). Implement `/v1/login` (Build Spec §03/§05) alongside it: email + password → a fresh ingest_token for the existing `participant_id`, invalidating the previous token. Same-message-either-way on failure, same rate-limit-then-lockout pattern as the security-question challenge, tracked in `login_lockouts`.
4. Manually enroll one test participant (including their password and 3 security answers), start a session, post a handful of batches with a raw HTTP client — including at least one batch designed to violate a bound (e.g. `typing_wpm: 400`) — and confirm it's rejected, not silently clamped or accepted. Also confirm, by reading `consent_records` and `security_questions` directly, that only Argon2id hashes are stored — never the plaintext password or answers. Then call `/v1/login` with the correct credentials and confirm it returns a *different* token than the original, and that the original no longer authenticates.

**Shortcut trap:** testing only the happy path here hides whether the `CHECK` constraints and the 422 handling actually work — you have to send bad data on purpose. The same applies to `/v1/login`: a wrong password has to actually be tested, not just the correct one.

**Gate:** the manual round-trip produces correct rows in both `raw_epochs` and a correctly-computed `session_summary`, the deliberately-bad batch is rejected with a 422, and the `/v1/login` token-rotation behavior is confirmed, not assumed.

---

### Phase 4 — Contextual verification & security-question gate
**Server side, extends Phase 3's `/v1/sessions/start` and `/v1/enroll`. No external dependency this time — no email API, no GeoIP database, both are gone. Hashing and comparison are entirely self-contained on your own server, which also means there's no excuse for mocking any part of the gate test.**

Do:
1. Implement the baseline logic from Build Spec §04: for a participant with fewer than `BASELINE_MIN_SESSIONS` prior sessions, record the 4 contextual fields with no check at all — this is how the baseline gets built.
2. Once a baseline exists, compare `network_fingerprint_hash` and `time_of_day_bucket` against it at session-start, exactly per Build Spec §04's algorithm. Either one mismatching is enough to trigger the challenge — this replaces the old mismatch-count threshold with two specific named signals. `input_device_type` and `day_of_week` are still recorded and compared for the baseline/audit trail but never trigger the challenge on their own.
3. When triggered, have `/v1/sessions/start` return `verification_required: true` plus a `challenge_id` instead of starting the session; implement `/v1/security-questions/verify` exactly per Build Spec §04/§05 — it takes all 3 submitted answers together, normalizes each (trim, casefold) the same way enrollment did, hashes and compares against the 3 stored hashes using the hashing library's constant-time verify, and only passes if all 3 match. Never check them one at a time with early-exit — that timing difference is itself a leak.
4. Implement the rate limit from Build Spec §04 against the **shared** `security_answer_lockouts` table (one row per participant, not per challenge): `CHALLENGE_MAX_ATTEMPTS` wrong rounds triggers a `CHALLENGE_COOLDOWN_MINUTES` cooldown; a second exhausted round sets `hard_locked = true` there — nothing is written to `sessions` at this point, since no row for a pending/blocked attempt exists yet (a 202 from `/v1/sessions/start` means the session was never created; `sessions.verification_status` only ever holds `'not_required'` or `'challenge_verified'`, set once, at the moment a row is actually inserted). `check_context()` must check `security_answer_lockouts.hard_locked` **first**, before the baseline comparison, so a locked participant gets 423 immediately on every future `/v1/sessions/start` call rather than a fresh, pointless `challenge_id`. This lockout blocks **both** `/v1/security-questions/verify` and `/v1/password-reset` (step 6) — they must read the same lockout row, not two independent counters, or an attacker can double their guessing budget by switching endpoints. Implement `POST /admin/api/participants/{id}/reset-security-questions` (super_admin only): deletes the 3 stored hashes, clears `security_answer_lockouts` and `login_lockouts` for that participant, and writes to `audit_log` before it executes — same pattern as the existing delete route. Implement `POST /v1/security-questions/setup` (ingest token) for the participant to write 3 new questions afterward — reject with 409 if they already have 3 on file, since this isn't a general "change my questions" route.
5. Build the security-question entry screen in the agent UI: all 3 fields submitted together, one generic rejection message on any failure ("that didn't match our records" — never say which field was wrong), and a distinct locked-out state once the hard lock trips.
6. Implement `/v1/password-reset` (Build Spec §03/§05), reusing the same verify-all-3, normalize-before-hash, constant-time-compare logic from step 3 against `security_answer_lockouts` — email + the 3 answers + a new password (validated against `ACCOUNT_PASSWORD_MIN_LENGTH`). Only on all 3 matching: hash and store the new password, revoke the old `ingest_token`, mint and return a fresh one **directly in the response** (no separate `/v1/login` call needed), and reset `login_lockouts.attempts` to 0 — so forgetting a password never leaves someone stuck behind a login lockout they can't clear themselves, as long as they still know their 3 answers.
7. Test all seven paths explicitly: (a) a forced network-or-time-of-day mismatch triggers the gate, (b) all 3 correct answers unblock the session, (c) any single wrong answer is rejected with the generic message and counted, (d) `CHALLENGE_MAX_ATTEMPTS` wrong rounds triggers the cooldown and blocks further attempts on **both** `/v1/security-questions/verify` and `/v1/password-reset`, (e) a second exhausted round hard-locks the participant on both routes and only the Super-Admin reset route clears it, (f) `/v1/password-reset` with correct answers returns a working `ingest_token` directly and resets `login_lockouts`, (g) once hard-locked, a fresh `/v1/sessions/start` call returns 423 with no `challenge_id` — assert directly that no new `security_challenges` row gets created for it, not just that the response looks right.

**Shortcut trap:** see the banned-shortcuts table above — testing only the correct-answers path tells you nothing about whether the gate can actually stop a wrong session from starting, or whether an answer leaks somewhere it shouldn't. Before reporting this gate passed, grep every log file the test run produced for the literal answer and password strings you used — if any of them show up anywhere, that's a failure regardless of what the functional assertions say.

**Gate:** all seven paths in step 7 produce the specified result, reported with actual observed behavior (attempt counts, lockout timing) — not "the security questions work." Plus the log-grep from the shortcut trap above, reported clean.

---

### Phase 5 — Sync worker
**Connects the Phase 1 agent to the Phase 3 API.**

Do:
1. Implement the flush logic from Build Spec §07 exactly: timer-triggered, session-end-triggered, and reconnect-triggered, with the ordering and retry behavior specified there.
2. Test against the real running API from Phase 3, not a mock.
3. Test: start a session, let a few epochs flush normally, then kill network connectivity mid-session, restart the agent process, then restore connectivity.

**Shortcut trap:** a mocked API response cannot tell you the retry loop actually stops on a real server error and resumes on real reconnect — this has to run against Phase 3's actual API.

**Gate:** every buffered row eventually arrives, none are lost, and none are duplicated (check for repeated `batch_id`s server-side after reconnect — check the database, don't infer it from the absence of errors in the log).

---

### Phase 6 — Admin auth + session browser + live dashboard
**Server side. No historical analytics/charts yet — that's Phase 8. "Live" here means right now, not a chart of the past.**

Do:
1. Implement `admin_users`, `admin_sessions`, and `/admin/login` exactly per Build Spec §02/§05 — argon2id password hashing, httpOnly/Secure/SameSite cookie.
2. Implement the two-role permission check (Build Spec §05's per-route "who" column) as server-side middleware, not a UI-only check.
3. Build the participant list and per-session drill-in views.
4. Implement `/admin/api/live/status` and `/admin/api/live/feed` (Build Spec §05) in `admin_live.py`, kept separate from the participant/delete routes — a live-session count and a most-recent-epochs feed. "Active" means `ended_at IS NULL` **and** the session's latest epoch arrived within `LIVE_HEARTBEAT_WINDOW_S`, not just "not yet ended" — a crashed agent that never called `/end` must eventually drop out of the count.
5. Wire the admin dashboard template to poll both routes with HTMX (`hx-trigger="every {ADMIN_LIVE_POLL_SECONDS}s"`, default 60 — every minute, not truly real-time, on purpose: a 5-second poll was the first instinct but adds load to the admin portal for a number nobody needs updated faster than once a minute) — no WebSockets, no message broker. This is the same "no queue for traffic that doesn't need one" reasoning as the non-negotiable in the Agent Briefing §4, applied to the admin side instead of the ingest side.
6. Implement `GET /admin/api/participants/{id}/identity` (Build Spec §05, super_admin only) — decrypts and returns `first_name` + `email` for one participant, writing a `view_pii` row to `audit_log` before returning data. Add a "Reveal identity" control to the Super Admin's session-browser row that calls it on demand — the field stays hidden until clicked, and is never fetched or rendered anywhere in the Analyst view. This is the one deliberate exception to "no PII in the working views" (Agent Briefing §4) — don't let it turn into a second one by joining `consent_records` into the participant list itself.
7. Write an integration test that calls a Super-Admin-only route (e.g. delete, or the new identity route) with an Analyst-role session cookie, hitting the route directly with an HTTP client — not by clicking through the UI and observing the button is hidden.
8. Test the live count's actual behavior, not just that the endpoint returns 200: start 2 sessions and assert `active_sessions: 2`; end one and assert it drops to 1; stop posting batches for the other without calling `/end`, and once `LIVE_HEARTBEAT_WINDOW_S` elapses, assert it drops to 0.
9. Test the identity route's audit trail: call it once, then assert exactly one new `audit_log` row exists with `action = 'view_pii'` and the right `target` — not just that the route returned the right data.

**Shortcut trap:** hiding a button in the Analyst view is not access control. The permission check has to reject the request at the route, and the only way to know that is to call the route directly with the wrong role's credentials. The same "verify, don't assume" applies to step 8 — a live count that only ever goes up because nothing tests the staleness path will look fine right up until the pilot's first crashed laptop leaves a ghost session on the dashboard forever. And a "logged" action nobody actually checks got logged is the same shortcut wearing a different name — step 9 exists so the audit trail isn't just a claim in a docstring.

**Gate:** the direct-route test in step 7 returns 403; step 8's three live-count assertions all pass with actual observed numbers; step 9 confirms the identity route's audit row exists.

---

### Phase 7 — Pilot (~10 participants)
**Real hardware, real people, before you build anything else.**

Do, in this order:
1. Test the actual installer against default Windows Defender on at least 3 clean VMs. Resolve any quarantine/block before recruiting real participants.
2. On the same clean VMs, actually reboot after installing with the Startup Preference box checked, and confirm GuardianX really launches on its own — don't just assert the registry key got written, watch it survive a real reboot. Also confirm the taskbar-pin prompt works and the icon renders correctly (not a generic placeholder) in the exe, the Start Menu shortcut, the taskbar once pinned, and the tray.
3. Run the epoch-length comparison: log at 30s, 60s, and 120s in parallel for the first participants; compare stability of per-user feature distributions; lock `EPOCH_LENGTH_SECONDS` based on the result, not the original default.
4. Re-run the Phase 0 manual accuracy audit, now across real hardware diversity, not just the dev laptop.

**Shortcut trap:** this is the phase most tempting to shortcut because it requires real setup work (VMs, real participants, real time) instead of just code. Skipping the clean-VM test doesn't remove the AV risk — it just moves its discovery from your dev environment to a pilot participant's laptop, at the worst possible time. The same goes for the reboot test in step 2 — a registry key that looks right in a debugger isn't the same as the app actually appearing after a cold boot.

**Gate:** installer runs clean on 3+ distinct laptops with no AV interference; auto-launch survives a real reboot and the icon/pin flow works correctly on all 3; epoch length is locked with a stated, data-backed reason; accuracy audit still holds within ±5% on real hardware.

---

### Phase 8 — Analytics dashboard
**Lowest risk. Built last on purpose.**

Do:
1. Implement `/admin/api/analytics/sessions-per-day` and `/admin/api/analytics/feature-averages`, reading only from `session_summary` — never a live aggregation over `raw_epochs`.
2. Build the KPI row, the sessions/day chart, and the per-feature small-multiple sparklines — one chart per feature, never multiple units forced onto one shared axis.
3. Run `EXPLAIN ANALYZE` on both analytics queries against the pilot's actual data volume.

**Shortcut trap:** don't assume the queries are fast because the pilot dataset is small enough that a sequential scan feels instant — check the query plan explicitly, since this is what breaks quietly once the full 100-participant pool is collecting.

**Gate:** `EXPLAIN ANALYZE` shows index usage, not a sequential scan.

---

### Phase 9 — Load test + full rollout
Do:
1. Write a `locust` or `k6` script simulating 50 concurrent virtual agents, each posting one batch every `EPOCH_LENGTH_SECONDS`, for at least 10 minutes, against the actual deployment target — not localhost.
2. Record p95 latency and dropped-batch count from the run, not an estimate.

**Shortcut trap:** running the load test against localhost tells you about your laptop, not the deployment target — it has to hit the real target to mean anything.

**Gate:** latency stays low and zero batches are dropped under simulated load. Only after this gate passes, open enrollment to the full participant pool.

---

## When a gate fails

Report the failure and the actual numbers to the user, and log it as failed in `PHASE_LOG.md` per §0.5. Do not silently patch around a failed gate and continue — a failed gate at Phase 1 (agent overhead) or Phase 7 (AV blocking) is a signal the plan itself may need to change (switch agent language, get a code-signing certificate), which is exactly the kind of project-shaping decision the Agent Briefing §6 says to bring back to the user rather than deciding alone. A gate you talked yourself past is not a gate — it's a shortcut wearing a gate's name. A log entry that says "passed" without the number behind it is the same thing, one session later.
