"""Stage 4.2 batch B1: Windows' Startup apps state, the launch router, the enrollment controller.

Every expected value comes from the Phase 3 records, never from running the code:
- `UX_USER_JOURNEYS.md` §2.1 (facts M1–M4, P1, P2), §2.3 (router table R0…R5), §2.5 (setup
  transitions and save failures), §2.6 (the sign-in control: no-write and M3 rules), §2.7
  (re-consent: P2 BEFORE the agreement), §2.8 (enrollment outcomes), §2.9/§2.10 (Windows state =
  on / off / off in Windows settings / can't tell; R5m only on a verified "on").
- `UX_INTERACTION_MODEL.md` §3.2–§3.3 (operation order, outcomes, single-flight Confirm).
- `UX_REQUIREMENTS_TRACEABILITY.md` C1, C6, C8, C9, C12, C13, C21–C23, C27–C31, C33, C34.
- UXD-25 / SI-14: StartupApproved is read, never written; HKLM is never touched.
"""

import threading

import pytest

from agent.src import consent_gate
from agent.src import enrollment_controller as ec
from agent.src.app import facts as F
from agent.src.app import router
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.sync import enroll_client
from agent.src.ui import notify
from agent.tests.stage42_helpers import CountingClient, FailingStore

INSTALL = "INSTALL-A"
DEVICE = "DEVICE-1"
SECRET_PASSWORD = "Sesame#2026x-open"      # 17 characters: 15 or more, a number and a symbol (D3 restored 2026-10-23)
SECRET_ANSWERS = ["MrsNadiaSecret", "ElNasrSecret", "FluffySecret"]

ENABLED_BYTES = bytes([0x02] + [0] * 11)
DISABLED_BYTES = bytes([0x03] + [0] * 11)


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


@pytest.fixture
def log_lines(monkeypatch):
    lines = []
    monkeypatch.setattr(notify, "log", lambda m: lines.append(m))
    return lines


def _controller(store, client=None):
    c = ec.EnrollmentController(store, INSTALL, DEVICE, client=client or CountingClient(store),
                                clock=lambda: "2026-10-14T10:00:00+00:00")
    d = c.draft
    d.full_name, d.age, d.work_field, d.email = "Amira Hassan", "24", "accounting_audit_tax", "a@example.com"
    d.password = d.confirm_password = SECRET_PASSWORD
    d.questions = ["Q one?", "Q two?", "Q three?"]
    d.answers = list(SECRET_ANSWERS)
    d.agreed, d.agreed_version = True, consent_gate.CONSENT_VERSION
    return c


def _get(store, key):
    v = store.get_client_state(key)
    return "" if v is None else v


# ============================================================ carry-forward A: StartupApproved

class _Unreadable(dict):
    def __contains__(self, key):
        raise PermissionError("access denied")


@pytest.mark.parametrize("run, approved, expected", [
    ({}, {}, autostart.EFFECTIVE_DISABLED),                                        # no Run value: off
    ({}, {autostart.APP_NAME: DISABLED_BYTES}, autostart.EFFECTIVE_DISABLED),      # still off
    ({autostart.APP_NAME: "cmd"}, {}, autostart.EFFECTIVE_ENABLED),                # no record: on
    ({autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: ENABLED_BYTES}, autostart.EFFECTIVE_ENABLED),
    ({autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: DISABLED_BYTES}, autostart.EFFECTIVE_DISABLED_IN_WINDOWS),
    ({autostart.APP_NAME: "cmd"}, _Unreadable(), autostart.EFFECTIVE_UNKNOWN),     # can't tell
    ({autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: b""}, autostart.EFFECTIVE_UNKNOWN),
    ({autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: bytes([0x09] + [0] * 11)}, autostart.EFFECTIVE_UNKNOWN),
    ({autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: "enabled"}, autostart.EFFECTIVE_UNKNOWN),
])
def test_windows_state_combines_run_and_startup_approved(run, approved, expected):
    autostart.set_registry_override(run, startup_approved=approved)
    assert autostart.effective_autostart_state() == expected


