"""Settings (Phase 4 Stage 4.4): the sign-in window preference, account, taking part, support information.

Sources: gallery `app.html` ST-1…ST-6; `UX_USER_JOURNEYS.md` §2.6 (one control, four read states; "after an
attempted change"; "Settings never infers a decision"), §2.10 (W1–W9); `UX_REQUIREMENTS_TRACEABILITY.md`
REQ-SI (SI-2, SI-6, SI-7, SI-8, SI-14), REQ-WD; `UX_DECISIONS_AND_GAPS.md` r6.7 (D5: no in-app withdrawal
action) and the 2026-10-14 Support-information decision (log file location only).

- The Windows state is read live on entry and on *Check again*; opening, re-reading and leaving the page
  write nothing (C30).
- Every write goes through the enrollment controller (no second write path): a toggle of a VERIFIED
  on/off value, or an explicit button. "Off in Windows settings" offers no write action at all (SI-14), and
  neither it nor "can't tell" ever offers *Apply my choice again* (r5).
- After a change the control shows the READ-BACK state: "Saved." only when applied; a refused change snaps
  back with the reason (ST-4); an unverified one is "can't tell" (ST-5).
"""

import tkinter as tk
from datetime import datetime

from .. import consent_gate
from .. import enrollment_controller as ec
from ..platform import autostart
from ..ui import notify
from ..ui.design import tokens as T
from ..ui.design.widgets import Banner, Button, Checkbox, text_label
from .home_page import WINDOWS_TRUE
from .pages import Page
from .setup_pages import (CANT_TELL_TITLE, CHECK_AGAIN, DONT_OPEN, DONT_OPEN_AT_SIGNIN, EXPLICIT_TEXT,
                          KEEP_OPENING, OFF_IN_SETTINGS_TITLE, OPEN_AT_SIGNIN, SIGNIN_LABEL)

ON, OFF = autostart.EFFECTIVE_ENABLED, autostart.EFFECTIVE_DISABLED
OFF_IN_SETTINGS, CANT_TELL = autostart.EFFECTIVE_DISABLED_IN_WINDOWS, autostart.EFFECTIVE_UNKNOWN

# ----------------------------------------------------------------------------- copy (gallery ST-1…ST-6)
SIGNIN_HEADING = "When you sign in to Windows"
STATE_LINE = {ON: "On — Windows will open GuardianX when you sign in.",
              OFF: "Off — GuardianX won’t open by itself when you sign in."}
SUPPORT = ("GuardianX opens its window so you can start a session when you’re ready. It won’t start measuring "
           "until you select Start session. This is separate from your study agreement.")
APPLYING = "Applying…"
SAVED = "Saved. "
NOT_ACCEPTED = "Windows didn’t accept this change"
NOT_ACCEPTED_BODY = ("GuardianX couldn’t change whether it opens when you sign in. Nothing else was changed, and "
                     "it is still {state}. You can try again.")
NOT_ACCEPTED_UNKNOWN = "GuardianX couldn’t change whether it opens when you sign in. Nothing else was changed."
UNVERIFIED_TITLE = "GuardianX couldn’t check whether Windows accepted this"
NOT_SAVED_TITLE = "Your choice couldn’t be saved"
FAILED_TITLE = "GuardianX couldn’t change this"
BUSY_TITLE = "GuardianX is busy"
BUSY_BODY = "It is finishing something else, so nothing was changed. Please try again in a moment."
CANT_TELL_BODY = ("It couldn’t read whether Windows will open it when you sign in, so it can’t show the current "
                  "setting.")
CHOOSE_EITHER = "You can choose either option."
SAVED_DONT_OPEN = "Your choice: don’t open (saved). GuardianX can’t confirm Windows applied it."
YOU_CHOSE_ON = "You chose to have GuardianX open when you sign in, but it"
OFF_IN_SETTINGS_REST = ("is turned off in Windows’ Startup settings, so Windows won’t open it. GuardianX won’t "
                        "change that for you. To turn it back on, use Windows Settings › Apps › Startup.")
MISMATCH_TITLE = "Your choice isn’t set in Windows"
MISMATCH_BODY = {"on": "You chose to have GuardianX open when you sign in, but Windows isn’t set to do that now.",
                 "off": "You chose not to have GuardianX open when you sign in, but Windows is still set to open it."}
