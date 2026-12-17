"""Screen 4: Study Instructions screen (Build Spec §01)."""

import tkinter as tk

from ..components import CardFrame, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
from ..theme import (
    ACCENT,
    BG_DARK,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_SMALL,
    SURFACE_CARD,
    TEXT_MAIN,
    TEXT_MUTED,
)


class InstructionsScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back

        # Header
        header = ScreenHeader(
            self,
            title="Study Instructions",
            subtitle="How to use GuardianX during your regular computer sessions.",
            step=4,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 20))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=20)

        # Phase 5 A1 (claim audit): the v3 wording promised a server upload, a network-identity check and
        # "NEVER captured" typing, none of which this build has. This legacy screen is unreachable (main.py
        # retired --onboarding) but is corrected so no false statement can ship even if it is bundled.
        guidelines = [
            (
                "1. System-Wide Input Monitoring (Low-Level Hooks)",
                "While a session is running, GuardianX listens to keyboard and mouse activity in every "
                "program, using low-level Windows event hooks. This allows the study to observe natural "
                "interaction timing while you work normally. This version saves small summaries of timing "
                "about once a minute on this computer only and does not send them anywhere.",
            ),
            (
                "2. Privacy: Timing & Rhythm Only",
                "What you type and what is on your screen are never saved or sent. GuardianX saves only "
                "timing and counts: typing speed, how long keys are held, click counts, and click positions "
                "on a coarse 10x10 grid. Pointer movement is used only to measure when you are active and the "
                "longest idle gap; the path of the pointer is not saved. Passwords, text and "
                "screenshots are not saved.",
            ),
            (
                "3. What Comes Next in Setup",
                "In the next steps, you will review the study agreement, enter participant details, "
                "and write 3 personal recovery questions. In this version those details are not saved "
                "or sent. Once set up, you decide when to start, pause, or end a session from the "
                "GuardianX window or its icon in the notification area.",
            ),
        ]

        for title, desc in guidelines:
            item = tk.Frame(card, bg=SURFACE_CARD)
            item.pack(fill="x", pady=(0, 14))

            p_title = tk.Label(
                item,
                text=title,
                bg=SURFACE_CARD,
                fg=TEXT_MAIN,
                font=FONT_BODY_BOLD,
                anchor="w",
            )
            p_title.pack(fill="x")

            p_desc = tk.Label(
                item,
                text=desc,
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                font=FONT_SMALL,
                wraplength=480,
                justify="left",
                anchor="w",
            )
            p_desc.pack(fill="x", pady=(2, 0))

        # Bottom navigation
        nav = tk.Frame(self, bg=BG_DARK)
        nav.pack(fill="x", side="bottom")
        scroll.pack(fill="both", expand=True, pady=(0, 20))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        next_btn = PrimaryButton(nav, text="Continue", command=self._on_next)
        next_btn.pack(side="right")
