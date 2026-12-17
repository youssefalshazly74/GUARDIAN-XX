"""Screen 7: Security Questions screen (Build Spec §04, Directive Phase 2).

Participants write their own 3 distinct questions and answers as free text.
Collected for a possible later identity check; this version does not save or use the answers.
Answers are normalized (strip + casefold) to check for duplicates.
Zero secrets leak to disk, logs, or error messages (Decisions 1, 2, 16).
"""

import tkinter as tk

from ... import config
from ..components import CardFrame, LabeledEntry, PrimaryButton, ScreenHeader, ScrollArea, SecondaryButton
from ..theme import (
    ACCENT,
    BG_DARK,
    ERROR_RED,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_SMALL,
    SURFACE_CARD,
    SURFACE_INPUT,
    TEXT_MAIN,
    TEXT_MUTED,
)

SECURITY_ANSWER_MIN_LENGTH = config.get_int("SECURITY_ANSWER_MIN_LENGTH", 4)


class SecurityQuestionsScreen(tk.Frame):
    def __init__(self, parent, state, on_next, on_back=None, **kwargs):
        super().__init__(parent, bg=BG_DARK, padx=32, pady=16, **kwargs)
        self._state = state
        self._on_next = on_next
        self._on_back = on_back

        # Header
        header = ScreenHeader(
            self,
            title="Contextual Recovery Questions",
            subtitle="Write 3 personal questions only you can answer (Build Spec §04).",
            step=7,
            total_steps=10,
        )
        header.pack(fill="x", pady=(0, 10))

        # Card container
        scroll = ScrollArea(self)
        card = CardFrame(scroll.body, padding=14)

        # Rules notice banner up front
        rules_box = tk.Frame(card, bg=SURFACE_INPUT, padx=10, pady=8)
        rules_box.pack(fill="x", pady=(0, 10))

        rules_title = tk.Label(
            rules_box,
            text="ℹ Why these are needed & Requirements:",
            bg=SURFACE_INPUT,
            fg=ACCENT,
            font=FONT_BODY_BOLD,
            anchor="w",
        )
        rules_title.pack(fill="x")

        rules_body = (
            "In this version these questions and answers are not saved or used. If a later "
            "version of the study asks you for them, you will need to remember your answers, so "
            "write questions and answers you will reliably remember months from now.\n\n"
            "• Write 3 distinct questions in your own words (free text).\n"
            f"• Write 3 distinct answers (each at least {SECURITY_ANSWER_MIN_LENGTH} characters).\n"
            "• Answers must be unique (case and spacing are ignored when comparing)."
        )
        rules_lbl = tk.Label(
            rules_box,
            text=rules_body,
            bg=SURFACE_INPUT,
            fg=TEXT_MUTED,
            font=FONT_SMALL,
            wraplength=480,
            justify="left",
            anchor="w",
        )
        rules_lbl.pack(fill="x", pady=(4, 0))

        self.q_entries = []
        self.a_entries = []

        existing_sq = self._state.get("security_questions", [])

        for i in range(3):
            q_box = tk.Frame(card, bg=SURFACE_CARD)
            q_box.pack(fill="x", pady=(0, 6))

            # Free-text question entry
            q_entry = LabeledEntry(
                q_box,
                label_text=f"Question {i + 1} (in your own words):",
                placeholder=f"e.g. My first pet's middle name...",
            )
            if i < len(existing_sq):
                q_entry.set(existing_sq[i].get("question", existing_sq[i].get("q", "")))
            q_entry.pack(fill="x", pady=(0, 2))
            self.q_entries.append(q_entry)

            # Free-text answer entry
            a_entry = LabeledEntry(
                q_box,
                label_text=f"Answer {i + 1} (minimum {SECURITY_ANSWER_MIN_LENGTH} characters):",
                placeholder="Enter your answer...",
                is_password=True,
            )
            if i < len(existing_sq):
                a_entry.set(existing_sq[i].get("answer", existing_sq[i].get("a", "")))
            a_entry.pack(fill="x")
            self.a_entries.append(a_entry)

        # Bottom error banner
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
        scroll.pack(fill="both", expand=True, pady=(0, 10))
        card.pack(fill="both", expand=True)

        if self._on_back:
            back_btn = SecondaryButton(nav, text="Back", command=self._on_back)
            back_btn.pack(side="left")

        next_btn = PrimaryButton(nav, text="Continue", command=self._handle_next)
        next_btn.pack(side="right")

    def _handle_next(self):
        # 1. Clear previous errors
        self.error_label.configure(text="")
        for q_entry in self.q_entries:
            q_entry.set_error("")
        for a_entry in self.a_entries:
            a_entry.set_error("")

        questions = [e.get().strip() for e in self.q_entries]
        answers = [e.get() for e in self.a_entries]

        # 2. Check non-empty questions
        has_error = False
        for i, q in enumerate(questions):
            if not q:
                self.q_entries[i].set_error("Question text cannot be empty.")
                has_error = True

        if has_error:
            return

        # 3. Check question uniqueness (casefold)
        norm_questions = [q.casefold() for q in questions]
        if len(set(norm_questions)) != 3:
            self.error_label.configure(text="Please provide 3 distinct questions.")
            return

        # 4. Check answer length and empty
        normalized_answers = []
        for i, ans in enumerate(answers):
            stripped = ans.strip()
            if len(stripped) < SECURITY_ANSWER_MIN_LENGTH:
                self.a_entries[i].set_error(
                    f"Answer must be at least {SECURITY_ANSWER_MIN_LENGTH} characters."
                )
                has_error = True
            norm = stripped.casefold()
            normalized_answers.append(norm)

        if has_error:
            return

        # 5. Check duplicate answers using strip + casefold (Decision 16)
        if len(set(normalized_answers)) != 3:
            self.error_label.configure(
                text="Answers must be distinct (case and spacing are ignored)."
            )
            return

        # Store in state (both key conventions supported: question/answer and q/a)
        self._state["security_questions"] = [
            {
                "question": questions[i],
                "answer": answers[i].strip(),
                "q": questions[i],
                "a": answers[i].strip(),
                "norm": normalized_answers[i],
            }
            for i in range(3)
        ]
        self._on_next()
