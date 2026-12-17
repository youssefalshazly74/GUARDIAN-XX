"""Throttling of repeated failed recovery attempts -- REFERENCE CORE (owner directive 2026-10-23).

The 2026-09 design hard-locked a participant after a second exhausted round, and only a Super Admin could release it
(build_spec section 04). Finding N11 and Policy P06 ("no permanent lock-out") forbid that: a lock that never expires is a
denial-of-service weapon for anyone who knows an email address. This module replaces it with a cooldown that doubles each
exhausted round, is capped, and fades when the attempts stop. Pure functions over a small immutable state; no clock of its
own (the caller passes `now`, in seconds), no storage, no logging.

  - After MAX_ATTEMPTS wrong tries in a round the key is blocked for BASE_COOLDOWN_S; each further exhausted round doubles
    the wait, up to MAX_COOLDOWN_S (24 hours). While blocked, an attempt is refused WITHOUT being checked and WITHOUT
    being counted, so a correct answer during a cooldown is also refused (an attacker who guesses right must not win by
    timing) and a victim is not pushed further out by an attacker's refused tries.
  - After FORGET_AFTER_S (24 hours) without a failure the state is forgotten, so the escalation fades.
  - A success clears the state.
Nothing here is permanent: at no point is a key blocked for longer than MAX_COOLDOWN_S. An attacker who keeps trying after every
cooldown can keep a victim's RECOVERY blocked (not their sign-in); the API layer's per-address limiter and monitoring are the
answer to that, and BACKEND_SECURITY_REQUIREMENTS.md says so.
"""

import math
from dataclasses import dataclass, replace

MAX_ATTEMPTS = 5                 # wrong tries per round (CHALLENGE_MAX_ATTEMPTS in build_spec section 07)
BASE_COOLDOWN_S = 15 * 60        # CHALLENGE_COOLDOWN_MINUTES = 15
MAX_COOLDOWN_S = 24 * 60 * 60
FORGET_AFTER_S = 24 * 60 * 60


@dataclass(frozen=True)
class ThrottleState:
    failures: int = 0            # wrong tries in the current round
    rounds: int = 0              # exhausted rounds so far
    cooldown_until: float = 0.0  # seconds; 0 when not blocked
    last_failure: float = 0.0


FRESH = ThrottleState()


# Takes a state (or None) and the current time; returns the state to use: the stored one, or a fresh one when nothing was
# recorded or the last failure is older than FORGET_AFTER_S (and the cooldown, if any, is over).
def current(state, now):
    if state is None:
        return FRESH
    if now >= state.cooldown_until and (state.failures or state.rounds) and now - state.last_failure > FORGET_AFTER_S:
        return FRESH
    return state


# Takes a state and the current time; returns the seconds (rounded up) until another attempt is allowed, 0 if allowed now.
def retry_after(state, now):
    state = current(state, now)
    return max(0, math.ceil(state.cooldown_until - now)) if now < state.cooldown_until else 0


# Takes a state and the current time after one wrong try; returns the new state, with a cooldown when the round is spent.
def record_failure(state, now):
    state = current(state, now)
    failures = state.failures + 1
    if failures < MAX_ATTEMPTS:
        return replace(state, failures=failures, last_failure=now)
    rounds = state.rounds + 1
    wait = min(BASE_COOLDOWN_S * (2 ** (rounds - 1)), MAX_COOLDOWN_S)
    return ThrottleState(failures=0, rounds=rounds, cooldown_until=now + wait, last_failure=now)


# Returns the state after a success: nothing remembered.
def record_success():
    return FRESH
