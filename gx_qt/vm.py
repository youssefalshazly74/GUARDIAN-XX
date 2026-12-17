"""View-model builders: pure functions from a snapshot (gx_qt.snapshot.read, or a GX_PREVIEW fixture) to the map QML draws.

Every string comes from `gx_qt.copy` (the one string table) or from the snapshot (the app's own texts, read from the running
pages: banner titles, busy labels ...). Nothing here reads the shell, touches Tk or Qt, or decides anything about the study.
"""
from __future__ import annotations

from . import art, copy
from .copy import t

DEFAULT_CLIENT = (878, 618)      # canvas 880 x 620
MIN_CLIENT = (638, 478)          # canvas 640 x 480

SETUP_DARK = "#15191D"
PAPER = "#FAFAFA"
# The window title bar takes the stage colour of the screen (IMPLEMENTATION.md section 4); with a dialog's backdrop up the
# colours are blended with rgba(0, 0, 0, 0.42), exactly as the canvas draws them.
BACKDROP_ALPHA = 0.42


def _blend(hex_colour: str, alpha: float = BACKDROP_ALPHA) -> str:
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    k = 1 - alpha
    return "#%02X%02X%02X" % (round(r * k), round(g * k), round(b * k))


# --------------------------------------------------------------------------------------------- artwork (illustrations only)
def _lcg(seed):
    s = [seed]

    def rnd():
        s[0] = (s[0] * 16807) % 2147483647
        return s[0] / 2147483647
    return rnd


def _js_round(v):
    import math
    return math.floor(v + 0.5)


def redaction_blocks(text: str, seed: int = 7):
    """The 01 illustration: one block per typed character of the example sentence, as [x, width] (canvas GXFlow script)."""
    rnd = _lcg(seed)
    blocks = []
    for ch in text:
        if ch == " ":
            if blocks:
                blocks[-1][1] += 9
            continue
        blocks.append([5 + _js_round(rnd() * 4) * 2, 4 + _js_round(rnd() * 3) * 2])
    out, x = [], 0
    for w, gap in blocks:
        out.append([x, w])
        x += w + gap
    return out


def rhythm_bars(seed, o):
    """The seeded example rhythms of 02 and 03 (illustrations, never measured data), as [x percent, width, height]."""
    rnd = _lcg(seed)
    out, x = [], 0.6
    while x < 98.5:
        n = o["bMin"] + int(rnd() * (o["bMax"] - o["bMin"] + 1))
        i = 0
        while i < n and x < 98.5:
            out.append([float("%.2f" % x), o["w"], _js_round(o["hMin"] + rnd() * (o["hMax"] - o["hMin"]))])
            x += o["sMin"] + rnd() * (o["sMax"] - o["sMin"])
            i += 1
        x += o["gMin"] + rnd() * (o["gMax"] - o["gMin"])
    return out


RIB_A = dict(bMin=4, bMax=9, sMin=0.8, sMax=1.5, gMin=3, gMax=8, w=3, hMin=8, hMax=28)
RIB_B = dict(bMin=7, bMax=13, sMin=1.6, sMax=2.3, gMin=1.4, gMax=3, w=5, hMin=12, hMax=20)
RIB_M = dict(bMin=3, bMax=10, sMin=0.7, sMax=1.3, gMin=1.5, gMax=6, w=3, hMin=6, hMax=30)


# --------------------------------------------------------------------------------------------- pieces
def _button(state, label_key=None, label=None, action="", primary=False):
    """A footer/body button from the page's real button state; the label is the UI copy unless the page shows a busy label."""
    if state is None:
        return None
    text = state["label"] if state.get("busy") else (label if label is not None else (t(label_key) if label_key else state["label"]))
    return {"label": text, "enabled": bool(state["enabled"]), "busy": bool(state.get("busy")), "action": action, "primary": primary}


def _window(vm, title, bg, ink):
    vm.update(windowTitle=title, titleBg=bg, titleInk=ink)
    return vm


def _setup_footer(snap, step, total, stage_key, left=(), right=()):
    """GXFlow / GXSetup footer. `left` / `right`: buttons already built with _button (None entries are dropped)."""
    from agent.src.app.setup_pages import CLOSE_DEFERRED_TEXT

    s = snap["setup"]
    return {
        "progress": {"step": step, "total": total},
        "stepText": t("step_of").format(n=step, total=total) if total else "",
        "stageText": (" · " + t(stage_key)) if stage_key else "",
        "devLine": t("dev_line"),
        # EN-4: while an operation runs, X is deferred and the page's footer says so (the app's own text)
        "deferredText": CLOSE_DEFERRED_TEXT if (s.get("meta") or "") == CLOSE_DEFERRED_TEXT else "",
        "left": [b for b in left if b], "right": [b for b in right if b],
    }


def _back(snap):
    return _button(snap["setup"].get("back"), "back", action="setup:back")


def _primary(snap, key):
    return _button(snap["setup"].get("primary"), key, action="setup:primary", primary=True)


# --------------------------------------------------------------------------------------------- screens
def welcome_00(snap):
    vm = {"qml": "Welcome.qml", "screen": "00",
          "wordmark": t("w00_wordmark"), "title": t("w00_title"),
          "lead": t("w00_lead_study") + " " + t("w00_lead_promise"),
          "primary": {"label": t("w00_start"), "enabled": True, "busy": False},
          "pipLabel": t("w00_pip_label"), "pipSays": t("w00_pip_says"), "devLine": t("dev_line"),
          "pipA": [list(c) for c in art.cells("welcome_a")], "pipB": [list(c) for c in art.cells("welcome_b")]}
    return _window(vm, t("win_plain"), "#FAFAFA", "#15191D")


