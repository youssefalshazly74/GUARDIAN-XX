"""Stage 4.6 (Phase 4): automated verification items. Every row here is tagged [4.6].

- Token contrast test: WCAG 2.x contrast computed here from the formula, independently of the code, for every
  pair the design system measured (`UX_DESIGN_SYSTEM.md` §2, "computed 2026-10-10"); each must reproduce the
  recorded figure and meet its requirement (text >= 4.5:1; control boundaries and focus >= 3:1).
- Jargon sweep (design system §11) over the APP surfaces: Home, Settings and About in every Windows state,
  the agreement viewer's own text, the Tech Support dialog, the tray's status and menu words, the hide
  notifications. (The setup pages are swept by `test_stage42_setup.py`.)
- Scale conversion at S = 1.0 / 1.25 / 1.5 for the layout tokens and the window geometry, incl. clamped
  small screens. **Partial evidence only (D4):** arithmetic of the scale rule, NOT real-DPI verification;
  host DPI 100/125/150 is NOT PERFORMED / NOT VERIFIED (plan §8 dated note, 2026-10-14).
- Test hygiene carried from the 4.2/4.3 review: rewrap bindings leave with their label; hook-failure
  shutdown threads are joined while the test's redirections are still in place.
"""

import threading
import time
import tkinter as tk

import pytest

from agent.src import consent_gate
from agent.src.app import facts as F
from agent.src.app import geometry
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui.design import tokens as T
from agent.src.ui.design.widgets import AgreementViewer, Design, Dialog, text_label
from agent.tests.conftest import join_hook_failure_threads
from agent.tests.stage42_helpers import Harness, INSTALL, walk


# ============================================================ [4.6] token contrast

def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _lum(hex_colour):
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# (foreground, background, recorded ratio from design system §2, minimum required or None if exempt/decorative)
WHITE = "#FFFFFF"
RECORDED = [
    ("white on brand", WHITE, T.BRAND, 8.50, 4.5),
    ("brand on surface", T.BRAND, T.SURFACE, 8.50, 4.5),
    ("white on brand/hover", WHITE, T.BRAND_HOVER, 10.07, 4.5),
    ("brand on brand/tint", T.BRAND, T.BRAND_TINT, 7.21, 4.5),
    ("mint on surface (decorative only)", T.MINT, T.SURFACE, 2.17, None),
    ("focus on surface", T.FOCUS, T.SURFACE, 6.67, 3.0),
    ("focus against brand (why the ring sits outside)", T.FOCUS, T.BRAND, 1.27, None),
    ("border on surface (decorative)", T.BORDER, T.SURFACE, 1.39, None),
    ("border/strong on surface", T.BORDER_STRONG, T.SURFACE, 3.02, 3.0),
    ("text/primary on surface", T.TEXT_PRIMARY, T.SURFACE, 16.77, 4.5),
    ("text/primary on window", T.TEXT_PRIMARY, T.BG_WINDOW, 15.45, 4.5),
    ("text/primary on rail", T.TEXT_PRIMARY, T.BG_RAIL, 14.52, 4.5),
    ("text/secondary on surface", T.TEXT_SECONDARY, T.SURFACE, 8.06, 4.5),
    ("text/secondary on window", T.TEXT_SECONDARY, T.BG_WINDOW, 7.43, 4.5),
    ("text/secondary on rail", T.TEXT_SECONDARY, T.BG_RAIL, 6.98, 4.5),
    ("text/tertiary on surface", T.TEXT_TERTIARY, T.SURFACE, 5.55, 4.5),
    ("text/tertiary on window", T.TEXT_TERTIARY, T.BG_WINDOW, 5.12, 4.5),
    ("text/disabled on surface (exempt)", T.TEXT_DISABLED, T.SURFACE, 3.13, None),
    ("measuring on its tint", T.MEASURING[0], T.MEASURING[1], 6.02, 4.5),
    ("paused on its tint", T.PAUSED[0], T.PAUSED[1], 6.11, 4.5),
    ("not measuring on its tint", T.NOT_MEASURING[0], T.NOT_MEASURING[1], 6.59, 4.5),
    ("error on its tint", T.ERROR[0], T.ERROR[1], 5.55, 4.5),
    ("error on surface", T.ERROR[0], T.SURFACE, 6.54, 4.5),
    ("information on its tint", T.INFO[0], T.INFO[1], 5.78, 4.5),
    ("success on its tint", T.SUCCESS[0], T.SUCCESS[1], 6.02, 4.5),
]


@pytest.mark.parametrize("name, fg, bg, recorded, minimum", RECORDED, ids=[r[0] for r in RECORDED])
def test_token_contrast_matches_the_design_system_and_meets_its_minimum(name, fg, bg, recorded, minimum):
    ratio = contrast(fg, bg)
    assert round(ratio, 2) == pytest.approx(recorded, abs=0.01), f"{name}: {ratio:.3f} vs recorded {recorded}"
    if minimum is not None:
        assert ratio >= minimum, f"{name}: {ratio:.2f} < {minimum}"


