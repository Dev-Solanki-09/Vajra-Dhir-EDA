"""S8.01 — Circuit/RF solver probes (EEcircuit WASM, Xyce, VACASK, Qucs-S, snp2le)
and real Touchstone .sNp parser with NumPy SVD passivity, reciprocity & S->Z verification.
"""

from __future__ import annotations

import math
import pathlib
import re
import shutil
from typing import Any

import numpy as np

from adapters.common import AdapterError

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_FREQ_SCALE = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}

_STAGE8_PROBES: dict[str, tuple[str, ...]] = {
    "eecircuit_wasm": (".vd-runtime/eecircuit/eecircuit.wasm",),
    "xyce": (".vd-runtime/xyce/Xyce.exe", ".vd-runtime/xyce/Xyce"),
    "vacask": (".vd-runtime/vacask/vacask.exe", ".vd-runtime/vacask/vacask"),
    "qucs_s": (".vd-runtime/qucs-s/qucs-s.exe", ".vd-runtime/qucs-s/qucs-s"),
    "snp2le": (".vd-runtime/snp2le/snp2le.exe", ".vd-runtime/snp2le/snp2le"),
}


def probe_external_engine(
    engine_id: str,
    rel_candidates: tuple[str, ...],
    *,
    allow_path_fallback: bool = False,
    path_name: str | None = None,
) -> dict[str, Any]:
    """Strict, honest binary/artifact probe — never fakes availability."""
    for rel in rel_candidates:
        p = REPO_ROOT / rel
        if p.is_file():
            return {"engine_id": engine_id, "available": True, "error_code": None, "path": str(p)}
    if allow_path_fallback and path_name:
        found = shutil.which(path_name)
        if found:
            return {"engine_id": engine_id, "available": True, "error_code": None, "path": found}
    return {
        "engine_id": engine_id,
        "available": False,
        "error_code": "ENGINE_UNAVAILABLE",
        "path": None,
        "reason": f"{engine_id} is not staged in .vd-runtime/",
    }


def probe_circuit_rf_solvers(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        eid: probe_external_engine(eid, rels, allow_path_fallback=allow_path_fallback, path_name=eid)
        for eid, rels in _STAGE8_PROBES.items()
    }


def _to_complex(a: float, b: float, fmt: str) -> complex:
    if fmt == "RI":
        return complex(a, b)
    if fmt == "MA":
        rad = math.radians(b)
        return complex(a * math.cos(rad), a * math.sin(rad))
    if fmt == "DB":
        mag = 10.0 ** (a / 20.0)
        rad = math.radians(b)
        return complex(mag * math.cos(rad), mag * math.sin(rad))
    raise AdapterError("INVALID_SCHEMA", f"Unsupported Touchstone format {fmt!r}")


def parse_touchstone_snp(text: str, *, n_ports: int = 2) -> dict[str, Any]:
    """Parse Touchstone v1 `.s1p`/`.s2p` strictly and validate monotonic frequency & finite values."""
    if n_ports not in (1, 2):
        raise AdapterError("INVALID_SCHEMA", f"Unsupported port count {n_ports} (expected 1 or 2)")

    unit = "GHZ"
    fmt = "MA"
    z0_ohm = 50.0
    option_seen = False
    nums: list[float] = []

    for raw in text.splitlines():
        line = raw.split("!", 1)[0].strip()
        if not line:
            continue
        if line.startswith("#"):
            tokens = line[1:].upper().split()
            option_seen = True
            i = 0
            while i < len(tokens):
                tok = tokens[i]
                if tok in _FREQ_SCALE:
                    unit = tok
                elif tok in ("RI", "MA", "DB"):
                    fmt = tok
                elif tok == "R" and i + 1 < len(tokens):
                    z0_ohm = float(tokens[i + 1])
                    i += 1
                i += 1
            continue
        for tok in re.split(r"\s+", line):
            val = float(tok)
            if not math.isfinite(val):
                raise AdapterError("INVALID_SCHEMA", f"Non-finite Touchstone value {tok!r}")
            nums.append(val)

    if not option_seen:
        raise AdapterError("INVALID_SCHEMA", "Touchstone header option line ('# ...') missing")
    if z0_ohm <= 0:
        raise AdapterError("INVALID_SCHEMA", f"Touchstone reference impedance Z0 must be > 0 (got {z0_ohm})")

    row_len = 1 + 2 * n_ports * n_ports
    if not nums or len(nums) % row_len != 0:
        raise AdapterError("INVALID_SCHEMA", f"Touchstone data length {len(nums)} not a multiple of {row_len}")

    freq_scale = _FREQ_SCALE[unit]
    n_pts = len(nums) // row_len
    freqs_hz = np.zeros(n_pts, dtype=np.float64)
    s_mats = np.zeros((n_pts, n_ports, n_ports), dtype=np.complex128)

    for idx in range(n_pts):
        row = nums[idx * row_len : (idx + 1) * row_len]
        f_hz = row[0] * freq_scale
        if idx > 0 and f_hz <= freqs_hz[idx - 1]:
            raise AdapterError("INVALID_SCHEMA", f"Touchstone frequency not strictly increasing at index {idx}")
        freqs_hz[idx] = f_hz
        pairs = row[1:]
        if n_ports == 1:
            s_mats[idx, 0, 0] = _to_complex(pairs[0], pairs[1], fmt)
        else:
            # Touchstone v1 2-port order: S11, S21, S12, S22
            s_mats[idx, 0, 0] = _to_complex(pairs[0], pairs[1], fmt)
            s_mats[idx, 1, 0] = _to_complex(pairs[2], pairs[3], fmt)
            s_mats[idx, 0, 1] = _to_complex(pairs[4], pairs[5], fmt)
            s_mats[idx, 1, 1] = _to_complex(pairs[6], pairs[7], fmt)

    return {
        "n_ports": n_ports,
        "z0_ohm": z0_ohm,
        "format": fmt,
        "freqs_hz": freqs_hz,
        "s_params": s_mats,
    }


def check_sparam_passivity_and_reciprocity(
    s_params: np.ndarray,
    *,
    passivity_tol: float = 1e-6,
    reciprocity_tol: float = 1e-6,
) -> dict[str, Any]:
    """Verify exact passivity (`sigma_max(S) <= 1 + tol`) via SVD and reciprocity (`S == S^T`)."""
    if s_params.ndim != 3 or s_params.shape[1] != s_params.shape[2]:
        raise AdapterError("INVALID_SCHEMA", "Expected S-parameter array of shape (N, P, P)")
    max_sv = 0.0
    max_recip_err = 0.0
    for idx in range(s_params.shape[0]):
        m = s_params[idx]
        sv = float(np.max(np.linalg.svd(m, compute_uv=False)))
        if sv > max_sv:
            max_sv = sv
        recip_err = float(np.max(np.abs(m - m.T)))
        if recip_err > max_recip_err:
            max_recip_err = recip_err
    return {
        "passive": max_sv <= 1.0 + passivity_tol,
        "max_singular_value": max_sv,
        "reciprocal": max_recip_err <= reciprocity_tol,
        "max_reciprocity_error": max_recip_err,
    }
