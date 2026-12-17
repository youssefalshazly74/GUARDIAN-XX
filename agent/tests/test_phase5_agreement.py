"""Phase 5 (A1): the participant agreement must say only what GuardianX actually does.

Every expectation below comes from a requirement or from a fact checked in the source, never from the
text under test (see `.claude/phase4/artifacts/consent_review/CLAIM_AUDIT.md`):

- REQ-AG AG-1/AG-2/AG-3: no feature identifiers; matches what is collected and what is not; study
  duration, contact route, withdrawal route and retention are marked placeholders, none invented.
- REQ-WD WD-3: no promise of deletion, withdrawal processing or a retention period.
- REQ-AG AG-7 / UXD-9: visibly an illustrative draft, never presented as approved.
- AB-1: the agreement, OB-3 and About name the same twelve things and the same never-recorded list.
- Source facts the text depends on: the agent has no network code (nothing is sent); the uninstaller
  leaves `~/.guardianx` alone; the buffer is a plain SQLite file; the dev stub saves no personal data.
  Each is pinned below, so adding upload code, encryption or a deletion path makes the matching
  sentence of the agreement fail here and forces a review of it.
"""

import re
from pathlib import Path

import pytest
import yaml

from agent.src import consent_gate
from agent.src.agreement_draft import CONSENT_TEXT, DRAFT_LABEL
from agent.src.app.setup_pages import MEASURES, NEVER_RECORDED

ROOT = Path(__file__).resolve().parents[2]
TEXT = CONSENT_TEXT
# One apostrophe style for every phrase test (the text may use either).
LOWER = TEXT.lower().replace("’", "'")


def _sentences(text):
    """Splits on sentence ends, blank lines and bullets; keeps a bracketed placeholder whole."""
    flat = re.sub(r"\[[^\]]*\]", lambda m: m.group(0).replace(".", "․"), text)
    parts = re.split(r"(?<=[.!?])\s+|\n+", flat)
    return [p.strip() for p in parts if p.strip()]


def _feature_names():
    spec = yaml.safe_load((ROOT / "shared" / "feature_spec.yaml").read_text(encoding="utf-8"))
    return [f["name"] for f in spec["features"]]


# ---------------------------------------------------------------- AG-7 / UXD-9: it is a draft
def test_p5_the_text_opens_as_an_illustrative_development_draft():
    first_lines = "\n".join(TEXT.strip().splitlines()[:6])
    assert "ILLUSTRATIVE DEVELOPMENT DRAFT — NOT APPROVED FOR REAL PARTICIPANTS" in first_lines


def test_p5_the_text_says_a_technical_audit_is_not_ethics_approval():
    assert re.search(r"not (an )?ethics approval", LOWER)
    assert re.search(r"not (an )?approval by the study team|not been approved by the study team", LOWER)


def test_p5_the_version_line_is_the_gate_constant():
    m = re.search(r"Document Version:\s*(\S+)", TEXT)
    assert m and m.group(1) == consent_gate.CONSENT_VERSION


def test_p5_the_text_changed_so_the_version_changed_ag5():
    """AG-5: a text change increments CONSENT_VERSION. v3 was the previous text."""
    assert consent_gate.CONSENT_VERSION != "2026-09-15.v3"


def test_p5_the_draft_label_is_unchanged():
    assert DRAFT_LABEL == "Draft — not approved for study use"


# ---------------------------------------------------------------- AG-1 / AG-2: what is collected
def test_p5_no_feature_identifier_appears_in_the_text():
    for name in _feature_names():
        assert name not in TEXT, name


def test_p5_the_twelve_measures_and_never_recorded_lists_match_the_app_verbatim():
    assert len(MEASURES) == 12
    for item in MEASURES + NEVER_RECORDED:
        assert item in TEXT, item


def test_p5_it_does_not_claim_typed_characters_are_never_captured():
    """The keyboard hook receives each key (`hooks/keyboard.py:key_name`); only what is SAVED is limited."""
    assert "never captured" not in LOWER
    assert "in the computer's memory" in LOWER
    assert re.search(r"(does not|do not) (save|keep|store)", LOWER)


