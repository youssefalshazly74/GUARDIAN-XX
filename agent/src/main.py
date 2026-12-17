"""GuardianX collector agent — entry point.

Runs the start-up gates (single instance, DPI awareness, installation identity, the local buffer)
and then hands over to the one GuardianX window (Phase 4 Stage 4.1, agent/src/app/shell.py). The
window's launch router decides what the participant sees first: setup, the study agreement again,
setup recovery, the sign-in question, or Home. Nothing is measured until someone deliberately
starts a session (Agent Briefing §4), and the collector itself is built only once Home is
authorized. A second launch asks the running GuardianX to show its window and exits.

DPI awareness is enabled before anything reads a screen dimension or creates a window. Windows
caches a process's awareness at first use, so doing it later silently leaves the process with
scaled coordinates while the mouse hook reports physical ones — which collapses most of the screen
into one heatmap cell with no error raised. Phase 0's review found that the hard way; see
PHASE_LOG.md.

LAUNCHED WITH NO CONSOLE
------------------------
This runs under `pythonw.exe` from a shortcut, so `sys.stdout` and `sys.stderr`
are None and `print()` silently discards. Every failure path here therefore
reports through `ui.notify`, which puts a real message box on screen — because
the alternative is that the participant double-clicks GuardianX, sees nothing
happen, and has no way to tell a crash apart from a successful silent start.
Console output is still produced when a console exists, so running this from a
terminal for development is unchanged.
"""

import argparse
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src import config, consent_gate  # noqa: E402
from agent.src.collector import CollectorSession, open_store  # noqa: E402
from agent.src.platform import autostart, single_instance  # noqa: E402
from agent.src.platform import device_id as device_identity  # noqa: E402
from agent.src.platform.install_id import read_install_id  # noqa: E402
from agent.src.session_ids import new_session_id  # noqa: E402
from agent.src.platform.dpi import (  # noqa: E402
    dpi_awareness_looks_correct,
    enable_dpi_awareness,
    get_physical_screen_size,
)
from agent.src.ui import notify  # noqa: E402


# The four UI entry points below are imported when they are called, not here.
#
# NEW-A3 (.claude/phase2/D5_ADR.md §7 step 0; Phase 4 Stage 4.0a). Importing them
# at module level loaded Tkinter, Tcl/Tk and PIL into the agent whether or not a
# window was ever shown, which D5 measured at 9.47 MB of working set against the
# 50 MB gate (D5_EVIDENCE_LOG.md §2, stages B to C). They stay module-level names, so the
# call sites below and the tests that substitute them are unchanged; each takes and
# returns exactly what the function or class it forwards to does.
def run_onboarding(*args, **kwargs):
    from agent.src.ui.onboarding.flow import run_onboarding as _run_onboarding

    return _run_onboarding(*args, **kwargs)


def run_reconsent(*args, **kwargs):
    from agent.src.ui.onboarding.reconsent import run_reconsent as _run_reconsent

    return _run_reconsent(*args, **kwargs)


def TrayApp(*args, **kwargs):  # noqa: N802 - keeps the class's name for callers
    from agent.src.ui.tray import TrayApp as _TrayApp

    return _TrayApp(*args, **kwargs)


def AppShell(*args, **kwargs):  # noqa: N802 - keeps the class's name for callers
    # UI redesign (owner decisions 2026-11-15): GX_UI=new shows the PySide6/QML window in front of this same AppShell
    # (Option B: gx_qt.app runs it on a hidden Tk root); GX_UI=old is the Tk window.
    # Default flip (owner decision 2026-11-16, its own revertible commit): with GX_UI unset the PACKAGED program opens the
    # new window; a source run keeps the Tk window (the baseline suite exercises that path). Revert = drop the frozen check.
    ui = os.environ.get("GX_UI", "").strip().lower() or ("new" if getattr(sys, "frozen", False) else "old")
    if ui == "new":
        from gx_qt.app import QtShellHost

        return QtShellHost(*args, **kwargs)
    from agent.src.app.shell import AppShell as _AppShell

    return _AppShell(*args, **kwargs)


# Where the local buffer lives. Per-user, not next to the exe, because the
# install directory is not writable for a standard user.
DEFAULT_DB_PATH = Path.home() / ".guardianx" / "epochs.sqlite"

