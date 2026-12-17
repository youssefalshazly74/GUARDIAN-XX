"""NEW-B6: the participant's startup choice must survive a reinstall honestly.

Found 2026-10-09 by the VM readiness audit and then verified from source: the HKCU Run
value is written only by Review -> Confirm and by Settings. The uninstaller deletes it
(`installer.iss`, `CurUninstallStepChanged`). Nothing in the reinstall or re-consent path
puts it back, while `client_state['autostart']` still reads "1" -- so after
uninstall -> reinstall -> re-consent GuardianX no longer starts with Windows, and the
Settings window showed the box ticked anyway. For a study that depends on participants
collecting over weeks, an agent that quietly stops launching is a data-loss path.

The approved direction (2026-10-09) is deliberately NOT "silently put it back":

  - ask for a startup preference again during re-consent,
  - default unchecked,
  - keep the startup preference at its approved application point,
  - never automatically restore an old startup preference,
  - keep the startup preference separate from data-collection consent,
  - and display the ACTUAL effective startup state rather than a saved preference.

The last point is why `effective_autostart_state()` exists and why it has three
outcomes. `is_autostart_enabled()` answers False both when autostart is off and when the
registry could not be read at all, and a screen that renders both as an empty checkbox
tells the participant something it does not know. A study agent may not do that.
"""

import gc
import inspect
import subprocess
from pathlib import Path

import pytest

from agent.src import consent_gate
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui import notify
from agent.src.ui.onboarding.reconsent import ReconsentFlow
from agent.src.ui.onboarding.review import ReviewScreen


# A registry stand-in that cannot be read at all, for the one state the old API could
# not express. Windows raises here for a corrupted hive or a policy-locked key; the
# point is that the answer is unknown, not that it is "no".
class UnreadableRegistry(dict):
    def __contains__(self, key):
        raise OSError("the registry key could not be opened")

    def get(self, *args, **kwargs):
        raise OSError("the registry key could not be opened")


# Tk widgets built on the session-scoped root outlive the test that made them unless
# somebody tears them down, and a Checkbutton's BooleanVar is then finalised whenever the
# collector happens to run -- raising "main thread is not in main loop" out of
# Variable.__del__ and landing a PytestUnraisableExceptionWarning on whichever unrelated
# test was executing at the time. These tests build several, so they clean up after
# themselves instead of leaving that for another file to be blamed for.
@pytest.fixture(autouse=True)
def tk_cleanup(tk_root):
    before = set(tk_root.winfo_children())
    yield
    for child in tk_root.winfo_children():
        if child not in before:
            try:
                child.destroy()
            except Exception as exc:  # noqa: BLE001 - test teardown, but never silent
                print(f"could not destroy a leftover test widget: {exc}")
    gc.collect()
    try:
        tk_root.update()
    except Exception as exc:  # noqa: BLE001 - test teardown, but never silent
        print(f"could not flush the Tk event queue: {exc}")


def _store_at(tmp_path, name):
    db_path = tmp_path / ".guardianx" / name
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return SqliteEpochStore(db_path)


def _enrollment_state(startup_pref):
    return {
        "startup_pref": startup_pref,
        "first_name": "TestUser",
        "age": 30,
        "work_field": "Research",
        "email": "test@example.com",
        "password": "Password12345",
        "security_questions": [
            {"question": "Q1", "answer": "Ans1", "q": "Q1", "a": "Ans1", "norm": "ans1"},
            {"question": "Q2", "answer": "Ans2", "q": "Q2", "a": "Ans2", "norm": "ans2"},
            {"question": "Q3", "answer": "Ans3", "q": "Q3", "a": "Ans3", "norm": "ans3"},
        ],
        "device_id": "TEST-DEV-ID",
    }


# --------------------------------------------------------------- the effective state

