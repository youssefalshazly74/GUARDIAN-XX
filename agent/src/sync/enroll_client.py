"""Enrollment client boundary and development stub (Decisions 1, 3).

Phase 2 uses a local dev stub; full network enrollment with signed JWT tokens
and Credential Manager storage is deferred to Phase 3.

NO token (fake or real) is written to Windows Credential Manager, DPAPI, or disk
during Phase 2. Only the client_state flag (enrollment=dev-stub) is stored.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
import hashlib
import uuid

# The kind recorded in P1 (`enrollment_attempt`) and in M1 (`enrollment`) for this client.
DEV_STUB_KIND = "dev-stub"


# The stable identity of one installation's enrollment attempt (EN-6; journeys §2.8): device id +
# installation id, DERIVED and never stored, so it is the same across retries and restarts. It is
# a PROPOSED addition to the build_spec §05 /v1/enroll contract, not a server capability: nothing
# relies on a server honouring it (UXD-30).
# Takes the device id and the installation id; returns a hex string.
def derive_idempotency_key(device_id, install_id):
    material = f"{device_id or ''}|{install_id or ''}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


@dataclass
class EnrollmentResult:
    status: str
    participant_id: str
    device_id: str
    mode: str
    enrolled_at: str


class EnrollmentClient(ABC):
    """Abstract interface for participant enrollment.

    `kind` is what P1 and M1 record. `effects_outside_this_computer` says whether a call can create
    anything anywhere else; only a client for which it is False may treat a failure as definite
    ("nothing was created", journeys §2.8). A client that contacts a server is not buildable until
    UXD-30 is resolved.
    """

    kind = "unknown"
    effects_outside_this_computer = True

    @abstractmethod
    def enroll(self, payload: dict) -> EnrollmentResult:
        """Enrolls the participant. Takes payload dict; returns EnrollmentResult."""
        pass


class DevStubEnrollmentClient(EnrollmentClient):
    """Phase 2 in-memory development stub (Decisions 1, 3).

    Phase 4 Stage 4.2: the payload carries `full_name` (D1) and the derived `idempotency_key`. The
    stub makes no network call and discards its id, so a call has NO effect outside this computer
    (`effects_outside_this_computer = False`): with M1 absent no account exists anywhere.

    Dated Note (2026-09-15 per Decision 3):
    In production Phase 3, participant IDs are minted strictly by the study server
    at POST /v1/enroll. For Phase 2 local development and UI testing, this stub generates
    a pseudonymous server-style ID in memory. No network calls are made, and no credentials
    are saved to disk or Windows Credential Manager.
    """

    kind = DEV_STUB_KIND
    effects_outside_this_computer = False

    def enroll(self, payload: dict) -> EnrollmentResult:
        device_id = payload.get("device_id", "unknown-device")
        # Generate pseudonymous server-style ID
        participant_id = f"P-DEV-{uuid.uuid4().hex[:8].upper()}"
        now_iso = datetime.now().isoformat(timespec="seconds")

        return EnrollmentResult(
            status="enrolled",
            participant_id=participant_id,
            device_id=device_id,
            mode=DEV_STUB_KIND,
            enrolled_at=now_iso,
        )
