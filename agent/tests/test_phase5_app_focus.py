"""Phase 5 (A5): `hooks/app_focus.py` and the canonical `app_category` / `app_state` features.

Expected values come from `shared/feature_spec.yaml` and build_spec.html §06/§07, never from running the
code and recording what it said:

- §06 app_category: enum browser/ide/office/comms/other, "foreground process name mapped via a static
  lookup table". The spec does NOT enumerate the table (app_focus.py says so itself): the entries below
  are the module's recorded judgment calls, pinned so a change is deliberate; the open decision is
  recorded in `.claude/phase5/QA_LOG.md` (gap G-3).
- §06 app_state: enum active/idle, "idle if no input for >5s while this app is foreground" — so exactly
  5 s since the last input is NOT idle and 5.001 s is.
- §07 point 4: sampled on a cadence and reduced across the epoch, never one read.
- Agent Briefing §4 / the module docstring: only a process NAME is read — never a window title, document
  name or URL — and a failed read never raises into the sampler thread.
"""

import types
from pathlib import Path

import psutil
import pytest
import yaml

from agent.src.features.epoch import build_epoch, determine_app_state, plurality_app_category
from agent.src.hooks import app_focus
from agent.src.hooks.event_queue import KIND_KEY, RawEvent

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "shared" / "feature_spec.yaml").read_text(encoding="utf-8"))
FEATURES = {f["name"]: f for f in SPEC["features"]}


# ------------------------------------------------------------------ the enums are the spec's
def test_p5_valid_categories_are_exactly_the_spec_values():
    assert list(app_focus.VALID_CATEGORIES) == FEATURES["app_category"]["values"]
    assert set(app_focus.VALID_CATEGORIES) == {"browser", "ide", "office", "comms", "other"}


def test_p5_every_lookup_entry_maps_to_a_spec_category_and_is_normalised():
    assert app_focus.APP_CATEGORY_LOOKUP
    for process, category in app_focus.APP_CATEGORY_LOOKUP.items():
        assert category in FEATURES["app_category"]["values"], process
        assert process == process.lower() and not process.endswith(".exe"), process


@pytest.mark.parametrize("process,category", [
    ("chrome", "browser"), ("msedge", "browser"), ("firefox", "browser"),
    ("code", "ide"), ("pycharm64", "ide"), ("devenv", "ide"),
    ("winword", "office"), ("excel", "office"), ("powerpnt", "office"),
    ("teams", "comms"), ("slack", "comms"), ("zoom", "comms"),
])
def test_p5_known_programs_map_to_their_category(process, category):
    assert app_focus.classify_app(process) == category


@pytest.mark.parametrize("process", [None, "", "somethingunknown", "explorer", "CHROME"])
def test_p5_an_unrecognised_or_missing_process_is_other_never_a_guess(process):
    """The table is keyed by the normalised name that get_process_name() produces; classify_app does not
    normalise, so an unnormalised 'CHROME' is `other` rather than guessed."""
    assert app_focus.classify_app(process) == "other"


# ------------------------------------------------------------------ the process name read
class _FakeProcess:
    def __init__(self, name=None, error=None):
        self._name, self._error = name, error

    def name(self):
        if self._error:
            raise self._error
        return self._name


@pytest.mark.parametrize("raw,expected", [("Chrome.EXE", "chrome"), ("code.exe", "code"),
                                          ("WindowsTerminal.exe", "windowsterminal"), ("noext", "noext")])
def test_p5_the_process_name_is_lowercased_and_loses_exe(monkeypatch, raw, expected):
    monkeypatch.setattr(psutil, "Process", lambda pid: _FakeProcess(raw))
    assert app_focus.get_process_name(1234) == expected


@pytest.mark.parametrize("error", [psutil.NoSuchProcess(1), psutil.AccessDenied(1), psutil.ZombieProcess(1)])
def test_p5_a_process_that_vanished_or_is_protected_is_none_not_an_error(monkeypatch, error):
    def raise_it(pid):
        raise error
    monkeypatch.setattr(psutil, "Process", raise_it)
    assert app_focus.get_process_name(1234) is None


def test_p5_no_pid_means_no_name_and_psutil_is_not_asked(monkeypatch):
    def boom(pid):
        raise AssertionError("psutil must not be called without a pid")
    monkeypatch.setattr(psutil, "Process", boom)
    assert app_focus.get_process_name(None) is None