def test_effective_state_distinguishes_off_from_unreadable():
    """Requirement: an unknown effective state is reported, not rendered as "off"."""
    autostart.set_registry_override({})
    assert autostart.effective_autostart_state() == autostart.EFFECTIVE_DISABLED

    autostart.set_registry_override({autostart.APP_NAME: "C:\\x\\GuardianX.exe"})
    assert autostart.effective_autostart_state() == autostart.EFFECTIVE_ENABLED

    autostart.set_registry_override(UnreadableRegistry())
    assert autostart.effective_autostart_state() == autostart.EFFECTIVE_UNKNOWN


def test_is_autostart_enabled_keeps_its_existing_contract():
    """The old predicate is kept and must not change meaning: unknown is not enabled."""
    autostart.set_registry_override({})
    assert autostart.is_autostart_enabled() is False

    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    assert autostart.is_autostart_enabled() is True

    autostart.set_registry_override(UnreadableRegistry())
    assert autostart.is_autostart_enabled() is False


def test_apply_autostart_reports_what_actually_took_effect():
    """A write that returns is not a write that took effect. Both are reported apart."""
    reg = {}
    autostart.set_registry_override(reg)

    outcome, effective, error = autostart.apply_autostart(True)
    assert outcome == autostart.APPLIED
    assert effective == autostart.EFFECTIVE_ENABLED
    assert error is None
    assert autostart.APP_NAME in reg

    outcome, effective, error = autostart.apply_autostart(False)
    assert outcome == autostart.APPLIED
    assert effective == autostart.EFFECTIVE_DISABLED
    assert error is None
    assert autostart.APP_NAME not in reg


def test_apply_autostart_reports_a_refused_write(monkeypatch):
    autostart.set_registry_override({})

    def denied(enable, command=None):
        raise PermissionError("Access is denied")

    monkeypatch.setattr(autostart, "set_autostart", denied)
    outcome, effective, error = autostart.apply_autostart(True)
    assert outcome == autostart.REFUSED
    assert isinstance(error, PermissionError)


def test_apply_autostart_reports_a_write_that_did_not_take(monkeypatch):
    """The silent no-op case: set_autostart returns, and nothing is actually set."""
    autostart.set_registry_override({})
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)

    outcome, effective, error = autostart.apply_autostart(True)
    assert outcome == autostart.NOT_IN_EFFECT
    assert effective == autostart.EFFECTIVE_DISABLED
    assert error is None


def test_apply_autostart_reports_an_unverifiable_write(monkeypatch):
    autostart.set_registry_override(UnreadableRegistry())
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)

    outcome, effective, error = autostart.apply_autostart(True)
    assert outcome == autostart.UNVERIFIED
    assert effective == autostart.EFFECTIVE_UNKNOWN


# ------------------------------------------------------------------- 1. fresh install

