"""Stage 4.2 / 4.3: main.py's hand-over to the one window.

- The legacy `--onboarding` / `--reconsent` developer flags are redirected to the normal launch: the
  launch router chooses the in-window flow (journeys §2.3), and the legacy Phase 2 screens, which write
  the Run value at Review, are not reachable from the command line any more (session prompt §4).
- UXD-21 / C18: the count of stale sessions main.py closed at start-up is handed to the window, which
  shows "Your last session was closed" once.
No window is shown: conftest replaces main.AppShell with the windowless RecordingShell.
"""

import sys

import pytest

import agent.src.main as main_mod
from agent.src.app import router
from agent.src.ui import notify
from agent.tests.conftest import RecordingShell, mark_enrolled


def _isolate(monkeypatch, tmp_path, argv):
    db_path = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(notify, "LOG_PATH", tmp_path / "agent.log")
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", argv)

    def legacy(*a, **k):
        raise AssertionError("a legacy Phase 2 setup screen was opened")

    monkeypatch.setattr(main_mod, "run_onboarding", legacy)
    monkeypatch.setattr(main_mod, "run_reconsent", legacy)
    return db_path


@pytest.mark.parametrize("flag", ["--onboarding", "--reconsent"])
def test_legacy_setup_flags_open_the_normal_window_launch(tmp_path, monkeypatch, flag):
    _isolate(monkeypatch, tmp_path, ["GuardianX.exe", flag])
    assert main_mod.main() == 0
    assert len(RecordingShell.instances) == 1
    assert RecordingShell.instances[0].route == router.R1_ONBOARDING_START
    assert "legacy setup flag redirected to the normal launch" in (tmp_path / "agent.log").read_text(encoding="utf-8")


def test_the_stale_session_count_reaches_the_window(tmp_path, monkeypatch):
    db_path = _isolate(monkeypatch, tmp_path, ["GuardianX.exe"])
    store = main_mod.open_store(db_path)
    mark_enrolled(store)
    store.set_client_state("onboarding_completed", "1")
    store.set_client_state("signin_window_choice", "off")
    store.start_local_session(session_id="S-crashed", started_at_ms=1.0, device_id="D")
    store.close()
    assert main_mod.main() == 0
    assert RecordingShell.instances[0].kwargs["stale_sessions"] == 1
