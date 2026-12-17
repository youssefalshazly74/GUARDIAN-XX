"""Agent configuration: process settings and shared/feature_spec.yaml.

Build Spec §08 is the list of variables; shared/feature_spec.yaml (§06) is the
single source of truth for feature units and bounds. Nothing in the agent
hardcodes a bound — it reads it from here, so the agent and the server can
never drift apart on what "WPM must be 0-220" means.

Security remediation 2026-10-21 (finding N2, Policy P08/P14; part of N9, P09):
the project-root .env holds server secrets the agent never uses, and reading it
at import put them into the memory of every source and test run. It is now read
only when GUARDIANX_DEV_DOTENV=1 is set in the process environment of a source
(not frozen) run. A frozen build never reads it, and in a frozen build the
measurement settings ignore the process environment entirely (P09: "measurement
settings SHALL be fixed in each released build, and environment overrides SHALL
be ignored").
"""

import os
from pathlib import Path
import sys

# Repository root, three levels up from agent/src/config.py.
REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = REPO_ROOT / ".env"


def _resolve_feature_spec_path():
    # Frozen PyInstaller onedir/onefile bundle fallback (Decision 15)
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidate = meipass / "shared" / "feature_spec.yaml"
        if candidate.exists():
            return candidate
        candidate_exe = Path(sys.executable).parent / "shared" / "feature_spec.yaml"
        if candidate_exe.exists():
            return candidate_exe
    return REPO_ROOT / "shared" / "feature_spec.yaml"


FEATURE_SPEC_PATH = _resolve_feature_spec_path()

# Windows default when GetDoubleClickTime() cannot be read (Build Spec §08).
_DOUBLE_CLICK_FALLBACK_MS = 500


# Parses a .env file into a plain dict. Takes a path; returns {key: value}.
# Ignores blank lines and # comments. Does not expand variables or strip
# quotes — the Build Spec §08 values are all plain scalars, and a parser that
# quietly rewrites its input is a worse failure than one that doesn't try.
def parse_env_file(path):
    values = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


# The explicit opt-in that lets a source run read the project-root .env (N2).
DEV_DOTENV_SWITCH = "GUARDIANX_DEV_DOTENV"

# Settings that change what is measured (P09). A frozen build uses the value
# compiled into the call site and ignores the environment for these.
MEASUREMENT_SETTINGS = frozenset({"EPOCH_LENGTH_SECONDS", "SAMPLE_INTERVAL_S", "OS_DOUBLE_CLICK_MS"})


# True for a PyInstaller-frozen process. Takes nothing; returns a bool.
def is_frozen():
    return bool(getattr(sys, "frozen", False))


# Decides whether .env may be read, and reads it only then. Takes the path,
# the environment mapping and the frozen flag; returns {key: value}, empty
# unless a source run set the switch to exactly "1". Never reads the file
# otherwise, so the secrets in it are not loaded into this process (N2).
def load_dev_env(path, environ, frozen):
    if frozen or environ.get(DEV_DOTENV_SWITCH) != "1":
        return {}
    return parse_env_file(path)


_ENV = load_dev_env(ENV_PATH, os.environ, is_frozen())


# Reads one config value. Takes the variable name and an optional default;
# returns the string value. Process environment wins over .env so a test can
# override a single variable without rewriting the file — except a measurement
# setting in a frozen build, which always takes the default (P09). Raises
# KeyError if the variable is set nowhere and has no default — a missing
# DATABASE_URL should stop the process, not silently become "".
def get_str(name, default=None):
    if is_frozen() and name in MEASUREMENT_SETTINGS:
        if default is not None:
            return default
        raise KeyError(f"measurement setting {name!r} has no fixed value in this build")
    if name in os.environ:
        return os.environ[name]
    if name in _ENV:
        return _ENV[name]
    if default is not None:
        return default
    raise KeyError(f"config variable {name!r} is not set in the environment")


# Reads one config value as an int. Takes the variable name and an optional
# default; returns an int. Raises ValueError if the value is present but not
# an integer, rather than falling back to the default and hiding a typo.
def get_int(name, default=None):
    raw = get_str(name, None if default is None else str(default))
    return int(raw)


# Returns the double-click threshold in milliseconds, as Build Spec §07
# requires: the participant's actual OS setting when it can be read, and only
# then the OS_DOUBLE_CLICK_MS config value as a fallback. Takes nothing;
# returns an int. A wrong threshold here silently misclassifies every double
# click on that machine, so the real setting is always preferred.
def get_double_click_ms():
    os_value = read_os_double_click_ms()
    if os_value is not None:
        return os_value
    return get_int("OS_DOUBLE_CLICK_MS", _DOUBLE_CLICK_FALLBACK_MS)


# Reads the Windows double-click time via user32.GetDoubleClickTime(). Takes
# nothing; returns an int in milliseconds, or None on any non-Windows platform
# or if the call fails. Returning None rather than a guess lets the caller
# decide to use the configured fallback explicitly.
def read_os_double_click_ms():
    try:
        import ctypes

        value = int(ctypes.windll.user32.GetDoubleClickTime())
    except (AttributeError, OSError, ValueError):
        return None
    if value <= 0:
        return None
    return value


# Loads shared/feature_spec.yaml. Takes nothing; returns the parsed dict.
# Raises if the file is missing or unparseable — the agent must not compute
# features against bounds it could not read.
def load_feature_spec():
    import yaml

    with FEATURE_SPEC_PATH.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


# Returns one feature's spec entry by name. Takes the feature name; returns
# the dict for that feature. Raises KeyError if the name is not one of the 12
# canonical features, so a typo fails loudly instead of silently skipping a
# bounds check.
def get_feature_spec(name):
    spec = load_feature_spec()
    for feature in spec["features"]:
        if feature["name"] == name:
            return feature
    raise KeyError(f"{name!r} is not one of the 12 canonical features (Build Spec §06)")