def test_fresh_install_applies_the_choice_and_records_it(tmp_path, tk_root, monkeypatch):
    """Scenario 1. Review -> Confirm is the approved application point (D6)."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "fresh.sqlite")
    reg = {}
    autostart.set_registry_override(reg)
    try:
        screen = ReviewScreen(
            tk_root, state=_enrollment_state(True), store=store, on_next=lambda: None
        )
        screen._handle_confirm()

        assert autostart.effective_autostart_state() == autostart.EFFECTIVE_ENABLED
        assert autostart.APP_NAME in reg
        assert store.get_client_state("autostart") == "1"
        assert store.is_enrolled()
    finally:
        store.close()


# --------------------------------------------------------- 2. uninstall and reinstall

def test_a_reinstall_leaves_the_persisted_preference_disagreeing_with_windows(
    tmp_path, tk_root, monkeypatch
):
    """Scenario 2. This is NEW-B6 itself: the state the participant is left in.

    The uninstaller deletes the Run value and `~/.guardianx` survives, so the saved
    preference says "yes" and Windows says "no". The test asserts the DISAGREEMENT is
    real -- not that it is repaired, because repairing it silently is the behaviour the
    approved direction rejects.
    """
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "reinstall.sqlite")
    reg = {}
    autostart.set_registry_override(reg)
    try:
        screen = ReviewScreen(
            tk_root, state=_enrollment_state(True), store=store, on_next=lambda: None
        )
        screen._handle_confirm()
        assert store.get_client_state("autostart") == "1"
        assert autostart.APP_NAME in reg

        # The uninstaller removes the Run value (installer.iss CurUninstallStepChanged).
        reg.pop(autostart.APP_NAME)

        # The buffer is untouched by an uninstall, so the stated preference survives.
        assert store.get_client_state("autostart") == "1"
        assert autostart.effective_autostart_state() == autostart.EFFECTIVE_DISABLED
        assert store.is_enrolled(), "an uninstall must not cost the participant enrollment"
    finally:
        store.close()


def test_nothing_on_the_startup_path_restores_a_saved_startup_preference():
    """Requirement: "Do not automatically restore an old startup preference."

    A static guard, because the tempting fix is a single line in main.py and it would
    re-enable a Windows startup entry the participant never asked for again. The key is
    written for the record and read by nothing.
    """
    src = Path(__file__).resolve().parents[1] / "src"
    readers = []
    for path in sorted(src.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        for spelling in ('get_client_state("autostart")', "get_client_state('autostart')"):
            if spelling in text:
                readers.append(f"{path.relative_to(src)}: {spelling}")
    assert readers == [], (
        "the saved startup preference is read back here, which is how it gets "
        f"silently restored or displayed instead of the real state: {readers}"
    )


# ------------------------------------------------- 3 & 4. re-consent asks again

def test_reconsent_asks_about_startup_and_defaults_to_unchecked(tmp_path, tk_root, monkeypatch):
    """Scenarios 3/4, the default. Default to unchecked -- even though it was on before."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "ask.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("autostart", "1")  # what the participant chose last time
    autostart.set_registry_override({})
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        assert flow.step == 1, "re-consent must open on the agreement, not on a setting"
        flow._handle_agreed()
        assert flow.step == 2, "re-consent never asked about starting with Windows"
        assert flow.state["startup_pref"] is False, (
            "the startup box was pre-ticked from the previous installation"
        )
    finally:
        store.close()


def test_reconsent_with_startup_enabled_applies_it(tmp_path, tk_root, monkeypatch):
    """Scenario 3."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "on.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("autostart", "0")
    reg = {}
    autostart.set_registry_override(reg)
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        flow.state["startup_pref"] = True
        flow._handle_startup_done()

        assert autostart.effective_autostart_state() == autostart.EFFECTIVE_ENABLED
        assert autostart.APP_NAME in reg
        assert store.get_client_state("autostart") == "1"
        assert flow.agreed is True
        assert consent_gate.evaluate(store) == consent_gate.VALID
    finally:
        store.close()


def test_reconsent_with_startup_disabled_leaves_windows_alone(tmp_path, tk_root, monkeypatch):
    """Scenario 4. Declining startup must not be mistaken for declining the study."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "off.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("autostart", "1")
    reg = {}
    autostart.set_registry_override(reg)
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        flow._handle_startup_done()  # the default, untouched

        assert autostart.effective_autostart_state() == autostart.EFFECTIVE_DISABLED
        assert autostart.APP_NAME not in reg
        assert store.get_client_state("autostart") == "0", (
            "the stale preference was left claiming yes after the participant said no"
        )
        assert flow.agreed is True, "a declined startup setting withdrew the agreement"
        assert consent_gate.evaluate(store) == consent_gate.VALID
    finally:
        store.close()


def test_consent_is_recorded_before_the_startup_question_is_answered(
    tmp_path, tk_root, monkeypatch
):
    """Requirement: keep the startup preference separate from data-collection consent.

    Closing the window at the startup question must leave the agreement standing and
    Windows untouched -- not roll the consent back, and not guess an answer.
    """
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "sep.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("autostart", "1")
    reg = {}
    autostart.set_registry_override(reg)
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        assert consent_gate.evaluate(store) == consent_gate.VALID, (
            "the agreement was withheld until a startup setting was chosen"
        )
        flow.close()  # closed without answering

        assert autostart.APP_NAME not in reg, "closing the window re-enabled autostart"
        assert flow.agreed is True
    finally:
        store.close()


