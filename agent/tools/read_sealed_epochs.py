"""Read-only view of a sealed GuardianX buffer, for the manual N6 / N9 checks and for backend developers (2026-10-22).

Why it exists: an installed build keeps its data in epochs.gxdb, sealed with a DPAPI-protected key, and no screen of the
program shows the per-epoch integrity facts. The only objective evidence that the protected-context pause engaged in a
real password field is `protected_pause_ms` and a `typing_wpm` of 0 - and those can only be read by the SAME Windows
account that wrote them. This prints exactly those numbers and nothing else (no session id, no application category, no
time of day, no window or key information - none of which the buffer holds about keys anyway).

It never writes. It reads the sealed file's bytes and the account's DPAPI key, and works on an in-memory copy; it does not
use SealedEpochStore (whose constructor can create a key, a backup or a migration). It needs only Python 3.14 from the
standard library (no pip install). Run it from the repository root, as the account that ran GuardianX:

    python agent/tools/read_sealed_epochs.py [--data-dir <folder holding epochs.gxdb>] [--last-session] [--all [--csv]]

--all (added 2026-10-23) prints every column of every epoch - the 12 features, the wall-clock times, the application category,
the heat-map, the integrity facts - without the batch and session ids; --csv prints that as CSV on screen so it can be redirected
to a file (the file is then plaintext; keep it on the dedicated account and delete it afterwards). Still read-only.

The default folder is %USERPROFILE%\\.guardianx. The epoch numbers count from 1 over what is printed, so use --last-session
(only the epochs of the most recent Start Session; the session id itself is never printed) when each manual test run is its own
session. A run normally has two rows: the full 60 s epoch, then the short remainder written when the session is stopped.
Exit codes: 0 read, 2 no sealed buffer / cannot be opened.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src.buffer import sealed_store  # noqa: E402

COLUMNS = ("typing_wpm", "active_time_s", "protected_pause_ms", "injected_event_count", "clock_flag",
           "sensor_integrity_flag", "training_eligible")


# The id of the most recently started session, from the local_sessions table when there is one, else the session of the
# newest epoch row. Takes the in-memory connection; returns the id, or None when the buffer has no session at all.
def _last_session_id(conn):
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_sessions'").fetchone():
        row = conn.execute("SELECT session_id FROM local_sessions ORDER BY started_at_ms DESC, rowid DESC LIMIT 1").fetchone()
        if row:
            return row[0]
    row = conn.execute("SELECT session_id FROM epochs ORDER BY rowid DESC LIMIT 1").fetchone()
    return row[0] if row else None


# Reads the epochs of a sealed buffer. Takes the data folder and whether to keep only the most recent session's epochs;
# returns a list of dicts keyed by COLUMNS, oldest first (a value the buffer does not hold is None). Raises
# FileNotFoundError when there is no sealed buffer and sealed_store.SealedStoreError when it cannot be opened (another
# account, damage). Writes nothing.
def read_epochs(data_dir, last_session=False):
    data_dir = Path(data_dir)
    sealed = data_dir / "epochs.gxdb"
    if not sealed.is_file():
        raise FileNotFoundError("no sealed buffer (epochs.gxdb) in that folder")
    plain, _key_version = sealed_store.unseal_bytes(sealed.read_bytes(), data_dir)
    conn = sealed_store._deserialize(plain)
    try:
        have = {r[1] for r in conn.execute("PRAGMA table_info(epochs)")}
        view = conn.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='epochs_integrity_readable'").fetchone()
        rows = []
        where, params = "", ()
        if last_session:
            session = _last_session_id(conn)
            where, params = " WHERE session_id = ?", (session,)
        for r in conn.execute("SELECT rowid, * FROM epochs" + where + " ORDER BY rowid", params):
            row = {c: (r[c] if c in have else None) for c in COLUMNS if c != "training_eligible"}
            eligible = None
            if view:
                hit = conn.execute("SELECT training_eligible FROM epochs_integrity_readable WHERE buffer_seq = ?",
                                   (r["rowid"],)).fetchone()
                eligible = hit[0] if hit else None
            row["training_eligible"] = eligible
            rows.append(row)
        return rows
    finally:
        conn.close()


def _cell(value):
    return "-" if value is None else (f"{value:.2f}" if isinstance(value, float) else str(value))


# The columns --all leaves out: the two identifiers. Everything else in the epochs table is a measurement or a fact.
IDENTIFIERS = ("batch_id", "session_id")


# Every column of the epochs table except IDENTIFIERS, plus training_eligible when the readable view exists - for the owner
# who wants to look at the data itself. Takes the data folder and the last-session switch; returns (column names, list of
# value tuples, oldest first). Same read-only rules as read_epochs. Raises what read_epochs raises.
def read_all(data_dir, last_session=False):
    data_dir = Path(data_dir)
    sealed = data_dir / "epochs.gxdb"
    if not sealed.is_file():
        raise FileNotFoundError("no sealed buffer (epochs.gxdb) in that folder")
    plain, _key_version = sealed_store.unseal_bytes(sealed.read_bytes(), data_dir)
    conn = sealed_store._deserialize(plain)
    try:
        names = [r[1] for r in conn.execute("PRAGMA table_info(epochs)") if r[1] not in IDENTIFIERS]
        view = conn.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='epochs_integrity_readable'").fetchone()
        where, params = "", ()
        if last_session:
            where, params = " WHERE session_id = ?", (_last_session_id(conn),)
        rows = []
        for r in conn.execute("SELECT rowid, * FROM epochs" + where + " ORDER BY rowid", params):
            values = [r[n] for n in names]
            if view:
                hit = conn.execute("SELECT training_eligible FROM epochs_integrity_readable WHERE buffer_seq = ?",
                                   (r["rowid"],)).fetchone()
                values.append(hit[0] if hit else None)
            rows.append(tuple(values))
        return names + (["training_eligible"] if view else []), rows
    finally:
        conn.close()


# Formats read_all's result as an aligned table (long cells such as the heat-map are shortened) or as CSV (complete; the
# caller redirects it to a file if they want one). Takes (names, rows) and the csv switch; returns a str.
def format_all(names, rows, as_csv=False):
    if as_csv:
        import csv
        import io

        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(names)
        writer.writerows(["" if v is None else v for v in row] for row in rows)
        return out.getvalue().rstrip("\n")
    body = [tuple((c if len(c) <= 36 else c[:35] + "~") for c in map(_cell, row)) for row in rows]
    widths = [max(len(h), *(len(line[i]) for line in body)) if body else len(h) for i, h in enumerate(names)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(names, widths))]
    lines += ["  ".join(c.ljust(w) for c, w in zip(line, widths)) for line in body]
    lines.append(f"epochs: {len(rows)}")
    return "\n".join(lines)


# Formats the rows as an aligned table. Takes the list from read_epochs; returns a str.
def format_rows(rows):
    header = ("epoch",) + COLUMNS
    body = [(str(i),) + tuple(_cell(r[c]) for c in COLUMNS) for i, r in enumerate(rows, start=1)]
    widths = [max(len(h), *(len(line[i]) for line in body)) if body else len(h) for i, h in enumerate(header)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(header, widths))]
    lines += ["  ".join(c.ljust(w) for c, w in zip(line, widths)) for line in body]
    lines.append(f"epochs: {len(rows)}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only per-epoch integrity facts of a sealed GuardianX buffer")
    parser.add_argument("--data-dir", default=str(Path.home() / ".guardianx"))
    parser.add_argument("--last-session", action="store_true", help="only the epochs of the most recent Start Session")
    parser.add_argument("--all", action="store_true", help="every column of every epoch (no ids), not just the integrity facts")
    parser.add_argument("--csv", action="store_true", help="with --all, print CSV (redirect it to a file to open in Excel)")
    args = parser.parse_args(argv)
    try:
        if args.all or args.csv:
            names, all_rows = read_all(args.data_dir, last_session=args.last_session)
            print(format_all(names, all_rows, as_csv=args.csv))
            return 0
        rows = read_epochs(args.data_dir, last_session=args.last_session)
    except FileNotFoundError as exc:
        print(f"{exc}")
        return 2
    except sealed_store.SealedStoreError as exc:
        print(f"the sealed buffer could not be opened ({type(exc).__name__}); only the account that wrote it can read it")
        return 2
    print(format_rows(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
