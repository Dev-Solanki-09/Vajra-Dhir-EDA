"""Stateless MCP 2026-07-28 Server (mcp>=2.3.0 MCPServer), SEP-2322/2663 Tasks & Apps Integration."""

from __future__ import annotations

import asyncio
import datetime
import hmac
import json
import pathlib
import secrets
import sqlite3
import sys
import time
from typing import Any, Dict, List, Literal, Optional, Tuple

import mcp.types as mt
from mcp.server import MCPServer
from mcp.server.apps import APP_MIME_TYPE, Apps, ResourceCsp
from mcp.server.extension import Extension, MethodBinding
from mcp.server.subscriptions import InMemorySubscriptionBus
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

try:
    from .board_store import load_snapshot, run_deterministic_verify
    from .broker import (
        HandleNotFoundError,
        commit_tx as broker_commit_tx,
        create_elicitation_handle,
        create_task_handle,
        ensure_mcp_handle_tables,
        get_task_handle,
        request_task_cancel,
        resolve_elicitation_handle,
        update_task_handle,
    )
    from .propagator import _STAGE_FRESHNESS, dispatch_session_ui_rpc
    from .acp_orchestrator import check_agent_role_capability
    from .owasp_sanitizer import DEFAULT_MCP_AUDIT_LOG, sanitize_tool_args
    from .plugin_host import get_plugin_mcp_tools, get_plugin_ui_resources, invoke_plugin_tool, scan_plugins
except ImportError:
    from board_store import load_snapshot, run_deterministic_verify  # type: ignore[no-redef]
    from broker import (  # type: ignore[no-redef]
        HandleNotFoundError,
        commit_tx as broker_commit_tx,
        create_elicitation_handle,
        create_task_handle,
        ensure_mcp_handle_tables,
        get_task_handle,
        request_task_cancel,
        resolve_elicitation_handle,
        update_task_handle,
    )
    from propagator import _STAGE_FRESHNESS, dispatch_session_ui_rpc  # type: ignore[no-redef]
    from acp_orchestrator import check_agent_role_capability  # type: ignore[no-redef]
    from owasp_sanitizer import DEFAULT_MCP_AUDIT_LOG, sanitize_tool_args  # type: ignore[no-redef]
    from plugin_host import get_plugin_mcp_tools, get_plugin_ui_resources, invoke_plugin_tool, scan_plugins  # type: ignore[no-redef]

CANONICAL_12_VERBS: Tuple[str, ...] = (
    "hw_discover",
    "hw_inspect",
    "hw_patch",
    "hw_lock",
    "hw_compile",
    "hw_verify",
    "hw_simulate",
    "hw_layout",
    "hw_signoff",
    "hw_firmware",
    "hw_export",
    "hw_diff",
)
UI_VERBS: Tuple[str, ...] = ("ui_get_state", "ui_navigate", "ui_capture_viewport", "ui_execute_command")
DEPRECATED_SEP2577_METHODS: Tuple[str, ...] = ("sampling/createMessage", "roots/list", "logging/setLevel")

TOOL_POLICY_TIERS: Dict[str, str] = {
    "hw_discover": "read_only",
    "hw_inspect": "read_only",
    "hw_diff": "read_only",
    "ui_get_state": "read_only",
    "ui_capture_viewport": "read_only",
    "hw_patch": "edit",
    "hw_lock": "edit",
    "hw_compile": "edit",
    "hw_layout": "edit",
    "hw_firmware": "edit",
    "ui_navigate": "edit",
    "ui_execute_command": "edit",
    "hw_verify": "verify",
    "hw_simulate": "verify",
    "hw_export": "release_human_gated",
    "hw_signoff": "release_human_gated",
}

