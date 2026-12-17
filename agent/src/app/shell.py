"""The single-window application shell (Phase 4 Stage 4.1).

`.claude/phase3/UX_INTERACTION_MODEL.md` §1–§6 and `UX_USER_JOURNEYS.md` §2.3–§2.4:
- one Tk root on the main thread; one window hosting SETUP (setup, re-consent, recovery) or APP
  (Home, Settings, About);
- the launch router runs ONCE per launch; it never runs after an action inside a flow;
- `authorize_home()` re-reads the stored facts and is the ONLY code that builds the APP host or
  creates the tray. A refusal shows the router's screen, is logged, and is not retried;
- the tray is detached and exists only once the APP host has been shown, so during setup there is
  no second route to Start session (SP-5);
- X in SETUP exits (nothing is measured then); X or Esc on an APP page hides the window and the
  session is untouched (REQ-HD), with a Windows notification;
- nothing here ever starts a session (SI-4), and the collector object itself is built only when
  Home is authorized.

Threads: only the Tk thread touches Tk. The tray thread, the worker and the activation listener post
callables to `self.ui` (a UiQueue drained by a `root.after` pump).
"""

import threading
import traceback

from ..platform import autostart, single_instance
from ..ui import notify
from . import router
from .activation import ActivationListener, read_qpc
from .facts import read_facts
from .geometry import Scale, initial_geometry, read_work_area
from .runtime import UiQueue, Worker

POLL_MS = 100

# OS-1a / OS-1b / OS-1c (gallery app.html), REQ-HD.
# Design system §8: below this window width (logical px) the rail becomes a 48 px top bar (F11).
COMPACT_BELOW = 760

HIDE_NOTICES = {
    "measuring": ("GuardianX is still measuring",
                  "The window is hidden, but your session is still running. Open GuardianX from the "
                  "Start menu or the arrow next to the clock to pause or end it."),
    "paused": ("Your session is paused",
               "The window is hidden. Nothing is being recorded, and your session is still open. "
               "Open GuardianX to resume or end it."),
    "idle": ("GuardianX is still running",
             "Nothing is being measured. Open it again from the Start menu or the arrow next to the clock."),
}
# DL-2 (UXD-6, REQ-HD).
QUIT_TITLE = "Quit GuardianX?"
QUIT_BODY = ("This ends your session and stops measuring. GuardianX won’t measure again until you open "
             "it and start a new session.")
# 2026-10-21 (owner decision O-5; N1 withdrawal, P15 uninstall). The wording is a draft awaiting the study team (C14).
WITHDRAW_TITLE = "Withdraw and delete your data?"
WITHDRAW_BODY = ("GuardianX will stop measuring and delete everything it saved on this computer: the summaries, "
                 "their backups, the log and the key that protects them. Then it closes. This can’t be undone.")
WITHDRAW_DONE = ("Your GuardianX data on this computer has been deleted and GuardianX will now close. To remove the "
                 "program too, uninstall it from Windows Settings › Apps.")
WITHDRAW_FAILED = ("GuardianX couldn’t delete all of its data. It has stopped measuring and will now close. "
                   "Start GuardianX again to finish deleting it; if that does not work, please contact the Tech "
                   "Support Team.")
UNINSTALL_TITLE = "Uninstall GuardianX?"
UNINSTALL_BODY = ("GuardianX will stop measuring, close, and open its uninstaller. The uninstaller asks whether to "
                  "delete your saved data too.")
WINDOW_ERROR = ("GuardianX hit a problem in its window. Nothing about your session has changed.\n\n"
                "If this keeps happening, contact the Tech Support Team.")


