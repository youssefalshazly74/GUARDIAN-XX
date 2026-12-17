"""Argon2id hashing of passwords and recovery answers -- REFERENCE CORE, not a running server (owner directive 2026-10-23).

Policy P06 asks for Argon2id with a unique salt and a server-side pepper held outside the database. This module is the one
place that turns a password or an answer into a stored hash and back into a yes/no. It performs no I/O, reads no
environment variable and never opens `.env`: the pepper is handed in by the caller, who gets it from the secrets manager or
the OS key store (P08). It never logs, and an exception message never contains the secret it was given.

How a secret is hashed.
  1. The text is normalised with the shared rules: a password with `shared.credential_rules.normalise_password` (NFKC),
     an answer with `normalise_answer` (NFKC, casefold, whitespace removed). Hashing the raw text, or normalising
     differently on the way in and on the way out, would make a correct secret fail.
  2. The normalised text is run through HMAC-SHA256 keyed with the pepper, with a one-word label ("password" or "answer")
     so that a stored password hash can never be accepted as an answer hash, or the reverse. The hex digest (always 64
     ASCII characters) is what Argon2id receives, so the slow hash never sees a secret of unbounded length.
  3. Argon2id adds its own random 16-byte salt and records its parameters inside the encoded hash, so parameters can be
     raised later and old hashes are upgraded the next time their owner proves the secret (`needs_rehash`).
The default parameters are argon2-cffi's: time 3, memory 64 MiB, parallelism 4, Argon2id -- RFC 9106's "low-memory" profile.

Failure behaviour. A stored value that is not a string, is not an Argon2 encoding or cannot be parsed fails CLOSED: the
check returns False, the caller may log "unreadable record" (never the value), and nothing raises. A pepper shorter than 32
bytes is refused when the object is built. Pepper rotation needs a re-hash plan (the hashes cannot be re-derived without the
secrets); that is a backend decision recorded in BACKEND_SECURITY_REQUIREMENTS.md.
"""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from shared import credential_rules as CR

PEPPER_MIN_BYTES = 32
KIND_PASSWORD = "password"
KIND_ANSWER = "answer"
KIND_LOOKUP = "lookup"


class CredentialError(Exception):
    """Raised for a programming or configuration error (a bad pepper, an empty secret). Never carries the secret."""


# The production hasher: argon2-cffi's defaults (RFC 9106 low-memory profile, Argon2id). Returns a PasswordHasher.
def default_hasher():
    return PasswordHasher()


class CredentialHasher:
    # Takes the pepper (bytes, at least 32, never stored with the hashes) and, for tests, a cheaper PasswordHasher.
    def __init__(self, pepper, hasher=None):
        if not isinstance(pepper, (bytes, bytearray)) or len(pepper) < PEPPER_MIN_BYTES:
            raise CredentialError(f"the pepper must be at least {PEPPER_MIN_BYTES} bytes")
        self._pepper = bytes(pepper)
        self._hasher = hasher or default_hasher()
        # A hash of a throw-away random secret, used to spend the same time on an unknown account as on a known one.
        self._decoy = self._hasher.hash(self._prehash(KIND_ANSWER, secrets.token_hex(16)))

    # Takes a label and normalised text; returns the HMAC-SHA256 hex digest Argon2id will receive.
    def _prehash(self, kind, text):
        return hmac.new(self._pepper, kind.encode("ascii") + b"\x00" + text.encode("utf-8"), hashlib.sha256).hexdigest()

    # Takes a label and the normalised text; returns the encoded Argon2id hash. Refuses an empty secret.
    def _hash(self, kind, normalised):
        if not normalised:
            raise CredentialError("an empty secret cannot be hashed")
        return self._hasher.hash(self._prehash(kind, normalised))

    # Takes a label, the stored encoding and the normalised candidate; returns True only for an exact match.
    def _verify(self, kind, stored, normalised):
        if not isinstance(stored, str) or not normalised:
            return False
        try:
            return bool(self._hasher.verify(stored, self._prehash(kind, normalised)))
        except (VerificationError, InvalidHashError):
            return False

    def hash_password(self, password):
        return self._hash(KIND_PASSWORD, CR.normalise_password(password))

    def verify_password(self, stored, password):
        return self._verify(KIND_PASSWORD, stored, CR.normalise_password(password))

    def hash_answer(self, answer):
        return self._hash(KIND_ANSWER, CR.normalise_answer(answer))

    def verify_answer(self, stored, answer):
        return self._verify(KIND_ANSWER, stored, CR.normalise_answer(answer))

    # Takes a stored encoding; returns True when it was made with weaker parameters than this hasher uses (or cannot be
    # read), so the caller can store a fresh hash after the secret was just proven.
    def needs_rehash(self, stored):
        if not isinstance(stored, str):
            return True
        try:
            return bool(self._hasher.check_needs_rehash(stored))
        except (InvalidHashError, TypeError):
            return True

    # Spends the time of one verification on a decoy; returns False. Used for an account that does not exist.
    def spend_time(self):
        self._verify(KIND_ANSWER, self._decoy, "decoy-that-never-matches")
        return False

    # Takes text such as an email address; returns a keyed, non-reversible lookup key (hex). Lets accounts and throttles
    # be found without storing or comparing the text itself.
    def lookup_key(self, text):
        return self._prehash(KIND_LOOKUP, CR.normalise_answer(text))
