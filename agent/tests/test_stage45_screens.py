"""Stage 4.5 (Phase 4): the confirmed artwork, tray copy, the responsive rule, the TS-4 wording sweep.

Every row here is tagged [4.5]. Expected values come from the records, never from the code:
- the UXD-2 artwork the user CONFIRMED on 2026-10-14 against exact files (`UX_DECISIONS_AND_GAPS.md` r6.8):
  `.claude/phase4/artifacts/4.5/artwork_candidates/v3/`, manifest SHA-256 568a8f58…, `guardianx.ico` e04a910c…;
  the source must reproduce those files pixel for pixel;
- gallery `app.html` TR-1/TR-2 (tray menu words), TR-3 (state by shape); design system §7, §9 rule 3 (images drawn
  at round(size × S));
- design system §8 / plan §7 dated note (F11): below 760 px the rail becomes a 48 px top bar, APP (icon + label
  tabs, the same three destinations and mnemonics — gallery layout.html L-1) and SETUP ("Step 5 of 10 · Your
  account" with a thin progress line); content keeps 24 px side padding;
- REQ-TS TS-4: participant-facing technical-help wording says "Tech Support Team"; consent, governance, data and
  withdrawal wording keeps "study team".
"""

import ast
import hashlib
from pathlib import Path

import pytest
from PIL import Image

from agent.src import consent_gate
from agent.src.app import facts as F
from agent.src.app.geometry import Scale
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui.design.widgets import NavItem
from agent.tests.stage42_helpers import FakeCollector, Harness, INSTALL, controller_tray_factory, texts, walk

REPO = Path(__file__).resolve().parents[2]
CONFIRMED = REPO / ".claude" / "phase4" / "artifacts" / "4.5" / "artwork_candidates" / "v3"
# The confirmed artwork is local project history (.claude/ is never in the handoff repository): where it is absent the
# tests pinned to it skip, with this reason, instead of failing.
NEEDS_ART = pytest.mark.skipif(not (CONFIRMED / "SHA256SUMS.txt").exists(), reason="the confirmed UXD-2 artwork folder is not on this machine")
MANIFEST_SHA = "568a8f58318662c5d751e601f3a982df1a6af142acd00511a6fe0577e187b9f1"
ICO_SHA = "e04a910c3a2fb98c54f9263cd4834ec748036c7858b0db0e004293b0e6365753"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
TRAY_SIZES = (16, 20, 24, 32)
STATES = ("measuring", "paused", "not_measuring")


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _pixels(img):
    return img.convert("RGBA").tobytes()


# ============================================================ [4.5] the confirmed artwork, reproduced exactly

@NEEDS_ART
def test_the_confirmed_set_is_the_one_the_user_confirmed():
    manifest = CONFIRMED / "SHA256SUMS.txt"
    assert _sha(manifest) == MANIFEST_SHA
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, name = line.split(" *")
        assert _sha(CONFIRMED / name) == digest, name


@NEEDS_ART
@pytest.mark.parametrize("size", ICO_SIZES)
def test_the_brand_mark_reproduces_the_confirmed_file(size):
    from agent.src.ui.design import brand

    img = brand.mark_image(size)
    assert img.size == (size, size)
    assert _pixels(img) == _pixels(Image.open(CONFIRMED / f"mark_{size}.png"))


@NEEDS_ART
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("size", TRAY_SIZES)
def test_the_tray_glyphs_reproduce_the_confirmed_files(size, state):
    from agent.src.ui.design import brand

    img = brand.tray_glyph(size, state)
    assert img.size == (size, size)
    assert _pixels(img) == _pixels(Image.open(CONFIRMED / f"tray_{state}_{size}.png"))


def test_the_installer_icon_is_the_confirmed_ico():
    assert _sha(REPO / "agent" / "installer" / "icon.ico") == ICO_SHA


