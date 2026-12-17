"""Static policy for the QML files: no participant-visible text literal, nothing that can reach the network or run code from a string."""
import re
from pathlib import Path

QML = sorted((Path(__file__).resolve().parents[1] / "qml").glob("*.qml"))

TEXT_PROPS = re.compile(r'\b(text|title|placeholderText|windowTitle|subtitle|label|Accessible\.name|Accessible\.description|ToolTip\.text)\s*:\s*(.*)')
STRING_LITERAL = re.compile(r'"([^"\\]*(?:\\.[^"\\]*)*)"')
BANNED = {
    "XMLHttpRequest": "network from QML",
    "Qt.openUrlExternally": "starts a browser or file handler",
    "Qt.include": "runs code loaded at run time",
    "Qt.createQmlObject": "compiles QML from a string",
    "WebSocket": "network from QML",
    "import QtNetwork": "network module",
    "import QtWebEngine": "browser engine",
    "import QtWebView": "browser engine",
    "Qt.labs.platform": "native dialogs and handlers outside the port",
}


def test_there_are_qml_files():
    assert len(QML) >= 10


def test_no_participant_visible_text_literal_in_qml():
    """Every visible string must come from the port (gx.vm...), so no `text: "..."` with letters in any QML file."""
    offenders = []
    for path in QML:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            for m in TEXT_PROPS.finditer(code):
                expr = re.split(r";|\}|\s[A-Za-z][\w.]*\s*:", m.group(2))[0]          # only this property's own expression
                for lit in STRING_LITERAL.findall(expr):
                    if re.search(r"[A-Za-z]", lit):
                        offenders.append(f"{path.name}:{n}: {lit!r}")
    assert offenders == []


def test_qml_contains_no_network_or_code_loading_constructs():
    offenders = []
    for path in QML:
        text = path.read_text(encoding="utf-8")
        for needle, why in BANNED.items():
            if needle in text:
                offenders.append(f"{path.name}: {needle} ({why})")
        for m in re.finditer(r'source\s*:\s*"([a-z]+:)', text):
            offenders.append(f"{path.name}: a source URL with a scheme: {m.group(1)}")
    assert offenders == []


def test_the_only_global_qml_may_use_is_gx():
    """No QML file refers to another injected global by a name the port does not provide."""
    allowed_globals = {"gx", "Theme", "Art"}
    suspects = re.compile(r"\b(backend|logic|shell|store|tk|python|app|controller)\.[a-zA-Z]")
    for path in QML:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            for m in suspects.finditer(code):
                if m.group(1) not in allowed_globals and not re.search(r"\bid:\s*" + m.group(1), "\n".join(path.read_text(encoding="utf-8").splitlines())):
                    raise AssertionError(f"{path.name}:{n}: {m.group(0)}")