def test_off_in_windows_settings_is_never_reported_as_on():
    autostart.set_registry_override({autostart.APP_NAME: "cmd"},
                                    startup_approved={autostart.APP_NAME: DISABLED_BYTES})
    assert autostart.is_autostart_enabled() is False
    assert autostart.effective_autostart_state() != autostart.EFFECTIVE_ENABLED


def test_the_conftest_override_keeps_both_keys_fake_in_every_test():
    # isolate_test_home set the Run override; StartupApproved must be faked with it, never real.
    assert autostart._REG_OVERRIDE is not None
    assert autostart._APPROVED_OVERRIDE == {}
    autostart.set_registry_override(None)
    assert autostart._APPROVED_OVERRIDE is None          # both restored together
    autostart.set_registry_override({})
    assert autostart._APPROVED_OVERRIDE == {}


@pytest.mark.parametrize("enable", [True, False])
def test_writes_never_touch_startup_approved(enable):
    approved = {autostart.APP_NAME: DISABLED_BYTES, "Other": ENABLED_BYTES}
    before = dict(approved)
    autostart.set_registry_override({autostart.APP_NAME: "cmd"}, startup_approved=approved)
    autostart.apply_autostart(enable)
    assert approved == before


def test_enabling_while_windows_settings_disable_it_is_not_in_effect_and_changes_nothing_there():
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override({}, startup_approved=approved)
    outcome, effective, _ = autostart.apply_autostart(True)
    assert outcome == autostart.NOT_IN_EFFECT
    assert effective == autostart.EFFECTIVE_DISABLED_IN_WINDOWS
    assert approved == {autostart.APP_NAME: DISABLED_BYTES}


def _fake_winreg(run_values, approved_values, approved_error=None, opened=None):
    import types

    class Key:
        def __init__(self, values):
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def open_key(root, path, reserved, access):
        opened.append((path, access))
        if path == autostart.STARTUP_APPROVED_KEY_PATH:
            if approved_error is not None:
                raise approved_error
            if approved_values is None:
                raise FileNotFoundError(path)
            return Key(approved_values)
        return Key(run_values)

    def query(key, name):
        if name not in key.values:
            raise FileNotFoundError(name)
        return key.values[name], 3

    # No CreateKey, SetValueEx or DeleteValue: any write attempt fails loudly with AttributeError.
    return types.SimpleNamespace(HKEY_CURRENT_USER=object(), KEY_READ=0x20019, OpenKey=open_key,
                                 QueryValueEx=query)


@pytest.mark.parametrize("approved, error, expected", [
    (None, None, autostart.EFFECTIVE_ENABLED),
    ({autostart.APP_NAME: ENABLED_BYTES}, None, autostart.EFFECTIVE_ENABLED),
    ({autostart.APP_NAME: DISABLED_BYTES}, None, autostart.EFFECTIVE_DISABLED_IN_WINDOWS),
    ({}, None, autostart.EFFECTIVE_ENABLED),
    (None, PermissionError("denied"), autostart.EFFECTIVE_UNKNOWN),
])
def test_the_real_registry_branch_reads_startup_approved_read_only(monkeypatch, approved, error, expected):
    import sys

    opened = []
    autostart.set_registry_override(None)
    monkeypatch.setitem(sys.modules, "winreg",
                        _fake_winreg({autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}, approved, error, opened))
    assert autostart.effective_autostart_state() == expected
    assert (autostart.STARTUP_APPROVED_KEY_PATH, 0x20019) in opened
    assert all(access == 0x20019 for _path, access in opened)     # KEY_READ only, HKCU only


# ============================================================ the launch router (§2.3, §2.10)

AGREEMENTS = ("valid", "missing", "version_changed", "install_changed")
WINDOWS = (autostart.EFFECTIVE_ENABLED, autostart.EFFECTIVE_DISABLED,
           autostart.EFFECTIVE_DISABLED_IN_WINDOWS, autostart.EFFECTIVE_UNKNOWN)


