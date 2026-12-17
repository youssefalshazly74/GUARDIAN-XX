"""The ONE table of every string the new UI shows (owner decision 2026-11-15: "keep all visible strings in one table").

QML contains no text (policy test); the view-model builders take every string from here with `t(key)`. Each entry says where
its text comes from:

  APP          the app's own string (a named constant, or a literal in the app source quoted verbatim; a test checks it is
               still there), identical to the canvas or the only wording there is.
  CANVAS       the canvas wording, used because the string is not about consent or privacy (owner decision Q6).
  PRIVACY_APP  a consent/privacy string where the canvas words it differently: the app's CURRENT wording is shown, the canvas
               alternative is recorded. Marked "privacy: supervisor approval needed to switch". Its text region is masked in
               the pixel comparison.
  PRIVACY_NEW  a consent/privacy statement the canvas adds where the app has no wording at all and the meaning is the same as
               what the app already says elsewhere (`same_as`). Shown as on the canvas and listed for the supervisor.

Switching one string later is a one-line change here. `gx_qt/tools`-free generator: `devtools/qt_build/string_table.py`
writes `qt_build/STRING_TABLE.md` from this module.
"""
from __future__ import annotations

from dataclasses import dataclass

APP, CANVAS, PRIVACY_APP, PRIVACY_NEW = "app", "canvas", "privacy-app", "privacy-new"
# REFINE: a plain UI label added by the owner's UI refinement brief (2026-11-17) where neither the app nor the canvas has one
# (form group titles, the "required" note). Never about consent or privacy; each states only what the app already does.
REFINE = "refine"


@dataclass(frozen=True)
class Entry:
    key: str
    text: str                  # what the UI shows
    kind: str
    source: str = ""           # app source (module:name or file) for APP / PRIVACY_APP
    canvas: str = ""           # the canvas text when it differs from `text` (PRIVACY_APP), or the text itself (CANVAS, PRIVACY_NEW)
    note: str = ""


TABLE: dict[str, Entry] = {}


def _add(e: Entry):
    if e.key in TABLE:
        raise KeyError(f"duplicate copy key {e.key}")
    TABLE[e.key] = e


def app(key, text, source, note=""):
    _add(Entry(key, text, APP, source=source, note=note))


def canvas(key, text, app_text="", source="", note=""):
    """Canvas wording (not consent/privacy). `app_text`/`source`: the app's different wording, if any, for the table."""
    _add(Entry(key, text, CANVAS, source=source, canvas=text, note=(f"app: “{app_text}”" if app_text else note)))


def privacy_app(key, app_text, source, canvas_text, note=""):
    _add(Entry(key, app_text, PRIVACY_APP, source=source, canvas=canvas_text, note=note))


def refine(key, text, note):
    _add(Entry(key, text, REFINE, note=note))


def privacy_new(key, text, same_as, note=""):
    _add(Entry(key, text, PRIVACY_NEW, canvas=text, note=f"same meaning as the app's “{same_as}”" + (f"; {note}" if note else "")))


# GX_PREVIEW only (never in the app): show the canvas alternative of PRIVACY_APP strings, so the fidelity tool can also measure
# the layout with the canvas's own wording ("layout check"). Set by gx_qt.preview, which is refused in a frozen build.
PREVIEW_CANVAS_WORDING = False


def t(key: str) -> str:
    e = TABLE[key]
    if PREVIEW_CANVAS_WORDING and e.kind == PRIVACY_APP and e.canvas:
        return e.canvas
    return e.text


def preview_swap(text: str) -> str:
    """For texts the app hands over (banners): in the preview's layout check only, the canvas alternative of a PRIVACY_APP
    string; otherwise the text unchanged."""
    if PREVIEW_CANVAS_WORDING:
        for e in TABLE.values():
            if e.kind == PRIVACY_APP and e.text == text and e.canvas:
                return e.canvas
    return text


def entry(key: str) -> Entry:
    return TABLE[key]


def banner_rewrites() -> dict[str, str]:
    """App banner text -> the canvas wording, for CANVAS entries recorded with the exact app text they replace."""
    out = {}
    for e in TABLE.values():
        if e.kind == CANVAS and e.note.startswith("app: “") and e.key.startswith(("si_1", "st_rw_")):
            out[e.note[len("app: “"):-1]] = e.text
    return out


def masked_canvas_texts() -> list[str]:
    """Canvas strings whose region the pixel comparison masks: every PRIVACY_APP canvas alternative (owner decision)."""
    return [e.canvas for e in TABLE.values() if e.kind == PRIVACY_APP and e.canvas]


