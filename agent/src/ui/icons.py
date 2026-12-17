"""Brand icon assets for GuardianX (Build Spec §01 line 113, Decision 9) — the final UXD-2 artwork.

Since Phase 4 Stage 4.5 every image here is the mark the user confirmed on 2026-10-14
(`ui/design/brand.py`; `UX_DECISIONS_AND_GAPS.md` r6.8). The interim procedural shield with a state-coloured
core is retired. The names below are kept for their remaining callers (the legacy Phase 2 wizard, unreachable
since Stage 4.2, still imports them), so no caller can show interim artwork.
"""

from pathlib import Path

from .design import brand

DEFAULT_ICO_PATH = Path(__file__).resolve().parents[2] / "installer" / "icon.ico"


def draw_shield_image(size=256):
    """The brand mark at `size` px (RGBA PIL Image)."""
    return brand.mark_image(size)


def ensure_ico_file(target_path=DEFAULT_ICO_PATH):
    """Writes the multi-size .ico (16, 20, 24, 32, 40, 48, 64, 128, 256 px, each drawn at its own size).
    Returns the path. `agent/installer/icon.ico` is the confirmed file itself, copied byte for byte."""
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    return Path(brand.save_ico(str(target_path)))


def load_window_icon_photo(widget, size=64):
    """A Tk PhotoImage of the mark for a window's title bar. The caller must keep it alive: Tk holds no
    reference, and a garbage-collected PhotoImage silently reverts the window to Tk's default icon."""
    return brand.mark_photo(widget, size)