def _expected_route(m1, agreement, m3, m4, p1, p2, windows):
    """§2.3, transcribed row by row."""
    if not m1:
        return "R0" if p1 else "R1"
    if agreement != "valid":
        return "R2"
    if p2:
        return "R2b"
    if not m4:
        return "R4" if m3 else "R3"
    if m3 in ("", "unchanged") and windows == autostart.EFFECTIVE_ENABLED:   # verified on only
        return "R5m"
    return "R5"


def _seed(store, m1, agreement, m3, m4, p1, p2):
    if m1:
        store.set_client_state("enrollment", "dev-stub")
    if agreement == "valid":
        consent_gate.record(store, install_id=INSTALL)
    elif agreement == "version_changed":
        consent_gate.record(store, version="2000-01-01.v0", install_id=INSTALL)
    elif agreement == "install_changed":
        consent_gate.record(store, install_id="SOME-OTHER-INSTALL")
    for key, value in ((F.SIGNIN_CHOICE_KEY, m3), (F.SETUP_FINISHED_KEY, "1" if m4 else ""),
                       (F.ENROLLMENT_ATTEMPT_KEY, p1), (F.RECONSENT_PENDING_KEY, p2)):
        store.set_client_state(key, value)


@pytest.mark.parametrize("m1", [False, True])
@pytest.mark.parametrize("agreement", AGREEMENTS)
@pytest.mark.parametrize("m3", ["", "on", "off", "unchanged"])
@pytest.mark.parametrize("m4", [False, True])
@pytest.mark.parametrize("p1", ["", "dev-stub 2026-10-14T00:00:00+00:00"])
@pytest.mark.parametrize("p2", ["", "version_changed"])
def test_router_over_every_fact_combination(tmp_path, m1, agreement, m3, m4, p1, p2):
    s = SqliteEpochStore(tmp_path / "e.sqlite")
    try:
        _seed(s, m1, agreement, m3, m4, p1, p2)
        facts = F.read_facts(s, INSTALL)
        for windows in WINDOWS:
            got = router.route_launch(facts, lambda w=windows: w)
            assert got == _expected_route(m1, agreement, m3, m4, p1, p2, windows), windows
    finally:
        s.close()


def test_m1_without_m2_is_reconsent_never_enrollment_again(store):
    store.set_client_state("enrollment", "dev-stub")             # crash between M1 and M2 (SP-7)
    assert router.route_launch(F.read_facts(store, INSTALL), lambda: autostart.EFFECTIVE_ENABLED) == "R2"


def test_c31_legacy_turned_off_in_windows_startup_apps_goes_home_never_the_question(store):
    _seed(store, True, "valid", "", True, "", "")
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    run = {autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}
    autostart.set_registry_override(run, startup_approved=approved)
    before = (dict(run), dict(approved))
    route = router.route_launch(F.read_facts(store, INSTALL), autostart.effective_autostart_state)
    assert route == router.R5_HOME
    assert (run, approved) == before                                 # byte-identical
    approved[autostart.APP_NAME] = ENABLED_BYTES                     # re-enabled in Windows
    assert router.route_launch(F.read_facts(store, INSTALL),
                               autostart.effective_autostart_state) == router.R5M_SIGNIN_QUESTION


# ============================================================ the enroll stub (EN-6, D1)

def test_the_dev_stub_declares_no_effect_outside_this_computer_and_its_kind():
    stub = enroll_client.DevStubEnrollmentClient()
    assert stub.effects_outside_this_computer is False
    assert stub.kind == "dev-stub"


def test_the_idempotency_key_is_derived_from_device_and_installation_and_stable():
    a = enroll_client.derive_idempotency_key("D", "I")
    assert a == enroll_client.derive_idempotency_key("D", "I")
    assert a != enroll_client.derive_idempotency_key("D", "J")
    assert a != enroll_client.derive_idempotency_key("E", "I")


