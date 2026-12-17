"""Account and recovery-question validation for setup screens 5 and 6 (Phase 4 Stage 4.2; restored 2026-10-23).

Toolkit-free so the rules are tested without a window. The password and recovery rules themselves live in
`shared/credential_rules.py` (one source for this client and the future server); this module turns their codes into
participant-facing messages and keeps the rest of the account rules. Sources:
- **D1** (`.claude/phase2/STATE.md`, rules in `.claude/phase2/PLAN.md` §7): one Full name field. Trim;
  collapse internal whitespace; 2–100 characters; at least one letter in any script; reject control
  characters, bidi overrides/isolates (U+202A–U+202E, U+2066–U+2069) and other invisible format
  characters; allow ZWJ/ZWNJ, hyphens, ' and ’, periods and digits, in any order; single-word names.
- **D3 is RESTORED (owner directive 2026-10-23, R1)**: at least one number (0–9) and at least one symbol, as before, and
  the length raised from 10 to 15 (Policy P06's minimum, kept). Added: at most 256 characters accepted; no control or
  invisible character; no name or email inside the password; everything judged on the NFKC form the server hashes.
- Age: a whole number from 18 to 100 (OB-5b, unchanged). Email: the shape name@example.com.
- **REQ-WB** (r6.4, UXD-33): exactly 30 options, in the user's order, each with a stable identifier;
  `work_field` carries the identifier; anything else is never mapped (WB-6).
- **Recovery questions are RESTORED (owner directive 2026-10-23, R2)**: three, written by the participant, distinct;
  answers at least 4 characters and distinct ignoring capitals and spaces (Decision 16); **UXD-15**: question distinctness
  also ignores punctuation — for the distinctness check only, the stored text is unchanged. Added: an answer may not be
  the password, the name or the email, or part of its own question.
- **Finding N8 / Policy P06 stay OPEN.** The 2026-10-21 remediation removed the questions and the number-and-symbol rule
  because P06 (NIST SP 800-63B-4) forbids security questions and composition rules; the owner has overridden that. No
  exception is registered (the Security & GRC Lead role is unassigned). See the 2026-10-23 handoff artifact.
"""

import re
import unicodedata

from shared import credential_rules as CR

FULL_NAME_MIN, FULL_NAME_MAX = 2, 100
PASSWORD_MIN = CR.PASSWORD_MIN                  # 15: D3's 10 raised to Policy P06's minimum
PASSWORD_MAX = CR.PASSWORD_MAX                  # 256 accepted; P06 requires at least 64
PASSWORD_ACCEPTED_MAX_AT_LEAST = 64             # P06: passwords of at least 64 characters SHALL be accepted (pinned by a test)
AGE_MIN, AGE_MAX = 18, 100
ANSWER_MIN = CR.ANSWER_MIN

# REQ-WB WB-2, in this order (identifier, label). Identifiers are stable and never shown.
WORK_BACKGROUNDS = (
    ("not_working", "Not currently working"),
    ("other", "Other / not listed"),
    ("software_development", "Software development"),
    ("it_support_sysadmin", "IT support / systems administration"),
    ("cybersecurity", "Cybersecurity"),
    ("data_analysis_bi", "Data analysis / business intelligence"),
    ("data_science_ai_ml", "Data science / AI / machine learning"),
    ("engineering", "Engineering"),
    ("technical_support_help_desk", "Technical support / help desk"),
    ("research_academia", "Research / academia"),
    ("healthcare_medicine", "Healthcare / medicine"),
    ("pharmacy_nursing_allied_health", "Pharmacy / nursing / allied health"),
    ("education_teaching_training", "Education / teaching / training"),
    ("finance_banking_insurance", "Finance / banking / insurance"),
    ("accounting_audit_tax", "Accounting / audit / tax"),
    ("business_management_operations", "Business management / operations"),
    ("human_resources_recruitment", "Human resources / recruitment"),
    ("sales_business_development", "Sales / business development"),
    ("customer_service_call_center", "Customer service / call center"),
    ("marketing_digital_marketing", "Marketing / digital marketing"),
    ("communications_pr_media", "Communications / public relations / media"),
    ("design_ux_ui_creative", "Design / UX/UI / creative work"),
    ("architecture_construction", "Architecture / construction"),
    ("manufacturing_production", "Manufacturing / production"),
    ("logistics_supply_chain_procurement", "Logistics / supply chain / procurement"),
    ("retail_ecommerce", "Retail / e-commerce"),
    ("hospitality_tourism_food_service", "Hospitality / tourism / food service"),
    ("skilled_trades_maintenance_technician", "Skilled trades / maintenance / technician"),
    ("public_administration_government_nonprofit", "Public administration / government / nonprofit"),
    ("freelance_self_employed_entrepreneur", "Freelance / self-employed / entrepreneur"),
)
WORK_BACKGROUND_IDS = tuple(i for i, _ in WORK_BACKGROUNDS)

