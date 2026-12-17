"""Screen 8: Review & Confirm screen (Decisions 1, 2, 17).

Displays non-secret summary. NO data or registry keys are written to disk
until the participant explicitly clicks 'Confirm & Enroll'.
"""

import tkinter as tk

from ... import consent_gate
from ...platform import autostart, device_id
from ...sync.enroll_client import DevStubEnrollmentClient
from .. import notify
from ..components import CardFrame, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
from .consent import CONSENT_VERSION
from ..theme import (
    ACCENT,
    BG_DARK,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_MONO,
    FONT_SMALL,
    SURFACE_CARD,
    TEXT_DIM,
    TEXT_MAIN,
    TEXT_MUTED,
)


class ReviewScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, store=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=24, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back
        self._store = store

        # Header
        header = ScreenHeader(
            self,
            title="Review & Confirm Enrollment",
            subtitle="Please review your details before completing registration.",
            step=8,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 16))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=20)

        # Participant Account Summary
        first_name = self._state.get("first_name", "N/A")
        age = self._state.get("age", "N/A")
        work_field = self._state.get("work_field", "N/A")
        email = self._state.get("email", "N/A")
        consent_ver = self._state.get("consent_version", CONSENT_VERSION)

        self._add_row(card, "Participant:", f"{first_name} (Age: {age})")
        self._add_row(card, "Work Field / Profession:", str(work_field))
        self._add_row(card, "Contact Email:", str(email))
        self._add_row(card, "Consent Agreement:", f"Version {consent_ver} (Confirmed)")

        # Startup Preference Summary
        startup = self._state.get("startup_pref", True)
        self._add_row(
            card,
            "Windows Autostart:",
            "Enabled (launch minimized on login)" if startup else "Disabled (manual launch only)",
        )

        # Device ID
        dev_id = self._state.get("device_id") or device_id.new()  # N12: random, never hardware-derived
        self._state["device_id"] = dev_id
        short_id = f"{dev_id[:8]}...{dev_id[-8:]}"
        self._add_row(card, "Device Identifier:", f"{short_id} (salted pseudonymous hash)")

        # Security Questions (Answers are masked - Decision: zero secrets leak)
        sq_list = self._state.get("security_questions", [])
        sq_lines = []
        for i, q_item in enumerate(sq_list):
            q_text = q_item.get("question", q_item.get("q", f"Question {i + 1}"))
            sq_lines.append(f"  • {q_text} (Answer: ••••••••)")
        sq_text = "\n".join(sq_lines)
        self._add_row(card, "Security Questions (Masked):", sq_text or "3 questions configured")

        # Privacy Notice
        notice_box = tk.Frame(card, bg=SURFACE_CARD)
        notice_box.pack(fill="x", pady=(12, 0))
        notice_lbl = tk.Label(
            notice_box,
            text=(
                "🔒 By clicking 'Confirm & Enroll', this development build finishes setup on this computer. "
                "No account is created, and no typed text, password or security answer is saved."
            ),
            bg=SURFACE_CARD,
            fg=ACCENT,
            font=FONT_SMALL,
            wraplength=480,
            justify="left",
            anchor="w",
        )
        notice_lbl.pack(fill="x")

        # Bottom navigation
        nav = tk.Frame(self, bg=BG_DARK)
        nav.pack(fill="x", side="bottom")
        scroll.pack(fill="both", expand=True, pady=(0, 16))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        self._confirm_btn = PrimaryButton(
            nav, text="Confirm & Enroll", command=self._handle_confirm
        )
        self._confirm_btn.pack(side="right")

    def _add_row(self, parent, label, value):
        row = tk.Frame(parent, bg=SURFACE_CARD)
        row.pack(fill="x", pady=(0, 8))

        lbl = tk.Label(
            row,
            text=label,
            bg=SURFACE_CARD,
            fg=TEXT_MUTED,
            font=FONT_SMALL,
            anchor="w",
        )
        lbl.pack(fill="x")

        val = tk.Label(
            row,
            text=value,
            bg=SURFACE_CARD,
            fg=TEXT_MAIN,
            font=FONT_BODY,
            anchor="w",
            justify="left",
        )
        val.pack(fill="x")

    def _handle_confirm(self):
        # 1. Prepare §05 enrollment payload
        dev_id = self._state.get("device_id") or device_id.new()  # N12: random, never hardware-derived
        self._state["device_id"] = dev_id

        sq_payload = [
            {
                "question": q.get("question", q.get("q", "")),
                "answer": q.get("answer", q.get("a", "")),
            }
            for q in self._state.get("security_questions", [])
        ]

        enroll_payload = {
            "first_name": self._state.get("first_name", ""),
            "age": self._state.get("age"),
            "work_field": self._state.get("work_field", ""),
            "email": self._state.get("email", ""),
            "password": self._state.get("password", ""),
            "consent_version": self._state.get("consent_version", CONSENT_VERSION),
            "device_id": dev_id,
            "security_questions": sq_payload,
        }

        # 2. Execute DevStub enrollment (Decisions 1 & 3)
        #
        # A failure here used to propagate out of the Tk callback: under
        # pythonw there is no console for the traceback, so the participant
        # pressed Confirm & Enroll and simply nothing happened, with no way to
        # tell a crash from a slow save. Enrollment is attempted before
        # anything is written, so a failure leaves nothing behind and the
        # details stay on screen for a retry.
        try:
            client = DevStubEnrollmentClient()
            result = client.enroll(enroll_payload)
        except Exception as exc:  # noqa: BLE001 - reported to the participant, never swallowed
            notify.log(f"enrollment failed: {type(exc).__name__}: {exc}")
            notify.show_error(
                "GuardianX could not complete your enrollment.\n\n"
                "Nothing has been saved and nothing on this computer was changed. "
                "Your details are still on this screen, so you can try again.\n\n"
                "If this keeps happening, please tell the study team.",
                title="GuardianX — enrollment did not complete",
            )
            return

        self._state["enrollment_result"] = result

        # 3. Write client_state ONLY now (Decisions 1, 2, 17). The autostart
        # preference is applied and recorded in step 4, after the write to Windows
        # has been attempted and read back (NEW-B6).
        if self._store is not None:
            self._store.set_client_state("enrollment", "dev-stub")
            # The consent the participant actually gave, recorded here and nowhere
            # earlier (NEW-A5, decisions D8/D9). Directive Phase 2 step 4: nothing is
            # written until Consent has been passed AND Review confirmed — which is
            # this moment, and which test_close_before_submit_invariants pins.
            #
            # Until 2026-10-08 these facts were stored nowhere on the device: the
            # consent version reached only the enrollment payload above, which the
            # Phase 2 dev stub discards. `enrollment` was therefore the only gate, and
            # it survives an uninstall — so a reinstalled agent collected under a
            # consent nobody had given it. They are the same two facts Build Spec §02
            # requires in consent_records (consent_version, agreed_at), plus the
            # installation they were given to.
            # Guarded, and ordered deliberately. Tk swallows exceptions from a widget
            # callback (nothing installs `report_callback_exception`), so a buffer that
            # could not take this write would have left the participant enrolled with
            # no consent fact — which the startup gate reads as "must agree again",
            # sending them round the consent screen on every launch — and Confirm would
            # have appeared to do nothing (finding F-5, 2026-10-09).
            try:
                consent_gate.record(
                    self._store,
                    version=self._state.get("consent_version", CONSENT_VERSION),
                )
            except Exception as exc:  # noqa: BLE001 - reported, never swallowed
                notify.log(f"could not record the consent fact: {type(exc).__name__}: {exc}")
                notify.show_error(
                    "You are enrolled, but GuardianX could not save a record of the "
                    "agreement you accepted.\n\n"
                    "It will ask you to accept it again the next time it starts, and "
                    "nothing will be measured until you do. Please tell the study team "
                    "if this keeps happening.",
                    title="GuardianX — your agreement was not recorded",
                )

        # 4. Apply autostart to Windows HKCU Run if requested, and record what
        # actually took effect.
        #
        # Not fatal: enrollment has already succeeded, and losing the whole
        # enrollment because a registry value could not be written would cost
        # the participant far more than the setting is worth. They are told,
        # and Settings can change it later.
        #
        # Verified rather than assumed (NEW-B6, found 2026-10-09, fixed 2026-10-10).
        # `set_autostart` can
        # return without having changed anything, and `client_state['autostart']`
        # used to be written from the request a few lines above this, before the
        # write was even attempted -- so a refused write left a record saying "yes"
        # and a machine doing "no". What is stored is now the state Windows is
        # actually in, and it is stored after the attempt, never before.
        outcome, effective, error = autostart.apply_autostart(
            bool(self._state.get("startup_pref", True))
        )
        if outcome != autostart.APPLIED:
            notify.log(
                f"startup preference not applied at enrollment: outcome={outcome} "
                f"effective={effective} "
                f"error={type(error).__name__ if error else None}: {error}"
            )
            notify.show_error(
                "You are enrolled, but GuardianX could not change the Windows "
                "startup setting on this computer.\n\n"
                "Everything else was saved. You can change this later from the "
                "GuardianX Settings window.",
                title="GuardianX — startup setting not changed",
            )
        if self._store is not None and effective != autostart.EFFECTIVE_UNKNOWN:
            self._store.set_client_state(
                "autostart", "1" if effective == autostart.EFFECTIVE_ENABLED else "0"
            )

        # 5. Drop the secrets this screen was holding (Decision 1). They were
        # never written to disk; this removes the last copy the process keeps,
        # so screens 9 and 10 cannot still be carrying a password or an answer.
        self._clear_secrets()

        # 6. Advance to Screen 9 (Session Instructions)
        self._on_next()

    # Clears the password and the 3 security answers from the in-memory flow
    # state. Takes nothing; returns nothing. The question texts are kept: they
    # are not secret, and Review displays them.
    def _clear_secrets(self):
        self._state["password"] = ""
        for item in self._state.get("security_questions", []):
            for key in ("answer", "a", "norm"):
                if key in item:
                    item[key] = ""