# ============================================================ confirm_enrollment (§2.5, §3.2)

def test_confirm_ok_writes_p1_first_then_m1_m2_and_clears_p1_and_secrets(store):
    client = CountingClient(store)
    c = _controller(store, client)
    assert c.confirm_enrollment() == ec.OK
    assert len(client.calls) == 1
    assert client.p1_at_call[0].startswith("dev-stub ")                # P1 present AT the call
    payload = client.calls[0]
    assert payload["full_name"] == "Amira Hassan" and "first_name" not in payload       # D1
    assert payload["work_field"] == "accounting_audit_tax"
    assert payload["idempotency_key"] == enroll_client.derive_idempotency_key(DEVICE, INSTALL)
    assert _get(store, "enrollment") == "dev-stub"
    assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VALID
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""
    assert c.draft.password == "" and c.draft.confirm_password == "" and c.draft.answers == ["", "", ""]


def test_p1_holds_no_personal_data(store):
    c = _controller(store)
    fs = FailingStore(store, fail=["enrollment"])
    c.store = fs
    c.confirm_enrollment()
    p1 = _get(store, F.ENROLLMENT_ATTEMPT_KEY)
    for personal in ("Amira", "a@example.com", "24", "accounting", SECRET_PASSWORD, *SECRET_ANSWERS):
        assert personal not in p1


@pytest.mark.parametrize("mode", ["raise", "drop", "partial"])
def test_c34_p1_not_saved_sends_nothing_and_keeps_the_draft(store, mode):
    client = CountingClient(store)
    c = _controller(store, client)
    c.store = FailingStore(store, fail=[F.ENROLLMENT_ATTEMPT_KEY], mode=mode)
    assert c.confirm_enrollment() == ec.ENROLL_FAILED
    assert client.calls == []
    assert c.draft.password == SECRET_PASSWORD                        # a re-send is still possible
    assert not store.is_enrolled()


def test_a_definite_failure_clears_p1_keeps_the_draft_and_a_resend_carries_the_same_key(store):
    client = CountingClient(store, fail=True)
    c = _controller(store, client)
    assert c.confirm_enrollment() == ec.ENROLL_FAILED
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""
    assert c.draft.password == SECRET_PASSWORD and c.draft.answers == SECRET_ANSWERS
    client._fail = False
    assert c.confirm_enrollment() == ec.OK
    assert client.calls[0]["idempotency_key"] == client.calls[1]["idempotency_key"]   # C29


def test_c34_p1_clear_failing_after_a_definite_failure_still_reports_enroll_failed_and_routes_r0(store):
    client = CountingClient(store, fail=True)
    c = _controller(store, client)
    c.store = FailingStore(store, fail=[F.ENROLLMENT_ATTEMPT_KEY], fail_values=[""])
    assert c.confirm_enrollment() == ec.ENROLL_FAILED
    assert router.route_launch(F.read_facts(store, INSTALL), lambda: "x") == router.R0_ENROLLMENT_RECOVERY


@pytest.mark.parametrize("mode", ["raise", "drop"])
def test_c22_account_not_saved_keeps_p1_clears_secrets_and_never_calls_again(store, mode):
    client = CountingClient(store)
    c = _controller(store, client)
    c.store = FailingStore(store, fail=["enrollment"], mode=mode)
    assert c.confirm_enrollment() == ec.ACCOUNT_NOT_SAVED
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY).startswith("dev-stub ")   # P1 stays
    assert c.result_pending_save is True                                   # details frozen
    assert c.draft.password == "" and c.draft.answers == ["", "", ""]      # cleared on the result
    # C29: Try again repeats only the local save; the client is called once in total.
    assert c.retry_account_save() == ec.ACCOUNT_NOT_SAVED
    c.store.fail.clear()
    assert c.retry_account_save() == ec.OK
    assert len(client.calls) == 1
    assert _get(store, "enrollment") == "dev-stub"
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""
    assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VALID


