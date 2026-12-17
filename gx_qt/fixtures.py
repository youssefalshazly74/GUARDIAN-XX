"""GX_PREVIEW fixtures: snapshots that stand for the canvas frames of IMPLEMENTATION.md section 11.

A fixture is a SNAPSHOT (the same shape `gx_qt.snapshot.read` returns from the running app), not a view model: the preview
goes through the same `gx_qt.vm.build` as the real app, so the comparison checks the production builders and QML. The only
values a fixture supplies are the dynamic ones the canvas shows as examples (times, names ...); every other text is the
app's/the copy table's. Never reachable in a frozen build (preview.refuse_if_not_allowed).
"""
from __future__ import annotations


def _btn(label, enabled=True, busy=False):
    return {"label": label, "enabled": enabled, "busy": busy}


def _setup(key, route="R1", primary="", back=None, banners=(), ui=None, busy=False, meta="", page=None):
    return {"mode": "setup", "route": route, "page": key, "hidden": False, "exited": False, "dialog": None,
            "ui": dict(ui or {}),
            "setup": {"key": key, "busy": busy, "review_return": False, "meta": meta,
                      "primary": _btn(primary) if primary else None, "back": _btn(back) if back else None,
                      "banners": list(banners), "entry_banner": None, "token": 1, "page": page or {}}}


def _banner(kind, title, body="", actions=()):
    return {"kind": kind, "title": title, "body": body, "actions": list(actions), "dismissible": False, "ref": 0}


def _f(value="", error=""):
    return {"value": value, "error": error}


def _b2():
    from agent.src import consent_gate
    from agent.src.agreement_draft import DRAFT_LABEL
    from agent.src.app import setup_pages as sp
    from agent.src.app import validation as V

    draft = _banner("warning", *sp.DRAFT_BANNER)
    version = f"Version {consent_gate.CONSENT_VERSION} · {DRAFT_LABEL}"
    agree = lambda err: {"checked": False, "error": sp.AGREE_ERROR if err else "", "version": version, "intro": None}  # noqa: E731
    work = lambda err="": {"value": "", "error": err, "options": [{"id": i, "label": lab} for i, lab in V.WORK_BACKGROUNDS]}  # noqa: E731
    acct = lambda errs: {"name": _f("", V.MSG_NAME if errs else ""), "age": _f("16" if errs else "", V.MSG_AGE_UNDER if errs else ""),  # noqa: E731
                         "email": _f(), "password": _f(), "confirm": _f(), "work": work(V.MSG_WORK if errs else "")}
    same = "This question is the same as question 1. Each question needs to be different."
    rec09 = {"questions": [_f("What street did I grow up on?"), _f("What street did I grow up on?", same), _f("What was my first pet called?")],
             "answers": [_f("nile street"), _f("nile street"), _f("Bo", V.MSG_ANSWER)]}
    rec08 = {"questions": [_f(), _f(), _f()], "answers": [_f(), _f(), _f()]}
    review_info = _banner("info", "Make sure everything is right.",
                          "When you confirm, setup finishes on this computer. This development build doesn’t create an account or "
                          "keep your name, password or answers — only the fact that setup finished and your agreement are saved.")
    failed = _banner("error", "Setup didn’t finish", "Nothing has been saved and nothing on this computer was changed. Your details are "
                     "still here, so you can try again. If this keeps happening, please contact the Tech Support Team.", ["Try again"])
    agr_not = _banner("error", "Setup is saved, but your agreement wasn’t", "Setup can’t continue until your agreement is saved. Nothing "
                      "is being measured. Please try again. If you close GuardianX now, it will ask you to agree again the next time "
                      "it opens. If this keeps happening, contact the Tech Support Team.")
    acc_not = _banner("error", "Setup couldn’t be saved on this computer", "Please try again. Your details can’t be changed now. Nothing "
                      "is being measured. This development build doesn’t create an account or keep your details — only the fact that "
                      "setup finished and your agreement would be saved on this computer, and neither has been saved yet. If this "
                      "keeps happening, contact the Tech Support Team.")
    draft_vals = {"full_name": "Sara Ahmed", "age": "24", "work": "Software development", "email": "sara@example.com",
                  "questions": ["What street did I grow up on?", "What was the name of my first school?", "What was my first pet called?"],
                  "agreed_version": consent_gate.CONSENT_VERSION}
    review = lambda state: {"state": state, "busy": False, "draft": draft_vals}  # noqa: E731
    return {
        "04": _setup("OB-4", primary="Agree and continue", back="Back", banners=[draft], page=agree(False)),
        "05": _setup("OB-4", primary="Agree and continue", back="Back", banners=[draft], page=agree(True)),
        "06": _setup("OB-5", primary="Continue", back="Back", page=acct(False)),
        "07": _setup("OB-5", primary="Continue", back="Back", banners=[_banner("error", "Please fix 3 things to continue")], page=acct(True)),
        "08": _setup("OB-6", primary="Continue", back="Back", page=rec08),
        "09": _setup("OB-6", primary="Continue", back="Back", banners=[_banner("error", "Please fix 2 things to continue")], page=rec09),
        "10": _setup("OB-7", primary="Confirm and finish setup", back="Back", banners=[review_info], page=review("review")),
        "11": _setup("OB-7", primary="Confirm and finish setup", back="Back", banners=[failed, review_info], page=review("enroll_failed")),
        "12": _setup("OB-7", primary="Try again", banners=[agr_not], page=review("agreement_not_saved")),
        "13": _setup("OB-7", primary="Try again", banners=[acc_not], page=review("account_not_saved")),
    }


