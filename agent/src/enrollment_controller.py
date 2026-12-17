"""The enrollment controller: every setup write, in order, with read-back (Phase 4 Stage 4.2).

Extracted from the legacy `ui/onboarding/review.py` and `reconsent.py`, and specified in
`.claude/phase3/UX_INTERACTION_MODEL.md` §3.2–§3.4 and `UX_USER_JOURNEYS.md` §2.1, §2.5–§2.8:

- **"Saved" means read back, not written.** Every marker and milestone is written with
  `set_client_state` and read straight back; a write that raised or did not land is a failure, and
  the caller is told which fact did not save (SP-9).
- `confirm_enrollment` writes **P1 first** (read back) and sends nothing if it can't; the enroll call
  is made once; the password and the three recovery answers are cleared **as soon as the call returns a result**
  (restored 2026-10-23, owner directive R2; they are held in memory only and never stored or hashed here); then
  M1, then P1 cleared, then the agreement (M2), which must evaluate as valid.
- **The enroll call is never repeated after a result** (`retry_account_save` repeats only the local
  save, EN-7), and `confirm_enrollment` refuses when M1 is present (EN-6, `already_enrolled`).
- **Single-flight:** a second Confirm while one is running makes no call (EN-3).
- The sign-in choice writes Windows only on an explicit change, never in the "off in Windows
  settings" state, and writes M3 only when it is absent or the participant changed the control
  (§2.6, SI-7, SI-14).
- Re-agreement writes **P2 before** the agreement (SP-12).

Nothing here touches Tk: the shell runs these on its single-slot worker and renders the outcome. No
password, answer or draft field is ever written to the buffer or the log; P1 and P2 hold no personal
data (SP-3, EN-8). Only the development stub may be used (UXD-30).
"""

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import consent_gate
from .app import facts as F
from .app.validation import draft_problem_page
from .platform import autostart
from .sync.enroll_client import DEV_STUB_KIND, DevStubEnrollmentClient, derive_idempotency_key
from .ui import notify

# confirm_enrollment / retry_account_save outcomes (EN-10; never merged).
OK = "ok"
ENROLL_FAILED = "enroll_failed"
ACCOUNT_NOT_SAVED = "account_not_saved"
AGREEMENT_NOT_SAVED = "agreement_not_saved"
ALREADY_ENROLLED = "already_enrolled"
ENROLL_OUTCOME_UNKNOWN = "enroll_outcome_unknown"   # server clients only; unreachable with the stub
BUSY = "busy"                                      # a Confirm is already running: nothing was done
# Generic outcomes for the other operations.
FAILED = "failed"
REFUSED = "refused"

# apply_signin_choice outcomes (§2.6 "After an attempted change").
NO_CHANGE = "no_change"
APPLIED = autostart.APPLIED
PROGRESS_NOT_SAVED = "progress_not_saved"

SIGNIN_ON = "on"
SIGNIN_OFF = "off"

WINDOWS_ON = autostart.EFFECTIVE_ENABLED
WINDOWS_OFF = autostart.EFFECTIVE_DISABLED
WINDOWS_OFF_IN_SETTINGS = autostart.EFFECTIVE_DISABLED_IN_WINDOWS
WINDOWS_CANT_TELL = autostart.EFFECTIVE_UNKNOWN


class FactNotSaved(Exception):
    """A client_state write that raised or did not read back."""


@dataclass
class Draft:
    """The onboarding draft: memory only, never persisted (SP-3)."""

    full_name: str = ""
    age: str = ""
    work_field: str = ""          # one of the 30 REQ-WB identifiers, or "" (WB-4, WB-6)
    email: str = ""
    password: str = ""
    confirm_password: str = ""
    questions: list = field(default_factory=lambda: ["", "", ""])
    answers: list = field(default_factory=lambda: ["", "", ""])
    agreed: bool = False          # screen 4 ticked and "Agree and continue" pressed (nothing saved)
    agreed_version: str = ""

    def has_secrets(self):
        return bool(self.password or self.confirm_password or any(self.answers))