@pytest.mark.parametrize("failing_key", consent_gate.CONSENT_STATE_KEYS)
def test_c1_any_consent_key_failing_gives_agreement_not_saved_with_one_call(store, failing_key):
    client = CountingClient(store)
    c = _controller(store, client)
    c.store = FailingStore(store, fail=[failing_key])
    assert c.confirm_enrollment() == ec.AGREEMENT_NOT_SAVED
    assert len(client.calls) == 1
    assert store.is_enrolled()
    assert consent_gate.evaluate(store, current_install_id=INSTALL) != consent_gate.VALID
    assert c.draft.password == ""                                           # secrets cleared anyway
    # OB-7d Try again re-saves this launch's agreement; any number of failures, then success.
    assert c.retry_agreement_record() == ec.FAILED
    assert c.retry_agreement_record() == ec.FAILED
    c.store.fail.clear()
    assert c.retry_agreement_record() == ec.OK
    assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VALID
    assert len(client.calls) == 1


def test_already_enrolled_makes_no_call(store):
    store.set_client_state("enrollment", "dev-stub")
    client = CountingClient(store)
    c = _controller(store, client)
    assert c.confirm_enrollment() == ec.ALREADY_ENROLLED
    assert client.calls == [] and _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""


def test_double_confirm_is_single_flight_one_call(store):
    entered, release = threading.Event(), threading.Event()

    class SlowClient(CountingClient):
        def enroll(self, payload):
            entered.set()
            release.wait(5)
            return super().enroll(payload)

    client = SlowClient(store)
    c = _controller(store, client)
    results = []
    t = threading.Thread(target=lambda: results.append(c.confirm_enrollment()))
    t.start()
    assert entered.wait(5)
    assert c.confirm_enrollment() == ec.BUSY                                # second press: nothing
    release.set()
    t.join(5)
    assert results == [ec.OK] and len(client.calls) == 1


def test_a_client_that_could_reach_a_server_reports_unknown_not_failed(store):
    class ServerLike(CountingClient):
        kind = "server"
        effects_outside_this_computer = True

    c = _controller(store, ServerLike(store, fail=True))
    assert c.confirm_enrollment() == ec.ENROLL_OUTCOME_UNKNOWN
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY).startswith("server ")       # P1 kept -> R0 -> RS-8b


def test_secrets_never_reach_the_log_on_any_outcome(tmp_path, log_lines):
    outcomes = []
    for i, (fail, client_fail) in enumerate((([], False), (["enrollment"], False),
                                             ([consent_gate.CONSENT_VERSION_KEY], False),
                                             ([F.ENROLLMENT_ATTEMPT_KEY], False), ([], True))):
        s = SqliteEpochStore(tmp_path / f"e{i}.sqlite")
        try:
            c = _controller(s, CountingClient(s, fail=client_fail))
            c.store = FailingStore(s, fail=fail)
            outcomes.append(c.confirm_enrollment())
            if outcomes[-1] == ec.ACCOUNT_NOT_SAVED:
                outcomes.append(c.retry_account_save())
            if outcomes[-1] == ec.AGREEMENT_NOT_SAVED:
                outcomes.append(c.retry_agreement_record())
        finally:
            s.close()
    assert outcomes == [ec.OK, ec.ACCOUNT_NOT_SAVED, ec.ACCOUNT_NOT_SAVED, ec.AGREEMENT_NOT_SAVED,
                        ec.FAILED, ec.ENROLL_FAILED, ec.ENROLL_FAILED]
    text = "\n".join(log_lines)
    for secret in (SECRET_PASSWORD, *SECRET_ANSWERS):
        assert secret not in text


def test_confirm_writes_nothing_but_p1_m1_and_the_agreement(store):
    fs = FailingStore(store)
    c = _controller(fs)
    assert c.confirm_enrollment() == ec.OK
    keys = {k for k, _v in fs.writes}
    assert keys == {F.ENROLLMENT_ATTEMPT_KEY, "enrollment", *consent_gate.CONSENT_STATE_KEYS}