def test_p5_it_says_when_the_monitoring_happens():
    """Pinned facts: hooks run only between Start and Pause/End (collector.start/stop); GuardianX never starts a
    session by itself (home_page N1, setup_pages OB-10); the hooks are system-wide (hooks/keyboard.py, mouse.py)."""
    assert "measures only while a session is running" in LOWER
    assert "never starts measuring by itself" in LOWER
    assert "every program" in LOWER


def test_p5_it_describes_the_controls_as_they_behave():
    """Pause stops the hooks (session_controller._pause); End asks first, from the window and from the tray
    (home_page 'Keep measuring' dialog; shell.request_end_session); Start is in the window and the tray."""
    assert "pause stops measuring and resume continues" in LOWER
    assert "end session finishes the session, and guardianx asks you to confirm first" in LOWER
    assert "in the guardianx window or from its icon in the notification area" in LOWER


def test_p5_it_says_what_the_foreground_app_and_mouse_readings_do_and_do_not_use():
    """app_focus reads the process NAME only (pinned by test_phase5_app_focus); pointer movement feeds
    active_time_s, app_state and mouse_idle (epoch.py:355-359, 498, 511) but its path is never saved."""
    assert "recognised only from the name of its program" in LOWER
    assert "window titles, file names and web addresses are not looked at" in LOWER
    assert "mouse movement is used only to measure when you are active and the longest pause" in LOWER
    assert "the path of the pointer is not saved" in LOWER
    assert "only to find the longest pause" not in LOWER      # the v4.0 wording: false, movement also counts activity


def test_p5_it_discloses_what_else_is_saved_beside_the_summaries():
    """sqlite_store.local_sessions.device_id, consent_gate.record, notify.LOG_PATH, client_state (settings, setup flags)."""
    assert "a folder named .guardianx" in LOWER
    assert "when each session began and ended" in LOWER
    # N12 (2026-10-21): the code is random now; the text must say so and must not claim it is hardware-derived.
    assert "a random code" in LOWER and "not derived from this computer's identifiers" in LOWER
    assert "a code derived from this computer's identifiers" not in LOWER
    assert "not your name" in LOWER and "can be linked to you" in LOWER
    assert "not " + "you)" not in LOWER                       # the v4.0 reassurance '(…identifies this computer, not you)'
    assert "which version, when, and on which installation" in LOWER
    assert "agent.log" in LOWER
    assert "it does not record what you type" in LOWER
    # N10 (2026-10-21, Policy P12): the log holds no folder path or user name, is chained and size-limited, and
    # the agreement no longer invites sending the raw log to support.
    assert "folder paths and your windows user name are removed" in LOWER
    assert "usually include your windows user name" not in LOWER
    assert "three files of about 1 mb each" in LOWER
    # 2026-10-21 (P12, O-5): Settings saves a sanitised support file; it no longer shows the log's location.
    assert "settings can save a support file" in LOWER and "tech support team" in LOWER
    assert "settings shows where it is" not in LOWER
    assert "send it to the tech support team" not in LOWER
    assert "sign-in choice" in LOWER and "whether setup finished" in LOWER


def test_p5_it_names_the_age_requirement():
    """validation.AGE_MIN = 18 and the checkbox says 18 (app/validation.py:23, setup_pages AGREE_LABEL)."""
    from agent.src.app import validation
    assert validation.AGE_MIN == 18                                     # the text and the check share one number
    assert "you must be 18 or older to take part" in LOWER
    assert "that you are 18 or older" in LOWER


# ---------------------------------------------------------------- the false claims of v3
@pytest.mark.parametrize("phrase", [
    "first name",                       # D1: the app asks for a full name
    "system tray",                      # v3 pointed at the tray as the only place to start
    "single click",                     # End session asks first
    "over tls", "transmitted to the study server", "sent to the study server",
    "argon2id", "encrypted at rest",    # no server and no hashing exist in this build
    "pseudonymous participant identifiers",
    "gateway",                          # no network-identity code exists
    "4 contextual fields", "security recovery questions",
    "complete sovereignty",
    "penalis", "penaliz", "without penalty", "no penalty",   # a promise about consequences is the study team's to make
    "securely", "confidential", "anonymous",   # no security or confidentiality promise is supported
    "withdrawal and permanent deletion", "permanent deletion",
])
def test_p5_unsupported_claim_is_absent(phrase):
    assert phrase not in LOWER