def masked_app_texts() -> list[str]:
    return [e.text for e in TABLE.values() if e.kind == PRIVACY_APP]


# =====================================================================================================================
# Imports of the app's own strings (the app is the source; nothing here re-types them)
# =====================================================================================================================
from agent.src.app import content_blocks as _cb  # noqa: E402
from agent.src.app import setup_pages as _sp  # noqa: E402
from agent.src.ui.design import tokens as _T  # noqa: E402

SP = "agent/src/app/setup_pages.py"

# --------------------------------------------------------------------------------------------------- shared chrome
app("brand", "GuardianX", f"{SP} (WelcomePage title)")
app("tech_support", _T.TECH_SUPPORT, "agent/src/ui/design/tokens.py:TECH_SUPPORT")
app("dev_line", _T.DEV_MARKER, "agent/src/ui/design/tokens.py:DEV_MARKER")
app("back", "Back", f"{SP} (SetupPage.add_back)")
app("continue", "Continue", f"{SP} (WhyPage / MeasuresPage primary)")
canvas("win_setup", "GuardianX setup", note="window title in setup")
canvas("win_plain", "GuardianX", note="window title of the first-launch screen")
canvas("dlg_window_title", "GuardianX", note="the light strip at the top of every dialog")
canvas("step_of", "Step {n} of {total}", note="footer; the app's own meta reads “Step n of 10”")
canvas("stage_about", "About the study", note="footer stage name, steps 1-3")
canvas("stage_agreement", "Study agreement", note="footer stage name, step 4")
canvas("stage_details", "Your details", note="footer stage name, steps 5-7")
canvas("stage_finish", "Finish setup", note="footer stage name, steps 8-10")

# --------------------------------------------------------------------------------------------------- 00 first launch (new screen, Q12)
canvas("w00_wordmark", "Guardian", note="the wordmark: “Guardian” + the X drawn as a mark")
canvas("w00_title", "Welcome to GuardianX")
canvas("w00_lead_study", "A research study on the rhythm of how people use a computer.",
       note="first sentence of the canvas lead; the privacy sentence after it is w00_lead_promise")
privacy_app("w00_lead_promise", "Setting up takes ten short steps. Nothing is measured until you choose to start.",
            f"{SP} (WelcomePage.build, last paragraph)",
            "Setting up takes ten steps, and nothing is measured until you choose to start.")
canvas("w00_start", "Start setup")
canvas("w00_pip_label", "Pip")
privacy_new("w00_pip_says", "Hi, I’m Pip! You’re in charge here. I only feel the rhythm when you say so — never your words.",
            "the timing of typing and mouse use, never what you type")

# --------------------------------------------------------------------------------------------------- 01 OB-1
canvas("f01_you_type", "You type", note="illustration label")
canvas("f01_typed", "see you at six, the code is 4417", note="illustration: an example sentence (not participant data)")
privacy_new("f01_recorded", "Recorded: timing only", "the timing of typing and mouse use, never what you type",
            note="illustration label")
privacy_app("f01_headline",
            "A research study on the rhythm of how people use a computer — the timing of typing and mouse use, never what you type.",
            f"{SP} (WelcomePage.build, first paragraph)",
            "GuardianX records the timing of typing and mouse use — never what you type.")
canvas("f01_lead", "A research study on the rhythm of how people use a computer, run by the Egyptian Chinese University as a "
       "graduation research project.", app_text="Egyptian Chinese University · graduation research project", source=SP)
canvas("f01_study_length", "Study length:", app_text="[ How long the study lasts — not yet provided ]", source=SP)
canvas("f01_gap", "[ not yet provided ]", note="marked gap (UXD-10: the study duration is not provided)")
canvas("f01_ten_steps", "· Setting up takes ten steps.", app_text="Setting up takes ten short steps.", source=SP)
app("f01_promise", "Nothing is measured until you choose to start.", f"{SP} (WelcomePage.build, last paragraph)")

# --------------------------------------------------------------------------------------------------- 02 OB-2
app("s02_title", "Why you’re here", f"{SP} (WhyPage.build)")
app("s02_lead", _sp.WHY_LEAD, f"{SP}:WHY_LEAD")
canvas("s02_example_a", "Example: one person", note="illustration label")
canvas("s02_example_b", "Example: another person", note="illustration label")
canvas("s02_caption", "Everyone’s rhythm is a little different. That difference is what the study learns to recognise.",
       note="describes the study's aim (like WHY_LEAD); no claim about data")