def flow_01(snap):
    typed = t("f01_typed")
    vm = {"qml": "FlowScreen.qml", "screen": "01", "variant": "welcome", "stageBg": SETUP_DARK,
          "brand": t("brand"), "supportLink": t("tech_support"),
          "redact": {"typeLabel": t("f01_you_type"), "typed": typed, "recordedLabel": t("f01_recorded"),
                     "blocks": redaction_blocks(typed)},
          "h1": t("f01_headline"), "h1s": 34, "h1l": 42,
          "welcome": {"lead": t("f01_lead"), "studyLength": t("f01_study_length"), "gap": t("f01_gap"),
                      "steps": t("f01_ten_steps"), "promise": t("f01_promise")},
          "footer": None}
    # Q12: Back to the first-launch screen (UI only) exists only when this launch started at route R1
    back = ({"label": t("back"), "enabled": not snap["setup"]["busy"], "busy": False, "action": "welcome:back", "primary": False}
            if snap.get("route") == "R1" else None)
    vm["footer"] = _setup_footer(snap, 1, 10, "stage_about", left=[back], right=[_primary(snap, "continue")])
    return _window(vm, t("win_setup"), SETUP_DARK, PAPER)


def setup_02(snap):
    vm = {"qml": "SetupScreen.qml", "screen": "02", "variant": "OB2", "brand": t("brand"), "supportLink": t("tech_support"),
          "title": t("s02_title"), "lead": t("s02_lead"),
          "examples": [{"label": t("s02_example_a"), "bars": rhythm_bars(5, RIB_A), "color": "#FAFAFA"},
                       {"label": t("s02_example_b"), "bars": rhythm_bars(29, RIB_B), "color": "#A0A0A0"}],
          "caption": t("s02_caption"),
          "partTitle": t("s02_part_title"), "part": t("s02_part"),
          "steps": [{"h": t(f"s02_step{i}_h"), "b": t(f"s02_step{i}_b")} for i in range(3)],
          "footer": _setup_footer(snap, 2, 10, "stage_about", left=[_back(snap)], right=[_primary(snap, "continue")])}
    return _window(vm, t("win_setup"), SETUP_DARK, PAPER)


def setup_03(snap):
    from agent.src.app import content_blocks as cb

    groups = [{"h": t(f"s03_group{i}"), "items": [t(f"measure{j}") for j in idxs]} for i, (_label, idxs) in enumerate(cb.MEASURE_GROUPS)]
    vm = {"qml": "SetupScreen.qml", "screen": "03", "variant": "OB3", "brand": t("brand"), "supportLink": t("tech_support"),
          "title": t("s03_title"), "lead": t("s03_lead"),
          "exampleLabel": t("s03_example"), "ribbon": rhythm_bars(13, RIB_M), "minuteLabel": t("s03_minute"),
          "summaryLabel": t("s03_becomes"), "recordedHeading": t("s03_recorded"), "groups": groups,
          "neverHeading": t("never_heading"), "never": [t(f"never{i}") for i in range(len(copy_never()))],
          "keptHeading": t("s03_kept_h"), "kept": t("s03_kept"),
          "footer": _setup_footer(snap, 3, 10, "stage_about", left=[_back(snap)], right=[_primary(snap, "continue")])}
    return _window(vm, t("win_setup"), SETUP_DARK, PAPER)


def copy_never():
    from agent.src.app.setup_pages import NEVER_RECORDED

    return NEVER_RECORDED


def unsupported(snap):
    """A screen this build does not draw yet: the window stays usable (Back/primary still reach the real page)."""
    s = snap.get("setup") or {}
    vm = {"qml": "Pending.qml", "screen": "pending", "key": s.get("key") or snap.get("page") or "",
          "back": _button(s.get("back"), action="setup:back"), "primary": _button(s.get("primary"), action="setup:primary", primary=True)}
    return _window(vm, t("win_setup"), SETUP_DARK, PAPER)


def rich_bold(bold, rest=""):
    """Rich text with a semibold lead-in, escaped (the canvas's <span style="font-weight: 600">)."""
    import html

    return f'<span style="font-weight:600">{html.escape(bold)}</span>{html.escape(rest)}'


# --------------------------------------------------------------------------------------------- GXFlow pieces (B2+)
BANNER_KIND = {"info": "info", "warning": "warn", "error": "err", "success": "ok"}


def banners(snap):
    """The page's banners, in page order, from the app's own Banner records (titles, bodies and actions are the app's).
    The canvas adds a body under the app's "Please fix N things" banner (UI copy, not about consent or privacy)."""
    out = []
    rewrites = copy.banner_rewrites()
    for i, b in enumerate(snap["setup"].get("banners") or []):
        body = copy.preview_swap(rewrites.get(b["body"], b["body"]))
        if not body and b["title"].startswith("Please fix "):
            body = t("fix_body")
        out.append({"kind": BANNER_KIND.get(b["kind"], "info"), "title": b["title"], "body": body,
                    "actions": [{"label": a, "action": f"banner:{i}:{j}"} for j, a in enumerate(b["actions"])]})
    return out


