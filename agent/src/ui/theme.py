"""UI theme constants and styling for GuardianX (Build Spec §01, Decision 9).

Brand colors:
  Primary Dark:  #1B5648 (Deep forest green)
  Accent Mint:   #57C2A6 (Mint green)
  Background:    #0F172A (Slate 900)
  Surface Card:  #1E293B (Slate 800)
  Border:        #334155 (Slate 700)
  Text Main:     #F8FAFC (Slate 50)
  Text Muted:    #94A3B8 (Slate 400)
  Text Dim:      #64748B (Slate 500)
  Error:         #EF4444 (Red 500)
  Warning:       #F59E0B (Amber 500)
  Success:       #10B981 (Emerald 500)
"""

import tkinter as tk
from tkinter import ttk

# Brand palette
PRIMARY = "#1B5648"
PRIMARY_HOVER = "#236B59"
PRIMARY_ACTIVE = "#154237"
ACCENT = "#57C2A6"
ACCENT_LIGHT = "#A7F3D0"

# Neutral slate palette
BG_DARK = "#0F172A"
SURFACE_CARD = "#1E293B"
SURFACE_CARD_HOVER = "#273549"
SURFACE_INPUT = "#0F172A"
BORDER_COLOR = "#334155"
BORDER_FOCUS = "#57C2A6"

# Typography palette
TEXT_MAIN = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
TEXT_DIM = "#64748B"

# Semantic colors
ERROR_RED = "#EF4444"
WARNING_AMBER = "#F59E0B"
SUCCESS_GREEN = "#10B981"

# Development build indicator (Decision 1)
DEV_BADGE_BG = "#78350F"
DEV_BADGE_FG = "#FDE68A"

# Fonts
FONT_FAMILY = "Segoe UI"
FONT_TITLE = (FONT_FAMILY, 16, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 11, "normal")
FONT_SECTION = (FONT_FAMILY, 12, "bold")
FONT_BODY = (FONT_FAMILY, 10, "normal")
FONT_BODY_BOLD = (FONT_FAMILY, 10, "bold")
FONT_SMALL = (FONT_FAMILY, 9, "normal")
FONT_BADGE = (FONT_FAMILY, 8, "bold")
FONT_MONO = ("Consolas", 9, "normal")


def apply_theme(root):
    """Applies ttk styling to the root window and ttk styles."""
    root.configure(bg=BG_DARK)

    style = ttk.Style(root)
    # Use 'clam' as base for customizable colors across platforms
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        "TFrame",
        background=BG_DARK,
    )
    style.configure(
        "Card.TFrame",
        background=SURFACE_CARD,
        relief="solid",
        borderwidth=1,
    )
    style.configure(
        "TLabel",
        background=BG_DARK,
        foreground=TEXT_MAIN,
        font=FONT_BODY,
    )
    style.configure(
        "Card.TLabel",
        background=SURFACE_CARD,
        foreground=TEXT_MAIN,
        font=FONT_BODY,
    )
    style.configure(
        "Muted.TLabel",
        background=BG_DARK,
        foreground=TEXT_MUTED,
        font=FONT_BODY,
    )
    style.configure(
        "CardMuted.TLabel",
        background=SURFACE_CARD,
        foreground=TEXT_MUTED,
        font=FONT_BODY,
    )
    style.configure(
        "Title.TLabel",
        background=BG_DARK,
        foreground=TEXT_MAIN,
        font=FONT_TITLE,
    )
    style.configure(
        "Subtitle.TLabel",
        background=BG_DARK,
        foreground=TEXT_MUTED,
        font=FONT_SUBTITLE,
    )

    # Primary Action Button
    style.configure(
        "Primary.TButton",
        background=PRIMARY,
        foreground=TEXT_MAIN,
        font=FONT_BODY_BOLD,
        borderwidth=0,
        focusthickness=0,
        padding=(16, 8),
    )
    style.map(
        "Primary.TButton",
        background=[("pressed", PRIMARY_ACTIVE), ("active", PRIMARY_HOVER), ("disabled", BORDER_COLOR)],
        foreground=[("disabled", TEXT_DIM)],
    )

    # Secondary Action Button
    style.configure(
        "Secondary.TButton",
        background=SURFACE_CARD,
        foreground=TEXT_MAIN,
        font=FONT_BODY,
        borderwidth=1,
        relief="solid",
        padding=(14, 7),
    )
    style.map(
        "Secondary.TButton",
        background=[("pressed", BG_DARK), ("active", SURFACE_CARD_HOVER), ("disabled", BG_DARK)],
        foreground=[("disabled", TEXT_DIM)],
    )

    # Checkbutton
    style.configure(
        "TCheckbutton",
        background=BG_DARK,
        foreground=TEXT_MAIN,
        font=FONT_BODY,
    )
    style.configure(
        "Card.TCheckbutton",
        background=SURFACE_CARD,
        foreground=TEXT_MAIN,
        font=FONT_BODY,
    )

    # Entry
    style.configure(
        "TEntry",
        fieldbackground=SURFACE_INPUT,
        foreground=TEXT_MAIN,
        insertcolor=TEXT_MAIN,
        borderwidth=1,
        relief="solid",
        padding=6,
    )
