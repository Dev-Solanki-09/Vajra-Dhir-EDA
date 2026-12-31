"""Strict, zero-mock S9.02.b tests: InvenTree CVE-2026-161174 version floor, CycloneDX SBOM
& REAL Typst 0.15.1 -> pypdfium2 BIS/WPC/TEC/CPCB/FCC/CE/UL compliance pack PDF.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.inventree import (  # noqa: E402
    COMPLIANCE_FRAMEWORKS,
    generate_cyclonedx_sbom,
    render_compliance_pack_pdf,
    validate_inventree_version,
)
from ee_rules.power_seq_and_errata import extract_pdf_text_bounded  # noqa: E402


def test_inventree_cve_floor_sbom_and_real_compliance_pdf(tmp_path: pathlib.Path) -> None:
    assert validate_inventree_version("1.8.0")["cve_floor_ok"] is True
    assert validate_inventree_version("1.9.2")["cve_floor_ok"] is True
    with pytest.raises(AdapterError) as exc:
        validate_inventree_version("1.7.9")
    assert exc.value.error_code == "TOOL_VERSION_MISMATCH"

    sbom = generate_cyclonedx_sbom(
        "ESP32-S3-Node",
        "0.0.8",
        [{"refdes": "U1", "mpn": "ESP32-S3-WROOM-1", "manufacturer": "Espressif", "qty": 1, "rohs": "PASS"}],
    )
    assert sbom["bomFormat"] == "CycloneDX" and sbom["specVersion"] == "1.5"
    assert sbom["components"][0]["bom-ref"] == "U1"

    pdf_info = render_compliance_pack_pdf("ESP32-S3-Node", tmp_path / "comp")
    assert pdf_info["ok"] is True and pdf_info["size_bytes"] > 1000
    text = extract_pdf_text_bounded(pdf_info["pdf_path"])
    for fw in COMPLIANCE_FRAMEWORKS:
        assert fw in text, f"Framework {fw} missing from compiled compliance PDF"
    assert "NOT_FABRICATED_0_OF_3" in text
