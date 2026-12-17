"""OI-01 (interim) — the last onboarding screen must not promise a window that does
not exist, and a newly enrolled participant must be shown where GuardianX went.

The 2026-10-08 clean VM rerun: "Finish & Open GuardianX" ran its handler, closed the
wizard, and the agent carried on as a tray icon hidden in the notification-area
overflow. Nothing opened, because the product has no window to open (FORENSIC_REPORT
F4b, OI-01). Giving it one is the visible-normal-state decision D5, which the user
has deferred. Until then the screen must be truthful and the participant must be
told where the icon is. These tests pin that interim. When D5 lands, the label test
is revisited in the QA_REPORT ledger, not deleted.
"""

import sys

import agent.src.main as main_mod
from agent.src.ui import notify
from agent.src.ui.components import PrimaryButton
from agent.src.ui.onboarding.ready import ReadyScreen
from agent.src.ui.tray import TrayApp
from agent.src.app import router
from agent.tests.conftest import RecordingShell, mark_enrolled


def _widgets(widget, kind, acc):
    for child in widget.winfo_children():
        if isinstance(child, kind):
            acc.append(child)
        _widgets(child, kind, acc)
    return acc


def _all_text(widget, acc):
    for child in widget.winfo_children():
        try:
            text = child.cget("text")
        except Exception:  # noqa: BLE001 - widgets without a text option
            text = ""
        if text:
            acc.append(str(text))
        _all_text(child, acc)
    return acc


def test_finish_button_does_not_promise_to_open_anything(tk_root):
    screen = ReadyScreen(tk_root, state={}, on_finish=lambda: None)
    try:
        labels = [b.cget("text") for b in _widgets(screen, PrimaryButton, [])]
        assert len(labels) == 1
        assert "open" not in labels[0].lower(), (
            f"the button says {labels[0]!r} but Finish opens no window (OI-01)"
        )
    finally:
        screen.destroy()


def test_ready_screen_says_where_the_running_app_is(tk_root):
    screen = ReadyScreen(tk_root, state={}, on_finish=lambda: None)
    try:
        text = " ".join(_all_text(screen, []))
        # On Windows 11 a new tray icon is hidden in the overflow by default; the
        # 2026-10-08 screenshot shows the GuardianX shields only behind the ^.
        assert "^" in text and "notification area" in text.lower()
        assert "right-click" in text.lower()
        # The old claim is false on Windows 11 defaults.
        assert "reside in your system tray near the Windows clock" not in text
    finally:
        screen.destroy()


class _FakeIcon:
    def __init__(self):
        self.visible = False
        self.notified = []
        self.ran_with_setup = None

    def run(self, setup=None):
        self.ran_with_setup = setup
        if setup is not None:
            setup(self)

    def notify(self, message, title=None):
        self.notified.append((title, message))


def _tray_with_fake_icon(monkeypatch):
    class _Session:
        def is_running(self):
            return False

        def epochs_written(self):
            return 0

    tray = TrayApp(_Session())
    icon = _FakeIcon()
    monkeypatch.setattr(tray, "_create_icon", lambda: icon)
    return tray, icon


def test_tray_shows_a_notification_when_asked(monkeypatch):
    tray, icon = _tray_with_fake_icon(monkeypatch)
    tray.run(announce=("GuardianX is ready", "Look next to the clock."))
    assert icon.visible is True, "pystray only shows the icon if setup makes it visible"
    assert icon.notified == [("GuardianX is ready", "Look next to the clock.")]


def test_tray_runs_quietly_by_default(monkeypatch):
    tray, icon = _tray_with_fake_icon(monkeypatch)
    tray.run()
    assert icon.notified == []


def test_a_failed_notification_is_logged_not_fatal(monkeypatch, tmp_path):
    tray, icon = _tray_with_fake_icon(monkeypatch)

    def broken(message, title=None):
        raise OSError("simulated Shell_NotifyIcon failure")

    icon.notify = broken
    log = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log)
    tray.run(announce=("t", "m"))
    assert icon.visible is True
    assert "simulated Shell_NotifyIcon failure" in log.read_text(encoding="utf-8")


# Phase 4 Stage 4.1 (ledgered; this file's docstring asked for exactly this when D5 landed). The OI-01
# interim announced, by tray notification, where the icon went after onboarding, because no window
# existed. The single-window shell replaces it: setup ends in the window and Home opens there
# (authorize_home; test_app_shell.py), and no launch announces anything (notifications are shown only
# when the window is hidden, REQ-HD). These two tests pin that at the main() boundary.
def test_new_enrollment_is_announced_once(monkeypatch, tmp_path):
    """Renamed in substance: a participant who has just finished setup is taken to Home in the window."""
    shells = _drive_main_shell(monkeypatch, tmp_path, finished_setup=True)
    assert [sh.route for sh in shells] == [router.R5_HOME]
    assert "announce" not in shells[0].kwargs


def test_ordinary_start_is_not_announced(monkeypatch, tmp_path):
    # Every login with autostart would otherwise pop a notification.
    shells = _drive_main_shell(monkeypatch, tmp_path, finished_setup=True)
    assert len(shells) == 1
    # Stage 4.3 ledger: + stale_sessions, the start-up count the window shows once (UXD-21, C18).
    assert set(shells[0].kwargs) == {"store", "install_id", "session_factory", "device_id", "tray_factory",
                                     "stale_sessions"}


def _drive_main_shell(monkeypatch, tmp_path, finished_setup):
    db = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(notify, "LOG_PATH", tmp_path / "agent.log")
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])
    s = main_mod.open_store(db)
    mark_enrolled(s)
    if finished_setup:
        s.set_client_state("onboarding_completed", "1")
    s.close()
    assert main_mod.main() == 0
    return list(RecordingShell.instances)
