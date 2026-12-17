# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir spec file for GuardianX (Decisions 6, 15).

Bundles:
- agent/src/main.py entry point (noconsole GUI)
- shared/feature_spec.yaml canonical feature schema
- agent/installer/icon.ico the old window's multi-resolution icon (the UXD-2 mark; the old Tk window still uses it)
- agent/installer/guardianx_app.ico the program's own icon since 2026-11-17 (the redesign's app icon; owner request: the new
  logo on the desktop shortcut). Embedded in GuardianX.exe, which the Start-menu and desktop shortcuts point at
- gx_qt/qml the Qt/QML window's screens, as files (so the signed program-file manifest covers each one)

Explicitly EXCLUDES:
- .env files containing local secrets or tokens
- test directories and pytest infrastructure
"""

import os
from pathlib import Path

# Spec directory is agent/installer
SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parents[1]

block_cipher = None

datas = [
    (str(REPO_ROOT / "shared" / "feature_spec.yaml"), "shared"),
    (str(SPEC_DIR / "icon.ico"), "agent/installer"),
    # The Qt/QML window (gx_qt, owner directive 2026-11-15): the screens ship as plain files, never compiled into resources, so
    # the program-file manifest (N5) hashes and signs every one and a modified screen is refused like a modified module.
    (str(REPO_ROOT / "gx_qt" / "qml"), "gx_qt/qml"),
]
_sync_cfg = REPO_ROOT / "n8n" / "n8n_upload_config.json"
if _sync_cfg.is_file():
    datas.append((str(_sync_cfg), "agent/sync"))

# PHASE_LOG packaging risk 8: the distribution is built from an explicit
# allow-list, and the build asserts afterwards that .env, .git and __pycache__
# are absent. .env is not merely untidy here -- it holds a live SESSION_SECRET
# and PII_ENCRYPTION_KEY, and an installer that carries it hands both to every
# participant. Asserting at build time is the only check that cannot be
# forgotten later, because the build fails instead of shipping.
FORBIDDEN_IN_BUNDLE = (".env", ".env.example", ".git", "__pycache__")


# Raises if any path component is a file or directory that must never ship.
# Takes the path and a label for the message; returns nothing.
def assert_not_forbidden(path_value, label):
    parts = Path(str(path_value)).parts
    for part in parts:
        if part in FORBIDDEN_IN_BUNDLE:
            raise SystemExit(
                f"refusing to build: {label} {path_value!r} contains {part!r}, "
                "which must never enter the installer"
            )


for _src, _dest in datas:
    assert_not_forbidden(_src, "data source")
    assert_not_forbidden(_dest, "data destination")

hidden_imports = [
    "pystray",
    "pynput",
    "pynput.keyboard",
    "pynput.mouse",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageTk",
    "yaml",
    "psutil",
    "ctypes",
    "ssl",
    "urllib.request",
    "agent.src.sync.upload_client",
]
# The Qt/QML window (GX_UI=new; main.py imports it lazily). Only the modules it uses; the preview, its fixtures and the Qt tests
# are development tools and never ship.
GX_QT_MODULES = ["gx_qt", "gx_qt.agreement", "gx_qt.app", "gx_qt.art", "gx_qt.copy", "gx_qt.driver", "gx_qt.engine", "gx_qt.port",
                 "gx_qt.seams", "gx_qt.snapshot", "gx_qt.tray", "gx_qt.vm", "gx_qt.win32", "gx_qt.winsettings"]
QT_USED = ["shiboken6", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"]
hidden_imports += GX_QT_MODULES + QT_USED
# N14 / Policy P14 ("only the modules the software uses"): every other PySide6 module, and the gx_qt development tools.
QT_UNUSED = ["PySide6." + m for m in (
    "QtWidgets", "QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "QtWebChannel", "QtWebSockets", "QtWebView",
    "QtMultimedia", "QtMultimediaWidgets", "QtPdf", "QtPdfWidgets", "QtSql", "QtTest", "QtDesigner", "QtHelp", "QtOpenGLWidgets",
    "QtPrintSupport", "QtSvg", "QtSvgWidgets", "QtXml", "QtConcurrent", "QtDBus", "QtQuickWidgets", "QtQuick3D", "QtBluetooth",
    "QtNfc", "QtPositioning", "QtSensors", "QtSerialPort", "QtSerialBus", "QtStateMachine", "QtTextToSpeech", "Qt3DCore",
    "Qt3DRender", "Qt3DInput", "Qt3DLogic", "Qt3DAnimation", "Qt3DExtras", "QtCharts", "QtDataVisualization", "QtScxml",
    "QtRemoteObjects", "QtUiTools", "QtNetworkAuth", "QtSpatialAudio", "QtHttpServer", "QtGraphs", "QtGraphsWidgets",
    "QtLocation", "QtVirtualKeyboard", "QtQuickControls2", "QtQuickTest", "QtAxContainer", "QtCanvasPainter")]
GX_QT_DEV_ONLY = ["gx_qt.preview", "gx_qt.preview_data", "gx_qt.fixtures", "gx_qt.tests", "numpy", "scipy"]

a = Analysis(
    [str(REPO_ROOT / "agent" / "src" / "main.py")],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter.test",
        "unittest",
        "pytest",
        "_pytest",
        "agent.tests",
        # The retired Phase 2 wizard (STAGE_LOG 4.4: retained for tests, unreachable). main.py's two lazy forwarders
        # would make PyInstaller bundle it, with the only HKCU Run writers outside enrollment_controller. r6.14.
        "agent.src.ui.onboarding",
        # HTTPS telemetry sync enabled (agent/src/sync/upload_client.py): ssl/_ssl and libssl-3 are included.
    ] + QT_UNUSED + GX_QT_DEV_ONLY,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# The Qt/QML window: PyInstaller's PySide6 hook collects more than the window uses. Dropped from the resolved file lists:
# Qt's TLS plugins and libssl (no network, P14/P16; package_check's `tls` rule), the QML debugger plugins, Quick Controls,
# Dialogs, Templates, Layouts, Labs, the software OpenGL library (the window runs Qt Quick's own software renderer, owner
# decision 2), and the Qt libraries and QML modules a frozen run of the window never loaded (spike section 7: QuickNativeStyle,
# QuickParticles, QuickEffects, Test, QuickTest, Sql, QuickShapesDesignHelpers, QmlCore, QmlNetwork, QuickTimeline,
# QuickTimelineBlendTrees; the QML modules QtTest, QtNetwork, QtCore). The frozen smoke test runs the window from the result.
_QT_DROP_FILES = (
    "qopensslbackend", "qschannelbackend", "qcertonlybackend", "qmldbg_", "opengl32sw", "Qt6Widgets", "Qt6Svg",
    "Qt6QuickControls2", "Qt6QuickDialogs", "Qt6QuickTemplates2", "Qt6QuickLayouts", "Qt6QuickVectorImage", "Qt6Labs",
    "Qt6QmlDesignSupport", "Qt6QmlLocalStorage", "Qt6QmlXmlListModel",
    "Qt6QuickNativeStyle", "Qt6QuickParticles", "Qt6QuickEffects", "Qt6Test", "Qt6QuickTest", "Qt6Sql",
    "Qt6QuickShapesDesignHelpers", "Qt6QmlCore", "Qt6QmlNetwork", "Qt6QuickTimeline", "Qt6QuickTimelineBlendTrees",
    "qsvg", "qgif", "qicns", "qico", "qjpeg", "qtga", "qtiff", "qwbmp", "qwebp", "qpdf", "qsvgicon", "qtuiotouchplugin",
    "qnetworklistmanager", "qdirect2d", "qminimal", "qoffscreen", "qtvkbstyles",
)
_QT_DROP_QML = (
    "qml/QtQuick/Controls", "qml/QtQuick/NativeStyle", "qml/QtQuick/Dialogs", "qml/QtQuick/Templates", "qml/QtQuick/Layouts",
    "qml/QtQuick/LocalStorage", "qml/QtQuick/tooling", "qml/QtQuick/Particles", "qml/QtQuick/Effects", "qml/QtQuick/Timeline",
    "qml/QtQuick/VectorImage", "qml/QtQuick/Pdf", "qml/Qt/labs", "qml/QtQml/XmlListModel", "qml/QtQml/DesignSupport",
    "qml/QtTest", "qml/QtNetwork", "qml/QtCore", "qml/QtQml/StateMachine",
)


def _qt_unused(name):
    n = str(name).replace(chr(92), "/")
    return any(k in n for k in _QT_DROP_FILES) or any(k in n for k in _QT_DROP_QML)


a.binaries = [b for b in a.binaries if not _qt_unused(b[0]) and not _qt_unused(b[1])]
a.datas = [d for d in a.datas if not _qt_unused(d[0]) and not _qt_unused(d[1])]

# The same assertion again, this time against what PyInstaller actually resolved
# rather than what was asked for. Analysis pulls in files of its own, so the
# allow-list above is a statement of intent and this is the check on the result.
for _entry in a.datas:
    assert_not_forbidden(_entry[0], "collected data file")

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GuardianX",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,      # N14 / Policy P14 (2026-10-21): "Executable packers SHALL NOT be used."
    console=False,  # Windowed GUI application (pythonw equivalent)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(SPEC_DIR / "guardianx_app.ico"),     # the redesign's app icon (owner request 2026-11-17); icon.ico stays for the old window
    version=str(SPEC_DIR / "version_info.txt"),     # PD-3: 0.3.0-rc.1 -> 0.3.0.1 (installer.iss has the mapping)
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,      # N14 / Policy P14 (2026-10-21): "Executable packers SHALL NOT be used."
    upx_exclude=[],
    name="GuardianX",
)