def flow_base(snap, screen, step, total, stage_key, h1, lead="", h1s=46, h1l=52):
    return {"qml": "FlowScreen.qml", "screen": screen, "stageBg": SETUP_DARK, "brand": t("brand"),
            "supportLink": t("tech_support"), "h1": h1, "h1s": h1s, "h1l": h1l, "lead": lead,
            "banners": banners(snap), "token": snap["setup"].get("token", 0), "busy": bool(snap["setup"].get("busy")),
            "_step": (step, total, stage_key)}


def _finish_flow(vm, snap, left, right):
    step, total, stage_key = vm.pop("_step")
    vm["footer"] = _setup_footer(snap, step, total, stage_key, left=left, right=right)
    return _window(vm, t("win_setup"), vm.get("stageBg", SETUP_DARK), PAPER)


def agreement_block(page, decline=True):
    from . import agreement

    return {"blocks": agreement.consent_blocks(), "docName": t("f04_doc_name"), "version": page.get("version") or t("f04_version"),
            "label": t("agree_label"), "checked": bool(page.get("checked")),
            "error": t("f05_error") if page.get("error") else ""}


def flow_04(snap):
    page = snap["setup"]["page"]
    vm = flow_base(snap, "05" if page.get("error") else "04", 4, 10, "stage_agreement", t("f04_title"), t("f04_lead"))
    vm["agree"] = agreement_block(page)
    decline = {"label": t("f04_decline"), "enabled": not vm["busy"], "busy": False, "action": "agreement:decline", "primary": False}
    return _finish_flow(vm, snap, [_back(snap)], [decline, _primary(snap, "agree_continue")])


def _fld(fid, label, value, error="", helper="", kind="text", max_w=520, extra=None):
    f = {"isHead": False, "id": fid, "label": label, "value": value, "error": error, "helper": "" if error else helper,
         "kind": kind, "maxW": max_w}
    f.update(extra or {})
    return f


def flow_06(snap):
    p = snap["setup"]["page"]
    form = [
        _fld("name", t("fld_name"), p["name"]["value"], p["name"]["error"], t("fld_name_help")),
        _fld("age", t("fld_age"), p["age"]["value"], p["age"]["error"], max_w=120),
        _fld("work", t("fld_work"), p["work"]["value"], p["work"]["error"], kind="select",
             extra={"placeholder": t("fld_work_placeholder"), "options": p["work"]["options"]}),
        _fld("email", t("fld_email"), p["email"]["value"], p["email"]["error"], t("fld_email_help")),
        _fld("password", t("fld_password"), p["password"]["value"], p["password"]["error"], kind="password",
             extra={"rules": [t(f"pw_rule{i}") for i in range(3)], "showLabel": t("pw_show"), "hideLabel": t("pw_hide"),
                    "showName": t("pw_show_name"), "hideName": t("pw_hide_name")}),
        _fld("confirm", t("fld_confirm"), p["confirm"]["value"], p["confirm"]["error"], t("fld_confirm_help"), kind="password",
             extra={"showLabel": t("pw_show"), "hideLabel": t("pw_hide"), "showName": t("pw_show_name2"), "hideName": t("pw_hide_name2")}),
    ]
    errors = any(f["error"] for f in form)
    vm = flow_base(snap, "07" if errors else "06", 5, 10, "stage_details", t("f06_title"), t("f06_lead"))
    vm["form"] = form
    # UI refinement 2026-11-17: the same fields, in the same order, in two titled groups; age and work background share a row
    name, age, work, email, password, confirm = form
    vm["sections"] = [{"heading": t("sec_personal"), "rows": [[name], [age, work]]},
                      {"heading": t("sec_account"), "rows": [[email], [password], [confirm]]}]
    vm["formNote"] = t("form_all_required")
    return _finish_flow(vm, snap, [_back(snap)], [_primary(snap, "continue")])


def recovery_error(msg):
    """The app's recovery messages; two are worded as on the canvas (not about consent or privacy)."""
    import re as _re
    from agent.src.app import validation as V

    if not msg:
        return ""
    if msg == V.MSG_ANSWER:
        return t("err_answer_short")
    if _re.match(r"^This question is the same as question \d+\.", msg):
        return t("err_question_same")
    return msg


def flow_08(snap):
    p = snap["setup"]["page"]
    form = []
    for i in range(3):
        form.append({"isHead": True, "label": t("q_heading").format(n=i + 1), "pt": 0 if i == 0 else 8})
        q, a = p["questions"][i], p["answers"][i]
        form.append(_fld(f"q{i}", t("fld_question"), q["value"], recovery_error(q["error"]), t("fld_q3_help") if i == 2 else ""))
        form.append(_fld(f"a{i}", t("fld_answer"), a["value"], recovery_error(a["error"]), t("fld_answer_help")))
    errors = any(f.get("error") for f in form)
    vm = flow_base(snap, "09" if errors else "08", 6, 10, "stage_details", t("f08_title"), t("f08_lead"))
    vm["form"] = form
    # UI refinement 2026-11-17: the same fields in the same order, one titled group per question (as the details step)
    fields = [f for f in form if not f["isHead"]]
    vm["sections"] = [{"heading": t("q_heading").format(n=i + 1), "rows": [[fields[2 * i]], [fields[2 * i + 1]]]} for i in range(3)]
    return _finish_flow(vm, snap, [_back(snap)], [_primary(snap, "continue")])


