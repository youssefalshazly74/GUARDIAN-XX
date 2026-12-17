"""The one place a session is started, paused, resumed or ended (G-2).

WHY THIS IS NOT IN ui/tray.py
-----------------------------
pystray's Win32 window procedure wraps every message in a bare `except:` that hands the
exception to `icon._log` (pystray/_win32.py:411-418). No logging handler is configured
anywhere in agent/src, so the record falls through to `logging.lastResort`, a
StreamHandler bound to `sys.stderr` — and under `pythonw.exe` that is None. A tray
action that raised therefore reached no console, no log file and no screen. Measured on
2026-10-08: with `start_local_session` raising, nothing escaped, no box appeared, and
`agent.log` was never even created (R1_G2_A5_INVESTIGATION.md §1.2 case 1).

Wrapping the pystray callbacks would fix only the tray. D5 — the visible normal state —
is still deferred, and whichever option is chosen, a Home window must be able to start
and end sessions with exactly the guarantees the tray has, or the two surfaces will
drift. So the actions, their failure handling and their state transitions live here,
UI-agnostic, and `ui/tray.py` is a thin adapter over them. The handoff asks for exactly
this (§15, "compatibility with D5").

THE THREE GUARANTEES, each pinned by agent/tests/test_session_actions.py
------------------------------------------------------------------------
1. Never silent. Every action is wrapped: a failure writes a line naming the action and
   the exception to `~/.guardianx/agent.log`, and puts one plain sentence in front of the
   participant. Urgentfixes rules 12-13; the pattern is the one `_stop_and_exit`,
   `_shutdown_on_hook_failure` and `review.py`'s enrollment failure already use.

2. Transactional. `start()` ends with a running collector AND an 'active' row, or with
   neither. Before the fix, `CollectorSession.start()` raising after the row was inserted
   left an orphan 'active' row with a stopped collector, which the next agent closed as a
   crash; and `end()` never reached `end_local_session` if `stop()` raised, leaving the
   session 'active' indefinitely.

3. Surfaces cannot lie. State is re-derived from the buffer before every action, so an
   action can never act on a session that has already ended. That is what closes NEW-B2:
   after the collector's own Ruling A shutdown the row is 'ended' but nothing told the
   tray, so it offered Resume — and Resume restarted collection under a session id the
   buffer records as finished, writing epochs into a finished session on rows nothing
   flags. For a dataset that is trained on once, that is a measurement defect.

CONSENT (NEW-A5, decisions D8/D9)
---------------------------------
`start()` and `resume()` refuse unless `consent_gate` says the stored consent is valid
for this build and this installation. `main.py` checks the same thing before the tray
ever appears; this is the second, independent check, because the agent then runs for
hours and because D5's Home window will come through here too. Agent Briefing §4 — "no
row before the participant has checked consent and pressed Start" — is a check now, not
an assumption.
"""

import threading
import time

from . import consent_gate
from .collector import SessionEndingError
from .platform.install_id import read_install_id
from .session_ids import new_session_id
from .ui import notify

# The states a participant can be in. Named rather than inferred at each call site so
# that the tray, the log and a future Home window cannot disagree about what "paused"
# means.
NOT_ENROLLED = "not_enrolled"
CONSENT_REQUIRED = "consent_required"
IDLE = "idle"
ACTIVE_COLLECTING = "active_collecting"
ACTIVE_PAUSED = "active_paused"

# Written on the row when a start failed after the row already existed, so the buffer
# says what happened instead of leaving a session that looks like a crash.
FAILED_START_REASON = "the session could not be started"

# Phase 4 Stage 4.3: what the additive start guard says when it refuses (shown, never silent: G-2).
GUARD_REFUSAL = ("GuardianX can’t start a session until setup is finished. Open GuardianX to "
                 "finish setting up.")

# Distinguishes "not given" from a deliberately passed None, which is itself a
# meaningful value here: None means "this installation cannot identify itself".
_UNSET = object()


class ActionResult:
    """What an action did: whether it succeeded, the state it left, and what was said."""

    __slots__ = ("ok", "state", "message")

    def __init__(self, ok, state, message=None):
        self.ok = ok
        self.state = state
        self.message = message

    def __repr__(self):
        return f"ActionResult(ok={self.ok!r}, state={self.state!r}, message={self.message!r})"


# Marks a callable as carrying the guarantees above. The tray wires only marked
# callables into its menu, and a test walks the real menu to prove it — so a new menu
# item cannot be wired straight to a bare method and inherit pystray's silence.
def guarded_action(func):
    func._guarded_tray_action = True
    return func


