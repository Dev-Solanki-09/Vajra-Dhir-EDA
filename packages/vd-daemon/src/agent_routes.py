"""
Vajra-Dhir EDA — Additive Agent SSE Streaming & Fail-Closed Proposal Routes

Strictly loopback-enforced ($0 deterministic_offline default or 127.0.0.1 Ollama).
All mutations execute under _tx_actor_ctx = 'agent' (allow_lock_override = 0)
so SQLite triggers abort (HTTP 409 KERNEL_LOCK_VIOLATION) on human-locked rows.
"""

from __future__ import annotations
import logging

from collections import OrderedDict
from datetime import datetime, timezone
import json
import os
import pathlib
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from typing import Callable, Mapping

try:
    from .acp_orchestrator import (
        CANONICAL_12_VERBS,
        check_agent_role_capability,
        create_dual_checkpoint,
        get_dlp_policy,
        rewind_dual_checkpoint,
        run_autonomous_ee_loop,
        serialize_role_capabilities,
        set_dlp_policy,
    )
    from .agent import (
        HermesRuntime,
        PROVIDER_CATALOG,
        clear_provider_secret,
        get_provider_secret_status,
        get_session_budget_status,
        set_provider_secret,
        test_provider_connection,
    )
except ImportError:
    from acp_orchestrator import (
        CANONICAL_12_VERBS,
        check_agent_role_capability,
        create_dual_checkpoint,
        get_dlp_policy,
        rewind_dual_checkpoint,
        run_autonomous_ee_loop,
        serialize_role_capabilities,
        set_dlp_policy,
    )
    from agent import (
        HermesRuntime,
        PROVIDER_CATALOG,
        clear_provider_secret,
        get_provider_secret_status,
        get_session_budget_status,
        set_provider_secret,
        test_provider_connection,
    )

_HERMES_RUNTIME = HermesRuntime(pathlib.Path(__file__).resolve().parents[3])
APPROVAL_PATH_RE = re.compile(r"^/api(?:/v1)?/agent/approvals/([0-9a-zA-Z_-]{6,64})/(accept|reject)$")

ALLOWED_MCP_VERBS = frozenset(CANONICAL_12_VERBS)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
PROPOSAL_PATH_RE = re.compile(r"^/api(?:/v1)?/agent/proposals/([0-9a-fA-F-]{8,64})/(accept|reject)$")
MAX_PROPOSALS = 256

