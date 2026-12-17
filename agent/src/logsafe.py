"""What may be written to the agent log, and how it is kept tamper-evident (finding N10; Policy P12).

Security remediation 2026-10-21. P12 says logs SHALL NOT contain passwords, tokens, keys, raw input
events, feature vectors, audio, user names, full folder paths or command-line values; SHALL be
hash-chained; SHALL rotate at a fixed size (1 MB, three files, proposed); and that anything a
participant sends to support SHALL be a sanitised support file produced by the software, never the
database or a raw log.

Three pieces, used by `ui/notify.py`:

- `sanitize(text)` removes full folder paths (known folders first, then any drive or UNC path) and the
  Windows user name, and folds the record onto one line. It cannot know every secret a caller might
  pass, so callers must still not log secrets, input or feature values; this is the safety net, not
  the rule.
- the hash chain: every record ends with `#h=<sha256(previous hash + record)>`. The chain continues
  across rotation (the first record of a new file chains from the last record of the old one), so a
  deleted, edited or reordered line breaks it from that point on. `verify_chain()` checks it.
- rotation: before a write that would take `agent.log` past `LOG_MAX_BYTES`, the files shift
  `agent.log -> agent.log.1 -> agent.log.2` and the oldest is dropped, keeping `LOG_FILES` in all.

The chain proves that the lines it covers were not altered after writing. It does not stop someone
with the participant's own account rewriting the whole chain consistently; that residual (same-user
access) is recorded under N4/N10 and is why the folder permissions matter.
"""

import hashlib
import os
import re
import sys
from pathlib import Path

LOG_MAX_BYTES = 1_000_000          # P12 (proposed): 1 MB
LOG_FILES = 3                      # P12 (proposed): three files -- agent.log, agent.log.1, agent.log.2
CHAIN_SEED = "0" * 64              # the "previous hash" of the very first record
CHAIN_MARK = "  #h="
_HASH_RE = re.compile(r"  #h=([0-9a-f]{64})$")

USER_TOKEN = "<user>"
DIR_TOKEN = "<dir>"
PATH_TOKEN = "<path>"

# Any remaining Windows drive path, UNC path or MSYS-style /c/... path. Stops at whitespace and quotes,
# so a path containing a space leaves its tail behind; the known folders below are replaced first for
# exactly that reason, and the tail on its own is no longer a full path.
_DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"'<>|*?,;=]*")
_UNC_PATH = re.compile(r"\\\\[^\s\\\"']+\\[^\s\"'<>|*?,;=]*")
_MSYS_PATH = re.compile(r"(?<![\w.])/[a-z]/(?:Users|users|home|Documents and Settings)/[^\s\"'<>|*?,;=]*")


# The folders whose full path must never appear, longest first so that a nested one is replaced whole.
# Takes nothing; returns a list of strings (empty entries removed). Read at call time, so a test that
# moves HOME sees its own folders.
def _known_folders():
    candidates = [
        os.environ.get("USERPROFILE"), os.environ.get("HOME"), os.environ.get("LOCALAPPDATA"),
        os.environ.get("APPDATA"), os.environ.get("TEMP"), os.environ.get("TMP"),
        os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
    ]
    try:
        candidates.append(str(Path.home()))
    except (RuntimeError, OSError):
        pass
    try:
        candidates.append(os.getcwd())
    except OSError:
        pass
    candidates.append(os.path.dirname(sys.executable or ""))
    out = {c.rstrip("\\/") for c in candidates if c and len(c.rstrip("\\/")) > 3}
    return sorted(out, key=len, reverse=True)


# The account's user name in every form it is likely to appear. Takes nothing; returns a list.
def _user_names():
    names = {os.environ.get("USERNAME"), os.environ.get("USER")}
    try:
        names.add(Path.home().name)
    except (RuntimeError, OSError):
        pass
    return sorted({n for n in names if n and len(n) >= 2}, key=len, reverse=True)


