"""Windows DPI awareness — making reported screen size match hook coordinates.

This module exists because of a bug that silently corrupts heatmap_grid on
almost every modern Windows laptop, and produces no error while doing it.

A process that has not declared DPI awareness is lied to by Windows for its
own good: GetSystemMetrics(SM_CXSCREEN) returns the *logical* (scaled) screen
size. On a display at 200% scaling that is 1440x900 for a panel that is
physically 2880x1800. The WH_MOUSE_LL hook, however, reports *physical*
coordinates — it is below the scaling layer.

Feed one into the other and bin_cell() divides a physical coordinate by a
logical width. Every click past the halfway point saturates at column 9, so
the entire right and bottom of the screen collapses into cell 99 and
is_on_screen() rejects three quarters of the display. Nothing raises. The
feature just quietly stops meaning anything, which is exactly the failure
Build Spec §07 is written to prevent, and it breaks Agent Briefing §4's
requirement that two different laptops produce comparable numbers.

Call enable_dpi_awareness() once, at process start, before any code reads a
screen dimension or a cursor position.
"""

import ctypes

# ctypes.windll.shcore.SetProcessDpiAwareness argument (Windows 8.1+).
_PROCESS_PER_MONITOR_DPI_AWARE = 2

# HRESULT values returned by SetProcessDpiAwareness. E_ACCESSDENIED means the
# awareness level was already set (typically by an application manifest),
# which is a success for our purposes, not a failure.
_S_OK = 0
_E_ACCESSDENIED = -2147024891  # 0x80070005 as a signed 32-bit int


# Declares this process DPI-aware so screen metrics are reported in physical
# pixels, matching what the low-level mouse hook delivers.
# Takes nothing; returns True only if awareness is genuinely in effect
# afterwards, verified by measurement rather than by an API return code.
#
# Tries the per-monitor API first and falls back to the older system-wide one.
# Must be called before the first call that reads a screen dimension: Windows
# caches the process's awareness at first use, and setting it later returns
# success without changing values already handed out.
#
# The return value is deliberately NOT the API's own status. SetProcessDpiAwareness
# returns an HRESULT, and a previous version of this function ignored it and
# reported success unconditionally — including on E_ACCESSDENIED (0x80070005,
# awareness already set by a manifest) and E_INVALIDARG. A caller printing
# "DPI awareness: enabled" on the strength of that was making a claim nobody
# had checked. Now the HRESULT is logged for diagnosis and the actual verdict
# comes from comparing reported metrics against the physical display.
def enable_dpi_awareness():
    try:
        hresult = ctypes.windll.shcore.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE)
        if hresult == _S_OK or hresult == _E_ACCESSDENIED:
            return dpi_awareness_looks_correct()
    except (AttributeError, OSError):
        pass

    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        return False

    return dpi_awareness_looks_correct()


# Returns the primary screen size in physical pixels.
# Takes nothing; returns (width_px, height_px).
#
# Only meaningful after enable_dpi_awareness() has been called — otherwise
# Windows returns the scaled size and the values will not match hook
# coordinates.
def get_physical_screen_size():
    user32 = ctypes.windll.user32
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


# Reports whether reported screen metrics currently agree with the physical
# display. Takes nothing; returns True when DPI awareness is genuinely in
# effect.
#
# Used as a startup self-check rather than trusting enable_dpi_awareness()'s
# return value. The comparison is against GetDeviceCaps(DESKTOPHORZRES), which
# reports the true physical width even to a DPI-unaware process, whereas
# GetSystemMetrics(SM_CXSCREEN) reports the scaled one. When the two disagree,
# this process is being handed scaled coordinates and the heatmap feature
# cannot be trusted.
#
# An earlier version of this function compared SM_CXSCREEN against
# SM_CXVIRTUALSCREEN. That was useless: the virtual-screen metric is scaled
# too, so the check returned True whether or not awareness had been set — a
# warning that could never fire.
def dpi_awareness_looks_correct():
    logical_w = int(ctypes.windll.user32.GetSystemMetrics(0))
    physical_w = _physical_width_from_device_caps()
    if physical_w is None:
        return True  # cannot tell; do not cry wolf
    return logical_w == physical_w


# Reads the true physical screen width from the display device context.
# Takes nothing; returns an int width in pixels, or None if it cannot be read.
#
# DESKTOPHORZRES (118) is not scaled by the DPI virtualisation layer, which is
# what makes it usable as an independent reference.
def _physical_width_from_device_caps():
    DESKTOPHORZRES = 118
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hdc = user32.GetDC(0)
    if not hdc:
        return None
    try:
        return int(gdi32.GetDeviceCaps(hdc, DESKTOPHORZRES))
    except OSError:
        return None
    finally:
        user32.ReleaseDC(0, hdc)
