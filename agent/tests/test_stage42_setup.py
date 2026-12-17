"""Stage 4.2: the setup flows in the real shell, headless (display=False; no window is ever mapped).

Expected values come from the records, never from the code's output:
- `UX_USER_JOURNEYS.md` §2.4 (the router runs once per launch; in-flow transitions never consult it;
  authorize_home() is the only way into Home), §2.5 (setup transitions and save failures), §2.6 (the
  control's four read states and its no-write rules), §2.7 (re-consent: P2 first, close rules), §2.8
  (RS-8 / RS-8b), §2.9 (SI-F, UXD-29 A).
- `UX_INTERACTION_MODEL.md` §2.3 (Back/X per page), §2.4 (Enter/Esc), §3.3 (single-flight Confirm).
- `UX_REQUIREMENTS_TRACEABILITY.md` C2–C11, C13, C22–C34, C39 (a)(c)(d), C41–C45; REQ-PW, REQ-WB.
- Carry-forwards (session prompt §6): B = leaving Home for setup stops the tray and tears down the
  APP host (F14); C = no stale "activation shown" line (4.1 closure review C4).
The 30 Work background labels are typed below from REQ-WB WB-2, not imported from the code.
"""

import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

import pytest

from agent.src import consent_gate
from agent.src import enrollment_controller as ec
from agent.src.app import facts as F
from agent.src.app import router
from agent.src.app import validation as V
from agent.src.app.runtime import Worker
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui import notify
from agent.src.ui.design import tokens as T
from agent.src.ui.design.widgets import Checkbox, Dialog
from agent.tests.stage42_helpers import (CountingClient, FailingStore, FakeTray, Harness, INSTALL, texts,
                                         walk)

ENABLED_BYTES = bytes([0x02] + [0] * 11)
DISABLED_BYTES = bytes([0x03] + [0] * 11)
PASSWORD = "Sesame#2026x-open"       # 17 characters: 15 or more, a number and a symbol (D3 restored 2026-10-23)
ANSWERS = ("Mrs Nadia", "El Nasr Str", "Fluffy cat")
REPO = Path(__file__).resolve().parents[2]

# REQ-WB WB-2, typed from the user's instruction (C43).
WORK_LABELS = [
    "Not currently working", "Other / not listed", "Software development", "IT support / systems administration",
    "Cybersecurity", "Data analysis / business intelligence", "Data science / AI / machine learning",
    "Engineering", "Technical support / help desk", "Research / academia", "Healthcare / medicine",
    "Pharmacy / nursing / allied health", "Education / teaching / training", "Finance / banking / insurance",
    "Accounting / audit / tax", "Business management / operations", "Human resources / recruitment",
    "Sales / business development", "Customer service / call center", "Marketing / digital marketing",
    "Communications / public relations / media", "Design / UX/UI / creative work", "Architecture / construction",
    "Manufacturing / production", "Logistics / supply chain / procurement", "Retail / e-commerce",
    "Hospitality / tourism / food service", "Skilled trades / maintenance / technician",
    "Public administration / government / nonprofit", "Freelance / self-employed / entrepreneur",
]

# Design system §11 banned participant-facing words (the agreement text itself is UXD-9, not UI copy).
BANNED = ("epoch", "hook", "re-registration", "sqlite", "buffer", "mutex", "process", "thread", "python",
          "pyinstaller", "telemetry", "event stream", "scroll_px_s", "mouse_idle_s", "click_rate", "typing_wpm",
          "typing_error_rate", "active_time_s", "ram_pct", "app_category", "app_state", "keyboard_latency_ms",
          "heatmap_grid", "directive", "build spec", "§", "device hash", "dev-stub", "stage 1 client",
          "system hook error", "autostart", "registry", "run key", "enrollment", "consent record")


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


@pytest.fixture
def writes(monkeypatch):
    calls = []
    real = autostart.apply_autostart

    def spy(enable):
        calls.append(enable)
        return real(enable)

    monkeypatch.setattr(autostart, "apply_autostart", spy)
    return calls


@pytest.fixture
def launch(tk_root):
    made = []

    def make(store, **kw):
        h = Harness(tk_root, store, **kw)
        made.append(h)
        return h

    yield make
    for h in made:
        h.close()


def _seed(store, *, m1=False, agreement=None, m3=None, m4=False, p1=None, p2=None):
    if m1:
        store.set_client_state("enrollment", "dev-stub")
    if agreement == "valid":
        consent_gate.record(store, install_id=INSTALL)
    elif agreement == "version_changed":
        consent_gate.record(store, version="2000-01-01.v0", install_id=INSTALL)
    elif agreement == "install_changed":
        consent_gate.record(store, install_id="OTHER")
    if m3 is not None:
        store.set_client_state(F.SIGNIN_CHOICE_KEY, m3)
    if m4:
        store.set_client_state(F.SETUP_FINISHED_KEY, "1")
    if p1 is not None:
        store.set_client_state(F.ENROLLMENT_ATTEMPT_KEY, p1)
    if p2 is not None:
        store.set_client_state(F.RECONSENT_PENDING_KEY, p2)


def _get(store, key):
    v = store.get_client_state(key)
    return "" if v is None else v


def _walk_to_review(h):
    """OB-1 -> OB-7 through the real pages, entering valid details."""
    p = h.page
    p.primary()                                                   # OB-2
    h.page.primary()                                              # OB-3
    h.page.primary()                                              # OB-4
    h.page.agree_box.toggle()
    h.page.primary()                                              # OB-5
    p = h.page
    p.name.set("Amira Hassan")
    p.age.set("24")
    p.work.set_value("accounting_audit_tax")
    p.email.set("amira@example.com")
    p.password.set(PASSWORD)
    p.confirm.set(PASSWORD)
    p.primary()                                                   # OB-6
    p = h.page
    for i, (q, a) in enumerate(zip(("First teacher?", "Grandparents' street?", "First pet?"), ANSWERS)):
        p.questions[i].set(q)
        p.answers[i].set(a)
    p.primary()                                                   # OB-7
    assert h.shell.page == "OB-7"


def _buttons(page, text):
    return [w for w in walk(page) if getattr(w, "accessible_name", None) == text and w.winfo_exists()]


def _visible_buttons(page, text):
    return [b for b in _buttons(page, text) if b.winfo_manager()]


# ======================================================================== full onboarding (J1)

def test_j1_onboarding_in_d6_order_reaches_home_with_one_router_call(store, launch, writes):
    h = launch(store, client=CountingClient(store))
    seen = [h.shell.page]
    for _ in range(3):
        h.page.primary()
        seen.append(h.shell.page)
    _walk_to_review_from_ob4(h, seen)
    h.page.primary()                       # Confirm -> OB-8
    seen.append(h.shell.page)
    h.page.primary()                       # untouched Continue -> OB-9
    seen.append(h.shell.page)
    h.page.primary()
    seen.append(h.shell.page)              # OB-10
    h.page.primary()                       # Open GuardianX -> M4 -> authorize_home
    seen.append(h.shell.page)
    assert seen == ["OB-1", "OB-2", "OB-3", "OB-4", "OB-5", "OB-6", "OB-7", "OB-8", "OB-9", "OB-10", "home"]
    assert h.shell.router_calls == 1
    assert writes == []                    # Windows off and untouched: nothing written (C12 / SI-7)
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "off" and _get(store, F.SETUP_FINISHED_KEY) == "1"
    assert h.shell.mode == "app" and h.shell.tray_builds == 1
    assert h.sessions[0].start_calls == 0  # C32: no launch, no setup step starts a session


def _walk_to_review_from_ob4(h, seen):
    h.page.agree_box.toggle()
    h.page.primary()
    seen.append(h.shell.page)
    p = h.page
    p.name.set("Amira Hassan")
    p.age.set("24")
    p.work.set_value("accounting_audit_tax")
    p.email.set("amira@example.com")
    p.password.set(PASSWORD)
    p.confirm.set(PASSWORD)
    p.primary()
    seen.append(h.shell.page)
    p = h.page
    for i, a in enumerate(ANSWERS):
        p.questions[i].set(f"Question number {i + 1}?")
        p.answers[i].set(a)
    p.primary()
    seen.append(h.shell.page)


def _marker_labels(root):
    return [w for w in walk(root) if isinstance(w, tk.Label) and w.cget("text") == T.DEV_MARKER]


def _shown(w):
    """Packed/placed all the way up to its window. Test windows stay withdrawn (the harness forbids showing one), so
    winfo_viewable() is always false here; the managed chain plus the requested sizes are what can be checked."""
    while w is not None and w.winfo_toplevel() is not w:
        if not w.winfo_manager():
            return False
        w = w.master
    return True


