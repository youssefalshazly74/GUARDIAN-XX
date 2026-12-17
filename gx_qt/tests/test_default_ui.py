"""The default flip (owner decision 2026-11-16): with GX_UI unset the PACKAGED program opens the new window; a source run keeps
the Tk window; GX_UI=old / GX_UI=new choose explicitly either way."""
import pytest


@pytest.mark.parametrize("frozen,env,want", [(True, None, "new"), (True, "old", "old"), (True, "new", "new"),
                                             (False, None, "old"), (False, "new", "new"), (False, "OLD", "old")])
def test_which_window_main_opens(monkeypatch, frozen, env, want):
    from agent.src import main
    from agent.src.app import shell as tk_shell
    from gx_qt import app as qt_app

    monkeypatch.setattr(tk_shell, "AppShell", lambda *a, **k: "old")
    monkeypatch.setattr(qt_app, "QtShellHost", lambda *a, **k: "new")
    if frozen:
        monkeypatch.setattr("sys.frozen", True, raising=False)
    else:
        monkeypatch.delattr("sys.frozen", raising=False)
    if env is None:
        monkeypatch.delenv("GX_UI", raising=False)
    else:
        monkeypatch.setenv("GX_UI", env)
    forwarder = main.AppShell
    assert forwarder(store=None) == want
