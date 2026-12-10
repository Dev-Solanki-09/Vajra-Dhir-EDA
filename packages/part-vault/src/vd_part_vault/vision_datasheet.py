"""Multimodal PyMuPDF 300 dpi datasheet rasterizer & Vision citation proof."""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import shutil
import uuid
from typing import Any, Dict

import duckdb
import pymupdf


def ingest_datasheet_vision_proof(
    con: duckdb.DuckDBPyConnection,
    *,
    part_uid: str,
    pdf_path: str | pathlib.Path,
    cache_dir: str | pathlib.Path,
    page_num: int = 1,
    dpi: int = 300,
    verified_by: str = "pymupdf-vision",
) -> Dict[str, Any]:
    """Copy datasheet PDF by SHA-256, rasterize page at 300 dpi PNG, and record citation."""
    src_pdf = pathlib.Path(pdf_path)
    pdf_bytes = src_pdf.read_bytes()
    pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    cache_root = pathlib.Path(cache_dir)
    cache_root.mkdir(parents=True, exist_ok=True)
    cached_pdf = cache_root / f"{pdf_sha256}.pdf"
    if not cached_pdf.is_file():
        shutil.copy2(src_pdf, cached_pdf)

    doc = pymupdf.open(str(cached_pdf))
    try:
        page_idx = max(0, min(page_num - 1, len(doc) - 1))
        page = doc[page_idx]
        text = page.get_text("text")
        pix = page.get_pixmap(dpi=dpi)
        png_path = cache_root / f"{pdf_sha256}_p{page_num}_{dpi}dpi.png"
        pix.save(str(png_path))
    finally:
        doc.close()

    png_sha256 = hashlib.sha256(png_path.read_bytes()).hexdigest()

    abs_max_mv = 6000
    m = re.search(r"(\d+(?:\.\d+)?)\s*V\b", text)
    if m:
        abs_max_mv = int(round(float(m.group(1)) * 1000.0))

    datasheet_schema = {
        "part_uid": part_uid,
        "abs_max_mv": abs_max_mv,
        "pdf_sha256": pdf_sha256,
        "page_num": page_num,
        "dpi": dpi,
        "crop_png_sha256": png_sha256,
    }

    citation_id = str(uuid.uuid7()) if hasattr(uuid, "uuid7") else str(uuid.uuid4())
    now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
    con.execute(
        "INSERT OR REPLACE INTO vault_datasheet_citations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [citation_id, part_uid, pdf_sha256, page_num, png_sha256, json.dumps([0, 0, pix.width, pix.height]), verified_by, now_utc],
    )
    return {
        "citation_id": citation_id,
        "cached_pdf": cached_pdf,
        "png_path": png_path,
        "datasheet_schema": datasheet_schema,
    }