def _b3_setup():
    from agent.src.app import setup_pages as sp
    from agent.src.platform import autostart

    OFF = autostart.EFFECTIVE_DISABLED
    saved = _banner("success", "Setup is saved", "Two quick steps left.")

    def si(view="question", mode="checkbox", banners=(), primary=True, label="Continue", submitted=None, last=None):
        page = {"view": view, "mode": mode, "windows": OFF, "submitted": submitted, "last_windows": last, "primary_shown": primary,
                "entry_banner": "created", "checked": False, "initial": False, "state_line": sp.CURRENTLY_OFF, "enabled": True,
                "choices_enabled": [True, True] if mode == "explicit" else []}
        return _setup("OB-8", route="R5", primary=label, banners=banners, page=page)

    return {
        "14": si(banners=[saved]),
        "15": si(mode="explicit", banners=[saved], primary=False),
        "16": si(mode="off_in_settings", banners=[_banner("warning", sp.OFF_IN_SETTINGS_TITLE, sp.OFF_IN_SETTINGS_BODY, [sp.CHECK_AGAIN])]),
        "17": si(mode="cant_tell", banners=[_banner("info", sp.CANT_TELL_TITLE, sp.CANT_TELL_BODY,
                                                     [sp.OPEN_AT_SIGNIN, sp.DONT_OPEN_AT_SIGNIN, sp.CHECK_AGAIN])]),
        "18": si(view="result", submitted=True, last=OFF, banners=[_banner(
            "error", "Windows didn’t accept this", "Everything else is saved. GuardianX is not set to open when you sign in. You can "
            "try again now, or change it later in Settings.", ["Try again"])]),
        "19": si(view="not_saved", submitted=False, last=OFF, label="Try again", banners=[_banner(
            "error", "GuardianX couldn’t save your answer", sp.WINDOWS_NOW[OFF] + " GuardianX couldn’t save that you answered this "
            "question, so it can’t move on yet. Please try again, and contact the Tech Support Team if this keeps happening.")]),
        "20": _setup("OB-9", route="R5", primary="Continue", back="Back", page={"entry_banner": None, "failed": False}),
        "21": _setup("OB-10", route="R5", primary="Open GuardianX", back="Back", page={"entry_banner": None, "failed": False}),
        "22": _setup("OB-10", route="R5", primary="Try again", back="Back", page={"entry_banner": None, "failed": True},
                     banners=[_banner("error", "GuardianX couldn’t finish setting up", "Nothing is being measured. Please try again, and "
                                      "contact the Tech Support Team if this keeps happening.")]),
    }


