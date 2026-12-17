"""Tests of the Qt/QML layer. They need PySide6, so they live here and are NOT collected by `pytest agent/tests server/tests`
(the baseline suite). Run them with the Qt virtual environment:

    <venv>\\Scripts\\python.exe -B -m pytest gx_qt/tests -q -p no:cacheprovider

A real window is never shown: the offscreen platform is used (preview-only allow-list, see engine.PREVIEW_ENV_ALLOW)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["GX_PREVIEW"] = "tests"            # a preview-style run: keeps the allow-listed QT_QPA_PLATFORM below
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    from gx_qt import engine

    return engine.create_application()


def pump(app, ms):
    """Runs the Qt event loop for `ms` milliseconds (asynchronous loads need it)."""
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    app.processEvents()