def test_n12_a_random_device_identifier_is_stored_at_confirm_and_nothing_else_new(store):
    # Security remediation 2026-10-21 (N12, Policy P03): the one addition to the writes above is the random device
    # identifier, written only once the account and a valid agreement are saved.
    from agent.src.platform import device_id as device_identity

    fs = FailingStore(store)
    value = device_identity.new()
    c = ec.EnrollmentController(fs, INSTALL, value, client=CountingClient(store),
                                clock=lambda: "2026-10-14T10:00:00+00:00")
    d = c.draft
    d.full_name, d.age, d.work_field, d.email = "Amira Hassan", "24", "accounting_audit_tax", "a@example.com"
    d.password = d.confirm_password = SECRET_PASSWORD
    d.questions = ["Q one?", "Q two?", "Q three?"]                  # OB-6 restored 2026-10-23: Confirm re-checks the draft
    d.answers = list(SECRET_ANSWERS)
    d.agreed, d.agreed_version = True, consent_gate.CONSENT_VERSION
    assert c.confirm_enrollment() == ec.OK
    keys = [k for k, _v in fs.writes]
    assert set(keys) == {F.ENROLLMENT_ATTEMPT_KEY, "enrollment", *consent_gate.CONSENT_STATE_KEYS,
                         device_identity.DEVICE_ID_KEY}
    assert keys.index(device_identity.DEVICE_ID_KEY) > max(keys.index(k) for k in consent_gate.CONSENT_STATE_KEYS)
    assert device_identity.load(store) == value


# ============================================================ RS-8 (C28)

def test_c28_rs8_start_again_clears_p1_and_empties_the_draft(store):
    store.set_client_state(F.ENROLLMENT_ATTEMPT_KEY, "dev-stub 2026-10-14T00:00:00+00:00")
    client = CountingClient(store)
    c = _controller(store, client)
    assert c.resolve_enrollment_recovery() == ec.OK
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""
    assert c.draft.full_name == "" and c.draft.password == ""
    assert client.calls == []
    assert router.route_launch(F.read_facts(store, INSTALL), lambda: "x") == router.R1_ONBOARDING_START


def test_c28_a_server_client_attempt_is_refused(store):
    store.set_client_state(F.ENROLLMENT_ATTEMPT_KEY, "server 2026-10-14T00:00:00+00:00")
    c = _controller(store)
    assert c.resolve_enrollment_recovery() == ec.REFUSED
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY).startswith("server ")


def test_c34_rs8_clear_failing_stays(store):
    store.set_client_state(F.ENROLLMENT_ATTEMPT_KEY, "dev-stub 2026-10-14T00:00:00+00:00")
    c = _controller(FailingStore(store, fail=[F.ENROLLMENT_ATTEMPT_KEY]))
    assert c.resolve_enrollment_recovery() == ec.FAILED
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) != ""


# ============================================================ the sign-in control (§2.6)

@pytest.fixture
def writes(monkeypatch):
    calls = []
    real = autostart.apply_autostart

    def spy(enable):
        calls.append(enable)
        return real(enable)

    monkeypatch.setattr(autostart, "apply_autostart", spy)
    return calls


ON, OFF = autostart.EFFECTIVE_ENABLED, autostart.EFFECTIVE_DISABLED
OFF_WIN, CANT = autostart.EFFECTIVE_DISABLED_IN_WINDOWS, autostart.EFFECTIVE_UNKNOWN


