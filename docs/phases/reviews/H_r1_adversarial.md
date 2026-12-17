# H R1 adversarial verification (running log)
- Suite run (nohook plugin, fake HOME): 609 passed, 4 warnings, 57s. nohook: keyboard 75 / mouse 53 inert listeners. __pycache__ after: 0.

## Findings log (appended as established)

### F-A (candidate MATERIAL, forward-compat) epoch timestamps are still process-relative perf_counter
- D12 converted only local_sessions to wall clock. `agent/src/collector.py:394-406` (`_flush_epoch_locked`) still sets `epoch_end_ms = time.perf_counter()*1000` and `_next_epoch_start_ms = time.perf_counter()*1000` (collector.py:~178); stored as `epochs.epoch_start_ms/epoch_end_ms` (sqlite_store.py SCHEMA). Build Spec §02 `raw_epochs.epoch_start TIMESTAMPTZ NOT NULL` (build_spec.html:396) and §05 uploader `select_unsent(order_by="epoch_start")` (build_spec.html:711); local index `idx_epochs_unsent ON epochs(sent, epoch_start_ms)`.
- Scenario: session A in process 1 (uptime 1.0e6 ms) then restart, session B in process 2 (uptime 5e4 ms): B's epochs sort BEFORE A's; and no anchor (session wall-clock vs perf_counter at session start) is stored, so no epoch can be placed in wall time. Exactly the defect D12 justified itself with, left in the table that is trained on.

### F-B (NON-GATING) stale tray after Ruling A shutdown; see below (to be confirmed by harness)

### F-1 (MATERIAL, narrow window, severe consequence) Resume racing the collector's Ruling A background shutdown => collection running under an 'ended' row, and Pause/End become silent no-ops
- Code: `collector.py::_shutdown_on_hook_failure` does `self.stop()` (collector.py ~l.340) THEN `store.end_local_session(...)` with no lock shared with the controller. Between the two the row is still 'active' and `is_running()` is False, so `session_controller.py::_resume` (l.~318) passes both guards (`_session_active` True from refresh, not running) and calls `session.start()`.
- Reproduction (harness h3.py, stub listeners, real SQLite store, real CollectorSession+SessionController; `end_local_session` wrapped to click Resume first):
  after race: running True, rows [(…,'ended','keyboard hook failed to restart')], state active_collecting;
  `pause()` -> ActionResult(ok=True, message='There is no session to pause.') still running True, live hooks ['K','M'];
  `end()`  -> ok=True 'There is no session to end.' still running True;
  a queued key pair flushed -> epochs written under that 'ended' session id.
- Why it is worse than NEW-B2 (which this package claims closed): `_pause`/`_end` gate on `_session_active` (re-derived from the row), not on `is_running()`. Once the row is ended and the collector runs, the only way to stop is Quit. Pause is the consent-withdrawal control (PROJECT_CONTEXT §5). The no-op returns ok=True and shows NOTHING to the participant (only `_resume` shows an info box).
- Suggested change: (1) `_pause`/`_end` must stop the collector whenever `session.is_running()` is True regardless of the row; (2) `_resume`/`_start` must refuse while `_shutdown_thread` is alive (`session.wait_for_shutdown(0)`/ expose `is_shutting_down()`), or Ruling A should end the row BEFORE the collector can be restarted, under the same lock the controller takes.

### F-2 (NON-GATING) controller has no mutual exclusion: two concurrent Start calls make two 'active' rows (one orphan)
- Harness: two threads call `start()` with a slowed `start_local_session`: rows [(a56918,'active'),(0d1ab7,'active')], one collector. Today every caller is the single pystray thread, so unreachable from the tray, but the docstring promises D5's Home window "comes through here too". An RLock around `_perform` would close it.

### F-3 (NON-GATING) messages that claim a state the code did not reach
- Hook refuses to stop (keyboard.stop raises): `pause()` returns text "Measurement has been stopped to be safe" while the harness shows live hooks ['K'] and the KeyboardHook retains `_listener` (hooks/keyboard.py:stop sets `_listener=None` only after `.stop()` returned). Item 2 DEFECT in this sub-case only; requires the OS/pynput to refuse a stop, which pynput does not normally do. The quiesce failure is only logged; the participant text is unchanged.
- `end()` where `stop()` succeeds but `store.end_local_session` raises (locked DB): row stays 'active', message says "the session has been marked finished"; state active_paused. Recoverable (End again) but false.
- Start whose rollback `end_local_session` ALSO raises: orphan 'active' row 'PHASE2-LOCAL-DEV…'; next action's refresh adopts it as "paused" and offers Resume under a session the participant was told never started. Double fault only; next agent launch closes it as stale.

