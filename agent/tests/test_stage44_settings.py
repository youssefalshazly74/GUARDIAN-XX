"""Stage 4.4 (Phase 4): Settings and Windows integration, About, the agreement viewer, legacy retirement.

Every row here is tagged [4.4]. Expected values are typed from the records, never from the code:
- gallery `app.html` ST-1…ST-6 (copy), AB-1; `UX_USER_JOURNEYS.md` §2.6 (the control's modes and the
  "after an attempted change" table; "Settings never infers a decision"), §2.10 (W1–W9);
- `UX_REQUIREMENTS_TRACEABILITY.md` REQ-SI (SI-2, SI-6, SI-7, SI-8, SI-14, SI-17), REQ-WD (WD-1…WD-3),
  REQ-TS, C8, C10, C11, C30, C31, C35–C37;
- the user's decisions of 2026-10-14: D5 (UXD-11(b): no in-app withdrawal action, contact wording only;
  `UX_DECISIONS_AND_GAPS.md` r6.7) and the Support-information decision (log file location only; no
  support code, no version — STAGE_LOG I1 entry).
No window is shown: the real shell runs headless (display=False); a Map fails the test.
"""

import ast
import importlib.util
import sys
from pathlib import Path

import tkinter as tk

import pytest

import agent.src.main as main_mod
from agent.src import consent_gate
from agent.src import enrollment_controller as ec
from agent.src.agreement_draft import CONSENT_TEXT, DRAFT_LABEL
from agent.src.app import facts as F
from agent.src.app import router
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui import notify
from agent.src.ui.design.widgets import AgreementViewer, Checkbox, Dialog
from agent.tests.conftest import RecordingShell
from agent.tests.stage42_helpers import FailingStore, Harness, INSTALL, texts, walk

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "agent" / "src"
ENABLED_BYTES = bytes([0x02] + [0] * 11)
DISABLED_BYTES = bytes([0x03] + [0] * 11)
AGREED_AT = "2026-10-10T12:00:00+00:00"

# ---------------------------------------------------------------- copy, typed from gallery ST-1…ST-6
LABEL = "Open GuardianX when I sign in to Windows"
ON_LINE = "On — Windows will open GuardianX when you sign in."
OFF_LINE = "Off — GuardianX won’t open by itself when you sign in."
SUPPORT = ("GuardianX opens its window so you can start a session when you’re ready. It won’t start measuring "
           "until you select Start session. This is separate from your study agreement.")
APPLYING = "Applying…"
SAVED_OFF = "Saved. " + OFF_LINE
SAVED_ON = "Saved. " + ON_LINE
NOT_ACCEPTED = "Windows didn’t accept this change"
NOT_ACCEPTED_BODY = ("GuardianX couldn’t change whether it opens when you sign in. Nothing else was changed, and "
                     "it is still {state}. You can try again.")
CANT_TELL = "GuardianX can’t tell"
CANT_TELL_BODY = ("It couldn’t read whether Windows will open it when you sign in, so it can’t show the current "
                  "setting.")
CHOOSE_EITHER = "You can choose either option."
SAVED_DONT_OPEN = "Your choice: don’t open (saved). GuardianX can’t confirm Windows applied it."
OFF_IN_WINDOWS = "Turned off in Windows settings"
YOU_CHOSE_ON = "You chose to have GuardianX open when you sign in, but"
# Starts at "is": after "…but it" when the decision is "on", after "It" otherwise (ST-6a).
OFF_IN_WINDOWS_REST = ("is turned off in Windows’ Startup settings, so Windows won’t open it. GuardianX won’t "
                       "change that for you. To turn it back on, use Windows Settings › Apps › Startup.")
MISMATCH = "Your choice isn’t set in Windows"
MISMATCH_ON = "You chose to have GuardianX open when you sign in, but Windows isn’t set to do that now."
MISMATCH_OFF = "You chose not to have GuardianX open when you sign in, but Windows is still set to open it."
APPLY_AGAIN = "Apply my choice again"
# 2026-10-21 (N1, O-5): D5 superseded; the approved withdraw-and-delete wording (a draft for the study team, C14).
TAKING_PART = ("You can stop taking part at any time. Withdraw and delete removes everything GuardianX saved on this "
               "computer — the summaries, their backups, the log and the key that protects them — and closes "
               "GuardianX. It can’t be undone.")
CONTACT_PLACEHOLDER = "[ Study team contact route — not yet provided ]"
ACCOUNT_SET_UP = "Finished on this computer — development build, no study account"


class Unreadable(dict):
    def __contains__(self, key):
        raise PermissionError("denied")


class DeferredWorker:
    """Holds a job until the test runs it, so the busy state (ST-2) can be observed."""

    busy = False

    def __init__(self):
        self.pending = []

    def submit(self, job, on_done):
        self.pending.append((job, on_done))
        return True

    def run(self):
        job, on_done = self.pending.pop(0)
        try:
            result, error = job(), None
        except BaseException as exc:  # noqa: BLE001 - delivered like the real worker
            result, error = None, exc
        on_done(result, error)


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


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


def _seed(store, *, m3=None, m4=True, agreement="valid"):
    store.set_client_state("enrollment", "dev-stub")
    if agreement == "valid":
        consent_gate.record(store, install_id=INSTALL, agreed_at=AGREED_AT)
    elif agreement == "version_changed":
        consent_gate.record(store, version="2000-01-01.v0", install_id=INSTALL, agreed_at=AGREED_AT)
    if m3 is not None:
        store.set_client_state(F.SIGNIN_CHOICE_KEY, m3)
        store.set_client_state(F.SIGNIN_CHOICE_AT_KEY, "2026-10-01T00:00:00+00:00")
    if m4:
        store.set_client_state(F.SETUP_FINISHED_KEY, "1")


