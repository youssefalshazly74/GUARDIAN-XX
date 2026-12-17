"""Reusable GuardianX components in Tk (`.claude/phase3/UX_DESIGN_SYSTEM.md` §5, §6, approved r6.3/r6.4).

Every component:
- takes its sizes from the Design's Scale (logical px -> physical px, §9) and its colours and fonts
  from tokens.py — no page picks its own;
- defines default · hover · pressed · focused · disabled and, where relevant, busy · selected · error;
- draws keyboard focus as a 2 px FOCUS ring OUTSIDE the control with a 2 px gap (§6), because the
  focus colour is only 1.27:1 against the brand fill;
- is operable from the keyboard (Space/Enter on the focused control).

Nothing here touches the session, the store or the network; pages wire behaviour in.
"""

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from . import tokens as T
from .brand import mark_photo
from ...app.geometry import Scale


class Design:
    """Per-root design context: the DPI scale, named fonts and helpers."""

    def __init__(self, root, scale=None):
        self.root = root
        self.scale = scale or Scale.from_root(root)
        self.display = True       # False in tests: nothing is mapped on the participant's screen
        # Focus rings appear once the keyboard is used (Windows convention; H-1 shows no ring at
        # open). Dialogs show their safe button's ring from the start (DL-1/DL-2 mockups).
        self.keyboard_used = False
        self._focusables = []
        self.fonts = {}
        self.spacious = False     # wide window: the hero fonts grow (set_window_width)
        for name, (family, size) in T.FONTS.items():
            self.fonts[name] = tkfont.Font(root=root, family=family, size=size)

    def register_focusable(self, widget, always=False):
        self._focusables.append(widget)
        widget.configure(highlightcolor=T.FOCUS if (always or self.keyboard_used) else widget.cget("bg"))

    def show_focus_rings(self, _event=None):
        if self.keyboard_used:
            return
        self.keyboard_used = True
        for w in self._focusables:
            try:
                if hasattr(w, "refresh_ring"):
                    w.refresh_ring()
                else:
                    w.configure(highlightcolor=T.FOCUS)
            except Exception:  # noqa: BLE001 - a destroyed widget simply drops out
                pass
        self._focusables = [w for w in self._focusables if _alive(w)]


    def set_window_width(self, logical):
        """Switches the hero fonts between their normal and wide-window sizes, with hysteresis. Only the named hero
        fonts change, so controls, rails and footers never move; Tk re-lays out the labels that use them."""
        want = logical >= (T.SPACIOUS_DOWN if self.spacious else T.SPACIOUS_UP)
        if want == self.spacious:
            return
        self.spacious = want
        for name, size in T.SPACIOUS_FONTS.items():
            self.fonts[name].configure(size=size if want else T.FONTS[name][1])

    def px(self, logical):
        return self.scale.px(logical)

    @property
    def border(self):
        return self.scale.border

    def font(self, name):
        return self.fonts[name]


def _alive(widget):
    try:
        return bool(widget.winfo_exists())
    except Exception:  # noqa: BLE001
        return False


def _bind_all(widgets, sequence, func):
    for w in widgets:
        w.bind(sequence, func, add="+")


# ===================================================================== focus ring
class _Focusable(tk.Frame):
    """An outer frame that owns keyboard focus and draws the ring around its child with a gap."""

    def __init__(self, parent, design, bg, takefocus=True, always_ring=False):
        d = design
        super().__init__(parent, bg=bg, highlightthickness=d.px(T.FOCUS_RING),
                         highlightcolor=T.FOCUS, highlightbackground=bg,
                         takefocus=1 if takefocus else 0, padx=d.px(T.FOCUS_GAP), pady=d.px(T.FOCUS_GAP))
        self.design = d
        if hasattr(d, "register_focusable"):
            d.register_focusable(self, always=always_ring)


