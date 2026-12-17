"""B1 with the REAL shell (Option B): QtShellHost runs the real AppShell on a hidden Tk root on its own thread, the QML window
on this thread (offscreen platform). Throwaway buffer, home folder, log and mutex; no tray icon, no collector, no hooks."""
import threading
import uuid
from pathlib import Path

import pytest

from .conftest import pump


class InertTray:
    def __init__(self, session, **kwargs):
        self.kwargs = kwargs

    def run_detached(self):
        pass

    def stop(self):
        pass

    def notify(self, title, message):
        pass

    def session_state(self):
        return "idle"

    def is_session_active(self):
        return False

    def quit_now(self):
        self.kwargs["on_quit"]()


@pytest.fixture
def home(tmp_path, monkeypatch):
    from agent.src.platform import autostart
    from agent.src.ui import notify

    fake = tmp_path / "home"
    (fake / ".guardianx").mkdir(parents=True)
    monkeypatch.setattr(notify, "LOG_PATH", fake / ".guardianx" / "agent.log")
    monkeypatch.setattr(notify, "_message_box", lambda *a, **k: None)
    monkeypatch.setenv("HOME", str(fake))
    monkeypatch.setenv("USERPROFILE", str(fake))
    monkeypatch.setattr(Path, "home", lambda: fake)
    autostart.set_registry_override({})
    yield fake
    autostart.set_registry_override(None)


def run_script(qapp, host, steps, timeout_ms=20000):
    """Runs host.run() while a timer walks `steps`: each is (predicate on the vm, action name or callable or None).
    Returns (exit code, list of vm snapshots seen at each step)."""
    from PySide6.QtCore import QTimer

    seen, state = [], {"i": 0, "t": 0}

    def tick():
        state["t"] += 50
        port = getattr(host, "port", None)
        if port is None or state["t"] > timeout_ms:
            if state["t"] > timeout_ms:
                seen.append({"timeout_at_step": state["i"], "vm_screen": port.vm.get("screen") if port else None})
                if port is not None:
                    host.shell.ui.post(host.shell.exit) if getattr(host, "shell", None) else None
                return
            QTimer.singleShot(50, tick)
            return
        if state["i"] < len(steps):
            pred, action = steps[state["i"]]
            vm = dict(port.vm)
            if pred(vm):
                seen.append(vm)
                state["i"] += 1
                if callable(action):
                    action(host)
                elif action:
                    port.act(action)
        QTimer.singleShot(50, tick)

    QTimer.singleShot(50, tick)
    code = host.run()
    return code, seen


def make_host(home, **extra):
    from agent.src.collector import open_store
    from gx_qt.app import QtShellHost

    store = open_store(home / ".guardianx" / "epochs.sqlite")
    host = QtShellHost(store=store, install_id="TEST-INSTALL", session_factory=lambda: None, device_id="TEST-DEVICE",
                       tray_factory=InertTray, mutex_name=f"GuardianX_gxqt_test_{uuid.uuid4().hex}", **extra)
    return host, store


def test_route_r1_walks_00_01_02_03_and_back_with_the_real_handlers(qapp, home):
    host, store = make_host(home)
    screen = lambda s: (lambda vm: vm.get("screen") == s and not vm.get("dialog"))          # noqa: E731
    steps = [
        (screen("00"), "welcome:start"),                 # 00 -> 01 (UI only; OB-1 is the real page)
        (screen("01"), "setup:primary"),                 # Continue = OB-1's real primary button -> flow.go("OB-2")
        (screen("02"), "setup:primary"),                 # -> OB-3
        (screen("03"), "setup:back"),                    # Back -> OB-2
        (screen("02"), "setup:back"),                    # -> OB-1 (shown as 01: the participant already left 00)
        (screen("01"), "welcome:back"),                  # 01 Back -> 00 (route R1 only)
        (screen("00"), "window:return"),                 # Enter on 00 = Start setup
        (screen("01"), "window:escape"),                 # Esc on 01 = Back -> 00
        (screen("00"), "window:close"),                  # X on OB-1: the real close() -> exit (nothing entered)
    ]
    code, seen = run_script(qapp, host, steps)
    store.close()
    assert [vm.get("screen") for vm in seen] == ["00", "01", "02", "03", "02", "01", "00", "01", "00"], seen[-1]
    assert code == 0
    assert host.tk_error is None
    assert not any(t.name == "gx-tk-shell" for t in threading.enumerate())
    # every text on the screens came from the copy table / the app (spot checks)
    from gx_qt import copy

    assert seen[0]["title"] == copy.t("w00_title") and seen[1]["h1"] == copy.t("f01_headline")
    assert seen[2]["footer"]["right"][0]["label"] == copy.t("continue")