def _get(store, key):
    v = store.get_client_state(key)
    return "" if v is None else v


def _settings(h):
    h.shell.show_app_page("settings")
    return h.shell.app_pages["settings"]


def _words(widget):
    return " ".join(texts(widget))


def _boxes(page):
    return [w for w in walk(page) if isinstance(w, Checkbox) and w.winfo_exists()]


def _btn(page, text):
    found = [w for w in walk(page) if getattr(w, "accessible_name", None) == text and w.winfo_exists()]
    assert found, f"no button {text!r} in {texts(page)}"
    return found[0]


def _has_btn(page, text):
    return any(getattr(w, "accessible_name", None) == text and w.winfo_exists() for w in walk(page))


def _page_buttons(page):
    return [w for w in walk(page) if hasattr(w, "invoke") and getattr(w, "accessible_name", None)
            and w.winfo_exists()]


# ============================================================ [4.4] ST-1 / ST-3: verified on and off

def test_st1_verified_on_with_decision_shows_a_ticked_box_and_writes_nothing(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    boxes = _boxes(page)
    assert len(boxes) == 1 and boxes[0].text == LABEL and boxes[0].checked is True
    words = _words(page)
    assert ON_LINE in words and SUPPORT in words and "When you sign in to Windows" in words
    assert not _has_btn(page, APPLY_AGAIN)
    assert writes == [] and run == {autostart.APP_NAME: "cmd"}


def test_st_verified_off_shows_an_unticked_box(store, launch, writes):
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    boxes = _boxes(page)
    assert len(boxes) == 1 and boxes[0].checked is False
    assert OFF_LINE in _words(page) and ON_LINE not in _words(page)
    assert writes == []


def test_st3_turning_it_off_applies_reads_back_records_the_decision_and_says_saved(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    _boxes(page)[0].toggle()
    assert writes == [False] and run == {}
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "off"
    assert _get(store, F.SIGNIN_CHOICE_AT_KEY) != "2026-10-01T00:00:00+00:00"
    words = _words(page)
    assert SAVED_OFF in words and ON_LINE not in words
    assert _boxes(page)[0].checked is False


def test_st3_turning_it_on_from_off_writes_once_and_says_saved(store, launch, writes):
    run = {}
    autostart.set_registry_override(run)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    _boxes(page)[0].toggle()
    assert writes == [True] and autostart.APP_NAME in run
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "on"
    assert SAVED_ON in _words(page) and _boxes(page)[0].checked is True


def test_st2_applying_shows_only_while_the_change_runs_and_the_box_is_locked(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    worker = DeferredWorker()
    h.shell.worker = worker
    _boxes(page)[0].toggle()
    assert APPLYING in _words(page) and writes == []          # nothing has run yet
    _boxes(page)[0].toggle()                                  # locked: a second toggle does nothing
    assert len(worker.pending) == 1 and _boxes(page)[0].checked is False
    worker.run()
    assert APPLYING not in _words(page) and SAVED_OFF in _words(page) and writes == [False]


def test_st2_only_one_change_runs_at_a_time_whoever_asks(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    worker = DeferredWorker()
    h.shell.worker = worker
    page._toggled(False)
    page._apply(True)                                         # a second request while the first is running
    page._keep("on")
    assert len(worker.pending) == 1
    worker.run()
    assert writes == [False]


# ============================================================ [4.4] ST-4: the change is not in effect

def test_st4_a_refused_change_snaps_back_explains_and_offers_try_again(store, launch, writes, monkeypatch):
    run = {}
    autostart.set_registry_override(run)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)

    def refuse(enable, command=None):
        raise PermissionError("policy")

    monkeypatch.setattr(autostart, "set_autostart", refuse)
    _boxes(page)[0].toggle()
    words = _words(page)
    assert writes == [True] and run == {}
    assert _boxes(page)[0].checked is False                   # snapped back to the read-back state
    assert NOT_ACCEPTED in words and NOT_ACCEPTED_BODY.format(state="off") in words
    assert "Saved" not in words and ON_LINE not in words
    assert _get(store, "autostart") != "1"                   # the old record holds what took effect only
    # The same change again; M3 is not rewritten (C8). A sentinel timestamp makes a rewrite visible even within the
    # same second (V2 mutant 4.4-m survived the ISO-seconds comparison).
    store.set_client_state(F.SIGNIN_CHOICE_AT_KEY, "2000-01-01T00:00:00+00:00")
    _btn(page, "Try again").invoke()
    assert writes == [True, True] and _get(store, F.SIGNIN_CHOICE_AT_KEY) == "2000-01-01T00:00:00+00:00"


def test_st4_an_unverified_change_shows_cant_tell_never_saved(store, launch, writes, monkeypatch):
    run = {}
    autostart.set_registry_override(run)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)

    def lose_the_key(enable, command=None):
        autostart.set_registry_override(Unreadable())

    monkeypatch.setattr(autostart, "set_autostart", lose_the_key)
    _boxes(page)[0].toggle()
    words = _words(page)
    assert writes == [True]
    assert _boxes(page) == [] and CANT_TELL in words          # ST-5: no box for an unknown state
    assert "Saved" not in words and ON_LINE not in words and OFF_LINE not in words
    assert "GuardianX couldn’t check whether Windows accepted this" in words
    assert "Your choice: open at sign-in." in words
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})   # readable again (V2 mutant 4.4-j)
    _btn(page, "Check again").invoke()
    assert "Saved" not in _words(page) and ON_LINE in _words(page)


def test_st_a_choice_that_cannot_be_saved_never_says_saved(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY]))
    page = _settings(h)
    _boxes(page)[0].toggle()
    words = _words(page)
    assert "Your choice couldn’t be saved" in words and "Saved." not in words
    assert _get(store, F.SIGNIN_CHOICE_KEY) == "on"


