"""NEW-A5 — uninstalling GuardianX must not leave behind the right to collect.

Decisions D8/D9 (2026-10-08). Agent Briefing §4 states the invariant: "No row is ever
written to `sessions` or `raw_epochs` before the participant has checked consent and
pressed Start. This is the one invariant worth an automated test on its own."

The agent could not check it. `is_enrolled()` reads `client_state['enrollment']`, and the
consent version reached only the in-memory enrollment payload, which the Phase 2 dev
stub discards -- so `consent_version` and `agreed_at`, both NOT NULL columns of
`consent_records` in Build Spec §02, existed nowhere on the device. Consent was inferred
from an enrollment row that survives an uninstall. Proved at runtime on the VM
(evidence/step4_vm): uninstall 01:01:05, reinstall 01:01:21, and at 01:03:11 the agent
logged `enrolled=True onboarding_completed=1`, went to the tray and offered Start
Session, having shown the participant no consent at all.

The rule these tests enforce:

    PARTICIPANT DATA PERSISTENCE != CONSENT VALIDITY

The buffer and its unsent epochs are kept (D8) -- they were collected under a consent
that was valid when they were collected. What does not survive is the permission to
collect more.
"""

import sqlite3
import subprocess
import time

import pytest

from agent.src.app import router
from agent.tests.conftest import RecordingShell

from agent.src import consent_gate
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import install_id as install_id_mod
from agent.src.session_controller import SessionController

# The version this build asks for. It was the literal "2026-09-15.v3" until the Phase 5 text correction
# (AG-5, r6.13); the tests mean "the current version", so they follow the constant. The one test that needs
# an OLDER version (test_a_changed_consent_version_requires_consent_again) keeps its literals.
VERSION = consent_gate.CONSENT_VERSION
INSTALL_A = "20261008120000-is-AAAAAAAA.tmp"
INSTALL_B = "20261009093000-is-BBBBBBBB.tmp"


@pytest.fixture
def store(tmp_path):
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        yield store
    finally:
        store.close()


def enrol(store, version=VERSION, install=INSTALL_A):
    """What Review -> Confirm writes: the enrollment row and the consent fact."""
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, version=version, install_id=install)


class FakeSession:
    """Just enough CollectorSession for the controller: no hooks, no threads."""

    def __init__(self):
        self.running = False
        self.started = 0
        self._session_id = "INIT"
        self.quiesced = 0

    def is_running(self):
        return self.running

    def start(self):
        self.started += 1
        self.running = True

    def stop(self):
        self.running = False

    def quiesce(self):
        self.quiesced += 1
        self.running = False

    def session_id(self):
        return self._session_id

    def set_session_id(self, session_id):
        self._session_id = str(session_id)

    def epochs_written(self):
        return 0


def controller_for(store, install=INSTALL_A):
    """A controller whose idea of 'this installation' the test controls."""
    session = FakeSession()
    boxes = []
    controller = SessionController(
        session,
        store=store,
        device_id="DEV",
        report_error=lambda message, title=None: boxes.append((title, message)),
        report_info=lambda message, title=None: boxes.append((title, message)),
        # The installation this test is pretending to be, handed over the way main.py
        # hands over the id it read at startup.
        install_id=install,
    )
    return controller, session, boxes


# --------------------------------------------------------------- the stored fact

def test_enrollment_alone_is_not_consent(store):
    """The exact state every installation made before 2026-10-08 is in."""
    store.set_client_state("enrollment", "dev-stub")
    assert store.is_enrolled()
    assert consent_gate.evaluate(store, VERSION, INSTALL_A) == consent_gate.MISSING


def test_a_recorded_consent_is_valid_for_the_build_and_install_it_was_given_to(store):
    enrol(store)
    assert consent_gate.evaluate(store, VERSION, INSTALL_A) == consent_gate.VALID


def test_the_recorded_fact_is_the_pair_build_spec_02_requires(store):
    enrol(store)
    assert store.get_client_state("consent_version") == VERSION
    agreed_at = store.get_client_state("consent_agreed_at")
    assert agreed_at, "no agreed_at was recorded (§02 consent_records.agreed_at)"
    # ISO-8601 UTC, so it still means something on another machine.
    assert agreed_at.endswith("+00:00"), f"agreed_at is not UTC-qualified: {agreed_at!r}"