@NEEDS_ART
def test_ensure_ico_file_writes_every_frame_as_confirmed(tmp_path):
    from agent.src.ui import icons

    path = icons.ensure_ico_file(tmp_path / "icon.ico")
    ico = Image.open(path)
    assert sorted(ico.info["sizes"]) == [(n, n) for n in ICO_SIZES]
    for n in ICO_SIZES:
        assert _pixels(ico.ico.getimage((n, n))) == _pixels(Image.open(CONFIRMED / f"mark_{n}.png")), n


@NEEDS_ART
@pytest.mark.parametrize("state, shape", [("running", "measuring"), (True, "measuring"), ("paused", "paused"),
                                          ("stopped", "not_measuring"), (False, "not_measuring")])
@pytest.mark.parametrize("size", TRAY_SIZES)
def test_the_tray_shows_state_by_shape_with_the_confirmed_glyph(state, shape, size):
    from agent.src.ui.tray import make_icon_image

    assert _pixels(make_icon_image(state, size)) == _pixels(Image.open(CONFIRMED / f"tray_{shape}_{size}.png"))


@pytest.fixture
def store(tmp_path):
    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()


def _home_ready(store, m3="off"):
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id=INSTALL)
    store.set_client_state(F.SETUP_FINISHED_KEY, "1")
    store.set_client_state(F.SIGNIN_CHOICE_KEY, m3)


@pytest.mark.parametrize("dpi, tray_px, window_px", [(96, 16, (32, 16)), (192, 32, (64, 32))])
def test_window_and_tray_images_are_drawn_at_the_scaled_size(store, tk_root, dpi, tray_px, window_px):
    """Design system §9 rule 3: images rendered at round(size × S), never a scaled bitmap."""
    _home_ready(store)
    h = Harness(tk_root, store, scale=Scale(dpi))
    try:
        assert h.tray.kwargs["icon_px"] == tray_px
        assert tuple(p.width() for p in h.shell._icons) == window_px
    finally:
        h.close()


def test_the_tray_icon_image_uses_its_icon_size(store):
    tray_cls = controller_tray_factory()
    tray = tray_cls(FakeCollector(), store=store, device_id="D", install_id=INSTALL, icon_px=24)
    assert tray._icon_image().size == (24, 24)


# ============================================================ [4.5] tray menu words (TR-1, TR-2)

def _visible_labels(tray):
    return [str(i) for i in tray.build_menu().items if i.visible and str(i) != "- - - -"]


def test_tr1_tr2_menu_words_are_the_mockups(store):
    _home_ready(store)
    tray_cls = controller_tray_factory()
    collector = FakeCollector()
    tray = tray_cls(collector, store=store, device_id="D", install_id=INSTALL,
                    on_open_window=lambda: None, on_open_settings=lambda: None)
    # 2026-10-21 (P15, owner decision O-5): "one-click pause and uninstall" -- Uninstall sits just above Quit.
    assert _visible_labels(tray) == ["GuardianX — Not measuring", "Open GuardianX", "Start session", "Settings",
                                     "Uninstall GuardianX…", "Quit GuardianX"]           # TR-2
    tray.controller.start()
    assert _visible_labels(tray) == ["GuardianX — Measuring", "Open GuardianX", "Pause", "End session", "Settings",
                                     "Uninstall GuardianX…", "Quit GuardianX"]           # TR-1


# ============================================================ [4.5] the responsive rule (F11)

class _Event:
    def __init__(self, widget, width):
        self.widget = widget
        self.width = width


def _resize(h, logical_width):
    h.shell._on_root_configure(_Event(h.shell.root, h.shell.design.px(logical_width)))