# ============================================================ [4.4] ST-5 / C37: can't tell

def test_st5_c37_cant_tell_no_box_two_explicit_buttons_and_check_again(store, launch, writes):
    autostart.set_registry_override(Unreadable())
    _seed(store, m3=None)
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert _boxes(page) == []
    assert CANT_TELL in words and CANT_TELL_BODY in words and CHOOSE_EITHER in words
    for b in ("Open at sign-in", "Don’t open at sign-in", "Check again"):
        assert _has_btn(page, b)
    assert not _has_btn(page, APPLY_AGAIN)
    _btn(page, "Check again").invoke()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == ""
    _btn(page, "Open at sign-in").invoke()
    assert writes == [True]


def test_st5_w8b_a_saved_dont_open_is_shown_and_never_claimed_applied(store, launch, writes):
    autostart.set_registry_override(Unreadable())
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert SAVED_DONT_OPEN in words and CHOOSE_EITHER not in words
    assert _boxes(page) == [] and not _has_btn(page, APPLY_AGAIN)
    assert ON_LINE not in words and OFF_LINE not in words
    autostart.set_registry_override({})                        # readable "off" now
    _btn(page, "Check again").invoke()
    assert writes == [] and _boxes(page)[0].checked is False and OFF_LINE in _words(page)


# ============================================================ [4.4] ST-6a / C10: off in Windows settings

@pytest.mark.parametrize("m3", ["on", "off", None])
def test_st6a_c10_off_in_windows_settings_no_box_no_write_action_registry_unchanged(store, launch, writes, m3):
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    _seed(store, m3=m3)
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert _boxes(page) == [] and OFF_IN_WINDOWS in words and OFF_IN_WINDOWS_REST in words
    assert (YOU_CHOSE_ON in words) is (m3 == "on")             # the "You chose…" sentence only for "on"
    assert not _has_btn(page, APPLY_AGAIN)
    # No control on the page can write: press every button the page offers.
    for b in _page_buttons(page):
        if b.winfo_exists():
            b.invoke()
    assert writes == []
    assert run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    assert _get(store, F.SIGNIN_CHOICE_KEY) == ("" if m3 is None else m3)


def test_c10_check_again_after_the_participant_re_enables_it_in_windows_reads_on(store, launch, writes):
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override({autostart.APP_NAME: "cmd"}, startup_approved=approved)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    approved[autostart.APP_NAME] = ENABLED_BYTES               # the participant switched it on in Windows
    _btn(page, "Check again").invoke()
    boxes = _boxes(page)
    assert len(boxes) == 1 and boxes[0].checked is True and ON_LINE in _words(page) and writes == []


# ============================================================ [4.4] C11: P3-F13 x P3-F14