canvas("s02_part_title", "Your part", note="heading; the app has the paragraph without a heading")
privacy_app("s02_part", _sp.WHY_PART, f"{SP}:WHY_PART",
            "Use your computer as you normally do. GuardianX measures only while a session is running.")
for _i, (_h, _b) in enumerate(_sp.WHY_STEPS):
    app(f"s02_step{_i}_h", _h, f"{SP}:WHY_STEPS[{_i}][0]")
    app(f"s02_step{_i}_b", _b, f"{SP}:WHY_STEPS[{_i}][1]")

# --------------------------------------------------------------------------------------------------- 03 OB-3
app("s03_title", "What GuardianX measures", f"{SP} (MeasuresPage.build)")
app("s03_lead", _cb.MEASURES_LEAD, "agent/src/app/content_blocks.py:MEASURES_LEAD")
canvas("s03_example", "Example: one minute of activity", note="illustration label")
canvas("s03_minute", "1 minute", note="illustration label")
privacy_new("s03_becomes", "becomes one summary of timing and counts", _cb.MEASURES_LEAD, note="illustration caption")
canvas("s03_recorded", "Recorded", note="heading over the twelve measured items")
for _i, (_label, _idxs) in enumerate(_cb.MEASURE_GROUPS):
    app(f"s03_group{_i}", _label, f"agent/src/app/content_blocks.py:MEASURE_GROUPS[{_i}][0]")
for _i, _m in enumerate(_sp.MEASURES):
    app(f"measure{_i}", _m, f"{SP}:MEASURES[{_i}]")
app("never_heading", "Never recorded", f"{SP} (MeasuresPage.build section_heading)")
for _i, _n in enumerate(_sp.NEVER_RECORDED):
    app(f"never{_i}", _n, f"{SP}:NEVER_RECORDED[{_i}]")
app("s03_kept_h", "Where it’s kept", f"{SP} (MeasuresPage.build section_heading)")
app("s03_kept", "On this computer. This development build doesn’t send anything to the study team.", f"{SP} (MeasuresPage.build)")

# --------------------------------------------------------------------------------------------------- 04 / 05 OB-4 agreement
from agent.src import consent_gate as _cg  # noqa: E402
from agent.src.agreement_draft import DRAFT_LABEL as _DRAFT_LABEL  # noqa: E402

app("f04_title", "Study agreement", f"{SP} (AgreementPage.build heading)")
app("f04_lead", "Please read the agreement. You can read it again at any time from GuardianX.", f"{SP} (AgreementPage.build)")
app("draft_title", _sp.DRAFT_BANNER[0], f"{SP}:DRAFT_BANNER[0]")
app("draft_body", _sp.DRAFT_BANNER[1], f"{SP}:DRAFT_BANNER[1]")
privacy_app("f04_version", f"Version {_cg.CONSENT_VERSION} · {_DRAFT_LABEL}",
            "computed: setup_pages._AgreementBody.version_label = f\"Version {CONSENT_VERSION} · {DRAFT_LABEL}\"",
            "Version 2026-10-23.v7 · DRAFT · scroll to read all eight sections")
app("agree_label", _sp.AGREE_LABEL, f"{SP}:AGREE_LABEL")
privacy_app("f05_error", _sp.AGREE_ERROR, f"{SP}:AGREE_ERROR",
            "To continue, tick the box to confirm you agree. If you don’t want to take part, choose “I don’t want to take part”.")
canvas("f04_decline", "I don’t want to take part", note="behaviour change 1 (owner-approved Q8): leaves setup without saving or asking")
app("agree_continue", "Agree and continue", f"{SP} (AgreementPage.build_footer)")
canvas("f04_doc_name", "Study agreement, full text", note="accessible name of the scrolling agreement box")