# ===================================================================== Button
class Button(_Focusable):
    """Primary / secondary / quiet button (§5).

    `command` runs on click, Space or Enter while focused. `set_busy(text)` shows the operation's
    name and disables the button (§5 Busy indicator). A start-measuring action is never made the
    window's Enter default by this class — that is the page's decision (SI-13).
    """

    KINDS = ("primary", "secondary", "quiet")

    def __init__(self, parent, design, text, command=None, kind="secondary", glyph=None,
                 parent_bg=T.BG_WINDOW, takefocus=True, name_for_tests=None, always_ring=False, size="normal",
                 min_width=None):
        assert kind in self.KINDS
        assert size in ("normal", "large", "xl")
        self._large = size in ("large", "xl")   # Home's session actions: 40 px tall, 11 pt (redesign 2026-10-18)
        self._xl = size == "xl"                 # Home's one main action: 48 px tall, 12 pt (redesign 2026-10-19)
        self._min_width = min_width             # logical px: equal-width action buttons
        super().__init__(parent, design, parent_bg, takefocus, always_ring=always_ring)
        self.kind = kind
        self.command = command
        self._text = text
        self._glyph = glyph
        self._enabled = True
        self._busy_text = None
        self._hover = self._pressed = False
        self.accessible_name = name_for_tests or text
        d = design
        self._face = tk.Frame(self, bd=0, highlightthickness=0)
        self._face.pack()
        self._icon_font = d.font("icon_small" if kind == "quiet" else "icon")
        strong = kind in ("primary", "quiet")
        self._text_font = d.font("section" if self._xl else ("reading_strong" if strong else "reading") if self._large
                                 else ("body_strong" if strong else "body"))
        self._icon = tk.Label(self._face, font=self._icon_font, bd=0)
        self._label = tk.Label(self._face, bd=0, font=self._text_font)
        self._layout()
        parts = (self, self._face, self._icon, self._label)
        _bind_all(parts, "<Enter>", lambda e: self._set_hover(True))
        _bind_all(parts, "<Leave>", lambda e: self._set_hover(False))
        _bind_all(parts, "<ButtonPress-1>", lambda e: self._set_pressed(True))
        _bind_all(parts, "<ButtonRelease-1>", self._on_release)
        self.bind("<KeyPress-space>", lambda e: self.invoke())
        self.bind("<KeyPress-Return>", lambda e: self.invoke())
        self._paint()

    def _layout(self):
        d = self.design
        height = d.px(24 if self.kind == "quiet" else 48 if self._xl else 40 if self._large else T.BUTTON_HEIGHT)
        pad = d.px(4 if self.kind == "quiet" else 28 if self._xl else 20 if self._large else T.L)
        text = self._busy_text or self._text
        self._label.configure(text=text)
        width = self._text_font.measure(text) if text else 0
        gap = 0
        if self._glyph and not self._busy_text:
            self._icon.configure(text=self._glyph)
            icon_w = self._icon_font.measure(self._glyph)
            if not text:
                gap = 0
                width = icon_w
                self._icon.place(x=pad, rely=0.5, anchor="w")
                self._label.place_forget()
                self._face.configure(width=width + 2 * pad, height=height)
                self._face.pack_propagate(False)
                return
            gap = d.px(T.S)
            width += icon_w + gap
            off = pad + self._extra(width, pad)
            self._icon.place(x=off, rely=0.5, anchor="w")
            self._label.place(x=off + icon_w + gap, rely=0.5, anchor="w")
        else:
            self._icon.place_forget()
            self._label.place(x=pad + self._extra(width, pad), rely=0.5, anchor="w")
        self._face.configure(width=max(width + 2 * pad, d.px(self._min_width or 0)), height=height)
        self._face.pack_propagate(False)

    def _extra(self, content_width, pad):
        """Half the room a minimum width leaves around the content, so a wider button centres its label."""
        minimum = self.design.px(self._min_width or 0)
        return max(0, (minimum - content_width - 2 * pad) // 2)

    def _colours(self):
        if self.kind == "primary":
            if not self._enabled:
                return T.DISABLED_FILL, T.TEXT_TERTIARY, T.DISABLED_FILL
            bg = T.BRAND_PRESSED if self._pressed else T.BRAND_HOVER if self._hover else T.BRAND
            return bg, "#FFFFFF", bg
        if self.kind == "secondary":
            if not self._enabled:
                return T.BG_WINDOW, T.TEXT_DISABLED, T.DISABLED_FILL
            bg = T.PRESSED_NEUTRAL if self._pressed else T.BG_WINDOW if self._hover else T.SURFACE
            return bg, T.TEXT_PRIMARY, T.BORDER_STRONG
        # quiet: text only
        bg = self.cget("bg")
        if self._hover and self._enabled:
            bg = T.BG_WINDOW if bg == T.SURFACE else T.NAV_HOVER
        return bg, (T.BRAND if self._enabled else T.TEXT_DISABLED), bg

    def _paint(self):
        bg, fg, edge = self._colours()
        b = self.design.border if self.kind == "secondary" else 0
        self._face.configure(bg=bg, highlightthickness=b, highlightbackground=edge, highlightcolor=edge)
        for w in (self._icon, self._label):
            w.configure(bg=bg, fg=fg)
        self.configure(cursor="hand2" if self._enabled else "arrow")

    def _set_hover(self, on):
        self._hover = on
        if not on:
            self._pressed = False
        self._paint()

    def _set_pressed(self, on):
        if self._enabled:
            self._pressed = on
            self._paint()

    def _on_release(self, event):
        was = self._pressed
        self._pressed = False
        self._paint()
        if was and self._hover:
            self.invoke()

    def invoke(self):
        if self._enabled and self.command is not None:
            self.command()

    @property
    def enabled(self):
        return self._enabled

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.configure(takefocus=1 if self._enabled else 0)
        self._paint()

    def set_busy(self, text=None):
        """Busy: show the operation's own words and disable; None restores the button."""
        self._busy_text = text
        self.set_enabled(text is None)
        self._layout()
        self._paint()

    def set_text(self, text):
        self._text = text
        self.accessible_name = text
        self._layout()
        self._paint()


# ===================================================================== text
def text_label(parent, design, text, style="body", fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW, wrap=True,
               max_width=T.READING_WIDTH, **pack):
    """A text label whose wraplength follows its container (§3), capped at the reading width."""
    lab = tk.Label(parent, text=text, font=design.font(style), fg=fg, bg=bg, anchor="w", justify="left", bd=0)
    if wrap:
        cap = design.px(max_width)

        def rewrap(event):
            # A view swap destroys the label and keeps its parent, and this binding with it: a resize
            # after that must not reach the destroyed label (manual row incident, 2026-10-14).
            if not lab.winfo_exists():
                return
            lab.configure(wraplength=max(design.px(120), min(cap, event.width - design.px(4))))

        funcid = parent.bind("<Configure>", rewrap, add="+")
        lab.configure(wraplength=cap)

        def unbind_rewrap(_event):
            # Stage 4.6 hygiene: the binding leaves with its label, so views re-rendered inside a
            # long-lived parent no longer pile up inert bindings on it (4.2/4.3 review, carried).
            if parent.winfo_exists():
                _remove_binding(parent, "<Configure>", funcid)

        lab.bind("<Destroy>", unbind_rewrap, add="+")
    return lab


def _remove_binding(widget, sequence, funcid):
    """Removes ONE Python binding (by its funcid) from a widget's sequence, keeping the others, and frees
    its Tcl command. Done on the script itself so it does not depend on tkinter's unbind() semantics."""
    script = widget.bind(sequence)
    kept = "\n".join(line for line in script.split("\n") if funcid not in line)
    widget.bind(sequence, kept)
    widget.deletecommand(funcid)


# ===================================================================== status badge
class StatusBadge(tk.Frame):
    """Symbol + word + colour, never colour alone (§2, §5)."""

    STATES = {
        "measuring": (T.G_MEASURING, "Measuring", T.MEASURING),
        "paused": (T.G_PAUSE, "Paused", T.PAUSED),
        "not_measuring": (T.G_NOT_MEASURING, "Not measuring", T.NOT_MEASURING),
        "attention": (T.G_ERROR, "Agreement needed", T.ERROR),
    }

    def __init__(self, parent, design, state="not_measuring"):
        super().__init__(parent, bd=0)
        d = design
        self._icon = tk.Label(self, font=d.font("icon"), bd=0)
        self._word = tk.Label(self, font=d.font("body_strong"), bd=0)
        self._icon.pack(side="left", padx=(d.px(T.S), d.px(6)), pady=d.px(T.XS))
        self._word.pack(side="left", padx=(0, d.px(T.S)), pady=d.px(T.XS))
        self.set_state(state)

    def set_state(self, state):
        glyph, word, (fg, tint) = self.STATES[state]
        self.state = state
        for w in (self, self._icon, self._word):
            w.configure(bg=tint)
        self._icon.configure(text=glyph, fg=fg)
        self._word.configure(text=word, fg=fg)


# ===================================================================== banner
class Banner(tk.Frame):
    """4 px status strip, tint, icon, title, body, optional actions and dismiss (§5)."""

    KINDS = {"info": (T.G_ABOUT, T.INFO), "warning": (T.G_WARNING, T.PAUSED),
             "error": (T.G_ERROR, T.ERROR), "success": (T.G_SUCCESS, T.SUCCESS)}

    def __init__(self, parent, design, kind, title, body="", actions=(), dismissible=False, on_dismiss=None):
        glyph, (fg, tint) = self.KINDS[kind]
        self.on_dismiss = on_dismiss
        super().__init__(parent, bg=tint, bd=0)
        d = design
        tk.Frame(self, bg=fg, width=d.px(4)).pack(side="left", fill="y")
        tk.Label(self, text=glyph, font=d.font("icon"), fg=fg, bg=tint).pack(
            side="left", anchor="n", padx=(d.px(T.M), d.px(T.S)), pady=d.px(T.M))
        if dismissible:
            # Packed before the text column so a wide action row can never push it out of view.
            Button(self, d, "", self.dismiss, kind="quiet", glyph=T.G_CLOSE, parent_bg=tint,
                   name_for_tests="Dismiss").pack(side="right", anchor="n", padx=d.px(T.S), pady=d.px(T.S))
        col = tk.Frame(self, bg=tint)
        col.pack(side="left", fill="x", expand=True, pady=d.px(10), padx=(0, d.px(T.L)))
        self.title_label = tk.Label(col, text=title, font=d.font("body_strong"), fg=T.TEXT_PRIMARY,
                                    bg=tint, anchor="w", justify="left", wraplength=d.px(T.READING_WIDTH - 48))
        if title:
            self.title_label.pack(fill="x")
        self.body_label = None
        if body:
            self.body_label = text_label(col, d, body, fg=T.TEXT_SECONDARY, bg=tint)
            self.body_label.pack(fill="x")
        if actions:
            row = tk.Frame(col, bg=tint)
            row.pack(anchor="w", pady=(d.px(T.S), 0))
            # Long labels (e.g. N1's two sentences) are stacked rather than clipped at the reading width.
            stacked = sum(len(text) for text, _c, _k in actions) > 48
            for text, command, kind in actions:
                b = Button(row, d, text, command, kind=kind, parent_bg=tint)
                if stacked:
                    b.pack(side="top", anchor="w", pady=(0, d.px(T.XS)))
                else:
                    b.pack(side="left", padx=(0, d.px(T.S)))


    def dismiss(self):
        """The participant closed the banner (×): tell the owner, then remove it. Writes nothing."""
        if self.on_dismiss is not None:
            self.on_dismiss()
        self.destroy()


# ===================================================================== navigation item
class NavItem(_Focusable):
    """A 40 px rail row: icon + label (§5). Selected = brand tint + 3 px brand marker + strong text."""

    def __init__(self, parent, design, glyph, text, command, underline=None, bg=T.BG_RAIL):
        super().__init__(parent, design, bg)
        d = design
        self.text = text
        self.command = command
        self.selected = False
        self._hover = False
        self._rail_bg = bg
        self._row = tk.Frame(self, height=d.px(T.NAV_ROW_HEIGHT), bd=0)
        self._row.pack(fill="x")
        self._row.pack_propagate(False)
        self._marker = tk.Frame(self._row, width=d.px(3), bd=0)
        self._marker.pack(side="left", fill="y")
        self._icon = tk.Label(self._row, text=glyph, font=d.font("icon16"), bd=0)
        self._icon.pack(side="left", padx=(d.px(13), d.px(T.M)))
        self._label = tk.Label(self._row, text=text, font=d.font("body"), bd=0,
                               underline=-1 if underline is None else underline)
        self._label.pack(side="left")
        parts = (self, self._row, self._marker, self._icon, self._label)
        _bind_all(parts, "<Enter>", lambda e: self._set_hover(True))
        _bind_all(parts, "<Leave>", lambda e: self._set_hover(False))
        _bind_all(parts, "<Button-1>", lambda e: self.command())
        self.bind("<KeyPress-space>", lambda e: self.command())
        self.bind("<KeyPress-Return>", lambda e: self.command())
        self.configure(cursor="hand2")
        self._paint()

    def _set_hover(self, on):
        self._hover = on
        self._paint()

    def set_selected(self, selected):
        self.selected = bool(selected)
        self._paint()

    def _paint(self):
        d = self.design
        if self.selected:
            bg, marker, fg, font = T.BRAND_TINT, T.BRAND, T.TEXT_PRIMARY, d.font("body_strong")
            icon_fg = T.BRAND
        else:
            bg = T.NAV_HOVER if self._hover else self._rail_bg
            marker, fg, font, icon_fg = bg, T.TEXT_PRIMARY, d.font("body"), T.TEXT_SECONDARY
        self._row.configure(bg=bg)
        self._marker.configure(bg=marker)
        self._icon.configure(bg=bg, fg=icon_fg)
        self._label.configure(bg=bg, fg=fg, font=font)


# ===================================================================== brand block
class BrandBlock(tk.Frame):
    def __init__(self, parent, design, bg=T.BG_RAIL):
        super().__init__(parent, bg=bg)
        d = design
        self._photo = mark_photo(parent, d.px(24))
        tk.Label(self, image=self._photo, bg=bg, bd=0).pack(side="left")
        tk.Label(self, text="GuardianX", font=d.font("heading"), fg=T.TEXT_PRIMARY, bg=bg).pack(
            side="left", padx=(d.px(10), 0))


class DevMarker(tk.Frame):
    """Decision 1 / UXD-17: the development-build marker (rail and setup footers)."""

    def __init__(self, parent, design, bg=T.BG_RAIL, width=T.RAIL_WIDTH_APP - 2 * T.L):
        super().__init__(parent, bg=bg)
        d = design
        tk.Label(self, text=T.G_ABOUT, font=d.font("icon_small"), fg=T.INFO[0], bg=bg).pack(
            side="left", anchor="n", pady=(d.px(2), 0))
        tk.Label(self, text=T.DEV_MARKER, font=d.font("small"), fg=T.TEXT_SECONDARY, bg=bg,
                 justify="left", anchor="w", wraplength=d.px(width - 24)).pack(side="left", padx=(d.px(T.S), 0))


# ===================================================================== APP rail
class AppRail(tk.Frame):
    """216 px rail: brand, Home · Settings · About the study · Quit GuardianX, dev marker (§4, H-1)."""

    ITEMS = (("home", T.G_HOME, "Home", 0), ("settings", T.G_SETTINGS, "Settings", 0),
             ("about", T.G_ABOUT, "About the study", 0), ("quit", T.G_QUIT, "Quit GuardianX", 0))

    def __init__(self, parent, design, on_select):
        d = design
        super().__init__(parent, bg=T.BG_RAIL, width=d.px(T.RAIL_WIDTH_APP), bd=0)
        self.pack_propagate(False)
        BrandBlock(self, d).pack(fill="x", padx=d.px(T.L), pady=(d.px(20), d.px(T.L)))
        self.items = {}
        for key, glyph, text, underline in self.ITEMS:
            item = NavItem(self, d, glyph, text, lambda k=key: on_select(k), underline=underline)
            item.pack(fill="x")
            self.items[key] = item
        foot = tk.Frame(self, bg=T.BG_RAIL)
        foot.pack(side="bottom", fill="x")
        tk.Frame(foot, bg=T.BORDER, height=d.border).pack(fill="x")
        DevMarker(foot, d).pack(fill="x", padx=d.px(T.L), pady=d.px(T.M))
        tk.Frame(self, bg=T.BORDER, width=d.border).place(relx=1.0, rely=0, relheight=1.0, anchor="ne")

    def select(self, key):
        for k, item in self.items.items():
            item.set_selected(k == key)


def _as_tab(item, design):
    """Turns a rail NavItem into a top-bar tab: as tall as the bar, as wide as its icon and label."""
    d = design
    width = (d.px(3) + d.px(13) + item._icon.winfo_reqwidth() + d.px(T.M) + item._label.winfo_reqwidth()
             + d.px(T.L))
    item._row.configure(width=width, height=d.px(48))


# ===================================================================== compact bars (§8, F11)
class AppTopBar(tk.Frame):
    """Below 760 px the APP rail becomes this 48 px top bar (design system §8; plan §7 note, F11): the mark
    and icon + label tabs for the same three destinations, with the same mnemonics (gallery layout.html
    L-1). Quit stays in the tray menu."""

    def __init__(self, parent, design, on_select):
        d = design
        super().__init__(parent, bg=T.BG_RAIL, height=d.px(48), bd=0)
        self.pack_propagate(False)
        self._photo = mark_photo(self, d.px(24))
        tk.Label(self, image=self._photo, bg=T.BG_RAIL, bd=0).pack(side="left", padx=(d.px(T.L), d.px(T.S)))
        self.items = {}
        for key, glyph, text, underline in AppRail.ITEMS[:3]:
            item = NavItem(self, d, glyph, text, lambda k=key: on_select(k), underline=underline)
            _as_tab(item, d)
            item.pack(side="left", fill="y")
            self.items[key] = item
        tk.Frame(self, bg=T.BORDER, height=d.border).place(relx=0, rely=1.0, relwidth=1.0, anchor="sw")

    def select(self, key):
        for k, item in self.items.items():
            item.set_selected(k == key)


class SetupTopBar(tk.Frame):
    """Below 760 px the SETUP rail becomes this 48 px bar (design system §8): "Step 5 of 10 · Your account"
    with a thin progress line, and the Tech Support Team link (r6.4 REQ-TS: reachable throughout setup)."""

    def __init__(self, parent, design, meta, stage_title, on_tech_support):
        import re

        d = design
        super().__init__(parent, bg=T.BG_RAIL, height=d.px(48), bd=0)
        self.pack_propagate(False)
        found = re.match(r"Step (\d+) of (\d+)", meta or "")
        self.progress = int(found.group(1)) / int(found.group(2)) if found else 0.0
        self.tech_support_button = Button(self, d, T.TECH_SUPPORT, on_tech_support, kind="quiet",
                                          glyph=T.G_HELP, parent_bg=T.BG_RAIL)
        self.tech_support_button.pack(side="right", padx=d.px(T.S))
        tk.Label(self, text=f"{meta} · {stage_title}", font=d.font("body_strong"), fg=T.TEXT_PRIMARY,
                 bg=T.BG_RAIL, anchor="w").pack(side="left", padx=d.px(T.XL))
        track = tk.Frame(self, bg=T.BORDER, height=d.px(3))
        track.place(relx=0, rely=1.0, relwidth=1.0, anchor="sw")
        tk.Frame(track, bg=T.BRAND, height=d.px(3)).place(relx=0, rely=0, relwidth=self.progress, relheight=1.0)


class DevStrip(tk.Frame):
    """The development-build marker (Decision 1, UXD-17) for the compact layout, where the rail that
    normally carries it is hidden: one line along the bottom of the window."""

    def __init__(self, parent, design, width):
        d = design
        super().__init__(parent, bg=T.BG_RAIL, bd=0)
        tk.Frame(self, bg=T.BORDER, height=d.border).pack(fill="x")
        DevMarker(self, d, width=width).pack(fill="x", padx=d.px(T.L), pady=d.px(T.XS))


# ===================================================================== SETUP rail
class SetupRail(tk.Frame):
    """240 px progress rail: four stages, done / current / upcoming, plus the dev marker and the
    Tech Support Team link (r6.4 REQ-TS: About is not reachable during setup)."""

    STAGES = (("About the study", "Steps 1–3"), ("Study agreement", "Step 4"),
              ("Your details", "Steps 5–7"), ("Finish setup", "Steps 8–10"))

    def __init__(self, parent, design, on_tech_support, stage_titles=None, done_subs=None):
        d = design
        super().__init__(parent, bg=T.BG_RAIL, width=d.px(T.RAIL_WIDTH_SETUP), bd=0)
        self.design = d
        # Stage 4.2: what a done stage says once its fact is saved ("Agreed", "Done"; gallery OB-8 said "Created").
        self._done_subs = done_subs
        self.pack_propagate(False)
        BrandBlock(self, d).pack(fill="x", padx=d.px(T.L), pady=(d.px(20), d.px(T.L)))
        self._rows = []
        for title, sub in (stage_titles or self.STAGES):
            row = tk.Frame(self, bg=T.BG_RAIL)
            row.pack(fill="x")
            marker = tk.Frame(row, width=d.px(3), bg=T.BG_RAIL)
            marker.pack(side="left", fill="y")
            # One fixed 22 px square for done / current / upcoming, so titles always align (gallery
            # .gx-stage .n; visual check 2026-10-12 found the done marker narrower).
            box = tk.Frame(row, width=d.px(22), height=d.px(22), bd=0, highlightthickness=d.border)
            box.pack(side="left", anchor="n", padx=(d.px(13), d.px(T.M)), pady=d.px(9))
            box.pack_propagate(False)
            num = tk.Label(box, font=d.font("small"), bd=0)
            num.place(relx=0.5, rely=0.5, anchor="center")
            num.box = box
            col = tk.Frame(row, bg=T.BG_RAIL)
            col.pack(side="left", fill="x", pady=d.px(9))
            t = tk.Label(col, text=title, font=d.font("body"), bg=T.BG_RAIL, anchor="w")
            t.pack(fill="x")
            s = tk.Label(col, text=sub, font=d.font("small"), fg=T.TEXT_TERTIARY, bg=T.BG_RAIL, anchor="w")
            s.pack(fill="x")
            s.original = sub
            self._rows.append((row, marker, num, col, t, s))
        foot = tk.Frame(self, bg=T.BG_RAIL)
        foot.pack(side="bottom", fill="x")
        tk.Frame(foot, bg=T.BORDER, height=d.border).pack(fill="x")
        DevMarker(foot, d, width=T.RAIL_WIDTH_SETUP - 2 * T.L).pack(fill="x", padx=d.px(T.L), pady=(d.px(T.M), 0))
        self.tech_support_button = Button(foot, d, T.TECH_SUPPORT, on_tech_support, kind="quiet",
                                          glyph=T.G_HELP, parent_bg=T.BG_RAIL)
        self.tech_support_button.pack(anchor="w", padx=d.px(T.M), pady=(d.px(T.XS), d.px(T.M)))
        tk.Frame(self, bg=T.BORDER, width=d.border).place(relx=1.0, rely=0, relheight=1.0, anchor="ne")
        self.set_current(0)

    def set_current(self, index):
        self.current = index
        for i, (row, marker, num, col, t, s) in enumerate(self._rows):
            if i < index:      # done
                bg, mk = T.BG_RAIL, T.BG_RAIL
                num.configure(text=T.G_CHECK, font=self._icon_font(num), bg=T.BRAND, fg="#FFFFFF")
                num.box.configure(bg=T.BRAND, highlightbackground=T.BRAND, highlightcolor=T.BRAND)
                t.configure(fg=T.TEXT_SECONDARY, font=self._font(t, "body"))
            elif i == index:   # current
                bg, mk = T.BRAND_TINT, T.BRAND
                num.configure(text=str(i + 1), font=self._font(num, "small"), bg=T.SURFACE, fg=T.BRAND)
                num.box.configure(bg=T.SURFACE, highlightthickness=self.design.px(2),
                                  highlightbackground=T.BRAND, highlightcolor=T.BRAND)
                t.configure(fg=T.TEXT_PRIMARY, font=self._font(t, "body_strong"))
            else:              # upcoming
                bg, mk = T.BG_RAIL, T.BG_RAIL
                num.configure(text=str(i + 1), font=self._font(num, "small"), bg=T.SURFACE, fg=T.TEXT_TERTIARY)
                num.box.configure(bg=T.SURFACE, highlightthickness=self.design.border,
                                  highlightbackground=T.BORDER_STRONG, highlightcolor=T.BORDER_STRONG)
                t.configure(fg=T.TEXT_TERTIARY, font=self._font(t, "body"))
            for w in (row, col, t, s):
                w.configure(bg=bg)
            marker.configure(bg=mk)
            done_sub = self._done_subs[i] if (self._done_subs and i < len(self._done_subs) and i < index) else None
            s.configure(text=s.original if done_sub is None else done_sub)
            if done_sub == "":
                s.pack_forget()
            elif not s.winfo_ismapped():
                s.pack(fill="x")

    def _font(self, _widget, name):
        return self.design.font(name)

    def _icon_font(self, _widget):
        return self.design.font("icon_small")


# ===================================================================== SETUP footer
class SetupFooter(tk.Frame):
    """64 px pinned footer: [Back] … step meta … [buttons]. Packed BEFORE the page so it can never
    be pushed off-screen (§4, the H1 rule)."""

    def __init__(self, parent, design):
        d = design
        super().__init__(parent, bg=T.SURFACE, height=d.px(T.FOOTER_HEIGHT), bd=0)
        self.pack_propagate(False)
        tk.Frame(self, bg=T.BORDER, height=d.border).pack(side="top", fill="x")
        self.left = tk.Frame(self, bg=T.SURFACE)
        self.left.pack(side="left", padx=d.px(T.XXL))
        self.right = tk.Frame(self, bg=T.SURFACE)
        self.right.pack(side="right", padx=d.px(T.XXL))
        self.meta = tk.Label(self.right, font=d.font("small"), fg=T.TEXT_TERTIARY, bg=T.SURFACE)
        self.meta.pack(side="left", padx=(0, d.px(T.M)))


# ===================================================================== scroll area
class ScrollArea(tk.Frame):
    """A page body that scrolls only when its content is taller than the view (§8)."""

    def __init__(self, parent, design, bg=T.BG_WINDOW, max_width=None, align="left", vcenter=False, fill=False):
        super().__init__(parent, bg=bg)
        self._fill = fill                       # the body is at least as tall as the view (pages that use the height)
        self._recheck_pending = False
        self._h = None
        self._vcenter = vcenter                 # centred pages sit ~40 % of the spare height lower, not flush to the top
        self._x = 0
        self._y = 0
        # max_width (logical px of CONTENT, excluding the page padding) caps the body width; align "center"
        # centres the capped body in a wider window. None keeps the old behaviour (body = canvas width).
        self._cap = None if max_width is None else design.px(max_width + 2 * T.PAGE_PAD_X)
        self._align = align
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self._bar = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self.body = tk.Frame(self._canvas, bg=bg)
        self._win = self._canvas.create_window(0, 0, window=self.body, anchor="nw")
        if fill:
            self.body.grid_columnconfigure(0, weight=1)
            self.body.grid_rowconfigure(0, weight=1)
        self._canvas.configure(yscrollcommand=self._bar.set)
        self._canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", lambda e: self._update())
        self._canvas.bind("<Configure>", self._on_canvas)
        self._canvas.bind("<Enter>", lambda e: self._canvas.bind_all("<MouseWheel>", self._wheel))
        self._canvas.bind("<Leave>", lambda e: self._canvas.unbind_all("<MouseWheel>"))

    def _on_canvas(self, event):
        width = event.width if self._cap is None else min(event.width, self._cap)
        self._x = (event.width - width) // 2 if self._align == "center" else 0
        self._canvas.itemconfigure(self._win, width=width)
        self._fit(event.height)
        self._place(event.height)
        self._update()

    def _fit(self, view_height=None):
        """Fill mode: the body's one grid row is at least as tall as the view, so a page shorter than the window fills it
        and a taller one grows the body and scrolls. The body is never given an explicit height: content that grows after
        layout (re-wrapped text) is followed by Tk itself, and the minimum is only written when the view changes."""
        if not self._fill:
            return
        view = view_height or self._canvas.winfo_height()
        if view > 1 and view != self._h:
            self._h = view
            self.body.grid_rowconfigure(0, weight=1, minsize=view)

    def _place(self, view_height=None):
        view = view_height or self._canvas.winfo_height()
        self._y = max(0, int(0.4 * (view - self.body.winfo_reqheight()))) if self._vcenter else 0
        self._canvas.coords(self._win, self._x, self._y)

    def _update(self):
        self._fit()
        if self._vcenter:
            self._place()
        box = self._canvas.bbox("all")
        self._canvas.configure(scrollregion=(0, 0, box[2], box[3]) if box else None)
        self._apply_bar()
        if self._fill and not self._recheck_pending:
            # Fill mode: the body's requested height settles after the event that got us here, so the scrollbar is
            # decided once more at idle (a bar shown for a transient height must not outlive it).
            self._recheck_pending = True
            self.after_idle(self._recheck)

    def _recheck(self):
        self._recheck_pending = False
        if self.winfo_exists():
            self._apply_bar()

    def _apply_bar(self):
        need = self.body.winfo_reqheight() > self._canvas.winfo_height() > 1
        if need and not self._bar.winfo_ismapped():
            self._bar.pack(side="right", fill="y")
        elif not need and self._bar.winfo_ismapped():
            self._bar.pack_forget()
            self._canvas.yview_moveto(0)

    def _wheel(self, event):
        # The wheel is bound application-wide on <Enter>; a page swap under the pointer destroys this area with
        # no <Leave>, leaving the binding behind until the next page's <Enter> replaces it (review round 5, F10).
        if not self._bar.winfo_exists():
            return
        if self._bar.winfo_ismapped():
            self._canvas.yview_scroll(int(-event.delta / 120), "units")

    def see(self, widget):
        """Scrolls so `widget` (inside the body) is in view, e.g. the first field in error (OB-5b)."""
        self.update_idletasks()
        total = max(1, self.body.winfo_height())
        y = widget.winfo_rooty() - self.body.winfo_rooty()
        view = self._canvas.winfo_height()
        top, bottom = self._canvas.canvasy(0), self._canvas.canvasy(view)
        if y < top or y + widget.winfo_height() > bottom:
            self._canvas.yview_moveto(max(0.0, (y - view / 3) / total))


# ===================================================================== columns
class Columns(tk.Frame):
    """Equal-width columns for information blocks: 3 / 2 / 1 columns by the container's own width, with a gap of
    hysteresis so the scrollbar appearing or disappearing cannot make the layout flip back and forth. Children are
    created once (add() returns a cell frame) and only re-gridded, so the Tab order never changes."""

    # columns -> (switch UP at logical width >=, stay while logical width >=)
    THRESHOLDS = {3: (760, 720), 2: (540, 500)}

    def __init__(self, parent, design, max_cols=3, bg=T.BG_WINDOW, weights=None, two_at=None, sticky="new",
                 fill_height=False):
        super().__init__(parent, bg=bg)
        self.design = design
        self.fill_height = fill_height               # side by side, the cells take all the height the parent gives
        self.sticky = sticky                         # "nsew" lets cells share the row height (cards of equal height)
        self.max_cols = max_cols
        self.weights = weights                       # e.g. (3, 2): unequal columns when laid out in len(weights) columns
        self.on_change = None                        # optional callback(cols) after the column count changed
        self.thresholds = dict(self.THRESHOLDS)
        if two_at is not None:
            self.thresholds[2] = two_at              # (switch up at, stay while) in logical px
        self.cells = []
        self.cols = 1
        self._bg = bg
        self.bind("<Configure>", self._on_configure)

    def add(self):
        cell = tk.Frame(self, bg=self._bg)
        self.cells.append(cell)
        self._layout()
        return cell

    def set_two_at(self, up, stay):
        """Changes when two columns start and stop (e.g. a compact window keeps one column) and re-lays out now."""
        self.thresholds[2] = (up, stay)
        wanted = self._wanted(self.winfo_width() / max(0.01, self.design.scale.factor))
        if wanted != self.cols:
            self.cols = wanted
            self._layout()
            if self.on_change is not None:
                self.on_change(self.cols)

    def _wanted(self, logical_width):
        for cols in (3, 2):
            if cols > self.max_cols:
                continue
            up, stay = self.thresholds[cols]
            if logical_width >= (stay if self.cols == cols else up):
                return cols
        return 1

    def _on_configure(self, event):
        logical = event.width / max(0.01, self.design.scale.factor)
        wanted = self._wanted(logical)
        if wanted != self.cols:
            self.cols = wanted
            self._layout()
            if self.on_change is not None:
                self.on_change(self.cols)

    def _layout(self):
        d = self.design
        gap = d.px(T.COLUMN_GAP)
        unequal = bool(self.weights) and self.cols == len(self.weights)
        for i in range(max(self.max_cols, 3)):
            if i >= self.cols:
                self.grid_columnconfigure(i, weight=0, uniform="")
            elif unequal:
                self.grid_columnconfigure(i, weight=self.weights[i], uniform="cols")   # same group: sizes follow the weights
            else:
                self.grid_columnconfigure(i, weight=1, uniform="cols")
        for r in range(2):
            self.grid_rowconfigure(r, weight=1 if (self.fill_height and self.cols > 1 and r == 0) else 0)
        last = len(self.cells) - 1
        last_row = last // self.cols
        for i, cell in enumerate(self.cells):
            row, col = divmod(i, self.cols)
            cell.grid_forget()
            # A last cell left alone on its row spans the row, so an odd count never leaves a hole beside it.
            span = self.cols if (i == last and col == 0 and self.cols > 1 and last > 0) else 1
            cell.grid(row=row, column=col, columnspan=span, sticky=self.sticky,
                      padx=(0 if col == 0 else gap // 2, 0 if col + span == self.cols else gap // 2),
                      pady=(0, d.px(T.M) if row < last_row else 0))


# ===================================================================== centred column
class CenteredColumn(tk.Frame):
    """A column of at most `max_width` logical px, centred in a (possibly full-width) parent. `inner` is where children go.
    The inner frame is placed, so this frame's height follows it (one write per change)."""

    def __init__(self, parent, design, max_width, bg=T.BG_WINDOW):
        super().__init__(parent, bg=bg, height=1)
        self.design = design
        self._cap = design.px(max_width)
        self._pending = False
        self.inner = tk.Frame(self, bg=bg)
        self.inner.place(relx=0.5, y=0, anchor="n", width=self._cap)
        self.bind("<Configure>", self._on_outer)
        self.inner.bind("<Configure>", self._on_inner)

    def _on_outer(self, event):
        width = min(self._cap, max(self.design.px(120), event.width))
        self.inner.place_configure(width=width)
        self.sync()

    def _on_inner(self, _event):
        self.sync()

    def sync(self):
        """Follows the inner column's height once Tk has finished re-wrapping its text (at idle, never mid-event, or
        a wrapped label's new second line would be cut off); a further change simply runs this again."""
        if self._pending:
            return
        self._pending = True
        self.after_idle(self._sync_now)

    def _sync_now(self):
        self._pending = False
        if not self.winfo_exists():
            return
        self.inner.update_idletasks()          # label wrap -> geometry is settled before the height is read
        height = max(1, self.inner.winfo_reqheight())
        if int(self.cget("height")) != height:
            self.configure(height=height)


# ===================================================================== dialog
class Dialog(tk.Toplevel):
    """Modal dialog, 440 px wide: title, body, buttons right (§5).

    The SAFE choice is the default and has focus; Esc chooses it. In a confirmation the
    consequential button keeps the primary style so it is findable, while focus and Enter sit on the
    safe choice (the recorded exception, §5 Dialog). `on_result(value)` receives the chosen value.
    """

    def __init__(self, root, design, title, body, buttons, safe_value, on_result, width=440,
                 extra=None):
        super().__init__(root, bg=T.SURFACE)
        d = design
        self.design = d
        self.withdraw()
        self.title("GuardianX")
        self.transient(root)
        self.resizable(False, False)
        self._on_result = on_result
        self._safe = safe_value
        self.result = None
        bd = tk.Frame(self, bg=T.SURFACE)
        bd.pack(fill="both", expand=True, padx=d.px(T.XL), pady=(d.px(20), d.px(T.S)))
        tk.Label(bd, text=title, font=d.font("heading"), fg=T.TEXT_PRIMARY, bg=T.SURFACE,
                 anchor="w").pack(fill="x")
        if body:
            tk.Label(bd, text=body, font=d.font("body"), fg=T.TEXT_SECONDARY, bg=T.SURFACE, anchor="w",
                     justify="left", wraplength=d.px(width - 2 * T.XL)).pack(fill="x", pady=(d.px(T.S), 0))
        if extra is not None:
            extra(bd)
        ft = tk.Frame(self, bg=T.SURFACE)
        ft.pack(fill="x", padx=d.px(T.XL), pady=(d.px(T.L), d.px(20)))
        self.buttons = {}
        focus_target = None
        self.focus_target = None
        for text, value, kind in reversed(buttons):
            b = Button(ft, d, text, lambda v=value: self.finish(v), kind=kind, parent_bg=T.SURFACE,
                       always_ring=True)
            b.pack(side="right", padx=(d.px(T.S), 0))
            self.buttons[value] = b
            if value == safe_value:
                focus_target = b
                self.focus_target = b
        self.protocol("WM_DELETE_WINDOW", lambda: self.finish(safe_value))
        self.bind("<Escape>", lambda e: self.finish(safe_value))
        self.update_idletasks()
        w = max(d.px(width), self.winfo_reqwidth())
        h = self.winfo_reqheight()
        root.update_idletasks()
        x = root.winfo_rootx() + max(0, (root.winfo_width() - w) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - h) // 3)
        self.geometry(f"{w}x{h}+{x}+{y}")
        if getattr(d, "display", True):
            self.deiconify()
            self.grab_set()
        if focus_target is not None:
            focus_target.focus_set()

    def finish(self, value):
        self.result = value
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        if self._on_result is not None:
            self._on_result(value)


# ===================================================================== contact block (r6.4)
class ContactBlock(tk.Frame):
    """Tech Support Team contacts (REQ-TS): name, phone, email; selectable values; Copy; Email.

    Cards stack in one column at the default and minimum window sizes (render check 2026-10-12).
    `open_mail(address)` opens the system mailto: handler and returns True, or False when none is
    available, which is then said truthfully under that row.
    """

    def __init__(self, parent, design, contacts=T.TECH_SUPPORT_CONTACTS, open_mail=None,
                 bg=T.BG_WINDOW, clipboard=None):
        super().__init__(parent, bg=bg)
        d = design
        self.design = d
        self._open_mail = open_mail or default_open_mail
        self._clipboard = clipboard
        self.value_entries = []
        self.copy_buttons = {}
        self.email_buttons = {}
        self.placeholder_label = None
        if not contacts:
            # Security remediation 2026-10-21 (N3, Policy P14): no real person's details in the program; until
            # the study team supplies an approved role route, the block says so instead of inventing one.
            self.placeholder_label = tk.Label(self, text=T.TECH_SUPPORT_CONTACT_PLACEHOLDER, font=d.font("body"),
                                              fg=T.TEXT_SECONDARY, bg=bg, anchor="w", justify="left")
            self.placeholder_label.pack(fill="x")
            return
        cards = Columns(self, d, max_cols=2, bg=bg, two_at=(720, 680))     # two cards across when the page is wide
        cards.pack(fill="x")
        for name, phone, email in contacts:
            card = tk.Frame(cards.add(), bg=T.SURFACE, highlightthickness=d.border, highlightbackground=T.BORDER)
            card.pack(fill="x")
            inner = tk.Frame(card, bg=T.SURFACE)
            inner.pack(fill="x", padx=d.px(T.L), pady=d.px(14))
            tk.Label(inner, text=name, font=d.font("body_strong"), fg=T.TEXT_PRIMARY, bg=T.SURFACE,
                     anchor="w").pack(fill="x", pady=(0, d.px(6)))
            self._row(inner, T.G_PHONE, phone, email_action=False)
            self._row(inner, T.G_MAIL, email, email_action=True)

    def _row(self, parent, glyph, value, email_action):
        d = self.design
        row = tk.Frame(parent, bg=T.SURFACE)
        row.pack(fill="x")
        tk.Label(row, text=glyph, font=d.font("icon_small"), fg=T.TEXT_SECONDARY, bg=T.SURFACE,
                 width=2).pack(side="left")
        entry = tk.Entry(row, font=d.font("body"), fg=T.TEXT_PRIMARY, readonlybackground=T.SURFACE,
                         relief="flat", bd=0, highlightthickness=0, width=len(value) + 1)
        entry.insert(0, value)
        entry.configure(state="readonly")
        entry.pack(side="left", padx=(d.px(T.S), 0))
        self.value_entries.append(entry)
        status = tk.Frame(row, bg=T.SURFACE)
        status.icon = tk.Label(status, font=d.font("icon_small"), fg=T.SUCCESS[0], bg=T.SURFACE)
        status.word = tk.Label(status, font=d.font("small"), fg=T.SUCCESS[0], bg=T.SURFACE)
        status.icon.pack(side="left")
        status.word.pack(side="left", padx=(d.px(T.XS), 0))
        actions = tk.Frame(row, bg=T.SURFACE)
        actions.pack(side="right")
        if email_action:
            mail_btn = Button(actions, d, "Email", lambda v=value, r=parent: self._mail(v, r), kind="quiet",
                              glyph=T.G_MAIL, parent_bg=T.SURFACE)
            mail_btn.pack(side="right")
            self.email_buttons[value] = mail_btn
        copy_btn = Button(actions, d, "Copy", lambda v=value, s=status: self._copy(v, s), kind="quiet",
                          glyph=T.G_COPY, parent_bg=T.SURFACE, name_for_tests="Copy " + value)
        copy_btn.pack(side="right")
        self.copy_buttons[value] = copy_btn
        status.pack(side="right", padx=(0, d.px(T.XS)))

    def _copy(self, value, status):
        if self._clipboard is not None:
            self._clipboard(value)
        else:
            self.clipboard_clear()
            self.clipboard_append(value)
        status.icon.configure(text=T.G_CHECK)
        status.word.configure(text="Copied")
        self.last_copied = value

        def clear():
            if status.winfo_exists():
                status.icon.configure(text="")
                status.word.configure(text="")

        status.after(2000, clear)

    def _mail(self, address, parent):
        ok = self._open_mail(address)
        if not ok:
            d = self.design
            tk.Label(parent, text="No email app is set up on this computer. Copy the address instead.",
                     font=d.font("small"), fg=T.ERROR[0], bg=T.SURFACE, anchor="w").pack(fill="x")


def default_open_mail(address):
    """Opens the system mailto: handler. Returns False when Windows has none for mailto:."""
    import os
    import sys

    if sys.platform != "win32":
        return False
    try:
        os.startfile("mailto:" + address)  # noqa: S606 - a fixed scheme plus a fixed address
        return True
    except OSError:
        return False


# ===================================================================== Stage 4.2 components
def is_self_activating(widget):
    """True when the focused widget handles Enter itself (buttons, eye toggles, checkboxes, rail
    items), so the window must not also run the page's primary action."""
    return isinstance(widget, _Focusable)


class Tooltip:
    """A plain hover tooltip (REQ-PW PW-4). Nothing is shown when the design is not displayed."""

    def __init__(self, widget, design, text):
        self.widget = widget
        self.design = design
        self.text = text
        self._tip = None
        self._after = None
        for w in [widget] + list(widget.winfo_children()):
            w.bind("<Enter>", self._schedule, add="+")
            w.bind("<Leave>", self._hide, add="+")
            w.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        if getattr(self.design, "display", True) and self._after is None:
            self._after = self.widget.after(600, self._show)

    def _show(self):
        self._after = None
        if not _alive(self.widget) or self._tip is not None:
            return
        d = self.design
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tk.Label(tip, text=self.text, font=d.font("small"), fg=T.TEXT_PRIMARY, bg=T.SURFACE, bd=0,
                 highlightthickness=d.border, highlightbackground=T.BORDER_STRONG,
                 padx=d.px(T.S), pady=d.px(T.XS)).pack()
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + d.px(T.XS)
        tip.geometry(f"+{x}+{y}")
        self._tip = tip

    def _hide(self, _event=None):
        if self._after is not None:
            try:
                self.widget.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None

    def set_text(self, text):
        self.text = text
        self._hide()


class _FieldFrame(tk.Frame):
    """The outer focus-ring frame of a text field or select (§5, §6): a 2 px ring with a 2 px gap,
    drawn while the inner control has focus once the keyboard has been used."""

    def __init__(self, parent, design, bg):
        d = design
        super().__init__(parent, bg=bg, highlightthickness=d.px(T.FOCUS_RING), highlightbackground=bg,
                         highlightcolor=bg, padx=d.px(T.FOCUS_GAP), pady=d.px(T.FOCUS_GAP), takefocus=0)
        self.design = d
        self._bg = bg
        self._focused = False
        d.register_focusable(self)
        self.configure(highlightcolor=bg)

    def set_focused(self, focused):
        self._focused = focused
        self.refresh_ring()

    def refresh_ring(self):
        ring = T.FOCUS if (self._focused and self.design.keyboard_used) else self._bg
        self.configure(highlightbackground=ring, highlightcolor=ring)


class TextField(tk.Frame):
    """Label above, a 32 px Entry in a 1 px border/strong frame, helper below; error = 2 px error
    border + message with the ! glyph (§5 Text field). `show` masks the value (password fields)."""

    def __init__(self, parent, design, label, helper="", show="", bg=T.BG_WINDOW, width_chars=40):
        super().__init__(parent, bg=bg)
        d = design
        self.design = d
        self._bg = bg
        self.label = tk.Label(self, text=label, font=d.font("small"), fg=T.TEXT_SECONDARY, bg=bg, anchor="w")
        self.label.pack(fill="x", pady=(0, d.px(T.XS)))
        self.ring = _FieldFrame(self, d, bg)
        self.ring.pack(anchor="w", fill="x")
        self.box = tk.Frame(self.ring, bg=T.SURFACE, highlightthickness=d.border,
                            highlightbackground=T.BORDER_STRONG, highlightcolor=T.BORDER_STRONG)
        self.box.pack(fill="x")
        self.var = tk.StringVar(self)
        self.entry = tk.Entry(self.box, textvariable=self.var, font=d.font("body"), fg=T.TEXT_PRIMARY,
                              bg=T.SURFACE, relief="flat", bd=0, highlightthickness=0, show=show,
                              insertbackground=T.TEXT_PRIMARY, width=width_chars)
        self.entry.pack(side="left", fill="x", expand=True, padx=d.px(T.S), ipady=d.px(6))
        self.entry.bind("<FocusIn>", lambda e: self.ring.set_focused(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self.ring.set_focused(False), add="+")
        self.helper = None
        if helper:
            self.helper = tk.Label(self, text=helper, font=d.font("small"), fg=T.TEXT_TERTIARY, bg=bg,
                                   anchor="w", justify="left")
            self.helper.pack(fill="x", pady=(d.px(T.XS), 0))
        self.error_row = tk.Frame(self, bg=bg)
        self.error_icon = tk.Label(self.error_row, text="", font=d.font("icon_small"), fg=T.ERROR[0], bg=bg)
        self.error_icon.pack(side="left", anchor="n", pady=(d.px(2), 0))
        self.error_label = tk.Label(self.error_row, text="", font=d.font("small"), fg=T.ERROR[0], bg=bg,
                                    anchor="w", justify="left", wraplength=d.px(T.READING_WIDTH - 48))
        self.error_label.pack(side="left", padx=(d.px(T.XS), 0))
        self.error = ""

    def get(self):
        return self.var.get()

    def set(self, value):
        self.var.set(value)

    def focus(self):
        self.entry.focus_set()

    def set_error(self, message):
        d = self.design
        self.error = message or ""
        if self.error:
            self.box.configure(highlightthickness=d.px(2), highlightbackground=T.ERROR[0], highlightcolor=T.ERROR[0])
            self.error_icon.configure(text=T.G_ERROR)
            self.error_label.configure(text=self.error)
            self.error_row.pack(fill="x", pady=(d.px(T.XS), 0))
        else:
            self.box.configure(highlightthickness=d.border, highlightbackground=T.BORDER_STRONG,
                               highlightcolor=T.BORDER_STRONG)
            self.error_row.pack_forget()

    def set_enabled(self, enabled):
        self.entry.configure(state="normal" if enabled else "disabled", disabledbackground=T.BG_WINDOW)


class EyeButton(_Focusable):
    """The field-embedded eye toggle (r6.4 REQ-PW): MDL2 E890 Show while concealed, ED1A Hide while
    revealed; its own focus ring; Space or Enter toggles; never submits, saves, clears or validates."""

    def __init__(self, parent, design, field, names, bg=T.SURFACE):
        super().__init__(parent, design, bg)
        d = design
        self.field = field
        self.names = names            # (show name, hide name)
        self._enabled = True
        self._hover = self._pressed = False
        self._bg = bg
        self._face = tk.Label(self, font=d.font("icon16"), bd=0, width=2, fg=T.TEXT_SECONDARY, bg=bg)
        self._face.pack(ipadx=d.px(2), ipady=d.px(2))
        self.tooltip = Tooltip(self, d, names[0])
        for w in (self, self._face):
            w.bind("<Enter>", lambda e: self._set_hover(True), add="+")
            w.bind("<Leave>", lambda e: self._set_hover(False), add="+")
            w.bind("<ButtonPress-1>", lambda e: self._set_pressed(True), add="+")
            w.bind("<ButtonRelease-1>", self._release, add="+")
        self.bind("<KeyPress-space>", self._key_toggle)
        self.bind("<KeyPress-Return>", self._key_toggle)
        self.configure(cursor="hand2")
        self._paint()

    @property
    def revealed(self):
        return self.field.entry.cget("show") == ""

    @property
    def accessible_name(self):
        return self.names[1] if self.revealed else self.names[0]

    def _key_toggle(self, _event):
        self.toggle()
        return "break"

    def toggle(self):
        if not self._enabled:
            return
        self.field.entry.configure(show="•" if self.revealed else "")
        self.tooltip.set_text(self.accessible_name)
        self._paint()

    def conceal(self):
        self.field.entry.configure(show="•")
        self.tooltip.set_text(self.accessible_name)
        self._paint()

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.configure(takefocus=1 if self._enabled else 0)
        self._paint()

    def _set_hover(self, on):
        self._hover = on
        if not on:
            self._pressed = False
        self._paint()

    def _set_pressed(self, on):
        if self._enabled:
            self._pressed = on
            self._paint()

    def _release(self, _event):
        was = self._pressed
        self._pressed = False
        if was and self._hover:
            self.toggle()
        self._paint()

    def _paint(self):
        bg = T.NAV_HOVER if self._pressed else T.BG_WINDOW if (self._hover and self._enabled) else self._bg
        self._face.configure(text=T.G_HIDE if self.revealed else T.G_SHOW, bg=bg,
                             fg=T.TEXT_SECONDARY if self._enabled else T.TEXT_DISABLED)


class PasswordField(TextField):
    """A concealed field with its own eye toggle (REQ-PW PW-1…PW-5)."""

    def __init__(self, parent, design, label, names, helper="", bg=T.BG_WINDOW):
        super().__init__(parent, design, label, helper=helper, show="•", bg=bg)
        self.eye = EyeButton(self.box, design, self, names)
        self.eye.pack(side="right", padx=(0, design.px(T.XS)))

    def conceal(self):
        self.eye.conceal()

    def set_enabled(self, enabled):
        super().set_enabled(enabled)
        self.eye.set_enabled(enabled)


class Select(tk.Frame):
    """Read-only single choice (r6.4 REQ-WB): ttk.Combobox(state='readonly'); placeholder when
    nothing is chosen; the stored value is the option's identifier, the label is what is shown.
    Typing never inserts text; a letter jumps to the next option starting with it."""

    PLACEHOLDER = "Choose one…"

    def __init__(self, parent, design, label, options, bg=T.BG_WINDOW):
        super().__init__(parent, bg=bg)
        d = design
        self.design = d
        self.options = tuple(options)            # ((identifier, label), ...)
        self.label = tk.Label(self, text=label, font=d.font("small"), fg=T.TEXT_SECONDARY, bg=bg, anchor="w")
        self.label.pack(fill="x", pady=(0, d.px(T.XS)))
        self.ring = _FieldFrame(self, d, bg)
        self.ring.pack(anchor="w", fill="x")
        self.box = tk.Frame(self.ring, bg=T.SURFACE, highlightthickness=d.border,
                            highlightbackground=T.BORDER_STRONG, highlightcolor=T.BORDER_STRONG)
        self.box.pack(fill="x")
        style = ttk.Style(self)
        for name, fg in (("GX.TCombobox", T.TEXT_PRIMARY), ("GXPlaceholder.TCombobox", T.TEXT_TERTIARY)):
            style.configure(name, padding=d.px(6), foreground=fg, fieldbackground=T.SURFACE,
                            background=T.SURFACE, arrowsize=d.px(12))
            style.map(name, fieldbackground=[("readonly", T.SURFACE)], selectbackground=[("readonly", T.SURFACE)],
                      selectforeground=[("readonly", fg)], foreground=[("readonly", fg)])
        self.combo = ttk.Combobox(self.box, state="readonly", values=[lab for _id, lab in self.options],
                                  font=d.font("body"), height=10, style="GXPlaceholder.TCombobox")
        self.combo.pack(fill="x")
        self.combo.bind("<<ComboboxSelected>>", lambda e: self._chosen(), add="+")
        self.combo.bind("<FocusIn>", lambda e: self.ring.set_focused(True), add="+")
        self.combo.bind("<FocusOut>", lambda e: self.ring.set_focused(False), add="+")
        self.combo.bind("<KeyPress>", self._letter, add="+")
        self.combo.bind("<Alt-Down>", lambda e: self.combo.event_generate("<Down>"), add="+")
        self.combo.bind("<F4>", lambda e: self.combo.event_generate("<Down>"), add="+")
        self.error_row = tk.Frame(self, bg=bg)
        tk.Label(self.error_row, text=T.G_ERROR, font=d.font("icon_small"), fg=T.ERROR[0], bg=bg).pack(
            side="left", anchor="n", pady=(d.px(2), 0))
        self.error_label = tk.Label(self.error_row, text="", font=d.font("small"), fg=T.ERROR[0], bg=bg,
                                    anchor="w", justify="left")
        self.error_label.pack(side="left", padx=(d.px(T.XS), 0))
        self.error = ""
        self.set_value("")

    @property
    def labels(self):
        return [lab for _id, lab in self.options]

    @property
    def identifiers(self):
        return [i for i, _lab in self.options]

    def value(self):
        """The chosen option's identifier, or "" when nothing is chosen."""
        idx = self.combo.current()
        if idx < 0 or self.combo.get() != self.options[idx][1]:
            return ""
        return self.options[idx][0]

    def set_value(self, identifier):
        """Selects the option with this identifier; anything else shows nothing chosen (WB-6)."""
        ids = self.identifiers
        if identifier in ids:
            self.combo.current(ids.index(identifier))
            self.combo.configure(style="GX.TCombobox")
        else:
            self.combo.set(self.PLACEHOLDER)
            self.combo.configure(style="GXPlaceholder.TCombobox")

    def _chosen(self):
        self.combo.configure(style="GX.TCombobox")
        self.combo.selection_clear()
        if self.error:
            self.set_error("")

    def _letter(self, event):
        ch = (event.char or "").casefold()
        if not ch or not ch.isalpha():
            return None
        labels = self.labels
        start = self.combo.current()
        for step in range(1, len(labels) + 1):
            i = (start + step) % len(labels)
            if labels[i].casefold().startswith(ch):
                self.combo.current(i)
                self._chosen()
                break
        return "break"

    def focus(self):
        self.combo.focus_set()

    def set_error(self, message):
        d = self.design
        self.error = message or ""
        if self.error:
            self.box.configure(highlightthickness=d.px(2), highlightbackground=T.ERROR[0], highlightcolor=T.ERROR[0])
            self.error_label.configure(text=self.error)
            self.error_row.pack(fill="x", pady=(d.px(T.XS), 0))
        else:
            self.box.configure(highlightthickness=d.border, highlightbackground=T.BORDER_STRONG,
                               highlightcolor=T.BORDER_STRONG)
            self.error_row.pack_forget()


class Checkbox(_Focusable):
    """A 16 px box with its label to the right (§5); Space toggles; the ring wraps box + label (§6).
    There is no indeterminate state: an unknown value is never drawn as a checkbox (§10, SI-2)."""

    def __init__(self, parent, design, text, checked=False, on_change=None, bg=T.BG_WINDOW,
                 wrap=T.READING_WIDTH):
        super().__init__(parent, design, bg)
        d = design
        self.text = text
        self.on_change = on_change
        self._checked = bool(checked)
        self._enabled = True
        row = tk.Frame(self, bg=bg)
        row.pack(anchor="w")
        self._box = tk.Frame(row, width=d.px(16), height=d.px(16), bd=0, highlightthickness=d.border)
        self._box.pack(side="left", anchor="n", pady=(d.px(2), 0))
        self._box.pack_propagate(False)
        self._mark = tk.Label(self._box, font=d.font("icon_small"), bd=0, fg="#FFFFFF")
        self._mark.place(relx=0.5, rely=0.5, anchor="center")
        self._label = tk.Label(row, text=text, font=d.font("body"), fg=T.TEXT_PRIMARY, bg=bg, anchor="w",
                               justify="left", wraplength=d.px(wrap))
        self._label.pack(side="left", padx=(d.px(T.S), 0))
        for w in (self, row, self._box, self._mark, self._label):
            w.bind("<Button-1>", lambda e: self.toggle(), add="+")
        self.bind("<KeyPress-space>", self._key_toggle)
        self.configure(cursor="hand2")
        self._paint()

    def _key_toggle(self, _event):
        self.toggle()
        return "break"

    @property
    def checked(self):
        return self._checked

    def set_checked(self, checked):
        self._checked = bool(checked)
        self._paint()

    def toggle(self):
        if not self._enabled:
            return
        self._checked = not self._checked
        self._paint()
        if self.on_change is not None:
            self.on_change(self._checked)

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.configure(takefocus=1 if self._enabled else 0)
        self._label.configure(fg=T.TEXT_PRIMARY if self._enabled else T.TEXT_DISABLED)
        self._paint()

    def _paint(self):
        if self._checked:
            fill = T.BRAND if self._enabled else T.DISABLED_FILL
            self._box.configure(bg=fill, highlightbackground=fill, highlightcolor=fill)
            self._mark.configure(text=T.G_CHECK, bg=fill)
        else:
            edge = T.BORDER_STRONG if self._enabled else T.DISABLED_FILL
            self._box.configure(bg=T.SURFACE, highlightbackground=edge, highlightcolor=edge)
            self._mark.configure(text="", bg=T.SURFACE)


class AgreementViewer(tk.Frame):
    """Read-only agreement text (§5 Agreement viewer): body font, reading width, scrollbar; the
    numbered upper-case section lines and the title lines in the heading font."""

    def __init__(self, parent, design, text, height_lines=12, bg=T.SURFACE):
        super().__init__(parent, bg=bg, highlightthickness=design.border, highlightbackground=T.BORDER)
        import re

        d = design
        self.text_widget = tk.Text(self, wrap="word", font=d.font("body"), fg=T.TEXT_PRIMARY, bg=bg, bd=0,
                                   highlightthickness=0, padx=d.px(T.L), pady=d.px(T.M),
                                   height=height_lines, width=72, cursor="arrow", takefocus=1)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.text_widget.yview)
        self.text_widget.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.text_widget.pack(side="left", fill="both", expand=True)
        self.text_widget.tag_configure("heading", font=d.font("heading"), spacing1=d.px(T.S))
        heading = re.compile(r"^\d+\.\s+[A-Z][A-Z &()\-]+$")
        for line in text.strip().split("\n"):
            tag = ("heading",) if (heading.match(line) or (line.isupper() and len(line) > 3)) else ()
            self.text_widget.insert("end", line + "\n", tag)
        self.text_widget.configure(state="disabled")

    def get_text(self):
        return self.text_widget.get("1.0", "end").strip()
