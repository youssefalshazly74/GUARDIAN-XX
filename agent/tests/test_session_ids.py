"""Readable, traceable session ids and batch ids (owner decision 2026-12-03, option A; agent/src/session_ids.py).

Expected values are written out by hand from the format the owner chose:
    session_id  S-YYYY-MM-DD-HH-MM-SS-<8 hex>      (the session's local start, to the second)
    batch_id    <session_id>-M<minute number, 3 digits>
"""

import datetime
import re

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.session_ids import batch_id_for, new_session_id
from agent.tests.test_sqlite_store import make_row

SESSION_SHAPE = re.compile(r"^S-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}-[0-9a-f]{8}$")


def _ms(*local_parts):
    return datetime.datetime(*local_parts).timestamp() * 1000.0


def test_a_session_id_names_its_local_start_time_and_a_random_part():
    assert new_session_id(_ms(2026, 12, 3, 17, 37, 50), token="c0ffee12") == "S-2026-12-03-17-37-50-c0ffee12"
    assert new_session_id(_ms(2026, 1, 5, 7, 4, 9, 999000), token="00000001") == "S-2026-01-05-07-04-09-00000001"


def test_the_random_part_is_eight_hex_characters_and_differs_between_sessions():
    ids = {new_session_id(_ms(2026, 12, 3, 17, 37, 50)) for _ in range(200)}
    assert len(ids) == 200
    assert all(SESSION_SHAPE.match(i) for i in ids)


def test_a_session_id_without_a_start_time_uses_now():
    assert SESSION_SHAPE.match(new_session_id())


def test_a_batch_id_is_the_session_id_and_the_minute_number():
    assert batch_id_for("S-2026-12-03-17-37-50-c0ffee12", 3) == "S-2026-12-03-17-37-50-c0ffee12-M003"
    assert batch_id_for("S-x", 1) == "S-x-M001"
    assert batch_id_for("S-x", 999) == "S-x-M999"
    assert batch_id_for("S-x", 1000) == "S-x-M1000"


def test_the_store_numbers_each_sessions_minutes_from_one(tmp_path):
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    a, b = "S-2026-12-03-17-37-50-aaaaaaaa", "S-2026-12-03-18-00-00-bbbbbbbb"
    got = [store.insert_epoch(make_row(), a), store.insert_epoch(make_row(), a), store.insert_epoch(make_row(), b),
           store.insert_epoch(make_row(), a)]
    assert got == [a + "-M001", a + "-M002", b + "-M001", a + "-M003"]
    stored = [r[0] for r in store._conn.execute("SELECT batch_id FROM epochs ORDER BY rowid")]
    assert stored == got
    store.close()


def test_numbering_continues_after_the_buffer_is_reopened(tmp_path):
    a = "S-2026-12-03-17-37-50-aaaaaaaa"
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.insert_epoch(make_row(), a)
    store.insert_epoch(make_row(), a)
    store.close()
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    assert store.insert_epoch(make_row(), a) == a + "-M003"
    store.close()


def test_a_number_already_taken_is_skipped_rather_than_failing_the_insert(tmp_path):
    a = "S-2026-12-03-17-37-50-aaaaaaaa"
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.insert_epoch(make_row(), a)                                     # M001
    # A row holding M002 under ANOTHER session id (only possible by hand): the count says 2, M002 exists, so M003.
    store._conn.execute("UPDATE epochs SET batch_id = ? WHERE batch_id = ?", (a + "-M002", a + "-M001"))
    store._conn.execute("UPDATE epochs SET session_id = 'other' WHERE batch_id = ?", (a + "-M002",))
    store._conn.commit()
    assert store.insert_epoch(make_row(), a) == a + "-M001"
    assert store.insert_epoch(make_row(), a) == a + "-M003"
    store.close()


def test_a_rejected_minute_does_not_consume_a_number(tmp_path):
    a = "S-2026-12-03-17-37-50-aaaaaaaa"
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    store.insert_epoch(make_row(), a)
    store.insert_rejected(make_row(typing_wpm=900.0), a, ["typing_wpm 900 above 220"])
    assert store.insert_epoch(make_row(), a) == a + "-M002"
    store.close()


def test_old_style_ids_already_in_a_buffer_are_left_as_they_are(tmp_path):
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    old = "PHASE2-LOCAL-DEV-SESSION-1792251317-8ee4a1"
    store._conn.execute(
        "INSERT INTO epochs (batch_id, session_id, epoch_start_ms, epoch_end_ms, click_rate_single, click_rate_double, "
        "scroll_px_s, typing_wpm, typing_error_rate, active_time_s, app_category, app_state, mouse_idle_s, "
        "heatmap_grid) VALUES ('453c63a4-483e-4435-894b-7a3261ecce62', ?, 0, 60000, 1, 0, 0, 0, 0, 0, 'ide', "
        "'active', 0, '{}')", (old,))
    store._conn.commit()
    assert store.insert_epoch(make_row(), old) == old + "-M002"
    ids = [r[0] for r in store._conn.execute("SELECT batch_id FROM epochs ORDER BY rowid")]
    assert ids == ["453c63a4-483e-4435-894b-7a3261ecce62", old + "-M002"]
    store.close()