@pytest.mark.parametrize(
    "key", ["consent_version", "consent_agreed_at", "consent_install_id"]
)
def test_any_missing_fact_fails_closed(store, key):
    enrol(store)
    store._conn.execute("DELETE FROM client_state WHERE key = ?", (key,))
    store._conn.commit()
    assert consent_gate.evaluate(store, VERSION, INSTALL_A) == consent_gate.MISSING


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_fact_fails_closed(store, blank):
    enrol(store)
    store.set_client_state("consent_install_id", blank)
    status = consent_gate.evaluate(store, VERSION, INSTALL_A)
    assert status != consent_gate.VALID, f"a blank install id was accepted: {blank!r}"


def test_a_consent_recorded_on_an_unverifiable_install_is_never_valid(store):
    """record() must not invent an installation id it does not have.

    The sharp case, and the one a weaker assertion misses: whatever record() stored
    must not satisfy the gate even when the current installation reports that exact
    value. A sentinel such as "unknown" would pass "it is not INSTALL_A" while still
    letting any installation that also could not identify itself collect under this
    consent. The only safe thing to store is something that can never match.
    """
    store.set_client_state("enrollment", "dev-stub")
    written = consent_gate.record(store, version=VERSION, install_id=None)
    stored = written[consent_gate.CONSENT_INSTALL_ID_KEY]

    assert consent_gate.evaluate(store, VERSION, None) != consent_gate.VALID
    assert consent_gate.evaluate(store, VERSION, INSTALL_A) != consent_gate.VALID
    assert consent_gate.evaluate(store, VERSION, stored) != consent_gate.VALID, (
        f"a consent recorded with no establishable installation is satisfied by an "
        f"installation claiming to be {stored!r}"
    )


# ------------------------------------------------------- the three D9 triggers

def test_a_changed_consent_version_requires_consent_again(store):
    enrol(store, version="2026-09-15.v3")
    assert (
        consent_gate.evaluate(store, "2027-01-01.v4", INSTALL_A)
        == consent_gate.VERSION_CHANGED
    )


def test_a_changed_installation_requires_consent_again(store):
    """Uninstall + reinstall: the buffer survives, the installation does not."""
    enrol(store, install=INSTALL_A)
    assert consent_gate.evaluate(store, VERSION, INSTALL_B) == consent_gate.INSTALL_CHANGED


def test_an_installation_that_cannot_identify_itself_fails_closed(store):
    enrol(store)
    assert (
        consent_gate.evaluate(store, VERSION, None) == consent_gate.INSTALL_UNVERIFIABLE
    )


def test_an_unverifiable_installation_is_not_sent_round_the_consent_screen():
    """It would record another unverifiable fact and ask again at the next start."""
    assert consent_gate.INSTALL_UNVERIFIABLE not in consent_gate.RECONSENTABLE
    for status in (consent_gate.MISSING, consent_gate.VERSION_CHANGED,
                   consent_gate.INSTALL_CHANGED):
        assert status in consent_gate.RECONSENTABLE


def test_every_refusal_explains_itself_in_plain_language():
    banned = ("client_state", "consent_version", "install_id", "sqlite", "None",
              "enrollment", "dev-stub")
    for status in (consent_gate.MISSING, consent_gate.VERSION_CHANGED,
                   consent_gate.INSTALL_CHANGED, consent_gate.INSTALL_UNVERIFIABLE):
        explanation = consent_gate.explain(status)
        assert explanation is not None, f"{status} refuses with no explanation"
        title, message = explanation
        assert title and message
        for term in banned:
            assert term not in message, (
                f"the {status} message shows the participant internal jargon {term!r} "
                "(Urgentfixes §6)"
            )
    assert consent_gate.explain(consent_gate.VALID) is None


# -------------------------------------------------- collection is actually gated

def test_a_session_cannot_start_without_valid_consent(store):
    store.set_client_state("enrollment", "dev-stub")  # enrolled, never consented
    controller, session, boxes = controller_for(store)

    result = controller.start()

    assert not result.ok or result.state == "consent_required"
    assert session.started == 0, "collection started without consent (Agent Briefing §4)"
    assert store.get_active_local_session() is None, "a session row was written"
    assert boxes, "the participant was told nothing about why nothing happened"


