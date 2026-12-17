"""Readable, traceable identifiers for sessions and their minutes (owner decision 2026-12-03, option A).

Until 2026-12-03 a session was "PHASE2-LOCAL-DEV-SESSION-<unix seconds>-<6 hex>" and every saved minute (epoch) had a
random UUID4 as its batch_id. Neither could be read or traced by a person looking at the database. Now:

    session_id   S-2026-12-03-17-37-50-c0ffee12        S - the session's start (local date and time, to the second)
                                                       - 8 random hex characters
    batch_id     S-2026-12-03-17-37-50-c0ffee12-M003   the session id - M + the minute's number in that session

So a minute's batch_id says which session it belongs to, when that session started and which minute it is.

What did NOT change: the columns, their types and every time value (still milliseconds); existing rows keep the ids
they were saved with (nothing is rewritten). Both ids remain opaque TEXT keys to the program; nothing parses them.

Uniqueness, which matters because batch_id is the upload idempotency key (Build Spec §04): the session id joins a
one-second start time with 32 random bits (more than the 24 of the old format), and the minute number is taken by
the store as the next free number in that session (sqlite_store.SqliteEpochStore.insert_epoch), so it cannot repeat
within a session, also not after a restart or a rejected minute. batch_id is also the epochs PRIMARY KEY.

The local start time is the same instant as local_sessions.started_at_ms (both come from the controller's one clock
reading); the id shows it in this computer's local time, the column keeps the exact UTC milliseconds.
"""

import datetime
import secrets

SESSION_PREFIX = "S"
MINUTE_PREFIX = "M"


# The local date-time of a wall-clock millisecond value, or now when it is None or cannot be represented (a test
# clock near 1970 in a zone west of UTC makes Windows' localtime raise). Returns a datetime.
def _local_time(wall_ms):
    if wall_ms is not None:
        try:
            return datetime.datetime.fromtimestamp(wall_ms / 1000.0)
        except (OSError, OverflowError, ValueError):
            pass
    return datetime.datetime.now()


# A new session id. Takes the session's start as wall-clock milliseconds (None = now) and, for tests, the random part;
# returns "S-YYYY-MM-DD-HH-MM-SS-xxxxxxxx".
def new_session_id(started_at_ms=None, token=None):
    when = _local_time(started_at_ms)
    token = token if token is not None else secrets.token_hex(4)
    return f"{SESSION_PREFIX}-{when:%Y-%m-%d-%H-%M-%S}-{token}"


# The batch id of a session's minute. Takes the session id (any text) and the minute's number (1 = first);
# returns "<session id>-M001". Three digits, more after minute 999.
def batch_id_for(session_id, minute_no):
    return f"{session_id}-{MINUTE_PREFIX}{int(minute_no):03d}"
