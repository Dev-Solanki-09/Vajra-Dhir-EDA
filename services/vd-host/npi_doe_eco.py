"""S9.02.a — NPI Build Matrix (DOE A-D), tamper-evident ECO hash-chain ledger,
exact SPC/Cpk statistics, and FA photo coordinate pinning.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from typing import Any

from adapters.common import AdapterError

VALID_DOE_LEGS = ("A", "B", "C", "D")


def create_doe_build_matrix(legs: list[dict[str, Any]]) -> dict[str, Any]:
    seen: set[str] = set()
    for leg in legs:
        code = str(leg.get("leg", "")).upper()
        if code not in VALID_DOE_LEGS or code in seen:
            raise AdapterError("INVALID_SCHEMA", f"Invalid or duplicate DOE leg {code!r} (expected unique A-D)")
        if int(leg.get("qty", 0)) <= 0:
            raise AdapterError("INVALID_SCHEMA", f"DOE leg {code} qty must be > 0")
        seen.add(code)
    return {"ok": True, "legs": legs, "total_units": sum(int(x["qty"]) for x in legs)}


class EcoLedger:
    """Append-only SHA-256 hash-chained ECO ledger (detects any silent retroactive edit)."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []

    def append(self, eco_id: str, summary: str, author: str, *, gate8_approved: bool = False) -> dict[str, Any]:
        if not eco_id.strip() or not summary.strip():
            raise AdapterError("INVALID_SCHEMA", "ECO id and summary required")
        prev_hash = self._entries[-1]["entry_sha256"] if self._entries else "0" * 64
        body = {
            "seq": len(self._entries) + 1,
            "eco_id": eco_id.strip(),
            "summary": summary.strip(),
            "author": author.strip(),
            "gate8_approved": gate8_approved,
            "prev_sha256": prev_hash,
        }
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
        rec = {**body, "entry_sha256": digest}
        self._entries.append(rec)
        return rec

    def verify_chain(self) -> tuple[bool, str | None]:
        prev = "0" * 64
        for idx, rec in enumerate(self._entries):
            if rec["prev_sha256"] != prev:
                return False, f"BROKEN_PREV_HASH_AT_SEQ_{idx + 1}"
            body = {k: v for k, v in rec.items() if k != "entry_sha256"}
            expected = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
            if rec["entry_sha256"] != expected:
                return False, f"TAMPERED_ENTRY_AT_SEQ_{idx + 1}"
            prev = rec["entry_sha256"]
        return True, None

    def entries(self) -> list[dict[str, Any]]:
        return [dict(e) for e in self._entries]


def compute_spc_cpk(
    samples: list[float],
    lsl: float,
    usl: float,
    *,
    min_cpk: float = 1.33,
) -> dict[str, Any]:
    """Compute exact sample mean, stddev (N-1), Cp, and Cpk against [LSL, USL]."""
    if len(samples) < 5:
        raise AdapterError("INVALID_SCHEMA", "SPC/Cpk requires >= 5 measured samples")
    if usl <= lsl:
        raise AdapterError("INVALID_SCHEMA", "USL must be > LSL")
    if not all(math.isfinite(x) for x in samples):
        raise AdapterError("INVALID_SCHEMA", "Non-finite SPC sample")
    mean = statistics.fmean(samples)
    sigma = statistics.stdev(samples)
    if sigma == 0.0:
        cp = float("inf")
        cpk = float("inf") if lsl <= mean <= usl else float("-inf")
    else:
        cp = (usl - lsl) / (6.0 * sigma)
        cpk = min((usl - mean) / (3.0 * sigma), (mean - lsl) / (3.0 * sigma))
    return {
        "n": len(samples),
        "mean": mean,
        "sigma": sigma,
        "cp": cp,
        "cpk": cpk,
        "passed": cpk >= min_cpk,
    }


def pin_fa_photo_marker(
    photo_sha256: str,
    refdes: str,
    x_nm: int,
    y_nm: int,
    board_width_nm: int,
    board_height_nm: int,
    defect_class: str,
) -> dict[str, Any]:
    """Pin an AOI/X-ray/FA defect marker strictly inside integer-nm board bounds."""
    if len(photo_sha256) != 64:
        raise AdapterError("INVALID_SCHEMA", "photo_sha256 must be a 64-char hex digest")
    if x_nm < 0 or y_nm < 0 or x_nm > board_width_nm or y_nm > board_height_nm:
        raise AdapterError("INVALID_SCHEMA", f"FA marker ({x_nm}, {y_nm}) outside board bounds")
    return {
        "photo_sha256": photo_sha256,
        "refdes": refdes,
        "x_nm": x_nm,
        "y_nm": y_nm,
        "defect_class": defect_class,
    }