# ---------------------------------------------------------------- WD-3 / AG-3
WD3_WORDS = re.compile(r"delet|withdraw|retention|retain|erase|destroy|kept for", re.I)
NEGATION = re.compile(r"\b(not|no|cannot|never)\b|n't\b", re.I)


def test_p5_every_deletion_withdrawal_or_retention_sentence_is_a_placeholder_or_a_negation():
    """Amended 2026-10-21 (N1, O-5): the one positive sentence allowed describes the in-app control the program
    itself provides ("Withdraw and delete my data" in Settings). Retention and what the study team does stay
    placeholders or negations (C14)."""
    hits = [s for s in _sentences(TEXT.replace("’", "'")) if WD3_WORDS.search(s)]
    assert hits, "the agreement must at least say that these are not yet defined"
    for s in hits:
        if "withdraw and delete my data in settings" in s.lower():
            assert not re.search(r"retention|retain|kept for", s, re.I), s
            continue
        assert s.startswith("[") or NEGATION.search(s), s


@pytest.mark.parametrize("topic", ["study lasts", "contact", "stop taking part", "kept", "ethics"])
def test_p5_missing_study_facts_are_marked_placeholders_ag3(topic):
    placeholders = re.findall(r"\[[^\]]*\]", TEXT)
    assert any(topic in p.lower() and "not yet provided" in p.lower() for p in placeholders), topic


def test_p5_no_invented_period_contact_or_approval():
    assert not re.search(r"\b\d+\s*(day|week|month|year)s?\b", LOWER)
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", TEXT)
    no_version_line = "\n".join(l for l in TEXT.splitlines() if not l.startswith("Document Version:"))
    assert not re.search(r"\+?\d[\d\s().-]{7,}\d", no_version_line)
    cleaned = LOWER.replace("not been approved by", "").replace("not approved by", "").replace("not an approval by", "")
    assert "approved by" not in cleaned


# ---------------------------------------------------------------- source facts the text depends on
# Windows internet APIs and download tools. The word boundaries must be real regex escapes: a literal 0x08 byte here once
# made the curl / wget / PowerShell branches match nothing (closure review CR2-1).
NETWORK_TOOLS = re.compile(r"InternetOpen|WinHttp|wininet|\bcurl\b|\bwget\b|\bPowerShell\b.*Invoke-WebRequest", re.I)


def test_p5_the_network_tool_pattern_matches_what_it_is_meant_to_find():
    for hit in ("subprocess.run(['curl', 'https://x'])", 'os.system("wget http://x")', 'PowerShell -c Invoke-WebRequest u',
                'InternetOpenW', 'WinHttpOpen', 'import wininet'):
        assert NETWORK_TOOLS.search(hit), hit
    for miss in ('curling stones', 'wgetter', 'PowerShells are fine'):
        assert not NETWORK_TOOLS.search(miss), miss


def test_p5_fact_the_agent_contains_no_network_code_so_nothing_is_sent():
    """AST scan of every import in agent/src, plus a text scan for the Windows internet APIs and download tools.
    The one outbound-adjacent action is `os.startfile('mailto:…')` in the Tech Support Email button, a user click
    that opens the person's own mail program; it is not network code of the agent."""
    import ast
    banned = {"requests", "urllib", "urllib3", "http", "httpx", "socket", "ssl", "ftplib", "smtplib", "poplib", "imaplib",
              "telnetlib", "xmlrpc", "websocket", "websockets", "aiohttp", "asyncio", "webbrowser", "subprocess"}
    offenders = []
    for path in (ROOT / "agent" / "src").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            offenders += [(str(path.relative_to(ROOT)), n) for n in names if n.split(".")[0] in banned]
        if NETWORK_TOOLS.search(source):
            offenders.append((str(path.relative_to(ROOT)), "internet API or download tool"))
    assert offenders == []
    assert re.search(r"(does not|doesn't) send", LOWER)


