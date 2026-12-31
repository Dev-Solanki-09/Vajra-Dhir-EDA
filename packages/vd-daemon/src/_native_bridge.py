"""Rust-only `vd kernel` bridge (zero duplicate pure-Python geometry/DRC mirrors)."""

from __future__ import annotations

from typing import Any, Dict

from vd_kernel_bridge import SUPPORTED_OPS, _find_vd_kernel_binary, invoke_vd_kernel


def run_kernel_op(op: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute a kernel operation strictly via compiled Rust `vd kernel <op>`.

    Per `ARCHITECTURE_LOCK.md` (`L-05`), duplicate pure-Python geometry/DRC
    fallbacks are removed: when the compiled binary is absent, fail closed
    with `TOOL_MISSING_UNVERIFIED`.
    """
    if op not in SUPPORTED_OPS:
        return {"ok": False, "error": f"Unsupported kernel op '{op}'", "parity_verified": False}

    if not _find_vd_kernel_binary():
        return {
            "ok": False,
            "error_code": "TOOL_MISSING_UNVERIFIED",
            "error": "Compiled Rust `vd` kernel binary not found; pure-Python DRC mirror removed.",
            "engine": "rust-vd-kernel-missing",
            "op": op,
            "parity_verified": False,
        }

    res = invoke_vd_kernel(op, payload)
    res.setdefault("engine", "rust-vd-kernel")
    res["parity_verified"] = bool(res.get("ok", False))
    return res