def flow_10(snap):
    p = snap["setup"]["page"]
    state, d = p["state"], p["draft"]
    screen = {"review": "10", "enroll_failed": "11", "agreement_not_saved": "12", "account_not_saved": "13"}[state]
    vm = flow_base(snap, screen, 7, 10, "stage_details", t("f10_title"))
    if state in ("review", "enroll_failed"):
        editable = not p["busy"]
        vm["review"] = [
            {"t": t("rv_details"), "btn": t("rv_edit"), "action": "review:edit:OB-5", "enabled": editable,
             "rows": [{"k": t("fld_name"), "v": d["full_name"]}, {"k": t("fld_age"), "v": d["age"]},
                      {"k": t("fld_work"), "v": d["work"]}, {"k": t("fld_email"), "v": d["email"]},
                      {"k": t("fld_password"), "v": t("rv_password_value")}]},
            {"t": t("rv_recovery"), "btn": t("rv_edit"), "action": "review:edit:OB-6", "enabled": editable,
             "rows": [{"k": t("rv_question_key").format(n=i + 1), "v": t("rv_question_value").format(question=q)}
                      for i, q in enumerate(d["questions"])]},
            {"t": t("rv_agreement"), "btn": t("rv_read"), "action": "review:edit:OB-4", "enabled": editable,
             "rows": [{"k": t("rv_agreement_key"), "v": t("rv_agreement_value").format(version=d["agreed_version"])}]},
        ]
    left = [_back(snap)] if snap["setup"].get("back") else []
    return _finish_flow(vm, snap, left, [_primary(snap, None)])


def signin_block(snap, page, note_key):
    """OB-8 / RC-2 / SI-F question, result and not-saved views (the app's SigninControl modes and _SigninQuestion views)."""
    from agent.src.app import setup_pages as sp
    from agent.src.platform import autostart

    view, mode = page["view"], page["mode"]
    block = {"check": None, "two": None, "rows": None, "note": ""}
    if view == "question" and mode == "checkbox":
        block["check"] = {"label": t("si_label"), "support": t("si_support"), "state": page.get("state_line", ""),
                          "checked": bool(page.get("checked")), "enabled": bool(page.get("enabled", True)), "action": "signin:toggle"}
        block["note"] = t(note_key) if note_key else ""
    elif view == "question" and mode == "explicit":
        en = page.get("choices_enabled") or [True, True]
        block["two"] = {"text": t("si_explicit"), "buttons": [{"label": t("si_keep"), "action": "signin:choice:0", "enabled": en[0]},
                                                               {"label": t("si_dont"), "action": "signin:choice:1", "enabled": en[1]}]}
        block["note"] = t("si_pick_one")
    elif view == "result":
        short = {autostart.EFFECTIVE_ENABLED: t("si_open_short"), autostart.EFFECTIVE_DISABLED: t("si_dont_short")}
        windows = page.get("last_windows")
        block["rows"] = [{"k": t("si_windows_is"), "v": short.get(windows) or sp.WINDOWS_WORDS.get(windows, "")},
                         {"k": t("si_your_choice"), "v": t("si_open_short") if page.get("submitted") else t("si_dont_short")}]
    elif view == "not_saved":
        block["check"] = {"label": t("si_label"), "support": t("si_support"), "checked": bool(page.get("submitted")), "enabled": False,
                          "state": t("si_answer_open") if page.get("submitted") else t("si_answer_dont"), "action": ""}
    return block


def flow_14(snap):
    page = snap["setup"]["page"]
    view, mode = page["view"], page["mode"]
    screen = {"result": "18", "not_saved": "19"}.get(view) or {"checkbox": "14", "explicit": "15", "off_in_settings": "16"}.get(mode, "17")
    vm = flow_base(snap, screen, 8, 10, "stage_finish", t("si_title"), t("si_lead") if (view == "question" and mode != "explicit") else "",
                   h1s=40, h1l=46)
    if view == "question":
        vm["window"] = {"word": t("si_window_word"), "caption": t("si_window_caption")}
    vm["signin"] = signin_block(snap, page, "si_separate")
    right = [_primary(snap, None)] if page.get("primary_shown") else []
    return _finish_flow(vm, snap, [], right)


def flow_20(snap):
    from . import art

    vm = flow_base(snap, "20", 9, 10, "stage_finish", t("s20_title"), t("s20_lead"))
    vm["symbols"] = [{"kind": "measuring", "word": t("s20_measuring"), "body": t("s20_measuring_b")},
                     {"kind": "paused", "word": t("s20_paused"), "body": t("s20_paused_b")},
                     {"kind": "idle", "word": t("s20_not"), "body": t("s20_not_b")}]

    def split(text):
        for sep in (" — ", ", ", ". "):
            if sep in text:
                head, rest = text.split(sep, 1)
                return {"bold": head + (sep.rstrip() if sep != " — " else ""), "rest": (" — " if sep == " — " else " ") + rest}
        return {"bold": text, "rest": ""}

    steps = [dict(split(t(f"s20_step{i}")), n=str(i)) for i in (1, 2, 3)]
    for s in steps:
        s["rich"] = rich_bold(s["bold"], s["rest"])
    vm["sessions"] = {"steps": steps,
                      "pipRich": rich_bold(t("s20_pip_name"), " " + t("s20_pip")), "pipCells": [list(c) for c in art.cells("idle_a")],
                      "trayCaret": t("s20_tray_caret"), "trayLang": t("s20_tray_lang"), "trayClock": t("s20_tray_clock"), "icon": t("s20_icon"), "reminder": t("s20_reminder")}
    return _finish_flow(vm, snap, [_back(snap)], [_primary(snap, "continue")])


