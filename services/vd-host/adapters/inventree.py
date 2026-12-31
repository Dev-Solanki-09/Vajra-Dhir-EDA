"""S9.02.b — InvenTree (>=1.8.0 CVE-2026-161174 floor), CycloneDX-compatible SBOM
generator, and BIS/WPC/TEC/CPCB/FCC/CE/UL Typst compliance PDF pack builder.
"""

from __future__ import annotations

import pathlib
from typing import Any

from adapters.common import AdapterError
from adapters.typst import TypstAdapter, probe_typst

MIN_INVENTREE_VERSION = (1, 8, 0)
COMPLIANCE_FRAMEWORKS = ("BIS", "WPC", "TEC", "CPCB", "FCC", "CE", "UL")


def validate_inventree_version(version_str: str) -> dict[str, Any]:
    """Reject InvenTree < 1.8.0 to block CVE-2026-161174 and older auth CVEs."""
    parts = [int(x) for x in version_str.strip().lstrip("v").split(".")[:3] if x.isdigit()]
    if len(parts) < 2:
        raise AdapterError("INVALID_SCHEMA", f"Unparseable InvenTree version {version_str!r}")
    ver = (parts[0], parts[1], parts[2] if len(parts) > 2 else 0)
    if ver < MIN_INVENTREE_VERSION:
        raise AdapterError(
            "TOOL_VERSION_MISMATCH",
            f"InvenTree {version_str} < 1.8.0 (blocked due to CVE-2026-161174)",
        )
    return {"ok": True, "version": f"{ver[0]}.{ver[1]}.{ver[2]}", "cve_floor_ok": True}


def generate_cyclonedx_sbom(
    project_name: str,
    version: str,
    bom_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Emit deterministic CycloneDX 1.5 JSON SBOM for hardware & firmware components."""
    components = [
        {
            "type": item.get("type", "device"),
            "name": str(item["mpn"]),
            "bom-ref": str(item["refdes"]),
            "supplier": {"name": str(item.get("manufacturer", "UNKNOWN"))},
            "properties": [
                {"name": "vajra:qty", "value": str(item.get("qty", 1))},
                {"name": "vajra:rohs", "value": str(item.get("rohs", "UNKNOWN"))},
            ],
        }
        for item in sorted(bom_items, key=lambda x: str(x["refdes"]))
    ]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "metadata": {"component": {"name": project_name, "version": version, "type": "device"}},
        "components": components,
    }


def render_compliance_pack_pdf(
    project_name: str,
    work_dir: pathlib.Path | str,
    *,
    frameworks: tuple[str, ...] = COMPLIANCE_FRAMEWORKS,
) -> dict[str, Any]:
    """Render a real regulatory compliance checklist PDF using staged Typst 0.15.1."""
    info = probe_typst()
    if not info["found"]:
        raise AdapterError("ENGINE_UNAVAILABLE", "Typst 0.15.1 is not staged")
    wdir = pathlib.Path(work_dir).resolve()
    wdir.mkdir(parents=True, exist_ok=True)
    typ_path = wdir / "compliance_pack.typ"
    pdf_path = wdir / "compliance_pack.pdf"

    rows = "\n".join(f"- *{fw}*: Software pre-check scaffold (PENDING physical lab report — NOT_FABRICATED_0_OF_3)." for fw in frameworks)
    typ_path.write_text(
        f"= Regulatory Compliance Pack — {project_name}\n\n"
        "Status: `NOT_FABRICATED_0_OF_3` (software pre-certification checklist only).\n\n"
        f"{rows}\n",
        encoding="utf-8",
    )
    typst = TypstAdapter()
    typst.compile_document(typ_path, pdf_path, root_dir=wdir)
    return {
        "ok": True,
        "pdf_path": str(pdf_path),
        "frameworks": list(frameworks),
        "size_bytes": pdf_path.stat().st_size,
    }
