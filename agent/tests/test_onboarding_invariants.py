"""Tests for onboarding privacy and security invariants (Decisions 1, 2, 16, 17, 18).

Parametrized close-before-submit test (screens 1-8) asserting:
- 0 rows in local SQLite tables
- 0 network calls
- 0 secrets on disk
- NO HKCU Run value
"""

from pathlib import Path
import sqlite3
import tkinter as tk

import pytest

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui.components import DevBuildBadge
from agent.src.ui.onboarding.account import AccountScreen
from agent.src.ui.onboarding.consent import CONSENT_TEXT, ConsentScreen
from agent.src.ui.onboarding.flow import OnboardingFlow
from agent.src.ui.onboarding.instructions import InstructionsScreen
from agent.src.ui.onboarding.ready import ReadyScreen
from agent.src.ui.onboarding.review import ReviewScreen
from agent.src.ui.onboarding.security_questions import SecurityQuestionsScreen
from agent.src.ui.onboarding.session_instructions import SessionInstructionsScreen




@pytest.fixture(autouse=True)
def clean_tk_children(tk_root):
    yield
    for child in tk_root.winfo_children():
        try:
            child.destroy()
        except Exception:
            pass
    try:
        tk_root.update_idletasks()
    except Exception:
        pass


@pytest.mark.parametrize("screen_index", [1, 2, 3, 4, 5, 6, 7, 8])
def test_close_before_submit_invariants(tmp_path, tk_root, screen_index, monkeypatch):
    """Parametrized invariant test for closing at screens 1 through 8 (Decision 2)."""
    fake_home = tmp_path / f"fake_home_{screen_index}"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    db_path = fake_home / ".guardianx" / f"invariants_{screen_index}.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteEpochStore(db_path)

    # 1. Isolate registry with override dict
    reg_mock = {}
    autostart.set_registry_override(reg_mock)

    # 2. Block and detect any outbound network attempts
    network_calls = []
    import socket

    def mock_connect(*args, **kwargs):
        network_calls.append(args)
        raise RuntimeError("Unexpected network connection during offline onboarding")

    monkeypatch.setattr(socket.socket, "connect", mock_connect)

    canary_answer = f"CANARY_SECRET_ANSWER_{screen_index}"
    canary_password = f"CANARY_PASSWORD_{screen_index}_SECURE"

    flow = OnboardingFlow(root=tk_root, store=store)
    try:
        # Pre-seed candidate input in state as if user typed it
        flow.state["startup_pref"] = True
        flow.state["first_name"] = "Canary"
        flow.state["age"] = 22
        flow.state["work_field"] = "Software Development"
        flow.state["email"] = "canary@example.com"
        flow.state["password"] = canary_password
        flow.state["security_questions"] = [
            {"question": "Q1", "answer": canary_answer, "q": "Q1", "a": canary_answer, "norm": canary_answer.casefold()},
            {"question": "Q2", "answer": "ValidAnswerTwo", "q": "Q2", "a": "ValidAnswerTwo", "norm": "validanswertwo"},
            {"question": "Q3", "answer": "ValidAnswerThree", "q": "Q3", "a": "ValidAnswerThree", "norm": "validanswerthree"},
        ]

        # Navigate to target screen
        flow.go_to_step(screen_index)
        assert flow.current_step == screen_index

        # User closes window without confirming Review
        flow.close()

        # Invariant Assertions:
        # A. 0 network calls
        assert len(network_calls) == 0

        # B. NO HKCU Run entry exists
        assert not autostart.is_autostart_enabled()
        assert len(reg_mock) == 0

        # C. 0 rows in all SQLite tables
        raw_conn = sqlite3.connect(str(db_path))
        raw_conn.row_factory = sqlite3.Row
        cur = raw_conn.cursor()

        tables = [
            r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        ]
        assert "local_sessions" not in tables

        for tbl in ["epochs", "rejected_epochs", "client_state"]:
            if tbl in tables:
                count = cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                assert count == 0, f"Table {tbl} must have 0 rows before Review confirm, found {count}"
        raw_conn.close()

        # D. 0 secrets on disk: check that canary answer and password were never written anywhere in tmp_path
        for file_path in tmp_path.glob("**/*"):
            if file_path.is_file() and file_path.suffix != ".sqlite-wal":
                content = file_path.read_bytes()
                assert canary_answer.encode("utf-8") not in content
                assert canary_password.encode("utf-8") not in content

    finally:
        store.close()
        autostart.set_registry_override(None)


