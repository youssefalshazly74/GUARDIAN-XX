"""Reusable Tkinter/ttk components for GuardianX onboarding and settings.

Follows the UI+UX quality standard (§3.1A) and brand styling.
"""

import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

from .icons import draw_shield_image
from .theme import (
    ACCENT,
    BORDER_COLOR,
    BORDER_FOCUS,
    DEV_BADGE_BG,
    DEV_BADGE_FG,
    ERROR_RED,
    FONT_BADGE,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    PRIMARY,
    PRIMARY_HOVER,
    SURFACE_CARD,
    SURFACE_INPUT,
    TEXT_DIM,
    TEXT_MAIN,
    TEXT_MUTED,
    BG_DARK,
)


class CardFrame(tk.Frame):
    """Container frame with card surface background and subtle border."""

    def __init__(self, parent, padding=16, **kwargs):
        super().__init__(
            parent,
            bg=SURFACE_CARD,
            highlightbackground=BORDER_COLOR,
            highlightthickness=1,
            padx=padding,
            pady=padding,
            **kwargs,
        )


class ScrollArea(tk.Frame):
    """A vertically scrollable region whose scrollbar appears only when needed.

    Children are added to `.body`, not to the ScrollArea itself.

    §3.1A forbids controls hidden outside the usable window. Several onboarding
    screens are naturally taller than the wizard window -- Security Questions
    asks for 929px of content in a 620px window -- and without somewhere for the
    overflow to go, Tk simply never places the widgets that do not fit: measured
    on 2026-09-16, the Password and Confirm fields on Account and the third
    question/answer pair on Security Questions reported winfo_ismapped() == 0,
    so onboarding could not be completed at all. Scrolling is what makes the
    overflow reachable instead of absent, and it matters more at 125% and 150%
    scaling, where every screen is effectively taller.
    """

    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg=BG_DARK, **kwargs)

        self._canvas = tk.Canvas(self, bg=BG_DARK, highlightthickness=0, bd=0)
        self._scrollbar = tk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._scrollbar.set)
        self._canvas.pack(side="left", fill="both", expand=True)

        self.body = tk.Frame(self._canvas, bg=BG_DARK)
        self._body_id = self._canvas.create_window((0, 0), window=self.body, anchor="nw")

        self.body.bind("<Configure>", self._on_body_resize)
        self._canvas.bind("<Configure>", self._on_canvas_resize)
        # Wheel scrolling is bound only while the pointer is over this area, so
        # two scroll areas on one screen cannot both react to the same wheel.
        self._canvas.bind("<Enter>", self._bind_wheel)
        self._canvas.bind("<Leave>", self._unbind_wheel)

    # Keeps the scroll region matching the content and shows or hides the
    # scrollbar. Takes the Tk event; returns nothing.
    def _on_body_resize(self, _event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._sync_scrollbar()

    # Makes the content as wide as the viewport so nothing is cut off
    # horizontally. Takes the Tk event; returns nothing.
    def _on_canvas_resize(self, event):
        self._canvas.itemconfigure(self._body_id, width=event.width)
        self._sync_scrollbar()

    # Packs the scrollbar only when the content is taller than the viewport, so
    # a screen that fits shows no scrollbar at all. Takes nothing; returns
    # nothing.
    def _sync_scrollbar(self):
        needed = self.body.winfo_reqheight() > self._canvas.winfo_height()
        if needed and not self._scrollbar.winfo_ismapped():
            self._scrollbar.pack(side="right", fill="y")
        elif not needed and self._scrollbar.winfo_ismapped():
            self._scrollbar.pack_forget()

    # Starts and stops wheel scrolling as the pointer enters and leaves.
    # Take the Tk event; return nothing.
    def _bind_wheel(self, _event=None):
        self._canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        self._canvas.unbind_all("<MouseWheel>")

    # Scrolls the viewport, but only when there is something to scroll to.
    # Takes the Tk wheel event; returns nothing.
    def _on_wheel(self, event):
        if self.body.winfo_reqheight() <= self._canvas.winfo_height():
            return
        self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class PrimaryButton(tk.Button):
    """Brand-styled primary action button with hover transitions."""

    def __init__(self, parent, text, command=None, **kwargs):
        super().__init__(
            parent,
            text=text,
            command=command,
            bg=PRIMARY,
            fg=TEXT_MAIN,
            activebackground=PRIMARY_HOVER,
            activeforeground=TEXT_MAIN,
            font=FONT_BODY_BOLD,
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
            **kwargs,
        )
        self.bind("<Enter>", lambda e: self.configure(bg=PRIMARY_HOVER))
        self.bind("<Leave>", lambda e: self.configure(bg=PRIMARY))


class SecondaryButton(tk.Button):
    """Subtle secondary button with outlined border."""

    def __init__(self, parent, text, command=None, **kwargs):
        super().__init__(
            parent,
            text=text,
            command=command,
            bg=SURFACE_CARD,
            fg=TEXT_MAIN,
            activebackground=BORDER_COLOR,
            activeforeground=TEXT_MAIN,
            font=FONT_BODY,
            relief="solid",
            bd=1,
            highlightthickness=0,
            padx=14,
            pady=7,
            cursor="hand2",
            **kwargs,
        )
        self.bind("<Enter>", lambda e: self.configure(bg=BORDER_COLOR))
        self.bind("<Leave>", lambda e: self.configure(bg=SURFACE_CARD))


class LabeledEntry(tk.Frame):
    """Text entry field with a clean label and validation error message."""

    def __init__(
        self,
        parent,
        label_text,
        is_password=False,
        width=30,
        placeholder="",
        on_change=None,
        **kwargs,
    ):
        super().__init__(parent, bg=SURFACE_CARD, **kwargs)
        self._on_change = on_change

        self.label = tk.Label(
            self,
            text=label_text,
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=FONT_SMALL,
            anchor="w",
        )
        self.label.pack(fill="x", pady=(0, 4))

        self._var = tk.StringVar()
        if on_change:
            self._var.trace_add("write", lambda *args: on_change(self._var.get()))

        self.entry = tk.Entry(
            self,
            textvariable=self._var,
            show="*" if is_password else "",
            bg=SURFACE_INPUT,
            fg=TEXT_MAIN,
            insertbackground=TEXT_MAIN,
            font=FONT_BODY,
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=BORDER_COLOR,
            highlightcolor=BORDER_FOCUS,
            width=width,
        )
        self.entry.pack(fill="x", ipady=5)

        self.error_label = tk.Label(
            self,
            text="",
            bg=SURFACE_CARD,
            fg=ERROR_RED,
            font=FONT_SMALL,
            anchor="w",
        )
        self.error_label.pack(fill="x", pady=(2, 0))

    def get(self):
        return self._var.get()

    def set(self, text):
        self._var.set(text)

    def set_error(self, message):
        self.error_label.configure(text=message)
        if message:
            self.entry.configure(highlightbackground=ERROR_RED)
        else:
            self.entry.configure(highlightbackground=BORDER_COLOR)


class ScreenHeader(tk.Frame):
    """Header component displaying brand shield, screen title, subtitle, and step tracker."""

    def __init__(self, parent, title, subtitle="", step=None, total_steps=10, **kwargs):
        super().__init__(parent, bg=BG_DARK, **kwargs)

        # Top bar: Brand logo and step counter
        top_bar = tk.Frame(self, bg=BG_DARK)
        top_bar.pack(fill="x", pady=(0, 10))

        # Brand shield image
        self._shield_pil = draw_shield_image(32)
        self._shield_photo = ImageTk.PhotoImage(self._shield_pil)
        logo_lbl = tk.Label(top_bar, image=self._shield_photo, bg=BG_DARK)
        logo_lbl.image = self._shield_photo
        logo_lbl.pack(side="left", padx=(0, 8))

        brand_lbl = tk.Label(
            top_bar,
            text="GuardianX",
            bg=BG_DARK,
            fg=ACCENT,
            font=FONT_BODY_BOLD,
        )
        brand_lbl.pack(side="left")

        if step is not None:
            step_lbl = tk.Label(
                top_bar,
                text=f"Step {step} of {total_steps}",
                bg=SURFACE_CARD,
                fg=TEXT_MUTED,
                font=FONT_SMALL,
                padx=8,
                pady=2,
            )
            step_lbl.pack(side="right")

        # Screen title and subtitle
        title_lbl = tk.Label(
            self,
            text=title,
            bg=BG_DARK,
            fg=TEXT_MAIN,
            font=FONT_TITLE,
            anchor="w",
        )
        title_lbl.pack(fill="x")

        if subtitle:
            sub_lbl = tk.Label(
                self,
                text=subtitle,
                bg=BG_DARK,
                fg=TEXT_MUTED,
                font=FONT_SUBTITLE,
                anchor="w",
                wraplength=520,
                justify="left",
            )
            sub_lbl.pack(fill="x", pady=(4, 0))


class DevBuildBadge(tk.Frame):
    """Unmistakable development build banner required by Decision 1."""

    def __init__(self, parent, **kwargs):
        super().__init__(
            parent,
            bg=DEV_BADGE_BG,
            highlightbackground="#B45309",
            highlightthickness=1,
            padx=10,
            pady=5,
            **kwargs,
        )
        lbl = tk.Label(
            self,
            text="⚠️ Development build — not connected to the study server",
            bg=DEV_BADGE_BG,
            fg=DEV_BADGE_FG,
            font=FONT_BADGE,
        )
        lbl.pack()
