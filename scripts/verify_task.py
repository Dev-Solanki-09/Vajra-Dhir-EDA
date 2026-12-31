"""Stdlib-only external task gatekeeper for Vajra-Dhir EDA (.vajra-dev/LEDGER.json)."""

from __future__ import annotations

import json
import os
import pathlib
import shlex
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
LEDGER_PATH = REPO_ROOT / ".vajra-dev" / "LEDGER.json"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import audit_no_fakes  # noqa: E402
import check_repo_hygiene  # noqa: E402


def check_scope(changed: list[str], allowed_paths: list[str]) -> list[str]:
    errors: list[str] = []
    allowed_prefixes = [p.replace("\\", "/") for p in allowed_paths] + [".vajra-dev/"]
    for f in changed:
        norm = f.replace("\\", "/")
        if not any(norm == a or (a.endswith("/") and norm.startswith(a)) for a in allowed_prefixes):
            errors.append(f"Scope leak outside task.allowed_paths: {norm}")
    return errors


def self_test() -> int:
    failures: list[str] = []

    samples = [
        ("pkg/a.py", "except Exception: pass", "EXCEPT_PASS"),
        ("crates/x/src/lib.rs", "let v = opt.unwrap();", "RUST_UNWRAP"),
        ("tests/foo.mjs", "import vm from 'node:vm';", "NODE_VM_SHIM"),
        ("pkg/b.py", "k = '3b6a27bcceb6a42d62a3a8d02a6f0d73653215771de243a63ac048a18b59da29'", "ZERO_SEED_ED25519"),
        ("apps/ui/a.tsx", "const id = Math.random();", "MATH_RANDOM"),
    ]
    for path, line, expected_tag in samples:
        hits = audit_no_fakes.scan_lines([(path, line)])
        if not any(expected_tag in h for h in hits):
            failures.append(f"Failed to catch planted {expected_tag} in {path}")

    # Root clutter / projects re-entry detection
    hyg_hits = check_repo_hygiene.check_tracked_paths(["New Text Document.txt", "projects/demo/a.py", "bad.bak"])
    if len(hyg_hits) < 3:
        failures.append(f"Hygiene check missed planted clutter: {hyg_hits}")

    # Scope leak detection
    scope_hits = check_scope(["outside/file.py"], ["allowed/dir/"])
    if not scope_hits:
        failures.append("Scope check failed to catch outside/file.py")

    if failures:
        print("FAIL: verify_task --self-test failed:")
        for fl in failures:
            print(f"  - {fl}")
        return 1

    print("PASS: verify_task --self-test caught all planted violations (anti-fake, hygiene, scope)")
    return 0


def verify_task(task_id: str) -> int:
    if not LEDGER_PATH.is_file():
        print(f"FAIL: Missing ledger {LEDGER_PATH}")
        return 1
    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    matches = [t for t in ledger.get("tasks", []) if t.get("id") == task_id]
    if not matches:
        print(f"FAIL: Unknown task ID '{task_id}' in LEDGER.json")
        return 1
    task = matches[0]

    # 1. Scope check against git diff HEAD
    diff_proc = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    changed = [ln.strip() for ln in diff_proc.stdout.splitlines() if ln.strip()]
    errors = check_scope(changed, task.get("allowed_paths", []))

    # 2. Frozen oracle & repo hygiene
    hyg_proc = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "check_repo_hygiene.py")], cwd=REPO_ROOT, check=False)
    if hyg_proc.returncode != 0:
        errors.append("check_repo_hygiene.py failed")

    # 3. Zero-fake diff scan
    fake_hits = audit_no_fakes.scan_git_diff("HEAD")
    if fake_hits:
        errors.extend(fake_hits)

    # 4. Run live green_cmd
    green_cmd = task.get("green_cmd", "")
    if green_cmd:
        ev_dir = REPO_ROOT / ".vajra-dev" / "evidence"
        ev_dir.mkdir(parents=True, exist_ok=True)
        argv = shlex.split(green_cmd, posix=(os.name != "nt"))
        gproc = subprocess.run(
            argv,
            cwd=REPO_ROOT,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        (ev_dir / f"{task_id}.green.log").write_text(
            gproc.stdout + "\n" + gproc.stderr, encoding="utf-8"
        )
        if gproc.returncode != 0:
            errors.append(f"green_cmd failed (exit={gproc.returncode}): {green_cmd}")

    if errors:
        print(f"FAIL: verify_task({task_id}) blocked:")
        for e in errors[:30]:
            print(f"  - {e}")
        return 1

    print(f"PASS: verify_task({task_id}) green")
    return 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    if "--task" in sys.argv:
        idx = sys.argv.index("--task")
        if idx + 1 >= len(sys.argv):
            print("Usage: verify_task.py --task <ID> | --self-test")
            return 2
        return verify_task(sys.argv[idx + 1])
    print("Usage: verify_task.py --task <ID> | --self-test")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