def test_c11_agreement_update_in_the_windows_disabled_state_writes_nothing_then_check_again_reads_on(
        store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    _seed(store, m3="on", agreement="version_changed")
    before = (dict(run), dict(approved), _get(store, F.SIGNIN_CHOICE_KEY), _get(store, F.SIGNIN_CHOICE_AT_KEY))
    h = launch(store)
    assert h.shell.page == "RC-1"
    h.page.agree_box.toggle()
    h.page.primary()                                          # step 1 agreed -> step 2
    assert h.shell.page == "RC-2" and h.page.control.mode == "off_in_settings"
    h.page.primary()                                          # untouched Continue
    assert h.shell.page == "home"
    after = (dict(run), dict(approved), _get(store, F.SIGNIN_CHOICE_KEY), _get(store, F.SIGNIN_CHOICE_AT_KEY))
    assert after == before and writes == []                   # byte-identical; apply_autostart 0 calls
    page = _settings(h)                                       # ST-6a
    assert OFF_IN_WINDOWS in _words(page) and "Windows Settings › Apps › Startup" in _words(page)
    approved[autostart.APP_NAME] = ENABLED_BYTES
    _btn(page, "Check again").invoke()
    assert _boxes(page)[0].checked is True and ON_LINE in _words(page) and writes == []


# ============================================================ [4.4] ST-6b / C8 / C36 and the C35 mirror

def test_st6b_c8_c36_decision_on_windows_off_shows_the_mismatch_never_on(store, launch, writes):
    run = {}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert MISMATCH in words and MISMATCH_ON in words and OFF_LINE in words and ON_LINE not in words
    assert _has_btn(page, APPLY_AGAIN) and _has_btn(page, "Keep it off")
    assert _boxes(page)[0].checked is False and writes == []
    _btn(page, APPLY_AGAIN).invoke()
    assert writes == [True] and autostart.APP_NAME in run
    assert MISMATCH not in _words(page) and _boxes(page)[0].checked is True


def test_st6b_keep_it_off_records_off_and_writes_nothing(store, launch, writes):
    autostart.set_registry_override({})
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    _btn(page, "Keep it off").invoke()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "off"
    assert _get(store, F.SIGNIN_CHOICE_AT_KEY) != "2026-10-01T00:00:00+00:00"
    assert MISMATCH not in _words(page)


def test_c35_mirror_decision_off_windows_on_offers_apply_again_or_keep_it_on(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run, startup_approved={autostart.APP_NAME: ENABLED_BYTES})
    _seed(store, m3="off")
    h = launch(store)
    assert h.shell.route == router.R5_HOME and writes == []        # not R5m: an answered question
    page = _settings(h)
    words = _words(page)
    assert MISMATCH in words and MISMATCH_OFF in words and _boxes(page)[0].checked is True
    _btn(page, "Keep it on").invoke()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and run == {autostart.APP_NAME: "cmd"}


def test_c35_apply_my_choice_again_turns_it_off_with_one_write(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    _btn(page, APPLY_AGAIN).invoke()
    assert writes == [False] and run == {} and _get(store, F.SIGNIN_CHOICE_KEY) == "off"


# ============================================================ [4.4] SI-2 / C30: no decision, Windows on

def test_si2_on_with_no_decision_offers_two_explicit_buttons_and_no_box(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3=None)
    h = launch(store)
    assert h.shell.page == "SI-F"                             # C30: launch asks first (R5m)
    h.page.close()                                            # X: nothing written; APP host hidden
    page = _settings(h)
    assert _boxes(page) == []
    assert _has_btn(page, "Keep opening GuardianX when I sign in")
    assert _has_btn(page, "Don’t open GuardianX when I sign in")
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == ""
    _btn(page, "Keep opening GuardianX when I sign in").invoke()
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "on" and run == {autostart.APP_NAME: "cmd"}


@pytest.mark.parametrize("windows", ["cant_tell", "off_in_settings"])
@pytest.mark.parametrize("m3", ["on", "off", None])
def test_cant_tell_and_off_in_windows_settings_never_offer_apply_my_choice_again(store, launch, writes, m3,
                                                                                 windows):
    if windows == "cant_tell":
        autostart.set_registry_override(Unreadable())
    else:
        autostart.set_registry_override({autostart.APP_NAME: "cmd"},
                                        startup_approved={autostart.APP_NAME: DISABLED_BYTES})
    _seed(store, m3=m3)
    h = launch(store)
    page = _settings(h)
    assert not _has_btn(page, APPLY_AGAIN) and _boxes(page) == [] and writes == []


# ============================================================ [4.4] C30 Settings side: nothing inferred

ROWS = {  # §2.10: (M3, Run, StartupApproved or None)
    "W1": ("on", {autostart.APP_NAME: "cmd"}, None),
    "W2": ("off", {}, None),
    "W4": (None, {}, None),
    "W5": ("on", {}, None),
    "W6": ("off", {autostart.APP_NAME: "cmd"}, None),
    "W7": ("on", {autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: DISABLED_BYTES}),
    "W8a": ("on", "unreadable", None),
    "W8b": ("off", "unreadable", None),
    "W9": (None, "unreadable", None),
}


@pytest.mark.parametrize("row", sorted(ROWS))
def test_c30_opening_settings_check_again_and_leaving_write_nothing_in_every_row(store, launch, writes, row):
    m3, run, approved = ROWS[row]
    run = Unreadable() if run == "unreadable" else dict(run)
    autostart.set_registry_override(run, startup_approved=None if approved is None else dict(approved))
    _seed(store, m3=m3)
    before = (_get(store, F.SIGNIN_CHOICE_KEY), _get(store, F.SIGNIN_CHOICE_AT_KEY), _get(store, "autostart"))
    h = launch(store)
    page = _settings(h)
    if _has_btn(page, "Check again"):
        _btn(page, "Check again").invoke()
    h.shell.show_app_page("home")
    _settings(h)
    h.shell.show_app_page("about")
    after = (_get(store, F.SIGNIN_CHOICE_KEY), _get(store, F.SIGNIN_CHOICE_AT_KEY), _get(store, "autostart"))
    assert writes == [] and after == before


def test_c30_no_launch_restart_close_or_re_agreement_writes_the_run_value(store, launch, writes, tk_root):
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3=None)                                     # legacy: M4, no M3, Run value live
    h = launch(store)
    assert h.shell.page == "SI-F"
    h.page.close()                                            # close
    h.close()
    h2 = launch(store)                                        # restart: asked again, nothing written
    assert h2.shell.page == "SI-F"
    h2.close()
    consent_gate.record(store, version="2000-01-01.v0", install_id=INSTALL)
    h3 = launch(store)                                        # re-agreement
    h3.page.agree_box.toggle()
    h3.page.primary()
    assert h3.shell.page == "RC-2"
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and _get(store, F.SIGNIN_CHOICE_KEY) == ""


def _calls_named(tree, names):
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if name in names:
                found.append(node.lineno)
    return found


def test_c30_static_scan_only_explicit_change_paths_write_the_run_value():
    """The Run value is written through apply_autostart / set_autostart only. In the running app the one
    caller is enrollment_controller (apply_signin_choice: an explicit change; retry_windows_change: Try
    again). The legacy Phase 2 wizard still contains two callers; it is unreachable from main.run()
    (asserted below) and is accounted for in Stage 4.5's S1–S16 record."""
    writers = {}
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if rel == "platform/autostart.py":
            continue
        lines = _calls_named(ast.parse(path.read_text(encoding="utf-8")), {"apply_autostart", "set_autostart"})
        if lines:
            writers[rel] = len(lines)
    assert writers == {"enrollment_controller.py": 2, "ui/onboarding/reconsent.py": 1,
                       "ui/onboarding/review.py": 1}
    # The two controller calls sit in the explicit-change methods only.
    tree = ast.parse((SRC / "enrollment_controller.py").read_text(encoding="utf-8"))
    owners = {fn.name for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef)
              and _calls_named(fn, {"apply_autostart"})}
    assert owners == {"apply_signin_choice", "retry_windows_change"}
    # main.run() reaches no legacy setup screen and no legacy Settings dialog.
    main_tree = ast.parse((SRC / "main.py").read_text(encoding="utf-8"))
    run_fn = next(fn for fn in main_tree.body if isinstance(fn, ast.FunctionDef) and fn.name == "run")
    assert _calls_named(run_fn, {"run_onboarding_cli", "run_reconsent_cli", "run_onboarding", "run_reconsent",
                                 "run_settings_cli", "SettingsDialog"}) == []