@pytest.mark.parametrize("dpi", [96, 192])
def test_below_760_the_app_rail_becomes_a_48_px_top_bar_with_the_three_destinations(store, tk_root, dpi):
    _home_ready(store)
    h = Harness(tk_root, store, scale=Scale(dpi))
    try:
        s = h.shell
        assert s.page == "home" and s.app_rail.winfo_manager() == "pack" and s.app_top.winfo_manager() == ""
        _resize(h, 760)                                       # not below 760: unchanged
        assert s.app_rail.winfo_manager() == "pack" and s.app_top.winfo_manager() == ""
        _resize(h, 759)
        assert s.app_rail.winfo_manager() == "" and s.app_top.winfo_manager() == "pack"
        assert int(s.app_top.cget("height")) == s.design.px(48)
        tabs = [w for w in walk(s.app_top) if isinstance(w, NavItem)]
        assert [t.text for t in tabs] == ["Home", "Settings", "About the study"]
        s.show_app_page("settings")
        assert s.app_top.items["settings"].selected and not s.app_top.items["home"].selected
        s.app_top.items["about"].command()
        assert s.page == "about" and s.app_rail.items["about"].selected
        s._alt_nav("home")                                    # the same mnemonics
        assert s.page == "home"
        assert s.app_pages["home"].content.pack_info()["padx"] == s.design.px(24)
        _resize(h, 900)
        assert s.app_rail.winfo_manager() == "pack" and s.app_top.winfo_manager() == ""
        assert s.app_pages["home"].content.pack_info()["padx"] == s.design.px(32)
    finally:
        h.close()


def test_below_760_the_setup_rail_becomes_a_step_bar_and_it_survives_page_changes(store, tk_root):
    autostart.set_registry_override({})
    h = Harness(tk_root, store)
    try:
        s = h.shell
        h.flow.go("OB-5")
        assert s.setup_rail.winfo_manager() == "pack"
        _resize(h, 700)
        assert s.setup_rail.winfo_manager() == "" and s.setup_top.winfo_manager() == "pack"
        assert int(s.setup_top.cget("height")) == s.design.px(48)
        assert "Step 5 of 10 · Your details" in texts(s.setup_top)
        assert s.setup_top.progress == pytest.approx(5 / 10)               # ten steps again (OB-6 restored 2026-10-23)
        h.flow.ctl.draft.agreed = True
        h.flow.go("OB-8")                                     # a new SETUP host keeps the compact layout
        assert s.setup_rail.winfo_manager() == "" and "Step 8 of 10 · Finish setup" in texts(s.setup_top)
        assert h.page.content.pack_info()["padx"] == s.design.px(24)
        _resize(h, 880)
        assert s.setup_rail.winfo_manager() == "pack" and s.setup_top.winfo_manager() == ""
    finally:
        h.close()


def test_the_compact_switch_changes_layout_only(store, tk_root, monkeypatch):
    _home_ready(store, m3="on")
    autostart.set_registry_override({autostart.APP_NAME: "cmd"})
    calls = []
    monkeypatch.setattr(autostart, "apply_autostart", lambda e: calls.append(e))
    h = Harness(tk_root, store)
    try:
        before = (h.shell.page, h.shell.app_host_builds, len(h.shell.app_pages))
        for w in (700, 900, 700, 650, 1200):
            _resize(h, w)
        assert (h.shell.page, h.shell.app_host_builds, len(h.shell.app_pages)) == before and calls == []
    finally:
        h.close()


# ============================================================ [4.5] TS-4: technical help says "Tech Support Team"

SRC = REPO / "agent" / "src"
# Every participant-facing string that may say "study team" (TS-4: consent, governance, data, withdrawal). Each entry
# is classified by its meaning, with the reason (R1-F4: a classification from the requirement, not counts from the
# code). The legacy Phase 2 wizard is unreachable (C30 static scan) and `collector.py` changes only under D10, so both
# are outside the sweep; `agreement_draft.py` is the agreement text (UXD-9).
GOVERNANCE = {
    "Questions about the study, your agreement or your data: contact the study team.": "data, agreement",
    "[ Study team contact details — not yet provided ]": "study-team governance contact (UXD-10)",
    # 2026-10-21 (N1, O-5): the old Taking-part sentence is gone (in-app withdrawal now exists); the team's copies
    # stay a governance placeholder (C14).
    "[ How to ask the study team about copies they hold — not yet provided ]": "team copies (C14)",
    "[ Study team contact route — not yet provided ]": "withdrawal contact (UXD-11(a))",
    "The study team must approve the final agreement": "agreement approval",
    "This development build doesn’t send anything to the study team.": "data destination",
}