@dataclass(frozen=True)
class SigninResult:
    outcome: str                  # NO_CHANGE / APPLIED / REFUSED / NOT_IN_EFFECT / UNVERIFIED / PROGRESS_NOT_SAVED
    windows_state: str            # the Windows state read back after the operation
    write_attempted: bool
    m3: str                       # the M3 value stored after the operation ("" when absent)


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EnrollmentController:
    # Takes the buffer, this installation's id, this device's id, and optionally an enrollment
    # client (the development stub by default; UXD-30 forbids any other) and a clock returning ISO
    # UTC strings.
    def __init__(self, store, install_id, device_id, client=None, clock=None):
        self.store = store
        self.install_id = install_id
        self.device_id = device_id
        self.client = client if client is not None else DevStubEnrollmentClient()
        self._clock = clock or _now_iso
        self.draft = Draft()
        self._confirm_lock = threading.Lock()
        self._result = None           # the enroll result, kept in memory after account_not_saved
        self.enroll_calls = 0         # observable for tests and the stage log

    # ------------------------------------------------------------------ the buffer, read back
    def _get(self, key):
        value = self.store.get_client_state(key)
        return "" if value is None else str(value)

    def _write(self, key, value):
        try:
            self.store.set_client_state(key, value)
            landed = self._get(key)
        except Exception as exc:  # noqa: BLE001 - becomes the operation's outcome, and is logged
            notify.log(f"setup: could not save {key}: {type(exc).__name__}")
            raise FactNotSaved(key) from exc
        if landed != value:
            notify.log(f"setup: {key} did not read back as written")
            raise FactNotSaved(key)

    def _try_write(self, key, value):
        try:
            self._write(key, value)
            return True
        except FactNotSaved:
            return False

    # ------------------------------------------------------------------ secrets
    def clear_secrets(self):
        """Drops the password, its confirmation and the three answers from memory (Decision 1)."""
        self.draft.password = ""
        self.draft.confirm_password = ""
        self.draft.answers = ["", "", ""]

    def clear_personal_details(self):
        """Drops the name, age, work field, email and recovery questions once an enroll result exists. The stub
        discards them and a retry only repeats the local save, so nothing needs them (agreement §5: held in
        memory while you set up, then discarded). `agreed` / `agreed_version` stay: the agreement retry uses them."""
        self.draft.full_name = ""
        self.draft.age = ""
        self.draft.work_field = ""
        self.draft.email = ""
        self.draft.questions = ["", "", ""]

    def reset_draft(self):
        self.draft = Draft()
        self._result = None

    @property
    def result_pending_save(self):
        """True after account_not_saved: a result exists in memory and the details are frozen."""
        return self._result is not None

    def idempotency_key(self):
        return derive_idempotency_key(self.device_id, self.install_id)

    def _payload(self):
        d = self.draft
        return {
            "full_name": d.full_name,
            "age": d.age,
            "work_field": d.work_field,
            "email": d.email,
            "password": d.password,
            "consent_version": d.agreed_version or consent_gate.CONSENT_VERSION,
            "device_id": self.device_id,
            "idempotency_key": self.idempotency_key(),
            # Restored 2026-10-23 (owner directive R2; finding N8 stays OPEN). The server normalises each answer with
            # shared.credential_rules.normalise_answer and hashes it (Argon2id); the client never hashes or stores them.
            "security_questions": [
                {"question": q, "answer": a} for q, a in zip(d.questions, d.answers)
            ],
        }

    # ------------------------------------------------------------------ screen 7: Confirm
    def confirm_enrollment(self):
        """Creates the account and saves the agreement. Returns one outcome (EN-10)."""
        if not self._confirm_lock.acquire(blocking=False):
            notify.log("setup: Confirm ignored, one is already running")
            return BUSY
        try:
            return self._confirm_locked()
        finally:
            self._confirm_lock.release()

    def _confirm_locked(self):
        if self.store.is_enrolled():
            notify.log("setup: Confirm refused, an account is already saved (EN-6)")
            return ALREADY_ENROLLED
        if not self.draft.agreed:
            raise RuntimeError("Confirm reached without the agreement given on screen 4")
        if draft_problem_page(self.draft) is not None:
            # Defence in depth (4.2 review F1): Review re-checks first; nothing invalid is ever sent.
            raise RuntimeError("Confirm reached with details that fail the account or recovery rules")
        # 1. P1, read back, BEFORE anything is sent (EN-8). Client kind + time; no personal data.
        attempt = f"{self.client.kind} {self._clock()}"
        if not self._try_write(F.ENROLLMENT_ATTEMPT_KEY, attempt):
            self._clear_p1("after the attempt note could not be saved")
            notify.log("setup: enrollment not attempted, nothing was sent")
            return ENROLL_FAILED
        # 2. The enroll call, made once.
        self.enroll_calls += 1
        try:
            result = self.client.enroll(self._payload())
        except Exception as exc:  # noqa: BLE001 - becomes the outcome, and is logged (never the payload)
            if self.client.effects_outside_this_computer:
                # A request may have reached a server: no definite answer (UXD-30). Unreachable today.
                notify.log(f"setup: enrollment outcome unknown: {type(exc).__name__}")
                self.clear_secrets()
                return ENROLL_OUTCOME_UNKNOWN
            notify.log(f"setup: enrollment failed, nothing was created: {type(exc).__name__}")
            self._clear_p1("after a definite enrollment failure")
            return ENROLL_FAILED
        # 3. A result exists: it is never sent again, so the secrets are no longer needed (r4, EN-7).
        self.clear_secrets()
        self.clear_personal_details()
        self._result = result
        return self._save_account_and_agreement()

    def retry_account_save(self):
        """OB-7e Try again: repeats ONLY the local save of the result already received (EN-7)."""
        if self._result is None:
            raise RuntimeError("no enroll result is held; the enroll call is never repeated")
        if self.store.is_enrolled():
            self._result = None
            return self._after_account_saved()
        return self._save_account_and_agreement()

    def _save_account_and_agreement(self):
        # 4. M1 = the client kind, read back.
        if not self._try_write("enrollment", self._result.mode):
            notify.log("setup: the account could not be saved on this computer (account_not_saved)")
            return ACCOUNT_NOT_SAVED
        self._result = None
        return self._after_account_saved()

    def _after_account_saved(self):
        # 5. P1 is ignored once M1 exists; clearing it is best effort (journeys §2.5 crash points).
        self._clear_p1("after the account was saved")
        # 6. The agreement given on screen 4 in this launch, read back as valid (M2).
        if self._record_agreement():
            self._persist_device_id()
            notify.log("setup: account and agreement saved")
            return OK
        notify.log("setup: the account is saved but the agreement is not (agreement_not_saved)")
        return AGREEMENT_NOT_SAVED

    # N12 (2026-10-21): the random device identifier is written here, once the account and a valid
    # agreement are saved -- the first point at which participant facts may be written. Best effort: a
    # failure is logged and the session start persists it later.
    def _persist_device_id(self):
        from .platform import device_id as device_identity

        try:
            self.device_id = device_identity.persist_if_absent(self.store, self.device_id)
        except Exception as exc:  # noqa: BLE001 - the identifier is not a fact the setup outcome depends on
            notify.log(f"setup: could not save the device identifier: {type(exc).__name__}")

    def _record_agreement(self):
        try:
            consent_gate.record(self.store, version=self.draft.agreed_version or None,
                                install_id=self.install_id)
        except Exception as exc:  # noqa: BLE001 - the read-back below decides; logged
            notify.log(f"setup: could not record the agreement: {type(exc).__name__}")
        try:
            status = consent_gate.evaluate(self.store, current_install_id=self.install_id)
        except Exception as exc:  # noqa: BLE001 - an unreadable agreement is not a saved one
            notify.log(f"setup: could not read the agreement back: {type(exc).__name__}")
            return False
        return status == consent_gate.VALID

    def _clear_p1(self, when):
        if not self._try_write(F.ENROLLMENT_ATTEMPT_KEY, ""):
            notify.log(f"setup: the attempt note could not be cleared {when}; the next launch resolves it")
            return False
        return True

    def retry_agreement_record(self):
        """OB-7d Try again: re-saves the agreement given on screen 4 in this launch (UXD-27)."""
        if not self.draft.agreed or not self.store.is_enrolled():
            raise RuntimeError("OB-7d retry needs an account and this launch's agreement")
        if self._record_agreement():
            notify.log("setup: agreement saved on retry")
            return OK
        notify.log("setup: agreement still not saved on retry")
        return FAILED

    # ------------------------------------------------------------------ RS-8
    def enrollment_attempt_kind(self):
        value = self._get(F.ENROLLMENT_ATTEMPT_KEY)
        return value.split(" ", 1)[0] if value else ""

    def resolve_enrollment_recovery(self):
        """RS-8 Start again: clears P1 for a dev-stub attempt; refuses any other (RS-8b, UXD-30)."""
        if self.enrollment_attempt_kind() != DEV_STUB_KIND:
            notify.log("setup: recovery refused, the interrupted attempt was not the development stub")
            return REFUSED
        if not self._clear_p1("on Start again"):
            return FAILED
        self.reset_draft()
        return OK

    # ------------------------------------------------------------------ screen 8, RC-2, SI-F, N1–N3
    def signin_choice(self):
        return self._get(F.SIGNIN_CHOICE_KEY)

    def apply_signin_choice(self, windows_state, submitted, changed):
        """Applies the sign-in window control (journeys §2.6).

        Takes the Windows state the control was showing, `submitted` (True = open at sign-in,
        False = don't, None = no choice) and `changed` (the participant changed the control or
        pressed an explicit choice button). Writes Windows only for an explicit change away from a
        verified state, or an explicit button while Windows can't be read; never in "off in Windows
        settings". Writes M3 only when it is absent or `changed`.
        """
        write = (changed and submitted is not None and windows_state != WINDOWS_OFF_IN_SETTINGS
                 and not (windows_state in (WINDOWS_ON, WINDOWS_OFF)
                          and submitted == (windows_state == WINDOWS_ON)))
        outcome, effective = NO_CHANGE, windows_state
        if write:
            # R2-F1 (SI-14; the user's D9): the control was drawn from an earlier read. Windows' own Startup setting
            # may have turned GuardianX off since, so re-read at the moment of writing and write nothing in that state.
            live, _ = autostart.read_effective_autostart()
            if live == WINDOWS_OFF_IN_SETTINGS:
                notify.log("setup: sign-in window change not made: Windows' own Startup setting turned it off")
                outcome, effective, write = autostart.NOT_IN_EFFECT, live, False
        if write:
            outcome, effective, error = autostart.apply_autostart(bool(submitted))
            if outcome != autostart.APPLIED:
                notify.log(f"setup: sign-in window change not in effect: outcome={outcome} "
                           f"effective={effective} error={type(error).__name__ if error else None}")
            self._record_effective(effective)
        m3 = self.signin_choice()
        if changed or m3 == "":
            value = F.SIGNIN_UNCHANGED if submitted is None else (SIGNIN_ON if submitted else SIGNIN_OFF)
            if not self._save_m3(value):
                return SigninResult(PROGRESS_NOT_SAVED, effective, write, self._safe_m3())
            m3 = value
        return SigninResult(outcome, effective, write, m3)

    def retry_windows_change(self, submitted):
        """OB-8b / ST-4 Try again: repeats the same Windows change; M3 is not rewritten (C8). Writes NOTHING when
        Windows itself now reports "off in Windows settings" (SI-14; R1-F1, 4.2 reopened by the user's D6)."""
        state, _ = autostart.read_effective_autostart()
        if state == WINDOWS_OFF_IN_SETTINGS:
            notify.log("setup: sign-in window change not retried: Windows' own Startup setting turned it off")
            return SigninResult(autostart.NOT_IN_EFFECT, state, False, self._safe_m3())
        outcome, effective, error = autostart.apply_autostart(bool(submitted))
        if outcome != autostart.APPLIED:
            notify.log(f"setup: sign-in window change retried, not in effect: outcome={outcome} "
                       f"error={type(error).__name__ if error else None}")
        self._record_effective(effective)
        return SigninResult(outcome, effective, True, self._safe_m3())

    def keep_signin_decision(self, value, windows_state):
        """A choice that writes nothing to Windows: *Keep it on* (N2) / *Keep it off* — M3 only."""
        if self._save_m3(value):
            return SigninResult(NO_CHANGE, windows_state, False, value)
        return SigninResult(PROGRESS_NOT_SAVED, windows_state, False, self._safe_m3())

    def _save_m3(self, value):
        at = self._clock()
        ok = self._try_write(F.SIGNIN_CHOICE_KEY, value) and self._try_write(F.SIGNIN_CHOICE_AT_KEY, at)
        if not ok:
            notify.log("setup: the sign-in window answer could not be saved (progress_not_saved)")
        return ok

    def _safe_m3(self):
        try:
            return self.signin_choice()
        except Exception:  # noqa: BLE001 - only for display after a failed save; logged by the caller
            return ""

    def _record_effective(self, effective):
        # The old record, read by nothing (NEW-B6, SI-18); kept as today. Best effort.
        if effective in (WINDOWS_ON, WINDOWS_OFF):
            try:
                self.store.set_client_state("autostart", "1" if effective == WINDOWS_ON else "0")
            except Exception as exc:  # noqa: BLE001 - a history record only; logged
                notify.log(f"setup: could not record the Windows state: {type(exc).__name__}")

    # ------------------------------------------------------------------ re-consent
    def record_reagreement(self, cause):
        """Re-consent step 1: P2 = cause, read back, THEN the agreement, read back (SP-12)."""
        if not self._try_write(F.RECONSENT_PENDING_KEY, cause):
            notify.log("re-consent: the step-2 note could not be saved; the agreement was not recorded")
            return FAILED
        if self._record_agreement():
            notify.log(f"re-consent: agreement saved ({cause})")
            return OK
        notify.log("re-consent: the agreement could not be saved")
        return FAILED

    def resolve_reconsent_step2(self):
        """Clears P2, read back (step 2's Continue or X). Returns OK or FAILED."""
        if self._try_write(F.RECONSENT_PENDING_KEY, ""):
            return OK
        notify.log("re-consent: the step-2 note could not be cleared")
        return FAILED

    # ------------------------------------------------------------------ screen 10
    def finish_setup(self):
        """Writes M4, read back (OB-10). The shell then calls authorize_home()."""
        if self._try_write(F.SETUP_FINISHED_KEY, "1"):
            notify.log("setup: finished")
            return OK
        return FAILED