# ------------------------------------------------------------------ the foreground window read
def _fake_windll(hwnd):
    user32 = types.SimpleNamespace(GetForegroundWindow=lambda: hwnd,
                                   GetWindowThreadProcessId=lambda h, ref: 0)
    return types.SimpleNamespace(user32=user32)


def test_p5_no_foreground_window_is_none(monkeypatch):
    """A lock screen, or the gap between window switches, really happens (module docstring)."""
    monkeypatch.setattr(app_focus.ctypes, "windll", _fake_windll(0), raising=False)
    assert app_focus.get_foreground_pid() is None


def test_p5_a_window_with_no_owning_process_is_none(monkeypatch):
    monkeypatch.setattr(app_focus.ctypes, "windll", _fake_windll(0xABCD), raising=False)
    assert app_focus.get_foreground_pid() is None


# ------------------------------------------------------------------ one sample
def test_p5_a_sample_carries_only_pid_process_name_and_category_never_a_title(monkeypatch):
    monkeypatch.setattr(app_focus, "get_foreground_pid", lambda: 4321)
    monkeypatch.setattr(app_focus, "get_process_name", lambda pid: "chrome")
    sample = app_focus.sample_foreground_app()
    assert set(sample) == {"pid", "process_name", "category"}
    assert sample == {"pid": 4321, "process_name": "chrome", "category": "browser"}


def test_p5_a_failed_read_is_a_valid_other_sample(monkeypatch):
    monkeypatch.setattr(app_focus, "get_foreground_pid", lambda: None)
    sample = app_focus.sample_foreground_app()
    assert sample == {"pid": None, "process_name": None, "category": "other"}
    assert sample["category"] in FEATURES["app_category"]["values"]


# ------------------------------------------------------------------ app_category across the epoch (§07 point 4)
def test_p5_a_fifty_millisecond_window_switch_does_not_relabel_the_minute():
    samples = [{"category": "ide"}] * 11 + [{"category": "comms"}]
    assert plurality_app_category(samples) == "ide"


def test_p5_a_category_outside_the_spec_is_other():
    assert plurality_app_category([{"category": "games"}] * 3) == "other"


# ------------------------------------------------------------------ app_state: idle if no input for >5 s
def test_p5_exactly_five_seconds_since_input_is_not_idle():
    assert determine_app_state([{"t_ms": 6_000.0}], [1_000.0]) == "active"


def test_p5_just_over_five_seconds_since_input_is_idle():
    assert determine_app_state([{"t_ms": 6_001.0}], [1_000.0]) == "idle"


def test_p5_input_after_the_sample_does_not_make_it_active():
    """'No input for >5 s while this app is foreground' looks back from the sample, not forward."""
    assert determine_app_state([{"t_ms": 1_000.0}], [2_000.0]) == "idle"


def test_p5_the_state_is_always_a_spec_value():
    for samples, inputs in (([], []), ([{"t_ms": 1.0}], []), ([{"t_ms": 1.0}], [0.5]), ([{}], [0.0])):
        assert determine_app_state(samples, inputs) in FEATURES["app_state"]["values"]


# ------------------------------------------------------------------ both through build_epoch
def _key_events(seq0, times):
    out = []
    for i, t in enumerate(times):
        out.append(RawEvent(seq0 + 2 * i, t, KIND_KEY, {"key": "a", "is_down": True}))
        out.append(RawEvent(seq0 + 2 * i + 1, t + 50.0, KIND_KEY, {"key": "a", "is_down": False}))
    return out


def test_p5_build_epoch_writes_the_category_and_state_the_spec_defines():
    samples = [{"t_ms": t, "category": "browser", "ram_pct": 10.0} for t in (1_000.0, 6_000.0, 11_000.0)]
    row = build_epoch(
        events=_key_events(0, [900.0, 5_900.0, 10_900.0]),
        hook_counts={"key_downs": 3, "clicks": 0, "dropped": 0},
        samples=samples, epoch_start_ms=0.0, epoch_end_ms=60_000.0, double_click_ms=500,
        screen_w=2880, screen_h=1800,
    )
    assert row.app_category == "browser"
    assert row.app_state == "active"
    assert row.app_category in FEATURES["app_category"]["values"]
    assert row.app_state in FEATURES["app_state"]["values"]
