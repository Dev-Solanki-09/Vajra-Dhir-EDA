"""CLI-Anything universal converter & dispatcher over third_party/MANIFEST.lock.json."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence

import click

from cli_anything.vd_common.human_bridge import DEFAULT_DAEMON_URL

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
_DEFAULT_MANIFEST = _REPO_ROOT / "third_party" / "MANIFEST.lock.json"
DEFAULT_CACHE_HARNESS_ROOT = _REPO_ROOT / ".vd-cache" / "harnesses"
_INSTALLED_HARNESSES = ("vajra", "vault", "kicad")
_EXCLUDED_META_TOOLS = {"cli-anything"}

_DOMAIN_WORKSTATION_PANELS: Dict[str, str] = {
    "core": "schematic-2d",
    "pcb": "pcb-2d",
    "routing": "pcb-2d",
    "sim": "waveform-bode",
    "mcad": "viewport-3d",
    "thermal": "hotspot-inspector",
    "asic": "silicon-rtl",
    "photonics": "photonics-layout",
    "electrical": "power-tree",
    "embedded": "firmware-hil",
    "rf": "rf-smith",
    "security": "security-audit",
}


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if not slug or slug[0].isdigit():
        slug = f"tool_{slug}" if slug else "tool"
    return slug


def _domain_panel(domain: str) -> str:
    d = domain.strip().lower()
    for key, panel in _DOMAIN_WORKSTATION_PANELS.items():
        if key in d:
            return panel
    return "workstation-main"


def load_convertible_targets(manifest_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    """Load convertible third_party targets from MANIFEST.lock.json, excluding CLI-Anything itself."""
    target = pathlib.Path(manifest_path) if manifest_path is not None else _DEFAULT_MANIFEST
    data = json.loads(target.read_text(encoding="utf-8"))
    entries = list(data.get("entries") or [])
    return [
        entry
        for entry in entries
        if str(entry.get("name", "")).strip().lower() not in _EXCLUDED_META_TOOLS
    ]


def list_harnesses(
    manifest_path: Optional[pathlib.Path] = None,
    *,
    include_dev_scaffolds: bool = False,
) -> Dict[str, Any]:
    """List verified bespoke harnesses by default; 210 scaffold targets are opt-in dev-only."""
    targets = load_convertible_targets(manifest_path=manifest_path) if include_dev_scaffolds else []
    installed = [
        {
            "project": proj,
            "console_script": f"cli-anything-{proj}",
            "installed": True,
            "harness_tier": "bespoke",
            "backend_integrated": True,
            "skill_path": str(_REPO_ROOT / "skills" / f"cli-anything-{proj}" / "SKILL.md"),
        }
        for proj in _INSTALLED_HARNESSES
    ]
    return {
        "installed": installed,
        "convertible_count": len(targets),
        "convertible_targets": [str(t["name"]) for t in targets],
        "scaffold_tier_metadata": {
            "harness_tier": "scaffold",
            "backend_integrated": False,
        },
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
    slug = _slugify(str(entry["name"]))
    return {
        "project": str(entry["name"]),
        "installed": False,
        "skill_path": None,
        "content": (
            f"# cli-anything-{slug}\n\n"
            f"Run `vd harness convert {entry['name']}` or `vd harness run {entry['name']} info --json` "
            f"to invoke its agent-native + human-integrated Click harness.\n"
        ),
    }


def run_harness(
    project: str,
    args: Sequence[str] = (),
    *,
    json_out: bool = False,
    dry_run: bool = False,
    materialize_root: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    key = project.strip().lower()
    cmd_args = list(args)
    if json_out and "--json" not in cmd_args:
        cmd_args.append("--json")
    if dry_run and "--dry-run" not in cmd_args:
        cmd_args.append("--dry-run")

    env = dict(os.environ)
    pkg_src = str(_REPO_ROOT / "packages" / "vd-cli-anything")
    if key in _INSTALLED_HARNESSES:
        exe = shutil.which(f"cli-anything-{key}")
        if exe:
            argv = [exe, *cmd_args]
        else:
            argv = [sys.executable, "-m", f"cli_anything.{key}.{key}_cli", *cmd_args]
        py_paths = [pkg_src]
    else:
        targets = {str(t.get("name", "")).lower(): t for t in load_convertible_targets()}
        if key not in targets or key in _EXCLUDED_META_TOOLS:
            raise ValueError(f"Target '{project}' is not a convertible integrated project")
        mat_root = pathlib.Path(materialize_root) if materialize_root is not None else DEFAULT_CACHE_HARNESS_ROOT
        raw_name = str(targets[key]["name"])
        slug = _slugify(raw_name)
        expected_cli = mat_root / "cli_anything" / slug / f"{slug}_cli.py"
        if not expected_cli.is_file():
            convert_project_to_harness(raw_name, mat_root)
        argv = [sys.executable, "-m", f"cli_anything.{slug}.{slug}_cli", *cmd_args]
        py_paths = [str(mat_root), pkg_src]

    existing_py = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join([*py_paths, existing_py]) if existing_py else os.pathsep.join(py_paths)
    proc = subprocess.run(argv, capture_output=True, text=True, check=False, env=env)
    return {
        "project": key,
        "argv": argv,
        "returncode": int(proc.returncode),
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def _render_generated_cli(raw_name: str, slug: str, entry: Dict[str, Any]) -> str:
    domain = str(entry.get("domain", "core"))
    tier = str(entry.get("tier", "tier2"))
    mode = str(entry.get("integration_mode", "subprocess"))
    spdx = str(entry.get("spdx", "UNKNOWN"))
    panel = _domain_panel(domain)
    return (
        f'"""Agent-native & human-integrated PEP-420 Click harness for {raw_name}."""\n\n'
        "from __future__ import annotations\n\n"
        "import json\n"
        "import click\n"
        "from cli_anything.vd_common.human_bridge import (\n"
        "    DEFAULT_DAEMON_URL,\n"
        "    emit_preview_sidecar,\n"
        "    sync_to_human_workstation,\n"
        ")\n"
        "from cli_anything.vd_common.repl_skin import build_repl_prompt, common_cli_options, run_repl\n"
        "from cli_anything.vd_common.trajectory import append_trajectory\n"
        "from cli_anything.vd_common.vd_harness_guard import VdGuardContext\n\n\n"
        "@click.group()\n"
        "def cli() -> None:\n"
        f'    """CLI-Anything harness for {raw_name} ({domain}, {mode})."""\n\n\n'
        '@cli.command("info")\n'
        "@common_cli_options\n"
        "def info_cmd(json_out: bool, dry_run: bool, base_rev: int | None, preview_png: str | None) -> None:\n"
        "    with VdGuardContext(base_rev=base_rev, dry_run=dry_run):\n"
        "        payload = {\n"
        f"            'project': {raw_name!r},\n"
        f"            'slug': {slug!r},\n"
        "            'harness_tier': 'scaffold',\n"
        "            'backend_integrated': False,\n"
        f"            'domain': {domain!r},\n"
        f"            'tier': {tier!r},\n"
        f"            'integration_mode': {mode!r},\n"
        f"            'spdx': {spdx!r},\n"
        "            'dry_run': dry_run,\n"
        "            'human_integration': {\n"
        f"                'workstation_panel': {panel!r},\n"
        "                'loopback_url': DEFAULT_DAEMON_URL,\n"
        "                'actor_lock_enforced': True,\n"
        "            },\n"
        "        }\n"
        "        emit_preview_sidecar(preview_png, project=payload['slug'], summary=payload)\n"
        "        click.echo(json.dumps(payload, sort_keys=True) if json_out else json.dumps(payload, indent=2))\n\n\n"
        '@cli.command("status")\n'
        "@common_cli_options\n"
        "def status_cmd(json_out: bool, dry_run: bool, base_rev: int | None, preview_png: str | None) -> None:\n"
        "    with VdGuardContext(base_rev=base_rev, dry_run=dry_run):\n"
        f"        sync_state = sync_to_human_workstation(project={slug!r}, action='status')\n"
        "        payload = {\n"
        f"            'project': {raw_name!r},\n"
        "            'harness_tier': 'scaffold',\n"
        "            'backend_integrated': False,\n"
        f"            'panel': {panel!r},\n"
        "            'dry_run': dry_run,\n"
        "            'human_sync': sync_state,\n"
        "        }\n"
        f"        emit_preview_sidecar(preview_png, project={slug!r}, summary=payload)\n"
        "        click.echo(json.dumps(payload, sort_keys=True) if json_out else json.dumps(payload, indent=2))\n\n\n"
        '@cli.command("sync-ui")\n'
        "@click.option('--action', default='focus')\n"
        "@click.option('--session-id', default='default')\n"
        "@common_cli_options\n"
        "def sync_ui_cmd(\n"
        "    action: str,\n"
        "    session_id: str,\n"
        "    json_out: bool,\n"
        "    dry_run: bool,\n"
        "    base_rev: int | None,\n"
        "    preview_png: str | None,\n"
        ") -> None:\n"
        "    with VdGuardContext(base_rev=base_rev, dry_run=dry_run):\n"
        "        sync_res = sync_to_human_workstation(\n"
        f"            project={slug!r},\n"
        "            action=action,\n"
        f"            payload={{'panel': {panel!r}, 'dry_run': dry_run}},\n"
        "        )\n"
        f"        append_trajectory(session_id, {{'project': {slug!r}, 'cmd': 'sync-ui', 'action': action}})\n"
        f"        emit_preview_sidecar(preview_png, project={slug!r}, summary=sync_res)\n"
        "        click.echo(json.dumps(sync_res, sort_keys=True) if json_out else json.dumps(sync_res, indent=2))\n\n\n"
        '@cli.command("repl")\n'
        "def repl_cmd() -> None:\n"
        f"    rc = run_repl(cli, prompt_text=build_repl_prompt(project={slug!r}))\n"
        "    if rc != 0:\n"
        "        raise click.exceptions.Exit(rc)\n\n\n"
        'if __name__ == "__main__":\n'
        "    cli()\n"
    )


def convert_project_to_harness(
    project: str,
    out_dir: pathlib.Path | str,
    *,
    manifest_path: Optional[pathlib.Path] = None,
    _entry_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate a PEP-420 Click harness + <TARGET>.md + SKILL.md for a locked manifest target."""
    if project.strip().lower() in _EXCLUDED_META_TOOLS:
        raise ValueError("CLI-Anything is the converter toolchain itself and cannot be wrapped as a target")

    entry = _entry_override
    if entry is None:
        targets = {str(t.get("name", "")).lower(): t for t in load_convertible_targets(manifest_path=manifest_path)}
        entry = targets.get(project.strip().lower())
    if entry is None:
        raise ValueError(f"Target '{project}' not found in convertible third_party/MANIFEST.lock.json targets")

    raw_name = str(entry["name"])
    slug = _slugify(raw_name)
    domain = str(entry.get("domain", "core"))
    panel = _domain_panel(domain)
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
    cli_py.write_text(_render_generated_cli(raw_name, slug, entry), encoding="utf-8")

    (tests_dir / "test_core.py").write_text(
        "from __future__ import annotations\n\n"
        "import json\n"
        "from click.testing import CliRunner\n"
        f"from cli_anything.{slug}.{slug}_cli import cli\n\n\n"
        "def test_info_and_human_integration_metadata() -> None:\n"
        "    res = CliRunner().invoke(cli, ['info', '--json'])\n"
        "    assert res.exit_code == 0\n"
        "    payload = json.loads(res.output)\n"
        f"    assert payload['slug'] == {slug!r}\n"
        "    assert payload['human_integration']['actor_lock_enforced'] is True\n",
        encoding="utf-8",
    )

    spec_md = base_dir / f"{raw_name.upper().replace('-', '_')}.md"
    spec_md.write_text(
        f"# `{raw_name}` CLI-Anything Harness Architecture\n\n"
        f"- **Manifest URL:** {entry.get('url', '')}\n"
        f"- **Domain / Tier:** {domain} / {entry.get('tier', 'tier2')}\n"
        f"- **Integration Mode:** {entry.get('integration_mode', 'subprocess')}\n"
        f"- **Workstation Panel:** `{panel}` ({DEFAULT_DAEMON_URL})\n"
        f"- **SPDX:** {entry.get('spdx', 'UNKNOWN')}\n",
        encoding="utf-8",
    )

    skill_md = base_dir / "SKILL.md"
    skill_md.write_text(
        f"---\nname: cli-anything-{slug}\n"
        "harness_tier: scaffold\n"
        "backend_integrated: false\n"
        f"description: Metadata scaffold PEP-420 Click wrapper for {raw_name} ({domain}); not a full backend tool integration.\n---\n\n"
        f"# `cli-anything-{slug}` (Metadata Scaffold)\n\n"
        "- **Harness Tier:** `scaffold` (`backend_integrated: false`)\n"
        f"- **Commands:** `info`, `status`, `sync-ui`, `repl` (`{panel}`).\n",
        encoding="utf-8",
    )

    return {
        "project": raw_name,
        "slug": slug,
        "harness_tier": "scaffold",
        "backend_integrated": False,
        "domain": domain,
        "workstation_panel": panel,
        "package_dir": str(pkg_dir),
        "cli_path": str(cli_py),
        "spec_md": str(spec_md),
        "skill_md": str(skill_md),
    }