# --------------------------------------------------------------------------------------------------- 06 / 07 OB-5 your details
app("f06_title", "Your details", f"{SP} (AccountPage.build heading)")
app("f06_lead", "In this development build these details are not saved or sent anywhere.", f"{SP} (AccountPage.build)")
app("fld_name", "Full name", f"{SP} (AccountPage TextField label)")
app("fld_name_help", "Your first and last name.", f"{SP} (AccountPage TextField helper)")
app("fld_age", "Age", f"{SP} (AccountPage TextField label)")
app("fld_work", "Work background", f"{SP} (AccountPage Select label)")
canvas("fld_work_placeholder", "Choose one", app_text="Choose one…", source="agent/src/ui/design/widgets.py:Select.PLACEHOLDER")
app("fld_email", "Email", f"{SP} (AccountPage TextField label)")
app("fld_email_help", "In this development build your email isn’t saved or used.", f"{SP} (AccountPage TextField helper)")
app("fld_password", "Password", f"{SP} (AccountPage PasswordField label)")
app("fld_confirm", "Confirm password", f"{SP} (AccountPage PasswordField label)")
app("fld_confirm_help", "Type the password again", f"{SP} (AccountPage PasswordField helper)")
canvas("pw_show", "Show", note="the eye toggle's visible label; its accessible names stay the app's (Show/Hide password)")
canvas("pw_hide", "Hide", note="not drawn on the canvas (the frames show only the concealed state)")
app("pw_show_name", "Show password", f"{SP} (AccountPage PasswordField names)")
app("pw_hide_name", "Hide password", f"{SP} (AccountPage PasswordField names)")
app("pw_show_name2", "Show confirmation password", f"{SP} (AccountPage PasswordField names)")
app("pw_hide_name2", "Hide confirmation password", f"{SP} (AccountPage PasswordField names)")
from agent.src.app import validation as _V  # noqa: E402

for _i, _r in enumerate(_V.PASSWORD_RULES):
    app(f"pw_rule{_i}", _r, f"agent/src/app/validation.py:PASSWORD_RULES[{_i}]")
canvas("fix_body", "Each one is marked below.", note="body under the app's “Please fix N things to continue” banner (the app has none)")
refine("sec_personal", "Personal information", note="group title over Full name, Age, Work background (UI refinement 2026-11-17)")
refine("sec_account", "Account details", note="group title over Email, Password, Confirm password (UI refinement 2026-11-17)")
refine("form_all_required", "All fields are required.",
       note="true of the app's checks: full_name_error, age_error, work_background_error, email_error, password_error and "
            "confirm_error each reject an empty field (test_refine_copy)")

# --------------------------------------------------------------------------------------------------- 08 / 09 OB-6 recovery questions
app("f08_title", "Recovery questions", f"{SP} (RecoveryQuestionsPage.build heading)")
app("f08_lead", "Recovery questions are meant to help confirm it’s really you. Write questions only you can answer, and answers "
    "you’ll still remember months from now. You can see your answers while you type them. In this development build they "
    "aren’t saved or used.", f"{SP} (RecoveryQuestionsPage.build)")
canvas("q_heading", "Question {n}", note="the app builds f\"Question {i + 1}\"")
app("fld_question", "Your question", f"{SP} (RecoveryQuestionsPage TextField label)")
app("fld_answer", "Your answer", f"{SP} (RecoveryQuestionsPage TextField label)")
app("fld_q3_help", "For example: what was my first pet called?", f"{SP} (RecoveryQuestionsPage helper)")
app("fld_answer_help", "At least 4 characters. Capitals and spaces don’t matter.", f"{SP} (RecoveryQuestionsPage helper)")
canvas("err_answer_short", "Your answer needs at least 4 characters.", app_text=_V.MSG_ANSWER, source="agent/src/app/validation.py:MSG_ANSWER")
canvas("err_question_same", "Use a different question for each one.",
       app_text="This question is the same as question N. Each question needs to be different …",
       source="agent/src/app/validation.py:recovery_errors")

# --------------------------------------------------------------------------------------------------- 10-13 OB-7 review
app("f10_title", "Check your details", f"{SP} (ReviewPage._render)")
app("rv_details", "Your details", f"{SP} (ReviewPage section)")
app("rv_recovery", "Recovery questions", f"{SP} (ReviewPage section)")
app("rv_agreement", "Study agreement", f"{SP} (ReviewPage section)")
app("rv_edit", "Edit", f"{SP} (ReviewPage section action)")
app("rv_read", "Read", f"{SP} (ReviewPage section action)")
canvas("rv_password_value", "Entered", app_text="Entered ✓", source=SP)
canvas("rv_question_key", "Question {n}", app_text="the question itself as the row label", source=SP)
canvas("rv_question_value", "{question} · Answer entered", app_text="Answer entered ✓", source=SP)
canvas("rv_agreement_key", "Agreement", app_text="(no label)", source=SP)
privacy_app("rv_agreement_value", "You agreed to take part · version {version} · " + _DRAFT_LABEL,
            "computed: setup_pages.ReviewPage section = f\"You agreed to take part · version {draft.agreed_version} · {DRAFT_LABEL}\"",
            "You agreed to take part · version 2026-10-23.v7 · DRAFT")


# --------------------------------------------------------------------------------------------------- 14-19 OB-8 sign-in choice
app("si_title", "Open GuardianX when you sign in?", f"{SP} (_SigninQuestion.question_view)")
app("si_lead", "GuardianX can open its window each time you sign in to Windows, as a reminder to start a session. You can change "
    "this any time in Settings.", f"{SP} (SigninPage.question_intro)")
