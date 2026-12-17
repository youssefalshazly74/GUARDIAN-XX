"""Tests of shared/credential_rules.py and the client's use of it: the three restored password conditions and the three
restored recovery questions (owner directive 2026-10-23, R1 and R2).

HISTORY, so the next reader is not confused. On 2026-10-21 the security remediation REMOVED the number-and-symbol rule and the
recovery questions (finding N8, Policy P06) and pinned their absence with tests (test_p06_*). On 2026-10-23 the owner directed
that both come back; those absence pins were replaced, not deleted, by the presence pins in this file and in
test_stage42_setup.py. Finding N8 therefore stays OPEN: restoring the features departs from P06 / NIST SP 800-63B-4, no exception
is registered (the Security & GRC Lead role is unassigned), and nothing here claims otherwise.

Expected values come from shared/credential_vectors.json, written by hand from the rules, and from small literals derived by hand
below. The functions under test are never used to produce an expectation.
"""

import json
from pathlib import Path

import pytest

from agent.src.app import validation as V
from shared import credential_rules as CR

REPO = Path(__file__).resolve().parents[2]
VECTORS = json.loads((REPO / "shared" / "credential_vectors.json").read_text(encoding="utf-8"))

MESSAGE_FOR = {None: None, CR.PASSWORD_RULES: V.MSG_PASSWORD, CR.PASSWORD_CHARACTERS: V.MSG_PASSWORD_CHARACTERS,
               CR.PASSWORD_TOO_LONG: V.MSG_PASSWORD_LONG, CR.PASSWORD_PERSONAL: V.MSG_PASSWORD_PERSONAL}


def _problem(value):
    return tuple(value) if isinstance(value, list) else value


# ----------------------------------------------------------------------------------------------------- the three conditions
@pytest.mark.parametrize("row", VECTORS["password"], ids=lambda r: r["why"][:50])
def test_password_vectors_hold_for_the_shared_rules_and_for_the_setup_screens_validator(row):
    assert CR.password_problem(row["password"], row["full_name"], row["email"]) == row["problem"]
    assert V.password_error(row["password"], row["full_name"], row["email"]) == MESSAGE_FOR[row["problem"]]


def test_the_boundary_is_exactly_fifteen_and_exactly_256():
    assert CR.password_problem("a" * 13 + "1!") is None                          # 13 + 2 = 15: the shortest accepted
    assert CR.password_problem("a" * 12 + "1!") == CR.PASSWORD_RULES             # 14: one short
    assert CR.password_problem("a" * 254 + "1!") is None                         # 256: the largest accepted
    assert CR.password_problem("a" * 255 + "1!") == CR.PASSWORD_TOO_LONG         # 257
    assert CR.PASSWORD_MAX >= 64 and V.PASSWORD_ACCEPTED_MAX_AT_LEAST == 64      # P06: at least 64 must be accepted


def test_nothing_is_trimmed_or_truncated():
    spaced = "  Abcdefghij#1 "                                                   # 2 + 10 + 1 + 1 + 1 = 15 with the spaces
    assert len(spaced) == 15 and CR.password_problem(spaced) is None             # leading and trailing spaces count
    assert CR.password_problem(spaced.strip()) == CR.PASSWORD_RULES              # 12 once stripped: proof nothing is stripped


def test_the_three_live_checklist_rows_are_independent():
    assert CR.password_checks("a" * 15) == (True, False, False)
    assert CR.password_checks("1" * 15) == (True, True, False)
    assert CR.password_checks("!" * 15) == (True, False, True)
    assert CR.password_checks("a1!") == (False, True, True)
    assert CR.password_checks(None) == (False, False, False)
    assert V.password_checks("a" * 15) == CR.password_checks("a" * 15) and len(V.PASSWORD_RULES) == 3


def test_a_symbol_means_punctuation_or_a_symbol_not_a_mark_a_letter_or_a_space():
    base = "Abcdefghijklmn"                                                      # 14 letters
    assert CR.password_checks(base + "€")[2] is True                        # euro sign: Sc
    assert CR.password_checks(base + "_")[2] is True                             # low line: Pc
    assert CR.password_checks(base + "¿")[2] is True                        # inverted question mark: Po
    assert CR.password_checks(base + "☃")[2] is True                        # snowman: So
    assert CR.password_checks(base + " ")[2] is False                            # a space
    assert CR.password_checks(base + "́")[2] is False                       # a combining accent is a mark (NFKC folds it into the e)
    assert CR.password_checks(base + "é")[2] is False                       # a letter


def test_a_digit_means_zero_to_nine():
    assert CR.password_checks("Abcdefghijklmn7")[1] is True
    assert CR.password_checks("Abcdefghijklmn٣")[1] is False                # Arabic-Indic three is not 0-9 (and is not folded by NFKC)


