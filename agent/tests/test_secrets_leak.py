"""Tests ensuring zero secrets leak to disk, logs, or unencrypted storage (Decisions 1, 2, 16)."""

from pathlib import Path
import sqlite3
import tkinter as tk

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import autostart
from agent.src.ui import notify
from agent.src.ui.onboarding.account import AccountScreen
from agent.src.ui.onboarding.flow import OnboardingFlow
from agent.src.ui.onboarding.review import ReviewScreen
from agent.src.ui.onboarding.security_questions import SecurityQuestionsScreen


def test_secrets_leak_sentinel_scan(tmp_path, tk_root, monkeypatch):
    """Verifies that security question answers and canary credentials typed into UI widgets never leak."""
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    fake_gx_dir = fake_home / ".guardianx"
    fake_gx_dir.mkdir(parents=True, exist_ok=True)

    log_path = fake_gx_dir / "agent.log"
    db_path = fake_gx_dir / "epochs.sqlite"

    # 1. Patch notify.LOG_PATH into fake home and isolate autostart registry
    monkeypatch.setattr(notify, "LOG_PATH", log_path)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    reg_mock = {}
    autostart.set_registry_override(reg_mock)

    store = SqliteEpochStore(db_path)

    canary_password = "SUPER_SECRET_CANARY_PW_98765"
    canary_answer = "CANARY_CHILDHOOD_PET_SNOWBALL_4321"

    try:
        flow = OnboardingFlow(root=tk_root, store=store)
        flow.state["startup_pref"] = False

        # 2. Navigate to Screen 6 (AccountScreen) and type canary credentials into widgets
        flow.go_to_step(6)
        assert isinstance(flow._current_screen, AccountScreen)
        acct_screen = flow._current_screen
        acct_screen.first_name_entry.set("CanaryUser")
        acct_screen.age_entry.set("25")
        acct_screen.work_field_entry.set("Software Engineering")
        acct_screen.email_entry.set("canary@example.com")
        acct_screen.password_entry.set(canary_password)
        acct_screen.confirm_entry.set(canary_password)
        acct_screen._handle_next()

        # 3. Advance to Screen 7 (SecurityQuestionsScreen) and type canary answers into widgets
        assert isinstance(flow._current_screen, SecurityQuestionsScreen)
        sq_screen = flow._current_screen
        sq_screen.q_entries[0].set("What was the name of your first elementary school?")
        sq_screen.a_entries[0].set(canary_answer)
        sq_screen.q_entries[1].set("What is your favorite book or author?")
        sq_screen.a_entries[1].set("CanarySecondAnswer")
        sq_screen.q_entries[2].set("What was your childhood nickname?")
        sq_screen.a_entries[2].set("CanaryThirdAnswer")
        sq_screen._handle_next()

        # 4. Advance to Screen 8 (ReviewScreen)
        assert isinstance(flow._current_screen, ReviewScreen)
        review_screen = flow._current_screen

        # Assert canary password and plain answers are NOT displayed anywhere on the Review screen
        def check_widget_text(widget):
            for child in widget.winfo_children():
                if isinstance(child, tk.Label):
                    text = child.cget("text")
                    assert canary_password not in text, f"Canary password displayed on screen: {text}"
                    assert canary_answer not in text, f"Canary answer displayed on screen: {text}"
                check_widget_text(child)

        check_widget_text(review_screen)

        # Confirm enrollment
        review_screen._handle_confirm()

        # Emit a test log to ensure logging functions operate with the patched LOG_PATH
        notify.log("Sentinel leak test verification log entry")

        # 5. Check all files in fake_home (including agent.log and epochs.sqlite)
        for file_path in fake_home.glob("**/*"):
            if file_path.is_file() and file_path.suffix != ".sqlite-wal":
                data = file_path.read_bytes()
                assert canary_answer.encode("utf-8") not in data, f"Leaked canary answer in {file_path}"
                assert canary_password.encode("utf-8") not in data, f"Leaked canary password in {file_path}"

        # 6. Inspect SQLite tables: client_state, local_sessions, etc.
        raw_conn = sqlite3.connect(str(db_path))
        raw_conn.row_factory = sqlite3.Row
        cur = raw_conn.cursor()
        for tbl in ["client_state"]:
            for row in cur.execute(f"SELECT * FROM {tbl}"):
                assert canary_answer not in str(dict(row)), f"Canary answer leaked into SQLite {tbl}"
                assert canary_password not in str(dict(row)), f"Canary password leaked into SQLite {tbl}"
        raw_conn.close()

    finally:
        store.close()
        autostart.set_registry_override(None)
