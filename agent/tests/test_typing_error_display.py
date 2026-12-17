"""typing_error_rate: a 0-1 RATIO stored to four places, shown as a PERCENTAGE to two (RC3, owner decision of 2026-10-20).

The column `epochs.typing_error_rate` is corrections / keystrokes (0.0067 = 0.67 %) and is never a percentage;
`epochs_readable.typing_error_pct` is the same number times 100, to two places. The distinction is the point: a stored
0.0067 must read as 0.67 - not 0.01 (two-place storage), not 0.0067 (a ratio shown as if it were a percentage).
Synthetic values only: these tests prove the arithmetic and the wiring of the store and its view, nothing physical.
"""

import sqlite3
from decimal import ROUND_HALF_UP, Decimal

import pytest

from agent.src.buffer.precision import POLICY, round_half_up
from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.tests.test_buffer_migration import TAILS, build_rc2_buffer
from agent.tests.test_buffer_precision import make_row


def stored_and_shown(db):
    """[(stored ratio, displayed percentage)] in insertion order, read through a plain SQLite connection."""
    con = sqlite3.connect(str(db))
    try:
        return con.execute(
            "SELECT e.typing_error_rate, v.typing_error_pct FROM epochs e JOIN epochs_readable v ON v.buffer_seq = e.rowid"
            " ORDER BY e.rowid").fetchall()
    finally:
        con.close()


def insert_rates(db, rates):
    store = SqliteEpochStore(db)
    try:
        for i, rate in enumerate(rates):
            store.insert_epoch(make_row(epoch_start_ms=1_000.0 + i * 61_000.0, epoch_end_ms=61_000.0 + i * 61_000.0,
                                        typing_error_rate=rate), "S1")
    finally:
        store.close()


