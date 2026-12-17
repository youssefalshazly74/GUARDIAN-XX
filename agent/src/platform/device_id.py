"""Device identifier (Build Spec §02, Decision 4) — random since 2026-10-21 (finding N12, Policy P03).

Until Build 4 this module hashed the Windows MachineGuid (falling back to the MAC address through
`uuid.getnode()`) with a salt compiled into the program, so the identifier could be linked back to the
machine by anyone holding the program. Policy P03: "Pseudonymous IDs, including device IDs, SHALL be
random. They SHALL NOT be derived from hardware identifiers." Nothing here reads the registry, the
MAC address or any other hardware property.

The identifier is 64 lower-case hex characters (256 random bits from `secrets`), the same shape the
old one had, so the `local_sessions.device_id` column and the enrollment payload are unchanged.

Persistence is consent-gated. `load(store)` only reads; `new()` makes a value in memory. A value is
written (`persist_if_absent`) only where the agent is already allowed to write participant facts:
when enrollment is saved together with a valid agreement, and when a session starts (which itself
requires valid consent). So a launch that never gets past setup writes nothing (Directive Phase 2
step 4; `test_close_before_submit_invariants`). A reinstall that keeps the buffer keeps the identifier;
a new buffer gets a new one, which is what makes the identifier renewable.
"""

import re
import secrets

DEVICE_ID_KEY = "device_id"
_SHAPE = re.compile(r"^[0-9a-f]{64}$")


# A fresh random identifier. Takes nothing; returns 64 hex characters.
def new():
    return secrets.token_hex(32)


# True for a value of the identifier's shape. Takes anything; returns a bool.
def is_valid(value):
    return isinstance(value, str) and bool(_SHAPE.match(value))


# Reads the stored identifier. Takes the store (or None); returns it, or None when absent or malformed.
# Never writes.
def load(store):
    if store is None:
        return None
    try:
        value = store.get_client_state(DEVICE_ID_KEY)
    except Exception:  # noqa: BLE001 - an unreadable value is treated as absent; nothing is written here
        return None
    return value if is_valid(value) else None


# Stores the identifier unless one is stored already. Takes the store and the in-memory value;
# returns the identifier that is now in force (the stored one wins). Call only where writing
# participant facts is already permitted (see the module docstring).
def persist_if_absent(store, value):
    existing = load(store)
    if existing is not None:
        return existing
    if store is not None and is_valid(value):
        store.set_client_state(DEVICE_ID_KEY, value)
    return value
