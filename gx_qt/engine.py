"""The ONE place a QML engine is configured. Production and preview both go through here.

What this module guarantees (each point has a test in gx_qt/tests):

* QML is loaded only from files inside the app (the QML folder, the assets folder and Qt's own import folder) or from qrc.
  Every other URL scheme, and every file outside those folders, is refused twice: by a URL interceptor (before the load)
  and by a network-access factory (a request that still reaches the engine's network manager is redirected to a dead
  qrc path, so no socket is opened).
* QML sees exactly one object, `gx` (the port). No other context property is registered.
* Configuration that can come from outside the program (QT_* / QML* environment variables, command-line flags such as
  -platform or -qmljsdebugger) is not honoured: the environment is cleaned before Qt starts and argv is never given to Qt.
  Only a preview run may keep a short allow-list of display variables.
* Qt.openUrlExternally cannot start a browser or a file handler: the common schemes are handled by a function that refuses.
* The QML disk cache is off (it would write .qmlc files outside the signed program folder).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
QML_DIR = PACKAGE_DIR / "qml"
ASSET_DIR = PACKAGE_DIR / "assets"

# Variables a preview run (GX_PREVIEW) may keep; a normal run keeps none of them.
PREVIEW_ENV_ALLOW = ("QT_ENABLE_HIGHDPI_SCALING", "QT_SCALE_FACTOR", "QT_QPA_PLATFORM")    # never a renderer choice (decision 2)
ENV_PREFIXES = ("QT_", "QML", "QSG_", "QTWEBENGINE", "QT3D")
OPEN_EXTERNALLY_SCHEMES = ("http", "https", "ftp", "ftps", "file", "mailto", "ms-settings", "ssh", "telnet", "tel", "sms", "data", "javascript", "gopher")

qml_warnings: list[str] = []               # every QML warning/error text (a screen that failed to load shows up here)
blocked_requests: list[str] = []          # every refused URL, as text (tests read it; never contains participant data)


def sanitise_environment(preview: bool = False) -> list[str]:
    """Removes outside configuration of Qt/QML from this process's environment. Returns the names that were removed."""
    removed = []
    for name in list(os.environ):
        up = name.upper()
        if up.startswith(ENV_PREFIXES):
            if preview and name in PREVIEW_ENV_ALLOW:
                continue
            removed.append(name)
            del os.environ[name]
    os.environ["QML_DISABLE_DISK_CACHE"] = "1"
    return removed


def _allowed_roots():
    from PySide6.QtCore import QLibraryInfo

    roots = [QML_DIR.resolve(), ASSET_DIR.resolve(), Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)).resolve()]
    return roots


def url_allowed(url) -> bool:
    """True for qrc: and for file: URLs that point inside the QML folder, the assets folder or Qt's own QML import folder."""
    scheme = url.scheme().lower()
    if scheme == "qrc":
        return True
    if scheme != "file":
        return False
    try:
        target = Path(url.toLocalFile()).resolve()
    except (OSError, ValueError):
        return False
    return any(target == root or root in target.parents for root in _allowed_roots())


APP_ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)


def app_icon():
    """The program's icon (the redesign's app icon, the same frames as agent/installer/guardianx_app.ico) from the PNG files that
    ship with the screens (gx_qt/qml/appicon, covered by the signed manifest). PNG is built into Qt; no image plugin is needed."""
    from PySide6.QtGui import QIcon

    icon = QIcon()
    for n in APP_ICON_SIZES:
        icon.addFile(str(QML_DIR / "appicon" / f"app-icon-{n}.png"))
    return icon