_PROPOSAL_LOCK = threading.Lock()
_PROPOSAL_STORE: OrderedDict[str, dict] = OrderedDict()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"NDA_AIRGAP_VIOLATION: Refused HTTP {code} redirect to {newurl}")


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def _uuid7() -> str:
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    val = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0x2 << 62) | rand_b
    h = f"{val:032x}"
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def resolve_llm_provider(env: Mapping[str, str] | None = None) -> tuple[str, str | None]:
    cfg = env if env is not None else os.environ
    provider = (cfg.get("VD_LLM_PROVIDER") or "deterministic_offline").strip().lower()
    if provider == "deterministic_offline":
        return provider, None
    if provider == "ollama":
        raw_url = (cfg.get("OLLAMA_HOST") or "http://127.0.0.1:11434").strip()
        if "://" not in raw_url:
            raw_url = f"http://{raw_url}"
        parsed = urllib.parse.urlparse(raw_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or host not in LOOPBACK_HOSTS:
            raise ValueError(
                f"NDA_AIRGAP_VIOLATION: External LLM endpoint refused ({raw_url}); only loopback 127.0.0.1/localhost permitted"
            )
        return "ollama", f"{parsed.scheme}://{parsed.netloc}"
    raise ValueError(f"Unsupported VD_LLM_PROVIDER '{provider}'; expected deterministic_offline or ollama")


def _send_json(handler, status: int, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(body)


def _write_sse(handler, event_name: str, data: dict) -> None:
    chunk = f"event: {event_name}\ndata: {json.dumps(data)}\n\n".encode("utf-8")
    handler.wfile.write(chunk)
    handler.wfile.flush()


def _select_target_component(con: sqlite3.Connection, prompt: str) -> sqlite3.Row | None:
    cur = con.cursor()
    rows = cur.execute(
        "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, locked, lock_reason FROM components ORDER BY refdes"
    ).fetchall()
    if not rows:
        return None
    upper = prompt.upper()
    for row in rows:
        if str(row["refdes"]).upper() in upper:
            return row
    for row in rows:
        if int(row["locked"] or 0) == 0:
            return row
    return rows[0]


def _maybe_query_loopback_ollama(endpoint: str, prompt: str) -> str | None:
    try:
        req = urllib.request.Request(
            f"{endpoint}/api/generate",
            data=json.dumps({"model": os.environ.get("VD_OLLAMA_MODEL", "qwen2.5-coder"), "prompt": prompt, "stream": False}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with _NO_REDIRECT_OPENER.open(req, timeout=2.5) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
            return str(parsed.get("response", "")).strip() or None
    except Exception:
        return None


def _persist_proposal_db(con: sqlite3.Connection | None, proposal: dict) -> None:
    if con is None or not proposal.get("proposal_id"):
        return
    try:
        prow = con.execute("SELECT id, rev_lamport FROM projects LIMIT 1").fetchone()
        proj_id = str(prow[0]) if prow else None
        rev_lam = int(prow[1]) if prow else 1
        con.execute(
            "INSERT OR REPLACE INTO agent_proposals (proposal_id, project_id, rev_lamport, payload_json, status, created_at_utc) "
            "VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))",
            (
                str(proposal["proposal_id"]),
                proj_id,
                rev_lam,
                json.dumps(proposal),
                str(proposal.get("status") or "pending"),
            ),
        )
        con.commit()
    except sqlite3.Error:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 182)


def _load_proposal_db(con: sqlite3.Connection | None, proposal_id: str) -> dict | None:
    if con is None:
        return None
    try:
        row = con.execute(
            "SELECT payload_json, status FROM agent_proposals WHERE proposal_id = ?",
            (proposal_id,),
        ).fetchone()
        if not row:
            return None
        loaded = json.loads(str(row[0]))
        if isinstance(loaded, dict):
            loaded["status"] = str(row[1])
            return loaded
    except (sqlite3.Error, json.JSONDecodeError):
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 200)
    return None


def _update_proposal_status_db(con: sqlite3.Connection | None, proposal_id: str, status: str) -> None:
    if con is None:
        return
    try:
        con.execute(
            "UPDATE agent_proposals SET status = ? WHERE proposal_id = ?",
            (status, proposal_id),
        )
        con.commit()
    except sqlite3.Error:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 214)


def _store_proposal(proposal: dict, con: sqlite3.Connection | None = None) -> None:
    with _PROPOSAL_LOCK:
        _PROPOSAL_STORE[proposal["proposal_id"]] = proposal
        while len(_PROPOSAL_STORE) > MAX_PROPOSALS:
            _PROPOSAL_STORE.popitem(last=False)
    _persist_proposal_db(con, proposal)


def _get_dlp_policy_safe(con: sqlite3.Connection | None) -> dict:
    return get_dlp_policy(con=con) if con is not None else get_dlp_policy()


def handle_agent_get(handler, path: str, full_path: str = "", con: sqlite3.Connection | None = None) -> bool:
    if path in ("/api/v1/agent/policy", "/api/agent/policy"):
        pol = _get_dlp_policy_safe(con or getattr(handler, "con", None))
        pol["canonical_verbs"] = list(CANONICAL_12_VERBS)
        pol["role_capabilities"] = serialize_role_capabilities()
        pol["agent_settings"] = dict(_HERMES_RUNTIME.agent_settings)
        _send_json(handler, 200, pol)
        return True
    if path == "/api/v1/agent/providers":
        ids = [p["id"] for p in PROVIDER_CATALOG if p.get("requires_key")]
        _send_json(handler, 200, {
            "providers": PROVIDER_CATALOG,
            "vault_status": get_provider_secret_status(ids),
            "settings": dict(_HERMES_RUNTIME.agent_settings),
            "dlp": _get_dlp_policy_safe(con or getattr(handler, "con", None)),
            "budget": get_session_budget_status(),
        })
        return True
    if path == "/api/v1/agent/budget":
        _send_json(handler, 200, get_session_budget_status())
        return True
    if path == "/api/v1/agent/skills":
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(full_path or path).query)
        sid = (qs.get("id") or [""])[0].strip()
        if sid:
            loaded = _HERMES_RUNTIME.get_skill(sid)
            _send_json(handler, 200 if loaded else 404, {"skill": loaded} if loaded else {"error": "SKILL_NOT_FOUND"})
            return True
        _send_json(handler, 200, {
            "skills": _HERMES_RUNTIME.list_skills(),
            "skills_write_approval": _HERMES_RUNTIME.agent_settings.get("skills_write_approval", True),
        })
        return True
    if path == "/api/v1/agent/memory":
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(full_path or path).query)
        q = (qs.get("q") or [""])[0]
        _send_json(handler, 200, {
            "entries": _HERMES_RUNTIME.list_memory(query=q),
            "memory_write_approval": _HERMES_RUNTIME.agent_settings.get("memory_write_approval", True),
            "pending_approvals": [v for v in _HERMES_RUNTIME.pending_approvals.values() if v.get("status") == "pending"],
        })
        return True
    if path == "/api/v1/agent/plan":
        _send_json(handler, 200, {"stages": _HERMES_RUNTIME.active_plan})
        return True
    return False


