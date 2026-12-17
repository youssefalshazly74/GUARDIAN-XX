"""Screen 1: Splash screen (Build Spec §01)."""

import tkinter as tk
from PIL import ImageTk

from ..components import PrimaryButton
from ..icons import draw_shield_image
from ..theme import (
    ACCENT,
    BG_DARK,
    FONT_BODY,
    FONT_SUBTITLE,
    FONT_TITLE,
    TEXT_DIM,
    TEXT_MAIN,
    TEXT_MUTED,
)


class SplashScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=32, **kwargs)
        self._state = state
        self._on_next = on_next

        # Center container
        center = tk.Frame(self, bg=BG_DARK)
        center.pack(expand=True, fill="both")

        # Large brand shield mark
        self._shield_pil = draw_shield_image(96)
        self._shield_photo = ImageTk.PhotoImage(self._shield_pil)
        icon_lbl = tk.Label(center, image=self._shield_photo, bg=BG_DARK)
        icon_lbl.image = self._shield_photo
        icon_lbl.pack(pady=(40, 16))

        # Brand Title
        title_lbl = tk.Label(
            center,
            text="GuardianX",
            bg=BG_DARK,
            fg=TEXT_MAIN,
            font=("Segoe UI", 24, "bold"),
        )
        title_lbl.pack(pady=(0, 6))

        sub_lbl = tk.Label(
            center,
            text="Behavioural Anomaly Detection Research Client",
            bg=BG_DARK,
            fg=ACCENT,
            font=FONT_SUBTITLE,
        )
        sub_lbl.pack(pady=(0, 20))

        desc_lbl = tk.Label(
            center,
            text=(
                "A desktop research client that learns the physical rhythm of how you "
                "type and move the mouse, so the study can tell whether the person at a "
                "computer is its usual operator.\n\n"
                "No audio, no video, no screen captures, and no typed text — timing only."
            ),
            bg=BG_DARK,
            fg=TEXT_MUTED,
            font=FONT_BODY,
            wraplength=480,
            justify="center",
        )
        desc_lbl.pack(pady=(0, 32))

        btn = PrimaryButton(center, text="Get Started", command=self._on_next)
        btn.pack(ipadx=12, ipady=4)

        ver_lbl = tk.Label(
            self,
            text="Egyptian Chinese University — Stage 1 Client",
            bg=BG_DARK,
            fg=TEXT_DIM,
            font=FONT_BODY,
        )
        ver_lbl.pack(side="bottom", pady=(16, 0))
