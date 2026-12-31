"""Extract real UI controls, palette modules, panels, and command-bus verbs into parity CSVs."""

from __future__ import annotations

import csv
import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
PARITY_DIR = REPO_ROOT / "parity"

ID_RE = re.compile(r"""\bid\s*:\s*['"]([a-zA-Z0-9_.:-]+)['"]""")
LABEL_RE = re.compile(r"""\blabel\s*:\s*['"]([^'"]+)['"]""")
ENDPOINT_RE = re.compile(r"""\bendpoint\s*:\s*['"]([^'"]+)['"]""")
CMD_RE = re.compile(r"""\b(?:registerCommand|execute)\(\s*['"]([a-zA-Z0-9_.:-]+)['"]""")


def scan() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()

    sources: list[tuple[str, pathlib.Path]] = [
        ("palette", REPO_ROOT / "apps" / "workstation" / "src" / "commands" / "paletteRegistry.ts"),
        ("command_bus", REPO_ROOT / "packages" / "command-bus" / "src" / "commands.ts"),
    ]
    for p in sorted((REPO_ROOT / "apps" / "workstation" / "src").rglob("*.ts*")):
        if p.name == "paletteRegistry.ts" or "engines" in p.parts:
            continue
        sources.append(("ui_src", p))

    for source_kind, path in sources:
        if not path.is_file():
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            m = ID_RE.search(line) or CMD_RE.search(line)
            if not m:
                continue
            cid = m.group(1)
            if cid in seen or len(cid) < 3:
                continue
            seen.add(cid)
            label_m = LABEL_RE.search(line)
            ep_m = ENDPOINT_RE.search(line)
            candidates.append(
                {
                    "control_id": cid,
                    "source_kind": source_kind,
                    "source_file": f"{rel}:{line_no}",
                    "label": label_m.group(1) if label_m else cid,
                    "endpoint": ep_m.group(1) if ep_m else "",
                }
            )

    ignored: list[dict[str, str]] = []
    kept: list[dict[str, str]] = []
    noise_prefixes = ("tab-", "icon-", "grad-", "clip-", "filter-", "mask-")
    for row in sorted(candidates, key=lambda r: r["control_id"]):
        if row["control_id"].startswith(noise_prefixes) or row["control_id"].isdigit():
            ignored.append(
                {
                    "control_id": row["control_id"],
                    "source_file": row["source_file"],
                    "reason": "decorative_or_dom_id",
                }
            )
        else:
            kept.append(row)

    # Also register every workstation component panel explicitly.
    comp_dir = REPO_ROOT / "apps" / "workstation" / "src" / "components"
    if comp_dir.is_dir():
        for comp in sorted(comp_dir.glob("*.tsx")):
            cid = f"panel.{comp.stem}"
            if cid not in seen:
                seen.add(cid)
                kept.append(
                    {
                        "control_id": cid,
                        "source_kind": "component_panel",
                        "source_file": comp.relative_to(REPO_ROOT).as_posix(),
                        "label": comp.stem,
                        "endpoint": "",
                    }
                )

    kept.sort(key=lambda r: r["control_id"])
    ignored.sort(key=lambda r: r["control_id"])
    return kept, ignored


def write_csv(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    kept, ignored = scan()
    write_csv(
        PARITY_DIR / "candidates.csv",
        ["control_id", "source_kind", "source_file", "label", "endpoint"],
        kept,
    )
    inv_rows: list[dict[str, str]] = []
    for row in kept:
        cli_status = "LIVE_BACKEND" if row["endpoint"] else "UI_ONLY_PENDING_CLI"
        disposition = "KEEP_TRACK"
        inv_rows.append(
            {
                "control_id": row["control_id"],
                "source_kind": row["source_kind"],
                "source_file": row["source_file"],
                "label": row["label"],
                "endpoint": row["endpoint"],
                "disposition": disposition,
                "cli_parity": cli_status,
                "target_stage": "S6.04",
            }
        )
    write_csv(
        PARITY_DIR / "inventory.csv",
        [
            "control_id",
            "source_kind",
            "source_file",
            "label",
            "endpoint",
            "disposition",
            "cli_parity",
            "target_stage",
        ],
        inv_rows,
    )
    write_csv(
        PARITY_DIR / "ignored.csv",
        ["control_id", "source_file", "reason"],
        ignored,
    )
    print(f"SCAN_UI: candidates={len(kept)} inventory={len(inv_rows)} ignored={len(ignored)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