def test_age_limits_enforced_client_side(tk_root):
    """Decision 18: Age limit 18-100 enforced client-side."""
    state = {}
    called = []
    screen = AccountScreen(tk_root, state=state, on_next=lambda: called.append(True))
    screen.first_name_entry.set("Alex")
    screen.work_field_entry.set("Engineering")
    screen.email_entry.set("alex@example.com")
    screen.password_entry.set("Password12345")
    screen.confirm_entry.set("Password12345")

    # Age under 18 (e.g. 17) -> rejected
    screen.age_entry.set("17")
    screen._handle_next()
    assert not called
    assert "between 18 and 100" in screen.age_entry.error_label.cget("text")

    # Age over 100 (e.g. 101) -> rejected
    screen.age_entry.set("101")
    screen._handle_next()
    assert not called
    assert "between 18 and 100" in screen.age_entry.error_label.cget("text")

    # Non-integer -> rejected
    screen.age_entry.set("twenty")
    screen._handle_next()
    assert not called
    assert "valid whole number" in screen.age_entry.error_label.cget("text")

    # Valid boundary age 18 -> accepted
    screen.age_entry.set("18")
    screen._handle_next()
    assert called == [True]
    assert state["age"] == 18

    # Valid boundary age 100 -> accepted
    called.clear()
    screen.age_entry.set("100")
    screen._handle_next()
    assert called == [True]
    assert state["age"] == 100


def test_password_below_the_minimum_length_is_rejected(tk_root):
    """Directive Phase 2 step 3: reject a password under ACCOUNT_PASSWORD_MIN_LENGTH.

    Added 2026-09-16: a mutation that lowered the bound to 1 was not caught by
    any existing test, so this requirement was unprotected.
    """
    from agent.src.ui.onboarding.account import ACCOUNT_PASSWORD_MIN_LENGTH

    state = {}
    called = []
    screen = AccountScreen(tk_root, state=state, on_next=lambda: called.append(True))
    screen.first_name_entry.set("Alex")
    screen.age_entry.set("24")
    screen.work_field_entry.set("Engineering")
    screen.email_entry.set("alex@example.com")

    too_short = "a" * (ACCOUNT_PASSWORD_MIN_LENGTH - 1)
    screen.password_entry.set(too_short)
    screen.confirm_entry.set(too_short)
    screen._handle_next()

    assert not called, "a password under the minimum length was accepted"
    assert str(ACCOUNT_PASSWORD_MIN_LENGTH) in screen.password_entry.error_label.cget("text")
    assert "password" not in state
    assert str(screen._next_btn.cget("state")) == "disabled"

    # Long enough, but the confirmation does not match: still blocked.
    long_enough = "a" * ACCOUNT_PASSWORD_MIN_LENGTH
    screen.password_entry.set(long_enough)
    screen.confirm_entry.set(long_enough + "x")
    screen._handle_next()
    assert not called, "a mismatched confirmation was accepted"
    assert str(screen._next_btn.cget("state")) == "disabled"

    # Long enough and matching: accepted.
    screen.confirm_entry.set(long_enough)
    screen._handle_next()
    assert called == [True]
    assert state["password"] == long_enough


