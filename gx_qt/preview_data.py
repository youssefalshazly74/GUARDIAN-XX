"""Demo data for GX_PREVIEW. Spike only: the text here stands in for the strings the real LogicPort will take from the app;
QML itself contains no participant-visible text. Sizes are client-area sizes in logical pixels (canvas size minus its drawn frame)."""
from __future__ import annotations

from . import art

DEFAULT_CLIENT = (878, 618)      # canvas 880 x 620
MIN_CLIENT = (638, 478)          # canvas 640 x 480

DEV_LINE = "Development build — not connected to the study server"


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
    """Demo artwork: one block per typed character (spaces widen the previous gap), as [x, width] from the demo text."""
    rnd = _lcg(seed)
    blocks = []
    for ch in text:
        if ch == " ":
            if blocks:
                blocks[-1][1] += 9
            continue
        blocks.append([5 + _js_round(rnd() * 4) * 2, 4 + _js_round(rnd() * 3) * 2])      # [width, gap]
    out, x = [], 0
    for w, gap in blocks:
        out.append([x, w])
        x += w + gap
    return out


def rhythm_bars(seed, o):
    """Demo artwork: the seeded 'one minute of activity' bars as [x percent, width, height]."""
    rnd = _lcg(seed)
    out, x = [], 0.6
    while x < 98.5:
        n = o["bMin"] + int(rnd() * (o["bMax"] - o["bMin"] + 1))
        i = 0
        while i < n and x < 98.5:
            out.append([round(x, 2), o["w"], _js_round(o["hMin"] + rnd() * (o["hMax"] - o["hMin"]))])
            x += o["sMin"] + rnd() * (o["sMax"] - o["sMin"])
            i += 1
        x += o["gMin"] + rnd() * (o["gMax"] - o["gMin"])
    return out


SCREENS: dict[str, dict] = {




    "48": {
        "qml": "TrayMenu.qml", "popup": True, "client": (292, 296), "title": "GuardianX menu", "title_bg": "#F9F9F9", "title_ink": "#1C1C1C",
        "vm": {
            "word": "Measuring", "since": "Session open since 09:12", "band": "#0E6B0E", "bandInk": "#FFFFFF", "barHeights": [18.75, 24, 15],
            "items": [
                {"label": "Open GuardianX", "bold": True, "sep": False, "hover": False},
                {"label": "Pause measuring", "bold": False, "sep": False, "hover": True},
                {"label": "End session", "bold": False, "sep": False, "hover": False},
                {"sep": True},
                {"label": "Settings", "bold": False, "sep": False, "hover": False},
                {"sep": True},
                {"label": "Uninstall GuardianX…", "bold": False, "sep": False, "hover": False},
                {"label": "Quit GuardianX", "bold": False, "sep": False, "hover": False},
            ],
        },
    },
}


def build(screen: str, client: tuple[int, int] | None = None) -> tuple[str, dict, dict]:
    """Returns (qml file, vm for the port, window info) for a screen id."""
    spec = SCREENS[screen]
    w, h = client or spec.get("client", DEFAULT_CLIENT)
    vm = dict(spec["vm"])
    vm.update(width=w, height=h, minWidth=(w if spec.get("popup") else MIN_CLIENT[0]), minHeight=(h if spec.get("popup") else MIN_CLIENT[1]),
              windowColor="#FFFFFF", windowTitle=spec["title"], popup=bool(spec.get("popup")), screenId=screen)
    info = {"title_bg": spec["title_bg"], "title_ink": spec["title_ink"], "client": (w, h)}
    return spec["qml"], vm, info