def test_c31_legacy_participant_with_windows_disabling_it_gets_home_and_st6a_never_r5m(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    _seed(store, m3=None)
    h = launch(store)
    assert h.shell.route == router.R5_HOME and h.shell.page == "home"
    page = _settings(h)
    assert OFF_IN_WINDOWS in _words(page) and _boxes(page) == []
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    h.close()
    approved[autostart.APP_NAME] = ENABLED_BYTES               # the participant re-enabled it in Windows
    h2 = launch(store)
    assert h2.shell.route == router.R5M_SIGNIN_QUESTION and writes == []


# ============================================================ [4.4] Account, Taking part, Support information

def test_st1_account_section_shows_only_local_facts_and_reads_the_agreement(store, launch):
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert "Your setup" in words and ACCOUNT_SET_UP in words and "Accepted 10 Oct 2026" in words
    keys = consent_gate.CONSENT_STATE_KEYS + (F.SIGNIN_CHOICE_KEY, F.SIGNIN_CHOICE_AT_KEY, "autostart",
                                              F.RECONSENT_PENDING_KEY, F.SETUP_FINISHED_KEY)
    before = {k: _get(store, k) for k in keys}
    _btn(page, "Read it").invoke()
    dialogs = [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog) and w.winfo_exists()]
    assert len(dialogs) == 1
    viewer = [w for w in walk(dialogs[0]) if isinstance(w, AgreementViewer)]
    assert viewer and viewer[0].get_text() == CONSENT_TEXT.strip()
    dwords = _words(dialogs[0])
    assert "Draft agreement — not approved for study use" in dwords
    assert f"Version {consent_gate.CONSENT_VERSION} · {DRAFT_LABEL}" in dwords
    assert dialogs[0].focus_target is dialogs[0].buttons["close"]       # Close is the default
    dialogs[0].finish("close")
    assert {k: _get(store, k) for k in keys} == before


def test_st1_taking_part_offers_withdraw_and_delete_confirmed_first(store, launch, writes):
    """SUPERSEDES D5 / UXD-11(b) (2026-10-21, finding N1, Policy P02/P04/P05, owner decision O-5): Settings offers one
    "Withdraw and delete my data" control. It asks first with Cancel as the safe choice, and pressing it writes and
    deletes nothing by itself. The study team's part stays a marked placeholder (C14)."""
    from agent.src.app.settings_page import TEAM_COPIES_PLACEHOLDER, WITHDRAW_BUTTON

    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert "Taking part" in words and TAKING_PART in words and CONTACT_PLACEHOLDER in words
    assert TEAM_COPIES_PLACEHOLDER in words
    names = [b.accessible_name for b in _page_buttons(page)]
    assert names.count(WITHDRAW_BUTTON) == 1
    page.withdraw_button.invoke()
    dialog = h.shell.withdraw_dialog
    assert dialog._safe == "cancel"                                       # Cancel is the safe default
    dialog.finish("cancel")
    assert writes == [] and _get(store, F.SIGNIN_CHOICE_KEY) == "off"     # nothing changed, nothing deleted


def test_st1_support_information_offers_a_sanitised_support_file_not_the_log_path(store, launch, tmp_path):
    """SUPERSEDES the 2026-10-14 decision (log file location only): Policy P12 (finding N10, owner decision O-5) --
    "Anything a participant sends to support SHALL be a sanitised support file produced by the software, never the
    database or a raw log." The page no longer shows the log's path; it saves a sanitised file where the participant
    chooses, and Cancel saves nothing."""
    from agent.src import logsafe
    from agent.src.app.settings_page import SUPPORT_BUTTON

    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    words = _words(page)
    assert "Support information" in words and str(notify.LOG_PATH) not in words
    assert "Support code" not in words and "Version 0." not in words
    assert [b.accessible_name for b in _page_buttons(page)].count(SUPPORT_BUTTON) == 1
    assert page.save_support_file(choose=lambda: "") is None                      # Cancel: nothing written
    notify.log(f"a synthetic line naming {tmp_path} and the user folder {notify.LOG_PATH}")
    target = tmp_path / "support.txt"
    assert page.save_support_file(choose=lambda: str(target)) == str(target)
    text = target.read_text(encoding="utf-8")
    assert text.startswith("GuardianX support file (sanitised") and logsafe.CHAIN_MARK not in text
    assert str(tmp_path) not in text and str(notify.LOG_PATH) not in text
    assert "SQLite format 3" not in text


# ============================================================ [4.4] WD-3 copy sweep

PROMISES = ("delete", "deletion", "erase", "withdraw", "withdrawal", "retention", "retain", "retained",
            "kept for", "removed from", "destroy")


@pytest.mark.parametrize("key", ["settings", "about"])
def test_wd3_settings_and_about_promise_no_deletion_withdrawal_or_retention(store, launch, key):
    """WD-3. The agreement TEXT is excluded: it is the illustrative draft (UXD-9, AG-*), marked DRAFT, and
    is audited separately (the participant-agreement claim audit); the viewer dialog is not opened here.

    Amended 2026-10-21 (N1, O-5): Settings now carries the withdraw-and-delete CONTROL, which describes what the
    program itself does on this computer -- so "delete"/"withdraw" are allowed there. A RETENTION promise (how long
    anything is kept) is still the study team's to make and stays forbidden on both pages (C14); About is unchanged."""
    _seed(store, m3="off")
    h = launch(store)
    h.shell.show_app_page(key)
    words = _words(h.shell.app_pages[key]).lower()
    allowed_on_settings = {"delete", "deletion", "withdraw", "withdrawal", "removed from"}
    for w in PROMISES:
        if key == "settings" and w in allowed_on_settings:
            continue
        assert w not in words, f"{key}: {w!r}"


