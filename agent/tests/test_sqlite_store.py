"""Tests for the local durable epoch buffer (Build Spec §01, §02, §07).

The buffer keeps PROJECT_CONTEXT §5's promise that a crash costs at most the
last minute. These tests care about the CHECK constraints and the quarantine
path, because those are what stop a bad row entering the pipeline — and the
Directive's banned-shortcuts table treats relaxing a CHECK as making it
enforced nowhere.
"""

import json
import sqlite3

import pytest

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.features.epoch import EpochRow
from agent.src.features.keystrokes import KeyEvent


# Builds a store on a throwaway path. Takes tmp_path; returns the store.
def make_store(tmp_path):
    return SqliteEpochStore(tmp_path / "epochs.sqlite")


# Builds a valid epoch row. Takes optional overrides; returns an EpochRow.
def make_row(**overrides):
    row = EpochRow(
        epoch_start_ms=0.0,
        epoch_end_ms=60_000.0,
        click_rate_single=3,
        click_rate_double=1,
        scroll_px_s=42.0,
        typing_wpm=65.0,
        typing_error_rate=0.05,
        active_time_s=48.0,
        ram_pct=12.5,
        app_category="ide",
        app_state="active",
        keyboard_latency_ms=88.0,
        mouse_idle_s=7.5,
        heatmap_grid={21: 4, 55: 1},
    )
    for key, value in overrides.items():
        setattr(row, key, value)
    return row


def test_insert_returns_a_batch_id_and_stores_one_unsent_row(tmp_path):
    store = make_store(tmp_path)
    batch_id = store.insert_epoch(make_row(), "session-1")
    assert batch_id
    assert store.counts() == {
        "total": 1, "unsent": 1, "sent": 0, "dropped": 0, "flagged": 0, "rejected": 0
    }
    store.close()


def test_rows_start_unsent(tmp_path):
    # sent=False by default is the Directive's Phase 1 step 4 requirement, and
    # the reason a crash cannot lose an acknowledged-but-unwritten epoch.
    store = make_store(tmp_path)
    store.insert_epoch(make_row(), "session-1")
    assert len(store.select_unsent()) == 1
    store.close()


def test_mark_sent_removes_a_row_from_the_unsent_queue(tmp_path):
    store = make_store(tmp_path)
    batch_id = store.insert_epoch(make_row(), "session-1")
    store.mark_sent(batch_id)
    assert store.select_unsent() == []
    assert store.counts()["sent"] == 1
    store.close()


def test_mark_dropped_keeps_the_reason_and_stops_retrying(tmp_path):
    # §07's 422 case: invalid data must not be retried forever, and a row
    # dropped without a recorded cause is the same as one that vanished.
    store = make_store(tmp_path)
    batch_id = store.insert_epoch(make_row(), "session-1")
    store.mark_dropped(batch_id, "422 typing_wpm out of range")
    assert store.select_unsent() == []
    assert store.counts()["dropped"] == 1
    store.close()


def test_unsent_rows_come_back_oldest_first(tmp_path):
    # §07's flush preserves chronological order. The REQUIREMENT is unchanged; what
    # changed on 2026-10-09 (NEW-B5, decision A4) is the mechanism that delivers it.
    #
    # This test used to insert rows with epoch_start_ms out of order (3000, 1000, 2000)
    # and assert they came back sorted by that column. Two problems. The collector never
    # writes epochs out of order within a session, so the scenario was unreachable; and
    # epoch_start_ms is monotonic and -- measured -- BOOT relative, so after a reboot it
    # restarts near zero and sorting by it puts a NEW boot's rows ahead of an earlier
    # boot's rows that are still waiting to be sent. Ordering by that column was
    # therefore not chronological at all in the one case that matters for an offline
    # buffer.
    #
    # The queue is now ordered by insertion (SQLite's rowid), which IS chronological
    # because each epoch is written as it closes. The assertions below are strictly
    # stronger than the originals: the first keeps the ordinary case, and the second
    # covers the reboot that the old assertion would have got wrong.
    store = make_store(tmp_path)
    for start in (1000.0, 2000.0, 3000.0):
        store.insert_epoch(make_row(epoch_start_ms=start), "session-1")
    starts = [r["epoch_start_ms"] for r in store.select_unsent()]
    assert starts == [1000.0, 2000.0, 3000.0]

    # A reboot: the monotonic clock restarts, so this row's epoch_start_ms is the
    # smallest of all -- but it was written last and must be sent last.
    store.insert_epoch(make_row(epoch_start_ms=5.0), "session-2")
    starts = [r["epoch_start_ms"] for r in store.select_unsent()]
    assert starts == [1000.0, 2000.0, 3000.0, 5.0], (
        "a row written after a reboot jumped the queue, so pending epochs would be "
        "uploaded out of the order they were recorded in"
    )
    store.close()


