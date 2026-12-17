"""The production engine setup (gx_qt.engine): bundle-only URLs, one context object, no outside configuration, frozen refusal.
Every URL test uses engine.create_engine(), the same function the app uses, and a local TCP listener that counts connections."""
import inspect
import os
import socket
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlComponent

from gx_qt import engine, preview, preview_data
from gx_qt.port import PreviewPort

from .conftest import pump

PROBE = b"""
import QtQuick
Item {
    id: root
    property int imageStatus: -1
    property int xhrStatus: -1
    property bool xhrDone: false
    property string loaderStatus: ""
    Image { id: img; source: gx.vm.imageUrl; asynchronous: true; onStatusChanged: root.imageStatus = status }
    Loader { id: ld; source: gx.vm.qmlUrl; onStatusChanged: root.loaderStatus = String(status) }
    Component.onCompleted: {
        if (gx.vm.xhrUrl !== "") {
            var x = new XMLHttpRequest();
            x.onreadystatechange = function () { if (x.readyState === 4) { root.xhrStatus = x.status; root.xhrDone = true } };
            x.open("GET", gx.vm.xhrUrl);
            x.send();
        }
        if (gx.vm.openUrl !== "") Qt.openUrlExternally(gx.vm.openUrl)
    }
}
"""


class Listener:
    """A TCP listener on 127.0.0.1 that only counts connections (it never answers)."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.connections = 0
        self._stop = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        self.sock.settimeout(0.2)
        while not self._stop:
            try:
                c, _ = self.sock.accept()
                self.connections += 1
                c.close()
            except OSError:
                continue

    def close(self):
        self._stop = True
        self.sock.close()


def make_probe(qapp, **vm):
    base = dict(imageUrl="", qmlUrl="", xhrUrl="", openUrl="")
    base.update(vm)
    port = PreviewPort("Home.qml", base)
    eng = engine.create_engine(port)
    comp = QQmlComponent(eng)
    comp.setData(PROBE, QUrl.fromLocalFile(str(engine.QML_DIR / "Probe.qml")))
    eng._probe_comp = comp                                        # the component must outlive the object it created
    obj = comp.create()
    assert obj is not None, comp.errorString()
    eng._probe_obj = obj
    pump(qapp, 1500)
    return eng, obj


@pytest.fixture
def listener():
    lst = Listener()
    yield lst
    lst.close()


@pytest.mark.parametrize("scheme", ["http", "https", "ftp"])
def test_image_and_xhr_to_a_non_bundled_scheme_open_no_connection(qapp, listener, scheme):
    url = f"{scheme}://127.0.0.1:{listener.port}/a.png"
    before = len(engine.blocked_requests)
    eng, obj = make_probe(qapp, imageUrl=url, xhrUrl=url)
    assert listener.connections == 0
    assert obj.property("imageStatus") != 1                      # never Image.Ready
    assert obj.property("xhrStatus") in (-1, 0)                   # no HTTP status was ever obtained
    assert len(engine.blocked_requests) > before                  # and the refusal was recorded
    del obj, eng


def test_a_file_outside_the_bundle_cannot_be_loaded_as_image_or_qml(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage

    outside_png = tmp_path / "outside.png"
    img = QImage(4, 4, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    assert img.save(str(outside_png))
    outside_qml = tmp_path / "Outside.qml"
    outside_qml.write_text("import QtQuick\nItem { width: 5 }\n", encoding="utf-8")
    eng, obj = make_probe(qapp, imageUrl=QUrl.fromLocalFile(str(outside_png)).toString(), qmlUrl=QUrl.fromLocalFile(str(outside_qml)).toString())
    assert obj.property("imageStatus") != 1
    assert obj.property("loaderStatus") != "1"                    # Loader.Ready is 1
    del obj, eng


def test_url_rules():
    from PySide6.QtCore import QUrl

    assert engine.url_allowed(QUrl.fromLocalFile(str(engine.QML_DIR / "Home.qml")))
    assert engine.url_allowed(QUrl("qrc:/qml/Home.qml"))
    assert not engine.url_allowed(QUrl("http://127.0.0.1/x"))
    assert not engine.url_allowed(QUrl("https://example.invalid/x"))
    assert not engine.url_allowed(QUrl("ftp://example.invalid/x"))
    assert not engine.url_allowed(QUrl("data:text/plain,hello"))
    assert not engine.url_allowed(QUrl.fromLocalFile(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "win.ini")))
    assert not engine.url_allowed(QUrl.fromLocalFile(str(engine.QML_DIR.parent.parent / "agent" / "src" / "main.py")))
    assert not engine.url_allowed(QUrl.fromLocalFile(str(engine.QML_DIR / ".." / ".." / "agent")))      # traversal out of the bundle


def test_openUrlExternally_is_refused_and_starts_nothing(qapp, listener):
    """QML resolves the URL through the engine first: the interceptor already turns a non-bundled URL into an empty one, so
    Qt.openUrlExternally gets nothing to open. The registered handlers are the second line (a handler call is refused too)."""
    from PySide6.QtGui import QDesktopServices

    before = len(engine.blocked_requests)
    eng, obj = make_probe(qapp, openUrl=f"http://127.0.0.1:{listener.port}/open")
    pump(qapp, 300)
    assert listener.connections == 0
    assert any(r in ("interceptor:http", "openUrlExternally:http") for r in engine.blocked_requests[before:])
    before = len(engine.blocked_requests)
    assert QDesktopServices.openUrl(QUrl(f"http://127.0.0.1:{listener.port}/direct"))        # handled by our refusing handler ...
    assert engine.blocked_requests[before:] == ["openUrlExternally:http"]                  # ... which only records the refusal
    assert QDesktopServices.openUrl(QUrl.fromLocalFile(str(engine.QML_DIR / "Home.qml")))
    pump(qapp, 200)
    assert listener.connections == 0
    del obj, eng


def test_qml_sees_exactly_one_context_object(qapp):
    port = PreviewPort("Home.qml", {})
    eng = engine.create_engine(port)
    ctx = eng.rootContext()
    assert ctx.contextProperty("gx") is port
    for name in ("app", "backend", "logic", "shell", "store", "tk", "window", "python", "os", "sys", "engine", "controller"):
        assert ctx.contextProperty(name) is None, name
    src = inspect.getsource(engine)
    assert src.count("setContextProperty(") == 1                 # the single registration is the one in create_engine
    assert "qmlRegisterType" not in src and "qmlRegisterSingleton" not in src


def test_the_port_refuses_unknown_actions(qapp):
    port = PreviewPort("Home.qml", {})
    port.act("rm -rf")
    port.act("primary")
    assert port.rejected_actions == ["rm -rf"] and port.driver.accepted == ["primary"]


def test_every_preview_screen_loads_through_the_production_engine_without_a_qml_warning(qapp):
    from gx_qt import fixtures, vm as vmmod
    from gx_qt.port import LogicPort, PreviewDriver

    cases = []
    for fx in sorted(fixtures.FIXTURES):                      # the build's screens: production builders, both sizes
        for client in ((878, 618), (638, 478)):
            snap = fixtures.snapshot_for(fx)
            snap["ui"]["reducedMotion"] = True
            cases.append((f"{fx}@{client}", LogicPort(PreviewDriver(), vmmod.build(snap)), client))
    for screen in sorted(set(preview_data.SCREENS) - set(fixtures.FIXTURES)):     # spike proof screens not rebuilt yet
        qml, vm, info = preview_data.build(screen)
        vm["reducedMotion"] = True
        cases.append((screen, PreviewPort(qml, vm), info["client"]))
    for name, port, client in cases:
        engine.qml_warnings.clear()
        port.window_defaults = {"width": client[0], "height": client[1], "minWidth": 300, "minHeight": 200}
        eng = engine.create_engine(port)
        roots = engine.load_main(eng)
        assert roots, f"{name}: Main.qml did not load"
        pump(qapp, 300)
        assert engine.qml_warnings == [], f"{name}: {engine.qml_warnings}"
        del roots, eng


def test_environment_from_outside_is_not_honoured(monkeypatch):
    for name in ("QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QML2_IMPORT_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_DEBUG_PLUGINS", "QML_DISABLE_DISK_CACHE", "QT_QUICK_BACKEND", "QSG_RHI_BACKEND"):
        monkeypatch.setenv(name, "x")
    removed = engine.sanitise_environment(preview=False)
    assert {"QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QML2_IMPORT_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_DEBUG_PLUGINS", "QT_QUICK_BACKEND", "QSG_RHI_BACKEND"} <= set(removed)
    assert not any(k.startswith(("QT_", "QML", "QSG_")) for k in os.environ if k != "QML_DISABLE_DISK_CACHE")
    assert os.environ["QML_DISABLE_DISK_CACHE"] == "1"           # reset by the program, not taken from outside
    monkeypatch.setenv("QT_QUICK_BACKEND", "rhi")
    monkeypatch.setenv("QT_SCALE_FACTOR", "0.5")
    monkeypatch.setenv("QT_PLUGIN_PATH", "x")
    engine.sanitise_environment(preview=True)
    # preview keeps only the allow-list, and (owner decision 2, 2026-11-15) never a renderer choice
    assert os.environ.get("QT_SCALE_FACTOR") == "0.5" and "QT_PLUGIN_PATH" not in os.environ and "QT_QUICK_BACKEND" not in os.environ
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")


def test_qt_never_receives_the_command_line(qapp):
    from PySide6.QtCore import QCoreApplication

    assert not any(a.startswith("-") for a in QCoreApplication.arguments())
    assert "QGuiApplication([])" in inspect.getsource(engine.create_application)


def test_preview_is_refused_in_a_frozen_build(monkeypatch):
    monkeypatch.setenv("GX_PREVIEW", "24")
    monkeypatch.setattr("sys.frozen", True, raising=False)
    with pytest.raises(preview.PreviewRefused):
        preview.refuse_if_not_allowed()
    with pytest.raises(preview.PreviewRefused):
        preview.main(["--grab", "x.png"])


def test_a_frozen_build_keeps_no_qt_variable_even_with_gx_preview_set(monkeypatch):
    """create_application() in a packaged build: GX_PREVIEW does not open the preview allow-list (QT_QPA_PLATFORM etc.)."""
    import sys

    monkeypatch.setenv("GX_PREVIEW", "24")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr("sys.frozen", True, raising=False)
    src = inspect.getsource(engine.create_application)
    assert 'not getattr(sys, "frozen", False)' in src
    preview_flag = bool(__import__("os").environ.get("GX_PREVIEW")) and not getattr(sys, "frozen", False)
    removed = engine.sanitise_environment(preview=preview_flag)
    assert "QT_QPA_PLATFORM" in removed and "QT_QPA_PLATFORM" not in __import__("os").environ


def test_preview_needs_the_variable(monkeypatch):
    monkeypatch.delenv("GX_PREVIEW", raising=False)
    monkeypatch.delattr("sys.frozen", raising=False)
    with pytest.raises(preview.PreviewRefused):
        preview.refuse_if_not_allowed()


def test_the_program_sets_the_software_renderer_itself(qapp):
    # Owner decision 2 (2026-11-15): Qt Quick runs with the software renderer, set by the program, never the default one.
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

    assert QQuickWindow.sceneGraphBackend() == "software"
    from gx_qt import fixtures, vm as vmmod
    from gx_qt.port import LogicPort, PreviewDriver

    eng = engine.create_engine(LogicPort(PreviewDriver(), vmmod.build(fixtures.snapshot_for("24"))))
    roots = engine.load_main(eng)
    win = roots[0]
    win.setProperty("visible", True)
    pump(qapp, 300)
    assert win.rendererInterface().graphicsApi() == QSGRendererInterface.GraphicsApi.Software
    win.setProperty("visible", False)


def test_no_continuous_animation_in_any_qml_file():
    # Owner decision 2: only stepped animation (a Timer-driven clock). Qt Quick animation types run every frame.
    import re

    for f in sorted(engine.QML_DIR.glob("*.qml")):
        text = f.read_text(encoding="utf-8")
        found = re.findall(r"\b(NumberAnimation|ColorAnimation|PropertyAnimation|SequentialAnimation|ParallelAnimation|"
                           r"RotationAnimation|SmoothedAnimation|SpringAnimation|AnimatedSprite|AnimatedImage|Behavior)\b", text)
        assert not found, f"{f.name}: {sorted(set(found))}"