# N4 (security remediation 2026-10-21, owner decision O-7): the buffer is encrypted at rest. The participant's data lives
# in epochs.gxdb beside DEFAULT_DB_PATH (buffer/sealed_store.py); a plaintext epochs.sqlite from an earlier build is
# converted once the agreement is valid. The test suite's conftest turns this off for the tests that read the
# plaintext buffer file directly; test_n4_sealed_store.py covers the sealed path.
SEAL_BUFFER = True


# Returns the local buffer path, creating its directory.
# Takes nothing; returns a Path.
def resolve_db_path():
    DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return DEFAULT_DB_PATH


# Writes one lifecycle diagnostic line to the agent log, stamped with this PID.
# Takes the event name and keyword fields; returns nothing.
#
# Added 2026-10-08 for the Phase 2 relaunch investigation (.claude/phase2,
# FORENSIC_REPORT F1). A participant reported that GuardianX "closed" after
# onboarding and then would not reopen, and nothing in the log could say which
# process was alive, which had exited, or where each one thought home was. Every
# process (agent, onboarding child, settings child) now records when it starts,
# what it decided, and how it ended, so that question is answered from the log
# rather than guessed. Fields are flags, paths, PIDs and exit codes only —
# never anything the participant typed.
def _lifecycle(event, **fields):
    detail = " ".join(f"{key}={value}" for key, value in fields.items())
    notify.log(f"lifecycle: pid={os.getpid()} {event}" + (f" {detail}" if detail else ""))


# Runs the N5 program-file check. Takes the program folder; returns None when it passes, otherwise the refusal
# reason (no path in it). Any unexpected failure of the check itself is a refusal too (fail closed).
def _program_files_refusal(app_dir):
    from agent.src.platform import program_integrity

    try:
        program_integrity.verify_program_files(app_dir)
        return None
    except program_integrity.IntegrityError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - a check that cannot run is not a check that passed
        return f"the check could not run ({type(exc).__name__})"


# Finishes a withdrawal the participant asked for that was interrupted (N1): the program was killed, or a file was held
# open, after the keys were destroyed. Checked at every start, before the buffer or the log is touched, because the
# sealed files are by then unreadable and would only produce "could not open saved data". Takes nothing; returns None
# when no withdrawal is pending, otherwise the exit code of this start (0: finished; 1: could not finish).
def _finish_interrupted_withdrawal():
    from agent.src import data_withdrawal

    outcome = data_withdrawal.resume_pending_erase(DEFAULT_DB_PATH.parent)
    if outcome == data_withdrawal.NO_PENDING:
        return None
    if outcome == data_withdrawal.COMPLETED:
        notify.show_info(data_withdrawal.RESUMED_DONE, title="GuardianX")
        return 0
    notify.show_error(data_withdrawal.RESUMED_FAILED, title="GuardianX — could not finish deleting your data")
    return 1


# What the stored agreement says BEFORE the buffer is opened for writing (N7). Takes the buffer path and this
# installation's id; returns a consent_gate outcome, "no_buffer" when there is no buffer yet, or "unreadable"
# when the read-only probe could not read it (treated like any other not-valid answer: nothing is upgraded).
def _consent_before_opening(db_path, install_id):
    from agent.src.buffer.sqlite_store import CONSENT_PROBE_KEYS, probe_client_state

    try:
        facts = None
        if SEAL_BUFFER:
            from agent.src.buffer.sealed_store import probe_sealed_client_state

            facts = probe_sealed_client_state(db_path, CONSENT_PROBE_KEYS)
        if facts is None:
            facts = probe_client_state(db_path)
    except Exception as exc:  # noqa: BLE001 - an unreadable buffer is not a verified agreement
        _lifecycle("consent probe could not read the buffer", error=type(exc).__name__)
        return "unreadable"
    if facts is None:
        return "no_buffer"
    return consent_gate.evaluate(_ProbedFacts(facts), current_install_id=install_id)


# A read-only stand-in for the store, over the probed facts, for consent_gate.evaluate (N7).
class _ProbedFacts:
    def __init__(self, facts):
        self._facts = dict(facts)

    def get_client_state(self, key, default=None):
        return self._facts.get(key, default)


# Builds the protected-context monitor for a session (N6, P15). Takes the queue's set_paused; returns the monitor.
# Imported lazily so that nothing of it loads before a session is started.
def _protected_context_monitor(set_paused):
    from agent.src.platform.protected_context import ProtectedContextMonitor, Win32Inspector

    return ProtectedContextMonitor(Win32Inspector(), set_paused)


# The device identifier for this launch (N12). Takes the store; returns the stored random identifier,
# or a new in-memory one when none is stored. Writes nothing.
def load_device_id(store):
    return device_identity.load(store) or device_identity.new()