def test_p5_fact_uninstalling_leaves_the_data_and_the_text_says_so():
    iss = (ROOT / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8", errors="replace")
    delete_section = iss.split("[UninstallDelete]", 1)[1].split("[Code]", 1)[0]
    assert ".guardianx" not in delete_section
    # N1 (2026-10-21): the uninstaller now ASKS (default No) before deleting; the text says it does not delete
    # unless the participant chooses to (test_n1_uninstall_offer.py pins the installer side).
    assert "procedure OfferDataDeletion" in iss and "MB_DEFBUTTON2" in iss
    assert re.search(r"uninstall\w* (guardianx )?(does not|doesn't) (remove|delete)", LOWER)
    assert "unless you choose to: it asks first" in LOWER


def test_p5_fact_the_buffer_is_encrypted_and_the_text_says_so():
    """Superseded 2026-10-21 (N4, O-7): the shipped entry point seals the buffer (main.SEAL_BUFFER) with AES-256-GCM
    under a DPAPI-protected key and makes the folder user-only; the text says so and states the same-account limit."""
    import agent.src.main as main_mod

    src = (ROOT / "agent" / "src" / "buffer" / "sealed_store.py").read_text(encoding="utf-8")
    assert "seal_bytes" in src and "data_key" in src and "restrict_to_current_user" in src
    assert main_mod.SEAL_BUFFER is True or main_mod.SEAL_BUFFER is False     # conftest turns it off for legacy tests
    assert "SEAL_BUFFER = True" in (ROOT / "agent" / "src" / "main.py").read_text(encoding="utf-8")
    assert "not encrypted" not in LOWER
    assert "encrypts that file and its backup copies" in LOWER and "only your windows account" in LOWER
    assert "could still read it while you are signed in" in LOWER


def test_p5_fact_the_dev_stub_saves_no_personal_details_and_the_text_says_so():
    import inspect
    from agent.src.sync.enroll_client import DevStubEnrollmentClient
    body = inspect.getsource(DevStubEnrollmentClient.enroll)
    # The stub reads the device id from the payload and nothing else: no name, email, age, password
    # or answers are read, stored or sent (EN-8; the controller clears them once a result returns).
    assert 'payload.get("device_id"' in body
    for personal in ("full_name", "email", "age", "work_field", "password", "security_questions"):
        assert personal not in body, personal
    section5 = LOWER.split("5. your account details", 1)[1].split("6. taking part", 1)[0]
    assert "not saved on this computer" in section5 and "not sent anywhere" in section5


def test_p5_local_only_statement_agrees_with_onboarding_where_its_kept():
    """OB-3 says: 'On this computer. This development build doesn't send anything to the study team.'"""
    assert "only on this computer" in LOWER


# ---------------------------------------------------------------- no participant-facing string repeats a v3 claim
FALSE_CLAIMS = (
    "sent to the study server", "gateway's address", "never captured", "permanent deletion",
    "complete withdrawal", "unfamiliar", "over tls", "encrypted at rest", "argon2id",
    "stay with the study team",        # OB-4 said so; the development stub saves and sends nothing
    "know you",                        # OB-4 helper said "…the study team to know you"; nothing is sent to the study team
    "never ends a session without asking you",   # hook failure, Windows shutdown and Quit all end it
    "only to find the longest",        # movement also counts toward activity (epoch.py:355-359)
)


def _string_literals_outside_docstrings(path):
    import ast
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]


def test_p5_no_string_in_the_agent_repeats_an_unsupported_v3_claim():
    """Covers the in-window pages, the tray, message boxes AND the legacy wizard screens, which are
    unreachable today (main.py) but are corrected so that bundling them cannot ship a false statement."""
    offenders = []
    for path in sorted((ROOT / "agent" / "src").rglob("*.py")):
        for text in _string_literals_outside_docstrings(path):
            low = text.lower().replace("’", "'")
            for claim in FALSE_CLAIMS:
                if claim in low:
                    offenders.append((str(path.relative_to(ROOT)), claim))
    assert offenders == []
