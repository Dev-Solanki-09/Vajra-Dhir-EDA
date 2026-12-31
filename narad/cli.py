"""NARAD Agent CLI wrapper (`narad`, `acp`, `serve`, `doctor`, `egress`, `skills`, `update`).

Strictly sets HERMES_HOME=<VAJRA_HOME>/narad/ before any Hermes import so ~/.hermes/
is never read or mutated, and runs unmodified NousResearch/hermes-agent v1.1.2.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
from typing import Any

from . import (
    PINNED_HERMES_COMMIT,
    PINNED_HERMES_COMMIT_SHORT,
    PINNED_HERMES_TAG,
    PINNED_HERMES_VERSION,
)
from .bootstrap_hermes import (
    NaradError,
    NaradPaths,
    apply_isolated_env,
    check_third_party_attribution,
    jail_acp_root,
    provision_narad_home,
    resolve_narad_paths,
    validate_pinned_update_tag,
    verify_upstream_checkout,
)


def _version_string() -> str:
    return f"NARAD (hermes-agent {PINNED_HERMES_VERSION})"


def _load_yaml_via_venv(venv_py: pathlib.Path, cfg_path: pathlib.Path, env: dict[str, str]) -> dict[str, Any]:
    script = (
        "import json, pathlib, sys\n"
        "from ruamel.yaml import YAML\n"
        "data = YAML(typ='safe').load(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
        "print(json.dumps(data))\n"
    )
    proc = subprocess.run(
        [str(venv_py), "-c", script, str(cfg_path)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    if proc.returncode != 0:
        raise NaradError("INVALID_SCHEMA", f"Failed to parse config.yaml via narad-venv: {proc.stderr.strip()}")
    return dict(json.loads(proc.stdout.strip().splitlines()[-1]))


def _probe_hermes_runtime(paths: NaradPaths, env: dict[str, str]) -> dict[str, Any]:
    """Verify real unmodified hermes-agent imports, skin load, and isolated HERMES_HOME inside narad-venv."""
    if not paths.narad_venv_python.is_file():
        raise NaradError("ENGINE_UNAVAILABLE", f"narad-venv Python missing at {paths.narad_venv_python}")

    script = (
        "import json, os, sys\n"
        "import hermes_constants\n"
        "from hermes_cli import skin_engine\n"
        "home = str(hermes_constants.get_hermes_home())\n"
        "skin = skin_engine.load_skin('vajra-darkroom')\n"
        "print(json.dumps({\n"
        "  'hermes_constants_file': hermes_constants.__file__,\n"
        "  'active_hermes_home': home,\n"
        "  'skin_name': skin.name,\n"
        "  'agent_name': skin.get_branding('agent_name', ''),\n"
        "  'prompt_symbol': skin.get_branding('prompt_symbol', ''),\n"
        "  'python_exe': sys.executable,\n"
        "  'egress_module_present': __import__('importlib').util.find_spec('hermes_cli.subcommands.egress') is not None,\n"
        "  'acp_module_present': __import__('importlib').util.find_spec('hermes_cli.subcommands.acp') is not None,\n"
        "}))\n"
    )
    proc = subprocess.run(
        [str(paths.narad_venv_python), "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if proc.returncode != 0:
        raise NaradError(
            "ENGINE_CRASHED",
            f"narad-venv failed live hermes-agent probe: {(proc.stderr or proc.stdout)[:400]}",
        )
    return dict(json.loads(proc.stdout.strip().splitlines()[-1]))


def run_doctor(
    *,
    vajra_home: pathlib.Path | None = None,
    explicit_hermes_home: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Execute strict live health & isolation audit of NARAD + unmodified hermes-agent v1.1.2."""
    checks: dict[str, Any] = {}
    errors: list[str] = []

    paths = resolve_narad_paths(vajra_home=vajra_home, explicit_hermes_home=explicit_hermes_home)
    user_hermes = (pathlib.Path.home() / ".hermes").expanduser().resolve()
    env = apply_isolated_env(paths)

    # 1. Provision isolated HERMES_HOME cleanly
    prov = provision_narad_home(paths)
    checks["hermes_home"] = prov["hermes_home"]
    checks["user_hermes_untouched"] = (pathlib.Path(prov["hermes_home"]).resolve() != user_hermes)
    if not checks["user_hermes_untouched"]:
        errors.append("HOME_ISOLATION_VIOLATION: HERMES_HOME equals ~/.hermes")

    # 2. Verify unmodified upstream Git checkout at exact SHA
    try:
        checks["upstream"] = verify_upstream_checkout(paths.hermes_source_dir)
    except NaradError as exc:
        checks["upstream"] = {"ok": False, "error": str(exc)}
        errors.append(str(exc))

    # 3. Verify THIRD_PARTY_NOTICES.txt MIT credit
    checks["mit_attribution_present"] = check_third_party_attribution()
    if not checks["mit_attribution_present"]:
        errors.append("LICENSE_ATTRIBUTION_MISSING: THIRD_PARTY_NOTICES.txt missing hermes-agent v1.1.2 MIT notice")

    # 4. Verify rendered config.yaml enforces all S5.00 invariants
    try:
        cfg = _load_yaml_via_venv(paths.narad_venv_python, pathlib.Path(prov["config_yaml"]), env)
        if cfg.get("auto_update") is not False:
            errors.append("CONFIG_VIOLATION: auto_update must be false")
        if cfg.get("webapp", {}).get("enabled") is not False:
            errors.append("CONFIG_VIOLATION: webapp.enabled must be false (#177635)")
        if cfg.get("skills", {}).get("creation_nudge_interval") != 0:
            errors.append("CONFIG_VIOLATION: skills.creation_nudge_interval must be 0")
        if cfg.get("evolution", {}).get("max_skill_chars") != 50000:
            errors.append("CONFIG_VIOLATION: evolution.max_skill_chars must be 50000")
        if cfg.get("terminal", {}).get("home_mode") != "profile":
            errors.append("CONFIG_VIOLATION: terminal.home_mode must be 'profile'")
        if cfg.get("terminal", {}).get("docker_mount_cwd_to_workspace") is not False:
            errors.append("CONFIG_VIOLATION: terminal.docker_mount_cwd_to_workspace must be false")
        if cfg.get("display", {}).get("skin") != "vajra-darkroom":
            errors.append("CONFIG_VIOLATION: display.skin must be 'vajra-darkroom'")
        if cfg.get("model", {}).get("supports_vision") is True and "vision" in (cfg.get("auxiliary") or {}):
            errors.append("CONFIG_VIOLATION: auxiliary.vision must be omitted when supports_vision=true (#44299)")
        checks["config_verified"] = True
    except NaradError as exc:
        checks["config_verified"] = False
        errors.append(str(exc))

    # 5. Live import & skin check inside isolated narad-venv
    try:
        rt = _probe_hermes_runtime(paths, env)
        checks["runtime"] = rt
        active_home = pathlib.Path(rt["active_hermes_home"]).resolve()
        if active_home != paths.hermes_home.resolve():
            errors.append(f"HOME_ISOLATION_VIOLATION: active HERMES_HOME={active_home} != {paths.hermes_home}")
        if rt["skin_name"] != "vajra-darkroom" or rt["agent_name"] != "NARAD Agent":
            errors.append(f"SKIN_LOAD_FAILED: {rt}")
        if not rt["egress_module_present"] or not rt["acp_module_present"]:
            errors.append(f"MISSING_UPSTREAM_SUBCOMMAND: {rt}")
    except NaradError as exc:
        checks["runtime"] = {"ok": False, "error": str(exc)}
        errors.append(str(exc))

    return {
        "ok": len(errors) == 0,
        "version": _version_string(),
        "pinned_tag": PINNED_HERMES_TAG,
        "pinned_commit": PINNED_HERMES_COMMIT,
        "pinned_commit_short": PINNED_HERMES_COMMIT_SHORT,
        "checks": checks,
        "errors": errors,
    }