CORE_TOOL_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "hw_discover": {"description": "Search workspace components, tools, and parts/datasheets.", "read_only": True, "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}},
    "hw_inspect": {"description": "Read canonical live HW-IR state, rev_id, and metrics.", "read_only": True, "inputSchema": {"type": "object", "properties": {"refdes": {"type": "string"}}}},
    "hw_patch": {"description": "Commit atomic HardwarePatch ops via broker with lock protection.", "read_only": False, "inputSchema": {"type": "object", "properties": {"ops": {"type": "array"}, "summary": {"type": "string"}, "actor_kind": {"type": "string"}}}},
    "hw_lock": {"description": "Set human lock state on an entity (requires human principal to unlock).", "read_only": False, "inputSchema": {"type": "object", "properties": {"refdes": {"type": "string"}, "locked": {"type": "boolean"}}}},
    "hw_compile": {"description": "Compile active design schematics / atopile / enclosures.", "read_only": False, "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}}}},
    "hw_verify": {"description": "Run ERC/DRC/EE Audit/2581check deterministic verification.", "read_only": True, "inputSchema": {"type": "object", "properties": {"suite": {"type": "string"}}}},
    "hw_simulate": {"description": "Run SPICE behavioral or PI/thermal simulation.", "read_only": True, "inputSchema": {"type": "object", "properties": {"mode": {"type": "string"}}}},
    "hw_layout": {"description": "Invoke routing / Gerber inspection.", "read_only": False, "inputSchema": {"type": "object", "properties": {"mode": {"type": "string"}}}},
    "hw_signoff": {"description": "Gate 8 Human Cryptographic Signoff (fails closed unless human principal).", "read_only": False, "inputSchema": {"type": "object", "properties": {"actor": {"type": "string"}, "actor_role": {"type": "string"}, "human_confirmed": {"type": "boolean"}}}},
    "hw_firmware": {"description": "Inspect/verify MCU co-sim firmware status.", "read_only": False, "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}}}},
    "hw_export": {"description": "Build manufacturing bundle (human-gated release).", "read_only": False, "inputSchema": {"type": "object", "properties": {"format": {"type": "string"}}}},
    "hw_diff": {"description": "Compute revision delta since rev_id.", "read_only": True, "inputSchema": {"type": "object", "properties": {"since_rev": {"type": "integer"}}}},
    "ui_get_state": {"description": "Read live GUI state over multiplexed /ws/session.", "read_only": True, "inputSchema": {"type": "object", "properties": {}}},
    "ui_navigate": {"description": "Navigate workstation GUI to a workspace preset or Dockview panel.", "read_only": False, "inputSchema": {"type": "object", "properties": {"panelId": {"type": "string"}, "workspace": {"type": "string"}}}},
    "ui_capture_viewport": {"description": "Capture current viewport metadata & PNG (<=1280px).", "read_only": True, "inputSchema": {"type": "object", "properties": {"maxWidthPx": {"type": "integer"}}}},
    "ui_execute_command": {"description": "Execute a CommandBus action inside running GUI workstation.", "read_only": False, "inputSchema": {"type": "object", "properties": {"commandId": {"type": "string"}, "args": {"type": "object"}}}},
}


class TaskUpdateParams(mt.RequestParams):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="allow")

    task_id: str
    status: Optional[str] = None
    status_message: Optional[str] = None
    result_or_error: Optional[Dict[str, Any]] = None


class TaskUpdateRequest(mt.Request[TaskUpdateParams, Literal["tasks/update"]]):
    method: Literal["tasks/update"] = "tasks/update"
    params: TaskUpdateParams


class TaskModelResult(mt.Result):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="allow")

    task_id: str
    status: str
    status_message: Optional[str] = None
    created_at: str
    last_updated_at: str
    ttl: int
    poll_interval: Optional[int] = Field(default=1000)


class McpToolResult(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="allow")

    ok: bool = True
    evidence_source: str = "vd-daemon:mcp2026"


def validate_mcp_http_headers(
    headers: Dict[str, Any] | Any,
    *,
    principal: str = "agent",
) -> Tuple[bool, Dict[str, Any]]:
    """Enforce `Mcp-Method` / `Mcp-Name` policy tiers on HTTP `/mcp` requests."""
    if headers is not None and hasattr(headers, "get"):
        mcp_method = str(headers.get("Mcp-Method") or "").strip()
        mcp_name = str(headers.get("Mcp-Name") or "").strip()
    else:
        mcp_method = ""
        mcp_name = ""

    eff_principal = str(principal or "agent").strip().lower()
    if mcp_method in DEPRECATED_SEP2577_METHODS or mcp_method in ("tasks/list", "tasks/result"):
        return False, {"status_code": 403, "error_code": "MCP_METHOD_FORBIDDEN", "message": f"Method '{mcp_method}' disabled"}

    if mcp_name:
        tier = TOOL_POLICY_TIERS.get(mcp_name, "verify")
        if tier == "release_human_gated" and eff_principal != "human":
            return False, {
                "status_code": 403,
                "error_code": "HUMAN_PRINCIPAL_REQUIRED",
                "message": f"Tool '{mcp_name}' is release_human_gated and requires human principal",
            }
    return True, {"status_code": 200, "policy_tier": TOOL_POLICY_TIERS.get(mcp_name, "read_only")}


def _iso_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class Tasks2026Extension(Extension):
    """SEP-2663 Durable Task Extension (`tasks/get`, `tasks/update`, `tasks/cancel` ONLY)."""

    identifier = "io.modelcontextprotocol/tasks"

    def __init__(
        self,
        con: Optional[sqlite3.Connection],
        *,
        principal_id: str = "agent",
        lock_path: Optional[pathlib.Path] = None,
    ) -> None:
        self.con = con
        self.principal_id = str(principal_id or "agent")
        self.lock_path = lock_path

    def settings(self) -> Dict[str, Any]:
        # Intentionally advertise ONLY get/update/cancel (never list/result)
        return {"requests": {"tools": {"call": {}}}, "update": {}, "cancel": {}}

    def _require_con(self) -> sqlite3.Connection:
        if self.con is None:
            raise MCPError(mt.ErrorData(code=-32002, message="Handle not found"))
        return self.con

    def methods(self) -> List[MethodBinding[Any, Any]]:
        async def handle_get(ctx: Any, params: mt.GetTaskRequestParams) -> mt.GetTaskResult:
            _ = ctx
            con = self._require_con()
            try:
                row = get_task_handle(con, params.task_id, self.principal_id)
            except HandleNotFoundError as exc:
                raise MCPError(mt.ErrorData(code=-32002, message="Handle not found")) from exc
            return mt.GetTaskResult(
                task_id=row["task_id"],
                status=row["status"],
                status_message=f"rev={row['rev_id']}",
                created_at=row["expires_at_utc"],
                last_updated_at=_iso_now(),
                ttl=int(row["ttl_ms"]),
                poll_interval=1000,
            )

        async def handle_update(ctx: Any, params: TaskUpdateParams) -> TaskModelResult:
            _ = ctx
            con = self._require_con()
            try:
                row = update_task_handle(
                    con,
                    params.task_id,
                    self.principal_id,
                    status=params.status,
                    result_or_error=params.result_or_error,
                    lock_path=self.lock_path,
                )
            except HandleNotFoundError as exc:
                raise MCPError(mt.ErrorData(code=-32002, message="Handle not found")) from exc
            return TaskModelResult(
                task_id=row["task_id"],
                status=row["status"],
                status_message=params.status_message or f"rev={row['rev_id']}",
                created_at=row["expires_at_utc"],
                last_updated_at=_iso_now(),
                ttl=int(row["ttl_ms"]),
            )

        async def handle_cancel(ctx: Any, params: mt.CancelTaskRequestParams) -> mt.EmptyResult:
            _ = ctx
            con = self._require_con()
            try:
                request_task_cancel(con, params.task_id, self.principal_id, lock_path=self.lock_path)
            except HandleNotFoundError as exc:
                raise MCPError(mt.ErrorData(code=-32002, message="Handle not found")) from exc
            # Cooperative empty acknowledgement; never emit notifications/cancelled
            return mt.EmptyResult()

        return [
            MethodBinding("tasks/get", mt.GetTaskRequestParams, handle_get),
            MethodBinding("tasks/update", TaskUpdateParams, handle_update),
            MethodBinding("tasks/cancel", mt.CancelTaskRequestParams, handle_cancel),
        ]


class SkillListItemModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    skill_id: str = Field(..., alias="skillId")
    uri: str
    description: str
    bundle_sha256: str = Field(..., alias="bundleSha256")
    file_count: int = Field(..., alias="fileCount")
    total_bytes: int = Field(..., alias="totalBytes")
    tier: str
    pinned_match: bool = Field(..., alias="pinnedMatch")
    scripts_allowed: bool = Field(..., alias="scriptsAllowed")


class SkillsListResult(mt.Result):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    skills: List[SkillListItemModel]
    ttl_ms: int = Field(default=30_000, alias="ttlMs")
    cache_scope: str = Field(default="workspace", alias="cacheScope")


def extract_traceparent(meta: Optional[Dict[str, Any]]) -> Optional[str]:
    """Extract and validate W3C `traceparent` from MCP `_meta` envelope."""
    import re

    if not meta or not isinstance(meta, dict):
        return None
    raw = str(meta.get("traceparent") or "").strip()
    if re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}", raw):
        return raw
    return None


class SkillGetParams(mt.RequestParams):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    skill_id: str = Field(..., alias="skillId")


class SkillGetResult(mt.Result):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    skill_id: str = Field(..., alias="skillId")
    uri: str
    description: str
    bundle_sha256: str = Field(..., alias="bundleSha256")
    file_count: int = Field(..., alias="fileCount")
    total_bytes: int = Field(..., alias="totalBytes")
    files: Dict[str, str]
    tier: str
    pinned_match: bool = Field(..., alias="pinnedMatch")
    scripts_allowed: bool = Field(..., alias="scriptsAllowed")
    body: str


class Skills2026Extension(Extension):
    """SEP-2640 Skills Extension (`skills/list`, `skills/get`, `skill://`) with local fallback."""

    identifier = "io.modelcontextprotocol/skills"

    def __init__(
        self,
        *,
        skills_roots: Optional[List[pathlib.Path]] = None,
        manifest_path: Optional[pathlib.Path] = None,
    ) -> None:
        repo_root = pathlib.Path(__file__).resolve().parents[3]
        self.skills_roots = skills_roots if skills_roots is not None else [repo_root / ".agents" / "skills"]
        self.manifest_path = manifest_path if manifest_path is not None else repo_root / "AGENT_MANIFEST.toml"

    def _load_narad_skills(self) -> Tuple[Any, Any, Any]:
        narad_root = pathlib.Path(__file__).resolve().parents[3] / "packages" / "narad-core"
        if str(narad_root) not in sys.path:
            sys.path.insert(0, str(narad_root))
        from narad_core.skill_governance import load_tier0_pinned_hashes_from_manifest
        from narad_core.skills import get_sep2640_skill, list_sep2640_skills

        return list_sep2640_skills, get_sep2640_skill, load_tier0_pinned_hashes_from_manifest

    def settings(self) -> Dict[str, Any]:
        return {"list": {}, "get": {}, "scheme": "skill"}

    def methods(self) -> List[MethodBinding[Any, Any]]:
        async def handle_list(ctx: Any, params: Optional[mt.RequestParams] = None) -> SkillsListResult:
            _ = (ctx, params)
            list_fn, _, load_pins_fn = self._load_narad_skills()
            pins = load_pins_fn(self.manifest_path)
            raw_items = list_fn(self.skills_roots, pinned_hashes=pins)
            items = [
                SkillListItemModel.model_validate({
                    "skillId": item["skill_id"],
                    "uri": item["uri"],
                    "description": item["description"],
                    "bundleSha256": item["bundle_sha256"],
                    "fileCount": item["file_count"],
                    "totalBytes": item["total_bytes"],
                    "tier": item["tier"],
                    "pinnedMatch": item["pinned_match"],
                    "scriptsAllowed": item["scripts_allowed"],
                })
                for item in raw_items
            ]
            return SkillsListResult(skills=items)

        async def handle_get(ctx: Any, params: SkillGetParams) -> SkillGetResult:
            _ = ctx
            _, get_fn, load_pins_fn = self._load_narad_skills()
            pins = load_pins_fn(self.manifest_path)
            entry = get_fn(params.skill_id, self.skills_roots, pinned_hashes=pins)
            if entry is None:
                raise MCPError(mt.ErrorData(code=-32002, message="Skill not found"))
            return SkillGetResult.model_validate({
                "skillId": entry["skill_id"],
                "uri": entry["uri"],
                "description": entry["description"],
                "bundleSha256": entry["bundle_sha256"],
                "fileCount": entry["file_count"],
                "totalBytes": entry["total_bytes"],
                "files": entry["files"],
                "tier": entry["tier"],
                "pinnedMatch": entry["pinned_match"],
                "scriptsAllowed": entry["scripts_allowed"],
                "body": entry["body"],
            })

        return [
            MethodBinding("skills/list", mt.RequestParams, handle_list),
            MethodBinding("skills/get", SkillGetParams, handle_get),
        ]


