"""System-tray icon — the only UI Phase 2 has until D5 is decided.

Directive Phase 1 step 5 asks for a tray shell that proves the agent runs in
the background and writes epoch rows. No onboarding screens: those are Phase 2,
and building them here would mean writing them before the Consent gate that
Agent Briefing §4 says must precede any data being collected.

The icon exists mostly to keep one promise from PROJECT_CONTEXT §5 — "a small
tray icon shows whether it's currently running" — so its state must be honest.
The glyph's SHAPE reflects what the collector is actually doing (since Stage 4.5, the
confirmed UXD-2 tray glyphs: filled dot / two bars / ring — design system §2, TR-3), read
from the collector on each menu refresh rather than from a flag this module keeps in step
by hand.

WHAT THIS MODULE IS NOT (G-2, 2026-10-08)
-----------------------------------------
It is not where a session is started, paused, resumed or ended. All of that lives in
`agent/src/session_controller.py`, and this file is a thin adapter over it. The reason
is pystray: its Win32 window procedure wraps every message in a bare `except:` that
hands the exception to `icon._log` (pystray/_win32.py:411-418), nothing in agent/src
configures a logging handler, and `sys.stderr` is None under `pythonw.exe` — so a menu
action that raised reached no console, no log file and no screen. Fixing that here would
fix it only for the tray; D5 may add a Home window, and two surfaces that start sessions
by different routes will drift. See session_controller's docstring for the three
guarantees it makes and for what was measured before them.
"""

import sys
import time

from . import notify
from .. import session_controller
from ..session_controller import _UNSET, SessionController, guarded_action

# Window messages Windows sends to every top-level window when the user signs
# out or shuts down, and that Restart Manager sends when Setup or the uninstaller
# closes a running application (lParam has ENDSESSION_CLOSEAPP).
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
ENDSESSION_CLOSEAPP = 0x00000001

# Draws the tray icon representing collector state.
# Takes the state (bool or str: 'running', 'paused', 'stopped') and the icon size in physical px;
# returns a PIL Image.
#
# Stage 4.5: the dedicated tray glyphs the user confirmed on 2026-10-14 (UXD-2 r6.8,
# `ui/design/brand.py`), drawn at the size they are shown — round(16 × S), design system §9
# rule 3 — never the large mark shrunk. The state is shown by shape, never colour alone.
def make_icon_image(state, size=16):
    from .design.brand import tray_glyph

    if state == "running" or state is True:
        shape = "measuring"
    elif state == "paused":
        shape = "paused"
    else:
        shape = "not_measuring"
    return tray_glyph(size, shape)


# Returns the pystray Icon class to use. On Windows it is pystray's own, with one change (V3-3, 2026-10-14):
# pystray 0.19.5 loads the tray image with LoadImage(cx=cy=0, LR_DEFAULTSIZE), i.e. at the LARGE icon size, so
# Windows resampled the dedicated glyph twice (measured mean |diff| ~9-13, max ~105 of 255 against the confirmed
# file). Here the icon handle is built AT the image's own size from a one-frame .ico, which the notification area
# draws as confirmed (max |diff| 1). This overrides a private pystray method; requirements.txt pins pystray==0.19.5
# and test_stage45_screens.py fails if that version or method changes.
def _icon_class():
    import pystray

    if sys.platform != "win32":
        return pystray.Icon

    class ExactSizeIcon(pystray.Icon):
        def _assert_icon_handle(self):
            if self._icon_handle:
                return
            import os
            import tempfile

            from pystray._util import win32

            width, height = self.icon.size
            fd, path = tempfile.mkstemp(".ico")
            try:
                with os.fdopen(fd, "wb") as f:
                    self.icon.save(f, format="ICO", sizes=[(width, height)])
                self._icon_handle = win32.LoadImage(None, path, win32.IMAGE_ICON, width, height,
                                                    win32.LR_LOADFROMFILE)
            finally:
                os.remove(path)

    return ExactSizeIcon


