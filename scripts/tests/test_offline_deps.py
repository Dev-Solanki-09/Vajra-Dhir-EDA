import json
import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_STAGED_PY314 = (
    REPO_ROOT / ".vd-runtime" / "py314" / "Scripts" / "python.exe"
    if os.name == "nt"
    else REPO_ROOT / ".vd-runtime" / "py314" / "bin" / "python"
)
# Prefer the staged portable runtime when present; on clean CI runners test the active uv Python 3.14 env.
PY314_EXE = _STAGED_PY314 if _STAGED_PY314.is_file() else pathlib.Path(sys.executable)

BILLION_LAUGHS_XML = """<?xml version="1.0"?>
<!DOCTYPE lolz [
 <!ENTITY lol "lol">
 <!ENTITY lol1 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
 <!ENTITY lol2 "&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;">
 <!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">
]>
<lolz>&lol3;</lolz>
"""


def test_py314_mcp_v2_and_cli_deps_installed():
    assert PY314_EXE.is_file(), f"Missing py314 interpreter at {PY314_EXE}"
    probe = (
        "import importlib.metadata as md, sys; "
        "assert sys.version_info[:2] == (3, 14), sys.version; "
        "from mcp import Client; "
        "from mcp.server import MCPServer; "
        "from mcp.shared.exceptions import MCPError; "
        "from mcp.server.apps import Apps; "
        "import click, prompt_toolkit, defusedxml, httpx; "
        "v = tuple(int(x) for x in md.version('mcp').split('.')[:2]); "
        "assert (2, 3) <= v < (3, 0), md.version('mcp'); "
        "print('OK', md.version('mcp'))"
    )
    res = subprocess.run([str(PY314_EXE), "-c", probe], capture_output=True, text=True)
    assert res.returncode == 0, f"py314 probe failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"


def test_defusedxml_blocks_billion_laughs_entity_bomb_on_py314():
    assert PY314_EXE.is_file(), f"Missing py314 interpreter at {PY314_EXE}"
    script = (
        "import defusedxml.ElementTree as ET; "
        "from defusedxml.common import DefusedXmlException; "
        f"payload = {BILLION_LAUGHS_XML!r}; "
        "raised = False\n"
        "try:\n"
        "    ET.fromstring(payload)\n"
        "except DefusedXmlException:\n"
        "    raised = True\n"
        "assert raised, 'defusedxml did not block entity bomb'\n"
        "print('DEFUSED_OK')\n"
    )
    res = subprocess.run([str(PY314_EXE), "-c", script], capture_output=True, text=True)
    assert res.returncode == 0, f"defusedxml entity-bomb check failed:\n{res.stderr}"
    assert "DEFUSED_OK" in res.stdout


def test_enforce_airgap_locks_otel_noop(monkeypatch):
    daemon_src = str(REPO_ROOT / "packages" / "vd-daemon" / "src")
    if daemon_src not in sys.path:
        sys.path.insert(0, daemon_src)
    from egress_guard import enforce_airgap

    monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
    monkeypatch.delenv("OTEL_METRICS_EXPORTER", raising=False)
    monkeypatch.delenv("OTEL_LOGS_EXPORTER", raising=False)
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)

    enforce_airgap()

    assert os.environ.get("OTEL_TRACES_EXPORTER") == "none"
    assert os.environ.get("OTEL_METRICS_EXPORTER") == "none"
    assert os.environ.get("OTEL_LOGS_EXPORTER") == "none"
    assert os.environ.get("OTEL_SDK_DISABLED") == "true"


def test_ts_manifests_migrated_to_mcp_v2_and_zod_v4():
    manifests = [
        REPO_ROOT / "package.json",
        REPO_ROOT / "packages" / "mcp-gateway" / "package.json",
        REPO_ROOT / "apps" / "mcp-apps-ui" / "package.json",
    ]
    required_v2 = [
        "@modelcontextprotocol/server",
        "@modelcontextprotocol/client",
        "@modelcontextprotocol/core",
        "@modelcontextprotocol/node",
    ]
    for path in manifests:
        pkg = json.loads(path.read_text(encoding="utf-8"))
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        assert "@modelcontextprotocol/sdk" not in deps, f"Legacy v1 SDK still in {path}"
        for dep_name in required_v2:
            assert dep_name in deps, f"Missing {dep_name} in {path}"
            assert str(deps[dep_name]).startswith("^2"), f"Expected ^2 for {dep_name} in {path}, got {deps[dep_name]}"
        assert "@modelcontextprotocol/ext-apps" in deps, f"Missing ext-apps in {path}"
        assert str(deps["@modelcontextprotocol/ext-apps"]).startswith("^2"), (
            f"Expected ext-apps ^2 in {path}, got {deps['@modelcontextprotocol/ext-apps']}"
        )
        assert "zod" in deps, f"Missing zod in {path}"
        assert str(deps["zod"]).startswith("^4.2"), f"Expected zod ^4.2.x in {path}, got {deps['zod']}"

    gateway_tsc = json.loads((REPO_ROOT / "packages" / "mcp-gateway" / "tsconfig.json").read_text(encoding="utf-8"))
    assert "node" in gateway_tsc.get("compilerOptions", {}).get("types", []), (
        "Expected 'node' in compilerOptions.types of packages/mcp-gateway/tsconfig.json"
    )
    apps_tsc = json.loads((REPO_ROOT / "apps" / "mcp-apps-ui" / "tsconfig.json").read_text(encoding="utf-8"))
    apps_types = apps_tsc.get("compilerOptions", {}).get("types")
    assert apps_types is None or "node" in apps_types, (
        "apps/mcp-apps-ui/tsconfig.json must not exclude @types/node"
    )


def test_offline_pnpm_store_pinned_on_d_drive():
    npmrc = REPO_ROOT / ".npmrc"
    assert npmrc.is_file(), "Missing .npmrc pinning store-dir on D:/"
    txt = npmrc.read_text(encoding="utf-8")
    assert "store-dir=" in txt
    assert "D:/Vajra-Dhir-EDA/.vd-cache/pnpm-store" in txt


def test_cross_os_workflow_superseding_adr_and_gate25_ledger():
    wf = REPO_ROOT / ".github" / "workflows" / "phase3-cross-os.yml"
    assert wf.is_file(), f"Missing {wf}"
    wf_txt = wf.read_text(encoding="utf-8")
    for token in ("windows-latest", "macos-latest", "ubuntu-latest", "kicad", "cargo test", "pytest", "tauri"):
        assert token in wf_txt, f"Missing {token!r} in {wf}"

    adr_dir = REPO_ROOT / "docs" / "architecture" / "adr"
    for adr_name in (
        "0001-rust-single-authority.md",
        "0002-hermes-narad-wrapper.md",
        "0003-flat-engine-transport.md",
        "0004-gpl3-unified-licensing.md",
    ):
        assert (adr_dir / adr_name).is_file(), f"Missing ADR: {adr_name}"

    ledger = json.loads((REPO_ROOT / ".vajra-dev" / "LEDGER.json").read_text(encoding="utf-8"))
    raw_tasks = ledger.get("tasks", [])
    tasks_by_id = {t["id"]: t for t in raw_tasks} if isinstance(raw_tasks, list) else raw_tasks
    assert len(tasks_by_id) >= 60, f"Expected >= 60 tasks in LEDGER.json, got {len(tasks_by_id)}"
    assert "S4.04" in tasks_by_id and tasks_by_id["S4.04"]["status"] == "DONE"
