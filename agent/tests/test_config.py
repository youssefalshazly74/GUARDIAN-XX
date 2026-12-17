"""Tests for agent configuration loading (Build Spec §08, §06).

Flagged by the Phase 0 review as untested. It matters because config.py is
where the double-click threshold comes from, and a wrong threshold silently
misclassifies every double click on that machine — a plausible-looking number
with nothing flagging it.
"""

import os

import pytest

from agent.src import config


# --- .env parsing -----------------------------------------------------------


def test_parses_simple_assignments(tmp_path):
    env = tmp_path / ".env"
    env.write_text("FOO=bar\nBAZ=42\n", encoding="utf-8")
    assert config.parse_env_file(env) == {"FOO": "bar", "BAZ": "42"}


def test_ignores_comments_and_blank_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# a comment\n\nFOO=bar\n   \n# another\nBAZ=1\n", encoding="utf-8")
    assert config.parse_env_file(env) == {"FOO": "bar", "BAZ": "1"}


def test_missing_file_gives_empty_dict_not_an_error(tmp_path):
    assert config.parse_env_file(tmp_path / "nope.env") == {}


def test_value_containing_equals_is_kept_whole(tmp_path):
    # A Postgres URL or a base64 key can contain '='. Splitting on every '='
    # would silently truncate the secret.
    env = tmp_path / ".env"
    env.write_text("PII_ENCRYPTION_KEY=abc=def==\n", encoding="utf-8")
    assert config.parse_env_file(env)["PII_ENCRYPTION_KEY"] == "abc=def=="


def test_line_without_equals_is_skipped(tmp_path):
    env = tmp_path / ".env"
    env.write_text("JUST_A_WORD\nFOO=bar\n", encoding="utf-8")
    assert config.parse_env_file(env) == {"FOO": "bar"}


def test_surrounding_whitespace_is_stripped(tmp_path):
    env = tmp_path / ".env"
    env.write_text("  FOO  =  bar  \n", encoding="utf-8")
    assert config.parse_env_file(env) == {"FOO": "bar"}


# --- value lookup -----------------------------------------------------------


def test_process_environment_overrides_the_env_file(monkeypatch):
    monkeypatch.setenv("EPOCH_LENGTH_SECONDS", "30")
    assert config.get_str("EPOCH_LENGTH_SECONDS") == "30"
    assert config.get_int("EPOCH_LENGTH_SECONDS") == 30


def test_missing_variable_with_no_default_raises(monkeypatch):
    # A missing DATABASE_URL must stop the process, not quietly become "".
    monkeypatch.delenv("DEFINITELY_NOT_SET_ANYWHERE", raising=False)
    with pytest.raises(KeyError):
        config.get_str("DEFINITELY_NOT_SET_ANYWHERE")


def test_default_is_used_when_variable_is_absent(monkeypatch):
    monkeypatch.delenv("ALSO_NOT_SET", raising=False)
    assert config.get_str("ALSO_NOT_SET", "fallback") == "fallback"
    assert config.get_int("ALSO_NOT_SET", 7) == 7


def test_non_integer_value_raises_rather_than_falling_back(monkeypatch):
    # Falling back to the default here would hide a typo in .env and run the
    # collector with a different epoch length than the file says.
    monkeypatch.setenv("EPOCH_LENGTH_SECONDS", "sixty")
    with pytest.raises(ValueError):
        config.get_int("EPOCH_LENGTH_SECONDS", 60)


# --- the real .env in this repository ---------------------------------------


def test_every_build_spec_section_08_variable_is_present():
    # All 17 variables from Build Spec §08. If one goes missing from .env the
    # agent or server would fall back to a default nobody chose.
    required = [
        "EPOCH_LENGTH_SECONDS",
        "SAMPLE_INTERVAL_S",
        "LIVE_HEARTBEAT_WINDOW_S",
        "ADMIN_LIVE_POLL_SECONDS",
        "MAX_CLOCK_SKEW_MS",
        "MIN_SESSION_DURATION_S",
        "DATABASE_URL",
        "SESSION_SECRET",
        "PII_ENCRYPTION_KEY",
        "OS_DOUBLE_CLICK_MS",
        "BASELINE_MIN_SESSIONS",
        "SECURITY_ANSWER_MIN_LENGTH",
        "CHALLENGE_MAX_ATTEMPTS",
        "CHALLENGE_COOLDOWN_MINUTES",
        "ACCOUNT_PASSWORD_MIN_LENGTH",
        "LOGIN_MAX_ATTEMPTS",
        "LOGIN_COOLDOWN_MINUTES",
    ]
    example = config.parse_env_file(config.REPO_ROOT / ".env.example")
    assert sorted(example.keys()) == sorted(required)


