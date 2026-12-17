"""NEW-A3: the enrolled start-up path must not load the UI toolkit before the window shell.

(Stage 4.1: the hand-over point moved from the tray to the window shell, which loads Tk by design.)

D5 measured that `main.py`'s four module-level UI imports cost the agent 9.47 MB of
working set in a process that may never show a window (`.claude/phase2/D5_EVIDENCE_LOG.md`
§2, stages B to C; `D5_ADR.md` §7 step 0). The fix defers them to their call sites
(Phase 4 Stage 4.0a, `.claude/phase3/PHASE4_IMPLEMENTATION_PLAN.md` §2).

The requirement, stated from the plan rather than from the code: on the path an
enrolled participant with a valid agreement takes from process start to the moment the
window shell is constructed, none of `tkinter`, `_tkinter`, `pystray` or `PIL.ImageTk` may have
been imported.

Why a child process: `sys.modules` in the pytest process already holds tkinter, loaded
by other test files, so only a fresh interpreter can say what the start-up path itself
imports. The child installs its own isolation, because the autouse fixture in
conftest.py does not reach it: a fake home, an empty registry override (the real HKCU
Run value is never read or written), single-instance names of its own (never the real
ones), inert pynput listeners (no OS hook is installed), and no message boxes.
"""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Modules whose presence means the UI toolkit was loaded. tkinter and _tkinter are
# Tcl/Tk; pystray is the tray backend; PIL.ImageTk is the Tk image bridge.
FORBIDDEN_BEFORE_SHELL = ("tkinter", "_tkinter", "pystray", "PIL.ImageTk")

_CHILD = r"""
import json, sys, uuid
from pathlib import Path

repo_root, home = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, repo_root)

import pynput.keyboard, pynput.mouse

class _Inert:
    def __init__(self, *a, **k): self._alive = False
    def start(self): self._alive = True
    def stop(self): self._alive = False
    def join(self, timeout=None): return None
    def is_alive(self): return self._alive

pynput.keyboard.Listener = _Inert
pynput.mouse.Listener = _Inert

Path.home = lambda: home

import agent.src.main as main_mod
from agent.src import consent_gate
from agent.src.platform import autostart, single_instance
from agent.src.ui import notify

suffix = uuid.uuid4().hex
for name in ("AGENT_MUTEX_NAME", "SETTINGS_MUTEX_NAME", "ONBOARDING_MUTEX_NAME"):
    setattr(single_instance, name, "GuardianX_TEST_newa3_" + name + "_" + suffix)
autostart.set_registry_override({})
notify._message_box = lambda *a, **k: None
notify.LOG_PATH = home / ".guardianx" / "agent.log"
db = home / ".guardianx" / "epochs.sqlite"
main_mod.DEFAULT_DB_PATH = db
# The real DPI functions run (review finding F2, 2026-10-11): a toolkit import added
# inside platform/dpi.py must fail this test too. They affect only this child process.

store = main_mod.open_store(db)
store.set_client_state("enrollment", "dev-stub")
consent_gate.record(store)
store.close()

forbidden = sys.argv[3].split(",")
report = {"reached_shell": False, "loaded_before_shell": None, "ui_children": []}

# Never start any child process from this child. Under 4.0a a mutation made the real agent
# spawn a re-consent window outside this isolation, and a person wrote the real HKCU Run value
# through it (2026-10-11, .claude/phase4/STAGE_LOG.md). Stage 4.1 retired those spawners; this
# guard now refuses ANY subprocess start, from any module, and records it.
import subprocess as _subprocess

def _refuse_ui_child(*args, **kwargs):
    report["ui_children"].append(repr(args[:1]))
    raise RuntimeError("test child refused to start a process")

_subprocess.Popen = _refuse_ui_child

# Phase 4 Stage 4.1: the agent's UI is the one window. The probe point is the moment main hands
# over to the window shell: every gate before it (lock, DPI, install id, store, consent) must have
# run without the UI toolkit.
class ShellProbe:
    def __init__(self, **kwargs):
        report["reached_shell"] = True
        report["loaded_before_shell"] = sorted(m for m in forbidden if m in sys.modules)

    def run(self):
        return 0

main_mod.AppShell = ShellProbe
sys.argv = ["GuardianX.exe"]
report["exit_code"] = main_mod.main()
print("NEWA3_REPORT " + json.dumps(report))
"""


