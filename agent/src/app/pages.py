"""The page base class shared by the SETUP and APP pages.

Pages follow one contract (`UX_INTERACTION_MODEL.md` §2.2): built by the host with injected
dependencies, `on_enter()` when shown, `on_leave()` when hidden. A page never constructs the next
page; the host navigates.

The setup screens are in `setup_pages.py` (4.2), Home in `home_page.py` (4.3), Settings in
`settings_page.py` and About in `about_page.py` (4.4). The staged placeholder page of 4.1–4.3 is
retired: every APP page is real.
"""

import tkinter as tk

from ..ui.design import tokens as T
from ..ui.design.widgets import ScrollArea

RECONSENT_STAGES = (("Study agreement", "Step 1"), ("Opening at sign-in", "Step 2"))


class Page(tk.Frame):
    """Base page: a scrollable body inside the content area (§8), with the page padding (§4)."""

    key = ""
    max_width = None        # logical px cap of the CONTENT width; None = fill the window (old behaviour)
    align = "left"          # "center" centres the capped column in a wider window
    top_extra = 0           # extra logical px above the content (centred pages sit lower, not flush with the top)
    vcenter = None          # None: centre vertically only for align "center" (the old behaviour); False: never
    fill = False            # True: the body is at least as tall as the window and the content frame expands into it
    pad_x = None            # None: the page padding; 0: the page draws its own full-width regions
    pad_top = None          # None: the page padding; 0: flush with the top
    pad_bottom = None       # None: the page padding; 0: flush with the bottom

    def __init__(self, parent, design, bg=T.BG_WINDOW):
        super().__init__(parent, bg=bg)
        self.design = design
        centre = self.align == "center" if self.vcenter is None else self.vcenter
        self.scroll = ScrollArea(self, design, bg=bg, max_width=self.max_width, align=self.align,
                                 vcenter=centre and not self.fill, fill=self.fill)
        self.scroll.pack(fill="both", expand=True)
        d = design
        self.content = tk.Frame(self.scroll.body, bg=bg)
        top = d.px(T.PAGE_PAD_TOP + self.top_extra) if self.pad_top is None else d.px(self.pad_top)
        bottom = d.px(T.XL if self.pad_bottom is None else self.pad_bottom)
        padx = d.px(T.PAGE_PAD_X if self.pad_x is None else self.pad_x)
        if self.fill:
            self.content.grid(row=0, column=0, sticky="nsew", padx=padx, pady=(top, bottom))   # the body's row is view-tall
        else:
            self.content.pack(fill="x", anchor="nw", padx=padx, pady=(top, bottom))

    def on_enter(self):
        pass

    def on_leave(self):
        pass

    def set_compact(self, compact):
        """Below 760 px the content keeps 24 px side padding (design system §8); otherwise the page padding."""
        if self.pad_x is None:
            padx = self.design.px(24 if compact else T.PAGE_PAD_X)
            if self.fill:
                self.content.grid_configure(padx=padx)
            else:
                self.content.pack_configure(padx=padx)

    def title(self, text):
        tk.Label(self.content, text=text, font=self.design.font("title"), fg=T.TEXT_PRIMARY,
                 bg=self.content["bg"], anchor="w", justify="left").pack(fill="x", pady=(0, self.design.px(T.S)))