# Pairs the Phase 4 code uses that the design-system table does not list (text on a background).
USED = [
    ("draft version line: paused fg on window (setup agreement)", T.PAUSED[0], T.BG_WINDOW),
    ("draft version line: paused fg on surface (agreement viewer)", T.PAUSED[0], T.SURFACE),
    ("text/tertiary placeholder on surface (Settings, About, Welcome)", T.TEXT_TERTIARY, T.SURFACE),
    ("text/secondary on the info banner tint", T.TEXT_SECONDARY, T.INFO[1]),
    ("text/secondary on the warning banner tint", T.TEXT_SECONDARY, T.PAUSED[1]),
    ("text/secondary on the error banner tint", T.TEXT_SECONDARY, T.ERROR[1]),
    ("text/primary on the warning banner tint", T.TEXT_PRIMARY, T.PAUSED[1]),
    ("brand quiet button on the info tint", T.BRAND, T.INFO[1]),
    ("brand quiet button on the warning tint", T.BRAND, T.PAUSED[1]),
    ("brand quiet button on the error tint", T.BRAND, T.ERROR[1]),
]


@pytest.mark.parametrize("name, fg, bg", USED, ids=[u[0] for u in USED])
def test_text_pairs_used_by_phase4_pages_meet_4_5_to_1(name, fg, bg):
    assert contrast(fg, bg) >= 4.5, f"{name}: {contrast(fg, bg):.2f}"


def test_the_contrast_formula_reproduces_the_wcag_extremes():
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert contrast("#777777", "#777777") == pytest.approx(1.0)


# ============================================================ [4.6] jargon sweep (design system §11)

BANNED = ("epoch", "hook", "re-registration", "sqlite", "buffer", "mutex", "process", "thread", "python",
          "pyinstaller", "telemetry", "event stream", "scroll_px_s", "mouse_idle_s", "click_rate", "typing_wpm",
          "typing_error_rate", "active_time_s", "ram_pct", "app_category", "app_state", "keyboard_latency_ms",
          "heatmap_grid", "directive", "build spec", "§", "device hash", "dev-stub", "stage 1 client",
          "system hook error", "autostart", "registry", "run key", "enrollment", "consent record")

DISABLED_BYTES = bytes([0x03] + [0] * 11)


class Unreadable(dict):
    def __contains__(self, key):
        raise PermissionError("denied")


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


def _visible_words(widget, exclude=()):
    skip = set()
    for e in exclude:
        skip.update(walk(e))
    out = []
    for w in walk(widget):
        if w in skip:
            continue
        name = getattr(w, "accessible_name", None)
        if isinstance(name, str) and name:
            out.append(name)
        try:
            t = w.cget("text")
        except (tk.TclError, AttributeError):
            t = None
        if isinstance(t, str) and t:
            out.append(t)
    return out


def _assert_clean(where, words):
    for word in words:
        low = word.casefold()
        hits = [b for b in BANNED if b in low]
        assert not hits, (where, word, hits)


STATES = {
    "on": ("on", {autostart.APP_NAME: "cmd"}, None),
    "off": ("off", {}, None),
    "mismatch": ("on", {}, None),
    "off_in_windows": ("on", {autostart.APP_NAME: "cmd"}, {autostart.APP_NAME: DISABLED_BYTES}),
    "cant_tell": ("off", "unreadable", None),
    "no_decision_on": (None, {autostart.APP_NAME: "cmd"}, None),
}


@pytest.mark.parametrize("state", sorted(STATES))
def test_jargon_sweep_over_home_settings_about_and_their_dialogs(store, tk_root, state):
    m3, run, approved = STATES[state]
    autostart.set_registry_override(Unreadable() if run == "unreadable" else dict(run),
                                    startup_approved=approved)
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id=INSTALL)
    store.set_client_state(F.SETUP_FINISHED_KEY, "1")
    if m3 is not None:
        store.set_client_state(F.SIGNIN_CHOICE_KEY, m3)
    h = Harness(tk_root, store)
    try:
        if h.shell.page != "home":                       # the no-decision launch asks first (SI-F)
            h.page.close()
        for key in ("home", "settings", "about"):
            h.shell.show_app_page(key)
            # The log file's location is a path the participant may need to give support; its folder names
            # are the computer's, not GuardianX's wording.
            path_labels = [w for w in walk(h.shell.app_pages[key])
                           if isinstance(w, tk.Label) and str(w.cget("text")).endswith("agent.log")]
            _assert_clean(key, _visible_words(h.shell.app_pages[key], exclude=path_labels))
        h.shell.show_agreement()
        h.shell.show_tech_support()
        for dlg in [w for w in h.shell.root.winfo_children() if isinstance(w, Dialog)]:
            viewers = [w for w in walk(dlg) if isinstance(w, AgreementViewer)]   # UXD-9 text, not UI copy
            _assert_clean("dialog", _visible_words(dlg, exclude=viewers))
            dlg.finish("close")
    finally:
        h.close()


