"""Lifecycle diagnostics in main.py (Phase 2 recovery, 2026-10-08, F1).

The relaunch investigation depends on the agent log answering, for every
process: when did it start, which paths did it use, what did it decide, and how
did it end. These tests pin that contract, because a diagnostic that quietly
stops being written looks exactly like a process that never ran.

Expected lines are written from the requirement, not captured from output.
"""

import os
import sys

import pytest

import agent.src.main as main_mod
from agent.src.ui import notify
from agent.tests.conftest import headless_real_shell, mark_enrolled


# Since 2026-10-21 (N10, Policy P12) every record ends with its hash-chain mark; the chain is
# verified separately (test_the_lifecycle_log_is_hash_chained), so the lines are compared without it.
def _lifecycle_lines(log_path):
    from agent.src import logsafe

    if not log_path.exists():
        return []
    return [
        line.split(logsafe.CHAIN_MARK, 1)[0]
        for line in log_path.read_text(encoding="utf-8").splitlines() if "lifecycle:" in line
    ]


def _isolate(monkeypatch, tmp_path):
    log_path = tmp_path / "agent.log"
    db_path = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    # Never touch the real process DPI awareness or put a message box up.
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    shown = []
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: shown.append(a))
    monkeypatch.setattr(sys, "argv", ["GuardianX.exe"])
    return log_path, db_path, shown


def test_process_start_is_logged_first_with_the_paths_in_use_and_exit_is_logged(
    tmp_path, monkeypatch
):
    log_path, db_path, shown = _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: False)

    assert main_mod.main() == 1

    lines = _lifecycle_lines(log_path)
    assert len(lines) == 3, lines
    start, dpi, exit_line = lines

    pid = f"pid={os.getpid()} "
    assert pid + "process start" in start
    assert f"ppid={os.getppid()}" in start
    assert "frozen=False" in start
    # Security remediation 2026-10-21 (N10, Policy P12): no full folder path, user name or
    # command-line value. The test's buffer and log are in tmp_path, not the profile folder.
    assert "argc=0" in start
    assert "db_in_profile_folder=False" in start and "log_in_profile_folder=False" in start
    for forbidden in ("db=", "log=", "home=", "cwd=", "exe=", "argv=", str(db_path), str(log_path),
                      os.getcwd(), str(tmp_path)):
        assert forbidden not in start, forbidden

    assert pid + "dpi check awareness_ok=False" in dpi
    assert pid + "process exit exit_code=1" in exit_line
    assert len(shown) == 1  # the refusal is still shown to the participant


def test_the_lifecycle_log_is_hash_chained(tmp_path, monkeypatch):
    from agent.src import logsafe

    log_path, _db_path, _shown = _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: False)
    assert main_mod.main() == 1
    raw = log_path.read_text(encoding="utf-8").splitlines()
    assert raw and all(logsafe.CHAIN_MARK in line for line in raw)
    assert logsafe.verify_chain(log_path) == (True, None)


# Phase 4 Stage 4.1 (ledgered): the sequence no longer contains onboarding child spawns or a tray
# loop; main hands over to the one window, which logs the route it chose. Expected lines are written
# from the requirement: every gate, the state, the route, the window's start and end, the exit.
def test_enrolled_path_logs_every_transition_in_order(tmp_path, monkeypatch, tk_root):
    log_path, db_path, _shown = _isolate(monkeypatch, tmp_path)
    # The real window shell (headless), so its own "launch route" line is what is checked (review F3).
    monkeypatch.setattr(main_mod, "AppShell", headless_real_shell(tk_root))
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    store = main_mod.open_store(db_path)
    mark_enrolled(store)
    store.set_client_state("onboarding_completed", "1")
    store.close()

    assert main_mod.main() == 0

    lines = _lifecycle_lines(log_path)
    pid = f"pid={os.getpid()} "
    events = [line.split(pid, 1)[1] if pid in line else line.split("lifecycle: ", 1)[1] for line in lines]
    expected_prefixes = [
        "process start",
        "dpi check awareness_ok=True",
        # NEW-A5: which installation this is, established before the buffer is even
        # opened, because consent is bound to it (decisions D8/D9).
        "install check install_id_known=True",
        "state enrolled=True onboarding_completed=1 consent=valid",
        "window starting",
        "launch route R5",                       # the shell's own line
        "tray started (detached)",               # Home authorized: the tray exists only now
        "window closed; GuardianX is exiting",   # the shell closing its window
        "window closed",                         # main, after the shell returned
        "process exit exit_code=0",
    ]
    assert len(events) == len(expected_prefixes), events
    for event, prefix in zip(events, expected_prefixes):
        assert event.startswith(prefix), (event, prefix)


