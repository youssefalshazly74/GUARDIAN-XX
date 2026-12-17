"""B4 / B5 with the real code: Settings and About with the REAL shell, the dialogs it opens, the tray menu built from the REAL
TrayApp menu, and the B5 fixtures' view models. Offscreen platform; throwaway buffer, home folder, log and mutex."""
from types import SimpleNamespace

import pytest

from .test_b1_real_shell import home, make_host, run_script  # noqa: F401 - the `home` fixture is used by name


def _set_up(store):
    from agent.src import consent_gate

    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id="TEST-INSTALL")
    store.set_client_state("onboarding_completed", "1")
    store.set_client_state("signin_window_choice", "off")


def test_b4_settings_and_about_with_the_real_shell(qapp, home):
    """Settings: the band, the sign-in switch (the page's own check box toggle, applied and read back by the real enrollment
    controller against the throwaway registry), "Read it" (dialog 41) and Withdraw (dialog 42, cancelled). About: "Read the
    agreement" (dialog 41). Then the rail's Quit."""
    host, store = make_host(home)
    _set_up(store)
    side = lambda page: (lambda vm: vm.get("qml") == "Side.qml" and vm.get("page") == page and not vm.get("dialog"))  # noqa: E731
    dialog = lambda kind: (lambda vm: (vm.get("dialog") or {}).get("kind") == kind)                                      # noqa: E731
    switched = lambda vm: (side("settings")(vm) and vm["settings"]["signin"]["checked"]                                   # noqa: E731
                           and not vm["settings"]["signin"]["switchLine"].startswith("Applying"))
    steps = [(lambda vm: vm.get("screen") == "23", "nav:settings"),
             (side("settings"), "settings:switch"),
             (switched, "settings:read"),
             (dialog("d41"), "dialog:close"),
             (side("settings"), "settings:withdraw"),
             (dialog("d42"), "dialog:cancel"),
             (side("settings"), "nav:about"),
             (side("about"), "about:read"),
             (dialog("d41"), "dialog:close"),
             (side("about"), "nav:quit")]
    code, seen = run_script(qapp, host, steps, timeout_ms=30000)
    choice = store.get_client_state("signin_window_choice")
    store.close()
    assert code == 0, seen[-1]
    assert len(seen) == len(steps), seen[-1]
    first = seen[1]
    assert first["band"]["word"] == "Not measuring" and [b["action"] for b in first["band"]["buttons"]] == ["side:start"]
    assert first["settings"]["signin"]["mode"] == "switch" and first["settings"]["signin"]["checked"] is False
    on = seen[2]["settings"]["signin"]
    assert on["switchLine"] == "Saved. On — Windows will open GuardianX when you sign in." and on["switchWord"] == "On"
    assert choice == "on"
    d41 = seen[3]["dialog"]
    assert d41["boxWidth"] == 620 and d41["doc"]["version"].startswith("Version ") and d41["doc"]["blocks"]
    assert [b["label"] for b in d41["buttons"]] == ["Close"]
    d42 = seen[5]["dialog"]
    assert d42["band"] == "This can’t be undone" and d42["boxWidth"] == 480
    assert [(b["label"], b["danger"], b["safe"]) for b in d42["buttons"]] == [("Cancel", False, True), ("Withdraw and delete", True, False)]
    about = seen[7]["about"]
    assert about["accepted"].endswith("· version " + __import__("agent.src.consent_gate", fromlist=["x"]).CONSENT_VERSION)
    assert len(about["never"]) == 4                         # owner decision: the two new "never recorded" rows are NOT added


