"""OI-21 — the agent must never ask the stdlib `platform` module what OS it is on.

Found by the Phase 2 clean VM rerun (2026-10-08, .claude/phase2 FORENSIC_REPORT F4b):
three of three agents launched from Explorer stalled 22-31 s before reaching the
tray and each started `cmd.exe /c "ver"` with a console host. CPython's
`platform.system()` -> `uname()` -> `win32_ver()` asks WMI first and, when WMI
raises OSError, falls back to `subprocess.check_output('ver', shell=True)`, which
blocks until cmd.exe exits. The agent called it in `device_id.get_machine_guid()`
on the startup path, and in `autostart`.

`sys.platform` answers the same question from a compile-time constant: no WMI, no
subprocess, no stall. These tests pin that, statically and at runtime.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest
from agent.tests.conftest import mark_enrolled

AGENT_SRC = Path(__file__).resolve().parents[1] / "src"

# The gate tools are scanned too (2026-10-10). The scan was scoped to `src` alone, so a
# stdlib platform OS query added to `agent/tools/` would not have been caught -- and
# that directory is what an operator runs by hand for the Phase 0 and Phase 1 gates. A
# 22-31 s stall and a `cmd.exe /c ver` in the middle of a timed ten-minute measurement
# would not merely be slow; it would corrupt the measurement the gate exists to take.
# Found while reviewing the D7 external sampler (D7_SAMPLER_PROCEDURE.md, finding F4).
AGENT_TOOLS = Path(__file__).resolve().parents[1] / "tools"

# Every stdlib platform function that can reach uname()/win32_ver() and hence WMI
# and the `ver` shell fallback.
_OS_QUERY_FUNCS = {
    "system", "uname", "win32_ver", "win32_edition", "version", "release",
    "platform", "machine", "processor", "node", "architecture",
}


def _stdlib_platform_uses(path):
    # Returns a list of human-readable findings for one source file.
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    findings = []
    for node in ast.walk(tree):
        # `import platform` (absolute) binds the stdlib module, never the
        # project's own agent.src.platform package, which is always imported
        # relatively or by its dotted name.
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "platform":
                    findings.append(f"{path.name}:{node.lineno} import platform")
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module == "platform":
                findings.append(f"{path.name}:{node.lineno} from platform import ...")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            target = node.func.value
            if (
                isinstance(target, ast.Name)
                and target.id == "platform"
                and node.func.attr in _OS_QUERY_FUNCS
            ):
                findings.append(f"{path.name}:{node.lineno} platform.{node.func.attr}()")
    return findings


def test_agent_source_never_queries_the_os_through_stdlib_platform():
    findings = []
    for path in sorted(AGENT_SRC.rglob("*.py")):
        findings.extend(_stdlib_platform_uses(path))
    assert findings == [], (
        "stdlib platform OS queries can shell out to `cmd /c ver` and stall startup "
        f"(OI-21); use sys.platform instead: {findings}"
    )


def test_the_gate_tools_never_query_the_os_through_stdlib_platform():
    """Same rule, applied to the tools an operator runs for the Phase 0/1 gates.

    `phase0_sensor_validation.py` times the participant with a stopwatch and
    `phase1_profile.py` samples cost once a second for ten minutes. A hidden
    `cmd.exe /c ver` inside either one lands inside the measurement.
    """
    paths = sorted(AGENT_TOOLS.rglob("*.py"))
    assert paths, "the gate tools directory is empty, so this scan proves nothing"
    findings = []
    for path in paths:
        findings.extend(_stdlib_platform_uses(path))
    assert findings == [], (
        "a gate tool asks the stdlib platform module what OS it is on, which can shell "
        f"out to `cmd /c ver` mid-measurement (OI-21); use sys.platform: {findings}"
    )


@pytest.fixture
def platform_and_subprocess_forbidden(monkeypatch):
    # Makes any stdlib platform OS query or any child process fail loudly.
    import platform as stdlib_platform

    def forbidden(*args, **kwargs):
        raise AssertionError("startup path reached a forbidden call (OI-21)")

    for name in ("uname", "system", "win32_ver", "version", "release"):
        monkeypatch.setattr(stdlib_platform, name, forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(subprocess, "check_output", forbidden)
    # Phase D: os.system('ver') on the startup path passed the subprocess-only trap.
    import os

    monkeypatch.setattr(os, "system", forbidden)
    monkeypatch.setattr(os, "popen", forbidden)
    # Phase E: os.spawnv still passed; every other way os can start a process too.
    for name in dir(os):
        if name.startswith(("spawn", "exec")) or name == "startfile":
            if callable(getattr(os, name, None)):
                monkeypatch.setattr(os, name, forbidden)


def test_device_id_derivation_needs_no_platform_query_or_child_process(
    platform_and_subprocess_forbidden,
):
    # Security remediation 2026-10-21 (N12, Policy P03): the identifier is random and no longer reads
    # MachineGuid, so there is no OS query left to guard; making one must still start no process.
    from agent.src.platform import device_id

    digest = device_id.new()
    assert device_id.is_valid(digest)


def test_autostart_check_needs_no_platform_query_or_child_process(
    platform_and_subprocess_forbidden,
):
    from agent.src.platform import autostart

    previous = autostart._REG_OVERRIDE
    autostart.set_registry_override(None)
    try:
        # Read-only: queries HKCU Run for the GuardianX value, writes nothing.
        result = autostart.is_autostart_enabled()
    finally:
        autostart.set_registry_override(previous)
    assert isinstance(result, bool)


def test_the_whole_agent_startup_path_makes_no_platform_query_or_child_process(
    platform_and_subprocess_forbidden, monkeypatch, tmp_path, tk_root
):
    # Phase C (C_fix_verification.md): `__import__('platform').system()` added inside
    # main.run() survived the tests above, because they cover device_id and
    # autostart only and the static scan matches literal spellings. This drives
    # the real main() from process start into the REAL window shell (Phase 4 Stage 4.1:
    # headless, on the test run's shared Tk interpreter, with a stand-in tray) as far as Home,
    # with every stdlib platform OS query and every child process trapped.
    import sys as _sys
    import tkinter as _tk

    import agent.src.main as main_mod
    from agent.src.app.shell import AppShell as RealShell
    from agent.src.ui import notify

    monkeypatch.setattr(notify, "LOG_PATH", tmp_path / "agent.log")
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", tmp_path / "epochs.sqlite")
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(_sys, "argv", ["GuardianX.exe", "--some-unknown-flag"])
    store = main_mod.open_store(tmp_path / "epochs.sqlite")
    mark_enrolled(store)
    store.set_client_state("onboarding_completed", "1")
    store.close()
    reached = []

    class StandInTray:
        def __init__(self, session, on_quit=None, **kwargs):
            self.session = session

        def run_detached(self):
            reached.append("tray")

        def stop(self):
            pass

    def headless_shell(**kwargs):
        kwargs["tray_factory"] = StandInTray

        def at_home(shell):
            reached.append(shell.page)
            shell.root.after(50, shell.exit)

        return RealShell(**kwargs, tk_factory=lambda: _tk.Toplevel(tk_root), display=False,
                         on_ready=at_home)

    monkeypatch.setattr(main_mod, "AppShell", headless_shell)
    assert main_mod.main() == 0
    assert reached == ["tray", "home"], "start-up did not reach Home in the window"
    assert "FATAL" not in (tmp_path / "agent.log").read_text(encoding="utf-8")
