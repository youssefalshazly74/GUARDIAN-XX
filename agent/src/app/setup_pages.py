"""The SETUP pages: onboarding 1–10 (D6 order), enrollment recovery, re-consent and the sign-in
question (Phase 4 Stage 4.2).

Copy is the approved gallery and design-system copy (`.claude/phase3/gallery/onboarding.html`,
`reconsent.html`, `recovery.html`; `UX_DESIGN_SYSTEM.md` §11). Behaviour is the transition table of
`UX_USER_JOURNEYS.md` §2.5–§2.9; every write goes through the EnrollmentController on the worker
(`setup_flow.SetupFlow.run`). A page never constructs the next page: it asks the flow to `go()`.

The illustrative agreement is shown verbatim and marked as a draft next to the development-build
marker (AG-7): `agreement_draft.CONSENT_TEXT` is the text of `CONSENT_VERSION`.
"""

import tkinter as tk

from .. import enrollment_controller as ec
from ..agreement_draft import CONSENT_TEXT, DRAFT_LABEL
from ..platform import autostart
from ..ui.design import tokens as T
from .content_blocks import MEASURES_LEAD, measure_columns, never_grid, section_heading, step_sequence
from ..ui.design.widgets import (AgreementViewer, Banner, BrandBlock, Button, CenteredColumn, Checkbox, Columns, ContactBlock,
                                 DevMarker,
                                 DevStrip, PasswordField, Select, SetupFooter, SetupRail, SetupTopBar,
                                 StatusBadge, TextField,
                                 text_label)
from . import validation as V
from .pages import RECONSENT_STAGES, Page

ON, OFF = autostart.EFFECTIVE_ENABLED, autostart.EFFECTIVE_DISABLED
OFF_IN_SETTINGS, CANT_TELL = autostart.EFFECTIVE_DISABLED_IN_WINDOWS, autostart.EFFECTIVE_UNKNOWN

# ----------------------------------------------------------------------------- copy
SIGNIN_LABEL = "Open GuardianX when I sign in to Windows"
SIGNIN_SUPPORT = ("GuardianX will open its window so you can start a session when you’re ready. It won’t start "
                  "measuring until you select Start session.")
SEPARATE_FROM_AGREEMENT = "This is separate from the study agreement you gave on step 4."
ALREADY_ON = "This is already on in Windows. Untick it if you don’t want it."
CURRENTLY_OFF = "Currently off in Windows."
OFF_IN_SETTINGS_TITLE = "Turned off in Windows settings"
OFF_IN_SETTINGS_BODY = ("Windows’ own Startup settings have turned GuardianX off, so it won’t open when you sign in. "
                        "GuardianX won’t change this. To turn it on, use Windows Settings › Apps › Startup.")
CANT_TELL_TITLE = "GuardianX can’t tell"
CANT_TELL_BODY = ("It couldn’t read whether Windows will open it when you sign in. Choose an option, check again, "
                  "or continue — continuing leaves Windows as it is.")
EXPLICIT_TEXT = ("Windows is already set to open GuardianX when you sign in. It opens its window each time, so you "
                 "can start a session when you’re ready — it never starts measuring by itself.")
KEEP_OPENING = "Keep opening GuardianX when I sign in"
DONT_OPEN = "Don’t open GuardianX when I sign in"
OPEN_AT_SIGNIN = "Open at sign-in"
DONT_OPEN_AT_SIGNIN = "Don’t open at sign-in"
CHECK_AGAIN = "Check again"
CHANGE_IN_SETTINGS = "You can change this any time in Settings."
WINDOWS_WORDS = {ON: "On — GuardianX opens when you sign in", OFF: "Off — GuardianX won’t open when you sign in",
                 OFF_IN_SETTINGS: "Off in Windows settings", CANT_TELL: "Can’t tell"}
WINDOWS_NOW = {ON: "Windows is now set to open GuardianX when you sign in.",
               OFF: "Windows is now set not to open GuardianX when you sign in.",
               OFF_IN_SETTINGS: "Windows’ own Startup settings have turned GuardianX off.",
               CANT_TELL: "GuardianX can’t tell what Windows is set to."}
CHOICE_WORDS = {True: "Open GuardianX when I sign in", False: "Don’t open GuardianX when I sign in"}
PROGRESS_NOT_SAVED = ("GuardianX couldn’t save your progress", "Nothing is being measured. Please try again.")

AGREE_ERROR = ("To continue, tick the box to confirm you agree. If you don’t want to take part, you can close this "
               "window.")
AGREE_LABEL = "I am 18 or older, I have read the agreement, and I agree to take part."
DRAFT_BANNER = ("Draft agreement — not approved for study use",
                "This development build shows an illustrative draft. The study team must approve the final "
                "agreement before anyone takes part in the study.")

RECONSENT_INTRO = {
    "install_changed": ("Please agree to the study again",
                        "GuardianX was installed again on this computer, so it needs your agreement again before it "
                        "can measure anything. Your setup and everything already recorded are kept."),
    "version_changed": ("The study agreement has changed",
                        "The agreement has been updated. Please read it and agree before GuardianX "
                        "measures anything again. Your setup and everything already recorded are kept."),
    "missing": ("Please confirm your agreement",
                "GuardianX doesn’t have a record of your agreement on this computer, so it needs you to agree "
                "again before it can measure anything. Your setup and everything already recorded are kept."),
}
STEP2_LEAD = {
    "install_changed": "Reinstalling GuardianX cleared this setting, so we’re asking again. This is a separate "
                       "choice from the agreement you just gave.",
    "version_changed": "Your earlier choice is kept unless you change it.",
    "missing": "Please choose whether GuardianX opens when you sign in.",
}

MEASURES = (
    "How often you click", "How often you double-click", "How fast you scroll", "How fast you type",
    "How often you correct your typing", "How many seconds you were active", "How long you hold keys down",
    "The longest pause in mouse movement", "Roughly where you click, on a 10 × 10 grid",
    "The kind of app in front — browser, office, coding, chat or other", "Whether that app is in use or idle",
    "How much of the computer’s memory that app uses",
)
NEVER_RECORDED = (
    "What you type — words, messages or passwords", "What is on your screen, or screenshots", "Sound or video",
    "The contents of your files, messages or websites",
)


# ----------------------------------------------------------------------------- host
def build_host(shell, flow, page_cls, options):
    """Builds the SETUP host for one page: rail (or a centred layout), pinned footer, page body."""
    d = shell.design
    host = tk.Frame(shell.root, bg=T.BG_WINDOW)
    host.pack(fill="both", expand=True)
    rail = None
    if page_cls.rail is not None:
        rail = SetupRail(host, d, shell.show_tech_support,
                         stage_titles=RECONSENT_STAGES if page_cls.rail == "reconsent" else None,
                         done_subs=page_cls.done_subs)
        rail.pack(side="left", fill="y")
        rail.set_current(page_cls.stage)
    main = tk.Frame(host, bg=T.BG_WINDOW)
    main.pack(side="left", fill="both", expand=True)
    top = strip = None
    if rail is not None:
        # Stage 4.5 (F11): the compact layout's step bar and dev strip, packed only below 760 px.
        titles = RECONSENT_STAGES if page_cls.rail == "reconsent" else SetupRail.STAGES
        top = SetupTopBar(host, d, page_cls.meta, titles[page_cls.stage][0], shell.show_tech_support)
        strip = DevStrip(host, d, width=600)
    footer = SetupFooter(main, d)
    footer.pack(side="bottom", fill="x")
    footer.meta.configure(text=page_cls.meta)
    page = page_cls(main, d, flow, footer, **options)
    page.pack(side="top", fill="both", expand=True)
    # Tab order = reading order (interaction model §2.4): Tk traverses siblings in stacking order, and the
    # footer was created first only so it stays pinned. Raise it, then the rail, so Tab visits the page's
    # content, then Back / the primary action, then the Tech Support Team link.
    footer.lift()
    if rail is not None:
        rail.lift()
        top.lift()          # compact: the Tech Support Team link is still the last stop
    shell.setup_rail, shell.setup_top, shell.setup_dev_strip, shell.setup_main = rail, top, strip, main
    shell.swap_layout(rail, top, strip, main)
    page.set_compact(shell.compact)
    return host, page