# Participant-facing messages (design system §11 voice; OB-5b).
MSG_NAME = "Enter your full name: 2 to 100 characters, with at least one letter."
MSG_NAME_CHARS = "Your name can use letters, spaces, hyphens, apostrophes, periods and numbers."
MSG_AGE = "Enter your age as a whole number, like 24."
MSG_AGE_UNDER = "You need to be 18 or older to take part."
MSG_AGE_OVER = "Enter an age from 18 to 100."
MSG_WORK = "Choose your work background."
MSG_EMAIL = "Enter an email address like name@example.com."
MSG_PASSWORD = "Your password needs all three things listed below it."
MSG_PASSWORD_CHARACTERS = "Your password can’t contain control or invisible characters."
MSG_PASSWORD_LONG = "Your password can have at most 256 characters."
MSG_PASSWORD_PERSONAL = "Your password can’t contain your name or your email address."
MSG_CONFIRM = "The passwords don’t match."
MSG_QUESTION = "Write a question."
MSG_ANSWER = "Write at least 4 characters."
MSG_ANSWER_PERSONAL = "Your answer can’t be your password, your name or your email address."
MSG_ANSWER_IN_QUESTION = "Your answer can’t be a part of its own question."
PASSWORD_RULES = ("At least 15 characters", "At least one number (0–9)", "At least one symbol, such as ! ? # or @")
_PASSWORD_MESSAGES = {CR.PASSWORD_RULES: MSG_PASSWORD, CR.PASSWORD_CHARACTERS: MSG_PASSWORD_CHARACTERS,
                      CR.PASSWORD_TOO_LONG: MSG_PASSWORD_LONG, CR.PASSWORD_PERSONAL: MSG_PASSWORD_PERSONAL}

_BIDI_CONTROLS = {chr(c) for c in range(0x202A, 0x202F)} | {chr(c) for c in range(0x2066, 0x206A)}
_JOINERS = {"‌", "‍"}
_NAME_PUNCT = {"-", "‐", "‑", "'", "’", "."}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")


def normalise_full_name(value):
    """Trim and collapse internal whitespace (D1)."""
    return " ".join((value or "").split())


def full_name_error(value):
    """Returns None when the D1 rules pass, else the message."""
    raw = value or ""
    for ch in raw:
        if ch in _JOINERS:
            continue
        cat = unicodedata.category(ch)
        if ch in _BIDI_CONTROLS or cat in ("Cc", "Cf", "Co", "Cs", "Cn") or (ch.isspace() and ch != " "):
            return MSG_NAME_CHARS
    name = normalise_full_name(raw)
    if not FULL_NAME_MIN <= len(name) <= FULL_NAME_MAX:
        return MSG_NAME
    if not any(unicodedata.category(ch).startswith("L") for ch in name):
        return MSG_NAME
    for ch in name:
        cat = unicodedata.category(ch)
        if ch == " " or ch in _JOINERS or ch in _NAME_PUNCT or cat[0] in ("L", "M", "N"):
            continue
        return MSG_NAME_CHARS
    return None


def password_checks(password):
    """The three D3 checks, in PASSWORD_RULES order, as booleans (the live checklist)."""
    return CR.password_checks(password)


def password_error(password, full_name="", email=""):
    """None when the password is acceptable, else the message. The name and email (when given) are the words the
    password must not contain; the checklist shows only the three visible conditions."""
    problem = CR.password_problem(password, full_name, email)
    return None if problem is None else _PASSWORD_MESSAGES[problem]


def confirm_error(password, confirm):
    return None if (confirm or "") == (password or "") and confirm else MSG_CONFIRM


def age_error(value):
    text = (value or "").strip()
    if not text.isascii() or not text.isdigit():
        return MSG_AGE
    age = int(text)
    if age < AGE_MIN:
        return MSG_AGE_UNDER
    if age > AGE_MAX:
        return MSG_AGE_OVER
    return None


def email_error(value):
    return None if _EMAIL.match((value or "").strip()) else MSG_EMAIL


def work_background_error(identifier):
    return None if identifier in WORK_BACKGROUND_IDS else MSG_WORK


def work_background_label(identifier):
    return dict(WORK_BACKGROUNDS).get(identifier, "")


def recovery_errors(questions, answers, password="", full_name="", email=""):
    """Returns (question errors, answer errors): two lists of three messages or None. The password, name and email (when
    given) are only compared with the answers; nothing here stores or prints an answer."""
    q_problems, a_problems = CR.recovery_problems(questions, answers, password, full_name, email)
    q_err, a_err = [None] * 3, [None] * 3
    for i, problem in enumerate(q_problems):
        if problem == CR.QUESTION_MISSING:
            q_err[i] = MSG_QUESTION
        elif problem:
            q_err[i] = (f"This question is the same as question {problem[1] + 1}. Each question needs to be different "
                        "(capitals, spaces and punctuation are ignored).")
    for i, problem in enumerate(a_problems):
        if problem == CR.ANSWER_SHORT:
            a_err[i] = MSG_ANSWER
        elif problem == CR.ANSWER_PERSONAL:
            a_err[i] = MSG_ANSWER_PERSONAL
        elif problem == CR.ANSWER_IN_QUESTION:
            a_err[i] = MSG_ANSWER_IN_QUESTION
        elif problem:
            a_err[i] = (f"This answer is the same as your answer to question {problem[1] + 1}. Each answer needs to be "
                        "different (capitals and spaces are ignored).")
    return q_err, a_err


def draft_problem_page(draft):
    """The first setup screen whose stored draft fails its rules ("OB-5", "OB-6"), or None.

    Review and Confirm re-check the whole draft (4.2 review F1): a value changed through Edit and then
    left with Back never passed that screen's Continue, so it must not reach the enroll call.
    """
    account = (full_name_error(draft.full_name), age_error(draft.age), work_background_error(draft.work_field),
               email_error(draft.email), password_error(draft.password, draft.full_name, draft.email),
               confirm_error(draft.password, draft.confirm_password))
    if any(account):
        return "OB-5"
    q_err, a_err = recovery_errors(draft.questions, draft.answers, draft.password, draft.full_name, draft.email)
    if any(q_err) or any(a_err):
        return "OB-6"
    return None