@pytest.mark.parametrize("windows, submitted, expected_m3", [
    (OFF, False, "off"),         # C12: untouched unticked Continue -> no write, M3 = off
    (ON, True, "on"),            # untouched "already on" (M3 absent) -> no write, M3 = on
    (CANT, None, "unchanged"),   # C6: can't tell, no choice -> no write, M3 = unchanged
    (OFF_WIN, None, "unchanged"),  # C10/C11: off in Windows settings -> never a write
])
def test_an_untouched_continue_never_writes_windows(store, writes, windows, submitted, expected_m3):
    c = _controller(store)
    r = c.apply_signin_choice(windows, submitted, changed=False)
    assert writes == [] and r.write_attempted is False
    assert r.outcome == ec.NO_CHANGE and _get(store, F.SIGNIN_CHOICE_KEY) == expected_m3


@pytest.mark.parametrize("existing", ["on", "off"])
def test_unchanged_never_replaces_an_existing_decision_and_an_untouched_revisit_writes_nothing(store, existing):
    store.set_client_state(F.SIGNIN_CHOICE_KEY, existing)
    store.set_client_state(F.SIGNIN_CHOICE_AT_KEY, "2026-01-01T00:00:00+00:00")
    fs = FailingStore(store)
    c = _controller(fs)
    for windows, submitted in ((CANT, None), (OFF_WIN, None), (ON, True), (OFF, False)):
        c.apply_signin_choice(windows, submitted, changed=False)
    assert fs.writes == []                                              # C26: M3 row untouched
    assert _get(store, F.SIGNIN_CHOICE_KEY) == existing
    assert _get(store, F.SIGNIN_CHOICE_AT_KEY) == "2026-01-01T00:00:00+00:00"


def test_off_in_windows_settings_offers_no_write_even_when_changed(store, writes):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"},
                                    startup_approved={autostart.APP_NAME: DISABLED_BYTES})
    c = _controller(store)
    c.apply_signin_choice(OFF_WIN, True, changed=True)
    c.apply_signin_choice(OFF_WIN, False, changed=True)
    assert writes == []


def test_a_changed_verified_value_writes_once_with_read_back_and_records_m3(store, writes):
    autostart.set_registry_override({})
    c = _controller(store)
    r = c.apply_signin_choice(OFF, True, changed=True)
    assert writes == [True] and r.outcome == autostart.APPLIED and r.windows_state == ON
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "on"
    assert _get(store, F.SIGNIN_CHOICE_AT_KEY) == "2026-10-14T10:00:00+00:00"


def test_explicit_choice_mode_keep_writes_nothing_dont_writes_off(store, writes):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    c = _controller(store)
    assert c.apply_signin_choice(ON, True, changed=True).outcome == ec.NO_CHANGE   # Keep opening…
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "on"
    r = c.apply_signin_choice(ON, False, changed=True)                              # Don't open…
    assert writes == [False] and r.outcome == autostart.APPLIED and _get(store, F.SIGNIN_CHOICE_KEY) == "off"


def test_c6_cant_tell_buttons_write_once_and_record_the_choice(store, writes):
    autostart.set_registry_override(_Unreadable())
    c = _controller(store)
    r = c.apply_signin_choice(CANT, True, changed=True)
    assert writes == [True]
    assert r.outcome in (autostart.UNVERIFIED, autostart.REFUSED)
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "on"


def test_c8_windows_refuses_m3_saved_and_try_again_repeats_the_change_without_rewriting_m3(store, writes, monkeypatch):
    autostart.set_registry_override({})

    def refuse(enable, command=None):
        raise PermissionError("policy")

    monkeypatch.setattr(autostart, "set_autostart", refuse)
    fs = FailingStore(store)
    c = _controller(fs)
    r = c.apply_signin_choice(OFF, True, changed=True)
    assert r.outcome == autostart.REFUSED and _get(store, F.SIGNIN_CHOICE_KEY) == "on"
    m3_writes = [w for w in fs.writes if w[0] == F.SIGNIN_CHOICE_KEY]
    r2 = c.retry_windows_change(True)
    assert writes == [True, True] and r2.outcome == autostart.REFUSED
    assert [w for w in fs.writes if w[0] == F.SIGNIN_CHOICE_KEY] == m3_writes


