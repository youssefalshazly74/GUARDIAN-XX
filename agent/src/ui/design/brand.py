"""The GuardianX brand mark and tray glyphs — the FINAL UXD-2 artwork (Phase 4 Stage 4.5).

The user confirmed these exact files on 2026-10-14 (`UX_DECISIONS_AND_GAPS.md` r6.8):
`.claude/phase4/artifacts/4.5/artwork_candidates/v3/` (manifest SHA-256 568a8f58…). This module reproduces them
pixel for pixel (`test_stage45_screens.py`); the geometry is the generator's (`v3/render_uxd2_v3.py`), which
transcribes the approved r6.3 direction (`gallery/assets/mark.svg`, `tray-*.svg`):
- the mark: a forest shield with one mint "rhythm" line (timing, not content); a light outline at 16–48 px only,
  where it carries the mark on a dark taskbar; 64 / 128 / 256 px are the plain direction shield;
- the tray glyphs: the shield with a light outline and the state by SHAPE (design system §2, TR-3) — measuring =
  filled dot, paused = two bars, not measuring = ring.
Everything is drawn from vector geometry at 8x and downsampled at the size it is shown (design system §9 rule 3) —
never a bitmap scaled by Tk. Changing any number here changes confirmed artwork and needs the user's approval.
"""

from . import tokens

OUTLINE = "#E8F2EE"
WHITE = "#FFFFFF"
SS = 8                       # supersampling factor
OUTLINE_MAX_PX = 48          # the mark carries its outline at 16-48 px only
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
TRAY_STATES = ("measuring", "paused", "not_measuring")


def _cubic(p0, p1, p2, p3, n=24):
    return [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d
                  for a, b, c, d in zip(p0, p1, p2, p3)) for t in (i / n for i in range(1, n + 1))]


def _shield_path(top, tr, side_bottom_y, c1, c2, tip, unit):
    """The SVG path 'M top L tr L (tr.x, side) C c1 c2 tip C <mirror> L (left, side) L tl Z' in `unit` units."""
    cx = top[0]

    def m(p):
        return (2 * cx - p[0], p[1])

    pts = [top, tr, (tr[0], side_bottom_y)]
    pts += _cubic((tr[0], side_bottom_y), c1, c2, tip)
    pts += _cubic(tip, m(c2), m(c1), (m(tr)[0], side_bottom_y))
    pts += [m(tr)]
    return [(x / unit, y / unit) for x, y in pts]


# mark.svg: M32 4 L56 12 L56 30 C56 45 46 55 32 60 C18 55 8 45 8 30 L8 12 Z
MARK_SHIELD = _shield_path((32, 4), (56, 12), 30, (56, 45), (46, 55), (32, 60), 64)
MARK_RHYTHM = [(x / 64, y / 64) for x, y in ((15, 33), (25, 33), (29, 24), (35, 42), (39, 33), (49, 33))]
MARK_STROKE = 4.5 / 64
# tray-*.svg: M8 0.8 L14.4 3 L14.4 7.6 C14.4 11.4 11.8 13.9 8 15.2 C4.2 13.9 1.6 11.4 1.6 7.6 L1.6 3 Z
TRAY_SHIELD = _shield_path((8, 0.8), (14.4, 3), 7.6, (14.4, 11.4), (11.8, 13.9), (8, 15.2), 16)


def _round_polyline(draw, pts, width, fill):
    draw.line(pts, fill=fill, width=int(round(width)), joint="curve")
    r = width / 2
    for x, y in (pts[0], pts[-1]):  # round caps
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def _finish(img, size):
    from PIL import Image

    return img.resize((size, size), Image.LANCZOS)


# The brand mark at `size` physical px. Returns an RGBA PIL Image.
def mark_image(size):
    from PIL import Image, ImageDraw

    s = size * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(x * s, y * s) for x, y in MARK_SHIELD]
    d.polygon(pts, fill=tokens.BRAND)
    if size <= OUTLINE_MAX_PX:
        d.line(pts + [pts[0]], fill=OUTLINE, width=max(SS, int(round(0.9 / 16 * s))), joint="curve")
    _round_polyline(d, [(x * s, y * s) for x, y in MARK_RHYTHM], MARK_STROKE * s, tokens.MINT)
    return _finish(img, size)


# A tray glyph at `size` physical px for one of TRAY_STATES. Returns an RGBA PIL Image.
def tray_glyph(size, state):
    from PIL import Image, ImageDraw

    s = size * SS
    u = s / 16  # one SVG unit in supersampled px
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(x * s, y * s) for x, y in TRAY_SHIELD]
    d.polygon(pts, fill=tokens.BRAND)
    d.line(pts + [pts[0]], fill=OUTLINE, width=max(1, int(round(0.9 * u))), joint="curve")
    cx, cy = 8 * u, 7.6 * u
    if state == "measuring":
        r = 2.6 * u
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)
    elif state == "paused":
        for x0 in (5.6, 8.7):
            d.rectangle([x0 * u, 4.8 * u, (x0 + 1.7) * u, 10.4 * u], fill=WHITE)
    elif state == "not_measuring":
        r, w = 2.4 * u, 1.3 * u
        d.ellipse([cx - r - w / 2, cy - r - w / 2, cx + r + w / 2, cy + r + w / 2], outline=WHITE,
                  width=int(round(w)))
    else:
        raise ValueError(f"unknown tray state: {state!r}")
    return _finish(img, size)


# Writes the multi-size .ico, every frame drawn at its own size. Takes a path; returns it.
def save_ico(path):
    frames = [mark_image(n) for n in ICO_SIZES]
    frames[-1].save(path, format="ICO", sizes=[(n, n) for n in ICO_SIZES], append_images=frames[:-1])
    return path


# Returns a Tk PhotoImage of the mark; the caller keeps a reference (Tk does not).
def mark_photo(master, size):
    from PIL import ImageTk

    return ImageTk.PhotoImage(mark_image(size), master=master)
