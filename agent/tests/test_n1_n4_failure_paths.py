"""Project tests: failure paths of withdrawal (finding N1) and of key creation (finding N4), found by EXECUTING the
broken branches on 2026-10-22 rather than reading them (final-engineering mandate, sections 4 N1 and N4).

  D1  A withdrawal interrupted after the keys were destroyed (a kill, power loss, or a file held open by another program)
      left sealed files without their key. The next start answered "could not open saved data ... contact the Tech
      Support Team" and exited, and nothing ever finished the deletion the participant had asked for.
  D2  A hard kill while the FIRST data key was being created left a ".partial" file; the exclusive-create ("x") that
      follows then raised FileExistsError - not a SealedStoreError - on EVERY later start, an unhandled crash.

Synthetic data in pytest's temporary folders only; LOCALAPPDATA is redirected so no real disposal log or marker is
touched. Source-level evidence: nothing here is an installed-build test.
"""

import inspect
import os
from pathlib import Path

import pytest

import agent.src.main as main_mod
from agent.src import data_withdrawal as dw
from agent.src.buffer import sealed_store as ss
from agent.src.buffer.sealed_store import SealedEpochStore, SealedStoreError
from agent.src.platform import data_key, dpapi
from agent.src.ui import notify


class Killed(BaseException):
    """Stands for the process dying: not an Exception, so nothing in the code under test can swallow it."""


@pytest.fixture
def local_appdata(tmp_path, monkeypatch):
    base = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(base))
    return base


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "profile" / ".guardianx"