def convert_all_targets(
    *,
    out_dir: pathlib.Path | str = DEFAULT_CACHE_HARNESS_ROOT,
    manifest_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Batch-convert every convertible project in third_party/MANIFEST.lock.json into a target directory."""
    targets = load_convertible_targets(manifest_path=manifest_path)
    base_dir = pathlib.Path(out_dir)
    converted: List[str] = []
    for entry in targets:
        raw_name = str(entry["name"])
        convert_project_to_harness(raw_name, base_dir, _entry_override=entry)
        converted.append(raw_name)
    return {
        "out_dir": str(base_dir),
        "converted_count": len(converted),
        "converted_projects": converted,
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
@click.argument("project", required=False, default=None)
@click.option("--all", "convert_all", is_flag=True, default=False, help="Convert all 213 manifest projects into cache.")
@click.option("--out", "out_dir", default=str(DEFAULT_CACHE_HARNESS_ROOT))
@click.option("--json", "json_out", is_flag=True, default=False)
def convert_cmd(project: Optional[str], convert_all: bool, out_dir: str, json_out: bool) -> None:
    try:
        if convert_all:
            res = convert_all_targets(out_dir=pathlib.Path(out_dir))
        else:
            if not project:
                raise ValueError("Provide a <project> name or pass --all")
            res = convert_project_to_harness(project, pathlib.Path(out_dir))
    except ValueError as exc:
        click.echo(json.dumps({"ok": False, "error": str(exc)}), err=True)
        raise click.exceptions.Exit(1) from exc
    click.echo(json.dumps(res, sort_keys=True) if json_out else json.dumps(res, indent=2))


@factory_cli.command("materialize")
@click.argument("project")
@click.option("--out", "out_dir", default=str(DEFAULT_CACHE_HARNESS_ROOT))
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
