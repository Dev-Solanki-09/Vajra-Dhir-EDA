"""X3 Virtual Lab routes: Renode-ngspice lockstep co-sim & Ring-2 zero-egress OCI field solvers."""

import json
import re
from typing import Any, Dict

_DIGEST_RE = re.compile(r"^sha256:[a-f0-9]{64}$")
_ALLOWED_SOLVERS = {"openems", "palace", "elmerfem", "calculix", "xyce", "renode"}


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def handle_x3_post(handler: Any, path: str, req: Dict[str, Any]) -> bool:
    if path in ("/api/v1/sim/cosim-step", "/api/sim/cosim-step"):
        _send_json(handler, 501, {
            "ok": False,
            "error": "NOT_IMPLEMENTED",
            "message": "Synthetic cosim-step disabled; use /api/v1/cosim/suite-4 for Renode+ngspice co-simulation.",
        })
        return True

    if path in ("/api/v1/sim/field-solve", "/api/sim/field-solve"):
        network_mode = str(req.get("network_mode", "")).strip()
        if network_mode != "none":
            _send_json(handler, 403, {
                "error": "RING2_EGRESS_BLOCKED",
                "message": "Ring 2 OCI solver contract requires network_mode == 'none'",
            })
            return True

        digest = str(req.get("image_digest_sha256", "")).strip()
        solver = str(req.get("solver", "openems")).strip().lower()
        if solver not in _ALLOWED_SOLVERS or not _DIGEST_RE.match(digest):
            _send_json(handler, 400, {
                "error": "INVALID_WORKER_CONTRACT",
                "message": "Unknown solver or malformed immutable sha256 image digest",
            })
            return True

        _send_json(handler, 503, {
            "ok": False,
            "error": "SOLVER_UNAVAILABLE",
            "solver": solver,
            "message": "Ring-2 OCI field solver binary not available on host; refusing to return synthetic S-parameters.",
        })
        return True

    return False
