"""Asking an already-enrolled participant to accept the agreement again (NEW-A5).

Decisions D8/D9 make collection conditional on a stored consent fact that still matches
this build's CONSENT_VERSION and this installation. Three things can invalidate it: the
fact is missing (an enrollment from before it was recorded), the agreement text has been
revised in a new build, or GuardianX has been installed again — which is the case that
started all of this, because `~/.guardianx` survives an uninstall and the enrollment row
in it used to be enough to start collecting.

Without a way to agree again, that gate would brick the application: an enrolled
participant whose consent no longer applies would be refused forever. So this screen
exists, and it is deliberately the smallest thing that can be correct — the SAME
`ConsentScreen` the wizard shows, on its own, with no other screen and no re-enrollment.
Nothing about the participant's account, recovery questions or buffered epochs is
touched; the only outcome is a new consent fact, or none.

Its visual design is therefore whatever `ConsentScreen` already is. Redesigning it
belongs to the UX work (R3) along with the rest of the screens, and the withdrawal
control a participant will eventually need (D11, deferred to R3).
"""

import tkinter as tk

from ... import consent_gate
from ...platform import autostart
from .. import notify
from ..icons import load_window_icon_photo
from ..theme import BG_DARK, apply_theme
from .consent import CONSENT_VERSION, ConsentScreen
from .startup_pref import StartupPrefScreen

# The sentence that closes the startup card here. Unlike onboarding, this screen applies
# the choice to Windows as soon as it is made, so it says so.
RECONSENT_STARTUP_NOTE = (
    "This is asked again because GuardianX was installed again on this computer, "
    "which cleared the previous setting. It is applied as soon as you continue, and "
    "you can change it later from the GuardianX Settings window."
)


