"""The state seam (Option B, seam 3): reads what the real shell and its pages show, on the Tk thread, into plain data.

Nothing here decides anything: it reads attributes (`shell.mode`, `flow.key`, `flow.busy`, `page.primary_button` ...) and the
records the Dialog and Banner seams keep. The result is a plain dict (strings, numbers, booleans, lists, dicts) that the pure
view-model builders in `gx_qt.vm` turn into what QML draws. Values typed by the participant are never copied in here.
"""
from __future__ import annotations

from .seams import PortBanner, PortDialog


def _text_of(label):
    try:
        return str(label.cget("text"))
    except Exception:  # noqa: BLE001 - a destroyed widget
        return ""


def button_state(button):
    if button is None:
        return None
    busy_text = getattr(button, "_busy_text", None)
    return {"label": busy_text or getattr(button, "_text", ""), "enabled": bool(button.enabled), "busy": busy_text is not None}


def _shown(widget, stop):
    """True when the widget and every ancestor up to `stop` is managed by a geometry manager (packed/gridded/placed)."""
    w = widget
    try:
        while w is not None and w is not stop:
            if not w.winfo_exists() or w.winfo_manager() == "":
                return False
            w = w.master
    except Exception:  # noqa: BLE001
        return False
    return True


def walk(widget):
    """Every descendant of a Tk widget, depth first, in creation order."""
    for child in list(getattr(widget, "children", {}).values()):
        yield child
        yield from walk(child)


def shown_banners(widget):
    return [w for w in walk(widget) if isinstance(w, PortBanner) and _shown(w, widget)]


def banners_in(widget):
    out = []
    for w in shown_banners(widget):
        out.append({"kind": w.gx["kind"], "title": w.gx["title"], "body": w.gx["body"],
                    "actions": [a[0] for a in w.gx["actions"]], "dismissible": w.gx["dismissible"], "ref": id(w)})
    return out


def find_banner(widget, ref):
    for w in walk(widget):
        if isinstance(w, PortBanner) and id(w) == ref:
            return w
    return None


def dialog_state():
    d = PortDialog.current()
    if d is None:
        return None
    g = d.gx
    return {"title": g["title"], "body": g["body"], "buttons": [list(b) for b in g["buttons"]], "safe": g["safe"],
            "width": g["width"], "ref": id(d)}


def read(shell, ui: dict) -> dict:
    """The snapshot of what the shell shows now. Tk thread only."""
    snap = {"mode": shell.mode, "route": shell.route, "page": shell.page, "hidden": bool(shell.hidden),
            "exited": bool(shell.exited), "dialog": dialog_state(), "ui": dict(ui)}
    flow = shell.flow
    if shell.mode == "setup" and flow is not None and flow.page is not None:
        page = flow.page
        footer = getattr(page, "footer", None)
        snap["setup"] = {
            "key": flow.key, "busy": bool(flow.busy), "review_return": bool(flow.review_return),
            "meta": _text_of(footer.meta) if footer is not None else "",
            "primary": button_state(getattr(page, "primary_button", None)),
            "back": button_state(getattr(page, "back_button", None)),
            "banners": banners_in(page),
            "entry_banner": getattr(page, "entry_banner", None),
            "token": id(page),                      # a new page object = the QML fields take their values again
            "page": read_page(flow.key, page, flow),
        }
    if shell.mode == "app" and shell.app_host is not None and shell.page in getattr(shell, "app_pages", {}):
        page = shell.app_pages[shell.page]
        snap["app"] = {"page": shell.page, "banners": banners_in(page), "token": id(page)}
        if shell.page == "home":
            snap["app"]["home"] = read_home(page, shell)
        else:
            home = shell.app_pages.get("home")
            snap["app"]["band"] = read_home(home, shell) if home is not None else {
                "view": shell._session_state(), "started_at_ms": None, "busy": None, "buttons": {}, "signin_value": "",
                "signin_link": "", "notice": None}
            if shell.page == "settings":
                snap["app"]["settings"] = read_settings(page, shell)
            elif shell.page == "about":
                snap["app"]["about"] = read_about(page, shell)
    return snap


_FACTS: dict = {}       # id(page) -> facts read once per page object (the page reads them once, when it is built)


def _page_facts(page, shell):
    """The agreement date and version the page computed when it was built (the same calls, read once per page object)."""
    key = id(page)
    if key not in _FACTS:
        from agent.src import consent_gate
        from agent.src.app.settings_page import accepted_text

        try:
            version = shell.store.get_client_state(consent_gate.CONSENT_VERSION_KEY) or consent_gate.CONSENT_VERSION
        except Exception:  # noqa: BLE001 - as AboutPage: an unreadable fact falls back to the build's version
            version = consent_gate.CONSENT_VERSION
        _FACTS.clear()
        _FACTS[key] = {"accepted": accepted_text(shell.store), "version": str(version)}
    return _FACTS[key]


