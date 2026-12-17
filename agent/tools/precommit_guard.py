"""Pre-commit guard (security remediation 2026-10-21; findings N2, N3; Policy P14).

P14: "Datasets, databases, model weights, logs, builds and secrets SHALL NOT be committed to
repositories. Ignore rules SHALL cover .env*, *.sqlite*, *.log, *.csv, *.exe, release/, dist/ and
tooling folders, enforced by pre-commit hooks." and "Source code, tests and builds SHALL NOT contain
personal data of real people."

Usage (pre-commit passes the staged file names; see .pre-commit-config.yaml):
    python -B agent/tools/precommit_guard.py FILE [FILE ...]
Exit 0 when every file is acceptable, 1 otherwise. A finding names the file, the line and the rule,
NEVER the matched text: a guard that prints a secret or a phone number would leak it into the
terminal and any CI log (P12).

It is a local, offline guard. It does not replace the repository's secret scanning (P14 CI) and it
cannot prove a file is free of personal data: the contact rules are shape-based.
"""

import re
import sys
from pathlib import PurePosixPath

# Paths that never belong in a commit (P14), matched on the normalised relative path.
FORBIDDEN_NAME_PATTERNS = (
    re.compile(r"(^|/)\.env(\.|$)"),          # .env, .env.local, ... (.env.example allowed below)
    re.compile(r"\.sqlite[^/]*$"),             # *.sqlite, *.sqlite3, *.sqlite-wal, *.sqlite.bak
    re.compile(r"\.db$"),
    re.compile(r"\.log$"),
    re.compile(r"\.csv$"),
    re.compile(r"\.exe$"),
    re.compile(r"\.reg$"),
)
FORBIDDEN_DIRS = ("release", "dist", "build", ".claude", "VM_FILES", "gitest", ".venv", "venv")
ALLOWED_NAMES = (".env.example",)

# Content rules. Each is (rule id, compiled pattern). Values are never printed.
_SECRET_NAMES = r"(SESSION_SECRET|PII_ENCRYPTION_KEY|SECRET_KEY|API_KEY|ACCESS_TOKEN|PRIVATE_KEY)"
CONTENT_RULES = (
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("named-secret-with-value", re.compile(_SECRET_NAMES + r"\s*[=:]\s*[\"']?[A-Za-z0-9+/=_\-]{12,}")),
    ("url-with-password", re.compile(r"[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s@/]{4,}@")),
    ("email-address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone-number", re.compile(r"(?<![\w.])(?:\+?20[\s-]?1[0125]|01[0125])[\s-]?\d{4}[\s-]?\d{4}(?!\w)")),
)
# Placeholder domains only (RFC 2606 / 6761).
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net")
ALLOWED_EMAIL_TLDS = (".invalid", ".test", ".example", ".localhost")
URL_PLACEHOLDER_PASSWORDS = ("password", "<password>", "${POSTGRES_PASSWORD}", "changeme", "CHANGE_ME")


# Normalises a path to forward slashes without a leading "./". Takes a str; returns a str.
def _norm(path):
    p = str(PurePosixPath(path.replace("\\", "/")))
    return p[2:] if p.startswith("./") else p


# Says why a path is forbidden. Takes a path; returns a rule id or None.
def path_violation(path):
    rel = _norm(path)
    name = rel.rsplit("/", 1)[-1]
    if name in ALLOWED_NAMES:
        return None
    parts = rel.split("/")
    for d in FORBIDDEN_DIRS:
        if d in parts[:-1]:
            return f"forbidden-folder:{d}"
    for pat in FORBIDDEN_NAME_PATTERNS:
        if pat.search(rel):
            return "forbidden-file-type"
    return None


def _email_allowed(match_text):
    domain = match_text.rsplit("@", 1)[-1].lower()
    return domain in ALLOWED_EMAIL_DOMAINS or domain.endswith(ALLOWED_EMAIL_TLDS)


# A value that says it is synthetic ("SESSION_SECRET=synthetic-not-a-secret") is a test fixture, not a secret: the tests
# need such assignments to exercise the .env parser. Takes the matched text; returns True for those values only.
def _secret_value_is_marked_synthetic(match_text):
    value = re.split(r"[=:]", match_text, maxsplit=1)[1].strip().strip("\"'").lower()
    return value.startswith("synthetic")


def _url_password_allowed(match_text):
    secret = match_text.split("://", 1)[1].split(":", 1)[1].rstrip("@")
    return secret in URL_PLACEHOLDER_PASSWORDS


# Scans text for content rules. Takes the text; returns [(line number, rule id)] without values.
def content_violations(text):
    found = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for rule, pat in CONTENT_RULES:
            for m in pat.finditer(line):
                if rule == "email-address" and _email_allowed(m.group(0)):
                    continue
                if rule == "url-with-password" and _url_password_allowed(m.group(0)):
                    continue
                if rule == "named-secret-with-value" and _secret_value_is_marked_synthetic(m.group(0)):
                    continue
                found.append((lineno, rule))
                break
    return found


# Checks the given files. Takes a list of paths and a reader (path -> text or None); returns
# [(path, line or 0, rule id)].
def check_files(paths, read_text):
    problems = []
    for path in paths:
        rule = path_violation(path)
        if rule:
            problems.append((_norm(path), 0, rule))
            continue
        text = read_text(path)
        if text is None:
            continue
        for lineno, rule in content_violations(text):
            problems.append((_norm(path), lineno, rule))
    return problems


def _read(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read(2_000_000)
    except OSError:
        return None
    if b"\x00" in data[:8192]:
        return None  # binary: the path rules above are what apply
    return data.decode("utf-8", errors="replace")


def main(argv):
    problems = check_files(argv, _read)
    for path, lineno, rule in problems:
        where = f"{path}:{lineno}" if lineno else path
        print(f"precommit_guard: {where}: {rule}")
    if problems:
        print(f"precommit_guard: {len(problems)} problem(s); commit refused (values are never printed).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
