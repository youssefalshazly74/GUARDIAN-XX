"""Tests of the server reference core: Argon2id hashing, throttling and the recovery-question workflow (owner directive
2026-10-23, R2). The core is NOT a running server -- there is no HTTP and no database here -- so these tests prove the
logic the backend team will wire up, not an end-to-end recovery. The end-to-end journey (client setup -> server -> reset)
cannot be tested until the backend exists.

Expected values are written from the rules in shared/credential_rules.py, server/app/services/recovery.py's docstring and
build_spec section 04, never by running the code and recording what it said. Every test uses a cheap Argon2 setting (time 1,
memory 8 KiB); one test pins the production defaults. The pepper and every secret below are synthetic constants.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest
from argon2 import PasswordHasher

from server.app.services import credentials, lockouts, recovery
from server.app.services.memory_store import MemoryRecoveryStore
from shared import credential_rules as CR

PEPPER = bytes(range(32))
OTHER_PEPPER = bytes(range(1, 33))
EMAIL = "amira@example.com"
OLD_PASSWORD = "Old-password-2026!!"
NEW_PASSWORD = "Violet-lantern-2027!"
QUESTIONS = ["Who taught me to swim?", "Street of my grandparents?", "First pet called?"]
ANSWERS = ["Mrs Nadia Fathy", "El Nasr Street", "Fluffy the cat"]
VECTORS = json.loads((Path(__file__).resolve().parents[2] / "shared" / "credential_vectors.json").read_text(encoding="utf-8"))


def fast():
    return PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class CountingHasher(credentials.CredentialHasher):
    """Counts how many real and decoy verifications were spent."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.verifies = 0
        self.decoys = 0

    def verify_answer(self, stored, answer):
        self.verifies += 1
        return super().verify_answer(stored, answer)

    def spend_time(self):
        self.decoys += 1
        return super().spend_time()


@pytest.fixture
def world():
    class World:
        pass

    w = World()
    w.store = MemoryRecoveryStore()
    w.hasher = CountingHasher(PEPPER, fast())
    w.clock = Clock()
    w.log = []
    w.service = recovery.RecoveryService(w.store, w.hasher, clock=w.clock, log=w.log.append)
    w.audit = []

    def make_account(pid="p-1", email=EMAIL, name="Amira Hassan", password=OLD_PASSWORD):
        account = recovery.Account(pid, w.hasher.lookup_key(email), w.hasher.hash_password(password), name, email)
        w.store.add_account(account)
        return account

    w.make_account = make_account
    w.account = make_account()
    return w


@pytest.fixture
def enrolled(world):
    assert world.service.setup_questions("p-1", QUESTIONS, ANSWERS).code == recovery.SETUP_OK
    return world


# ======================================================================================================== hashing
def test_the_production_hasher_is_argon2id_with_the_rfc_9106_low_memory_profile():
    h = credentials.default_hasher()
    assert (h.time_cost, h.memory_cost, h.parallelism) == (3, 65536, 4)
    encoded = h.hash("x")
    assert encoded.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


def test_a_pepper_shorter_than_32_bytes_is_refused_and_never_echoed():
    with pytest.raises(credentials.CredentialError) as err:
        credentials.CredentialHasher(b"too-short-pepper", fast())
    assert "too-short-pepper" not in str(err.value)
    with pytest.raises(credentials.CredentialError):
        credentials.CredentialHasher("a" * 40, fast())                      # a str is not bytes


def test_hashes_are_argon2id_salted_and_free_of_the_secret(world):
    h = world.hasher
    a, b = h.hash_answer("Fluffy the cat"), h.hash_answer("Fluffy the cat")
    assert a != b                                                           # a fresh random salt each time
    assert a.startswith("$argon2id$") and "fluffy" not in a.lower()
    assert h.verify_answer(a, "fluffythecat") and h.verify_answer(b, "FLUFFY  THE CAT")


def test_the_pepper_is_part_of_every_hash(world):
    stored = world.hasher.hash_answer("Fluffy the cat")
    assert credentials.CredentialHasher(PEPPER, fast()).verify_answer(stored, "Fluffy the cat")
    assert not credentials.CredentialHasher(OTHER_PEPPER, fast()).verify_answer(stored, "Fluffy the cat")