def read_settings(page, shell):
    """SettingsPage: the sign-in section as the page last rendered it (banners, explicit buttons or the check box and its state
    line), the busy flag and the page's buttons."""
    from agent.src.app.settings_page import CANT_TELL, OFF_IN_SETTINGS
    from agent.src.ui.design.widgets import Button, Checkbox

    out = {"busy": bool(page.busy), "windows": page.windows, "facts": _page_facts(page, shell),
           "withdraw": button_state(page.withdraw_button), "support": button_state(page.support_button),
           "mode": "none", "explicit": [], "switch": None}
    if page.checkbox is not None and page.checkbox.winfo_exists():
        out["mode"] = "switch"
        out["switch"] = {"checked": bool(page.checkbox.checked), "enabled": bool(page.checkbox._enabled),
                         "line": _text_of(page.state_line) if page.state_line is not None else ""}
    elif page.windows not in (OFF_IN_SETTINGS, CANT_TELL) and page.controls:
        out["mode"] = "explicit"
        out["explicit"] = [button_state(b) for b in page.controls if isinstance(b, Button) and not isinstance(b, Checkbox)]
        out["state_line"] = _text_of(page.state_line) if page.state_line is not None else ""
    return out


def read_about(page, shell):
    return {"facts": _page_facts(page, shell)}




def read_home(page, shell):
    """HomePage: the confirmed view, the session's start time, the action buttons it built (and their busy words), the
    sign-in row's value and link (the app's ROW texts)."""
    return {"view": page.view_state or "idle", "started_at_ms": page.started_at_ms, "busy": page.busy,
            "buttons": {key: button_state(b) for key, b in page.buttons.items()},
            "signin_value": _text_of(page.signin_value), "signin_link": getattr(page.signin_link, "_text", ""),
            "notice": page.notice_id}


_RECONSENT_CAUSES = ("install_changed", "version_changed", "missing")


def _field(f):
    return {"value": f.get(), "error": getattr(f, "error", "") or ""}


def read_page(key, page, flow):
    """What a setup page shows beyond its buttons and banners. Values the participant typed are read only so the window can
    show them again when the page is (re)built (they stay in memory, like the Tk variables they come from)."""
    from agent.src.app import validation as V

    if key in ("OB-4", "RC-1"):
        box = getattr(page, "agree_box", None)
        err = getattr(page, "agree_error", None)
        version = getattr(page, "version_label", None)
        out = {"checked": bool(box.checked) if box is not None else False, "error": _text_of(err) if err is not None else "",
               "version": _text_of(version) if version is not None else "", "enabled": bool(box._enabled) if box is not None else True}
        if key == "RC-1":
            out["cause"] = flow.reconsent_cause if flow.reconsent_cause in _RECONSENT_CAUSES else "missing"
            out["not_now"] = button_state(getattr(page, "not_now", None))
        return out
    if key == "OB-5":
        out = {name: _field(getattr(page, name)) for name in ("name", "age", "email", "password", "confirm")}
        out["work"] = {"value": page.work.value(), "error": page.work.error or "",
                       "options": [{"id": i, "label": lab} for i, lab in page.work.options]}
        return out
    if key == "OB-6":
        return {"questions": [_field(q) for q in page.questions], "answers": [_field(a) for a in page.answers]}
    if key in ("OB-8", "RC-2", "SI-F"):
        control = page.control
        out = {"view": page.view, "mode": control.mode if control is not None else "",
               "windows": page.windows, "submitted": page.submitted,
               "last_windows": page.last.windows_state if page.last is not None else None,
               "primary_shown": page.primary_button is not None and page.primary_button.winfo_manager() != "",
               "entry_banner": page.entry_banner}
        if control is not None and control.checkbox is not None:
            out["checked"] = bool(control.checkbox.checked)
            out["initial"] = bool(control.initial)
            out["state_line"] = _text_of(control.state_line)
            out["enabled"] = bool(control.checkbox._enabled)
        if control is not None:
            out["choices_enabled"] = [bool(b.enabled) for b in control.choice_buttons]
        if key == "RC-2":
            out["cause"] = flow.reconsent_cause if flow.reconsent_cause in _RECONSENT_CAUSES else "missing"
            out["p2_failed"] = bool(getattr(page, "p2_failed", False))
        return out
    if key in ("OB-9", "OB-10"):
        return {"entry_banner": page.entry_banner, "failed": bool(getattr(page, "failed", False))}
    if key == "OB-7":
        d = flow.ctl.draft
        return {"state": page.state, "busy": bool(flow.busy),
                "draft": {"full_name": d.full_name, "age": d.age, "work": V.work_background_label(d.work_field),
                          "email": d.email, "questions": list(d.questions), "agreed_version": d.agreed_version}}
    return {}
