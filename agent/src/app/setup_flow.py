"""The SETUP flow host: in-flow navigation, close rules and worker operations (Phase 4 Stage 4.2).

`.claude/phase3/UX_USER_JOURNEYS.md` §2.4–§2.9 and `UX_INTERACTION_MODEL.md` §2.3–§2.4, §3.2–§3.4:
- The launch router chooses only the FIRST page (`start(route)`); every later page is chosen by the
  flow's own transition table (`go()`), never by the router (SP-11).
- Home is reached only through `shell.authorize_home()` (SP-8).
- Every write runs on the shell's single-slot worker; while one runs, the page is busy, Enter and
  Back do nothing, and closing the window is DEFERRED until it returns (EN-3, EN-4).
- X follows the table of interaction model §2.3 for the page and state showing.
"""

from .. import consent_gate
from ..enrollment_controller import EnrollmentController
from ..sync.enroll_client import DEV_STUB_KIND
from ..ui import notify
from . import router
from .facts import read_facts

GENERIC_FAILURE = ("GuardianX hit a problem", "Nothing is being measured. Please try again, and contact the Tech "
                   "Support Team if this keeps happening.")

LEAVE_SETUP = ("Leave setup?", "Nothing you’ve entered has been saved. Next time you open GuardianX, setup starts "
               "from the beginning.")
CLOSE_UNSAVED_ACCOUNT = ("Close GuardianX?", "Setup couldn’t be saved on this computer. If you close now, "
                         "GuardianX will explain what to do the next time it opens.")
CLOSE_WITHOUT_AGREEING = ("Close GuardianX without agreeing?", "GuardianX won’t measure anything until you agree. "
                          "Your setup and everything already recorded are kept. It will ask again next time you "
                          "open it.")
CLOSE_DEFERRED = "GuardianX will close when this finishes"


class SetupFlow:
    def __init__(self, shell):
        self.shell = shell
        if shell.enrollment is None:
            shell.enrollment = EnrollmentController(shell.store, shell.install_id, shell.device_id,
                                                    client=shell._enroll_client)
        self.ctl = shell.enrollment
        self.page = None
        self.key = None
        self.busy = False
        self.close_requested = False
        self.review_return = False
        self.reconsent_cause = ""
        self.dialog = None

    # ------------------------------------------------------------------ entry from the router
    def start(self, route):
        """The first page for a launch-router route (journeys §2.3). Called by the shell only."""
        if route == router.R0_ENROLLMENT_RECOVERY:
            kind = self.ctl.enrollment_attempt_kind()
            self.go("RS-8" if kind == DEV_STUB_KIND else "RS-8b")
        elif route == router.R1_ONBOARDING_START:
            self.ctl.reset_draft()
            self.go("OB-1")
        elif route == router.R2_RECONSENT_STEP1:
            self.reconsent_cause = read_facts(self.shell.store, self.shell.install_id).agreement
            self.go("RC-1")
        elif route == router.R2B_RECONSENT_STEP2:
            self.reconsent_cause = read_facts(self.shell.store, self.shell.install_id).reconsent_pending
            self.go("RC-2", banner="resumed")
        elif route == router.R3_ONBOARDING_SIGNIN:
            self.go("OB-8", banner="welcome_back")
        elif route == router.R4_ONBOARDING_SESSIONS:
            self.go("OB-9", banner="welcome_back")
        elif route == router.R5M_SIGNIN_QUESTION:
            self.go("SI-F")
        else:
            raise router.RouterError(f"no setup page for route {route}")

    # ------------------------------------------------------------------ in-flow navigation
    def go(self, key, **options):
        """Shows a page by the flow's own table. Never consults the launch router (SP-11)."""
        from .setup_pages import PAGES, build_host

        shell = self.shell
        if self.page is not None:
            try:
                self.page.on_leave()
            except Exception as exc:  # noqa: BLE001 - leaving must not trap the participant; logged
                notify.log(f"setup: leaving {self.key} failed: {type(exc).__name__}")
        self.close_dialog()
        shell._clear_hosts()
        page_cls = PAGES[key]
        host, page = build_host(shell, self, page_cls, options)
        shell.setup_host = host
        shell.mode = "setup"
        shell.page = key
        self.key = key
        self.page = page
        page.on_enter()
        shell._show_window()
        return page

    def request_home(self, caller, hidden=False):
        """A flow asks for Home: only authorize_home() may answer (journeys §2.4)."""
        self.close_dialog()
        shown = self.shell.authorize_home(caller)
        if shown:
            self.page = None
            self.key = None
            if hidden:
                self.shell.hide()
        return shown

    # ------------------------------------------------------------------ operations on the worker
    def run(self, job, done, busy_text=None):
        """Runs job() on the single-slot worker; done(result) runs on the Tk thread afterwards.
        Returns False (and does nothing) while another operation is running."""
        if self.busy:
            return False
        page = self.page
        self.busy = True
        page.set_busy(True, busy_text)
        if not self.shell.worker.submit(job, lambda result, error: self._finish(page, result, error, done)):
            self.busy = False
            page.set_busy(False)
            return False
        return True

    def _finish(self, page, result, error, done):
        self.busy = False
        if self.shell.exited:
            return
        if page is self.page:
            page.set_busy(False)
        if error is not None:
            # Never the payload or any field value: the type only (secrets are never logged).
            notify.log(f"setup: an operation on {self.key} failed: {type(error).__name__}")
            if self.page is not None:
                self.page.show_banner("error", *GENERIC_FAILURE)
        else:
            done(result)
        if self.close_requested:
            self.close_requested = False
            self.on_close()

    # ------------------------------------------------------------------ keys and close
    def on_enter_key(self):
        if self.busy or self.page is None or self.dialog is not None:
            return
        self.page.primary()

    def on_escape(self):
        if self.busy or self.page is None or self.dialog is not None:
            return
        self.page.back()

    def on_close(self):
        """X in SETUP (interaction model §2.3)."""
        if self.page is None:
            self.shell.exit()
            return
        if self.busy:
            # EN-4: deferred until the operation returns, then the rule for the outcome applies.
            self.close_requested = True
            self.page.show_close_deferred()
            return
        if self.dialog is not None:
            return
        self.page.close()

    def confirm_close(self, title, body, safe="Stay", consequential="Leave setup", on_confirm=None):
        from ..ui.design.widgets import Dialog

        def result(value):
            self.dialog = None
            if value == "go":
                (on_confirm or self.shell.exit)()

        self.dialog = Dialog(self.shell.root, self.shell.design, title, body,
                             buttons=((safe, "stay", "secondary"), (consequential, "go", "primary")),
                             safe_value="stay", on_result=result)
        return self.dialog

    def close_dialog(self):
        if self.dialog is not None:
            try:
                self.dialog.finish("stay")
            except Exception:  # noqa: BLE001 - already gone
                self.dialog = None
            self.dialog = None

    def exit(self):
        self.shell.exit()

    # ------------------------------------------------------------------ facts for pages
    def windows_state(self):
        """The live Windows state (journeys §2.6), read on entry and on Check again; an error is
        "can't tell", never "on"."""
        from ..platform import autostart

        try:
            return self.shell.windows_state()
        except Exception as exc:  # noqa: BLE001 - unreadable is "can't tell"
            notify.log(f"setup: the Windows sign-in state could not be read: {type(exc).__name__}")
            return autostart.EFFECTIVE_UNKNOWN

    def setup_finished(self):
        return read_facts(self.shell.store, self.shell.install_id).setup_finished

    def agreement_version(self):
        return consent_gate.CONSENT_VERSION