APPLY_AGAIN = "Apply my choice again"
KEEP = {"on": "Keep it off", "off": "Keep it on"}           # keeps what Windows has: M3 only, no write

ACCOUNT_HEADING = "Your setup"
# Phase 5 PD-4 (r6.14): the development stub creates no study account, so Settings must not say one is set up.
ACCOUNT_SET_UP = "Finished on this computer — development build, no study account"
TAKING_PART_HEADING = "Taking part"
# 2026-10-21 (finding N1, Policy P02/P04/P05; owner decision O-5): D5 / UXD-11(b) ("no in-app withdrawal action") is
# superseded. Withdrawal and deletion are now one control; what the study team holds stays a placeholder (C14).
TAKING_PART = ("You can stop taking part at any time. Withdraw and delete removes everything GuardianX saved on this "
               "computer — the summaries, their backups, the log and the key that protects them — and closes "
               "GuardianX. It can’t be undone.")
WITHDRAW_BUTTON = "Withdraw and delete my data…"
TEAM_COPIES_PLACEHOLDER = "[ How to ask the study team about copies they hold — not yet provided ]"
CONTACT_PLACEHOLDER = "[ Study team contact route — not yet provided ]"
SUPPORT_HEADING = "Support information"
# P12 (2026-10-21, N10, O-5): what goes to support is a sanitised file made by GuardianX, never the raw log.
SUPPORT_TEXT = ("If the Tech Support Team asks for it, save a support file and send that. It holds GuardianX’s recent "
                "technical messages with folder paths and your Windows user name removed — never your measurements.")
SUPPORT_BUTTON = "Save a support file…"
SUPPORT_SAVED = "Support file saved."
SUPPORT_NOT_SAVED = "The support file couldn’t be saved"


def accepted_text(store):
    """'Accepted 10 Oct 2026' from the stored consent fact, in local time; 'Accepted' if unreadable."""
    try:
        at = datetime.fromisoformat(str(store.get_client_state(consent_gate.CONSENT_AGREED_AT_KEY))).astimezone()
    except Exception as exc:  # noqa: BLE001 - R2-F2: any unreadable fact degrades to "Accepted"; logged
        notify.log(f"Settings: the agreement date could not be read: {type(exc).__name__}")
        return "Accepted"
    return f"Accepted {at.day} {at:%b %Y}"


def placeholder(parent, design, text, bg=T.BG_WINDOW):
    """A marked gap: small tertiary text in a hairline box, as the Welcome page draws it."""
    return tk.Label(parent, text=text, font=design.font("small"), fg=T.TEXT_TERTIARY, bg=T.SURFACE, anchor="w",
                    highlightthickness=design.border, highlightbackground=T.BORDER, padx=design.px(T.S),
                    pady=design.px(T.XS))