def test_tray_menu_entries_are_the_real_menus_in_every_state():
    """The fixtures 47-50 list exactly what the real TrayApp menu shows in each state (minus its status line and separator)."""
    from agent.src import session_controller as sc
    from agent.src.ui.tray import TrayApp
    from gx_qt import fixtures
    from gx_qt.tray import menu_entries

    tray = TrayApp(SimpleNamespace(is_running=lambda: False), on_open_window=lambda: None, on_open_settings=lambda: None,
                   on_request_end=lambda: None, on_request_quit=lambda: None, on_request_uninstall=lambda: None)
    for fx, state in (("47", sc.IDLE), ("48", sc.ACTIVE_COLLECTING), ("49", sc.ACTIVE_PAUSED), ("50", sc.CONSENT_REQUIRED)):
        tray._controller.state = lambda s=state: s
        tray._controller.is_session_active = lambda s=state: s in (sc.ACTIVE_COLLECTING, sc.ACTIVE_PAUSED)
        got = [e for _, e in menu_entries(SimpleNamespace(menu=tray.build_menu()))]
        want = fixtures.FIXTURES[fx]["tray"]["items"]
        assert [(e["label"], e["sep"], e["default"]) for e in got] == [(e["label"], e["sep"], e["default"]) for e in want], fx


def test_the_qml_menu_runs_the_real_items_on_the_tray_thread_and_keeps_the_end_session_handlers():
    """qt_tray_factory keeps TrayApp's own WM_QUERYENDSESSION / WM_ENDSESSION handlers and its left click; a right click asks for
    the QML menu instead of the native one; choosing an item runs that pystray item (here: Settings -> on_open_settings)."""
    from agent.src.ui import tray as tray_mod
    from gx_qt import tray as qtray

    opened, menus = [], []
    Tray = qtray.qt_tray_factory(tray_mod.TrayApp, menus.append)
    assert issubclass(Tray, tray_mod.TrayApp) and qtray.qt_tray_factory(object, menus.append) is object
    t = Tray(SimpleNamespace(is_running=lambda: False), on_open_window=lambda: None, on_open_settings=lambda: opened.append(1),
             on_request_end=lambda: None, on_request_quit=lambda: None, on_request_uninstall=lambda: None)
    icon = t._create_icon()
    handlers = icon._message_handlers
    assert handlers[tray_mod.WM_QUERYENDSESSION] == t._on_query_end_session
    assert handlers[tray_mod.WM_ENDSESSION] == t._on_end_session
    assert handlers[qtray.WM_NOTIFY](0, qtray.WM_RBUTTONUP) == 0
    payload = menus[-1]
    labels = [e["label"] for e in payload["items"]]
    assert labels[0] == "Open GuardianX" and payload["items"][0]["default"] and "Settings" in labels
    i = labels.index("Settings")
    assert handlers[qtray.WM_GX_MENU](i, payload["token"] + 1) == 0 and opened == []      # a stale token does nothing
    assert handlers[qtray.WM_GX_MENU](i, payload["token"]) == 0 and opened == [1]
    assert handlers[qtray.WM_GX_MENU](i, payload["token"]) == 0 and opened == [1]         # one choice per menu


@pytest.mark.parametrize("fx", ["45", "53", "54", "55", "56", "57", "58", "59"])
def test_b5_fixture_view_models(fx):
    from gx_qt import fixtures, vm

    v = vm.build(fixtures.snapshot_for(fx))
    actions = [b["action"] for b in v["footer"]["left"] + v["footer"]["right"]]
    if fx in ("45", "55", "56"):
        assert actions == ["reconsent:notnow", "agreement:decline", "setup:primary"]            # behaviour change 1 on RC-1 too
        assert v["footer"]["progress"] == {"step": 1, "total": 2} and v["agree"]["blocks"]
    if fx == "45":
        assert v["dialog"]["title"] == "Close GuardianX without agreeing?"
    if fx in ("53", "54"):
        assert v["footer"]["progress"]["total"] == 0 and not v["banners"] and v["h1"] and v["lead"]
    if fx == "54":
        assert v["contacts"]["gap"].startswith("[ Tech Support Team") and v["footer"]["right"][0]["primary"] is False
    if fx == "58":
        assert v["banners"][0]["title"] == "GuardianX couldn’t save your progress" and "signin" not in v
    if fx == "59":
        assert actions == [] and [b["action"] for b in v["signin"]["choice"]["buttons"]] == ["signin:choice:0", "signin:choice:1"]