class SessionController:
    # Takes the CollectorSession, the buffer, this device's id, an optional settings
    # launcher, an optional callback to run after every action (the tray's repaint),
    # and optional injected reporters/clock for tests.
    def __init__(
        self,
        session,
        store=None,
        device_id=None,
        on_open_settings=None,
        on_state_change=None,
        report_error=None,
        report_info=None,
        clock=None,
        install_id=_UNSET,
        start_guard=None,
    ):
        self._session = session
        self._store = store
        self._device_id = device_id
        # Which installation this process is, established ONCE (NEW-A5, D8/D9).
        # main.py reads it before the buffer is even opened and hands it over, so the
        # startup gate and every later action judge consent against the same answer,
        # and no action does a file read. A marker deleted mid-session therefore does
        # not stop the session: the participant consented to the installation that is
        # still running, and deleting a file is not a withdrawal.
        self._install_id = read_install_id() if install_id is _UNSET else install_id
        self._on_open_settings = on_open_settings
        self._on_state_change = on_state_change
        self._report_error = report_error or notify.show_error
        self._report_info = report_info or notify.show_info
        # Wall clock, not perf_counter (decision D12). Build Spec §02 types
        # sessions.started_at as TIMESTAMPTZ and §05's /v1/sessions/start takes
        # started_at; Stage 1 buffers on the device and ships later, so this row is the
        # only source for both. perf_counter() measured 1348278610.06 on this host:
        # uptime, not a time.
        #
        # Corrected 2026-10-09 (NEW-B5): this comment used to say perf_counter "restarts
        # per process". It does not on this platform -- it is QueryPerformanceCounter and
        # therefore BOOT relative, comparable across processes within one boot and reset
        # by a reboot. The reason this column is wall clock is unchanged.
        self._clock = clock or (lambda: time.time() * 1000.0)

        self._session_active = False
        self._action_lock = threading.RLock()
        # Phase 4 Stage 4.3 (additive, interaction model §3.1): an optional callable returning True
        # only when the participant is Home-authorized (M1, agreement valid, M4, no P2). None keeps
        # every earlier behaviour. Start and Resume refuse while it says no.
        self._start_guard = start_guard
        # observe(): the session this controller last saw open, so an end it did not cause can be
        # reported once, with its reason (R-13).
        self._observed_session_id = None
        self._ended_by_action = set()
        # Starts as a refusal and is only ever relaxed by actually reading a valid
        # consent fact out of the buffer (decision D9, fail closed). It began as VALID
        # here, which meant a controller built without a buffer kept that value and
        # would have let start() run: not reachable in production, since main.py and
        # the Phase 1 profiler both pass a store, but a fail-open default in the one
        # place the design promises to fail closed is worth nothing except a defect
        # later. Found reviewing this file, 2026-10-09.
        self._consent_status = consent_gate.MISSING
        self.refresh_from_store()

    # ---------------------------------------------------------------- observation

    # Re-reads the facts this controller is allowed to believe. Takes nothing; returns
    # nothing. Cheap enough to run before every action, which is what makes guarantee 3
    # hold: no action ever acts on remembered state.
    #
    # Adopting the active row also preserves the Phase 1 behaviour that a tray built
    # over an existing active session continues it (pinned by
    # test_tray_app_recovers_active_session_on_launch). In production `main.py` has
    # already closed any stale row by the time this runs, so there is nothing to adopt.
    def refresh_from_store(self):
        if self._store is None:
            # No buffer means there is nowhere a consent fact could have been
            # recorded, so consent cannot be established — which D9 makes a refusal,
            # not a pass. _consent_status is left at its MISSING default.
            return
        self._consent_status = consent_gate.evaluate(
            self._store, current_install_id=self._install_id
        )
        active = self._store.get_active_local_session()
        if active is None:
            self._session_active = False
        else:
            self._session_active = True
            self._session.set_session_id(active["session_id"])

    # Reports the participant's current state. Takes nothing; returns one of the
    # constants above. Deliberately free of I/O: it is read by the menu's text and
    # enabled/visible callbacks, which Windows evaluates on every menu render.
    def state(self):
        # What is actually happening comes first, and consent only decides what may be
        # STARTED (finding F-6, 2026-10-09). Checking consent first meant a collector
        # that was genuinely running reported "stopped" whenever consent was not valid,
        # which hid it from the participant and took Pause out of the menu — leaving
        # them no way to stop measurement they could see no sign of. Refusing to start
        # is `_require_consent`'s job; this method's job is to be true.
        if self._session.is_running():
            return ACTIVE_COLLECTING
        if not consent_gate.permits_collection(self._consent_status):
            return CONSENT_REQUIRED
        if self._session_active:
            return ACTIVE_PAUSED
        return IDLE

    def is_session_active(self):
        return self._session_active

    def consent_status(self):
        return self._consent_status

    # Records that the session this controller was tracking is over.
    # Takes nothing; returns nothing.
    #
    # For the one caller that ends a session outside the actions below: the shutdown
    # path in ui/tray.py, which Windows may interrupt at any moment and which
    # therefore does its own isolated, logged steps rather than coming through
    # _perform. Everything else goes through end().
    def mark_session_ended(self):
        self._session_active = False

    # ------------------------------------------------------------------- actions

    @guarded_action
    def start(self):
        return self._perform(
            "starting a session",
            self._start,
            "GuardianX could not start a session, so nothing is being measured.\n\n"
            "Nothing was recorded. Please try again, and contact the Tech Support Team if this "
            "keeps happening.",
        )

    @guarded_action
    def pause(self):
        return self._perform(
            "pausing the session",
            self._pause,
            "GuardianX could not pause cleanly.\n\n"
            "It has tried to stop measuring, and the minute already recorded may "
            "not have been saved. Your session is still open — use Resume to "
            "continue, or End session to finish. If GuardianX still shows that it "
            "is measuring, choose Quit GuardianX and open it again.",
        )

    @guarded_action
    def resume(self):
        return self._perform(
            "resuming the session",
            self._resume_guarded,
            "GuardianX could not resume measuring.\n\n"
            "Nothing is being measured. Your session is still open — please try "
            "Resume again, or End session to finish it.",
        )

    @guarded_action
    def end(self):
        return self._perform(
            "ending the session",
            self._end,
            "GuardianX had trouble finishing the session cleanly.\n\n"
            "It has tried to stop measuring and to mark the session finished, but "
            "one of those may not have worked, and the last minute recorded may "
            "not have been saved. If GuardianX still shows that it is measuring, "
            "choose Quit GuardianX and open it again.",
        )

    @guarded_action
    def open_settings(self):
        return self._perform(
            "opening the settings window",
            self._open_settings,
            "GuardianX could not open its settings window.\n\n"
            "Nothing has changed, and your session is unaffected.",
        )

    # ------------------------------------------------------------ implementations

    def _start(self):
        if not self._require_consent():
            return None
        if not self._guard_permits("start"):
            return GUARD_REFUSAL
        if self._session_active:
            # Normally unreachable: the tray hides Start while a session is active.
            # Reachable from a Home window, or from two surfaces at once.
            return "A session is already running."
        # One clock reading for both the readable id and the stored start (owner decision 2026-12-03).
        started_at_ms = self._clock()
        session_id = new_session_id(started_at_ms)
        if self._store is not None:
            # N12 (2026-10-21): consent is valid here (checked above), so the random device identifier may
            # be stored; one already stored wins, so every session of this buffer carries the same one.
            from .platform import device_id as device_identity

            if device_identity.is_valid(self._device_id):
                self._device_id = device_identity.persist_if_absent(self._store, self._device_id)
            self._store.start_local_session(
                session_id=session_id,
                started_at_ms=started_at_ms,
                device_id=self._device_id,
            )
        # Past this point a row exists, so every failure has to undo it.
        try:
            self._session.set_session_id(session_id)
            self._session.start()
        except SessionEndingError:
            # The previous session is still being shut down after a hook
            # failure, and its stop() would stop whatever this start brought
            # up. Roll back and ask the participant to try again (finding F-1).
            self._roll_back_failed_start(session_id)
            self._report_info(
                "GuardianX is still finishing the previous session, so it did "
                "not start a new one.\n\n"
                "Please try Start session again in a moment.",
                title="GuardianX",
            )
            return "GuardianX is still finishing the previous session."
        except BaseException:
            self._roll_back_failed_start(session_id)
            raise
        self._session_active = True
        return None

    # The additive start guard (Stage 4.3). Takes the action's name; returns True when it may run.
    # A guard that raises is a refusal: fail closed, as the consent gate does (D9).
    def _guard_permits(self, action):
        if self._start_guard is None:
            return True
        try:
            permitted = bool(self._start_guard())
        except Exception as exc:  # noqa: BLE001 - logged; a guard that cannot answer refuses
            notify.log(f"the start guard could not be read: {type(exc).__name__}: {exc}")
            permitted = False
        if not permitted:
            notify.log(f"a session was not {action}ed: setup is not finished or a step is still owed")
            self._report_info(GUARD_REFUSAL, title="GuardianX")
        return permitted

    # Observes the truth for a window (R-13; interaction model §5). Takes nothing; returns a dict:
    #   state                         one of the state constants
    #   session_started_at_ms         the open session's stored wall-clock start, or None
    #   ended_reason / ended_at_ms    set ONCE when the session last seen open has ended without
    #                                 an action from this controller (the collector ended it), else None
    # Holds the action lock, so it never interleaves with a tray or window action, and refreshes from
    # the buffer inside it; a paused-looking session the collector has ended reads as ended.
    #
    # `timeout` (seconds) lets the Tk thread give up rather than wait behind a long action; it then
    # gets None and keeps what it showed. None waits, like every action.
    def observe(self, timeout=None):
        if not self._action_lock.acquire(timeout=-1 if timeout is None else timeout):
            return None
        try:
            return self._observe_locked()
        finally:
            self._action_lock.release()

    def _observe_locked(self):
        seen = self._observed_session_id
        self.refresh_from_store()
        result = {"state": self.state(), "session_started_at_ms": None,
                  "ended_reason": None, "ended_at_ms": None}
        if self._store is None:
            return result
        active = self._store.get_active_local_session()
        if active is not None:
            result["session_started_at_ms"] = active["started_at_ms"]
            self._observed_session_id = active["session_id"]
            return result
        self._observed_session_id = None
        if seen is not None and seen not in self._ended_by_action:
            row = self._store.get_local_session(seen)
            if row is not None and row["status"] == "ended":
                result["ended_reason"] = row["ended_reason"]
                result["ended_at_ms"] = row["ended_at_ms"]
        return result

    # Returns the collector and the buffer to the state they were in before a start
    # that failed. Takes the session id that was inserted; returns nothing.
    def _roll_back_failed_start(self, session_id):
        # quiesce() rather than stop(): a start that raised part-way may have left a
        # hook installed with _running still False, and stop() returns early in that
        # case. CollectorSession.start() now tears itself down too (decision D10);
        # this stays as the outer guarantee, and it is idempotent.
        self._quiesce("after a start that failed")
        if self._store is not None:
            try:
                self._store.end_local_session(session_id, self._clock(), FAILED_START_REASON)
            except Exception as exc:  # noqa: BLE001 - logged; the report still happens
                notify.log(
                    "could not mark the session that failed to start as ended: "
                    f"{type(exc).__name__}: {exc}"
                )
        self._session_active = False

    def _pause(self):
        # Gated on the collector, NOT on the row (finding F-1, 2026-10-09).
        # `_shutdown_on_hook_failure` stops the collector and only then ends the row,
        # so a Resume can slip between the two and leave a running collector whose row
        # is 'ended'. When that happened, Pause read the ended row, said "there is no
        # session to pause" and returned with the hooks still live — and Pause is the
        # participant's control for stopping measurement. Whatever the row says, if
        # something is being measured, Pause stops it.
        if not self._session.is_running():
            if not self._session_active:
                return "There is no session to pause."
            return "The session is already paused."
        try:
            self._session.stop()
        except BaseException:
            # Pause means "stop measuring". If the ordinary stop failed, the hooks
            # still must not be left installed.
            self._quiesce("after a pause that failed")
            raise
        return None

    def _resume_guarded(self):
        if not self._guard_permits("resum"):
            return GUARD_REFUSAL
        return self._resume()

    def _resume(self):
        if not self._require_consent():
            return None
        if not self._session_active:
            # NEW-B2. The row was ended by something else: Windows signing out, the
            # collector's own hook-failure shutdown (Ruling A), or another agent.
            # Resuming would write epochs into a session the buffer calls finished.
            self._report_info(
                "That session has already finished, so there is nothing to resume.\n\n"
                "Use Start session to begin a new one.",
                title="GuardianX",
            )
            return "That session has already finished."
        if self._session.is_running():
            return "The session is already running."
        session_id = self._session.session_id()
        try:
            self._session.start()
        except SessionEndingError:
            # The collector is already shutting this session down after a hook
            # failure (Ruling A). Not a failure of Resume: the session is over.
            self._quiesce("after a resume that arrived while the session was ending")
            self._session_active = False
            self._report_info(
                "That session has just finished because GuardianX lost its "
                "connection to the keyboard, so nothing is being measured.\n\n"
                "Use Start session to begin a new one.",
                title="GuardianX",
            )
            return "That session was already finishing."
        except BaseException:
            self._quiesce("after a resume that failed")
            raise
        # Re-read the row AFTER starting (finding F-1, 2026-10-09). Reading it before
        # is not enough: the collector's own hook-failure shutdown (Ruling A) runs on a
        # background thread that calls stop() and only then ends the row, so a Resume
        # can observe an 'active' row, start the collector, and have the row turn
        # 'ended' underneath it. That left a running collector writing epochs into a
        # session the buffer records as finished, on rows nothing flags — which for a
        # dataset trained on once is a measurement defect, not a UX one.
        if self._store is not None:
            row = self._store.get_local_session(session_id)
            if row is None or row["status"] != "active":
                self._quiesce("after resuming a session that had just finished")
                self._session_active = False
                self._report_info(
                    "That session finished while GuardianX was starting it again, so "
                    "nothing is being measured.\n\n"
                    "Use Start session to begin a new one.",
                    title="GuardianX",
                )
                return "That session had already finished."
        return None

    def _end(self):
        # Two independent jobs: stop measuring, and mark the session finished. Either
        # can be needed without the other, so neither is gated on the other (finding
        # F-1, 2026-10-09). Gating both on the row meant that after the Ruling A race
        # End read an already-ended row, said "there is no session to end" and left
        # the collector running — leaving Quit as the only way to stop measurement.
        if not self._session.is_running() and not self._session_active:
            return "There is no session to end."
        session_id = self._session.session_id()
        stopped_cleanly = True
        if self._session.is_running():
            try:
                self._session.stop()
            except BaseException:
                # The participant asked for the session to end. Before this, a stop()
                # that raised meant end_local_session was never reached and the session
                # stayed 'active' until some later agent closed it as a crash.
                stopped_cleanly = False
                self._quiesce("after an end that failed")
                if self._session_active:
                    self._end_row(session_id)
                self._session_active = False
                raise
        if self._session_active:
            self._end_row(session_id)
            self._session_active = False
        elif stopped_cleanly:
            # Measurement was running against a session the buffer had already
            # finished (the F-1 race). It is stopped now; say so rather than claiming
            # a session was ended, because none was.
            return "Measurement was stopped. That session had already finished."
        return None

    def _end_row(self, session_id):
        if self._store is None:
            return
        self._ended_by_action.add(session_id)
        self._store.end_local_session(session_id, self._clock())

    def _open_settings(self):
        if self._on_open_settings is None:
            return "Settings are not available."
        self._on_open_settings()
        return None

    # --------------------------------------------------------------------- helpers

    # Refuses and explains when consent is not valid for this build and installation.
    # Takes nothing; returns True when collection may proceed.
    def _require_consent(self):
        if consent_gate.permits_collection(self._consent_status):
            return True
        explanation = consent_gate.explain(self._consent_status)
        notify.log(
            f"a session was not started: consent is not valid ({self._consent_status})"
        )
        if explanation is not None:
            title, message = explanation
            self._report_error(message, title=title)
        return False

    # Stops anything this session left running, reporting a failure to the log only.
    # Takes a short description of when it is being called; returns nothing.
    def _quiesce(self, when):
        try:
            self._session.quiesce()
        except Exception as exc:  # noqa: BLE001 - logged; the caller still reports
            notify.log(
                f"could not stop measuring {when}: {type(exc).__name__}: {exc}"
            )

    # Runs one action with the three guarantees. Takes a label for the log, the
    # implementation, and the sentence to show if it raises; returns an ActionResult.
    #
    # The repaint runs in a finally: before the fix, `_refresh()` sat after the work in
    # `_start`, so a failure skipped it and left the hover tooltip saying "not
    # collecting" while the menu header — which pystray recomputes in its own finally —
    # said "paused (0 epochs)" about a session that never started.
    def _perform(self, label, work, failure_message):
        # Serialised (finding F-2, 2026-10-09). Today a single pystray thread
        # drives every action, but two concurrent start() calls produced two
        # 'active' rows -- and a second surface calling these same actions is
        # exactly what this layer exists for (D5). Re-entrant because an action's
        # own repaint callback runs inside the lock.
        with self._action_lock:
            return self._perform_locked(label, work, failure_message)

    def _perform_locked(self, label, work, failure_message):
        try:
            self.refresh_from_store()
            message = work()
            return ActionResult(True, self.state(), message)
        except Exception as exc:  # noqa: BLE001 - this IS the reporting path (G-2)
            notify.log(f"{label} failed: {type(exc).__name__}: {exc}")
            self._report_error(failure_message, title="GuardianX")
            return ActionResult(False, self.state(), failure_message)
        finally:
            if self._on_state_change is not None:
                try:
                    self._on_state_change()
                except Exception as exc:  # noqa: BLE001 - never mask the action's result
                    notify.log(
                        f"could not update the GuardianX icon: {type(exc).__name__}: {exc}"
                    )