def test_a_reinstall_cannot_start_a_session_under_the_old_consent(store):
    """The exact VM sequence, as a test."""
    enrol(store, install=INSTALL_A)
    before, _session, _boxes = controller_for(store, install=INSTALL_A)
    assert before.start().ok
    before.end()

    # uninstall leaves ~/.guardianx untouched; Setup writes a new installation marker
    after, session, boxes = controller_for(store, install=INSTALL_B)
    after.start()

    assert session.started == 0, (
        "a reinstalled GuardianX started collecting under the consent given to the "
        "installation before it -- this is NEW-A5"
    )
    assert boxes, "the reinstalled agent collected nothing and said nothing"


def test_repeated_reinstalls_each_require_consent_again(store):
    enrol(store, install=INSTALL_A)
    for index, install in enumerate([INSTALL_B, "third-install", "fourth-install"]):
        controller, session, _boxes = controller_for(store, install=install)
        controller.start()
        assert session.started == 0, f"reinstall #{index + 2} collected without consent"
        # the participant agrees again, for this installation only
        consent_gate.record(store, version=VERSION, install_id=install)
        controller, session, _boxes = controller_for(store, install=install)
        assert controller.start().ok, f"could not continue after reinstall #{index + 2}"
        controller.end()


def test_consenting_again_restores_collection_without_touching_the_buffer(store):
    enrol(store, install=INSTALL_A)
    controller, session, _boxes = controller_for(store, install=INSTALL_A)
    controller.start()
    first_session_id = session.session_id()
    controller.end()
    rows_before = store.counts()

    # reinstall, then the participant accepts again (what --reconsent does)
    blocked, blocked_session, _ = controller_for(store, install=INSTALL_B)
    blocked.start()
    assert blocked_session.started == 0
    consent_gate.record(store, version=VERSION, install_id=INSTALL_B)

    allowed, allowed_session, _ = controller_for(store, install=INSTALL_B)
    assert allowed.start().ok
    assert allowed_session.started == 1

    assert store.counts() == rows_before, "re-consenting changed the buffered epochs"
    assert store.get_local_session(first_session_id) is not None, (
        "the earlier session's record was lost; D8 preserves participant data"
    )
    assert store.is_enrolled(), "re-consenting should not require enrolling again"


def test_resume_is_also_gated_on_consent(store):
    """A long-running agent must not keep collecting on a consent that lapsed."""
    enrol(store)
    controller, session, boxes = controller_for(store)
    controller.start()
    controller.pause()
    assert not session.running

    # the agreement is revised under the running agent
    store.set_client_state("consent_version", "something-older")
    controller.refresh_from_store()
    boxes.clear()

    controller.resume()

    assert not session.running, "collection resumed on a consent that no longer applies"
    assert boxes


def test_a_valid_consent_is_not_disturbed_by_an_unrelated_client_state_write(store):
    enrol(store)
    store.set_client_state("autostart", "0")
    store.set_client_state("onboarding_completed", "1")
    assert consent_gate.evaluate(store, VERSION, INSTALL_A) == consent_gate.VALID


# -------------------------------------------------- the installation marker itself

def test_a_source_run_identifies_itself_stably(monkeypatch):
    """Development must stay usable: `python agent/src/main.py` has no Setup marker."""
    monkeypatch.delattr(install_id_mod.sys, "frozen", raising=False)
    assert install_id_mod.read_install_id() == install_id_mod.SOURCE_RUN_ID
    assert install_id_mod.read_install_id() == install_id_mod.read_install_id()


def test_a_source_run_consent_can_never_satisfy_a_frozen_install(store):
    enrol(store, install=install_id_mod.SOURCE_RUN_ID)
    assert (
        consent_gate.evaluate(store, VERSION, INSTALL_A) == consent_gate.INSTALL_CHANGED
    )