def test_invisible_and_control_characters_are_refused_but_only_after_the_visible_rules():
    base = "Abcdefghijkl#12"                                                     # valid, 15
    for ch in ("\u200b", "\u200d", "\ufeff", "\u202e", "\u2066", "\x00", "\x1b", "\t", "\n", "\u2028", "\u2029", "\ue000",
               "\u0378", "\ud800"):
        assert CR.password_problem(base + ch) == CR.PASSWORD_CHARACTERS, hex(ord(ch))
    assert CR.password_problem("short" + "\u200b") == CR.PASSWORD_RULES          # the checklist is answered first


def test_the_password_is_judged_on_the_nfkc_form_the_server_hashes():
    composed, decomposed = "Crème-brulee-2026!", "Crème-brulee-2026!"
    assert CR.normalise_password(composed) == CR.normalise_password(decomposed)
    assert len(CR.normalise_password(decomposed)) == len(composed) == 18         # C r e-grave m e - b r u l e e - 2 0 2 6 !
    assert CR.normalise_password("Ａ１") == "A1"                         # full-width A and 1
    assert CR.normalise_password("ﬁ①") == "fi1"                        # the fi ligature and the circled digit one


def test_the_participants_own_words_are_refused_inside_the_password():
    name, email = "Amira Hassan", "amira.h@example.com"
    for text in ("Amira#2026-fairly-long!", "x-HASSAN-1-yyyyyyy!", "zz-amirahassan-2-yy!", "q-amirah-3-yyyyyyyyy!",
                 "Qq.Amira.Hassan.5!"):
        assert CR.password_problem(text, name, email) == CR.PASSWORD_PERSONAL, text
    assert CR.password_problem("Quiet-violet-harbour-4!", name, email) is None
    assert CR.password_problem("Amira#2026-fairly-long!", "", "") is None        # no context, no personal check
    assert CR.personal_words("Li Wu", "") == {"liwu"}                            # words under 4 letters are ignored; the joined name (4) counts


# ----------------------------------------------------------------------------------------------- the three questions
@pytest.mark.parametrize("row", VECTORS["answer_normalisation"], ids=lambda r: repr(r["input"])[:30])
def test_answer_normalisation_vectors(row):
    assert CR.normalise_answer(row["input"]) == row["normalised"]


def test_normalising_twice_changes_nothing_and_none_is_empty():
    for text in ("Mrs Nadia", "Straße", "école", "ＡＢ"):
        once = CR.normalise_answer(text)
        assert CR.normalise_answer(once) == once
    assert CR.normalise_answer(None) == ""


@pytest.mark.parametrize("row", VECTORS["recovery"], ids=lambda r: r["why"][:50])
def test_recovery_vectors_hold_for_the_shared_rules(row):
    q, a = CR.recovery_problems(row["questions"], row["answers"], row["password"], row["full_name"], row["email"])
    assert [_problem(x) for x in q] == [_problem(x) for x in row["question_problems"]]
    assert [_problem(x) for x in a] == [_problem(x) for x in row["answer_problems"]]


@pytest.mark.parametrize("row", VECTORS["recovery"], ids=lambda r: r["why"][:50])
def test_the_setup_screens_messages_follow_the_shared_codes(row):
    q_err, a_err = V.recovery_errors(row["questions"], row["answers"], row["password"], row["full_name"], row["email"])
    assert [bool(x) for x in q_err] == [x is not None for x in row["question_problems"]]
    assert [bool(x) for x in a_err] == [x is not None for x in row["answer_problems"]]


def test_the_messages_are_the_approved_wording_and_name_the_other_question():
    assert V.MSG_QUESTION == "Write a question." and V.MSG_ANSWER == "Write at least 4 characters."
    q_err, a_err = V.recovery_errors(["What is my pet's name?", "what is my pets name", "Where was I born?"],
                                     ["aaaa", "bbbb", "cccc"])
    assert q_err[1].startswith("This question is the same as question 1.") and q_err[0] is None and q_err[2] is None
    _, a_err = V.recovery_errors(["Q1?", "Q2?", "Q3?"], ["Mrs Nadia", "xxxx", "mrsnadia "])
    assert a_err[2].startswith("This answer is the same as your answer to question 1.")


def test_the_client_uses_the_shared_module_not_a_copy():
    assert V.CR is CR
    assert V.PASSWORD_MIN == CR.PASSWORD_MIN == 15 and V.ANSWER_MIN == CR.ANSWER_MIN == 4


# ----------------------------------------------------------------------------------- the legacy wizard cannot disagree
def test_the_retired_phase_2_wizard_is_not_in_the_package_so_it_cannot_accept_what_the_new_rules_refuse():
    """agent/src/ui/onboarding/* has its own (environment-configurable) minimums and never enforced the number and the
    symbol. It is retired (STAGE_LOG 4.4) and excluded from the build; this pins the exclusion so the one-rule-for-every-entry-
    point requirement holds for everything that can reach a participant."""
    spec = (REPO / "agent" / "installer" / "guardianx.spec").read_text(encoding="utf-8")
    assert '"agent.src.ui.onboarding"' in spec
    reachable = (REPO / "agent" / "src" / "app" / "setup_pages.py").read_text(encoding="utf-8")
    assert "ui.onboarding" not in reachable