# --------------------------------------------------------- 5. registry write failure

def test_reconsent_reports_a_refused_registry_write_and_keeps_the_consent(
    tmp_path, tk_root, monkeypatch
):
    """Scenario 5. The agreement is already given; a registry failure may not undo it."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "regfail.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    autostart.set_registry_override({})

    def denied(enable, command=None):
        raise PermissionError("Access is denied")

    shown = []
    monkeypatch.setattr(autostart, "set_autostart", denied)
    monkeypatch.setattr(
        notify, "show_error", lambda message, title=None, **kw: shown.append(str(message))
    )
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        flow.state["startup_pref"] = True
        flow._handle_startup_done()

        assert shown, "a refused registry write told the participant nothing"
        joined = " ".join(shown)
        for leak in ("Traceback", "PermissionError", ".py"):
            assert leak not in joined, f"internal detail {leak!r} shown to the participant"
        assert consent_gate.evaluate(store) == consent_gate.VALID, (
            "a registry failure cost the participant their agreement"
        )
    finally:
        store.close()


def test_reconsent_does_not_claim_a_startup_setting_that_is_not_in_effect(
    tmp_path, tk_root, monkeypatch
):
    """The silent no-op: set_autostart returns, nothing is set, and it must be said."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "noop.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    autostart.set_registry_override({})
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)

    shown = []
    monkeypatch.setattr(
        notify, "show_error", lambda message, title=None, **kw: shown.append(str(message))
    )
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        flow.state["startup_pref"] = True
        flow._handle_startup_done()

        assert shown, "GuardianX reported success for a startup setting it did not set"
        assert store.get_client_state("autostart") != "1", (
            "a preference that never took effect was persisted as though it had"
        )
    finally:
        store.close()


# ---------------------------------------------- 6. persisted vs effective mismatch

# Stage 4.4 ledger (2026-10-14): test_settings_shows_the_effective_state_not_the_saved_preference was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_ledger_new_b6_saved_yes_windows_no_is_never_ticked.


# Stage 4.4 ledger (2026-10-14): test_settings_says_so_when_the_effective_state_cannot_be_read was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_ledger_unknown_has_no_box_and_says_so.


# ------------------------------- 7. consent, enrollment and sessions still correct

