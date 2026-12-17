"""The port: the only object QML can reach (engine.create_engine registers it as `gx`).

It holds the view model (`vm`, a map of plain values built in Python), the URL of the screen file named by the view model, and
a few slots. Every slot hands the request to a *driver*:

* the real driver (`gx_qt.driver.ShellDriver`) posts the existing handler to the Tk thread, where the old Tk control ran it;
* the preview driver (`PreviewDriver`, GX_PREVIEW only) records the request and changes nothing.

Unknown action names are refused by the driver and recorded; they are never forwarded. Nothing here decides anything about the
study. Field values (passwords and recovery answers included) are passed straight to the driver and are never logged or stored
here.
"""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QFont

from .engine import QML_DIR


_FONTS: dict = {}


class LogicPort(QObject):
    vmChanged = Signal()
    trayChanged = Signal()

    def __init__(self, driver, vm: dict | None = None, parent=None):
        super().__init__(parent)
        self._driver = driver
        self._vm: dict = dict(vm or {})
        self._screen_url = QUrl()
        self._update_url()
        self.rejected_actions: list[str] = []          # names only (never arguments)
        self._tray: dict = {}                          # the tray menu (canvas 47-50) while it is open
        self._tray_geom: dict = {"x": 0, "y": 0}
        self._tray_open = False

    # ------------------------------------------------------------------ view model (main thread)
    @Property("QVariantMap", notify=vmChanged)
    def vm(self):
        return self._vm

    @Property(QUrl, notify=vmChanged)
    def screenUrl(self):
        return self._screen_url

    @Property("QVariantMap", constant=True)
    def windowDefaults(self):
        """The window's opening and minimum client size (set once, never re-applied: the participant may resize)."""
        from .vm import window_defaults

        return getattr(self, "window_defaults", None) or window_defaults()

    def _update_url(self):
        qml = self._vm.get("qml") or ""
        self._screen_url = QUrl.fromLocalFile(str(QML_DIR / qml)) if qml else QUrl()

    @Slot("QVariantMap")
    def publish(self, vm):
        """Replaces the view model (called on the main thread; the real driver reaches it through a queued signal)."""
        vm = dict(vm)
        if vm == self._vm:
            return
        self._vm = vm
        self._update_url()
        self.vmChanged.emit()

    # ------------------------------------------------------------------ the tray menu (main thread)
    @Property("QVariantMap", notify=trayChanged)
    def trayVm(self):
        return self._tray

    @Property("QVariantMap", notify=trayChanged)
    def trayGeom(self):
        return self._tray_geom

    @Property(bool, notify=trayChanged)
    def trayOpen(self):
        return self._tray_open

    def show_tray(self, vm, geom):
        self._tray, self._tray_geom, self._tray_open = dict(vm), dict(geom), True
        self.trayChanged.emit()

    @Slot(int)
    def trayChoose(self, index: int):
        """The participant chose item `index` of the open tray menu: the tray icon runs that item's own action."""
        if not self._tray_open:
            return
        vm = self._tray
        self._tray_open = False
        self.trayChanged.emit()
        choose = getattr(self._driver, "tray_choose", None)
        if choose is not None:
            choose(vm.get("hwnd", 0), vm.get("token", 0), int(index))

    @Slot()
    def trayDismiss(self):
        if self._tray_open:
            self._tray_open = False
            self.trayChanged.emit()

    # ------------------------------------------------------------------ requests from QML
    @Slot(str)
    def act(self, name: str):
        self._forward(name, None)

    @Slot(str, "QVariant")
    def actArg(self, name: str, arg):
        self._forward(name, arg)

    def _forward(self, name, arg):
        if not self._driver.accepts(name):
            self.rejected_actions.append(name)
            return
        self._driver.act(name, arg)

    @Slot(str, str)
    def setField(self, name: str, value: str):
        if not self._driver.accepts_field(name):
            self.rejected_actions.append(f"field:{name}")
            return
        self._driver.set_field(name, value)

    @Slot(float, int, float, result=QFont)
    def font(self, size: float, weight: int, letter_spacing: float = 0.0):
        """The text font for a CSS size in px. Qt lays text out at a whole pixel size (14.667 px is laid out as 15 px, 2.3 %
        wider than Chromium, which re-wraps paragraphs); a fractional size is therefore drawn at the nearest whole size with
        its advances scaled back by percentage letter spacing, which reproduces Chromium's widths (FIXLOG 8)."""
        key = (round(size, 3), int(weight), round(letter_spacing, 3))
        cached = _FONTS.get(key)
        if cached is not None:
            return cached
        f = QFont("Segoe UI Variable")
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        f.setWeight(QFont.Weight(int(weight)))
        f.setVariableAxis(QFont.Tag("wght"), float(weight))
        f.setVariableAxis(QFont.Tag("opsz"), float(min(36.0, max(5.0, size))))
        px = max(1, round(size))
        f.setPixelSize(px)
        if abs(px - size) > 0.001:
            f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, size / px * 100.0)
        elif letter_spacing:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, letter_spacing)
        _FONTS[key] = f
        return f

    @Slot(float, result=QFont)
    def richFont(self, size: float):
        """The font for rich text with a semibold lead-in: like font(), but without a fixed weight axis, so the span's
        font-weight can select the weight."""
        key = ("rich", round(size, 3))
        cached = _FONTS.get(key)
        if cached is not None:
            return cached
        f = QFont("Segoe UI Variable")
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        f.setVariableAxis(QFont.Tag("opsz"), float(min(36.0, max(5.0, size))))
        px = max(1, round(size))
        f.setPixelSize(px)
        if abs(px - size) > 0.001:
            f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, size / px * 100.0)
        _FONTS[key] = f
        return f

    @Slot(str, result="QVariantList")
    def passwordChecks(self, password: str):
        """The live checklist (owner decision Q16): the app's own V.password_checks, called directly; the value stays in memory."""
        from agent.src.app import validation as V

        return [bool(x) for x in V.password_checks(password or "")]


class PreviewDriver:
    """GX_PREVIEW only: accepts the screen's action names and records them; changes nothing."""

    def __init__(self, allowed=None):
        self.allowed = None if allowed is None else frozenset(allowed)
        self.accepted: list[str] = []
        self.fields: dict[str, int] = {}               # field name -> length only

    def accepts(self, name):
        return isinstance(name, str) and (self.allowed is None or name in self.allowed or name.split(":", 1)[0] + ":*" in self.allowed)

    def accepts_field(self, name):
        return isinstance(name, str) and len(name) < 64

    def act(self, name, arg):
        self.accepted.append(name)

    def set_field(self, name, value):
        self.fields[name] = len(value or "")

    def tray_choose(self, hwnd, token, index):
        self.accepted.append(f"tray:{index}")


def PreviewPort(screen_file: str, vm: dict, parent=None, allowed=None):  # noqa: N802 - the spike's name, kept for its callers
    """A LogicPort with the preview driver and a fixed view model naming `screen_file`."""
    vm = dict(vm)
    vm.setdefault("qml", screen_file)
    driver = PreviewDriver(allowed if allowed is not None else PREVIEW_ACTIONS)
    port = LogicPort(driver, vm, parent)
    port.driver = driver
    return port


# The spike's action names, still used by the proof screens' preview tests.
PREVIEW_ACTIONS = frozenset({"pipToggle", "dialogKeep", "dialogConfirm", "menuItem", "primary", "back", "noop"})
ALLOWED_ACTIONS = PREVIEW_ACTIONS