def _strings(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            out.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            out.append("".join(v.value for v in node.values if isinstance(v, ast.Constant)))
    return out


def test_ts4_study_team_appears_only_in_governance_wording():
    found = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("ui/onboarding/") or rel in ("collector.py", "agreement_draft.py"):
            continue
        found += [s for s in _strings(path) if "study team" in s.casefold()]
    unclassified = [s for s in found if not any(g in s for g in GOVERNANCE)]
    assert unclassified == []
    for g in GOVERNANCE:                                   # every classified string still exists, once
        assert sum(g in s for s in found) == 1, g


# main.py functions that only the retired legacy wizard used: unreachable from main.run() (pinned by
# test_stage44_settings.py::test_c30_static_scan_… and ::test_r1_f6_…), like the wizard itself outside this sweep.
UNREACHABLE = {"run_onboarding_cli", "run_reconsent_cli"}


def _participant_messages(path, callers):
    """The strings a module hands to the participant: the named calls' message argument and keyword `title`; and
    every string of consent_gate.explain(). Functions in UNREACHABLE are skipped."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = set()
    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef) and fn.name in UNREACHABLE:
            skip.update(id(n) for n in ast.walk(fn))
    out = []

    # R1-F8: a message passed by name (e.g. GUARD_REFUSAL) is resolved through the module's string constants.
    named = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
             and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
             for t in n.targets if isinstance(t, ast.Name)}

    def text(a):
        if isinstance(a, ast.Constant) and isinstance(a.value, str):
            return a.value
        if isinstance(a, ast.JoinedStr):
            return "".join(v.value for v in a.values if isinstance(v, ast.Constant))
        if isinstance(a, ast.Name):
            return named.get(a.id)
        return None

    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if name in callers:
                i = callers[name]
                for a in node.args[i:i + 1] + [k.value for k in node.keywords if k.arg == "title"]:
                    t = text(a)
                    if t:
                        out.append(t)
        if isinstance(node, ast.FunctionDef) and node.name == "explain":
            out += [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    return out


INTERIM = ("Start Session", "End Session", "collecting", "collected", "Collection has", "report this",
           "setup window", "right-click", "No data was collected", "use Quit ", "use Quit.")


def test_r1_f4_participant_messages_use_the_tray_words_tech_support_and_no_jargon():
    """R1-F4 (plan §7 'remove interim copy'; TS-4; design system §11): the controller's messages (shown on Home or as
    boxes), main.py's start-up boxes and the agreement-state explanations (consent_gate.explain, D8)."""
    from agent.tests.test_stage46_verification import BANNED

    messages = (_participant_messages(SRC / "session_controller.py",
                                      {"_perform": 2, "_report_info": 0, "_report_error": 0})
                + _participant_messages(SRC / "main.py", {"show_error": 0, "show_info": 0})
                + _participant_messages(SRC / "consent_gate.py", {}))
    assert len(messages) >= 15
    from agent.src import session_controller as _sc                                 # R1-F8: resolved by name
    assert any(m == _sc.GUARD_REFUSAL for m in messages)
    for m in messages:
        for w in INTERIM:
            assert w not in m, (w, m)
        low = m.casefold()
        assert not [b for b in BANNED if b in low], m
        if "if this keeps happening" in low or "contact" in low:
            assert "Tech Support Team" in m or any(g in m for g in GOVERNANCE), m
    joined = " ".join(messages)
    assert "installer the study team gave you" not in joined                       # D8
    assert "Please install GuardianX again using the installer you were given. If this keeps happening, contact " \
           "the Tech Support Team." in joined


