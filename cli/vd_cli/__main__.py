"""Command-line entrypoint: python -m cli.vd_cli {list,describe,run,verify-parity}."""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

from cli.vd_cli.handlers import DEFAULT_STATE_PATH, dispatch_command, load_catalog

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vd-cli", description="Vajra-Dhir EDA live parity CLI (S6.04)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List registered parity commands")
    p_list.add_argument("--json", action="store_true")

    p_desc = sub.add_parser("describe", help="Show command metadata")
    p_desc.add_argument("control_id")

    p_run = sub.add_parser("run", help="Execute a parity command")
    p_run.add_argument("control_id")
    p_run.add_argument("--params", default="{}", help="JSON object of parameters")
    p_run.add_argument("--state", default=str(DEFAULT_STATE_PATH), help="State JSON path")
    p_run.add_argument("--daemon", default="http://127.0.0.1:41900", help="Loopback daemon URL")

    sub.add_parser("verify-parity", help="Run check_parity.py --release")

    args = parser.parse_args(argv)
    if args.cmd == "list":
        catalog = load_catalog()
        if args.json:
            print(json.dumps(list(catalog.values()), indent=2))
        else:
            for cid, spec in sorted(catalog.items()):
                print(f"{cid:36s} {spec['cli_parity']:20s} {spec['handler']}")
        return 0

    if args.cmd == "describe":
        catalog = load_catalog()
        found = catalog.get(args.control_id)
        if found is None:
            print(json.dumps({"ok": False, "error_code": "UNKNOWN_COMMAND", "control_id": args.control_id}))
            return 1
        print(json.dumps(found, indent=2))
        return 0

    if args.cmd == "run":
        try:
            params = json.loads(args.params)
            if not isinstance(params, dict):
                raise ValueError("--params must be a JSON object")
        except ValueError as exc:
            print(json.dumps({"ok": False, "error_code": "INVALID_SCHEMA", "message": str(exc)}))
            return 2
        rc, out = dispatch_command(
            args.control_id,
            params,
            state_path=pathlib.Path(args.state),
            daemon_url=args.daemon,
        )
        print(json.dumps(out, indent=2))
        return rc

    if args.cmd == "verify-parity":
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "check_parity.py"), "--release"],
            cwd=REPO_ROOT,
            check=False,
        )
        return proc.returncode

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
