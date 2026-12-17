"""Project tests: in-app withdraw-and-delete (finding N1; Policy P02/P04/P05) and the tray's uninstall entry (P15),
owner decision O-5 (2026-10-21).

Everything external is replaced with a recorder: no uninstaller is started, Windows Settings is never opened, and the
disposal log is written under pytest's temporary folder (LOCALAPPDATA redirected). The data folders are synthetic
temporary folders. Source-level evidence only; the real uninstall and the real desktop are not exercised (P17).
"""

import sys
from pathlib import Path

import pytest

from agent.src import data_withdrawal
from agent.src.buffer.sealed_store import SealedEpochStore
from agent.src.ui import notify
from agent.src.ui import tray as tray_module


@pytest.fixture
def local_appdata(tmp_path, monkeypatch):
    base = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(base))
    return base


@pytest.fixture
def sealed_folder(tmp_path):
    folder = tmp_path / "profile" / ".guardianx"
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    return folder, store


def test_erasing_destroys_the_keys_first_then_the_whole_folder_and_records_it_without_a_path(
        sealed_folder, local_appdata, monkeypatch):
    folder, store = sealed_folder
    monkeypatch.setattr(notify, "LOG_PATH", folder / "agent.log")
    notify.log("a line in the data folder before withdrawal")
    order = []
    real_rmtree = data_withdrawal.shutil.rmtree
    monkeypatch.setattr(data_withdrawal.shutil, "rmtree",
                        lambda p, **k: (order.append(Path(p).name), real_rmtree(p, **k))[1])
    result = data_withdrawal.erase_local_data(folder, close_store=store.close)
    assert result == {"deleted": True, "keys_shredded": True, "remaining": 0}
    assert order == ["keys", ".guardianx"]                                # crypto-shredding before deletion
    assert not folder.exists()
    record = (local_appdata / "GuardianX" / "disposal-log.txt").read_text(encoding="utf-8")
    assert "in-app withdrawal: participant data folder deleted (keys destroyed first)" in record
    assert str(folder) not in record and "Users" not in record


def test_nothing_recreates_the_folder_after_withdrawal(sealed_folder, local_appdata, monkeypatch):
    folder, store = sealed_folder
    monkeypatch.setattr(notify, "LOG_PATH", folder / "agent.log")
    data_withdrawal.erase_local_data(folder, close_store=store.close)
    notify.log("a line after withdrawal")                                  # suspended: must not recreate the folder
    store.close()                                                         # main closes again when the window goes
    import sqlite3

    with pytest.raises(sqlite3.ProgrammingError):                         # a stray write after close cannot land
        store.set_client_state("late", "write")
    assert not folder.exists()


def test_a_folder_that_cannot_be_fully_deleted_is_reported_and_recorded(tmp_path, local_appdata, monkeypatch):
    folder = tmp_path / ".guardianx"
    folder.mkdir()
    (folder / "epochs.sqlite").write_bytes(b"synthetic")
    monkeypatch.setattr(data_withdrawal.shutil, "rmtree", lambda p, **k: None)    # a locked file, simulated
    result = data_withdrawal.erase_local_data(folder)
    assert result["deleted"] is False and result["remaining"] == 1
    assert "NOT fully deleted (1 item(s)" in (local_appdata / "GuardianX" / "disposal-log.txt").read_text(
        encoding="utf-8")


def test_settings_withdraw_confirmed_deletes_everything_and_closes_cancel_changes_nothing(
        tk_root, tmp_path, local_appdata, monkeypatch):
    from agent.src.platform import autostart
    from agent.tests.stage42_helpers import Harness
    from agent.tests.test_stage42_setup import _seed

    folder = tmp_path / "profile" / ".guardianx"
    store = SealedEpochStore(folder / "epochs.sqlite")
    monkeypatch.setattr(notify, "LOG_PATH", folder / "agent.log")
    infos = []
    monkeypatch.setattr(notify, "show_info", lambda message, title="GuardianX": infos.append(message))
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="valid", m3="off", m4=True)
    h = Harness(tk_root, store)
    try:
        assert h.shell.authorize_home("test")
        h.shell.show_app_page("settings")
        page = h.shell.app_pages["settings"]
        page.withdraw_button.invoke()
        h.shell.withdraw_dialog.finish("cancel")
        assert folder.exists() and not h.shell.exited
        page.withdraw_button.invoke()
        h.shell.withdraw_dialog.finish("delete")
        assert not folder.exists() and h.shell.exited
        assert h.shell.tray.measuring_stopped                              # measuring stopped before the deletion
        assert infos and "has been deleted" in infos[-1]
        assert (local_appdata / "GuardianX" / "disposal-log.txt").exists()
    finally:
        h.close()
        store.close()


def test_launch_uninstaller_uses_the_packaged_uninstaller_or_windows_settings(tmp_path, monkeypatch):
    import os

    opened = []
    monkeypatch.setattr(os, "startfile", lambda target: opened.append(target), raising=False)
    exe_dir = tmp_path / "Programs" / "GuardianX"
    exe_dir.mkdir(parents=True)
    (exe_dir / "unins000.exe").write_bytes(b"synthetic")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "GuardianX.exe"))
    assert tray_module.launch_uninstaller() == "uninstaller" and opened == [str(exe_dir / "unins000.exe")]
    (exe_dir / "unins000.exe").unlink()
    assert tray_module.launch_uninstaller() == "settings" and opened[-1] == "ms-settings:appsfeatures"
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert tray_module.launch_uninstaller() == "settings"


def test_the_tray_uninstall_without_a_window_stops_measuring_launches_and_exits(store, monkeypatch):
    from agent.tests.stage42_helpers import FakeSession  # noqa: F401  (imported for parity with other tray tests)

    launched, quit_calls = [], []
    monkeypatch.setattr(tray_module, "launch_uninstaller", lambda: launched.append(1))

    class _Session:
        running = True

        def is_running(self):
            return self.running

        def stop(self):
            self.running = False

        def session_id(self):
            return "S"

    session = _Session()
    tray = tray_module.TrayApp(session, store=store, device_id="D", on_quit=lambda: quit_calls.append(1))
    tray._uninstall()
    assert launched == [1] and quit_calls == [1] and session.running is False


def test_the_window_confirms_uninstall_first_and_cancel_does_nothing(tk_root, monkeypatch, tmp_path):
    from agent.src.buffer.sqlite_store import SqliteEpochStore
    from agent.src.platform import autostart
    from agent.tests.stage42_helpers import Harness
    from agent.tests.test_stage42_setup import _seed

    launched = []
    monkeypatch.setattr(tray_module, "launch_uninstaller", lambda: launched.append(1))
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    autostart.set_registry_override({})
    _seed(store, m1=True, agreement="valid", m3="off", m4=True)
    h = Harness(tk_root, store)
    try:
        assert h.shell.authorize_home("test")
        h.shell.request_uninstall()
        assert h.shell.uninstall_dialog._safe == "cancel"
        h.shell.uninstall_dialog.finish("cancel")
        assert launched == [] and not h.shell.exited
        h.shell.request_uninstall()
        h.shell.uninstall_dialog.finish("uninstall")
        assert launched == [1]
    finally:
        h.close()
        store.close()


@pytest.fixture
def store(tmp_path):
    from agent.src.buffer.sqlite_store import SqliteEpochStore

    s = SqliteEpochStore(tmp_path / "epochs.sqlite")
    yield s
    s.close()
