"""pytest plugin: replaces pynput listeners with inert stubs so no OS keyboard/mouse hook is ever installed by a test run
(plain pytest installs REAL hooks and captures the machine's real input). Also refuses any open of the project-root
`.env` (finding N2): the audit hook is installed before conftest or any agent module is imported.

Use (repository root):  set PYTHONPATH=agent/tools  and run
    python -B -m pytest agent/tests -q -p no:cacheprovider -p nohook_plugin
with a throwaway HOME/USERPROFILE and PYTHONDONTWRITEBYTECODE=1. Build-time tool; never bundled.
"""
import os
import sys

_REAL_DOTENV = os.path.normcase(os.path.abspath(os.path.join(os.getcwd(), ".env")))
DOTENV_REFUSALS = [0]


def _refuse_real_dotenv(event, args):
    if event != "open" or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    try:
        opened = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
    except (TypeError, ValueError):
        return
    if opened == _REAL_DOTENV:
        DOTENV_REFUSALS[0] += 1
        raise PermissionError("nohook plugin: open of the project-root .env refused")


sys.addaudithook(_refuse_real_dotenv)

import pynput.keyboard  # noqa: E402
import pynput.mouse  # noqa: E402

CONSTRUCTED = {"keyboard": 0, "mouse": 0}


class _InertListener:
    kind = "?"

    def __init__(self, *args, **kwargs):
        CONSTRUCTED[self.kind] += 1
        self._alive = False

    def start(self):
        self._alive = True

    def stop(self):
        self._alive = False

    def join(self, timeout=None):
        return None

    def is_alive(self):
        return self._alive


class _Kbd(_InertListener):
    kind = "keyboard"


class _Mouse(_InertListener):
    kind = "mouse"


pynput.keyboard.Listener = _Kbd
pynput.mouse.Listener = _Mouse


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f"[nohook plugin] inert listeners constructed instead of OS hooks: {CONSTRUCTED}")
    terminalreporter.write_line(f"[nohook plugin] refused opens of the project-root .env: {DOTENV_REFUSALS[0]}")
