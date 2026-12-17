"""The launch router: chooses the first screen at launch, and nothing else.

`.claude/phase3/UX_USER_JOURNEYS.md` §2.3–§2.4 (r4/r5). It runs once per launch (and from the
defensive H-4 action). It never runs after Back, Continue or Try again inside a flow: flows own
their own transitions, and `authorize_home()` is the only way into Home.

Order matters and is the table's order: R0 and R1 come before R2 (an account must exist before an
invalid agreement can mean re-consent), and R2 comes before R2b (an invalid agreement always means
step 1, whatever P2 says). R5m acts only on a VERIFIED "on": "can't tell", "off" and "off in Windows
settings" never trigger it, so an unreadable registry cannot produce a question at every launch.
"""

from .. import consent_gate
from ..platform import autostart

R0_ENROLLMENT_RECOVERY = "R0"   # M1 absent, P1 present
R1_ONBOARDING_START = "R1"      # M1 absent, P1 absent
R2_RECONSENT_STEP1 = "R2"       # M1, agreement not valid
R2B_RECONSENT_STEP2 = "R2b"     # M1, agreement valid, P2 present
R3_ONBOARDING_SIGNIN = "R3"     # ... M4 absent, M3 absent -> screen 8
R4_ONBOARDING_SESSIONS = "R4"   # ... M4 absent, M3 present -> screen 9
R5M_SIGNIN_QUESTION = "R5m"     # ... M4, no decision, Windows verified on -> SI-F
R5_HOME = "R5"                  # ... M4 -> Home, through authorize_home()

SETUP_ROUTES = (
    R0_ENROLLMENT_RECOVERY, R1_ONBOARDING_START, R2_RECONSENT_STEP1, R2B_RECONSENT_STEP2,
    R3_ONBOARDING_SIGNIN, R4_ONBOARDING_SESSIONS, R5M_SIGNIN_QUESTION,
)


class RouterError(Exception):
    """A state the router must never be asked about (main.py refuses it before any window)."""


# Chooses the first screen. Takes the SetupFacts and a zero-argument callable returning the live
# Windows state (autostart.EFFECTIVE_*), which is called only when R5m has to be decided; returns
# one of the route constants above.
def route_launch(facts, windows_state):
    if facts.agreement == consent_gate.INSTALL_UNVERIFIABLE:
        # main.py exits with an OS box before the buffer is opened for this case (REQ, D9).
        raise RouterError("the installation cannot be verified; no window may be shown")
    if not facts.account:
        return R0_ENROLLMENT_RECOVERY if facts.enrollment_pending else R1_ONBOARDING_START
    if not facts.agreement_valid:
        return R2_RECONSENT_STEP1
    if facts.reconsent_pending:
        return R2B_RECONSENT_STEP2
    if not facts.setup_finished:
        return R4_ONBOARDING_SESSIONS if facts.signin_choice else R3_ONBOARDING_SIGNIN
    if facts.no_visible_launch_decision and _windows_verified_on(windows_state):
        return R5M_SIGNIN_QUESTION
    return R5_HOME


def _windows_verified_on(windows_state):
    try:
        return windows_state() == autostart.EFFECTIVE_ENABLED
    except Exception:  # noqa: BLE001 - an unreadable state is "can't tell", never "on" (§2.3)
        return False
