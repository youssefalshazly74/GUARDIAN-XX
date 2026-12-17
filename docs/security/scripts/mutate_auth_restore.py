"""Mutation battery for the restored password conditions, recovery questions and the server reference core (2026-10-23).

Same method as .claude/security/evidence/session_20261022_final/scripts/mutate_final.py: every mutant is applied to a SCRATCH
MIRROR of the code, never to the repository, so no repository file is ever changed. Each mutant must be KILLED (its targeted
tests fail); a survivor means a control is not pinned by a test.

Usage (from the repository root):  python -B mutate_auth_restore.py SCRATCH_DIR PLUGIN_DIR OUT_JSON
  SCRATCH_DIR  an empty folder outside the repository; the mirror is built inside it
  PLUGIN_DIR   the folder holding nohook_plugin.py (agent/tools)
  OUT_JSON     result file (refuses to overwrite)
Optional environment variable MUTANT_ONLY="P1,S3" re-runs only the named mutants.
The mirror copies agent/, shared/ and server/ and the few root files the tests read; never .env, release/ or .claude/.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path.cwd()
SCRATCH, PLUGIN, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
assert not OUT.exists(), f"refusing to overwrite {OUT}"
MIRROR = SCRATCH / "mirror"
ROOT_FILES = ["docker-compose.yml", "requirements.txt", "requirements.lock", "requirements-build.lock",
              "requirements-dev.lock", ".gitignore", ".pre-commit-config.yaml", ".env.example", "build_spec.html"]

T = "agent/tests/"
RULES = [T + "test_credential_rules.py"]
SETUP = [T + "test_credential_rules.py", T + "test_stage42_setup.py", T + "test_stage42_foundations.py"]
SERVER = ["server/tests/test_recovery_core.py"]
CR = "shared/credential_rules.py"
VAL, EC, PAGES = "agent/src/app/validation.py", "agent/src/enrollment_controller.py", "agent/src/app/setup_pages.py"
CRED, LOCK, REC, MEM = ("server/app/services/credentials.py", "server/app/services/lockouts.py",
                        "server/app/services/recovery.py", "server/app/services/memory_store.py")

# (name, file, old text, new text, tests). `old` must occur exactly once in the mirror's file.
MUTANTS = [
    # --- the three password conditions and their hardening -------------------------------------------------------------
    ("P1 the number is no longer required", CR, 'any("0" <= ch <= "9" for ch in form),', "True,", RULES),
    ("P2 the symbol is no longer required", CR, 'any(unicodedata.category(ch)[0] in ("P", "S") for ch in form),', "True,", RULES),
    ("P3 the minimum length drops from 15 to 14", CR, "PASSWORD_MIN = 15", "PASSWORD_MIN = 14", RULES),
    ("P4 the maximum length is no longer enforced", CR, "    if len(form) > PASSWORD_MAX:", "    if False:", RULES),
    ("P5 invisible and control characters are accepted", CR, "    if _has_unacceptable_character(form):", "    if False:", RULES),
    ("P6 the participant's own words are accepted", CR, "    if contains_personal_word(password, full_name, email):", "    if False:", RULES),
    ("P7 the NFKC normalisation of passwords is dropped", CR, 'return unicodedata.normalize("NFKC", password or "")', 'return password or ""', RULES),
    ("P8 a space counts as a symbol", CR, 'any(unicodedata.category(ch)[0] in ("P", "S") for ch in form),', "any(not ch.isalnum() for ch in form),", RULES),
    ("P9 the client ignores the name and email when judging a password", VAL,
     "    problem = CR.password_problem(password, full_name, email)", "    problem = CR.password_problem(password)", SETUP),
    ("P10 the account page does not pass the name and email", PAGES,
     "V.password_error(self.password.get(), self.name.get(), self.email.get())", "V.password_error(self.password.get())", SETUP),
    # --- the three recovery questions ------------------------------------------------------------------------------------
    ("Q1 answers are compared without NFKC", CR, 'return "".join(unicodedata.normalize("NFKC", text or "").casefold().split())',
     'return "".join((text or "").casefold().split())', RULES),
    ("Q2 spaces are kept inside an answer", CR, 'return "".join(unicodedata.normalize("NFKC", text or "").casefold().split())',
     'return unicodedata.normalize("NFKC", text or "").casefold().strip()', RULES),
    ("Q3 the 4-character minimum is counted before normalising", CR, "        if len(a_keys[i]) < ANSWER_MIN:",
     '        if len((a or "").strip()) < ANSWER_MIN:', RULES),
    ("Q4 an answer may be the password, the name or the email", CR,
     "        if a_keys[i] in own_keys or (password_key and password_key in a_keys[i]):", "        if False:", RULES),
    ("Q5 an answer may be part of its own question", CR,
     "        elif i < len(questions) and question_key(a) and question_key(a) in q_keys[i]:", "        elif False:", RULES),
    ("Q6 two identical answers are accepted", CR, "            if a_keys[j] == a_keys[i] and a_problems[j] != ANSWER_SHORT:", "            if False:", RULES),
    ("Q7 two identical questions are accepted", CR, "            if q_keys[j] and q_keys[j] == q_keys[i]:", "            if False:", RULES),
    ("Q8 the enroll payload omits the questions", EC,
     '            "security_questions": [\n                {"question": q, "answer": a} for q, a in zip(d.questions, d.answers)\n            ],\n', "", SETUP),
    ("Q9 answers are not cleared once the enroll call returns", EC,
     '        self.draft.confirm_password = ""\n        self.draft.answers = ["", "", ""]', '        self.draft.confirm_password = ""\n        pass', SETUP),
    ("Q10 an answer is left in a Tk variable when the page is left", PAGES,
     '        for answer in self.answers:      # 4.2 review F2: no answer stays in a Tk variable\n            answer.set("")',
     '        for answer in self.answers:      # 4.2 review F2: no answer stays in a Tk variable\n            pass', SETUP),
    ("Q11 Review no longer re-checks the recovery answers", VAL,
     '    q_err, a_err = recovery_errors(draft.questions, draft.answers, draft.password, draft.full_name, draft.email)\n    if any(q_err) or any(a_err):\n        return "OB-6"\n',
     "", SETUP),
    ("Q12 the account page skips the recovery page", PAGES,
     '        self.flow.go("OB-7" if self.flow.review_return else "OB-6")', '        self.flow.go("OB-7")', SETUP),
    # --- the server reference core -----------------------------------------------------------------------------------------
    ("S1 the pepper is not applied", CRED,
     r'hmac.new(self._pepper, kind.encode("ascii") + b"\x00" + text.encode("utf-8"), hashlib.sha256).hexdigest()',
     r'hashlib.sha256(kind.encode("ascii") + b"\x00" + text.encode("utf-8")).hexdigest()', SERVER),
    ("S2 a password hash can be accepted as an answer hash", CRED, r'kind.encode("ascii") + b"\x00" + text.encode("utf-8")',
     'text.encode("utf-8")', SERVER),
    ("S3 verification stops at the first wrong answer", REC,
     "        results = [self._hasher.verify_answer(stored, given if isinstance(given, str) else \"\")\n                   for stored, given in zip(answer_set.answer_hashes, answers)]\n",
     "        results = (self._hasher.verify_answer(stored, given if isinstance(given, str) else \"\")\n                   for stored, given in zip(answer_set.answer_hashes, answers))\n", SERVER),
    ("S4 an unknown email costs less than a known one", REC,
     "            for _ in range(ANSWER_COUNT):\n                self._hasher.spend_time()\n", "            pass\n", SERVER),
    ("S5 a cooldown can grow without limit", LOCK, "MAX_COOLDOWN_S = 24 * 60 * 60", "MAX_COOLDOWN_S = 10 ** 12", SERVER),
    ("S6 a correct answer is accepted during a cooldown", REC, "        if wait:\n            self._log(\"recovery.refused_cooling_down\")",
     "        if False:\n            self._log(\"recovery.refused_cooling_down\")", SERVER),
    ("S7 a grant can be used twice", REC, "    if grant is None or grant.used or now >= grant.expires_at:", "    if grant is None or now >= grant.expires_at:", SERVER),
    ("S8 a grant never expires", REC, "or grant.used or now >= grant.expires_at:", "or grant.used:", SERVER),
    ("S9 a reset does not end existing sessions", MEM, "        account.token_epoch += 1", "        pass", SERVER),
    ("S10 a weak new password is accepted", REC,
     '        problem = CR.password_problem(new_password if isinstance(new_password, str) else "", account.full_name, account.email)',
     "        problem = None", SERVER),
    ("S11 the grant is stored in clear", REC, "ResetGrant(participant_id, _digest(token), now + GRANT_TTL_S)",
     "ResetGrant(participant_id, token, now + GRANT_TTL_S)", SERVER),
    ("S12 an answer reaches the log", REC, '        self._log("recovery.setup_ok")', '        self._log("recovery.setup_ok " + answers[0])', SERVER),
    ("S13 the admin reset is not audited first", REC, '        audit("reset_security_questions", actor, participant_id)\n', "", SERVER),
    ("S14 a failed try during a cooldown is still counted", REC,
     '            return VerifyResult(False, None, wait)', '            self._failure(key, state, now)\n            return VerifyResult(False, None, wait)', SERVER),
    ("S15 questions can be set twice", REC, "        if self._store.get_answer_set(participant_id) is not None:\n            return SetupResult(SETUP_ALREADY_SET)\n",
     "", SERVER),
]


def build_mirror():
    if MIRROR.exists():
        shutil.rmtree(MIRROR)
    MIRROR.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for d in ("agent", "shared", "server"):
        shutil.copytree(REPO / d, MIRROR / d, ignore=ignore)
    for f in ROOT_FILES:
        if (REPO / f).exists():
            shutil.copy2(REPO / f, MIRROR / f)
    assert not (MIRROR / ".env").exists()
    return {m[1]: hashlib.sha256((MIRROR / m[1]).read_bytes()).hexdigest() for m in MUTANTS}


def run(tests):
    env = {k: v for k, v in os.environ.items() if k != "GUARDIANX_DEV_DOTENV"}
    home = SCRATCH / "fakehome"
    home.mkdir(exist_ok=True)
    env.update(PYTHONDONTWRITEBYTECODE="1", HOME=str(home), USERPROFILE=str(home), PYTHONPATH=str(PLUGIN))
    r = subprocess.run([sys.executable, "-B", "-m", "pytest", *tests, "-q", "--no-header", "-p", "no:cacheprovider",
                        "-p", "nohook_plugin", "-x"], cwd=MIRROR, env=env, capture_output=True, text=True, timeout=1800)
    return r.returncode, (r.stdout or "").strip().splitlines()[-1:] if r.stdout else []


_only = {x.strip() for x in os.environ.get("MUTANT_ONLY", "").split(",") if x.strip()}
if _only:
    MUTANTS = [m for m in MUTANTS if m[0].split(" ", 1)[0] in _only]
SNAPSHOT = build_mirror()
all_tests = sorted({t for m in MUTANTS for t in m[4]})
code, tail = run(all_tests)
assert code == 0, f"baseline must pass in the mirror before mutating: {tail}"
print("baseline green", tail)
results, survivors = [], []
for name, rel, old, new, tests in MUTANTS:
    path = MIRROR / rel
    original = path.read_bytes()
    eol = "\r\n" if b"\r\n" in original else "\n"
    old_b, new_b = old.replace("\n", eol).encode("utf-8"), new.replace("\n", eol).encode("utf-8")
    count = original.count(old_b)
    if count != 1:
        results.append({"mutant": name, "file": rel, "result": f"INVALID (anchor count {count})"})
        survivors.append(name)
        print("INVALID ", name, count)
        continue
    try:
        path.write_bytes(original.replace(old_b, new_b))
        code, tail = run(tests)
    finally:
        path.write_bytes(original)
    killed = code != 0
    results.append({"mutant": name, "file": rel, "tests": tests, "result": "KILLED" if killed else "SURVIVED"})
    print("KILLED  " if killed else "SURVIVED", name)
    if not killed:
        survivors.append(name)
restored = all(SNAPSHOT[m[1]] == hashlib.sha256((MIRROR / m[1]).read_bytes()).hexdigest() for m in MUTANTS)
code, tail = run(all_tests)
summary = {"mutants": len(MUTANTS), "killed": sum(r["result"] == "KILLED" for r in results), "survivors": survivors,
           "mirror_restored_byte_exact_to_its_snapshot": restored, "final_mirror_suite_green": code == 0,
           "applied_to": "scratch mirror only (repository never modified)", "results": results}
OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
