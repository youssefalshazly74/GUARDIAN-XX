"""Collection session orchestration — hooks, sampling, epoch timer, buffer.

Owns the lifecycle Build Spec §07 and PROJECT_CONTEXT §5 describe: from the
moment Start Session is pressed, the hooks run, foreground samples are taken
every SAMPLE_INTERVAL_S, and once per EPOCH_LENGTH_SECONDS the accumulated
events become one row written straight to the local buffer.

Three threads, each with one job:
  * the two OS hook threads (owned by pynput) — timestamp and enqueue only;
  * the sampler thread — point-in-time reads of foreground app and RAM;
  * the epoch thread — drains, aggregates, writes.

Nothing in the hook path ever waits on the epoch thread. That is the whole
reason the queue exists between them, and why it drops rather than blocks when
full (see hooks/event_queue.py).

PAUSE SEMANTICS, per PROJECT_CONTEXT §5: "one click pauses everything
immediately, and nothing more is collected until they choose to resume."
Pause therefore stops the OS hooks outright — not merely discards their output
— so that while paused the agent is genuinely not observing. The partial epoch
in flight is flushed first, so pausing never silently destroys the minute
already collected.
"""

import sys
import threading
import time

from .buffer.sqlite_store import SqliteEpochStore
from .features.bounds import validate_epoch_row
from .features.epoch import build_epoch
from .hooks.event_queue import EventQueue
from .hooks.keyboard import KeyboardHook
from .hooks.mouse import MouseHook
from .hooks.ram_sample import get_own_pids, sample_foreground
from .ui import notify
from .ui.notify import log as notify_log


# Runs one collection session end to end.
#
# Construct it with the config values rather than reading config inside, so a
# test can drive it with a 2-second epoch instead of waiting a minute.
# Raised by CollectorSession.start() when this session is being shut down after a
# hook failure (Ruling A). Its own type, so the action layer can tell "the session
# you are trying to restart is finishing" apart from "starting failed" and say the
# right thing (finding F-1, 2026-10-09).
class SessionEndingError(RuntimeError):
    pass


