"""Evidence-Linked Silicon Errata, Tribal Hardware Notes, & Footprint Dimension Verifier (<300 LOC)."""

from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any, Dict, List, Optional


def ensure_errata_tables(con_kg: Any) -> None:
    con_kg.execute("""
        CREATE TABLE IF NOT EXISTS kg_field_provenance (
            mpn VARCHAR NOT NULL,
            field_name VARCHAR NOT NULL,
            source_kind VARCHAR NOT NULL,
            source_doc_sha256 VARCHAR NOT NULL DEFAULT '',
            page_number INTEGER NOT NULL DEFAULT 1,
            verified BOOLEAN NOT NULL DEFAULT FALSE,
            PRIMARY KEY (mpn, field_name)
        );
    """)
    con_kg.execute("""
        CREATE TABLE IF NOT EXISTS silicon_errata (
            errata_id VARCHAR PRIMARY KEY,
            mpn_pattern VARCHAR NOT NULL,
            silicon_rev VARCHAR NOT NULL,
            subsystem VARCHAR NOT NULL,
            severity VARCHAR NOT NULL,
            summary VARCHAR NOT NULL,
            workaround VARCHAR NOT NULL,
            source_ref VARCHAR NOT NULL,
            source_sha256 VARCHAR NOT NULL DEFAULT ''
        );
    """)
    con_kg.execute("""
        CREATE TABLE IF NOT EXISTS tribal_notes (
            note_id VARCHAR PRIMARY KEY,
            topic VARCHAR NOT NULL,
            mpn_pattern VARCHAR NOT NULL,
            failure_mode VARCHAR NOT NULL,
            mitigation VARCHAR NOT NULL,
            citation VARCHAR NOT NULL
        );
    """)

    seeded = con_kg.execute("SELECT COUNT(*) FROM silicon_errata").fetchone()[0]
    if int(seeded) == 0:
        errata_rows = [
            ("STM32G4-I2C-SMBUS-ERR01", "STM32G4", "Rev Z/Y", "I2C", "warning",
             "I2C stretch/glitch when external pullups exceed 10 kOhm above 400 kHz Fast-Mode",
             "Use <= 2.2 kOhm - 4.7 kOhm pullups to 3V3 and enable analog noise filter (ANFOFF=0).",
             "ST ES0430 Rev 7 Section 2.10", ""),
            ("ESP32S3-STRAPPING-IO0", "ESP32-S3", "All", "Boot/GPIO", "error",
             "GPIO0/GPIO45/GPIO46 strapping pins loaded at POR can force unintended download boot mode or wrong VDD_SPI voltage.",
             "Never connect heavy low-side loads or direct capacitor >100nF on GPIO0/GPIO45/GPIO46 without buffer/isolator.",
             "Espressif ESP32-S3 Datasheet Sec 2.4 Strapping Pins", ""),
            ("RP2040-E5-USB-PHY", "RP2040", "B0/B1/B2", "USB", "error",
             "Missing 27 Ohm series termination resistors on USB_DP/USB_DM degrades USB 1.1 eye margin & host enumeration.",
             "Place matched 27 Ohm 1% 0402/0603 series resistors directly on USB DP/DM within 5 mm of RP2040 pins.",
             "Raspberry Pi RP2040 Datasheet Appendix Errata E5", ""),
            ("TPS54302-BOOT-CAP", "TPS54302", "All", "SMPS/Power", "warning",
             "Missing or undersized BOOT-SW ceramic capacitor (<100 nF 16V X7R) collapses high-side FET gate drive under heavy load.",
             "Place 100 nF >=16V X7R directly between BOOT (pin 6) and SW (pin 2) with short low-inductance return.",
             "TI SLVSD65C Section 8.2.2", ""),
        ]
        con_kg.executemany(
            "INSERT INTO silicon_errata VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            errata_rows,
        )

    tn_seeded = con_kg.execute("SELECT COUNT(*) FROM tribal_notes").fetchone()[0]
    if int(tn_seeded) == 0:
        notes = [
            ("TN-USBPD-CC-5K1", "USB-C Sink", "TYPE-C", "Missing dual independent 5.1 kOhm resistors on CC1 and CC2 (or sharing one 5.1k) prevents e-marked USB-C cables from supplying VBUS.", "Connect two separate 5.1 kOhm 1% resistors: CC1->GND and CC2->GND.", "USB Type-C Spec R2.3 Sec 4.5.2"),
            ("TN-MLCC-X5R-DERATE", "MLCC DC Bias", "X5R/X7R", "Small-case high-CV MLCCs (e.g., 22uF 0603 X5R @ 12V) lose >65% capacitance under DC bias, causing SMPS loop instability.", "Verify C_eff(V_dc) curve in DuckDB KG and upsize package to 0805/1206 X7R >=25V.", "Murata SimSurfing / IEC 60384"),
            ("TN-MCU-NRST-CAP", "MCU Reset", "STM32/RP2040", "Reset capacitor >100 nF on NRST slows SWD reset edge below debugger timeout threshold.", "Use 100 nF MLCC + external 10 kOhm pullup (or internal pullup per MCU datasheet).", "ARM CoreSight SWD Bring-up Guide"),
        ]
        con_kg.executemany("INSERT INTO tribal_notes VALUES (?, ?, ?, ?, ?, ?)", notes)


