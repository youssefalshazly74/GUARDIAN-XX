"""An in-memory store that shows the interface RecoveryService needs -- for tests and as the backend team's checklist.

Not for production: nothing here is encrypted or durable. A real store (PostgreSQL) must additionally encrypt the question
text at the application layer, keep the identity fields in the separate identity store (P03), and make `update_password`
atomic with the token-epoch bump.
"""

from dataclasses import replace


class MemoryRecoveryStore:
    def __init__(self):
        self.accounts = {}          # participant_id -> Account
        self.answer_sets = {}       # participant_id -> AnswerSet
        self.throttles = {}         # email_key -> ThrottleState
        self.grants = {}            # token_hash -> ResetGrant

    def add_account(self, account):
        self.accounts[account.participant_id] = account

    def get_account(self, participant_id):
        return self.accounts.get(participant_id)

    def get_account_by_email_key(self, email_key):
        return next((a for a in self.accounts.values() if a.email_key == email_key), None)

    def get_answer_set(self, participant_id):
        return self.answer_sets.get(participant_id)

    def put_answer_set(self, answer_set):
        self.answer_sets[answer_set.participant_id] = answer_set

    def delete_answer_set(self, participant_id):
        self.answer_sets.pop(participant_id, None)

    def get_throttle(self, email_key):
        return self.throttles.get(email_key)

    def put_throttle(self, email_key, state):
        self.throttles[email_key] = state

    def get_grant(self, token_hash):
        return self.grants.get(token_hash)

    # A participant has at most one live grant: storing one burns the others (a newer verification replaces an older).
    def put_grant(self, grant):
        for key, other in list(self.grants.items()):
            if other.participant_id == grant.participant_id and key != grant.token_hash:
                self.grants[key] = replace(other, used=True)
        self.grants[grant.token_hash] = grant

    def delete_grants(self, participant_id):
        for key, other in list(self.grants.items()):
            if other.participant_id == participant_id:
                self.grants[key] = replace(other, used=True)

    # Sets the password hash and bumps token_epoch: every token issued under the old epoch stops working.
    def update_password(self, participant_id, password_hash):
        account = self.accounts[participant_id]
        account.password_hash = password_hash
        account.token_epoch += 1
