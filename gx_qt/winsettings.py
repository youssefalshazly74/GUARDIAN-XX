"""Windows accessibility settings the new window honours (read-only; ctypes, no other dependency).

* High contrast (SPI_GETHIGHCONTRAST): the window then draws with the system's own colours (Theme.highContrast).
* "Animation effects" (SPI_GETCLIENTAREAANIMATION): off means nothing moves (Theme.reducedMotion), like the canvas's
  prefers-reduced-motion rule.
Any failure reads as "not high contrast" and "animations on" is NOT assumed: an unreadable animation setting means still.
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

SPI_GETHIGHCONTRAST = 0x0042
SPI_GETCLIENTAREAANIMATION = 0x1042
HCF_HIGHCONTRASTON = 0x1


class HIGHCONTRASTW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("lpszDefaultScheme", wintypes.LPWSTR)]


def high_contrast() -> bool:
    if sys.platform != "win32":
        return False
    try:
        hc = HIGHCONTRASTW(ctypes.sizeof(HIGHCONTRASTW), 0, None)
        if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ctypes.byref(hc), 0):
            return False
        return bool(hc.dwFlags & HCF_HIGHCONTRASTON)
    except Exception:  # noqa: BLE001
        return False


def animations_on() -> bool:
    if sys.platform != "win32":
        return False
    try:
        value = wintypes.BOOL(0)
        if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(value), 0):
            return False
        return bool(value.value)
    except Exception:  # noqa: BLE001
        return False


def read() -> dict:
    return {"highContrast": high_contrast(), "reducedMotion": not animations_on()}