class ReconsentFlow:
    """The agreement, then the startup question, for an already-enrolled participant.

    Two steps, in this order and never merged, because they are two different things
    (NEW-B6): agreeing to the study is what permits collection, and starting with
    Windows is a convenience. Closing the window at step 2 therefore keeps the
    agreement and leaves Windows alone -- it does not withdraw consent, and it does not
    guess an answer to a question the participant did not answer.
    """

    def __init__(self, root=None, store=None):
        self._store = store
        self._owns_root = root is None
        self.root = tk.Tk() if self._owns_root else root
        self.agreed = False

        self.root.title("GuardianX — Study Agreement")
        self.root.geometry("640x620")
        # Same floor as the wizard: a fixed window silently hides whatever does not
        # fit, which is how the primary buttons came to be off-screen (H1).
        self.root.resizable(True, True)
        self.root.minsize(560, 480)
        self.root.configure(bg=BG_DARK)
        apply_theme(self.root)

        self.window_icon = None
        try:
            self.window_icon = load_window_icon_photo(self.root)
            self.root.iconphoto(True, self.window_icon)
        except Exception as exc:  # noqa: BLE001 - cosmetic, but never silently ignored
            notify.log(f"could not set the re-consent window icon: {type(exc).__name__}: {exc}")

        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (width // 2)
        y = (self.root.winfo_screenheight() // 2) - (height // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

        # startup_pref starts False: an uninstall removed the Run value, and the
        # previous installation's answer is not an answer about this one (NEW-B6).
        #
        # Decided twice on purpose. This seed and the `default=False` that
        # _mount_startup_question passes are each sufficient on their own, so a later
        # edit to either one cannot quietly re-tick the box. Each therefore hides the
        # other from the tests, and two tests exist to separate them:
        # test_reconsent_asks_about_startup_and_defaults_to_unchecked pins this seed,
        # and test_the_reconsent_mount_asks_for_unticked_even_without_the_seeded_state
        # removes it so that only the argument can decide.
        self.state = {
            "consent_agreed": False,
            "consent_version": CONSENT_VERSION,
            "startup_pref": False,
        }
        self.step = 1
        self._container = tk.Frame(self.root, bg=BG_DARK)
        self._container.pack(fill="both", expand=True)
        self._screen = ConsentScreen(
            self._container, state=self.state, on_next=self._handle_agreed, on_back=None
        )
        self._screen.pack(fill="both", expand=True)
        self.root.update_idletasks()

    # Records the new agreement and closes. Takes nothing; returns nothing.
    #
    # ConsentScreen only calls this once its checkbox is ticked, so reaching here IS
    # the participant agreeing. Closing the window without agreeing leaves `agreed`
    # False and writes nothing, which keeps the gate closed.
    def _handle_agreed(self):
        # Guarded because Tk swallows exceptions from a widget callback: nothing
        # installs `report_callback_exception`, so a locked or read-only buffer made
        # this button do nothing at all, with no log line and no message — the same
        # class of silent failure as G-2 (finding F-5, 2026-10-09). It fails closed
        # (no consent fact is recorded, so the gate stays shut), but the participant
        # must be told why pressing the button achieved nothing.
        try:
            written = consent_gate.record(
                self._store, version=self.state.get("consent_version", CONSENT_VERSION)
            )
        except Exception as exc:  # noqa: BLE001 - reported, never swallowed
            notify.log(f"could not record the agreement: {type(exc).__name__}: {exc}")
            notify.show_error(
                "GuardianX could not save your agreement, so it has not started "
                "measuring anything.\n\n"
                "Nothing on this computer was changed. Please try again, and tell the "
                "study team if this keeps happening.",
                title="GuardianX — your agreement was not saved",
            )
            return
        self.agreed = True
        notify.log(
            "the participant accepted the study agreement again "
            f"(version {written[consent_gate.CONSENT_VERSION_KEY]})"
        )
        self._mount_startup_question()

    # Replaces the agreement with the startup question. Takes nothing; returns nothing.
    #
    # The agreement is already recorded by the time this runs, so nothing here can cost
    # the participant their consent -- including closing the window.
    def _mount_startup_question(self):
        self.step = 2
        if self._screen is not None:
            self._screen.destroy()
        self.root.title("GuardianX — Starting with Windows")
        self._screen = StartupPrefScreen(
            self._container,
            state=self.state,
            on_next=self._handle_startup_done,
            on_back=None,
            step=2,
            total_steps=2,
            default=False,
            note=RECONSENT_STARTUP_NOTE,
        )
        self._screen.pack(fill="both", expand=True)
        self.root.update_idletasks()

    # Applies the answer to Windows and closes. Takes nothing; returns nothing.
    #
    # Guarded and verified, for the two separate reasons NEW-B6 exists. Guarded because
    # Tk swallows exceptions from a widget callback, so a refused registry write would
    # make Continue do nothing at all. Verified because `set_autostart` can return
    # without having changed anything, and telling a participant their choice was
    # applied when GuardianX will not launch at the next login is the same silent
    # failure in a new place. What is persisted is what is actually in effect, never
    # what was asked for.
    def _handle_startup_done(self):
        wanted = bool(self.state.get("startup_pref", False))
        outcome, effective, error = autostart.apply_autostart(wanted)

        if outcome == autostart.APPLIED:
            notify.log(f"startup preference applied at re-consent: {effective}")
        else:
            notify.log(
                f"startup preference NOT applied at re-consent: wanted={wanted} "
                f"outcome={outcome} effective={effective} "
                f"error={type(error).__name__ if error else None}: {error}"
            )
            notify.show_error(
                "Your agreement is saved and GuardianX will keep taking part in the "
                "study.\n\n"
                "What it could not do is change whether GuardianX starts when Windows "
                "starts. That setting has not been changed. You can set it from the "
                "GuardianX Settings window, or from the Windows Startup settings.",
                title="GuardianX — startup setting not changed",
            )

        # Only ever the state Windows is actually in. Read by nothing (a test pins
        # that): restoring a saved preference without asking is precisely the
        # behaviour NEW-B6 rules out. It is kept as a record for diagnostics.
        if self._store is not None and effective != autostart.EFFECTIVE_UNKNOWN:
            self._store.set_client_state(
                "autostart", "1" if effective == autostart.EFFECTIVE_ENABLED else "0"
            )

        self.close()

    def close(self):
        if self._owns_root:
            self.root.destroy()
        elif self._screen is not None:
            self._screen.destroy()

    def run(self):
        if self._owns_root:
            self.root.mainloop()


# Shows the agreement to an enrolled participant and records a fresh acceptance.
# Takes the store; returns True if they agreed, False if they closed the window.
def run_reconsent(store=None):
    flow = ReconsentFlow(store=store)
    flow.run()
    return flow.agreed
