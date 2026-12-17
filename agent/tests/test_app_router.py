"""Stage 4.1: the stored setup facts, the launch router and the Home-entry predicate.

Expected routes are taken from `.claude/phase3/UX_USER_JOURNEYS.md` §2.3 (the launch-router table,
order R0 -> R5) and §2.2 (the Home-authorized predicate), never from running the router:

  R0  M1 absent, P1 present                                   -> enrollment recovery
  R1  M1 absent, P1 absent                                    -> onboarding screen 1
  R2  M1 present, agreement not valid                         -> re-consent step 1
  R2b M1, agreement valid, P2 present                         -> re-consent step 2, resumed
  R3  M1, valid, no P2, M4 absent, M3 absent                  -> onboarding screen 8
  R4  M1, valid, no P2, M4 absent, M3 present                 -> onboarding screen 9
  R5m M1, valid, no P2, M4 present, no visible-launch decision, Windows verified on -> sign-in question
  R5  M1, valid, no P2, M4 present                            -> Home (through authorize_home)

"No visible-launch decision" = M3 absent or `unchanged` (§2.2). R5m acts only on a VERIFIED "on":
"can't tell", "off" and "off in Windows settings" never trigger it (§2.3).
"""

import pytest

from agent.src import consent_gate
from agent.src.app import facts as facts_mod
from agent.src.app import router
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart

INSTALL = "INSTALL-A"


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


def _seed(store, *, m1=False, agreement=None, m3=None, m4=False, p1=None, p2=None):
    if m1:
        store.set_client_state("enrollment", "dev-stub")
    if agreement == "valid":
        consent_gate.record(store, install_id=INSTALL)
    elif agreement == "version_changed":
        consent_gate.record(store, version="2000-01-01.v0", install_id=INSTALL)
    elif agreement == "install_changed":
        consent_gate.record(store, install_id="SOME-OTHER-INSTALL")
    if m3 is not None:
        store.set_client_state(facts_mod.SIGNIN_CHOICE_KEY, m3)
    if m4:
        store.set_client_state(facts_mod.SETUP_FINISHED_KEY, "1")
    if p1 is not None:
        store.set_client_state(facts_mod.ENROLLMENT_ATTEMPT_KEY, p1)
    if p2 is not None:
        store.set_client_state(facts_mod.RECONSENT_PENDING_KEY, p2)


def _never_read():
    raise AssertionError("the Windows state must not be read for this route")


def _route(store, windows=_never_read):
    return router.route_launch(facts_mod.read_facts(store, INSTALL), windows)


# ----------------------------------------------------------------------------- facts

def test_facts_read_every_milestone_and_marker(store):
    _seed(store, m1=True, agreement="valid", m3="on", m4=True, p1="dev-stub 2026-10-12T00:00:00Z", p2="")
    f = facts_mod.read_facts(store, INSTALL)
    assert f.account is True
    assert f.agreement == consent_gate.VALID
    assert f.signin_choice == "on"
    assert f.setup_finished is True
    assert f.enrollment_pending is True
    assert f.reconsent_pending == ""


def test_a_cleared_marker_is_the_empty_string_and_means_absent(store):
    _seed(store, m1=True, agreement="valid", m4=True, p2="")
    f = facts_mod.read_facts(store, INSTALL)
    assert f.reconsent_pending == ""
    assert f.home_authorized is True


@pytest.mark.parametrize(
    "seed, expected",
    [
        (dict(m1=True, agreement="valid", m4=True), True),
        (dict(m1=False, agreement="valid", m4=True), False),            # no account
        (dict(m1=True, agreement=None, m4=True), False),                 # agreement missing
        (dict(m1=True, agreement="version_changed", m4=True), False),    # agreement not valid
        (dict(m1=True, agreement="valid", m4=False), False),             # setup not finished
        (dict(m1=True, agreement="valid", m4=True, p2="version_changed"), False),  # step 2 owed
    ],
)
def test_home_authorized_requires_m1_valid_agreement_m4_and_no_p2(store, seed, expected):
    _seed(store, **seed)
    assert facts_mod.read_facts(store, INSTALL).home_authorized is expected