def test_heatmap_is_stored_sparse_as_json(tmp_path):
    # Only non-zero cells, per §07 — not a dense 100-element array.
    store = make_store(tmp_path)
    store.insert_epoch(make_row(heatmap_grid={0: 2, 99: 1}), "session-1")
    stored = json.loads(store.select_unsent()[0]["heatmap_grid"])
    assert stored == {"0": 2, "99": 1}
    assert len(stored) == 2
    store.close()


def test_nullable_columns_accept_none(tmp_path):
    # ram_pct and keyboard_latency_ms are nullable in §02; None means "not
    # measured" and must survive the round trip as NULL, not become 0.0.
    store = make_store(tmp_path)
    store.insert_epoch(make_row(ram_pct=None, keyboard_latency_ms=None), "session-1")
    row = store.select_unsent()[0]
    assert row["ram_pct"] is None
    assert row["keyboard_latency_ms"] is None
    store.close()


# --- the constraints must actually be enforced ------------------------------


def test_out_of_range_wpm_is_refused_by_the_check_constraint(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        store.insert_epoch(make_row(typing_wpm=400.0), "session-1")
    store.close()


def test_negative_click_rate_is_refused(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        store.insert_epoch(make_row(click_rate_single=-1), "session-1")
    store.close()


def test_error_rate_above_one_is_refused(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        store.insert_epoch(make_row(typing_error_rate=1.5), "session-1")
    store.close()


def test_an_invalid_app_state_is_refused(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        store.insert_epoch(make_row(app_state="sleeping"), "session-1")
    store.close()


def test_ram_above_one_hundred_percent_is_refused(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        store.insert_epoch(make_row(ram_pct=101.0), "session-1")
    store.close()


# --- quarantine -------------------------------------------------------------


def test_quarantined_rows_are_kept_with_their_reasons(tmp_path):
    store = make_store(tmp_path)
    store.insert_rejected(make_row(typing_wpm=400.0), "session-1", ["typing_wpm=400 exceeds 220"])

    assert store.counts()["rejected"] == 1
    assert store.counts()["total"] == 0  # never enters the real table
    rejected = store.select_rejected()[0]
    assert "typing_wpm" in rejected["reasons"]
    assert json.loads(rejected["row_json"])["typing_wpm"] == 400.0  # evidence kept
    store.close()


def test_a_quarantined_row_holding_carried_key_state_still_serialises(tmp_path):
    # insert_rejected() JSON-serialises vars(epoch_row). keys_still_held
    # (added 2026-09-05) holds KeyEvent objects, which json.dumps cannot
    # encode — so without the exclusion this raises TypeError at exactly the
    # moment an epoch is already failing bounds validation, turning a
    # quarantine into a dead worker thread. The evidence for the quarantine
    # must survive; the carried state is not part of it.
    store = make_store(tmp_path)
    row = make_row(
        typing_wpm=400.0,
        keys_still_held={"shift": KeyEvent(seq=651, t_ms=950.0, key="shift", is_down=True)},
    )

    store.insert_rejected(row, "session-1", ["typing_wpm=400 exceeds 220"])

    assert store.counts()["rejected"] == 1
    payload = json.loads(store.select_rejected()[0]["row_json"])
    assert payload["typing_wpm"] == 400.0        # evidence kept
    assert "keys_still_held" not in payload      # transient state, not evidence
    store.close()


def test_quarantined_rows_are_never_returned_for_syncing(tmp_path):
    # Nothing downstream should be able to pick one up and ship it.
    store = make_store(tmp_path)
    store.insert_rejected(make_row(typing_wpm=400.0), "session-1", ["out of range"])
    assert store.select_unsent() == []
    store.close()


def test_integrity_flag_and_reasons_survive_the_round_trip(tmp_path):
    store = make_store(tmp_path)
    row = make_row()
    row.sensor_integrity_flag = True
    row.integrity_reasons = ["sequence gap: 4 -> 9 (4 event(s) dropped)"]
    store.insert_epoch(row, "session-1")

    stored = store.select_unsent()[0]
    assert stored["sensor_integrity_flag"] == 1
    assert "dropped" in json.loads(stored["integrity_reasons"])[0]
    assert store.counts()["flagged"] == 1
    store.close()


def test_data_survives_reopening_the_database(tmp_path):
    # The whole point of a durable buffer.
    store = make_store(tmp_path)
    store.insert_epoch(make_row(), "session-1")
    store.close()

    reopened = SqliteEpochStore(tmp_path / "epochs.sqlite")
    assert reopened.counts()["unsent"] == 1
    reopened.close()