def test_consent_checkbox_gates_the_rest_of_the_flow(tk_root):
    """Directive Phase 2: nothing past Consent is reachable until the box is checked.

    Added 2026-09-16: a mutation that removed the check entirely was not caught
    by any existing test.
    """
    state = {}
    called = []
    screen = ConsentScreen(tk_root, state=state, on_next=lambda: called.append(True))

    screen._handle_next()
    assert not called, "the flow advanced past Consent without agreement"
    assert screen.error_label.cget("text"), "no reason was shown for refusing to continue"
    assert not state.get("consent_agreed")
    assert "consent_version" not in state

    screen._agreed_var.set(True)
    screen._handle_next()
    assert called == [True]
    assert state["consent_agreed"] is True
    assert state["consent_version"]


def test_security_questions_strip_casefold_normalization(tk_root):
    """Decision 16: Security answers strip + casefold duplicate rejection and length."""
    state = {}
    called = []
    screen = SecurityQuestionsScreen(
        tk_root, state=state, on_next=lambda: called.append(True)
    )

    # 1. Duplicate questions -> rejected
    screen.q_entries[0].set("Question A")
    screen.q_entries[1].set("Question A")
    screen.q_entries[2].set("Question C")
    screen.a_entries[0].set("AnswerOne")
    screen.a_entries[1].set("AnswerTwo")
    screen.a_entries[2].set("AnswerThree")
    screen._handle_next()
    assert not called
    assert "distinct questions" in screen.error_label.cget("text")

    # 2. Distinct questions, but duplicate answers with different casing -> rejected
    screen.q_entries[0].set("Question A")
    screen.q_entries[1].set("Question B")
    screen.q_entries[2].set("Question C")
    screen.a_entries[0].set("SecretPass")
    screen.a_entries[1].set("secretpass")  # Same after casefold
    screen.a_entries[2].set("UniqueAnswer")
    screen._handle_next()
    assert not called
    assert "distinct" in screen.error_label.cget("text")

    # 3. Duplicate answers with whitespace -> rejected
    screen.a_entries[0].set("SecretPass")
    screen.a_entries[1].set("  SECRETPASS   ")  # Same after strip + casefold
    screen.a_entries[2].set("UniqueAnswer")
    screen._handle_next()
    assert not called
    assert "distinct" in screen.error_label.cget("text")

    # 4. Short answer (< 4 characters per Build Spec §08) -> rejected
    screen.a_entries[0].set("cat")
    screen.a_entries[1].set("ValidTwo")
    screen.a_entries[2].set("ValidThree")
    screen._handle_next()
    assert not called
    assert "at least 4 characters" in screen.a_entries[0].error_label.cget("text")

    # 5. Distinct answers meeting all criteria -> accepted
    screen.a_entries[0].set("ValidOne")
    screen.a_entries[1].set("ValidTwo")
    screen.a_entries[2].set("ValidThree")
    screen._handle_next()
    assert called == [True]
    assert len(state["security_questions"]) == 3