# Security remediation 2026-10-21 (N2, P08/P14): this used to be
# test_no_variable_in_the_real_env_is_left_empty, which parsed the real .env and
# so loaded its live secrets into every test run. A test must never read that
# file; the checks below pin that the agent does not read it either.


def test_dotenv_is_not_read_without_the_development_switch(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("SESSION_SECRET=synthetic\n", encoding="utf-8")
    monkeypatch.setattr(config, "parse_env_file", lambda path: pytest.fail("read without the switch"))
    assert config.load_dev_env(env, {}, frozen=False) == {}
    for value in ("0", "true", "yes", "", " 1"):
        assert config.load_dev_env(env, {config.DEV_DOTENV_SWITCH: value}, frozen=False) == {}


def test_dotenv_is_read_only_when_the_switch_is_exactly_one(tmp_path):
    env = tmp_path / ".env"
    env.write_text("EPOCH_LENGTH_SECONDS=30\n", encoding="utf-8")
    assert config.load_dev_env(env, {config.DEV_DOTENV_SWITCH: "1"}, frozen=False) == {
        "EPOCH_LENGTH_SECONDS": "30"
    }


def test_a_frozen_build_never_reads_dotenv_even_with_the_switch(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("SESSION_SECRET=synthetic\n", encoding="utf-8")
    monkeypatch.setattr(config, "parse_env_file", lambda path: pytest.fail("frozen build read .env"))
    assert config.load_dev_env(env, {config.DEV_DOTENV_SWITCH: "1"}, frozen=True) == {}


def test_this_test_process_holds_no_dotenv_values():
    if os.environ.get(config.DEV_DOTENV_SWITCH) != "1":
        assert config._ENV == {}


def test_importing_config_never_opens_the_real_dotenv():
    # A fresh interpreter imports config with an audit hook that REFUSES any open
    # of the project-root .env, so even a regression cannot read the secrets: it
    # turns into a failed import here instead.
    import subprocess
    import sys

    probe = (
        "import os, sys\n"
        "target = os.path.normcase(os.path.abspath('.env'))\n"
        "hits = []\n"
        "def hook(event, args):\n"
        "    if event == 'open' and args and isinstance(args[0], (str, bytes, os.PathLike)):\n"
        "        if os.path.normcase(os.path.abspath(os.fsdecode(args[0]))) == target:\n"
        "            hits.append(1)\n"
        "            raise PermissionError('blocked')\n"
        "sys.addaudithook(hook)\n"
        "from agent.src import config\n"
        "print('OPENS', len(hits), 'ENV', len(config._ENV))\n"
    )
    child_env = {k: v for k, v in os.environ.items() if k != config.DEV_DOTENV_SWITCH}
    child_env["PYTHONDONTWRITEBYTECODE"] = "1"
    out = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=str(config.REPO_ROOT), env=child_env, capture_output=True, text=True, timeout=60,
    )
    assert out.returncode == 0, out.stderr[-500:]
    assert out.stdout.strip() == "OPENS 0 ENV 0"


def test_a_frozen_build_ignores_environment_overrides_of_measurement_settings(monkeypatch):
    # P09: settings fixed in each released build. The call-site default wins.
    import sys

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("EPOCH_LENGTH_SECONDS", "5")
    monkeypatch.setenv("SAMPLE_INTERVAL_S", "1")
    monkeypatch.setenv("OS_DOUBLE_CLICK_MS", "2000")
    assert config.get_int("EPOCH_LENGTH_SECONDS", 60) == 60
    assert config.get_int("SAMPLE_INTERVAL_S", 5) == 5
    monkeypatch.setattr(config, "read_os_double_click_ms", lambda: None)
    assert config.get_double_click_ms() == 500
    with pytest.raises(KeyError):
        config.get_str("EPOCH_LENGTH_SECONDS")
    # Non-measurement names are unaffected.
    monkeypatch.setenv("SOME_OTHER_SETTING", "x")
    assert config.get_str("SOME_OTHER_SETTING") == "x"


def test_a_source_run_still_honours_environment_overrides_of_measurement_settings(monkeypatch):
    import sys

    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setenv("EPOCH_LENGTH_SECONDS", "30")
    assert config.get_int("EPOCH_LENGTH_SECONDS", 60) == 30


def test_measurement_settings_are_exactly_the_three_the_entry_point_reads():
    assert config.MEASUREMENT_SETTINGS == {"EPOCH_LENGTH_SECONDS", "SAMPLE_INTERVAL_S", "OS_DOUBLE_CLICK_MS"}


def test_spec_defaults_match_build_spec_section_08():
    example = config.parse_env_file(config.REPO_ROOT / ".env.example")
    assert example["EPOCH_LENGTH_SECONDS"] == "60"
    assert example["SAMPLE_INTERVAL_S"] == "5"
    assert example["LIVE_HEARTBEAT_WINDOW_S"] == "120"
    assert example["ADMIN_LIVE_POLL_SECONDS"] == "60"
    assert example["MAX_CLOCK_SKEW_MS"] == "5000"
    assert example["MIN_SESSION_DURATION_S"] == "60"
    assert example["OS_DOUBLE_CLICK_MS"] == "500"
    assert example["BASELINE_MIN_SESSIONS"] == "5"
    assert example["SECURITY_ANSWER_MIN_LENGTH"] == "4"
    assert example["CHALLENGE_MAX_ATTEMPTS"] == "5"
    assert example["CHALLENGE_COOLDOWN_MINUTES"] == "15"
    # Policy P06 / finding N8: the client rule is 15 (shared/credential_rules.PASSWORD_MIN); build_spec section 08's 10 is superseded.
    assert example["ACCOUNT_PASSWORD_MIN_LENGTH"] == "15"
    assert example["LOGIN_MAX_ATTEMPTS"] == "5"
    assert example["LOGIN_COOLDOWN_MINUTES"] == "15"


def test_secrets_have_no_default_in_the_example_file():
    # DATABASE_URL / SESSION_SECRET / PII_ENCRYPTION_KEY are "—" in §08:
    # no safe default exists, so the template must leave them blank rather
    # than ship a value someone might keep.
    example = config.parse_env_file(config.REPO_ROOT / ".env.example")
    assert example["DATABASE_URL"] == ""
    assert example["SESSION_SECRET"] == ""
    assert example["PII_ENCRYPTION_KEY"] == ""


# --- double-click threshold -------------------------------------------------


def test_double_click_prefers_the_os_setting_over_the_config_fallback(monkeypatch):
    # Build Spec §08 calls OS_DOUBLE_CLICK_MS a "fallback only".
    monkeypatch.setenv("OS_DOUBLE_CLICK_MS", "999")
    monkeypatch.setattr(config, "read_os_double_click_ms", lambda: 400)
    assert config.get_double_click_ms() == 400


def test_double_click_falls_back_when_the_os_read_fails(monkeypatch):
    monkeypatch.setenv("OS_DOUBLE_CLICK_MS", "777")
    monkeypatch.setattr(config, "read_os_double_click_ms", lambda: None)
    assert config.get_double_click_ms() == 777


def test_os_double_click_read_returns_a_positive_value_on_this_machine():
    # Guards against the fallback silently masking a broken OS read: both are
    # 500 by default, so equality alone would prove nothing.
    value = config.read_os_double_click_ms()
    if os.name == "nt":
        assert value is not None and value > 0


# --- feature spec -----------------------------------------------------------


def test_feature_spec_has_all_twelve_features():
    spec = config.load_feature_spec()
    assert len(spec["features"]) == 12


def test_feature_spec_lookup_by_name():
    assert config.get_feature_spec("typing_wpm")["max"] == 220
    assert config.get_feature_spec("typing_error_rate")["max"] == 1
    assert config.get_feature_spec("ram_pct")["nullable"] is True


def test_unknown_feature_name_raises():
    with pytest.raises(KeyError):
        config.get_feature_spec("not_a_real_feature")


def test_importing_a_copy_of_config_beside_a_synthetic_dotenv_reads_nothing(tmp_path, monkeypatch):
    # Kills the mutant "read .env at import" even where no real .env exists (the mutation battery's mirror has
    # none): a copy of config.py is placed so its REPO_ROOT is tmp_path, next to a SYNTHETIC .env, and imported.
    import importlib.util
    import shutil

    monkeypatch.delenv(config.DEV_DOTENV_SWITCH, raising=False)
    (tmp_path / "agent" / "src").mkdir(parents=True)
    copy = tmp_path / "agent" / "src" / "config.py"
    shutil.copy2(config.__file__, copy)
    (tmp_path / ".env").write_text("SESSION_SECRET=synthetic-not-a-secret\n", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("config_copy_for_test", copy)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ENV_PATH == tmp_path / ".env"
    assert module._ENV == {}
    monkeypatch.setenv(config.DEV_DOTENV_SWITCH, "1")              # and the switch really is the only way in
    module2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module2)
    assert module2._ENV == {"SESSION_SECRET": "synthetic-not-a-secret"}
