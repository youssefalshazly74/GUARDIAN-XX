"""Startup Preference screen (Decisions 2, 17).

Stores preference in state memory only; no HKCU Run registry modifications
occur until final confirmation on Review screen.

Shown twice, in two different places, which is why the step label, the default and the
closing note are arguments rather than constants:

  - during onboarding, as step 2 of 10, ticked by default, applied at Review (D6);
  - during re-consent after a reinstall, UNTICKED by default (NEW-B6, fixed 2026-10-10).

The re-consent default is deliberately the opposite of the onboarding one. An uninstall
removes the Run value, and putting it back without asking would re-enable a Windows
startup entry on the strength of a preference given to an installation that no longer
exists. The participant is asked again instead, and silence means no.
"""

import tkinter as tk

from ..components import CardFrame, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
from ..theme import (
    BG_DARK,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_SMALL,
    SURFACE_CARD,
    TEXT_DIM,
    TEXT_MAIN,
    TEXT_MUTED,
)


# The sentence that closes the card during onboarding: there, the choice is held in
# memory and written to Windows only at Review -> Confirm (D6, Build Spec Phase 2 ruling
# on Decision 17). Re-consent applies it immediately and passes its own wording.
ONBOARDING_NOTE = (
    "Note: This setting is kept in memory during setup and will only be applied "
    "to Windows when you finish enrollment."
)


class StartupPrefScreen(tk.Frame):
    def __init__(
        self,
        parent,
        state,
        on_next,
        on_back=None,
        step=2,
        total_steps=10,
        default=True,
        note=None,
        **kwargs,
    ):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back
        self._default = default

        # Header
        header = ScreenHeader(
            self,
            title="Startup Preference",
            subtitle="Configure how GuardianX launches on your computer.",
            step=step,
            total_steps=total_steps,
        )
        header.pack(fill="x", pady=(0, 20))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=20)

        card_title = tk.Label(
            card,
            text="Automatic Launch",
            bg=SURFACE_CARD,
            fg=TEXT_MAIN,
            font=FONT_BODY_BOLD,
            anchor="w",
        )
        card_title.pack(fill="x", pady=(0, 8))

        # Ticked by default during onboarding, unticked during re-consent (NEW-B6).
        current_val = self._state.get("startup_pref", default)
        self._pref_var = tk.BooleanVar(value=current_val)

        chk = tk.Checkbutton(
            card,
            text="Start GuardianX automatically when Windows starts",
            variable=self._pref_var,
            bg=SURFACE_CARD,
            fg=TEXT_MAIN,
            selectcolor=BG_DARK,
            activebackground=SURFACE_CARD,
            activeforeground=TEXT_MAIN,
            font=FONT_BODY,
            anchor="w",
        )
        chk.pack(fill="x", pady=(4, 12))

        desc = tk.Label(
            card,
            text=(
                "When enabled, GuardianX starts minimized in your system tray upon login.\n\n"
                "It remains completely idle and does NOT collect any data until you explicitly "
                "click 'Start Session'.\n\n"
                + (ONBOARDING_NOTE if note is None else note)
            ),
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=FONT_SMALL,
            wraplength=480,
            justify="left",
            anchor="w",
        )
        desc.pack(fill="x")

        # Bottom navigation
        nav = tk.Frame(self, bg=BG_DARK)
        nav.pack(fill="x", side="bottom")
        scroll.pack(fill="both", expand=True, pady=(0, 20))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        next_btn = PrimaryButton(nav, text="Continue", command=self._handle_next)
        next_btn.pack(side="right")

    def _handle_next(self):
        self._state["startup_pref"] = self._pref_var.get()
        self._on_next()
