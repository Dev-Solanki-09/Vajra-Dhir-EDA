"""CLI-Anything target converter & dispatcher over third_party/MANIFEST.lock.json."""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence

import click

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
_DEFAULT_MANIFEST = _REPO_ROOT / "third_party" / "MANIFEST.lock.json"
_INSTALLED_HARNESSES = ("vajra", "vault", "kicad")
_EXCLUDED_META_TOOLS = {"cli-anything"}


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if not slug or slug[0].isdigit():
        slug = f"tool_{slug}" if slug else "tool"
    return slug


def load_convertible_targets(manifest_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    """Load convertible third_party targets from MANIFEST.lock.json, excluding CLI-Anything itself."""
    target = pathlib.Path(manifest_path) if manifest_path is not None else _DEFAULT_MANIFEST
    data = json.loads(target.read_text(encoding="utf-8"))
    entries = list(data.get("entries") or [])
    filtered = [
        entry
        for entry in entries
        if str(entry.get("name", "")).strip().lower() not in _EXCLUDED_META_TOOLS
    ]
    return filtered


def list_harnesses(manifest_path: Optional[pathlib.Path] = None) -> Dict[str, Any]:
    targets = load_convertible_targets(manifest_path=manifest_path)
    installed = [
        {
            "project": proj,
            "console_script": f"cli-anything-{proj}",
            "installed": True,
            "skill_path": str(_REPO_ROOT / "skills" / f"cli-anything-{proj}" / "SKILL.md"),
        }
        for proj in _INSTALLED_HARNESSES
    ]
    return {
        "installed": installed,
        "convertible_count": len(targets),
        "convertible_targets": [str(t["name"]) for t in targets],
    }


def get_harness_skill(project: str) -> Dict[str, Any]:
    key = project.strip().lower()
    skill_path = _REPO_ROOT / "skills" / f"cli-anything-{key}" / "SKILL.md"
    if skill_path.is_file():
        return {
            "project": key,
            "installed": True,
            "skill_path": str(skill_path),
            "content": skill_path.read_text(encoding="utf-8"),
        }
    targets = {str(t.get("name", "")).lower(): t for t in load_convertible_targets()}
    if key not in targets:
        raise ValueError(f"Unknown or non-convertible project '{project}'")
    entry = targets[key]
    return {
        "project": str(entry["name"]),
        "installed": False,
        "skill_path": None,
        "content": (
            f"# cli-anything-{_slugify(str(entry['name']))}\n\n"
            f"Run `vd harness convert {entry['name']}` to materialize a PEP-420 Click harness.\n"
        ),
    }


def run_harness(
    project: str,
    args: Sequence[str] = (),
    *,
    json_out: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    key = project.strip().lower()
    if key not in _INSTALLED_HARNESSES:
        raise ValueError(
            f"Harness '{project}' is not pre-installed. Available: {', '.join(_INSTALLED_HARNESSES)}; "
            f"run `vd harness convert {project}` to generate a PEP-420 skeleton."
        )
    cmd_args = list(args)
    if json_out and "--json" not in cmd_args:
        cmd_args.append("--json")
    if dry_run and "--dry-run" not in cmd_args:
        cmd_args.append("--dry-run")

    exe = shutil.which(f"cli-anything-{key}")
    if exe:
        argv = [exe, *cmd_args]
    else:
        argv = [sys.executable, "-m", f"cli_anything.{key}.{key}_cli", *cmd_args]

    proc = subprocess.run(argv, capture_output=True, text=True, check=False)
    return {
        "project": key,
        "argv": argv,
        "returncode": int(proc.returncode),
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def convert_project_to_harness(
    project: str,
    out_dir: pathlib.Path | str,
    *,
    manifest_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Generate a PEP-420 Click harness skeleton + <TARGET>.md + SKILL.md for a locked manifest target."""
    if project.strip().lower() in _EXCLUDED_META_TOOLS:
        raise ValueError("CLI-Anything is the converter toolchain itself and cannot be wrapped as a target")

    targets = {str(t.get("name", "")).lower(): t for t in load_convertible_targets(manifest_path=manifest_path)}
    entry = targets.get(project.strip().lower())
    if entry is None:
        raise ValueError(f"Target '{project}' not found in convertible third_party/MANIFEST.lock.json targets")

    raw_name = str(entry["name"])
    slug = _slugify(raw_name)
    base_dir = pathlib.Path(out_dir)
    pkg_dir = base_dir / "cli_anything" / slug
    core_dir = pkg_dir / "core"
    tests_dir = pkg_dir / "tests"
    core_dir.mkdir(parents=True, exist_ok=True)
    tests_dir.mkdir(parents=True, exist_ok=True)

    # Strict PEP-420: never emit cli_anything/__init__.py
    (pkg_dir / "__init__.py").write_text(f'"""PEP-420 Click harness for {raw_name}."""\n', encoding="utf-8")
    (core_dir / "__init__.py").write_text('"""Core backend adapter."""\n', encoding="utf-8")

    cli_py = pkg_dir / f"{slug}_cli.py"
    cli_py.write_text(
        f'"""Agent-native Click CLI for {raw_name}."""\n\n'
        "from __future__ import annotations\n\n"
        "import json\n"
        "import click\n"
        "from cli_anything.vd_common.repl_skin import build_repl_prompt, common_cli_options, run_repl\n\n\n"
        "@click.group()\n"
        "def cli() -> None:\n"
        f'    """CLI-Anything harness for {raw_name}."""\n\n\n'
        '@cli.command("info")\n'
        "@common_cli_options\n"
        "def info_cmd(json_out: bool, dry_run: bool, base_rev: int | None, preview_png: str | None) -> None:\n"
        "    _ = (base_rev, preview_png)\n"
        f'    payload = {{"project": {raw_name!r}, "slug": {slug!r}, "dry_run": dry_run, "spdx": {str(entry.get("spdx", "UNKNOWN"))!r}}}\n'
        "    click.echo(json.dumps(payload, sort_keys=True) if json_out else json.dumps(payload, indent=2))\n\n\n"
        '@cli.command("repl")\n'
        "def repl_cmd() -> None:\n"
        f"    rc = run_repl(cli, prompt_text=build_repl_prompt(project={slug!r}))\n"
        "    if rc != 0:\n"
        "        raise click.exceptions.Exit(rc)\n",
        encoding="utf-8",
    )

    (tests_dir / "test_core.py").write_text(
        "from __future__ import annotations\n\n"
        "import json\n"
        "from click.testing import CliRunner\n"
        f"from cli_anything.{slug}.{slug}_cli import cli\n\n\n"
        "def test_info_command() -> None:\n"
        "    res = CliRunner().invoke(cli, ['info', '--json'])\n"
        "    assert res.exit_code == 0\n"
        f"    assert json.loads(res.output)['slug'] == {slug!r}\n",
        encoding="utf-8",
    )

    spec_md = base_dir / f"{raw_name.upper().replace('-', '_')}.md"
    spec_md.write_text(
        f"# `{raw_name}` CLI-Anything Harness Architecture\n\n"
        f"- **Manifest URL:** {entry.get('url', '')}\n"
        f"- **Integration Mode:** {entry.get('integration_mode', 'subprocess')}\n"
        f"- **SPDX:** {entry.get('spdx', 'UNKNOWN')}\n",
        encoding="utf-8",
    )

    skill_md = base_dir / "SKILL.md"
    skill_md.write_text(
        f"---\nname: cli-anything-{slug}\n"
        f"description: Generated PEP-420 Click harness for {raw_name}.\n---\n\n"
        f"# `cli-anything-{slug}`\n\nGenerated via `vd harness convert {raw_name}`.\n",
        encoding="utf-8",
    )

    return {
        "project": raw_name,
        "slug": slug,
        "package_dir": str(pkg_dir),
        "cli_path": str(cli_py),
        "spec_md": str(spec_md),
        "skill_md": str(skill_md),
    }


materialize_harness = convert_project_to_harness


@click.group()
def factory_cli() -> None:
    """Dispatcher CLI invoked by `vd harness list|run|skill|convert|materialize`."""


@factory_cli.command("list")
@click.option("--json", "json_out", is_flag=True, default=False)
def list_cmd(json_out: bool) -> None:
    res = list_harnesses()
    click.echo(json.dumps(res, sort_keys=True) if json_out else json.dumps(res, indent=2))


@factory_cli.command("skill")
@click.argument("project")
@click.option("--json", "json_out", is_flag=True, default=False)
def skill_cmd(project: str, json_out: bool) -> None:
    try:
        res = get_harness_skill(project)
    except ValueError as exc:
        click.echo(json.dumps({"ok": False, "error": str(exc)}), err=True)
        raise click.exceptions.Exit(1) from exc
    if json_out:
        click.echo(json.dumps(res, sort_keys=True))
    else:
        click.echo(res["content"])


@factory_cli.command("convert")
@click.argument("project")
@click.option("--out", "out_dir", default=".")
@click.option("--json", "json_out", is_flag=True, default=False)
def convert_cmd(project: str, out_dir: str, json_out: bool) -> None:
    try:
        res = convert_project_to_harness(project, pathlib.Path(out_dir))
    except ValueError as exc:
        click.echo(json.dumps({"ok": False, "error": str(exc)}), err=True)
        raise click.exceptions.Exit(1) from exc
    click.echo(json.dumps(res, sort_keys=True) if json_out else json.dumps(res, indent=2))


@factory_cli.command("materialize")
@click.argument("project")
@click.option("--out", "out_dir", default=".")
@click.option("--json", "json_out", is_flag=True, default=False)
def materialize_cmd(project: str, out_dir: str, json_out: bool) -> None:
    try:
        res = materialize_harness(project, pathlib.Path(out_dir))
    except ValueError as exc:
        click.echo(json.dumps({"ok": False, "error": str(exc)}), err=True)
        raise click.exceptions.Exit(1) from exc
    click.echo(json.dumps(res, sort_keys=True) if json_out else json.dumps(res, indent=2))


@factory_cli.command("run", context_settings={"ignore_unknown_options": True, "allow_extra_args": True})
@click.argument("project")
@click.option("--json", "json_out", is_flag=True, default=False)
@click.option("--dry-run", is_flag=True, default=False)
@click.pass_context
def run_cmd(ctx: click.Context, project: str, json_out: bool, dry_run: bool) -> None:
    try:
        res = run_harness(project, ctx.args, json_out=json_out, dry_run=dry_run)
    except ValueError as exc:
        click.echo(json.dumps({"ok": False, "error": str(exc)}), err=True)
        raise click.exceptions.Exit(1) from exc
    if res["stdout"]:
        click.echo(res["stdout"], nl=False)
    if res["stderr"]:
        click.echo(res["stderr"], nl=False, err=True)
    if res["returncode"] != 0:
        raise click.exceptions.Exit(res["returncode"])


if __name__ == "__main__":
    factory_cli()
