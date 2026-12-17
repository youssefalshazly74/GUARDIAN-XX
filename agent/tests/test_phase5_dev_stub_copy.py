"""Phase 5 closure (PD-4): the development enrollment stub must not be described as a real account.

Requirement (the user's PD-4 decision, 2026-10-15; `.claude/phase3/UX_DECISIONS_AND_GAPS.md` r6.14), derived by hand
from what the stub does -- `enrollment_controller.confirm_enrollment` -> `DevStubEnrollmentClient.enroll` -> `set_client_state`:
- Confirm creates NO account anywhere. It saves two local facts: the marker that setup finished (M1) and the agreement
  record. The name, age, work field, email, password and recovery answers are read from the draft and discarded; nothing
  is sent (UXD-30; `test_p5_fact_the_dev_stub_saves_no_personal_details_and_the_text_says_so`).
- So no screen may say that an account was created, ready or saved, that a recovery answer was "set", or that the details
  are kept, while the stub is the only enrollment client; and the "Development build" marker must stay.
- The "Welcome back" / "Your account is created" banners, the Confirm button, the failure banners and the close dialogs are
  participant-facing strings and are checked here by what a participant reads, not by the code that builds them.
- `RS-8b` ("can't confirm whether your account was created") is reachable only for a client that can reach a server, which
  does not exist yet (`EnrollmentController.client.effects_outside_this_computer`); it is deliberately not rewritten and is
  the single allow-listed entry in the literal scan.
"""

import ast
from pathlib import Path

import pytest

from agent.src import consent_gate
from agent.src import enrollment_controller as ec
from agent.src.app import setup_flow, setup_pages
from agent.src.app.setup_pages import (CLOSE_ACCOUNT_COPY, CLOSE_WITHOUT_AGREEING_COPY, RECONSENT_INTRO)
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.ui.design import tokens as T
from agent.tests.stage42_helpers import CountingClient, FailingStore, texts
from agent.tests.test_stage42_setup import _walk_to_review

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


@pytest.fixture
def launch(tk_root):
    from agent.tests.stage42_helpers import Harness
    made = []

    def make(store, **kw):
        h = Harness(tk_root, store, **kw)
        made.append(h)
        return h

    yield make
    for h in made:
        h.close()


def _all_text(page):
    return " ".join(texts(page))


def _norm(s):
    return s.lower().replace("’", "'")


# ---------------------------------------------------------------------------------------- the Review page (OB-7)