def test_every_onboarding_screen_shows_the_development_marker_and_the_footer_fits(store, launch):
    # Host smoke 2026-10-17: OB-10 ("You're all set") lacked the marker. Real widgets, not a source string.
    h = launch(store, client=CountingClient(store))

    class Checked(list):
        def append(self, page):
            super().append(page)
            self.check()

        def check(self):
            h.shell.root.update_idletasks()
            page = h.shell.page
            labels = [m for m in _marker_labels(h.shell.root) if _shown(m)]
            assert labels, f"{page}: no visible development marker"
            for m in labels:
                assert m.cget("text") == T.DEV_MARKER and m.cget("fg") != m.cget("bg"), page   # legible, not hidden
            if h.page.rail is None:        # centred page: nothing may be pushed out of the footer at the minimum window
                f, d = h.page.footer, h.page.design
                needed = f.left.winfo_reqwidth() + f.right.winfo_reqwidth() + 4 * d.px(T.XXL)
                width = h.shell.root.minsize()[0]
                assert needed <= width, f"{page}: footer needs {needed}px but the minimum window is {width}px"
                assert f.left.winfo_reqheight() <= d.px(T.FOOTER_HEIGHT), f"{page}: footer content taller than the footer"
                for m in labels:           # the marker is wrapped to fit the body at the minimum window
                    assert m.winfo_reqwidth() + 2 * d.px(T.XXL) <= width, f"{page}: marker wider than the window"

    seen = Checked([h.shell.page])
    seen.check()
    for _ in range(3):
        h.page.primary()
        seen.append(h.shell.page)
    _walk_to_review_from_ob4(h, seen)
    h.page.primary()                       # Confirm -> OB-8
    seen.append(h.shell.page)
    h.page.primary()                       # Continue -> OB-9
    seen.append(h.shell.page)
    h.page.primary()
    seen.append(h.shell.page)              # OB-10
    assert list(seen) == ["OB-1", "OB-2", "OB-3", "OB-4", "OB-5", "OB-6", "OB-7", "OB-8", "OB-9", "OB-10"]
    assert h.page.rail is None and _buttons(h.shell.root, "Open GuardianX")


def test_ob10_carries_the_marker_text_and_a_working_back_and_open_button(store, launch):
    _seed(store, m1=True, agreement="valid", m3="off")
    h = launch(store)
    h.page.primary()
    assert h.shell.page == "OB-10"
    assert T.DEV_MARKER in texts(h.shell.root)
    assert "You’re all set" in texts(h.shell.root)
    assert _buttons(h.shell.root, "Open GuardianX") and _buttons(h.shell.root, "Back")


def test_nothing_is_written_before_confirm(store, launch):
    fs = FailingStore(store)
    h = launch(fs)
    _walk_to_review(h)
    assert fs.writes == []                 # finding J: agreeing and filling forms writes nothing
    assert h.shell.tray is None and h.shell.app_host is None


def test_agreeing_without_the_tick_shows_the_reason_and_stays(store, launch):
    h = launch(store)
    for _ in range(3):
        h.page.primary()
    h.page.primary()
    assert h.shell.page == "OB-4"
    assert "tick the box" in h.page.agree_error.cget("text")
    assert h.flow.ctl.draft.agreed is False


def test_the_agreement_is_marked_as_a_draft_next_to_the_development_marker(store, launch):
    h = launch(store)
    for _ in range(3):
        h.page.primary()
    words = texts(h.shell.root)
    assert f"Version {consent_gate.CONSENT_VERSION} · Draft — not approved for study use" in words
    assert "Draft agreement — not approved for study use" in words
    assert "Development build — not connected to the study server" in words
    from agent.src.agreement_draft import CONSENT_TEXT
    assert h.page.viewer.get_text() == CONSENT_TEXT.strip()


# ======================================================================== validation (D1, D3, WB, UXD-15)

@pytest.mark.parametrize("name", ["محمد عبد الله", "Jean-Luc O'Neil", "María José García López", "Nguyễn Văn A",
                                  "Mary-Jane D’Arcy", "Cher", "Al", "A" * 100, "  Amira   Hassan  ",
                                  "J. R. R. Tolkien 3rd", "می\u200cخواهم"])
def test_d1_full_names_that_pass(name):
    assert V.full_name_error(name) is None


@pytest.mark.parametrize("name", ["", "   ", "A", "A" * 101, "Ami\u202era", "Ami\tra", "Ami\nra", "12345", "!!!",
                                  "Amira\u2066x", "Amira\u200bHassan"])
def test_d1_full_names_that_fail(name):
    assert V.full_name_error(name) is not None


def test_d1_whitespace_is_trimmed_and_collapsed():
    assert V.normalise_full_name("  Amira \u3000  Hassan ") == "Amira Hassan"


# D3 restored 2026-10-23 (owner directive R1): the number and the symbol are required again and the length is Policy
# P06's 15 (D3 had asked for 10). Expected values are written from the rule, not from the function.
@pytest.mark.parametrize("pw, ok", [
    ("Abcdefghij#123", False),         # 14 characters with a number and a symbol: one too short
    ("Abcdefghijk#123", True),         # exactly 15, with a number and a symbol
    ("Abcdefghijklmn#", False),        # 15 characters, a symbol, NO number
    ("Abcdefghijklmn1", False),        # 15 characters, a number, NO symbol
    ("abcdefghijklmno", False),        # 15 letters only
    ("               ", False),        # 15 spaces: a space is neither a letter, a number nor a symbol
    ("Abcdefghijkl€12", True),         # 15 characters; a Unicode symbol (the euro sign) counts
    ("Abcdefghijkl_12", True),         # the underscore is punctuation
    ("Abcdefghijkl 12!", True),        # 16 characters; an inner space is an ordinary character
    ("é" * 14 + "1!", True),           # 16 characters, accented letters count as characters
    ("a" * 62 + "1!", True),           # 64 characters are accepted (P06)
    ("a" * 254 + "1!", True),          # 256 is the largest accepted length
    ("a" * 255 + "1!", False),         # 257 is refused
    ("", False),
])
def test_d3_password_rules(pw, ok):
    assert (V.password_error(pw) is None) is ok


def test_d3_the_checklist_lists_the_three_conditions_in_order():
    assert V.PASSWORD_MIN == 15 and V.PASSWORD_ACCEPTED_MAX_AT_LEAST >= 64 and V.PASSWORD_MAX == 256
    assert V.PASSWORD_RULES == ("At least 15 characters", "At least one number (0–9)",
                                "At least one symbol, such as ! ? # or @")
    assert V.password_checks("a" * 15) == (True, False, False) and V.password_checks("a" * 14 + "1") == (True, True, False)
    assert V.password_checks("1!") == (False, True, True) and V.password_checks("") == (False, False, False)
    assert V.MSG_PASSWORD == "Your password needs all three things listed below it."


@pytest.mark.parametrize("age, ok", [("18", True), ("100", True), ("17", False), ("101", False), ("2x", False),
                                     ("", False), ("24.5", False), ("٢٤", False)])
def test_age_is_a_whole_number_from_18_to_100(age, ok):
    assert (V.age_error(age) is None) is ok


def test_uxd15_questions_differing_only_by_case_space_or_punctuation_are_the_same():
    q_err, _ = V.recovery_errors(["What is my pet's name?", "what is my pets name", "Where was I born?"],
                                 ["aaaa", "bbbb", "cccc"])
    assert q_err[0] is None and q_err[1] is not None and q_err[2] is None


def test_decision16_answers_differing_only_by_capitals_and_spaces_are_the_same():
    _, a_err = V.recovery_errors(["Q1?", "Q2?", "Q3?"], ["Mrs Nadia", "x" * 4, "mrsnadia "])
    assert a_err[2] is not None and "question 1" in a_err[2]
    _, a_err = V.recovery_errors(["Q1?", "Q2?", "Q3?"], ["abc", "abcd", "abce"])
    assert a_err[0] == V.MSG_ANSWER


def test_c43_exactly_the_30_work_backgrounds_in_order_readonly_unique_no_student(store, launch):
    h = launch(store)
    for _ in range(3):
        h.page.primary()
    h.page.agree_box.toggle()
    h.page.primary()
    select = h.page.work
    assert list(select.combo.cget("values")) == WORK_LABELS
    assert len(set(select.labels)) == 30 and len(set(select.identifiers)) == 30
    assert not set(select.labels) & set(select.identifiers)
    assert all("student" not in x.casefold() for x in select.labels + select.identifiers)
    assert str(select.combo.cget("state")) == "readonly"
    assert select.value() == "" and select.combo.get() == "Choose one…"


