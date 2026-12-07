"""
Board Templates Marketplace & `.vd-board/` Importer Routes (`/api/v1/board-packs/*`).
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
import urllib.parse
from typing import Any, Dict

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_PACKS_PARENT = _REPO_ROOT / "packages" / "vd-board-packs"
if str(_PACKS_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKS_PARENT))

from vd_board_packs.catalog import get_board_pack, import_board_template, list_catalog  # noqa: E402

try:
    from .kicad_routes import broadcast_ws_event
except ImportError:
    from kicad_routes import broadcast_ws_event


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def handle_board_pack_get(
    handler: Any,
    path: str,
    full_path: str = "",
    con: sqlite3.Connection | None = None,
) -> bool:
    if path == "/api/v1/board-packs/catalog":
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(full_path or path).query)
        q = (qs.get("q") or [""])[0]
        fam = (qs.get("family") or [""])[0]
        _send_json(handler, 200, {"boards": list_catalog(query=q, family=fam)})
        return True
    if path.startswith("/api/v1/board-packs/inspect/"):
        bid = path.rsplit("/", 1)[-1].strip()
        pack = get_board_pack(bid)
        if pack is None:
            _send_json(handler, 404, {"error": f"Unknown board pack '{bid}'"})
            return True
        _send_json(handler, 200, {"board": pack})
        return True
    return False


def handle_board_pack_post(
    handler: Any,
    path: str,
    req: Dict[str, Any],
    con: sqlite3.Connection | None = None,
) -> bool:
    if path == "/api/v1/board-packs/import":
        bid = str(req.get("board_id") or "").strip()
        db_con = con or getattr(handler, "con", None)
        if db_con is None:
            _send_json(handler, 500, {"ok": False, "error": "HW-IR connection unavailable"})
            return True
        try:
            res = import_board_template(db_con, bid)
            broadcast_ws_event({"type": "board_pack_imported", "board_id": bid, "refdes": res["refdes"]})
            _send_json(handler, 200, res)
        except KeyError as exc:
            _send_json(handler, 404, {"ok": False, "error": str(exc)})
        except ValueError as exc:
            _send_json(handler, 400, {"ok": False, "error": str(exc)})
        return True
    return False