# ============================================================ [4.4] About (AB-1) and the agreement viewer

def test_ab1_about_shows_the_twelve_features_never_recorded_agreement_and_contacts(store, launch):
    from agent.src.app.setup_pages import MEASURES, NEVER_RECORDED     # AB-1: "the same twelve items"

    _seed(store, m3="off")
    h = launch(store)
    h.shell.show_app_page("about")
    page = h.shell.app_pages["about"]
    words = _words(page)
    assert len(MEASURES) == 12
    from agent.src.app.content_blocks import check_groups     # the on-screen grouping covers every item exactly once
    assert check_groups(MEASURES)
    for item in MEASURES + NEVER_RECORDED:
        assert item in words
    assert "Recorded each minute while a session is measuring" in words and "Never recorded" in words
    assert f"Accepted 10 Oct 2026 · version {consent_gate.CONSENT_VERSION}" in words
    assert _has_btn(page, "Read the agreement")
    assert "Tech Support Team" in words and "Questions about the study" in words
    assert "Questions about the study, your agreement or your data: contact the study team." in words
    assert "[ Study team contact details — not yet provided ]" in words
    assert "Not built yet in this development build" not in words


def test_settings_and_about_are_no_longer_staged(store, launch):
    _seed(store, m3="off")
    h = launch(store)
    for key in ("settings", "about"):
        h.shell.show_app_page(key)
        assert "Not built yet in this development build" not in _words(h.shell.app_pages[key])


def test_ab1_read_the_agreement_opens_the_draft_viewer(store, launch):
    _seed(store, m3="off")
    h = launch(store)
    h.shell.show_app_page("about")
    _btn(h.shell.app_pages["about"], "Read the agreement").invoke()
    dialogs = [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog) and w.winfo_exists()]
    assert len(dialogs) == 1 and "Draft agreement — not approved for study use" in _words(dialogs[0])
    dialogs[0].finish("close")


# ============================================================ [4.4] legacy Settings retired

def test_the_legacy_settings_dialog_module_is_retired():
    assert importlib.util.find_spec("agent.src.ui.settings") is None
    assert not hasattr(main_mod, "run_settings_cli") and not hasattr(main_mod, "SettingsDialog")


def test_the_settings_flag_opens_the_normal_window_launch(tmp_path, monkeypatch):
    db_path = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(notify, "LOG_PATH", tmp_path / "agent.log")
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe", "--settings"])
    assert main_mod.main() == 0
    assert len(RecordingShell.instances) == 1
    assert RecordingShell.instances[0].route == router.R1_ONBOARDING_START
    log = (tmp_path / "agent.log").read_text(encoding="utf-8")
    assert "legacy setup flag redirected to the normal launch" in log and "--settings" in log


# ============================================================ [4.4] ledger: guarantees of the retired dialog's tests
# Each test below keeps the guarantee of a retired test of `ui/settings.py` (STAGE_LOG I1, test ledger).

def test_ledger_new_b6_saved_yes_windows_no_is_never_ticked(store, launch, writes):
    """Was test_autostart_reconsent::test_settings_shows_the_effective_state_not_the_saved_preference."""
    autostart.set_registry_override({})                       # Windows says no
    _seed(store, m3=None)
    store.set_client_state("autostart", "1")                  # the old record says yes
    h = launch(store)
    page = _settings(h)
    assert _boxes(page)[0].checked is False and OFF_LINE in _words(page) and ON_LINE not in _words(page)
    assert writes == []


def test_ledger_unknown_has_no_box_and_says_so(store, launch, writes):
    """Was ::test_settings_says_so_when_the_effective_state_cannot_be_read and
    ::test_settings_leaves_an_unknown_state_unticked (M21): unknown is never a tick, and is said in words."""
    autostart.set_registry_override(Unreadable())
    _seed(store, m3="on")
    store.set_client_state("autostart", "1")
    h = launch(store)
    page = _settings(h)
    assert _boxes(page) == [] and CANT_TELL in _words(page) and ON_LINE not in _words(page)


def test_ledger_not_in_effect_is_reported_not_recorded(store, launch, writes, monkeypatch):
    """Was ::test_settings_does_not_persist_a_setting_that_did_not_take_effect (M23, M24): the write returned,
    nothing changed; nothing may be claimed, the old record keeps what took effect, the page stays."""
    run = {}
    autostart.set_registry_override(run)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    monkeypatch.setattr(autostart, "set_autostart", lambda enable, command=None: None)
    _boxes(page)[0].toggle()
    words = _words(page)
    assert writes == [True] and NOT_ACCEPTED in words and "Saved" not in words
    assert _get(store, "autostart") != "1" and _boxes(page)[0].checked is False and OFF_LINE in words
    assert h.shell.page == "settings"


def test_ledger_settings_writes_and_removes_the_run_value(store, launch, writes):
    """Was test_onboarding_invariants::test_settings_dialog_writes_and_removes_the_run_value: the preference is
    changeable later in the app, and the old record holds the state that took effect."""
    run = {}
    autostart.set_registry_override(run)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    _boxes(page)[0].toggle()
    assert autostart.is_autostart_enabled() and _get(store, "autostart") == "1"
    _boxes(page)[0].toggle()
    assert not autostart.is_autostart_enabled() and _get(store, "autostart") == "0"
    assert writes == [True, False]


def test_ledger_a_refused_write_is_explained_without_internals(store, launch, writes, monkeypatch):
    """Was test_onboarding_invariants::test_settings_dialog_reports_a_registry_failure_to_the_user."""
    autostart.set_registry_override({})
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)

    def denied(enable, command=None):
        raise PermissionError("Access is denied")

    monkeypatch.setattr(autostart, "set_autostart", denied)
    _boxes(page)[0].toggle()
    words = _words(page)
    assert NOT_ACCEPTED in words
    for leak in ("Traceback", "PermissionError", ".py", "Access is denied"):
        assert leak not in words