def test_a_password_hash_never_verifies_as_an_answer_and_the_reverse(world):
    h = world.hasher
    as_password, as_answer = h.hash_password("samestring"), h.hash_answer("samestring")
    assert h.verify_password(as_password, "samestring") and h.verify_answer(as_answer, "samestring")
    assert not h.verify_answer(as_password, "samestring") and not h.verify_password(as_answer, "samestring")


def test_passwords_are_compared_on_the_nfkc_form_but_nothing_else(world):
    h = world.hasher
    stored = h.hash_password("Crème-brulee-2026!")                     # precomposed e-grave
    assert h.verify_password(stored, "Crème-brulee-2026!")            # decomposed: the same password under NFKC
    assert not h.verify_password(stored, "creme-brulee-2026!")              # case and accents are NOT folded
    assert not h.verify_password(stored, " Crème-brulee-2026!")        # a leading space is part of the password


def test_an_empty_secret_cannot_be_hashed_or_matched(world):
    with pytest.raises(credentials.CredentialError):
        world.hasher.hash_answer("   ")
    with pytest.raises(credentials.CredentialError):
        world.hasher.hash_password("")
    assert world.hasher.verify_answer(world.hasher.hash_answer("abcd"), "   ") is False


@pytest.mark.parametrize("stored", [None, 12, b"bytes", "", "not-a-hash", "$argon2id$v=19$m=8,t=1,p=1$garbage$garbage",
                                    "$2b$12$abcdefghijklmnopqrstuuABCDEFGHIJKLMNOPQRSTUVWXYZ01234"])
def test_an_unreadable_stored_value_fails_closed_without_raising(world, stored):
    assert world.hasher.verify_answer(stored, "anything") is False
    assert world.hasher.verify_password(stored, "anything-long-enough-1!") is False
    assert world.hasher.needs_rehash(stored) is True


def test_lookup_keys_are_keyed_and_stable(world):
    a = world.hasher.lookup_key("Amira@Example.com ")
    assert a == world.hasher.lookup_key("amira@example.com") and len(a) == 64
    assert a != credentials.CredentialHasher(OTHER_PEPPER, fast()).lookup_key("amira@example.com")
    assert "amira" not in a


# ======================================================================================================== throttling
def test_five_wrong_tries_start_a_fifteen_minute_cooldown_and_a_refused_try_is_not_counted():
    state, now = None, 5000.0
    for _ in range(4):
        state = lockouts.record_failure(state, now)
        assert lockouts.retry_after(state, now) == 0
    state = lockouts.record_failure(state, now)
    assert lockouts.retry_after(state, now) == 900 and state.rounds == 1 and state.failures == 0
    assert lockouts.retry_after(state, now + 899) == 1 and lockouts.retry_after(state, now + 900) == 0


def test_each_exhausted_round_doubles_the_wait_up_to_one_day_and_never_longer():
    state, now, waits = None, 0.0, []
    for _ in range(12):
        for _ in range(5):
            state = lockouts.record_failure(state, now)
        waits.append(lockouts.retry_after(state, now))
        now = state.cooldown_until
    assert waits[:6] == [900, 1800, 3600, 7200, 14400, 28800]
    assert max(waits) == 86400 and waits[-1] == 86400 and all(w <= 86400 for w in waits)


def test_a_success_clears_everything_and_a_day_of_quiet_fades_the_escalation():
    state = None
    for _ in range(5):
        state = lockouts.record_failure(state, 0.0)
    assert lockouts.record_success() == lockouts.FRESH
    later = state.cooldown_until + lockouts.FORGET_AFTER_S + 1
    assert lockouts.current(state, later) == lockouts.FRESH
    assert lockouts.record_failure(state, later).rounds == 0 and lockouts.record_failure(state, later).failures == 1