app("si_window_word", "Not measuring", "agent/src/ui/design/widgets.py:StatusBadge.STATES (not_measuring)")
privacy_new("si_window_caption", "When you sign in, GuardianX can open this window as a reminder. It never starts measuring by itself.",
            _sp.SIGNIN_SUPPORT, note="caption of the illustration")
app("si_label", _sp.SIGNIN_LABEL, f"{SP}:SIGNIN_LABEL")
app("si_support", _sp.SIGNIN_SUPPORT, f"{SP}:SIGNIN_SUPPORT")
app("si_separate", _sp.SEPARATE_FROM_AGREEMENT, f"{SP}:SEPARATE_FROM_AGREEMENT")
app("si_explicit", _sp.EXPLICIT_TEXT, f"{SP}:EXPLICIT_TEXT")
app("si_keep", _sp.KEEP_OPENING, f"{SP}:KEEP_OPENING")
app("si_dont", _sp.DONT_OPEN, f"{SP}:DONT_OPEN")
canvas("si_pick_one", "Nothing is chosen for you. Pick one to continue.", note="under the two choice buttons (OB-8 has no note)")
app("si_windows_is", "Windows is set to", f"{SP} (_SigninQuestion.result_view)")
app("si_your_choice", "Your choice", f"{SP} (_SigninQuestion.result_view)")
app("si_open_short", _sp.OPEN_AT_SIGNIN, f"{SP}:OPEN_AT_SIGNIN")
app("si_dont_short", _sp.DONT_OPEN_AT_SIGNIN, f"{SP}:DONT_OPEN_AT_SIGNIN")
canvas("si_answer_dont", "Your answer: don’t open at sign-in.", note="19: the answer that could not be saved (the app shows the banner only)")
canvas("si_answer_open", "Your answer: open at sign-in.", note="19, the other answer (not drawn on the canvas)")
canvas("stage_signin_reconsent", "Opening at sign-in", note="re-consent footer stage name, step 2 of 2")

# banner texts the app builds that the canvas words differently (not consent/privacy): the canvas wording is shown when the
# app's text is exactly this (gx_qt.vm.banners applies BANNER_REWRITES)
canvas("si_18_body_off", "Everything else is saved. Windows is set not to open GuardianX when you sign in. You can try again now, "
       "or change it later in Settings.",
       app_text="Everything else is saved. GuardianX is not set to open when you sign in. You can try again now, or change it later in Settings.",
       source=f"{SP} (_SigninQuestion.result_view)")
canvas("si_19_body_off", "Windows is set not to open GuardianX when you sign in. GuardianX couldn’t save that you answered this "
       "question, so it can’t move on yet. Please try again, and contact the Tech Support Team if this keeps happening.",
       app_text="Windows is now set not to open GuardianX when you sign in. GuardianX couldn’t save that you answered this question, so "
       "it can’t move on yet. Please try again, and contact the Tech Support Team if this keeps happening.",
       source=f"{SP} (_SigninQuestion.not_saved_view)")

# --------------------------------------------------------------------------------------------------- 20 OB-9 how sessions work
app("s20_title", "How sessions work", f"{SP} (SessionsPage.build)")
app("s20_lead", "GuardianX only measures during a session, and you’re always in control of it.", f"{SP} (SessionsPage.build)")
privacy_app("s20_step1", "Start a session when you begin working — from the GuardianX window or its icon next to the clock.",
            f"{SP} (SessionsPage.build)", "Start a session when you begin working — from this window or from the icon next to the clock.")
privacy_app("s20_step2", "Pause whenever you want a break from measuring, and Resume when you’re back.", f"{SP} (SessionsPage.build)",
            "Pause for a break, and Resume when you’re back.")
privacy_app("s20_step3", "End the session when you finish. Signing out or shutting down Windows ends it for you.", f"{SP} (SessionsPage.build)",
            "End the session when you finish. Signing out or shutting down ends it too.")
app("s20_measuring", "Measuring", "agent/src/ui/design/widgets.py:StatusBadge.STATES (measuring)")
app("s20_paused", "Paused", "agent/src/ui/design/widgets.py:StatusBadge.STATES (paused)")
app("s20_not", "Not measuring", "agent/src/ui/design/widgets.py:StatusBadge.STATES (not_measuring)")
app("s20_measuring_b", "A session is running and recording timing.", f"{SP} (SessionsPage.build)")
app("s20_paused_b", "The session is open; nothing is being recorded.", f"{SP} (SessionsPage.build)")
app("s20_not_b", "No session is running.", f"{SP} (SessionsPage.build)")
canvas("s20_pip_name", "Meet Pip.", note="new: Pip is introduced here (the app has no Pip)")
privacy_new("s20_pip", "On Home, press Pip any time to see what GuardianX is doing right now. Pip keeps its eyes shut while it works.",
            "never what you type or what is on your screen")