# ============================================================ [4.4] hide notification texts (OS-1a…c, REQ-HD HD-2)

def test_hide_notification_texts_are_exactly_the_os1_mockups():
    """Plan §6 Scope "hide notification texts": typed from gallery app.html OS-1a/b/c, not from the code."""
    from agent.src.app.shell import HIDE_NOTICES

    assert HIDE_NOTICES == {
        "measuring": ("GuardianX is still measuring",
                      "The window is hidden, but your session is still running. Open GuardianX from the Start menu "
                      "or the arrow next to the clock to pause or end it."),
        "paused": ("Your session is paused",
                   "The window is hidden. Nothing is being recorded, and your session is still open. Open "
                   "GuardianX to resume or end it."),
        "idle": ("GuardianX is still running",
                 "Nothing is being measured. Open it again from the Start menu or the arrow next to the clock."),
    }


# ============================================================ [4.4] V3 findings (visual check, 2026-10-14)

def test_v3_1_no_full_log_path_is_shown_and_the_support_text_wraps(store, launch):
    """V3-1 (the path label clipped) is moot since 2026-10-21: P12 -- no full folder path is shown or sent; the
    support explanation that replaced it wraps with the column."""
    from agent.src.app.settings_page import SUPPORT_TEXT

    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    assert not [w for w in walk(page) if isinstance(w, tk.Label) and w.cget("text") == str(notify.LOG_PATH)]
    labels = [w for w in walk(page) if isinstance(w, tk.Label) and w.cget("text") == SUPPORT_TEXT]
    assert len(labels) == 1 and 0 < int(labels[0].cget("wraplength")) <= h.shell.design.px(1200)


def test_v3_2_a_refusal_gives_one_explanation_and_the_mismatch_returns_afterwards(store, launch, writes,
                                                                                  monkeypatch):
    """V3-2: after a refused change ST-4 alone explains it (gallery ST-4); the W5 mismatch line (ST-6b) returns
    once that explanation is dismissed or Settings is opened again."""
    autostart.set_registry_override({})
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)

    def refuse(enable, command=None):
        raise PermissionError("policy")

    monkeypatch.setattr(autostart, "set_autostart", refuse)
    _boxes(page)[0].toggle()
    words = _words(page)
    assert NOT_ACCEPTED in words and MISMATCH not in words and not _has_btn(page, APPLY_AGAIN)
    _btn(page.result_slot, "Dismiss").invoke()                # the participant closes the explanation
    assert MISMATCH in _words(page) and _has_btn(page, APPLY_AGAIN)
    h.shell.show_app_page("home")
    page = _settings(h)
    assert MISMATCH in _words(page) and NOT_ACCEPTED not in _words(page)


# ============================================================ [4.4] R1 findings (independent review round 1)

class RefusingWorker:
    busy = True

    def submit(self, job, on_done):
        return False


