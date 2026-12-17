"""Credential rules shared by the GuardianX client and the future server (owner directive 2026-10-23, R1 and R2).

One module imported by both sides, so "a password the setup screen accepts" and "a password the server accepts" cannot
drift -- the same idea as shared/feature_spec.yaml for the features. Standard library only, no I/O, no secrets, nothing
logged. The client (agent/src/app/validation.py) turns the codes returned here into participant-facing messages; the
server's reference core (server/app/services/) uses the same functions to validate a new password and to normalise an
answer before hashing it.

WHAT THIS RESTORES, AND WHAT IT DOES NOT CLAIM. The 2026-10-21 security remediation removed the three password
conditions and the three recovery questions under finding N8 / Policy P06 (NIST SP 800-63B-4: no composition rules, no
knowledge-based authentication). The owner has directed that both come back. That is an owner-directed DEVIATION from P06:
finding N8 is OPEN, no exception is registered (the Security & GRC Lead role is unassigned), and nothing in this module
claims that security questions are strong authentication. A recovery question is guessable or discoverable by anyone who
knows the participant; the controls here (a slow salted hash, throttling, no permanent lock-out, uniform answers) limit the
damage and do not remove the weakness.

PASSWORD. Everything is judged on the NFKC form of the text, because that is the form the server must hash (NIST
SP 800-63B-4 section 3.1.1.2: apply NFKC or NFKD before hashing). Nothing is trimmed, truncated or case-folded: leading and
trailing spaces count, and a space is an ordinary character.
  1. At least 15 characters (D3 asked for 10; 15 is Policy P06's single-factor minimum and is kept). At most 256 are
     accepted (P06 requires at least 64 to be accepted; a cap keeps the slow hash from being used against the server).
  2. At least one number (0-9) -- condition 2 of D3.
  3. At least one symbol, meaning punctuation or a symbol in the Unicode sense (letters, digits, marks and spaces are
     not symbols) -- condition 3 of D3. A Unicode symbol such as the euro sign counts.
  4. No control, format (bidirectional, zero-width, joiner), private-use, unassigned, line-separator or non-space
     whitespace character: an invisible character produces a password that cannot be retyped or compared.
  5. It does not contain the participant's name (the whole name, or any word of the name of four or more characters) or
     email (the part before the @ of four or more characters, or the whole address with punctuation removed): these
     context-specific words are what a person who knows the participant tries first. A check against a list of breached
     passwords needs that list and is the server's duty (BACKEND_SECURITY_REQUIREMENTS.md).

RECOVERY QUESTIONS. Three, each written by the participant (build_spec section 04, Decision 16). Questions must differ
(UXD-15: ignoring capitals, spaces and punctuation); answers need at least 4 characters counted on the normalised form
(so "a b c" is 3, not 5) and must differ from each other.
An answer is judged, hashed and verified on ONE normalised form -- normalise_answer(): NFKC, then casefold, then every
whitespace character removed ("Mrs Nadia", "mrsnadia " and "MRS  NADIA" are the same answer, which is what the setup
screen has always promised: capitals and spaces do not matter). The server must use this same function before hashing
and before verifying; hashing the raw text or a differently normalised text would make a correct answer fail.
An answer may not be the password, contain the password, equal the participant's name or email address, or be part of its
own question.
"""

import unicodedata

PASSWORD_MIN = 15
PASSWORD_MAX = 256
ANSWER_MIN = 4
PERSONAL_WORD_MIN = 4          # shortest name or email word that counts as "the participant's own word"
QUESTION_COUNT = 3

PASSWORD_RULES_OK = None
PASSWORD_RULES = "rules"                # fewer than 15 characters, or no number, or no symbol
PASSWORD_CHARACTERS = "characters"      # a control, invisible or odd-whitespace character
PASSWORD_TOO_LONG = "too_long"
PASSWORD_PERSONAL = "personal"          # contains the participant's name or email

QUESTION_MISSING = "missing"
QUESTION_SAME = "same"                  # reported as (QUESTION_SAME, index of the earlier question)
ANSWER_SHORT = "short"
ANSWER_SAME = "same"                    # reported as (ANSWER_SAME, index of the earlier answer)
ANSWER_PERSONAL = "personal"            # the password, a part of it, the name or the email
ANSWER_IN_QUESTION = "in_question"

_UNACCEPTABLE_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"})


# ------------------------------------------------------------------------------------------------------------ password
# Takes any text (None counts as empty); returns its NFKC form.
def normalise_password(password):
    return unicodedata.normalize("NFKC", password or "")


# The three D3 conditions in the order the setup screen lists them. Takes the password; returns three booleans:
# long enough, has a number, has a symbol.
def password_checks(password):
    form = normalise_password(password)
    return (
        len(form) >= PASSWORD_MIN,
        any("0" <= ch <= "9" for ch in form),
        any(unicodedata.category(ch)[0] in ("P", "S") for ch in form),
    )