def ready_21(snap):
    page = snap["setup"]["page"]
    if page.get("failed"):
        b = (snap["setup"].get("banners") or [{"title": "", "body": ""}])[0]
        vm = flow_base(snap, "22", 10, 10, "stage_finish", t("s21_title"), t("s21_lead"), h1s=64, h1l=68)
        vm["banners"] = []
        vm.update(stageFill=True, stageBanner={"rich": rich_bold(b["title"], " — " + b["body"]) if b["body"] else rich_bold(b["title"])},
                  icon="flat", tip=t("s21_tip"))
        return _finish_flow(vm, snap, [_back(snap)], [_primary(snap, None)])
    vm = {"qml": "SetupScreen.qml", "screen": "21", "variant": "OB10", "brand": t("brand"), "supportLink": t("tech_support"),
          "title": t("s21_title"), "lead": t("s21_lead"), "tip": t("s21_tip"),
          "footer": _setup_footer(snap, 10, 10, "stage_finish", left=[_back(snap)], right=[_primary(snap, "s21_open")])}
    return _window(vm, t("win_setup"), SETUP_DARK, PAPER)


# --------------------------------------------------------------------------------------------- B5: 53-59
def _lead_banner(snap):
    """RS-8 / RS-8b: the app says what happened in a banner on a centred page; the canvas puts the same words in the stage
    (heading = the banner's title, lead = its body). Later banners (a failed retry) stay banners."""
    bs = list(snap["setup"].get("banners") or [])
    first = bs[0] if bs else {"title": "", "body": ""}
    return first, bs[1:]


def recovery_53(snap):
    first, rest = _lead_banner(snap)
    vm = flow_base(snap, "53", 0, 0, "", first["title"], first["body"])
    vm["banners"] = [b for b in vm["banners"] if b["title"] != first["title"]]
    vm.update(stageFill=True, icon="flat")
    return _finish_flow(vm, snap, [], [_primary(snap, None)])


def blocked_54(snap):
    first, rest = _lead_banner(snap)
    vm = flow_base(snap, "54", 0, 0, "", first["title"], first["body"], h1s=36, h1l=42)
    vm["banners"] = [b for b in vm["banners"] if b["title"] != first["title"]]
    vm.update(stageBg="#8C1D17", icon="alert", contacts={"heading": t("tech_support"), "lead": t("ab_ts_lead"), "gap": t("ab_ts_gap")})
    close = _button(snap["setup"].get("primary"), None, action="setup:primary", primary=False)
    return _finish_flow(vm, snap, [], [close])


def reconsent_55(snap):
    page = snap["setup"]["page"]
    cause = page.get("cause") or "missing"
    failed = any(b["kind"] == "error" for b in snap["setup"].get("banners") or [])
    vm = flow_base(snap, "56" if failed else "55", 1, 2, "stage_agreement", t(f"rc1_h_{cause}"), t(f"rc1_lead_{cause}"))
    vm["agree"] = agreement_block(page)
    not_now = _button(page.get("not_now"), "rc_not_now", action="reconsent:notnow")
    decline = {"label": t("f04_decline"), "enabled": not vm["busy"], "busy": False, "action": "agreement:decline", "primary": False}
    return _finish_flow(vm, snap, [not_now], [decline, _primary(snap, None)])


def reconsent_57(snap):
    page = snap["setup"]["page"]
    cause = page.get("cause") or "missing"
    if page.get("p2_failed"):
        vm = flow_base(snap, "58", 2, 2, "stage_signin_reconsent", t("si_title"), "", h1s=40, h1l=46)
        return _finish_flow(vm, snap, [], [_primary(snap, None)])
    view, mode = page["view"], page["mode"]
    vm = flow_base(snap, "57", 2, 2, "stage_signin_reconsent", t("si_title"),
                   t(f"rc2_lead_{cause}") if view == "question" else "", h1s=40, h1l=46)
    if view == "question":
        vm["window"] = {"word": t("si_window_word"), "caption": t("si_window_caption")}
    vm["signin"] = signin_block(snap, page, "si_settings_note")
    right = [_primary(snap, None)] if page.get("primary_shown") else []
    return _finish_flow(vm, snap, [], right)


def signin_59(snap):
    page = snap["setup"]["page"]
    if page["view"] != "question":
        vm = flow_14(snap)
        vm["footer"]["progress"] = {"step": 0, "total": 0}
        vm["footer"]["stepText"] = vm["footer"]["stageText"] = ""
        return vm
    vm = flow_base(snap, "59", 0, 0, "", t("si_title"), t("sif_lead"), h1s=40, h1l=46)
    vm["window"] = {"word": t("si_window_word"), "caption": t("si_window_caption")}
    en = page.get("choices_enabled") or [True, True]
    vm["signin"] = {"check": None, "two": None, "rows": None, "note": "",
                    "choice": {"question": t("sif_question"), "note": t("si_settings_note"),
                               "buttons": [{"label": t("si_keep"), "action": "signin:choice:0", "enabled": en[0]},
                                           {"label": t("si_dont"), "action": "signin:choice:1", "enabled": en[1]}]}}
    right = [_primary(snap, None)] if page.get("primary_shown") else []
    return _finish_flow(vm, snap, [], right)


SETUP_SCREENS = {"OB-2": setup_02, "OB-3": setup_03, "OB-4": flow_04, "OB-5": flow_06, "OB-6": flow_08, "OB-7": flow_10,
                 "OB-8": flow_14, "OB-9": flow_20, "OB-10": ready_21,
                 "RS-8": recovery_53, "RS-8b": blocked_54, "RC-1": reconsent_55, "RC-2": reconsent_57, "SI-F": signin_59}