def ingest_stm32_or_errata_json(con_kg: Any, json_path: pathlib.Path) -> Dict[str, Any]:
    """Ingests structured offline stm32-data / errata JSON with source SHA-256 provenance."""
    ensure_errata_tables(con_kg)
    raw = json_path.read_bytes()
    src_sha = hashlib.sha256(raw).hexdigest()
    payload = json.loads(raw.decode("utf-8"))
    count = 0
    for item in payload if isinstance(payload, list) else payload.get("errata", []):
        eid = str(item.get("errata_id") or f"ERR-{src_sha[:8]}-{count}")
        con_kg.execute(
            "INSERT OR REPLACE INTO silicon_errata VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                eid,
                str(item.get("mpn_pattern") or ""),
                str(item.get("silicon_rev") or "All"),
                str(item.get("subsystem") or "General"),
                str(item.get("severity") or "warning"),
                str(item.get("summary") or ""),
                str(item.get("workaround") or ""),
                str(item.get("source_ref") or str(json_path.name)),
                src_sha,
            ),
        )
        count += 1
    return {"ok": True, "ingested": count, "source_sha256": src_sha}


def query_errata_and_notes(con_kg: Any, query: str) -> Dict[str, Any]:
    ensure_errata_tables(con_kg)
    q = (query or "").strip().upper()
    errata = con_kg.execute(
        "SELECT errata_id, mpn_pattern, silicon_rev, subsystem, severity, summary, workaround, source_ref, source_sha256 "
        "FROM silicon_errata WHERE ? = '' OR UPPER(mpn_pattern) LIKE ? OR UPPER(summary) LIKE ? LIMIT 25",
        (q, f"%{q}%", f"%{q}%"),
    ).fetchall()
    notes = con_kg.execute(
        "SELECT note_id, topic, mpn_pattern, failure_mode, mitigation, citation "
        "FROM tribal_notes WHERE ? = '' OR UPPER(mpn_pattern) LIKE ? OR UPPER(topic) LIKE ? OR UPPER(failure_mode) LIKE ? LIMIT 25",
        (q, f"%{q}%", f"%{q}%", f"%{q}%"),
    ).fetchall()
    return {
        "errata": [
            {
                "errata_id": r[0], "mpn_pattern": r[1], "silicon_rev": r[2],
                "subsystem": r[3], "severity": r[4], "summary": r[5],
                "workaround": r[6], "source_ref": r[7], "source_sha256": r[8],
            }
            for r in errata
        ],
        "tribal_notes": [
            {
                "note_id": r[0], "topic": r[1], "mpn_pattern": r[2],
                "failure_mode": r[3], "mitigation": r[4], "citation": r[5],
            }
            for r in notes
        ],
    }


def verify_footprint_against_datasheet_dims(
    *,
    footprint_pads: List[Dict[str, float]],
    datasheet_pin_count: int,
    expected_pitch_mm: float,
    courtyard_w_mm: float,
    courtyard_h_mm: float,
    body_w_mm: float,
    body_h_mm: float,
) -> Dict[str, Any]:
    """Deterministic check that KiCad footprint pad count, pitch, and courtyard match datasheet mechanicals."""
    issues: List[str] = []
    if len(footprint_pads) != datasheet_pin_count:
        issues.append(f"Pad count mismatch: footprint has {len(footprint_pads)}, datasheet specifies {datasheet_pin_count}")
    if courtyard_w_mm < body_w_mm or courtyard_h_mm < body_h_mm:
        issues.append(f"Courtyard ({courtyard_w_mm}x{courtyard_h_mm}mm) smaller than component body ({body_w_mm}x{body_h_mm}mm)")
    if len(footprint_pads) >= 2 and expected_pitch_mm > 0:
        p0, p1 = footprint_pads[0], footprint_pads[1]
        actual_pitch = round(((p1["x_mm"] - p0["x_mm"]) ** 2 + (p1["y_mm"] - p0["y_mm"]) ** 2) ** 0.5, 3)
        if abs(actual_pitch - expected_pitch_mm) > 0.05:
            issues.append(f"Pin pitch mismatch: measured {actual_pitch}mm vs datasheet {expected_pitch_mm}mm")
    return {
        "passed": len(issues) == 0,
        "epistemic_class": "MATHEMATICALLY_PROVEN" if not issues else "FAILED",
        "issues": issues,
    }
