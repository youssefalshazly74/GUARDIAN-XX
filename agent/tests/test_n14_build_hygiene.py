"""Project tests: build and development-stack hygiene (security remediation 2026-10-21; finding N14; Policy
P14 "Builds SHALL include only the modules the software uses. Executable packers SHALL NOT be used." and P08
"Development credentials SHALL be unique to development. Development databases SHALL listen on the local host
only.").

Source-level only. The packaged result (no _ssl.pyd / libssl-3.dll in the manifest, no UPX sections in the PE)
is checked on the built artifact by the build verification, not here.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = (ROOT / "agent" / "installer" / "guardianx.spec").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
SRC = ROOT / "agent" / "src"


def test_no_executable_packer():
    assert "upx=True" not in SPEC
    assert len(re.findall(r"^\s*upx=False,", SPEC, flags=re.M)) == 2


def test_tls_is_excluded_from_the_bundle():
    excludes = SPEC.split("excludes=[", 1)[1].split("]", 1)[0]
    assert '"ssl"' in excludes and '"_ssl"' in excludes


def test_the_agent_imports_no_network_or_tls_library():
    banned = {"ssl", "_ssl", "http", "urllib", "requests", "smtplib", "ftplib", "xmlrpc", "asyncio", "email"}
    found = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module.split(".")[0]]
            found += [f"{path.relative_to(ROOT).as_posix()}: {n}" for n in names if n in banned]
    assert found == []


def test_the_development_database_listens_on_localhost_only():
    ports = re.findall(r'^\s*-\s*"([^"]+)"', COMPOSE.split("ports:", 1)[1].split("volumes:", 1)[0], flags=re.M)
    assert ports == ["127.0.0.1:5432:5432"]


def test_no_database_password_literal_is_committed():
    line = next(l for l in COMPOSE.splitlines() if "POSTGRES_PASSWORD:" in l and not l.strip().startswith("#"))
    value = line.split("POSTGRES_PASSWORD:", 1)[1].strip()
    assert value.startswith("${POSTGRES_PASSWORD:?"), "the password must come from the environment, never a literal"
    assert "devpassword" not in COMPOSE