# ======================================================================================================== setup
def test_setup_stores_three_peppered_argon2id_hashes_and_no_answer(world):
    result = world.service.setup_questions("p-1", QUESTIONS, ANSWERS)
    assert result.code == recovery.SETUP_OK
    stored = world.store.answer_sets["p-1"]
    assert stored.questions == QUESTIONS and len(stored.answer_hashes) == 3
    blob = json.dumps(stored.answer_hashes).lower()
    assert all(h.startswith("$argon2id$") for h in stored.answer_hashes)
    assert not any(part.lower() in blob for part in ("nadia", "nasr", "fluffy"))
    assert len(set(stored.answer_hashes)) == 3


def test_setup_is_refused_when_questions_exist_or_the_account_does_not(enrolled):
    assert enrolled.service.setup_questions("p-1", QUESTIONS, ANSWERS).code == recovery.SETUP_ALREADY_SET
    assert enrolled.service.setup_questions("nobody", QUESTIONS, ANSWERS).code == recovery.SETUP_NO_ACCOUNT


@pytest.mark.parametrize("questions, answers, expected_answer_problems", [
    (QUESTIONS, ["Mrs Nadia", "xxxx", "mrsnadia "], (None, None, (CR.ANSWER_SAME, 0))),
    (QUESTIONS, ["abc", "abcd", "abce"], (CR.ANSWER_SHORT, None, None)),
    (QUESTIONS, ["a b c", "abcd", "abce"], (CR.ANSWER_SHORT, None, None)),
    (QUESTIONS, ["amira hassan", "abcd", "abce"], (CR.ANSWER_PERSONAL, None, None)),
    (QUESTIONS, ["AMIRA@example.COM", "abcd", "abce"], (CR.ANSWER_PERSONAL, None, None)),
])
def test_setup_refuses_weak_answers_with_codes_and_stores_nothing(world, questions, answers, expected_answer_problems):
    result = world.service.setup_questions("p-1", questions, answers)
    assert result.code == recovery.SETUP_INVALID and result.answer_problems == expected_answer_problems
    assert "p-1" not in world.store.answer_sets
    assert not any(a.lower() in repr(result).lower() for a in answers)


def test_setup_refuses_a_wrong_number_of_questions(world):
    assert world.service.setup_questions("p-1", QUESTIONS[:2], ANSWERS[:2]).code == recovery.SETUP_INVALID
    assert world.service.setup_questions("p-1", QUESTIONS, ANSWERS + ["extra answer"]).code == recovery.SETUP_INVALID
    assert "p-1" not in world.store.answer_sets


# ======================================================================================================== verify
def test_all_three_correct_answers_issue_a_grant_in_any_case_spacing_or_width(enrolled):
    result = enrolled.service.verify_answers(" Amira@Example.com", ["MRS NADIA  FATHY", "el nasr street", "Ｆluffy the cat"])
    assert result.ok and result.grant and result.retry_after_s == 0


def test_one_wrong_answer_fails_and_does_not_say_which(enrolled):
    for wrong in range(3):
        given = list(ANSWERS)
        given[wrong] = "completely different"
        result = enrolled.service.verify_answers(EMAIL, given)
        assert result == recovery.VerifyResult(False, None, 0)


def test_all_three_are_always_checked_with_no_early_exit(enrolled):
    before = enrolled.hasher.verifies
    enrolled.service.verify_answers(EMAIL, ["wrong one", ANSWERS[1], ANSWERS[2]])
    assert enrolled.hasher.verifies - before == 3


def test_an_unknown_email_looks_and_costs_the_same_as_a_wrong_answer(enrolled):
    known = enrolled.service.verify_answers(EMAIL, ["x" * 5] * 3)
    decoys_before = enrolled.hasher.decoys
    unknown = enrolled.service.verify_answers("nobody@example.com", ["x" * 5] * 3)
    assert known == unknown == recovery.VerifyResult(False, None, 0)
    assert enrolled.hasher.decoys - decoys_before == 3                      # three decoy verifications were spent


def test_a_participant_without_questions_is_indistinguishable_too(world):
    world.make_account("p-2", "second@example.com", "Second Person")
    result = world.service.verify_answers("second@example.com", ANSWERS)
    assert result == recovery.VerifyResult(False, None, 0) and world.hasher.decoys == 3