def test_jargon_sweep_over_the_tray_words_and_hide_notifications():
    from agent.src import session_controller as sc
    from agent.src.app.shell import HIDE_NOTICES
    from agent.src.ui import tray

    words = [w for pair in HIDE_NOTICES.values() for w in pair]
    words += ["Open GuardianX", "Start session", "Pause", "Resume", "End session", "Settings", "Quit GuardianX"]

    class C:
        def __init__(self, s):
            self.s = s

        def state(self):
            return self.s

    for s in (sc.ACTIVE_COLLECTING, sc.ACTIVE_PAUSED, sc.CONSENT_REQUIRED, sc.IDLE):
        t = tray.TrayApp.__new__(tray.TrayApp)
        t._controller = C(s)
        words.append(t._status_text())
    _assert_clean("tray", words)


# ============================================================ [4.6] scale conversion (partial evidence, D4)

# Typed by hand: px = floor(v * S + 0.5) for S = 1.0, 1.25, 1.5 (design system §9 rule 2, F8 note).
LAYOUT = {
    "RAIL_WIDTH_APP": (216, (216, 270, 324)),
    "RAIL_WIDTH_SETUP": (240, (240, 300, 360)),
    "NAV_ROW_HEIGHT": (40, (40, 50, 60)),
    "BUTTON_HEIGHT": (32, (32, 40, 48)),
    "FOOTER_HEIGHT": (64, (64, 80, 96)),
    "PAGE_PAD_X": (32, (32, 40, 48)),
    "READING_WIDTH": (560, (560, 700, 840)),
    "PAGE_MAX_WIDTH": (640, (640, 800, 960)),
    "FOCUS_RING": (2, (2, 3, 3)),
    "FOCUS_GAP": (2, (2, 3, 3)),
    "XS": (4, (4, 5, 6)),
    "S": (8, (8, 10, 12)),
    "M": (12, (12, 15, 18)),
    "L": (16, (16, 20, 24)),
    "XL": (24, (24, 30, 36)),
}
DPI = (96, 120, 144)


@pytest.mark.parametrize("token", sorted(LAYOUT))
def test_layout_tokens_convert_at_100_125_150_percent(token):
    logical, expected = LAYOUT[token]
    assert getattr(T, token) == logical
    assert tuple(geometry.Scale(dpi).px(logical) for dpi in DPI) == expected


@pytest.mark.parametrize("dpi, size, minimum", [
    (96, (880, 620), (640, 480)),
    (120, (1100, 775), (800, 600)),
    (144, (1320, 930), (960, 720)),
])
def test_window_default_and_minimum_on_a_1080p_work_area(dpi, size, minimum):
    g = geometry.initial_geometry(geometry.Scale(dpi), (0, 0, 1920, 1040))
    assert (g.width, g.height) == size and (g.min_width, g.min_height) == minimum
    assert g.x == (1920 - size[0]) // 2 and g.y == (1040 - size[1]) // 2


@pytest.mark.parametrize("dpi, size, minimum", [
    # 1366 x 728 work area (a 1366 x 768 laptop less a 40 px taskbar); margin 32 logical -> 32 / 40 / 48 px.
    (96, (880, 620), (640, 480)),                 # avail 1334 x 696: nothing clamps
    (120, (1100, 688), (800, 600)),               # avail 1326 x 688: the height clamps to 688
    (144, (1318, 680), (960, 680)),               # avail 1318 x 680: width, height and min height clamp
])
def test_a_small_laptop_work_area_clamps_the_window_and_its_minimum(dpi, size, minimum):
    g = geometry.initial_geometry(geometry.Scale(dpi), (0, 0, 1366, 728))
    assert (g.width, g.height) == size and (g.min_width, g.min_height) == minimum
    assert g.x >= 0 and g.y >= 0 and g.x + g.width <= 1366 and g.y + g.height <= 728


# ============================================================ [4.6] test hygiene (carried from the 4.2/4.3 review)

def test_text_label_rewrap_binding_leaves_with_its_label(tk_root):
    frame = tk.Frame(tk_root)
    design = Design(tk_root, geometry.Scale(96))

    def count():
        return len([line for line in frame.bind("<Configure>").split("\n") if line.strip()])

    keep = text_label(frame, design, "stays")
    base = count()
    for _ in range(10):                                  # ten re-renders of a view inside the same parent
        text_label(frame, design, "re-rendered").destroy()
    assert count() == base                               # nothing piled up
    keep.destroy()
    assert count() == 0
    frame.destroy()


def test_hook_failure_threads_are_joined_and_a_stuck_one_is_reported():
    done = []
    t = threading.Thread(target=lambda: (time.sleep(0.2), done.append(1)), name="hook-failure-shutdown",
                         daemon=True)
    t.start()
    assert join_hook_failure_threads() == [] and done == [1]
    release = threading.Event()
    stuck = threading.Thread(target=release.wait, name="hook-failure-shutdown", daemon=True)
    stuck.start()
    try:
        assert join_hook_failure_threads(timeout=0.1) == ["hook-failure-shutdown"]
    finally:
        release.set()
        stuck.join(5)
    assert join_hook_failure_threads() == []