# True when a path lies in the current profile's .guardianx folder (N10: logged instead of the path).
# Takes a path; returns a bool, False when it cannot be decided.
def _is_in_profile_folder(path):
    try:
        return Path(path).resolve().parent == (Path.home() / ".guardianx").resolve()
    except (OSError, RuntimeError, ValueError):
        return False


# Phase 4 Stage 4.1: the agent no longer starts child UI processes. Onboarding, re-consent and
# Settings live in the one GuardianX window (the shell, agent/src/app/shell.py), so their cost
# is in the measured process and no sibling process can enter `ram_pct` (Ruling C amended,
# .claude/phase2/D5_ADR.md §0.2). Since Stage 4.2 the --onboarding and --reconsent flags are
# REDIRECTED to the normal launch: onboarding and re-consent are in-window flows chosen by the launch
# router, so the legacy Phase 2 screens (which write the Run value at Review) are no longer reachable
# from the command line. run_onboarding_cli / run_reconsent_cli stay as unreachable functions with the
# legacy wizard (Stage 4.4 decision, recorded in .claude/phase4/STAGE_LOG.md; accounted for in 4.5's
# S1–S16 record). Stage 4.4 retired the legacy Settings dialog (ui/settings.py, which wrote the Run value)
# and redirected --settings to the normal launch too: Settings is a page in the window.


def run_onboarding_cli():
    # The agent only starts this child when the participant is not enrolled,
    # but `GuardianX.exe --onboarding` can also be typed by hand. Without these
    # two checks that could open a second wizard, or re-enroll a participant
    # while their agent is running (Phase C, 2026-10-08).
    try:
        wizard_lock = single_instance.acquire(single_instance.ONBOARDING_MUTEX_NAME)
    except OSError as exc:
        _lifecycle("onboarding lock could not be created", error=f"{type(exc).__name__}: {exc}")
        wizard_lock = object()  # a duplicate wizard is still stopped by the enrollment check
    if wizard_lock is None:
        _lifecycle("another onboarding window is already open; not opening a second")
        # Said, not silent: if the agent that opened the first wizard has died
        # and GuardianX is started again, this is the only thing the participant
        # sees (Phase D).
        notify.show_info(
            "The GuardianX setup window is already open.\n\n"
            "Please finish setting up GuardianX in that window.",
            title="GuardianX",
        )
        return 0
    store = open_store(resolve_db_path())
    if store.is_enrolled():
        _lifecycle("already enrolled; onboarding not shown")
        store.close()
        return 0
    try:
        run_onboarding(store=store)
        _lifecycle(
            "onboarding window closed",
            enrolled=store.is_enrolled(),
            onboarding_completed=store.get_client_state("onboarding_completed"),
        )
    finally:
        store.close()
    return 0


def run_reconsent_cli():
    # Shown to an already-enrolled participant whose consent no longer applies to this
    # build or this installation (NEW-A5, decisions D8/D9). It takes the onboarding
    # lock, because it is the same kind of modal setup window and two of them at once
    # would let a participant agree twice to different versions.
    try:
        wizard_lock = single_instance.acquire(single_instance.ONBOARDING_MUTEX_NAME)
    except OSError as exc:
        _lifecycle("reconsent lock could not be created", error=f"{type(exc).__name__}: {exc}")
        wizard_lock = object()
    if wizard_lock is None:
        _lifecycle("another GuardianX setup window is already open; not opening a second")
        notify.show_info(
            "The GuardianX setup window is already open.\n\n"
            "Please finish setting up GuardianX in that window.",
            title="GuardianX",
        )
        return 0
    store = open_store(resolve_db_path())
    try:
        if not store.is_enrolled():
            # Nothing to re-consent to: enrollment comes first, and the wizard's own
            # Consent screen records the fact. Refusing here keeps `--reconsent`
            # typed by hand from writing a consent fact for a participant who has
            # not enrolled.
            _lifecycle("not enrolled; the agreement was not shown again")
            return 0
        status_before = consent_gate.evaluate(store)
        if consent_gate.permits_collection(status_before):
            _lifecycle("consent is already valid; the agreement was not shown again")
            return 0
        agreed = run_reconsent(store=store)
        _lifecycle(
            "reconsent window closed",
            agreed=agreed,
            consent=consent_gate.evaluate(store),
        )
    finally:
        store.close()
    return 0