@pytest.fixture
def sealed(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    return folder, store


def _disposal(local_appdata):
    path = local_appdata / "GuardianX" / dw.DISPOSAL_LOG_NAME
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _kill_during_folder_removal(monkeypatch):
    """The first rmtree (the keys) really runs; the second (the folder) 'kills the process'."""
    real = dw.shutil.rmtree
    calls = []

    def fake(path, **kwargs):
        calls.append(Path(path).name)
        if len(calls) == 1:
            return real(path, **kwargs)
        raise Killed()

    monkeypatch.setattr(dw.shutil, "rmtree", fake)
    return calls


# --------------------------------------------------------------------------------------------- D1: withdrawal
def test_the_pending_marker_is_written_before_the_keys_are_touched(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    real = dw.shutil.rmtree
    seen = []

    def spy(path, **kwargs):
        seen.append((Path(path).name, dw.pending_path().exists()))
        return real(path, **kwargs)

    monkeypatch.setattr(dw.shutil, "rmtree", spy)
    dw.erase_local_data(folder, close_store=store.close)
    assert seen[0] == ("keys", True)                       # the request was recorded before anything was destroyed


def test_a_complete_withdrawal_leaves_no_marker_and_no_folder(sealed, local_appdata):
    folder, store = sealed
    result = dw.erase_local_data(folder, close_store=store.close)
    assert result == {"deleted": True, "keys_shredded": True, "remaining": 0}
    assert not folder.exists() and not dw.pending_path().exists() and not dw.is_pending()
    assert dw.resume_pending_erase(folder) == dw.NO_PENDING


def test_a_failed_deletion_keeps_the_marker_and_the_record_says_it_will_be_finished(tmp_path, local_appdata, monkeypatch):
    folder = tmp_path / ".guardianx"
    folder.mkdir()
    (folder / "epochs.gxdb").write_bytes(b"synthetic")
    monkeypatch.setattr(dw.shutil, "rmtree", lambda p, **k: None)           # a held-open file, simulated
    result = dw.erase_local_data(folder)
    assert result["deleted"] is False
    assert dw.is_pending()
    assert "finishes the deletion at its next start" in _disposal(local_appdata)


def test_a_withdrawal_killed_after_the_keys_went_is_finished_at_the_next_start(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    notify.log("a line in the data folder")
    store.close()
    calls = _kill_during_folder_removal(monkeypatch)
    with pytest.raises(Killed):
        dw.erase_local_data(folder)
    monkeypatch.undo()                                                       # the process is gone; a new one starts
    monkeypatch.setenv("LOCALAPPDATA", str(local_appdata))
    assert calls == ["keys", ".guardianx"]
    # The state the participant was left in: no key, sealed files still there, a standing request.
    assert not data_key.key_dir(folder).exists() and (folder / "epochs.gxdb").exists()
    assert dw.is_pending()
    with pytest.raises(SealedStoreError):                                    # the old symptom, now only reachable with a marker
        SealedEpochStore(folder / "epochs.sqlite")
    assert dw.resume_pending_erase(folder) == dw.COMPLETED
    assert not folder.exists() and not dw.is_pending()
    record = _disposal(local_appdata)
    assert "deleted after a restart" in record
    assert str(folder) not in record and "Users" not in record


def test_a_resumed_erase_that_still_cannot_finish_keeps_the_marker_and_succeeds_later(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    store.close()
    shutil_real = dw.shutil.rmtree
    dw.mark_pending()
    monkeypatch.setattr(dw.shutil, "rmtree", lambda p, **k: None)           # still held open
    assert dw.resume_pending_erase(folder) == dw.INCOMPLETE
    assert dw.is_pending() and folder.exists()
    monkeypatch.setattr(dw.shutil, "rmtree", shutil_real)                    # released
    assert dw.resume_pending_erase(folder) == dw.COMPLETED
    assert not folder.exists() and not dw.is_pending()


def test_the_marker_is_honoured_even_when_the_store_would_still_open(sealed, local_appdata):
    """The check is on every start, not only after a SealedStoreError: if keys/ survived a lock while the data files
    went, or the reverse, a pending request still wins over resuming collection."""
    folder, store = sealed
    store.close()
    dw.mark_pending()
    reopened = SealedEpochStore(folder / "epochs.sqlite")                    # keys intact: it opens fine
    reopened.close()
    assert dw.resume_pending_erase(folder) == dw.COMPLETED and not folder.exists()


def test_a_missing_key_without_a_marker_is_still_the_fail_closed_refusal(sealed, local_appdata):
    folder, store = sealed
    store.close()
    import shutil

    shutil.rmtree(data_key.key_dir(folder))                                  # keys gone, but nobody asked for deletion
    assert dw.resume_pending_erase(folder) == dw.NO_PENDING
    assert (folder / "epochs.gxdb").exists()                                 # nothing is deleted on a guess
    with pytest.raises(SealedStoreError):
        SealedEpochStore(folder / "epochs.sqlite")


def test_a_marker_that_cannot_be_written_does_not_block_the_withdrawal(sealed, local_appdata, monkeypatch, tmp_path):
    folder, store = sealed
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(dw, "pending_path", lambda: blocker / dw.PENDING_NAME)   # its parent is a file: cannot be created
    result = dw.erase_local_data(folder, close_store=store.close)
    assert result["deleted"] is True and not folder.exists()
    assert "the pending marker could not be written" in _disposal(local_appdata)


def test_a_stale_marker_can_never_erase_data_created_later(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    dw.mark_pending()
    real_unlink = Path.unlink

    def refuse_marker(self, *args, **kwargs):
        if self.name == dw.PENDING_NAME:
            raise PermissionError("held")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse_marker)
    assert dw.clear_pending() is True                                        # it could not be removed, so it says "done"
    monkeypatch.setattr(Path, "unlink", real_unlink)
    assert dw.pending_path().exists() and not dw.is_pending()
    assert dw.resume_pending_erase(folder) == dw.NO_PENDING
    assert (folder / "epochs.gxdb").exists()                                 # the data is untouched
    store.close()


def test_a_marker_that_can_be_neither_removed_nor_overwritten_refuses_the_start(tmp_path, local_appdata, monkeypatch):
    folder = tmp_path / ".guardianx"                                         # already gone
    dw.mark_pending()
    real_unlink, real_write = Path.unlink, Path.write_text

    def refuse_unlink(self, *args, **kwargs):
        if self.name == dw.PENDING_NAME:
            raise PermissionError("held")
        return real_unlink(self, *args, **kwargs)

    def refuse_write(self, *args, **kwargs):
        if self.name == dw.PENDING_NAME:
            raise PermissionError("held")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse_unlink)
    monkeypatch.setattr(Path, "write_text", refuse_write)
    assert dw.resume_pending_erase(folder) == dw.MARKER_STUCK


def test_the_marker_and_the_record_carry_no_path_and_no_user_name(sealed, local_appdata):
    folder, store = sealed
    dw.mark_pending()
    text = dw.pending_path().read_text(encoding="utf-8")
    assert text.startswith("pending ") and str(folder) not in text and os.environ.get("USERNAME", "\0") not in text
    store.close()
    dw.resume_pending_erase(folder)
    assert str(folder) not in _disposal(local_appdata)


# ------------------------------------------------------------------------------------ D1: the start-up hook in main
def _point_main_at(monkeypatch, folder):
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", folder / "epochs.sqlite")
    shown = []
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: shown.append(a))
    return shown


def test_start_does_nothing_extra_when_no_withdrawal_is_pending(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    store.close()
    shown = _point_main_at(monkeypatch, folder)
    assert main_mod._finish_interrupted_withdrawal() is None
    assert shown == [] and (folder / "epochs.gxdb").exists()


def test_start_finishes_an_interrupted_withdrawal_tells_the_participant_and_exits(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    store.close()
    dw.mark_pending()
    import shutil

    shutil.rmtree(data_key.key_dir(folder))
    shown = _point_main_at(monkeypatch, folder)
    assert main_mod._finish_interrupted_withdrawal() == 0
    assert not folder.exists() and not dw.is_pending()
    assert len(shown) == 1 and shown[0][0] == dw.RESUMED_DONE


def test_start_refuses_when_the_deletion_still_cannot_be_finished(sealed, local_appdata, monkeypatch):
    folder, store = sealed
    store.close()
    dw.mark_pending()
    monkeypatch.setattr(dw.shutil, "rmtree", lambda p, **k: None)
    shown = _point_main_at(monkeypatch, folder)
    assert main_mod._finish_interrupted_withdrawal() == 1
    assert len(shown) == 1 and shown[0][0] == dw.RESUMED_FAILED
    assert dw.is_pending()


def test_the_check_runs_after_the_instance_lock_and_before_anything_opens_the_data():
    source = inspect.getsource(main_mod.run)
    hook = source.index("_finish_interrupted_withdrawal()")
    assert source.index("single_instance.acquire(") < hook
    for later in ("dpi_awareness_looks_correct()", "read_install_id()", "_consent_before_opening(", "open_store("):
        assert hook < source.index(later), later


def test_the_failure_message_tells_the_participant_how_to_finish():
    from agent.src.app import shell

    assert "Start GuardianX again to finish deleting it" in shell.WITHDRAW_FAILED


# ---------------------------------------------------------------------------------------------- D2: key creation
def test_a_stale_partial_key_file_does_not_block_creating_the_first_key(folder):
    keys = data_key.key_dir(folder)
    keys.mkdir(parents=True)
    stale = keys / "data_key.v1.json.partial"
    stale.write_text("{}", encoding="utf-8")                                 # what a hard kill leaves behind
    store = SealedEpochStore(folder / "epochs.sqlite")
    try:
        assert data_key.versions(folder) == [1]                              # the stale file was never mistaken for a key
        assert not stale.exists()
        store.set_client_state("k", "v")
    finally:
        store.close()
    again = SealedEpochStore(folder / "epochs.sqlite")
    try:
        assert again.get_client_state("k") == "v"
    finally:
        again.close()


def test_a_stale_partial_key_file_does_not_block_rotation(folder):
    store = SealedEpochStore(folder / "epochs.sqlite")
    try:
        store.set_client_state("k", "v")
        (data_key.key_dir(folder) / "data_key.v2.json.partial").write_text("{}", encoding="utf-8")
        assert store.rotate_key() == 2
        assert data_key.versions(folder) == [2]
    finally:
        store.close()
    again = SealedEpochStore(folder / "epochs.sqlite")
    try:
        assert again.get_client_state("k") == "v"
    finally:
        again.close()


def test_a_key_that_cannot_be_created_is_reported_as_cannot_open_saved_data_not_as_a_crash(folder, monkeypatch):
    def refuse(_plain):
        raise OSError("DPAPI refused")

    monkeypatch.setattr(dpapi, "protect", refuse)
    with pytest.raises(data_key.DataKeyError):
        data_key.current(folder, create=True)
    with pytest.raises(SealedStoreError):                                    # the class main.py turns into the message box
        SealedEpochStore(folder / "epochs.sqlite")


def test_an_existing_key_is_still_never_overwritten(folder):
    data_key.current(folder, create=True)
    with pytest.raises(data_key.DataKeyError):
        data_key._create(folder, 1)


# --------------------------------------------------------------------------------------- N4: temporary storage
def test_the_in_memory_database_keeps_temporary_storage_in_memory():
    assert ss._deserialize(None).execute("PRAGMA temp_store").fetchone()[0] == 2     # 2 = MEMORY


def test_the_sealed_store_connection_keeps_temporary_storage_in_memory(sealed):
    folder, store = sealed
    try:
        assert store._mem.execute("PRAGMA temp_store").fetchone()[0] == 2
    finally:
        store.close()
