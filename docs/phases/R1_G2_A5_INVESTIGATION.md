# R1 — G-2 + NEW-A5: investigation and proposed design

Written 2026-10-08 by the incoming principal engineer (new session), before any implementation.
Status of this document: INVESTIGATION COMPLETE · DESIGN PROPOSED · AWAITING USER APPROVAL.
Nothing in `agent/src`, `agent/tests`, `agent/tools`, `agent/installer`, the gate constants or any
accepted evidence was modified to produce it. Suite re-run while writing: **528 passed**.

Statuses used: PROVEN AT RUNTIME · PROVEN FROM CODE · HYPOTHESIS · DECISION REQUIRED.

---

## 0. Handoff verification (done first, before any investigation)

| Claim in `GuardianX_Master_Session_Handoff.md` | Result |
|---|---|
| Suite 528 passed, 0 xfailed, 4 warnings, `{'keyboard': 49, 'mouse': 32}` | **CONFIRMED** (re-run, Appendix C plugin recreated in this session's scratchpad, fake HOME) |
| 0 `__pycache__`; no commits (`master` has none) | **CONFIRMED** |
| §20 constants: CPU 2.0, RAM 50.0, GATE_MIN_MINUTES 10.0, tolerance 5.0, BURST_ADVISORY_S 15.0 | **CONFIRMED, unchanged** |
| §20 hashes: phase0 tool `47aed08d3f72`, phase1 tool `12c8a6a2954e`, `collector.py 0b9590fd0008`, `hooks/keyboard.py f32f27fe73a8`, `feature_spec.yaml ea3af68f190e`, `REVIEW_LOG.md d91b603bcb1d` | **CONFIRMED, all unchanged** |
| `sqlite_store.py` now `caee372fcae0` (differs from the Phase 1 hash `1abd1c05976c`) | **CONFIRMED** — matches the handoff's own §12 note |
| Accepted Phase 0/1 artifacts in the real `~/.guardianx` unchanged (`be98ae28…`, `77d3aa82…`), `agent.log` 4,061 B / 2026-09-15 | **CONFIRMED** (read-only; fake HOME kept the suite off them) |
| `OPEN_ITEMS.md` FINAL STATE table (line 176) matches the handoff's §14 register | **CONFIRMED** |
| Only three `client_state` keys are written anywhere; consent version is not persisted | **CONFIRMED** (`flow.py:154`, `review.py:193/195`, `settings.py:192` are the only writers) |
| Reinstall skips onboarding and consent | **CONFIRMED AT RUNTIME** — see §2.1 |

One correction to the live state files (not to the handoff): the **Reference hashes table in
`.claude/phase2/STATE.md` is stale**. It still records `main.py 034dbef03c1b`, `tray.py 81a033bb7212`,
`installer.iss 0e7ac4eadcc2`, `sqlite_store.py 1abd1c05976c` as current. Actual values today are
`d1fb0b8fa3c9`, `fe4d7d03e28c`, `09caf72213ff`, `caee372fcae0`. That table predates the Phase B fix
loop; the handoff's §12/§27 values are the correct ones. Recorded here rather than edited, because
the table is part of the historical record of Steps 2–3.

---

## 1. G-2 — tray menu actions fail silently

### 1.1 Mechanism — PROVEN FROM CODE (pystray 0.19.5 as installed)

```
right-click the shield
 -> WM_NOTIFY -> pystray._win32._dispatcher          (_win32.py:396-418, bare `except:`)
 -> Icon._on_notify, lparam == WM_RBUTTONUP          (_win32.py:203)
 -> TrackPopupMenuEx -> descriptors[index-1](icon)   (_win32.py:224)  <- inside _dispatcher's try
 -> Icon._handler.inner -> callback(self)            (_base.py:326-328, try/FINALLY update_menu)
 -> pystray.MenuItem.__call__ -> self._action(icon, self)   (_base.py:453)
 -> TrayApp._start / _pause / _resume / _end_session / _settings / _quit
exception anywhere above -> _dispatcher's `except:` -> icon._log.error(exc_info=True) -> return 0
```

`icon._log` is a plain `logging` logger. **No `logging` handler is configured anywhere in
`agent/src`** (grep: the only hit for "logging" in the whole package is a comment in `notify.py`).
The record therefore falls through to `logging.lastResort`, a `StreamHandler` bound to `sys.stderr` —
and under `pythonw.exe` `sys.stderr is None`, which `notify.py`'s own module docstring documents.
`StreamHandler.emit` then raises, `handleError` checks `if raiseExceptions and sys.stderr:` and does
nothing. The failure reaches **no console, no log file, no screen**.

Left click: `Icon.__call__` -> `Menu.__call__` -> `next(mi for mi in items if mi.default)` ->
`StopIteration` -> `pass` (`_base.py:630-637`). `TrayApp.build_menu()` marks no item `default`, so
**left-clicking the tray icon does nothing** — PROVEN FROM CODE and reproduced (§1.2 case 4).

### 1.2 Runtime reproduction — PROVEN AT RUNTIME (new; the handoff had this as UNPROVEN)

Throwaway probes in this session's scratchpad (never in the repository), driving a **real** pystray
`Icon` built by `TrayApp._create_icon()`, with the **real** popup-menu descriptors from
`icon._update_menu()` — `callbacks[i]` is exactly the object `_on_notify` invokes at `_win32.py:224`
— dispatched through the **real** `pystray._win32._dispatcher`. Inert pynput listeners; fake HOME;
`notify._message_box` recorded instead of shown.

**Case 1 — `store.start_local_session` raises (review G's own scenario).**

| Observable | Result |
|---|---|
| exception escaping to the caller | `None` — fully swallowed |
| `_dispatcher` return value | `0` — Windows is told the message was handled |
| message boxes shown | `[]` |
| new `agent.log` lines | `''` (the log file was never even created) |
| collector running | `False` |
| icon tooltip | `'GuardianX — not collecting'` (unchanged) |
| menu | unchanged |

State stays consistent, but the participant pressed Start Session and got **nothing at all** — no
change, no explanation, no trace. That is the full G-2 claim, now measured rather than inferred.

**Case 2 — `CollectorSession.start()` raises after the active row was inserted.**

| Observable | Result |
|---|---|
| exception escaping / boxes / log | `None` / `[]` / `''` |
| collector running | `False` |
| `TrayApp._session_active` | `True` |
| row in `local_sessions` | `status='active'`, `ended_at_ms=None` |
| icon tooltip | `'GuardianX — not collecting'` |
| **menu header** | `'GuardianX — paused (0 epochs)'`, offering **Resume / End Session** |

Two participant-facing surfaces now **contradict each other**. The tooltip is stale because
`_refresh()` is never reached (`tray.py:117`), while the menu recomputes because pystray's
`_handler` calls `update_menu()` in a `finally`. The participant is told they are "paused" in a
session they never started. `started_at_ms` recorded as `1348278610.06` — see §1.4.

**Case 2b — the hook leak (NEW; most serious).** `CollectorSession.start()` starts the keyboard
hook before the mouse hook and sets `_running = True` only at the very end (`collector.py:150-186`).
With `self._mouse.start()` raising:

| Observable | Result |
|---|---|
| `session.is_running()` | `False` — every surface says "not collecting" |
| **keyboard listener live** | **`True` — the OS input hook is installed and capturing** |
| sampler / epoch threads | `None` / `None` — nothing drains the queue |
| active row in the buffer | present |
| after `session.stop()` | keyboard listener **still live** |
| after `session._keyboard.stop()` | cleared — reachable only through a private attribute |

`CollectorSession.stop()` early-returns while `_running` is `False` (`collector.py:195-196`), so the
leaked hook **cannot be torn down through the public API**. Consequences: an input hook runs while
the application states it is not collecting (against Agent Briefing §4's "nothing is measured until
someone deliberately begins"); the bounded queue fills and drops with its sequence numbers consumed
and no epoch thread to notice; and all of it is silent (case 1).

**Case 3 — the collector's own failure shutdown vs. the tray (NEW).** Driving the real Ruling A path
(`_handle_hook_failure` -> `_shutdown_on_hook_failure`, `collector.py:246-270`):

| Observable | Result |
|---|---|
| store row after shutdown | `status='ended'`, reason "keyboard hook failed to restart" |
| message box | shown (Ruling A does report — this part is **not** silent) |
| `TrayApp._session_active` | **`True` — the tray is never told** |
| tray status text | `'GuardianX — paused (1 epochs)'` — false, the session is over |
| participant then presses **Resume** | collector restarts, `session_id` unchanged |
| that row's status | still `'ended'` |

So **epochs get written under a session the buffer records as ended**, on rows nothing flags. For a
dataset trained on once, that is a measurement-integrity defect, not a UX blemish. It is the same
class as G-2 (state consistency across a failure) and is in the Start Session state machine's scope.

### 1.3 Per-action failure map (code-level, consistent with the probes)

| Action | On failure today |
|---|---|
| `_start` step 1 (`start_local_session`) | silent; state unchanged (case 1) |
| `_start` step 2 (`session.start()`) | silent; orphan active row + contradictory surfaces (case 2); possible live hook (case 2b) |
| `_pause` | `session.stop()` raises -> `_refresh()` skipped; state uncertain; silent |
| `_resume` | `session.start()` raises -> stays "paused"; possible live hook; silent |
| `_end_session` | `stop()` raises -> `end_local_session` never called, `_session_active` stays `True`; session left active until the next agent start closes it as stale; silent |
| `_settings` | `subprocess.Popen` failure -> silent |
| `_quit` | isolated and logged (D-5) but **no participant-visible message**; if `icon.stop` fails the loop keeps running with the store's `on_quit` already closed, so every later action raises — and is swallowed |

### 1.4 Session timestamps are not wall clock — PROVEN AT RUNTIME

`tray.py:111/135/176` and `collector.py:265` all write `time.perf_counter() * 1000.0` into
`local_sessions.started_at_ms` / `ended_at_ms`. Measured value: `1348278610.06` — process-relative
uptime, not a time.

Why it matters now rather than later:
- `build_spec.html` §02 `sessions.started_at TIMESTAMPTZ NOT NULL`; §05 `POST /v1/sessions/start`
  takes `{… started_at …}` and `POST /v1/sessions/{id}/end` takes `{ended_at}`. Stage 1 buffers on
  the device and ships later, so the **stored row is the only source** for those fields. A
  perf_counter value can never become one.
- `perf_counter` restarts per process, so values written by different agents are incomparable —
  which makes `get_active_local_session`'s `ORDER BY started_at_ms DESC` (`sqlite_store.py:363`)
  meaningless across restarts.
- No production code and no test computes a duration from these columns (grep: the only readers are
  tests asserting the value they themselves passed in). **Changing the stored meaning therefore
  requires no test weakening.**

### 1.5 Lifecycle cases checked and found correct (no change proposed)

Startup/autostart, second instance, crash/restart and shutdown/sign-out were re-derived and need no
G-2 work: the HKCU Run value is `"<exe>"` with **no flag** (`autostart.get_default_command`), so an
autostart launch is identical to a manual one and opens no window simply because nothing opens one
(`--background` is still unimplemented — D5's, not ours); a second launch gets the truthful
"already running" box (`main.py:236-252`); a dead agent's active row is closed at the next start
with an explicit reason and `ended_at_ms` NULL (`main.py:306-310`); shutdown/sign-out is F3 and is
host-complete. Settings offers only autostart, device ID and enrollment status — **there is no
in-app way to withdraw**, which matters for NEW-A5 (§2.4).

---

## 2. NEW-A5 — uninstall keeps enrollment; reinstall skips consent

### 2.1 Trace — PROVEN AT RUNTIME

Static (PROVEN FROM CODE): `installer.iss` has **no `[UninstallDelete]`** and no code touching user
data; its only `[Code]` block deletes the HKCU Run value (`installer.iss:71-75`). Inno removes
`{app}` and the shortcuts, and nothing else. `~/.guardianx` is therefore untouched by both install
and uninstall.

Runtime, from the preserved VM run-1 evidence (`.claude/phase2/evidence/step4_vm/`), reconciled
across two independent files:

| Time | Event | Source |
|---|---|---|
| 2026-10-07T20:46:45 | `GuardianX not enrolled. Launching onboarding wizard.` | `07_agent.log:1` |
| 2026-10-08 01:01:05 | `…\Programs\GuardianX\unins000.exe` created (**uninstall**) | `03_events_4688…csv` |
| 2026-10-08 01:01:21 | `GuardianX_Setup…exe` created again (**reinstall**) | `03_events_4688…csv` |
| 2026-10-08T01:03:11 | agent pid 8040: `state enrolled=True onboarding_completed=1` | `07_agent.log:61` |

Every start after the uninstall + reinstall reports `enrolled=True`, goes straight to the tray, and
offers Start Session. The participant is never shown consent again. `agent.log` itself is continuous
across the uninstall, which is independent evidence that `~/.guardianx` survives.

### 2.2 The deeper finding: consent is not recorded at all

`is_enrolled()` is `client_state['enrollment'] is not None` (`sqlite_store.py:383-384`). The consent
version reaches only the in-memory enrollment payload (`review.py:162`), which
`DevStubEnrollmentClient.enroll` reads `device_id` out of and discards (`enroll_client.py:44-56`).
`consent_version` and `agreed_at` — both `NOT NULL` columns of `consent_records` in §02 — exist
nowhere on the device.

So the project's one invariant that Agent Briefing §4 calls "worth an automated test on its own" —
*"No row is ever written to `sessions` or `raw_epochs` before the participant has checked consent
and pressed Start"* — is currently enforced **by proxy**. The agent cannot tell consent from
enrollment, cannot detect a consent-version change for an enrolled participant, and cannot
distinguish "consented" from "a `client_state` row exists". That is the defect; the uninstall
behaviour is one of its symptoms.

### 2.3 What the contract already says about reinstall

`build_spec.html` §05 is not silent on this: *"A person types this password twice, exactly twice:
once at enrollment, and again only if they ever need to re-link a reinstalled agent to their
existing participant record"*, and `/v1/login` *"is how a reinstalled agent resumes as the same
participant instead of silently becoming a duplicate one."* The contract's model of a reinstall is a
**deliberate re-link by the participant**, not a silent resume from leftover local state. Today's
behaviour is the opposite of the designed one.

### 2.4 There is no withdrawal path other than uninstall

`ui/settings.py` offers the autostart checkbox, a truncated device ID and the enrollment status —
nothing else. A participant who wants to stop being measured has only "uninstall", which today
preserves their enrollment and resumes collection on reinstall. Recorded as a question for the user
(§4, Q4); the UI for it belongs to R3, but the state it needs should be reserved now.

---

## 3. Proposed design

### 3.1 G-2 — one action layer, three guarantees

New module `agent/src/session_controller.py`, class `SessionController`, owning `store`, the
`CollectorSession`, `device_id`, the active-session flag and an injected reporter (defaulting to
`notify.show_error`). `TrayApp` becomes a thin adapter: each menu item calls the controller, then
`_refresh()`. Deliberately **not** under `ui/`: §15 and D5 both require the actions to be callable
by whatever visible surface D5 chooses, with identical guarantees.

Guarantees, each testable:

1. **Never silent.** Every action is wrapped so that a failure writes an `agent.log` line naming the
   action and the exception type, and shows one plain-language `notify.show_error` box saying what
   did not happen and what state the participant is now in. This is the pattern the codebase already
   uses for the same class of problem — `_stop_and_exit`'s `attempt()` (`tray.py:161-183`),
   `_shutdown_on_hook_failure` (`collector.py:258-270`) and `review.py`'s enrollment failure — so it
   is consistent with approved behaviour, not an invention.
2. **Transactional transitions.** `start()` either reaches a running collector with an `active` row,
   or leaves **neither**: on a step-2 failure the active row is ended with an explicit reason
   ("the session could not be started"), the flag is cleared and the collector is left genuinely
   quiesced. Same for `pause`/`resume`/`end`: no orphan active row, no session left active after a
   failed End, no "paused" state the participant never asked for.
3. **Surfaces cannot lie.** State is re-derived from the store plus the collector before every
   action and after every attempt (`_refresh()` in a `finally`), so the icon colour, the tooltip and
   the menu header are always computed from one source. A `Resume`/`End` on a row the store already
   marks `ended` is refused with a message instead of silently collecting into it (§1.2 case 3).

Two changes to `collector.py` are needed, and I am asking for them explicitly because it is a
**protected Phase 1 baseline file** (§20, `0b9590fd0008`):

- **(a) make `start()` atomic** — on any exception, stop whatever it already started (hooks,
  threads), then re-raise. Fixes case 2b at source; strictly safer than today.
- **(b) make `stop()` able to quiesce** — keep it idempotent, but stop the hooks even when
  `_running` is `False`, so a half-started collector can be cleaned up through the public API.

Both are narrowings of behaviour, not relaxations, and both get the Phase 0/1 deterministic
regression subset plus the full suite. If the user prefers `collector.py` untouched, the fallback is
the controller reaching into `session._keyboard` / `session._mouse` — private access from outside
the class, which does not reset `_stop_event` or the threads. I do not recommend it.

Optional, same file, same approval: an `on_state_change` callback invoked by
`_shutdown_on_hook_failure` so the icon stops showing "paused" promptly after a self-shutdown.
Guarantee 3 already makes that state *safe* without it; the callback only makes it *prompt*.

**Timestamps.** Store wall clock (Unix epoch milliseconds, `time.time() * 1000`) in
`started_at_ms` / `ended_at_ms` at all four call sites, with a dated note in the schema comment and
in the spec section that defines the local buffer. Needed for §02/§05 forward-compatibility (§1.4);
no test weakening (no test asserts a perf_counter origin).

**Left click, and any window.** Out of scope on purpose. pystray's default-item hook is the natural
place for "open Home", which is D5's decision. Recorded, not implemented.

| Requirement | Architecture | Source | Test |
|---|---|---|---|
| Urgentfixes 12–13 (no silent failure); `CLAUDE.md` "fatal paths report through ui/notify.py" | action layer, UI-agnostic (§15, D5-compatible) | `session_controller.py` (new), `ui/tray.py` | new `test_session_actions.py` |
| Directive Phase 2 step 5 (wire Start/Pause/End) | state machine §3.2 | `session_controller.py` | `test_session_actions.py`, `test_local_sessions.py` |
| Agent Briefing §4 (nothing measured until deliberately begun) | atomic `start()`; quiescible `stop()` | `collector.py` (a), (b) | `test_collector.py`, new atomicity tests |
| §02/§05 `started_at` / `ended_at` | wall-clock local rows | `ui/tray.py`, `collector.py`, `buffer/sqlite_store.py` (comment) | `test_local_sessions.py` |
| PROJECT_CONTEXT §5 (the icon is honest) | single state source, `_refresh()` in `finally` | `ui/tray.py` | `test_session_actions.py` |

### 3.2 Start Session — proposed state machine (NOT yet approved; this is the proposal)

States: `NOT_ENROLLED` · `CONSENT_REQUIRED` *(new)* · `IDLE` · `ACTIVE_COLLECTING` ·
`ACTIVE_PAUSED` · `STOPPING`.

| State | Reached when | Allowed | Start Session does | Feedback |
|---|---|---|---|---|
| `NOT_ENROLLED` | no `enrollment` key | wizard only; agent exits if the wizard closes unenrolled | n/a (no tray exists) | wizard, then one notification after Finish (F5) |
| `CONSENT_REQUIRED` | enrolled, but no valid consent fact (§3.3) | re-consent; Settings; Quit | **refused**, with the reason and the way to fix it | message box; tray state "setup not finished" |
| `IDLE` | enrolled + consent valid, no active row | **Start**, Settings, Quit | new id; wall-clock `started_at_ms`; `active` row; then collector start — transactionally (§3.1) | icon -> running, tooltip -> collecting; failure -> box + back to `IDLE` |
| `ACTIVE_COLLECTING` | started | Pause, End, Quit | hidden | icon running |
| `ACTIVE_PAUSED` | paused (same id, Decision 19) | Resume, End, Quit | hidden | icon amber |
| `STOPPING` | Quit / WM_ENDSESSION | nothing | hidden | — |

Persistence: `local_sessions` is the only session state; the flag is derived from it, never kept by
hand. Resume keeps the id (Decision 19); Start always mints a new one.
Crash/restart/power-loss: unchanged — the next agent ends the stale row with its existing reason and
`ended_at_ms` NULL, and the participant presses Start again. Second instance: unchanged box.
Autostart vs manual launch: identical, both land in `IDLE` (or `CONSENT_REQUIRED`).
Shutdown/sign-out: unchanged (F3).
Consent at Start: the `CONSENT_REQUIRED` gate is the NEW-A5 hinge — it is what turns Agent Briefing
§4 from an assumption into a check.

### 3.3 NEW-A5 — proposal (the ruling is the user's; §4 Q1–Q4)

Invariant to install in code: **participant data persistence != consent validity.**

Common to every option, and what I recommend regardless of the uninstall ruling:

1. **Persist the consent fact at Review -> Confirm**, in the same step that writes `enrollment` —
   not a moment earlier, so `test_close_before_submit_invariants` stays green:
   `client_state['consent_version']` and `client_state['consent_agreed_at']` (ISO-8601 UTC). These
   are exactly `consent_records.consent_version` and `agreed_at` from §02.
2. **Gate collection on consent, not on enrollment**: a session may start only when enrolled **and**
   a consent fact exists **and** its version equals the build's `CONSENT_VERSION`.
3. **Enrolled with no consent fact -> `CONSENT_REQUIRED`, fail closed.** This is the state every
   existing installation is in (including the user's VM), so the fix is self-healing: those installs
   re-consent once and are then correctly gated.
4. **Consent version changed in a new build -> re-consent before the next session.** The buffer and
   any unsent epochs are kept; only the session is gated.

Then the uninstall ruling:

| | Option | How | Pros | Cons |
|---|---|---|---|---|
| **1** | Uninstall = withdrawal, delete local data | `[UninstallDelete]` on `~/.guardianx` | cleanest ethically; reinstall is a true fresh start | destroys **unsent consented epochs** the study is entitled to; and `~/.guardianx` on a developer machine holds the **accepted Phase 0/1 gate artifacts** (§20 "never modify") — an uninstall run on this host would delete them. I advise against it as stated |
| **2a** | **RECOMMENDED** — uninstall keeps data, invalidates consent | bind the consent fact to the installation: Setup writes a fresh install id under `{app}`; the stored consent fact records it; uninstall removes `{app}`, so a reinstall's new id no longer matches -> `CONSENT_REQUIRED` | fails closed **without needing the uninstaller to run or succeed**; keeps consented data; matches §05's deliberate-re-link model; no SQLite work inside Inno | one new `[Code]` block in the installer and one stored field |
| **2b** | same intent, uninstaller-driven | `[UninstallRun]` -> `GuardianX.exe --revoke-consent` before file removal | explicit and readable | does nothing if the uninstaller is killed, or if the program dir is simply deleted — fails **open** |
| **3** | Keep today's behaviour, disclose it | consent copy says uninstalling does not withdraw consent | no mechanism | a participant who uninstalls to stop being measured is measured again on reinstall, with no consent interaction. Wrong default for a university study feeding a train-once dataset |

Retention recommendation: **keep** unsent epochs (they were collected under a consent that was valid
at the time, and the dataset is the point), and say so plainly in the consent copy — the copy itself
is D4/R3 work, not this package.

| Requirement | Architecture | Source | Test |
|---|---|---|---|
| Agent Briefing §4 (no collection without consent) | consent fact stored; `CONSENT_REQUIRED` gate | `ui/onboarding/review.py`, `buffer/sqlite_store.py`, `session_controller.py` | new `test_consent_gate.py` |
| Directive Phase 2 step 4 (nothing written before Review confirm) | written in the same step as `enrollment` | `review.py` | `test_onboarding_invariants.py::test_close_before_submit_invariants` (unchanged, must stay green) |
| §02 `consent_records.consent_version` / `agreed_at` | same two facts, same names | `review.py`, `sqlite_store.py` | `test_consent_gate.py` |
| NEW-A5 (reinstall must not resume silently) | install-id binding (option 2a) | `agent/installer/installer.iss`, `session_controller.py` | `test_installer_script.py` (static), `test_consent_gate.py` |
| PHASE2_SESSION_PROMPT §4 item 8 (consent version scheme) | version compared, not assumed | `ui/onboarding/consent.py` (read-only) | `test_consent_gate.py` |

### 3.4 Evidence this package will produce

Host-provable: BEFORE/FAIL -> FIX -> PASS -> mutate -> restore (SHA-256 equal to pre-mutation) for
each guarantee; the §1.2 probes promoted into real tests driving pystray's real dispatcher and real
menu descriptors; targeted suites plus the full 528 + new; the Phase 0/1 deterministic subset
because `collector.py` is touched; 0 `__pycache__`; §20 hashes and constants unchanged except the
`collector.py` / `sqlite_store.py` changes, recorded with new hashes.

VM/human-only, to be added to the `FIX_VERIFICATION_LOG` checklist, never claimed from here:
install -> consent -> collect -> **uninstall -> reinstall** must land in `CONSENT_REQUIRED` and must
not collect; a tray action failing in the frozen build must show a real box.

### 3.5 Interaction with D5 (deferred — not implemented)

The action layer is the D5 seam: whatever D5 picks, the Home window drives the same
`SessionController` with the same guarantees, so the states in §3.2 are what it renders. Left click
and `--background` stay unimplemented and belong to D5. Option B of D5 (Tk in the agent process)
would amend Ruling C and is untouched here. Nothing proposed above changes the memory budget: no new
thread, no new timer, no Tk in the agent.

---

## 4. Decisions required from the user before implementation

1. **NEW-A5 uninstall policy** — option 1, **2a (recommended)**, 2b or 3.
2. **Consent re-confirmation trigger** — recommended: missing fact, version change, or install-id
   change. Confirm, or narrow it.
3. **`collector.py` changes (a) + (b)**, and optionally the `on_state_change` callback — approval to
   touch a protected Phase 1 baseline file, with the Phase 0/1 regression subset.
4. **Withdrawal UI** — recommended: reserve the state now, build the Settings control in R3. Confirm
   the deferral.
5. **Wall-clock session timestamps** — confirm the redefinition of `started_at_ms` / `ended_at_ms`.
6. **G-1** (the held-write-lock ALTER test gap) — fold into this package, or leave recorded?

Approval phrase required to begin implementation:
**"GO AHEAD — IMPLEMENT THE APPROVED G-2 + NEW-A5 DESIGN"**

## 5. Recorded, not fixed (unrelated findings from this investigation)

- **NEW-B1** — `STATE.md`'s Reference hashes table is stale (§0). Non-gating; documentation.
- **NEW-B2** — after a Ruling A self-shutdown the tray still offers Resume on an `ended` row, and
  taking it writes epochs under that ended session (§1.2 case 3). **MATERIAL, data integrity.** In
  scope for this package under guarantee 3.
- **NEW-B3** — the tray icon colour and tooltip are refreshed only by `_refresh()`, which only runs
  on a menu action; the collector can change state on its own (Ruling A) and leave both stale
  (§1.2 case 3). Guarantee 3 covers it at action time; making it *prompt* needs the optional
  callback in §3.1.
- **NEW-B4** — `session_instructions.py` tells the participant the icon "tells you what is happening
  at a glance"; cases 2 and 3 make that untrue today. Copy is R3; the behaviour is this package.

---

## Dated correction 2026-10-09 (NEW-B5, confirmed by review I)

§1.4 above says `perf_counter` "restarts per process". **Measured, that is wrong on this platform.**
`time.get_clock_info('perf_counter')` reports `QueryPerformanceCounter()`, and two separate
processes both returned 15100.7 s while Windows reported 15101.2 s of uptime — the counter is **boot**
relative, not process relative. It is comparable across processes within one boot and resets across
a reboot, and CPython documents the reference point as *undefined*, so boot-origin is an
implementation detail rather than a guarantee.

What this changes in §1.4's conclusion: nothing about D12. `local_sessions.started_at_ms` /
`ended_at_ms` still had to become wall clock, because they are the only source for §05's
`started_at` / `ended_at`. What it corrects is the stated mechanism — the ordering defect is real
but appears **across a reboot**, not across every process start. The epoch-row consequence became
NEW-B5 and is implemented; see `FIX_VERIFICATION_LOG.md`.

The body of this document is deliberately left as written, as the record of what was known at the
time.