def test_confirm_enrollment_writes_dev_stub_flag_and_autostart(tmp_path, tk_root, monkeypatch):
    """Decisions 1, 3, 17: Review confirm writes dev-stub flag and HKCU Run value."""
    fake_home = tmp_path / "fake_home_enroll"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    db_path = fake_home / ".guardianx" / "test_enroll.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteEpochStore(db_path)
    reg_mock = {}
    autostart.set_registry_override(reg_mock)

    try:
        assert not store.is_enrolled()
        state = {
            "startup_pref": True,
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

        called = []
        screen = ReviewScreen(
            tk_root, state=state, store=store, on_next=lambda: called.append(True)
        )
        screen._handle_confirm()

        assert called == [True]
        # Dev stub enrolled
        assert store.is_enrolled()
        assert store.get_client_state("enrollment") == "dev-stub"
        assert store.get_client_state("autostart") == "1"
        assert autostart.is_autostart_enabled()

        # The consent fact the participant actually gave, recorded in the SAME step
        # as the enrollment flag (NEW-A5, decisions D8/D9). Before 2026-10-08 it was
        # stored nowhere, so `enrollment` -- which survives an uninstall -- was the
        # only gate, and a reinstalled agent collected under a consent nobody had
        # given it. These are the two facts Build Spec §02 requires in
        # consent_records, plus the installation they were given to.
        from agent.src import consent_gate
        from agent.src.ui.onboarding.consent import CONSENT_VERSION

        assert store.get_client_state("consent_version") == CONSENT_VERSION
        assert store.get_client_state("consent_agreed_at"), "no agreed_at was recorded"
        assert store.get_client_state("consent_install_id"), "no installation was recorded"
        assert consent_gate.evaluate(store) == consent_gate.VALID, (
            "the participant finished setup but the agent would still refuse to collect"
        )

        # Check result in memory
        res = state["enrollment_result"]
        assert res is not None
        assert res.mode == "dev-stub"
        assert res.participant_id.startswith("P-DEV-")
    finally:
        store.close()
        autostart.set_registry_override(None)


def test_dev_build_marker_present_on_instructions_and_ready(tk_root):
    """Decision 1: Development build marker displayed on Session Instructions and Ready."""
    state = {}
    # Screen 9: Session Instructions
    s9 = SessionInstructionsScreen(tk_root, state=state, on_next=lambda: None)
    badges9 = [w for w in s9.winfo_children() if isinstance(w, DevBuildBadge)]
    assert len(badges9) == 1

    # Screen 10: Ready
    s10 = ReadyScreen(tk_root, state=state, on_finish=lambda: None)
    badges10 = [w for w in s10.winfo_children() if isinstance(w, DevBuildBadge)]
    assert len(badges10) == 1


# Phase 4 Stage 4.1 (ledgered): test_settings_single_instance_guard moved to test_app_shell.py as
# test_settings_requests_show_one_settings_page_never_a_process. Settings is a page in the one
# window now; there is no Settings process to guard (Ruling C amended).


def test_consent_and_instructions_disclosures(tk_root):
    """Step 8: Consent and Instructions text accuracy tests."""
    # 1. Inspect Instructions screen text
    inst = InstructionsScreen(tk_root, {}, lambda: None)
    # Depth-agnostic on purpose. This walked exactly three widget levels by
    # hand; once the card moved inside a ScrollArea (canvas + body frame) the
    # labels sat deeper than that, so the walk collected only the header and
    # every assertion below silently stopped testing anything. No assertion was
    # changed here -- only the traversal that feeds them.
    full_inst_text = " ".join(_collect_label_text(inst, []))

    # Must NOT say 'coarse cursor movement'
    assert "coarse cursor movement" not in full_inst_text

    # Must explain heatmap records click positions only and pointer movement is for idle time
    assert "click positions" in full_inst_text
    assert "idle" in full_inst_text

    # Must mention small summaries sent about once a minute
    assert "once a minute" in full_inst_text

    # 2. Inspect Consent text
    # Phase 5 A1 (ledgered, .claude/phase5/QA_LOG.md L-1): the v3 assertions that were here pinned claims
    # this build cannot keep (a gateway-hash network check, a server upload "kept on the device until
    # sent", feature identifiers). The disclosures they stood for are tested against the facts in
    # test_phase5_agreement.py: the twelve items verbatim, where the data is kept, and that nothing is
    # sent. What remains here is the guarantee that still holds on this screen: the agreement and the
    # instructions say the same thing about where the summaries go.
    assert "about once a minute" in CONSENT_TEXT
    assert "does not send" in CONSENT_TEXT and "does not send" in full_inst_text
    assert "The longest pause in mouse movement" in CONSENT_TEXT


def _collect_widgets(widget, widget_type, acc):
    # Collects every widget of one type in a widget tree.
    # Takes a widget, the type to match and an accumulator; returns the accumulator.
    for child in widget.winfo_children():
        if isinstance(child, widget_type):
            acc.append(child)
        _collect_widgets(child, widget_type, acc)
    return acc


def _collect_primary_buttons(widget, acc):
    # Collects every PrimaryButton in a widget tree.
    # Takes a widget and an accumulator list; returns the accumulator.
    from agent.src.ui.components import PrimaryButton

    for child in widget.winfo_children():
        if isinstance(child, PrimaryButton):
            acc.append(child)
        _collect_primary_buttons(child, acc)
    return acc


@pytest.mark.parametrize("step", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
def test_every_screen_keeps_its_primary_action_inside_the_window(tmp_path, tk_root, step):
    """§3.1A: no control may be hidden outside the usable window.

    Measured on the real window size the wizard ships with. Until 2026-09-16
    the card was packed with expand=True BEFORE the bottom navigation bar, so
    the card consumed every remaining pixel and Tk never mapped the navigation
    at all: Continue on Account and Security Questions, and Confirm & Enroll on
    Review, did not exist on screen and onboarding could not be completed.
    """
    db_path = tmp_path / f"geometry_{step}.sqlite"
    store = SqliteEpochStore(db_path)
    flow = None
    try:
        flow = OnboardingFlow(root=tk_root, store=store)
        flow.state.update(
            {
                "first_name": "Alex",
                "age": 24,
                "work_field": "Software Engineering",
                "email": "alex@example.com",
                "password": "Password12345",
                "security_questions": [
                    {"question": "First school?", "answer": "Maadi", "q": "a", "a": "Maadi", "norm": "maadi"},
                    {"question": "Favourite book?", "answer": "Dune", "q": "b", "a": "Dune", "norm": "dune"},
                    {"question": "Nickname?", "answer": "Skipper", "q": "c", "a": "Skipper", "norm": "skipper"},
                ],
                "device_id": "0" * 64,
            }
        )
        tk_root.deiconify()
        flow.go_to_step(step)
        tk_root.update()

        buttons = _collect_primary_buttons(flow._current_screen, [])
        assert buttons, f"screen {step} has no primary action at all"
        button = buttons[-1]

        assert button.winfo_ismapped(), (
            f"screen {step}: the primary action {button.cget('text')!r} is never placed on "
            "screen, so the participant cannot reach it"
        )

        window_height = tk_root.winfo_height()
        bottom = (button.winfo_rooty() - tk_root.winfo_rooty()) + button.winfo_height()
        assert bottom <= window_height, (
            f"screen {step}: {button.cget('text')!r} ends {bottom - window_height}px below "
            f"the bottom of the window instead of staying pinned above it"
        )

        # Every input the participant must fill has to exist on screen. Content
        # taller than the window scrolls, so an input may legitimately sit below
        # the fold -- but Tk refusing to place it at all means the field is
        # simply absent, which is how Password, Confirm Password and the third
        # security question disappeared before 2026-09-16.
        inputs = []
        for widget_type in (tk.Entry, tk.Checkbutton, tk.Text):
            _collect_widgets(flow._current_screen, widget_type, inputs)
        unplaced = [w for w in inputs if not w.winfo_ismapped()]
        assert not unplaced, (
            f"screen {step}: {len(unplaced)} of {len(inputs)} participant inputs were "
            "never placed on screen, so they cannot be filled in at all"
        )
    finally:
        try:
            tk_root.withdraw()
        except Exception:
            pass
        store.close()


def _collect_label_text(widget, acc):
    # Collects the text of every Label in a widget tree.
    # Takes a widget and an accumulator list; returns the accumulator.
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            acc.append(str(child.cget("text")))
        _collect_label_text(child, acc)
    return acc


def test_splash_and_welcome_describe_the_actual_study(tk_root):
    """The first screens must describe the same study the consent form describes."""
    from agent.src.ui.onboarding.splash import SplashScreen
    from agent.src.ui.onboarding.welcome import WelcomeScreen

    splash = SplashScreen(tk_root, state={}, on_next=lambda: None)
    welcome = WelcomeScreen(tk_root, state={}, on_next=lambda: None)
    text = " ".join(
        _collect_label_text(splash, []) + _collect_label_text(welcome, [])
    ).lower()

    # Consent v3 §1: behavioural anomaly detection of an unauthorised operator.
    # A participant told at first launch that this measures something else has
    # not been informed of the study they are consenting to.
    for wrong in ("cognitive workload", "fatigue", "workload research"):
        assert wrong not in text, f"onboarding still describes a different study: {wrong!r}"

    # buffer/sqlite_store.py opens a plain SQLite database: WAL, synchronous
    # FULL, no encryption. The UI must not claim otherwise.
    assert "encrypted" not in text, "the UI claims the local buffer is encrypted; it is not"


def test_onboarding_window_carries_the_guardianx_icon(tmp_path, tk_root):
    """Directive Phase 2 step 1: the mark is required on the app window too."""
    db_path = tmp_path / "icon_check.sqlite"
    store = SqliteEpochStore(db_path)
    try:
        flow = OnboardingFlow(root=tk_root, store=store)
        assert getattr(flow, "window_icon", None) is not None, (
            "the onboarding window has no GuardianX icon; Windows shows the default Tk mark"
        )
    finally:
        store.close()


def test_review_confirm_reports_enrollment_failure_without_persisting(
    tmp_path, tk_root, monkeypatch
):
    """A failed enrollment must tell the participant and leave nothing behind."""
    from agent.src.sync import enroll_client as enroll_mod
    from agent.src.ui import notify

    fake_home = tmp_path / "fake_home_fail"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    db_path = fake_home / ".guardianx" / "fail.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteEpochStore(db_path)
    reg_mock = {}
    autostart.set_registry_override(reg_mock)

    def boom(self, payload):
        raise RuntimeError("study server unreachable")

    monkeypatch.setattr(enroll_mod.DevStubEnrollmentClient, "enroll", boom)

    shown = []
    monkeypatch.setattr(
        notify, "show_error", lambda message, title=None, **kw: shown.append(str(message))
    )

    try:
        state = {
            "startup_pref": True,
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
        advanced = []
        screen = ReviewScreen(
            tk_root, state=state, store=store, on_next=lambda: advanced.append(True)
        )
        screen._handle_confirm()

        # The flow must not advance past Review on a failure.
        assert advanced == []
        # The participant must be told something, and it must not be a traceback.
        assert shown, "enrollment failed silently: the participant was shown nothing"
        joined = " ".join(shown)
        for leak in ("Traceback", "RuntimeError", "_handle_confirm", ".py"):
            assert leak not in joined, f"internal detail {leak!r} shown to the participant"
        # Nothing may be persisted by a failed enrollment -- including consent: a
        # consent fact without an enrollment would let a later start collect.
        from agent.src import consent_gate as _consent_gate

        for key in _consent_gate.CONSENT_STATE_KEYS:
            assert store.get_client_state(key) is None, (
                f"a failed enrollment left {key} behind"
            )
        # Nothing may be persisted by a failed enrollment.
        assert not store.is_enrolled()
        assert store.get_client_state("autostart") is None
        assert len(reg_mock) == 0
    finally:
        store.close()
        autostart.set_registry_override(None)


def test_secrets_are_dropped_from_memory_after_enrollment(tmp_path, tk_root, monkeypatch):
    """Decision 1: secrets are dropped from memory immediately after the enroll call."""
    fake_home = tmp_path / "fake_home_drop"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    db_path = fake_home / ".guardianx" / "drop.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteEpochStore(db_path)
    reg_mock = {}
    autostart.set_registry_override(reg_mock)

    try:
        state = {
            "startup_pref": False,
            "first_name": "TestUser",
            "age": 30,
            "work_field": "Research",
            "email": "test@example.com",
            "password": "Password12345",
            "security_questions": [
                {"question": "Q1", "answer": "AnsOne", "q": "Q1", "a": "AnsOne", "norm": "ansone"},
                {"question": "Q2", "answer": "AnsTwo", "q": "Q2", "a": "AnsTwo", "norm": "anstwo"},
                {"question": "Q3", "answer": "AnsSix", "q": "Q3", "a": "AnsSix", "norm": "anssix"},
            ],
            "device_id": "TEST-DEV-ID",
        }
        screen = ReviewScreen(tk_root, state=state, store=store, on_next=lambda: None)
        screen._handle_confirm()

        assert state["password"] == "", "the password is still held in flow state after enrollment"
        for item in state["security_questions"]:
            for key in ("answer", "a", "norm"):
                assert item.get(key) == "", f"security answer still held in flow state ({key})"
            # The question texts are not secret and Review displays them.
            assert item["question"]
    finally:
        store.close()
        autostart.set_registry_override(None)


def test_startup_unchecked_removes_an_existing_run_value(tmp_path, tk_root, monkeypatch):
    """Directive Phase 2: unchecked, now or later, removes the Run entry."""
    fake_home = tmp_path / "fake_home_unchecked"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    db_path = fake_home / ".guardianx" / "unchecked.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteEpochStore(db_path)

    # A Run value already exists, as it would after an earlier enrollment.
    reg_mock = {"GuardianX": '"C:\\old\\pythonw.exe" "C:\\old\\main.py"'}
    autostart.set_registry_override(reg_mock)

    try:
        assert autostart.is_autostart_enabled()
        state = {
            "startup_pref": False,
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
        screen = ReviewScreen(tk_root, state=state, store=store, on_next=lambda: None)
        screen._handle_confirm()

        assert not autostart.is_autostart_enabled()
        assert "GuardianX" not in reg_mock
        assert store.get_client_state("autostart") == "0"
    finally:
        store.close()
        autostart.set_registry_override(None)


# Stage 4.4 ledger (2026-10-14): test_settings_dialog_writes_and_removes_the_run_value was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_ledger_settings_writes_and_removes_the_run_value.


# Stage 4.4 ledger (2026-10-14): test_settings_dialog_reports_a_registry_failure_to_the_user was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_ledger_a_refused_write_is_explained_without_internals.


def test_review_confirm_reports_a_consent_fact_it_could_not_record(
    tmp_path, tk_root, monkeypatch
):
    """Finding F-5: Tk swallows callback failures, so this write must be guarded.

    Enrollment has already succeeded by the time the consent fact is written, so the
    failure cannot be undone -- but it must be SAID. Silently leaving the participant
    enrolled with no consent fact means the startup gate asks them to agree again at
    every launch (correct, and fail-closed) with no explanation of why.
    """
    import sqlite3

    from agent.src import consent_gate
    from agent.src.ui import notify

    fake_home = tmp_path / "fake_home_consent_fail"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    db_path = fake_home / ".guardianx" / "consent_fail.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteEpochStore(db_path)
    autostart.set_registry_override({})

    real_set = store.set_client_state

    def fail_on_consent_keys(key, value):
        if key in consent_gate.CONSENT_STATE_KEYS:
            raise sqlite3.OperationalError("attempt to write a readonly database")
        real_set(key, value)

    monkeypatch.setattr(store, "set_client_state", fail_on_consent_keys)
    shown = []
    monkeypatch.setattr(
        notify, "show_error", lambda message, title=None, **kw: shown.append(str(message))
    )

    try:
        state = {
            "startup_pref": False,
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
        screen = ReviewScreen(tk_root, state=state, store=store, on_next=lambda: None)
        screen._handle_confirm()

        assert shown, (
            "the consent fact could not be recorded and the participant was shown "
            "nothing (finding F-5)"
        )
        joined = " ".join(shown)
        for leak in ("Traceback", "OperationalError", "sqlite", ".py"):
            assert leak not in joined, f"internal detail {leak!r} shown to the participant"
        # Fail closed: no consent fact, so the next start must ask again.
        assert consent_gate.evaluate(store) != consent_gate.VALID
    finally:
        store.close()
        autostart.set_registry_override(None)
