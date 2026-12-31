"""S7.02.c — Real Z3 SMT power-rail sequencing verifier (`RSMRST# -> PLT_RST#`) &
exact-revision Silicon Errata RAG backed by real `pypdfium2` bounded text extraction.
"""

from __future__ import annotations

import pathlib
import re

import pypdfium2 as pdfium
import z3

from ee_rules import RuleFinding


def verify_power_sequence_z3(
    rails: list[str],
    edges: list[tuple[str, str]],
    *,
    required_chains: list[tuple[str, str]] | None = None,
    rail_times_ms: dict[str, float] | None = None,
) -> tuple[bool, list[RuleFinding]]:
    """Prove power-rail sequencing consistency via Z3 Real-arithmetic SMT solver.

    Encodes strict ordering `t[a] < t[b]` for every `(a, b)` in `edges` + optional
    `required_chains` + measured/designed `rail_times_ms` ramp times.
    Returns `(True, [])` on SAT, or `(False, [RuleFinding...])` on UNSAT.
    """
    solver = z3.Solver()
    t_vars = {name: z3.Real(f"t_{re.sub(r'[^A-Za-z0-9_]', '_', name)}") for name in rails}
    for _name, tv in t_vars.items():
        solver.add(tv >= 0)

    for a, b in edges:
        if a not in t_vars or b not in t_vars:
            return False, [
                RuleFinding(
                    rule_id="EE-PWR-000",
                    code="POWER_SEQ_UNKNOWN_RAIL",
                    severity="error",
                    target=f"{a}->{b}",
                    message=f"Power sequence edge references unknown rail ({a} -> {b})",
                    remediation="Declare all sequenced rails in board power tree.",
                )
            ]
        solver.add(t_vars[a] < t_vars[b])

    for a, b in required_chains or []:
        if a not in t_vars or b not in t_vars:
            return False, [
                RuleFinding(
                    rule_id="EE-PWR-001",
                    code="POWER_SEQ_MISSING_RAIL",
                    severity="error",
                    target=f"{a}->{b}",
                    message=f"Required power-sequence rail missing: {a} -> {b}",
                    remediation=f"Add both {a} and {b} with monotonic enable sequencing.",
                )
            ]
        solver.add(t_vars[a] < t_vars[b])

    if rail_times_ms is not None:
        for name, ms in rail_times_ms.items():
            if name in t_vars:
                solver.add(t_vars[name] == z3.RealVal(str(ms)))

    res = solver.check()
    if res == z3.sat:
        return True, []

    return False, [
        RuleFinding(
            rule_id="EE-PWR-002",
            code="POWER_SEQ_VIOLATION",
            severity="error",
            target="power_seq",
            message=f"Z3 proved UNSAT on power sequence constraints (edges={edges}, times={rail_times_ms})",
            remediation="Fix inverted/cyclic enable dependencies so RSMRST# asserts before PLT_RST#.",
            uncertainty_band="formal_z3_unsat",
        )
    ]


def extract_pdf_text_bounded(pdf_path: pathlib.Path | str, *, max_pages: int = 8, max_chars: int = 20000) -> str:
    """Read real PDF text via pypdfium2 using bounded extraction (avoids RecursionError)."""
    doc = pdfium.PdfDocument(str(pdf_path))
    chunks: list[str] = []
    total = 0
    try:
        for idx in range(min(len(doc), max_pages)):
            page = doc[idx]
            tp = page.get_textpage()
            try:
                txt = tp.get_text_bounded()
            finally:
                tp.close()
                page.close()
            if txt:
                chunks.append(txt)
                total += len(txt)
                if total >= max_chars:
                    break
    finally:
        doc.close()
    return "\n".join(chunks)[:max_chars]


def audit_errata_exact_revision(
    part_mpn: str,
    design_silicon_rev: str,
    errata_text: str,
    *,
    required_errata_rev: str | None = None,
) -> list[RuleFinding]:
    """Verify errata document applies to the EXACT silicon revision on the BOM."""
    m_revs = sorted(set(re.findall(r"\bRev(?:ision)?\s*([A-Z0-9]+(?:\.[0-9]+)?)\b", errata_text, re.IGNORECASE)))
    expected = (required_errata_rev or design_silicon_rev).strip().upper()
    found_upper = {r.upper() for r in m_revs}

    if not m_revs:
        return [
            RuleFinding(
                rule_id="EE-ERR-001",
                code="ERRATA_REV_UNVERIFIED",
                severity="error",
                target=part_mpn,
                message=f"Errata text for {part_mpn} contains no machine-readable silicon revision tag",
                remediation="Attach official silicon-revision-tagged errata PDF before Gate 8.",
                uncertainty_band="unverified_source",
            )
        ]
    if expected not in found_upper:
        return [
            RuleFinding(
                rule_id="EE-ERR-002",
                code="ERRATA_REV_MISMATCH",
                severity="error",
                target=part_mpn,
                message=f"Errata covers {m_revs}, which does NOT match BOM silicon revision {expected}",
                remediation=f"Replace errata source with revision {expected} sheet for {part_mpn}.",
                uncertainty_band="rev_mismatch",
            )
        ]
    return []