### F-4 (NON-GATING; item 5) tooltip/menu contradiction after Ruling A shutdown
- Harness h4.py (TrayApp over real controller, fake icon): after Start the tooltip is "collecting (0 epochs)"; after `_handle_hook_failure` completes: tooltip STILL "GuardianX — collecting (0 epochs)", menu header "paused (1 epochs)", session row 'ended', `is_session_active()` True (stale cache), so Resume and End Session are offered for a finished session. Cause: the background shutdown thread (collector.py `_shutdown_on_hook_failure`) never calls the controller/`on_state_change`; the cache `_session_active` is refreshed only at the start of an action. G-2 guarantee 3 is true "before every action", not at render time; the tray promise "icon shows whether it is currently running" (PROJECT_CONTEXT §5) is false for the tooltip until the next click. Suggested: give CollectorSession an `on_stopped` callback (or poll) that triggers `controller.refresh_from_store()` + repaint.

### F-5 (NON-GATING; same class as G-2 on a different surface) Tk callback failures are silent; nothing installs `report_callback_exception`
- `grep -rn report_callback_exception agent/src` -> no hits. `ui/onboarding/reconsent.py::_handle_agreed` calls `consent_gate.record()` unguarded (and `review.py` ~l.209 `consent_gate.record(...)` sits outside the try that guards enrollment). Harness h6.py: `store.set_client_state` raising -> `_handle_agreed` propagates, `agreed` stays False, the exception goes to Tk's default handler (stderr is None under pythonw) and is not logged. Scenario: locked/full/read-only buffer, participant ticks agree and presses Continue: nothing happens, no message, no log; closing the window = "declined", GuardianX exits 0 having shown nothing. Fails closed (no collection), so not a consent bypass, but it is a silent failure on the new NEW-A5 path. Suggested: wrap `_handle_agreed` like review.py's enrollment failure (log + `notify.show_error`) and set `root.report_callback_exception` to log.

### F-6 (OBSERVATION) other
- `SessionController.state()` tests consent BEFORE `is_running()`: if the collector is running while consent is not VALID (profiler path `session.start()` direct, or facts changed mid-run) the tray shows "setup not finished"/grey icon and hides Pause while hooks are live (harness h7). Not reachable in production (main only builds the tray after a VALID gate, Setup is blocked by AppMutex while running).
- `quiesce()`'s unconditional teardown joins worker threads (<=5 s each) while holding `_hook_lock`; the epoch thread takes that lock in `_re_register_keyboard`, so a quiesce landing on an epoch boundary stalls the tray thread up to 5 s (timeout, not deadlock; RLock re-entry from stop()->quiesce is fine). Not on the WM_ENDSESSION path (`_stop_and_exit` deliberately does not call quiesce).
- Ruling A thread `_shutdown_on_hook_failure` is unguarded: if `stop()` or `end_local_session` raises there, the thread dies unlogged under pythonw and the row stays 'active' (next launch closes it).
- pynput hook-install failures surface in the listener thread, not from `start()`; no code checks `KeyboardHook.is_alive()` after start, so "collecting" with a dead hook is still possible (pre-existing, out of R1 scope).
- Setup's marker is `yyyymmddhhnnss-is-XXXX.tmp`: non-identifying (no machine/user data), unique per run. Never logged (`_lifecycle` logs only `install_id_known=bool`).

## Mutation results (production files hashed before/after; all restored byte-identical; every mutant PARSED)
M1 start() w/o abandon -> test_a_mouse_hook_failure_leaves_no_keyboard_hook_installed, test_a_worker_thread_failure_stops_the_hooks_and_the_other_thread
M2 rollback w/o end row -> test_a_start_that_fails_after_the_row_exists_leaves_no_orphan_session (+1)
M3 ignore changed install -> test_a_changed_installation_requires_consent_again, test_a_reinstall_cannot_start_a_session_under_the_old_consent (+5)
M4 end() w/o end row on stop failure -> test_an_end_that_fails_to_stop_the_collector_still_ends_the_session
M5 resume w/o B2 check -> test_resume_refuses_a_session_the_buffer_has_already_ended (+1)
M6 clock perf_counter -> test_a_started_session_records_a_wall_clock_timestamp, test_an_ended_session_records_a_wall_clock_timestamp
M7 initial consent VALID -> test_a_controller_with_no_buffer_refuses_to_collect
M8 review w/o record -> test_confirm_enrollment_writes_dev_stub_flag_and_autostart
M9 repaint not in finally -> test_a_successful_start_repaints_the_icon_and_the_tooltip
M10 main w/o unverifiable gate -> test_an_installation_that_cannot_identify_itself_refuses_to_start
M11 oversized marker accepted -> test_a_frozen_install_with_an_unusable_marker_cannot_identify_itself[too-long]
M12 quiesce w/o abandon -> test_quiesce_releases_the_hooks_even_when_the_clean_stop_fails (+1)
12/12 caught. Note: NO test covers F-1 (Resume racing the Ruling A shutdown) -- that is why it survives.