def _run_child(tmp_path):
    home = tmp_path / "child_home"
    (home / ".guardianx").mkdir(parents=True)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", _CHILD, str(REPO_ROOT), str(home),
         ",".join(FORBIDDEN_BEFORE_SHELL)],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(tmp_path),
        env={**_minimal_env(), "HOME": str(home), "USERPROFILE": str(home)},
    )
    lines = [line for line in proc.stdout.splitlines() if line.startswith("NEWA3_REPORT ")]
    assert proc.returncode == 0 and lines, (
        f"child failed (rc={proc.returncode})\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )
    return json.loads(lines[-1][len("NEWA3_REPORT "):])


# The child needs SystemRoot and friends to start on Windows, and APPDATA to find the
# per-user site-packages that pynput is installed in. Everything else from the parent
# (PYTHONPATH and the like) is left out on purpose; the working directory is scratch.
def _minimal_env():
    import os

    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "APPDATA",
            "LOCALAPPDATA")
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


# Stage 4.1 (ledgered): renamed from ..._reaches_the_tray_... — the hand-over point is the window shell.
def test_enrolled_startup_reaches_the_window_shell_without_loading_the_ui_toolkit(tmp_path):
    report = _run_child(tmp_path)
    assert report["ui_children"] == [], f"start-up tried to open {report['ui_children']}"
    assert report["reached_shell"], "start-up did not reach the window shell"
    assert report["exit_code"] == 0
    assert report["loaded_before_shell"] == [], (
        "UI toolkit modules were imported on the enrolled start-up path before the "
        f"window shell was constructed: {report['loaded_before_shell']} (NEW-A3)"
    )


# --- Stage 4.0a plan amendment (user decision 2026-10-11): CONSENT_VERSION ------------
#
# Executing the test above showed that `main.py` was not the only route: `run()` calls
# `consent_gate.evaluate()`, which imported the consent *screen*
# (`ui/onboarding/consent.py`, which imports tkinter and PIL.ImageTk) only to read
# `CONSENT_VERSION`. The amendment defines the constant in `consent_gate.py`, the module
# that decides agreement validity, and the screen imports it from there. These tests
# state that requirement; the expected value is the one the screen declared before the
# move (`ui/onboarding/consent.py:23`, "2026-09-15.v3") and must not change, because a
# different value would invalidate every stored agreement and re-ask every participant.

# Dated note 2026-10-15 (Phase 5 A1): the value is now "2026-10-15.v4". The agreement text was corrected and the
# version increased under AG-5 by the user's authorisation (UX_DECISIONS_AND_GAPS.md r6.13). This test still pins
# the value, so any further change has to be deliberate, and still proves the single definition.
# Dated note 2026-10-21 (security remediation, AG-5): "2026-10-21.v5" -- the agreement text changed (N1, N8, N10,
# N12, N16; agreement_draft.py history). Still pinned here so any further change has to be deliberate.
# 2026-10-21 (v6): N4/N6/N1/N10 text changes (O-1, O-5, O-7).
# Dated note 2026-10-23 (owner directive R2, AG-5): "2026-10-23.v7" -- the recovery questions are asked again, so the
# sentence listing what setup asks for changed. Still pinned here so any further change has to be deliberate.
EXPECTED_CONSENT_VERSION = "2026-10-23.v7"


def test_consent_version_is_defined_by_the_consent_gate_with_its_existing_value():
    from agent.src import consent_gate

    assert consent_gate.CONSENT_VERSION == EXPECTED_CONSENT_VERSION


def test_the_consent_screen_uses_the_consent_gate_constant_rather_than_its_own():
    from agent.src import consent_gate
    from agent.src.ui.onboarding import consent, flow, reconsent, review

    # One definition: the screen, the wizard, re-consent and review all read the
    # gate's value, so they cannot drift apart from what evaluate() expects.
    assert consent.CONSENT_VERSION is consent_gate.CONSENT_VERSION
    assert flow.CONSENT_VERSION is consent_gate.CONSENT_VERSION
    assert reconsent.CONSENT_VERSION is consent_gate.CONSENT_VERSION
    assert review.CONSENT_VERSION is consent_gate.CONSENT_VERSION