@pytest.mark.parametrize("given", [None, [], ["only one"], ["a", "b", "c", "d"], [None, 1, 2], "abc", {"a": 1}])
def test_malformed_answers_fail_without_raising(enrolled, given):
    assert enrolled.service.verify_answers(EMAIL, given) == recovery.VerifyResult(False, None, 0)


def test_the_cooldown_applies_the_same_way_to_a_known_and_an_unknown_email(enrolled):
    for email in (EMAIL, "nobody@example.com"):
        results = [enrolled.service.verify_answers(email, ["wrong answer"] * 3) for _ in range(5)]
        assert [r.retry_after_s for r in results] == [0, 0, 0, 0, 900]
        assert enrolled.service.verify_answers(email, ["wrong answer"] * 3).retry_after_s == 900   # refused, uncounted


def test_a_try_refused_during_a_cooldown_is_not_counted_against_the_next_round(enrolled):
    for _ in range(5):
        enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3)
    for _ in range(3):                                                       # three tries during the cooldown: refused, uncounted
        assert enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3).retry_after_s == 900
    assert enrolled.store.get_throttle(enrolled.account.email_key).failures == 0
    enrolled.clock.advance(900)
    results = [enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3) for _ in range(5)]
    assert [r.retry_after_s for r in results] == [0, 0, 0, 0, 1800]          # a full fresh round of five, then the doubled wait


def test_a_correct_answer_during_a_cooldown_is_refused_and_works_after_it(enrolled):
    for _ in range(5):
        enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3)
    during = enrolled.service.verify_answers(EMAIL, ANSWERS)
    assert not during.ok and during.grant is None and during.retry_after_s == 900
    enrolled.clock.advance(900)
    assert enrolled.service.verify_answers(EMAIL, ANSWERS).ok


def test_nothing_is_permanent_a_second_round_waits_longer_and_then_ends(enrolled):
    for round_wait in (900, 1800):
        for _ in range(5):
            last = enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3)
        assert last.retry_after_s == round_wait
        enrolled.clock.advance(round_wait)
    enrolled.clock.advance(lockouts.FORGET_AFTER_S)
    assert enrolled.service.verify_answers(EMAIL, ANSWERS).ok


def test_a_success_resets_the_failure_count(enrolled):
    for _ in range(4):
        enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3)
    assert enrolled.service.verify_answers(EMAIL, ANSWERS).ok
    results = [enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3) for _ in range(5)]
    assert [r.retry_after_s for r in results] == [0, 0, 0, 0, 900]          # a full round again, not one more try


# ======================================================================================================== reset
def grant_for(world):
    result = world.service.verify_answers(EMAIL, ANSWERS)
    assert result.ok
    return result.grant


def test_a_valid_grant_sets_the_new_password_and_ends_every_session(enrolled):
    token = grant_for(enrolled)
    before_epoch = enrolled.account.token_epoch
    result = enrolled.service.reset_password(token, NEW_PASSWORD)
    assert result == recovery.ResetResult(recovery.RESET_OK)
    assert enrolled.hasher.verify_password(enrolled.account.password_hash, NEW_PASSWORD)
    assert not enrolled.hasher.verify_password(enrolled.account.password_hash, OLD_PASSWORD)
    assert enrolled.account.token_epoch == before_epoch + 1                  # tokens issued earlier stop working


def test_a_grant_works_once(enrolled):
    token = grant_for(enrolled)
    assert enrolled.service.reset_password(token, NEW_PASSWORD).code == recovery.RESET_OK
    assert enrolled.service.reset_password(token, "Another-password-2028!").code == recovery.RESET_INVALID_GRANT
    assert enrolled.hasher.verify_password(enrolled.account.password_hash, NEW_PASSWORD)


def test_a_grant_expires_after_ten_minutes(enrolled):
    token = grant_for(enrolled)
    enrolled.clock.advance(recovery.GRANT_TTL_S - 1)
    probe = enrolled.store.get_grant(hashlib.sha256(token.encode()).hexdigest())
    assert probe is not None and enrolled.clock() < probe.expires_at
    enrolled.clock.advance(1)
    assert enrolled.service.reset_password(token, NEW_PASSWORD).code == recovery.RESET_INVALID_GRANT
    assert enrolled.hasher.verify_password(enrolled.account.password_hash, OLD_PASSWORD)


