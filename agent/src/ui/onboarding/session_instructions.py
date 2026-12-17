"""Screen 9: Session Instructions screen (Decision 1).

Includes the required 'Development build — not connected to the study server' marker.
"""

import tkinter as tk

from ..components import CardFrame, DevBuildBadge, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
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


class SessionInstructionsScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back

        # Header
        header = ScreenHeader(
            self,
            title="Session Operations",
            subtitle="How data collection runs in the background.",
            step=9,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 12))

        # Decision 1 required marker
        dev_badge = DevBuildBadge(self)
        dev_badge.pack(fill="x", pady=(0, 12))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=20)

        instructions = [
            (
                "Starting a Session",
                "When you are ready to begin, right-click the GuardianX tray icon and select "
                "'Start Session'. A local session entry is initialized and collection begins.",
            ),
            (
                "The Tray Icon Shows the Current State",
                "The GuardianX tray icon tells you what is happening at a glance: green while "
                "a session is collecting, amber while it is paused, and grey when nothing is "
                "being measured. 'Pause' stops measurement immediately and keeps the minute "
                "already collected; 'Resume' starts it again.",
            ),
            (
                "Ending a Session",
                "When your work day or task is finished, click 'End Session' from the tray, or "
                "simply shut the computer down. The active session is cleanly finalized in your "
                "local buffer.",
            ),
            (
                "Keeping the Keyboard Hook Fresh",
                "At each 60-second boundary GuardianX replaces its low-level keyboard hook with "
                "a fresh one. Windows can stop delivering events to a hook without reporting an "
                "error, and this cannot be detected from inside the application; replacing the "
                "hook does not prevent that, it limits how much of a session a silent failure "
                "could affect.",
            ),
        ]

        for title, desc in instructions:
            item = tk.Frame(card, bg=SURFACE_CARD)
            item.pack(fill="x", pady=(0, 12))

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
        scroll.pack(fill="both", expand=True, pady=(0, 16))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        next_btn = PrimaryButton(nav, text="Continue", command=self._on_next)
        next_btn.pack(side="right")