class CollectorSession:
    def __init__(
        self,
        store,
        session_id,
        epoch_length_s,
        sample_interval_s,
        double_click_ms,
        screen_w,
        screen_h,
        max_queue_events=None,
        consent_check=None,
        protected_context_factory=None,
    ):
        self._store = store
        # N7 (2026-10-21, Policy P04 "SHALL stop a session immediately if consent becomes invalid"): a callable
        # returning True while the stored agreement is still valid for this installation. Checked on every
        # sampler tick (SAMPLE_INTERVAL_S) and before every epoch write; a False, or a raise, stops measuring at
        # once and nothing more is written. None (tests that build a session directly) means no check.
        self._consent_check = consent_check
        self._consent_revoked = False
        # N6 second half (2026-10-21, O-1; Policy P15 "Collection SHALL pause automatically in password fields, password
        # managers, banking applications ..."): a factory taking the queue's set_paused and returning a monitor with
        # start/stop/is_paused/paused_ms_between/prune (platform/protected_context.ProtectedContextMonitor). None -- the
        # default, used by tests that build a session directly -- means no monitor: no pause, and protected_pause_ms is
        # stored as NULL ("not measured"), never as a false 0. main.py passes the real one.
        self._session_id = session_id
        self._epoch_length_s = epoch_length_s
        self._sample_interval_s = sample_interval_s
        self._double_click_ms = double_click_ms
        self._screen_w = screen_w
        self._screen_h = screen_h

        queue_kwargs = {} if max_queue_events is None else {"max_events": max_queue_events}
        self._queue = EventQueue(**queue_kwargs)
        self._monitor = protected_context_factory(self._queue.set_paused) if protected_context_factory else None
        # N9 (P09): the settings hash, recomputed only when an input (the Windows wheel setting) changes.
        self._settings_cache = (None, None, None)       # (wheel_scroll_lines, hash, json)
        self._keyboard = KeyboardHook(self._queue)
        self._mouse = MouseHook(self._queue)

        self._samples = []
        self._samples_lock = threading.Lock()
        self._hook_lock = threading.RLock()
        # Serialises epoch flushes. Ruling A's shutdown runs stop() on its own
        # thread, and stop() flushes the final partial epoch -- so a flush can
        # begin while the flush that triggered the failure is still running.
        # Two concurrent flushes interleave _next_epoch_start_ms,
        # _expected_first_seq and the carried key-downs, which is how epoch
        # windows would come to overlap or a boundary go unaccounted.
        self._flush_lock = threading.RLock()
        self._re_registration_count = 0
        self._re_registration_gaps_ms = []
        self._stop_event = threading.Event()
        self._sampler_thread = None
        self._epoch_thread = None
        self._expected_first_seq = 0
        # Key-downs still held when the last epoch ended, handed to the next
        # one so a press spanning the boundary is counted once with its true
        # dwell instead of flagging both epochs. Same cross-epoch pattern as
        # _expected_first_seq above; see features/keystrokes.py.
        self._carried_key_downs = {}
        # Chained epoch boundaries. Recomputing epoch_start as (now - length)
        # on every flush leaves a gap between each epoch's end and the next
        # one's start — measured at 14-41ms per boundary — so a slice of every
        # minute belongs to no epoch at all. Chaining makes the windows abut
        # exactly, which is what "one row per epoch" is supposed to mean.
        self._next_epoch_start_ms = None
        self._next_epoch_start_wall_ms = None
        self._epochs_written = 0
        self._epochs_rejected = 0
        self._thread_errors = []
        self._running = False
        self._failure_integrity_reason = None
        self._shutdown_thread = None
        self._shutting_down = False

    # True once this session was stopped because the agreement stopped being valid (N7). Takes nothing.
    @property
    def consent_revoked(self):
        return self._consent_revoked

    # Asks the consent check. Takes nothing; returns a bool. Fails closed: a check that raises counts as invalid.
    def _consent_still_valid(self):
        if self._consent_revoked:
            return False
        if self._consent_check is None:
            return True
        try:
            return bool(self._consent_check())
        except Exception as exc:  # noqa: BLE001 - an unanswerable check is a refusal (fail closed), and is logged
            notify_log(f"consent check failed: {type(exc).__name__}")
            return False

    # Stops measuring because the agreement is no longer valid (N7). Takes nothing; returns nothing. Idempotent.
    # The hooks are stopped here and now, the events already queued are discarded, and the rest of the shutdown
    # (joining the worker threads) runs on its own thread, because this can be called from the sampler or the
    # epoch thread and stop() joins both. Nothing is written to the buffer from this point: the final flush
    # refuses (see _flush_epoch_locked), and the session row is left for the next start to close -- writing it
    # would itself be touching participant data without a valid agreement.
    def _handle_consent_invalid(self):
        with self._hook_lock:
            if self._consent_revoked:
                return
            self._consent_revoked = True
            self._shutting_down = True
            for label, hook in (("keyboard", self._keyboard), ("mouse", self._mouse)):
                try:
                    hook.stop()
                except Exception as exc:  # noqa: BLE001 - logged; the other hook must still stop
                    notify_log(f"stopping the {label} hook after consent became invalid failed: {type(exc).__name__}")
        self._queue.drain()
        with self._samples_lock:
            self._samples = []
        notify_log("consent is no longer valid: measuring stopped; nothing more is saved for this session")
        try:
            threading.Thread(target=self._shutdown_on_consent_invalid, daemon=True,
                             name="consent-invalid-shutdown").start()
        except BaseException as exc:  # noqa: BLE001 - finish inline when no thread can be made
            notify_log(f"consent-invalid shutdown could not start a thread: {type(exc).__name__}")
            with self._hook_lock:
                self._running = False
                self._stop_event.set()
                self._shutting_down = False

    def _shutdown_on_consent_invalid(self):
        try:
            self._run_guarded(self.quiesce, "consent-invalid shutdown")
        finally:
            with self._hook_lock:
                self._shutting_down = False
        notify.show_error(
            "GuardianX stopped measuring because the agreement saved on this computer is no longer valid for this "
            "installation. Nothing more was saved from this session.\n\n"
            "Open GuardianX to read the agreement again before measuring continues.",
            title="GuardianX — measuring stopped",
        )

    # Reports whether collection is currently active. Takes nothing; returns a
    # bool. This is what the tray icon reflects.
    def is_running(self):
        return self._running

    # Reports whether this session is being shut down after a hook failure.
    # Takes nothing; returns a bool. True from the moment the failure is seen
    # until the session row has been marked ended.
    def is_shutting_down(self):
        return self._shutting_down

    # Waits for asynchronous shutdown (e.g. following hook failure) to complete.
    def wait_for_shutdown(self, timeout=5):
        if self._shutdown_thread is not None and self._shutdown_thread.is_alive():
            self._shutdown_thread.join(timeout=timeout)

    # Returns how many epoch rows this session has written. Takes nothing;
    # returns an int.
    def epochs_written(self):
        return self._epochs_written

    # Returns how many epochs failed bounds validation and were quarantined.
    # Takes nothing; returns an int.
    def epochs_rejected(self):
        return self._epochs_rejected

    # Returns the current session ID string.
    def session_id(self):
        return self._session_id

    # Updates the session ID for a newly started session.
    def set_session_id(self, session_id):
        self._session_id = str(session_id)

    # Returns how many times the keyboard hook was re-registered (Build Spec §07).
    def re_registration_count(self):
        return self._re_registration_count

    # Returns measured gap durations (ms) for all re-registrations.
    def re_registration_gaps_ms(self):
        return list(self._re_registration_gaps_ms)

    # Returns errors raised inside the worker threads. Takes nothing; returns
    # a list of strings.
    #
    # Exposed rather than only logged, so a test — and the Phase 1 profiler —
    # can assert the threads ran cleanly instead of inferring it from the
    # absence of a traceback on a console nobody was watching.
    def thread_errors(self):
        return list(self._thread_errors)

    # Starts the hooks and the two worker threads. Takes nothing; returns
    # nothing. Idempotent: starting an already-running session does nothing.
    def start(self):
        with self._hook_lock:
            if self._running:
                return
            if self._shutting_down:
                # This session is being finished after a hook failure. Starting
                # here would restart collection into a session whose row is
                # about to read 'ended', writing epochs under a finished
                # session on rows nothing flags (finding F-1).
                raise SessionEndingError(
                    'this session is being ended after a hook failure'
                )
            self._stop_event.clear()
            discarded, _counts = self._queue.drain()  # anything captured before Start
            # Those discarded events already consumed their sequence numbers, so
            # the next real event does not start where the last epoch left off.
            # Without this resync the resumed epoch reported "N event(s)
            # unaccounted for at the boundary" on a perfectly healthy row -- a
            # pynput callback already in flight when Pause stopped the hooks is
            # enough to trigger it (found by the §0.6 verification pass,
            # 2026-09-06).
            #
            # This does not weaken gap detection. These events were discarded
            # DELIBERATELY, by the line above, because they predate Start; that is
            # not loss, and reporting it as loss dilutes the flag that exists to
            # mark real loss. A drop between the hook and the drain still leaves a
            # hole and still flags.
            if discarded:
                self._expected_first_seq = discarded[-1].seq + 1
            # Carried key-downs do not survive a pause. The tray's Stop/Start is
            # the participant-facing Pause and calls stop()/start() on this same
            # object, while perf_counter() keeps running across the gap -- so a key
            # held at Stop and released after Start used to close against a
            # key-down from before the pause and write a dwell spanning it (Build
            # Spec §07, dated note 2026-09-06). Measured at 900180.0ms on an
            # unflagged row. The key-up is then correctly an orphan, which flags.
            self._carried_key_downs = {}
            # The initial epoch boundary, sampled in BOTH clocks with nothing
            # between the two reads (NEW-B5, 2026-10-09). Taking the wall value
            # here rather than deriving it later from `end - duration` is the
            # whole point: a derived start would silently absorb a clock change
            # that happened during the first epoch and present the result as an
            # observed instant. Reset on every start(), so the gap across a
            # Pause does not become one enormous epoch -- the wall-clock twin of
            # the carried-key-down reset immediately above.
            self._next_epoch_start_ms = time.perf_counter() * 1000.0
            self._next_epoch_start_wall_ms = time.time() * 1000.0
            # Either this session is fully started, or nothing of it is running
            # (Finding 3, 2026-10-08, decision D10).
            #
            # The keyboard hook is installed before the mouse hook, and _running is
            # set only after both hooks and both worker threads are up. So a failure
            # in the middle used to leave a LIVE keyboard hook behind while
            # is_running() reported False: an OS input hook capturing with every
            # surface saying "not collecting", no epoch thread to drain the bounded
            # queue, and stop() unable to clear it because stop() returns early while
            # _running is False. Measured; see R1_G2_A5_INVESTIGATION.md §1.2 case 2b.
            # Agent Briefing §4 is explicit that nothing is measured until someone
            # deliberately begins, so a half-started session must leave no hook.
            #
            # The exception is re-raised, never swallowed: the caller has a local
            # session row to roll back and a participant to tell (G-2).
            try:
                # The protected-context monitor starts before the hooks, so a session that begins with focus already
                # in a password field never enqueues a key from it (P15).
                if self._monitor is not None:
                    self._monitor.start()
                self._keyboard.start()
                self._mouse.start()
                self._sampler_thread = threading.Thread(target=self._sample_loop, daemon=True)
                self._epoch_thread = threading.Thread(target=self._epoch_loop, daemon=True)
                self._sampler_thread.start()
                self._epoch_thread.start()
            except BaseException:
                self._abandon_partial_start()
                raise
            self._running = True

    # Tears down whatever a failed start() managed to bring up.
    # Takes nothing; returns nothing. Must be called with _hook_lock held.
    #
    # No flush: a session that never started has no epoch to write, and calling the
    # flush path here would attribute a partial row to a session the participant was
    # told did not begin. Every step runs even if an earlier one raised, because the
    # whole purpose is that no hook and no thread survives; a failure to stop one hook
    # must not leave the other installed.
    def _abandon_partial_start(self):
        self._stop_event.set()
        for label, hook in (("keyboard", self._keyboard), ("mouse", self._mouse)):
            try:
                hook.stop()
            except Exception as exc:  # noqa: BLE001 - logged; the other hook must still stop
                notify_log(
                    f"while abandoning a failed start, stopping the {label} hook failed: "
                    f"{type(exc).__name__}: {exc}"
                )
        self._stop_monitor("abandoning a failed start")
        # The worker loops exit on _stop_event alone, never on _running, so setting it
        # above is enough to end a thread that did manage to start.
        #
        # `ident is not None` means "this thread was actually started": join() raises
        # RuntimeError on a Thread that never was, and the failure being cleaned up
        # here is often exactly a thread that could not start. is_alive() cannot be
        # used for the test — it is False both before a thread starts and after it
        # finishes, and a finished thread still needs joining.
        for thread in (self._sampler_thread, self._epoch_thread):
            if (
                thread is not None
                and thread.ident is not None
                and thread is not threading.current_thread()
            ):
                thread.join(timeout=5)
        self._sampler_thread = None
        self._epoch_thread = None
        self._running = False

    # Guarantees that no OS hook and no worker thread of this session is left running.
    # Takes nothing; returns nothing. Idempotent and safe on a session that never
    # started, that is running, or that failed half-way through starting.
    #
    # stop() cannot serve this purpose and is deliberately left exactly as Phase 1
    # shipped it: it returns early while _running is False, which is correct for the
    # Pause/End path (nothing to flush, nothing to stop) but means it cannot clean up
    # after a start() that raised before setting _running. This is the public teardown
    # the tray's action layer needs in order to promise that a failed Start leaves
    # nothing measuring (decision D10).
    def quiesce(self):
        if self._running:
            try:
                self.stop()
            except BaseException:
                # The graceful path is exactly what failed, so it cannot be trusted to
                # have released the hooks. Tear them down unconditionally first — a
                # hook left installed is the one outcome that must never happen — then
                # let the caller hear why the clean stop did not work.
                with self._hook_lock:
                    self._abandon_partial_start()
                raise
            return
        with self._hook_lock:
            self._abandon_partial_start()

    # Stops the hooks and flushes the partial epoch in flight.
    # Takes nothing; returns nothing. Idempotent.
    #
    # Flushing before returning is what keeps PROJECT_CONTEXT §5's promise that
    # ending a session does not discard the minute already collected.
    def stop(self):
        with self._hook_lock:
            if not self._running:
                return
            self._running = False
            self._stop_event.set()
            self._keyboard.stop()
            self._mouse.stop()
            self._stop_monitor("stopping the session")
        for thread in (self._sampler_thread, self._epoch_thread):
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=5)
        self._run_guarded(self._flush_epoch, "final flush", True)
        # Cleared on stop() as well as start(), so a session object reused
        # after End Session cannot inherit a held key from the session before
        # it. Cleared AFTER the final flush, so that flush still reports the
        # press it was carrying.
        self._carried_key_downs = {}

    # Re-registers the OS keyboard hook sequentially at epoch boundary (Build Spec §07, Ruling A).
    # Guarded by _hook_lock and aborts if session stopped/pausing.
    def _re_register_keyboard(self):
        try:
            with self._hook_lock:
                if self._stop_event.is_set() or not self._running:
                    return
                gap_ms = self._keyboard.re_register()
                if self._stop_event.is_set() or not self._running:
                    self._keyboard.stop()
                    return
                self._re_registration_count += 1
                self._re_registration_gaps_ms.append(gap_ms)
                notify_log(
                    f"Keyboard hook re-registered (gap: {gap_ms:.2f} ms, count: {self._re_registration_count})"
                )
        except Exception as exc:  # noqa: BLE001 - Ruling A failure handling
            retry_ok = False
            with self._hook_lock:
                if self._stop_event.is_set() or not self._running:
                    return
                try:
                    self._keyboard.start()
                    retry_ok = True
                    notify_log("Keyboard hook re-registration retry succeeded")
                except Exception as retry_exc:
                    exc = retry_exc

            if not retry_ok:
                err_msg = f"keyboard re-registration error: {type(exc).__name__}: {exc}"
                self._thread_errors.append(err_msg)
                notify_log(err_msg)
                self._handle_hook_failure("keyboard hook failed to restart")

    # Handles fatal hook restart failure by initiating asynchronous shutdown (Ruling A).
    def _handle_hook_failure(self, reason):
        self._failure_integrity_reason = reason
        # Raised from here to the moment the session row has been marked ended, so a
        # Start or Resume arriving during the shutdown is refused instead of restarting
        # collection into a session that is being finished (finding F-1, 2026-10-09).
        #
        # Taken under _hook_lock here rather than relying on the caller: review H found
        # that the caller does NOT hold it (the `if not retry_ok:` branch above sits
        # after its `with` block closes), which an earlier comment claimed. Checking the
        # flag inside start() under this same lock is what makes the refusal atomic —
        # no check the action layer could make outside the lock can close the window,
        # because the row is still 'active' until the UPDATE commits.
        with self._hook_lock:
            self._shutting_down = True
        # Ruling A: The failure happens on the epoch thread and stop() joins that thread.
        # Never call stop() from inside it; hand the shutdown to another thread.
        self._shutdown_thread = threading.Thread(
            target=self._shutdown_on_hook_failure,
            args=(reason,),
            daemon=True,
            name="hook-failure-shutdown",
        )
        try:
            self._shutdown_thread.start()
        except BaseException as exc:  # noqa: BLE001 - handled inline below, never swallowed
            # The thread that would have lowered the flag will never run, so this
            # session could never be started again without restarting GuardianX — and
            # nothing would have told the participant why (review H, defect N-1).
            # Only reachable when the process cannot create a thread at all, which is
            # also why the shutdown has to finish here instead.
            self._shutdown_thread = None
            self._thread_errors.append(
                f"hook-failure shutdown could not start: {type(exc).__name__}: {exc}"
            )
            notify_log(
                f"hook-failure shutdown could not start: {type(exc).__name__}: {exc}"
            )
            self._shut_down_inline(reason)

    # Ends the session from the thread that detected the failure, when no thread could
    # be created to do it properly. Takes the reason; returns nothing.
    #
    # Runs on the epoch thread, so it must not join: Ruling A exists precisely because
    # stop() joins that thread. The hooks are stopped directly (safe from any thread,
    # and documented as safe when never started), _stop_event ends both worker loops on
    # their own, and the flag is lowered so GuardianX can be used again.
    def _shut_down_inline(self, reason):
        try:
            with self._hook_lock:
                self._running = False
                self._stop_event.set()
                for label, hook in (("keyboard", self._keyboard), ("mouse", self._mouse)):
                    try:
                        hook.stop()
                    except Exception as exc:  # noqa: BLE001 - logged; the other must stop
                        notify_log(
                            f"while ending the session inline, stopping the {label} "
                            f"hook failed: {type(exc).__name__}: {exc}"
                        )
            if self._store is not None and hasattr(self._store, "end_local_session"):
                self._run_guarded(
                    lambda: self._store.end_local_session(
                        self._session_id, time.time() * 1000.0, reason=reason
                    ),
                    "inline hook-failure session end",
                )
        finally:
            with self._hook_lock:
                self._shutting_down = False
        notify.show_error(
            "GuardianX stopped receiving keyboard input, so it ended your session to keep the "
            "recorded data accurate. Nothing is being measured now.\n\n"
            "Open GuardianX and start a new session to continue.",
            title="GuardianX — your session ended",
        )

    def _shutdown_on_hook_failure(self, reason):
        # Each step is isolated and recorded, and the box below is shown either way
        # (finding F-6, 2026-10-09). This thread was unguarded: a raise from stop() or
        # from the row update killed it silently, which also skipped the message box --
        # so the one failure the participant most needs to hear about, GuardianX losing
        # its connection to the keyboard, would have produced no visible sign at all.
        try:
            # quiesce() rather than stop(): if the clean stop raises, this still
            # tears the hooks down before re-raising, so a hook failure cannot
            # leave an input hook installed (the Finding 3 class). _run_guarded
            # then records the failure and the steps below still run.
            self._run_guarded(self.quiesce, "hook-failure shutdown")
            if self._store is not None and hasattr(self._store, "end_local_session"):
                self._run_guarded(
                    lambda: self._store.end_local_session(
                        self._session_id,
                        # Wall clock, not perf_counter (decision D12): this value is
                        # what Build Spec §05's POST /v1/sessions/{id}/end will send as
                        # ended_at, and Stage 1 buffers offline, so this row is its
                        # only source.
                        time.time() * 1000.0,
                        reason=reason,
                    ),
                    "hook-failure session end",
                )
        finally:
            # Cleared only once the row has been ended, so the refusal in start()
            # covers the whole shutdown and not just the part before stop() returns.
            # In a finally because a failure here must not leave the session
            # permanently unable to start again (finding F-6: this thread was
            # unguarded, and a raise took it down with nothing recorded).
            with self._hook_lock:
                self._shutting_down = False
        notify.show_error(
            "GuardianX stopped receiving keyboard input, so it ended your session to keep the "
            "recorded data accurate. Nothing is being measured now.\n\n"
            "Open GuardianX and start a new session to continue.",
            title="GuardianX — your session ended",
        )

    # Stops the protected-context monitor, if any, logging rather than raising. Takes a short reason; returns nothing.
    def _stop_monitor(self, when):
        if self._monitor is None:
            return
        try:
            self._monitor.stop()
        except Exception as exc:  # noqa: BLE001 - logged; teardown must continue
            notify_log(f"while {when}, stopping the protected-context monitor failed: {type(exc).__name__}")

    # The N9 settings hash for this epoch (P09). Takes the Windows wheel setting read for the epoch; returns
    # (hash, json), recorded in the buffer's measurement_settings table the first time each hash is seen.
    def _settings_for_epoch(self, wheel_scroll_lines):
        cached_wheel, cached_hash, cached_json = self._settings_cache
        if cached_hash is not None and cached_wheel == wheel_scroll_lines:
            return cached_hash, cached_json
        from . import measurement_settings

        settings = measurement_settings.build_settings(
            epoch_length_s=self._epoch_length_s, sample_interval_s=self._sample_interval_s,
            double_click_ms=self._double_click_ms, max_key_hold_ms=self._epoch_length_s * 1000.0,
            screen_w=self._screen_w, screen_h=self._screen_h, wheel_scroll_lines=wheel_scroll_lines,
        )
        settings_hash, settings_json = measurement_settings.settings_hash(settings)
        recorder = getattr(self._store, "record_measurement_settings", None)
        if recorder is not None:
            recorder(settings_hash, settings_json)
        self._settings_cache = (wheel_scroll_lines, settings_hash, settings_json)
        return settings_hash, settings_json

    # The N9 per-epoch integrity facts (P09, P15). Takes the drained counts and the four boundaries; returns a dict
    # over sqlite_store.INTEGRITY_COLUMN_NAMES. Never raises: a fact that cannot be determined is None (NULL).
    # The wall-clock pair arrives as one tuple (wall start, wall end) -- never named with the NEW-B5 column fragment, so
    # the NEW-B5 audit's "derive the pre-NEW-B5 collector by deleting those lines" still yields valid code.
    def _integrity_facts(self, hook_counts, epoch_start_ms, epoch_end_ms, wall_bounds):
        from . import measurement_settings
        from .features.epoch import get_wheel_scroll_lines

        facts = {"injected_event_count": hook_counts.get("injected")}
        drift = measurement_settings.clock_drift_ms(epoch_start_ms, epoch_end_ms, *wall_bounds)
        facts["clock_drift_ms"] = drift
        facts["clock_flag"] = measurement_settings.clock_flag(drift)
        facts["protected_pause_ms"] = None
        if self._monitor is not None:
            try:
                facts["protected_pause_ms"] = float(self._monitor.paused_ms_between(epoch_start_ms, epoch_end_ms))
                self._monitor.prune(epoch_start_ms)
            except Exception as exc:  # noqa: BLE001 - not measured is recorded as NULL, and logged
                notify_log(f"protected-context pause time could not be read: {type(exc).__name__}")
        try:
            facts["settings_hash"] = self._settings_for_epoch(get_wheel_scroll_lines())[0]
        except Exception as exc:  # noqa: BLE001 - NULL, and logged
            notify_log(f"measurement settings hash could not be computed: {type(exc).__name__}")
            facts["settings_hash"] = None
        return facts

    # Takes one foreground sample. Takes nothing; returns nothing.
    # Stamped with the time it was taken, because app_state needs to ask
    # whether input happened near this sample specifically.
    def _take_sample(self, own_pids):
        # P15: nothing about the foreground app is sampled while collection is paused for a protected context.
        if self._monitor is not None and self._queue.is_paused():
            return
        sample = sample_foreground(own_pids)
        sample["t_ms"] = time.perf_counter() * 1000.0
        with self._samples_lock:
            self._samples.append(sample)

    # Sampler thread body. Takes nothing; returns nothing.
    # Samples on the SAMPLE_INTERVAL_S cadence Build Spec §07 point 4 requires,
    # so ram_pct and app_category are averaged/pluralised rather than being one
    # arbitrary snapshot.
    def _sample_loop(self):
        while not self._stop_event.is_set():
            if not self._consent_still_valid():          # N7: checked every SAMPLE_INTERVAL_S
                self._handle_consent_invalid()
                return
            # Re-derived every sample, not hoisted. get_own_pids() documents
            # itself as rebuilt per call "since children come and go", and
            # hoisting it out of the loop quietly made that false for the whole
            # session: a helper process spawned after start() would never enter
            # the set, so its RAM would be sampled as though it were the
            # participant's own foreground app. Found by the §0.6 reviewer,
            # 2026-09-07. The call is one psutil children() enumeration per
            # SAMPLE_INTERVAL_S, which the Phase 1 profile already covers.
            self._run_guarded(self._take_sample, "sampler", get_own_pids())
            self._stop_event.wait(self._sample_interval_s)

    # Epoch thread body. Takes nothing; returns nothing.
    def _epoch_loop(self):
        while not self._stop_event.wait(self._epoch_length_s):
            self._run_guarded(self._flush_epoch, "epoch", False)

    # Runs one worker iteration so a failure cannot kill its thread.
    # Takes the callable, a label for the error message and its arguments;
    # returns whatever the callable returned, or None if it raised.
    #
    # This is NOT the banned silenced exception. The banned pattern hides an
    # error so it stops appearing; this one records the error to a list the
    # caller can read, prints it, and keeps the loop alive — because a dead
    # epoch thread means every subsequent minute of the session is lost with no
    # symptom at all, which is far worse than one bad iteration. Exactly that
    # happened during Phase 1 development: one out-of-bounds row raised inside
    # the insert and took the whole thread down.
    def _run_guarded(self, work, label, *args):
        try:
            return work(*args)
        except Exception as exc:  # noqa: BLE001 - recorded and surfaced, never swallowed
            import traceback

            message = f"{label} thread error: {type(exc).__name__}: {exc}"
            self._thread_errors.append(message)
            # Written to ~/.guardianx/agent.log FIRST, because under pythonw.exe
            # there is no console: sys.stdout and sys.stderr are None, print()
            # discards silently, and traceback.print_exc(file=None) falls back
            # to a sys.stderr that is also None. Every symptom of a dead worker
            # was therefore "nothing happened" on exactly the configuration the
            # agent actually ships in -- the launcher runs it headless. The
            # in-memory list is only readable by a caller that is still running
            # and looking; the log survives the process. Found by the §0.6
            # reviewer, 2026-09-07.
            notify_log(message)
            if sys.stderr is not None:
                print(message, file=sys.stderr)
                traceback.print_exc(file=sys.stderr)
            return None

    # Builds and stores one epoch from everything accumulated so far.
    # Takes whether this is an end-of-session partial flush; returns the
    # EpochRow written, or None when there was nothing to write.
    #
    # A partial flush with no events at all writes nothing: an empty trailing
    # fragment is not a minute of observed behaviour, and inserting it would put
    # a row of zeros into the training data.
    def _flush_epoch(self, partial):
        with self._flush_lock:
            return self._flush_epoch_locked(partial)

    # Builds and stores one epoch. Takes whether this is an end-of-session
    # partial flush; returns the EpochRow written, or None. Callers use
    # _flush_epoch, which holds the lock; this is the body.
    def _flush_epoch_locked(self, partial):
        events, hook_counts = self._queue.drain()
        with self._samples_lock:
            samples = self._samples
            self._samples = []
        # N7: nothing is written once the agreement is no longer valid -- not this epoch, not the final partial one.
        if not self._consent_still_valid():
            self._handle_consent_invalid()
            return None

        if not partial:
            self._re_register_keyboard()

        if partial and not events and not samples and not self._failure_integrity_reason:
            return None

        epoch_end_ms = time.perf_counter() * 1000.0
        epoch_end_wall_ms = time.time() * 1000.0
        # Start where the previous epoch ended, so consecutive windows abut
        # with no unaccounted gap. Falls back to the nominal length only for a
        # flush that happens before any boundary was established.
        if self._next_epoch_start_ms is None:
            epoch_start_ms = epoch_end_ms - self._epoch_length_s * 1000.0
            # No wall-clock counterpart, and none is invented. This branch's
            # monotonic start is synthetic -- derived from the nominal epoch length
            # because no boundary was ever sampled -- so there is no instant that was
            # observed to pair with it. NULL says exactly that; `end - duration` would
            # claim an inferred time had been measured (NEW-B5, decision A2).
            # Unreachable from the shipped lifecycle, where start() always establishes
            # a boundary before any flush, and pinned by
            # test_an_epoch_with_no_observed_start_boundary_records_null_rather_than_guessing.
            epoch_start_wall_ms = None
        else:
            epoch_start_ms = self._next_epoch_start_ms
            epoch_start_wall_ms = self._next_epoch_start_wall_ms
        self._next_epoch_start_ms = epoch_end_ms
        self._next_epoch_start_wall_ms = epoch_end_wall_ms

        row = build_epoch(
            events=events,
            hook_counts=hook_counts,
            samples=samples,
            epoch_start_ms=epoch_start_ms,
            epoch_end_ms=epoch_end_ms,
            double_click_ms=self._double_click_ms,
            screen_w=self._screen_w,
            screen_h=self._screen_h,
            expected_first_seq=self._expected_first_seq,
            carried_key_downs=self._carried_key_downs,
            max_key_hold_ms=self._epoch_length_s * 1000.0,
        )
        self._carried_key_downs = row.keys_still_held
        if events:
            self._expected_first_seq = events[-1].seq + 1

        # Validate before storing. An out-of-spec value is neither clamped into
        # range nor dropped: it is quarantined with its reason, so it can be
        # counted and read rather than silently disappearing or silently
        # entering the training set looking legitimate.
        # N9 facts, computed before validation so a quarantined row carries them too ("every stored record", P09).
        wall_bounds = (None, None)
        wall_bounds = (epoch_start_wall_ms, epoch_end_wall_ms)
        facts = self._integrity_facts(hook_counts, epoch_start_ms, epoch_end_ms, wall_bounds)
        violations = validate_epoch_row(row)
        if violations:
            self._store.insert_rejected(
                row,
                self._session_id,
                violations,
                epoch_start_wall_ms=epoch_start_wall_ms,
                epoch_end_wall_ms=epoch_end_wall_ms,
                integrity_facts=facts,
            )
            self._epochs_rejected += 1
            print(f"epoch quarantined: {'; '.join(violations)}", file=sys.stderr)
            return None

        if partial and self._failure_integrity_reason:
            row.sensor_integrity_flag = True
            if self._failure_integrity_reason not in row.integrity_reasons:
                row.integrity_reasons.append(self._failure_integrity_reason)
            self._failure_integrity_reason = None

        self._store.insert_epoch(
            row,
            self._session_id,
            epoch_start_wall_ms=epoch_start_wall_ms,
            epoch_end_wall_ms=epoch_end_wall_ms,
            integrity_facts=facts,
        )
        self._epochs_written += 1
        return row


# Opens a local epoch store at the given path.
# Takes a path; returns a SqliteEpochStore. A thin helper so callers do not
# import the buffer module directly just to construct one.
#
# sealed=True (N4, O-7, 2026-10-21) opens the buffer encrypted at rest (buffer/sealed_store.py) beside db_path.
def open_store(db_path, defer_upgrade=False, sealed=False):
    if sealed:
        from .buffer.sealed_store import SealedEpochStore

        return SealedEpochStore(db_path, defer_upgrade=defer_upgrade)
    return SqliteEpochStore(db_path, defer_upgrade=defer_upgrade)
