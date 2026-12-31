"""Validate UI parity CSV integrity (zero orphans, valid dispositions, optional release threshold)."""

from __future__ import annotations

import csv
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
VALID_DISPOSITIONS = {"KEEP_TRACK", "PORTED", "DEFERRED", "REMOVED"}


def load_csv(path: pathlib.Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing parity file: {path}")
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main() -> int:
    release_mode = "--release" in sys.argv
    pdir = REPO_ROOT / "parity"
    try:
        candidates = load_csv(pdir / "candidates.csv")
        inventory = load_csv(pdir / "inventory.csv")
        ignored = load_csv(pdir / "ignored.csv")
    except FileNotFoundError as exc:
        print(f"FAIL: {exc}")
        return 1

    cand_ids = {r["control_id"] for r in candidates}
    inv_ids = {r["control_id"] for r in inventory}
    ign_ids = {r["control_id"] for r in ignored}

    errors: list[str] = []
    if len(inventory) != len(inv_ids):
        errors.append("Duplicate control_id found in parity/inventory.csv")

    missing = sorted(cand_ids - inv_ids)
    orphans = sorted(inv_ids - cand_ids)
    overlap = sorted(inv_ids & ign_ids)
    if missing:
        errors.append(f"Candidates missing from inventory.csv: {len(missing)} (e.g. {missing[:5]})")
    if orphans:
        errors.append(f"Orphan entries in inventory.csv not in candidates.csv: {len(orphans)} (e.g. {orphans[:5]})")
    if overlap:
        errors.append(f"Entries in both inventory.csv and ignored.csv: {len(overlap)}")

    for row in inventory:
        if row.get("disposition") not in VALID_DISPOSITIONS:
            errors.append(f"Invalid disposition '{row.get('disposition')}' on {row.get('control_id')}")

    live_cli = sum(1 for r in inventory if r.get("cli_parity") in ("LIVE_BACKEND", "CLI_VERIFIED"))
    pct = (100.0 * live_cli / len(inventory)) if inventory else 0.0
    if release_mode and pct < 95.0:
        errors.append(f"Release CLI parity {pct:.1f}% is below required 95.0% threshold")

    if errors:
        for e in errors:
            print(f"FAIL: {e}")
        return 1

    print(
        f"PASS: parity OK (inventory={len(inventory)}, ignored={len(ignored)}, "
        f"orphans=0, live_backend_cli={live_cli}/{len(inventory)} [{pct:.1f}%])"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
