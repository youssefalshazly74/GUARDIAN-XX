"""Project tests: the uninstaller offers to delete the participant's data (security remediation 2026-10-21;
finding N1; Policy P05 "Uninstalling the agent SHALL offer to delete the participant's data. Every deletion SHALL
reach the database, its backups, logs ..."; "every disposal SHALL be logged").

SOURCE-LEVEL ONLY: these read installer.iss. Whether the offer appears and the folder is really gone after an
uninstall is the installed-build test (guide U1, Tier C) on a dedicated account or VM (P17, owner decision O-2);
it has not been run.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ISS = (ROOT / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8")
CODE = ISS.split("[Code]", 1)[1]


def _proc(name):
    m = re.search(r"procedure " + name + r"\b.*?\nend;", CODE, flags=re.S)
    assert m, name
    return m.group(0)


def test_the_offer_runs_after_the_program_is_removed():
    step = _proc("CurUninstallStepChanged")
    assert "usPostUninstall" in step and "OfferDataDeletion()" in step
    assert "RegDeleteValue(HKEY_CURRENT_USER" in step          # the existing Run-value removal is kept


def test_the_interactive_question_defaults_to_keeping_the_data():
    offer = _proc("OfferDataDeletion")
    assert "MB_YESNO or MB_DEFBUTTON2" in offer and "= IDYES" in offer
    assert "Choose No to keep them." in offer


def test_one_folder_holds_buffer_backups_and_log_and_it_is_the_folder_deleted():
    offer = _proc("OfferDataDeletion")
    assert "GX_DATA_FOLDER = '.guardianx';" in CODE
    assert "AddBackslash(GetEnv('USERPROFILE')) + GX_DATA_FOLDER" in offer
    assert "DelTree(DataDir, True, True, True)" in offer
    # The buffer, its pre-update backups and the log (with its rotated files) are all created in that folder:
    from agent.src import main
    from agent.src.ui import notify
    assert main.DEFAULT_DB_PATH.parent.name == ".guardianx" and notify.LOG_PATH.parent.name == ".guardianx"


def test_the_result_is_checked_and_every_outcome_is_recorded_without_a_path():
    offer = _proc("OfferDataDeletion")
    assert "if DirExists(DataDir) then" in offer.split("DelTree", 1)[1]
    outcomes = re.findall(r"RecordDisposal\('([^']*)'\)", offer)
    assert set(outcomes) == {"kept (silent uninstall, deletion not requested)", "kept (the participant chose No)",
                             "NOT fully deleted (some files could not be removed)", "deleted"}
    record = _proc("RecordDisposal")
    assert "disposal-log.txt" in record and "{localappdata}\\GuardianX" in record
    assert "DataDir" not in record and "USERPROFILE" not in record and "UserName" not in record


def test_a_silent_uninstall_deletes_only_on_explicit_request():
    offer = _proc("OfferDataDeletion")
    assert "if UninstallSilent then" in offer
    assert "ExpandConstant('{param:DELETEDATA|no}'), 'yes') = 0" in offer


def test_the_old_keep_everything_comment_is_marked_superseded():
    assert "[Superseded 2026-10-21, finding N1 / Policy P05" in ISS
    assert "Uninstall deliberately leaves ~\\.guardianx alone" not in ISS
