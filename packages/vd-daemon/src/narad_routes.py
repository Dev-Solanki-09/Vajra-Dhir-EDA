"""
REST & WebSocket Event Routes for Narad v0.0.1 (`/api/v1/narad/*`).
Exposes parallel `.vd-worktrees/`, `hw-merge` (Violet Ghost), structured Artifacts,
and inline comments, emitting `NARAD_EVENT` and `APPROVAL_REQUIRED` on `WS /ws/sync`.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
from typing import Any, Dict

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_NARAD_PARENT = _REPO_ROOT / "packages" / "narad-core"
if str(_NARAD_PARENT) not in sys.path:
    sys.path.insert(0, str(_NARAD_PARENT))

from narad_core.artifacts import ArtifactStore  # noqa: E402
from narad_core.worktrees import create_worktree_snapshot, hw_merge  # noqa: E402

try:
    from .acp_orchestrator import get_dlp_policy
    from .agent.providers import PROVIDER_CATALOG, call_byok_chat, frame_untrusted_text
    from .agent.vault import redact_secrets
    from .agent_routes import _HERMES_RUNTIME
    from .kicad_routes import broadcast_ws_event
except ImportError:
    from acp_orchestrator import get_dlp_policy
    from agent.providers import PROVIDER_CATALOG, call_byok_chat, frame_untrusted_text
    from agent.vault import redact_secrets
    from agent_routes import _HERMES_RUNTIME
    from kicad_routes import broadcast_ws_event

_ARTIFACT_STORE = ArtifactStore()
_WORKTREE_ROOT = _REPO_ROOT / ".vd-worktrees"
_WORKTREE_REGISTRY: Dict[str, str] = {}


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def handle_narad_get(handler: Any, path: str, full_path: str = "", con: sqlite3.Connection | None = None) -> bool:
    if path == "/api/v1/narad/artifacts":
        _send_json(handler, 200, {"artifacts": _ARTIFACT_STORE.list_all()})
        return True
    if path == "/api/v1/narad/worktrees":
        _send_json(handler, 200, {"worktrees": dict(_WORKTREE_REGISTRY)})
        return True
    if path == "/api/v1/narad/directive":
        prompt = str(req.get("prompt") or "").strip()
        if not prompt:
            _send_json(handler, 400, {"ok": False, "error_code": "EMPTY_DIRECTIVE", "error": "Directive prompt must not be empty."})
            return True

        tid = str(req.get("thread_id") or "thr-main").strip()
        db_con = con or getattr(handler, "con", None)
        pol = get_dlp_policy(con=db_con) if db_con is not None else get_dlp_policy()
        dlp_tier = str(pol.get("tier") or "NDA_AIRGAPPED")

        prov = str(req.get("provider") or _HERMES_RUNTIME.agent_settings.get("provider") or "deterministic_offline").strip().lower()
        meta = next((p for p in PROVIDER_CATALOG if p["id"] == prov), None)
        if meta is None:
            _send_json(handler, 400, {"ok": False, "error_code": "UNKNOWN_PROVIDER", "error": f"Unknown LLM provider '{prov}'."})
            return True

        eff_model = str(req.get("model") or _HERMES_RUNTIME.agent_settings.get("model") or meta["default_model"]).strip() or meta["default_model"]
        eff_base_url = str(req.get("base_url") or _HERMES_RUNTIME.agent_settings.get("base_url") or meta["base_url"]).strip()

        if prov == "deterministic_offline":
            reply_text = (
                f"[Offline EE Planner · $0.00 · {dlp_tier}]\n"
                f"Thread: {tid}\n"
                f"Directive staged cleanly without external API calls:\n"
                f"1. Review constraints and pin locks for: {prompt[:160]}\n"
                f"2. Run Verify (F5) / DRC oracle before mutating locked=1 HW-IR entities.\n"
                f"3. Switch AI Provider to Ollama or BYOK (with Private Cloud/Open DLP) in the LLM bar above for generative synthesis."
            )
            in_tok, out_tok, cost_usd = 0, 0, 0.0
        else:
            system_prompt = (
                "You are Narad, a rigorous electronics engineering & EDA copilot for Vajra-Dhir EDA. "
                "Provide concise, verifiable hardware guidance respecting locked=1 human constraints, "
                "SI/PI rules, and component derating."
            )
            framed = frame_untrusted_text("directive", prompt)
            try:
                res = call_byok_chat(
                    prov,
                    eff_model,
                    eff_base_url,
                    [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": f"Thread: {tid}\n{framed}"},
                    ],
                    dlp_tier=dlp_tier,
                )
            except PermissionError as err:
                _send_json(handler, 403, {"ok": False, "error_code": "NDA_AIRGAP_VIOLATION", "error": redact_secrets(str(err)), "provider": prov, "dlp_tier": dlp_tier})
                return True
            except ValueError as err:
                _send_json(handler, 400, {"ok": False, "error_code": "API_KEY_MISSING", "error": redact_secrets(str(err)), "provider": prov, "dlp_tier": dlp_tier})
                return True
            except RuntimeError as err:
                msg = redact_secrets(str(err))
                code = "BUDGET_CAP_EXCEEDED" if "BUDGET_CAP_EXCEEDED" in msg else "PROVIDER_RUNTIME_ERROR"
                status = 402 if code == "BUDGET_CAP_EXCEEDED" else 502
                _send_json(handler, status, {"ok": False, "error_code": code, "error": msg, "provider": prov, "dlp_tier": dlp_tier})
                return True
            except Exception as err:
                _send_json(handler, 502, {"ok": False, "error_code": "PROVIDER_REQUEST_FAILED", "error": redact_secrets(str(err)), "provider": prov, "dlp_tier": dlp_tier})
                return True

            reply_text = str(res.get("content") or "").strip() or f"({prov} returned an empty response)"
            in_tok = int(res.get("input_tokens") or 0)
            out_tok = int(res.get("output_tokens") or 0)
            cost_usd = float(res.get("cost_usd") or 0.0)

        art = _ARTIFACT_STORE.create(
            title=f"{meta['name'].split(' (')[0]}: {prompt[:42]}",
            kind="plan",
            content=f"Directive: {prompt}\nProvider: {prov} ({eff_model})\nDLP: {dlp_tier}\n\n{reply_text}",
        )
        broadcast_ws_event({
            "type": "NARAD_EVENT",
            "event": "directive_completed",
            "thread_id": tid,
            "provider": prov,
            "model": eff_model,
            "artifact_id": art["artifact_id"],
        })
        _send_json(handler, 200, {
            "ok": True,
            "provider": prov,
            "model": eff_model,
            "dlp_tier": dlp_tier,
            "reply": reply_text,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cost_usd": cost_usd,
            "artifact": art,
        })
        return True

    return False


def handle_narad_post(handler: Any, path: str, req: Dict[str, Any], con: sqlite3.Connection | None = None) -> bool:
    if path == "/api/v1/narad/artifact":
        art = _ARTIFACT_STORE.create(
            title=str(req.get("title") or "Narad Artifact"),
            kind=str(req.get("kind") or "plan"),
            content=str(req.get("content") or ""),
        )
        broadcast_ws_event({"type": "NARAD_EVENT", "event": "artifact_created", "artifact_id": art["artifact_id"]})
        _send_json(handler, 200, {"ok": True, "artifact": art})
        return True

    if path == "/api/v1/narad/artifact/comment":
        aid = str(req.get("artifact_id") or "").strip()
        art = _ARTIFACT_STORE.add_comment(
            aid,
            anchor=str(req.get("anchor") or "doc"),
            author=str(req.get("author") or "engineer"),
            comment=str(req.get("comment") or ""),
        )
        if art is None:
            _send_json(handler, 404, {"ok": False, "error": f"Unknown artifact '{aid}'"})
            return True
        broadcast_ws_event({"type": "NARAD_EVENT", "event": "inline_comment", "artifact_id": aid})
        _send_json(handler, 200, {"ok": True, "artifact": art})
        return True

    if path == "/api/v1/narad/worktree/create":
        tid = str(req.get("thread_id") or "thread-1").strip()
        db_con = con or getattr(handler, "con", None)
        db_file = ""
        if db_con is not None:
            for r in db_con.execute("PRAGMA database_list").fetchall():
                if len(r) >= 3 and r[1] == "main" and r[2]:
                    db_file = str(r[2])
                    break
        if not db_file:
            _send_json(handler, 400, {"ok": False, "error": "On-disk SQLite DB required for worktree snapshot"})
            return True
        wt = create_worktree_snapshot(main_db=pathlib.Path(db_file), worktrees_root=_WORKTREE_ROOT, thread_id=tid, src_con=db_con)
        _WORKTREE_REGISTRY[wt["thread_id"]] = str(wt["db_path"])
        broadcast_ws_event({"type": "NARAD_EVENT", "event": "worktree_created", "thread_id": wt["thread_id"]})
        _send_json(handler, 200, {"ok": True, "thread_id": wt["thread_id"], "db_path": str(wt["db_path"])})
        return True

    if path == "/api/v1/narad/worktree/merge":
        tid = str(req.get("thread_id") or "thread-1").strip()
        wt_db_str = str(req.get("db_path") or _WORKTREE_REGISTRY.get(tid) or "")
        db_con = con or getattr(handler, "con", None)
        if db_con is None or not wt_db_str or not pathlib.Path(wt_db_str).is_file():
            _send_json(handler, 404, {"ok": False, "error": f"Unknown worktree '{tid}'"})
            return True
        res = hw_merge(db_con, pathlib.Path(wt_db_str), thread_id=tid)
        if res["violet_ghosts"]:
            broadcast_ws_event({"type": "APPROVAL_REQUIRED", "reason": "VIOLET_GHOST_CONFLICT", "violet_ghosts": res["violet_ghosts"]})
        else:
            broadcast_ws_event({"type": "NARAD_EVENT", "event": "worktree_merged", "thread_id": tid, "merged_count": res["merged_count"]})
        _send_json(handler, 200 if res["ok"] else 409, res)
        return True

    if path == "/api/v1/narad/directive":
        prompt = str(req.get("prompt") or "").strip()
        if not prompt:
            _send_json(handler, 400, {"ok": False, "error_code": "EMPTY_DIRECTIVE", "error": "Directive prompt must not be empty."})
            return True

        tid = str(req.get("thread_id") or "thr-main").strip()
        db_con = con or getattr(handler, "con", None)
        pol = get_dlp_policy(con=db_con) if db_con is not None else get_dlp_policy()
        dlp_tier = str(pol.get("tier") or "NDA_AIRGAPPED")

        prov = str(req.get("provider") or _HERMES_RUNTIME.agent_settings.get("provider") or "deterministic_offline").strip().lower()
        meta = next((p for p in PROVIDER_CATALOG if p["id"] == prov), None)
        if meta is None:
            _send_json(handler, 400, {"ok": False, "error_code": "UNKNOWN_PROVIDER", "error": f"Unknown LLM provider '{prov}'."})
            return True

        eff_model = str(req.get("model") or _HERMES_RUNTIME.agent_settings.get("model") or meta["default_model"]).strip() or meta["default_model"]
        eff_base_url = str(req.get("base_url") or _HERMES_RUNTIME.agent_settings.get("base_url") or meta["base_url"]).strip()

        if prov == "deterministic_offline":
            reply_text = (
                f"[Offline EE Planner · $0.00 · {dlp_tier}]\n"
                f"Thread: {tid}\n"
                f"Directive staged cleanly without external API calls:\n"
                f"1. Review constraints and pin locks for: {prompt[:160]}\n"
                f"2. Run Verify (F5) / DRC oracle before mutating locked=1 HW-IR entities.\n"
                f"3. Switch AI Provider to Ollama or BYOK (with Private Cloud/Open DLP) in the LLM bar above for generative synthesis."
            )
            in_tok, out_tok, cost_usd = 0, 0, 0.0
        else:
            system_prompt = (
                "You are Narad, a rigorous electronics engineering & EDA copilot for Vajra-Dhir EDA. "
                "Provide concise, verifiable hardware guidance respecting locked=1 human constraints, "
                "SI/PI rules, and component derating."
            )
            framed = frame_untrusted_text("directive", prompt)
            try:
                res = call_byok_chat(
                    prov,
                    eff_model,
                    eff_base_url,
                    [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": f"Thread: {tid}\n{framed}"},
                    ],
                    dlp_tier=dlp_tier,
                )
            except PermissionError as err:
                _send_json(handler, 403, {"ok": False, "error_code": "NDA_AIRGAP_VIOLATION", "error": redact_secrets(str(err)), "provider": prov, "dlp_tier": dlp_tier})
                return True
            except ValueError as err:
                _send_json(handler, 400, {"ok": False, "error_code": "API_KEY_MISSING", "error": redact_secrets(str(err)), "provider": prov, "dlp_tier": dlp_tier})
                return True
            except RuntimeError as err:
                msg = redact_secrets(str(err))
                code = "BUDGET_CAP_EXCEEDED" if "BUDGET_CAP_EXCEEDED" in msg else "PROVIDER_RUNTIME_ERROR"
                status = 402 if code == "BUDGET_CAP_EXCEEDED" else 502
                _send_json(handler, status, {"ok": False, "error_code": code, "error": msg, "provider": prov, "dlp_tier": dlp_tier})
                return True
            except Exception as err:
                _send_json(handler, 502, {"ok": False, "error_code": "PROVIDER_REQUEST_FAILED", "error": redact_secrets(str(err)), "provider": prov, "dlp_tier": dlp_tier})
                return True

            reply_text = str(res.get("content") or "").strip() or f"({prov} returned an empty response)"
            in_tok = int(res.get("input_tokens") or 0)
            out_tok = int(res.get("output_tokens") or 0)
            cost_usd = float(res.get("cost_usd") or 0.0)

        art = _ARTIFACT_STORE.create(
            title=f"{meta['name'].split(' (')[0]}: {prompt[:42]}",
            kind="plan",
            content=f"Directive: {prompt}\nProvider: {prov} ({eff_model})\nDLP: {dlp_tier}\n\n{reply_text}",
        )
        broadcast_ws_event({
            "type": "NARAD_EVENT",
            "event": "directive_completed",
            "thread_id": tid,
            "provider": prov,
            "model": eff_model,
            "artifact_id": art["artifact_id"],
        })
        _send_json(handler, 200, {
            "ok": True,
            "provider": prov,
            "model": eff_model,
            "dlp_tier": dlp_tier,
            "reply": reply_text,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cost_usd": cost_usd,
            "artifact": art,
        })
        return True

    return False
