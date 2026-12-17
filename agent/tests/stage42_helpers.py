"""Shared fakes for the Stage 4.2 / 4.3 tests (not a test module).

- FailingStore: a real store whose writes of chosen keys fail (`raise`, silently `drop`, or land a
  `partial` different value), so "saved means read back" can be exercised for every fact.
- CountingClient: the real development stub, counting calls and recording whether P1 was present
  at the moment of the call.
- SyncWorker: runs a worker job at once, so a flow's outcome is visible synchronously.
- FakeTray / Harness: the REAL AppShell, headless (display=False) on the shared Tk interpreter, with a
  stand-in tray; a Map of any window fails the test (no window may appear on the screen).
"""

import threading
import tkinter as tk
import uuid

from agent.src import session_controller as sc
from agent.src.app import facts as F
from agent.src.app.geometry import Scale
from agent.src.app.shell import AppShell
from agent.src.platform import autostart
from agent.src.sync import enroll_client

INSTALL = "INSTALL-A"
DEVICE = "DEVICE-1"


class FailingStore:
    def __init__(self, store, fail=None, mode="raise", fail_values=None):
        self._s = store
        self.fail = dict.fromkeys(fail or (), None)   # key -> remaining failures (None = always)
        self.mode = mode
        self.fail_values = fail_values
        self.writes = []

    def set_client_state(self, key, value):
        self.writes.append((key, value))
        if key in self.fail and (self.fail_values is None or value in self.fail_values):
            remaining = self.fail[key]
            if remaining is None or remaining > 0:
                if remaining is not None:
                    self.fail[key] = remaining - 1
                if self.mode == "raise":
                    raise OSError("disk I/O error")
                if self.mode == "partial":
                    self._s.set_client_state(key, "x" + str(value))
                return None
        return self._s.set_client_state(key, value)

    def __getattr__(self, name):
        return getattr(self._s, name)


class CountingClient(enroll_client.DevStubEnrollmentClient):
    def __init__(self, store=None, fail=False):
        self.calls = []
        self.p1_at_call = []
        self._store = store
        self._fail = fail

    def enroll(self, payload):
        self.calls.append(dict(payload))
        if self._store is not None:
            self.p1_at_call.append(self._store.get_client_state(F.ENROLLMENT_ATTEMPT_KEY))
        if self._fail:
            raise RuntimeError("stub refused")
        return super().enroll(payload)


class SyncWorker:
    busy = False

    def __init__(self):
        self.jobs = 0

    def submit(self, job, on_done):
        self.jobs += 1
        try:
            result, error = job(), None
        except BaseException as exc:  # noqa: BLE001 - delivered like the real worker
            result, error = None, exc
        on_done(result, error)
        return True


class FakeSession:
    def __init__(self):
        self.start_calls = 0

    def start(self):
        self.start_calls += 1

    def is_running(self):
        return False

    def set_session_id(self, sid):
        pass


class FakeTray:
    instances = []

    def __init__(self, session, **kwargs):
        self.session = session
        self.kwargs = kwargs
        self.notifications = []
        self.state = sc.IDLE
        self.active = False
        self.stopped = False
        FakeTray.instances.append(self)

    def run_detached(self):
        pass

    def stop(self):
        self.stopped = True

    def notify(self, title, message):
        self.notifications.append((title, message))

    def session_state(self):
        return self.state

    def is_session_active(self):
        return self.active

    def quit_now(self):
        self.kwargs["on_quit"]()

    # 2026-10-21 (O-5): the real TrayApp's stop before an in-app withdrawal or an uninstall; recorded here.
    def stop_measuring(self):
        self.measuring_stopped = True
        self.active = False


