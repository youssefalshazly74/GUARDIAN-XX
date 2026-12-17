"""Tests for Windows DPI awareness (agent/src/platform/dpi.py).

This module exists because of a bug found during the Phase 0 review: on a
display at 200% scaling, GetSystemMetrics reported 1440x900 to a DPI-unaware
process while the mouse hook reported physical coordinates up to 2879x1799.
Every click past the halfway point saturated at column 9, collapsing most of
the screen into cell 99 with no error raised.

Because process DPI awareness is a one-way, process-wide setting, the
discriminating test has to run in a SUBPROCESS — once awareness is enabled in
this interpreter it cannot be turned off to test the other direction.
"""

import ctypes
import os
import subprocess
import sys
import textwrap
from ctypes import wintypes
from pathlib import Path

import pytest

from agent.src.platform import dpi

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows-only DPI behaviour")


# Runs a snippet in a fresh interpreter and returns its stripped stdout.
# Takes the snippet source; returns the output string.
# A subprocess is required because DPI awareness cannot be un-set once set.
def run_in_fresh_process(source):
    # agent/src/platform/dpi.py -> up four levels is the repository root.
    # Splitting the path on the literal "agent" would break the moment a
    # parent directory happened to contain that word.
    repo_root = str(Path(dpi.__file__).resolve().parents[3])
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(source)],
        capture_output=True,
        text=True,
        cwd=repo_root,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_device_caps_reports_a_positive_physical_width():
    assert dpi._physical_width_from_device_caps() > 0


# Reads the true display mode width, independently of DPI virtualisation.
# Takes nothing; returns an int width in pixels, or None if unavailable.
#
# This is the test suite's OWN reference, deliberately not reusing anything
# from dpi.py — a test that measures the code under test with the code under
# test proves only self-consistency.
#
# EnumDisplaySettingsW reports the actual display mode and is not virtualised:
# measured here, it returns 2880 from a DPI-unaware process where
# GetSystemMetrics returns 1440. Note that GetDpiForSystem() is NOT usable for
# this — it IS virtualised (96 in an unaware process, 192 in an aware one), so
# an earlier version of this test that relied on it silently compared two
# scaled values and failed.
def true_display_width():
    class DEVMODE(ctypes.Structure):
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
            ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
            ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
            ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
            ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
            ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
            ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD),
        ]

    devmode = DEVMODE()
    devmode.dmSize = ctypes.sizeof(DEVMODE)
    ENUM_CURRENT_SETTINGS = -1
    if not ctypes.windll.user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS,
                                                     ctypes.byref(devmode)):
        return None
    return int(devmode.dmPelsWidth)


def test_awareness_check_reports_false_before_it_is_enabled():
    # The original implementation compared SM_CXSCREEN against
    # SM_CXVIRTUALSCREEN — both scaled — so it returned True either way and
    # could never warn about anything. This asserts it genuinely discriminates,
    # against a reference from an entirely different Win32 subsystem.
    physical_w = true_display_width()
    if physical_w is None:
        pytest.skip("EnumDisplaySettings unavailable; no independent reference")

    logical_w = ctypes.windll.user32.GetSystemMetrics(0)
    display_is_scaled = logical_w != physical_w
    expected = "False" if display_is_scaled else "True"

    output = run_in_fresh_process(
        """
        import sys; sys.path.insert(0, '.')
        from agent.src.platform.dpi import dpi_awareness_looks_correct
        print(dpi_awareness_looks_correct())
        """
    )
    assert output == expected, (
        f"true display width {physical_w}, this process reports {logical_w} "
        f"(scaled={display_is_scaled}); unaware process should report {expected}"
    )


def test_physical_width_matches_the_true_display_mode():
    # dpi.py reads DESKTOPHORZRES; this compares it against EnumDisplaySettings,
    # a different subsystem. If they disagree, one of them is virtualised and
    # the whole DPI story is built on sand.
    physical_w = true_display_width()
    if physical_w is None:
        pytest.skip("EnumDisplaySettings unavailable")
    assert dpi._physical_width_from_device_caps() == physical_w


def test_enabling_awareness_makes_reported_size_match_physical():
    output = run_in_fresh_process(
        """
        import sys; sys.path.insert(0, '.')
        from agent.src.platform.dpi import (
            enable_dpi_awareness, get_physical_screen_size,
            dpi_awareness_looks_correct, _physical_width_from_device_caps,
        )
        enable_dpi_awareness()
        w, h = get_physical_screen_size()
        print(w == _physical_width_from_device_caps(), dpi_awareness_looks_correct())
        """
    )
    assert output == "True True"


def test_enable_returns_the_verified_state_not_the_api_status():
    # enable_dpi_awareness() must report what is actually true afterwards, not
    # whatever the Win32 call returned. It previously returned True
    # unconditionally, including on E_ACCESSDENIED, which made this assertion
    # vacuous. Pairing the return value with an independent size comparison in
    # the same subprocess is what gives it content.
    output = run_in_fresh_process(
        """
        import sys; sys.path.insert(0, '.')
        from agent.src.platform.dpi import (
            enable_dpi_awareness, get_physical_screen_size,
            _physical_width_from_device_caps,
        )
        returned = enable_dpi_awareness()
        actually_correct = get_physical_screen_size()[0] == _physical_width_from_device_caps()
        print(returned, actually_correct)
        """
    )
    returned, actually_correct = output.split()
    assert returned == actually_correct, "return value disagrees with reality"
    assert returned == "True"


def test_second_call_returns_true_on_access_denied():
    # Calling it twice in one process yields E_ACCESSDENIED (0x80070005), which
    # means "already set" — a success. Treating that HRESULT as a failure would
    # make the tool warn about a correctly-configured process.
    output = run_in_fresh_process(
        """
        import sys; sys.path.insert(0, '.')
        import ctypes
        from agent.src.platform.dpi import enable_dpi_awareness
        first = enable_dpi_awareness()
        raw_second = ctypes.windll.shcore.SetProcessDpiAwareness(2)
        second = enable_dpi_awareness()
        print(first, second, raw_second)
        """
    )
    first, second, raw_second = output.split()
    assert first == "True" and second == "True"
    assert raw_second == "-2147024891"  # E_ACCESSDENIED, as measured


def test_screen_size_is_two_positive_integers():
    width, height = dpi.get_physical_screen_size()
    assert isinstance(width, int) and isinstance(height, int)
    assert width > 0 and height > 0