class SetupPage(Page):
    """The page contract (interaction model §2.2): build, primary(), back(), close(), on_enter/leave."""

    key = ""
    rail = "onboarding"         # "onboarding", "reconsent" or None (centred)
    stage = 0
    meta = ""
    done_subs = None

    def __init__(self, parent, design, flow, footer, banner=None, validate=False):
        super().__init__(parent, design)
        self.flow = flow
        # Set when Review sends the participant back because a stored value fails this screen's rules.
        self.entry_validate = validate
        self.ctl = flow.ctl
        self.footer = footer
        self.back_button = None
        self.primary_button = None
        self.banner_slot = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.banner_slot.pack(fill="x")
        self.banner_widget = None
        self.entry_banner = banner
        self.build()
        self.build_footer()

    # -- building blocks
    def heading(self, text, style="title"):
        tk.Label(self.content, text=text, font=self.design.font(style), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w", justify="left").pack(fill="x", pady=(0, self.design.px(T.S)))

    def para(self, text, fg=T.TEXT_SECONDARY, style="body", parent=None, pady=None, max_width=None):
        extra = {} if max_width is None else {"max_width": max_width}
        lab = text_label(parent or self.content, self.design, text, style=style, fg=fg, **extra)
        lab.pack(fill="x", pady=(0, self.design.px(T.M)) if pady is None else pady)
        return lab

    def show_banner(self, kind, title, body="", actions=()):
        self.clear_banner()
        self.banner_widget = Banner(self.banner_slot, self.design, kind, title, body, actions=actions)
        self.banner_widget.pack(fill="x", pady=(0, self.design.px(T.L)))
        return self.banner_widget

    def clear_banner(self):
        if self.banner_widget is not None:
            self.banner_widget.destroy()
            self.banner_widget = None

    def add_back(self, command):
        self.back_button = Button(self.footer.left, self.design, "Back", command, kind="secondary",
                                  glyph=T.G_BACK, parent_bg=T.SURFACE)
        self.back_button.pack(side="left")

    def add_primary(self, text, command, kind="primary"):
        self.primary_button = Button(self.footer.right, self.design, text, command, kind=kind,
                                     parent_bg=T.SURFACE)
        self.primary_button.pack(side="left")
        return self.primary_button

    # -- contract
    def build(self):
        raise NotImplementedError

    def build_footer(self):
        pass

    def primary(self):
        if self.primary_button is not None and self.primary_button.enabled:
            self.primary_button.invoke()

    def back(self):
        if self.back_button is not None and self.back_button.enabled:
            self.back_button.invoke()

    def close(self):
        """X with no operation running. Default: exit (nothing is measured in SETUP)."""
        self.flow.exit()

    def initial_focus(self):
        return self.primary_button

    def on_enter(self):
        target = self.initial_focus()
        if target is not None:
            target.focus_set()

    def set_busy(self, busy, text=None):
        if self.primary_button is not None:
            if busy:
                self.primary_button.set_busy(text or self.primary_button._text)
            else:
                self.primary_button.set_busy(None)
        if self.back_button is not None:
            self.back_button.set_enabled(not busy)
        if not busy:
            self.footer.meta.configure(text=self.meta)

    def show_close_deferred(self):
        self.footer.meta.configure(text=CLOSE_DEFERRED_TEXT)


CLOSE_DEFERRED_TEXT = "GuardianX will close when this finishes"


def _bullets(page, items, glyph=T.G_CHECK, fg=T.BRAND, parent=None):
    d = page.design
    box = tk.Frame(parent or page.content, bg=T.BG_WINDOW)
    box.pack(fill="x", pady=(0, d.px(T.M)))
    for text in items:
        row = tk.Frame(box, bg=T.BG_WINDOW)
        row.pack(fill="x", pady=(0, d.px(T.XS)))
        tk.Label(row, text=glyph, font=d.font("icon_small"), fg=fg, bg=T.BG_WINDOW).pack(
            side="left", anchor="n", pady=(d.px(3), 0))
        text_label(row, d, text, fg=T.TEXT_PRIMARY).pack(side="left", fill="x", padx=(d.px(T.S), 0))
    return box


class _CentredPage(SetupPage):
    rail = None
    max_width = T.CENTRED_WIDTH      # one centred 560 px column, however wide the window (redesign 2026-10-18)
    align = "center"
    top_extra = 0            # vertical placement comes from ScrollArea(vcenter=True)


# ============================================================================= 1–3
class WelcomePage(_CentredPage):
    """OB-1: what is this? Centred, no rail; X exits (nothing entered)."""

    key = "OB-1"

    def build(self):
        d = self.design
        BrandBlock(self.content, d, bg=T.BG_WINDOW).pack(anchor="w", pady=(d.px(T.XL), d.px(T.L)))
        tk.Label(self.content, text="GuardianX", font=d.font("display"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w").pack(fill="x", pady=(0, d.px(T.S)))
        self.para("A research study on the rhythm of how people use a computer — the timing of typing and mouse "
                  "use, never what you type.", fg=T.TEXT_PRIMARY)
        self.para("Egyptian Chinese University · graduation research project")
        # GAP UXD-10: the study duration is required but appears in no record; a marked placeholder.
        self.placeholder = tk.Label(self.content, text="[ How long the study lasts — not yet provided ]",
                                    font=d.font("small"), fg=T.TEXT_TERTIARY, bg=T.SURFACE, anchor="w",
                                    highlightthickness=d.border, highlightbackground=T.BORDER, padx=d.px(T.S),
                                    pady=d.px(T.XS))
        self.placeholder.pack(anchor="w", pady=(0, d.px(T.M)))
        self.para("Setting up takes ten short steps. Nothing is measured until you choose to start.")

    def build_footer(self):
        DevMarker(self.footer.left, self.design, bg=T.SURFACE, width=360).pack(side="left")
        self.add_primary("Get started", lambda: self.flow.go("OB-2"))


WHY_LEAD = ("This study is building a way to recognise whether the person at a computer is its usual user — "
            "from the rhythm of their typing and mouse use, not from anything they type or see.")
WHY_PART = ("Your part is simple: use your computer as you normally do, with GuardianX measuring quietly "
            "while a session is running.")
WHY_STEPS = (("Agree and finish setup", "In the next few steps."),
             ("Start a session when you begin working",
              "Pause or end it whenever you like. Nothing is measured outside a session."),
             ("Keep GuardianX installed for the study", "You can stop taking part at any time."))


class WhyPage(SetupPage):
    """OB-2 (second redesign, 2026-10-19): an introduction on the left, the participant's three steps as a numbered
    sequence on the right; stacked when the window is narrow."""

    key, stage, meta = "OB-2", 0, "Step 2 of 10"
    max_width = T.WIDE_WIDTH
    align = "center"
    vcenter = False
    fill = True

    def build(self):
        d = self.design
        self.spread = spread = Columns(self.content, d, max_cols=2, weights=(5, 6), two_at=(560, 520), sticky="nsew")
        spread.pack(expand=True, fill="x", pady=(d.px(T.L), d.px(T.L)))     # the pair sits in the middle of the page
        left, right = spread.add(), spread.add()
        intro = tk.Frame(left, bg=T.BG_WINDOW)          # vertically centred beside the full-height sequence
        intro.pack(expand=True, fill="x")
        tk.Label(intro, text="Why you’re here", font=d.font("hero"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW, anchor="w",
                 justify="left").pack(fill="x", pady=(0, d.px(T.L)))
        text_label(intro, d, WHY_LEAD, style="hero_lead", fg=T.TEXT_PRIMARY, max_width=560).pack(fill="x",
                                                                                               pady=(0, d.px(T.XL)))
        callout = tk.Frame(intro, bg=T.BG_WINDOW)
        callout.pack(fill="x")
        tk.Frame(callout, bg=T.BRAND, width=d.px(3)).pack(side="left", fill="y")
        cell = tk.Frame(callout, bg=T.BG_WINDOW)
        cell.pack(side="left", fill="x", expand=True, padx=(d.px(T.L), 0))
        text_label(cell, d, WHY_PART, style="lead", fg=T.TEXT_PRIMARY, max_width=520).pack(fill="x")
        card = tk.Frame(right, bg=T.SURFACE, highlightthickness=d.border, highlightbackground=T.BORDER)
        card.pack(fill="x")
        self.card_inner = inner = tk.Frame(card, bg=T.SURFACE)
        inner.pack(fill="x", padx=d.px(T.XXL), pady=d.px(T.XXL))
        tk.Label(inner, text="What you’ll do", font=d.font("title"), fg=T.TEXT_PRIMARY, bg=T.SURFACE,
                 anchor="w").pack(fill="x", pady=(0, d.px(T.XL)))
        self.steps_box = step_sequence(inner, d, WHY_STEPS, bg=T.SURFACE)
        self.steps_box.pack(fill="x")
        spread.bind("<Configure>", self._tune_steps, add="+")
        self._tune_steps()

    def _tune_steps(self, _event=None):
        """In a wide window each step gets a minimum height, so the sequence has presence without being stretched to the
        window; in a narrow one the steps take only what their text needs."""
        d = self.design
        last = len(WHY_STEPS) - 1
        for i in range(len(WHY_STEPS)):
            self.steps_box.grid_rowconfigure(i, minsize=d.px(132 if d.spacious and i < last else 0))
        pad = d.px(T.XXL if d.spacious else T.L)        # a narrow window gives the text more of the card
        self.card_inner.pack_configure(padx=pad, pady=pad)

    def set_compact(self, compact):
        """The compact window (under 760 px) keeps OB-2 to one column: two would be too narrow to read."""
        super().set_compact(compact)
        self.spread.set_two_at(*((10 ** 6, 10 ** 6) if compact else (560, 520)))

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-1"))
        self.add_primary("Continue", lambda: self.flow.go("OB-3"))

    def close(self):
        self.flow.confirm_close(*LEAVE_SETUP_COPY)


LEAVE_SETUP_COPY = ("Leave setup?", "Nothing you’ve entered has been saved. Next time you open GuardianX, setup "
                    "starts from the beginning.")


class MeasuresPage(SetupPage):
    key, stage, meta = "OB-3", 0, "Step 3 of 10"
    max_width = T.WIDE_WIDTH
    align = "center"
    vcenter = False

    def build(self):
        d = self.design
        self.heading("What GuardianX measures", style="hero")
        self.para(MEASURES_LEAD, style="hero_lead", max_width=760)
        measure_columns(self.content, d, MEASURES).pack(fill="x", pady=(d.px(T.M), 0))
        lower = Columns(self.content, d, max_cols=3, two_at=(10 ** 6, 10 ** 6))   # same three columns as the groups above
        lower.pack(fill="x")
        never, kept, _ = lower.add(), lower.add(), lower.add()
        section_heading(never, d, "Never recorded")
        never_grid(never, d, NEVER_RECORDED).pack(fill="x")
        section_heading(kept, d, "Where it’s kept")
        self.para("On this computer. This development build doesn’t send anything to the study team.", style="reading",
                  parent=kept)

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-2"))
        self.add_primary("Continue", lambda: self.flow.go("OB-4"))

    def close(self):
        self.flow.confirm_close(*LEAVE_SETUP_COPY)


# ============================================================================= 4: the agreement
class _AgreementBody:
    def build_agreement(self, intro_title=None, intro_body=None):
        d = self.design
        if intro_title or intro_body:
            Banner(self.content, d, "info", intro_title or "", intro_body or "").pack(fill="x", pady=(0, d.px(T.L)))
        Banner(self.content, d, "warning", *DRAFT_BANNER).pack(fill="x", pady=(0, d.px(T.M)))
        self.viewer = AgreementViewer(self.content, d, CONSENT_TEXT)
        self.viewer.pack(fill="x", pady=(0, d.px(T.S)))
        meta = tk.Frame(self.content, bg=T.BG_WINDOW)
        meta.pack(fill="x", pady=(0, d.px(T.M)))
        self.version_label = tk.Label(meta, text=f"Version {self.flow.agreement_version()} · {DRAFT_LABEL}",
                                      font=d.font("small"), fg=T.PAUSED[0], bg=T.BG_WINDOW, anchor="w")
        self.version_label.pack(side="left")
        self.agree_box = Checkbox(self.content, d, AGREE_LABEL, on_change=lambda v: self._clear_agree_error())
        self.agree_box.pack(fill="x", anchor="w")
        self.agree_error = tk.Label(self.content, text="", font=d.font("small"), fg=T.ERROR[0], bg=T.BG_WINDOW,
                                    anchor="w", justify="left", wraplength=d.px(T.READING_WIDTH))
        self.agree_error.pack(fill="x", pady=(d.px(T.XS), 0))

    def _clear_agree_error(self):
        self.agree_error.configure(text="")


class AgreementPage(_AgreementBody, SetupPage):
    """OB-4: the participant reads and agrees; NOTHING is saved here (finding J)."""

    key, stage, meta = "OB-4", 1, "Step 4 of 10"

    def build(self):
        self.heading("Study agreement")
        self.para("Please read the agreement. You can read it again at any time from GuardianX.")
        self.build_agreement()
        self.agree_box.set_checked(self.ctl.draft.agreed)

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-3"))
        self.add_primary("Agree and continue", self._agree)

    def _agree(self):
        if not self.agree_box.checked:
            self.ctl.draft.agreed = False
            self.agree_error.configure(text=AGREE_ERROR)
            return
        self.ctl.draft.agreed = True
        self.ctl.draft.agreed_version = self.flow.agreement_version()
        self.flow.go("OB-7" if self.flow.review_return else "OB-5")

    def initial_focus(self):
        return self.agree_box

    def close(self):
        self.flow.confirm_close(*LEAVE_SETUP_COPY)


# ============================================================================= 5: account
class AccountPage(SetupPage):
    key, stage, meta = "OB-5", 2, "Step 5 of 10"

    def build(self):
        d = self.design
        draft = self.ctl.draft
        self.heading("Your details")
        # Phase 5 A1 (claim audit C-23): this said the details "stay with the study team"; the development stub saves
        # and sends nothing (enroll_client.py), and the agreement now says so. The final-study wording is the study's.
        self.para("In this development build these details are not saved or sent anywhere.")
        self.name = TextField(self.content, d, "Full name", helper="Your first and last name.")
        self.age = TextField(self.content, d, "Age", width_chars=8)
        self.work = Select(self.content, d, "Work background", V.WORK_BACKGROUNDS)
        self.email = TextField(self.content, d, "Email", helper="In this development build your email isn’t saved or used.")
        self.password = PasswordField(self.content, d, "Password", ("Show password", "Hide password"))
        self.checklist = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.checks = []
        for rule in V.PASSWORD_RULES:
            row = tk.Frame(self.checklist, bg=T.BG_WINDOW)
            row.pack(fill="x")
            icon = tk.Label(row, font=d.font("icon_small"), bg=T.BG_WINDOW, width=2)
            icon.pack(side="left")
            word = tk.Label(row, text=rule, font=d.font("small"), bg=T.BG_WINDOW, anchor="w")
            word.pack(side="left")
            self.checks.append((icon, word))
        self.confirm = PasswordField(self.content, d, "Confirm password",
                                     ("Show confirmation password", "Hide confirmation password"),
                                     helper="Type the password again")
        for widget in (self.name, self.age, self.work, self.email, self.password, self.checklist, self.confirm):
            widget.pack(fill="x", pady=(0, d.px(T.M)))
        self.name.set(draft.full_name)
        self.age.set(draft.age)
        self.work.set_value(draft.work_field)       # an unknown or free-text value shows nothing (WB-6)
        self.email.set(draft.email)
        self.password.set(draft.password)
        self.confirm.set(draft.confirm_password)
        self._trace = self.password.var.trace_add("write", lambda *a: self._paint_checklist())
        self._paint_checklist()

    def _paint_checklist(self):
        for ok, (icon, word) in zip(V.password_checks(self.password.get()), self.checks):
            icon.configure(text=T.G_CHECK if ok else "", fg=T.SUCCESS[0])
            word.configure(fg=T.SUCCESS[0] if ok else T.TEXT_SECONDARY)

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-4"))
        self.add_primary("Continue", self._continue)

    def initial_focus(self):
        return self.name.entry

    def _save_draft(self):
        d = self.ctl.draft
        d.full_name = V.normalise_full_name(self.name.get())
        d.age = self.age.get().strip()
        d.work_field = self.work.value()
        d.email = self.email.get().strip()
        d.password = self.password.get()
        d.confirm_password = self.confirm.get()

    def validate(self):
        checks = ((self.name, V.full_name_error(self.name.get())), (self.age, V.age_error(self.age.get())),
                  (self.work, V.work_background_error(self.work.value())),
                  (self.email, V.email_error(self.email.get())),
                  (self.password, V.password_error(self.password.get(), self.name.get(), self.email.get())),
                  (self.confirm, V.confirm_error(self.password.get(), self.confirm.get())))
        problems = []
        for widget, message in checks:
            widget.set_error(message)
            if message:
                problems.append(widget)
        return problems

    def show_problems(self):
        problems = self.validate()
        if problems:
            n = len(problems)
            self.show_banner("error", f"Please fix {n} thing{'s' if n != 1 else ''} to continue")
            problems[0].focus()
            self.scroll.see(problems[0])
        return bool(problems)

    def on_enter(self):
        super().on_enter()
        if self.entry_validate:
            self.show_problems()

    def _continue(self):
        if self.show_problems():
            return
        self.clear_banner()
        self._save_draft()
        self.flow.go("OB-7" if self.flow.review_return else "OB-6")

    def on_leave(self):
        self._save_draft()
        self.password.conceal()          # PW-5: remasked whenever this screen is left
        self.confirm.conceal()
        self._wipe()

    def _wipe(self):
        # 4.2 review F2: the only copy of the secrets is the controller's draft, which is cleared when the
        # enroll call returns a result. The widgets' Tk variables are wiped when this screen is left or
        # destroyed, so the one-process shell keeps no password in the interpreter.
        if self._trace is not None:
            self.password.var.trace_remove("write", self._trace)
            self._trace = None
        self.password.set("")
        self.confirm.set("")

    def destroy(self):
        self._wipe()
        super().destroy()

    def close(self):
        self.flow.confirm_close(*LEAVE_SETUP_COPY)


# ============================================================================= 6: recovery questions
# Restored 2026-10-23 (owner directive R2). The 2026-10-21 security remediation had removed this page under finding N8 /
# Policy P06; the owner has overridden that, N8 stays OPEN, and the page is the one acceptance O-5 approved, unchanged
# apart from the extra checks in validation.recovery_errors (an answer may not be the password, the name, the email or
# part of its own question). In this development build the answers are sent to the enrollment stub, which discards them.
class RecoveryQuestionsPage(SetupPage):
    key, stage, meta = "OB-6", 2, "Step 6 of 10"

    def build(self):
        d = self.design
        draft = self.ctl.draft
        self.heading("Recovery questions")
        self.para("Recovery questions are meant to help confirm it’s really you. Write questions only "
                  "you can answer, and answers you’ll still remember months from now. You can see your answers "
                  "while you type them. In this development build they aren’t saved or used.")
        self.questions, self.answers = [], []
        for i in range(3):
            tk.Label(self.content, text=f"Question {i + 1}", font=d.font("heading"), fg=T.TEXT_PRIMARY,
                     bg=T.BG_WINDOW, anchor="w").pack(fill="x", pady=(d.px(T.S), d.px(T.XS)))
            q = TextField(self.content, d, "Your question",
                          helper="For example: what was my first pet called?" if i == 2 else "")
            a = TextField(self.content, d, "Your answer",
                          helper="At least 4 characters. Capitals and spaces don’t matter.")
            q.pack(fill="x", pady=(0, d.px(T.S)))
            a.pack(fill="x", pady=(0, d.px(T.S)))
            q.set(draft.questions[i])
            a.set(draft.answers[i])          # unmasked on this screen only (D2)
            self.questions.append(q)
            self.answers.append(a)

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-5"))
        self.add_primary("Continue", self._continue)

    def initial_focus(self):
        return self.questions[0].entry

    def _save_draft(self):
        self.ctl.draft.questions = [q.get().strip() for q in self.questions]
        self.ctl.draft.answers = [a.get() for a in self.answers]

    def show_problems(self):
        draft = self.ctl.draft
        q_err, a_err = V.recovery_errors([q.get() for q in self.questions], [a.get() for a in self.answers],
                                         draft.password, draft.full_name, draft.email)
        problems = []
        for field, msg in list(zip(self.questions, q_err)) + list(zip(self.answers, a_err)):
            field.set_error(msg)
            if msg:
                problems.append(field)
        if problems:
            n = len(problems)
            self.show_banner("error", f"Please fix {n} thing{'s' if n != 1 else ''} to continue")
            problems[0].focus()
            self.scroll.see(problems[0])
        return bool(problems)

    def on_enter(self):
        super().on_enter()
        if self.entry_validate:
            self.show_problems()

    def _continue(self):
        if self.show_problems():
            return
        self.clear_banner()
        self._save_draft()
        self.flow.go("OB-7")

    def on_leave(self):
        self._save_draft()
        self._wipe()

    def _wipe(self):
        for answer in self.answers:      # 4.2 review F2: no answer stays in a Tk variable
            answer.set("")

    def destroy(self):
        self._wipe()
        super().destroy()

    def close(self):
        self.flow.confirm_close(*LEAVE_SETUP_COPY)


# ============================================================================= 7: review and Confirm
class ReviewPage(SetupPage):
    """OB-7 and its outcomes OB-7c (enroll_failed), OB-7d (agreement_not_saved), OB-7e
    (account_not_saved). Confirm is single-flight (EN-3); closing during it is deferred (EN-4)."""

    key, stage, meta = "OB-7", 2, "Step 7 of 10"

    def __init__(self, parent, design, flow, footer, banner=None):
        self.state = "review"              # review | enroll_failed | agreement_not_saved | account_not_saved
        self.edit_buttons = []
        super().__init__(parent, design, flow, footer, banner)

    def build(self):
        self.flow.review_return = False
        if self.ctl.result_pending_save:
            self.state = "account_not_saved"
        self.body = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.body.pack(fill="x")
        self._render()

    def _render(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.edit_buttons = []
        if self.state == "agreement_not_saved":
            self.show_banner("error", "Setup is saved, but your agreement wasn’t",
                             "Setup can’t continue until your agreement is saved. Nothing is being measured. Please "
                             "try again. If you close GuardianX now, it will ask you to agree again the next time it "
                             "opens. If this keeps happening, contact the Tech Support Team.")
            return
        if self.state == "account_not_saved":
            self.show_banner("error", "Setup couldn’t be saved on this computer",
                             "Please try again. Your details can’t be changed now. Nothing is being measured. This "
                             "development build doesn’t create an account or keep your details — only the fact that "
                             "setup finished and your agreement would be saved on this computer, and neither has "
                             "been saved yet. If this keeps happening, contact the Tech Support Team.")
            return
        if self.state == "enroll_failed":
            self.show_banner("error", "Setup didn’t finish",
                             "Nothing has been saved and nothing on this computer was changed. Your details are "
                             "still here, so you can try again. If this keeps happening, please contact the Tech "
                             "Support Team.", actions=(("Try again", self._confirm, "secondary"),))
        d = self.design
        draft = self.ctl.draft
        tk.Label(self.body, text="Check your details", font=d.font("title"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w").pack(fill="x", pady=(0, d.px(T.S)))
        Banner(self.body, d, "info", "Make sure everything is right.",
               "When you confirm, setup finishes on this computer. This development build doesn’t create an account or "
               "keep your name, password or answers — only the fact that setup finished and your agreement are saved.").pack(fill="x", pady=(0, d.px(T.L)))
        self.section("Your details", "Edit", lambda: self._edit("OB-5"), (
            ("Full name", draft.full_name), ("Age", draft.age),
            ("Work background", V.work_background_label(draft.work_field)), ("Email", draft.email),
            ("Password", "Entered ✓")))
        self.section("Recovery questions", "Edit", lambda: self._edit("OB-6"),
                     tuple((q, "Answer entered ✓") for q in draft.questions))
        self.section("Study agreement", "Read", lambda: self._edit("OB-4"),
                     (("", f"You agreed to take part · version {draft.agreed_version} · {DRAFT_LABEL}"),))

    def section(self, title, action, command, rows):
        d = self.design
        card = tk.Frame(self.body, bg=T.SURFACE, highlightthickness=d.border, highlightbackground=T.BORDER)
        card.pack(fill="x", pady=(0, d.px(T.M)))
        head = tk.Frame(card, bg=T.SURFACE)
        head.pack(fill="x", padx=d.px(T.L), pady=(d.px(T.M), d.px(T.XS)))
        tk.Label(head, text=title, font=d.font("heading"), fg=T.TEXT_PRIMARY, bg=T.SURFACE, anchor="w").pack(
            side="left")
        edit = Button(head, d, action, command, kind="quiet", glyph=T.G_EDIT, parent_bg=T.SURFACE,
                      name_for_tests=f"{action} {title}")
        edit.pack(side="right")
        self.edit_buttons.append(edit)
        for label, value in rows:
            row = tk.Frame(card, bg=T.SURFACE)
            row.pack(fill="x", padx=d.px(T.L), pady=(0, d.px(T.XS)))
            if label and len(label) > 18:
                # A recovery question: the whole question, wrapped, with its status at the right (D2).
                tk.Label(row, text=value, font=d.font("body"), fg=T.TEXT_PRIMARY, bg=T.SURFACE,
                         anchor="e").pack(side="right", anchor="n")
                tk.Label(row, text=label, font=d.font("body"), fg=T.TEXT_SECONDARY, bg=T.SURFACE, anchor="w",
                         justify="left", wraplength=d.px(380)).pack(side="left", fill="x")
                continue
            if label:
                tk.Label(row, text=label, font=d.font("small"), fg=T.TEXT_SECONDARY, bg=T.SURFACE, anchor="w",
                         width=18, justify="left").pack(side="left", anchor="n")
            tk.Label(row, text=value, font=d.font("body"), fg=T.TEXT_PRIMARY, bg=T.SURFACE, anchor="w",
                     justify="left", wraplength=d.px(360)).pack(side="left", fill="x")
        tk.Frame(card, bg=T.SURFACE, height=d.px(T.S)).pack(fill="x")

    def _edit(self, key):
        if self.flow.busy or self.state not in ("review", "enroll_failed"):
            return
        self.flow.review_return = True
        self.flow.go(key)

    def build_footer(self):
        self.back_holder = self.footer.left
        self._footer_for_state()

    def _footer_for_state(self):
        if self.back_button is not None:
            self.back_button.destroy()
            self.back_button = None
        if self.primary_button is not None:
            self.primary_button.destroy()
            self.primary_button = None
        if self.state in ("review", "enroll_failed"):
            self.add_back(lambda: self.flow.go("OB-6"))
            self.add_primary("Confirm and finish setup", self._confirm)
        elif self.state == "account_not_saved":
            self.add_primary("Try again", self._retry_account_save)
        elif self.state == "agreement_not_saved":
            self.add_primary("Try again", self._retry_agreement)

    def set_busy(self, busy, text=None):
        super().set_busy(busy, text)
        for b in self.edit_buttons:
            if b.winfo_exists():
                b.set_enabled(not busy)

    def _confirm(self):
        # 4.2 review F1: every stored value must pass its screen's rules before anything is sent; a value
        # changed through Edit and left with Back never passed that screen's Continue.
        problem_page = V.draft_problem_page(self.ctl.draft)
        if problem_page is not None:
            self.flow.review_return = True
            self.flow.go(problem_page, validate=True)
            return
        self.flow.run(self.ctl.confirm_enrollment, self._after_confirm, "Finishing setup…")

    def _retry_account_save(self):
        self.flow.run(self.ctl.retry_account_save, self._after_confirm, "Saving setup…")

    def _retry_agreement(self):
        self.flow.run(self.ctl.retry_agreement_record, self._after_agreement_retry, "Saving your agreement…")

    def _after_confirm(self, outcome):
        if outcome == ec.OK:
            self.flow.go("OB-8", banner="created")
        elif outcome == ec.ALREADY_ENROLLED:
            self.flow.shell.reroute("already_enrolled")
        elif outcome == ec.ENROLL_OUTCOME_UNKNOWN:
            self.flow.go("RS-8b")
        elif outcome in (ec.ENROLL_FAILED, ec.ACCOUNT_NOT_SAVED, ec.AGREEMENT_NOT_SAVED):
            self.state = outcome
            self._render()
            self._footer_for_state()
            if self.primary_button is not None:
                self.primary_button.focus_set()
        # BUSY: a second Confirm while one ran; nothing happened, nothing to show.

    def _after_agreement_retry(self, outcome):
        if outcome == ec.OK:
            self.flow.go("OB-8", banner="created")
        else:
            self._render()            # the same banner; every attempt is logged by the controller

    def close(self):
        if self.state == "account_not_saved":
            self.flow.confirm_close(*CLOSE_ACCOUNT_COPY, consequential="Close GuardianX")
        elif self.state == "agreement_not_saved":
            self.flow.exit()          # the banner already says the next launch asks again (R2)
        else:
            self.flow.confirm_close(*LEAVE_SETUP_COPY)


CLOSE_ACCOUNT_COPY = ("Close GuardianX?", "Setup couldn’t be saved on this computer. If you close now, "
                      "GuardianX will explain what to do the next time it opens.")


# ============================================================================= the sign-in control
class SigninControl(tk.Frame):
    """One control, four read states (journeys §2.6; SI-2). The mode comes from the live Windows
    state and the recorded decision M3; an unknown or Windows-disabled state never gets a checkbox."""

    def __init__(self, parent, design, windows_state, m3, on_choice, on_check_again, explicit_note=False,
                 explicit_text=True):
        super().__init__(parent, bg=T.BG_WINDOW)
        d = design
        self.windows_state = windows_state
        self.checkbox = None
        self.choice_buttons = []
        if windows_state == ON and m3 in ("", "unchanged"):
            self.mode = "explicit"
        elif windows_state in (ON, OFF):
            self.mode = "checkbox"
        elif windows_state == OFF_IN_SETTINGS:
            self.mode = "off_in_settings"
        else:
            self.mode = "cant_tell"
        if self.mode == "checkbox":
            self.initial = windows_state == ON
            self.checkbox = Checkbox(self, d, SIGNIN_LABEL, checked=self.initial)
            self.checkbox.pack(fill="x", anchor="w")
            text_label(self, d, SIGNIN_SUPPORT, fg=T.TEXT_SECONDARY).pack(fill="x", padx=(d.px(28), 0))
            self.state_line = text_label(self, d, ALREADY_ON if self.initial else CURRENTLY_OFF, style="small",
                                         fg=T.TEXT_TERTIARY)
            self.state_line.pack(fill="x", padx=(d.px(28), 0), pady=(d.px(T.XS), 0))
        elif self.mode == "explicit":
            self.initial = None
            if explicit_text:                      # SI-F states the question in its own words above
                text_label(self, d, EXPLICIT_TEXT, fg=T.TEXT_PRIMARY).pack(fill="x", pady=(0, d.px(T.M)))
            row = tk.Frame(self, bg=T.BG_WINDOW)
            row.pack(anchor="w")
            for text, value in ((KEEP_OPENING, True), (DONT_OPEN, False)):
                b = Button(row, d, text, lambda v=value: on_choice(v), kind="secondary")
                b.pack(side="left", padx=(0, d.px(T.S)))
                self.choice_buttons.append(b)
            if explicit_note:
                text_label(self, d, CHANGE_IN_SETTINGS, style="small", fg=T.TEXT_TERTIARY).pack(
                    fill="x", pady=(d.px(T.S), 0))
        elif self.mode == "off_in_settings":
            self.initial = None
            Banner(self, d, "warning", OFF_IN_SETTINGS_TITLE, OFF_IN_SETTINGS_BODY,
                   actions=((CHECK_AGAIN, on_check_again, "quiet"),)).pack(fill="x")
        else:
            self.initial = None
            Banner(self, d, "info", CANT_TELL_TITLE, CANT_TELL_BODY,
                   actions=((OPEN_AT_SIGNIN, lambda: on_choice(True), "secondary"),
                            (DONT_OPEN_AT_SIGNIN, lambda: on_choice(False), "secondary"),
                            (CHECK_AGAIN, on_check_again, "quiet"))).pack(fill="x")

    @property
    def has_continue(self):
        return self.mode != "explicit"

    def submission(self):
        """What an untouched or changed Continue submits: (submitted, changed)."""
        if self.mode == "checkbox":
            return self.checkbox.checked, self.checkbox.checked != self.initial
        return None, False

    def set_enabled(self, enabled):
        if self.checkbox is not None:
            self.checkbox.set_enabled(enabled)
        for b in self.choice_buttons:
            b.set_enabled(enabled)


class _SigninQuestion(SetupPage):
    """Shared by OB-8, RC-2 and SI-F: question view, result view (OB-8b), not-saved view (OB-8f)."""

    explicit_note = False

    def __init__(self, parent, design, flow, footer, banner=None):
        self.view = "question"
        self.submitted, self.changed = None, False
        self.last = None
        self.control = None
        super().__init__(parent, design, flow, footer, banner)

    def build(self):
        self.body = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.body.pack(fill="x")
        self.windows = self.flow.windows_state()
        self.render()

    # -- views
    def render(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.control = None
        if self.view == "question":
            self.clear_banner()
            self.lead_banner()
            self.question_view()
        elif self.view == "result":
            self.result_view()
        else:
            self.not_saved_view()
        if self.primary_button is not None:
            self._sync_footer()

    def lead_banner(self):
        pass

    def question_view(self):
        d = self.design
        tk.Label(self.body, text="Open GuardianX when you sign in?", font=d.font("title"), fg=T.TEXT_PRIMARY,
                 bg=T.BG_WINDOW, anchor="w").pack(fill="x", pady=(0, d.px(T.S)))
        self.question_intro()
        self.control = SigninControl(self.body, d, self.windows, self.ctl.signin_choice(), self._choose,
                                     self._check_again, explicit_note=self.explicit_note)
        self.control.pack(fill="x", pady=(0, d.px(T.M)))
        self.question_outro()

    def question_intro(self):
        pass

    def question_outro(self):
        pass

    def result_view(self):
        d = self.design
        r = self.last
        sentence = {ON: "GuardianX is set to open when you sign in.",
                    OFF: "GuardianX is not set to open when you sign in.",
                    OFF_IN_SETTINGS: "Windows’ own Startup settings have turned GuardianX off.",
                    CANT_TELL: "GuardianX couldn’t check what Windows is set to."}[r.windows_state]
        title = ("GuardianX couldn’t check whether Windows accepted this" if r.outcome == autostart.UNVERIFIED
                 else "Windows didn’t accept this")
        if r.windows_state == OFF_IN_SETTINGS:
            # SI-14 (R1-F1; 4.2 reopened by the user's D6): Windows' own setting turned it off — no write action.
            self.show_banner("error", title, f"Everything else is saved. {sentence} GuardianX won’t change that. To "
                                             "turn it on, use Windows Settings › Apps › Startup.")
        else:
            self.show_banner("error", title, f"Everything else is saved. {sentence} You can try again now, or "
                                             "change it later in Settings.",
                             actions=(("Try again", self._retry_change, "secondary"),))
        tk.Label(self.body, text="Open GuardianX when you sign in?", font=d.font("title"), fg=T.TEXT_PRIMARY,
                 bg=T.BG_WINDOW, anchor="w").pack(fill="x", pady=(0, d.px(T.S)))
        for label, value in (("Windows is set to", WINDOWS_WORDS[r.windows_state]),
                             ("Your choice", CHOICE_WORDS[bool(self.submitted)])):
            row = tk.Frame(self.body, bg=T.BG_WINDOW)
            row.pack(fill="x", pady=(0, d.px(T.XS)))
            tk.Label(row, text=label, font=d.font("small"), fg=T.TEXT_SECONDARY, bg=T.BG_WINDOW, width=18,
                     anchor="w").pack(side="left")
            tk.Label(row, text=value, font=d.font("body_strong"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                     anchor="w").pack(side="left")

    def not_saved_view(self):
        state = self.last.windows_state if self.last is not None else self.windows
        self.show_banner("error", "GuardianX couldn’t save your answer",
                         f"{WINDOWS_NOW[state]} GuardianX couldn’t save that you answered this question, so it "
                         "can’t move on yet. Please try again, and contact the Tech Support Team if this keeps "
                         "happening.")

    # -- footer
    def build_footer(self):
        self.add_primary("Continue", self.primary_action)
        self._sync_footer()

    def _sync_footer(self):
        b = self.primary_button
        if self.view == "not_saved":
            b.set_text("Try again")
            b.pack(side="left")
        elif self.view == "result":
            b.set_text("Continue")
            b.pack(side="left")
        elif self.control is not None and self.control.has_continue:
            b.set_text("Continue")
            b.pack(side="left")
        else:
            b.pack_forget()           # explicit choice: no plain Continue (UXD-29 A)

    def initial_focus(self):
        if self.view == "question" and self.control is not None:
            if self.control.mode == "explicit":
                return None           # no button is pre-selected or focused (SI-F)
            if self.control.checkbox is not None:
                return self.control.checkbox
        return self.primary_button if self.primary_button and self.primary_button.winfo_ismapped() else None

    def primary(self):
        if self.view == "question" and (self.control is None or not self.control.has_continue):
            return
        super().primary()

    def set_busy(self, busy, text=None):
        super().set_busy(busy, text)
        if self.control is not None:
            self.control.set_enabled(not busy)

    # -- actions
    def primary_action(self):
        if self.view == "not_saved":
            self.windows = self.flow.windows_state()       # re-read; write only if still needed
            self._apply(self.windows, self.submitted, self.changed)
        elif self.view == "result":
            self.advance()
        else:
            submitted, changed = self.control.submission()
            self._apply(self.windows, submitted, changed)

    def _choose(self, value):
        self._apply(self.windows, value, True)

    def _check_again(self):
        if self.flow.busy:
            return
        self.windows = self.flow.windows_state()
        self.render()

    def _apply(self, windows, submitted, changed):
        self.submitted, self.changed = submitted, changed
        self.flow.run(lambda: self.ctl.apply_signin_choice(windows, submitted, changed), self._after_apply,
                      "Applying…")

    def _retry_change(self):
        self.flow.run(lambda: self.ctl.retry_windows_change(self.submitted), self._after_retry, "Applying…")

    def _after_apply(self, result):
        self.last = result
        if result.outcome == ec.PROGRESS_NOT_SAVED:
            self.view = "not_saved"
            self.render()
        elif result.outcome in (ec.NO_CHANGE, autostart.APPLIED):
            self.advance()
        else:
            self.view = "result"
            self.render()

    def _after_retry(self, result):
        self.last = result
        if result.outcome == autostart.APPLIED:
            self.advance()
        else:
            self.render()

    def advance(self):
        raise NotImplementedError


class SigninPage(_SigninQuestion):
    """OB-8: no Back (the account exists, EN-2). X exits; the next launch resumes per the facts."""

    key, stage, meta = "OB-8", 3, "Step 8 of 10"
    done_subs = ("", "Agreed", "Done", "")

    def lead_banner(self):
        if self.entry_banner == "created":
            self.show_banner("success", "Setup is saved", "Two quick steps left.")
        elif self.entry_banner == "welcome_back":
            self.show_banner("info", "Welcome back — setup is saved",
                             "A few short steps are left before you can start a session.")

    def question_intro(self):
        self.para("GuardianX can open its window each time you sign in to Windows, as a reminder to start a session. "
                  "You can change this any time in Settings.", parent=self.body)

    def question_outro(self):
        if self.control is not None and self.control.mode == "checkbox":
            text_label(self.body, self.design, SEPARATE_FROM_AGREEMENT, style="small", fg=T.TEXT_TERTIARY).pack(
                fill="x")

    def advance(self):
        self.flow.go("OB-9")


class SessionsPage(SetupPage):
    """OB-9: Back reaches 8 in-flow (the router is not consulted, C26)."""

    key, stage, meta = "OB-9", 3, "Step 9 of 10"
    done_subs = ("", "Agreed", "Done", "")

    def build(self):
        d = self.design
        if self.entry_banner == "welcome_back":
            self.show_banner("info", "Welcome back", "One short step about how sessions work, then you can start.")
        elif self.entry_banner == "almost_done":
            self.show_banner("success", "Almost done",
                             "Your agreement is saved. One short step about how sessions work, then you can start.")
        self.heading("How sessions work")
        self.para("GuardianX only measures during a session, and you’re always in control of it.", fg=T.TEXT_PRIMARY)
        _bullets(self, ("Start a session when you begin working — from the GuardianX window or its icon next to the "
                        "clock.",
                        "Pause whenever you want a break from measuring, and Resume when you’re back.",
                        "End the session when you finish. Signing out or shutting down Windows ends it for you."),
                 glyph=T.G_FORWARD)
        self.heading("You can always see what GuardianX is doing", style="heading")
        for state, text in (("measuring", "A session is running and recording timing."),
                            ("paused", "The session is open; nothing is being recorded."),
                            ("not_measuring", "No session is running.")):
            row = tk.Frame(self.content, bg=T.BG_WINDOW)
            row.pack(fill="x", pady=(0, d.px(T.XS)))
            StatusBadge(row, d, state).pack(side="left")
            text_label(row, d, text, fg=T.TEXT_SECONDARY).pack(side="left", padx=(d.px(T.M), 0))
        self.para("The icon next to the clock shows the same symbols. If you can’t see it, click the arrow ^ next to "
                  "the clock.", pady=(d.px(T.S), d.px(T.M)))
        self.para("If you chose to have GuardianX open when you sign in, its window will appear as a reminder — it "
                  "still won’t measure until you select Start session.")

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-8"))
        self.add_primary("Continue", lambda: self.flow.go("OB-10"))


class ReadyPage(_CentredPage):
    """OB-10 (second redesign, 2026-10-19): a full-width completion band with the headline and the instruction, and a
    quieter zone below with the tip and the development-build marker. Open GuardianX stays the footer's one action."""

    key, meta = "OB-10", "Step 10 of 10"
    max_width = None
    align = "left"
    vcenter = False
    fill = True
    pad_x = 0
    pad_top = 0
    pad_bottom = 0

    def build(self):
        d = self.design
        self.failed = False
        self.banner_slot.pack_forget()
        self.banner_slot = None
        body = tk.Frame(self.content, bg=T.BG_WINDOW)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=0)
        band = tk.Frame(body, bg=T.BRAND_TINT)
        band.grid(row=0, column=0, sticky="nsew")
        column = CenteredColumn(band, d, T.BAND_WIDTH, bg=T.BRAND_TINT)
        column.pack(side="top", expand=True, fill="x", padx=d.px(T.PAGE_PAD_X), pady=d.px(T.XXXL))
        self.banner_slot = tk.Frame(column.inner, bg=T.BRAND_TINT)      # a failed finish reports here, above the headline
        self.banner_slot.pack(fill="x")
        mark = tk.Frame(column.inner, bg=T.SURFACE, width=d.px(72), height=d.px(72))
        mark.pack(anchor="w")
        mark.pack_propagate(False)
        tk.Label(mark, text=T.G_SUCCESS, font=d.font("icon_hero"), fg=T.SUCCESS[0], bg=T.SURFACE).pack(expand=True)
        tk.Label(column.inner, text="You’re all set", font=d.font("hero"), fg=T.TEXT_PRIMARY, bg=T.BRAND_TINT,
                 anchor="w").pack(fill="x", pady=(d.px(T.L), d.px(T.S)))
        text_label(column.inner, d, "GuardianX is ready. Nothing is being measured yet — open GuardianX and press Start "
                   "session when you begin working.", style="hero_lead", fg=T.TEXT_PRIMARY, bg=T.BRAND_TINT,
                   max_width=T.BAND_WIDTH).pack(fill="x")
        lower = tk.Frame(body, bg=T.BG_WINDOW)
        lower.grid(row=1, column=0, sticky="nsew")
        below = CenteredColumn(lower, d, T.BAND_WIDTH)
        below.pack(side="top", fill="x", padx=d.px(T.PAGE_PAD_X), pady=(d.px(T.XXL), d.px(T.XL)))
        row = tk.Frame(below.inner, bg=T.BG_WINDOW)
        row.pack(fill="x")
        tk.Label(row, text=T.G_PIN, font=d.font("icon"), fg=T.BRAND, bg=T.BG_WINDOW).pack(side="left", anchor="n")
        cell = tk.Frame(row, bg=T.BG_WINDOW)
        cell.pack(side="left", fill="x", expand=True, padx=(d.px(T.M), 0))
        text_label(cell, d, "Tip: to keep GuardianX handy, right-click its icon in the taskbar and choose Pin to "
                   "taskbar.", style="reading", fg=T.TEXT_SECONDARY, max_width=700).pack(fill="x")
        # Decision 1 / UXD-17: a centred page has no rail to carry the marker. It sits in the body, not the footer:
        # Back + marker + Open GuardianX + meta need 771 px, more than the 640 px minimum window (host smoke 2026-10-17).
        DevMarker(below.inner, d, bg=T.BG_WINDOW, width=520).pack(anchor="w", pady=(d.px(T.L), 0))

    def build_footer(self):
        self.add_back(lambda: self.flow.go("OB-9"))
        self.add_primary("Open GuardianX", self._finish)

    def _finish(self):
        self.flow.run(self.ctl.finish_setup, self._after, "Finishing…")

    def _after(self, outcome):
        if outcome == ec.OK:
            self.flow.request_home("screen 10")
            return
        self.failed = True
        self.show_banner("error", "GuardianX couldn’t finish setting up",
                         "Nothing is being measured. Please try again, and contact the Tech Support Team if this "
                         "keeps happening.")
        self.scroll.see(self.banner_widget)
        self.primary_button.set_text("Try again")


# ============================================================================= RS-8 / RS-8b
class RecoveryPage(_CentredPage):
    """RS-8: an interrupted dev-stub attempt; Start again clears P1 -> screen 1, empty draft."""

    key = "RS-8"

    def build(self):
        self.show_banner("info", "Setup didn’t finish last time",
                         "Setup wasn’t saved on this computer. This development build doesn’t create an account or keep "
                         "your details, so please enter them again. Nothing is being measured.")

    def build_footer(self):
        DevMarker(self.footer.left, self.design, bg=T.SURFACE, width=360).pack(side="left")
        self.add_primary("Start again", self._start_again)

    def _start_again(self):
        self.flow.run(self.ctl.resolve_enrollment_recovery, self._after, "Starting again…")

    def _after(self, outcome):
        if outcome == ec.OK:
            self.flow.go("OB-1")
        elif outcome == ec.REFUSED:
            self.flow.go("RS-8b")
        else:
            self.show_banner("error", *PROGRESS_NOT_SAVED)
            self.primary_button.set_text("Try again")


class BlockedRecoveryPage(_CentredPage):
    """RS-8b: a client that could reach a server — blocked (UXD-30). No resubmission, no editing."""

    key = "RS-8b"

    def build(self):
        d = self.design
        self.show_banner("error", "GuardianX can’t confirm whether your account was created",
                         "To avoid creating a second account, it won’t send your details again. Nothing is being "
                         "measured. Please contact the Tech Support Team.")
        tk.Label(self.content, text=T.TECH_SUPPORT, font=d.font("heading"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w").pack(fill="x", pady=(0, d.px(T.S)))
        ContactBlock(self.content, d, open_mail=self.flow.shell._open_mail,
                     clipboard=self.flow.shell._clipboard).pack(fill="x")

    def build_footer(self):
        # UXD-1 / Decision 1: every setup footer carries the marker (as RS-8 does). Latent in rc.2: this screen needs a
        # non-dev-stub enrollment attempt, which no shipped client writes (post-Phase-8 audit, 2026-10-18).
        DevMarker(self.footer.left, self.design, bg=T.SURFACE, width=360).pack(side="left")
        self.add_primary("Close GuardianX", self.flow.exit, kind="secondary")


# ============================================================================= re-consent
class ReconsentAgreementPage(_AgreementBody, SetupPage):
    """RC-1 (cause-specific intro) and RC-4. Agree writes P2 THEN the agreement (SP-12)."""

    key, rail, stage, meta = "RC-1", "reconsent", 0, "Step 1 of 2"

    def build(self):
        cause = self.flow.reconsent_cause
        title, body = RECONSENT_INTRO.get(cause, RECONSENT_INTRO["missing"])
        self.heading(title)
        self.build_agreement(intro_body=body)

    def build_footer(self):
        self.not_now = Button(self.footer.left, self.design, "Not now", self.close, kind="secondary",
                              parent_bg=T.SURFACE)
        self.not_now.pack(side="left")
        self.add_primary("Agree and continue", self._agree)

    def initial_focus(self):
        return self.agree_box

    def set_busy(self, busy, text=None):
        super().set_busy(busy, text)
        self.not_now.set_enabled(not busy)
        self.agree_box.set_enabled(not busy)

    def _agree(self):
        if not self.agree_box.checked:
            self.agree_error.configure(text=AGREE_ERROR)
            return
        cause = self.flow.reconsent_cause
        self.flow.run(lambda: self.ctl.record_reagreement(cause), self._after, "Saving your agreement…")

    def _after(self, outcome):
        if outcome == ec.OK:
            self.flow.go("RC-2", banner="agreed")
            return
        self.show_banner("error", "Your agreement wasn’t saved",
                         "GuardianX could not save your agreement, so it has not started measuring anything. Nothing "
                         "on this computer was changed. Please try again, and contact the Tech Support Team if this "
                         "keeps happening.")
        self.primary_button.set_text("Try again")

    def close(self):
        self.flow.confirm_close(*CLOSE_WITHOUT_AGREEING_COPY, safe="Go back", consequential="Close GuardianX")


CLOSE_WITHOUT_AGREEING_COPY = ("Close GuardianX without agreeing?",
                               "GuardianX won’t measure anything until you agree. Your setup and everything already "
                               "recorded are kept. It will ask again next time you open it.")


class ReconsentSigninPage(_SigninQuestion):
    """RC-2 / RS-9: step 2. Continue settles M3, then clears P2; X clears P2 without any write."""

    key, rail, stage, meta = "RC-2", "reconsent", 1, "Step 2 of 2"
    done_subs = ("Agreed", "")

    def __init__(self, parent, design, flow, footer, banner=None):
        self.p2_failed = False
        super().__init__(parent, design, flow, footer, banner)

    def lead_banner(self):
        if self.entry_banner == "agreed":
            self.show_banner("success", "Thank you — your agreement is saved",
                             "GuardianX can measure again whenever you start a session.")
        elif self.entry_banner == "resumed":
            self.show_banner("success", "Your agreement is saved", "One more question before you continue.")

    def question_intro(self):
        lead = STEP2_LEAD.get(self.flow.reconsent_cause, STEP2_LEAD["missing"])
        self.para(lead, parent=self.body)

    def render(self):
        if self.p2_failed:
            for child in self.body.winfo_children():
                child.destroy()
            self.control = None
            self.show_banner("error", *PROGRESS_NOT_SAVED)
            self.primary_button.set_text("Try again")
            self.primary_button.pack(side="left")
            return
        super().render()

    def primary_action(self):
        if self.p2_failed:
            self._resolve()
            return
        super().primary_action()

    def primary(self):
        if self.p2_failed:
            super(_SigninQuestion, self).primary()
            return
        super().primary()

    def advance(self):
        # M3 is settled; now P2 is cleared (read back), then Home or screen 9 (journeys §2.7).
        self._resolve()

    def _resolve(self):
        self.flow.run(self.ctl.resolve_reconsent_step2, self._after_resolve, "Saving…")

    def _after_resolve(self, outcome):
        if outcome != ec.OK:
            self.p2_failed = True
            self.render()
            return
        if self.flow.setup_finished():
            self.flow.request_home("re-consent step 2")
        else:
            self.flow.go("OB-9", banner="almost_done")

    def close(self):
        # Closing resolves step 2: no Windows write, M3 untouched, P2 cleared (SP-10).
        self.flow.run(self.ctl.resolve_reconsent_step2, self._after_close, "Closing…")

    def _after_close(self, outcome):
        if outcome == ec.OK and self.flow.setup_finished():
            if not self.flow.request_home("re-consent step 2 closed", hidden=True):
                self.flow.exit()
        else:
            self.flow.exit()          # M4 absent, or P2 still present: Home is not authorized


class SigninQuestionPage(_SigninQuestion):
    """SI-F (R5m, UXD-29 A): asked once, explicitly; X writes nothing and hides into the tray."""

    key = "SI-F"
    rail = None
    explicit_note = True

    def question_view(self):
        d = self.design
        tk.Label(self.body, text="Open GuardianX when you sign in?", font=d.font("title"), fg=T.TEXT_PRIMARY,
                 bg=T.BG_WINDOW, anchor="w").pack(fill="x", pady=(d.px(T.XL), d.px(T.S)))
        self.para("Windows is set to open GuardianX when you sign in. GuardianX now opens its window each time, so "
                  "you can start a session when you’re ready. It never starts measuring by itself.",
                  fg=T.TEXT_PRIMARY, parent=self.body)
        self.para("Do you want it to open when you sign in?", parent=self.body)
        # The explicit choice, whatever the live read now says: R5m decided on a verified "on".
        self.control = SigninControl(self.body, d, ON, "", self._choose, self._check_again, explicit_note=True,
                                     explicit_text=False)
        self.control.pack(fill="x", pady=(0, d.px(T.M)))

    def _choose(self, value):
        self._apply(ON, value, True)

    def build_footer(self):
        DevMarker(self.footer.left, self.design, bg=T.SURFACE, width=360).pack(side="left")
        super().build_footer()

    def advance(self):
        self.flow.request_home("sign-in question")

    def close(self):
        # Nothing written; Home hidden (tray, nothing measured); asked again next launch (C30).
        if not self.flow.request_home("sign-in question closed", hidden=True):
            self.flow.exit()


PAGES = {cls.key: cls for cls in (
    WelcomePage, WhyPage, MeasuresPage, AgreementPage, AccountPage, RecoveryQuestionsPage, ReviewPage,
    SigninPage, SessionsPage, ReadyPage, RecoveryPage, BlockedRecoveryPage, ReconsentAgreementPage,
    ReconsentSigninPage, SigninQuestionPage)}