def _delegate_hermes(paths: NaradPaths, argv: list[str], *, nda_airgap: bool = False) -> int:
    if not paths.narad_venv_hermes.is_file():
        sys.stderr.write(f"ENGINE_UNAVAILABLE: hermes executable missing at {paths.narad_venv_hermes}\n")
        return 1
    env = apply_isolated_env(paths, nda_airgap=nda_airgap)
    proc = subprocess.run([str(paths.narad_venv_hermes), *argv], env=env, check=False)
    return int(proc.returncode)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="narad",
        description="NARAD Agent — isolated wrapper around unmodified NousResearch/hermes-agent v1.1.2",
    )
    parser.add_argument("--version", action="store_true", help="Print NARAD & pinned hermes-agent version")
    parser.add_argument("--vajra-home", default=None, help="Override VAJRA_HOME directory")
    parser.add_argument("--hermes-home", default=None, help="Override isolated HERMES_HOME (must NOT be ~/.hermes)")
    parser.add_argument("--nda-airgap", action="store_true", help="Enable NDA_AIRGAPPED egress restrictions")

    sub = parser.add_subparsers(dest="command")

    doc_p = sub.add_parser("doctor", help="Run live isolation, pin integrity, config, and skin diagnostics")
    doc_p.add_argument("--json", action="store_true", help="Emit JSON report")

    acp_p = sub.add_parser("acp", help="Launch headless hermes acp with realpath symlink jail")
    acp_p.add_argument("--root", default=".", help="Allowed workspace root for realpath jail")
    acp_p.add_argument("--target", default=".", help="Target directory validated against --root")

    serve_p = sub.add_parser("serve", help="Run loopback-only headless gateway (webapp disabled)")
    serve_p.add_argument("--port", type=int, default=41901, help="Loopback port (127.0.0.1)")
    serve_p.add_argument("--check", action="store_true", help="Validate loopback serve config without blocking")

    sub.add_parser("egress", help="Delegate to unmodified `hermes egress`", add_help=False)
    sub.add_parser("skills", help="Delegate to unmodified `hermes skills`", add_help=False)

    upd_p = sub.add_parser("update", help="Pinned-tag update check (silent auto-update forbidden)")
    upd_p.add_argument("--check", action="store_true", help="Report pinned tag and commit")
    upd_p.add_argument("--target-tag", default=None, help="Validate immutable target release tag (vX.Y.Z)")

    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    # Check passthrough subcommands before top-level flags like --version/-h eat subcommand args.
    args, unknown = parser.parse_known_args(raw_argv)

    if args.version and args.command is None:
        sys.stdout.write(_version_string() + "\n")
        return 0
    if unknown and args.command not in ("acp", "egress", "skills"):
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")

    try:
        v_home = pathlib.Path(args.vajra_home) if args.vajra_home else None
        h_home = pathlib.Path(args.hermes_home) if args.hermes_home else None
        paths = resolve_narad_paths(vajra_home=v_home, explicit_hermes_home=h_home)
        os.environ["HERMES_HOME"] = str(paths.hermes_home)

        if args.command == "doctor":
            report = run_doctor(vajra_home=v_home, explicit_hermes_home=h_home)
            if args.json:
                sys.stdout.write(json.dumps(report, indent=2) + "\n")
            else:
                status = "PASS" if report["ok"] else "FAIL"
                sys.stdout.write(f"NARAD DOCTOR: {status} — {report['version']} ({report['pinned_commit_short']})\n")
                for err in report["errors"]:
                    sys.stderr.write(f"  - {err}\n")
            return 0 if report["ok"] else 1

        if args.command == "acp":
            jailed = jail_acp_root(args.target, args.root)
            extra = [a for a in unknown if a != "--"]
            if args.version:
                extra.append("--version")
            provision_narad_home(paths)
            if "--check" in extra or "--version" in extra:
                return _delegate_hermes(paths, ["acp", *extra], nda_airgap=args.nda_airgap)
            os.chdir(jailed)
            return _delegate_hermes(paths, ["acp", *extra], nda_airgap=args.nda_airgap)

        if args.command == "serve":
            if not (1 <= int(args.port) <= 65535):
                raise NaradError("INVALID_SCHEMA", f"Invalid loopback port: {args.port}")
            provision_narad_home(paths, vd_port=int(args.port))
            if args.check:
                sys.stdout.write(
                    json.dumps(
                        {
                            "ok": True,
                            "bind": "127.0.0.1",
                            "port": int(args.port),
                            "webapp_enabled": False,
                            "hermes_home": str(paths.hermes_home),
                        }
                    )
                    + "\n"
                )
                return 0
            return _delegate_hermes(paths, ["gateway", "run"], nda_airgap=args.nda_airgap)

        if args.command == "egress":
            provision_narad_home(paths)
            extra = [a for a in unknown if a != "--"]
            if args.version:
                extra.append("--version")
            return _delegate_hermes(paths, ["egress", *extra], nda_airgap=args.nda_airgap)

        if args.command == "skills":
            provision_narad_home(paths)
            extra = [a for a in unknown if a != "--"]
            if args.version:
                extra.append("--version")
            return _delegate_hermes(paths, ["skills", *extra], nda_airgap=args.nda_airgap)

        if args.command == "update":
            if args.target_tag:
                valid = validate_pinned_update_tag(args.target_tag)
                sys.stdout.write(
                    json.dumps(
                        {
                            "ok": True,
                            "current_tag": PINNED_HERMES_TAG,
                            "requested_tag": valid,
                            "auto_update": False,
                            "action": "manual_review_required",
                        }
                    )
                    + "\n"
                )
                return 0
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": True,
                        "current_tag": PINNED_HERMES_TAG,
                        "current_commit": PINNED_HERMES_COMMIT,
                        "auto_update": False,
                    }
                )
                + "\n"
            )
            return 0

        parser.print_help()
        return 0
    except NaradError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