def create_application():
    """A QGuiApplication without command-line input, with the engine-wide defaults set. Call once, before create_engine()."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QDesktopServices, QGuiApplication
    from PySide6.QtQuick import QQuickWindow

    preview = bool(os.environ.get("GX_PREVIEW")) and not getattr(sys, "frozen", False)     # never in a packaged build
    sanitise_environment(preview=preview)
    kind = {"native": QQuickWindow.TextRenderType.NativeTextRendering, "qt": QQuickWindow.TextRenderType.QtTextRendering,
            "curve": QQuickWindow.TextRenderType.CurveTextRendering}[os.environ.get("GX_TEXT_RENDER", "native") if preview else "native"]
    QQuickWindow.setTextRenderType(kind)                                                  # preview may try the others; production uses native
    # Owner decision 2 (2026-11-15): Qt Quick always uses the software renderer, set here by the program itself (never the default
    # Direct3D renderer, which costs about 115 MB more; spike_qt/SPIKE_REPORT.md section 6). Environment variables cannot change it:
    # QT_QUICK_BACKEND / QSG_RHI_BACKEND are removed above, and this call wins over them anyway.
    from PySide6.QtQuick import QSGRendererInterface
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    if preview:                                                                          # console.log and Qt messages reach stderr in preview only
        from PySide6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(lambda mode, ctx, msg: print("Qt:", msg, file=sys.stderr))
    existing = QGuiApplication.instance()
    if existing is not None:                                                             # one application per process (tests reuse it)
        return existing
    app = QGuiApplication([])                                                            # NEVER sys.argv: Qt would read -platform etc.
    QCoreApplication.setApplicationName("GuardianX")
    QCoreApplication.setOrganizationName("GuardianX")
    app.setWindowIcon(app_icon())                                                        # title bar and taskbar: the program's icon

    from PySide6.QtCore import QObject, QUrl, Slot

    class _Refuse(QObject):
        @Slot(QUrl)
        def refuse(self, url):
            blocked_requests.append(f"openUrlExternally:{url.scheme()}")

    app._gx_url_refuser = _Refuse(app)                                                   # keep alive; parented to the application
    for scheme in OPEN_EXTERNALLY_SCHEMES:
        QDesktopServices.setUrlHandler(scheme, app._gx_url_refuser, "refuse")
    return app


def create_engine(port):
    """The QML engine, configured as described at the top of this module. Takes the port object; returns the engine (not yet loaded)."""
    from PySide6.QtCore import QUrl
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
    from PySide6.QtQml import QQmlAbstractUrlInterceptor, QQmlApplicationEngine, QQmlNetworkAccessManagerFactory

    class BundleOnlyInterceptor(QQmlAbstractUrlInterceptor):
        def intercept(self, url, data_type):
            if url_allowed(url):
                return url
            blocked_requests.append(f"interceptor:{url.scheme()}")
            return QUrl()                                                                # an empty URL cannot be loaded

    class DeadEndNetwork(QNetworkAccessManager):
        def createRequest(self, op, request, outgoing_data=None):
            if not url_allowed(request.url()):
                blocked_requests.append(f"network:{request.url().scheme()}")
                request = QNetworkRequest(QUrl("qrc:/gx/blocked-by-policy"))              # a qrc path that does not exist: no socket
            return super().createRequest(op, request, outgoing_data)

    class Factory(QQmlNetworkAccessManagerFactory):
        def create(self, parent):
            return DeadEndNetwork(parent)

    engine = QQmlApplicationEngine()
    engine._gx_interceptor = BundleOnlyInterceptor()      # keep references alive as long as the engine
    engine._gx_factory = Factory()
    engine.addUrlInterceptor(engine._gx_interceptor)
    engine.setNetworkAccessManagerFactory(engine._gx_factory)
    engine.rootContext().setContextProperty("gx", port)    # the ONLY object QML can see

    def _warn(warnings):
        for w in warnings:
            qml_warnings.append(w.toString())
            if os.environ.get("GX_PREVIEW"):
                print("QML:", w.toString(), file=sys.stderr)

    engine._gx_warn = _warn
    engine.warnings.connect(_warn)
    return engine


def load_main(engine, name: str = "Main.qml"):
    from PySide6.QtCore import QUrl

    engine.load(QUrl.fromLocalFile(str(QML_DIR / name)))
    return engine.rootObjects()
