"""The real driver behind the port: every request from QML becomes the existing handler, posted to the Tk thread.

`act(name, arg)` is called on the Qt (main) thread. It never runs app code there: it posts `_do` to the shell's own UiQueue
(`shell.ui.post`), which the shell's 100 ms pump drains on the Tk thread, the thread where the old Tk control ran the same
handler. Unknown names are refused by `accepts()` before anything is posted (the port records the refusal).

The view model is rebuilt on the Tk thread every POLL_MS and right after every action, and sent to the Qt thread through the
relay's queued signal only when it changed.
"""
from __future__ import annotations

from agent.src.ui import notify

from . import snapshot, vm as vmmod
from .seams import PortDialog

POLL_MS = 200

# name -> what it does (Prompt 0 handler table, section 4). Every entry is a call the old Tk UI made.
ACTIONS = frozenset({
    "setup:primary",       # the page's primary button: page.primary() == the Tk button's invoke()
    "setup:back",          # the page's Back button: page.back()
    "welcome:start",       # 00 "Start setup": UI only, shows OB-1 (01) which the router already opened (route R1)
    "welcome:back",        # 01 "Back": UI only, back to 00 (route R1 only, owner decision Q12)
    "window:close",        # the window's X: shell.on_close() (app hides; setup asks its page; otherwise exit)
    "window:escape",       # Esc: shell._on_escape()
    "window:return",       # Enter with no self-activating control focused: shell._on_return()
    "support",             # "Tech Support Team": shell.show_tech_support()
    "agree:toggle",        # 04/55: the tick box: Checkbox.toggle() (its on_change clears the error, as on a Tk click)
    "agreement:decline",   # behaviour change 1: "I don't want to take part" -> SetupFlow.exit(), no question asked
    "signin:toggle",       # OB-8 / RC-2 checkbox mode: SigninControl.checkbox.toggle() (read at Continue, as in Tk)
    "signin:choice:0",     # explicit mode: "Keep opening ..." = choice_buttons[0].invoke() -> page._choose(True)
    "signin:choice:1",     # explicit mode: "Don't open ..." = choice_buttons[1].invoke() -> page._choose(False)
    "home:start", "home:pause", "home:resume", "home:end", "home:review",   # HomePage.act(key): the Tk buttons' command
    "home:recorded",       # behaviour change 5: "What is recorded" -> shell.show_app_page("about")
    "home:change",         # the sign-in row's Change / Details: its Tk button's command (show Settings)
    "nav:home", "nav:settings", "nav:about", "nav:quit",                    # AppShell._on_rail(key), as the rail did
    "pip:toggle",          # Pip's card open/closed: UI only (IMPLEMENTATION.md section 3)
    "side:start", "side:pause", "side:resume", "side:end",   # the status band on Settings/About: HomePage.act(key), as on Home
    "settings:switch",     # the sign-in switch: SettingsPage.checkbox.toggle() (its on_change is SettingsPage._toggled)
    "settings:explicit:0", "settings:explicit:1",            # Keep opening / Don't open: the Tk buttons' invoke()
    "settings:read",       # "Read it": shell.show_agreement()
    "settings:withdraw",   # "Withdraw and delete my data…": withdraw_button.invoke() -> shell.request_withdrawal()
    "settings:support",    # "Save a support file…": support_button.invoke() -> SettingsPage.save_support_file()
    "about:read",          # "Read the agreement": shell.show_agreement()
    "reconsent:notnow",    # RC-1 "Not now": its Button's invoke() -> ReconsentAgreementPage.close() (dialog 45)
})
SIDE_KEYS = ("start", "pause", "resume", "end")
PREFIXED = ("dialog:",     # dialog:<value> -> the open dialog's finish(value), only for one of its own button values
            "banner:",     # banner:<i>:<j> -> the j-th action of the page's i-th banner (its own command)
            "review:edit:")  # review:edit:<OB-4|OB-5|OB-6> -> ReviewPage._edit(key), the Edit / Read buttons' command