app("s20_icon", "The icon next to the clock shows the same symbols. If you can’t see it, click the arrow ^ next to the clock.",
    f"{SP} (SessionsPage.build)")
privacy_app("s20_reminder", "If you chose to have GuardianX open when you sign in, its window will appear as a reminder — it still won’t "
            "measure until you select Start session.", f"{SP} (SessionsPage.build)",
            "Opening GuardianX when you sign in is only a reminder — it never starts a session.")
canvas("s20_tray_caret", "^", note="taskbar illustration: the show-hidden-icons arrow")
canvas("s20_tray_lang", "ENG", note="taskbar illustration (not participant data)")
canvas("s20_tray_clock", "09:41", note="taskbar illustration: a drawn clock, not the time and not participant data")

# --------------------------------------------------------------------------------------------------- 21 / 22 OB-10 all set
app("s21_title", "You’re all set", f"{SP} (ReadyPage.build)")
app("s21_lead", "GuardianX is ready. Nothing is being measured yet — open GuardianX and press Start session when you begin working.",
    f"{SP} (ReadyPage.build)")
app("s21_tip", "Tip: to keep GuardianX handy, right-click its icon in the taskbar and choose Pin to taskbar.", f"{SP} (ReadyPage.build)")
app("s21_open", "Open GuardianX", f"{SP} (ReadyPage.build_footer)")


# --------------------------------------------------------------------------------------------------- 23-30 Home
from agent.src.app import home_page as _hp  # noqa: E402
from agent.src.ui.design import widgets as _W  # noqa: E402

HP = "agent/src/app/home_page.py"
_RAIL = {k: text for k, _g, text, _u in _W.AppRail.ITEMS}
app("nav_home", _RAIL["home"], "agent/src/ui/design/widgets.py:AppRail.ITEMS")
app("nav_settings", _RAIL["settings"], "agent/src/ui/design/widgets.py:AppRail.ITEMS")
app("nav_about", _RAIL["about"], "agent/src/ui/design/widgets.py:AppRail.ITEMS")
app("nav_quit", _RAIL["quit"], "agent/src/ui/design/widgets.py:AppRail.ITEMS")
for _k, (_glyph, _word, _c) in _W.StatusBadge.STATES.items():
    app(f"word_{_k}", _word, "agent/src/ui/design/widgets.py:StatusBadge.STATES")
canvas("win_app", "GuardianX — {word}", note="window title on the app pages (the Tk window says only “GuardianX”)")
canvas("h_no_session", "No session open", note="the line under “Not measuring” (the app shows no line)")
privacy_app("h_agree_line", _hp.PANEL["agreement"][1], f"{HP}:PANEL['agreement'][1]",
            "GuardianX can’t measure until you agree to the study again")
privacy_app("h_agree_active_line", _hp.PANEL["agreement"][1], f"{HP}:PANEL['agreement'][1]",
            "A session is still open, since 09:12 · nothing is being recorded",
            note="the app has no line for this state; its panel title is shown")
privacy_app("h_lead_measuring", _hp.PANEL["measuring"][2], f"{HP}:PANEL['measuring'][2]",
            "Recording timing and counts — never what you type or see.")
app("h_lead_paused", _hp.PANEL["paused"][2], f"{HP}:PANEL['paused'][2]")
app("h_lead_idle", _hp.PANEL["idle"][2], f"{HP}:PANEL['idle'][2]")
app("h_lead_agreement", _hp.PANEL["agreement"][2], f"{HP}:PANEL['agreement'][2]")
canvas("h_recorded_link", "What is recorded", note="behaviour change 5: Home links to About instead of listing the twelve items")
canvas("h_pause", "Pause measuring", app_text="Pause", source=HP)
canvas("h_resume", "Resume measuring", app_text="Resume", source=HP)
app("h_start", "Start session", f"{HP} (render specs)")
app("h_end", "End session", f"{HP} (render specs)")
app("h_review", "Review the agreement", f"{HP} (render specs)")
app("h_change", "Change", f"{HP} (render_signin)")
app("h_details", "Details", f"{HP} (render_signin)")
privacy_app("h_kept", "On this computer only", f"{HP} (kept_value)", "Kept on this computer only")
canvas("h_opens", "Opens when you sign in: {value}", app_text="Opens when you sign in to Windows", source=HP)
canvas("h_dismiss", "Dismiss", note="accessible name of a banner's close button (the app's name for it)")
privacy_app("h_failed_start_body", _hp.FAILED_BODY["start"], f"{HP}:FAILED_BODY['start']",
            "GuardianX could not start a session, so nothing is being measured.")