def test_c44_work_background_required_then_stored_as_identifier_shown_as_label(store, launch):
    client = CountingClient(store)
    h = launch(store, client=client)
    for _ in range(3):
        h.page.primary()
    h.page.agree_box.toggle()
    h.page.primary()
    p = h.page
    p.name.set("Amira Hassan"); p.age.set("24"); p.email.set("a@example.com")
    p.password.set(PASSWORD); p.confirm.set(PASSWORD)
    p.primary()
    assert h.shell.page == "OB-5" and p.work.error == "Choose your work background."
    p.work.combo.current(WORK_LABELS.index("Accounting / audit / tax"))
    p.work._chosen()
    p.primary()
    assert h.flow.ctl.draft.work_field == "accounting_audit_tax"
    p = h.page
    for i, a in enumerate(ANSWERS):
        p.questions[i].set(f"Question {i}?"); p.answers[i].set(a)
    p.primary()
    assert "Accounting / audit / tax" in texts(h.page) and "accounting_audit_tax" not in texts(h.page)
    h.page.primary()
    assert client.calls[0]["work_field"] == "accounting_audit_tax"


@pytest.mark.parametrize("value", ["Accounting", "accounting / audit / tax", "Accounting / audit / tax", "nurse",
                                   "unknown_id"])
def test_c45_unknown_or_free_text_value_is_never_mapped(store, launch, value):
    h = launch(store)
    h.flow.ctl.draft.work_field = value
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    assert h.page.work.value() == "" and h.page.work.combo.get() == "Choose one…"
    h.page.primary()
    assert h.page.work.error == "Choose your work background." and h.shell.page == "OB-5"


def test_ob5b_all_problems_shown_at_once_and_focus_moves_to_the_first(store, launch):
    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    p = h.page
    p.name.set("Amira Hassan"); p.age.set("16"); p.email.set("amira@example"); p.password.set(PASSWORD)
    p.confirm.set(PASSWORD + "x")
    p.primary()
    assert p.age.error == V.MSG_AGE_UNDER and p.work.error and p.email.error == V.MSG_EMAIL
    assert p.confirm.error == V.MSG_CONFIRM and p.name.error == ""
    assert p.banner_widget.title_label.cget("text") == "Please fix 4 things to continue"


# ======================================================================== REQ-PW (C41, C42)

def _account_page(h):
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    return h.page


def test_c41_password_fields_concealed_by_default_and_toggled_independently(store, launch):
    h = launch(store)
    p = _account_page(h)
    p.password.set(PASSWORD); p.confirm.set("other#Value1")
    assert p.password.entry.cget("show") == "•" and p.confirm.entry.cget("show") == "•"
    assert p.password.eye.accessible_name == "Show password"
    assert p.confirm.eye.accessible_name == "Show confirmation password"
    assert p.password.eye.tooltip.text == "Show password"
    p.password.entry.icursor(3)
    p.password.eye._key_toggle(None)                                  # Space / Enter on the focused eye
    assert p.password.entry.cget("show") == "" and p.confirm.entry.cget("show") == "•"
    assert p.password.eye.accessible_name == "Hide password" and p.password.eye.tooltip.text == "Hide password"
    assert p.password.get() == PASSWORD and p.password.entry.index("insert") == 3
    assert p.password.error == "" and h.shell.page == "OB-5"           # no validate, no Continue
    p.password.eye._key_toggle(None)                                  # Enter/Space toggles back
    assert p.password.entry.cget("show") == "•"
    p.confirm.eye.toggle()
    assert p.confirm.eye.accessible_name == "Hide confirmation password" and p.password.entry.cget("show") == "•"
    assert p.password.eye.cget("takefocus") in (1, "1")


@pytest.mark.parametrize("exit_path", ["back", "continue", "edit_return"])
def test_c42_both_fields_remasked_whenever_the_screen_is_shown_again(store, launch, exit_path):
    h = launch(store)
    p = _account_page(h)
    p.name.set("Amira Hassan"); p.age.set("24"); p.work.set_value("engineering"); p.email.set("a@example.com")
    p.password.set(PASSWORD); p.confirm.set(PASSWORD)
    p.password.eye.toggle(); p.confirm.eye.toggle()
    if exit_path == "back":
        p.back()
    else:
        p.primary()
    assert h.shell.page != "OB-5"
    h.flow.go("OB-5")
    assert h.page.password.entry.cget("show") == "•" and h.page.confirm.entry.cget("show") == "•"
    assert h.page.password.get() == PASSWORD                          # Back restores the draft (memory)


def test_c42_review_shows_entered_never_the_password_or_answers_and_logs_carry_none(store, launch, log_lines):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    words = texts(h.page)
    assert "Entered ✓" in words and words.count("Answer entered ✓") == 3
    assert not any(PASSWORD in w or any(a in w for a in ANSWERS) for w in words)
    h.page.primary()
    stored = [_get(store, k) for k in ("enrollment", F.ENROLLMENT_ATTEMPT_KEY, F.SIGNIN_CHOICE_KEY,
                                       *consent_gate.CONSENT_STATE_KEYS)]
    for secret in (PASSWORD, *ANSWERS):
        assert all(secret not in line for line in log_lines)
        assert all(secret not in v for v in stored)
    assert h.flow.ctl.draft.password == "" and h.flow.ctl.draft.answers == ["", "", ""]


# ======================================================================== Confirm (EN-3, EN-4; C22, C29, C34)

def test_double_confirm_makes_one_call_and_close_during_confirm_is_deferred(store, launch):
    entered, release = threading.Event(), threading.Event()

    class Slow(CountingClient):
        def enroll(self, payload):
            entered.set()
            release.wait(5)
            return super().enroll(payload)

    client = Slow(store)
    h = launch(store, client=client)
    _walk_to_review(h)
    h.shell.worker = Worker(h.shell.ui)
    h.page.primary()
    assert entered.wait(5)
    h.page.primary()                                                  # second press: nothing
    h.flow.on_enter_key()                                             # Enter while busy: nothing
    h.shell.on_close()                                                # X: deferred (EN-4)
    assert not h.shell.exited and h.page.footer.meta.cget("text") == "GuardianX will close when this finishes"
    assert not h.page.primary_button.enabled and not h.page.back_button.enabled
    release.set()
    deadline = time.time() + 5
    while h.flow.busy and time.time() < deadline:
        h.shell.ui.drain()
        time.sleep(0.01)
    assert len(client.calls) == 1
    assert h.shell.exited                                             # ok -> OB-8 -> X there exits
    assert store.is_enrolled()


def test_c34_p1_not_saved_shows_ob7c_back_and_edit_allowed_nothing_sent(store, launch):
    client = CountingClient(store)
    fs = FailingStore(store, fail=[F.ENROLLMENT_ATTEMPT_KEY])
    h = launch(fs, client=client)
    _walk_to_review(h)
    h.page.primary()
    assert client.calls == [] and h.page.state == ec.ENROLL_FAILED
    assert h.page.banner_widget.title_label.cget("text") == "Setup didn’t finish"
    assert h.page.back_button is not None and _buttons(h.page, "Edit Your details")
    h.page.back()
    assert h.shell.page == "OB-6"


def test_c22_c29_account_not_saved_freezes_details_and_try_again_never_calls_again(store, launch):
    client = CountingClient(store)
    fs = FailingStore(store, fail=["enrollment"])
    h = launch(fs, client=client)
    _walk_to_review(h)
    h.page.primary()
    assert h.page.state == ec.ACCOUNT_NOT_SAVED
    assert h.page.back_button is None and not _buttons(h.page, "Edit Your details")
    assert h.page.primary_button.accessible_name == "Try again"
    h.page.back()                                                     # Esc: no Back exists
    assert h.shell.page == "OB-7"
    h.page.primary()                                                  # still failing
    assert h.page.state == ec.ACCOUNT_NOT_SAVED
    fs.fail.clear()
    h.page.primary()
    assert len(client.calls) == 1 and h.shell.page == "OB-8"
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""


def test_ob7e_close_asks_first_and_the_next_launch_is_rs8(store, launch):
    client = CountingClient(store)
    h = launch(FailingStore(store, fail=["enrollment"]), client=client)
    _walk_to_review(h)
    h.page.primary()
    h.shell.on_close()
    dlg = h.flow.dialog
    assert isinstance(dlg, Dialog) and dlg.focus_target is dlg.buttons["stay"]   # safe default
    dlg.finish("go")
    assert h.shell.exited
    h2 = launch(store)
    assert h2.shell.route == router.R0_ENROLLMENT_RECOVERY and h2.shell.page == "RS-8"


def test_c1_c2_agreement_not_saved_blocks_on_ob7d_and_try_again_reaches_8_in_flow(store, launch):
    client = CountingClient(store)
    fs = FailingStore(store, fail=[consent_gate.CONSENT_AGREED_AT_KEY])
    h = launch(fs, client=client)
    _walk_to_review(h)
    h.page.primary()
    assert h.page.state == ec.AGREEMENT_NOT_SAVED and h.page.back_button is None
    for _ in range(3):                                                # Enter / Try again repeatedly
        h.flow.on_enter_key()
        assert h.shell.page == "OB-7"
    h.flow.on_escape()
    assert h.shell.page == "OB-7"
    assert h.shell.app_host_builds == 0 and FakeTray.instances == [] and h.shell.session_builds == 0
    fs.fail.clear()
    h.page.primary()
    assert h.shell.page == "OB-8" and h.shell.router_calls == 1 and len(client.calls) == 1