# Makes one log record safe to write. Takes any text; returns a single line with known folders replaced
# by <dir>, any other absolute path by <path>, and the user name by <user>.
def sanitize(text):
    s = str(text)
    for folder in _known_folders():
        for variant in {folder, folder.replace("\\", "/"), folder.replace("/", "\\")}:
            s = re.sub(re.escape(variant), DIR_TOKEN, s, flags=re.IGNORECASE)
    s = _UNC_PATH.sub(PATH_TOKEN, s)
    s = _DRIVE_PATH.sub(PATH_TOKEN, s)
    s = _MSYS_PATH.sub(PATH_TOKEN, s)
    for name in _user_names():
        s = re.sub(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", USER_TOKEN, s, flags=re.IGNORECASE)
    # One record per line, so the chain covers exactly what a reader sees as one line.
    s = " | ".join(part.rstrip() for part in s.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    return s


# The next link of the chain. Takes the previous hash and the record body; returns 64 hex characters.
def chain_hash(previous, body):
    return hashlib.sha256((previous + "\n" + body).encode("utf-8")).hexdigest()


# Appends the chain mark to a record. Takes the previous hash and the body; returns (line, new hash).
def chained_line(previous, body):
    h = chain_hash(previous, body)
    return f"{body}{CHAIN_MARK}{h}", h


# The rotated file names, newest first. Takes the live log path; returns a list of LOG_FILES paths.
def rotation_paths(log_path):
    log_path = Path(log_path)
    return [log_path] + [log_path.with_name(f"{log_path.name}.{i}") for i in range(1, LOG_FILES)]


# Reads the hash of the last chained record in the newest file that has one. Takes the live log path;
# returns 64 hex characters, or CHAIN_SEED when no chained record exists yet.
def last_hash(log_path):
    for path in rotation_paths(log_path):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        with open(path, "rb") as fh:
            fh.seek(max(0, size - 8192))
            tail = fh.read().decode("utf-8", errors="replace").splitlines()
        for line in reversed(tail):
            m = _HASH_RE.search(line)
            if m:
                return m.group(1)
    return CHAIN_SEED


# Shifts the files when the next write would pass the size limit. Takes the live path and the size of
# the record about to be written; returns True when a rotation happened.
def rotate_if_needed(log_path, incoming_bytes):
    log_path = Path(log_path)
    try:
        size = log_path.stat().st_size
    except OSError:
        return False
    if size + incoming_bytes <= LOG_MAX_BYTES:
        return False
    paths = rotation_paths(log_path)
    try:
        paths[-1].unlink()
    except OSError:
        pass
    for newer, older in zip(reversed(paths[:-1]), reversed(paths[1:])):
        try:
            os.replace(newer, older)
        except OSError:
            pass
    return True


# Checks the chain across the rotated files. Takes the live log path; returns (ok, problem) where
# problem names the file and line of the first break (no line content), or None.
#
# Lines written before the chain existed (no #h= mark) are allowed only before the first chained record.
# The first chained record must either chain from CHAIN_SEED (the chain began in a surviving file) or,
# once rotation has dropped its predecessor, is taken as the anchor: its own link cannot be checked,
# every later one is. That is the limit of a rotating chain, not a gap in the check.
def verify_chain(log_path):
    previous = None
    for path in reversed(rotation_paths(log_path)):
        if not path.exists():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for number, line in enumerate(lines, start=1):
            m = _HASH_RE.search(line)
            if m is None:
                if previous is None:
                    continue
                return False, f"{path.name}:{number} unchained record after the chain began"
            body = line[: m.start()]
            if previous is not None and m.group(1) != chain_hash(previous, body):
                return False, f"{path.name}:{number} hash mismatch"
            previous = m.group(1)
    return True, None


# Builds the sanitised support text (P12): never the database, never a raw log line. Takes the live
# log path, the program version and an optional dict of extra non-personal facts; returns a string.
# Each log line is re-sanitised and stripped of its chain mark; the chain's verdict is reported instead.
def support_text(log_path, version, facts=None, max_lines=200):
    ok, problem = verify_chain(log_path)
    lines = []
    for path in reversed(rotation_paths(log_path)):
        if path.exists():
            lines.extend(path.read_text(encoding="utf-8", errors="replace").splitlines())
    lines = [_HASH_RE.sub("", line) for line in lines[-max_lines:]]
    out = [
        "GuardianX support file (sanitised; produced by the software; contains no database content)",
        f"version: {sanitize(version)}",
        f"log chain: {'intact' if ok else 'BROKEN at ' + problem}",
    ]
    for key, value in sorted((facts or {}).items()):
        out.append(f"{sanitize(key)}: {sanitize(value)}")
    out.append(f"last {len(lines)} log records:")
    out.extend(sanitize(line) for line in lines)
    return "\n".join(out) + "\n"
