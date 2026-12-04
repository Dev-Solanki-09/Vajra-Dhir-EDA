"""Phase 7 (M-ACT-21) verification: Coordinate-preserving PDF citations, pint+Z3 feasibility, and 3D clash."""

from __future__ import annotations

import pathlib
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (
    ROOT / "packages" / "kg-brain" / "src",
    ROOT / "packages" / "symbolic-verifier" / "src",
    ROOT / "packages" / "vd-daemon" / "src",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from clash_3d import check_3d_enclosure_clash  # noqa: E402
from datasheet_quarantine import extract_cited_spans_with_coords  # noqa: E402
from req_feasibility import verify_requirements_feasibility  # noqa: E402


def _minimal_pdf_with_text(text: str) -> bytes:
    """Build a minimal valid single-page PDF containing `text` for pdfplumber."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def test_datasheet_coordinate_preserving_citations() -> None:
    with pytest.raises(FileNotFoundError):
        extract_cited_spans_with_coords("nonexistent_datasheet_12345.pdf", 1)

    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = pathlib.Path(tmp) / "tps54302.pdf"
        pdf_path.write_bytes(_minimal_pdf_with_text("VIN 28V IOUT 3A"))

        res = extract_cited_spans_with_coords(str(pdf_path), 1, query_terms=["28V", "3A"])
        assert res["ok"] is True
        assert res["backend"] == "pdfplumber"
        assert len(res["pdf_sha256"]) == 64
        assert res["citation_count"] == 2
        for c in res["citations"]:
            assert c["page"] == 1
            x0, y0, x1, y1 = c["bbox_norm"]
            assert 0.0 <= x0 < x1 <= 1.0
            assert 0.0 <= y0 < y1 <= 1.0


def test_pint_z3_requirements_feasibility() -> None:
    sat_res = verify_requirements_feasibility(
        [
            {"id": "REQ_VDD", "param": "vdd", "unit": "V", "actual": "3300 mV", "min": "3.0 V", "max": "3.6 V"},
            {"id": "REQ_TJ", "param": "tj", "unit": "degC", "actual": "85 degC", "max": "125 degC"},
        ]
    )
    assert sat_res["sat"] is True
    assert sat_res["normalized_values"]["vdd:REQ_VDD"] == pytest.approx(3.3)
    assert sat_res["unsat_core"] == []

    unsat_res = verify_requirements_feasibility(
        [
            {"id": "REQ_VDD", "param": "vdd", "unit": "V", "actual": "5500 mV", "min": "3.0 V", "max": "3.6 V"},
        ]
    )
    assert unsat_res["sat"] is False
    assert "REQ_VDD_max" in unsat_res["unsat_core"]


def test_3d_enclosure_clash_and_oob() -> None:
    enclosure = {
        "x_min_nm": 0,
        "x_max_nm": 50_000_000,
        "y_min_nm": 0,
        "y_max_nm": 50_000_000,
        "z_min_nm": 0,
        "z_max_nm": 10_000_000,
    }
    ok_res = check_3d_enclosure_clash(
        [
            {"refdes": "U1", "x_nm": 10_000_000, "y_nm": 10_000_000, "z_nm": 0, "w_nm": 4_000_000, "h_nm": 4_000_000, "height_nm": 2_000_000},
            {"refdes": "L1", "x_nm": 25_000_000, "y_nm": 25_000_000, "z_nm": 0, "w_nm": 6_000_000, "h_nm": 6_000_000, "height_nm": 4_500_000},
        ],
        enclosure,
    )
    assert ok_res["passed"] is True

    bad_res = check_3d_enclosure_clash(
        [
            {"refdes": "C_TALL", "x_nm": 10_000_000, "y_nm": 10_000_000, "z_nm": 0, "w_nm": 4_000_000, "h_nm": 4_000_000, "height_nm": 12_000_000},
            {"refdes": "U1", "x_nm": 11_000_000, "y_nm": 10_000_000, "z_nm": 0, "w_nm": 4_000_000, "h_nm": 4_000_000, "height_nm": 2_000_000},
        ],
        enclosure,
    )
    assert bad_res["passed"] is False
    assert len(bad_res["out_of_bounds"]) == 1
    assert bad_res["out_of_bounds"][0]["refdes"] == "C_TALL"
    assert len(bad_res["clashes"]) == 1
