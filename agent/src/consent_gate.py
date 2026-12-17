"""Is this participant's consent valid for this installation, right now? (NEW-A5)

Decisions D8/D9, 2026-10-08. Agent Briefing §4 states the invariant this module exists
to make checkable: "No row is ever written to `sessions` or `raw_epochs` before the
participant has checked consent and pressed Start. This is the one invariant worth an
automated test on its own."

Until 2026-10-08 the agent could not actually check it. `is_enrolled()` reads
`client_state['enrollment']`, and the consent version reached only the in-memory
enrollment payload, which `DevStubEnrollmentClient` discards. `consent_version` and
`agreed_at` — both NOT NULL columns of `consent_records` in Build Spec §02 — existed
nowhere on the device. Consent was therefore enforced by proxy: the agent inferred it
from the presence of an enrollment row, which survives an uninstall, which is how a
reinstalled agent came to collect under a consent nobody had given it (proved on the
VM: FORENSIC evidence step4_vm, and R1_G2_A5_INVESTIGATION.md §2).

So the same two facts §02 stores server-side are now stored locally, plus the
installation they were given to:

    consent_version    the CONSENT_VERSION the participant actually agreed to
    consent_agreed_at  when, ISO-8601 UTC
    consent_install_id the installation that was current then (platform/install_id.py)

They are written at Review -> Confirm, in the same step as `enrollment` and not one
moment earlier, because Directive Phase 2 step 4 requires that nothing is written until
the participant has passed Consent *and* confirmed at Review
(`test_close_before_submit_invariants` pins it).

FAIL CLOSED (D9). `evaluate()` answers VALID only when every fact is present, the
version still matches, and the installation still matches. Anything else — missing fact,
changed version, changed installation, or an installation whose identity cannot be
established at all — is a refusal. The reasons are kept distinct because they need
different remedies: a participant can re-consent, but a damaged installation has to be
reinstalled, and sending that case round the consent screen would loop forever.
"""

from datetime import datetime, timezone

from .platform.install_id import read_install_id

# The version of the agreement text this build asks participants to agree to. Changing it
# invalidates every stored agreement and asks every participant again (VERSION_CHANGED).
#
# Defined here, not on the consent screen, since 2026-10-11 (Phase 4 Stage 4.0a, a plan
# amendment the user approved). Until then this module imported the screen to read it,
# which loaded Tkinter and PIL into an agent that never shows a window: about 7.4 MB of
# working set when the tray is built on the enrolled start-up path (35.15 MB with only
# main.py's imports deferred, 27.73 MB after this move; .claude/phase4/STAGE_LOG.md). The
# screen and the setup windows import it from here, so there is still one definition.
#
# 2026-10-15.v4 (Phase 5 A1, AG-5): the agreement text was corrected to say only what the software does
# (the v3 text promised withdrawal and deletion and described an upload this build does not have). The
# user authorised the text change and this increment (UX_DECISIONS_AND_GAPS.md r6.13); every stored
# "2026-09-15.v3" agreement is now VERSION_CHANGED and asks again. That is not study-team approval.
# 2026-10-21.v5 (security remediation against Policy Set v1.1, AG-5): the text changed so it states the software's
# behaviour after N1/N8/N10/N12 and adds the shared-account notice (N16); every stored v4 agreement is now
# VERSION_CHANGED and asks again. Banner and unapproved status unchanged. Not study-team or ethics approval.
# 2026-10-21.v6 (same remediation; O-1/O-5/O-7): keyboard kind-only + protected pause, encrypted buffer, withdraw and
# delete, sanitised support file. Every stored v5 agreement is VERSION_CHANGED and asks again (AG-5).
# 2026-10-23.v7 (owner directive R2; AG-5): the three recovery questions are asked again, so the sentence listing what
# setup asks for changed. Every stored v6 agreement is VERSION_CHANGED and asks again. Banner and unapproved status
# unchanged. Finding N8 stays OPEN. Not study-team or ethics approval.
CONSENT_VERSION = "2026-10-23.v7"

CONSENT_VERSION_KEY = "consent_version"
CONSENT_AGREED_AT_KEY = "consent_agreed_at"
CONSENT_INSTALL_ID_KEY = "consent_install_id"

# Every key this module owns, for the tests that assert nothing else is written
# before Review confirm.
CONSENT_STATE_KEYS = (CONSENT_VERSION_KEY, CONSENT_AGREED_AT_KEY, CONSENT_INSTALL_ID_KEY)

