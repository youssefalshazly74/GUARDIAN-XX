"""Shared content blocks for the information pages (OB-3 'What GuardianX measures' and About the study).

Post-Phase-8 redesign (2026-10-18, next candidate only). Presentation only: the twelve MEASURES strings and the four
NEVER_RECORDED strings are used word for word, exactly once each (they are quoted in the agreement text); only their
GROUPING on screen is new. The group labels are screen furniture, not agreement text, and make no promise (REQ-WD).
"""

import re
import tkinter as tk

from ..ui.design import tokens as T
from ..ui.design.widgets import Columns, text_label

# On-screen groups as indexes into setup_pages.MEASURES (index -> what the item is about); every index exactly once.
MEASURE_GROUPS = (
    ("Mouse", (0, 1, 8, 2, 7)),                         # clicks, double-clicks, where you click, scrolling, longest pause
    ("Keyboard", (3, 4, 6)),                            # typing speed, corrections, how long keys are held
    ("Activity and the app in front", (5, 9, 10, 11)),  # seconds active, kind of app, in use or idle, its memory
)


# A dimension such as "10 × 10 grid" must not break across lines ("10 × / 10 grid", "10 × 10 / grid"). The stored wording is
# unchanged; only the text DRAWN gets non-breaking spaces (RC3 review, 2026-10-19). Tests read it back through
# stage42_helpers.texts(), which treats a non-breaking space as the space it stands for.
_KEEP_TOGETHER = re.compile(r"\d+ × \d+ \w+")


def keep_together(text):
    return _KEEP_TOGETHER.sub(lambda m: m.group(0).replace(" ", "\u00a0"), text)


def check_groups(items):
    """True when MEASURE_GROUPS covers every item of `items` exactly once (a test and the builder both rely on it)."""
    used = sorted(i for _, idxs in MEASURE_GROUPS for i in idxs)
    return used == list(range(len(items)))


def bullet_row(parent, design, text, glyph, fg, style="reading", bg=T.BG_WINDOW):
    """One glyph + wrapped text row. The text sits in its OWN cell so text_label wraps to the width left of the
    glyph (the old rows wrapped to the whole row and could clip inside narrow columns)."""
    d = design
    row = tk.Frame(parent, bg=bg)
    row.pack(fill="x", pady=(0, d.px(6)))
    tk.Label(row, text=glyph, font=d.font("icon_small"), fg=fg, bg=bg).pack(side="left", anchor="n", pady=(d.px(5), 0))
    cell = tk.Frame(row, bg=bg)
    cell.pack(side="left", fill="x", expand=True, padx=(d.px(T.S), 0))
    text_label(cell, d, keep_together(text), style=style, fg=T.TEXT_PRIMARY, bg=bg).pack(fill="x")
    return row


MEASURES_LEAD = "Only timing and counts, summarised once a minute while a session is measuring."


def measure_columns(parent, design, items, two_up=True):
    """The twelve measured items in three labelled groups: 3 columns when wide, else 2 + a full-width third (two_up) or
    one column (two_up False: Home, where a 2 + 1 arrangement would look unfinished)."""
    assert check_groups(items), "MEASURE_GROUPS must cover MEASURES exactly once"
    d = design
    cols = Columns(parent, d, max_cols=3, two_at=None if two_up else (10 ** 6, 10 ** 6))
    for label, idxs in MEASURE_GROUPS:
        cell = cols.add()
        tk.Frame(cell, bg=T.BORDER, height=d.border).pack(fill="x")
        tk.Label(cell, text=label, font=d.font("reading_strong"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w").pack(fill="x", pady=(d.px(T.M), d.px(T.S)))
        for i in idxs:
            bullet_row(cell, d, items[i], T.G_CHECK, T.BRAND)
    return cols


def never_grid(parent, design, items):
    """The 'never recorded' items: one column, the same rhythm as the measured lists."""
    d = design
    box = tk.Frame(parent, bg=T.BG_WINDOW)
    for text in items:
        bullet_row(box, d, text, T.G_NEVER, T.TEXT_SECONDARY)
    return box


def section_heading(parent, design, text, first=False):
    """Section heading in the 13 pt section style: 32 px above (24 for the first), 12 px below (design system s4)."""
    d = design
    lab = tk.Label(parent, text=text, font=d.font("section"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW, anchor="w", justify="left")
    lab.pack(fill="x", pady=(d.px(T.XL if first else T.XXL), d.px(T.M)))
    return lab


def step_sequence(parent, design, steps, bg=T.SURFACE, spread=False):
    """A numbered sequence: a tinted numeral chip per step joined by a thin line, the step's title and its sentence beside
    it. The strings are the caller's, used word for word."""
    d = design
    box = tk.Frame(parent, bg=bg)
    box.grid_columnconfigure(1, weight=1)
    last = len(steps) - 1
    for i, (title, sub) in enumerate(steps):
        if spread:
            box.grid_rowconfigure(i, weight=1)      # the steps share the height they are given, the line joins them
        marker = tk.Frame(box, bg=bg)
        marker.grid(row=i, column=0, sticky="ns")
        chip = tk.Frame(marker, bg=T.BRAND_TINT, width=d.px(40), height=d.px(40))
        chip.pack()
        chip.pack_propagate(False)
        tk.Label(chip, text=str(i + 1), font=d.font("section"), fg=T.BRAND, bg=T.BRAND_TINT).pack(expand=True)
        if i < last:
            tk.Frame(marker, bg=T.BORDER, width=d.px(2)).pack(fill="y", expand=True, pady=d.px(T.S))
        text = tk.Frame(box, bg=bg)
        text.grid(row=i, column=1, sticky="new", padx=(d.px(T.L + T.XS), 0), pady=(d.px(T.S), 0 if i == last else d.px(T.XL)))
        text_label(text, d, title, style="section", fg=T.TEXT_PRIMARY, bg=bg, max_width=520).pack(fill="x")
        text_label(text, d, sub, style="reading", fg=T.TEXT_SECONDARY, bg=bg, max_width=520).pack(fill="x", pady=(d.px(T.XS), 0))
    return box