def test_c3_close_on_ob7d_then_reconsent_then_screen_9_in_flow(store, launch):
    h = launch(FailingStore(store, fail=list(consent_gate.CONSENT_STATE_KEYS)), client=CountingClient(store))
    _walk_to_review(h)
    h.page.primary()
    h.shell.on_close()
    assert h.shell.exited and h.flow.dialog is None                   # no dialog on OB-7d
    h2 = launch(store)
    assert h2.shell.route == router.R2_RECONSENT_STEP1 and h2.shell.page == "RC-1"
    assert h2.flow.reconsent_cause == consent_gate.MISSING
    h2.page.agree_box.toggle()
    h2.page.primary()
    assert h2.shell.page == "RC-2" and h2.shell.router_calls == 1
    h2.page.primary()                                                 # untouched Continue
    assert h2.shell.page == "OB-9" and _get(store, F.RECONSENT_PENDING_KEY) == ""
    assert FakeTray.instances == []


# ======================================================================== screen 8 (C6, C9, C10, C26)

def _to_ob8(store, launch, windows=None, **seed):
    _seed(store, m1=True, agreement="valid", **seed)
    return launch(store, windows=windows)


def test_c6_cant_tell_no_checkbox_continue_writes_nothing_m3_unchanged(store, launch, writes):
    h = _to_ob8(store, launch, windows=lambda: autostart.EFFECTIVE_UNKNOWN)
    assert h.shell.page == "OB-8" and h.page.control.mode == "cant_tell"
    assert not [w for w in walk(h.page) if isinstance(w, Checkbox)]
    h.page.primary()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "unchanged" and h.shell.page == "OB-9"


def test_c6_cant_tell_button_writes_once(store, launch, writes):
    autostart.set_registry_override({})
    h = _to_ob8(store, launch, windows=lambda: autostart.EFFECTIVE_UNKNOWN)
    _visible = _buttons(h.page, "Open at sign-in")
    _visible[0].invoke()
    assert writes == [True] and _get(store, F.SIGNIN_CHOICE_KEY) == "on"


def test_c10_off_in_windows_settings_no_checkbox_no_write_registry_unchanged(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    h = _to_ob8(store, launch)
    assert h.page.control.mode == "off_in_settings"
    assert not [w for w in walk(h.page) if isinstance(w, Checkbox)]
    assert "Turned off in Windows settings" in texts(h.page)
    h.page.primary()
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "unchanged"


def test_c26_back_from_9_reaches_8_with_no_router_call_and_untouched_continue_writes_nothing(store, launch, writes):
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="valid", m3="off")
    store.set_client_state(F.SIGNIN_CHOICE_AT_KEY, "2026-01-01T00:00:00+00:00")
    h = launch(store)
    assert h.shell.page == "OB-9"
    h.page.back()
    assert h.shell.page == "OB-8" and h.shell.router_calls == 1
    assert h.page.control.mode == "checkbox" and h.page.control.checkbox.checked is False
    h.page.primary()
    assert h.shell.page == "OB-9" and writes == []
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "off"
    assert _get(store, F.SIGNIN_CHOICE_AT_KEY) == "2026-01-01T00:00:00+00:00"
    h.page.back()
    h.page.control.checkbox.toggle()
    h.page.primary()
    assert writes == [True] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and h.shell.page == "OB-9"


def test_c8_refused_change_shows_the_result_view_and_continue_goes_to_9(store, launch, monkeypatch):
    autostart.set_registry_override({})

    def refuse(enable, command=None):
        raise PermissionError("policy")

    monkeypatch.setattr(autostart, "set_autostart", refuse)
    h = _to_ob8(store, launch)
    h.page.control.checkbox.toggle()
    h.page.primary()
    assert h.page.view == "result" and not [w for w in walk(h.page) if isinstance(w, Checkbox)]
    words = texts(h.page)
    assert "Windows didn’t accept this" in words and "Your choice" in words
    assert "Open GuardianX when I sign in" in words and not any("Saved" in w for w in words)
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "on"
    h.page.primary()
    assert h.shell.page == "OB-9"


def test_c9_m3_not_saved_never_advances_retry_writes_once_and_relaunch_is_the_explicit_choice(store, launch, writes):
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="valid")
    fs = FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY])
    h = launch(fs)
    h.page.control.checkbox.toggle()
    h.page.primary()
    assert h.page.view == "not_saved" and h.shell.page == "OB-8" and writes == [True]
    assert h.page.primary_button.accessible_name == "Try again"
    assert not any("saved" in w.casefold() and "couldn’t" not in w for w in texts(h.page))
    h.shell.on_close()                                               # X -> exit; next launch R3
    assert h.shell.exited
    h2 = launch(store)
    assert h2.shell.page == "OB-8" and h2.page.control.mode == "explicit"
    assert not [w for w in walk(h2.page) if isinstance(w, Checkbox)]
    assert not h2.page.primary_button.winfo_manager()                # no plain Continue
    _buttons(h2.page, "Keep opening GuardianX when I sign in")[0].invoke()
    assert writes == [True] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and h2.shell.page == "OB-9"


def test_c9_try_again_in_the_same_launch_writes_nothing_more(store, launch, writes):
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="valid")
    fs = FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY])
    h = launch(fs)
    h.page.control.checkbox.toggle()
    h.page.primary()
    fs.fail.clear()
    h.page.primary()
    assert writes == [True] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and h.shell.page == "OB-9"


def test_ob8_has_no_back_and_x_exits_with_windows_untouched(store, launch, writes):
    h = _to_ob8(store, launch)
    assert h.page.back_button is None
    h.shell.on_close()
    assert h.shell.exited and writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == ""


# ======================================================================== screen 10 (C23)

def test_c23_m4_not_saved_stays_on_10_and_never_builds_home(store, launch):
    _seed(store, m1=True, agreement="valid", m3="off")
    fs = FailingStore(store, fail=[F.SETUP_FINISHED_KEY])
    h = launch(fs)
    h.page.primary()
    assert h.shell.page == "OB-10"
    h.page.primary()
    assert h.shell.page == "OB-10" and h.shell.app_host_builds == 0 and FakeTray.instances == []
    assert "GuardianX couldn’t finish setting up" in texts(h.page)
    assert h.page.primary_button.accessible_name == "Try again"
    fs.fail.clear()
    h.page.primary()
    assert h.shell.mode == "app" and h.shell.app_host_builds == 1


# ======================================================================== RS-8 / RS-8b (C28)

def test_c28_rs8_start_again_opens_screen_1_with_an_empty_draft_and_no_call(store, launch):
    client = CountingClient(store)
    _seed(store, p1="dev-stub 2026-10-14T00:00:00+00:00")
    h = launch(store, client=client)
    assert h.shell.page == "RS-8"
    h.flow.ctl.draft.full_name = "left over"
    h.page.primary()
    assert h.shell.page == "OB-1" and h.flow.ctl.draft.full_name == "" and client.calls == []
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""


def test_c28_rs8b_for_a_server_client_attempt_offers_no_resubmission(store, launch):
    client = CountingClient(store)
    _seed(store, p1="server 2026-10-14T00:00:00+00:00")
    h = launch(store, client=client)
    assert h.shell.page == "RS-8b"
    labels = {getattr(w, "accessible_name", None) for w in walk(h.page)}
    assert "Start again" not in labels and "Try again" not in labels
    h.page.primary()
    assert h.shell.exited and client.calls == []
    assert _get(store, F.ENROLLMENT_ATTEMPT_KEY).startswith("server ")


def test_rs8b_footer_carries_the_development_marker_and_fits_the_minimum_window(store, launch):
    # Post-Phase-8 audit 2026-10-18: RS-8b is unreachable in the shipped build (dev-stub client only) but UXD-1 puts the
    # marker in every setup footer; reached here only by seeding a non-dev-stub attempt.
    _seed(store, p1="server 2026-10-14T00:00:00+00:00")
    h = launch(store, client=CountingClient(store))
    assert h.shell.page == "RS-8b"
    h.shell.root.update_idletasks()
    labels = [m for m in _marker_labels(h.shell.root) if _shown(m)]
    assert labels and labels[0].cget("text") == T.DEV_MARKER
    f, d = h.page.footer, h.page.design
    assert f.left.winfo_reqwidth() + f.right.winfo_reqwidth() + 4 * d.px(T.XXL) <= h.shell.root.minsize()[0]


def test_c34_rs8_clear_failure_stays_and_says_progress_not_saved(store, launch):
    _seed(store, p1="dev-stub 2026-10-14T00:00:00+00:00")
    h = launch(FailingStore(store, fail=[F.ENROLLMENT_ATTEMPT_KEY]))
    h.page.primary()
    assert h.shell.page == "RS-8" and "GuardianX couldn’t save your progress" in texts(h.page)


# ======================================================================== re-consent (C4, C5, C7, C11, C13, C24, C27, C33)