canvas("pip_name", "Pip — what GuardianX is doing right now", note="Pip's accessible name")
canvas("pip_tip", "What is GuardianX doing?", note="Pip's tooltip")
canvas("pip_measuring_title", "I’m measuring your rhythm")
privacy_new("pip_measuring_body", "Eyes shut. I only feel when keys go down, how long they’re held, your clicks and scrolls, and which kind "
            "of app is in front.", "The timing of your typing and mouse use is being recorded",
            note="Q7: the canvas ends “…in front: Browser.”; no live app category is shown")
privacy_new("pip_cant", "I can’t see what you type, your screen, sound or your files.", "Never recorded (NEVER_RECORDED)")
canvas("pip_paused_title", "Shh — I’m asleep")
privacy_new("pip_paused_body", "Nothing is being recorded. Your session is still open, so I’ll wake up when you resume.",
            _hp.PANEL["paused"][2])
canvas("pip_idle_title", "I’m off duty")
privacy_new("pip_idle_body", "Nothing is recorded until you press Start session. When I work, I keep my eyes shut.", _hp.PANEL["idle"][2])
canvas("pip_agree_title", "I can’t listen yet")
privacy_app("pip_agree_body", _hp.PANEL["agreement"][2], f"{HP}:PANEL['agreement'][2]",
            "GuardianX needs your agreement to the study for this installation before I measure anything. Your setup and anything "
            "already recorded are kept.")
canvas("pip_close", "Close", note="accessible name of the card's close button")


# --------------------------------------------------------------------------------------------------- 31-37 side pages
from agent.src.app import about_page as _ab  # noqa: E402
from agent.src.app import settings_page as _st  # noqa: E402

ST = "agent/src/app/settings_page.py"
AB = "agent/src/app/about_page.py"
canvas("band_since", "since {time}", note="side pages' status band (the Tk side pages show the state in the rail only)")
app("st_title", "Settings", f"{ST} (SettingsPage title)")
app("st_signin_h", _st.SIGNIN_HEADING, f"{ST}:SIGNIN_HEADING")
canvas("st_on", "On", note="the switch's word (the app draws a check box with the same label)")
canvas("st_off", "Off", note="the switch's word (the app draws a check box with the same label)")
app("st_support", _st.SUPPORT, f"{ST}:SUPPORT")
canvas("st_rw_offwin", "Windows’ own Startup settings have turned GuardianX off, so it won’t open when you sign in. GuardianX "
       "won’t change this. To turn it on, use Windows Settings › Apps › Startup.",
       app_text="It " + _st.OFF_IN_SETTINGS_REST, source=f"{ST}:OFF_IN_SETTINGS_REST")
app("st_setup_h", _st.ACCOUNT_HEADING, f"{ST}:ACCOUNT_HEADING")
app("st_setup_label", "Setup", f"{ST} (SettingsPage._fact)")
app("st_setup_value", _st.ACCOUNT_SET_UP, f"{ST}:ACCOUNT_SET_UP")
app("st_agreement_label", "Study agreement", f"{ST} (SettingsPage._fact)")
app("st_read_it", "Read it", f"{ST} (SettingsPage Button)")
app("st_part_h", _st.TAKING_PART_HEADING, f"{ST}:TAKING_PART_HEADING")
app("st_part", _st.TAKING_PART, f"{ST}:TAKING_PART")
app("st_withdraw", _st.WITHDRAW_BUTTON, f"{ST}:WITHDRAW_BUTTON")
app("st_gap_copies", _st.TEAM_COPIES_PLACEHOLDER, f"{ST}:TEAM_COPIES_PLACEHOLDER")
app("st_gap_contact", _st.CONTACT_PLACEHOLDER, f"{ST}:CONTACT_PLACEHOLDER")
app("st_support_h", _st.SUPPORT_HEADING, f"{ST}:SUPPORT_HEADING")
app("st_support_text", _st.SUPPORT_TEXT, f"{ST}:SUPPORT_TEXT")
app("st_support_btn", _st.SUPPORT_BUTTON, f"{ST}:SUPPORT_BUTTON")
app("ab_title", "About the study", f"{AB} (AboutPage title)")
app("ab_intro", _ab.INTRO, f"{AB}:INTRO")
app("ab_recorded_h", _ab.RECORDED_HEADING, f"{AB}:RECORDED_HEADING")
app("ab_agreement_h", _ab.AGREEMENT_HEADING, f"{AB}:AGREEMENT_HEADING")
privacy_app("ab_accepted", "{accepted} · version {version}", "computed: about_page.AboutPage = f\"{accepted_text(store)} · version {version}\"",
            "Accepted 19 Oct 2026 · version [ agreement version ]",
            note="the app shows the stored agreement version; the canvas shows a gap box")