def expected_percent(stored_ratio):
    """The percentage the owner expects, worked in decimal (not floating point): ratio x 100 to two places, half up."""
    return float((Decimal(repr(stored_ratio)) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def test_the_rule_is_four_places_for_the_ratio():
    assert POLICY["typing_error_rate"] == 4


@pytest.mark.parametrize("ratio, percent", [
    (0.0, 0.0), (0.0001, 0.01), (0.0067, 0.67), (0.0049, 0.49), (0.004, 0.4), (0.01, 1.0), (0.0741, 7.41), (0.5, 50.0),
    (1.0, 100.0),
])
def test_a_stored_ratio_is_displayed_as_a_two_decimal_percentage(tmp_path, ratio, percent):
    db = tmp_path / "d.sqlite"
    insert_rates(db, [ratio])
    assert stored_and_shown(db) == [(ratio, percent)]


def test_the_owners_example_reads_as_0_67_percent_not_0_01_and_not_0_0067(tmp_path):
    db = tmp_path / "d.sqlite"
    insert_rates(db, [0.0067])
    ((stored, shown),) = stored_and_shown(db)
    assert stored == 0.0067 and shown == 0.67
    assert shown != 0.01 and shown != 0.0067


def test_one_correction_in_150_keystrokes_keeps_its_meaning(tmp_path):
    """The reason for four places: at two places 1/150 would be stored as 0.01 (a 50 % error) and 1/250 as 0.0."""
    db = tmp_path / "d.sqlite"
    insert_rates(db, [1 / 150, 1 / 250])
    assert stored_and_shown(db) == [(0.0067, 0.67), (0.004, 0.4)]


@pytest.mark.parametrize("raw, stored, percent", [
    (0.00665, 0.0067, 0.67),        # exactly half: up
    (0.00005, 0.0001, 0.01),        # the smallest non-zero value that survives
    (0.00004, 0.0, 0.0),            # below half a unit: gone
    (0.00015, 0.0002, 0.02),        # binary rounding (and Python's round()) would give 0.0001
    (0.00025, 0.0003, 0.03),
    (0.0049999, 0.005, 0.5),
    (0.99995, 1.0, 100.0),          # rounds up to the top of the 0-1 range, which the column allows
])
def test_the_ratio_is_rounded_half_up_at_four_places_and_the_percentage_follows(tmp_path, raw, stored, percent):
    assert round_half_up(raw, 4) == stored
    db = tmp_path / "d.sqlite"
    insert_rates(db, [raw])
    assert stored_and_shown(db) == [(stored, percent)]


def test_every_four_place_ratio_from_0_to_1_converts_exactly(tmp_path):
    """All 10,001 values k/10000 go through the real view; none may pick up a third decimal or lose the second."""
    db = tmp_path / "d.sqlite"
    SqliteEpochStore(db).close()
    con = sqlite3.connect(str(db))
    try:
        con.executemany(
            "INSERT INTO epochs (batch_id, session_id, epoch_start_ms, epoch_end_ms, click_rate_single, click_rate_double,"
            " scroll_px_s, typing_wpm, typing_error_rate, active_time_s, ram_pct, app_category, app_state,"
            " keyboard_latency_ms, mouse_idle_s, heatmap_grid) VALUES (?,?,?,?,0,0,0,0,?,0,NULL,'other','idle',NULL,0,'{}')",
            [(f"B{k}", "S1", float(k), float(k) + 1.0, k / 10000) for k in range(10001)])
        con.commit()
    finally:
        con.close()
    rows = stored_and_shown(db)
    assert len(rows) == 10001
    for k, (stored, shown) in enumerate(rows):
        assert stored == k / 10000
        assert Decimal(repr(shown)) == Decimal(k) / 100, (k, stored, shown)


def test_migrated_rc2_rows_and_newly_inserted_rows_display_the_same_percentage(tmp_path):
    """Both paths - the one-off migration of rc.2's long float tails and the insert-time rounding - agree."""
    raws = [TAILS["typing_error_rate"] / (i + 1) for i in range(6)]          # what build_rc2_buffer stores
    old = tmp_path / "old.sqlite"
    build_rc2_buffer(old, epochs=6)
    SqliteEpochStore(old).close()                                              # migrates version 0 -> 1
    new = tmp_path / "new.sqlite"
    insert_rates(new, raws)
    migrated, inserted = stored_and_shown(old), stored_and_shown(new)
    assert migrated == inserted
    for raw, (stored, shown) in zip(raws, migrated):
        assert stored == round_half_up(raw, 4)
        assert shown == expected_percent(stored)
    assert [shown for _stored, shown in migrated] == [0.67, 0.33, 0.22, 0.17, 0.13, 0.11]


def test_the_readable_view_exposes_the_percentage_only_under_its_own_name(tmp_path):
    db = tmp_path / "d.sqlite"
    insert_rates(db, [0.5])
    con = sqlite3.connect(str(db))
    try:
        cols = [d[0] for d in con.execute("SELECT * FROM epochs_readable").description]
        table_cols = [r[1] for r in con.execute("PRAGMA table_info(epochs)")]
    finally:
        con.close()
    assert "typing_error_pct" in cols and "typing_error_rate" not in cols       # no ambiguous column
    assert "typing_error_rate" in table_cols and "typing_error_pct" not in table_cols     # the table keeps the ratio


def test_a_row_written_unrounded_by_an_older_agent_is_still_shown_as_a_two_decimal_percentage(tmp_path):
    """rc.2 can open a version-1 buffer and writes unrounded values into it; the view must still show two places (0.0066666 is
    0.66666 %, shown as 0.67), whatever the stored digits are."""
    db = tmp_path / "d.sqlite"
    SqliteEpochStore(db).close()
    con = sqlite3.connect(str(db))
    try:
        con.execute(
            "INSERT INTO epochs (batch_id, session_id, epoch_start_ms, epoch_end_ms, click_rate_single, click_rate_double,"
            " scroll_px_s, typing_wpm, typing_error_rate, active_time_s, ram_pct, app_category, app_state,"
            " keyboard_latency_ms, mouse_idle_s, heatmap_grid) VALUES ('B1','S1',1.0,2.0,0,0,0,0,0.0066666,0,NULL,'other','idle',NULL,0,'{}')")
        con.commit()
    finally:
        con.close()
    assert stored_and_shown(db) == [(0.0066666, 0.67)]
