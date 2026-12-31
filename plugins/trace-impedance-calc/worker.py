"""Isolated IPC-2141 microstrip characteristic impedance worker (zero network/FS)."""

from __future__ import annotations

import json
import math
import sys


def microstrip_z0(w_mm: float, h_mm: float, t_mm: float = 0.035, er: float = 4.2) -> float:
    w_eff = max(0.01, float(w_mm))
    h_eff = max(0.01, float(h_mm))
    t_eff = max(0.001, float(t_mm))
    er_eff = max(1.0, float(er))
    return (87.0 / math.sqrt(er_eff + 1.41)) * math.log((5.98 * h_eff) / (0.8 * w_eff + t_eff))


def main() -> None:
    raw = sys.stdin.read().strip()
    req = json.loads(raw) if raw else {}
    args = dict(req.get("arguments") or {})
    w = float(args.get("trace_width_mm", 0.28))
    h = float(args.get("dielectric_h_mm", 0.15))
    t = float(args.get("copper_t_mm", 0.035))
    er = float(args.get("er", 4.2))
    z0 = microstrip_z0(w, h, t, er)
    sys.stdout.write(
        json.dumps(
            {
                "ok": True,
                "plugin_id": "trace-impedance-calc",
                "z0_ohm": round(z0, 3),
                "formula": "IPC-2141_microstrip",
                "inputs": {"trace_width_mm": w, "dielectric_h_mm": h, "copper_t_mm": t, "er": er},
            }
        )
    )


if __name__ == "__main__":
    main()
