"""Withdraw and delete: erase everything GuardianX saved on this computer, on the participant's request (finding N1;
Policy P02/P04 "Withdrawal SHALL be possible at any time"; P05 "Every deletion SHALL reach the database, its backups,
logs ..."; "Disposal SHALL use crypto-shredding or secure deletion, and every disposal SHALL be logged"). Owner decision
O-5 (2026-10-21) approved the in-app control; UXD-11(b) ("no in-app withdrawal action") is superseded.

What it does, in this order:
  1. the caller stops measuring and passes the store's close() -- nothing is writing when the files go;
  2. the file log is suspended, so no later log line can recreate the folder;
  3. a "withdrawal pending" marker is written OUTSIDE the data folder (see below);
  4. crypto-shredding first: the keys/ folder (the DPAPI-wrapped data keys) is deleted, which makes every sealed copy
     (buffer and backups) unreadable even if a deleted file were recovered from the disk;
  5. the whole data folder is deleted (buffer, sealed and legacy backups, the log and its rotated files);
  6. the result is checked: the folder must be gone, and only then is the marker cleared;
  7. a disposal record is appended to %LOCALAPPDATA%\\GuardianX\\disposal-log.txt -- outside the deleted folder, the
     same file the uninstaller writes -- with the date, the time and the outcome only: no path, no name, no data.

An INTERRUPTED withdrawal (2026-10-22, found by running the failure path): if the program is killed, or a file is held
open by another program, after step 4 and before step 5 finished, the sealed files are left without their key. The next
start used to answer "could not open saved data ... contact the Tech Support Team" and exit, and nothing ever finished
the deletion the participant had asked for. The marker of step 3 records the participant's request; every start checks
for it first (main._finish_interrupted_withdrawal), finishes the erase, and only then clears it. A missing key WITHOUT
a marker is still the fail-closed "could not open saved data" (a restored keys folder could still recover that data).

Limits stated plainly: plain file deletion is not secure deletion of a plaintext file (an earlier build's plaintext
buffer or backup); for sealed files the key deletion is the effective disposal. Copies held anywhere else -- including
by the study team -- are not reached (P05 assigns those to the team's process; placeholder in Settings).
"""

import datetime
import os
import shutil
from pathlib import Path

from .platform import data_key
from .ui import notify

DISPOSAL_LOG_NAME = "disposal-log.txt"
PENDING_NAME = "withdrawal-pending.txt"
_PENDING_WORD = "pending"
_DONE_WORD = "done"

# What resume_pending_erase() found.
NO_PENDING = "none"
COMPLETED = "completed"
INCOMPLETE = "incomplete"
MARKER_STUCK = "marker_stuck"

RESUMED_DONE = ("GuardianX has now finished deleting the data you asked it to delete, and has closed. Nothing was "
                "measured. To use GuardianX again, start it again; to remove the program too, uninstall it from "
                "Windows Settings › Apps.")
RESUMED_FAILED = ("GuardianX could not finish deleting the data you asked it to delete, and it has not measured "
                  "anything. Please close any program that might be using GuardianX's data folder and start "
                  "GuardianX again. If this keeps happening, please contact the Tech Support Team.")


# The data folder a store lives in. Takes the store; returns a Path.
def data_dir_of(store):
    folder = getattr(store, "_data_dir", None)
    return Path(folder) if folder is not None else Path(store._db_path).parent


def _disposal_log_path():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "GuardianX" / DISPOSAL_LOG_NAME


def pending_path():
    return _disposal_log_path().with_name(PENDING_NAME)


# Appends one disposal record. Takes the outcome text; returns nothing. Never raises.
def record_disposal(outcome):
    try:
        path = _disposal_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp}  GuardianX in-app withdrawal: participant data folder {outcome}\n")
    except OSError:
        pass


# Writes the withdrawal-pending marker (the participant's request, kept until the deletion is verified). Takes
# nothing; returns True if it was written and flushed to disk. Never raises: bookkeeping must not block a withdrawal.
def mark_pending():
    try:
        path = pending_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{_PENDING_WORD} {stamp}\n")
            fh.flush()
            os.fsync(fh.fileno())
        return True
    except OSError:
        return False


# True while a withdrawal is recorded as unfinished. A marker that cannot be read counts as pending (the participant
# asked for deletion; finishing it is the safe reading). Takes nothing; returns a bool.
def is_pending():
    path = pending_path()
    if not path.exists():
        return False
    try:
        return path.read_text(encoding="utf-8").startswith(_PENDING_WORD)
    except OSError:
        return True


# Clears the marker after a VERIFIED deletion. Removes the file; if it cannot be removed it is overwritten with the
# word "done", which is_pending() does not honour -- a stale marker must never be able to erase data created later.
# Takes nothing; returns True when the marker no longer says "pending".
def clear_pending():
    path = pending_path()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        try:
            path.write_text(f"{_DONE_WORD}\n", encoding="utf-8")
        except OSError:
            pass
    return not is_pending()


# Destroys the keys, then the folder. Takes the folder; returns (keys_shredded, remaining item count).
def _erase_folder(data_dir):
    keys = data_key.key_dir(data_dir)
    keys_shredded = True
    if keys.exists():
        shutil.rmtree(keys, ignore_errors=True)
        keys_shredded = not keys.exists()
    if data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=True)
    remaining = sum(1 for _ in data_dir.rglob("*")) if data_dir.exists() else 0
    return keys_shredded, remaining


# Erases the data folder. Takes the folder and an optional close() of the open store; returns a dict
# {"deleted": bool, "keys_shredded": bool, "remaining": int}. Never raises: the outcome is reported and recorded.
def erase_local_data(data_dir, close_store=None):
    data_dir = Path(data_dir)
    if close_store is not None:
        try:
            close_store()
        except Exception as exc:  # noqa: BLE001 - deletion still proceeds; recorded below
            notify.log(f"withdrawal: closing the buffer raised {type(exc).__name__}")
    notify.suspend_file_log()
    marked = mark_pending()                    # BEFORE the keys are touched: this is what lets a later start finish the job
    keys_shredded, remaining = _erase_folder(data_dir)
    deleted = not data_dir.exists()
    note = "" if marked else "; the pending marker could not be written"
    if deleted:
        if marked and not clear_pending():
            note = "; the pending marker could not be cleared"
        record_disposal("deleted (keys destroyed first)" + note)
    else:
        later = "; GuardianX finishes the deletion at its next start" if marked else note
        record_disposal(f"NOT fully deleted ({remaining} item(s) could not be removed){later}")
    return {"deleted": deleted, "keys_shredded": keys_shredded, "remaining": remaining}


# Finishes a withdrawal that was recorded but not completed (see the module docstring). Called at every start, before
# anything else touches the data folder. Takes the data folder; returns NO_PENDING, COMPLETED, INCOMPLETE (the folder
# still cannot be removed; the marker stays) or MARKER_STUCK (deleted, but the marker cannot be cleared -- the caller must
# refuse to start, because collecting new data under a standing marker would later be erased). Never raises.
def resume_pending_erase(data_dir):
    data_dir = Path(data_dir)
    if not is_pending():
        return NO_PENDING
    notify.suspend_file_log()
    _keys_shredded, remaining = _erase_folder(data_dir)
    if data_dir.exists():
        record_disposal(f"still NOT fully deleted after a restart ({remaining} item(s) could not be removed)")
        return INCOMPLETE
    if not clear_pending():
        record_disposal("deleted after a restart, but the pending marker could not be cleared")
        return MARKER_STUCK
    record_disposal("deleted after a restart (an earlier withdrawal had been interrupted; keys destroyed first)")
    return COMPLETED