# --------------------------------------------------------------------------------------------- the app pages (B3/B4)
# Owner decision 2: only stepped animation, and only at the highest rate whose measured CPU stays within the gate (Step 2:
# 4 or 8 fps). Step 2 measured both; 8 fps passes (MEMORY_REPORT.md).
ANIM_FPS = 8            # Step 2 (2026-11-15): 8 fps measured at mean CPU 1.494 % (limit 2.0) -> the highest rate that passes
STAGES = {"measuring": ("#0E6B0E", "#FFFFFF"), "paused": ("#8A5100", "#FFFFFF"), "idle": ("#EBEBEB", "#1C1C1C"),
          "agreement": ("#B3261E", "#FFFFFF")}
WORD_KEY = {"measuring": "word_measuring", "paused": "word_paused", "idle": "word_not_measuring", "agreement": "word_attention"}
APP_BANNER_KIND = {"info": "info", "warning": "warn", "error": "err", "success": "ok"}


def app_banners(snap):
    out = []
    for i, b in enumerate(snap["app"].get("banners") or []):
        body = copy.preview_swap(copy.banner_rewrites().get(b["body"], b["body"]))
        out.append({"kind": APP_BANNER_KIND.get(b["kind"], "info"),
                    "rich": rich_bold(b["title"], (" — " + body) if body else ""),
                    "title": b["title"], "body": body,
                    "actions": [{"label": a, "action": f"banner:{i}:{j}"} for j, a in enumerate(b["actions"])],
                    "dismiss": f"banner:{i}:dismiss" if b.get("dismissible") else "", "dismissName": t("h_dismiss")})
    return out


def nav_tabs(current):
    return [{"label": t(f"nav_{k}"), "action": f"nav:{k}", "current": k == current} for k in ("home", "settings", "about")]


def home_vm(snap):
    from agent.src.app.home_page import session_line

    from . import art

    h = snap["app"]["home"]
    view = h["view"]
    buttons = h["buttons"]
    active = view == "agreement" and "end" in buttons
    stage, ink = STAGES[view]
    word = t(WORD_KEY[view])
    since = {"measuring": session_line(h["started_at_ms"]), "paused": session_line(h["started_at_ms"]),
             "idle": t("h_no_session"), "agreement": t("h_agree_active_line") if active else t("h_agree_line")}[view]
    lead = {"measuring": t("h_lead_measuring"), "paused": t("h_lead_paused"), "idle": t("h_lead_idle"),
            "agreement": t("h_lead_agreement")}[view]
    label = {"start": "h_start", "pause": "h_pause", "resume": "h_resume", "end": "h_end", "review": "h_review"}
    icon = {"start": "play", "pause": "pause", "resume": "play"}
    order = [k for k in ("start", "pause", "resume", "review", "end") if k in buttons]
    btns = []
    for k in order:
        st = buttons[k]
        btns.append({"label": st["label"] if st.get("busy") else t(label[k]), "action": f"home:{k}", "primary": k != "end",
                     "enabled": bool(st["enabled"]), "busy": bool(st.get("busy")), "icon": icon.get(k, "")})
    pip_open = bool(snap["ui"].get("pip"))
    card = {"measuring": ("pip_measuring_title", "pip_measuring_body", "pip_cant", [("h_pause", "home:pause", True), ("h_recorded_link", "home:recorded", False)]),
            "paused": ("pip_paused_title", "pip_paused_body", "", [("h_resume", "home:resume", True), ("h_end", "home:end", False)]),
            "idle": ("pip_idle_title", "pip_idle_body", "", [("h_start", "home:start", True)]),
            "agreement": ("pip_agree_title", "pip_agree_body", "", [("h_review", "home:review", True)]
                          + ([("h_end", "home:end", False)] if active else []))}[view]
    frames = {"measuring": ("measuring_a", "measuring_b"), "paused": ("paused", ""), "idle": ("idle_a", "idle_b"),
              "agreement": ("agreement", "")}[view]
    banners = app_banners(snap)
    vm = {"qml": "Home.qml", "screen": {"measuring": "24", "paused": "25", "idle": "23", "agreement": "27" if active else "26"}[view]
          + ("-pip" if pip_open else ""),
          "view": view, "active": active, "stage": stage, "ink": ink, "word": word, "since": since, "lead": lead,
          "recordedLink": "" if view == "agreement" else t("h_recorded_link"),
          "tabs": nav_tabs("home"), "quitName": t("nav_quit"), "buttons": btns, "banners": banners,
          "devLine": t("dev_line"),
          "keptLine": t("h_kept") + " · " + t("h_opens").format(value=h["signin_value"]) + " ·",
          "changeLink": h["signin_link"] or t("h_change"),
          "pipOpen": pip_open, "pipName": t("pip_name"), "pipTip": t("pip_tip"), "pipClose": t("pip_close"),
          "pipA": [list(c) for c in art.cells(frames[0])], "pipB": [list(c) for c in art.cells(frames[1])] if frames[1] else [],
          "pipKind": view, "pillText": word, "paperCells": [list(c) for c in art.cells("paper", 7)] if view == "agreement" else [],
          "zedCells": [list(c) for c in art.cells("zed", 4)] if view == "paused" else [],
          "card": {"title": t(card[0]), "body": t(card[1]), "cant": t(card[2]) if card[2] else "",
                   "buttons": [{"label": t(k), "action": a, "primary": pr} for k, a, pr in card[3]]},
          "animFps": ANIM_FPS if view in ("measuring", "paused", "idle") else 0}
    return _window(vm, t("win_app").format(word=word), stage, ink)


