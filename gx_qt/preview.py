"""GX_PREVIEW: show one screen with demo data, no logic. Never available in a packaged (frozen) build.

    set GX_PREVIEW=48
    python -m gx_qt.preview [--size 878x618 | --maximized] [--grab out.png] [--delay 700]

--grab writes the window's client area exactly as Qt rendered it, checks that the image has the expected pixel size
(client size x device pixel ratio) and exits non-zero otherwise. Nothing is ever resized to fit.
"""
from __future__ import annotations

import json
import os
import sys

from . import engine


class PreviewRefused(RuntimeError):
    """Raised when preview mode is requested where it must not run."""


def refuse_if_not_allowed() -> str:
    """Returns the requested screen id, or raises PreviewRefused (frozen build, or GX_PREVIEW not set)."""
    if getattr(sys, "frozen", False):
        raise PreviewRefused("GX_PREVIEW is refused in a packaged build")
    screen = os.environ.get("GX_PREVIEW", "").strip()
    if not screen:
        raise PreviewRefused("GX_PREVIEW is not set")
    return screen


def _arg(argv, name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


def text_items(win):
    """Every visible text item of the window, as {text, x, y, w, h} in logical window coordinates (preview tooling only)."""
    out = []

    def visit(item):
        if not item.isVisible() or item.opacity() <= 0:
            return
        if item.inherits("QQuickText"):
            txt = item.property("text") or ""
            if txt:
                p = item.mapToScene(item.boundingRect().topLeft())
                out.append({"text": txt, "x": p.x(), "y": p.y(), "w": item.width(), "h": item.height()})
        for child in item.childItems():
            visit(child)

    visit(win.contentItem())
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    screen = refuse_if_not_allowed()
    from PySide6.QtCore import QSize, QTimer

    from . import preview_data, win32
    from .port import PreviewPort

    size = _arg(argv, "--size")
    client = tuple(int(v) for v in size.lower().split("x")) if size else None
    grab = _arg(argv, "--grab")
    delay = int(_arg(argv, "--delay", "700"))

    app = engine.create_application()
    from . import fixtures, vm as vmmod
    from .port import LogicPort, PreviewDriver

    if os.environ.get("GX_PREVIEW_CANVAS_WORDING") == "1":   # fidelity "layout check" only; preview is refused when frozen
        from . import copy as gxcopy

        gxcopy.PREVIEW_CANVAS_WORDING = True
    if screen in fixtures.FIXTURES:                      # the production builders, fed with a fixture snapshot
        snap = fixtures.snapshot_for(screen)
        snap["ui"]["reducedMotion"] = "--motion" not in argv
        vm = vmmod.build(snap)
        w, h = client or vmmod.DEFAULT_CLIENT
        if vm.get("qml") == "TrayMenu.qml":             # the tray menu is its own small window (the canvas crops [role=menu])
            w, h = vm["width"], vm["height"]
        info = {"title_bg": vm["titleBg"], "title_ink": vm["titleInk"], "client": (w, h)}
        port = LogicPort(PreviewDriver(), vm)
    else:                                                # the spike's proof screens (replaced batch by batch)
        qml_file, vm, info = preview_data.build(screen, client)
        vm["reducedMotion"] = "--motion" not in argv
        port = PreviewPort(qml_file, vm)
        w, h = info["client"]
    port.window_defaults = {"width": w, "height": h, "minWidth": min(w, vmmod.MIN_CLIENT[0]), "minHeight": min(h, vmmod.MIN_CLIENT[1])}
    eng = engine.create_engine(port)
    roots = engine.load_main(eng)
    if not roots:
        print("QML failed to load", file=sys.stderr)
        return 2
    win = roots[0]
    win.setProperty("visible", True)
    if "--maximized" in argv:                           # a real maximized window: Windows decides the client size
        win.showMaximized()
        app.processEvents()
    try:
        win32.set_caption(int(win.winId()), info["title_bg"], info["title_ink"])
    except Exception as exc:  # noqa: BLE001 - cosmetic only
        print("title bar colour not applied:", exc, file=sys.stderr)
    dump = _arg(argv, "--dump-text")
    result = {"code": 0}

    def size_to_menu():
        """The tray menu's height follows its content (a wrapped band line): the preview window takes the menu's height."""
        from PySide6.QtCore import QObject

        menus = win.findChildren(QObject, "trayMenuRoot")      # the screen's menu (and the empty one of the unused tray popup)
        if menus:
            h = round(max(m.property("implicitHeight") for m in menus))
            win.setProperty("minimumHeight", h)
            win.setProperty("height", h)
            info["client"] = (info["client"][0], h)

    def do_grab():
        if vm.get("qml") == "TrayMenu.qml":
            size_to_menu()
            app.processEvents()
        if "--maximized" in argv:
            info["client"] = (win.width(), win.height())
        img = win.grabWindow()
        dpr = win.devicePixelRatio()
        w, h = info["client"]
        expect = QSize(round(w * dpr), round(h * dpr))
        meta = {"screen": screen, "client": [w, h], "dpr": dpr, "image": [img.width(), img.height()], "expected": [expect.width(), expect.height()]}
        if engine.qml_warnings:
            print("QML WARNINGS PRESENT: the screen is not trustworthy", file=sys.stderr)
            result["code"] = 4
        if img.size() != expect:
            print("WRONG SIZE", json.dumps(meta), file=sys.stderr)
            result["code"] = 3
        else:
            img.save(grab)
            with open(grab + ".json", "w", encoding="utf-8") as fh:
                json.dump(meta, fh)
            if dump:
                with open(dump, "w", encoding="utf-8") as fh:
                    json.dump(text_items(win), fh, ensure_ascii=False)
            print("grabbed", json.dumps(meta))
        app.exit(0)                                     # quit() would ask the window, which refuses closes (Main.qml)

    if grab:
        QTimer.singleShot(delay, do_grab)
    app.exec()
    return result["code"]


if __name__ == "__main__":
    sys.exit(main())
