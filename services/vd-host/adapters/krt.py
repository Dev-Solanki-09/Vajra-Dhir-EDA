"""Proposer-only KRT adapter, deterministic proposal scorer & FreeRouting step-debug / zone refill (S7.03).

Key architectural rule:
- External routing proposers (KRT) are strictly **proposer-only**: they NEVER mutate a
  `.kicad_pcb` or Hardware IR directly. Every candidate proposal is validated and scored
  deterministically (hard-rejecting DRC shorts and human-locked keepout violations).
- Honest probe: when `krt` is not staged in `.vd-runtime/`, returns `ENGINE_UNAVAILABLE`.
- FreeRouting step-debug and KiCad zone-refill call the REAL staged binaries
  (`FreeRouting 2.6.0` + `Temurin JDK 25` + `kicad-cli 10.0.8 --refill-zones`).
"""

from __future__ import annotations

import pathlib
import re
import shutil
from dataclasses import dataclass
from typing import Any

from adapters.common import AdapterError, run_subprocess, sha256_file
from adapters.freerouting import FreeroutingAdapter, probe_freerouting
from adapters.kicad import KicadAdapter

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_WIRE_RE = re.compile(r"\(wire\b", re.IGNORECASE)
_VIA_RE = re.compile(r"\(via\b", re.IGNORECASE)


def probe_krt(
    *,
    explicit_path: pathlib.Path | str | None = None,
    allow_path_fallback: bool = False,
) -> dict[str, Any]:
    """Probe staged KRT binary; never fakes availability when absent."""
    candidates: list[pathlib.Path] = []
    if explicit_path is not None:
        candidates.append(pathlib.Path(explicit_path))
    else:
        for rel in (
            ".vd-runtime/krt/krt.exe",
            ".vd-runtime/krt/krt",
            ".vd-runtime/tools/krt/krt.exe",
            ".vd-runtime/tools/krt/krt",
        ):
            p = REPO_ROOT / rel
            if p.is_file():
                candidates.append(p)
        if allow_path_fallback:
            found = shutil.which("krt")
            if found:
                candidates.append(pathlib.Path(found))

    if not candidates or not candidates[0].is_file():
        return {
            "available": False,
            "error_code": "ENGINE_UNAVAILABLE",
            "mode": "proposer_only",
            "path": None,
            "reason": "KRT binary is not staged in .vd-runtime/ (proposer-only mode)",
        }

    exe = candidates[0]
    proc = run_subprocess([str(exe), "--version"], cwd=exe.parent, timeout_sec=15.0, engine_id="krt")
    if proc.returncode != 0:
        return {
            "available": False,
            "error_code": "ENGINE_CRASHED",
            "mode": "proposer_only",
            "path": str(exe),
            "reason": f"KRT version probe failed (rc={proc.returncode})",
        }
    return {
        "available": True,
        "error_code": None,
        "mode": "proposer_only",
        "path": str(exe),
        "version": (proc.stdout or proc.stderr).strip()[:64],
    }


@dataclass(frozen=True)
class RouteProposal:
    proposal_id: str
    source_engine: str
    short_count: int
    unconnected_count: int
    locked_violations: int
    total_length_nm: int
    via_count: int
    max_skew_ps: float = 0.0
    ses_path: str = ""


@dataclass(frozen=True)
class ScoredProposal:
    proposal_id: str
    accepted: bool
    reject_reason: str | None
    cost_score: float