def test_a_frozen_install_reads_the_marker_setup_wrote(tmp_path, monkeypatch):
    exe = tmp_path / "GuardianX.exe"
    exe.write_bytes(b"")
    (tmp_path / install_id_mod.INSTALL_ID_FILENAME).write_text(
        f"{INSTALL_A}\n", encoding="utf-8"
    )
    monkeypatch.setattr(install_id_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(install_id_mod.sys, "executable", str(exe))
    assert install_id_mod.read_install_id() == INSTALL_A


@pytest.mark.parametrize(
    "contents", [None, "", "   \n", "x" * 400],
    ids=["absent", "empty", "whitespace", "too-long"],
)
def test_a_frozen_install_with_an_unusable_marker_cannot_identify_itself(
    tmp_path, monkeypatch, contents
):
    """Every one of these means "this is not the installation Setup made"."""
    exe = tmp_path / "GuardianX.exe"
    exe.write_bytes(b"")
    if contents is not None:
        (tmp_path / install_id_mod.INSTALL_ID_FILENAME).write_text(
            contents, encoding="utf-8"
        )
    monkeypatch.setattr(install_id_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(install_id_mod.sys, "executable", str(exe))
    assert install_id_mod.read_install_id() is None


def test_an_unreadable_marker_cannot_identify_itself(tmp_path, monkeypatch):
    """A directory where the marker should be, and undecodable bytes."""
    exe = tmp_path / "GuardianX.exe"
    exe.write_bytes(b"")
    (tmp_path / install_id_mod.INSTALL_ID_FILENAME).mkdir()
    monkeypatch.setattr(install_id_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(install_id_mod.sys, "executable", str(exe))
    assert install_id_mod.read_install_id() is None

    other = tmp_path / "other"
    other.mkdir()
    (other / "GuardianX.exe").write_bytes(b"")
    (other / install_id_mod.INSTALL_ID_FILENAME).write_bytes(b"\xff\xfe\x00bad")
    monkeypatch.setattr(install_id_mod.sys, "executable", str(other / "GuardianX.exe"))
    assert install_id_mod.read_install_id() is None


# ------------------------------------------- nothing is written before confirm

def test_nothing_consent_related_is_written_before_review_confirm(store):
    """Directive Phase 2 step 4, the same invariant test_close_before_submit pins."""
    for key in consent_gate.CONSENT_STATE_KEYS:
        assert store.get_client_state(key) is None, (
            f"{key} existed before the participant confirmed at Review"
        )


def test_the_consent_keys_are_the_only_ones_this_module_writes(store):
    enrol(store)
    rows = {
        row[0]
        for row in store._conn.execute("SELECT key FROM client_state").fetchall()
    }
    assert rows == {"enrollment", *consent_gate.CONSENT_STATE_KEYS}, (
        f"enrolling wrote unexpected client_state keys: {rows}"
    )


def test_recording_consent_twice_replaces_rather_than_duplicates(store):
    enrol(store, install=INSTALL_A)
    first = store.get_client_state("consent_agreed_at")
    time.sleep(1.1)  # the timestamp has one-second resolution
    consent_gate.record(store, version=VERSION, install_id=INSTALL_B)
    rows = store._conn.execute(
        "SELECT COUNT(*) FROM client_state WHERE key = 'consent_install_id'"
    ).fetchone()[0]
    assert rows == 1, "a second agreement left two install-id rows behind"
    assert store.get_client_state("consent_install_id") == INSTALL_B
    assert store.get_client_state("consent_agreed_at") != first, (
        "the new agreement kept the old timestamp"
    )


def test_a_store_that_cannot_be_read_fails_closed(tmp_path):
    """Any failure to establish consent must refuse, never allow."""
    broken = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        enrol(broken)
        broken._conn.execute("DROP TABLE client_state")
        broken._conn.commit()
        with pytest.raises(sqlite3.OperationalError):
            consent_gate.evaluate(broken, VERSION, INSTALL_A)
    finally:
        broken.close()

    assert consent_gate.evaluate(None, VERSION, INSTALL_A) == consent_gate.MISSING


# ------------------------------------- the startup gate in main.py (end to end)
#
# The controller is the second line of defence. The first is that an agent whose
# consent is not valid never builds a collector at all. These drive the real
# main.run() with the real gate, faking only the things that need a desktop.


def _launch_route():
    """The route the (windowless, recording) shell decided for the last main() run."""
    assert RecordingShell.instances, "main() never handed over to the window shell"
    return RecordingShell.instances[-1].route


@pytest.fixture
def isolated_main(tmp_path, monkeypatch):
    import agent.src.main as main_mod

    db_path = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(main_mod, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(main_mod, "dpi_awareness_looks_correct", lambda: True)
    monkeypatch.setattr(main_mod, "get_physical_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(main_mod, "load_device_id", lambda store: "DEV")
    monkeypatch.setattr(main_mod.sys, "argv", ["GuardianX.exe"])

    built = {"sessions": 0, "trays": 0}
    children = []
    boxes = []

    monkeypatch.setattr(
        main_mod, "CollectorSession",
        lambda **kwargs: built.__setitem__("sessions", built["sessions"] + 1),
    )

    class FakeTray:
        def __init__(self, *args, on_quit=None, **kwargs):
            built["trays"] += 1
            self._on_quit = on_quit

        def run(self, announce=None):
            if self._on_quit is not None:
                self._on_quit()

    monkeypatch.setattr(main_mod, "TrayApp", FakeTray)
    monkeypatch.setattr(
        main_mod.notify, "show_error",
        lambda message, title=None, **kw: boxes.append((title, str(message))),
    )
    monkeypatch.setattr(
        main_mod.notify, "show_info",
        lambda message, title=None, **kw: boxes.append((title, str(message))),
    )

    class Child:
        pid = 4242
        agrees = False

        def __init__(self, cmd):
            children.append(cmd[-1])
            self._flag = cmd[-1]

        def wait(self):
            if self._flag == "--reconsent" and Child.agrees:
                store = main_mod.open_store(db_path)
                consent_gate.record(store)
                store.close()
            return 0

    # Global, not main.subprocess: any child process from any module would be recorded (Stage 4.1).
    monkeypatch.setattr(subprocess, "Popen", Child)
    Child.agrees = False

    class Harness:
        def __init__(self):
            self.module = main_mod
            self.db = db_path
            self.built = built
            self.children = children
            self.boxes = boxes
            self.child = Child
            self.monkeypatch = monkeypatch

        def store(self):
            return main_mod.open_store(db_path)

    return Harness()


# Phase 4 Stage 4.1 (ledgered): the agent no longer runs a --reconsent child process; the launch
# router sends this participant to re-consent step 1 in the one window (R2), and no collector
# object exists until Home is authorized.
def test_an_enrolled_participant_without_a_consent_record_is_asked_again(isolated_main):
    h = isolated_main
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")  # the pre-2026-10-08 state
    store.close()

    assert h.module.run() == 0
    assert _launch_route() == router.R2_RECONSENT_STEP1, "the participant was never asked to agree again"
    assert h.children == [], "a child UI process was started"
    assert h.built["sessions"] == 0, "a collector existed before the agreement was valid"


def test_declining_to_agree_again_means_nothing_is_collected(isolated_main):
    h = isolated_main
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")
    store.close()
    # They close the window on re-consent step 1: the shell exits (X in SETUP), nothing recorded.
    RecordingShell.on_run = lambda shell: 0

    assert h.module.run() == 0
    assert _launch_route() == router.R2_RECONSENT_STEP1
    assert h.built == {"sessions": 0, "trays": 0}, (
        "the agent built a collector for a participant who had not agreed"
    )


def test_a_reinstalled_agent_does_not_reach_the_tray_on_the_old_consent(isolated_main):
    """The VM sequence, end to end: the buffer survives, the installation does not."""
    h = isolated_main
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id="the-previous-installation")
    store.close()

    assert h.module.run() == 0
    assert _launch_route() == router.R2_RECONSENT_STEP1
    assert h.built == {"sessions": 0, "trays": 0}, (
        "a reinstalled GuardianX started collecting under the consent given to the "
        "installation before it (NEW-A5)"
    )
    # D8: the participant's data is kept, only the permission to collect more is not.
    store = h.store()
    try:
        assert store.is_enrolled(), "uninstalling discarded the participant's enrollment"
    finally:
        store.close()


def test_a_fully_set_up_participant_reaches_the_tray_without_being_asked(isolated_main):
    h = isolated_main
    store = h.store()
    enrol(store, install=install_id_mod.read_install_id())
    store.set_client_state("onboarding_completed", "1")   # M4: setup finished
    store.close()
    # Home authorized: the shell builds the collector through main's factory (with the tray).
    RecordingShell.on_run = lambda shell: (shell.kwargs["session_factory"](), 0)[1]

    assert h.module.run() == 0
    assert _launch_route() == router.R5_HOME, "a valid consent was questioned"
    assert h.children == []
    assert h.built["sessions"] == 1


def test_an_installation_that_cannot_identify_itself_refuses_to_start(isolated_main):
    h = isolated_main
    store = h.store()
    enrol(store)
    store.close()
    h.monkeypatch.setattr(h.module, "read_install_id", lambda: None)

    assert h.module.run() == 1, "an unverifiable installation was allowed to start"

    assert h.built == {"sessions": 0, "trays": 0}
    assert h.children == [], (
        "an unverifiable installation was sent round the consent screen, which would "
        "record another unverifiable fact and ask again at the next start"
    )
    assert h.boxes, "the participant was told nothing"
    assert any("install" in message.lower() for _title, message in h.boxes)


def test_the_consent_check_happens_before_any_collector_exists(isolated_main):
    """Order matters: Agent Briefing §4 is about rows, so nothing may be built first."""
    h = isolated_main
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")
    store.close()
    order = []
    h.monkeypatch.setattr(
        h.module, "CollectorSession", lambda **kwargs: order.append("collector")
    )
    h.module.run()

    assert _launch_route() == router.R2_RECONSENT_STEP1
    assert order == [], f"a collector was built before consent was established: {order}"


def test_a_controller_with_no_buffer_refuses_to_collect():
    """Fail closed (D9): with no buffer there is nowhere a consent fact could live.

    Not a production path -- main.py and agent/tools/phase1_profile.py both pass a
    store -- but the default must be a refusal, because a fail-open default in the one
    place the design promises to fail closed only ever becomes a defect later.
    """
    from agent.src.session_controller import SessionController

    class Session:
        def __init__(self):
            self.started = 0

        def is_running(self):
            return False

        def start(self):
            self.started += 1

        def stop(self):
            pass

        def quiesce(self):
            pass

        def session_id(self):
            return "INIT"

        def set_session_id(self, session_id):
            pass

        def epochs_written(self):
            return 0

    session = Session()
    boxes = []
    controller = SessionController(
        session,
        store=None,
        report_error=lambda message, title=None: boxes.append(title),
        report_info=lambda message, title=None: boxes.append(title),
    )

    assert controller.consent_status() == consent_gate.MISSING
    assert controller.state() == "consent_required"
    controller.start()
    assert session.started == 0, "a controller with no buffer started collecting"
    controller.resume()
    assert session.started == 0, "a controller with no buffer resumed collecting"
    assert boxes, "the refusal was silent"


# ------------------------------------------------------- the --reconsent child itself
#
# main.run() spawns `GuardianX.exe --reconsent` when consent is re-consentable. The
# child is what actually records a new agreement, so it needs its own guards: it must
# refuse to write a consent fact for someone who has not enrolled, it must not reopen
# when consent is already valid, and it must take the onboarding lock so a participant
# cannot be shown two agreement windows and accept two different versions.


@pytest.fixture
def reconsent_cli(tmp_path, monkeypatch):
    import agent.src.main as main_mod

    db_path = tmp_path / "epochs.sqlite"
    monkeypatch.setattr(main_mod, "DEFAULT_DB_PATH", db_path)
    shown = []
    boxes = []

    def fake_reconsent(store=None):
        shown.append(True)
        if fake_reconsent.agrees:
            consent_gate.record(store)
        return fake_reconsent.agrees

    fake_reconsent.agrees = True
    monkeypatch.setattr(main_mod, "run_reconsent", fake_reconsent)
    monkeypatch.setattr(
        main_mod.notify, "show_info",
        lambda message, title=None, **kw: boxes.append(str(message)),
    )

    class Harness:
        def __init__(self):
            self.module = main_mod
            self.db = db_path
            self.shown = shown
            self.boxes = boxes
            self.flow = fake_reconsent

        def store(self):
            return main_mod.open_store(db_path)

    return Harness()


def test_the_reconsent_child_records_a_new_agreement(reconsent_cli):
    h = reconsent_cli
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")
    store.close()

    assert h.module.run_reconsent_cli() == 0
    assert h.shown == [True]

    store = h.store()
    try:
        assert consent_gate.evaluate(store) == consent_gate.VALID
        assert store.is_enrolled(), "re-consenting must not disturb the enrollment"
    finally:
        store.close()


def test_the_reconsent_child_writes_nothing_for_someone_who_never_enrolled(reconsent_cli):
    """`--reconsent` can be typed by hand; it must not create a consent out of nothing."""
    h = reconsent_cli

    assert h.module.run_reconsent_cli() == 0
    assert h.shown == [], "the agreement was shown to someone who has not enrolled"

    store = h.store()
    try:
        for key in consent_gate.CONSENT_STATE_KEYS:
            assert store.get_client_state(key) is None, f"{key} was written anyway"
    finally:
        store.close()


def test_the_reconsent_child_does_not_reopen_on_a_valid_consent(reconsent_cli):
    h = reconsent_cli
    store = h.store()
    enrol(store, install=install_id_mod.read_install_id())
    agreed_at = store.get_client_state("consent_agreed_at")
    store.close()

    assert h.module.run_reconsent_cli() == 0
    assert h.shown == [], "a participant with valid consent was asked again"

    store = h.store()
    try:
        assert store.get_client_state("consent_agreed_at") == agreed_at, (
            "the existing agreement's timestamp was overwritten"
        )
    finally:
        store.close()


def test_declining_in_the_reconsent_child_leaves_the_gate_closed(reconsent_cli):
    h = reconsent_cli
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")
    store.close()
    h.flow.agrees = False

    assert h.module.run_reconsent_cli() == 0

    store = h.store()
    try:
        assert consent_gate.evaluate(store) == consent_gate.MISSING
    finally:
        store.close()


def test_a_second_reconsent_window_is_refused_and_says_so(reconsent_cli, monkeypatch):
    """Two agreement windows at once could record two different versions."""
    from agent.src.platform import single_instance

    h = reconsent_cli
    store = h.store()
    store.set_client_state("enrollment", "dev-stub")
    store.close()
    # conftest already gives this test its own lock names; hold that lock the way a
    # first window would.
    held = single_instance.acquire(single_instance.ONBOARDING_MUTEX_NAME)
    assert held is not None
    try:
        assert h.module.run_reconsent_cli() == 0
        assert h.shown == [], "a second agreement window was opened"
        assert h.boxes, "the refused window said nothing to the participant"
    finally:
        single_instance.release(held)


# --------------------------- Tk swallows callback failures (finding F-5, 2026-10-09)
#
# Nothing installs `report_callback_exception`, so an exception raised inside a Tk
# widget callback is swallowed exactly the way pystray swallows tray actions: the
# button appears to do nothing, and nothing is logged. Recording the consent fact is a
# database write, so a locked or read-only buffer can make it raise. It fails CLOSED
# (no fact is recorded, so the gate stays shut), but the participant has to be told.


def test_the_reconsent_screen_reports_a_buffer_it_cannot_write_to(tmp_path, tk_root, monkeypatch):
    from agent.src.ui import notify
    from agent.src.ui.onboarding.reconsent import ReconsentFlow

    store = SqliteEpochStore(tmp_path / "locked.sqlite")
    store.set_client_state("enrollment", "dev-stub")

    def boom(key, value):
        raise sqlite3.OperationalError("attempt to write a readonly database")

    monkeypatch.setattr(store, "set_client_state", boom)
    shown = []
    monkeypatch.setattr(
        notify, "show_error", lambda message, title=None, **kw: shown.append(str(message))
    )

    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow.state["consent_agreed"] = True
        flow._handle_agreed()

        assert not flow.agreed, "the flow recorded an agreement it could not save"
        assert shown, (
            "the agreement could not be saved and the participant was shown nothing; "
            "the button simply did nothing (finding F-5)"
        )
        joined = " ".join(shown)
        for leak in ("Traceback", "OperationalError", "sqlite", ".py"):
            assert leak not in joined, f"internal detail {leak!r} shown to the participant"
        flow.close()
    finally:
        store.close()


def test_a_failed_consent_write_leaves_the_gate_closed(tmp_path, tk_root, monkeypatch):
    """Fail closed: a consent fact that could not be written must not be assumed."""
    from agent.src.ui import notify
    from agent.src.ui.onboarding.reconsent import ReconsentFlow

    store = SqliteEpochStore(tmp_path / "halfwritten.sqlite")
    store.set_client_state("enrollment", "dev-stub")
    real_set = store.set_client_state
    calls = []

    def fail_on_the_last_key(key, value):
        calls.append(key)
        if key == consent_gate.CONSENT_INSTALL_ID_KEY:
            raise sqlite3.OperationalError("disk I/O error")
        real_set(key, value)

    monkeypatch.setattr(store, "set_client_state", fail_on_the_last_key)
    monkeypatch.setattr(notify, "show_error", lambda message, title=None, **kw: None)

    try:
        flow = ReconsentFlow(root=tk_root, store=store)
        flow._handle_agreed()
        assert not flow.agreed
        # A version and a timestamp were written before the failure; the gate must
        # still refuse, because the installation was never recorded.
        assert consent_gate.evaluate(store) != consent_gate.VALID, (
            "a partially written consent fact satisfied the gate"
        )
        flow.close()
    finally:
        store.close()