def test_reconsent_touches_nothing_but_consent_and_the_startup_preference(
    tmp_path, tk_root, monkeypatch
):
    """Scenario 7. The account, the questions and the buffered epochs are not its business."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "intact.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("onboarding_completed", "1")
    store.start_local_session("session-under-test", 1000.0)
    autostart.set_registry_override({})
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        flow.state["startup_pref"] = True
        flow._handle_startup_done()

        assert store.is_enrolled()
        assert store.get_client_state("enrollment") == "dev-stub"
        assert store.get_client_state("onboarding_completed") == "1"
        active = store.get_active_local_session()
        assert active is not None and active["session_id"] == "session-under-test", (
            "re-consent interfered with the local session"
        )
    finally:
        store.close()


def test_the_startup_screen_keeps_its_onboarding_defaults():
    """The re-consent screen is the onboarding screen; onboarding must not change.

    The placement (D6) and the onboarding default of ticked are approved product
    decisions. Re-consent passes its own default; it does not move the shared one.
    """
    from agent.src.ui.onboarding.startup_pref import StartupPrefScreen

    sig = inspect.signature(StartupPrefScreen.__init__)
    assert sig.parameters["default"].default is True, (
        "the onboarding startup default changed from ticked"
    )
    assert sig.parameters["step"].default == 2
    assert sig.parameters["total_steps"].default == 10


# ------------------------------------- the effective state reaches the agent log

def test_the_startup_state_is_logged_from_windows_not_from_the_saved_preference(
    tmp_path, monkeypatch
):
    """The one place a participant's machine can be diagnosed from is agent.log.

    "GuardianX stopped launching when I log in" is the NEW-B6 symptom, and answering it
    used to require a registry hunt on the participant's own computer. The state line
    now carries what the Run key actually says -- deliberately not
    `client_state['autostart']`, which an uninstall leaves behind reading "1".

    `.claude/phase2/VM_ACCEPTANCE_V11_V15.md` reads this line, so its wording is a
    contract and not a convenience.
    """
    import os
    import sys

    import agent.src.main as main_mod

    log_path = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])

    # Nobody is enrolled. The state line is all this test is about; after it, main hands over
    # to the window shell (recorded without a window by conftest's safety net, Stage 4.1). The
    # Popen stand-in stays as a guard: no child process is expected any more.
    class ClosedOnboarding:
        pid = 404

        def __init__(self, cmd):
            pass

        def wait(self):
            return 0

    monkeypatch.setattr(subprocess, "Popen", ClosedOnboarding)

    # Windows says GuardianX WILL start at login, while nothing is in client_state.
    autostart.set_registry_override({autostart.APP_NAME: "C:\\x\\GuardianX.exe"})
    assert main_mod.main() == 0

    lines = [
        line
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if "lifecycle:" in line and " state " in line
    ]
    assert lines, "the state line is no longer written at all"
    state_line = lines[0]
    assert f"autostart={autostart.EFFECTIVE_ENABLED}" in state_line, (
        f"the startup state is missing from the state line: {state_line!r}"
    )
    assert "consent=" in state_line, "the existing state line contract was broken"

    # And the other way round: off is reported as off, not omitted.
    #
    # The agent holds its single-instance mutex for the life of the process, so a
    # second run() in the same process would be refused as "already running" and would
    # never reach the state line at all. Released, and given a fresh name, exactly as
    # conftest.isolate_test_home does for each test.
    from agent.src.platform import single_instance

    for handle in list(single_instance._held):
        single_instance.release(handle)
    monkeypatch.setattr(
        single_instance, "AGENT_MUTEX_NAME", single_instance.AGENT_MUTEX_NAME + "_second"
    )

    log_path.unlink()
    autostart.set_registry_override({})
    assert main_mod.main() == 0
    off_line = next(
        line
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if "lifecycle:" in line and " state " in line
    )
    assert f"autostart={autostart.EFFECTIVE_DISABLED}" in off_line, off_line
    assert str(os.getpid()) in off_line
# ===================================================================================
# Written to close mutants that survived the first NEW-B6 mutation battery. Each name
# below records what was NOT being checked; all twelve are cases where the code was
# right and the tests could not tell.
# ===================================================================================


def _label_texts(widget):
    """Every label string in a widget tree, for asserting on what is actually drawn."""
    found = []
    for child in widget.winfo_children():
        try:
            text = child.cget("text")
        except Exception:  # noqa: BLE001 - not every widget has a text option
            text = None
        if text:
            found.append(str(text))
        found.extend(_label_texts(child))
    return found


class _FakeWinregKey:
    def __init__(self, values):
        self._values = values

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _fake_winreg(values=None, open_error=None, query_error=None):
    """A stand-in for the winreg module, so the REAL registry branch can be driven.

    conftest redirects every test to a dict override, which means the branch that runs
    on a participant's machine -- the one that actually calls winreg -- was covered by
    nothing. Two mutants survived there. Reading through a fake module keeps the rule
    that no test may touch the real HKCU.
    """
    import types

    module = types.SimpleNamespace(
        HKEY_CURRENT_USER=object(),
        KEY_READ=0x20019,
        REG_SZ=1,
    )

    def open_key(root, path, reserved, access):
        if open_error is not None:
            raise open_error
        if path == autostart.STARTUP_APPROVED_KEY_PATH:
            # Stage 4.2 (UXD-25, ledgered): Windows' Startup apps setting is a separate key that
            # this fake does not model, i.e. "no record" -- the case these Run-value tests mean.
            raise FileNotFoundError(path)
        return _FakeWinregKey(values or {})

    def query_value_ex(key, name):
        if query_error is not None:
            raise query_error
        if name not in key._values:
            raise FileNotFoundError(name)
        return key._values[name], 1

    module.OpenKey = open_key
    module.QueryValueEx = query_value_ex
    return module


def test_the_real_registry_branch_reports_unknown_rather_than_off(monkeypatch):
    """Kills M02. An unreadable Run key is not an answer of "no"."""
    import sys
    import types

    autostart.set_registry_override(None)
    monkeypatch.setitem(
        sys.modules, "winreg", _fake_winreg(open_error=OSError("hive is corrupt"))
    )
    state, error = autostart.read_effective_autostart()
    assert state == autostart.EFFECTIVE_UNKNOWN
    assert isinstance(error, OSError)
    assert isinstance(types, type(sys))  # keeps the import meaningful


def test_the_real_registry_branch_reports_a_missing_key_as_off(monkeypatch):
    """The other half: absent really is off, and must not be reported as unknown."""
    import sys

    autostart.set_registry_override(None)
    monkeypatch.setitem(
        sys.modules, "winreg", _fake_winreg(open_error=FileNotFoundError("no Run key"))
    )
    assert autostart.read_effective_autostart() == (autostart.EFFECTIVE_DISABLED, None)

    autostart.set_registry_override(None)
    monkeypatch.setitem(sys.modules, "winreg", _fake_winreg(values={}))
    assert autostart.read_effective_autostart() == (autostart.EFFECTIVE_DISABLED, None)


def test_the_real_registry_branch_treats_an_empty_command_as_off(monkeypatch):
    """Kills M04. A Run value set to an empty string launches nothing."""
    import sys

    autostart.set_registry_override(None)
    monkeypatch.setitem(
        sys.modules, "winreg", _fake_winreg(values={autostart.APP_NAME: ""})
    )
    assert autostart.effective_autostart_state() == autostart.EFFECTIVE_DISABLED

    autostart.set_registry_override(None)
    monkeypatch.setitem(
        sys.modules,
        "winreg",
        _fake_winreg(values={autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}),
    )
    assert autostart.effective_autostart_state() == autostart.EFFECTIVE_ENABLED


def test_the_startup_screen_follows_the_default_it_was_given(tk_root):
    """Kills M10. The `default` argument must reach the checkbox, not just the signature."""
    from agent.src.ui.onboarding.startup_pref import StartupPrefScreen

    for default in (True, False):
        state = {}  # nothing seeded: the default is the only thing that can decide
        screen = StartupPrefScreen(
            tk_root, state=state, on_next=lambda: None, default=default
        )
        assert screen._pref_var.get() is default, (
            f"the checkbox ignored default={default}"
        )
        # And Continue must carry that same answer into the flow state.
        screen._handle_next()
        assert state["startup_pref"] is default


def test_the_reconsent_startup_box_is_unticked_on_the_screen_itself(
    tmp_path, tk_root, monkeypatch
):
    """Kills M15. Asserting the flow state was not enough: the participant sees the box."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "unticked.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("autostart", "1")
    autostart.set_registry_override({})
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        assert flow._screen._pref_var.get() is False, (
            "the box a returning participant sees was pre-ticked from the old install"
        )
    finally:
        store.close()