def test_x_on_steps_2_and_3_leaves_setup_without_asking_behaviour_change_2(qapp, home):
    for target in ("02", "03"):
        host, store = make_host(home)
        screen = lambda s: (lambda vm: vm.get("screen") == s and not vm.get("dialog"))          # noqa: E731
        steps = [(screen("00"), "welcome:start"), (screen("01"), "setup:primary")]
        if target == "03":
            steps.append((screen("02"), "setup:primary"))
        steps.append((screen(target), "window:close"))
        code, seen = run_script(qapp, host, steps)
        store.close()
        assert code == 0 and [vm.get("screen") for vm in seen][-1] == target
        assert not any(vm.get("dialog") for vm in seen)


def test_the_apps_leave_setup_dialog_is_drawn_from_its_own_record_stay_and_leave(qapp, home):
    """WhyPage.close() is still the app's rule; called directly (as the Tk X would) it opens the app's dialog 44."""
    from agent.src.app.setup_flow import LEAVE_SETUP

    host, store = make_host(home)
    screen = lambda s: (lambda vm: vm.get("screen") == s and not vm.get("dialog"))          # noqa: E731
    has_dialog = lambda vm: bool(vm.get("dialog"))                                           # noqa: E731
    page_close = lambda h: h.shell.ui.post(lambda: h.shell.flow.page.close())               # noqa: E731
    steps = [(screen("00"), "welcome:start"), (screen("01"), "setup:primary"), (screen("02"), page_close),
             (has_dialog, "dialog:stay"), (screen("02"), page_close), (has_dialog, "dialog:go")]
    code, seen = run_script(qapp, host, steps)
    store.close()
    assert code == 0, seen[-1]
    d = seen[3]["dialog"]
    assert d["title"] == LEAVE_SETUP[0] and d["body"] == LEAVE_SETUP[1]
    assert [b["label"] for b in d["buttons"]] == ["Stay", "Leave setup"] and d["safe"] == "stay"
    assert seen[3]["titleBg"] != seen[2]["titleBg"]          # the title bar darkens with the backdrop


def test_an_unknown_action_is_refused_and_never_reaches_the_shell(qapp, home):
    host, store = make_host(home)
    steps = [(lambda vm: vm.get("screen") == "00", lambda h: (h.port.act("shell:exit"), h.port.act("dialog:"), h.port.act("eval:x"))),
             (lambda vm: True, "window:close")]
    code, seen = run_script(qapp, host, steps)
    store.close()
    assert code == 0
    assert host.port.rejected_actions == ["shell:exit", "dialog:", "eval:x"]