# Starts the agent. Takes nothing; returns an int exit code.
def run():
    # Logged first. Security remediation 2026-10-21 (N10, Policy P12): the log no longer
    # names the executable, working folder, home folder, buffer or log path, or the
    # command-line values -- P12 forbids user names, full folder paths and command-line
    # values in a log. What remains answers "which kind of process was this": frozen or
    # not, how many arguments, and whether the buffer and log live in the profile's
    # GuardianX folder (a yes/no, never the path).
    _lifecycle(
        "process start",
        ppid=os.getppid(),
        argc=len(sys.argv[1:]),
        frozen=bool(getattr(sys, "frozen", False)),
        db_in_profile_folder=_is_in_profile_folder(DEFAULT_DB_PATH),
        log_in_profile_folder=_is_in_profile_folder(notify.LOG_PATH),
    )

    # N5 (2026-10-21, Policy P15 "verify its own program files against a signed manifest at launch and refuse to
    # start on a mismatch"): a frozen build checks every program file before doing anything else. Fails closed --
    # no manifest, no signature or no compiled-in key is a refusal. A source run has no manifest and skips it.
    if getattr(sys, "frozen", False):
        refusal = _program_files_refusal(Path(sys.executable).parent)
        if refusal is not None:
            _lifecycle("program file check refused the start", reason=refusal)
            notify.show_error(
                "GuardianX did not start, because its own program files did not pass the integrity check "
                "it runs at every start. Nothing has been measured.\n\n"
                "Please reinstall GuardianX from the installer you were given, and if this keeps happening, "
                "contact the Tech Support Team.",
                title="GuardianX — could not start safely",
            )
            return 1
        _lifecycle("program file check passed")

    # Enable DPI awareness before any UI window or screen query is executed (Decision 8)
    enable_dpi_awareness()

    parser = argparse.ArgumentParser(description="GuardianX Collector Agent")
    parser.add_argument("--onboarding", action="store_true",
                        help="Retired in Stage 4.2: GuardianX opens setup in its window when needed")
    parser.add_argument("--settings", action="store_true",
                        help="Retired in Stage 4.4: Settings is a page in the GuardianX window")
    parser.add_argument(
        "--reconsent",
        action="store_true",
        help="Retired in Stage 4.2: GuardianX asks for the agreement in its window when needed",
    )
    args, _ = parser.parse_known_args()

    if args.onboarding or args.reconsent or args.settings:
        # Stage 4.2 (4.4 for --settings): redirected to the normal launch, where the launch router opens
        # onboarding or re-consent in the one window when the stored facts call for it (journeys §2.3),
        # and Settings is reached from the window's rail or the tray.
        _lifecycle("legacy setup flag redirected to the normal launch",
                   flag="--onboarding" if args.onboarding else "--reconsent" if args.reconsent else "--settings")

    # One agent per user session (OI-02 / NEW-A1). Taken before the buffer is
    # opened and before anything is collected, and held until this process exits.
    # Since Stage 4.1 no child UI process exists to need an exception from it.
    try:
        instance_lock = single_instance.acquire(single_instance.AGENT_MUTEX_NAME)
    except OSError as exc:
        _lifecycle("instance lock could not be created", error=f"{type(exc).__name__}: {exc}")
        notify.show_error(
            "GuardianX could not start, because it could not check whether "
            "another copy of it is already running.\n\n"
            "Nothing has been measured. Please restart the computer and try "
            "again, and if this keeps happening, contact the Tech Support Team.",
            title="GuardianX — could not start",
        )
        return 1
    if instance_lock is None:
        # Phase 4 Stage 4.1 (SI-10): signal the running GuardianX to show its window, then exit.
        # Only when it cannot be signalled (an older build, or its listener failed) is the
        # participant told in a message box instead -- a launch must never silently do nothing.
        from agent.src.app.activation import read_qpc, signal_running_instance

        # QPC read just before the signal: t0 of the activation-latency measurement (PF-7).
        t0 = read_qpc()
        if signal_running_instance(single_instance.AGENT_MUTEX_NAME):
            _lifecycle("another GuardianX agent is already running; asked it to show its window", qpc=t0)
            return 0
        _lifecycle("another GuardianX agent is already running; it could not be signalled")
        notify.show_info(
            "GuardianX is already running.\n\n"
            "Look for its window on the taskbar. If GuardianX is running in the "
            "background, open it from the GuardianX shield icon in the notification "
            "area next to the clock (click the ^ arrow to show hidden icons), then "
            "choose Open GuardianX. If this keeps happening, contact the Tech Support "
            "Team.",
            title="GuardianX",
        )
        return 0

    # N1: an interrupted withdrawal is finished before anything opens the data folder (sealed files without their key
    # cannot be read, and a participant who withdrew must not be left with them).
    pending_exit = _finish_interrupted_withdrawal()
    if pending_exit is not None:
        return pending_exit

    awareness_ok = dpi_awareness_looks_correct()
    _lifecycle("dpi check", awareness_ok=awareness_ok)
    if not awareness_ok:
        notify.show_error(
            "GuardianX could not set up the display scaling it needs, so it would "
            "record where you click incorrectly.\n\n"
            "It has not started measuring — measuring with wrong positions would "
            "quietly spoil the study's data rather than fail.\n\n"
            "This is a fault in GuardianX, not something you did. Please contact the "
            "Tech Support Team.",
            title="GuardianX — cannot start safely",
        )
        return 1

    # Which installation is this? (NEW-A5, decisions D8/D9.) Consent is bound to an
    # installation, so an agent that cannot say which installation it is cannot honour
    # a consent given to one — and must not collect. Checked here, before the buffer is
    # opened and before onboarding, so a damaged install never asks a participant for
    # their details only to refuse to measure afterwards.
    install_id = read_install_id()
    _lifecycle("install check", install_id_known=install_id is not None)
    if install_id is None:
        title, message = consent_gate.explain(consent_gate.INSTALL_UNVERIFIABLE)
        notify.show_error(message, title=title)
        return 1

    # N7 (2026-10-21, Policy P04): consent is verified BEFORE the buffer is opened for writing. The probe reads the
    # stored agreement read-only; only a valid one lets the buffer be upgraded now. Otherwise the upgrade, the
    # schema work and the stale-session clean-up wait until the participant agrees (AppShell.authorize_home).
    db_path = resolve_db_path()
    consent_before_open = _consent_before_opening(db_path, install_id)
    try:
        store = open_store(db_path, defer_upgrade=consent_before_open != consent_gate.VALID, sealed=SEAL_BUFFER)
    except Exception as exc:
        from agent.src.buffer.sealed_store import SealedStoreError

        if not isinstance(exc, SealedStoreError):
            raise
        # N4: fail closed. Nothing is read, nothing is overwritten; the sealed files stay as they are for recovery.
        _lifecycle("the encrypted buffer could not be opened", reason=str(exc))
        notify.show_error(
            "GuardianX did not start, because it could not open its saved data on this computer. Nothing has been "
            "measured and nothing was changed.\n\nThis happens if the data was copied from another Windows account "
            "or computer, or if the file was changed or damaged. Please contact the Tech Support Team.",
            title="GuardianX — could not open saved data",
        )
        return 1
    # What the buffer's schema migration did (RC3): migrated / created / current / skipped / failed, reported as one more
    # field of the "state" line below (a failed or skipped one leaves the buffer at version 0 and is retried at the next
    # start; collection is not affected).
    schema = getattr(store, "schema_status", None) or {}
    schema_fields = {"buffer_schema": schema.get("result")} if schema else {}
    if schema.get("backup"):
        schema_fields["buffer_backup"] = Path(schema["backup"]).name
    seal = getattr(store, "seal_status", None)
    if seal:
        schema_fields["buffer_sealed"] = True
        schema_fields["buffer_key_version"] = seal.get("key_version")
        if seal.get("converted_from_plaintext"):
            schema_fields["buffer_converted_from_plaintext"] = True
    if schema.get("error"):
        schema_fields["buffer_schema_error"] = " ".join(str(schema["error"]).split())[:300]      # one line, bounded (Opus review F5)
    if schema.get("result") not in (None, "current", "newer") and schema.get("seconds") is not None:
        schema_fields["buffer_schema_s"] = schema["seconds"]
    # `autostart` is the state Windows is actually in, read from the Run key -- not the
    # preference in client_state, which an uninstall leaves behind (NEW-B6). Logged so
    # that "it stopped launching at login" is answerable from agent.log instead of a
    # registry hunt on a participant's machine.
    _lifecycle(
        "state",
        enrolled=store.is_enrolled(),
        onboarding_completed=store.get_client_state("onboarding_completed"),
        consent=consent_gate.evaluate(store, current_install_id=install_id),
        consent_before_open=consent_before_open,
        autostart=autostart.effective_autostart_state(),
        **schema_fields,
    )

    # This process holds the single-instance lock, so no living agent can own an
    # 'active' local session: any such row was left by an agent that died. It is
    # closed with an explicit reason rather than adopted, because adopting it let
    # Resume continue a session across a crash or reboot (Phase C, 2026-10-08).
    # N7: only with a valid agreement; a deferred buffer is cleaned up when the agreement becomes valid.
    stale = 0
    if not getattr(store, "upgrade_deferred", False):
        stale = store.end_stale_active_sessions(
            "GuardianX stopped without ending the session (found at next start)"
        )
    if stale:
        _lifecycle("closed stale local session(s) left by a previous agent", count=stale)

    screen_w, screen_h = get_physical_screen_size()
    # N12 (Policy P03): a random identifier, read if stored, otherwise made in memory; written only at the
    # consent-gated points (enrollment saved with a valid agreement; session start). Never hardware-derived.
    dev_id = load_device_id(store)
    epoch_length_s = config.get_int("EPOCH_LENGTH_SECONDS", 60)
    # Built only when the shell authorizes Home (with the tray), so no collector object exists
    # while setup, re-consent or recovery is showing -- nothing may be built before the agreement
    # is valid (Agent Briefing §4; previously guaranteed by exiting before this point).
    def session_factory():
        return CollectorSession(
            store=store,
            # A placeholder: Start session replaces it with the id it stores (session_controller._start).
            session_id=new_session_id(),
            epoch_length_s=epoch_length_s,
            sample_interval_s=config.get_int("SAMPLE_INTERVAL_S", 5),
            double_click_ms=config.get_double_click_ms(),
            screen_w=screen_w,
            screen_h=screen_h,
            # N7: re-evaluated against the installation marker on every check, so a reinstall or an edited
            # agreement record stops the session as well as a version change would.
            consent_check=lambda: consent_gate.permits_collection(consent_gate.evaluate(store)),
            # N6 second half (2026-10-21, O-1; P15): pause in protected contexts (250 ms poll; WinEventDriver not wired).
            protected_context_factory=_protected_context_monitor,
        )

    notify.log(
        f"GuardianX agent starting (Phase 2, offline) - screen {screen_w}x{screen_h} "
        f"physical px, epoch {epoch_length_s}s"          # N10: the buffer path is no longer logged
    )
    if not notify.is_headless():
        notify.echo("GuardianX agent (Phase 2, offline)")
        notify.echo(f"  screen        : {screen_w}x{screen_h} physical px")
        notify.echo(f"  epoch length  : {epoch_length_s}s")
        notify.echo(f"  buffer        : {resolve_db_path()}")
        notify.echo(f"  device id     : {dev_id[:16]}...")
        notify.echo("  Nothing is measured until a session is started.")

    # One window, routed once (Phase 4 Stage 4.1): the launch router chooses setup, re-consent,
    # recovery, the sign-in question or Home (through authorize_home()). Nothing here starts a
    # session (SI-4); the participant does, from Home or the tray, once Home has been authorized.
    shell = AppShell(
        store=store,
        install_id=install_id,
        session_factory=session_factory,
        device_id=dev_id,
        tray_factory=TrayApp,
        stale_sessions=stale,
    )
    sync_worker = None
    if not os.environ.get("PYTEST_CURRENT_TEST") and hasattr(store, "select_upload_candidates"):
        from agent.src.sync.upload_client import start_auto_upload

        sync_worker = start_auto_upload(
            store=store,
            device_id=dev_id,
            consent_check=lambda: consent_gate.permits_collection(
                consent_gate.evaluate(store, current_install_id=install_id)
            ),
        )
    _lifecycle("window starting")
    try:
        exit_code = shell.run()
    finally:
        if sync_worker is not None:
            sync_worker.stop(flush=True)
        store.close()
    _lifecycle("window closed")
    notify.log("GuardianX agent exited normally.")
    return exit_code


# Entry point wrapper. Takes nothing; returns an int exit code.
#
# Exists so that an unexpected exception becomes a visible message box and a
# log line rather than a silent exit — with no console, an unhandled traceback
# goes to a None stderr and vanishes completely. The full traceback goes to the
# log; the participant sees a plain sentence and where the log is.
def main():
    try:
        exit_code = run()
    except Exception:
        detail = traceback.format_exc()
        notify.log(f"FATAL:\n{detail}")
        notify.show_error(
            "GuardianX hit an unexpected error and had to stop.\n\n"
            f"Details were written to:\n{notify.LOG_PATH}\n\n"
            "If this keeps happening, contact the Tech Support Team.",
            title="GuardianX — unexpected error",
        )
        exit_code = 1
    _lifecycle("process exit", exit_code=exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