# RC3: what the buffer's schema migration did is part of the "state" line (one more field, not one more line, so the
# sequence above is unchanged), including a failure and its cause, which would otherwise leave no trace at all.
@pytest.mark.parametrize("mode", ["current", "failed", "migrated"])
def test_the_state_line_reports_what_the_buffer_migration_did(tmp_path, monkeypatch, tk_root, mode):
    fail = mode == "failed"
    log_path, db_path, _shown = _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(main_mod, "AppShell", headless_real_shell(tk_root))
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    store = main_mod.open_store(db_path)
    mark_enrolled(store)
    store.set_client_state("onboarding_completed", "1")
    store.close()
    if mode != "current":
        import sqlite3
        con = sqlite3.connect(str(db_path))
        con.execute("PRAGMA user_version = 0")          # an rc.2-style buffer again ...
        for (view,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'view'").fetchall():
            con.execute(f"DROP VIEW {view}")
        con.commit()
        con.close()
    if fail:
        from agent.src.buffer.sqlite_store import SqliteEpochStore
        monkeypatch.setattr(SqliteEpochStore, "_migration_checkpoint",
                            lambda self, name: (_ for _ in ()).throw(RuntimeError("injected\nwith a second line")) if name == "after_update" else None)

    assert main_mod.main() == 0

    state = [line for line in _lifecycle_lines(log_path) if " state enrolled=" in line][0]
    if fail:
        assert "buffer_schema=failed" in state
        assert "buffer_schema_error=RuntimeError: injected with a second line" in state        # one log line, however the error is worded (Opus review F5)
    elif mode == "migrated":
        assert "buffer_schema=migrated" in state and "buffer_schema_s=" in state
        assert "buffer_backup=epochs.sqlite.pre-v1-backup-" in state          # the file NAME only ...
        assert str(tmp_path) not in state.split(" state enrolled=", 1)[1]    # ... never the folder it sits in
    else:
        assert "buffer_schema=current" in state and "buffer_backup" not in state


# Phase 4 Stage 4.1 (ledgered): a participant who has not enrolled is shown onboarding screen 1 in
# the window (R1); closing it ends the process. Nothing is measured and no collector exists.
def test_onboarding_closed_without_enrolling_is_logged_and_exits_cleanly(tmp_path, monkeypatch, tk_root):
    log_path, _db_path, _shown = _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(main_mod, "AppShell", headless_real_shell(tk_root))
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    built = []
    monkeypatch.setattr(main_mod, "CollectorSession", lambda **kwargs: built.append(1))

    assert main_mod.main() == 0

    events = [line.split("lifecycle: ", 1)[1] for line in _lifecycle_lines(log_path)]
    assert any("state enrolled=False onboarding_completed=None" in e for e in events)
    assert "launch route R1" in events
    assert events[-2].startswith(f"pid={os.getpid()} window closed")
    assert events[-1].startswith(f"pid={os.getpid()} process exit exit_code=0")
    assert built == [], "a collector was built for a participant who has not enrolled"


# Phase 4 Stage 4.1 (ledgered; renamed from test_settings_child_spawn_is_logged_without_waiting):
# the agent no longer starts child UI processes at all (Ruling C
# amended; UX_INTERACTION_MODEL.md §1), so there is no spawn to log. Settings is a page in the one
# window (the tray's Settings item posts to it: test_app_shell.py). This pins the retirement: the
# agent's start-up module contains no process-spawning call and no spawner function.
def test_the_agent_starts_no_child_ui_process(tmp_path, monkeypatch):
    import ast
    from pathlib import Path

    src = Path(main_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    spawns = [
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"Popen", "run", "call", "check_call", "check_output"}
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
    ]
    assert spawns == [], f"main.py starts a child process at lines {spawns}"
    assert not hasattr(main_mod, "_launch_ui_subprocess")
    assert not hasattr(main_mod, "launch_settings")


def test_an_unexpected_error_still_logs_the_exit(tmp_path, monkeypatch):
    log_path, _db_path, shown = _isolate(monkeypatch, tmp_path)

    def boom():
        raise RuntimeError("simulated startup failure")

    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", boom)

    assert main_mod.main() == 1

    text = log_path.read_text(encoding="utf-8")
    assert "FATAL:" in text and "simulated startup failure" in text
    assert _lifecycle_lines(log_path)[-1].endswith("process exit exit_code=1")
    assert len(shown) == 1