def test_c9_m3_failing_after_windows_applied_never_says_saved_and_retry_does_not_write_again(store, writes):
    autostart.set_registry_override({})
    fs = FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY], mode="raise")
    c = _controller(fs)
    r = c.apply_signin_choice(OFF, True, changed=True)
    assert r.outcome == ec.PROGRESS_NOT_SAVED and r.m3 == ""
    assert writes == [True]
    # Try again re-reads Windows (now on = the submitted value) -> no write -> saves M3.
    fs.fail.clear()
    r2 = c.apply_signin_choice(autostart.effective_autostart_state(), True, changed=True)
    assert writes == [True] and r2.outcome == ec.NO_CHANGE and _get(store, F.SIGNIN_CHOICE_KEY) == "on"


def test_c13_version_update_with_m3_on_and_run_present_untouched_continue_keeps_it_on(store, writes):
    run = {autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}
    autostart.set_registry_override(run)
    store.set_client_state(F.SIGNIN_CHOICE_KEY, "on")
    c = _controller(store)
    c.apply_signin_choice(autostart.effective_autostart_state(), True, changed=False)
    assert writes == [] and autostart.effective_autostart_state() == ON
    assert run == {autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}


# ============================================================ re-consent (§2.7; C27, C33)

def test_record_reagreement_writes_p2_before_the_agreement(store):
    fs = FailingStore(store)
    c = _controller(fs)
    assert c.record_reagreement("version_changed") == ec.OK
    keys = [k for k, _v in fs.writes]
    assert keys[0] == F.RECONSENT_PENDING_KEY
    assert keys.index(F.RECONSENT_PENDING_KEY) < min(keys.index(k) for k in consent_gate.CONSENT_STATE_KEYS)
    assert _get(store, F.RECONSENT_PENDING_KEY) == "version_changed"
    assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VALID


@pytest.mark.parametrize("mode", ["raise", "drop"])
def test_c27_p2_not_saved_means_the_agreement_is_not_recorded(store, mode, monkeypatch):
    recorded = []
    monkeypatch.setattr(consent_gate, "record", lambda *a, **k: recorded.append(1))
    c = _controller(FailingStore(store, fail=[F.RECONSENT_PENDING_KEY], mode=mode))
    assert c.record_reagreement("missing") == ec.FAILED
    assert recorded == []


def test_c27_m2_failing_after_p2_fails_and_the_next_launch_is_r2(store):
    store.set_client_state("enrollment", "dev-stub")
    c = _controller(FailingStore(store, fail=[consent_gate.CONSENT_AGREED_AT_KEY]))
    assert c.record_reagreement("missing") == ec.FAILED
    assert _get(store, F.RECONSENT_PENDING_KEY) == "missing"                   # harmless
    assert router.route_launch(F.read_facts(store, INSTALL), lambda: "x") == router.R2_RECONSENT_STEP1


def test_c33_p2_clear_failure_is_reported(store):
    store.set_client_state(F.RECONSENT_PENDING_KEY, "install_changed")
    c = _controller(FailingStore(store, fail=[F.RECONSENT_PENDING_KEY]))
    assert c.resolve_reconsent_step2() == ec.FAILED
    assert _get(store, F.RECONSENT_PENDING_KEY) == "install_changed"
    c.store.fail.clear()
    assert c.resolve_reconsent_step2() == ec.OK and _get(store, F.RECONSENT_PENDING_KEY) == ""


# ============================================================ finish_setup (C23)

def test_finish_setup_writes_m4_read_back(store):
    c = _controller(store)
    assert c.finish_setup() == ec.OK and _get(store, F.SETUP_FINISHED_KEY) == "1"


@pytest.mark.parametrize("mode", ["raise", "drop", "partial"])
def test_c23_m4_not_saved_fails(store, mode):
    c = _controller(FailingStore(store, fail=[F.SETUP_FINISHED_KEY], mode=mode))
    assert c.finish_setup() == ec.FAILED
    assert _get(store, F.SETUP_FINISHED_KEY) != "1"
