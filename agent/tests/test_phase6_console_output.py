"""Phase 6 finding (packaged-exe smoke launch, 2026-10-15): console output must never stop the agent.

What the smoke launch showed: `GuardianX.exe` started with its standard handles redirected (to NUL) wrote
`FATAL: UnicodeEncodeError: 'charmap' codec can't encode characters` to `agent.log` and stopped. `notify.log` writes the log
file in UTF-8 inside a try/except, but then echoes the message with a bare `print(message)` when `is_headless()` is False
(`sys.stdout` is not None), and a cp1252 stream cannot encode the Arabic characters of the install path
(`C:\\أشيائي\\...`, or an Arabic Windows user name: FI-07). The same hazard sits in the `--console` banner in `main.py` and in the
message-box fallback in `notify._message_box`.

Requirement, derived by hand (CLAUDE.md "Environment traps"; `notify.log`'s own comment: "Deliberately swallows its own
failures ... a logging failure must not take the agent down"; FI-07): a path or message the console cannot encode, a closed
pipe or a full disk on the *echo* must never raise out of `notify.log`, `notify.show_error`, or the startup banner, and the
log FILE must still receive the full text.
"""

import ast
import io
import sys
from pathlib import Path

import pytest

from agent.src.ui import notify

ROOT = Path(__file__).resolve().parents[2]
ARABIC = "C:\\أشيائي\\Graduation_Project\\Data Collection Final System\\release\\GuardianX.exe"
ARABIC_WORD = "أشيائي"     # the same characters as text, not as a path: must still reach the file (FI-07)


class _Cp1252Console(io.TextIOWrapper):
    """What a redirected handle looks like to Python on a Western-locale Windows: strict cp1252."""

    def __init__(self):
        super().__init__(io.BytesIO(), encoding="cp1252", errors="strict", write_through=True)


class _BrokenPipe:
    def write(self, *_):
        raise BrokenPipeError("the reader went away")

    def flush(self):
        raise BrokenPipeError("the reader went away")


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    path = tmp_path / ".guardianx" / "agent.log"
    monkeypatch.setattr(notify, "LOG_PATH", path)
    return path


@pytest.mark.parametrize("console", [_Cp1252Console, _BrokenPipe], ids=["unencodable", "closed-pipe"])
def test_p6_log_survives_a_console_that_cannot_take_the_message_and_the_file_gets_it(log_file, monkeypatch, console):
    monkeypatch.setattr(sys, "stdout", console())
    assert notify.is_headless() is False
    notify.log(f"lifecycle: exe={ARABIC} note={ARABIC_WORD}")  # must not raise
    # Security remediation 2026-10-21 (N10, Policy P12): the file still receives the record and its non-ASCII
    # text, but no longer the full folder path (P12 forbids full folder paths in a log).
    text = log_file.read_text(encoding="utf-8")
    assert "lifecycle: exe=" in text and f"note={ARABIC_WORD}" in text and "GuardianX.exe" in text
    assert ARABIC not in text


def _fresh_notify(monkeypatch, log_file):
    """conftest replaces `notify._message_box` for every test (no real box); load an untouched copy of the module."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("notify_untouched", notify.__file__)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    monkeypatch.setattr(fresh, "LOG_PATH", log_file)
    return fresh


def test_p6_show_error_survives_when_the_message_box_and_stderr_both_fail(log_file, monkeypatch):
    fresh = _fresh_notify(monkeypatch, log_file)
    import ctypes
    monkeypatch.setattr(ctypes, "windll", None, raising=False)  # MessageBoxW unavailable -> the stderr fallback
    monkeypatch.setattr(sys, "stderr", _Cp1252Console())
    fresh.show_error(f"cannot start from {ARABIC} {ARABIC_WORD}")  # must not raise
    text = log_file.read_text(encoding="utf-8")                  # N10: record and non-ASCII text, not the path
    assert "ERROR: cannot start from" in text and ARABIC_WORD in text
    assert ARABIC not in text


def test_p6_echo_is_silent_on_a_console_that_cannot_encode_and_prints_where_it_can(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdout", _Cp1252Console())
    notify.echo(ARABIC)                                        # swallowed, not raised
    monkeypatch.undo()
    notify.echo("plain text")
    assert "plain text" in capsys.readouterr().out


def _print_calls(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parent = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
            fn = node
            while fn in parent and not isinstance(fn, ast.FunctionDef):
                fn = parent[fn]
            found.append(fn.name if isinstance(fn, ast.FunctionDef) else "<module>")
    return found


def test_p6_only_notify_echo_may_call_print_in_the_startup_and_logging_modules():
    """A bare print() of a path or message can raise on a redirected cp1252 handle; every print goes through `echo`."""
    assert _print_calls(ROOT / "agent" / "src" / "main.py") == []
    assert _print_calls(ROOT / "agent" / "src" / "ui" / "notify.py") == ["echo"]