def test_b2_walk_agreement_details_recovery_review_confirm_with_the_real_handlers(qapp, home):
    """04 -> 05 (error) -> tick -> 06 -> 07 (errors) -> fill -> 08 -> fill -> 10 -> Edit -> 06 (values kept) -> 10 -> Confirm
    (the real EnrollmentController on the Worker, development stub) -> OB-8. Field values go to the app's Tk fields."""
    from agent.src.app import setup_pages as sp

    host, store = make_host(home)
    scr = lambda s: (lambda vm: vm.get("screen") == s and not vm.get("dialog"))          # noqa: E731

    def fill_details(h):
        for name, value in (("name", "Sara Ahmed"), ("age", "24"), ("work", "software_development"), ("email", "sara@example.com"),
                            ("password", "correct horse 9 battery!"), ("confirm", "correct horse 9 battery!")):
            h.port.setField(name, value)
        h.port.act("setup:primary")

    def fill_recovery(h):
        for i, (q, a) in enumerate((("What street did I grow up on?", "nile street"), ("What was my first school?", "cairo prep"),
                                    ("What was my first pet called?", "bobby cat"))):
            h.port.setField(f"q{i}", q)
            h.port.setField(f"a{i}", a)
        h.port.act("setup:primary")

    steps = [
        (scr("00"), "welcome:start"), (scr("01"), "setup:primary"), (scr("02"), "setup:primary"), (scr("03"), "setup:primary"),
        (scr("04"), "setup:primary"),                                  # unticked: the app's AGREE_ERROR
        (scr("05"), "agree:toggle"),                                   # the tick clears the error (Checkbox.on_change)
        (lambda vm: vm.get("screen") == "04" and vm["agree"]["checked"], "setup:primary"),
        (scr("06"), "setup:primary"),                                  # empty: six problems
        (scr("07"), fill_details),
        (scr("08"), fill_recovery),
        (scr("10"), "review:edit:OB-5"),                               # Edit -> OB-5, review_return
        (lambda vm: vm.get("screen") == "06" and vm["form"][0]["value"] == "Sara Ahmed", "setup:primary"),
        (scr("10"), "setup:primary"),                                  # Confirm and finish setup (Worker)
        (lambda vm: vm.get("screen") in ("14", "15", "16", "17") and not vm.get("dialog"), "window:close"),   # OB-8 (B3)
    ]
    code, seen = run_script(qapp, host, steps, timeout_ms=40000)
    store.close()
    assert [v.get("screen") for v in seen][:13] == ["00", "01", "02", "03", "04", "05", "04", "06", "07", "08", "10", "06", "10"], seen[-1]
    assert seen[13]["screen"] in ("14", "15", "16", "17") and seen[13]["banners"][0]["title"] == "Setup is saved"
    assert code == 0
    assert seen[5]["agree"]["error"] and seen[6]["agree"]["error"] == ""
    assert seen[4]["agree"]["version"].startswith("Version ") and seen[4]["agree"]["label"] == sp.AGREE_LABEL
    assert seen[8]["banners"][0]["title"] == "Please fix 6 things to continue"
    assert sum(1 for f in seen[8]["form"] if f.get("error")) == 6
    rows = seen[10]["review"][0]["rows"]
    assert rows[0]["v"] == "Sara Ahmed" and rows[3]["v"] == "sara@example.com" and rows[4]["v"] != "correct horse 9 battery!"
    assert store.is_enrolled() is not None


def test_i_dont_want_to_take_part_leaves_without_saving_or_asking_behaviour_change_1(qapp, home):
    host, store = make_host(home)
    scr = lambda s: (lambda vm: vm.get("screen") == s and not vm.get("dialog"))          # noqa: E731
    steps = [(scr("00"), "welcome:start"), (scr("01"), "setup:primary"), (scr("02"), "setup:primary"), (scr("03"), "setup:primary"),
             (scr("04"), "agreement:decline")]
    code, seen = run_script(qapp, host, steps)
    enrolled = store.is_enrolled()
    agreed = store.get_client_state("consent_version")
    store.close()
    assert code == 0 and [v.get("screen") for v in seen][-1] == "04"
    assert not any(v.get("dialog") for v in seen)
    assert not enrolled and not agreed
    decline = seen[-1]["footer"]["right"][0]
    assert decline["action"] == "agreement:decline" and not decline["primary"]


def test_b3_home_with_the_real_shell_nav_pip_and_quit(qapp, home):
    """A set-up buffer opens Home (route R5). Pip opens and closes (UI only); Settings and About are the shell's own pages; the
    power icon is the rail's Quit (no session open, so it quits at once)."""
    from agent.src import consent_gate

    host, store = make_host(home)
    store.set_client_state("enrollment", "dev-stub")
    consent_gate.record(store, install_id="TEST-INSTALL")
    store.set_client_state("onboarding_completed", "1")
    store.set_client_state("signin_window_choice", "off")
    scr = lambda s: (lambda vm: vm.get("screen") == s and not vm.get("dialog"))          # noqa: E731
    steps = [(scr("23"), "pip:toggle"), (scr("23-pip"), "pip:toggle"), (scr("23"), "nav:settings"),
             (lambda vm: vm.get("screen") != "23", "nav:home"), (scr("23"), "nav:quit")]
    code, seen = run_script(qapp, host, steps)
    store.close()
    assert code == 0, seen[-1]
    assert seen[0]["word"] == "Not measuring" and seen[0]["since"] == "No session open"
    assert seen[0]["windowTitle"] == "GuardianX — Not measuring" and seen[0]["titleBg"] == "#EBEBEB"
    assert seen[1]["card"]["title"] and seen[1]["pipOpen"] is True
    assert seen[0]["keptLine"].startswith("On this computer only")