# --------------------------------------------------------------------------------------------- side pages (B4: 31-37)
SIDE_LABEL = {"start": "h_start", "pause": "h_pause", "resume": "h_resume", "end": "h_end"}


def _hhmm(started_at_ms):
    import datetime as _dt

    return _dt.datetime.fromtimestamp(started_at_ms / 1000.0).strftime("%H:%M") if started_at_ms else ""


def band_vm(h):
    """The status band on Settings and About: the Home page's state, its start time and its actions (small ghost buttons)."""
    view = h["view"] or "idle"
    stage, ink = STAGES[view]
    since = t("band_since").format(time=_hhmm(h["started_at_ms"])) if view in ("measuring", "paused") and h["started_at_ms"] else ""
    buttons = []
    for k in ("start", "pause", "resume", "end"):
        st = (h.get("buttons") or {}).get(k)
        if st is None or view == "agreement":
            continue
        buttons.append({"label": st["label"] if st.get("busy") else t(SIDE_LABEL[k]), "action": f"side:{k}",
                        "enabled": bool(st["enabled"]), "busy": bool(st.get("busy"))})
    return {"view": view, "stage": stage, "ink": ink, "word": t(WORD_KEY[view]), "sinceShort": since, "buttons": buttons}


def settings_vm(snap):
    s = snap["app"]["settings"]
    facts = s["facts"]
    mode = s["mode"]
    sw = s.get("switch") or {}
    explicit = [{"label": b["label"], "action": f"settings:explicit:{i}", "enabled": bool(b["enabled"]), "busy": bool(b["busy"])}
                for i, b in enumerate(s.get("explicit") or [])]
    return {"title": t("st_title"),
            "signin": {"heading": t("st_signin_h"), "banners": app_banners(snap), "mode": mode,
                       "explicitText": t("si_explicit"), "explicit": explicit, "explicitLine": s.get("state_line", ""),
                       "switchLabel": t("si_label"), "switchLine": sw.get("line", ""), "checked": bool(sw.get("checked")),
                       "switchEnabled": bool(sw.get("enabled")) and not s["busy"],
                       "switchWord": t("st_on") if sw.get("checked") else t("st_off"), "support": t("st_support")},
            "setup": {"heading": t("st_setup_h"), "setupLabel": t("st_setup_label"), "setupValue": t("st_setup_value"),
                      "agreementLabel": t("st_agreement_label"), "accepted": facts["accepted"], "readIt": t("st_read_it")},
            "part": {"heading": t("st_part_h"), "text": t("st_part"), "gaps": [t("st_gap_copies"), t("st_gap_contact")],
                     "withdraw": _side_button(s.get("withdraw"), t("st_withdraw"), "settings:withdraw")},
            "support": {"heading": t("st_support_h"), "text": t("st_support_text"),
                        "button": _side_button(s.get("support"), t("st_support_btn"), "settings:support")}}


def _side_button(state, label, action):
    state = state or {"enabled": True, "busy": False, "label": label}
    return {"label": state["label"] if state.get("busy") else label, "action": action, "enabled": bool(state["enabled"]),
            "busy": bool(state.get("busy"))}


def about_vm(snap):
    from agent.src.app import content_blocks as cb

    facts = snap["app"]["about"]["facts"]
    groups = [{"h": t(f"s03_group{i}"), "items": [t(f"measure{j}") for j in idxs]} for i, (_label, idxs) in enumerate(cb.MEASURE_GROUPS)]
    accepted = t("ab_accepted")
    if not copy.PREVIEW_CANVAS_WORDING:
        accepted = accepted.format(accepted=facts["accepted"], version=facts["version"])
    return {"title": t("ab_title"), "intro": t("ab_intro"), "recordedHeading": t("ab_recorded_h"), "groups": groups,
            "neverHeading": t("never_heading"), "never": [t(f"never{i}") for i in range(len(copy_never()))],
            "agreementHeading": t("ab_agreement_h"), "accepted": accepted, "read": t("ab_read"),
            "questionsHeading": t("ab_questions_h"), "questions": t("ab_questions"), "studyGap": t("ab_gap_study"),
            "tsHeading": t("tech_support"), "tsLead": t("ab_ts_lead"), "tsGap": t("ab_ts_gap")}


def side_vm(snap):
    page = snap["app"]["page"]
    band = band_vm(snap["app"]["band"])
    vm = {"qml": "Side.qml", "screen": page, "page": page, "band": band, "tabs": nav_tabs(page), "devLine": t("dev_line"),
          "token": snap["app"].get("token", 0)}
    if page == "settings":
        vm["settings"] = settings_vm(snap)
    else:
        vm["about"] = about_vm(snap)
    return _window(vm, t("win_app").format(word=band["word"]), band["stage"], band["ink"])


# --------------------------------------------------------------------------------------------- dialogs (B4: 38-46)
def _dialog_kind(d):
    from agent.src.app import home_page as hp
    from agent.src.app import shell as sh
    from agent.src.ui.design import tokens as T

    return {hp.END_TITLE: "d38", sh.QUIT_TITLE: "d39", T.TECH_SUPPORT: "d40", "Study agreement": "d41",
            sh.WITHDRAW_TITLE: "d42", sh.UNINSTALL_TITLE: "d43"}.get(d["title"], "flow")


