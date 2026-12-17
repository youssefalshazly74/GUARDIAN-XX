"""About the study (Phase 4 Stage 4.4; AB-1, with REQ-TS's Tech Support Team section from r6.4).

Sources: gallery `app.html` AB-1; `UX_REQUIREMENTS_TRACEABILITY.md` REQ-TS (TS-1…TS-5), REQ-WD (no promise);
D4 (the plain-language feature list: the same twelve items as onboarding screen 3). The agreement version and
date come from the stored consent fact; *Read the agreement* opens the read-only viewer, marked DRAFT.
Technical help goes to the Tech Support Team; questions about the study, the agreement or data stay with the
study team, whose details remain a marked gap (UXD-10).
"""

import tkinter as tk

from .. import consent_gate
from ..ui import notify
from ..ui.design import tokens as T
from ..ui.design.widgets import Button, Columns, ContactBlock, text_label
from .content_blocks import measure_columns, never_grid, section_heading
from .pages import Page
from .settings_page import accepted_text, placeholder
from .setup_pages import MEASURES, NEVER_RECORDED

INTRO = ("GuardianX is part of a graduation research study at the Egyptian Chinese University. It records the "
         "timing of how you use your keyboard and mouse — never what you type.")
RECORDED_HEADING = "Recorded each minute while a session is measuring"
NEVER_HEADING = "Never recorded"
AGREEMENT_HEADING = "Your agreement"
QUESTIONS_HEADING = "Questions about the study"
QUESTIONS = "Questions about the study, your agreement or your data: contact the study team."
STUDY_PLACEHOLDER = "[ Study team contact details — not yet provided ]"


class AboutPage(Page):
    key = "about"
    max_width = T.WIDE_WIDTH
    align = "center"
    vcenter = False

    def __init__(self, parent, design, shell, open_mail=None, clipboard=None):
        super().__init__(parent, design)
        self.shell = shell
        d = design
        self.title("About the study")
        text_label(self.content, d, INTRO, style="lead", fg=T.TEXT_SECONDARY, max_width=640).pack(fill="x")
        section_heading(self.content, d, RECORDED_HEADING, first=True)
        measure_columns(self.content, d, MEASURES).pack(fill="x")
        section_heading(self.content, d, NEVER_HEADING)
        never_grid(self.content, d, NEVER_RECORDED).pack(fill="x")

        # "Your agreement" and "Questions about the study" side by side when the window is wide enough.
        pair = Columns(self.content, d, max_cols=2, two_at=(760, 720))
        pair.pack(fill="x")
        agreement_cell, questions_cell = pair.add(), pair.add()
        section_heading(agreement_cell, d, AGREEMENT_HEADING)
        row = tk.Frame(agreement_cell, bg=T.BG_WINDOW)
        row.pack(fill="x")
        try:
            version = shell.store.get_client_state(consent_gate.CONSENT_VERSION_KEY) or consent_gate.CONSENT_VERSION
        except Exception as exc:  # noqa: BLE001 - R2-F2: an unreadable fact never breaks the page; logged
            notify.log(f"About: the agreement version could not be read: {type(exc).__name__}")
            version = consent_gate.CONSENT_VERSION
        tk.Label(row, text=f"{accepted_text(shell.store)} · version {version}", font=d.font("reading"),
                 fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW, anchor="w", justify="left").pack(fill="x")
        Button(row, d, "Read the agreement", shell.show_agreement, kind="quiet").pack(anchor="w", pady=(d.px(T.XS), 0))
        section_heading(questions_cell, d, QUESTIONS_HEADING)
        text_label(questions_cell, d, QUESTIONS, style="reading", fg=T.TEXT_SECONDARY).pack(fill="x", pady=(0, d.px(T.S)))
        placeholder(questions_cell, d, STUDY_PLACEHOLDER).pack(anchor="w")

        # r6.4 REQ-TS: the Tech Support Team section (technical help only).
        section_heading(self.content, d, T.TECH_SUPPORT)
        text_label(self.content, d, T.TECH_SUPPORT_LEAD, style="reading", fg=T.TEXT_SECONDARY).pack(
            fill="x", pady=(0, d.px(T.M)))
        self.contacts = ContactBlock(self.content, d, open_mail=open_mail, clipboard=clipboard)
        self.contacts.pack(fill="x", anchor="w", pady=(0, d.px(T.XL)))
