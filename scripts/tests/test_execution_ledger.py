import json
import pathlib

REQUIRED_SUBPHASES = [
    "0.1", "0.2", "0.3",
    "1.1", "1.2", "1.3", "1.4",
    "2.1", "2.2", "2.3", "2.4",
    "3.1", "3.2", "3.3", "3.4",
    "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8",
    "5.1", "5.2", "5.3",
    "6.1", "6.2", "6.3", "6.4",
    "7.1", "7.2", "7.3", "7.4", "7.5",
    "8.1", "8.2", "8.3", "8.4",
    "9.1", "9.2", "9.3", "9.4", "9.5",
    "10.1", "10.2", "10.3", "10.4",
    "11.1", "11.2", "11.3",
    "12.0", "12.1", "12.2", "12.3", "12.4", "12.5",
]


def test_v5_ledger_initialized():
    p = pathlib.Path(".vd-cache/v5_execution_ledger.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    for sp in REQUIRED_SUBPHASES:
        assert sp in data, f"Missing subphase {sp}"
        assert data[sp]["status"] in ("PENDING", "IN_PROGRESS", "DONE")
        assert "commit_sha" in data[sp]
        assert "gate_exit" in data[sp]
        assert "updated_utc" in data[sp]


def test_phase0_inventory_exists():
    p = pathlib.Path(".vd-cache/phase0_inventory.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["base_branch"] == "main"
    assert data["execution_branch"] == "feat/v0.0.9-frontier"
    assert data["backup_branch"] == "wip/pre-frontier-main"
    assert isinstance(data["python_version"], str)
    assert isinstance(data["rust_version"], str)
    assert isinstance(data["node_version"], str)
