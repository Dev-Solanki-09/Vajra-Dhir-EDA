"""
M-ACT-25: Anti-Lying Truth Gate (`scripts/verify-truth.py`).
Writes `.vd-cache/truth-stamp.json` ONLY when all live verification suites pass.
Never fabricates physical hardware bring-up or bench claims (`NOT_FABRICATED_0_OF_3`).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

SUITES = [
    ("verify_ps1", ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "scripts/verify.ps1"]),
    ("release_sync", ["node", "scripts/check-release-sync.mjs"]),
    ("spdx_firewall", ["node", "scripts/check-spdx-firewall.mjs"]),
    ("poison_boards_ci", [sys.executable, "-m", "pytest", "tests/hardware-adversarial/test_poison_boards_ci.py", "-q"]),
    ("narad_core_tests", [sys.executable, "-m", "pytest", "packages/narad-core/tests", "-q"]),
    ("board_packs_tests", [sys.executable, "-m", "pytest", "packages/vd-board-packs/tests", "-q"]),
    ("dual_mode_16_gate", [sys.executable, "scripts/test-dual-mode-narad-complete.py"]),
]


def main() -> int:
    results = []
    for name, cmd in SUITES:
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False)
        if res.returncode != 0:
            print(f"[FAIL] Truth gate '{name}' failed (exit={res.returncode}):\n{res.stdout}\n{res.stderr}")
            return 1
        results.append({
            "suite": name,
            "cmd": " ".join(cmd),
            "stdout_sha256": hashlib.sha256(res.stdout.encode("utf-8")).hexdigest()[:16],
            "passed": True,
        })
        print(f"[PASS] Truth gate '{name}'")

    claims_txt = (ROOT / "docs" / "CLAIMS_REGISTER.md").read_text(encoding="utf-8")
    if "NOT_FABRICATED_0_OF_3" not in claims_txt:
        print("[FAIL] docs/CLAIMS_REGISTER.md must preserve NOT_FABRICATED_0_OF_3 until physical bench logs exist.")
        return 1

    git_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True).strip()
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

    stamp = {
        "version": version,
        "narad_version": "0.0.1",
        "git_head": git_sha,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "physical_status": "NOT_FABRICATED_0_OF_3",
        "suites": results,
    }
    cache_dir = ROOT / ".vd-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    stamp_path = cache_dir / "truth-stamp.json"
    stamp_path.write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
    print(f"TRUTH_GATE_PASS: v{version} ({len(results)} suites) -> {stamp_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