# Outcomes of evaluate(). Only VALID permits collection.
VALID = "valid"
MISSING = "missing"
VERSION_CHANGED = "version_changed"
INSTALL_CHANGED = "install_changed"
INSTALL_UNVERIFIABLE = "install_unverifiable"

# The reasons a participant can clear themselves by agreeing again. INSTALL_UNVERIFIABLE
# is deliberately absent: there is no installation identity to bind a new agreement to,
# so re-consenting would produce another unverifiable fact and ask again at the next
# start. That case needs a reinstall, and the agent says so.
RECONSENTABLE = (MISSING, VERSION_CHANGED, INSTALL_CHANGED)

_UNSET = object()


# Reports whether collection is permitted. Takes an evaluate() outcome; returns a bool.
def permits_collection(status):
    return status == VALID


# Decides whether the stored consent is valid for this installation and this build.
# Takes the store, and optionally the expected version and the current installation id
# (both resolved from the running build when not given); returns one of the outcomes.
def evaluate(store, expected_version=None, current_install_id=_UNSET):
    if store is None:
        return MISSING
    if expected_version is None:
        expected_version = CONSENT_VERSION
    if current_install_id is _UNSET:
        current_install_id = read_install_id()

    stored_version = store.get_client_state(CONSENT_VERSION_KEY)
    stored_agreed_at = store.get_client_state(CONSENT_AGREED_AT_KEY)
    stored_install_id = store.get_client_state(CONSENT_INSTALL_ID_KEY)

    # Checked before the comparisons below so that "nothing was ever recorded" is never
    # reported as "your consent is out of date".
    if not stored_version or not stored_agreed_at or not stored_install_id:
        return MISSING
    # An installation that cannot name itself cannot be the one that was consented to,
    # even if the stored id happens to equal some other unverifiable value.
    if not current_install_id:
        return INSTALL_UNVERIFIABLE
    if stored_version != expected_version:
        return VERSION_CHANGED
    if stored_install_id != current_install_id:
        return INSTALL_CHANGED
    return VALID


# Records that the participant agreed, for this build and this installation.
# Takes the store, and optionally the version, the installation id and the timestamp;
# returns the three values written as a dict.
#
# Called only from Review -> Confirm (and from the re-consent flow, which is the same
# agreement given again). An installation whose identity cannot be established records
# the empty string rather than inventing one, so evaluate() still refuses: a consent
# that cannot be bound to an installation is not a consent this agent may act on.
def record(store, version=None, install_id=_UNSET, agreed_at=None):
    if version is None:
        version = CONSENT_VERSION
    if install_id is _UNSET:
        install_id = read_install_id()
    if agreed_at is None:
        agreed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    written = {
        CONSENT_VERSION_KEY: str(version),
        CONSENT_AGREED_AT_KEY: str(agreed_at),
        CONSENT_INSTALL_ID_KEY: "" if not install_id else str(install_id),
    }
    if store is not None:
        for key, value in written.items():
            store.set_client_state(key, value)
    return written


# One plain sentence the participant can act on, per outcome.
# Takes an evaluate() outcome; returns (title, message) or None when nothing is wrong.
#
# No jargon, no version strings, no internal names: Urgentfixes §6 bans
# participant-facing jargon, and none of these words needs it.
def explain(status):
    if status == VALID:
        return None
    if status == INSTALL_UNVERIFIABLE:
        return (
            "GuardianX — cannot start safely",
            "GuardianX cannot confirm that it was installed properly on this "
            "computer, so it has not started measuring anything.\n\n"
            "Please install GuardianX again using the installer you were given. If "
            "this keeps happening, contact the Tech Support Team. Nothing you have "
            "already provided is lost.",
        )
    if status == VERSION_CHANGED:
        return (
            "GuardianX — please read the agreement again",
            "The study agreement has been updated since you accepted it, so "
            "GuardianX has not started measuring anything.\n\n"
            "Please read the new agreement and accept it to continue taking part.",
        )
    if status == INSTALL_CHANGED:
        return (
            "GuardianX — please confirm you still agree",
            "GuardianX has been installed again on this computer, so it has not "
            "started measuring anything.\n\n"
            "Please read the agreement and accept it again to continue taking part.",
        )
    return (
        "GuardianX — setup is not finished",
        "GuardianX has not started measuring anything, because it has no record "
        "that you accepted the study agreement on this computer.\n\n"
        "Please read the agreement and accept it to continue taking part.",
    )
