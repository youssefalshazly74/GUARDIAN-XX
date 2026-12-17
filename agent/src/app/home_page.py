"""Home (Phase 4 Stage 4.3): the status panel, session actions and the sign-in row.

Sources: gallery `app.html` H-1…H-11, DL-1; `recovery.html` SI-A, SI-E, SI-G (N1–N4);
`UX_INTERACTION_MODEL.md` §3.1, §3.4, §4, §5; `UX_USER_JOURNEYS.md` §2.10 (W1–W9), J6, §4.1.

- Every session action goes through the ONE SessionController the tray uses (G-2), on the shell's
  single-slot worker; the badge keeps the last confirmed state until the ActionResult arrives (§3.4).
- Home learns what happened without it through the lock-holding `observe()` at 1 Hz (R-13).
- *Start session* and *Resume* are never the initial focus or the Enter default (SI-13).
- End session asks first, *Keep measuring* focused (UXD-6, DL-1).
- The sign-in row reads the Windows state live; a notice offers explicit actions only; no launch or
  Home display writes Windows (SI-19). N4 has no write action.
"""

import time
import tkinter as tk
from datetime import datetime

from .. import enrollment_controller as ec
from .. import session_controller as sc
from ..platform import autostart
from ..ui import notify
from ..ui.design import tokens as T
from ..ui.design.widgets import Banner, Button, Columns, Dialog, StatusBadge, text_label
from .content_blocks import MEASURES_LEAD, measure_columns
from .pages import Page
from .setup_pages import MEASURES

STRIP = {"idle": T.NOT_MEASURING[0], "measuring": T.MEASURING[0], "paused": T.PAUSED[0], "agreement": T.ERROR[0]}
ACTION_WIDTH = 240            # logical px: the main action and End session share one width in the two-column card

ON, OFF = autostart.EFFECTIVE_ENABLED, autostart.EFFECTIVE_DISABLED
OFF_IN_SETTINGS, CANT_TELL = autostart.EFFECTIVE_DISABLED_IN_WINDOWS, autostart.EFFECTIVE_UNKNOWN
OBSERVE_MS = 1000

PANEL = {
    "idle": ("not_measuring", "GuardianX isn’t measuring",
             "Nothing is being recorded. Start a session when you sit down to work, and end it when you finish."),
    "measuring": ("measuring", "GuardianX is measuring",
                  "The timing of your typing and mouse use is being recorded — never what you type or what is on "
                  "your screen."),
    "paused": ("paused", "Measuring is paused",
               "Nothing is being recorded right now. Your session is still open — resume when you’re back, or end "
               "it if you’ve finished for now."),
    "agreement": ("attention", "GuardianX can’t measure yet",
                  "It needs your agreement to the study for this installation before it can record anything. Your "
                  "setup and anything already recorded are kept."),
}
END_TITLE = "End this session?"
END_BODY = "GuardianX will stop measuring and close this session. Starting again later begins a new session."
STALE = ("Your last session was closed",
         "GuardianX stopped unexpectedly last time — for example, the computer lost power — so that session was "
         "ended when GuardianX started again. Start a new session when you’re ready.")
FAILED = {
    "start": "Couldn’t start a session",
    "pause": "Couldn’t pause cleanly",
    "resume": "Couldn’t resume measuring",
    "end": "Couldn’t end the session cleanly",
}
FAILED_BODY = {
    "start": "GuardianX could not start a session, so nothing is being measured. Nothing was recorded. Please try "
             "again, and contact the Tech Support Team if this keeps happening.",
    "pause": "GuardianX has tried to stop measuring, and the minute already collected may not have been saved. Your "
             "session is still open — use Resume to continue, or End session to finish.",
    "resume": "Nothing is being measured. Your session is still open — please try Resume again, or End session to "
              "finish it.",
    "end": "GuardianX has tried to stop measuring and to close the session, but one of those may not have worked. If "
           "this keeps happening, contact the Tech Support Team.",
}
BUSY = {"start": "Starting…", "pause": "Pausing…", "resume": "Resuming…", "end": "Ending…"}

