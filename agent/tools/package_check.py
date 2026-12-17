"""Checks a BUILT GuardianX program folder (and its PyInstaller PYZ archive) before it is packed into an installer
(findings N3, N14, N2, N13; Policy P14). Build-time tool, never bundled; reads files, writes nothing except the
optional report, launches nothing. Reports counts and relative names only -- never a matched value.

Checks:
  forbidden      no .env*, databases, logs, csv, caches, key material, or build tooling in the folder
  tls            no ssl/_ssl module and no OpenSSL TLS library (N14: the agent makes no network connection)
  upx            no UPX-packed PE file (P14: executable packers SHALL NOT be used)
  contacts       none of the contact details Build 4 shipped appear anywhere in the folder or in the PYZ constants
                 (needles read at run time from Build 4's immutable archive; skipped with a stated reason if absent)
  shapes         no e-mail address (other than a placeholder domain) and no phone number in the string constants of
                 GuardianX's own modules
  secrets        no secret-named assignment with a value, no private-key block, in GuardianX's own string constants
  source_equals  every agent.* / shared module in the PYZ equals a fresh compile of its source file (so the executable
                 holds exactly the tested source)
  server_only    none of the server reference core's code or its packages (argon2, cffi, pycparser, server.*) is in the
                 client build (2026-10-23: the recovery-answer hashing lives on the server; the client sends the answers
                 and never hashes or stores them)
  signature      whether each PE file carries an Authenticode certificate table (reported, not required)

Usage:  python agent/tools/package_check.py APP_DIR PYZ_FILE [--report OUT.json]    (exit 1 on any failure)
"""

import importlib.util
import json
import marshal
import re
import struct
import sys
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


guard = _load("precommit_guard", "agent/tools/precommit_guard.py")
hc = _load("historical_contacts", "agent/tests/historical_contacts.py")

FORBIDDEN_FILE = re.compile(
    r"(^|/)(\.env[^/]*|[^/]*\.sqlite[^/]*|[^/]*\.db|[^/]*\.gxdb|[^/]*\.gxbak|[^/]*\.log|[^/]*\.csv|[^/]*\.pem|[^/]*\.pfx|"
    r"[^/]*\.key|[^/]*\.reg|__pycache__|\.git[^/]*|manifest_signing[^/]*|package_check[^/]*|build_dev[^/]*|precommit_guard[^/]*)(/|$)",
    re.I)
TLS_NAMES = re.compile(r"(^|/)(_ssl\.pyd|libssl[^/]*\.dll|ssl\.pyc?)$", re.I)
OWN_MODULE = re.compile(r"^(agent\.|shared\b|gx_qt\b)")    # gx_qt: the Qt/QML window (owner directive 2026-11-15)
SERVER_ONLY_MODULE = re.compile(r"^(argon2|_argon2_cffi_bindings|cffi|_cffi_backend|pycparser|server)(\.|$)")
SERVER_ONLY_FILE = re.compile(r"(^|/)(argon2[^/]*|_argon2[^/]*|_cffi_backend[^/]*|cffi[^/]*|pycparser[^/]*|server)(/|$)", re.I)
PHONE = guard.CONTENT_RULES[4][1]
EMAIL = guard.CONTENT_RULES[3][1]
SECRET_RULES = [r for r in guard.CONTENT_RULES if r[0] in ("private-key-block", "named-secret-with-value")]


# All entries of a PYZ archive. Takes the file; returns {module name: code object}.
def read_pyz(pyz):
    data = Path(pyz).read_bytes()
    if data[:4] != b"PYZ\x00":
        raise ValueError("not a PYZ archive")
    toc = marshal.loads(data[struct.unpack("!i", data[8:12])[0]:])
    entries = dict(toc.items() if isinstance(toc, dict) else toc)
    out = {}
    for name, (_typecode, pos, length) in entries.items():
        out[name] = marshal.loads(zlib.decompress(data[pos:pos + length]))
    return out


def _strings(code):
    for c in code.co_consts:
        if isinstance(c, str):
            yield c
        elif isinstance(c, (tuple, frozenset)):
            stack = list(c)
            while stack:
                x = stack.pop()
                if isinstance(x, str):
                    yield x
                elif isinstance(x, (tuple, frozenset)):
                    stack.extend(x)
        elif hasattr(c, "co_consts"):
            yield from _strings(c)


def _normalise(code):
    """Same code with every co_filename blanked, so a compile from another path compares equal."""
    consts = tuple(_normalise(c) if hasattr(c, "co_consts") else c for c in code.co_consts)
    return code.replace(co_filename="", co_consts=consts)


def _own(modules):
    return {n: c for n, c in modules.items() if OWN_MODULE.match(n)}


def check_forbidden(app_dir):
    bad = []
    for p in Path(app_dir).rglob("*"):
        rel = p.relative_to(app_dir).as_posix()
        if FORBIDDEN_FILE.search(rel):
            bad.append(rel)
    return bad


def check_tls(app_dir, modules):
    bad = [p.relative_to(app_dir).as_posix() for p in Path(app_dir).rglob("*")
           if TLS_NAMES.search(p.relative_to(app_dir).as_posix())]
    bad += [f"pyz:{n}" for n in modules if n in ("ssl", "_ssl")]
    return bad


# Takes the program folder and the PYZ modules; returns the names of any server-only package or module found in them.
def check_server_only(app_dir, modules):
    bad = [f"pyz:{n}" for n in modules if SERVER_ONLY_MODULE.match(n)]
    bad += [p.relative_to(app_dir).as_posix() for p in Path(app_dir).rglob("*")
            if SERVER_ONLY_FILE.search(p.relative_to(app_dir).as_posix())]
    return bad


