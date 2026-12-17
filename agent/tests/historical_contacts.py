"""Run-time source of the contact details that Build 4 shipped (security remediation 2026-10-21, N3, P14).

The N3 scan must look for the exact values that were removed, but writing them into a pattern file or a
test would put third parties' personal data back into the source (Policy P14). So the values are read at
run time, read-only, from the immutable Build 4 archive `release/0.3.0-rc.3.build4/work/guardianx/
PYZ-00.pyz` (the module `agent.src.ui.design.tokens` as packaged), held only in memory, and never
printed, logged or written. Nothing here executes the archived code: the module's code object is
unmarshalled and only its constant tuples are inspected.

That archive is local, git-ignored history; where it is absent (another machine, a clean checkout) the
value-based scans skip and say so, and the shape-based scans still run.
"""

import marshal
import re
import struct
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD4_PYZ = REPO_ROOT / "release" / "0.3.0-rc.3.build4" / "work" / "guardianx" / "PYZ-00.pyz"
_TOKENS_MODULE = "agent.src.ui.design.tokens"
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


# Reads the (name, phone, email) rows Build 4 compiled in. Takes an optional archive path; returns a
# tuple of 3-string tuples, or None when the archive is missing or unreadable. Never prints them.
def build4_contact_rows(pyz=BUILD4_PYZ):
    try:
        data = Path(pyz).read_bytes()
        if data[:4] != b"PYZ\x00":
            return None
        toc_offset = struct.unpack("!i", data[8:12])[0]
        toc = marshal.loads(data[toc_offset:])
        entries = dict(toc.items() if isinstance(toc, dict) else toc)
        _typecode, pos, length = entries[_TOKENS_MODULE]
        code = marshal.loads(zlib.decompress(data[pos:pos + length]))
    except (OSError, KeyError, ValueError, EOFError, TypeError, zlib.error, struct.error):
        return None
    found = []

    def walk(const):
        if isinstance(const, tuple):
            if const and all(isinstance(r, tuple) and len(r) == 3 and all(isinstance(s, str) for s in r)
                             and _EMAIL.match(r[2]) for r in const):
                found.append(const)
            for c in const:
                walk(c)
        elif hasattr(const, "co_consts"):
            for c in const.co_consts:
                walk(c)

    walk(code)
    if len(found) != 1:
        return None
    return found[0]


# Turns the rows into search needles: each full value plus phone digits without separators, and each
# word of a name of four letters or more. Takes the rows; returns a set of lower-case strings.
def needles(rows):
    out = set()
    for name, phone, email in rows:
        out.add(email.lower())
        out.add(phone.lower())
        digits = re.sub(r"\D", "", phone)
        if len(digits) >= 8:
            out.add(digits)
        out.add(name.lower())
        out.update(w.lower() for w in name.split() if len(w) >= 4)
    return out


# Counts needle hits in a set of files. Takes an iterable of paths and the needles; returns
# {relative path: count} for files with a hit. Reports counts and locations only (P17).
def scan_files(paths, found_needles):
    hits = {}
    for p in paths:
        try:
            text = Path(p).read_bytes().decode("utf-8", errors="ignore").lower()
        except OSError:
            continue
        digits_only = re.sub(r"\D", "", text)
        # Full values (e-mail, phone, full name) match as substrings; a single name word only as a whole word -- a
        # four-letter word is a substring of ordinary text ("elseif") and would flag clean files.
        n = 0
        for x in found_needles:
            if x.isdigit():
                n += digits_only.count(x)
            elif "@" in x or " " in x or "+" in x:
                n += text.count(x)
            else:
                n += len(re.findall(r"(?<![a-z0-9])" + re.escape(x) + r"(?![a-z0-9])", text))
        if n:
            resolved = Path(p).resolve()
            try:
                key = resolved.relative_to(REPO_ROOT).as_posix()
            except ValueError:
                key = resolved.name       # outside the repository (a test's temporary file): the name only
            hits[key] = n
    return hits
