"""Screen 10: Ready / Setup Complete screen (Decisions 1, 4).

Features the required 'Development build — not connected to the study server' marker
and taskbar pinning guidance.
"""

import tkinter as tk

from ...platform.taskbar_pin import get_taskbar_pin_text
from ..components import CardFrame, DevBuildBadge, PrimaryButton, ScreenHeader, ScrollArea
from ..theme import (
    ACCENT,
    BG_DARK,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    PRIMARY,
    SUCCESS_GREEN,
    SURFACE_CARD,
    TEXT_DIM,
    TEXT_MAIN,
    TEXT_MUTED,
)


class ReadyScreen(tk.Frame):
    def __init__(self, parent, state, on_finish, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_finish = on_finish

        # Header
        header = ScreenHeader(
            self,
            title="Setup Complete!",
            subtitle="GuardianX is installed and ready for research collection.",
            step=10,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 12))

        # Decision 1 required marker
        dev_badge = DevBuildBadge(self)
        dev_badge.pack(fill="x", pady=(0, 12))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=20)

        # Success message
        success_title = tk.Label(
            card,
            text="✓ Setup Complete (Local Development Build)",
            bg=SURFACE_CARD,
            fg=SUCCESS_GREEN,
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        )
        success_title.pack(fill="x", pady=(0, 8))

        summary_desc = tk.Label(
            card,
            # Interim wording (OI-01) until the visible-normal-state decision D5:
            # GuardianX has no window after this screen, and on Windows 11 its
            # icon starts out hidden behind the ^ in the notification area — the
            # 2026-10-08 VM screenshot shows it there and nowhere else. The old
            # text sent participants to look "near the Windows clock" for an icon
            # Windows was hiding.
            text=(
                "GuardianX is now configured on this computer. When you click Finish "
                "it keeps running in the background, with no window of its own.\n\n"
                "Its shield icon is in the notification area next to the clock. If you "
                "cannot see it, click the ^ arrow there to show hidden icons. "
                "Right-click the shield to start or end a session.\n\n"
                "Remember: No data is recorded until you choose to start a session from the tray."
            ),
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=FONT_BODY,
            wraplength=480,
            justify="left",
            anchor="w",
        )
        summary_desc.pack(fill="x", pady=(0, 16))

        # Taskbar pin prompt box
        pin_box = tk.Frame(card, bg=BG_DARK, padx=12, pady=10, highlightbackground=ACCENT, highlightthickness=1)
        pin_box.pack(fill="x")

        pin_hdr = tk.Label(
            pin_box,
            text="📌 Recommended: Pin to Taskbar",
            bg=BG_DARK,
            fg=ACCENT,
            font=FONT_BODY_BOLD,
            anchor="w",
        )
        pin_hdr.pack(fill="x", pady=(0, 4))

        pin_lbl = tk.Label(
            pin_box,
            text=get_taskbar_pin_text(),
            bg=BG_DARK,
            fg=TEXT_MAIN,
            font=FONT_SMALL,
            wraplength=450,
            justify="left",
            anchor="w",
        )
        pin_lbl.pack(fill="x")

        # Bottom navigation
        nav = tk.Frame(self, bg=BG_DARK)
        nav.pack(fill="x", side="bottom")
        scroll.pack(fill="both", expand=True, pady=(0, 16))
        card.pack(fill="both", expand=True)

        # "Finish", not "Finish & Open GuardianX": Finish closes this window and
        # opens nothing, because there is nothing to open (OI-01, VM-proven
        # 2026-10-08). Restore an "Open" label only together with a real window.
        finish_btn = PrimaryButton(nav, text="Finish", command=self._on_finish)
        finish_btn.pack(side="right")