# True when the text holds a character that cannot be seen or retyped reliably. Takes the NFKC form.
def _has_unacceptable_character(form):
    return any(unicodedata.category(ch) in _UNACCEPTABLE_CATEGORIES or (ch.isspace() and ch != " ") for ch in form)


# Letters and digits only, NFKC and casefolded: the form in which a password is compared with a name or an email.
def _alnum_fold(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text or "").casefold() if ch.isalnum())


# The words of the participant that a password must not contain. Takes the full name and the email; returns a set of
# NFKC-casefolded letter-and-digit strings, each at least PERSONAL_WORD_MIN long.
def personal_words(full_name, email):
    words = set()
    name = unicodedata.normalize("NFKC", full_name or "").casefold()
    parts = ["".join(ch for ch in word if ch.isalnum()) for word in name.split()]
    words.update(word for word in parts if len(word) >= PERSONAL_WORD_MIN)
    joined = "".join(parts)
    if len(joined) >= PERSONAL_WORD_MIN:
        words.add(joined)
    mail = unicodedata.normalize("NFKC", email or "").casefold().strip()
    for piece in (mail.partition("@")[0], mail):
        folded = "".join(ch for ch in piece if ch.isalnum())
        if len(folded) >= PERSONAL_WORD_MIN:
            words.add(folded)
    return words


# Takes the password, the full name and the email; returns True when the password contains one of the participant's words.
def contains_personal_word(password, full_name, email):
    haystack = _alnum_fold(password)
    return any(word in haystack for word in personal_words(full_name, email))


# The one decision both sides make. Takes the password and, when known, the participant's full name and email; returns
# None when the password is acceptable, else the first problem found (PASSWORD_RULES, PASSWORD_CHARACTERS,
# PASSWORD_TOO_LONG, PASSWORD_PERSONAL), in the order a person can act on them: the visible checklist first.
def password_problem(password, full_name="", email=""):
    if not all(password_checks(password)):
        return PASSWORD_RULES
    form = normalise_password(password)
    if _has_unacceptable_character(form):
        return PASSWORD_CHARACTERS
    if len(form) > PASSWORD_MAX:
        return PASSWORD_TOO_LONG
    if contains_personal_word(password, full_name, email):
        return PASSWORD_PERSONAL
    return None


# -------------------------------------------------------------------------------------------------- recovery questions
# UXD-15: capitals, spaces and punctuation are ignored for the distinctness check only; the stored text is unchanged.
# Takes a question (or any text); returns the comparison key.
def question_key(text):
    folded = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(ch for ch in folded if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


# The ONE normalisation of an answer (see the module docstring). Takes the answer; returns its comparison form.
def normalise_answer(text):
    return "".join(unicodedata.normalize("NFKC", text or "").casefold().split())


# Judges three questions and three answers together. Takes the questions, the answers and, when known, the password,
# the full name and the email. Returns (question problems, answer problems): two lists of three entries, each None or a
# code -- QUESTION_MISSING, (QUESTION_SAME, earlier index), ANSWER_SHORT, (ANSWER_SAME, earlier index), ANSWER_PERSONAL,
# ANSWER_IN_QUESTION. Pure; the answers are compared, never stored or printed.
def recovery_problems(questions, answers, password="", full_name="", email=""):
    q_problems = [None] * QUESTION_COUNT
    a_problems = [None] * QUESTION_COUNT
    q_keys = [question_key(q) for q in questions]
    for i, q in enumerate(questions):
        if not (q or "").strip():
            q_problems[i] = QUESTION_MISSING
            continue
        for j in range(i):
            if q_keys[j] and q_keys[j] == q_keys[i]:
                q_problems[i] = (QUESTION_SAME, j)
                break
    a_keys = [normalise_answer(a) for a in answers]
    password_key = normalise_answer(password)
    own_keys = {key for key in (normalise_answer(full_name), normalise_answer(email)) if key}
    for i, a in enumerate(answers):
        if len(a_keys[i]) < ANSWER_MIN:           # counted on the normalised form: spaces never count towards the 4
            a_problems[i] = ANSWER_SHORT
            continue
        for j in range(i):
            if a_keys[j] == a_keys[i] and a_problems[j] != ANSWER_SHORT:
                a_problems[i] = (ANSWER_SAME, j)
                break
        if a_problems[i] is not None:
            continue
        if a_keys[i] in own_keys or (password_key and password_key in a_keys[i]):
            a_problems[i] = ANSWER_PERSONAL
        elif i < len(questions) and question_key(a) and question_key(a) in q_keys[i]:
            a_problems[i] = ANSWER_IN_QUESTION
    return q_problems, a_problems