@pytest.mark.parametrize("cause, title", [("install_changed", "Please agree to the study again"),
                                          ("version_changed", "The study agreement has changed"),
                                          ("missing", "Please confirm your agreement")])
def test_reconsent_step1_intro_by_cause(store, launch, cause, title):
    _seed(store, m1=True, agreement=None if cause == "missing" else cause, m4=True)
    h = launch(store)
    assert h.shell.page == "RC-1" and title in texts(h.page)
    assert FakeTray.instances == [] and h.shell.app_host is None


def test_reconsent_not_now_asks_and_go_back_is_the_safe_default(store, launch):
    _seed(store, m1=True, agreement="version_changed", m4=True)
    h = launch(store)
    h.page.not_now.invoke()
    dlg = h.flow.dialog
    assert dlg.focus_target is dlg.buttons["stay"] and "Close GuardianX without agreeing?" in texts(dlg)
    dlg.finish("stay")
    assert not h.shell.exited
    h.shell.on_close()
    h.flow.dialog.finish("go")
    assert h.shell.exited and consent_gate.evaluate(store, current_install_id=INSTALL) != consent_gate.VALID


def test_c27_p2_not_saved_rc4_and_agreement_not_recorded(store, launch):
    _seed(store, m1=True, agreement="version_changed", m4=True)
    fs = FailingStore(store, fail=[F.RECONSENT_PENDING_KEY])
    h = launch(fs)
    h.page.agree_box.toggle()
    h.page.primary()
    assert h.shell.page == "RC-1" and "Your agreement wasn’t saved" in texts(h.page)
    assert consent_gate.evaluate(store, current_install_id=INSTALL) == consent_gate.VERSION_CHANGED


@pytest.mark.parametrize("m4, expected_page", [(True, "home"), (False, "OB-9")])
def test_step2_continue_clears_p2_then_home_or_screen_9(store, launch, writes, m4, expected_page):
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="install_changed", m4=m4, m3="off" if m4 else None)
    h = launch(store)
    h.page.agree_box.toggle()
    h.page.primary()
    assert h.shell.page == "RC-2"
    assert "Reinstalling GuardianX cleared this setting" in " ".join(texts(h.page))
    assert h.page.control.checkbox.checked is False                    # C12 / NEW-B6: unticked
    h.page.primary()
    assert h.shell.page == expected_page and writes == []
    assert _get(store, F.RECONSENT_PENDING_KEY) == ""
    assert h.shell.router_calls == 1


def test_c4_step2_closed_without_m4_exits_no_tray_p2_cleared_next_launch_resumes_setup(store, launch, writes):
    _seed(store, m1=True, agreement="valid", p2="missing")
    h = launch(store)
    assert h.shell.page == "RC-2"
    h.shell.on_close()
    assert h.shell.exited and FakeTray.instances == [] and h.shell.app_host_builds == 0
    assert _get(store, F.RECONSENT_PENDING_KEY) == "" and writes == []
    h2 = launch(store)
    assert h2.shell.page == "OB-8"


def test_c5_step2_closed_with_m4_hides_home_no_write_m3_unchanged(store, launch, writes):
    _seed(store, m1=True, agreement="valid", p2="version_changed", m4=True, m3="on")
    h = launch(store, windows=lambda: autostart.EFFECTIVE_ENABLED)
    h.shell.on_close()
    assert not h.shell.exited and h.shell.mode == "app" and h.shell.hidden
    assert h.shell.app_host is not None and FakeTray.instances
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and _get(store, F.RECONSENT_PENDING_KEY) == ""


def test_c33_p2_clear_failing_on_continue_stays_and_try_again_makes_no_windows_write(store, launch, writes):
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="valid", p2="install_changed", m4=True)
    fs = FailingStore(store, fail=[F.RECONSENT_PENDING_KEY])
    h = launch(fs)
    h.page.control.checkbox.toggle()
    h.page.primary()
    assert writes == [True]
    assert h.shell.page == "RC-2" and "GuardianX couldn’t save your progress" in texts(h.page)
    assert h.shell.app_host_builds == 0 and FakeTray.instances == []
    h.page.primary()
    assert writes == [True] and h.shell.page == "RC-2"
    fs.fail.clear()
    h.page.primary()
    assert writes == [True] and h.shell.page == "home"


def test_c33_p2_clear_failing_on_x_exits_without_a_tray_and_next_launch_is_r2b(store, launch):
    _seed(store, m1=True, agreement="valid", p2="install_changed", m4=True)
    h = launch(FailingStore(store, fail=[F.RECONSENT_PENDING_KEY]))
    h.shell.on_close()
    assert h.shell.exited and FakeTray.instances == []
    h2 = launch(store)
    assert h2.shell.route == router.R2B_RECONSENT_STEP2


def test_c7_cant_tell_on_step2(store, launch, writes):
    _seed(store, m1=True, agreement="valid", p2="install_changed")
    h = launch(store, windows=lambda: autostart.EFFECTIVE_UNKNOWN)
    assert h.page.control.mode == "cant_tell" and not [w for w in walk(h.page) if isinstance(w, Checkbox)]
    h.page.primary()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "unchanged"


def test_c11_version_update_while_windows_settings_disable_it_writes_nothing(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    _seed(store, m1=True, agreement="version_changed", m4=True, m3="on")
    h = launch(store)
    h.page.agree_box.toggle()
    h.page.primary()
    assert h.page.control.mode == "off_in_settings"
    assert "Your earlier choice is kept unless you change it." in " ".join(texts(h.page))
    h.page.primary()
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "on" and h.shell.page == "home"


def test_c13_version_update_keeps_a_verified_on_with_m3_on(store, launch, writes):
    run = {autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}
    autostart.set_registry_override(run)
    _seed(store, m1=True, agreement="version_changed", m4=True, m3="on")
    h = launch(store)
    h.page.agree_box.toggle()
    h.page.primary()
    assert h.page.control.mode == "checkbox" and h.page.control.checkbox.checked is True
    assert "This is already on in Windows. Untick it if you don’t want it." in texts(h.page)
    h.page.primary()
    assert writes == [] and autostart.effective_autostart_state() == autostart.EFFECTIVE_ENABLED


def test_legacy_version_update_with_no_decision_and_windows_on_gets_the_explicit_choice(store, launch, writes):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    _seed(store, m1=True, agreement="version_changed", m4=True)
    h = launch(store)
    h.page.agree_box.toggle()
    h.page.primary()
    assert h.page.control.mode == "explicit" and not h.page.primary_button.winfo_manager()


def test_c24_r2b_shows_step2_with_the_cause_lead_line_and_no_tray(store, launch):
    _seed(store, m1=True, agreement="valid", p2="version_changed", m4=True)
    h = launch(store)
    assert h.shell.route == router.R2B_RECONSENT_STEP2 and h.shell.page == "RC-2"
    words = " ".join(texts(h.page))
    assert "Your agreement is saved" in words and "One more question before you continue." in words
    assert "Your earlier choice is kept unless you change it." in words
    assert FakeTray.instances == [] and h.shell.app_host is None


def test_c24_the_windows_end_session_path_never_touches_the_step2_note():
    tray_src = (REPO / "agent" / "src" / "ui" / "tray.py").read_text(encoding="utf-8")
    assert "reconsent_pending" not in tray_src and "RECONSENT_PENDING" not in tray_src
    assert "set_client_state" not in tray_src


@pytest.mark.parametrize("m4, expected_page", [(True, "home"), (False, "OB-9")])
def test_c25_hard_kill_after_step1_resumes_step2_and_continue_reaches_the_stated_page(tmp_path, launch, m4,
                                                                                         expected_page):
    db = tmp_path / "scratch.sqlite"
    s = SqliteEpochStore(db)
    _seed(s, m1=True, agreement="version_changed", m4=m4, m3="off" if m4 else None)
    s.close()
    script = (
        "import sys, time\n"
        "from agent.src.buffer.sqlite_store import SqliteEpochStore\n"
        "from agent.src.enrollment_controller import EnrollmentController\n"
        f"s = SqliteEpochStore(r'{db}')\n"
        f"c = EnrollmentController(s, '{INSTALL}', 'DEV')\n"
        "assert c.record_reagreement('version_changed') == 'ok'\n"
        "print('ready', flush=True)\n"
        "time.sleep(60)\n"
    )
    kill_home = tmp_path / "kill_home"
    kill_home.mkdir()
    import os
    env = dict(os.environ, HOME=str(kill_home), USERPROFILE=str(kill_home), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.Popen([sys.executable, "-c", script], cwd=str(REPO), stdout=subprocess.PIPE, text=True,
                            env=env)
    try:
        lines = []
        while not lines or lines[-1] != "ready":
            line = proc.stdout.readline()
            assert line, f"the child ended early: {lines}"
            lines.append(line.strip())
    finally:
        proc.kill()                                                   # no handlers run
        proc.wait(10)
    s = SqliteEpochStore(db)
    try:
        autostart.set_registry_override({})
        h = launch(s)
        assert h.shell.route == router.R2B_RECONSENT_STEP2 and h.shell.page == "RC-2"
        h.page.primary()
        assert h.shell.page == expected_page
    finally:
        h.close()
        s.close()


# ======================================================================== SI-F (C30, C39)

def _legacy(store):
    _seed(store, m1=True, agreement="valid", m4=True)


def test_c30_keep_writes_nothing_records_on_and_opens_home(store, launch, writes):
    run = {autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'}
    autostart.set_registry_override(run, startup_approved={autostart.APP_NAME: ENABLED_BYTES})
    _legacy(store)
    h = launch(store)
    assert h.shell.route == router.R5M_SIGNIN_QUESTION and h.shell.page == "SI-F"
    assert h.shell.root.focus_get() is None or not hasattr(h.shell.root.focus_get(), "accessible_name")
    _buttons(h.page, "Keep opening GuardianX when I sign in")[0].invoke()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and h.shell.page == "home"
    assert run == {autostart.APP_NAME: '"C:\\x\\GuardianX.exe"'} and h.sessions[0].start_calls == 0


def test_c30_dont_writes_off_once_records_off_and_opens_home(store, launch, writes):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    _legacy(store)
    h = launch(store)
    _buttons(h.page, "Don’t open GuardianX when I sign in")[0].invoke()
    assert writes == [False] and _get(store, F.SIGNIN_CHOICE_KEY) == "off" and h.shell.page == "home"


def test_c30_x_hides_home_writes_nothing_and_asks_again_next_launch(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _legacy(store)
    h = launch(store)
    h.shell.on_close()
    assert h.shell.mode == "app" and h.shell.hidden and not h.shell.exited
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "" and run == {autostart.APP_NAME: "cmd"}
    h.close()
    h2 = launch(store)
    assert h2.shell.route == router.R5M_SIGNIN_QUESTION


def test_c39a_dont_refused_result_view_m3_off_continue_home_next_launch_not_sif(store, launch, monkeypatch):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})

    def refuse(enable, command=None):
        raise PermissionError("policy")

    monkeypatch.setattr(autostart, "set_autostart", refuse)
    _legacy(store)
    h = launch(store)
    _buttons(h.page, "Don’t open GuardianX when I sign in")[0].invoke()
    assert h.page.view == "result" and _get(store, F.SIGNIN_CHOICE_KEY) == "off"
    h.page.primary()
    assert h.shell.page == "home"
    h.close()
    h2 = launch(store)
    assert h2.shell.route == router.R5_HOME


def test_c39c_keep_with_m3_failing_not_saved_view_no_continue_x_hides_next_launch_sif(store, launch):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    _legacy(store)
    h = launch(FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY]))
    _buttons(h.page, "Keep opening GuardianX when I sign in")[0].invoke()
    assert h.page.view == "not_saved" and h.page.primary_button.accessible_name == "Try again"
    h.shell.on_close()
    assert h.shell.hidden and h.shell.mode == "app"
    h.close()
    assert launch(store).shell.route == router.R5M_SIGNIN_QUESTION