# Opens the uninstaller (P15). Takes nothing; returns what was opened ("uninstaller", "settings") or None.
# A packaged build has Inno Setup's uninstaller beside the executable; otherwise Windows' installed-apps page is
# opened, where GuardianX can be removed. Never raises: a failure is logged and the participant is told where to go.
def launch_uninstaller():
    import os
    from pathlib import Path

    # os.startfile (ShellExecute), not subprocess: the agent imports no process-spawning or network module
    # (test_phase5_agreement.py's source scan); this is a participant's click, like the Tech Support mailto: button.
    try:
        if getattr(sys, "frozen", False):
            unins = Path(sys.executable).parent / "unins000.exe"
            if unins.is_file():
                os.startfile(str(unins))
                return "uninstaller"
        os.startfile("ms-settings:appsfeatures")
        return "settings"
    except Exception as exc:  # noqa: BLE001 - logged and shown
        notify.log(f"opening the uninstaller failed: {type(exc).__name__}")
        notify.show_info("GuardianX could not open its uninstaller. You can remove it from Windows Settings › "
                         "Apps › Installed apps.", title="GuardianX")
        return None


# The tray icon and its menu, wired to a CollectorSession and SqliteEpochStore.
class TrayApp:
    def __init__(
        self,
        session,
        store=None,
        device_id=None,
        on_quit=None,
        on_open_settings=None,
        install_id=_UNSET,
        on_open_window=None,
        start_guard=None,
        on_request_end=None,
        on_request_quit=None,
        report_error=None,
        report_info=None,
        icon_px=16,
        on_request_uninstall=None,
    ):
        self._session = session
        # Stage 4.5: the tray glyph's size in physical px, round(16 × S) from the window's scale.
        self._icon_px = icon_px
        self._store = store
        self._device_id = device_id
        self._on_quit = on_quit
        self._on_open_settings = on_open_settings
        # Phase 4 Stage 4.1: the single-window shell. When given, "Open GuardianX" is the menu's
        # default item, so a left-click opens the window (UXD-18) — the way back after X hides it.
        self._on_open_window = on_open_window
        # Phase 4 Stage 4.3 (UXD-6): with a window, End session and Quit ask there first (DL-1, DL-2,
        # the safe choice focused). Without one, the Phase 2 behaviour is unchanged.
        self._on_request_end = on_request_end
        self._on_request_quit = on_request_quit
        # P15 (2026-10-21, owner decision O-5): "A visible indicator SHALL show collection status at all times, with
        # one-click pause and uninstall." With a window the uninstall is confirmed there first.
        self._on_request_uninstall = on_request_uninstall
        self._icon = None

        controller_kwargs = {} if install_id is _UNSET else {"install_id": install_id}
        self._controller = SessionController(
            session,
            store=store,
            device_id=device_id,
            # Read through a method rather than handed over directly, so a caller
            # that replaces the launcher after construction is still honoured.
            on_open_settings=self._launch_settings,
            # Runs after every action, success or failure (G-2 guarantee 3). Before
            # this, `_refresh()` sat after the work and a failure skipped it, leaving
            # the hover tooltip saying "not collecting" while the menu header — which
            # pystray recomputes in its own finally — said "paused (0 epochs)".
            on_state_change=self._refresh,
            start_guard=start_guard,
            # Stage 4.3: the window injects in-window reporters (interaction model §4); None keeps the
            # OS message box.
            report_error=report_error,
            report_info=report_info,
            **controller_kwargs,
        )

    # The one SessionController the tray and the window share (G-2; `_action_lock` across surfaces).
    @property
    def controller(self):
        return self._controller

    # Returns whether a collection session is currently active (even if paused).
    def is_session_active(self):
        return self._controller.is_session_active()

    # Returns the controller's state (session_controller constants). Read by the window shell to
    # word the notification it shows when the window is hidden (REQ-HD).
    def session_state(self):
        return self._controller.state()

    # Shows a Windows notification from the tray icon. Takes a title and a message; returns nothing.
    # A failure is the caller's to log: the tray glyph and tooltip still show the state.
    def notify(self, title, message):
        if self._icon is not None:
            self._icon.notify(message, title)

    # Quit requested from the window shell: the same isolated, logged stop steps as the tray's own
    # Quit (and as Windows ending the session). Runs on the shell's worker thread, never on Tk's.
    def quit_now(self):
        # Serialised with every tray and window action through the controller's action lock
        # (UX_INTERACTION_MODEL.md §4), so a Start clicked in the tray while the window quits
        # cannot leave a collector running over a closed buffer (4.1 review F6).
        with self._controller._action_lock:
            self._stop_and_exit(self._icon, reason=None, announce_failures=True)

    # Menu action (default item): open the GuardianX window.
    # Not routed through the controller, so it reports its own failure: pystray would otherwise
    # swallow it (4.1 review F4).
    @guarded_action
    def _open_window(self, _icon=None, _item=None):
        if self._on_open_window is None:
            return
        try:
            self._on_open_window()
        except Exception as exc:  # noqa: BLE001 - logged and shown, never swallowed
            notify.log(f"opening the GuardianX window failed: {type(exc).__name__}: {exc}")
            notify.show_error(
                "GuardianX could not open its window.\n\n"
                "Nothing about your session has changed. If this keeps happening, contact the "
                "Tech Support Team.",
                title="GuardianX",
            )

    # Builds the menu text showing current state.
    # Takes nothing; returns a string.
    #
    # Phase 4 Stage 4.3 (UXD-8): the words Home uses, and no "(N epochs)" (jargon, P3-F6).
    def _status_text(self):
        state = self._controller.state()
        if state == session_controller.ACTIVE_COLLECTING:
            return "GuardianX — Measuring"
        if state == session_controller.ACTIVE_PAUSED:
            return "GuardianX — Paused"
        if state == session_controller.CONSENT_REQUIRED:
            # Said plainly rather than hidden: the participant must be able to find
            # out why nothing is being measured (NEW-A5, decisions D8/D9).
            return "GuardianX — Agreement needed"
        return "GuardianX — Not measuring"

    # Menu action: begin collecting and start a local session (Decision 11).
    @guarded_action
    def _start(self, _icon=None, _item=None):
        return self._controller.start()

    # Menu action: pause collecting and flush partial epoch (Decision 19).
    @guarded_action
    def _pause(self, _icon=None, _item=None):
        return self._controller.pause()

    # Menu action: resume collecting (Decision 19).
    @guarded_action
    def _resume(self, _icon=None, _item=None):
        return self._controller.resume()

    # Menu action: stop collecting and mark local session ended (Decision 19).
    @guarded_action
    def _end_session(self, _icon=None, _item=None):
        if self._on_request_end is not None:
            return self._ask_window(self._on_request_end, "asking to end the session")
        return self._controller.end()

    # Hands a request to the window (which confirms it there). Reports its own failure, since pystray
    # would otherwise swallow it (as _open_window).
    def _ask_window(self, request, label):
        try:
            request()
        except Exception as exc:  # noqa: BLE001 - logged and shown, never swallowed
            notify.log(f"{label} failed: {type(exc).__name__}: {exc}")
            notify.show_error(
                "GuardianX could not open its window to confirm this.\n\n"
                "Nothing about your session has changed.",
                title="GuardianX",
            )
        return None

    # Menu action: open settings dialog.
    @guarded_action
    def _settings(self, _icon=None, _item=None):
        return self._controller.open_settings()

    # Calls whatever settings launcher this tray was given. Takes nothing; returns
    # nothing. Read at call time so a caller may replace it after construction.
    def _launch_settings(self):
        if self._on_open_settings is not None:
            self._on_open_settings()

    # Menu action (P15): uninstall. With a window, it asks there first (the safe choice focused); without one, it
    # stops measuring, opens the uninstaller and exits, so the uninstaller never finds GuardianX running.
    @guarded_action
    def _uninstall(self, icon=None, _item=None):
        if self._on_request_uninstall is not None:
            return self._ask_window(self._on_request_uninstall, "asking to uninstall")
        launch_uninstaller()
        self._stop_and_exit(icon, reason="uninstall requested", announce_failures=True)

    # Stops measuring for an in-app withdrawal or an uninstall (N1, P15). Takes nothing; returns nothing.
    def stop_measuring(self):
        if self._session.is_running():
            self._session.stop()
        if self._controller.is_session_active():
            self._controller.mark_session_ended()

    # Menu action: stop collecting, end session if active, and exit.
    @guarded_action
    def _quit(self, icon=None, _item=None):
        if self._on_request_quit is not None:
            return self._ask_window(self._on_request_quit, "asking to quit")
        self._stop_and_exit(icon, reason=None, announce_failures=True)

    # Stops the collector (its final flush writes the partial epoch), marks an
    # active local session ended, closes the buffer and stops the tray loop.
    # Takes the pystray icon (or None), an optional ended_reason, and whether a
    # failure should be shown to the participant; returns nothing. Shared by Quit
    # and by Windows ending the session, so the two can never drift apart.
    #
    # Each step runs even if an earlier one raised, and every failure is
    # written to the agent log. That is not tidiness: called from a window
    # message, an exception escaping here is caught by pystray and sent to its
    # own logger, which nothing reads in the shipped agent — and every step
    # after it would be skipped, leaving the buffer open and the tray loop
    # running while Windows waits to end the session (Phase C, 2026-10-08).
    #
    # announce_failures is True only for Quit. A modal message box must never be
    # raised on the WM_ENDSESSION path: Windows is waiting on that handler and a box
    # would hold up the shutdown it is allowed to interrupt (F3's time budget).
    def _stop_and_exit(self, icon, reason, announce_failures=False):
        failures = []

        def attempt(label, action):
            try:
                action()
            except Exception as exc:  # noqa: BLE001 - logged; the remaining steps must still run
                notify.log(f"while closing, {label} failed: {type(exc).__name__}: {exc}")
                failures.append(label)

        if self._session.is_running():
            attempt("stopping collection", self._session.stop)
        # Deliberately NOT calling quiesce() here. A session that failed half-way
        # through starting has already been quiesced by the action layer, which is the
        # only route a start can take; and quiesce() joins two worker threads with a
        # 5 s timeout each, which must never be added to the WM_ENDSESSION path —
        # Windows is waiting on that handler (F3's time budget).
        if self._store is not None and self._controller.is_session_active():
            attempt(
                "ending the local session",
                lambda: self._store.end_local_session(
                    self._session.session_id(),
                    # Wall clock (decision D12); see session_controller for why.
                    time.time() * 1000.0,
                    reason,
                ),
            )
            self._controller.mark_session_ended()
        if announce_failures and failures:
            notify.show_error(
                "GuardianX had trouble closing down cleanly.\n\n"
                "Measurement has been stopped. The last minute collected may not "
                "have been saved. It is safe to start GuardianX again.",
                title="GuardianX",
            )
        if self._on_quit is not None:
            # Stage 4.1: on_quit asks the window to close; the buffer is closed by main afterwards.
            attempt("asking the window to close", self._on_quit)
        if icon is not None:
            attempt("stopping the tray icon", icon.stop)

    # WM_QUERYENDSESSION: Windows asks whether the session may end.
    # Takes wParam, lParam; returns 1 (yes).
    #
    # Nothing is stopped here: another application may still veto, and then
    # the participant's session must simply go on. The work happens in
    # WM_ENDSESSION, which is only sent once the end is certain. Without this
    # handler pystray answers 0, which tells Windows that GuardianX refuses to
    # let the user sign out or shut down (NEW-A2).
    def _on_query_end_session(self, _wparam, _lparam):
        return 1

    # WM_ENDSESSION: wParam nonzero means the session IS ending (sign-out,
    # shutdown, or Restart Manager closing the app for Setup/uninstall).
    # Takes wParam, lParam; returns 0.
    #
    # Runs synchronously on the tray thread, because once this returns Windows
    # may end the process at any moment: the collector is stopped and flushed
    # and the local session ended before returning.
    def _on_end_session(self, wparam, lparam):
        if not wparam:
            return 0
        if lparam & ENDSESSION_CLOSEAPP:
            reason = "closed by Windows to install or remove GuardianX"
        else:
            reason = "Windows signed out or shut down"
        notify.log(f"Windows is ending the session ({reason}); stopping collection.")
        self._stop_and_exit(self._icon, reason)
        return 0

    # Routes the two end-session messages to this app. Takes the pystray icon;
    # returns nothing.
    #
    # pystray's Win32 backend dispatches by the icon's `_message_handlers`
    # table (a private attribute). If a future pystray drops it, that is said
    # in the log rather than silently losing shutdown handling;
    # test_end_session.py drives pystray's real window procedure, so the suite
    # fails first.
    def _install_end_session_handlers(self, icon):
        handlers = getattr(icon, "_message_handlers", None)
        if handlers is None:
            notify.log(
                "tray backend has no message-handler table; Windows shutdown and "
                "uninstall cannot end the session cleanly"
            )
            return
        handlers[WM_QUERYENDSESSION] = self._on_query_end_session
        handlers[WM_ENDSESSION] = self._on_end_session
        return handlers

    # Repaints the icon to match the collector's real state.
    # Takes nothing; returns nothing.
    def _refresh(self):
        if self._icon is None:
            return
        self._icon.icon = self._icon_image()
        self._icon.title = self._status_text()

    def _icon_image(self):
        return make_icon_image(self._icon_state(), self._icon_px)

    def _icon_state(self):
        state = self._controller.state()
        if state == session_controller.ACTIVE_COLLECTING:
            return "running"
        if state == session_controller.ACTIVE_PAUSED:
            return "paused"
        return "stopped"

    # Builds the tray menu. Takes nothing; returns a pystray Menu.
    #
    # Every item's action is a guarded_action: a failure inside one is logged and
    # shown, never swallowed by pystray. `test_session_actions.py` walks this real
    # menu and proves it, so a new item wired straight to a bare method fails the
    # suite rather than failing invisibly in the field.
    def build_menu(self):
        import pystray

        def collecting(_item=None):
            return self._controller.state() == session_controller.ACTIVE_COLLECTING

        def paused(_item=None):
            return self._controller.state() == session_controller.ACTIVE_PAUSED

        def startable(_item=None):
            # Shown in CONSENT_REQUIRED too, deliberately: clicking it is how the
            # participant finds out why nothing is being measured and what to do
            # about it. A hidden control would just look broken.
            # Phase 4 Stage 4.3 (interaction model §5, H-4; review F4): with the window, the
            # participant finds that out on Home instead ("Agreement needed", *Review the
            # agreement*), so the tray offers no Start there: Open GuardianX, Settings, Quit.
            if (self._on_open_window is not None
                    and self._controller.state() == session_controller.CONSENT_REQUIRED):
                return False
            return not self._controller.is_session_active()

        items = [
            pystray.MenuItem(lambda _item: self._status_text(), None, enabled=False),
            pystray.Menu.SEPARATOR,
        ]
        if self._on_open_window is not None:
            items.append(pystray.MenuItem("Open GuardianX", self._open_window, default=True))
        items += [
            pystray.MenuItem(
                "Start session", self._start, enabled=startable, visible=startable
            ),
            pystray.MenuItem("Pause", self._pause, enabled=collecting, visible=collecting),
            pystray.MenuItem("Resume", self._resume, enabled=paused, visible=paused),
            pystray.MenuItem(
                "End session",
                self._end_session,
                enabled=lambda _i: self._controller.is_session_active(),
                visible=lambda _i: self._controller.is_session_active(),
            ),
            pystray.Menu.SEPARATOR,
        ]
        if self._on_open_settings is not None:
            items.append(pystray.MenuItem("Settings", self._settings))
            items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("Uninstall GuardianX…", self._uninstall))
        items.append(pystray.MenuItem("Quit GuardianX", self._quit))

        return pystray.Menu(*items)

    def _create_icon(self):
        icon = _icon_class()(
            "guardianx",
            icon=self._icon_image(),
            title=self._status_text(),
            menu=self.build_menu(),
        )
        if sys.platform == "win32":
            self._install_end_session_handlers(icon)
        return icon

    # Runs the tray icon. Takes an optional (title, message) to show once as a
    # Windows notification when the icon appears; returns when the icon is
    # stopped. Blocks the calling thread — this is the agent's main loop.
    #
    # The notification exists for the moment right after onboarding (OI-01):
    # the wizard closes, no window replaces it, and on Windows 11 the new icon
    # is hidden in the overflow, so without it the participant sees GuardianX
    # simply vanish. A failure to show it is logged, never fatal.
    def run(self, announce=None):
        self._icon = self._create_icon()
        if announce is None:
            self._icon.run()
            return
        title, message = announce

        def setup(icon):
            # pystray shows the icon itself only when no setup is given.
            icon.visible = True
            try:
                icon.notify(message, title)
            except Exception as exc:  # noqa: BLE001 - logged; the tray must still run
                notify.log(f"could not show the tray notification: {type(exc).__name__}: {exc}")

        self._icon.run(setup=setup)

    # Runs the tray icon in a detached thread (used for profiling and testing).
    def run_detached(self):
        self._icon = self._create_icon()
        self._icon.run_detached()

    # Stops the tray icon if running.
    def stop(self):
        if self._icon is not None:
            self._icon.stop()