def dialog_vm(d, snap=None):
    """A dialog the app opened. Title, body and buttons are the app's own (the order is the Tk dialog's left-to-right order);
    the canvas adds a band (38, 39, 42), the Tech Support gap (40) and the agreement document (41)."""
    from agent.src.app.setup_pages import DRAFT_BANNER

    kind = _dialog_kind(d)
    out = {"kind": kind, "winTitle": t("dlg_window_title"), "title": d["title"], "body": d["body"], "safe": d["safe"],
           "boxWidth": {"d41": 620, "d42": 480}.get(kind, 460), "band": "", "bandBg": "", "bandInk": "", "gap": "", "doc": None,
           "buttons": []}
    for text, value, k in d["buttons"]:
        label = t("d38_keep") if (kind == "d38" and value == d["safe"]) else text
        out["buttons"].append({"label": label, "value": value, "primary": k == "primary" and kind != "d42", "danger": k == "primary" and kind == "d42",
                               "safe": value == d["safe"]})
    app_snap = (snap or {}).get("app") or {}
    h = app_snap.get("home") or app_snap.get("band")
    if kind in ("d38", "d39") and h and h.get("view") in ("measuring", "paused") and h.get("started_at_ms"):
        stage, ink = STAGES[h["view"]]
        out.update(band=t("dlg_band_session").format(word=t(WORD_KEY[h["view"]]), time=_hhmm(h["started_at_ms"])), bandBg=stage, bandInk=ink)
    elif kind == "d42":
        out.update(band=t("d42_band"), bandBg=STAGES["agreement"][0], bandInk="#FFFFFF")
    elif kind == "d40":
        out.update(body=t("ab_ts_lead"), gap=t("ab_ts_gap"))
    elif kind == "d41":
        from . import agreement

        out["doc"] = {"draft": rich_bold(DRAFT_BANNER[0] + ".", " " + DRAFT_BANNER[1]), "blocks": agreement.consent_blocks(),
                      "docName": t("f04_doc_name"), "version": t("d41_version")}
    return out


# --------------------------------------------------------------------------------------------- tray menu (B4: 47-50)
TRAY_LABEL = {"Pause": "tray_pause", "Resume": "tray_resume"}


def tray_view(state):
    from agent.src import session_controller as sc

    return {sc.ACTIVE_COLLECTING: "measuring", sc.ACTIVE_PAUSED: "paused", sc.CONSENT_REQUIRED: "agreement"}.get(state, "idle")


def tray_menu_vm(payload, hover=-1):
    """The QML tray menu from what the real tray icon's menu shows now (gx_qt.tray.menu_entries): its items in order, the
    default item in bold, the state band from the session controller."""
    view = tray_view(payload["state"])
    stage, ink = STAGES[view]
    word = t(WORD_KEY[view])
    started = payload.get("started_at_ms")
    if view in ("measuring", "paused") and started:
        line = t("tray_paused_line" if view == "paused" else "tray_since_line").format(time=_hhmm(started))
    else:
        line = {"idle": t("h_no_session"), "agreement": t("h_agree_line")}.get(view, "")
    items, seps = [], 0
    for i, e in enumerate(payload["items"]):
        seps += 1 if e["sep"] else 0
        items.append({"index": i, "sep": e["sep"], "label": t(TRAY_LABEL[e["label"]]) if e["label"] in TRAY_LABEL else e["label"],
                      "bold": e["default"], "enabled": e["enabled"]})
    n = len(items) - seps
    return {"qml": "TrayMenu.qml", "view": view, "band": stage, "bandInk": ink, "word": word, "since": line,
            "name": t("tray_name").format(word=word), "items": items, "hover": hover, "token": payload.get("token", 0),
            "width": 292, "height": 1 + 64 + 8 + 34 * n + 9 * seps + 1}


def build(snap: dict) -> dict:
    if snap.get("mode") == "app" and snap.get("app") and snap["app"].get("page") == "home":
        vm = home_vm(snap)
    elif snap.get("mode") == "app" and snap.get("app") and snap["app"].get("page") in ("settings", "about"):
        vm = side_vm(snap)
    elif snap.get("mode") == "tray":                    # GX_PREVIEW fixtures 47-50 only: the menu as its own window
        vm = tray_menu_vm(snap["tray"], hover=snap["tray"].get("hover", -1))
        vm["tray"] = dict(vm)
        _window(vm, "", "#F9F9F9", "#1C1C1C")
    elif snap.get("mode") == "setup" and snap.get("setup"):
        key = snap["setup"]["key"]
        if key == "OB-1":
            vm = welcome_00(snap) if (snap.get("route") == "R1" and snap["ui"].get("welcome", True)) else flow_01(snap)
        else:
            vm = SETUP_SCREENS.get(key, unsupported)(snap)
    else:
        vm = unsupported(snap)
    vm["dialog"] = None
    if snap.get("dialog"):
        vm["dialog"] = dialog_vm(snap["dialog"], snap)
        vm["titleBg"], vm["titleInk"] = _blend(vm["titleBg"]), _blend(vm["titleInk"])
    vm["highContrast"] = bool(snap.get("ui", {}).get("highContrast"))
    vm["reducedMotion"] = bool(snap.get("ui", {}).get("reducedMotion"))
    return vm


def window_defaults(client=None) -> dict:
    w, h = client or DEFAULT_CLIENT
    return {"width": w, "height": h, "minWidth": MIN_CLIENT[0], "minHeight": MIN_CLIENT[1], "windowColor": "#FFFFFF"}