def test_p5_review_does_not_say_the_password_or_answers_are_set(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    words = texts(h.page)
    assert "Set ✓" not in words and not any("answer set" in _norm(w) for w in words)
    assert "Entered ✓" in words and words.count("Answer entered ✓") == 3


def test_p5_review_says_what_confirm_really_does(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    body = _norm(_all_text(h.page))
    assert "your account is created" not in body
    assert "doesn't create an account" in body and "only the fact that setup finished and your agreement" in body
    assert h.page.primary_button.accessible_name == "Confirm and finish setup"


def test_p5_account_not_saved_banner_describes_a_local_setup_save(store, launch):
    h = launch(FailingStore(store, fail=["enrollment"]), client=CountingClient(store))
    _walk_to_review(h)
    h.page.primary()
    assert h.page.state == ec.ACCOUNT_NOT_SAVED
    title = h.page.banner_widget.title_label.cget("text")
    body = _norm(_all_text(h.page))
    assert title == "Setup couldn’t be saved on this computer"
    assert "account couldn't be saved" not in body and "only one account" not in body
    assert "doesn't create an account" in body
    assert ("only the fact that setup finished and your agreement would be saved on this computer, "
            "and neither has been saved yet") in body
    assert "your agreement are saved" not in body                       # review CR2-2: nothing was saved in this state


def test_p5_agreement_not_saved_banner_does_not_call_setup_an_account(store, launch):
    h = launch(FailingStore(store, fail=[consent_gate.CONSENT_AGREED_AT_KEY]), client=CountingClient(store))
    _walk_to_review(h)
    h.page.primary()
    assert h.page.state == ec.AGREEMENT_NOT_SAVED
    assert h.page.banner_widget.title_label.cget("text") == "Setup is saved, but your agreement wasn’t"


def test_p5_enroll_failed_banner_says_setup_did_not_finish(store, launch):
    from agent.src.app import facts as F
    h = launch(FailingStore(store, fail=[F.ENROLLMENT_ATTEMPT_KEY]), client=CountingClient(store))
    _walk_to_review(h)
    h.page.primary()
    assert h.page.state == ec.ENROLL_FAILED
    assert h.page.banner_widget.title_label.cget("text") == "Setup didn’t finish"


def test_p5_the_close_dialogs_do_not_claim_an_account_was_saved_or_is_kept():
    for title, body in (CLOSE_ACCOUNT_COPY, setup_flow.CLOSE_UNSAVED_ACCOUNT, CLOSE_WITHOUT_AGREEING_COPY):
        assert "account" not in _norm(body), body
    assert _norm(CLOSE_ACCOUNT_COPY[1]).startswith("setup couldn't be saved on this computer")


def test_p5_recovery_banner_says_no_account_and_no_kept_details(store, launch):
    from agent.src.app import facts as F
    h = launch(store, client=CountingClient(store))
    store.set_client_state(F.ENROLLMENT_ATTEMPT_KEY, "dev-stub 2026-10-14T00:00:00+00:00")
    h2 = launch(store)
    assert h2.shell.page == "RS-8"
    body = _norm(_all_text(h2.page))
    assert "account" not in body.replace("doesn't create an account", "")
    assert "setup wasn't saved on this computer" in body


# --------------------------------------------------------------------------------------------- re-consent intros (O-2)

@pytest.mark.parametrize("cause", sorted(RECONSENT_INTRO))
def test_p5_reconsent_intro_claims_no_account_and_no_study_team_update(cause):
    title, body = RECONSENT_INTRO[cause]
    low = _norm(body)
    assert "account" not in low
    assert "study team has updated" not in low
    assert "everything already recorded are kept" in low


def test_p5_version_changed_intro_does_not_say_the_study_team_updated_anything():
    assert _norm(RECONSENT_INTRO["version_changed"][1]).startswith("the agreement has been updated.")


# ------------------------------------------------------ the development marker stays (the user's PD-4 requirement)

def test_p5_the_development_marker_text_is_unchanged():
    assert T.DEV_MARKER == "Development build — not connected to the study server"


def test_p5_the_review_page_still_carries_the_development_marker(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    assert T.DEV_MARKER in texts(h.shell.root)


# ------------------------------------------------------------------ a literal scan of every participant-facing string

# phrase (lower case, straight apostrophe) -> why it is false while the stub is the only enrollment client
FALSE_WHILE_STUB = {
    "answer set": "a recovery answer is entered, not set; the stub discards it",
    "your account is created": "no account is created",
    "your account is ready": "no account exists",
    "account couldn't be saved": "no account is saved",
    "account wasn't saved": "no account is saved",
    "account wasn't created": "no account is created",
    "only one account": "no account is created",
    "create an account": "no account is created",
    "create account": "no account is created",
    "create your study participant account": "legacy screen: no account is created",
    "your account and everything": "no account is kept",
    "your account and anything": "no account is kept (Home, agreement-needed notice)",
    "study team has updated": "the study team has updated nothing; a new version is a build change",
    "keeps accounts only": "no account is kept",
    "creating your account": "busy label while Confirm runs (review F1)",
    "saving your account": "busy label while the retry runs (review F1)",
    "used to contact you": "the email is discarded (review F2)",
    "and to sign in": "there is no sign-in to the study (review F2)",
    "when you answer later": "the answers are discarded (review F2)",
    "you'll be asked these": "the answers are discarded (review F2)",
    "will register with the study": "no registration happens (legacy screen)",
    "create a participant account": "no account is created (legacy screen)",
}
# Whole strings that are only a label: the stage/section/status words that said an account existed.
FALSE_LABELS = ("Your account", "Created")
# Reachable only for a client that can reach a server (none exists): left as it is, recorded in QA_LOG / r6.14.
NEGATION = "doesn't create an account"
ALLOWED_SERVER_ONLY = ("whether your account was created", "second account")


def _literals(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                  and n.body and isinstance(n.body[0], ast.Expr)
                  and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]


def test_p5_no_participant_facing_string_describes_a_real_account_or_a_saved_answer():
    offenders = []
    for path in sorted((ROOT / "agent" / "src").rglob("*.py")):
        for text in _literals(path):
            low = _norm(text)
            for allowed in ALLOWED_SERVER_ONLY:
                low = low.replace(allowed, "")                  # only the allowed phrase is skipped, not the string
            low = low.replace(NEGATION, "")            # the truthful sentence is the one that says it does not
            for phrase in FALSE_WHILE_STUB:
                if phrase in low:
                    offenders.append((str(path.relative_to(ROOT)), phrase))
            if text.strip() == "Set ✓" or text.strip() in FALSE_LABELS:
                offenders.append((str(path.relative_to(ROOT)), text.strip()))
    assert offenders == []


def test_p5_the_server_only_exception_is_unreachable_with_the_stub():
    # The one allow-listed string belongs to ENROLL_OUTCOME_UNKNOWN, which the controller returns only when the
    # client says it has effects outside this computer. The stub says it does not.
    from agent.src.sync.enroll_client import DevStubEnrollmentClient
    assert DevStubEnrollmentClient.effects_outside_this_computer is False


def test_p5_settings_does_not_show_a_study_account_as_set_up(store, launch):
    from agent.src.app import settings_page
    assert "account" not in _norm(settings_page.ACCOUNT_HEADING)
    assert "account" not in _norm(settings_page.ACCOUNT_SET_UP).replace("no study account", "")
    assert "no study account" in _norm(settings_page.ACCOUNT_SET_UP)


# ---------------------------------------------------------------------- review F1: what is on screen after Confirm

def _confirm_to_ob8(h, monkeypatch=None):
    busy = []
    page = h.page
    real = page.set_busy
    page.set_busy = lambda b, text=None: (busy.append(text), real(b, text))[1]
    page.primary()
    return busy


def test_p5_confirm_label_and_progress_rail_do_not_say_an_account_exists(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    rail_before = _norm(" ".join(texts(h.shell.root)))
    assert "your account" not in rail_before and "your details" in rail_before
    busy = _confirm_to_ob8(h)
    assert h.shell.page == "OB-8"
    assert [b for b in busy if b] == ["Finishing setup…"]
    after = texts(h.shell.root)
    assert "Created" not in after and not any("account" in _norm(w).replace("no study account", "") for w in after), after


def test_p5_the_retry_busy_label_does_not_say_an_account_is_being_saved(store, launch):
    fs = FailingStore(store, fail=["enrollment"])
    h = launch(fs, client=CountingClient(store))
    _walk_to_review(h)
    h.page.primary()
    assert h.page.state == ec.ACCOUNT_NOT_SAVED
    fs.fail.clear()
    busy = []
    real = h.page.set_busy
    h.page.set_busy = lambda b, text=None: (busy.append(text), real(b, text))[1]
    h.page.primary()
    assert [b for b in busy if b] == ["Saving setup…"]


def test_p5_the_account_details_page_does_not_imply_the_details_are_kept_or_used(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    h.page.back()                                                       # OB-6, the recovery questions
    assert h.shell.page == "OB-6"
    body = _norm(_all_text(h.page))
    assert "they aren't saved or used" in body
    assert "asked these" not in body and "answer later" not in body
    h.page.back()                                                       # OB-5
    assert h.shell.page == "OB-5"
    body = _norm(_all_text(h.page))
    assert "used to contact you" not in body and "to sign in" not in body
    assert "isn't saved or used" in body


# ------------------------------------------------------------------- review F4: personal details leave memory

def test_p5_the_name_email_age_and_work_field_leave_memory_once_a_result_exists(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    ctl = h.flow.ctl
    assert ctl.draft.full_name and ctl.draft.email                      # held while the participant sets up
    h.page.primary()
    assert h.shell.page == "OB-8"
    d = ctl.draft
    assert not any((d.full_name, d.email, d.age, d.work_field)) and list(d.questions) == ["", "", ""]
    assert d.password == "" and d.confirm_password == "" and list(d.answers) == ["", "", ""]
    assert d.agreed and d.agreed_version                                # what the agreement retry still needs


def test_p5_the_details_are_also_gone_when_the_local_save_fails_and_try_again_still_works(store, launch):
    fs = FailingStore(store, fail=["enrollment"])
    h = launch(fs, client=CountingClient(store))
    _walk_to_review(h)
    h.page.primary()
    d = h.flow.ctl.draft
    assert not any((d.full_name, d.email, d.age, d.work_field)) and list(d.questions) == ["", "", ""]
    fs.fail.clear()
    h.page.primary()
    assert h.shell.page == "OB-8"