def handle_agent_post(
    handler,
    path: str,
    req: dict,
    db_dir: pathlib.Path,
    autosave_writer: Callable[[str, list], None],
    wal_checkpointer: Callable[[sqlite3.Connection, int, bool], None],
) -> bool:
    if path in ("/api/v1/agent/policy", "/api/agent/policy"):
        try:
            from .auth_middleware import require_human_principal
        except ImportError:
            from auth_middleware import require_human_principal
        denial = require_human_principal(handler)
        if denial is not None:
            _send_json(handler, denial[0], denial[1])
            return True
        c = getattr(handler, "con", None)
        pol = set_dlp_policy(tier=req.get("tier"), mode=req.get("mode"), con=c) if c is not None else set_dlp_policy(tier=req.get("tier"), mode=req.get("mode"))
        _send_json(handler, 200, pol)
        return True

    if path == "/api/v1/agent/settings":
        try:
            from .auth_middleware import require_human_principal
        except ImportError:
            from auth_middleware import require_human_principal
        denial = require_human_principal(handler)
        if denial is not None:
            _send_json(handler, denial[0], denial[1])
            return True
        for k in ("provider", "model", "base_url"):
            if k in req and req[k] is not None:
                _HERMES_RUNTIME.agent_settings[k] = str(req[k]).strip()
        for k in ("memory_write_approval", "skills_write_approval"):
            if k in req:
                _HERMES_RUNTIME.agent_settings[k] = bool(req[k])
        _send_json(handler, 200, {"ok": True, "settings": dict(_HERMES_RUNTIME.agent_settings)})
        return True

    if path == "/api/v1/agent/vault":
        try:
            from .auth_middleware import check_auth_rate_limit, require_human_principal
        except ImportError:
            from auth_middleware import check_auth_rate_limit, require_human_principal
        denial = require_human_principal(handler)
        if denial is not None:
            _send_json(handler, denial[0], denial[1])
            return True
        client_ip = str(handler.client_address[0]) if getattr(handler, "client_address", None) else "127.0.0.1"
        if not check_auth_rate_limit(client_ip, "agent_vault"):
            _send_json(handler, 429, {"error_code": "RATE_LIMITED", "error": "Too many vault operations"})
            return True
        prov = str(req.get("provider") or "").strip().lower()
        if not prov:
            _send_json(handler, 400, {"error": "Missing provider"})
            return True
        if req.get("clear"):
            _send_json(handler, 200, clear_provider_secret(prov))
            return True
        try:
            res = set_provider_secret(
                prov,
                str(req.get("api_key") or ""),
                passphrase=req.get("passphrase"),
            )
            _send_json(handler, 200, res)
        except PermissionError as exc:
            _send_json(handler, 400, {"error": str(exc), "error_code": "VAULT_PASSPHRASE_REQUIRED"})
        return True

    if path == "/api/v1/agent/test-connection":
        pol = _get_dlp_policy_safe(getattr(handler, "con", None))
        dlp_tier = str(req.get("dlp_tier") or pol.get("tier") or "NDA_AIRGAPPED")
        res = test_provider_connection(
            provider=str(req.get("provider") or _HERMES_RUNTIME.agent_settings.get("provider") or "deterministic_offline"),
            model=str(req.get("model") or _HERMES_RUNTIME.agent_settings.get("model") or ""),
            base_url=str(req.get("base_url") or _HERMES_RUNTIME.agent_settings.get("base_url") or ""),
            api_key=req.get("api_key"),
            dlp_tier=dlp_tier,
        )
        code = 403 if res.get("error_code") == "NDA_AIRGAP_VIOLATION" else (200 if res.get("ok") else 400)
        _send_json(handler, code, res)
        return True

    if path == "/api/v1/agent/audit":
        _send_json(handler, 200, _HERMES_RUNTIME.run_dual_context_auditor(handler.con))
        return True

    if path == "/api/v1/agent/memory":
        res = _HERMES_RUNTIME.propose_memory_write(
            layer=str(req.get("layer") or "ee_lessons"),
            title=str(req.get("title") or "Engineering Decision"),
            content=str(req.get("content") or ""),
            project_id=str(req.get("project_id") or "default"),
            force_approve=bool(req.get("approved", False)),
            con=handler.con,
        )
        _send_json(handler, 200, res)
        return True

    if path == "/api/v1/agent/skills":
        res = _HERMES_RUNTIME.propose_skill_write(req, force_approve=bool(req.get("approved", False)), con=handler.con)
        _send_json(handler, 200, res)
        return True

    if path == "/api/v1/agent/plan/stage":
        stages = _HERMES_RUNTIME.update_plan_stage(str(req.get("stage_id") or ""), str(req.get("status") or "done"))
        _send_json(handler, 200, {"ok": True, "stages": stages})
        return True

    app_match = APPROVAL_PATH_RE.match(path)
    if app_match:
        aid, action = app_match.group(1), app_match.group(2)
        res = _HERMES_RUNTIME.resolve_approval(
            aid,
            accept=(action == "accept"),
            con=handler.con,
            expected_patch_sha256=req.get("patch_sha256"),
        )
        _send_json(handler, 200 if res.get("ok") else 409, res)
        return True

    if path in ("/api/v1/agent/checkpoint", "/api/agent/checkpoint"):
        res = create_dual_checkpoint(handler.con, label=str(req.get("label") or "manual"))
        _send_json(handler, 200, res)
        return True

    if path in ("/api/v1/agent/rewind", "/api/agent/rewind"):
        res = rewind_dual_checkpoint(handler.con, checkpoint_id=req.get("checkpoint_id"))
        _send_json(handler, 200 if res.get("success") else 404, res)
        return True

    if path in ("/api/v1/agent/autonomous", "/api/agent/autonomous"):
        headers = getattr(handler, "headers", None)
        agent_role = req.get("agent_role") or (headers.get("X-VD-Agent-Role") if headers is not None else None)
        denial = check_agent_role_capability(
            str(agent_role) if agent_role is not None else None,
            verb="hw_patch" if bool(req.get("apply", False)) else "hw_verify",
        )
        if denial is not None:
            _send_json(handler, 403, denial)
            return True
        res = run_autonomous_ee_loop(handler.con, req, _PROPOSAL_STORE)
        with _PROPOSAL_LOCK:
            for p_item in _PROPOSAL_STORE.values():
                if isinstance(p_item, dict) and p_item.get("proposal_id"):
                    _persist_proposal_db(getattr(handler, "con", None), p_item)
        code = int(res.pop("_http_status", 200 if res.get("success") else 400))
        _send_json(handler, code, res)
        return True

    if path == "/api/v1/agent/decompose":
        try:
            from .intelligence_core import decompose_system_spec
        except ImportError:
            from intelligence_core import decompose_system_spec  # type: ignore

        amb = float(req["ambient_temp_c"]) if req.get("ambient_temp_c") is not None else None
        _send_json(handler, 200, decompose_system_spec(str(req.get("prompt") or ""), ambient_temp_c=amb))
        return True

    if path == "/api/v1/agent/dfmea-mtbf":
        try:
            from .intelligence_core import generate_dfmea_and_mtbf
        except ImportError:
            from intelligence_core import generate_dfmea_and_mtbf  # type: ignore

        _send_json(handler, 200, generate_dfmea_and_mtbf(handler.con, ambient_temp_c=float(req.get("ambient_temp_c", 35.0))))
        return True

    if path == "/api/v1/agent/dse-pareto":
        try:
            from .dse_pareto import evaluate_pareto_candidates
        except ImportError:
            from dse_pareto import evaluate_pareto_candidates  # type: ignore

        _send_json(handler, 200, evaluate_pareto_candidates(req.get("candidates")))
        return True

    if path == "/api/v1/agent/debug-failure":
        try:
            from .failure_debugger import diagnose_failure_symptom
        except ImportError:
            from failure_debugger import diagnose_failure_symptom  # type: ignore

        rv = float(req["rail_voltage_v"]) if req.get("rail_voltage_v") is not None else None
        mv = float(req["measured_v"]) if req.get("measured_v") is not None else None
        _send_json(handler, 200, diagnose_failure_symptom(str(req.get("symptom") or ""), rail_voltage_v=rv, measured_v=mv))
        return True

    if path == "/api/v1/agent/sim-to-real":
        try:
            from .sim_to_real import calibrate_sim_to_real
        except ImportError:
            from sim_to_real import calibrate_sim_to_real  # type: ignore

        res = calibrate_sim_to_real(
            sim_metrics=req.get("sim_metrics") or {},
            scope_csv_text=str(req.get("scope_csv") or ""),
            measured_samples_v=req.get("measured_samples_v"),
            load_current_a=float(req.get("load_current_a", 1.0)),
        )
        _send_json(handler, 200 if res.get("ok") else 400, res)
        return True

    if path in ("/api/v1/agent/chat", "/api/agent/chat"):
        pol = _get_dlp_policy_safe(getattr(handler, "con", None))
        if pol.get("mode") == "OFF" and not req.get("allow_in_off_mode"):
            _send_json(handler, 409, {"error_code": "AGENT_MODE_OFF", "error": "Agent dock is set to manual OFF mode."})
            return True
        prompt = str(req.get("prompt", "")).strip() or "Analyze placement spacing on SW_NODE"
        if prompt.lower().startswith("/rollback"):
            rw = rewind_dual_checkpoint(handler.con)
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-cache")
            handler._send_cors()
            handler.end_headers()
            _write_sse(handler, "thought_delta", {"text": f"Rolled back workspace to checkpoint {rw.get('rewound_to', 'latest')}." if rw.get("success") else str(rw.get("error") or "No checkpoint available")})
            _write_sse(handler, "done", {"provider": "rollback", "airgap": True})
            return True

        try:
            resolve_llm_provider()
        except ValueError as err:
            _send_json(handler, 403, {"error": str(err), "error_code": "NDA_AIRGAP_VIOLATION", "airgap": True})
            return True

        _send_json(handler, 501, {
            "ok": False,
            "error_code": "NOT_IMPLEMENTED",
            "message": "Deterministic placement delta solver not wired for free-text chat; refusing to burn BYOK tokens or fabricate +1.00 mm X proposal.",
        })
        return True

    match = PROPOSAL_PATH_RE.match(path)
    if match:
        proposal_id, action = match.group(1), match.group(2)

        with _PROPOSAL_LOCK:
            proposal = _PROPOSAL_STORE.get(proposal_id)
            if proposal is None:
                proposal = _load_proposal_db(getattr(handler, "con", None), proposal_id)
                if proposal is not None:
                    _PROPOSAL_STORE[proposal_id] = proposal
            if proposal is None:
                _send_json(handler, 404, {"error": f"Unknown proposal {proposal_id}"})
                return True

            current_status = proposal["status"]
            if current_status != "pending":
                _send_json(
                    handler,
                    409,
                    {
                        "accepted": False,
                        "proposal_id": proposal_id,
                        "status": current_status,
                        "error_code": "PROPOSAL_STATE_CONFLICT",
                        "message": f"Proposal already finalized with status '{current_status}'; replay refused.",
                    },
                )
                return True

            if action == "reject":
                proposal["status"] = "rejected"
                _update_proposal_status_db(getattr(handler, "con", None), proposal_id, "rejected")
                _send_json(handler, 200, {"proposal_id": proposal_id, "status": "rejected", "accepted": False})
                return True

            # Atomically reserve transition before SQLite execution to prevent concurrent double-accept
            headers = getattr(handler, "headers", None)
            agent_role = req.get("agent_role") or (headers.get("X-VD-Agent-Role") if headers is not None else None)
            denial = check_agent_role_capability(
                str(agent_role) if agent_role is not None else None,
                verb="hw_patch",
                ops=list(proposal["ops"]),
            )
            if denial is not None:
                _send_json(handler, 403, denial)
                return True

            proposal["status"] = "applying"
            ops_snapshot = list(proposal["ops"])
            summary_snapshot = str(proposal["summary"])

        cur = handler.con.cursor()
        try:
            cur.execute(
                "UPDATE _tx_actor_ctx SET actor_kind = 'agent', allow_lock_override = 0 WHERE singleton = 1"
            )
            inv_ops = []
            for op in ops_snapshot:
                if op.get("op") == "MOVE_COMPONENT":
                    cid = op["component_id"]
                    old = cur.execute(
                        "SELECT x_nm, y_nm, rot_mdeg, side FROM components WHERE id = ?",
                        (cid,),
                    ).fetchone()
                    if old:
                        inv_ops.append(
                            {
                                "op": "MOVE_COMPONENT",
                                "component_id": cid,
                                "x_nm": old[0],
                                "y_nm": old[1],
                                "rot_mdeg": old[2],
                                "side": old[3],
                            }
                        )
                    cur.execute(
                        "UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ? WHERE id = ?",
                        (op["x_nm"], op["y_nm"], op.get("rot_mdeg", 0), op.get("side", "top"), cid),
                    )

            patch_id = _uuid7()
            applied_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
            lamport_row = cur.execute("SELECT rev_lamport, id FROM projects LIMIT 1").fetchone()
            cur.execute("DELETE FROM hardware_patches WHERE project_id = ? AND undone = 1", (lamport_row[1],))
            cur.execute(
                """
                INSERT INTO hardware_patches
                (patch_id, project_id, actor_kind, actor_id, lamport_ts, summary, forward_ops_json, inverse_ops_json, undone, applied_at_utc)
                VALUES (?, ?, 'agent', 'agent-proposal', ?, ?, ?, ?, 0, ?)
                """,
                (
                    patch_id,
                    lamport_row[1],
                    lamport_row[0],
                    summary_snapshot,
                    json.dumps(ops_snapshot),
                    json.dumps(inv_ops),
                    applied_utc,
                ),
            )
            handler.con.commit()
            try:
                wal_checkpointer(handler.con, lamport_row[0], False)
                autosave_writer(str(db_dir / "board.vd.autosave.jsonl"), ops_snapshot)
            except (OSError, sqlite3.Error):
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 619)
            with _PROPOSAL_LOCK:
                if proposal_id in _PROPOSAL_STORE:
                    _PROPOSAL_STORE[proposal_id]["status"] = "accepted"
            _update_proposal_status_db(getattr(handler, "con", None), proposal_id, "accepted")
            _send_json(
                handler,
                200,
                {
                    "accepted": True,
                    "proposal_id": proposal_id,
                    "patch_id": patch_id,
                    "new_lamport": lamport_row[0],
                    "status": "accepted",
                },
            )
            return True
        except sqlite3.IntegrityError as e:
            handler.con.rollback()
            err_msg = str(e)
            err_code = "KERNEL_LOCK_VIOLATION" if "KERNEL_LOCK_VIOLATION" in err_msg else "DB_INTEGRITY_ERROR"
            err_status = 409 if err_code == "KERNEL_LOCK_VIOLATION" else 400
            with _PROPOSAL_LOCK:
                if proposal_id in _PROPOSAL_STORE:
                    # Keep rejected/conflict finality on lock violations or revert non-lock error to pending
                    _PROPOSAL_STORE[proposal_id]["status"] = "conflict" if err_code == "KERNEL_LOCK_VIOLATION" else "pending"
            _update_proposal_status_db(getattr(handler, "con", None), proposal_id, "conflict" if err_code == "KERNEL_LOCK_VIOLATION" else "pending")
            _send_json(
                handler,
                err_status,
                {
                    "accepted": False,
                    "proposal_id": proposal_id,
                    "error_code": err_code,
                    "message": err_msg,
                },
            )
            return True
        except Exception as e:
            handler.con.rollback()
            with _PROPOSAL_LOCK:
                if proposal_id in _PROPOSAL_STORE:
                    _PROPOSAL_STORE[proposal_id]["status"] = "pending"
            _update_proposal_status_db(getattr(handler, "con", None), proposal_id, "pending")
            _send_json(handler, 500, {"accepted": False, "error_code": "PROPOSAL_EXEC_ERROR", "message": str(e)})
            return True
        finally:
            try:
                cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
                handler.con.commit()
            except sqlite3.Error:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 670)

    if path.startswith("/api/v1/agent/proposals/") or path.startswith("/api/agent/proposals/"):
        _send_json(handler, 404, {"error": "Malformed proposal route"})
        return True

    return False