class Harness:
    """Launches the real shell headless: build the window, then the one launch-router run."""

    def __init__(self, tk_root, store, windows=None, client=None, sync=True, launch=True, stale_sessions=0,
                 scale=None):
        FakeTray.instances = []
        self.sessions = []
        self.mapped = []

        def session_factory():
            self.sessions.append(FakeSession())
            return self.sessions[-1]

        self.shell = AppShell(store=store, install_id=INSTALL, session_factory=session_factory, device_id=DEVICE,
                              tray_factory=FakeTray,
                              windows_state=windows or autostart.effective_autostart_state,
                              mutex_name="GuardianX_TEST_s42_" + uuid.uuid4().hex,
                              tk_factory=lambda: tk.Toplevel(tk_root), work_area=(0, 0, 1600, 1000),
                              scale=scale or Scale(96), display=False, enroll_client=client,
                              stale_sessions=stale_sessions)
        s = self.shell
        s._tk_thread = threading.get_ident()
        s._build_root()
        s.root.bind_all("<Map>", lambda e: isinstance(e.widget, (tk.Tk, tk.Toplevel)) and self.mapped.append(
            str(e.widget)), add="+")
        if sync:
            s.worker = SyncWorker()
        if launch:
            s._launch()

    @property
    def flow(self):
        return self.shell.flow

    @property
    def page(self):
        return self.shell.flow.page if self.shell.flow is not None else None

    @property
    def tray(self):
        return FakeTray.instances[-1] if FakeTray.instances else None

    def close(self):
        s = self.shell
        try:
            s.root.unbind_all("<Map>")
        except tk.TclError:
            pass
        if not s.exited:
            s.exit()
        s._shutdown()
        assert self.mapped == [], f"a window was shown on screen during a test: {self.mapped}"


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def texts(widget):
    """Every visible text in a widget tree (labels, buttons' accessible names)."""
    out = []
    for w in walk(widget):
        for attr in ("accessible_name",):
            if hasattr(w, attr) and isinstance(getattr(w, attr), str):
                out.append(getattr(w, attr))
        try:
            t = w.cget("text")
        except (tk.TclError, AttributeError):
            t = None
        if isinstance(t, str) and t:
            out.append(t.replace("\u00a0", " "))          # a non-breaking space is the space it stands for (wording is unchanged)
    return out


# ---------------------------------------------------------------------- Stage 4.3: a real controller
class FakeCollector:
    """Stands in for CollectorSession under the REAL SessionController (no hooks, no threads)."""

    def __init__(self):
        self.running = False
        self.sid = "S-0"
        self.start_calls = 0
        self.gate = None             # a threading.Event the next start() waits on, if set

    def start(self):
        if self.gate is not None:
            self.gate.wait(5)
        self.start_calls += 1
        self.running = True

    def stop(self):
        self.running = False

    def quiesce(self):
        self.running = False

    def is_running(self):
        return self.running

    def set_session_id(self, sid):
        self.sid = sid

    def session_id(self):
        return self.sid

    def epochs_written(self):
        return 0


def controller_tray_factory():
    """A real TrayApp (so the real SessionController and its kwargs) that never shows an icon."""
    from agent.src.ui.tray import TrayApp

    class QuietTray(TrayApp):
        instances = []

        def __init__(self, session, **kwargs):
            self.kwargs = kwargs
            self.notifications = []
            self.stopped = False
            super().__init__(session, **kwargs)
            QuietTray.instances.append(self)

        def run_detached(self):
            pass

        def stop(self):
            self.stopped = True

        def notify(self, title, message):
            self.notifications.append((title, message))

    return QuietTray


class ControllerHarness(Harness):
    def __init__(self, tk_root, store, **kw):
        self.collectors = []
        self.tray_cls = controller_tray_factory()
        super().__init__(tk_root, store, launch=False, **kw)
        s = self.shell
        s.tray_factory = self.tray_cls

        def factory():
            self.collectors.append(FakeCollector())
            return self.collectors[-1]

        s.session_factory = factory
        s._launch()

    @property
    def tray(self):
        return self.shell.tray

    @property
    def controller(self):
        return self.shell.tray.controller

    @property
    def home(self):
        return self.shell.app_pages.get("home")
