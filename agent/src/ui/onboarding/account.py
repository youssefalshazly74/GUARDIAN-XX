"""Screen 6: Participant Account screen (Directive Phase 2, Build Spec §05).

Collects exactly the Directive's account fields:
- First name (first name only, not full legal name)
- Age (18–100 enforced client-side per Decision 18)
- Work field (free text entry)
- Email (study correspondence and recovery)
- Password (min length ACCOUNT_PASSWORD_MIN_LENGTH = 10)
- Confirm password (Next stays disabled until confirm matches exactly)

NO unapproved personal data fields (gender, hand, usage dropdown) are collected
(Agent Briefing §4–§6).
"""

import re
import tkinter as tk

from ... import config
from ..components import CardFrame, LabeledEntry, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
from ..theme import (
    BG_DARK,
    ERROR_RED,
    FONT_BODY,
    FONT_SMALL,
    SURFACE_CARD,
    TEXT_MAIN,
    TEXT_MUTED,
)

ACCOUNT_PASSWORD_MIN_LENGTH = config.get_int("ACCOUNT_PASSWORD_MIN_LENGTH", 10)


class AccountScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=20, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back

        # Restoring saved values below writes into each StringVar, and every
        # write fires the entry's on_change trace immediately -- before the
        # widgets those handlers touch (error_label, confirm_entry, _next_btn)
        # have been created. Coming Back to this screen with details already
        # entered therefore raised six AttributeErrors through Tk's callback
        # handler, invisibly, because pythonw has no stderr. The handlers do
        # nothing until construction has finished; the constructor calls
        # _on_password_change() itself at the end, so no state is missed.
        self._ready = False

        # Header
        header = ScreenHeader(
            self,
            title="Participant Account Setup",
            subtitle="Enter your study participant details (this development build does not save them).",
            step=6,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 12))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=16)

        # First name (first name only, not full legal name)
        self.first_name_entry = LabeledEntry(
            card,
            label_text="First Name (first name only, not full legal name):",
            placeholder="e.g. Alex",
            on_change=lambda _: self._validate_form(),
        )
        self.first_name_entry.pack(fill="x", pady=(0, 6))
        if self._state.get("first_name"):
            self.first_name_entry.set(self._state["first_name"])

        # Age (18-100 enforced client-side)
        self.age_entry = LabeledEntry(
            card,
            label_text="Age (must be between 18 and 100):",
            placeholder="e.g. 24",
            on_change=lambda _: self._validate_form(),
        )
        self.age_entry.pack(fill="x", pady=(0, 6))
        if self._state.get("age"):
            self.age_entry.set(str(self._state["age"]))

        # Work field (free text)
        self.work_field_entry = LabeledEntry(
            card,
            label_text="Work Field / Profession:",
            placeholder="e.g. Software Engineering, Student, Accounting",
            on_change=lambda _: self._validate_form(),
        )
        self.work_field_entry.pack(fill="x", pady=(0, 6))
        if self._state.get("work_field"):
            self.work_field_entry.set(self._state["work_field"])

        # Email
        self.email_entry = LabeledEntry(
            card,
            label_text="Email Address:",
            placeholder="e.g. alex@example.com",
            on_change=lambda _: self._validate_form(),
        )
        self.email_entry.pack(fill="x", pady=(0, 6))
        if self._state.get("email"):
            self.email_entry.set(self._state["email"])

        # Password (min ACCOUNT_PASSWORD_MIN_LENGTH = 10)
        self.password_entry = LabeledEntry(
            card,
            label_text=f"Password (minimum {ACCOUNT_PASSWORD_MIN_LENGTH} characters):",
            is_password=True,
            on_change=lambda _: self._on_password_change(),
        )
        self.password_entry.pack(fill="x", pady=(0, 6))
        if self._state.get("password"):
            self.password_entry.set(self._state["password"])

        # Confirm Password
        self.confirm_entry = LabeledEntry(
            card,
            label_text="Confirm Password:",
            is_password=True,
            on_change=lambda _: self._on_password_change(),
        )
        self.confirm_entry.pack(fill="x", pady=(0, 4))
        if self._state.get("password"):
            self.confirm_entry.set(self._state["password"])

        # General error label
        self.error_label = tk.Label(
            card,
            text="",
            bg=SURFACE_CARD,
            fg=ERROR_RED,
            font=FONT_SMALL,
            anchor="w",
        )
        self.error_label.pack(fill="x")

        # Bottom navigation
        nav = tk.Frame(self, bg=BG_DARK)
        nav.pack(fill="x", side="bottom")
        scroll.pack(fill="both", expand=True, pady=(0, 12))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        # Next stays disabled until confirm matches password exactly and min length met
        self._next_btn = PrimaryButton(nav, text="Continue", command=self._handle_next)
        self._next_btn.pack(side="right")
        self._ready = True
        self._on_password_change()

    def _on_password_change(self):
        if not self._ready:
            return
        pw = self.password_entry.get()
        cpw = self.confirm_entry.get()

        # Check matching and length
        if pw and len(pw) < ACCOUNT_PASSWORD_MIN_LENGTH:
            self.password_entry.set_error(
                f"Password must be at least {ACCOUNT_PASSWORD_MIN_LENGTH} characters."
            )
        else:
            self.password_entry.set_error("")

        if cpw and pw != cpw:
            self.confirm_entry.set_error("Passwords do not match.")
        else:
            self.confirm_entry.set_error("")

        # Enable button only when password matches confirm exactly and meets length
        if pw and cpw and pw == cpw and len(pw) >= ACCOUNT_PASSWORD_MIN_LENGTH:
            self._next_btn.configure(state="normal")
        else:
            self._next_btn.configure(state="disabled")

    def _validate_form(self):
        if not self._ready:
            return
        self.error_label.configure(text="")

    def _handle_next(self):
        first_name = self.first_name_entry.get().strip()
        if not first_name:
            self.first_name_entry.set_error("Please enter your first name.")
            return
        self.first_name_entry.set_error("")

        age_str = self.age_entry.get().strip()
        if not age_str:
            self.age_entry.set_error("Please enter your age.")
            return

        try:
            age = int(age_str)
        except ValueError:
            self.age_entry.set_error("Age must be a valid whole number.")
            return

        if age < 18 or age > 100:
            self.age_entry.set_error("Age must be between 18 and 100 to participate.")
            return
        self.age_entry.set_error("")

        work_field = self.work_field_entry.get().strip()
        if not work_field:
            self.work_field_entry.set_error("Please enter your work field or profession.")
            return
        self.work_field_entry.set_error("")

        email = self.email_entry.get().strip()
        if not email or "@" not in email or "." not in email:
            self.email_entry.set_error("Please enter a valid email address.")
            return
        self.email_entry.set_error("")

        password = self.password_entry.get()
        confirm = self.confirm_entry.get()

        if len(password) < ACCOUNT_PASSWORD_MIN_LENGTH:
            self.password_entry.set_error(
                f"Password must be at least {ACCOUNT_PASSWORD_MIN_LENGTH} characters."
            )
            return

        if password != confirm:
            self.confirm_entry.set_error("Passwords do not match.")
            return

        # Store in state (held in memory only, Directive Phase 2 step 3)
        self._state["first_name"] = first_name
        self._state["age"] = age
        self._state["work_field"] = work_field
        self._state["email"] = email
        self._state["password"] = password

        self._on_next()
