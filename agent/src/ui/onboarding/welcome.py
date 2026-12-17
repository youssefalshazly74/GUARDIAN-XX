"""Screen 3: Welcome screen (Build Spec §01)."""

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


class WelcomeScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back

        # Header
        header = ScreenHeader(
            self,
            title="Welcome to the Study",
            subtitle="Thank you for taking part in the GuardianX behavioural-security study at ECU.",
            step=3,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 20))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=20)

        points = [
            (
                "🛡️ Privacy by Architecture",
                "GuardianX never records text, passwords, audio, video, or full screen contents. "
                "Only aggregate timing metrics are computed locally on your device.",
            ),
            (
                "⏱️ 60-Second Epoch Buffering",
                "Sensor events are accumulated into 60-second summary rows and held in a local "
                "SQLite buffer on this computer until they are delivered. If the connection "
                "drops, the summaries wait on the device rather than being lost.",
            ),
            (
                "🛑 Total User Sovereignty",
                "You maintain total control. You decide when a session starts, and one click "
                "instantly pauses or halts all sensor hooks.",
            ),
        ]

        for title, body in points:
            item = tk.Frame(card, bg=SURFACE_CARD)
            item.pack(fill="x", pady=(0, 14))

            p_title = tk.Label(
                item,
                text=title,
                bg=SURFACE_CARD,
                fg=ACCENT,
                font=FONT_BODY_BOLD,
                anchor="w",
            )
            p_title.pack(fill="x")

            p_desc = tk.Label(
                item,
                text=body,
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