def test_c39d_dont_applied_with_m3_failing_next_launch_is_home_off_no_sif(store, launch):
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    _legacy(store)
    h = launch(FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY]))
    _buttons(h.page, "Don’t open GuardianX when I sign in")[0].invoke()
    assert h.page.view == "not_saved"
    h.shell.on_close()
    h.close()
    assert launch(store).shell.route == router.R5_HOME


# ======================================================================== close and keyboard (UXD-19, §2.4)

@pytest.mark.parametrize("steps", [1, 2, 3])
def test_x_on_screens_2_to_4_asks_leave_setup_with_stay_focused(store, launch, steps):
    h = launch(store)
    for _ in range(steps):
        h.page.primary()
    h.shell.on_close()
    dlg = h.flow.dialog
    assert dlg is not None and "Leave setup?" in texts(dlg) and dlg.focus_target is dlg.buttons["stay"]
    dlg.finish("stay")
    assert not h.shell.exited
    h.shell.on_close()
    h.flow.dialog.finish("go")
    assert h.shell.exited


def test_x_on_screen_1_exits_without_a_dialog(store, launch):
    h = launch(store)
    h.shell.on_close()
    assert h.shell.exited


def test_enter_is_the_primary_and_escape_is_back_in_setup(store, launch):
    h = launch(store)
    h.flow.on_enter_key()
    assert h.shell.page == "OB-2"
    h.flow.on_enter_key()
    assert h.shell.page == "OB-3"
    h.flow.on_escape()
    assert h.shell.page == "OB-2"
    h.shell._on_escape(None)
    assert h.shell.page == "OB-1"


def test_enter_on_a_focused_control_does_not_also_run_the_primary(store, launch):
    from agent.src.ui.design.widgets import is_self_activating

    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    assert is_self_activating(h.page.password.eye) and not is_self_activating(h.page.name.entry)


def test_start_session_is_unavailable_in_setup(store, launch):
    h = launch(store)
    h.page.primary()
    assert "Start session" not in texts(h.shell.root) and h.shell.tray is None and h.shell.session is None


def test_jargon_sweep_over_every_setup_page(store, launch):
    autostart.set_registry_override({})
    h = launch(store)
    from agent.src.app.setup_pages import PAGES

    h.flow.ctl.draft.agreed = True
    for key in PAGES:
        if key in ("RC-1", "RC-2"):
            h.flow.reconsent_cause = "install_changed"
        h.flow.go(key)
        viewer = getattr(h.page, "viewer", None)
        excluded = set(walk(viewer)) if viewer is not None else set()
        words = [t for w in walk(h.shell.root) if w not in excluded for t in texts_of(w)]
        for word in words:
            low = word.casefold()
            assert not any(b in low for b in BANNED), (key, word)


def texts_of(widget):
    try:
        t = widget.cget("text")
    except (tk.TclError, AttributeError):
        return []
    return [t] if isinstance(t, str) and t else []


# ======================================================================== carry-forwards B and C

def test_f14_leaving_home_for_setup_stops_the_tray_and_tears_down_the_app_host(store, launch):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    h = launch(store, windows=lambda: autostart.EFFECTIVE_ENABLED)
    assert h.shell.mode == "app" and len(FakeTray.instances) == 1
    tray = FakeTray.instances[0]
    store.set_client_state(F.RECONSENT_PENDING_KEY, "version_changed")    # e.g. H-4's re-route
    assert h.shell.reroute("H-4") is True
    assert tray.stopped is True and h.shell.tray is None and h.shell.app_host is None
    assert h.shell.mode == "setup" and h.shell.page == "RC-2" and h.shell.session is None
    assert h.shell.router_calls == 2 and h.sessions[0].start_calls == 0
    assert "Start session" not in texts(h.shell.root)


