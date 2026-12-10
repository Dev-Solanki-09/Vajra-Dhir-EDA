"""Cross-platform Gate 2.5 runner scoping local .vd-runtime developer shims to child processes."""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_windows_msvc_env(base_env: dict[str, str], setup_bat: pathlib.Path) -> dict[str, str]:
    """Capture environment exported by setup_x64.bat via cmd.exe for child processes only."""
    proc = subprocess.run(
        f'cmd.exe /d /c "call "{setup_bat}" && set"',
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=base_env,
        check=True,
    )
    merged = dict(base_env)
    for line in proc.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k:
                merged[k] = v
    return merged


def build_gate25_env() -> dict[str, str]:
    """Build an isolated child environment with optional local .vd-runtime dev shims."""
    env = dict(os.environ)
    if sys.platform == "win32":
        setup_bat = REPO_ROOT / ".vd-runtime" / "msvc" / "setup_x64.bat"
        if setup_bat.is_file():
            env = _load_windows_msvc_env(env, setup_bat)

    kicad_bin = REPO_ROOT / ".vd-runtime" / "kicad" / "bin"
    if kicad_bin.is_dir():
        env["PATH"] = f"{kicad_bin}{os.pathsep}{env.get('PATH', '')}"
        exe_name = "kicad-cli.exe" if sys.platform == "win32" else "kicad-cli"
        cli_path = kicad_bin / exe_name
        if cli_path.is_file() and "KICAD_CLI" not in env:
            env["KICAD_CLI"] = str(cli_path)

    cfg_dir = REPO_ROOT / ".vd-cache" / "kicad-config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    env["KICAD_CONFIG_HOME"] = str(cfg_dir)
    env["VD_REQUIRE_LIVE_KICAD"] = "1"
    return env


def _run_step(name: str, cmd: list[str], env: dict[str, str]) -> None:
    print(f"[gate-2.5] RUN {name}: {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, check=False)
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)


def main() -> int:
    env = build_gate25_env()
    steps: list[tuple[str, list[str]]] = [
        ("cargo test vd-cad-geom (sugiyama_drc_test)", ["cargo", "test", "-p", "vd-cad-geom", "--test", "sugiyama_drc_test"]),
        ("cargo test vd-transcoder (prism_cst_test)", ["cargo", "test", "-p", "vd-transcoder", "--test", "prism_cst_test"]),
        ("cargo test vd-nine-gates", ["cargo", "test", "-p", "vd-nine-gates"]),
        ("cargo test vd-hid", ["cargo", "test", "-p", "vd-hid"]),
        (
            "pytest live kicad-cli & cross-platform IPC",
            [sys.executable, "-m", "pytest", "packages/vd-daemon/tests/test_kicad_bridge.py", "-v"],
        ),
    ]
    for name, cmd in steps:
        _run_step(name, cmd, env)
    print("[gate-2.5] ALL CHECKS PASSED (0 skipped live gates)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
