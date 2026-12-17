"""Onboarding flow controller (Build Spec §01, §04).

Manages sequential navigation through all 10 onboarding screens, maintaining
state strictly in memory until confirmation on the Review screen (Decision 1, 2, 17).
"""

import sys
import tkinter as tk

from .. import notify
from ..icons import load_window_icon_photo
from ..theme import BG_DARK, apply_theme
from .account import AccountScreen
from .consent import CONSENT_VERSION, ConsentScreen
from .instructions import InstructionsScreen
from .ready import ReadyScreen
from .review import ReviewScreen
from .security_questions import SecurityQuestionsScreen
from .session_instructions import SessionInstructionsScreen
from .splash import SplashScreen
from .startup_pref import StartupPrefScreen
from .welcome import WelcomeScreen


class OnboardingFlow:
    """Manages the 10-screen onboarding wizard lifecycle."""

    def __init__(self, root=None, store=None, on_completed=None):
        self._store = store
        self._on_completed = on_completed
        self._owns_root = root is None
        self.root = tk.Tk() if self._owns_root else root

        self.root.title("GuardianX — Study Setup")
        self.root.geometry("640x620")
        # Resizable with a floor, not fixed. A fixed window silently hides
        # whatever does not fit, which is exactly how the Password field and the
        # third security question came to be absent rather than merely below the
        # fold. The card scrolls (ui/components.ScrollArea) and the navigation
        # bar stays pinned, so resizing only ever reveals more of the content.
        self.root.resizable(True, True)
        self.root.minsize(560, 480)
        self.root.configure(bg=BG_DARK)

        apply_theme(self.root)

        # Directive Phase 2 step 1 lists "the app window" alongside the exe,
        # the Start Menu shortcut and the tray. Held as an attribute because Tk
        # keeps no reference to the image: a garbage-collected PhotoImage
        # silently reverts the window to Tk's default feather.
        self.window_icon = None
        try:
            self.window_icon = load_window_icon_photo(self.root)
            self.root.iconphoto(True, self.window_icon)
        except Exception as exc:  # noqa: BLE001 - cosmetic, but never silently ignored
            notify.log(f"could not set the onboarding window icon: {type(exc).__name__}: {exc}")

        # Center on screen
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw // 2) - (w // 2)
        y = (sh // 2) - (h // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self.state = {
            "startup_pref": True,
            "consent_agreed": False,
            "consent_version": CONSENT_VERSION,
            "first_name": "",
            "age": None,
            "work_field": "",
            "email": "",
            "password": "",
            "security_questions": [],
            "device_id": None,
            "enrollment_result": None,
        }

        self.screen_classes = [
            SplashScreen,               # Step 1
            StartupPrefScreen,          # Step 2
            WelcomeScreen,              # Step 3
            InstructionsScreen,         # Step 4
            ConsentScreen,              # Step 5
            AccountScreen,              # Step 6
            SecurityQuestionsScreen,    # Step 7
            ReviewScreen,               # Step 8
            SessionInstructionsScreen,  # Step 9
            ReadyScreen,                # Step 10
        ]

        self._current_index = 0
        self._current_screen = None

        self._container = tk.Frame(self.root, bg=BG_DARK)
        self._container.pack(fill="both", expand=True)

        self._mount_step(0)

    @property
    def current_step(self):
        """Returns 1-based step index (1 through 10)."""
        return self._current_index + 1

    def _mount_step(self, index):
        self._current_index = index
        if self._current_screen is not None:
            self._current_screen.destroy()
            self._current_screen = None

        cls = self.screen_classes[index]
        kwargs = {}
        if cls is ReviewScreen:
            kwargs["store"] = self._store

        if index == len(self.screen_classes) - 1:
            # Ready screen has on_finish
            self._current_screen = cls(
                self._container,
                state=self.state,
                on_finish=self._finish,
                **kwargs,
            )
        else:
            self._current_screen = cls(
                self._container,
                state=self.state,
                on_next=self.next_step,
                on_back=self.prev_step if index > 0 else None,
                **kwargs,
            )

        self._current_screen.pack(fill="both", expand=True)
        self.root.update_idletasks()

    def next_step(self):
        if self._current_index < len(self.screen_classes) - 1:
            self._mount_step(self._current_index + 1)

    def prev_step(self):
        if self._current_index > 0:
            self._mount_step(self._current_index - 1)

    def go_to_step(self, step_1_based):
        idx = step_1_based - 1
        if 0 <= idx < len(self.screen_classes):
            self._mount_step(idx)

    def _finish(self):
        if self._store is not None:
            self._store.set_client_state("onboarding_completed", "1")
        if self._on_completed:
            self._on_completed()
        self.close()

    def close(self):
        if self._owns_root:
            self.root.destroy()
        elif self._current_screen is not None:
            self._current_screen.destroy()

    def run(self):
        if self._owns_root:
            self.root.mainloop()


def run_onboarding(store=None, on_completed=None):
    flow = OnboardingFlow(store=store, on_completed=on_completed)
    flow.run()
    return flow


if __name__ == "__main__":
    run_onboarding()