def test_default_record_and_evaluate_use_the_gate_constant(tmp_path):
    from agent.src import consent_gate
    from agent.src.buffer.sqlite_store import SqliteEpochStore

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        consent_gate.record(store, install_id="INSTALL-A")
        assert store.get_client_state(consent_gate.CONSENT_VERSION_KEY) == EXPECTED_CONSENT_VERSION
        assert consent_gate.evaluate(store, current_install_id="INSTALL-A") == consent_gate.VALID
        # A stored version other than the expected one is still refused.
        store.set_client_state(consent_gate.CONSENT_VERSION_KEY, "2026-09-15.v2")
        assert consent_gate.evaluate(store, current_install_id="INSTALL-A") == consent_gate.VERSION_CHANGED
    finally:
        store.close()


_GATE_CHILD = r"""
import sys
sys.path.insert(0, sys.argv[1])
order = sys.argv[2]
if order == "screen_first":
    import agent.src.ui.onboarding.consent as screen
    import agent.src.consent_gate as gate
    assert screen.CONSENT_VERSION is gate.CONSENT_VERSION
    print("GATE_CHILD ok")
else:
    import agent.src.consent_gate as gate
    from agent.src.buffer.sqlite_store import SqliteEpochStore
    store = SqliteEpochStore(sys.argv[3])
    gate.record(store, install_id="INSTALL-A")
    status = gate.evaluate(store, current_install_id="INSTALL-A")
    store.close()
    loaded = sorted(m for m in ("agent.src.ui.onboarding.consent", "tkinter", "_tkinter",
                                "PIL.ImageTk") if m in sys.modules)
    print("GATE_CHILD", status, ",".join(loaded) or "-")
"""


def _run_gate_child(tmp_path, order):
    proc = subprocess.run(
        [sys.executable, "-B", "-c", _GATE_CHILD, str(REPO_ROOT), order,
         str(tmp_path / "gate.sqlite")],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(tmp_path),
        env={**_minimal_env(), "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)},
    )
    lines = [line for line in proc.stdout.splitlines() if line.startswith("GATE_CHILD ")]
    assert proc.returncode == 0 and lines, (
        f"child failed (rc={proc.returncode})\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )
    return lines[-1].split()[1:]


def test_recording_and_evaluating_consent_does_not_import_the_consent_screen(tmp_path):
    status, loaded = _run_gate_child(tmp_path, "gate_only")
    assert status == "valid"
    assert loaded == "-", f"the consent gate loaded UI modules: {loaded}"


def test_importing_the_consent_screen_first_has_no_import_cycle(tmp_path):
    assert _run_gate_child(tmp_path, "screen_first") == ["ok"]


# --- Review finding F1 (2026-10-11): the four forwarding names in main.py -------------
#
# Deferring the imports moved the four UI entry points from import-time checking to code
# that runs only when called, and every other test substitutes these names. These tests
# execute each forwarder against its real source module, so a wrong module path, a wrong
# name, dropped arguments or a missing return fail here rather than only in production
# (where main() would catch the error and the agent would never reach its tray).

import pytest  # noqa: E402

FORWARDERS = (
    ("run_onboarding", "agent.src.ui.onboarding.flow", "run_onboarding"),
    ("run_reconsent", "agent.src.ui.onboarding.reconsent", "run_reconsent"),
    # ("SettingsDialog", ...) removed in Stage 4.4 with the legacy dialog: no such forwarder exists
    # any more (test_stage44_settings.py::test_the_legacy_settings_dialog_module_is_retired).
    ("TrayApp", "agent.src.ui.tray", "TrayApp"),
    ("AppShell", "agent.src.app.shell", "AppShell"),   # Stage 4.1
)


@pytest.mark.parametrize("name, module_path, attr", FORWARDERS)
def test_each_forwarder_calls_its_real_target_with_the_same_arguments(
    monkeypatch, name, module_path, attr
):
    import importlib

    import agent.src.main as main_mod

    target_module = importlib.import_module(module_path)
    assert callable(getattr(target_module, attr)), f"{module_path}.{attr} does not exist"
    calls = []
    sentinel = object()

    def recorder(*args, **kwargs):
        calls.append((args, kwargs))
        return sentinel

    monkeypatch.setattr(target_module, attr, recorder)
    forwarder = getattr(main_mod, name)
    if name == "AppShell":
        # conftest's safety net replaces main.AppShell in every test; exercise the real forwarder.
        from agent.tests.conftest import RecordingShell
        forwarder = RecordingShell.real_forwarder
    result = forwarder(1, "two", store="the-store", on_close=None)
    assert result is sentinel
    assert calls == [((1, "two"), {"store": "the-store", "on_close": None})]