def _home(view, active=False, banners=(), pip=False):
    """A Home snapshot. The session start is 09:12 today (the canvas's example time); the sign-in row reads "Off"."""
    import datetime as _dt

    start = _dt.datetime.combine(_dt.date.today(), _dt.time(9, 12))
    labels = {"start": "Start session", "pause": "Pause", "resume": "Resume", "end": "End session", "review": "Review the agreement"}
    keys = {"idle": ["start"], "measuring": ["pause", "end"], "paused": ["resume", "end"],
            "agreement": ["review", "end"] if active else ["review"]}[view]
    return {"mode": "app", "route": "R5", "page": "home", "hidden": False, "exited": False, "dialog": None, "ui": {"pip": pip},
            "app": {"page": "home", "token": 1, "banners": list(banners),
                    "home": {"view": view, "started_at_ms": int(start.timestamp() * 1000) if view in ("measuring", "paused") else None,
                             "busy": None, "buttons": {k: _btn(labels[k]) for k in keys},
                             "signin_value": "Off", "signin_link": "Change", "notice": None}}}


def _b3_home():
    from agent.src.app import home_page as hp

    n1 = dict(_banner("info", *hp.N1, ["Keep opening GuardianX when I sign in", "Don’t open GuardianX when I sign in"]), dismissible=True)
    failed = dict(_banner("error", hp.FAILED["start"], hp.FAILED_BODY["start"], ["Try again"]), dismissible=True)
    ended = dict(_banner("warning", "Your session ended at 10:47", "GuardianX stopped receiving keyboard input, so it ended the session "
                         "to keep the recorded data accurate. Nothing is being measured now. Start a new session to continue."),
                 dismissible=True)
    out = {"23": _home("idle"), "24": _home("measuring"), "25": _home("paused"), "26": _home("agreement"),
           "27": _home("agreement", active=True),
           "28": _home("idle", banners=[n1]), "29": _home("idle", banners=[failed]), "30": _home("idle", banners=[ended])}
    for k in ("23", "24", "25", "26"):
        snap = _home({"23": "idle", "24": "measuring", "25": "paused", "26": "agreement"}[k], pip=True)
        out[k + "-pip"] = snap
    return out


def _dialog(title, body, buttons, safe):
    return {"title": title, "body": body, "buttons": [list(b) for b in buttons], "safe": safe, "width": 440, "ref": 0}


def _side(page, view="measuring", settings=None, banners=(), dialog=None):
    """A Settings / About snapshot: the band reads the Home page's state (09:12 today, as on Home)."""
    from agent.src import consent_gate

    home = _home(view)["app"]["home"]
    snap = {"mode": "app", "route": "R5", "page": page, "hidden": False, "exited": False, "dialog": dialog, "ui": {},
            "app": {"page": page, "token": 1, "banners": list(banners), "band": home}}
    facts = {"accepted": "Accepted 19 Oct 2026", "version": consent_gate.CONSENT_VERSION}
    if page == "settings":
        s = {"busy": False, "windows": "", "facts": facts, "withdraw": _btn("Withdraw and delete my data…"),
             "support": _btn("Save a support file…"), "mode": "none", "explicit": [], "switch": None}
        s.update(settings or {})
        snap["app"]["settings"] = s
    else:
        snap["app"]["about"] = {"facts": facts}
    return snap


def _dialog_flow(name, consequential, safe="Stay"):
    from agent.src.app import setup_flow as sf

    return _dialog(*getattr(sf, name), ((safe, "stay", "secondary"), (consequential, "go", "primary")), "stay")


