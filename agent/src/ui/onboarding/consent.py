"""Screen 5: Participant Informed Consent screen (Decision 8).

Features DRAFT FOR REVIEW text naming Egyptian Chinese University (no ethics claim),
versioned 2026-09-15.v1, and mandatory confirmation checkbox.
"""

import tkinter as tk

# Defined by the consent gate, which decides whether a stored agreement is still valid,
# and re-exported here for the setup screens that import it from this module (Phase 4
# Stage 4.0a, 2026-10-11).
from ...consent_gate import CONSENT_VERSION  # noqa: F401
from ..components import CardFrame, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
from ..theme import (
    BG_DARK,
    ERROR_RED,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_SMALL,
    SURFACE_CARD,
    SURFACE_INPUT,
    TEXT_DIM,
    TEXT_MAIN,
    TEXT_MUTED,
)

# The agreement text lives in agreement_draft.py since Phase 4 Stage 4.2 (one definition).
from ...agreement_draft import CONSENT_TEXT  # noqa: E402,F401


class ConsentScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back

        # Header
        header = ScreenHeader(
            self,
            title="Informed Consent Agreement",
            subtitle=f"Document Version {CONSENT_VERSION} (DRAFT FOR REVIEW - ECU)",
            step=5,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 16))

        # Card container with scrollable text
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=12)

        text_frame = tk.Frame(card, bg=SURFACE_CARD)
        text_frame.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(text_frame)
        scrollbar.pack(side="right", fill="y")

        text_widget = tk.Text(
            text_frame,
            wrap="word",
            yscrollcommand=scrollbar.set,
            bg=SURFACE_INPUT,
            fg=TEXT_MAIN,
            font=("Consolas", 9, "normal"),
            relief="flat",
            padx=12,
            pady=10,
            height=12,
        )
        text_widget.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=text_widget.yview)

        text_widget.insert("1.0", CONSENT_TEXT.strip())
        text_widget.configure(state="disabled")

        # Consent Checkbox
        self._agreed_var = tk.BooleanVar(value=self._state.get("consent_agreed", False))
        chk = tk.Checkbutton(
            card,
            text="I confirm that I am at least 18 years old and voluntarily agree to participate.",
            variable=self._agreed_var,
            bg=SURFACE_CARD,
            fg=TEXT_MAIN,
            selectcolor=BG_DARK,
            activebackground=SURFACE_CARD,
            activeforeground=TEXT_MAIN,
            font=FONT_BODY_BOLD,
            anchor="w",
            command=self._on_check_toggle,
        )
        chk.pack(fill="x", pady=(10, 4))

        self.error_label = tk.Label(
            card,
            text="",
            bg=SURFACE_CARD,
            fg=ERROR_RED,
            font=FONT_SMALL,
            anchor="w",
        )
        self.error_label.pack(fill="x")

        # Bottom navigation
        nav = tk.Frame(self, bg=BG_DARK)
        nav.pack(fill="x", side="bottom")
        scroll.pack(fill="both", expand=True, pady=(0, 12))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        self._next_btn = PrimaryButton(
            nav,
            text="Agree & Continue",
            command=self._handle_next,
        )
        self._next_btn.pack(side="right")

    def _on_check_toggle(self):
        if self._agreed_var.get():
            self.error_label.configure(text="")

    def _handle_next(self):
        if not self._agreed_var.get():
            self.error_label.configure(
                text="You must review and accept the consent agreement to proceed."
            )
            return

        self._state["consent_agreed"] = True
        self._state["consent_version"] = CONSENT_VERSION
        self._on_next()
