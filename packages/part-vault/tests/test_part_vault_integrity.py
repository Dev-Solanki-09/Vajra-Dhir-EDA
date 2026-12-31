import json
import pathlib
import pytest


def test_starter_vault_seeds_1000_parts_with_regional_distributors_and_errata(tmp_path: pathlib.Path):
    from vd_part_vault.jlc_ingestor import seed_starter_vault
    from vd_part_vault.store import PartVault, PartVaultBuilder

    db_path = tmp_path / "starter_vault.duckdb"
    with PartVaultBuilder(db_path) as builder:
        inserted = seed_starter_vault(builder.con)
        assert inserted >= 1000

    with PartVault(db_path, read_only=True) as vault:
        cnt = vault.con.execute("SELECT COUNT(*) FROM vault_parts").fetchone()[0]
        assert cnt >= 1000

        row = vault.con.execute(
            "SELECT distributor_json, lifecycle_status FROM vault_parts WHERE mpn = ?",
            ["AP2112K-3.3TRG1"],
        ).fetchone()
        assert row is not None
        dist = json.loads(row[0])
        for vendor in ("LCSC", "Mouser", "DigiKey", "Element14", "Robu", "Evelta"):
            assert vendor in dist
        assert "INR" in dist["Robu"] and "USD" in dist["LCSC"] and "EUR" in dist["Mouser"]
        assert row[1] in ("ACTIVE", "NRND", "EOL")

        curves = vault.con.execute("SELECT COUNT(*) FROM vault_derating_curves WHERE provenance = 'ManufacturerCurve'").fetchone()[0]
        assert curves >= 1

        errata_families = {
            r[0] for r in vault.con.execute("SELECT DISTINCT mpn_family FROM vault_silicon_errata").fetchall()
        }
        for fam in ("ESP32", "STM32", "RP2040", "RPi5 RP1", "CH224K", "DS3231", "74AHCT2G125", "USBLC6", "AP2112K"):
            assert fam in errata_families, f"Missing errata family {fam}"


def test_airgap_blocks_network_import_and_bad_footprint_rejected(monkeypatch, tmp_path: pathlib.Path):
    from vd_part_vault.jlc_ingestor import fetch_lcsc_part_online, validate_footprint_geometry
    from vd_part_vault.kicad_indexer import VaultValidationError

    monkeypatch.setenv("NDA_AIRGAPPED", "1")
    with pytest.raises(PermissionError, match="NDA_AIRGAP_VIOLATION"):
        fetch_lcsc_part_online("C244615", cache_dir=tmp_path)

    with pytest.raises(VaultValidationError):
        validate_footprint_geometry('(footprint "Broken" (pad "1" smd rect (at 0 0) (size 1 1)))')


def test_pymupdf_vision_300dpi_rasterization_and_citation(tmp_path: pathlib.Path):
    import fitz
    from vd_part_vault.store import PartVault, PartVaultBuilder
    from vd_part_vault.vision_datasheet import ingest_datasheet_vision_proof

    pdf_path = tmp_path / "sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "AP2112K-3.3 Abs Max VIN = 6.0V, Iout = 600mA")
    doc.save(str(pdf_path))
    doc.close()

    db_path = tmp_path / "vision.duckdb"
    cache_dir = tmp_path / ".vd-cache" / "datasheets"
    with PartVaultBuilder(db_path) as builder:
        res = ingest_datasheet_vision_proof(
            builder.con,
            part_uid="AP2112K-3.3TRG1",
            pdf_path=pdf_path,
            cache_dir=cache_dir,
            page_num=1,
            dpi=300,
        )

    assert res["png_path"].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert res["datasheet_schema"]["abs_max_mv"] == 6000
    with PartVault(db_path, read_only=True) as vault:
        cit = vault.con.execute(
            "SELECT pdf_sha256, crop_png_sha256, page_num FROM vault_datasheet_citations WHERE part_uid = ?",
            ["AP2112K-3.3TRG1"],
        ).fetchone()
        assert cit is not None and cit[2] == 1 and len(cit[0]) == 64 and len(cit[1]) == 64


def test_pin_parity_contract_and_overvoltage_check():
    from vd_part_vault.vault_api import validate_pin_voltage, verify_part_pin_contract

    # USB-C 16P with SH1/SH2/MH1/EP mechanical pads passes
    verify_part_pin_contract(
        symbol_pins=["A1", "A4", "A9", "B1", "B4", "B9", "A6", "A7", "B6", "B7", "A5", "B5"],
        footprint_pads=["A1", "A4", "A9", "B1", "B4", "B9", "A6", "A7", "B6", "B7", "A5", "B5", "SH1", "SH2", "MH1", "EP"],
    )

    # 5-pin AP2112K in 6-pin SOT-23-6 fails PIN_PARITY_MISMATCH
    with pytest.raises(ValueError, match="PIN_PARITY_MISMATCH"):
        verify_part_pin_contract(
            symbol_pins=["1", "2", "3", "4", "5"],
            footprint_pads=["1", "2", "3", "4", "5", "6"],
        )

    # 12V into 6V abs_max_mv pin raises ERR_OVERVOLTAGE_PIN
    with pytest.raises(ValueError, match="ERR_OVERVOLTAGE_PIN"):
        validate_pin_voltage(applied_mv=12_000, abs_max_mv=6_000, pin_name="VIN")