def _b4():
    from agent.src.app import home_page as hp
    from agent.src.app import settings_page as st
    from agent.src.app import setup_pages as sp
    from agent.src.app import shell as sh
    from agent.src.app import setup_flow as sf
    from agent.src.ui.design import tokens as T

    def switch(on, saved=False):
        return {"mode": "switch", "switch": {"checked": on, "enabled": True,
                                             "line": (st.SAVED if saved else "") + st.STATE_LINE[st.ON if on else st.OFF]}}

    offwin = _banner("warning", sp.OFF_IN_SETTINGS_TITLE, "It " + st.OFF_IN_SETTINGS_REST, [sp.CHECK_AGAIN])
    canttell = _banner("info", sp.CANT_TELL_TITLE, f"{st.CANT_TELL_BODY} {st.CHOOSE_EITHER}",
                       [sp.OPEN_AT_SIGNIN, sp.DONT_OPEN_AT_SIGNIN, sp.CHECK_AGAIN])
    refused = dict(_banner("error", st.NOT_ACCEPTED, st.NOT_ACCEPTED_BODY.format(state="off"), ["Try again"]), dismissible=True)
    end = _dialog(hp.END_TITLE, hp.END_BODY, (("Keep measuring", "keep", "secondary"), ("End session", "end", "primary")), "keep")
    quit_ = _dialog(sh.QUIT_TITLE, sh.QUIT_BODY, (("Cancel", "cancel", "secondary"), ("Quit GuardianX", "quit", "primary")), "cancel")
    tech = _dialog(T.TECH_SUPPORT, "", (("Close", "close", "secondary"),), "close")
    agreement = _dialog("Study agreement", "", (("Close", "close", "secondary"),), "close")
    withdraw = _dialog(sh.WITHDRAW_TITLE, sh.WITHDRAW_BODY, (("Cancel", "cancel", "secondary"), ("Withdraw and delete", "delete", "primary")),
                       "cancel")
    uninstall = _dialog(sh.UNINSTALL_TITLE, sh.UNINSTALL_BODY, (("Cancel", "cancel", "secondary"), ("Uninstall", "uninstall", "primary")),
                        "cancel")
    leave = _dialog(*sf.LEAVE_SETUP, (("Stay", "stay", "secondary"), ("Leave setup", "go", "primary")), "stay")
    close_unsaved = _dialog(*sf.CLOSE_UNSAVED_ACCOUNT, (("Stay", "stay", "secondary"), ("Close GuardianX", "go", "primary")), "stay")
    out = {
        "31": _side("settings", settings=switch(False)),
        "32": _side("settings", settings=switch(True, saved=True)),
        "33": _side("settings", settings={"mode": "explicit", "windows": st.ON, "state_line": "",
                                          "explicit": [_btn(sp.KEEP_OPENING), _btn(sp.DONT_OPEN)]}),
        "34": _side("settings", settings={"windows": st.OFF_IN_SETTINGS}, banners=[offwin]),
        "35": _side("settings", settings={"windows": st.CANT_TELL}, banners=[canttell]),
        "36": _side("settings", settings=switch(False), banners=[refused]),
        "37": _side("about", view="idle"),
        "38": dict(_home("measuring"), dialog=end),
        "39": dict(_home("measuring"), dialog=quit_),
        "40": dict(_setup("OB-1", primary="Get started", ui={"welcome": False}), dialog=tech),
        "41": _side("settings", settings=switch(False), dialog=agreement),
        "42": _side("settings", settings=switch(False), dialog=withdraw),
        "43": dict(_home("idle"), dialog=uninstall),
    }
    return out


FIXTURES: dict[str, dict] = {
    "00": _setup("OB-1", primary="Get started", ui={"welcome": True}),
    "01": _setup("OB-1", primary="Get started", ui={"welcome": False}),
    "02": _setup("OB-2", primary="Continue", back="Back"),
    "03": _setup("OB-3", primary="Continue", back="Back"),
}

FIXTURES.update(_b2())
FIXTURES.update(_b3_setup())
FIXTURES.update(_b3_home())
FIXTURES.update(_b4())
def _tray(state, items, hover=1, started=True):
    """Fixtures 47-50: what the real tray menu shows in a state (gx_qt.tray.menu_entries' shape); the second item hovered,
    as on the canvas."""
    import datetime as _dt

    from agent.src import session_controller as sc

    start = _dt.datetime.combine(_dt.date.today(), _dt.time(9, 12))
    entries = [{"label": "", "default": False, "enabled": True, "sep": True} if i is None else
               {"label": i, "default": i == "Open GuardianX", "enabled": True, "sep": False} for i in items]
    st = {"idle": sc.IDLE, "measuring": sc.ACTIVE_COLLECTING, "paused": sc.ACTIVE_PAUSED, "agreement": sc.CONSENT_REQUIRED}[state]
    return {"mode": "tray", "route": "R5", "page": "", "hidden": True, "exited": False, "dialog": None, "ui": {},
            "tray": {"token": 1, "hwnd": 0, "state": st, "started_at_ms": int(start.timestamp() * 1000) if started else None,
                     "items": entries, "point": [0, 0], "hover": hover}}


