"""SHUTDOWN AND EXIT (owner directive): the process exit code is 0 after a normal quit, from a hidden state, with a session open,
and when Windows ends the session (in either order of its windows), and a close requested by Windows ends the session and quits
without ever blocking it. Each case runs the INTEGRATED new UI in a child process (gx_qt/tests/exit_child.py: the real AppShell,
the real TrayApp and icon, a real CollectorSession with inert pynput listeners) on a throwaway home. A real window and a real tray
icon appear for a few seconds."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHILD = Path(__file__).with_name("exit_child.py")


def run_child(scenario, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QT_", "QML", "QSG_", "GX_"))}   # the real platform, no preview
    env.update(HOME=str(home), USERPROFILE=str(home), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-B", str(CHILD), scenario], cwd=str(ROOT), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
    return r, (json.loads(line[len("RESULT "):]) if line else None)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
@pytest.mark.parametrize("scenario", ["quit", "hidden", "session", "windows", "windows_qt_first", "qt_first"])
def test_exit_code_is_zero(scenario, tmp_path):
    r, res = run_child(scenario, tmp_path)
    out = r.stdout + r.stderr
    assert res is not None, out[-2000:]
    if res.get("skip"):
        pytest.skip(res["skip"])
    assert r.returncode == 0, out[-2000:]
    assert "timeout_at_step" not in res, res
    assert "Tcl_AsyncDelete" not in out and "TypeError" not in out and "Traceback" not in out, out[-2000:]
    assert res["tk_error"] is None
    if scenario in ("session", "windows", "windows_qt_first", "qt_first"):
        assert res["sessions"] and all(s["status"] == "ended" for s in res["sessions"]), res     # the session was ended
    if scenario in ("windows", "windows_qt_first"):
        assert res["qt_query"] == 1 and res["tray_query"] == 1                                  # neither window blocks Windows
        assert res["sessions"][0]["reason"] == "Windows signed out or shut down"
