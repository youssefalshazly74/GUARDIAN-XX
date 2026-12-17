"""Recovery-question workflow: set up, verify, reset -- REFERENCE CORE, not a running server (owner directive 2026-10-23, R2).

WHAT THIS IS. The restored feature has two halves. The Windows client collects three participant-written questions and
answers at setup and sends them once to enrollment (it stores nothing and, in the development build, the stub discards them).
Everything after that -- hashing, checking the answers, throttling, issuing a reset, rotating tokens -- happens on the server,
which does not exist yet. This module is the tested logic of that half, written so the backend team can wire it behind
`/v1/enroll`, `/v1/security-questions/setup|verify`, `/v1/password-reset` and the admin reset without redesigning the
controls. It has no HTTP, no database, no clock of its own and no environment access: the store, the hasher (which holds the
pepper), the clock, the random-token source and the log are all handed in. Nothing here is wired to a network.

WHAT IT DOES NOT CLAIM. Security questions are weak authentication: an answer can be guessed or found by anyone who knows the
participant. Hashing the answers slowly, throttling and answering identically do not change that. The owner has directed that
the feature come back although Policy P06 and NIST SP 800-63B-4 say it should not; finding N8 is OPEN and no exception is
registered. This module limits the damage; it does not make the feature compliant.

THE CONTROLS (each is pinned by a test in server/tests/test_recovery_core.py).
  - Answers are normalised once (`shared.credential_rules.normalise_answer`) and stored only as peppered Argon2id hashes.
    The questions are handed to the store as text; the store must encrypt them at rest (build_spec: question_text_enc).
  - Verification checks all three answers every time (no early exit) and a single yes/no comes out; which answer was wrong
    is never reported. An unknown email, a participant with no questions and a wrong answer return the SAME result and cost
    the same time (a decoy verification), so the endpoint cannot be used to find out who is enrolled.
  - Failed tries are counted per email (a keyed hash of it, whether or not the account exists) and answered with a cooldown that
    doubles per exhausted round and is capped at 24 h (lockouts.py). Nothing is permanent (N11). A refused try is not counted.
  - A successful check issues a reset grant: 256 random bits, valid 10 minutes, usable once, stored only as a SHA-256 of it. A
    newer grant replaces an older one. The grant is not an authentication token: it can do one thing, set a new password.
  - Setting the password applies the same rules as the client (`password_problem`, including "does not contain your name or
    email"), hashes it with the same hasher, bumps the account's `token_epoch` (the API layer rejects tokens issued under an
    earlier epoch, which ends every session and ingest token), burns the grant and clears the throttle. A weak password does
    not burn the grant, but five weak tries do.
  - The log callback receives event names and the pseudonymous participant id only: never an answer, a password, a grant, the
    pepper, an email or a hash. Result objects hide the grant from `repr`, so logging a result cannot leak it.
"""

import hashlib
import secrets
import time
from dataclasses import dataclass, field, replace

from shared import credential_rules as CR

from . import lockouts

GRANT_TTL_S = 10 * 60
GRANT_BYTES = 32
MAX_WEAK_PASSWORD_TRIES = 5
ANSWER_COUNT = CR.QUESTION_COUNT

# Setup outcomes
SETUP_OK = "ok"
SETUP_INVALID = "invalid"
SETUP_ALREADY_SET = "already_set"
SETUP_NO_ACCOUNT = "no_account"
# Reset outcomes
RESET_OK = "ok"
RESET_INVALID_GRANT = "invalid_grant"      # unknown, expired, used or replaced: one code, so nothing is revealed
RESET_WEAK_PASSWORD = "weak_password"


@dataclass
class Account:
    participant_id: str          # a random pseudonymous id (P03), never derived from the email
    email_key: str               # CredentialHasher.lookup_key(email)
    password_hash: str
    full_name: str = ""          # kept by the identity store; here only to check "the password contains your name"
    email: str = ""
    token_epoch: int = 0


@dataclass
class AnswerSet:
    participant_id: str
    questions: list              # text; the store encrypts it at rest
    answer_hashes: list          # three Argon2id encodings


@dataclass
class ResetGrant:
    participant_id: str
    token_hash: str              # SHA-256 hex of the grant token; the token itself is never stored
    expires_at: float
    used: bool = False
    weak_tries: int = 0


@dataclass(frozen=True)
class SetupResult:
    code: str
    question_problems: tuple = ()
    answer_problems: tuple = ()


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    grant: str = field(default=None, repr=False)      # hidden from repr on purpose
    retry_after_s: int = 0


@dataclass(frozen=True)
class ResetResult:
    code: str
    problem: str = ""


