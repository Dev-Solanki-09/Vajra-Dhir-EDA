"""Supervised kicad-cli runner, library discovery, IPC probe, and KiCad10Bridge."""
from __future__ import annotations
import logging
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any
from .cst_store import (
    CasStore,
    DEFAULT_CLI_TIMEOUT_SEC,
    EchoSuppressionRing,
    INSTALL_KICAD_CMD,
    mm_to_nm,
    sha256_text,
)
try:
    from ..supervision import SupervisedProcessGroup
except ImportError:
    from supervision import SupervisedProcessGroup  # type: ignore[no-redef]
from .sexpr import (
    _atom_or_str_val,
    _find_child,
    _find_children,
    parse_sexpr,
)
try:
    from ..reactive_bus import get_reactive_bus
except ImportError:
    from reactive_bus import get_reactive_bus  # type: ignore[no-redef]


def _parse_version_tuple(raw: str) -> tuple[int, ...]:
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", raw or "")
    if not m:
        return (0, 0, 0)
    return tuple(int(x or 0) for x in m.groups())


_KICAD_CLI_CACHE: dict[str, Any] = {}
_KICAD_LIBS_CACHE: dict[str, dict[str, Any]] = {}


def find_kicad_cli(
    repo_root: pathlib.Path | None = None,
    include_system_paths: bool = True,
) -> dict[str, Any]:
    """Detect KiCad 10+ `kicad-cli` in order: env override -> .vd-runtime/kicad/bin -> kicode/sidecar -> OS paths."""
    use_cache = repo_root is None and include_system_paths
    if use_cache and _KICAD_CLI_CACHE.get("installed"):
        cp = _KICAD_CLI_CACHE.get("path")
        if cp and os.path.isfile(cp):
            return dict(_KICAD_CLI_CACHE)

    root = (
        pathlib.Path(repo_root)
        if repo_root is not None
        else pathlib.Path(__file__).resolve().parents[4]
    )
    exe_name = "kicad-cli.exe" if sys.platform == "win32" else "kicad-cli"
    candidates: list[tuple[str, str]] = []

    # 1. Explicit env override (KICAD_CLI / KICAD10_CLI)
    env_cli = os.environ.get("KICAD_CLI") or os.environ.get("KICAD10_CLI")
    if env_cli:
        candidates.append(("tier3_host", env_cli))

    # 2. Local developer shim .vd-runtime/kicad/bin (used ONLY when present on disk)
    dev_shim = root / ".vd-runtime" / "kicad" / "bin" / exe_name
    candidates.append(("tier2_sidecar", str(dev_kicad := dev_shim)))
    _ = dev_kicad

    # 3. Embedded kicode inside .vd-runtime/py312-cad/
    py312_cad = root / ".vd-runtime" / "py312-cad"
    for sub in ("Scripts", "bin", ""):
        p = py312_cad / sub / exe_name if sub else py312_cad / exe_name
        candidates.append(("tier1_kicode", str(p)))

    # 4. third_party/sidecars/kicad-cli/
    sidecar_dir = root / "third_party" / "sidecars" / "kicad-cli"
    for p in (sidecar_dir / exe_name, sidecar_dir / "bin" / exe_name):
        candidates.append(("tier2_sidecar", str(p)))

    # 5. Host PATH + standard OS install directories
    which_cli = shutil.which("kicad-cli")
    if which_cli:
        candidates.append(("tier3_host", which_cli))
    if include_system_paths:
        if sys.platform == "win32":
            local_programs = os.environ.get("LOCALAPPDATA", "")
            if local_programs:
                candidates.extend(
                    [
                        ("tier3_host", os.path.join(local_programs, "Programs", "KiCad", "10.0", "bin", "kicad-cli.exe")),
                        ("tier3_host", os.path.join(local_programs, "Programs", "KiCad", "10", "bin", "kicad-cli.exe")),
                    ]
                )
            candidates.extend(
                [
                    ("tier3_host", r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"),
                    ("tier3_host", r"C:\Program Files\KiCad\10\bin\kicad-cli.exe"),
                    ("tier3_host", r"C:\Program Files\KiCad\9.0\bin\kicad-cli.exe"),
                ]
            )
        elif sys.platform == "darwin":
            candidates.extend(
                [
                    ("tier3_host", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"),
                    ("tier3_host", "/Applications/KiCad.app/Contents/MacOS/kicad-cli"),
                    ("tier3_host", str(pathlib.Path.home() / "Applications" / "KiCad" / "KiCad.app" / "Contents" / "MacOS" / "kicad-cli")),
                ]
            )
        else:
            candidates.extend(
                [
                    ("tier3_host", "/usr/bin/kicad-cli"),
                    ("tier3_host", "/usr/local/bin/kicad-cli"),
                    ("tier3_host", "/snap/kicad/current/usr/bin/kicad-cli"),
                    ("tier3_host", "/var/lib/flatpak/exports/bin/org.kicad.KiCad"),
                    ("tier3_host", str(pathlib.Path.home() / ".local/share/flatpak/exports/bin/org.kicad.KiCad")),
                ]
            )

    for tier, cand in candidates:
        if cand and os.path.isfile(cand):
            try:
                proc = subprocess.run(
                    [cand, "--version"],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10,
                )
                ver_str = (proc.stdout or proc.stderr or "").strip()
                ver_tuple = _parse_version_tuple(ver_str)
                found_cli = {
                    "installed": proc.returncode == 0,
                    "path": cand,
                    "tier": tier,
                    "version": ver_str,
                    "version_tuple": list(ver_tuple),
                    "meets_v10_floor": ver_tuple >= (10, 0, 0),
                    "install_command": INSTALL_KICAD_CMD,
                }
                if use_cache and found_cli["installed"]:
                    _KICAD_CLI_CACHE.clear()
                    _KICAD_CLI_CACHE.update(found_cli)
                return dict(found_cli)
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                return {
                    "installed": False,
                    "path": cand,
                    "tier": tier,
                    "error_code": "TOOL_MISSING_UNVERIFIED",
                    "version": "",
                    "version_tuple": [0, 0, 0],
                    "meets_v10_floor": False,
                    "error": str(exc),
                    "install_command": INSTALL_KICAD_CMD,
                }

    return {
        "installed": False,
        "path": None,
        "tier": "missing",
        "error_code": "TOOL_MISSING_UNVERIFIED",
        "version": None,
        "version_tuple": [0, 0, 0],
        "meets_v10_floor": False,
        "error": f"kicad-cli not found on kicode, sidecar, or host PATH. Install via: {INSTALL_KICAD_CMD}",
        "install_command": INSTALL_KICAD_CMD,
    }


def resolve_kicad10_libraries(repo_root: pathlib.Path | None = None) -> dict[str, Any]:
    """Resolve KICAD10_SYMBOL_DIR, KICAD10_FOOTPRINT_DIR, KICAD10_3DMODEL_DIR dynamically."""
    root = (
        pathlib.Path(repo_root)
        if repo_root
        else pathlib.Path(__file__).resolve().parents[3]
    )
    pack_2a = root / "workers" / "sources" / "pack-2a-pcb-physics"
    local_share = (
        pathlib.Path(os.environ["LOCALAPPDATA"])
        / "Programs"
        / "KiCad"
        / "10.0"
        / "share"
        / "kicad"
        if os.environ.get("LOCALAPPDATA")
        else pathlib.Path("__nonexistent__")
    )
    win_share = pathlib.Path(r"C:\Program Files\KiCad\10.0\share\kicad")
    posix_share = pathlib.Path("/usr/share/kicad")

    def _pick(env_key: str, *cands: pathlib.Path) -> str | None:
        val = os.environ.get(env_key)
        if val and os.path.isdir(val):
            return val
        for c in cands:
            if c.is_dir():
                return str(c)
        return None

    sym_dir = _pick(
        "KICAD10_SYMBOL_DIR",
        pack_2a / "kicad-symbols",
        local_share / "symbols",
        win_share / "symbols",
        posix_share / "symbols",
    )
    fp_dir = _pick(
        "KICAD10_FOOTPRINT_DIR",
        pack_2a / "kicad-footprints",
        local_share / "footprints",
        win_share / "footprints",
        posix_share / "footprints",
    )
    step_dir = _pick(
        "KICAD10_3DMODEL_DIR",
        pack_2a / "kicad-packages3D",
        local_share / "3dmodels",
        win_share / "3dmodels",
        posix_share / "3dmodels",
    )

    # Link installed KiCad 3D STEP root into gitignored pack-2a directory on Windows/POSIX if absent
    link_target = pack_2a / "kicad-packages3D"
    if step_dir and not link_target.exists() and pathlib.Path(step_dir) != link_target:
        try:
            pack_2a.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
                subprocess.run(
                    [comspec, "/c", "mklink", "/J", str(link_target), step_dir],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
            else:
                os.symlink(step_dir, link_target)
        except (OSError, subprocess.SubprocessError) as exc:
            sys.stderr.write(
                f"[kicad_bridge] STEP link notice ({link_target}): {exc}\n"
            )

    return {
        "KICAD10_SYMBOL_DIR": sym_dir,
        "KICAD10_FOOTPRINT_DIR": fp_dir,
        "KICAD10_3DMODEL_DIR": step_dir,
        "pack_2a_root": str(pack_2a),
    }


def _discover_kicad_ipc_endpoint() -> str:
    """Discover KiCad 10 PCB-Editor-only IPC endpoint without invalid Windows temp-file probes."""
    override = os.environ.get("KICAD_API_SOCKET")
    if override:
        return override
    if sys.platform == "win32":
        try:
            for name in sorted(os.listdir(r"\\.\pipe")):
                if name.startswith("kicad-api"):
                    return rf"\\.\pipe\{name}"
        except OSError:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 273)
        return r"\\.\pipe\kicad-api-*"
    tmp_base = pathlib.Path(os.environ.get("TMPDIR") or "/tmp") / "kicad"
    if tmp_base.is_dir():
        for sock_name in ("api.sock", *sorted(p.name for p in tmp_base.glob("api-*.sock"))):
            cand = tmp_base / sock_name
            if cand.exists():
                return str(cand)
    return str(tmp_base / "api.sock")


def probe_kicad_ipc(timeout_ms: int = 250) -> dict[str, Any]:
    """Channel B: Probe optional live KiCad 10 PCB Editor NNG IPC (`kicad-python`)."""
    ipc_endpoint = _discover_kicad_ipc_endpoint()
    api_token = os.environ.get("KICAD_API_TOKEN") or ""
    token_configured = bool(api_token)
    _ = timeout_ms
    try:
        import kipy  # type: ignore
    except ImportError:
        return {
            "scope": "pcb_editor_only",
            "library_installed": False,
            "gui_connected": False,
            "ipc_endpoint": ipc_endpoint,
            "token_configured": token_configured,
            "fallback": "channel_a_sexpr_and_channel_c_cli",
            "detail": "kicad-python (kipy) not installed in active Python runtime",
        }

    try:
        kwargs: dict[str, Any] = {}
        if os.environ.get("KICAD_API_SOCKET"):
            kwargs["socket_path"] = ipc_endpoint
        if api_token:
            kwargs["kicad_token"] = api_token
        try:
            client = kipy.KiCad(**kwargs) if kwargs else kipy.KiCad()
        except TypeError:
            client = kipy.KiCad()
        ver = (
            str(client.get_version()) if hasattr(client, "get_version") else "connected"
        )
        return {
            "scope": "pcb_editor_only",
            "library_installed": True,
            "gui_connected": True,
            "ipc_endpoint": ipc_endpoint,
            "token_configured": token_configured,
            "kicad_ipc_version": ver,
            "fallback": None,
        }
    except Exception as exc:
        if isinstance(exc, KeyboardInterrupt):
            raise
        return {
            "scope": "pcb_editor_only",
            "library_installed": True,
            "gui_connected": False,
            "ipc_endpoint": ipc_endpoint,
            "token_configured": token_configured,
            "fallback": "channel_a_sexpr_and_channel_c_cli",
            "detail": f"KiCad PCB Editor IPC unavailable (non-blocking fail-closed): {exc}",
        }


def kipy_push_commit(message: str = "vajra-dhir-sync") -> dict[str, Any]:
    """Execute a live KiCad 10 NNG IPC `begin_commit()` -> `push_commit()` handshake."""
    try:
        import kipy  # type: ignore
    except ImportError:
        return {
            "committed": False,
            "error_code": "KIPY_NOT_INSTALLED",
            "fallback": "channel_a_sexpr_and_channel_c_cli",
        }
    try:
        client = kipy.KiCad()
        board = client.get_board()
        commit_tok = board.begin_commit()
        board.push_commit(commit_tok, message)
        return {"committed": True, "commit_token": str(commit_tok), "message": message}
    except (OSError, RuntimeError, TimeoutError, ValueError, AttributeError) as exc:
        return {
            "committed": False,
            "error_code": "KIPY_IPC_UNAVAILABLE",
            "detail": str(exc),
            "fallback": "channel_a_sexpr_and_channel_c_cli",
        }



# Channel C: Supervised `kicad-cli` Worker + Canonical Findings + CasStore
# ============================================================================


def _run_kicad_cli(
    args: list[str],
    cwd: pathlib.Path | None = None,
    timeout_sec: float = DEFAULT_CLI_TIMEOUT_SEC,
) -> dict[str, Any]:
    cli_info = find_kicad_cli()
    if not cli_info.get("installed") or not cli_info.get("path"):
        raise FileNotFoundError(
            cli_info.get("error")
            or f"kicad-cli missing. Install via: {INSTALL_KICAD_CMD}"
        )
    cmd = [cli_info["path"], *args]
    libs = resolve_kicad10_libraries()
    env = dict(os.environ)
    for k in ("KICAD10_SYMBOL_DIR", "KICAD10_FOOTPRINT_DIR", "KICAD10_3DMODEL_DIR"):
        if libs.get(k):
            env.setdefault(k, libs[k])
    with (
        tempfile.TemporaryDirectory(prefix="vd_kcfg_") as cfg_tmp,
        SupervisedProcessGroup() as sup,
    ):
        # Isolate KiCad user config dir & detach stdin so Windows GUI/first-run dialogs never hang headless runs
        env["KICAD_CONFIG_HOME"] = cfg_tmp
        orig_spawn = sup.spawn

        def _spawn_captured() -> subprocess.Popen:
            kwargs: dict[str, Any] = {
                "cwd": str(cwd) if cwd else None,
                "env": env,
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
            }
            if sys.platform == "win32":
                proc = subprocess.Popen(cmd, **kwargs)
                if sup._job_handle and sup._k32 is not None:
                    import ctypes
                    from ctypes import wintypes

                    proc_handle = int(getattr(proc, "_handle", 0))
                    if not sup._k32.AssignProcessToJobObject(
                        sup._job_handle, wintypes.HANDLE(proc_handle)
                    ):
                        err = ctypes.get_last_error()
                        proc.kill()
                        raise OSError(err, "AssignProcessToJobObject failed")
            else:
                proc = orig_spawn(cmd, cwd=str(cwd) if cwd else None)
            sup._children.append(proc)
            return proc

        proc = _spawn_captured()
        try:
            out_b, err_b = proc.communicate(timeout=timeout_sec)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            out_b, err_b = proc.communicate()
            raise TimeoutError(
                f"kicad-cli timed out after {timeout_sec}s: {' '.join(args)}"
            ) from exc

        stdout = (out_b or b"").decode("utf-8", errors="replace")
        stderr = (err_b or b"").decode("utf-8", errors="replace")
        return {
            "returncode": proc.returncode,
            "cmd": cmd,
            "stdout": stdout,
            "stderr": stderr,
            "kicad_version": cli_info["version"],
        }


def _normalize_violations(
    raw_report: dict[str, Any],
    con: sqlite3.Connection | None,
    external_system: str,
) -> list[dict[str, Any]]:
    ext_map: dict[str, str] = {}
    if con is not None:
        try:
            rows = con.execute(
                "SELECT external_key, hwir_uuid FROM external_id_map WHERE external_system = ?",
                (external_system,),
            ).fetchall()
            ext_map = {str(r[0]): str(r[1]) for r in rows}
        except sqlite3.Error:
            ext_map = {}

    findings: list[dict[str, Any]] = []

    def _collect(items: list[dict[str, Any]]) -> None:
        for v in items or []:
            sev = str(v.get("severity", "warning")).lower()
            if sev not in ("error", "warning", "info"):
                sev = "warning"
            rule_id = str(v.get("type", "kicad_rule"))
            msg = str(v.get("description", ""))
            v_items = v.get("items") or []
            primary_uuid = None
            pos_nm = {"x_nm": 0, "y_nm": 0}
            if v_items:
                first_item = v_items[0]
                raw_uuid = str(first_item.get("uuid", "") or "")
                primary_uuid = ext_map.get(raw_uuid, raw_uuid or None)
                pos = first_item.get("pos") or {}
                if "x" in pos and "y" in pos:
                    pos_nm = {"x_nm": mm_to_nm(pos["x"]), "y_nm": mm_to_nm(pos["y"])}
            findings.append(
                {
                    "entity_uuid": primary_uuid,
                    "severity": sev,
                    "rule_id": rule_id,
                    "message": msg,
                    "pos_nm": pos_nm,
                }
            )

    _collect(raw_report.get("violations") or [])
    _collect(raw_report.get("unconnected_items") or [])
    _collect(raw_report.get("schematic_parity") or [])
    for sheet in raw_report.get("sheets") or []:
        _collect(sheet.get("violations") or [])

    return findings


class KiCad10Bridge:
    """Unified 3-Channel KiCad 10 Bridge bound to a CasStore and HW-IR SQLite connection."""

    def __init__(self, cas_dir: pathlib.Path = pathlib.Path(".vd-dev/cas")) -> None:
        self.cas = CasStore(cas_dir)
        self.echo_ring = EchoSuppressionRing()

    def status(self) -> dict[str, Any]:
        return {
            "engine": "kicad10-3channel-bridge",
            "pcbnew_in_process": "pcbnew" in sys.modules,
            "channel_a": {
                "mode": "headless_sexpr_hwir_sync",
                "echo_suppression_window_sec": self.echo_ring.window_sec,
                "echo_ring_active_entries": self.echo_ring.active_count(),
            },
            "channel_b": probe_kicad_ipc(),
            "channel_c": find_kicad_cli(),
            "libraries": resolve_kicad10_libraries(),
        }

    def run_erc(
        self, sch_path: pathlib.Path, con: sqlite3.Connection | None = None
    ) -> dict[str, Any]:
        sch_path = pathlib.Path(sch_path).resolve()
        if not sch_path.is_file():
            raise FileNotFoundError(f"Schematic file not found: {sch_path}")
        with tempfile.TemporaryDirectory(prefix="vd_erc_") as tmp:
            out_json = pathlib.Path(tmp) / "erc_report.json"
            try:
                proc_res = _run_kicad_cli(
                    ["sch", "erc", "--format", "json", "-o", str(out_json), str(sch_path)]
                )
            except FileNotFoundError as exc:
                return {
                    "success": False,
                    "channel": "C:kicad-cli",
                    "sch_path": str(sch_path),
                    "passed": False,
                    "error_code": "TOOL_MISSING_UNVERIFIED",
                    "error": str(exc),
                    "error_count": 1,
                    "warning_count": 0,
                    "findings": [
                        {
                            "entity_uuid": None,
                            "severity": "error",
                            "rule_id": "TOOL_MISSING_UNVERIFIED",
                            "message": str(exc),
                            "pos_nm": {"x_nm": 0, "y_nm": 0},
                        }
                    ],
                }
            if not out_json.is_file():
                raise RuntimeError(
                    f"kicad-cli sch erc failed (rc={proc_res['returncode']}): {proc_res['stderr']}"
                )
            raw_report = json.loads(out_json.read_text(encoding="utf-8"))
            cas_meta = self.cas.put_file(out_json)

        findings = _normalize_violations(raw_report, con, "kicad_sch")
        errors = sum(1 for f in findings if f["severity"] == "error")
        warnings = sum(1 for f in findings if f["severity"] == "warning")
        return {
            "success": True,
            "channel": "C:kicad-cli",
            "kicad_version": proc_res["kicad_version"],
            "sch_path": str(sch_path),
            "passed": errors == 0,
            "error_count": errors,
            "warning_count": warnings,
            "findings": findings,
            "cas_artifact": cas_meta,
        }

    def run_drc(
        self, pcb_path: pathlib.Path, con: sqlite3.Connection | None = None
    ) -> dict[str, Any]:
        pcb_path = pathlib.Path(pcb_path).resolve()
        if not pcb_path.is_file():
            raise FileNotFoundError(f"PCB file not found: {pcb_path}")
        with tempfile.TemporaryDirectory(prefix="vd_drc_") as tmp:
            out_json = pathlib.Path(tmp) / "drc_report.json"
            try:
                proc_res = _run_kicad_cli(
                    [
                        "pcb",
                        "drc",
                        "--refill-zones",
                        "--schematic-parity",
                        "--all-track-errors",
                        "--format",
                        "json",
                        "-o",
                        str(out_json),
                        str(pcb_path),
                    ]
                )
            except FileNotFoundError as exc:
                return {
                    "success": False,
                    "channel": "C:kicad-cli",
                    "pcb_path": str(pcb_path),
                    "refill_zones": True,
                    "refill_all_zones": True,
                    "passed": False,
                    "error_code": "TOOL_MISSING_UNVERIFIED",
                    "error": str(exc),
                    "error_count": 1,
                    "warning_count": 0,
                    "findings": [
                        {
                            "entity_uuid": None,
                            "severity": "error",
                            "rule_id": "TOOL_MISSING_UNVERIFIED",
                            "message": str(exc),
                            "pos_nm": {"x_nm": 0, "y_nm": 0},
                        }
                    ],
                }
            if not out_json.is_file():
                raise RuntimeError(
                    f"kicad-cli pcb drc failed (rc={proc_res['returncode']}): {proc_res['stderr']}"
                )
            raw_report = json.loads(out_json.read_text(encoding="utf-8"))
            cas_meta = self.cas.put_file(out_json)

        findings = _normalize_violations(raw_report, con, "kicad_pcb")
        errors = sum(1 for f in findings if f["severity"] == "error")
        warnings = sum(1 for f in findings if f["severity"] == "warning")
        result = {
            "success": True,
            "channel": "C:kicad-cli",
            "kicad_version": proc_res["kicad_version"],
            "pcb_path": str(pcb_path),
            "refill_zones": True,
            "refill_all_zones": True,
            "passed": errors == 0,
            "error_count": errors,
            "warning_count": warnings,
            "findings": findings,
            "cas_artifact": cas_meta,
        }
        get_reactive_bus().publish(
            "drc.completed",
            {
                "pcb_path": str(pcb_path),
                "passed": errors == 0,
                "error_count": errors,
                "warning_count": warnings,
                "refill_zones": True,
                "refill_all_zones": True,
            },
            origin="kicad-cli",
        )
        return result

    def export_netlist(self, sch_path: pathlib.Path) -> dict[str, Any]:
        sch_path = pathlib.Path(sch_path).resolve()
        if not sch_path.is_file():
            raise FileNotFoundError(f"Schematic file not found: {sch_path}")
        with tempfile.TemporaryDirectory(prefix="vd_net_") as tmp:
            out_net = pathlib.Path(tmp) / "netlist.net"
            proc_res = _run_kicad_cli(
                [
                    "sch",
                    "export",
                    "netlist",
                    "--format",
                    "kicadsexpr",
                    "-o",
                    str(out_net),
                    str(sch_path),
                ]
            )
            if proc_res["returncode"] != 0 or not out_net.is_file():
                raise RuntimeError(
                    f"kicad-cli netlist export failed: {proc_res['stderr']}"
                )
            net_text = out_net.read_text(encoding="utf-8")
            cas_meta = self.cas.put_file(out_net)

        trees = parse_sexpr(net_text)
        nets: list[dict[str, Any]] = []
        components: list[dict[str, str]] = []
        if trees:
            root = trees[0]
            comps_blk = _find_child(root, "components")
            if comps_blk:
                for c in _find_children(comps_blk, "comp"):
                    ref_n = _find_child(c, "ref")
                    val_n = _find_child(c, "value")
                    fp_n = _find_child(c, "footprint")
                    components.append(
                        {
                            "ref": _atom_or_str_val(ref_n[1])
                            if (ref_n and len(ref_n) >= 2)
                            else "",
                            "value": _atom_or_str_val(val_n[1])
                            if (val_n and len(val_n) >= 2)
                            else "",
                            "footprint": _atom_or_str_val(fp_n[1])
                            if (fp_n and len(fp_n) >= 2)
                            else "",
                        }
                    )
            nets_blk = _find_child(root, "nets")
            if nets_blk:
                for n in _find_children(nets_blk, "net"):
                    name_n = _find_child(n, "name")
                    nodes = []
                    for nd in _find_children(n, "node"):
                        rn = _find_child(nd, "ref")
                        pn = _find_child(nd, "pin")
                        nodes.append(
                            {
                                "ref": _atom_or_str_val(rn[1])
                                if (rn and len(rn) >= 2)
                                else "",
                                "pin": _atom_or_str_val(pn[1])
                                if (pn and len(pn) >= 2)
                                else "",
                            }
                        )
                    nets.append(
                        {
                            "name": _atom_or_str_val(name_n[1])
                            if (name_n and len(name_n) >= 2)
                            else "",
                            "nodes": nodes,
                        }
                    )

        return {
            "success": True,
            "channel": "C:kicad-cli",
            "kicad_version": proc_res["kicad_version"],
            "component_count": len(components),
            "net_count": len(nets),
            "components": components,
            "nets": nets,
            "cas_artifact": cas_meta,
        }

    def export_gerbers_and_drill(self, pcb_path: pathlib.Path) -> dict[str, Any]:
        pcb_path = pathlib.Path(pcb_path).resolve()
        if not pcb_path.is_file():
            raise FileNotFoundError(f"PCB file not found: {pcb_path}")
        with tempfile.TemporaryDirectory(prefix="vd_gerb_") as tmp:
            out_dir = pathlib.Path(tmp) / "fab"
            out_dir.mkdir(parents=True, exist_ok=True)
            g_res = _run_kicad_cli(
                ["pcb", "export", "gerbers", "-o", str(out_dir) + os.sep, str(pcb_path)]
            )
            if g_res["returncode"] != 0:
                raise RuntimeError(f"kicad-cli gerbers failed: {g_res['stderr']}")
            d_res = _run_kicad_cli(
                ["pcb", "export", "drill", "-o", str(out_dir) + os.sep, str(pcb_path)]
            )
            if d_res["returncode"] != 0:
                raise RuntimeError(f"kicad-cli drill failed: {d_res['stderr']}")
            artifacts = []
            for f in sorted(out_dir.iterdir()):
                if f.is_file() and f.stat().st_size > 0:
                    artifacts.append(self.cas.put_file(f))
            manifest_bytes = json.dumps(
                {"pcb": pcb_path.name, "files": artifacts}, indent=2
            ).encode("utf-8")
            manifest_cas = self.cas.put_bytes(manifest_bytes, ext=".json")
        return {
            "success": len(artifacts) > 0,
            "channel": "C:kicad-cli",
            "kicad_version": g_res["kicad_version"],
            "file_count": len(artifacts),
            "files": artifacts,
            "cas_artifact": manifest_cas,
        }

    def export_gerbers_with_contents(self, pcb_path: pathlib.Path) -> dict[str, Any]:
        pcb_path = pathlib.Path(pcb_path).resolve()
        if not pcb_path.is_file():
            raise FileNotFoundError(f"PCB file not found: {pcb_path}")
        pcb_sha = sha256_text(pcb_path.read_text(encoding="utf-8", errors="replace"))
        with tempfile.TemporaryDirectory(prefix="vd_gerb_txt_") as tmp:
            out_dir = pathlib.Path(tmp) / "fab"
            out_dir.mkdir(parents=True, exist_ok=True)
            g_res = _run_kicad_cli(
                ["pcb", "export", "gerbers", "-o", str(out_dir) + os.sep, str(pcb_path)]
            )
            if g_res["returncode"] != 0:
                raise RuntimeError(f"kicad-cli gerbers failed: {g_res['stderr']}")
            d_res = _run_kicad_cli(
                ["pcb", "export", "drill", "-o", str(out_dir) + os.sep, str(pcb_path)]
            )
            if d_res["returncode"] != 0:
                raise RuntimeError(f"kicad-cli drill failed: {d_res['stderr']}")
            files_out = []
            for f in sorted(out_dir.iterdir()):
                if (
                    f.is_file()
                    and f.stat().st_size > 0
                    and f.suffix.lower()
                    in (
                        ".gbr",
                        ".drl",
                        ".gko",
                        ".gm1",
                        ".gm2",
                        ".gtl",
                        ".gbl",
                        ".gts",
                        ".gbs",
                        ".gto",
                        ".gbo",
                        ".gtp",
                        ".gbp",
                        ".g1",
                        ".g2",
                        ".g3",
                        ".g4",
                    )
                ):
                    meta = self.cas.put_file(f)
                    files_out.append(
                        {
                            "filename": f.name,
                            "sha256": meta["sha256"],
                            "bytes": meta.get(
                                "bytes", meta.get("size_bytes", f.stat().st_size)
                            ),
                            "content": f.read_text(encoding="utf-8", errors="replace"),
                        }
                    )
        return {
            "success": len(files_out) > 0,
            "channel": "C:kicad-cli",
            "kicad_version": g_res["kicad_version"],
            "pcb_sha256": pcb_sha,
            "file_count": len(files_out),
            "files": files_out,
        }

    def export_ipc2581(self, pcb_path: pathlib.Path) -> dict[str, Any]:
        pcb_path = pathlib.Path(pcb_path).resolve()
        if not pcb_path.is_file():
            raise FileNotFoundError(f"PCB file not found: {pcb_path}")
        with tempfile.TemporaryDirectory(prefix="vd_ipc2581_") as tmp:
            out_xml = pathlib.Path(tmp) / f"{pcb_path.stem}.xml"
            res = _run_kicad_cli(
                ["pcb", "export", "ipc2581", "-o", str(out_xml), str(pcb_path)]
            )
            if (
                res["returncode"] != 0
                or not out_xml.is_file()
                or out_xml.stat().st_size == 0
            ):
                raise RuntimeError(f"kicad-cli ipc2581 failed: {res['stderr']}")
            cas_meta = self.cas.put_file(out_xml)
        return {
            "success": True,
            "channel": "C:kicad-cli",
            "kicad_version": res["kicad_version"],
            "format": "IPC-2581",
            "cas_artifact": cas_meta,
        }

    def export_step(
        self, pcb_path: pathlib.Path, subst_models: bool = True
    ) -> dict[str, Any]:
        pcb_path = pathlib.Path(pcb_path).resolve()
        if not pcb_path.is_file():
            raise FileNotFoundError(f"PCB file not found: {pcb_path}")
        with tempfile.TemporaryDirectory(prefix="vd_step_") as tmp:
            out_step = pathlib.Path(tmp) / f"{pcb_path.stem}.step"
            args = ["pcb", "export", "step", "--force"]
            if subst_models:
                args.append("--subst-models")
            args.extend(["-o", str(out_step), str(pcb_path)])
            res = _run_kicad_cli(args)
            if (
                res["returncode"] != 0
                or not out_step.is_file()
                or out_step.stat().st_size == 0
            ):
                raise RuntimeError(f"kicad-cli step export failed: {res['stderr']}")
            cas_meta = self.cas.put_file(out_step)
        return {
            "success": True,
            "channel": "C:kicad-cli",
            "kicad_version": res["kicad_version"],
            "format": "STEP",
            "cas_artifact": cas_meta,
        }

    def export_sch_pdf(self, sch_path: pathlib.Path) -> dict[str, Any]:
        sch_path = pathlib.Path(sch_path).resolve()
        if not sch_path.is_file():
            raise FileNotFoundError(f"Schematic file not found: {sch_path}")
        with tempfile.TemporaryDirectory(prefix="vd_schpdf_") as tmp:
            out_pdf = pathlib.Path(tmp) / f"{sch_path.stem}.pdf"
            res = _run_kicad_cli(
                ["sch", "export", "pdf", "-o", str(out_pdf), str(sch_path)]
            )
            if (
                res["returncode"] != 0
                or not out_pdf.is_file()
                or out_pdf.stat().st_size == 0
            ):
                raise RuntimeError(f"kicad-cli sch pdf export failed: {res['stderr']}")
            cas_meta = self.cas.put_file(out_pdf)
        return {
            "success": True,
            "channel": "C:kicad-cli",
            "kicad_version": res["kicad_version"],
            "format": "PDF",
            "cas_artifact": cas_meta,
        }