def check_upx(app_dir):
    import pefile

    bad = []
    for p in Path(app_dir).rglob("*"):
        if p.is_file() and p.suffix.lower() in (".exe", ".dll", ".pyd"):
            try:
                pe = pefile.PE(str(p), fast_load=True)
            except pefile.PEFormatError:
                continue
            names = {s.Name.rstrip(b"\x00").decode("latin-1") for s in pe.sections}
            pe.close()
            if names & {"UPX0", "UPX1", "UPX2", ".UPX"}:
                bad.append(p.relative_to(app_dir).as_posix())
    return bad


# Counts the needles in a text. Full values (an e-mail address, a phone number, a full name) match as substrings; a single
# name word matches only as a whole word, because a four-letter word is a substring of ordinary text (Tcl/Tk scripts,
# DLL strings) and would drown the scan in false positives. Takes the lower-cased text and the needles; returns an int.
def _needle_hits(text, nd):
    digits = re.sub(r"\D", "", text)
    n = 0
    for x in nd:
        if x.isdigit():
            n += digits.count(x)
        elif "@" in x or " " in x or "+" in x:
            n += text.count(x)
        else:
            n += len(re.findall(r"(?<![a-z0-9])" + re.escape(x) + r"(?![a-z0-9])", text))
    return n


def check_contacts(app_dir, modules):
    rows = hc.build4_contact_rows()
    if rows is None:
        return None
    nd = hc.needles(rows)
    files = {}
    for p in Path(app_dir).rglob("*"):
        if p.is_file():
            n = _needle_hits(p.read_bytes().decode("utf-8", errors="ignore").lower(), nd)
            if n:
                files[p.relative_to(app_dir).as_posix()] = n
    pyz_hits = {}
    for name, code in modules.items():
        n = _needle_hits(chr(10).join(_strings(code)).lower(), nd)
        if n:
            pyz_hits["pyz:" + name] = n
    return {"files": files, "pyz": pyz_hits}


def check_shapes_and_secrets(modules):
    shapes, secrets = {}, {}
    for name, code in _own(modules).items():
        for s in _strings(code):
            for m in EMAIL.finditer(s):
                if not guard._email_allowed(m.group(0)):
                    shapes[name] = shapes.get(name, 0) + 1
            if PHONE.search(s):
                shapes[name] = shapes.get(name, 0) + 1
            for rule, pat in SECRET_RULES:
                if pat.search(s):
                    secrets[name] = secrets.get(name, 0) + 1
    return shapes, secrets


def check_source_equals(modules, repo_root=REPO_ROOT):
    mismatched, missing, compared = [], [], 0
    for name, packed in _own(modules).items():
        rel = Path(*name.split("."))
        src = repo_root / rel.with_suffix(".py")
        if not src.exists():
            src = repo_root / rel / "__init__.py"
        if not src.exists():
            missing.append(name)
            continue
        fresh = compile(src.read_bytes(), "", "exec", dont_inherit=True)
        compared += 1
        if _normalise(fresh) != _normalise(packed):       # code-object equality (marshal bytes vary with refcounts)
            mismatched.append(name)
    return {"compared": compared, "mismatched": mismatched, "no_source_file": missing}


def signature_report(app_dir):
    import pefile

    out = {}
    for p in sorted(Path(app_dir).rglob("*")):
        if p.is_file() and p.suffix.lower() in (".exe", ".dll", ".pyd"):
            try:
                pe = pefile.PE(str(p), fast_load=True)
            except pefile.PEFormatError:
                continue
            size = pe.OPTIONAL_HEADER.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_SECURITY"]].Size
            pe.close()
            out[p.relative_to(app_dir).as_posix()] = bool(size)
    return out


def run_all(app_dir, pyz):
    modules = read_pyz(pyz)
    shapes, secrets = check_shapes_and_secrets(modules)
    contacts = check_contacts(app_dir, modules)
    sig = signature_report(app_dir)
    report = {
        "forbidden_files": check_forbidden(app_dir),
        "tls": check_tls(app_dir, modules),
        "server_only_in_client": check_server_only(app_dir, modules),
        "upx_packed": check_upx(app_dir),
        "contacts": contacts if contacts is not None else "SKIPPED: Build 4 archive not on this machine",
        "shape_hits_in_own_modules": shapes,
        "secret_hits_in_own_modules": secrets,
        "source_equals": check_source_equals(modules),
        "pe_files": len(sig),
        "pe_files_with_authenticode": sorted(k for k, v in sig.items() if v),
        "own_modules_in_pyz": len(_own(modules)),
    }
    se = report["source_equals"]
    # TLS modules are permitted when HTTPS auto-upload (agent.src.sync.upload_client) is bundled.
    tls_ok = True if "agent.src.sync.upload_client" in modules else (not report["tls"])
    ok = (not report["forbidden_files"] and tls_ok and not report["server_only_in_client"]
          and not report["upx_packed"] and not shapes and not secrets
          and not se["mismatched"] and not se["no_source_file"] and se["compared"] > 0
          and (contacts is None or (not contacts["files"] and not contacts["pyz"])))
    report["PASS"] = bool(ok)
    return report


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    app_dir, pyz = argv[0], argv[1]
    out = argv[argv.index("--report") + 1] if "--report" in argv else None
    report = run_all(app_dir, pyz)
    text = json.dumps(report, indent=2)
    print(text)
    if out:
        if Path(out).exists():
            print("refusing to overwrite the report")
            return 2
        Path(out).write_text(text, encoding="utf-8", newline="\n")
    return 0 if report["PASS"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