## Re-check after correction round 2
Re-derived: suite 617 passed, __pycache__ 0 (fake HOME, nohook plugin). Harnesses h2/h3 re-run against the corrected code. No mutation re-run (not requested).
- F-1: PARTLY RESOLVED. Control defect fixed: h3 (my original interleaving) now gives pause -> stops (running False, live hooks []), end -> stops. The post-start row re-read only covers a row that ends BEFORE the re-read. If `end_local_session` runs after it (my h3 interleaving still reaches this: resume() called inside end_local_session, before the UPDATE), Resume returns success, the row becomes 'ended', the collector runs and epochs are written under the ended session until the participant presses Pause (h3: "epochs per session: [(…, 3)]" under an 'ended' row). Narrower and now stoppable, but the data-integrity half remains; the action layer cannot close it. Fix belongs in collector.py: Ruling A should end the row before the collector can be restarted, or expose a "shutting down" flag that Resume/Start refuse.
- F-2: RESOLVED. Two-thread start -> one 'active' row. Lock order is action_lock -> hook_lock only; epoch thread is flush_lock -> hook_lock; the Ruling A thread and `_stop_and_exit`/`state()` never take action_lock, so no cycle and WM_ENDSESSION never waits on it. OBSERVATION: if a future second surface holds action_lock across a modal box, the tray thread blocks on its next click.
- F-3: RESOLVED for messages (pause text now "has tried to stop... use Quit"; end text no longer claims "marked finished"). Orphan row on double fault: I agree with leaving it (next agent closes it with an explicit reason) -> OBSERVATION, accepted.
- F-4: RESOLVED to non-dangerous. With pause/end/resume now working on `is_running()`, the stale tooltip over-reports collection (safe direction), and the participant already got the Ruling A error box. Remains NON-GATING cosmetic.
- F-5: RESOLVED. reconsent `_handle_agreed` and review `record` are guarded, logged, shown; a partial write leaves a stale install id, which fails closed (INSTALL_CHANGED/MISSING). No new defect found.
- F-6: state()-order part RESOLVED (running reads as collecting). The other parts remain OBSERVATION as recorded (agreed, pre-existing).
- F-A: STILL OPEN, escalation is correct. I agree perf_counter is the right clock for intervals and that D12 does not cover epochs. I disagree with "derive at upload": the buffer stores NO anchor anywhere (local_sessions holds wall time only; no perf_counter-at-start), so nothing can be derived later for data already collected. The one anchor (wall + perf_counter at session/process start) has to be captured on the collection path before real participant data exists, or those epochs can never be placed in time.
- New defects introduced by the corrections: none found.

## Re-check after correction round 3 (F-1 residual + Ruling A thread guard)
- F-1 residual: RESOLVED. h8-A (original interleaving, Resume clicked inside `end_local_session` before the UPDATE) now -> Resume refused ("already finishing"), final running False, row 'ended'. h8-C: 25 iterations of a natural Ruling A (re-register + retry both failing) with another thread hammering Resume/Start every 1 ms: 0 running-on-ended, 0 stuck flags, no deadlock, shutdown completed in ~0.3 s.
  - Atomicity: the check is in `start()` under `_hook_lock`, after `if self._running: return`. NOTE the comment claims `_handle_hook_failure`'s only caller holds `_hook_lock`; it does not (`collector.py` ~l.344-348 sits outside the `with`). It is still safe: the flag is raised before the shutdown thread starts, and start() can only pass the `_running` check after the collector stops, which only the shutdown (or a user Pause) does. Worst case is a user Pause racing the failure plus an immediate Resume in a microsecond gap, which the shutdown's quiesce then kills with the row ended: consistent. Comment is inaccurate (OBSERVATION).
- Ruling A thread guard: RESOLVED. Each step is guarded, the flag is lowered in `finally`, and `quiesce()` is called in the shutdown thread without deadlock: it joins workers (<=5 s each) under `_hook_lock`; the only thread that can want that lock meanwhile is the epoch thread, which has already returned from `_handle_hook_failure`.
- NEW DEFECT (NON-GATING, narrow) N-1: the flag can be left raised forever. `_handle_hook_failure` sets `_shutting_down = True` BEFORE `Thread.start()`; if `start()` raises (thread exhaustion) the `finally` that lowers it never runs. Reproduced (h8-B): flag True, collector still running with the failed keyboard hook; after Pause, Resume -> "already finishing", Start -> "still finishing the previous session"; session cannot be started again until the process restarts, and no error box tells the participant why. Fix: wrap the thread start, lower the flag (and quiesce) on failure and let the existing `_run_guarded` report it.
- NEW OBSERVATION N-2: `_start`'s `SessionEndingError` branch is not pinned. Mutant N10 (handler replaced so the exception falls to the generic `except BaseException`) SURVIVED 228/228: tests assert the refusal and rollback but not the participant explanation for Start.
- `_start`/`_resume` otherwise: `set_session_id(new)` precedes the refused `start()`, but Start is only reachable once the row is ended (the UPDATE already used the old id), so the shutdown cannot end the wrong row. No new defect.
- Mutation battery re-run by me (own harness, parse-checked, every file hash-restored): 24 mutants. Caught with a named test: M1-M3, M4b, M5-M12 (M8 via M8b), N1-N9. SURVIVED: N10 only. (My M4/M8 patterns no longer matched the edited text and were re-written as M4b/M8b.) I cannot confirm "54/54": I ran 24 targeted ones, 23 caught.
- Suite and __pycache__: unchanged by me; 0 `__pycache__` after the battery.