def test_the_reconsent_startup_screen_is_labelled_two_of_two(tmp_path, tk_root, monkeypatch):
    """Kills M12. Re-consent is two screens; telling the participant "2 of 10" is a lie."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "label.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    autostart.set_registry_override({})
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        labels = _label_texts(flow._screen)
        assert "Step 2 of 2" in labels, f"step label is wrong: {labels}"
        assert "Step 2 of 10" not in labels
    finally:
        store.close()


def test_reconsent_records_no_startup_state_it_could_not_read(
    tmp_path, tk_root, monkeypatch
):
    """Kills M18. An unknown state is not a state to write down."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "rc_unknown.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    autostart.set_registry_override(UnreadableRegistry())
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)
    monkeypatch.setattr(notify, "show_error", lambda message, title=None, **kw: None)
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        flow.state["startup_pref"] = True
        flow._handle_startup_done()

        assert store.get_client_state("autostart") is None, (
            "a startup state that could not be read was recorded as fact"
        )
        assert consent_gate.evaluate(store) == consent_gate.VALID
    finally:
        store.close()


# Stage 4.4 ledger (2026-10-14): test_settings_leaves_an_unknown_state_unticked was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_ledger_unknown_has_no_box_and_says_so.


# Stage 4.4 ledger (2026-10-14): test_settings_does_not_persist_a_setting_that_did_not_take_effect was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_ledger_not_in_effect_is_reported_not_recorded.