def test_r1_f1_a_stale_windows_record_never_offers_or_runs_a_second_write(store, launch, writes):
    """R1-F1 (SI-14, C10, §2.10 W7): Run absent + Windows' stale 'disabled' record -> Settings reads Off; a tick is a
    legitimate write, its read-back is 'off in Windows settings'; from then on no control may write again."""
    run = {}
    approved = {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    _seed(store, m3="off")
    h = launch(store)
    page = _settings(h)
    _boxes(page)[0].toggle()
    assert writes == [True]
    words = _words(page)
    assert OFF_IN_WINDOWS in words and NOT_ACCEPTED not in words and not _has_btn(page, "Try again")
    for b in _page_buttons(page):
        if b.winfo_exists():
            b.invoke()
    assert writes == [True] and approved == {autostart.APP_NAME: DISABLED_BYTES}


def test_r1_f2_a_choice_that_could_not_be_saved_is_not_followed_by_a_mismatch_prompt(store, launch, writes):
    """R1-F2 (§2.6 Settings column): 'Your choice couldn't be saved' + the true Windows state — not ST-6b built on
    the stale decision, whose 'Apply my choice again' would undo what the participant just did."""
    run = {autostart.APP_NAME: "cmd"}
    autostart.set_registry_override(run)
    _seed(store, m3="on")
    h = launch(FailingStore(store, fail=[F.SIGNIN_CHOICE_KEY]))
    page = _settings(h)
    _boxes(page)[0].toggle()                                  # untick: the write applies, the decision save fails
    words = _words(page)
    assert writes == [False] and "Your choice couldn’t be saved" in words
    assert MISMATCH not in words and not _has_btn(page, APPLY_AGAIN) and "Saved." not in words


def test_r1_f3_a_change_the_worker_cannot_take_never_leaves_saved_and_says_so(store, launch, writes):
    """R1-F3 (SI-6; design system §11): a refused submit shows no stale 'Saved.' and says nothing was changed."""
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    _boxes(page)[0].toggle()
    assert SAVED_OFF in _words(page)
    h.shell.worker = RefusingWorker()
    _boxes(page)[0].toggle()
    words = _words(page)
    assert "Saved." not in words and "GuardianX is busy" in words and writes == [False]
    assert _boxes(page)[0].checked is False


def test_r1_f6_nothing_but_mains_forwarders_imports_the_legacy_wizard():
    """R1-F6: the C30 claim also holds for indirect paths — no module imports the legacy wizard except the main.py
    forwarders, which only the unreachable run_*_cli functions call."""
    importers = set()
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("ui/onboarding/"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [("." * node.level) + (node.module or "")]
                names += [names[0] + "." + a.name for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            for n in names:
                if "ui.onboarding" in n or (rel.startswith("ui/") and n.startswith(".onboarding")) or \
                        (rel.startswith("ui/") and n == "..onboarding"):
                    importers.add(rel)
    assert importers == {"main.py"}
    main_tree = ast.parse((SRC / "main.py").read_text(encoding="utf-8"))
    owners = {fn.name for fn in main_tree.body if isinstance(fn, ast.FunctionDef)
              and any(isinstance(n, ast.ImportFrom) and "ui.onboarding" in (n.module or "") for n in ast.walk(fn))}
    assert owners == {"run_onboarding", "run_reconsent"}
    callers = {fn.name for fn in main_tree.body if isinstance(fn, ast.FunctionDef)
               and _calls_named(fn, {"run_onboarding", "run_reconsent"})}
    assert callers <= {"run_onboarding_cli", "run_reconsent_cli"}


# ============================================================ [4.2 reopened by D6] SI-14 on screen 8 / RC-2

def test_d6_retry_writes_nothing_when_windows_reports_off_in_settings(store, writes):
    run, approved = {}, {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    store.set_client_state("enrollment", "dev-stub")
    ctl = ec.EnrollmentController(store, INSTALL, "D")
    first = ctl.apply_signin_choice(autostart.EFFECTIVE_DISABLED, True, True)
    assert writes == [True] and first.windows_state == autostart.EFFECTIVE_DISABLED_IN_WINDOWS
    again = ctl.retry_windows_change(True)
    assert writes == [True] and again.write_attempted is False
    assert again.outcome == autostart.NOT_IN_EFFECT and again.windows_state == autostart.EFFECTIVE_DISABLED_IN_WINDOWS


def test_d6_the_screen8_result_view_offers_no_try_again_when_windows_turned_it_off(store, launch, writes):
    run, approved = {}, {autostart.APP_NAME: DISABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id=INSTALL)
    h = launch(store)
    assert h.shell.page == "OB-8"
    h.page.control.checkbox.toggle()
    h.page.primary()
    assert writes == [True] and h.page.view == "result"
    words = _words(h.page)
    assert "Windows Settings › Apps › Startup" in words and not _has_btn(h.page, "Try again")
    for b in _page_buttons(h.page):
        if b.winfo_exists() and b.accessible_name != "Continue":
            b.invoke()
    assert writes == [True]


# ============================================================ [4.4 + 4.2 by D9] R2 findings (final review R2)

def test_r2_f1_controller_rereads_windows_before_writing(store, writes):
    """R2-F1 (SI-14, C10): the page showed "on"; Windows' Startup apps then turned GuardianX off. An explicit untick must
    not delete the Run value: the controller re-reads at the moment of writing and writes nothing in that state."""
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: ENABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    store.set_client_state("enrollment", "dev-stub")
    ctl = ec.EnrollmentController(store, INSTALL, "D")
    approved[autostart.APP_NAME] = DISABLED_BYTES                # changed in Windows after the page was drawn
    result = ctl.apply_signin_choice(autostart.EFFECTIVE_ENABLED, False, True)
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    assert result.write_attempted is False and result.outcome == autostart.NOT_IN_EFFECT
    assert result.windows_state == autostart.EFFECTIVE_DISABLED_IN_WINDOWS


def test_r2_f1_settings_untick_after_windows_disabled_it_writes_nothing(store, launch, writes):
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: ENABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    _seed(store, m3="on")
    h = launch(store)
    page = _settings(h)
    assert _boxes(page)[0].checked is True
    approved[autostart.APP_NAME] = DISABLED_BYTES
    _boxes(page)[0].toggle()
    words = _words(page)
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    assert OFF_IN_WINDOWS in words and _boxes(page) == [] and not _has_btn(page, "Try again")


def test_r2_f1_screen8_dont_open_after_windows_disabled_it_writes_nothing(store, launch, writes):
    """The 4.2 twin (D9): screen 8's explicit choice, *Don't open…*, after Windows disabled GuardianX."""
    run = {autostart.APP_NAME: "cmd"}
    approved = {autostart.APP_NAME: ENABLED_BYTES}
    autostart.set_registry_override(run, startup_approved=approved)
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id=INSTALL)
    h = launch(store)
    assert h.shell.page == "OB-8" and h.page.control.mode == "explicit"
    approved[autostart.APP_NAME] = DISABLED_BYTES
    _btn(h.page, "Don’t open GuardianX when I sign in").invoke()
    assert writes == [] and run == {autostart.APP_NAME: "cmd"} and approved == {autostart.APP_NAME: DISABLED_BYTES}
    assert "Windows Settings › Apps › Startup" in _words(h.page) and not _has_btn(h.page, "Try again")


def test_r2_f2_unreadable_agreement_facts_never_break_settings_or_about(store, launch):
    """R2-F2 (failure handling; the function's own contract "'Accepted' if unreadable"): a store read that raises
    while Settings or About is built degrades to plain "Accepted" / the current version — never a window error."""
    import sqlite3

    _seed(store, m3="off")
    h = launch(store)
    real = store.get_client_state

    def failing(key, *a, **k):
        if key in (consent_gate.CONSENT_AGREED_AT_KEY, consent_gate.CONSENT_VERSION_KEY):
            raise sqlite3.OperationalError("database is locked")
        return real(key, *a, **k)

    store.get_client_state = failing
    try:
        h.shell.show_app_page("settings")
        h.shell.show_app_page("about")
    finally:
        store.get_client_state = real
    assert "Accepted" in _words(h.shell.app_pages["settings"])
    assert f"Accepted · version {consent_gate.CONSENT_VERSION}" in _words(h.shell.app_pages["about"])