app("ab_read", "Read the agreement", f"{AB} (AboutPage Button)")
app("ab_questions_h", _ab.QUESTIONS_HEADING, f"{AB}:QUESTIONS_HEADING")
app("ab_questions", _ab.QUESTIONS, f"{AB}:QUESTIONS")
app("ab_gap_study", _ab.STUDY_PLACEHOLDER, f"{AB}:STUDY_PLACEHOLDER")
app("ab_ts_lead", _T.TECH_SUPPORT_LEAD, "agent/src/ui/design/tokens.py:TECH_SUPPORT_LEAD")
app("ab_ts_gap", _T.TECH_SUPPORT_CONTACT_PLACEHOLDER, "agent/src/ui/design/tokens.py:TECH_SUPPORT_CONTACT_PLACEHOLDER")

# --------------------------------------------------------------------------------------------------- 38-46 dialogs
canvas("d38_keep", "Keep session open", app_text="Keep measuring", source=f"{HP} (HomePage.act end Dialog)")
canvas("dlg_band_session", "{word} now · session open since {time}", note="38/39: the band over the dialog (the Tk dialog has none)")
canvas("d42_band", "This can’t be undone", note="42: the band (the app's body already ends “This can’t be undone.”)")
privacy_app("d41_version", f"Version {_cg.CONSENT_VERSION} · {_DRAFT_LABEL}",
            "computed: shell.AppShell.show_agreement = f\"Version {consent_gate.CONSENT_VERSION} · {DRAFT_LABEL}\"",
            "Version 2026-10-23.v7 · DRAFT")


# --------------------------------------------------------------------------------------------------- 47-50 tray menu
TR = "agent/src/ui/tray.py"
canvas("tray_pause", "Pause measuring", app_text="Pause", source=f"{TR} (build_menu)")
canvas("tray_resume", "Resume measuring", app_text="Resume", source=f"{TR} (build_menu)")
canvas("tray_name", "GuardianX — {word}", note="the menu's accessible name (the app's status line, which the band replaces)")
canvas("tray_paused_line", "Session open since {time} · nothing recorded", note="the band's line when paused")
canvas("tray_since_line", "Session open since {time}", note="the band's line (Home's line without “today”)")


# --------------------------------------------------------------------------------------------------- 53-59 recovery, re-consent, SI-F
app("rc_not_now", "Not now", f"{SP} (ReconsentAgreementPage.build_footer)")
for _cause, (_h, _b) in _sp.RECONSENT_INTRO.items():
    app(f"rc1_h_{_cause}", _h, f"{SP}:RECONSENT_INTRO['{_cause}'][0]")
    if _cause == "version_changed":
        privacy_app(f"rc1_lead_{_cause}", _b, f"{SP}:RECONSENT_INTRO['{_cause}'][1]",
                    "The agreement has been updated. Please read it and agree before GuardianX measures anything again.",
                    note="the canvas leaves out “Your setup and everything already recorded are kept.”")
    else:
        app(f"rc1_lead_{_cause}", _b, f"{SP}:RECONSENT_INTRO['{_cause}'][1]")
for _cause, _l in _sp.STEP2_LEAD.items():
    app(f"rc2_lead_{_cause}", _l, f"{SP}:STEP2_LEAD['{_cause}']")
app("si_settings_note", _sp.CHANGE_IN_SETTINGS, f"{SP}:CHANGE_IN_SETTINGS")
app("sif_lead", "Windows is set to open GuardianX when you sign in. GuardianX now opens its window each time, so you can start a "
    "session when you’re ready. It never starts measuring by itself.", f"{SP} (SigninQuestionPage.question_view)")
app("sif_question", "Do you want it to open when you sign in?", f"{SP} (SigninQuestionPage.question_view)")


# Not shown, recorded for the table (owner decision 2026-11-15: the two new "never recorded" rows are NOT added)
NOT_ADDED = ("The names of your apps or windows, or the websites you visit", "Exactly where you click — only which of the 100 squares")