def test_enrollment_records_only_the_startup_state_that_took_effect(
    tmp_path, tk_root, monkeypatch
):
    """Kills M25 and M26. Review's write is verified, and the record follows the machine."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "rev_noop.sqlite")
    autostart.set_registry_override({})
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)

    shown = []
    monkeypatch.setattr(
        notify, "show_error", lambda message, title=None, **kw: shown.append(str(message))
    )
    try:
        screen = ReviewScreen(
            tk_root, state=_enrollment_state(True), store=store, on_next=lambda: None
        )
        screen._handle_confirm()

        # Enrollment itself must still succeed: the setting is not worth the study.
        assert store.is_enrolled()
        assert consent_gate.evaluate(store) == consent_gate.VALID
        assert store.get_client_state("autostart") == "0", (
            "enrollment recorded the request rather than the effect"
        )
        assert shown, "enrollment claimed a startup setting it had not applied"
    finally:
        store.close()


def test_enrollment_records_no_startup_state_it_could_not_read(
    tmp_path, tk_root, monkeypatch
):
    """Kills M27."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "rev_unknown.sqlite")
    autostart.set_registry_override(UnreadableRegistry())
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)
    monkeypatch.setattr(notify, "show_error", lambda message, title=None, **kw: None)
    try:
        screen = ReviewScreen(
            tk_root, state=_enrollment_state(True), store=store, on_next=lambda: None
        )
        screen._handle_confirm()

        assert store.is_enrolled()
        assert store.get_client_state("autostart") is None, (
            "a startup state that could not be read was recorded as fact"
        )
    finally:
        store.close()
def test_the_reconsent_mount_asks_for_unticked_even_without_the_seeded_state(
    tmp_path, tk_root, monkeypatch
):
    """Kills M15, and pins the second of two independent guards.

    "Unticked" is decided twice on purpose: `ReconsentFlow` seeds `startup_pref` False
    in its state, and `_mount_startup_question` also passes `default=False`. Either one
    alone gives the right screen, which is the point -- a later edit to one cannot
    quietly re-tick the box. The cost is that each hides the other from the tests, so
    this test removes the seed to leave the argument as the only thing that can decide.
    The companion guard on the seed is
    test_reconsent_asks_about_startup_and_defaults_to_unchecked.
    """
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    store = _store_at(tmp_path, "noseed.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    store.set_client_state("autostart", "1")
    autostart.set_registry_override({})
    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        assert flow.state.pop("startup_pref") is False
        flow._handle_agreed()

        assert flow._screen._pref_var.get() is False, (
            "with the seeded state gone, the mount passed a ticked default"
        )
        # And the handler's own fallback is off too, so a close here changes nothing.
        flow._handle_startup_done()
        assert autostart.APP_NAME not in autostart._REG_OVERRIDE
        assert store.get_client_state("autostart") == "0"
    finally:
        store.close()
