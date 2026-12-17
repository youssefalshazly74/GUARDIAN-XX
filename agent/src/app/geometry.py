"""DPI scale and window geometry (`.claude/phase3/UX_DESIGN_SYSTEM.md` §8, §9).

Every pixel quantity in the UI is written in logical px and converted once with this Scale:
S = dpi / 96 and px = round(logical x S), rounding halves UP. Python's round() rounds halves to
even, so round(2.5) == 2 would make a 2 px rule 2 px at 125 % and 3 px at 150 %; half-up keeps
sizes monotonic in the scale. Fonts are in points and are scaled by Tk itself.
"""

from dataclasses import dataclass
import math

DEFAULT_SIZE = (880, 620)
MINIMUM_SIZE = (640, 480)
WORK_AREA_MARGIN = 32


def _half_up(x):
    return int(math.floor(x + 0.5))


class Scale:
    def __init__(self, dpi):
        self.dpi = float(dpi)
        self.factor = self.dpi / 96.0

    @classmethod
    def from_root(cls, root):
        return cls(root.winfo_fpixels("1i"))

    # Converts a logical px quantity to physical px. Takes a number; returns an int.
    def px(self, logical):
        return _half_up(logical * self.factor)

    # Border width: 1 px at 100 % and 125 %, 2 px at 150 % (design system §9 rule 4).
    @property
    def border(self):
        return max(1, _half_up(self.factor))


@dataclass(frozen=True)
class WindowGeometry:
    width: int
    height: int
    x: int
    y: int
    min_width: int
    min_height: int

    def tk_geometry(self):
        return f"{self.width}x{self.height}+{self.x}+{self.y}"


# Chooses the window's opening size and position. Takes the Scale and the work area as
# (left, top, right, bottom) in physical px; returns a WindowGeometry. The default and the minimum
# are both clamped to the work area less the margin, so nothing is ever placed off-screen (§8).
def initial_geometry(scale, work_area):
    left, top, right, bottom = work_area
    avail_w = (right - left) - scale.px(WORK_AREA_MARGIN)
    avail_h = (bottom - top) - scale.px(WORK_AREA_MARGIN)
    width = min(scale.px(DEFAULT_SIZE[0]), avail_w)
    height = min(scale.px(DEFAULT_SIZE[1]), avail_h)
    min_width = min(scale.px(MINIMUM_SIZE[0]), avail_w)
    min_height = min(scale.px(MINIMUM_SIZE[1]), avail_h)
    x = left + ((right - left) - width) // 2
    y = top + ((bottom - top) - height) // 2
    return WindowGeometry(width, height, x, y, min_width, min_height)


# Reads the primary monitor's work area (the screen less the taskbar) in physical px.
# Takes nothing; returns (left, top, right, bottom), or None when it cannot be read.
def read_work_area():
    import sys

    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    rect = wintypes.RECT()
    spi_getworkarea = 0x0030
    if not ctypes.windll.user32.SystemParametersInfoW(spi_getworkarea, 0, ctypes.byref(rect), 0):
        return None
    return (rect.left, rect.top, rect.right, rect.bottom)
