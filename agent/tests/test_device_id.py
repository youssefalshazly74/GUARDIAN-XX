"""Project tests: random device identifier (security remediation 2026-10-21; N12; Policy P03).

P03: "Pseudonymous IDs, including device IDs, SHALL be random. They SHALL NOT be derived from hardware
identifiers." Closing evidence named in the handoff: two fresh profiles on the same machine get different
identifiers, and no code path reads the registry GUID or the MAC address for an identifier.
"""

import ast
import uuid
from pathlib import Path

import pytest

from agent.src.buffer.sqlite_store import SqliteEpochStore
from agent.src.platform import device_id

SRC = Path(__file__).resolve().parents[1] / "src"


def test_two_fresh_profiles_on_the_same_machine_get_different_identifiers(tmp_path):
    a = SqliteEpochStore(tmp_path / "a" / "epochs.sqlite")
    b = SqliteEpochStore(tmp_path / "b" / "epochs.sqlite")
    try:
        ida = device_id.persist_if_absent(a, device_id.new())
        idb = device_id.persist_if_absent(b, device_id.new())
        assert device_id.is_valid(ida) and device_id.is_valid(idb) and ida != idb
    finally:
        a.close()
        b.close()


def test_the_identifier_does_not_touch_the_registry_or_the_mac(monkeypatch):
    import winreg

    def forbidden(*a, **k):
        raise AssertionError("a hardware identifier was read")

    monkeypatch.setattr(winreg, "OpenKey", forbidden)
    monkeypatch.setattr(uuid, "getnode", forbidden)
    values = {device_id.new() for _ in range(50)}
    assert len(values) == 50 and all(device_id.is_valid(v) for v in values)


def test_no_agent_source_reads_machine_guid_or_the_mac_address():
    offenders = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            # A call that names MachineGuid (QueryValueEx(key, "MachineGuid") and the like); a docstring
            # describing the old design is not a read.
            if isinstance(node, ast.Call) and any(
                isinstance(a, ast.Constant) and a.value == "MachineGuid" for a in node.args
            ):
                offenders.append(f"{path.name}: MachineGuid")
            if isinstance(node, ast.Attribute) and node.attr in ("getnode", "derive_device_id", "get_machine_guid"):
                offenders.append(f"{path.name}: getnode")
    assert offenders == []


def test_load_never_writes_and_a_stored_identifier_wins(tmp_path):
    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        assert device_id.load(store) is None
        assert store.get_client_state(device_id.DEVICE_ID_KEY) is None   # load() wrote nothing
        first = device_id.persist_if_absent(store, device_id.new())
        second = device_id.persist_if_absent(store, device_id.new())
        assert first == second == device_id.load(store)
    finally:
        store.close()


@pytest.mark.parametrize("bad", ["", "DEV", "g" * 64, "A" * 64, "0" * 63, None, 12])
def test_a_malformed_stored_value_is_not_used_or_overwritten_silently_as_valid(bad):
    assert device_id.is_valid(bad) is False


def test_main_makes_an_in_memory_identifier_without_writing(tmp_path):
    import agent.src.main as main_mod

    store = SqliteEpochStore(tmp_path / "epochs.sqlite")
    try:
        value = main_mod.load_device_id(store)
        assert device_id.is_valid(value)
        assert store.get_client_state(device_id.DEVICE_ID_KEY) is None
    finally:
        store.close()
