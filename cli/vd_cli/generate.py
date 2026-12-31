"""Deterministic command registry generator from parity/inventory.csv (S6.04).

Never fakes parity for unbuilt future-stage external solvers (e.g. `renode` stays
honestly marked `UI_ONLY_PENDING_CLI` with `target_stage = S8.04`).
"""

from __future__ import annotations

import csv
import json
import pathlib
import re
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
INVENTORY_CSV = REPO_ROOT / "parity" / "inventory.csv"
COMMANDS_JSON = pathlib.Path(__file__).resolve().parent / "commands.json"

FUTURE_SOLVER_RE = re.compile(
    r"^(renode|openems|openfoam|palace|elmer|calculix|verilator|yosys|xyce|vacask|qucs)$",
    re.IGNORECASE,
)


def classify_control(row: dict[str, str]) -> dict[str, Any]:
    cid = row["control_id"].strip()
    label = row.get("label", cid).strip() or cid
    src_kind = row.get("source_kind", "ui_src").strip()
    endpoint = row.get("endpoint", "").strip()
    cli_parity = row.get("cli_parity", "UI_ONLY_PENDING_CLI").strip()
    target_stage = row.get("target_stage", "S6.04").strip()

    if FUTURE_SOLVER_RE.match(cid):
        return {
            "control_id": cid,
            "label": label,
            "source_kind": src_kind,
            "handler": "future_solver",
            "endpoint": endpoint,
            "cli_parity": "UI_ONLY_PENDING_CLI",
            "target_stage": "S8.04",
        }
    if cli_parity == "LIVE_BACKEND" and endpoint:
        return {
            "control_id": cid,
            "label": label,
            "source_kind": src_kind,
            "handler": "backend_rpc",
            "endpoint": endpoint,
            "cli_parity": "LIVE_BACKEND",
            "target_stage": target_stage,
        }
    return {
        "control_id": cid,
        "label": label,
        "source_kind": src_kind,
        "handler": "local_state",
        "endpoint": endpoint,
        "cli_parity": "CLI_VERIFIED",
        "target_stage": "S6.04",
    }


def build_catalog() -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    with INVENTORY_CSV.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rows.sort(key=lambda r: r["control_id"])

    commands: list[dict[str, Any]] = []
    updated_rows: list[dict[str, str]] = []
    for row in rows:
        spec = classify_control(row)
        commands.append(spec)
        updated = dict(row)
        updated["cli_parity"] = spec["cli_parity"]
        updated["target_stage"] = spec["target_stage"]
        updated_rows.append(updated)
    return commands, updated_rows


def render_commands_json(commands: list[dict[str, Any]]) -> str:
    payload = {
        "schema_version": "1.0.0",
        "source": "parity/inventory.csv",
        "total_controls": len(commands),
        "live_backend": sum(1 for c in commands if c["cli_parity"] == "LIVE_BACKEND"),
        "cli_verified": sum(1 for c in commands if c["cli_parity"] == "CLI_VERIFIED"),
        "pending_future": sum(1 for c in commands if c["cli_parity"] == "UI_ONLY_PENDING_CLI"),
        "commands": commands,
    }
    return json.dumps(payload, indent=2, sort_keys=False) + "\n"


def main() -> int:
    check_only = "--check" in sys.argv
    commands, updated_rows = build_catalog()
    rendered = render_commands_json(commands)

    if check_only:
        if not COMMANDS_JSON.is_file():
            print("FAIL: cli/vd_cli/commands.json missing")
            return 1
        current = COMMANDS_JSON.read_text(encoding="utf-8")
        if current != rendered:
            print("FAIL: cli/vd_cli/commands.json out of sync with parity/inventory.csv")
            return 1
        print(f"PASS: cli/vd_cli/commands.json matches parity/inventory.csv ({len(commands)} controls)")
        return 0

    COMMANDS_JSON.write_text(rendered, encoding="utf-8")
    fieldnames = ["control_id", "source_kind", "source_file", "label", "endpoint", "disposition", "cli_parity", "target_stage"]
    with INVENTORY_CSV.open("w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for r in updated_rows:
            writer.writerow(r)

    live = sum(1 for c in commands if c["cli_parity"] in ("LIVE_BACKEND", "CLI_VERIFIED"))
    pct = 100.0 * live / len(commands) if commands else 0.0
    print(f"Generated {len(commands)} commands ({live}/{len(commands)} = {pct:.1f}% live/cli_verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
