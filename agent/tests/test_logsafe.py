"""Project tests for agent/src/logsafe.py and the agent log (security remediation 2026-10-21; N10; P12).

Expected values come from P12's text: no user names, full folder paths or command-line values in a
log record; hash-chained; rotating at 1 MB, three files; a sanitised support file. Synthetic errors
carry a synthetic user name and synthetic paths; nothing here reads a real log.
"""

import os
from pathlib import Path

import pytest

from agent.src import logsafe
from agent.src.ui import notify

SYN_USER = "Zz" + "SyntheticUser" + "Qq"


@pytest.fixture
def synthetic_profile(monkeypatch, tmp_path):
    home = tmp_path / "Users" / SYN_USER
    home.mkdir(parents=True)
    monkeypatch.setenv("USERNAME", SYN_USER)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)
    return home


def test_a_synthetic_error_with_paths_and_the_user_name_produces_a_clean_line(synthetic_profile):
    db = synthetic_profile / ".guardianx" / "epochs.sqlite"
    text = (f"buffer_schema_error=OperationalError: unable to open {db} "
            f"for {SYN_USER} via \\\\fileserver\\share\\{SYN_USER}\\x.db and D:\\Other Folder\\y.log "
            f"and /c/Users/{SYN_USER}/z")
    clean = logsafe.sanitize(text)
    assert SYN_USER.lower() not in clean.lower()
    assert str(synthetic_profile) not in clean
    assert "fileserver" not in clean and "D:\\" not in clean and "/c/Users" not in clean
    assert logsafe.DIR_TOKEN in clean and logsafe.USER_TOKEN in clean and logsafe.PATH_TOKEN in clean


def test_a_traceback_becomes_one_line_without_folder_paths(synthetic_profile):
    tb = (f'Traceback (most recent call last):\n  File "{synthetic_profile}\\app\\main.py", line 3, in run\n'
          "ValueError: boom\n")
    clean = logsafe.sanitize(tb)
    assert "\n" not in clean and "ValueError: boom" in clean
    assert str(synthetic_profile) not in clean


def test_the_user_name_is_matched_as_a_word_not_inside_other_words(monkeypatch):
    monkeypatch.setenv("USERNAME", "ab")
    monkeypatch.delenv("USER", raising=False)
    assert logsafe.sanitize("tabby ab cab") == "tabby <user> cab"


def test_notify_log_writes_sanitised_chained_records(synthetic_profile, tmp_path, monkeypatch):
    log_path = tmp_path / "logdir" / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    notify.log(f"lifecycle: exe={synthetic_profile}\\GuardianX.exe user={SYN_USER}")
    notify.log("second record")
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert all(logsafe.CHAIN_MARK in line for line in lines)
    assert SYN_USER.lower() not in lines[0].lower() and str(synthetic_profile) not in lines[0]
    assert logsafe.verify_chain(log_path) == (True, None)


def test_editing_deleting_or_reordering_a_record_breaks_the_chain(tmp_path, monkeypatch):
    log_path = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    for i in range(5):
        notify.log(f"record {i}")
    original = log_path.read_text(encoding="utf-8").splitlines()

    edited = list(original)
    edited[2] = edited[2].replace("record 2", "record X")
    log_path.write_text("\n".join(edited) + "\n", encoding="utf-8")
    assert logsafe.verify_chain(log_path)[0] is False

    deleted = original[:2] + original[3:]
    log_path.write_text("\n".join(deleted) + "\n", encoding="utf-8")
    assert logsafe.verify_chain(log_path)[0] is False

    swapped = [original[0], original[2], original[1]] + original[3:]
    log_path.write_text("\n".join(swapped) + "\n", encoding="utf-8")
    assert logsafe.verify_chain(log_path)[0] is False

    inserted = original[:3] + ["2026-10-21T00:00:00  forged line"] + original[3:]
    log_path.write_text("\n".join(inserted) + "\n", encoding="utf-8")
    assert logsafe.verify_chain(log_path)[0] is False


def test_the_chain_continues_across_a_process_restart(tmp_path, monkeypatch):
    log_path = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    notify.log("before restart")
    notify._chain_state.clear()            # a new process knows nothing but the file
    notify.log("after restart")
    assert logsafe.verify_chain(log_path) == (True, None)


def test_legacy_unchained_lines_before_the_chain_are_tolerated(tmp_path, monkeypatch):
    log_path = tmp_path / "agent.log"
    log_path.write_text("2026-10-20T10:00:00  an old unchained line\n", encoding="utf-8")
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    notify.log("first chained")
    assert logsafe.verify_chain(log_path) == (True, None)


def test_rotation_keeps_three_files_of_at_most_one_megabyte_and_the_chain_holds(tmp_path, monkeypatch):
    log_path = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    assert logsafe.LOG_MAX_BYTES == 1_000_000 and logsafe.LOG_FILES == 3
    filler = "x" * 2000
    for i in range(1700):                  # ~3.5 MB written in total: forces at least three rotations
        notify.log(f"{i} {filler}")
    files = sorted(p.name for p in tmp_path.iterdir() if p.name.startswith("agent.log"))
    assert files == ["agent.log", "agent.log.1", "agent.log.2"]
    for name in files:
        assert (tmp_path / name).stat().st_size <= logsafe.LOG_MAX_BYTES
    assert logsafe.verify_chain(log_path) == (True, None)
    # the newest record is the last one written
    assert log_path.read_text(encoding="utf-8").splitlines()[-1].split("  ", 1)[1].startswith("1699 ")


def test_the_support_file_is_sanitised_and_never_contains_database_content(synthetic_profile, tmp_path, monkeypatch):
    log_path = tmp_path / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    notify.log("state enrolled=True consent=valid")
    # A legacy line written before sanitising existed, with a full path and the user name in it.
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(f"2026-10-20T10:00:00  legacy db={synthetic_profile}\\.guardianx\\epochs.sqlite {SYN_USER}\n")
    text = logsafe.support_text(log_path, "0.3.0-rc.4", facts={"schema_version": 1})
    assert text.startswith("GuardianX support file (sanitised")
    assert SYN_USER.lower() not in text.lower() and str(synthetic_profile) not in text
    assert logsafe.CHAIN_MARK not in text
    assert "SQLite format 3" not in text
    assert "log chain: BROKEN" in text     # the legacy line after the chain began is reported, not hidden


def test_notify_log_still_never_raises(tmp_path, monkeypatch):
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(notify, "LOG_PATH", blocker / "agent.log")
    notify.log("cannot be written")        # must not raise