def test_m4_counts_only_when_it_is_exactly_one(store):
    _seed(store, m1=True, agreement="valid")
    store.set_client_state(facts_mod.SETUP_FINISHED_KEY, "0")
    assert facts_mod.read_facts(store, INSTALL).setup_finished is False


# ----------------------------------------------------------------------------- router

def test_c21_an_empty_store_routes_to_onboarding_screen_one(store):
    assert _route(store) == router.R1_ONBOARDING_START


def test_r0_an_unresolved_enrollment_goes_to_recovery(store):
    _seed(store, p1="dev-stub 2026-10-12T00:00:00Z")
    assert _route(store) == router.R0_ENROLLMENT_RECOVERY


def test_r0_ignores_p1_once_the_account_exists(store):
    _seed(store, m1=True, agreement="valid", m4=True, p1="dev-stub 2026-10-12T00:00:00Z")
    assert _route(store) == router.R5_HOME


@pytest.mark.parametrize("agreement", [None, "version_changed", "install_changed"])
def test_r2_an_account_without_a_valid_agreement_goes_to_reconsent_step_one(store, agreement):
    _seed(store, m1=True, agreement=agreement, m4=True, m3="on")
    assert _route(store) == router.R2_RECONSENT_STEP1


def test_r2_comes_before_r2b_whatever_p2_says(store):
    _seed(store, m1=True, agreement="version_changed", p2="version_changed", m4=True)
    assert _route(store) == router.R2_RECONSENT_STEP1


def test_r2b_step_two_owed_resumes_step_two(store):
    _seed(store, m1=True, agreement="valid", p2="version_changed", m4=True, m3="on")
    assert _route(store) == router.R2B_RECONSENT_STEP2


def test_r3_setup_unfinished_without_a_decision_resumes_at_screen_eight(store):
    _seed(store, m1=True, agreement="valid")
    assert _route(store) == router.R3_ONBOARDING_SIGNIN


@pytest.mark.parametrize("m3", ["on", "off", "unchanged"])
def test_r4_setup_unfinished_with_a_decision_resumes_at_screen_nine(store, m3):
    _seed(store, m1=True, agreement="valid", m3=m3)
    assert _route(store) == router.R4_ONBOARDING_SESSIONS


@pytest.mark.parametrize("m3", [None, "unchanged"])
def test_r5m_no_decision_and_windows_verified_on_asks_once_more(store, m3):
    _seed(store, m1=True, agreement="valid", m4=True, m3=m3)
    assert _route(store, lambda: autostart.EFFECTIVE_ENABLED) == router.R5M_SIGNIN_QUESTION


@pytest.mark.parametrize("windows", [autostart.EFFECTIVE_DISABLED, autostart.EFFECTIVE_UNKNOWN])
def test_r5m_never_fires_on_off_or_cant_tell(store, windows):
    _seed(store, m1=True, agreement="valid", m4=True)
    assert _route(store, lambda: windows) == router.R5_HOME


def test_r5m_never_fires_when_a_decision_is_recorded(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="off")
    assert _route(store) == router.R5_HOME


def test_a_windows_read_that_raises_is_treated_as_cant_tell(store):
    _seed(store, m1=True, agreement="valid", m4=True)

    def broken():
        raise OSError("registry unreadable")

    assert _route(store, broken) == router.R5_HOME


def test_r5_home_for_a_finished_participant_with_a_decision(store):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    assert _route(store) == router.R5_HOME


def test_an_unverifiable_installation_never_reaches_the_router(store):
    _seed(store, m1=True, agreement="valid", m4=True)
    f = facts_mod.read_facts(store, None)
    assert f.agreement == consent_gate.INSTALL_UNVERIFIABLE
    with pytest.raises(router.RouterError):
        router.route_launch(f, _never_read)


def test_every_route_is_a_setup_route_except_home():
    assert router.R5_HOME not in router.SETUP_ROUTES
    assert set(router.SETUP_ROUTES) == {
        router.R0_ENROLLMENT_RECOVERY, router.R1_ONBOARDING_START, router.R2_RECONSENT_STEP1,
        router.R2B_RECONSENT_STEP2, router.R3_ONBOARDING_SIGNIN, router.R4_ONBOARDING_SESSIONS,
        router.R5M_SIGNIN_QUESTION,
    }
