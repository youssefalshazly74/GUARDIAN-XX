"""Pytest configuration and isolation fixtures (Build Spec §01)."""

import os
import sys

# Security remediation 2026-10-21 (N2, P08/P14): the project-root .env holds live
# server secrets. No test may read it, and nothing a test imports may read it
# either. This audit hook is installed before any agent module is imported and
# refuses every open of that one path for the life of the test process, so a
# regression fails loudly instead of loading the secrets into memory.
_REAL_DOTENV = os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env")))


def _refuse_real_dotenv(event, args):
    if event != "open" or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    try:
        opened = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
    except (TypeError, ValueError):
        return
    if opened == _REAL_DOTENV:
        raise PermissionError("a test tried to open the project-root .env (N2): refused")


sys.addaudithook(_refuse_real_dotenv)

from pathlib import Path  # noqa: E402
import uuid  # noqa: E402

import pytest  # noqa: E402

from agent.src import consent_gate  # noqa: E402
from agent.src.platform import autostart, single_instance  # noqa: E402
from agent.src.ui import notify  # noqa: E402


# Puts a buffer into the state a participant who finished setup is in.
# Takes the store and optionally the consent version and installation id; returns
# nothing.
#
# Since 2026-10-08 (NEW-A5, decisions D8/D9) "set up" is not the same as "enrolled".
# Collection is gated on a stored consent fact that still matches this build's
# CONSENT_VERSION and this installation, because `enrollment` survives an uninstall and
# a reinstalled agent used to collect under a consent nobody had given it. Review ->
# Confirm writes both, so a test that means "ready to collect" must write both too;
# a test about the gate itself writes only what it is testing (test_consent_gate.py).
def mark_enrolled(store, version=None, install_id=consent_gate._UNSET):
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, version=version, install_id=install_id)


# Waits for every collector hook-failure shutdown thread (collector.py names it). Takes a timeout in
# seconds per thread; returns the names of those still alive afterwards (empty when all finished).
def join_hook_failure_threads(timeout=10):
    import threading

    stragglers = [t for t in threading.enumerate() if t.name == "hook-failure-shutdown"]
    for t in stragglers:
        t.join(timeout=timeout)
    return [t.name for t in stragglers if t.is_alive()]


@pytest.fixture(autouse=True)
def isolate_test_home(tmp_path, monkeypatch):
    """Autouse fixture isolating test home directory and notify log path.

    Ensures zero test execution touches the real participant or developer
    ~/.guardianx, HKCU or user profile.
    """
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    fake_gx = fake_home / ".guardianx"
    fake_gx.mkdir(parents=True, exist_ok=True)
    fake_log = fake_gx / "agent.log"

    monkeypatch.setattr(notify, "LOG_PATH", fake_log)
    monkeypatch.setattr(notify, "_message_box", lambda *args, **kwargs: None)
    # N1 (2026-10-21): an in-app withdrawal suspends the file log for the rest of the process; never across tests.
    monkeypatch.setitem(notify._file_log_suspended, "on", False)
    # 2026-10-21 (P12 support file): no test may open a real, blocking Windows file dialog on the developer's desktop.
    # Every one behaves as if the participant pressed Cancel unless a test supplies its own chooser.
    import tkinter.filedialog as _filedialog

    monkeypatch.setattr(_filedialog, "asksaveasfilename", lambda *a, **k: "")
    monkeypatch.setattr(_filedialog, "askopenfilename", lambda *a, **k: "")
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    # The registry accessor is redirected for EVERY test, not only the tests
    # that remember to do it themselves. A test that reaches Review's confirm
    # without setting an override would otherwise write a real GuardianX value
    # into the developer's own HKCU Run key and start the agent at every login.
    # Tests that need to inspect the registry still install their own dict; this
    # only guarantees the real one is never the fallback.
    autostart.set_registry_override({})

    # The same principle for the single-instance locks (OI-02): every test gets
    # names of its own, never the real ones. The agent holds its lock for the
    # life of the process, so a test calling main() with the real name would
    # make every later test in the run look like a second instance — and would
    # collide with a real GuardianX running on the developer's machine. Any
    # handle a test acquired is released afterwards.
    suffix = uuid.uuid4().hex
    monkeypatch.setattr(single_instance, "AGENT_MUTEX_NAME", f"GuardianX_Agent_test_{suffix}")
    monkeypatch.setattr(
        single_instance, "SETTINGS_MUTEX_NAME", f"GuardianX_Settings_test_{suffix}"
    )
    monkeypatch.setattr(
        single_instance, "ONBOARDING_MUTEX_NAME", f"GuardianX_Onboarding_test_{suffix}"
    )
    held_before = list(single_instance._held)

    yield fake_home

    # Stage 4.6 hygiene (4.2/4.3 review F11): a collector hook-failure shutdown runs on its own daemon
    # thread. Wait for it HERE, while the log and the message box above are still redirected (this
    # teardown runs before monkeypatch's), so it can never write into a later test, the real profile,
    # or show a real box. One that will not finish fails this test rather than leaking.
    try:
        alive = join_hook_failure_threads()
        assert not alive, f"a hook-failure shutdown thread outlived its test: {alive}"
    finally:
        # R1-F7: the clean-up runs even when the assertion above fails.
        autostart.set_registry_override(None)
        for handle in list(single_instance._held):
            if handle not in held_before:
                single_instance.release(handle)
        # Phase 5 hygiene (QA_LOG H-1): collect cyclic garbage HERE, on the main thread. A Tk variable left
        # in a cycle by an earlier test is otherwise finalised by whichever thread happens to trigger the
        # collector (a collector sampler thread in a later test), and tkinter's Variable.__del__ then raises
        # "main thread is not in main loop" -> PytestUnraisableExceptionWarning. The set of tests that
        # triggered it changed with unrelated allocations (0 warnings at 1548 tests, 3 at 1651), so it is a
        # timing flake, not a defect of any one test.
        import gc
        gc.collect()


