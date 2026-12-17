"""The stored setup facts M1–M4 and the flow-pending markers P1 and P2.

Defined in `.claude/phase3/UX_USER_JOURNEYS.md` §2.1–§2.2. Every value is read from the buffer's
`client_state` at the moment it is needed; nothing here is cached, because the launch router and
`authorize_home()` must judge the facts as they are now, not as they were when a window opened.

A marker is cleared by writing the empty string (sqlite_store keeps its API), so "present" always
means "non-empty".
"""

from dataclasses import dataclass

from .. import consent_gate

# M1 is `enrollment` (store.is_enrolled()); M2 is the consent gate's three keys.
SIGNIN_CHOICE_KEY = "signin_window_choice"        # M3: on / off / unchanged
SIGNIN_CHOICE_AT_KEY = "signin_window_choice_at"
SETUP_FINISHED_KEY = "onboarding_completed"       # M4: "1" when setup is finished
ENROLLMENT_ATTEMPT_KEY = "enrollment_attempt"     # P1: client kind + UTC start; no personal data
RECONSENT_PENDING_KEY = "reconsent_pending"       # P2: the cause that started this re-consent

SIGNIN_UNCHANGED = "unchanged"


@dataclass(frozen=True)
class SetupFacts:
    account: bool              # M1
    agreement: str             # consent_gate.evaluate() outcome; only VALID is M2
    signin_choice: str         # M3, "" when absent
    setup_finished: bool       # M4
    enrollment_pending: bool   # P1 present (only meaningful while M1 is absent)
    reconsent_pending: str     # P2 cause, "" when absent

    @property
    def agreement_valid(self):
        return self.agreement == consent_gate.VALID

    # The predicate of authorize_home() (§2.2 "Home-authorized"): M1, a valid agreement, M4, no P2.
    @property
    def home_authorized(self):
        return (self.account and self.agreement_valid and self.setup_finished
                and not self.reconsent_pending)

    # §2.2: M3 absent or `unchanged` means no visible-launch decision has been recorded.
    @property
    def no_visible_launch_decision(self):
        return self.signin_choice in ("", SIGNIN_UNCHANGED)


def _text(store, key):
    value = store.get_client_state(key)
    return "" if value is None else str(value)


# Reads every fact from the buffer. Takes the store and this installation's id (as main.py
# established it, possibly None); returns a SetupFacts.
def read_facts(store, install_id):
    return SetupFacts(
        account=bool(store.is_enrolled()),
        agreement=consent_gate.evaluate(store, current_install_id=install_id),
        signin_choice=_text(store, SIGNIN_CHOICE_KEY),
        setup_finished=_text(store, SETUP_FINISHED_KEY) == "1",
        enrollment_pending=_text(store, ENROLLMENT_ATTEMPT_KEY) != "",
        reconsent_pending=_text(store, RECONSENT_PENDING_KEY),
    )