# Sign-in row values (design system §11, SI-19).
ROW = {
    ("on", ON): "On", ("none", ON): "On — not chosen yet", ("off", ON): "On — not what you chose",
    ("on", OFF): "Off — not what you chose", ("off", OFF): "Off", ("none", OFF): "Off",
    ("on", CANT_TELL): "Can’t tell", ("none", CANT_TELL): "Can’t tell",
    ("off", CANT_TELL): "Can’t tell — you chose not to open",
}
N1 = ("Open GuardianX when you sign in?", "Windows is set to open GuardianX when you sign in, and you haven’t chosen "
      "whether you want that. It never starts measuring by itself.")
N2 = ("Windows still opens GuardianX", "You chose not to have GuardianX open when you sign in, but Windows still "
      "opens it. GuardianX hasn’t changed it again by itself.")
N3 = ("GuardianX can’t tell whether it opens when you sign in", "Windows’ setting can’t be read right now, and you "
      "haven’t chosen. You can choose now, or check again later.")
N4 = ("GuardianX can’t confirm Windows stopped opening it", "GuardianX couldn’t verify whether Windows has stopped "
      "opening it when you sign in. Your preference is saved, but GuardianX couldn’t verify that Windows applied it.")
HOW_TO_CHECK = "Windows Settings › Apps › Startup lists GuardianX and whether it is on."
WINDOWS_TRUE = {ON: "Windows is set to open GuardianX when you sign in.",
                OFF: "Windows is not set to open GuardianX when you sign in.",
                OFF_IN_SETTINGS: "Windows’ own Startup settings have turned GuardianX off.",
                CANT_TELL: "GuardianX can’t tell what Windows is set to."}


def decision_of(m3):
    return m3 if m3 in ("on", "off") else "none"


def row_and_notice(m3, windows):
    """§2.10: (row text, notice id or None) for a recorded decision and a live Windows state."""
    decision = decision_of(m3)
    if windows == OFF_IN_SETTINGS:
        return "Off in Windows settings", None
    text = ROW[(decision, windows)]
    notice = {("none", ON): "N1", ("off", ON): "N2", ("none", CANT_TELL): "N3",
              ("off", CANT_TELL): "N4"}.get((decision, windows))
    return text, notice


def session_line(started_at_ms, now=None):
    if started_at_ms is None:
        return ""
    started = datetime.fromtimestamp(started_at_ms / 1000.0)
    today = datetime.fromtimestamp(now if now is not None else time.time()).date()
    hhmm = started.strftime("%H:%M")
    if started.date() == today:
        return f"Session open since {hhmm} today"
    return f"Session open since {hhmm} on {started.day} {started.strftime('%b')}"


