"""Cross-OS Vajra-Dhir bootstrap & doctor CLI (supports --profile, --doctor, --offline)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
HOST_DIR = REPO_ROOT / "services" / "vd-host"
sys.path.insert(0, str(HOST_DIR))

import engine_transport  # noqa: E402


def run_doctor(profile: str, offline: bool, as_json: bool) -> int:
    env = engine_transport.deterministic_env()
    if offline:
        env["NDA_AIRGAPPED"] = "1"
    results = engine_transport.probe_profile(profile, REPO_ROOT)
    ocp_present = importlib.util.find_spec("OCP") is not None
    missing_required = [r.engine_id for r in results if r.required and not r.found]

    payload = {
        "profile": profile,
        "offline": offline,
        "env": {k: env[k] for k in ("LC_NUMERIC", "PYTHONUTF8", "ATO_TELEMETRY")},
        "ocp_in_main_py": ocp_present,
        "engines": [
            {
                "id": r.engine_id,
                "found": r.found,
                "source": r.source,
                "path": r.resolved_path,
                "version": r.version,
                "transport": r.transport,
                "required": r.required,
            }
            for r in results
        ],
        "missing_required": missing_required,
    }

    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Vajra-Dhir Doctor (profile={profile}, offline={offline})")
        print(f"  env: LC_NUMERIC={env['LC_NUMERIC']} PYTHONUTF8={env['PYTHONUTF8']} ATO_TELEMETRY={env['ATO_TELEMETRY']}")
        print(f"  OCP in main Python: {ocp_present} (expected False)")
        for r in results:
            status = "OK" if r.found else ("MISS_REQ" if r.required else "MISS_OPT")
            print(f"  [{status:<8}] {r.engine_id:<12} src={r.source:<10} ver={r.version or '-'}")

    if ocp_present:
        print("FAIL: OCP must not be installed in main py314 environment (conflicts with nanocct)")
        return 1
    if missing_required:
        print(f"FAIL: Missing required engine(s): {missing_required}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vajra-Dhir cross-OS bootstrap & doctor")
    parser.add_argument("--profile", choices=engine_transport.PROFILES, default="core")
    parser.add_argument("--doctor", action="store_true", help="Probe engines and print status")
    parser.add_argument("--offline", action="store_true", help="Enforce offline airgapped checks")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)
    return run_doctor(args.profile, args.offline, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