def test_a_newer_verification_replaces_the_older_grant(enrolled):
    first, second = grant_for(enrolled), grant_for(enrolled)
    assert first != second
    assert enrolled.service.reset_password(first, NEW_PASSWORD).code == recovery.RESET_INVALID_GRANT
    assert enrolled.service.reset_password(second, NEW_PASSWORD).code == recovery.RESET_OK


@pytest.mark.parametrize("token", [None, "", "guess", "A" * 43, 123, b"bytes"])
def test_no_grant_or_a_forged_grant_resets_nothing(enrolled, token):
    assert enrolled.service.reset_password(token, NEW_PASSWORD).code == recovery.RESET_INVALID_GRANT
    assert enrolled.hasher.verify_password(enrolled.account.password_hash, OLD_PASSWORD)


def test_a_grant_cannot_be_used_to_change_somebody_elses_password(enrolled):
    other = enrolled.make_account("p-2", "second@example.com", "Second Person", "Second-old-password-1!")
    token = grant_for(enrolled)
    assert enrolled.service.reset_password(token, NEW_PASSWORD).code == recovery.RESET_OK
    assert enrolled.hasher.verify_password(other.password_hash, "Second-old-password-1!") and other.token_epoch == 0


def test_a_grant_is_random_and_only_its_digest_is_stored(enrolled):
    token = grant_for(enrolled)
    assert len(token) >= 43 and token not in json.dumps(list(enrolled.store.grants))
    assert hashlib.sha256(token.encode()).hexdigest() in enrolled.store.grants


@pytest.mark.parametrize("weak, problem", [("short-1!", CR.PASSWORD_RULES), ("Amira-Hassan-2027!", CR.PASSWORD_PERSONAL),
                                           ("no-number-or-symbol-here", CR.PASSWORD_RULES)])
def test_a_weak_new_password_is_refused_and_the_grant_survives(enrolled, weak, problem):
    token = grant_for(enrolled)
    assert enrolled.service.reset_password(token, weak) == recovery.ResetResult(recovery.RESET_WEAK_PASSWORD, problem)
    assert enrolled.hasher.verify_password(enrolled.account.password_hash, OLD_PASSWORD)
    assert enrolled.service.reset_password(token, NEW_PASSWORD).code == recovery.RESET_OK


def test_five_weak_tries_burn_the_grant(enrolled):
    token = grant_for(enrolled)
    for _ in range(recovery.MAX_WEAK_PASSWORD_TRIES):
        assert enrolled.service.reset_password(token, "weak").code == recovery.RESET_WEAK_PASSWORD
    assert enrolled.service.reset_password(token, NEW_PASSWORD).code == recovery.RESET_INVALID_GRANT


def test_a_reset_clears_the_throttle(enrolled):
    for _ in range(4):
        enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3)
    token = grant_for(enrolled)
    enrolled.service.reset_password(token, NEW_PASSWORD)
    assert enrolled.store.get_throttle(enrolled.account.email_key) == lockouts.FRESH


def test_the_shared_password_vectors_hold_for_the_reset_path(world):
    for index, row in enumerate(VECTORS["password"]):
        world.make_account(f"v-{index}", f"v{index}@example.org", row["full_name"] or "Vector Person", OLD_PASSWORD)
        account = world.store.get_account(f"v-{index}")
        account.email = row["email"]                                        # the context the vector was written for
        account.full_name = row["full_name"]
        world.store.put_grant(recovery.ResetGrant(account.participant_id, hashlib.sha256(f"g{index}".encode()).hexdigest(),
                                                  world.clock() + 600))
        result = world.service.reset_password(f"g{index}", row["password"])
        expected = recovery.RESET_OK if row["problem"] is None else recovery.RESET_WEAK_PASSWORD
        assert result.code == expected, row["why"]
        assert result.problem == (row["problem"] or ""), row["why"]


