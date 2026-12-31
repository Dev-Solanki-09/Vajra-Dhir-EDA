"""Real executable handlers for cli/vd_cli (zero no-op stubs, zero fake 200 OKs)."""

from __future__ import annotations

import json
import os
import pathlib
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
COMMANDS_JSON = pathlib.Path(__file__).resolve().parent / "commands.json"
DEFAULT_STATE_PATH = REPO_ROOT / ".vd-cache" / "vd-cli-state.json"


def load_catalog() -> dict[str, dict[str, Any]]:
    data = json.loads(COMMANDS_JSON.read_text(encoding="utf-8"))
    return {c["control_id"]: c for c in data["commands"]}


def assert_strict_loopback_url(raw_url: str) -> str:
    parsed = urllib.parse.urlparse(raw_url)
    if parsed.scheme != "http":
        raise ValueError(f"ORIGIN_REJECTED: only loopback http:// allowed (got {parsed.scheme!r})")
    if parsed.username or parsed.password:
        raise ValueError("ORIGIN_REJECTED: userinfo forbidden in loopback daemon URL")
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(f"ORIGIN_REJECTED: non-loopback host {parsed.hostname!r}")
    if not parsed.port:
        raise ValueError("ORIGIN_REJECTED: explicit port required")
    return f"http://{parsed.hostname}:{parsed.port}"


def _read_state(state_path: pathlib.Path) -> dict[str, Any]:
    if not state_path.is_file():
        return {"rev": 0, "locked_ids": [], "controls": {}, "history": []}
    return json.loads(state_path.read_text(encoding="utf-8"))


def _write_state_atomic(state_path: pathlib.Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, state_path)


def dispatch_command(
    control_id: str,
    params: dict[str, Any] | None = None,
    *,
    state_path: pathlib.Path = DEFAULT_STATE_PATH,
    daemon_url: str = "http://127.0.0.1:41900",
    timeout_sec: float = 2.0,
) -> tuple[int, dict[str, Any]]:
    """Execute a canonical parity control command and return (exit_code, result_dict)."""
    catalog = load_catalog()
    spec = catalog.get(control_id)
    if spec is None:
        return 1, {"ok": False, "error_code": "UNKNOWN_COMMAND", "control_id": control_id}

    payload = dict(params or {})
    handler = spec["handler"]

    if handler == "future_solver":
        return 3, {
            "ok": False,
            "error_code": "ENGINE_UNAVAILABLE",
            "control_id": control_id,
            "target_stage": spec["target_stage"],
            "message": f"External solver '{control_id}' is scheduled for {spec['target_stage']} and is not staged yet.",
        }

    if handler == "backend_rpc":
        try:
            base = assert_strict_loopback_url(daemon_url)
        except ValueError as exc:
            return 2, {"ok": False, "error_code": "ORIGIN_REJECTED", "control_id": control_id, "message": str(exc)}
        url = base + spec["endpoint"]
        req = urllib.request.Request(
            url,
            data=json.dumps({"control_id": control_id, "params": payload}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return 0, {
                    "ok": True,
                    "control_id": control_id,
                    "endpoint": spec["endpoint"],
                    "http_status": resp.status,
                    "body": json.loads(raw) if raw.strip().startswith(("{", "[")) else raw,
                }
        except urllib.error.HTTPError as exc:
            return 1, {
                "ok": False,
                "error_code": "BACKEND_HTTP_ERROR",
                "control_id": control_id,
                "http_status": exc.code,
                "endpoint": spec["endpoint"],
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return 3, {
                "ok": False,
                "error_code": "DAEMON_OFFLINE",
                "control_id": control_id,
                "endpoint": spec["endpoint"],
                "message": str(exc),
            }

    # Real deterministic local_state execution with atomic persistence and lock enforcement
    state = _read_state(state_path)
    target_id = str(payload.get("target_id", "")).strip()
    if target_id and target_id in state.get("locked_ids", []):
        return 2, {
            "ok": False,
            "error_code": "KERNEL_LOCK_VIOLATION",
            "control_id": control_id,
            "message": f"Target '{target_id}' is human-locked",
        }

    if control_id == "lock.toggle" and target_id:
        locks = set(state.get("locked_ids", []))
        if target_id in locks:
            locks.remove(target_id)
        else:
            locks.add(target_id)
        state["locked_ids"] = sorted(locks)

    state["rev"] = int(state.get("rev", 0)) + 1
    state.setdefault("controls", {})[control_id] = {
        "label": spec["label"],
        "source_kind": spec["source_kind"],
        "params": payload,
        "rev": state["rev"],
    }
    hist = state.setdefault("history", [])
    hist.append({"rev": state["rev"], "control_id": control_id})
    if len(hist) > 500:
        del hist[:-500]
    _write_state_atomic(state_path, state)

    return 0, {
        "ok": True,
        "control_id": control_id,
        "handler": "local_state",
        "cli_parity": spec["cli_parity"],
        "rev": state["rev"],
        "state_path": str(state_path),
    }