_TAIL = [None, "Settings", None, "Uninstall GuardianX…", "Quit GuardianX"]
FIXTURES["47"] = _tray("idle", ["Open GuardianX", "Start session"] + _TAIL, started=False)
FIXTURES["48"] = _tray("measuring", ["Open GuardianX", "Pause", "End session"] + _TAIL)
FIXTURES["49"] = _tray("paused", ["Open GuardianX", "Resume", "End session"] + _TAIL)
FIXTURES["50"] = _tray("agreement", ["Open GuardianX"] + _TAIL, hover=-1, started=False)
def _b5():
    from agent.src import consent_gate
    from agent.src.agreement_draft import DRAFT_LABEL
    from agent.src.app import setup_flow as sf
    from agent.src.app import setup_pages as sp
    from agent.src.platform import autostart

    OFF = autostart.EFFECTIVE_DISABLED
    draft = _banner("warning", *sp.DRAFT_BANNER)
    version = f"Version {consent_gate.CONSENT_VERSION} · {DRAFT_LABEL}"
    rc1 = {"checked": False, "error": "", "version": version, "enabled": True, "cause": "version_changed", "not_now": _btn("Not now")}
    not_saved = _banner("error", "Your agreement wasn’t saved", "GuardianX could not save your agreement, so it has not started measuring "
                        "anything. Nothing on this computer was changed. Please try again, and contact the Tech Support Team if this keeps "
                        "happening.")

    def rc2(failed=False):
        return {"view": "question", "mode": "checkbox", "windows": OFF, "submitted": None, "last_windows": None, "primary_shown": True,
                "entry_banner": "agreed", "checked": False, "initial": False, "state_line": sp.CURRENTLY_OFF, "enabled": True,
                "choices_enabled": [], "cause": "install_changed", "p2_failed": failed}

    sif = {"view": "question", "mode": "explicit", "windows": autostart.EFFECTIVE_ENABLED, "submitted": None, "last_windows": None,
           "primary_shown": False, "entry_banner": None, "choices_enabled": [True, True]}
    out = {
        "53": _setup("RS-8", route="R5", primary="Start again", banners=[_banner("info", "Setup didn’t finish last time",
               "Setup wasn’t saved on this computer. This development build doesn’t create an account or keep your details, so please "
               "enter them again. Nothing is being measured.")]),
        "54": _setup("RS-8b", route="R5", primary="Close GuardianX", banners=[_banner("error", "GuardianX can’t confirm whether your "
               "account was created", "To avoid creating a second account, it won’t send your details again. Nothing is being measured. "
               "Please contact the Tech Support Team.")]),
        "55": _setup("RC-1", route="R4", primary="Agree and continue", banners=[draft], page=dict(rc1)),
        "56": _setup("RC-1", route="R4", primary="Try again", banners=[not_saved, draft], page=dict(rc1)),
        "57": _setup("RC-2", route="R4", primary="Continue", banners=[_banner("success", "Thank you — your agreement is saved",
               "GuardianX can measure again whenever you start a session.")], page=rc2()),
        "58": _setup("RC-2", route="R4", primary="Try again", banners=[_banner("error", *sp.PROGRESS_NOT_SAVED)], page=rc2(True)),
        "59": _setup("SI-F", route="R5", primary="Continue", page=sif),
    }
    out["45"] = dict(out["55"], dialog=_dialog(*sf.CLOSE_WITHOUT_AGREEING, (("Go back", "stay", "secondary"),
                                                                             ("Close GuardianX", "go", "primary")), "stay"))
    return out


FIXTURES.update(_b5())
FIXTURES["44"] = dict(FIXTURES["06"], dialog=_dialog_flow("LEAVE_SETUP", "Leave setup"))          # on 06 (canvas d44)
FIXTURES["46"] = dict(FIXTURES["13"], dialog=_dialog_flow("CLOSE_UNSAVED_ACCOUNT", "Close GuardianX"))  # on 13 (canvas d46)

# which canvas frame each fixture is compared with (component and props come from the handoff's fixtures.json)
BATCHES = {"B1": ("00", "01", "02", "03"), "B2": ("04", "05", "06", "07", "08", "09", "10", "11", "12", "13"),
           "B3": ("14", "15", "16", "17", "18", "19", "20", "21", "22", "23-pip", "23", "24-pip", "24", "25-pip", "25", "26-pip",
                  "26", "27", "28", "29", "30"),
           "B4": ("31", "32", "33", "34", "35", "36", "37", "38", "39", "40", "41", "42", "43", "44", "46", "47", "48", "49", "50"),
           "B5": ("45", "53", "54", "55", "56", "57", "58", "59")}


def snapshot_for(fixture_id: str) -> dict:
    import copy as _copy

    return _copy.deepcopy(FIXTURES[fixture_id])