# ======================================================================================================== admin
def test_the_admin_reset_audits_first_then_deletes_and_allows_new_questions(enrolled):
    seen = []

    def audit(action, actor, participant_id):
        seen.append((action, actor, participant_id, "p-1" in enrolled.store.answer_sets))

    for _ in range(5):
        enrolled.service.verify_answers(EMAIL, ["wrong answer"] * 3)
    assert enrolled.service.admin_reset_questions("p-1", "admin-7", audit) is True
    assert seen == [("reset_security_questions", "admin-7", "p-1", True)]   # the row was still there when it was audited
    assert "p-1" not in enrolled.store.answer_sets
    assert enrolled.store.get_throttle(enrolled.account.email_key) == lockouts.FRESH
    assert enrolled.service.setup_questions("p-1", QUESTIONS, ANSWERS).code == recovery.SETUP_OK
    assert enrolled.service.admin_reset_questions("nobody", "admin-7", audit) is False


# ======================================================================================================== records
def test_a_damaged_stored_hash_fails_closed_and_is_counted(enrolled):
    enrolled.store.answer_sets["p-1"].answer_hashes[1] = "damaged"
    assert enrolled.service.verify_answers(EMAIL, ANSWERS) == recovery.VerifyResult(False, None, 0)
    assert enrolled.store.get_throttle(enrolled.account.email_key).failures == 1


def test_a_record_with_the_wrong_number_of_hashes_fails_closed(enrolled):
    enrolled.store.answer_sets["p-1"].answer_hashes.pop()
    assert enrolled.service.verify_answers(EMAIL, ANSWERS) == recovery.VerifyResult(False, None, 0)


def test_hashes_made_with_weaker_parameters_are_upgraded_after_a_correct_answer(world):
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    stronger = credentials.CredentialHasher(PEPPER, PasswordHasher(time_cost=2, memory_cost=8, parallelism=1))
    old_hasher = credentials.CredentialHasher(PEPPER, weak)
    world.store.add_account(recovery.Account("p-9", old_hasher.lookup_key("nine@example.com"), "x", "Nine Person", "nine@example.com"))
    world.store.put_answer_set(recovery.AnswerSet("p-9", QUESTIONS, [old_hasher.hash_answer(a) for a in ANSWERS]))
    service = recovery.RecoveryService(world.store, stronger, clock=world.clock, log=world.log.append)
    assert service.verify_answers("nine@example.com", ANSWERS).ok
    upgraded = world.store.answer_sets["p-9"].answer_hashes
    assert all("t=2," in h for h in upgraded) and not any(stronger.needs_rehash(h) for h in upgraded)
    assert service.verify_answers("nine@example.com", ANSWERS).ok          # and they still verify


# ======================================================================================================== leaks
def test_no_secret_reaches_the_log_or_a_result_repr(enrolled):
    secrets_in_play = [*ANSWERS, OLD_PASSWORD, NEW_PASSWORD, EMAIL, "Amira Hassan", PEPPER.hex(), "wrong-guess-secret"]
    results = [
        enrolled.service.verify_answers(EMAIL, ["wrong-guess-secret"] * 3),
        enrolled.service.verify_answers("nobody@example.com", ["wrong-guess-secret"] * 3),
        enrolled.service.verify_answers(EMAIL, ANSWERS),
    ]
    token = results[-1].grant
    results.append(enrolled.service.reset_password(token, NEW_PASSWORD))
    results.append(enrolled.service.reset_password(token, NEW_PASSWORD))
    results.append(enrolled.service.setup_questions("p-1", QUESTIONS, ANSWERS))
    blob = (" ".join(enrolled.log) + " ".join(repr(r) for r in results)).lower()
    for secret in [*secrets_in_play, token]:
        assert secret.lower() not in blob, secret
    assert all(re.fullmatch(r"recovery\.[a-z_]+", event) for event in enrolled.log)      # event names only


def test_the_parameter_names_of_the_stored_hashes_show_argon2id_only(enrolled):
    stored = enrolled.store.answer_sets["p-1"].answer_hashes + [enrolled.account.password_hash]
    assert all(h.startswith("$argon2id$v=19$") for h in stored)