def test_ts4_start_up_and_session_failures_name_the_tech_support_team():
    main = " ".join(_strings(SRC / "main.py"))
    controller = " ".join(_strings(SRC / "session_controller.py"))
    assert "if this keeps happening, contact the Tech Support Team" in main.replace("\n", " ")
    assert "contact the Tech Support Team if this keeps happening" in controller


# ============================================================ [4.5] V3-3: the tray shows the confirmed pixels

def test_v3_3_pystray_is_the_pinned_version_whose_icon_loading_is_overridden():
    """The override replaces one private method of pystray 0.19.5 (requirements.txt pins it). A different version
    fails here, loudly, instead of silently showing a resampled glyph again."""
    import importlib.metadata
    import sys

    assert importlib.metadata.version("pystray") == "0.19.5"
    if sys.platform == "win32":
        import pystray._win32 as pw

        assert callable(getattr(pw.Icon, "_assert_icon_handle", None))


@NEEDS_ART
@pytest.mark.parametrize("shape, state", [("measuring", "running"), ("paused", "paused"),
                                          ("not_measuring", "stopped")])
def test_v3_3_the_tray_icon_handle_is_built_at_its_own_size_so_windows_draws_the_confirmed_glyph(shape, state):
    """V3-3: pystray loaded the icon at the LARGE size (LR_DEFAULTSIZE) and Windows resampled it twice
    (measured mean |diff| ~9-13, max ~105 of 255). Built at its own size it is drawn as confirmed (±1, alpha
    rounding)."""
    import ctypes
    import ctypes.wintypes as wt
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows only")
    from agent.src.ui import tray

    # 24 px (the 150 % glyph): never the large-icon size at any DPI (32/40/48/64), so pystray's own loading would
    # resample it in ANY test process. At 32 px a DPI-unaware test process could not tell (V2 re-run: mutant V3-3).
    size = 24
    cls = tray._icon_class()

    class Probe:
        _icon_handle = None
        icon = tray.make_icon_image(state, size)

    probe = Probe()
    cls._assert_icon_handle(probe)
    assert probe._icon_handle
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, size, size)
    gdi32.SelectObject(mdc, bmp)
    brush = gdi32.CreateSolidBrush(0x202020)
    user32.FillRect(mdc, ctypes.byref(wt.RECT(0, 0, size, size)), brush)
    user32.DrawIconEx(mdc, 0, 0, wt.HICON(probe._icon_handle), size, size, 0, None, 3)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]
    buf = ctypes.create_string_buffer(size * size * 4)
    gdi32.GetDIBits(mdc, bmp, 0, size, buf, ctypes.byref(BIH(ctypes.sizeof(BIH), size, -size, 1, 32, 0, 0, 0, 0,
                                                              0, 0)), 0)
    shown = Image.frombuffer("RGBA", (size, size), buf, "raw", "BGRA", 0, 1).convert("RGB")
    for h in (brush, bmp):
        gdi32.DeleteObject(h)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, hdc)
    user32.DestroyIcon(wt.HICON(probe._icon_handle))
    ref = Image.new("RGB", (size, size), (32, 32, 32))
    glyph = Image.open(CONFIRMED / f"tray_{shape}_{size}.png").convert("RGBA")
    ref.paste(glyph, (0, 0), glyph)
    worst = max(abs(a - b) for pa, pb in zip(shown.tobytes(), ref.tobytes()) for a, b in [(pa, pb)])
    assert worst <= 1


def test_v3_3_the_tray_uses_the_exact_size_icon_class(store, monkeypatch):
    from agent.src.ui import tray

    made = []

    class Recorder:
        def __init__(self, *a, **k):
            made.append(k)

    monkeypatch.setattr(tray, "_icon_class", lambda: Recorder)
    tray_cls = controller_tray_factory()
    t = tray_cls(FakeCollector(), store=store, device_id="D", install_id=INSTALL, icon_px=24)
    t._create_icon()
    assert made and made[0]["icon"].size == (24, 24)