class AppShell:
    def __init__(self, *, store, install_id, session_factory, device_id, tray_factory,
                 windows_state=autostart.effective_autostart_state,
                 mutex_name=None, tk_factory=None, work_area=None, scale=None,
                 open_mail=None, clipboard=None, poll_ms=POLL_MS, on_ready=None, display=True,
                 enroll_client=None, stale_sessions=0):
        self.store = store
        self.install_id = install_id
        # The collector is constructed only when Home is authorized (with the tray): during setup,
        # re-consent or recovery no collector object exists at all (Agent Briefing §4).
        self.session_factory = session_factory
        self.session = None
        self.session_builds = 0
        self.device_id = device_id
        self.tray_factory = tray_factory
        self.windows_state = windows_state
        self.mutex_name = mutex_name or single_instance.AGENT_MUTEX_NAME
        self._tk_factory = tk_factory
        self._work_area = work_area
        self._scale = scale
        self._open_mail = open_mail
        self._clipboard = clipboard
        # Tests pass display=False: the window and its dialogs are never mapped on the screen.
        self.display = display
        self._poll_ms = poll_ms
        self._on_ready = on_ready
        # The development stub unless a test injects a fake (UXD-30: no client that contacts a server).
        self._enroll_client = enroll_client
        # Stage 4.3: how many stale sessions main.py closed at start-up (UXD-21, C18), shown once on
        # Home; notices the participant closed this run (§2.10); the Home action running.
        self.stale_sessions = stale_sessions
        self.stale_banner_shown = False
        self.dismissed_notices = set()
        self.home_action = None
        # Observable for tests and the stage log (never used to make decisions).
        self.router_calls = 0
        self.app_host_builds = 0
        self.tray_builds = 0
        self.route = None
        self.mode = None            # "setup" or "app"
        self.page = None
        self.root = None
        self.design = None
        self.tray = None
        self.app_host = None
        self.setup_host = None
        # Stage 4.5 (F11, design system §8): below 760 px the rail becomes a 48 px top bar. The bars and dev
        # strips of the current hosts, packed only in the compact layout.
        self.compact = False
        self.app_rail = self.app_top = self.app_dev_strip = self.app_main = None
        self.setup_rail = self.setup_top = self.setup_dev_strip = self.setup_main = None
        self.flow = None            # the SETUP flow host (setup, recovery, re-consent, SI-F), Stage 4.2
        self.enrollment = None      # the EnrollmentController (Stage 4.2), built with the first flow
        self.hidden = False
        self.exited = False
        self._idle_notice_shown = False
        self._activation_pending = False
        self._after_ids = []
        self._tk_thread = None
        self._interp = None
        self._previous_report = None
        self.ui = UiQueue(report=self._report_exception)
        self.worker = Worker(self.ui)
        self._listener = None

    # ------------------------------------------------------------------ lifecycle
    def run(self):
        self._tk_thread = threading.get_ident()
        # Everything from building the window to the end of the loop is covered: a failure after
        # the tray exists must still stop it, or its non-daemon thread keeps the process (and the
        # agent lock) alive with nothing on screen (4.1 review F1; SI-11 "fatal box and exit").
        try:
            self._build_root()
            self._start_listener()
            self._launch()
            self._after(self._poll_ms, self._pump)
            if self._on_ready is not None:
                self._after(0, self._on_ready, self)
            self.root.mainloop()
        finally:
            self._shutdown()
        return 0

    # The one launch-router run of this launch (journeys §2.3): its route's first screen, or Home
    # through authorize_home().
    def _launch(self):
        facts = read_facts(self.store, self.install_id)
        self.router_calls += 1
        self.route = router.route_launch(facts, self.windows_state)
        notify.log(f"lifecycle: launch route {self.route}")
        if self.route == router.R5_HOME:
            self.authorize_home("launch")
        else:
            self.show_setup(self.route)

    # Every method that touches Tk calls this first: a call from the tray, worker or listener
    # thread fails at once, loudly, instead of corrupting Tk or hanging (4.1 review F2).
    def _require_tk_thread(self, what):
        if self._tk_thread is not None and threading.get_ident() != self._tk_thread:
            notify.log(f"window error: {what} was called off the Tk thread")
            raise RuntimeError(f"{what} must run on the Tk thread; post it to shell.ui instead")

    def _build_root(self):
        import tkinter as tk

        from ..ui.design import tokens as T
        from ..ui.design.brand import mark_photo
        from ..ui.design.widgets import Design

        root = (self._tk_factory or tk.Tk)()
        root.withdraw()
        self.root = root
        scale = self._scale or Scale.from_root(root)
        self.design = Design(root, scale)
        self.design.display = self.display
        root.title("GuardianX")
        root.configure(bg=T.BG_WINDOW)
        self._icons = (mark_photo(root, scale.px(32)), mark_photo(root, scale.px(16)))
        root.iconphoto(True, *self._icons)
        area = self._work_area or read_work_area() or (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        g = initial_geometry(scale, area)
        root.geometry(g.tk_geometry())
        root.minsize(g.min_width, g.min_height)
        self.compact = g.width < scale.px(COMPACT_BELOW)
        root.bind("<Configure>", self._on_root_configure, add="+")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        # Callback errors are reported by the interpreter's Tk object (the window itself in
        # production); the previous handler is restored when the shell ends.
        self._interp = root._root()
        self._previous_report = self._interp.report_callback_exception
        self._interp.report_callback_exception = self._tk_exception
        root.bind("<Map>", self._on_map, add="+")
        # Focus rings become visible on the first keyboard navigation (design system §6).
        for seq in ("<KeyPress-Tab>", "<Shift-KeyPress-Tab>", "<KeyPress-Up>", "<KeyPress-Down>",
                    "<KeyPress-Left>", "<KeyPress-Right>"):
            root.bind(seq, self.design.show_focus_rings, add="+")
        # Bound on the window, not globally: keys typed in a dialog stay with the dialog.
        root.bind("<Escape>", self._on_escape, add="+")
        root.bind("<Return>", self._on_return, add="+")
        for key, page in (("h", "home"), ("s", "settings"), ("a", "about")):
            root.bind(f"<Alt-{key}>", lambda e, p=page: self._alt_nav(p), add="+")

    def _start_listener(self):
        try:
            self._listener = ActivationListener(self.mutex_name, lambda: self.ui.post(self.activate))
            self._listener.start()
        except OSError as exc:
            # A second launch then falls back to the "already running" message (main.py).
            notify.log(f"activation listener could not start: {type(exc).__name__}: {exc}")
            self._listener = None

    def _after(self, ms, fn, *args):
        after_id = self.root.after(ms, fn, *args)
        self._after_ids.append(after_id)
        if len(self._after_ids) > 64:
            del self._after_ids[:32]
        return after_id

    def _pump(self):
        self.ui.drain()
        if not self.exited:
            self._after(self._poll_ms, self._pump)

    def _shutdown(self):
        if self.root is not None and not self.exited:
            self.exit()
        if self._interp is not None:
            self._interp.report_callback_exception = self._previous_report
        # The tray first, each step in its own guard: its thread is the one that can keep the
        # process alive, so nothing else may stand in its way (4.1 review round 2 note).
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception as exc:  # noqa: BLE001 - logged; shutdown continues
                notify.log(f"while closing, stopping the tray icon failed: {type(exc).__name__}: {exc}")
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception as exc:  # noqa: BLE001 - logged; shutdown continues
                notify.log(f"while closing, stopping the activation listener failed: {type(exc).__name__}: {exc}")

    def exit(self):
        """Ends the Tk main loop on the Tk thread. Idempotent."""
        if self.exited:
            return
        self._require_tk_thread("exit")
        self.exited = True
        notify.log("lifecycle: window closed; GuardianX is exiting")
        try:
            # Cancel the shell's pending `after` callbacks first: one firing after destroy() would
            # run against a deleted interpreter command (found by a repeat-create probe, 2026-10-12).
            for after_id in self._after_ids:
                self.root.after_cancel(after_id)
            self.root.quit()
            self.root.destroy()
        except Exception as exc:  # noqa: BLE001 - the window may already be gone (Windows shutdown)
            notify.log(f"while closing the window: {type(exc).__name__}: {exc}")

    # ------------------------------------------------------------------ hosts
    def show_setup(self, route):
        """Shows the first SETUP page for a launch-router route (journeys §2.3). Returns True when shown.

        Leaving Home for setup (H-4's action, or a refusal) first stops the tray and tears down the
        APP host (4.1 review F14, SP-5): during setup no second route to Start session may exist.
        """
        self._require_tk_thread("show_setup")
        if self.mode == "app" and not self._leave_app_for_setup(route):
            return False
        from .setup_flow import SetupFlow

        if self.flow is None:
            self.flow = SetupFlow(self)
        self.flow.start(route)
        return True

    def _leave_app_for_setup(self, route):
        # An open session is never ended silently (journeys §2.4; F14): Home stays, and says why.
        if self.tray is not None and self.tray.is_session_active():
            notify.log(f"lifecycle: setup ({route}) not opened: a session is still open")
            if self.app_host is not None:
                page = self.app_pages.get("home")
                if page is not None and hasattr(page, "show_session_still_open"):
                    page.show_session_still_open()
            return False
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception as exc:  # noqa: BLE001 - logged; the tray is dropped either way
                notify.log(f"while leaving Home, stopping the tray icon failed: {type(exc).__name__}: {exc}")
            self.tray = None
            notify.log("lifecycle: tray stopped (leaving Home for setup)")
        self._clear_hosts()
        # No collector object exists during setup (Agent Briefing §4); Home builds a new one.
        self.session = None
        self.mode = None
        return True

    def reroute(self, caller):
        """Re-runs the launch router (the defensive H-4 action, or `already_enrolled`) and shows its
        screen; R5 goes through authorize_home(). Never called after an in-flow action."""
        self._require_tk_thread("reroute")
        facts = read_facts(self.store, self.install_id)
        self.router_calls += 1
        route = router.route_launch(facts, self.windows_state)
        notify.log(f"lifecycle: router re-run for {caller}: route {route}")
        if route == router.R5_HOME:
            return self.authorize_home(caller)
        return self.show_setup(route)

    def authorize_home(self, caller):
        """The ONLY way into Home (journeys §2.4). Returns True when the APP host is shown."""
        self._require_tk_thread("authorize_home")
        facts = read_facts(self.store, self.install_id)
        if not facts.home_authorized:
            self.router_calls += 1
            route = router.route_launch(facts, self.windows_state)
            notify.log(f"lifecycle: Home refused for {caller}; showing route {route}")
            if route == router.R5_HOME:
                # Unreachable by construction (the predicate and R5 agree); never loop.
                notify.log("lifecycle: refusal and router disagree; closing")
                self.exit()
                return False
            self.show_setup(route)
            return False
        self._complete_deferred_upgrade()
        if self.app_host is None:
            self._build_app_host()
        if self.tray is None:
            self._create_tray()
        self.show_app_page("home")
        self._show_window()
        return True

    # N7 (2026-10-21): a buffer opened before the agreement was valid was not upgraded or written (main.py). Home is
    # authorized only with a valid agreement, so the deferred work runs here, once: schema, migration (with its
    # backup) and closing sessions a dead agent left active. A failure is logged and Home still opens, as before.
    def _complete_deferred_upgrade(self):
        if not getattr(self.store, "upgrade_deferred", False):
            return
        try:
            status = self.store.complete_upgrade()
            notify.log(f"lifecycle: agreement valid; deferred buffer upgrade ran buffer_schema={status.get('result')}")
            stale = self.store.end_stale_active_sessions(
                "GuardianX stopped without ending the session (found when the agreement was confirmed)")
            if stale:
                notify.log(f"lifecycle: closed stale local session(s) left by a previous agent count={stale}")
        except Exception as exc:  # noqa: BLE001 - logged; the buffer stays usable at its old version
            notify.log(f"lifecycle: deferred buffer upgrade failed: {type(exc).__name__}")

    def _build_app_host(self):
        import tkinter as tk

        from ..ui.design import tokens as T
        from ..ui.design.widgets import AppRail, AppTopBar, DevStrip

        self._clear_hosts()
        self.app_host_builds += 1
        host = tk.Frame(self.root, bg=T.BG_WINDOW)
        host.pack(fill="both", expand=True)
        self.app_rail = AppRail(host, self.design, self._on_rail)
        self.app_rail.pack(side="left", fill="y")
        # Created right after the rail so the Tab order is the same in both layouts: navigation, then the page.
        self.app_top = AppTopBar(host, self.design, self._on_rail)
        self.app_dev_strip = DevStrip(host, self.design, width=COMPACT_BELOW - 2 * T.L)
        self.app_main = tk.Frame(host, bg=T.BG_WINDOW)
        self.app_main.pack(side="left", fill="both", expand=True)
        self.app_pages = {}
        self.app_host = host
        self.mode = "app"
        self.swap_layout(self.app_rail, self.app_top, self.app_dev_strip, self.app_main)

    def _create_tray(self):
        if self.session is None:
            self.session = self.session_factory()
            self.session_builds += 1
        self.tray_builds += 1
        self.tray = self.tray_factory(
            self.session,
            store=self.store,
            device_id=self.device_id,
            install_id=self.install_id,
            on_open_settings=lambda: self.ui.post(self.show_app_page, "settings"),
            on_open_window=lambda: self.ui.post(self.activate),
            on_quit=lambda: self.ui.post(self.exit),
            # Stage 4.3: the additive start guard is the authorize_home() predicate (§3.1); End and Quit
            # from the tray are confirmed in the window (UXD-6); the controller reports in the window.
            start_guard=self._home_authorized,
            on_request_end=lambda: self.ui.post(self.request_end_session),
            on_request_quit=lambda: self.ui.post(self._request_quit_from_tray),
            on_request_uninstall=lambda: self.ui.post(self.request_uninstall),
            report_error=lambda message, title=None: self._controller_report("error", message, title),
            report_info=lambda message, title=None: self._controller_report("info", message, title),
            # Stage 4.5: the tray glyph is drawn at round(16 x S) (design system §9 rule 3).
            icon_px=self.design.px(16),
        )
        self.tray.run_detached()
        notify.log("lifecycle: tray started (detached)")

    def _home_authorized(self):
        # The authorize_home() predicate, re-read from the buffer (M1, agreement valid, M4, no P2).
        return read_facts(self.store, self.install_id).home_authorized

    def enrollment_controller(self):
        if self.enrollment is None:
            from ..enrollment_controller import EnrollmentController

            self.enrollment = EnrollmentController(self.store, self.install_id, self.device_id,
                                                   client=self._enroll_client)
        return self.enrollment

    def flow_busy(self):
        return self.flow is not None and self.flow.busy

    # The controller's reporters, called on any thread: shown in the window when it is visible,
    # otherwise (or once the window is gone) as the OS message box, as before (interaction model §4).
    def _controller_report(self, kind, message, title=None):
        if self.exited:
            (notify.show_info if kind == "info" else notify.show_error)(message, title=title or "GuardianX")
            return
        self.ui.post(self._show_controller_report, kind, message, title)

    def _show_controller_report(self, kind, message, title):
        page = self.app_pages.get("home") if self.app_host is not None else None
        if page is not None and self.page == "home" and not self.hidden:
            page.show_controller_message(kind, message)
        else:
            (notify.show_info if kind == "info" else notify.show_error)(message, title=title or "GuardianX")

    def request_end_session(self):
        """End session from the tray: shown and confirmed on Home (DL-1, Keep measuring focused)."""
        self._require_tk_thread("request_end_session")
        if self.app_host is None:
            return
        self.activate()
        self.show_app_page("home")
        self.app_pages["home"].act("end")

    def _request_quit_from_tray(self):
        if self.tray is not None and self.tray.is_session_active():
            self.activate()
        self.request_quit()

    def show_app_page(self, key):
        self._require_tk_thread("show_app_page")

        if self.app_host is None:
            # Only authorize_home() may build the APP host; a tray action can't exist before it.
            return
        if self.page in self.app_pages:
            self.app_pages[self.page].on_leave()
            self.app_pages[self.page].pack_forget()
        page = self.app_pages.get(key)
        if page is None:
            if key == "home":
                from .home_page import HomePage

                page = HomePage(self.app_main, self.design, self)
            elif key == "settings":
                from .settings_page import SettingsPage

                page = SettingsPage(self.app_main, self.design, self)
            else:
                from .about_page import AboutPage

                page = AboutPage(self.app_main, self.design, self, open_mail=self._open_mail,
                                 clipboard=self._clipboard)
            self.app_pages[key] = page
            page.set_compact(self.compact)
        page.pack(fill="both", expand=True)
        page.on_enter()
        self.page = key
        self.app_rail.select(key)
        self.app_top.select(key)
        if self.hidden:
            self._show_window()
        if key == "home":
            # SI-13: the initial focus is the Home navigation item (rail, or the top bar's tab when compact),
            # never an action that starts measuring.
            (self.app_top if self.compact else self.app_rail).items["home"].focus_set()

    # ------------------------------------------------------------------ the responsive rule (F11)
    def _on_root_configure(self, event):
        if event.widget is not self.root:
            return
        self.design.set_window_width(event.width / max(0.01, self.design.scale.factor))
        compact = event.width < self.design.px(COMPACT_BELOW)
        if compact != self.compact:
            self.compact = compact
            self.apply_compact()

    def apply_compact(self):
        """Applies the layout for the current width to the host on screen: rail or 48 px top bar, and the
        pages' side padding (design system §8). Layout only — nothing is built, saved or written."""
        if self.mode == "app" and self.app_host is not None:
            self.swap_layout(self.app_rail, self.app_top, self.app_dev_strip, self.app_main)
            for page in self.app_pages.values():
                page.set_compact(self.compact)
        elif self.mode == "setup" and self.flow is not None:
            self.swap_layout(self.setup_rail, self.setup_top, self.setup_dev_strip, self.setup_main)
            page = getattr(self.flow, "page", None)
            if page is not None and page.winfo_exists():
                page.set_compact(self.compact)

    def swap_layout(self, rail, top, strip, main):
        # Centred setup pages have no rail, so they need no bar either.
        if rail is None or main is None or not main.winfo_exists():
            return
        if self.compact:
            rail.pack_forget()
            top.pack(side="top", fill="x", before=main)
            strip.pack(side="bottom", fill="x", before=main)
        else:
            top.pack_forget()
            strip.pack_forget()
            rail.pack(side="left", fill="y", before=main)

    def _clear_hosts(self):
        for host in (self.setup_host, self.app_host):
            if host is not None:
                host.destroy()
        self.setup_host = None
        if self.app_host is not None:
            self.app_host = None
            self.app_pages = {}

    def _on_rail(self, key):
        if key == "quit":
            self.request_quit()
        else:
            self.show_app_page(key)

    def _alt_nav(self, page):
        if self.mode == "app" and not self.hidden:
            self.design.show_focus_rings()   # a keyboard shortcut is keyboard use (§6 amendment)
            self.show_app_page(page)

    # ------------------------------------------------------------------ window
    def _show_window(self):
        # Only a window that is not on screen is shown. deiconify() on a visible window re-applies its
        # Windows restore placement, which un-snaps or un-maximizes it (manual retest, 2026-10-14).
        if self.display and self.root.state() in ("withdrawn", "iconic"):
            self.root.deiconify()
        self.hidden = False

    def on_close(self):
        if self.mode == "app":
            self.hide()
        elif self.flow is not None and self.mode == "setup":
            self.flow.on_close()
        else:
            self.exit()

    def _on_escape(self, _event):
        if self._dialog_open():
            return
        if self.mode == "app":
            self.hide()
        elif self.mode == "setup" and self.flow is not None:
            self.flow.on_escape()

    def _on_return(self, event):
        # Enter = the page's primary action (interaction model §2.4). A focused control handles its
        # own Enter (buttons, the eye toggle, checkboxes), so the window acts only when focus is in a
        # text field or nowhere; never while a dialog is open.
        if self._dialog_open() or self.mode != "setup" or self.flow is None:
            return
        from ..ui.design.widgets import is_self_activating

        if is_self_activating(event.widget):
            return
        self.flow.on_enter_key()

    def _dialog_open(self):
        return any(w.winfo_class() == "Toplevel" for w in self.root.winfo_children())

    def hide(self):
        """X / Esc on an APP page: hide; the session is untouched (REQ-HD)."""
        self._require_tk_thread("hide")
        self.root.withdraw()
        self.hidden = True
        state = self._session_state()
        if state == "idle":
            if self._idle_notice_shown:
                return
            self._idle_notice_shown = True
        title, body = HIDE_NOTICES[state]
        if self.tray is not None:
            try:
                self.tray.notify(title, body)
            except Exception as exc:  # noqa: BLE001 - the tray glyph and tooltip still show the state
                notify.log(f"could not show the hide notification: {type(exc).__name__}: {exc}")

    def _session_state(self):
        from .. import session_controller as sc

        state = self.tray.session_state() if self.tray is not None else sc.IDLE
        if state == sc.ACTIVE_COLLECTING:
            return "measuring"
        if state == sc.ACTIVE_PAUSED:
            return "paused"
        return "idle"

    def request_quit(self):
        """Rail Quit: confirm when a session is open (DL-2), then the tray's isolated stop steps."""
        self._require_tk_thread("request_quit")
        from ..ui.design.widgets import Dialog

        if self.tray is not None and self.tray.is_session_active():
            Dialog(self.root, self.design, QUIT_TITLE, QUIT_BODY,
                   buttons=(("Cancel", "cancel", "secondary"), ("Quit GuardianX", "quit", "primary")),
                   safe_value="cancel", on_result=lambda v: v == "quit" and self._quit_now())
        else:
            self._quit_now()

    # ------------------------------------------------------------------ withdrawal and uninstall (2026-10-21, O-5)
    # N1 / P02 / P04: Settings › Taking part › "Withdraw and delete my data". Confirmed here, Cancel focused.
    def request_withdrawal(self):
        self._require_tk_thread("request_withdrawal")
        from ..ui.design.widgets import Dialog

        self.withdraw_dialog = Dialog(
            self.root, self.design, WITHDRAW_TITLE, WITHDRAW_BODY,
            buttons=(("Cancel", "cancel", "secondary"), ("Withdraw and delete", "delete", "primary")),
            safe_value="cancel", on_result=lambda v: v == "delete" and self._withdraw_now())

    def _withdraw_now(self):
        # Stopping the collector joins threads and deleting files takes time: never on the Tk thread.
        self.worker.submit(self._withdraw_job, self._after_withdrawal)

    def _withdraw_job(self):
        from .. import data_withdrawal

        if self.tray is not None:
            self.tray.stop_measuring()
        return data_withdrawal.erase_local_data(data_withdrawal.data_dir_of(self.store), close_store=self.store.close)

    def _after_withdrawal(self, result, error):
        if error is None and (result or {}).get("deleted"):
            notify.show_info(WITHDRAW_DONE, title="GuardianX")
        else:
            notify.show_error(WITHDRAW_FAILED, title="GuardianX")
        self.exit()

    # P15: the tray's "Uninstall GuardianX…", confirmed here; GuardianX stops, opens the uninstaller and closes.
    def request_uninstall(self):
        self._require_tk_thread("request_uninstall")
        from ..ui.design.widgets import Dialog

        self.uninstall_dialog = Dialog(
            self.root, self.design, UNINSTALL_TITLE, UNINSTALL_BODY,
            buttons=(("Cancel", "cancel", "secondary"), ("Uninstall", "uninstall", "primary")),
            safe_value="cancel", on_result=lambda v: v == "uninstall" and self._uninstall_now())

    def _uninstall_now(self):
        from ..ui.tray import launch_uninstaller

        if self.tray is None:
            launch_uninstaller()
            self.exit()
            return
        self.worker.submit(self._uninstall_job, self._after_quit)

    def _uninstall_job(self):
        from ..ui.tray import launch_uninstaller

        self.tray.stop_measuring()
        launch_uninstaller()
        self.tray.quit_now()

    def _quit_now(self):
        if self.tray is None:
            self.exit()
            return
        # The stop steps can join collector threads for seconds: never on the Tk thread.
        self.worker.submit(self.tray.quit_now, self._after_quit)

    def _after_quit(self, _result, error):
        if error is not None:
            notify.log(f"while quitting: {type(error).__name__}: {error}")
        self.exit()

    def activate(self):
        """Second launch or tray Open: bring the window forward; flash if Windows refuses."""
        self._require_tk_thread("activate")
        if self.exited:
            return
        # Only a window that is not mapped yet gets a <Map> from this activation; flagging an already
        # visible one left the flag set for a later, unrelated <Map> (4.1 closure review C4).
        self._activation_pending = not self.root.winfo_ismapped()
        self._show_window()
        if self.display:
            self.root.lift()
            self.root.focus_force()
        self._after(50, self._check_foreground)

    def _check_foreground(self):
        import ctypes

        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetAncestor(self.root.winfo_id(), 2)
            granted = user32.GetForegroundWindow() == hwnd
            if not granted:
                from ctypes import wintypes

                class FLASHWINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                                ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]

                info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x2 | 0xC, 0, 0)  # TRAY | TIMERNOFG
                user32.FlashWindowEx(ctypes.byref(info))
            notify.log(f"lifecycle: activation foreground={'granted' if granted else 'refused; taskbar flashed'}")
        except Exception as exc:  # noqa: BLE001 - activation still showed the window
            notify.log(f"activation foreground check failed: {type(exc).__name__}: {exc}")

    def _on_map(self, event):
        if event.widget is self.root and self._activation_pending:
            self._activation_pending = False
            try:
                notify.log(f"lifecycle: activation shown qpc={read_qpc()}")
            except Exception as exc:  # noqa: BLE001 - measurement aid only; logged
                notify.log(f"activation timing could not be read: {type(exc).__name__}: {exc}")

    def show_tech_support(self):
        """DL-TS: the Tech Support Team from setup (r6.4 REQ-TS)."""
        self._require_tk_thread("show_tech_support")
        import tkinter as tk

        from ..ui.design import tokens as T
        from ..ui.design.widgets import ContactBlock, Dialog

        def extra(parent):
            tk.Label(parent, text=T.TECH_SUPPORT_LEAD, font=self.design.font("body"), fg=T.TEXT_SECONDARY,
                     bg=T.SURFACE, anchor="w").pack(fill="x", pady=(self.design.px(T.S), self.design.px(T.M)))
            ContactBlock(parent, self.design, open_mail=self._open_mail, bg=T.SURFACE,
                         clipboard=self._clipboard).pack(fill="x")

        self.tech_support_dialog = Dialog(self.root, self.design, T.TECH_SUPPORT, "",
                                          buttons=(("Close", "close", "secondary"),), safe_value="close",
                                          on_result=None, width=560, extra=extra)

    def show_agreement(self):
        """The read-only agreement viewer (Settings *Read it*, About *Read the agreement*): the illustrative
        draft, marked DRAFT (AG-7); Close is the default and Esc closes it; it changes nothing."""
        self._require_tk_thread("show_agreement")
        import tkinter as tk

        from .. import consent_gate
        from ..agreement_draft import CONSENT_TEXT, DRAFT_LABEL
        from ..ui.design import tokens as T
        from ..ui.design.widgets import AgreementViewer, Banner, Dialog
        from .setup_pages import DRAFT_BANNER

        def extra(parent):
            d = self.design
            Banner(parent, d, "warning", *DRAFT_BANNER).pack(fill="x", pady=(d.px(T.S), d.px(T.M)))
            AgreementViewer(parent, d, CONSENT_TEXT, height_lines=16).pack(fill="both", expand=True)
            tk.Label(parent, text=f"Version {consent_gate.CONSENT_VERSION} · {DRAFT_LABEL}", font=d.font("small"),
                     fg=T.PAUSED[0], bg=T.SURFACE, anchor="w").pack(fill="x", pady=(d.px(T.S), 0))

        self.agreement_dialog = Dialog(self.root, self.design, "Study agreement", "",
                                       buttons=(("Close", "close", "secondary"),), safe_value="close",
                                       on_result=None, width=680, extra=extra)

    # ------------------------------------------------------------------ errors
    def _tk_exception(self, exc_type, exc, tb):
        self._report_exception(exc, tb)

    def _report_exception(self, exc, tb=None):
        detail = "".join(traceback.format_exception(type(exc), exc, tb or exc.__traceback__))
        notify.log(f"window error (Tk callback):\n{detail}")
        notify.show_error(WINDOW_ERROR, title="GuardianX")

