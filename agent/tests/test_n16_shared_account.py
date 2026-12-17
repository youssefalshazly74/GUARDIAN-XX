"""Project tests: the shared-account notice (security remediation 2026-10-21; finding N16; Policy P04 "It SHALL also
state that anyone else using the account during a session is recorded, and advise using a separate Windows
account."). The information sheet itself is the study team's; this pins the draft agreement's part, and that the
draft's banner and unapproved status did not change with it (handoff conflict C8).
"""

from agent.src import consent_gate
from agent.src.agreement_draft import CONSENT_TEXT, DRAFT_LABEL

LOWER = CONSENT_TEXT.lower().replace("’", "'")


def test_the_agreement_says_others_using_the_account_are_recorded():
    assert "measures everyone who uses this windows account while a session is running" in LOWER
    assert "their typing and mouse use are saved as yours" in LOWER


def test_the_agreement_advises_a_separate_windows_account():
    assert "use a separate windows account for guardianx" in LOWER


def test_the_banner_and_the_draft_status_are_unchanged():
    assert CONSENT_TEXT.startswith("ILLUSTRATIVE DEVELOPMENT DRAFT — NOT APPROVED FOR REAL PARTICIPANTS\n")
    assert DRAFT_LABEL == "Draft — not approved for study use"


def test_the_text_change_came_with_a_version_change_ag5():
    assert consent_gate.CONSENT_VERSION == "2026-10-23.v7"
    assert f"Document Version: {consent_gate.CONSENT_VERSION}" in CONSENT_TEXT