def test_f14_an_open_session_is_never_ended_silently_home_stays(store, launch, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    h = launch(store, windows=lambda: autostart.EFFECTIVE_ENABLED)
    FakeTray.instances[0].active = True
    store.set_client_state(F.RECONSENT_PENDING_KEY, "version_changed")
    assert h.shell.reroute("H-4") is False
    assert h.shell.mode == "app" and h.shell.tray is FakeTray.instances[0] and not FakeTray.instances[0].stopped
    assert any("a session is still open" in line for line in log_lines)


def test_c4_carry_forward_activate_while_visible_then_a_later_map_logs_no_timing_line(store, launch, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    h = launch(store)
    root = h.shell.root
    root.winfo_ismapped = lambda: 1                    # the window is already on screen
    h.shell.activate()
    assert h.shell._activation_pending is False
    h.shell._on_map(type("E", (), {"widget": root})())  # a later <Map> from another cause
    assert not any("activation shown" in line for line in log_lines)


def test_c4_carry_forward_activating_a_hidden_window_still_logs_the_timing_line(store, launch, log_lines):
    _seed(store, m1=True, agreement="valid", m4=True, m3="on")
    h = launch(store)
    root = h.shell.root
    root.winfo_ismapped = lambda: 0
    h.shell.activate()
    h.shell._on_map(type("E", (), {"widget": root})())
    assert sum("activation shown qpc=" in line for line in log_lines) == 1
    h.shell._on_map(type("E", (), {"widget": root})())
    assert sum("activation shown qpc=" in line for line in log_lines) == 1


def test_a_second_try_again_from_the_ob7c_banner_while_confirm_runs_does_nothing(store, launch):
    # EN-3: single-flight holds for every control that reaches Confirm, not only the footer button.
    entered, release = threading.Event(), threading.Event()

    class FailOnceThenSlow(CountingClient):
        def enroll(self, payload):
            if not self.calls:
                self.calls.append(dict(payload))
                raise RuntimeError("definite failure")
            entered.set()
            release.wait(5)
            return super().enroll(payload)

    client = FailOnceThenSlow(store)
    h = launch(store, client=client)
    _walk_to_review(h)
    h.page.primary()                                                  # -> OB-7c
    assert h.page.state == ec.ENROLL_FAILED
    try_again = _buttons(h.page.banner_widget, "Try again")[0]
    h.shell.worker = Worker(h.shell.ui)
    try_again.invoke()
    assert entered.wait(5)
    try_again.invoke()                                                # a second press while busy
    assert h.flow.busy and not h.page.primary_button.enabled          # still busy, still disabled
    release.set()
    deadline = time.time() + 5
    while h.flow.busy and time.time() < deadline:
        h.shell.ui.drain()
        time.sleep(0.01)
    assert len(client.calls) == 2 and h.shell.page == "OB-8"         # one failed call + one real call


# ======================================================================== 4.2 review F1, F2, F6

def _edit_account_then_back(h, **values):
    h.page._edit("OB-5")
    p = h.page
    for name, value in values.items():
        getattr(p, name).set(value)
    p.back()                                                          # Back: Continue's checks never ran
    assert h.shell.page == "OB-4"
    h.page.primary()                                                  # Agree and continue -> Review
    assert h.shell.page == "OB-7"


def test_f1_details_changed_through_edit_and_left_with_back_are_checked_before_anything_is_sent(store, launch):
    client = CountingClient(store)
    h = launch(store, client=client)
    _walk_to_review(h)
    _edit_account_then_back(h, email="", password="abc", confirm="different")
    h.page.primary()                                                  # Confirm
    assert client.calls == [] and _get(store, F.ENROLLMENT_ATTEMPT_KEY) == "" and not store.is_enrolled()
    assert h.shell.page == "OB-5"
    p = h.page
    assert p.email.error == V.MSG_EMAIL and p.password.error == V.MSG_PASSWORD and p.confirm.error == V.MSG_CONFIRM
    assert "Please fix 3 things to continue" in texts(p)


def test_f1_the_controller_refuses_an_invalid_draft_without_writing_or_sending(store):
    from agent.tests.test_stage42_foundations import _controller

    client = CountingClient(store)
    c = _controller(store, client)
    c.draft.password = c.draft.confirm_password = "abc"
    with pytest.raises(RuntimeError):
        c.confirm_enrollment()
    assert client.calls == [] and _get(store, F.ENROLLMENT_ATTEMPT_KEY) == ""


def _tk_values(root):
    import tkinter as _tk

    out = []
    for name in root.tk.splitlist(root.tk.call("info", "globals")):
        try:
            out.append(str(root.tk.globalgetvar(name)))
        except _tk.TclError:
            pass                                                      # an array or an unset variable
    return out


def test_f1_recovery_answers_changed_through_edit_are_checked_too(store, launch):
    client = CountingClient(store)
    h = launch(store, client=client)
    _walk_to_review(h)
    h.page._edit("OB-6")
    p = h.page
    p.answers[0].set("a")
    p.questions[1].set(p.questions[0].get())
    p.back()                                                          # OB-5
    h.page.primary()                                                  # its own values are valid -> Review
    assert h.shell.page == "OB-7"
    h.page.primary()
    assert client.calls == [] and h.shell.page == "OB-6"
    assert h.page.answers[0].error == V.MSG_ANSWER and h.page.questions[1].error


def test_f2_no_password_or_answer_remains_in_the_tk_interpreter(store, launch):
    import gc

    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    gc.collect()
    held = _tk_values(h.shell.root)
    assert not any(secret in v for v in held for secret in (PASSWORD, *ANSWERS)), "a secret is left in Tk"
    assert h.flow.ctl.draft.password == PASSWORD                      # the draft keeps it until Confirm
    h.page.primary()                                                  # Confirm -> the result clears the draft
    gc.collect()
    held = _tk_values(h.shell.root)
    assert not any(secret in v for v in held for secret in (PASSWORD, *ANSWERS))
    assert h.flow.ctl.draft.password == "" and h.flow.ctl.draft.answers == ["", "", ""]


def test_f2_back_still_restores_the_fields_from_the_draft(store, launch):
    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    h.page.password.set(PASSWORD)
    h.page.back()
    h.flow.go("OB-5")
    assert h.page.password.get() == PASSWORD


# Stage 4.4 ledger (2026-10-14): test_f6_the_legacy_settings_dialog_writes_nothing_when_windows_settings_turned_it_off was removed with the legacy Settings dialog
# (ui/settings.py, retired). Its guarantee is kept by test_stage44_settings.py::test_st6a_c10_off_in_windows_settings_no_box_no_write_action_registry_unchanged.


# ======================================================================== manual-row incident (2026-10-14)
# Launch 4 of the plan §4 Manual row (agent.log 11:45:29): on RC-2 the box was ticked, Windows refused the change,
# the result view replaced the question, and the next resize reached a label that view swap had destroyed -- a
# TclError, so the "GuardianX hit a problem in its window" box appeared. text_label binds its re-wrap to the
# PARENT's <Configure>; the swap destroys the label and keeps the parent.

class _PlainDesign:
    def px(self, value):
        return int(value)

    def font(self, style):
        return ("Segoe UI", 10)


def test_m1_a_text_label_resize_after_the_label_is_destroyed_raises_nothing_and_survivors_still_wrap(
        tk_root, monkeypatch):
    from agent.src.ui.design import tokens as T
    from agent.src.ui.design.widgets import text_label

    errors = []
    monkeypatch.setattr(tk_root, "report_callback_exception", lambda t, e, tb: errors.append(e))
    body = tk.Frame(tk_root)
    gone = text_label(body, _PlainDesign(), "the replaced view")
    kept = text_label(body, _PlainDesign(), "the view that stays")
    gone.destroy()
    body.event_generate("<Configure>", width=400, height=100)
    assert errors == []
    assert int(kept.cget("wraplength")) == max(120, min(T.READING_WIDTH, 400 - 4))
    body.destroy()


def test_m1_rc2_a_resize_after_a_refused_change_shows_the_result_view_without_a_window_error(
        store, launch, monkeypatch, log_lines):
    autostart.set_registry_override({})
    shown = []
    monkeypatch.setattr(notify, "show_error", lambda *a, **k: shown.append(a))

    def refuse(enable, command=None):
        raise PermissionError("blocked by the manual-check launcher")

    monkeypatch.setattr(autostart, "set_autostart", refuse)
    _seed(store, m1=True)                              # account saved, agreement not: R2, as in launch 4
    h = launch(store)
    assert h.shell.page == "RC-1"
    h.page.agree_box.toggle()
    h.page.primary()
    assert h.shell.page == "RC-2"
    h.page.control.checkbox.toggle()
    h.page.primary()
    assert h.page.view == "result"
    for w in walk(h.page):
        if w.winfo_exists():
            w.event_generate("<Configure>", width=640, height=200)
    h.shell.root.update()
    assert shown == [] and not [m for m in log_lines if "window error" in m]


# ======================================================================== manual retest (2026-10-14)
# The user snapped the window to the left half; every Continue put it back at its opening size, centred. Each
# page change re-showed the window with deiconify(), which on Windows re-applies the window's restore
# placement (the pre-snap rectangle) -- and would un-maximize a maximized one. A headless test cannot snap a
# window, so it pins the call that does it: a window already on screen is never re-shown by a page change.

@pytest.mark.parametrize("wm_state, reshown", [("normal", False), ("zoomed", False),
                                                ("withdrawn", True), ("iconic", True)])
def test_m2_continue_reshows_the_window_only_when_it_is_not_on_screen(store, launch, wm_state, reshown):
    h = launch(store)
    assert h.shell.page == "OB-1"
    root = h.shell.root
    calls = []
    root.state = lambda *a: wm_state
    root.deiconify = lambda: calls.append(1)        # recorded, never performed: no test shows a window
    h.shell.display = True
    h.page.primary()
    h.page.primary()
    h.page.primary()
    assert h.shell.page == "OB-4" and not h.shell.hidden
    assert calls == ([1, 1, 1] if reshown else [])


# ======================================================================== review round 5, F10 (2026-10-14)
# ScrollArea binds the mouse wheel for the whole application on <Enter> and unbinds it only on <Leave>. A page
# swap while the pointer is over the page destroys the scroll area with no <Leave>, so the next wheel notch ran
# _wheel on destroyed widgets: TclError, and the "GuardianX hit a problem in its window" box.

@pytest.mark.parametrize("via", ["enter_key_on_ob3", "review_edit_button"])
def test_f10_a_wheel_notch_after_a_page_swap_under_the_pointer_shows_no_window_error(
        store, launch, monkeypatch, log_lines, via):
    shown = []
    monkeypatch.setattr(notify, "show_error", lambda *a, **k: shown.append(a))
    h = launch(store)
    if via == "enter_key_on_ob3":
        h.page.primary()
        h.page.primary()
        assert h.shell.page == "OB-3"
    else:
        _walk_to_review(h)
    old = h.page.scroll
    # The pointer is over the page. A hidden test window gets no crossing events, so do exactly what the
    # canvas's <Enter> binding does.
    assert old._canvas.bind("<Enter>")
    old._canvas.bind_all("<MouseWheel>", old._wheel)
    try:   # Stage 4.6 hygiene: the application-wide binding is removed even when an assertion fails
        if via == "enter_key_on_ob3":
            h.shell._on_return(type("E", (), {"widget": h.shell.root})())
            assert h.shell.page == "OB-4"
        else:
            _buttons(h.page, "Edit Your details")[0].invoke()
            assert h.shell.page == "OB-5"
        assert not old.winfo_exists()
        h.page.scroll._canvas.event_generate("<MouseWheel>", delta=-120)   # before any <Enter> on the new page
        h.shell.root.update()
        assert shown == [] and not [m for m in log_lines if "window error" in m]
    finally:
        h.shell.root.unbind_all("<MouseWheel>")


# ======================================================================== D3 and OB-6 restored 2026-10-23 (owner directive R1, R2)
# The 2026-10-21 absence pins (test_p06_*) are replaced by these presence pins. Finding N8 stays OPEN: the restoration departs
# from Policy P06, and no exception is registered. Expected values are written from the rules, not from the code's output.
def test_r1_the_account_page_lists_three_conditions_and_ticks_them_one_by_one(store, launch):
    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    p = h.page
    assert [w.cget("text") for _icon, w in p.checks] == ["At least 15 characters", "At least one number (0–9)",
                                                          "At least one symbol, such as ! ? # or @"]

    def ticks():
        return [icon.cget("text") == T.G_CHECK for icon, _w in p.checks]

    p.password.set("a" * 15)
    assert ticks() == [True, False, False]
    p.password.set("a" * 14 + "1")
    assert ticks() == [True, True, False]
    p.password.set("a" * 14 + "1!")
    assert ticks() == [True, True, True]
    p.password.set("a1!")
    assert ticks() == [False, True, True]


def test_r1_a_password_missing_any_condition_is_refused_with_the_original_message(store, launch):
    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    for weak in ("Abcdefghijklmn#", "Abcdefghijklmn1", "Abcdefg#1", "abcdefghijklmno"):
        p = h.page
        p.name.set("Amira Hassan"), p.age.set("24"), p.work.set_value("accounting_audit_tax"), p.email.set("amira@example.com")
        p.password.set(weak)
        p.confirm.set(weak)
        p.primary()
        assert h.shell.page == "OB-5" and h.page.password.error == "Your password needs all three things listed below it."


def test_r1_a_password_containing_the_name_or_the_email_is_refused_on_the_account_page(store, launch):
    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    p = h.page
    p.name.set("Amira Hassan"), p.age.set("24"), p.work.set_value("accounting_audit_tax"), p.email.set("amirah@example.com")
    for personal in ("Amira#2026-fairly-long!", "x-HASSAN-1-yyyyyyy!", "zz-amirah-9-yyyyyyy!"):
        p.password.set(personal)
        p.confirm.set(personal)
        p.primary()
        assert h.shell.page == "OB-5" and h.page.password.error == V.MSG_PASSWORD_PERSONAL, personal


def test_r1_review_catches_a_password_that_stopped_being_valid_after_the_name_was_edited(store):
    draft = ec.Draft(full_name="Amira Hassan", age="24", work_field="accounting_audit_tax", email="amira@example.com",
                     password=PASSWORD, confirm_password=PASSWORD, questions=["Q1?", "Q2?", "Q3?"], answers=list(ANSWERS))
    assert V.draft_problem_page(draft) is None
    draft.full_name = "Sesame Openx"                                    # the password now contains a word of the name
    assert V.draft_problem_page(draft) == "OB-5"


def test_r2_the_recovery_page_is_back_between_the_account_and_the_review(store, launch):
    h = launch(store)
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    p = h.page
    p.name.set("Amira Hassan"), p.age.set("24"), p.work.set_value("accounting_audit_tax"), p.email.set("amira@example.com")
    p.password.set(PASSWORD)
    p.confirm.set(PASSWORD)
    p.primary()
    assert h.shell.page == "OB-6" and type(h.page).__name__ == "RecoveryQuestionsPage"
    assert len(h.page.questions) == 3 and len(h.page.answers) == 3
    h.page.back()
    assert h.shell.page == "OB-5"


def test_r2_all_ten_steps_are_counted_again(store):
    import agent.src.app.setup_pages as pages

    metas = {c.key: c.meta for c in vars(pages).values() if isinstance(c, type) and str(getattr(c, "key", "")).startswith("OB-")}
    metas.pop("OB-1", None)                                             # the welcome page has no step count
    assert metas["OB-2"] == "Step 2 of 10" and metas["OB-5"] == "Step 5 of 10" and metas["OB-6"] == "Step 6 of 10"
    assert metas["OB-7"] == "Step 7 of 10" and metas["OB-8"] == "Step 8 of 10" and metas["OB-9"] == "Step 9 of 10"
    assert metas["OB-10"] == "Step 10 of 10" and all(m.endswith("of 10") for m in metas.values())


def _to_recovery_page(h):
    h.flow.ctl.draft.agreed = True
    h.flow.go("OB-5")
    p = h.page
    p.name.set("Amira Hassan"), p.age.set("24"), p.work.set_value("accounting_audit_tax"), p.email.set("amira@example.com")
    p.password.set(PASSWORD)
    p.confirm.set(PASSWORD)
    p.primary()
    assert h.shell.page == "OB-6"
    return h.page


@pytest.mark.parametrize("question, answer, message", [
    ("First pet?", PASSWORD, V.MSG_ANSWER_PERSONAL),                            # the answer is the password
    ("First pet?", "my code: " + PASSWORD + " ok", V.MSG_ANSWER_PERSONAL),      # it contains the password
    ("First pet?", "amira hassan", V.MSG_ANSWER_PERSONAL),                      # it is the name
    ("First pet?", "Amira@Example.com", V.MSG_ANSWER_PERSONAL),                 # it is the email
    ("What is my first pet called?", "pet called", V.MSG_ANSWER_IN_QUESTION),   # it is a part of its own question
    ("First pet?", "abc", V.MSG_ANSWER),                                        # three characters
    ("First pet?", "a b c", V.MSG_ANSWER),                                      # spaces do not count towards the four
])
def test_r2_the_recovery_page_refuses_a_hardened_case_and_stays(store, launch, question, answer, message):
    h = launch(store)
    p = _to_recovery_page(h)
    p.questions[0].set(question), p.answers[0].set(answer)
    p.questions[1].set("Grandparents' street?"), p.answers[1].set("El Nasr Str")
    p.questions[2].set("First teacher?"), p.answers[2].set("Mrs Nadia")
    p.primary()
    assert h.shell.page == "OB-6" and h.page.answers[0].error == message


def test_r2_two_questions_or_two_answers_that_differ_only_by_case_space_or_width_are_refused(store, launch):
    h = launch(store)
    p = _to_recovery_page(h)
    p.questions[0].set("What is my pet's name?"), p.answers[0].set("Fluffy cat")
    p.questions[1].set("what is my pets name"), p.answers[1].set("ＦLUFFY  CAT")
    p.questions[2].set("Where was I born?"), p.answers[2].set("Cairo East")
    p.primary()
    assert h.shell.page == "OB-6"
    assert h.page.questions[1].error and "question 1" in h.page.questions[1].error
    assert h.page.answers[1].error and "question 1" in h.page.answers[1].error


def test_r2_the_enroll_call_carries_the_three_pairs_as_typed_and_nothing_stays_on_the_device(store, launch, log_lines):
    client = CountingClient(store)
    h = launch(store, client=client)
    _walk_to_review(h)
    h.page.primary()                                                              # Confirm
    sent = client.calls[0]["security_questions"]
    assert sent == [{"question": "First teacher?", "answer": "Mrs Nadia"},
                    {"question": "Grandparents' street?", "answer": "El Nasr Str"},
                    {"question": "First pet?", "answer": "Fluffy cat"}]
    draft = h.flow.ctl.draft
    assert draft.password == "" and draft.answers == ["", "", ""] and draft.questions == ["", "", ""] and not draft.has_secrets()
    assert all(secret not in line for line in log_lines for secret in (PASSWORD, *ANSWERS))
    assert all(secret not in value for key in ("enrollment", "consent_version") for value in [store.get_client_state(key) or ""]
               for secret in (PASSWORD, *ANSWERS))


def test_r2_a_secret_that_is_not_the_stored_text_never_leaves_the_review_page(store, launch):
    h = launch(store, client=CountingClient(store))
    _walk_to_review(h)
    words = texts(h.page)
    assert words.count("Answer entered ✓") == 3 and "Recovery questions" in words
    assert not any(secret in w for w in words for secret in (PASSWORD, *ANSWERS))