def score_route_proposals(
    proposals: list[RouteProposal],
    *,
    max_allowed_skew_ps: float = 2.0,
) -> tuple[ScoredProposal | None, list[ScoredProposal]]:
    """Deterministically score proposer-only route candidates.

    Hard rejections (never committed):
    - `locked_violations > 0` -> `KERNEL_LOCK_VIOLATION`
    - `short_count > 0` -> `DRC_SHORT_REJECTED`
    - negative length/counts -> `INVALID_SCHEMA`

    Winner selection minimizes `(unconnected_count, via_count, total_length_nm, max_skew_ps)`.
    """
    scored: list[ScoredProposal] = []
    valid_pairs: list[tuple[tuple[float, ...], ScoredProposal]] = []

    for prop in proposals:
        if prop.total_length_nm < 0 or prop.via_count < 0 or prop.short_count < 0 or prop.unconnected_count < 0:
            scored.append(
                ScoredProposal(prop.proposal_id, False, "INVALID_SCHEMA", float("inf"))
            )
            continue
        if prop.locked_violations > 0:
            scored.append(
                ScoredProposal(prop.proposal_id, False, "KERNEL_LOCK_VIOLATION", float("inf"))
            )
            continue
        if prop.short_count > 0:
            scored.append(
                ScoredProposal(prop.proposal_id, False, "DRC_SHORT_REJECTED", float("inf"))
            )
            continue

        skew_penalty = max(0.0, prop.max_skew_ps - max_allowed_skew_ps) * 1000.0
        cost = (
            prop.unconnected_count * 1_000_000.0
            + prop.via_count * 500.0
            + (prop.total_length_nm / 1_000_000.0) * 10.0
            + skew_penalty
        )
        sp = ScoredProposal(prop.proposal_id, True, None, cost)
        scored.append(sp)
        valid_pairs.append(((float(prop.unconnected_count), float(prop.via_count), float(prop.total_length_nm), prop.max_skew_ps), sp))

    if not valid_pairs:
        return None, scored
    valid_pairs.sort(key=lambda pair: (pair[0], pair[1].proposal_id))
    return valid_pairs[0][1], scored


def run_freerouting_step_debug_and_refill(
    pcb_path: pathlib.Path | str,
    work_dir: pathlib.Path | str,
    *,
    max_passes: int = 5,
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    """Run real DSN export -> real FreeRouting 2.6.0 step-debug -> real SES import -> real KiCad DRC --refill-zones."""
    fr_info = probe_freerouting()
    if not fr_info.get("found"):
        raise AdapterError("ENGINE_UNAVAILABLE", f"FreeRouting 2.6.0 not staged: {fr_info}")

    src = pathlib.Path(pcb_path).resolve()
    wdir = pathlib.Path(work_dir).resolve()
    wdir.mkdir(parents=True, exist_ok=True)
    if not src.is_file():
        raise AdapterError("INVALID_SCHEMA", f"Missing PCB file: {src}")

    kicad = KicadAdapter()
    fr = FreeroutingAdapter()

    dsn_path = wdir / "step_input.dsn"
    ses_path = wdir / "step_output.ses"
    routed_pcb = wdir / "step_routed.kicad_pcb"

    drc_before = kicad.run_drc(src, wdir / "drc_before.json", refill_zones=True)
    kicad.export_specctra_dsn(src, dsn_path)
    fr_res = fr.run_route(dsn_path, ses_path, max_passes=max_passes, offline_mode=True, timeout_sec=timeout_sec)

    ses_text = ses_path.read_text(encoding="utf-8", errors="replace")
    wire_count = len(_WIRE_RE.findall(ses_text))
    via_count = len(_VIA_RE.findall(ses_text))

    kicad.import_specctra_ses(src, ses_path, routed_pcb)
    drc_after = kicad.run_drc(routed_pcb, wdir / "drc_after.json", refill_zones=True)

    return {
        "ok": True,
        "step_artifacts": {
            "dsn_sha256": sha256_file(dsn_path),
            "ses_sha256": sha256_file(ses_path),
            "routed_pcb_sha256": sha256_file(routed_pcb),
        },
        "freerouting_version": fr_res.engine.version,
        "ses_wires": wire_count,
        "ses_vias": via_count,
        "drc_before_unconnected": drc_before.data.get("unconnected_count", 0),
        "drc_after_unconnected": drc_after.data.get("unconnected_count", 0),
        "drc_after_errors": drc_after.data.get("error_count", 0),
        "zones_refilled": True,
    }