@pytest.fixture(scope="session")
def tk_root():
    import os
    import tkinter as tk

    os.environ["TCL_LIBRARY"] = r"C:\Python314\tcl\tcl8.6"
    os.environ["TK_LIBRARY"] = r"C:\Python314\tcl\tk8.6"

    root = tk.Tk()
    root.withdraw()
    yield root
    try:
        root.update()
        root.destroy()
    except Exception:
        pass


class RecordingShell:
    """Windowless stand-in for the Stage 4.1 window shell in tests that drive `main.main()`.

    It records what main handed over and decides the route with the REAL launch router, so a test
    can assert which screen a launch would show. It never creates a window, a tray or a thread:
    the shell's own behaviour (authorize_home, the tray, hiding, quitting, activation) is pinned
    against the real AppShell in test_app_shell.py. A test that needs more sets
    `RecordingShell.on_run` (called with the instance; its return value is the exit code).
    """

    instances = []
    on_run = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.route = None
        RecordingShell.instances.append(self)

    def run(self):
        from agent.src.app import facts, router

        f = facts.read_facts(self.kwargs["store"], self.kwargs["install_id"])
        self.route = router.route_launch(f, autostart.effective_autostart_state)
        # Deliberately NOT logging the route: the real shell does, and a test that checks that
        # line must drive the real shell (headless_real_shell below), or a regression hides here.
        if RecordingShell.on_run is not None:
            return RecordingShell.on_run(self)
        return 0


@pytest.fixture(autouse=True)
def no_real_window_in_main_tests(monkeypatch):
    """Phase 4 Stage 4.1 safety net: no test that drives main.main() may open a real window or tray.

    Added after a run put real GuardianX windows on the developer's screen (2026-10-12). Tests that
    want a different stand-in patch `main.AppShell` themselves; the real shell is tested headless
    (display=False) in test_app_shell.py.
    """
    import agent.src.main as main_mod

    # N4 (2026-10-21): the tests written against the plaintext buffer file run with sealing off; the sealed path has
    # its own tests (test_n4_sealed_store.py), which turn it back on explicitly.
    monkeypatch.setattr(main_mod, "SEAL_BUFFER", False)
    RecordingShell.instances = []
    RecordingShell.on_run = None
    RecordingShell.real_forwarder = main_mod.AppShell   # for the forwarder test only
    monkeypatch.setattr(main_mod, "AppShell", RecordingShell)
    yield
    RecordingShell.instances = []
    RecordingShell.on_run = None


class InertTray:
    """A tray stand-in for the real headless shell: no icon, no thread."""

    def __init__(self, session, **kwargs):
        self.session = session
        self.kwargs = kwargs

    def run_detached(self):
        pass

    def stop(self):
        pass

    def notify(self, title, message):
        pass

    def session_state(self):
        from agent.src import session_controller

        return session_controller.IDLE

    def is_session_active(self):
        return False

    def quit_now(self):
        self.kwargs["on_quit"]()


def headless_real_shell(tk_root, tray_factory=InertTray):
    """A main.AppShell replacement that builds the REAL shell, headless (display=False), on the run's
    shared Tk interpreter, with a stand-in tray, and closes it as soon as it is shown."""
    import tkinter as tk

    from agent.src.app.shell import AppShell

    def factory(**kwargs):
        kwargs["tray_factory"] = tray_factory
        return AppShell(**kwargs, tk_factory=lambda: tk.Toplevel(tk_root), display=False,
                        on_ready=lambda shell: shell.root.after(30, shell.exit))

    return factory