class RecoveryService:
    # Takes the store (see memory_store.MemoryRecoveryStore for the interface), a CredentialHasher, and optionally a clock
    # returning seconds, a function making a random token string from a byte count, and a log function taking one string.
    def __init__(self, store, hasher, clock=time.time, token_source=secrets.token_urlsafe, log=None):
        self._store = store
        self._hasher = hasher
        self._clock = clock
        self._token_source = token_source
        self._log = log or (lambda _event: None)

    # Takes a hasher-independent email; returns the key accounts and throttles are found by.
    def email_key(self, email):
        return self._hasher.lookup_key(email)

    # ------------------------------------------------------------------------------------------------------- set up
    # Takes the participant id and three questions with three answers (as the client sends them at enrollment). Returns a
    # SetupResult: OK after storing three hashes; INVALID with per-field problem codes (never an answer); ALREADY_SET when
    # the participant has questions on file (only an admin reset clears them); NO_ACCOUNT when the id is unknown.
    def setup_questions(self, participant_id, questions, answers):
        account = self._store.get_account(participant_id)
        if account is None:
            return SetupResult(SETUP_NO_ACCOUNT)
        if self._store.get_answer_set(participant_id) is not None:
            return SetupResult(SETUP_ALREADY_SET)
        if len(questions) != ANSWER_COUNT or len(answers) != ANSWER_COUNT:
            return SetupResult(SETUP_INVALID)
        q_problems, a_problems = CR.recovery_problems(list(questions), list(answers), "", account.full_name, account.email)
        if any(q_problems) or any(a_problems):
            self._log("recovery.setup_refused")
            return SetupResult(SETUP_INVALID, tuple(q_problems), tuple(a_problems))
        hashes = [self._hasher.hash_answer(a) for a in answers]
        self._store.put_answer_set(AnswerSet(participant_id, [q.strip() for q in questions], hashes))
        self._log("recovery.setup_ok")
        return SetupResult(SETUP_OK)

    # ------------------------------------------------------------------------------------------------------ verify
    # Takes an email and the answers given. Returns a VerifyResult: ok with a one-use reset grant, or not ok -- the same
    # object for every kind of failure, with `retry_after_s` set only while a cooldown is running.
    def verify_answers(self, email, answers):
        now = self._clock()
        key = self.email_key(email)
        state = lockouts.current(self._store.get_throttle(key), now)
        wait = lockouts.retry_after(state, now)
        if wait:
            self._log("recovery.refused_cooling_down")
            return VerifyResult(False, None, wait)
        account = self._store.get_account_by_email_key(key)
        answer_set = self._store.get_answer_set(account.participant_id) if account else None
        usable = (
            answer_set is not None and isinstance(answers, (list, tuple)) and len(answers) == ANSWER_COUNT
            and len(answer_set.answer_hashes) == ANSWER_COUNT
        )
        if not usable:
            for _ in range(ANSWER_COUNT):
                self._hasher.spend_time()
            return self._failure(key, state, now)
        results = [self._hasher.verify_answer(stored, given if isinstance(given, str) else "")
                   for stored, given in zip(answer_set.answer_hashes, answers)]
        if not all(results):
            return self._failure(key, state, now)
        self._upgrade_hashes(answer_set, answers)
        self._store.put_throttle(key, lockouts.record_success())
        self._log("recovery.verified")
        return VerifyResult(True, self._issue_grant(account.participant_id, now), 0)

    # Records one wrong try; returns the generic failure (with the cooldown, if this try spent the round).
    def _failure(self, key, state, now):
        new_state = lockouts.record_failure(state, now)
        self._store.put_throttle(key, new_state)
        self._log("recovery.failed")
        return VerifyResult(False, None, lockouts.retry_after(new_state, now))

    # Re-hashes answers whose stored parameters are weaker than the current ones; they were just proven correct.
    def _upgrade_hashes(self, answer_set, answers):
        if not any(self._hasher.needs_rehash(h) for h in answer_set.answer_hashes):
            return
        fresh = [self._hasher.hash_answer(a) for a in answers]
        self._store.put_answer_set(replace(answer_set, answer_hashes=fresh))
        self._log("recovery.hashes_upgraded")

    # Takes a participant id and the time; returns a new grant token and stores its hash, replacing any earlier grant.
    def _issue_grant(self, participant_id, now):
        token = self._token_source(GRANT_BYTES)
        self._store.put_grant(ResetGrant(participant_id, _digest(token), now + GRANT_TTL_S))
        return token

    # ------------------------------------------------------------------------------------------------------- reset
    # Takes a grant token and the new password. Returns a ResetResult: OK (password changed, sessions ended, grant burned,
    # throttle cleared), RESET_INVALID_GRANT for any unusable grant, or RESET_WEAK_PASSWORD with the problem code.
    def reset_password(self, grant_token, new_password):
        now = self._clock()
        grant = self._store.get_grant(_digest(grant_token)) if isinstance(grant_token, str) and grant_token else None
        if grant is None or grant.used or now >= grant.expires_at:
            self._log("recovery.reset_refused")
            return ResetResult(RESET_INVALID_GRANT)
        account = self._store.get_account(grant.participant_id)
        if account is None:
            return ResetResult(RESET_INVALID_GRANT)
        problem = CR.password_problem(new_password if isinstance(new_password, str) else "", account.full_name, account.email)
        if problem:
            grant.weak_tries += 1
            if grant.weak_tries >= MAX_WEAK_PASSWORD_TRIES:
                grant.used = True
            self._store.put_grant(grant)
            self._log("recovery.weak_password")
            return ResetResult(RESET_WEAK_PASSWORD, problem)
        self._store.update_password(account.participant_id, self._hasher.hash_password(new_password))
        grant.used = True
        self._store.put_grant(grant)
        self._store.put_throttle(account.email_key, lockouts.record_success())
        self._log("recovery.password_reset")
        return ResetResult(RESET_OK)

    # ------------------------------------------------------------------------------------------------------- admin
    # Takes a participant id, the acting administrator and an audit function taking (action, actor, participant id).
    # Deletes the participant's questions, clears the throttle and burns any grant, and writes the audit row first.
    # Returns True when something was deleted. (The only way to set new questions; replaces the old "hard lock" release.)
    def admin_reset_questions(self, participant_id, actor, audit):
        account = self._store.get_account(participant_id)
        if account is None or self._store.get_answer_set(participant_id) is None:
            return False
        audit("reset_security_questions", actor, participant_id)
        self._store.delete_answer_set(participant_id)
        self._store.delete_grants(participant_id)
        self._store.put_throttle(account.email_key, lockouts.record_success())
        self._log("recovery.admin_reset")
        return True


# Takes a grant token; returns its SHA-256 hex digest (the only form in which a grant is stored).
def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest() if isinstance(token, str) else ""