def create_durable_task_and_elicitation(
    con: sqlite3.Connection,
    *,
    principal_id: str,
    rev_id: int,
    summary: str,
    action: str,
    url_base: str = "http://127.0.0.1:41900",
    ttl_ms: int = 300_000,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Persist durable task & URL elicitation rows in broker BEFORE returning CreateTaskResult."""
    task_row = create_task_handle(
        con,
        principal_id=principal_id,
        rev_id=rev_id,
        ttl_ms=ttl_ms,
        input_requests=[],
        lock_path=lock_path,
    )
    approval_token = secrets.token_urlsafe(24)
    elicit_row = create_elicitation_handle(
        con,
        principal_id=principal_id,
        rev_id=rev_id,
        ttl_ms=ttl_ms,
        task_id=task_row["task_id"],
        input_requests=[{"action": action, "summary": summary, "token": approval_token}],
        lock_path=lock_path,
    )
    approval_url = f"{url_base.rstrip('/')}/approve/{elicit_row['handle_id']}"
    updated_task = update_task_handle(
        con,
        task_row["task_id"],
        principal_id,
        status="input_required",
        input_requests=[{"handle_id": elicit_row["handle_id"], "url": approval_url, "action": action}],
        lock_path=lock_path,
    )
    task_model = mt.Task(
        task_id=updated_task["task_id"],
        status="input_required",
        status_message=f"Awaiting human approval at {approval_url}",
        created_at=_iso_now(),
        last_updated_at=_iso_now(),
        ttl=int(ttl_ms),
        poll_interval=1000,
    )
    return {
        "task_id": updated_task["task_id"],
        "elicitation_handle_id": elicit_row["handle_id"],
        "approval_url": approval_url,
        "approval_token": approval_token,
        "create_task_result": mt.CreateTaskResult(task=task_model),
    }


def handle_approve_request(
    con: sqlite3.Connection,
    *,
    req_id: str,
    principal: str,
    decision: str,
    token: str,
    expected_token: Optional[str] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Out-of-band human `/approve/{req_id}` handler verified with hmac.compare_digest."""
    if str(principal or "").strip().lower() != "human":
        return 403, {"ok": False, "error_code": "HUMAN_PRINCIPAL_REQUIRED", "message": "Human session required"}

    ensure_mcp_handle_tables(con)
    row = con.execute(
        "SELECT handle_id, task_id, principal_id, input_requests_json FROM mcp_elicitation_handles WHERE handle_id = ?",
        (req_id,),
    ).fetchone()
    if row is None:
        return 404, {"ok": False, "error_code": "HANDLE_NOT_FOUND", "message": "Handle not found"}

    handle_id, task_id, owner_principal, req_json = str(row[0]), row[1], str(row[2]), str(row[3] or "[]")
    req_items = json.loads(req_json)
    stored_token = str(req_items[0].get("token") or "") if req_items and isinstance(req_items[0], dict) else ""
    ref_token = expected_token if expected_token is not None else stored_token
    if not ref_token or not token or not hmac.compare_digest(str(token), str(ref_token)):
        return 403, {"ok": False, "error_code": "INVALID_APPROVAL_TOKEN", "message": "Approval token mismatch"}

    new_status = "completed" if str(decision).strip().lower() in ("approve", "approved", "accept") else "cancelled"
    elicit_res = resolve_elicitation_handle(
        con,
        handle_id,
        owner_principal,
        status=new_status,
        result_or_error={"decision": decision, "approved_by": "human"},
        lock_path=lock_path,
    )
    if task_id:
        update_task_handle(
            con,
            str(task_id),
            owner_principal,
            status=new_status,
            result_or_error={"decision": decision, "elicitation_handle_id": handle_id},
            lock_path=lock_path,
        )
    return 200, {"ok": True, "handle_id": elicit_res["handle_id"], "task_id": task_id, "status": new_status}


def handle_approve_http_post(
    handler: Any,
    path: str,
    req: Dict[str, Any],
    con: Optional[sqlite3.Connection],
) -> bool:
    prefix = "/api/v1/approve/" if path.startswith("/api/v1/approve/") else "/approve/" if path.startswith("/approve/") else ""
    if not prefix:
        return False
    if con is None:
        return False
    req_id = path[len(prefix) :].strip("/")
    principal = str(getattr(handler, "_auth_principal", "") or "").strip().lower()
    headers = getattr(handler, "headers", None)
    csrf_tok = str((headers.get("X-VD-Approval-Token") if headers else None) or req.get("token") or "")
    decision = str(req.get("decision") or "approve")
    status, body = handle_approve_request(con, req_id=req_id, principal=principal, decision=decision, token=csrf_tok)
    raw = json.dumps(body).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(raw)
    return True


def _build_canonical_state(con: sqlite3.Connection) -> Dict[str, Any]:
    snap = load_snapshot(con)
    rev = int(snap.get("project", {}).get("rev_lamport") or snap.get("rev_id") or 1)
    return {
        "rev_id": rev,
        "entities": snap.get("components", []),
        "stage_freshness": dict(_STAGE_FRESHNESS),
    }


def dispatch_mcp_tool(
    name: str,
    args: Dict[str, Any],
    con: Optional[sqlite3.Connection],
    *,
    principal: str = "agent",
    history_dir: Optional[pathlib.Path] = None,
    lock_path: Optional[pathlib.Path] = None,
    audit_log: Optional[pathlib.Path] = DEFAULT_MCP_AUDIT_LOG,
) -> Dict[str, Any]:
    """Unified tool dispatcher with OWASP sanitization, ACP role check, broker TX, and /ws/session UI RPC."""
    sanitized_args, _ = sanitize_tool_args(args, tool_name=name, audit_path=audit_log, principal=principal)
    role_arg = sanitized_args.get("agent_role") or sanitized_args.get("_agent_role")
    if role_arg is None and name == "hw_discover":
        role_arg = "datasheet_researcher"

    denial = check_agent_role_capability(
        str(role_arg) if role_arg is not None else None,
        verb=name,
        ops=list(sanitized_args.get("ops") or []) if isinstance(sanitized_args.get("ops"), list) else None,
    )
    if denial is not None:
        return denial

    plug_res = invoke_plugin_tool(name, sanitized_args)
    if plug_res is not None:
        return plug_res

    if name in UI_VERBS:
        params = dict(sanitized_args)
        if name == "ui_capture_viewport":
            params["maxWidthPx"] = min(1280, max(64, int(params.get("maxWidthPx") or 1280)))
        rpc = dispatch_session_ui_rpc(name, params, timeout_s=4.0)
        return {"ok": bool(rpc.get("ok", True)), "channel": "/ws/session", **rpc}

    try:
        from .agent_routes import _store_proposal
        from .cosim_engine import generate_firmware_and_digital_twin
        from .fab_pack_engine import authorize_gate8_signoff, build_fab_bundle
        from .kicad_routes import _ACTIVE_STATE
        from .polish_engine import probe_tool_manager_status
        from .report_engine import compile_engineering_dossier
    except ImportError:
        from agent_routes import _store_proposal  # type: ignore[no-redef]
        from cosim_engine import generate_firmware_and_digital_twin  # type: ignore[no-redef]
        from fab_pack_engine import authorize_gate8_signoff, build_fab_bundle  # type: ignore[no-redef]
        from kicad_routes import _ACTIVE_STATE  # type: ignore[no-redef]
        from polish_engine import probe_tool_manager_status  # type: ignore[no-redef]
        from report_engine import compile_engineering_dossier  # type: ignore[no-redef]

    if name == "hw_discover":
        q = str(sanitized_args.get("query") or "")
        try:
            from .hermes_bridge import match_skills_for_prompt
        except ImportError:
            from hermes_bridge import match_skills_for_prompt  # type: ignore[no-redef]
        scan_plugins()
        plugin_tools = [{"name": t["name"], "description": t["description"], "defer_loading": True} for t in get_plugin_mcp_tools()]
        return {
            "ok": True,
            "tools": probe_tool_manager_status()["tools"],
            "plugin_tools": plugin_tools,
            "matched_skills": [{"id": s["id"], "title": s.get("title")} for s in match_skills_for_prompt(q or "hardware design", top_k=4)],
            "evidence_source": "vd-daemon:mcp2026+hermes",
        }

    if name == "hw_inspect":
        if con is None:
            return {"ok": False, "error": "HW-IR connection unavailable"}
        st = _build_canonical_state(con)
        ref = sanitized_args.get("refdes")
        ents = [e for e in st["entities"] if not ref or e.get("refdes") == ref]
        return {"ok": True, "rev_id": st["rev_id"], "entities": ents, "stage_freshness": st["stage_freshness"], "evidence_source": "sqlite:hw_ir"}

    if name == "hw_patch":
        if con is None:
            return {"ok": False, "error": "HW-IR connection unavailable"}
        eff_principal = str(principal or "agent").strip().lower()
        actor = "agent" if eff_principal == "agent" else str(sanitized_args.get("actor_kind") or "human")
        ops = list(sanitized_args.get("ops") or [])
        code, body = broker_commit_tx(
            con,
            {
                "_auth_principal": eff_principal,
                "origin_pane_id": "mcp-2026",
                "actor_kind": actor,
                "agent_role": role_arg,
                "summary": str(sanitized_args.get("summary") or "MCP hw_patch"),
                "ops": ops,
            },
            history_dir=history_dir,
            lock_path=lock_path,
        )
        if code in (409, 423) and body.get("error_code") == "KERNEL_LOCK_VIOLATION":
            ref = str((ops[0].get("refdes") or ops[0].get("component_id") or "LOCKED")) if ops and isinstance(ops[0], dict) else "LOCKED"
            pid = f"mcp-ghost-{int(time.time() * 1000)}"
            _store_proposal({"proposal_id": pid, "component_id": ref, "refdes": ref, "locked": True, "summary": f"Violet Ghost on locked {ref}", "ops": ops, "status": "pending"})
            return {"ok": False, "error_code": "KERNEL_LOCK_VIOLATION", "violet_ghost_proposal_id": pid, "message": body.get("message"), "rev_id": body.get("rev_id")}
        readback = _build_canonical_state(con)
        return {"ok": bool(body.get("applied")), "rev_id": readback["rev_id"], "changed_entities": body.get("changed_entities", []), "evidence_source": "sqlite:hw_ir_readback"}

    if name == "hw_lock":
        if con is None:
            return {"ok": False, "error": "HW-IR connection unavailable"}
        if sanitized_args.get("human_confirmed") and str(principal).lower() != "human":
            return {"ok": False, "error_code": "ACTOR_SPOOF_REJECTED", "message": "Agent cannot self-attest human_confirmed"}
        eff_actor = "human" if str(principal).lower() == "human" else "agent"
        code, body = broker_commit_tx(
            con,
            {
                "origin_pane_id": "mcp-2026",
                "_auth_principal": eff_actor,
                "actor_kind": eff_actor,
                "ops": [{"op": "SET_LOCK", "refdes": sanitized_args.get("refdes"), "locked": bool(sanitized_args.get("locked", True))}],
            },
            history_dir=history_dir,
            lock_path=lock_path,
        )
        return {"ok": code == 200, "rev_id": body.get("rev_id"), "evidence_source": "sqlite:hw_ir", "diff": body}

    if name == "hw_diff":
        if con is None:
            return {"ok": False, "error": "HW-IR connection unavailable"}
        since = int(sanitized_args.get("since_rev") or 0)
        st = _build_canonical_state(con)
        return {"ok": True, "since_rev": since, "rev_id": st["rev_id"], "entities_count": len(st["entities"]), "evidence_source": "sqlite:hw_ir"}

    if name == "hw_signoff":
        args_with_principal = dict(sanitized_args)
        if str(principal).lower() != "human":
            args_with_principal["human_confirmed"] = False
        code, body = authorize_gate8_signoff(args_with_principal, con=con, principal=principal)
        return {"ok": code == 200, "evidence_source": "gate8_human_signoff", **body}

    if name == "hw_export":
        if str(principal).lower() != "human":
            return {"ok": False, "error_code": "HUMAN_PRINCIPAL_REQUIRED", "message": "hw_export is human-gated"}
        pcb_path = pathlib.Path(str(_ACTIVE_STATE.get("pcb_path") or "fixtures/golden-buck-mcu/golden-buck-mcu.kicad_pcb"))
        fmt = str(sanitized_args.get("format") or "dossier_pdf").lower()
        if fmt == "fab_bundle":
            fab = build_fab_bundle(pcb_path, con=con)
            return {"ok": bool(fab.get("success", True)), "evidence_source": "export:fab_bundle", **fab}
        dos = compile_engineering_dossier(pcb_path, con=con)
        return {"ok": bool(dos.get("success", True)), "evidence_source": f"export:{fmt}", **dos}

    if name == "hw_firmware":
        if con is None:
            return {"ok": False, "error": "HW-IR unavailable"}
        fw = generate_firmware_and_digital_twin(con=con)
        return {"ok": True, "action": str(sanitized_args.get("action") or "generate"), "evidence_source": "cosim:board_pins", **fw}

    if name == "hw_simulate":
        try:
            from .spice_synth import run_spice_simulation_pipeline
        except ImportError:
            from spice_synth import run_spice_simulation_pipeline  # type: ignore[no-redef]
        res = run_spice_simulation_pipeline(con, mode=str(sanitized_args.get("mode") or "tran"))
        return {"ok": bool(res.get("ok")), "evidence_source": "spice:behavioral_wasm", **res}

    if name in ("hw_compile", "hw_verify", "hw_layout"):
        if con is None:
            return {"ok": False, "error": "HW-IR connection unavailable"}
        snap = load_snapshot(con)
        ver = run_deterministic_verify(snap)
        return {
            "ok": True,
            "verb": name,
            "rev_id": int(snap.get("project", {}).get("rev_lamport") or snap.get("rev_id") or 1),
            "verdict": "PASS" if ver.get("passed") else "FAIL",
            "verify": ver,
            "wasm_sandbox_limits": {"max_linear_memory_bytes": 256 * 1024 * 1024, "fuel_enforcement": True, "epoch_interruption": True},
            "evidence_source": f"vd-daemon:{name}",
        }

    return {"ok": False, "error": f"Unknown MCP tool '{name}'"}


_JSON_PROP_TYPES: Dict[str, Any] = {
    "string": Optional[str],
    "integer": Optional[int],
    "boolean": Optional[bool],
    "array": Optional[List[Dict[str, Any]]],
    "object": Optional[Dict[str, Any]],
}


def _make_tool_fn(
    tool_name: str,
    schema: Dict[str, Any],
    *,
    con: Optional[sqlite3.Connection],
    principal_id: str,
    history_dir: Optional[pathlib.Path],
    lock_path: Optional[pathlib.Path],
) -> Any:
    import inspect

    props = dict((schema.get("inputSchema") or {}).get("properties") or {})
    if "agent_role" not in props:
        props["agent_role"] = {"type": "string"}

    params = [
        inspect.Parameter(
            str(pname),
            inspect.Parameter.KEYWORD_ONLY,
            default=None,
            annotation=_JSON_PROP_TYPES.get(str(pmeta.get("type", "string")), Any),
        )
        for pname, pmeta in props.items()
    ]

    async def _tool_impl(**kwargs: Any) -> McpToolResult:
        clean = {k: v for k, v in kwargs.items() if v is not None}
        raw = dispatch_mcp_tool(
            tool_name,
            clean,
            con=con,
            principal=principal_id,
            history_dir=history_dir,
            lock_path=lock_path,
        )
        return McpToolResult(**raw)

    _tool_impl.__name__ = tool_name
    _tool_impl.__signature__ = inspect.Signature(parameters=params, return_annotation=McpToolResult)  # type: ignore[attr-defined]
    _tool_impl.__annotations__ = {
        **{str(pname): _JSON_PROP_TYPES.get(str(pmeta.get("type", "string")), Any) for pname, pmeta in props.items()},
        "return": McpToolResult,
    }
    return _tool_impl


def _make_prompt_fn(pname: str, desc: str) -> Any:
    async def _prompt_impl(target: str = "active-board") -> str:
        return f"[{pname}] {desc} Target: {target}."

    _prompt_impl.__name__ = pname
    return _prompt_impl


def build_mcp_server(
    *,
    con: Optional[sqlite3.Connection] = None,
    principal_id: str = "agent",
    apps_ext: Optional[Apps] = None,
    history_dir: Optional[pathlib.Path] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> MCPServer:
    """Construct stateless MCP 2026-07-28 MCPServer with Apps(), Subscriptions, and SEP-2663 Tasks."""
    apps = apps_ext if apps_ext is not None else Apps()
    tasks_ext = Tasks2026Extension(con=con, principal_id=principal_id, lock_path=lock_path)
    skills_ext = Skills2026Extension()
    sub_bus = InMemorySubscriptionBus()

    # Register all 5 built-in ui://vajra/* single-file MCP Apps BEFORE MCPServer() snapshots extension.resources()
    import base64
    import hashlib

    for uri, name, title, desc in (
        ("ui://vajra/violet-ghost-diff", "violet-ghost-diff", "Violet Ghost Diff", "Human approval diff for locked=1 mutations."),
        ("ui://vajra/bode-and-waveform", "bode-and-waveform", "Bode & Waveform", "SMPS phase/gain margin and waveform viewer."),
        ("ui://vajra/hotspot-inspector", "hotspot-inspector", "Hotspot Inspector", "Thermal hotspot and via density inspector."),
        ("ui://vajra/bom-tradeoff-picker", "bom-tradeoff-picker", "BOM Tradeoff Picker", "Multi-currency alternate MPN selector."),
        ("ui://vajra/tradeoff-matrix", "tradeoff-matrix", "Tradeoff Matrix", "Pareto front cost/thermal/area matrix."),
    ):
        script_body = f"window.__VD_MCP_APP__={json.dumps({'uri': uri, 'name': name, 'title': title})};"
        style_body = "body{margin:0;background:#0b0c10;color:#e2e8f0;font-family:monospace;padding:12px}"
        s_hash = "'sha256-" + base64.b64encode(hashlib.sha256(script_body.encode("utf-8")).digest()).decode("ascii") + "'"
        c_hash = "'sha256-" + base64.b64encode(hashlib.sha256(style_body.encode("utf-8")).digest()).decode("ascii") + "'"
        csp_hdr = f"connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self'; script-src {s_hash}; style-src {c_hash}"
        html_doc = (
            f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<meta http-equiv='Content-Security-Policy' content=\"{csp_hdr}\">"
            f"<title>{title}</title><style>{style_body}</style></head>"
            f"<body><main id='app' data-uri='{uri}'><h1>{title}</h1><p>{desc}</p></main>"
            f"<script>{script_body}</script></body></html>"
        )
        apps.add_html_resource(
            uri,
            html_doc,
            name=name,
            title=title,
            description=desc,
            csp=ResourceCsp(connect_domains=[], resource_domains=[], frame_domains=[], base_uri_domains=[]),
        )

    # Attach any dynamic plugin ui:// resources BEFORE MCPServer snapshots extensions
    scan_plugins()
    for ui_res in get_plugin_ui_resources():
        apps.add_html_resource(
            ui_res["uri"],
            ui_res["html"],
            name=ui_res.get("name"),
            csp=ResourceCsp(connect_domains=[], resource_domains=[], frame_domains=[], base_uri_domains=[]),
        )

    server = MCPServer(
        "vajra-dhir-eda",
        version="2.0.0",
        instructions="Vajra-Dhīr EDA stateless MCP 2026-07-28 spine.",
        extensions=[apps, tasks_ext, skills_ext],
        subscriptions=sub_bus,
    )

    @server.resource("skill://{skill_id}/SKILL.md")
    async def res_skill_markdown(skill_id: str) -> str:
        _, get_fn, load_pins_fn = skills_ext._load_narad_skills()
        pins = load_pins_fn(skills_ext.manifest_path)
        entry = get_fn(skill_id, skills_ext.skills_roots, pinned_hashes=pins)
        if entry is None:
            raise MCPError(mt.ErrorData(code=-32002, message="Skill not found"))
        return str(entry["body"])

    # Register 12 hw_* + 4 ui_* canonical async tools
    for tool_name, schema in CORE_TOOL_SCHEMAS.items():
        ro = bool(schema.get("read_only", False))
        ann = mt.ToolAnnotations(title=tool_name, read_only_hint=ro, destructive_hint=not ro, idempotent_hint=ro, open_world_hint=False)
        fn = _make_tool_fn(tool_name, schema, con=con, principal_id=principal_id, history_dir=history_dir, lock_path=lock_path)
        server.add_tool(fn, name=tool_name, description=str(schema["description"]), annotations=ann, structured_output=True)

    # Register vd:// resources
    @server.resource("vd://board/summary")
    async def res_board_summary() -> str:
        if con is None:
            return json.dumps({"ok": False, "error": "HW-IR unavailable"})
        return json.dumps(_build_canonical_state(con), sort_keys=True)

    @server.resource("vd://board/locks")
    async def res_board_locks() -> str:
        if con is None:
            return json.dumps({"locked": []})
        rows = con.execute("SELECT refdes, lock_owner, lock_reason FROM components WHERE locked = 1 AND deleted = 0").fetchall()
        return json.dumps({"locked": [dict(r) for r in rows]}, sort_keys=True)

    @server.resource("vd://drc/latest")
    async def res_drc_latest() -> str:
        return json.dumps({"status": "ready", "stage_freshness": dict(_STAGE_FRESHNESS)}, sort_keys=True)

    # Register 6 canonical hardware prompts
    for prompt_name, desc in (
        ("schematic_review", "Review schematic connectivity, power domains, and decoupling."),
        ("pcb_layout_audit", "Audit PCB high-speed impedance, return planes, and thermal vias."),
        ("power_tree_check", "Verify multi-rail power budget and PDN IR-drop margins."),
        ("bringup_checklist", "Generate current-limited smoke-free board bring-up sequence."),
        ("drc_triage", "Triage KiCad 10 & Rust full copper DRC findings deterministically."),
        ("signoff_gate8", "Prepare Gate 8 human cryptographic sign-off dossier."),
    ):
        server.prompt(name=prompt_name, description=desc)(_make_prompt_fn(prompt_name, desc))

    return server


def build_mcp_client_config(url: str = "http://127.0.0.1:41900/mcp") -> Dict[str, Any]:
    return {
        "mcpServers": {
            "vajra-dhir": {
                "command": "vd",
                "args": ["mcp", "serve", "--stdio"],
                "transport": "stdio",
                "url": url,
                "protocolVersion": "2026-07-28",
                "mimeType": APP_MIME_TYPE,
            }
        }
    }


def handle_mcp_http_post(
    handler: Any,
    path: str,
    req: Dict[str, Any],
    con: Optional[sqlite3.Connection] = None,
) -> bool:
    """Stateless HTTP `/mcp` bridge forwarding through official `MCPServer.streamable_http_app`."""
    if path not in ("/mcp", "/api/v1/mcp"):
        return False

    principal = str(getattr(handler, "_auth_principal", "agent") or "agent").strip().lower()
    headers = getattr(handler, "headers", None)
    ok_pol, pol_body = validate_mcp_http_headers(headers, principal=principal)
    if not ok_pol:
        raw_err = json.dumps(pol_body).encode("utf-8")
        handler.send_response(int(pol_body["status_code"]))
        handler.send_header("Content-Type", "application/json")
        handler._send_cors()
        handler.end_headers()
        handler.wfile.write(raw_err)
        return True

    # Enforce X-VD-Agent-Role fail-closed on HTTP tools/call (prevent header role stripping/spoofing).
    req_to_forward = req
    if headers is not None and hasattr(headers, "get") and isinstance(req, dict) and req.get("method") == "tools/call":
        header_role = headers.get("X-VD-Agent-Role") or headers.get("x-vd-agent-role")
        if header_role:
            role_str = str(header_role).strip()
            raw_params = req.get("params")
            params: Dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
            tool_name = str(params.get("name", "")).strip()
            raw_args_obj = params.get("arguments")
            raw_args: Dict[str, Any] = raw_args_obj if isinstance(raw_args_obj, dict) else {}
            ops_val = raw_args.get("ops")
            ops_arg = list(ops_val) if isinstance(ops_val, list) else None
            denial = check_agent_role_capability(role_str, verb=tool_name, ops=ops_arg)
            if denial is not None:
                deny_status = int(denial.get("status", 403))
                rpc_deny = {
                    "jsonrpc": "2.0",
                    "id": req.get("id"),
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(denial)}],
                        "structuredContent": denial,
                        "isError": True,
                    },
                }
                handler.send_response(deny_status)
                handler.send_header("Content-Type", "application/json")
                handler._send_cors()
                handler.end_headers()
                handler.wfile.write(json.dumps(rpc_deny).encode("utf-8"))
                return True
            args_copy = dict(raw_args)
            args_copy["agent_role"] = role_str
            params_copy = dict(params)
            params_copy["arguments"] = args_copy
            req_to_forward = dict(req)
            req_to_forward["params"] = params_copy

    import httpx

    server = build_mcp_server(con=con, principal_id=principal)
    asgi_app = server.streamable_http_app(stateless_http=True, json_response=True, streamable_http_path="/mcp")

    fwd_headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if headers is not None and hasattr(headers, "get"):
        for hk in ("MCP-Protocol-Version", "Mcp-Method", "Mcp-Name", "X-VD-Agent-Role"):
            hv = headers.get(hk)
            if hv:
                fwd_headers[hk] = str(hv)

    async def _run_lifespan_forward() -> Tuple[int, bytes, str]:
        async with asgi_app.router.lifespan_context(asgi_app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi_app), base_url="http://127.0.0.1:41900") as client:
                r = await client.post("/mcp", json=req_to_forward, headers=fwd_headers)
                return r.status_code, r.content, r.headers.get("content-type", "application/json")

    status_code, payload_bytes, ctype = asyncio.run(_run_lifespan_forward())
    handler.send_response(status_code)
    handler.send_header("Content-Type", ctype)
    handler._send_cors()
    handler.end_headers()
    if payload_bytes:
        handler.wfile.write(payload_bytes)
    return True


if __name__ == "__main__":
    if "--print-config" in sys.argv:
        sys.stdout.write(json.dumps(build_mcp_client_config(), indent=2) + "\n")
    elif "--stdio" in sys.argv:
        srv = build_mcp_server()
        srv.run(transport="stdio")
