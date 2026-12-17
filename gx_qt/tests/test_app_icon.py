"""The program's icon (owner request 2026-11-17: the new logo on the desktop shortcut). GuardianX.exe embeds
agent/installer/guardianx_app.ico, the installer uses it, and the shortcuts point at the exe; the Qt window uses the same frames
from gx_qt/qml/appicon. Every frame is the redesign's own render at that size (redesign/assets/app-icon-N.png)."""
import re
from pathlib import Path

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
ASSETS = REPO / "guardianx_redesign_for_claude_code" / "redesign" / "assets"
ICO = REPO / "agent" / "installer" / "guardianx_app.ico"
SIZES = (16, 20, 24, 32, 48, 64, 128, 256)


def _px(img):
    return img.convert("RGBA").tobytes()


@pytest.mark.parametrize("n", SIZES)
def test_every_icon_frame_is_the_redesigns_own_render(n):
    ico = Image.open(ICO)
    assert sorted(ico.info["sizes"]) == [(s, s) for s in SIZES]
    want = _px(Image.open(ASSETS / f"app-icon-{n}.png"))
    assert _px(ico.ico.getimage((n, n))) == want
    assert _px(Image.open(REPO / "gx_qt" / "qml" / "appicon" / f"app-icon-{n}.png")) == want


def test_the_exe_and_the_installer_use_the_new_icon():
    spec = (REPO / "agent" / "installer" / "guardianx.spec").read_text(encoding="utf-8")
    iss = (REPO / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8")
    assert re.search(r'^\s*icon=str\(SPEC_DIR / "guardianx_app\.ico"\)', spec, re.M)
    assert re.search(r"^SetupIconFile=guardianx_app\.ico\s*$", iss, re.M)
    # the shortcuts take the exe's own (embedded) icon
    assert re.search(r'^Name: "\{autodesktop\}.*IconFilename: "\{app\}\\\{#MyAppExeName\}"', iss, re.M)


def test_the_qt_window_icon_has_every_frame():
    from gx_qt import engine

    engine.create_application()
    icon = engine.app_icon()
    assert not icon.isNull()
    assert sorted(s.width() for s in icon.availableSizes()) == list(SIZES)
