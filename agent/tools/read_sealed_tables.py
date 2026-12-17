"""Read-only dump of a sealed GuardianX buffer (epochs.gxdb) as JSON on stdout, for the viewer (2026-12-01, 2026-12-03).

Companion of read_sealed_epochs.py (which prints the epochs table only). Used by read_sealed_epochs.ps1 /
Show_GuardianX_Data.cmd. It never writes: it reads the sealed file's bytes and the account's DPAPI key and works on an
in-memory copy, exactly as read_sealed_epochs.py does (it does not use SealedEpochStore, whose constructor can create a
key, a backup or a migration). Only the Windows account that ran GuardianX can unseal the buffer.

    python agent/tools/read_sealed_tables.py [--data-dir <folder holding epochs.gxdb>]

Output: {"objects": [{"name", "type", "columns": [...], "rows": [[...], ...]}, ...]}.

First come two EASY tables, worked out here for people to read; they are NOT stored in the database:
  "Minutes (easy)"   one row per recorded minute: session and minute number, local date and times, length, the 12
                     measurements under plain names, a click-map summary, the quality checks in words, training use.
  "Sessions (easy)"  one row per session: number, local date and times, length, minutes recorded, how it ended.
Then every real table and view, exactly as stored (type "table" / "view"); BLOB cells are shown as hex.

Rules used for the easy tables (the stored data is never changed):
  - Times are this computer's local time. A *_wall_ms value below the year 2000 is not a date (rows written before
    decision D12 stored perf_counter time) and is shown as "unknown (old format)".
  - A minute's length comes from its wall-clock start and end, else from its monotonic start and end (a valid difference).
  - Integrity facts that are NULL were not measured (rows written before the N9 columns existed): "not measured
    (older build)". Usable for training follows the epochs_integrity_readable rule: Yes only when every fact was measured
    and the sensor flag, fake input, clock flag and password pause are all zero.
  - Click map: heatmap_grid holds {cell: clicks} for a 10 x 10 grid over the screen, cell = row * 10 + col (row 0 = top,
    col 0 = left); shown as rows and columns 1-10.
Exit codes: 0 read, 2 no sealed buffer / cannot be opened.
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent.src.buffer import sealed_store  # noqa: E402

YEAR_2000_MS = 946684800000          # the same threshold as local_sessions_readable (sqlite_store.SESSIONS_VIEW)
NOT_MEASURED = "not measured (older build)"
UNKNOWN_OLD = "unknown (old format)"
FULL_MINUTE_S = 59.5                 # a minute at least this long is a full minute; shorter ones are the session's tail


def _cell(value):
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return value


def _is_date(ms):
    return ms is not None and ms >= YEAR_2000_MS


def _local(ms):
    return datetime.datetime.fromtimestamp(ms / 1000.0)


# "3 min 49 s", "1 h 2 min 5 s", "49 s". Takes seconds (a number); returns a str.
def format_length(seconds):
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes} min {secs} s"
    if minutes:
        return f"{minutes} min {secs} s" if secs else f"{minutes} min"
    return f"{secs} s"


# "12 clicks in 4 areas, most at row 5, col 5 (8)". Takes the heatmap_grid JSON text; returns a str.
def summarize_click_map(text):
    try:
        grid = {int(k): int(v) for k, v in json.loads(text or "{}").items()}
    except (ValueError, TypeError, AttributeError):
        return "unreadable"
    if not grid:
        return "no clicks"
    total = sum(grid.values())
    cell, most = max(grid.items(), key=lambda kv: (kv[1], -kv[0]))
    row, col = divmod(cell, 10)
    clicks = "click" if total == 1 else "clicks"
    areas = "area" if len(grid) == 1 else "areas"
    return f"{total} {clicks} in {len(grid)} {areas}, most at row {row + 1}, col {col + 1} ({most})"


def _get(row, name):
    return row[name] if name in row.keys() else None


def _round(value, places=2):
    return None if value is None else round(float(value), places)


# The quality columns of one epoch row. Returns (quality, fake_input, clock, password_pause_s, usable).
def _quality(row):
    flag = _get(row, "sensor_integrity_flag")
    try:
        reasons = json.loads(_get(row, "integrity_reasons") or "[]")
    except ValueError:
        reasons = [str(_get(row, "integrity_reasons"))]
    quality = "OK" if not flag else "CHECK: " + ("; ".join(str(r) for r in reasons) or "flagged")

    injected, clock_flag = _get(row, "injected_event_count"), _get(row, "clock_flag")
    pause_ms, settings = _get(row, "protected_pause_ms"), _get(row, "settings_hash")
    fake = NOT_MEASURED if injected is None else int(injected)
    if clock_flag is None:
        clock = NOT_MEASURED
    elif clock_flag:
        clock = f"jumped {_round(_get(row, 'clock_drift_ms'), 0)} ms"
    else:
        clock = "OK"
    pause = NOT_MEASURED if pause_ms is None else round(pause_ms / 1000.0, 1)

    if None in (injected, clock_flag, pause_ms, settings):
        usable = "No - " + NOT_MEASURED
    else:
        why = []
        if flag:
            why.append("quality check failed")
        if injected:
            why.append("fake input")
        if clock_flag:
            why.append("clock jumped")
        if pause_ms:
            why.append("password pause")
        usable = "Yes" if not why else "No - " + ", ".join(why)
    return quality, fake, clock, pause, usable


def _upload(row):
    if _get(row, "dropped_reason"):
        return f"dropped: {_get(row, 'dropped_reason')}"
    return "uploaded" if _get(row, "sent") else "kept on this laptop (not uploaded)"


MINUTE_COLUMNS = [
    "Session", "Minute", "Date", "Start", "End", "Length",
    "Single clicks", "Double clicks", "Scroll (px/s)", "Typing speed (WPM)", "Typing errors (%)", "Active time (s)",
    "App type", "App state", "Foreground app RAM (%)", "Key hold time (ms)", "Longest mouse pause (s)", "Click map",
    "Quality check", "Fake input events", "Clock", "Password pause (s)", "Usable for training", "Upload",
]

SESSION_COLUMNS = ["Session", "Date", "Start", "End", "Length", "Minutes recorded", "How it ended"]


# Builds the two easy tables from the in-memory connection. Returns [minutes_object, sessions_object].
def easy_objects(conn):
    has_sessions = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_sessions'").fetchone()
    sessions = conn.execute("SELECT rowid, * FROM local_sessions").fetchall() if has_sessions else []
    epochs = conn.execute("SELECT rowid, * FROM epochs ORDER BY rowid").fetchall()

    # Number the sessions in time order: by their start date, else by their first minute's date, else by insertion.
    first_epoch = {}
    for e in epochs:
        first_epoch.setdefault(e["session_id"], e)
    keys = {}
    for s in sessions:
        e = first_epoch.get(s["session_id"])
        when = s["started_at_ms"] if _is_date(s["started_at_ms"]) else (
            _get(e, "epoch_start_wall_ms") if e is not None and _is_date(_get(e, "epoch_start_wall_ms")) else None)
        keys[s["session_id"]] = (when is None, when or 0, 0, s["rowid"])
    for sid, e in first_epoch.items():
        if sid not in keys:          # minutes whose session row is missing still get a number
            when = _get(e, "epoch_start_wall_ms")
            keys[sid] = (not _is_date(when), when if _is_date(when) else 0, 1, e["rowid"])
    number = {sid: i for i, sid in enumerate(sorted(keys, key=lambda s: keys[s]), start=1)}

    per_session = {}
    for e in epochs:
        per_session.setdefault(e["session_id"], []).append(e)

    minute_rows = []
    counter = {}
    for e in epochs:
        siblings = per_session[e["session_id"]]
        minute_no = counter[e["session_id"]] = counter.get(e["session_id"], 0) + 1
        start_w, end_w = _get(e, "epoch_start_wall_ms"), _get(e, "epoch_end_wall_ms")
        if _is_date(start_w):
            date, start = _local(start_w).strftime("%Y-%m-%d"), _local(start_w).strftime("%H:%M:%S")
        else:
            date, start = UNKNOWN_OLD, UNKNOWN_OLD
        end = _local(end_w).strftime("%H:%M:%S") if _is_date(end_w) else UNKNOWN_OLD
        if _is_date(start_w) and _is_date(end_w):
            seconds = (end_w - start_w) / 1000.0
        else:
            seconds = (e["epoch_end_ms"] - e["epoch_start_ms"]) / 1000.0
        length = format_length(seconds)
        if seconds < FULL_MINUTE_S and minute_no == len(siblings):
            length += " (session ended)"
        quality, fake, clock, pause, usable = _quality(e)
        ram = _get(e, "ram_pct")
        hold = _get(e, "keyboard_latency_ms")
        minute_rows.append([
            number[e["session_id"]], minute_no, date, start, end, length,
            int(e["click_rate_single"]), int(e["click_rate_double"]), _round(e["scroll_px_s"]),
            _round(e["typing_wpm"]), _round(e["typing_error_rate"] * 100.0), _round(e["active_time_s"]),
            e["app_category"], e["app_state"], "not measured" if ram is None else _round(ram),
            "no typing" if hold is None else _round(hold), _round(e["mouse_idle_s"]),
            summarize_click_map(e["heatmap_grid"]), quality, fake, clock, pause, usable, _upload(e),
        ])

    minute_rows.sort(key=lambda r: (r[0], r[1]))      # session 1 minute 1, 2, ... then session 2 ...

    session_rows = []
    for s in sessions:
        started, ended = s["started_at_ms"], s["ended_at_ms"]
        date = _local(started).strftime("%Y-%m-%d") if _is_date(started) else UNKNOWN_OLD
        start = _local(started).strftime("%H:%M:%S") if _is_date(started) else UNKNOWN_OLD
        reason = _get(s, "ended_reason")
        if s["status"] == "active":
            end, length, how = "", "", "still running (or GuardianX closed unexpectedly and has not started since)"
        else:
            if _is_date(ended):
                end = _local(ended).strftime("%H:%M:%S")
                if _is_date(started) and _local(ended).date() != _local(started).date():
                    end = _local(ended).strftime("%Y-%m-%d %H:%M:%S")
            elif ended is None:
                end = "unknown (not recorded)"
            else:
                end = UNKNOWN_OLD
            length = format_length((ended - started) / 1000.0) if _is_date(started) and _is_date(ended) else "unknown"
            how = "stopped normally" if not reason else reason
        session_rows.append([number[s["session_id"]], date, start, end, length,
                             len(per_session.get(s["session_id"], [])), how])
    known = {s["session_id"] for s in sessions}
    for sid, minutes in per_session.items():
        if sid in known:
            continue
        # No session row: date and times come from its first and last minute.
        first_w, last_w = _get(minutes[0], "epoch_start_wall_ms"), _get(minutes[-1], "epoch_end_wall_ms")
        date = _local(first_w).strftime("%Y-%m-%d") if _is_date(first_w) else UNKNOWN_OLD
        start = _local(first_w).strftime("%H:%M:%S") if _is_date(first_w) else UNKNOWN_OLD
        end = _local(last_w).strftime("%H:%M:%S") if _is_date(last_w) else UNKNOWN_OLD
        length = format_length((last_w - first_w) / 1000.0) if _is_date(first_w) and _is_date(last_w) else "unknown"
        session_rows.append([number[sid], date, start, end, length, len(minutes),
                             "no session record (times taken from its minutes)"])
    session_rows.sort(key=lambda r: r[0])

    return [
        {"name": "Minutes (easy)", "type": "easy", "columns": MINUTE_COLUMNS, "rows": minute_rows},
        {"name": "Sessions (easy)", "type": "easy", "columns": SESSION_COLUMNS, "rows": session_rows},
    ]


# Reads the easy tables and then every table and view of the sealed buffer in data_dir. Returns a list of dicts (name,
# type, columns, rows). Raises FileNotFoundError / sealed_store.SealedStoreError like read_sealed_epochs.
def read_all_objects(data_dir):
    data_dir = Path(data_dir)
    sealed = data_dir / "epochs.gxdb"
    if not sealed.is_file():
        raise FileNotFoundError("no sealed buffer (epochs.gxdb) in that folder")
    plain, _key_version = sealed_store.unseal_bytes(sealed.read_bytes(), data_dir)
    conn = sealed_store._deserialize(plain)
    try:
        objects = easy_objects(conn)
        listing = conn.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
            "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name"
        ).fetchall()
        for name, kind in listing:
            quoted = '"' + name.replace('"', '""') + '"'
            cursor = conn.execute(f"SELECT * FROM {quoted}")
            columns = [d[0] for d in cursor.description]
            rows = [[_cell(v) for v in row] for row in cursor.fetchall()]
            objects.append({"name": name, "type": kind, "columns": columns, "rows": rows})
        return objects
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only JSON dump of a sealed GuardianX buffer (easy tables first)")
    parser.add_argument("--data-dir", default=str(Path.home() / ".guardianx"))
    args = parser.parse_args(argv)
    try:
        objects = read_all_objects(args.data_dir)
    except FileNotFoundError as exc:
        print(f"{exc}")
        return 2
    except sealed_store.SealedStoreError as exc:
        print(f"the sealed buffer could not be opened ({type(exc).__name__}); only the account that wrote it can read it")
        return 2
    sys.stdout.write(json.dumps({"objects": objects}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