class HomePage(Page):
    key = "home"
    max_width = T.WIDE_WIDTH      # the workspace uses the window (2026-10-19)
    align = "center"
    vcenter = False

    def __init__(self, parent, design, shell):
        super().__init__(parent, design)
        self.shell = shell
        self.busy = None              # the action running on the worker, or None
        self.view_state = None        # last confirmed: idle / measuring / paused / agreement
        self.started_at_ms = None
        self.windows = None
        self.notice_id = None
        self._tick = None
        self._recent_failure = None   # the controller message of Home's own failed action
        self._pending_reports = []    # reporter messages that arrived while Home's action ran
        self.action_banner = None
        self.banner_kind = None       # "stale" / "ended": what the system banner says, if anything
        d = design
        self.banner_slot = tk.Frame(self.content, bg=T.BG_WINDOW)      # things that happened (H-10, H-11)
        self.banner_slot.pack(fill="x")
        self.action_slot = tk.Frame(self.content, bg=T.BG_WINDOW)      # what Home's own actions said
        self.action_slot.pack(fill="x")
        self.signin_slot = tk.Frame(self.content, bg=T.BG_WINDOW)      # results of a sign-in change only
        self.signin_slot.pack(fill="x")
        self.signin_banner = None
        self.notice_slot = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.notice_slot.pack(fill="x")
        # Second redesign (2026-10-19): one workspace. A state card - colour strip, headline, lead, the main action and, along
        # its foot, "This computer" - over a quieter supporting area ("What GuardianX measures"). The card's text and action
        # columns sit side by side when wide and stack when not; Tab reads rail -> actions -> Change either way.
        self.panel = tk.Frame(self.content, bg=T.SURFACE, highlightthickness=d.border, highlightbackground=T.BORDER)
        self.panel.pack(fill="x")
        self.strip = tk.Frame(self.panel, bg=T.NOT_MEASURING[0], width=d.px(6))
        self.strip.pack(side="left", fill="y")
        inner = tk.Frame(self.panel, bg=T.SURFACE)
        inner.pack(side="left", fill="both", expand=True, padx=d.px(T.XXL), pady=d.px(T.XXL))
        self.layout = Columns(inner, d, max_cols=2, weights=(2, 1), two_at=(780, 740), sticky="nsew", bg=T.SURFACE)
        self.layout.pack(fill="x")
        text_cell, action_cell = self.layout.add(), self.layout.add()
        self.badge = StatusBadge(text_cell, d, "not_measuring")
        self.badge.pack(anchor="w", pady=(0, d.px(T.L)))
        self.panel_title = text_label(text_cell, d, "", style="hero", fg=T.TEXT_PRIMARY, bg=T.SURFACE, max_width=900)
        self.panel_title.pack(fill="x")
        self.panel_body = text_label(text_cell, d, "", style="hero_lead", fg=T.TEXT_SECONDARY, bg=T.SURFACE,
                                     max_width=680)
        self.panel_body.pack(fill="x", pady=(d.px(T.M), d.px(T.L)))
        self.session_row = tk.Frame(text_cell, bg=T.SURFACE)
        tk.Label(self.session_row, text=T.G_TIME, font=d.font("icon_small"), fg=T.TEXT_SECONDARY, bg=T.SURFACE).pack(
            side="left", padx=(0, d.px(T.S)))
        self.session_label = tk.Label(self.session_row, font=d.font("reading"), fg=T.TEXT_SECONDARY, bg=T.SURFACE,
                                      anchor="w")
        self.session_label.pack(side="left")
        self.actions = tk.Frame(action_cell, bg=T.SURFACE)
        self.buttons = {}
        # "This computer" along the foot of the card.
        tk.Frame(inner, bg=T.BORDER, height=d.border).pack(fill="x", pady=(d.px(T.XXL), d.px(T.L)))
        self.computer = tk.Frame(inner, bg=T.SURFACE)
        self.computer.pack(fill="x")
        tk.Label(self.computer, text="This computer", font=d.font("reading_strong"), fg=T.TEXT_PRIMARY, bg=T.SURFACE,
                 anchor="w").pack(fill="x", pady=(0, d.px(T.M)))
        self.facts = Columns(self.computer, d, max_cols=2, weights=(2, 1), bg=T.SURFACE, two_at=(780, 740))
        self.facts.pack(fill="x")
        sign_cell, kept_cell = self.facts.add(), self.facts.add()
        self.signin_label = tk.Label(sign_cell, text="Opens when you sign in to Windows", font=d.font("body"),
                                     fg=T.TEXT_SECONDARY, bg=T.SURFACE, anchor="w", justify="left")
        value_row = tk.Frame(sign_cell, bg=T.SURFACE)
        self.signin_value = tk.Label(value_row, font=d.font("reading_strong"), fg=T.TEXT_PRIMARY, bg=T.SURFACE,
                                     anchor="w")
        self.signin_value.pack(side="left", padx=(0, d.px(T.S)))
        self.signin_link = Button(value_row, d, "Change", lambda: shell.show_app_page("settings"), kind="quiet",
                                  parent_bg=T.SURFACE)
        self.signin_link.pack(side="left")
        self.kept_label = tk.Label(kept_cell, text="Where measurements are kept", font=d.font("body"),
                                   fg=T.TEXT_SECONDARY, bg=T.SURFACE, anchor="w", justify="left")
        # The sign-in value row is as tall as its quiet "Change" button (24 px); this row is given the same minimum height
        # so both values sit on one line when the two facts are side by side (RC3 review: a 3 px offset beside "Change").
        kept_row = tk.Frame(kept_cell, bg=T.SURFACE)
        kept_row.grid_rowconfigure(0, minsize=d.px(24))
        self.kept_value = tk.Label(kept_row, text="On this computer only", font=d.font("reading_strong"),
                                   fg=T.TEXT_PRIMARY, bg=T.SURFACE, anchor="w")
        self.kept_value.grid(row=0, column=0, sticky="w")
        self._fact_rows = ((self.signin_label, value_row), (self.kept_label, kept_row))
        self.facts.on_change = self._arrange_facts
        self.layout.on_change = self._on_layout
        self._arrange_facts(self.facts.cols)
        self._on_layout(self.layout.cols)
        # The supporting area: what is measured (the OB-3 wording, grouped), on the window background, no card.
        self.support = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.support.pack(fill="x", pady=(d.px(T.XXXL), d.px(T.XL)))
        tk.Label(self.support, text="What GuardianX measures", font=d.font("title"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w").pack(fill="x")
        text_label(self.support, d, MEASURES_LEAD, style="reading", fg=T.TEXT_SECONDARY, max_width=760).pack(
            fill="x", pady=(d.px(T.XS), d.px(T.L)))
        measure_columns(self.support, d, MEASURES, two_up=False).pack(fill="x")
        self.banner_widget = None
        self.notice_widget = None

    def _arrange_facts(self, cols):
        """Two facts side by side (label above value); stacked in a narrow card, each label left with its value right."""
        for label, value in self._fact_rows:
            label.pack_forget()
            value.pack_forget()
            if cols == 1:
                label.pack(side="left")
                value.pack(side="right")
            else:
                label.pack(fill="x")
                value.pack(fill="x", pady=(self.design.px(T.XS), 0))

    def _on_layout(self, cols):
        """Two columns: the actions sit in their own column, vertically centred. One: they sit under the text."""
        self.actions.pack_forget()
        if cols == 2:
            self.actions.pack(expand=True, anchor="w")      # left edge of the column, in line with the facts below
        else:
            self.actions.pack(fill="x", pady=(self.design.px(T.S), 0))
        self._pack_buttons()

    def _pack_buttons(self):
        """The main action first, End session apart from it: stacked 32 px below in the column, or at the far end of the
        row. End session is never inside the main action's footprint, so a double click cannot reach it."""
        d = self.design
        for b in self.buttons.values():
            b.pack_forget()
        two = self.layout.cols == 2
        for key, b in self.buttons.items():
            if key != "end":
                b.pack(side="top" if two else "left")
        end = self.buttons.get("end")
        if end is not None:
            if two:
                end.pack(side="top", anchor="w", pady=(d.px(T.XXL), 0))
            else:
                end.pack(side="right")

    # ------------------------------------------------------------------ lifecycle
    @property
    def controller(self):
        return getattr(self.shell.tray, "controller", None)

    def on_enter(self):
        if self.shell.stale_sessions and not self.shell.stale_banner_shown:
            self.shell.stale_banner_shown = True        # UXD-21: once, from the start-up count
            self.show_banner("warning", *STALE, dismissible=True)
            self.banner_kind = "stale"
        self.read_windows()
        self.observe()
        if self._tick is None:
            self._tick = self.after(OBSERVE_MS, self._on_tick)

    def on_leave(self):
        if self._tick is not None:
            try:
                self.after_cancel(self._tick)
            except tk.TclError:
                pass
            self._tick = None

    def destroy(self):
        self.on_leave()                              # no observe tick may outlive the page
        super().destroy()

    def _on_tick(self):
        self._tick = None
        if not self.winfo_exists() or self.shell.exited:
            return
        self.observe()
        self._tick = self.after(OBSERVE_MS, self._on_tick)

    # ------------------------------------------------------------------ the truth (R-13)
    def observe(self):
        """Re-reads the session state through observe() (lock-holding); never while an action runs."""
        if self.busy is not None:
            return
        controller = self.controller
        if controller is None:
            # A tray without the shared controller (a stand-in): show what it reports, read only.
            state_of = getattr(self.shell.tray, "session_state", None)
            self.render(_view_of(state_of() if state_of is not None else sc.IDLE), None)
            return
        seen = controller.observe(timeout=0.05)
        if seen is None:
            return                                   # an action holds the lock; try at the next tick
        if seen["ended_reason"] is not None:
            self.show_ended(seen["ended_reason"], seen["ended_at_ms"])
        self.render(_view_of(seen["state"]), seen["session_started_at_ms"])

    def render(self, view, started_at_ms):
        if view == self.view_state and started_at_ms == self.started_at_ms and self.buttons:
            return
        self.view_state, self.started_at_ms = view, started_at_ms
        if view in ("measuring", "paused") and self.banner_kind in ("stale", "ended"):
            # 4.3 review F8: those banners end "start a new session"; once one is open they are untrue.
            self.clear_banner()
        badge, title, body = PANEL[view]
        self.badge.set_state(badge)
        self.strip.configure(bg=STRIP[view])
        self.panel_title.configure(text=title)
        self.panel_body.configure(text=body)
        line = session_line(started_at_ms) if view in ("measuring", "paused") else ""
        self.session_label.configure(text=line)
        if line:
            self.session_row.pack(fill="x")
        else:
            self.session_row.pack_forget()
        keyboard_in_actions = self._focus_is_in_actions()
        for b in self.buttons.values():
            b.destroy()
        self.buttons = {}
        d = self.design
        specs = {
            "idle": (("start", "Start session", "primary", T.G_START),),
            "measuring": (("pause", "Pause", "secondary", T.G_PAUSE), ("end", "End session", "secondary", T.G_END)),
            "paused": (("resume", "Resume", "primary", T.G_START), ("end", "End session", "secondary", T.G_END)),
            "agreement": (("review", "Review the agreement", "primary", None),),
        }[view]
        active = getattr(self.shell.tray, "is_session_active", None)
        if view == "agreement" and active is not None and active():
            specs = specs + (("end", "End session", "secondary", T.G_END),)
        for key, text, kind, glyph in specs:
            self.buttons[key] = Button(self.actions, d, text, lambda k=key: self.act(k), kind=kind, glyph=glyph,
                                       parent_bg=T.SURFACE, size="normal" if key == "end" else "xl",
                                       min_width=None if key == "end" else ACTION_WIDTH)
        self._pack_buttons()
        if self.controller is None and view != "agreement":
            for b in self.buttons.values():
                b.set_enabled(False)
        if keyboard_in_actions:
            self._restore_focus()

    def _focus_is_in_actions(self):
        """True when the keyboard focus is on one of the action buttons, which render() is about to replace."""
        try:
            widget = self.focus_get()
        except (KeyError, tk.TclError):
            return False
        return widget is not None and str(widget).startswith(str(self.actions))

    def _restore_focus(self):
        """The focused button was replaced because the state changed, which would drop the focus to the window. Only
        Pause and Review the agreement may receive it (both are reversible and never end or start anything). Start and
        Resume are never focused by themselves (SI-13) and End session is never focused by a state change, so it cannot
        become easier to trigger; in those states the focus goes to the Home navigation item, as when the page is first
        shown."""
        target = next((self.buttons[key] for key in ("pause", "review") if key in self.buttons), None)
        if target is None or str(target.cget("takefocus")) in ("0", ""):
            shell = self.shell
            try:
                (shell.app_top if shell.compact else shell.app_rail).items["home"].focus_set()
            except (AttributeError, KeyError, tk.TclError):
                pass
            return
        target.focus_set()

    # ------------------------------------------------------------------ actions
    def act(self, key):
        if self.busy is not None or self.shell.flow_busy():
            return
        if key == "review":
            self.shell.reroute("H-4")             # the defensive action re-runs the router
            return
        if key == "end":
            Dialog(self.shell.root, self.design, END_TITLE, END_BODY,
                   buttons=(("Keep measuring", "keep", "secondary"), ("End session", "end", "primary")),
                   safe_value="keep", on_result=lambda v: v == "end" and self._run("end"))
            return
        self._run(key)

    def _run(self, key):
        controller = self.controller
        if controller is None or self.busy is not None:
            return
        job = {"start": controller.start, "pause": controller.pause, "resume": controller.resume,
               "end": controller.end}[key]
        self.busy = key
        self.shell.home_action = key
        button = self.buttons.get(key)
        for b in self.buttons.values():
            b.set_enabled(False)
        if button is not None:
            button.set_busy(BUSY[key])
        if not self.shell.worker.submit(job, lambda result, error: self._done(key, result, error)):
            # The single slot is busy: nothing was run; restore the confirmed state.
            self.busy = None
            self.shell.home_action = None
            self.view_state = None
            self.observe()

    def _done(self, key, result, error):
        self.busy = None
        self.shell.home_action = None
        pending, self._pending_reports = self._pending_reports, []
        if not self.winfo_exists():
            return
        self.view_state = None                       # force a repaint from the confirmed state
        if error is not None:
            notify.log(f"Home: {key} raised: {type(error).__name__}")
            self.show_action_banner("error", FAILED[key], FAILED_BODY[key])
        elif not result.ok:
            self._recent_failure = result.message
            actions = (("Try again", lambda: self._run("start"), "secondary"),) if key == "start" else ()
            self.show_action_banner("error", FAILED[key], FAILED_BODY[key], actions=actions)
        else:
            # A refusal is ok=True with what the controller said (G-2: never silent, 4.3 review F3): either
            # the reporter's message, which may arrive before or after this result, or the result's message.
            self.clear_action_banner()
            said = [r for r in pending if r[1] != result.message] or pending
            if said:
                self._show_report(*said[-1])
            elif result.message:
                self.show_action_banner("info", "GuardianX", result.message)
        self.observe()

    def show_controller_message(self, kind, message):
        """An injected reporter's message (the controller's own refusal or failure text)."""
        if self.busy is not None and self.busy != "signin":
            # Held only during Home's own SESSION action, whose _done shows it (4.3 review F9).
            self._pending_reports.append((kind, message))
            return
        if kind == "error" and message == self._recent_failure:
            return                                            # _done already showed this failure
        self._show_report(kind, message)

    def _show_report(self, kind, message):
        if "still finishing the previous session" in message:
            self.show_action_banner("info", "Still finishing your last session",
                                    "GuardianX is still finishing the previous session, so it did not start a new "
                                    "one. Please try Start session again in a moment.",
                                    actions=(("Try again", lambda: self._run("start"), "secondary"),))
        elif message == sc.GUARD_REFUSAL:
            self.show_action_banner("info", "GuardianX can’t start a session yet", message)
        else:
            self.show_action_banner("info" if kind == "info" else "error", "GuardianX", message)

    def show_action_banner(self, kind, title, body="", actions=()):
        self.clear_action_banner()
        self.action_banner = Banner(self.action_slot, self.design, kind, title, body, actions=actions,
                                    dismissible=True)
        self.action_banner.pack(fill="x", pady=(0, self.design.px(T.L)))

    def clear_action_banner(self):
        if self.action_banner is not None and self.action_banner.winfo_exists():
            self.action_banner.destroy()
        self.action_banner = None

    def show_ended(self, reason, ended_at_ms):
        at = datetime.fromtimestamp(ended_at_ms / 1000.0).strftime("%H:%M") if ended_at_ms else ""
        title = f"Your session ended at {at}" if at else "Your session ended"
        if reason and "keyboard" in reason:
            body = ("GuardianX stopped receiving keyboard input, so it ended the session to keep the recorded data "
                    "accurate. Nothing is being measured now. Start a new session to continue.")
        else:
            body = "Nothing is being measured now. Start a new session to continue."
        self.show_banner("warning", title, body, dismissible=True)
        self.banner_kind = "ended"

    def show_session_still_open(self):
        self.show_banner("info", "Your session is still open",
                         "End your session first, then try again.")

    # ------------------------------------------------------------------ banners
    def show_banner(self, kind, title, body="", actions=(), dismissible=False):
        self.clear_banner()
        self.banner_widget = Banner(self.banner_slot, self.design, kind, title, body, actions=actions,
                                    dismissible=dismissible)
        self.banner_widget.pack(fill="x", pady=(0, self.design.px(T.L)))

    def clear_banner(self):
        if self.banner_widget is not None and self.banner_widget.winfo_exists():
            self.banner_widget.destroy()
        self.banner_widget = None
        self.banner_kind = None

    # ------------------------------------------------------------------ the sign-in row and N1–N4
    def read_windows(self):
        try:
            self.windows = self.shell.windows_state()
        except Exception as exc:  # noqa: BLE001 - unreadable is "can't tell", never "on"
            notify.log(f"Home: the Windows sign-in state could not be read: {type(exc).__name__}")
            self.windows = CANT_TELL
        self.render_signin()

    def m3(self):
        try:
            value = self.shell.store.get_client_state("signin_window_choice")
        except Exception as exc:  # noqa: BLE001 - an unreadable decision is no decision (never "saved")
            notify.log(f"Home: the sign-in decision could not be read: {type(exc).__name__}")
            return ""
        return "" if value is None else str(value)

    def render_signin(self):
        text, notice = row_and_notice(self.m3(), self.windows)
        self.signin_value.configure(text=text)
        self.signin_link.set_text("Change" if text in ("On", "Off") else "Details")
        self.notice_id = notice if notice not in self.shell.dismissed_notices else None
        if self.notice_widget is not None and self.notice_widget.winfo_exists():
            self.notice_widget.destroy()
        self.notice_widget = None
        if self.notice_id is None:
            return
        n = self.notice_id
        actions = {
            "N1": (("Keep opening GuardianX when I sign in", lambda: self._signin(True), "secondary"),
                   ("Don’t open GuardianX when I sign in", lambda: self._signin(False), "secondary")),
            "N2": (("Turn it off again", lambda: self._signin(False), "secondary"),
                   ("Keep it on", self._keep_on, "secondary")),
            "N3": (("Open at sign-in", lambda: self._signin(True), "secondary"),
                   ("Don’t open at sign-in", lambda: self._signin(False), "secondary"),
                   ("Check again", self.read_windows, "quiet")),
            "N4": (("Check again", self.read_windows, "quiet"),
                   ("How to check in Windows", self._how_to_check, "quiet")),
        }[n]
        title, body = {"N1": N1, "N2": N2, "N3": N3, "N4": N4}[n]
        # Closing a notice hides it for this run and writes nothing (§2.10).
        self.notice_widget = Banner(self.notice_slot, self.design, "info" if n != "N2" else "warning", title, body,
                                    actions=actions, dismissible=True,
                                    on_dismiss=lambda k=n: self.shell.dismissed_notices.add(k))
        self.notice_widget.pack(fill="x", pady=(0, self.design.px(T.L)))

    def _how_to_check(self):
        if self.notice_widget is not None:
            text_label(self.notice_widget, self.design, HOW_TO_CHECK, style="small", fg=T.TEXT_SECONDARY,
                       bg=T.INFO[1]).pack(fill="x", padx=self.design.px(T.XXL), pady=(0, self.design.px(T.S)))

    def _signin(self, value):
        windows = self.windows
        ctl = self.shell.enrollment_controller()
        self._signin_job(lambda: ctl.apply_signin_choice(windows, value, True), value)

    def _keep_on(self):
        windows = self.windows
        ctl = self.shell.enrollment_controller()
        self._signin_job(lambda: ctl.keep_signin_decision("on", windows), True)

    def _signin_job(self, job, value):
        if self.busy is not None:
            return
        self.busy = "signin"
        if not self.shell.worker.submit(job, lambda r, e: self._signin_done(r, e, value)):
            self.busy = None

    def _signin_done(self, result, error, value):
        self.busy = None
        if not self.winfo_exists():
            return
        if error is not None:
            notify.log(f"Home: the sign-in change raised: {type(error).__name__}")
            self.show_signin_banner("error", "GuardianX couldn’t change this", "Nothing else was changed.")
        elif result.outcome == ec.PROGRESS_NOT_SAVED:
            self.show_signin_banner("error", "Your choice couldn’t be saved",
                             f"{WINDOWS_TRUE.get(result.windows_state, '')} Please try again, and contact the Tech "
                             "Support Team if this keeps happening.")
        elif result.outcome in (autostart.REFUSED, autostart.NOT_IN_EFFECT, autostart.UNVERIFIED):
            # 4.3 review F5: an unverified change is "can't tell", not a refusal (journeys §2.6).
            title = ("GuardianX couldn’t check whether Windows accepted this"
                     if result.outcome == autostart.UNVERIFIED else "Windows didn’t accept this")
            self.show_signin_banner("error", title,
                             f"{WINDOWS_TRUE.get(result.windows_state, '')} Your choice: "
                             f"{'open' if value else 'don’t open'} at sign-in.")
        else:
            self.clear_signin_banner()
        self.read_windows()


    # 4.3 review F9: a sign-in result has its own slot, so finishing a sign-in change never clears or
    # replaces a message that arrived meanwhile (G-2: nothing reported is lost).
    def show_signin_banner(self, kind, title, body="", actions=()):
        self.clear_signin_banner()
        self.signin_banner = Banner(self.signin_slot, self.design, kind, title, body, actions=actions,
                                    dismissible=True)
        self.signin_banner.pack(fill="x", pady=(0, self.design.px(T.L)))

    def clear_signin_banner(self):
        if self.signin_banner is not None and self.signin_banner.winfo_exists():
            self.signin_banner.destroy()
        self.signin_banner = None


def _view_of(state):
    if state == sc.ACTIVE_COLLECTING:
        return "measuring"
    if state == sc.ACTIVE_PAUSED:
        return "paused"
    if state == sc.CONSENT_REQUIRED:
        return "agreement"
    return "idle"

