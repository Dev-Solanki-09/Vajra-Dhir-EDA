import json
import math
import sys


def _err(code: str, message: str) -> None:
    print(json.dumps({"ok": False, "error_code": code, "error": message}))


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        _err("INVALID_JSON_INPUT", str(exc))
        return

    args = payload.get("arguments") or {}
    try:
        w = float(args.get("width_mm", 0.34))
        h = float(args.get("height_mm", 0.21))
        er = float(args.get("er", 4.3))
        t = float(args.get("copper_thickness_mm", 0.035))
    except (TypeError, ValueError) as exc:
        _err("INVALID_NUMERIC_ARGUMENT", str(exc))
        return

    if not all(math.isfinite(x) for x in (w, h, er, t)):
        _err("NON_FINITE_INPUT", "width_mm, height_mm, copper_thickness_mm, and er must be finite numbers.")
        return

    if w <= 0.0 or h <= 0.0 or t <= 0.0 or er < 1.0:
        _err(
            "OUT_OF_VALIDITY_RANGE",
            "Physical bounds violated: require width_mm > 0, height_mm > 0, copper_thickness_mm > 0, and er >= 1.0.",
        )
        return

    ratio = w / h
    # IPC-2141 / Wadell microstrip Wheeler/IPC-2141 approximation empirical validity range: 0.1 <= w/h <= 2.0, 1 <= er <= 15
    if ratio < 0.1 or ratio > 2.0 or er > 15.0:
        _err(
            "OUT_OF_VALIDITY_RANGE",
            f"IPC-2141 microstrip formula valid for 0.1 <= w/h <= 2.0 and 1 <= er <= 15; got w/h={ratio:.3f}, er={er:.2f}.",
        )
        return

    inner = (5.98 * h) / (0.8 * w + t)
    if inner <= 1.0:
        _err("OUT_OF_VALIDITY_RANGE", f"Geometry produces non-physical log argument ({inner:.3f} <= 1.0).")
        return

    z0 = (87.0 / math.sqrt(er + 1.41)) * math.log(inner)
    print(
        json.dumps(
            {
                "ok": True,
                "z0_ohm": round(z0, 2),
                "width_mm": w,
                "height_mm": h,
                "copper_thickness_mm": t,
                "er": er,
                "w_over_h": round(ratio, 3),
                "model": "IPC-2141 Microstrip",
            }
        )
    )


if __name__ == "__main__":
    main()