class SettingsPage(Page):
    key = "settings"
    max_width = T.WIDE_WIDTH        # the same column as Home and About, so the pages share one right edge (RC3 review)
    align = "center"
    vcenter = False

    def __init__(self, parent, design, shell):
        super().__init__(parent, design)
        self.shell = shell
        self.windows = None
        self.busy = False
        self.saved = False              # the last change was applied and read back ("Saved.")
        self.last_change = None         # the value of the last Windows change, for ST-4's Try again
        self.refusal_shown = False      # V3-2, R1-F2: ST-4 or "not saved" is explaining, so ST-6b's line waits
        self.result_banner = None
        self.area = None
        self.checkbox = None
        self.controls = []
        self.state_line = None
        d = design
        self.title("Settings")
        self.result_slot = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.result_slot.pack(fill="x")
        self._heading(SIGNIN_HEADING)
        self.signin_slot = tk.Frame(self.content, bg=T.BG_WINDOW)
        self.signin_slot.pack(fill="x", pady=(0, d.px(T.XL)))

        self._heading(ACCOUNT_HEADING)
        box = self._panel()
        self._fact(box, "Setup", ACCOUNT_SET_UP)
        row = self._fact(box, "Study agreement", accepted_text(shell.store))
        Button(row, d, "Read it", shell.show_agreement, kind="quiet", parent_bg=T.SURFACE).pack(side="right")

        self._heading(TAKING_PART_HEADING)
        text_label(self.content, d, TAKING_PART, fg=T.TEXT_SECONDARY).pack(fill="x", pady=(0, d.px(T.S)))
        self.withdraw_button = Button(self.content, d, WITHDRAW_BUTTON, shell.request_withdrawal, kind="secondary")
        self.withdraw_button.pack(anchor="w", pady=(0, d.px(T.S)))
        placeholder(self.content, d, TEAM_COPIES_PLACEHOLDER).pack(anchor="w", pady=(0, d.px(T.S)))
        placeholder(self.content, d, CONTACT_PLACEHOLDER).pack(anchor="w", pady=(0, d.px(T.XL)))

        self._heading(SUPPORT_HEADING)
        text_label(self.content, d, SUPPORT_TEXT, fg=T.TEXT_SECONDARY).pack(fill="x", pady=(0, d.px(T.S)))
        self.support_button = Button(self.content, d, SUPPORT_BUTTON, self.save_support_file, kind="secondary")
        self.support_button.pack(anchor="w", pady=(0, d.px(T.XL)))

    # P12: writes the sanitised support file where the participant chooses. Takes an optional chooser (tests);
    # returns the path written, or None when cancelled or refused.
    def save_support_file(self, choose=None):
        from tkinter import filedialog

        from .. import logsafe

        choose = choose or (lambda: filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(), title=SUPPORT_BUTTON.rstrip("…"), defaultextension=".txt",
            initialfile="GuardianX-support.txt", filetypes=(("Text file", "*.txt"),)))
        target = choose()
        if not target:
            return None
        try:
            text = logsafe.support_text(notify.LOG_PATH, "not recorded in this development build",
                                        facts={"agreement_version": consent_gate.CONSENT_VERSION})
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            notify.log(f"Settings: the support file could not be written: {type(exc).__name__}")
            self.show_result("error", SUPPORT_NOT_SAVED, "Please choose another folder and try again.")
            return None
        self.show_result("info", SUPPORT_SAVED)
        return target

    # ------------------------------------------------------------------ layout helpers
    def _heading(self, text):
        tk.Label(self.content, text=text, font=self.design.font("section"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW,
                 anchor="w").pack(fill="x", pady=(self.design.px(T.S), self.design.px(T.M)))

    def _panel(self):
        d = self.design
        box = tk.Frame(self.content, bg=T.SURFACE, highlightthickness=d.border, highlightbackground=T.BORDER)
        box.pack(fill="x", pady=(0, d.px(T.XL)))
        return box

    def _fact(self, box, label, value, style="body_strong"):
        d = self.design
        row = tk.Frame(box, bg=T.SURFACE)
        row.pack(fill="x", padx=d.px(T.L), pady=d.px(T.S))
        tk.Label(row, text=label, font=d.font("body"), fg=T.TEXT_SECONDARY, bg=T.SURFACE, anchor="w",
                 width=16).pack(side="left")
        if value:
            tk.Label(row, text=value, font=d.font(style), fg=T.TEXT_PRIMARY, bg=T.SURFACE, anchor="w",
                     justify="left").pack(side="left")
        return row

    # ------------------------------------------------------------------ lifecycle
    def on_enter(self):
        self.saved = False
        self.clear_result()
        self.read_windows()

    def read_windows(self):
        """Live read (on entry and Check again). Writes nothing; unreadable is "can't tell", never "on"."""
        if self.busy:
            return
        self.refusal_shown = False
        try:
            self.windows = self.shell.windows_state()
        except Exception as exc:  # noqa: BLE001 - unreadable is "can't tell" (SI-6)
            notify.log(f"Settings: the Windows sign-in state could not be read: {type(exc).__name__}")
            self.windows = CANT_TELL
        self.render()

    def m3(self):
        try:
            value = self.shell.store.get_client_state("signin_window_choice")
        except Exception as exc:  # noqa: BLE001 - an unreadable decision is no decision (never "saved")
            notify.log(f"Settings: the sign-in decision could not be read: {type(exc).__name__}")
            return ""
        return "" if value is None else str(value)

    # ------------------------------------------------------------------ the sign-in section (§2.6)
    def render(self):
        d = self.design
        had_focus = self._focus_inside_area()
        if self.area is not None and self.area.winfo_exists():
            self.area.destroy()
        self.area = tk.Frame(self.signin_slot, bg=T.BG_WINDOW)
        self.area.pack(fill="x")
        self.checkbox, self.controls, self.state_line = None, [], None
        m3, windows = self.m3(), self.windows
        decision = m3 if m3 in ("on", "off") else "none"
        if windows == OFF_IN_SETTINGS:
            # ST-6a: guidance and Check again only — no switch, no write action of any kind (SI-14).
            body = (YOU_CHOSE_ON if decision == "on" else "It") + " " + OFF_IN_SETTINGS_REST
            self._banner("warning", OFF_IN_SETTINGS_TITLE, body, ((CHECK_AGAIN, self.read_windows, "quiet"),))
        elif windows == CANT_TELL:
            # ST-5: no box can say "I don't know"; two explicit choices and Check again. W8b names the
            # saved "don't open" and never claims Windows applied it.
            body = f"{CANT_TELL_BODY} {SAVED_DONT_OPEN if decision == 'off' else CHOOSE_EITHER}"
            self._banner("info", CANT_TELL_TITLE, body,
                         ((OPEN_AT_SIGNIN, lambda: self._apply(True), "secondary"),
                          (DONT_OPEN_AT_SIGNIN, lambda: self._apply(False), "secondary"),
                          (CHECK_AGAIN, self.read_windows, "quiet")))
        elif windows == ON and decision == "none":
            # SI-2 / UXD-29: on with no visible-launch decision -> no box, no default, two explicit buttons.
            text_label(self.area, d, EXPLICIT_TEXT).pack(fill="x", pady=(0, d.px(T.M)))
            row = tk.Frame(self.area, bg=T.BG_WINDOW)
            row.pack(anchor="w")
            for text, command in ((KEEP_OPENING, lambda: self._keep("on")), (DONT_OPEN, lambda: self._apply(False))):
                b = Button(row, d, text, command, kind="secondary")
                b.pack(side="left", padx=(0, d.px(T.S)))
                self.controls.append(b)
            self.state_line = tk.Label(self.area, font=d.font("small"), fg=T.TEXT_TERTIARY, bg=T.BG_WINDOW,
                                       anchor="w")
            self.state_line.pack(fill="x", pady=(d.px(T.XS), 0))
        else:
            if (decision, windows) in (("on", OFF), ("off", ON)) and not self.refusal_shown:
                # ST-6b and its mirror (SI-8): two explicit actions, never applied by themselves.
                self._banner("warning", MISMATCH_TITLE, MISMATCH_BODY[decision],
                             ((APPLY_AGAIN, lambda: self._apply(decision == "on"), "secondary"),
                              (KEEP[decision], lambda: self._keep("on" if windows == ON else "off"), "secondary")))
            self.checkbox = Checkbox(self.area, d, SIGNIN_LABEL, checked=windows == ON, on_change=self._toggled)
            self.checkbox.pack(fill="x", anchor="w")
            self.controls.append(self.checkbox)
            self.state_line = tk.Label(self.area, text=(SAVED if self.saved else "") + STATE_LINE[windows],
                                       font=d.font("body_strong"), fg=T.TEXT_PRIMARY, bg=T.BG_WINDOW, anchor="w",
                                       justify="left", wraplength=d.px(T.READING_WIDTH))
            self.state_line.pack(fill="x", padx=(d.px(24), 0), pady=(d.px(T.XS), 0))
            text_label(self.area, d, SUPPORT, fg=T.TEXT_SECONDARY).pack(fill="x", padx=(d.px(24), 0),
                                                                        pady=(d.px(T.XS), 0))
        if had_focus:
            self._focus_first()

    def _banner(self, kind, title, body, actions):
        b = Banner(self.area, self.design, kind, title, body, actions=actions)
        b.pack(fill="x", pady=(0, self.design.px(T.M)))
        self.controls.extend(w for w in _walk(b) if isinstance(w, Button))

    def _focus_inside_area(self):
        try:
            w = self.focus_get()
        except (KeyError, tk.TclError):
            return False
        while w is not None:
            if w is self.area:
                return True
            w = getattr(w, "master", None)
        return False

    def _focus_first(self):
        for w in _walk(self.area):
            if isinstance(w, (Button, Checkbox)):
                w.focus_set()
                return

    # ------------------------------------------------------------------ actions (explicit only, SI-7)
    def _toggled(self, value):
        # A toggle of a verified on/off value is an explicit change (§2.6 "Settings").
        windows = self.windows
        ctl = self.shell.enrollment_controller()
        self._run(lambda: ctl.apply_signin_choice(windows, value, True), value)

    def _apply(self, value):
        windows = self.windows
        ctl = self.shell.enrollment_controller()
        self._run(lambda: ctl.apply_signin_choice(windows, value, True), value)

    def _keep(self, value):
        windows = self.windows
        ctl = self.shell.enrollment_controller()
        self._run(lambda: ctl.keep_signin_decision(value, windows), None)

    def _try_again(self):
        value = self.last_change
        ctl = self.shell.enrollment_controller()
        self._run(lambda: ctl.retry_windows_change(value), value)

    def _run(self, job, value):
        if self.busy:
            return
        self.busy = True
        self.saved = False              # R1-F3: a new request never inherits the previous "Saved."
        self.clear_result()
        if value is not None:
            self.last_change = value
        for c in self.controls:
            c.set_enabled(False)
        if self.state_line is not None:
            # ST-2: the requested value shows only while "Applying…" is visible; then the read-back value.
            self.state_line.configure(text=APPLYING)
        if not self.shell.worker.submit(job, lambda r, e: self._done(r, e, value)):
            self.busy = False
            self.show_result("info", BUSY_TITLE, BUSY_BODY)
            self.render()

    def _done(self, result, error, value):
        self.busy = False
        if not self.winfo_exists():
            return
        self.saved = False
        if error is not None:
            notify.log(f"Settings: the sign-in change raised: {type(error).__name__}")
            self.show_result("error", FAILED_TITLE, "Nothing else was changed.")
            self.read_windows()
            return
        self.windows = result.windows_state
        if result.outcome == ec.PROGRESS_NOT_SAVED:
            self.show_result("error", NOT_SAVED_TITLE,
                             f"{WINDOWS_TRUE.get(result.windows_state, '')} Please try again, and contact the "
                             "Tech Support Team if this keeps happening.")
            self.refusal_shown = True     # R1-F2: no mismatch prompt built on the decision that was not saved
        elif result.outcome in (autostart.REFUSED, autostart.NOT_IN_EFFECT) and result.windows_state == OFF_IN_SETTINGS:
            pass                          # R1-F1: ST-6a explains it and offers no write action (SI-14, C10)
        elif result.outcome in (autostart.REFUSED, autostart.NOT_IN_EFFECT):
            state = {ON: "on", OFF: "off"}.get(result.windows_state)
            body = NOT_ACCEPTED_BODY.format(state=state) if state else NOT_ACCEPTED_UNKNOWN
            self.show_result("error", NOT_ACCEPTED, body, actions=(("Try again", self._try_again, "secondary"),))
            self.refusal_shown = True
        elif result.outcome == autostart.UNVERIFIED:
            self.show_result("error", UNVERIFIED_TITLE,
                             f"Your choice: {'open' if value else 'don’t open'} at sign-in.")
        else:
            self.saved = True             # applied and read back, or a decision recorded with no write
        self.render()

    # ------------------------------------------------------------------ the result banner (ST-4 etc.)
    def show_result(self, kind, title, body="", actions=()):
        self.clear_result()
        self.result_banner = Banner(self.result_slot, self.design, kind, title, body, actions=actions,
                                    dismissible=True, on_dismiss=self._result_dismissed)
        self.result_banner.pack(fill="x", pady=(0, self.design.px(T.L)))

    def _result_dismissed(self):
        self.result_banner = None
        if self.refusal_shown:
            self.refusal_shown = False
            self.render()

    def clear_result(self):
        if self.result_banner is not None and self.result_banner.winfo_exists():
            self.result_banner.destroy()
        self.result_banner = None


def _walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _walk(child)