REVIEW_EDIT = {"OB-4", "OB-5", "OB-6"}
# fields the window may write, per page: name -> how the old Tk widget took the value
FIELDS = {"OB-5": ("name", "age", "email", "password", "confirm", "work"),
          "OB-6": ("q0", "q1", "q2", "a0", "a1", "a2")}

# Behaviour change 2 (owner-approved, Q8; its own revertible commit): no "Leave setup?" on steps 1-3. X on OB-2 / OB-3 leaves
# setup at once through the flow's own exit (as X on OB-1 already does), instead of WhyPage/MeasuresPage.close()'s dialog.
# Nothing has been entered or saved on these steps. Revert = empty this tuple.
NO_LEAVE_SETUP_DIALOG = ("OB-2", "OB-3")

# Behaviour change 1 (owner-approved, Q8; its own revertible commit): a visible "I don't want to take part" on the agreement
# (04, and 55 in re-consent) leaves without saving and without asking, through the flow's existing exit (SetupFlow.exit ->
# shell.exit). Nothing is saved at OB-4 (draft only); RC-1 saves nothing until Agree. Revert = empty this tuple.
DECLINE_PAGES = ("OB-4", "RC-1")    # dialog:<value> -> the open dialog's finish(value), only for one of its own button values


class ShellDriver:
    def __init__(self, relay):
        self.relay = relay
        self.shell = None
        self.ui = {"welcome": True}            # UI-only state (00 shown in front of OB-1 at route R1)
        self._last = None
        self.errors = 0

    # ------------------------------------------------------------------ Qt thread
    def accepts(self, name):
        return isinstance(name, str) and (name in ACTIONS or any(name.startswith(p) and len(name) > len(p) for p in PREFIXED))

    def accepts_field(self, name):
        return any(name in names for names in FIELDS.values())

    def act(self, name, arg):
        shell = self.shell
        if shell is None or shell.exited:
            return
        shell.ui.post(self._do, name, arg)

    def tray_choose(self, hwnd, token, index):
        """Main thread: hands the chosen tray-menu item back to the tray icon's own window (gx_qt.tray), whose thread runs the
        item's own action, as pystray's native menu does."""
        from . import win32
        from .tray import WM_GX_MENU

        if hwnd and token and index >= 0:
            win32.post_message(hwnd, WM_GX_MENU, index, token)

    def set_field(self, name, value):
        shell = self.shell
        if shell is None or shell.exited or not isinstance(value, str):
            return
        shell.ui.post(self._set_field, name, value)       # the value is never logged or stored here

    def _set_field(self, name, value):
        shell = self.shell
        flow = shell.flow
        if shell.mode != "setup" or flow is None or flow.page is None or name not in FIELDS.get(flow.key, ()):
            return
        page = flow.page
        if flow.key == "OB-5":
            if name == "work":
                if value in page.work.identifiers:
                    page.work.set_value(value)
                    page.work._chosen()                 # what the Tk combobox's <<ComboboxSelected>> runs
            else:
                getattr(page, name).set(value)          # the TextField's Tk variable (the password's trace repaints its checklist)
        elif flow.key == "OB-6":
            (page.questions if name[0] == "q" else page.answers)[int(name[1])].set(value)

    # ------------------------------------------------------------------ Tk thread
    def attach(self, shell):
        self.shell = shell

    def start(self):
        """Called once on the Tk thread when the shell is ready: first view model, then the poll."""
        self.refresh()
        self._schedule()

    def _schedule(self):
        if not self.shell.exited:
            self.shell._after(POLL_MS, self._tick)

    def _tick(self):
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 10 == 1:                       # Windows' high-contrast and animation settings, every 2 s
            from . import winsettings

            self.ui.update(winsettings.read())
        shell = self.shell
        if self._ticks % 5 == 0 and shell.mode == "app" and shell.page in ("settings", "about") and not shell.hidden:
            # The status band on Settings/About shows the session state: the Home page's own observe() (its 1 s tick, which
            # stops while Home is not shown) keeps that state true. Reading only; it never starts or stops anything.
            home = shell.app_pages.get("home") if shell.app_host is not None else None
            if home is not None and home.busy is None:
                try:
                    home.observe()
                except Exception as exc:  # noqa: BLE001 - logged without data; the band shows the last state
                    notify.log(f"window error: the session state could not be read: {type(exc).__name__}")
        self.refresh()
        self._schedule()

    def refresh(self):
        shell = self.shell
        if shell is None or shell.exited:
            return
        try:
            vm = vmmod.build(snapshot.read(shell, self.ui))
        except Exception as exc:  # noqa: BLE001 - a reading error must not stop the window; logged without data
            self.errors += 1
            if self.errors <= 3:
                notify.log(f"window error: the new window could not read the screen state: {type(exc).__name__}")
            return
        if vm != self._last:
            self._last = vm
            self.relay.vmReady.emit(vm)

    def _do(self, name, arg):
        shell = self.shell
        if shell.exited:
            return
        try:
            self._dispatch(shell, name, arg)
        finally:
            self.refresh()

    @staticmethod
    def _settings(shell, page, key):
        """SettingsPage controls: each calls what its Tk control called."""
        if key == "switch":
            if page.checkbox is not None and page.checkbox._enabled and not page.busy:
                page.checkbox.toggle()                      # Checkbox.toggle -> on_change -> SettingsPage._toggled
        elif key.startswith("explicit:") and key[9:].isdigit():
            from agent.src.ui.design.widgets import Button, Checkbox

            buttons = [b for b in page.controls if isinstance(b, Button) and not isinstance(b, Checkbox)]
            i = int(key[9:])
            if page.checkbox is None and 0 <= i < len(buttons):
                buttons[i].invoke()                         # KEEP_OPENING -> _keep("on"), DONT_OPEN -> _apply(False)
        elif key == "read":
            shell.show_agreement()                          # "Read it": its Button's command
        elif key == "withdraw":
            page.withdraw_button.invoke()                   # -> shell.request_withdrawal (the confirmation, dialog 42)
        elif key == "support":
            page.support_button.invoke()                    # -> save_support_file(), on this (Tk) thread, as before

    def _welcome_showing(self, shell):
        flow = shell.flow
        return (shell.mode == "setup" and flow is not None and flow.key == "OB-1" and shell.route == "R1"
                and self.ui.get("welcome", True))

    def _dispatch(self, shell, name, arg):
        flow = shell.flow
        page = flow.page if (flow is not None and shell.mode == "setup") else None
        if name.startswith("dialog:"):
            d = PortDialog.current()
            value = name[len("dialog:"):]
            if d is not None and value in {b[1] for b in d.gx["buttons"]} | {d.gx["safe"]}:
                d.finish(value)
            return
        if name == "welcome:start":
            if self._welcome_showing(shell):
                self.ui["welcome"] = False
            return
        if name == "welcome:back":
            if (shell.mode == "setup" and flow is not None and flow.key == "OB-1" and shell.route == "R1"
                    and not flow.busy and flow.dialog is None and PortDialog.current() is None):
                self.ui["welcome"] = True
            return
        if name == "window:return" and self._welcome_showing(shell):
            if PortDialog.current() is None:
                self.ui["welcome"] = False
            return
        if name == "window:escape" and flow is not None and flow.key == "OB-1" and shell.route == "R1" and shell.mode == "setup" \
                and not self.ui.get("welcome", True) and not flow.busy and PortDialog.current() is None:
            self.ui["welcome"] = True        # Esc = Back in setup; 01's Back is the UI-only return to 00
            return
        app_page = shell.app_pages.get(shell.page) if (shell.mode == "app" and shell.app_host is not None) else None
        if name.startswith("banner:") and app_page is not None:
            from .snapshot import shown_banners

            parts = name.split(":")
            found = shown_banners(app_page)
            try:
                i = int(parts[1])
            except ValueError:
                return
            if not 0 <= i < len(found):
                return
            if parts[2] == "dismiss":
                if found[i].gx["dismissible"]:
                    found[i].dismiss()                      # the Tk banner's × (Banner.dismiss)
                return
            j = int(parts[2]) if parts[2].isdigit() else -1
            if 0 <= j < len(found[i].gx["actions"]) and found[i].gx["actions"][j][1] is not None:
                found[i].gx["actions"][j][1]()
            return
        if name.startswith("nav:") and shell.mode == "app" and shell.app_host is not None:
            shell._on_rail(name[4:])
            return
        if name == "pip:toggle":
            if shell.mode == "app" and shell.page == "home":
                self.ui["pip"] = not self.ui.get("pip", False)
            return
        if name.startswith("side:") and app_page is not None and shell.page in ("settings", "about"):
            home = shell.app_pages.get("home")
            key = name[5:]
            if home is not None and key in home.buttons and key in SIDE_KEYS:
                home.act(key)                               # the Home page's own action (its Tk buttons' command)
            return
        if name.startswith("settings:") and app_page is not None and shell.page == "settings":
            self._settings(shell, app_page, name[9:])
            return
        if name == "about:read" and app_page is not None and shell.page == "about":
            shell.show_agreement()                          # AboutPage "Read the agreement": its Button's command
            return
        if name.startswith("home:") and app_page is not None and shell.page == "home":
            key = name[5:]
            if key == "recorded":
                self.ui["pip"] = False
                shell.show_app_page("about")
            elif key == "change":
                app_page.signin_link.invoke()
            elif key in app_page.buttons:                   # only an action the page offers now
                self.ui["pip"] = False                      # the canvas closes Pip's card when one of its actions is used
                app_page.act(key)
            return
        if name.startswith("banner:") and page is not None:
            try:
                i, j = (int(v) for v in name.split(":")[1:3])
            except ValueError:
                return
            from .snapshot import shown_banners

            found = shown_banners(page)
            if 0 <= i < len(found) and 0 <= j < len(found[i].gx["actions"]):
                command = found[i].gx["actions"][j][1]
                if command is not None:
                    command()
            return
        if name.startswith("review:edit:") and page is not None and flow.key == "OB-7":
            key = name[len("review:edit:"):]
            if key in REVIEW_EDIT:
                page._edit(key)
            return
        if name == "agree:toggle" and page is not None and flow.key in ("OB-4", "RC-1"):
            page.agree_box.toggle()
            return
        if name.startswith("signin:") and page is not None and flow.key in ("OB-8", "RC-2", "SI-F"):
            control = getattr(page, "control", None)
            if control is None or flow.busy:
                return
            if name == "signin:toggle" and control.checkbox is not None:
                control.checkbox.toggle()
            elif name.startswith("signin:choice:") and control.choice_buttons:
                i = int(name[-1])
                if i < len(control.choice_buttons):
                    control.choice_buttons[i].invoke()
            return
        if name == "reconsent:notnow":
            if page is not None and flow.key == "RC-1" and getattr(page, "not_now", None) is not None:
                page.not_now.invoke()
            return
        if name == "agreement:decline":
            if (page is not None and flow.key in DECLINE_PAGES and not flow.busy and flow.dialog is None
                    and PortDialog.current() is None):
                flow.exit()                              # behaviour change 1
            return
        if name == "setup:primary":
            if page is not None and not self._welcome_showing(shell):
                page.primary()
            return
        if name == "setup:back":
            if page is not None:
                page.back()
            return
        if name == "window:close":
            if (shell.mode == "setup" and flow is not None and flow.key in NO_LEAVE_SETUP_DIALOG and not flow.busy
                    and flow.dialog is None and PortDialog.current() is None):
                flow.exit()                              # behaviour change 2
                return
            shell.qt_close()
        elif name == "window:escape":
            shell.qt_escape()
        elif name == "window:return":
            shell.qt_return()
        elif name == "support":
            shell.show_tech_support()
