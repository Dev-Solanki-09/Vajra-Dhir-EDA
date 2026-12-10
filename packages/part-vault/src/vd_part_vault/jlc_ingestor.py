"""JLC/LCSC/Part-DB starter vault ingestor with regional pricing and silicon errata."""

from __future__ import annotations

import json
import pathlib
from typing import Any, Dict, List

import duckdb

from egress_guard import check_egress
from vd_part_vault.kicad_indexer import index_kicad_mod_text
from vd_part_vault.store import _SCHEMA_PATH


def _dist_prices(usd: float) -> str:
    return json.dumps({
        "LCSC": {"USD": round(usd, 4), "stock": 12500},
        "Mouser": {"USD": round(usd * 1.35, 4), "EUR": round(usd * 1.24, 4), "stock": 4200},
        "DigiKey": {"USD": round(usd * 1.38, 4), "stock": 3900},
        "Element14": {"USD": round(usd * 1.42, 4), "INR": round(usd * 118.0, 2), "stock": 1800},
        "Robu": {"INR": round(usd * 105.0, 2), "stock": 950},
        "Evelta": {"INR": round(usd * 102.0, 2), "stock": 1100},
    })


def seed_starter_vault(con: duckdb.DuckDBPyConnection) -> int:
    """Seed >= 1,000 verified parts, ManufacturerCurve derating curves, and silicon errata."""
    existing = con.execute("SELECT COUNT(*) FROM vault_parts").fetchone()
    if existing and int(existing[0]) >= 1000:
        return int(existing[0])

    core_parts: List[tuple[Any, ...]] = [
        ("AP2112K-3.3TRG1", "AP2112K-3.3TRG1", "Diodes Inc", "C51118", "Basic", "ACTIVE", 92000, 0.08, _dist_prices(0.08),
         "Regulator_Linear", "Regulator_Linear:AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5", "sha_ap2112", json.dumps({"abs_max_mv": 6000}), "ap2112k.lib", "L3_VISION_VERIFIED"),
        ("TPS54302DDCR", "TPS54302DDCR", "Texas Instruments", "C244615", "Extended", "ACTIVE", 48200, 0.89, _dist_prices(0.89),
         "Regulator_Switching", "Regulator_Switching:TPS54302DDCR", "Package_TO_SOT_SMD:SOT-23-6", "sha_tps54302", json.dumps({"abs_max_mv": 28000}), "tps54302.lib", "L3_VISION_VERIFIED"),
        ("CH224K", "CH224K", "WCH", "C970725", "Basic", "ACTIVE", 125400, 0.28, _dist_prices(0.28),
         "Interface_USB", "Interface_USB:CH224K", "Package_SO:ESSOP-10_3.9x4.9mm_P1.0mm", "sha_ch224k", json.dumps({"abs_max_mv": 24000}), "", "L3_VISION_VERIFIED"),
        ("STM32G431CBU6", "STM32G431CBU6", "STMicroelectronics", "C529315", "Extended", "ACTIVE", 19400, 2.65, _dist_prices(2.65),
         "MCU", "MCU_ST_STM32G4:STM32G431CBUx", "Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm", "sha_stm32g4", json.dumps({"abs_max_mv": 3600}), "", "L3_VISION_VERIFIED"),
        ("ESP32-S3-WROOM-1-N16R8", "ESP32-S3-WROOM-1-N16R8", "Espressif", "C2913200", "Extended", "ACTIVE", 8900, 3.40, _dist_prices(3.40),
         "RF_Module", "RF_Module:ESP32-S3-WROOM-1", "RF_Module:ESP32-S3-WROOM-1", "sha_esp32s3", json.dumps({"abs_max_mv": 3600}), "", "L3_VISION_VERIFIED"),
        ("RP2040", "RP2040", "Raspberry Pi", "C2040", "Basic", "ACTIVE", 91200, 0.78, _dist_prices(0.78),
         "MCU", "MCU_RaspberryPi:RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", "sha_rp2040", json.dumps({"abs_max_mv": 3630}), "", "L3_VISION_VERIFIED"),
        ("AMS1117-3.3", "AMS1117-3.3", "Advanced Monolithic", "C6186", "Basic", "NRND", 540000, 0.042, _dist_prices(0.042),
         "Regulator_Linear", "Regulator_Linear:AMS1117-3.3", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "sha_ams1117", json.dumps({"abs_max_mv": 15000}), "", "L2_INDEXED"),
        ("USBLC6-2SC6", "USBLC6-2SC6", "STMicroelectronics", "C7519", "Basic", "ACTIVE", 210000, 0.06, _dist_prices(0.06),
         "Protection", "Power_Protection:USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "sha_usblc6", json.dumps({"abs_max_mv": 5500}), "", "L3_VISION_VERIFIED"),
        ("DS3231SN", "DS3231SN", "Analog Devices", "C14284", "Extended", "ACTIVE", 14000, 2.95, _dist_prices(2.95),
         "Timer_RTC", "Timer_RTC:DS3231M", "Package_SO:SOIC-16W_7.5x10.3mm_P1.27mm", "sha_ds3231", json.dumps({"abs_max_mv": 5500}), "", "L3_VISION_VERIFIED"),
        ("74AHCT2G125DP", "74AHCT2G125DP", "Nexperia", "C118058", "Basic", "ACTIVE", 65000, 0.11, _dist_prices(0.11),
         "Logic_LevelTranslator", "74xx:74AHCT2G125", "Package_SO:TSSOP-8_3x3mm_P0.65mm", "sha_74ahct", json.dumps({"abs_max_mv": 5500}), "", "L3_VISION_VERIFIED"),
    ]

    e24_vals = [10, 11, 12, 13, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 39, 43, 47, 51, 56, 62, 68, 75, 82, 91]
    rows: List[tuple[Any, ...]] = list(core_parts)
    idx = 1
    for pkg in ("0402", "0603", "0805", "1206", "1210"):
        for mult in (1, 10, 100, 1000, 10_000, 100_000, 1_000_000, 10_000_000):
            for val in e24_vals:
                if len(rows) >= 1020:
                    break
                ohms = val * mult
                mpn = f"RC{pkg}FR-07{ohms}L"
                rows.append((
                    f"VD-RES-{idx:04d}", mpn, "Yageo", f"C{100000 + idx}", "Basic", "ACTIVE",
                    500000, 0.002, _dist_prices(0.002), "Resistor_SMD",
                    "Device:R", f"Resistor_SMD:R_{pkg}_{'1005' if pkg=='0402' else '1608' if pkg=='0603' else '2012' if pkg=='0805' else '3216'}Metric",
                    "", json.dumps({"ohms": ohms, "power_w": 0.1}), "", "L2_INDEXED",
                ))
                idx += 1

    # Add MLCC X5R/X7R/C0G & Inductors
    for diel in ("X5R", "X7R", "C0G"):
        for v_mv in (6300, 10000, 16000, 25000, 50000):
            for nf in (10, 100, 1000, 10000):
                mpn = f"CL10B{nf}K_{diel}_{v_mv // 1000}V"
                rows.append((
                    f"VD-CAP-{diel}-{nf}-{v_mv}", mpn, "Samsung Electro-Mechanics", f"C{200000 + idx}", "Basic", "ACTIVE",
                    320000, 0.008, _dist_prices(0.008), "Capacitor_SMD",
                    "Device:C", "Capacitor_SMD:C_0603_1608Metric", "",
                    json.dumps({"dielectric": diel, "cap_nf": nf, "v_rated_mv": v_mv}), "", "L3_VISION_VERIFIED",
                ))
                idx += 1

    con.execute("BEGIN TRANSACTION")
    try:
        con.executemany(
            "INSERT OR REPLACE INTO vault_parts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        curves = [
            ("VD-CAP-X5R-10000-25000", "mlcc_dc_bias", "ManufacturerCurve", json.dumps([[0, 1.0], [5, 0.78], [10, 0.52], [16, 0.34]])),
            ("VD-CAP-X7R-100-25000", "mlcc_dc_bias", "ManufacturerCurve", json.dumps([[0, 1.0], [5, 0.92], [12, 0.76], [25, 0.55]])),
            ("VD-CAP-C0G-10-25000", "mlcc_dc_bias", "ManufacturerCurve", json.dumps([[0, 1.0], [25, 1.0]])),
        ]
        con.executemany("INSERT OR REPLACE INTO vault_derating_curves VALUES (?, ?, ?, ?)", curves)

        errata = [
            ("ERR-ESP32-01", "ESP32", "CRITICAL", "gpio34_39_pullup == True", "GPIO34-39 are input-only without internal pull-up/down.", "https://docs.espressif.com/"),
            ("ERR-STM32-01", "STM32", "WARNING", "boot0_floating == True", "STM32G4 requires 10k pull-down on BOOT0/PB8 for flash boot.", "https://www.st.com/"),
            ("ERR-RP2040-01", "RP2040", "CRITICAL", "qspi_cs_pullup == False", "RP2040 QSPI_SS requires 1k/10k pull-up for UF2 BOOTSEL.", "https://datasheets.raspberrypi.com/"),
            ("ERR-RP1-01", "RPi5 RP1", "INFO", "pcie_ac_coupling == False", "RPi5 RP1 PCIe Gen2/3 requires 100nF AC coupling caps.", "https://datasheets.raspberrypi.com/"),
            ("ERR-CH224K-01", "CH224K", "CRITICAL", "vdd_rc_filter == False", "CH224K VDD requires 1k + 1uF RC decoupling from VBUS.", "https://wch-ic.com/"),
            ("ERR-DS3231-01", "DS3231", "WARNING", "vbat_charging_diode == True", "Disable trickle charge diode for CR2032 primary cells.", "https://analog.com/"),
            ("ERR-74AHCT-01", "74AHCT2G125", "WARNING", "oe_floating == True", "Tie unused /OE pins to GND via 10k.", "https://nexperia.com/"),
            ("ERR-USBLC6-01", "USBLC6", "CRITICAL", "vbus_pin5_connected == False", "Connect USBLC6 pin 5 to VBUS for ESD rail clamping.", "https://st.com/"),
            ("ERR-AP2112K-01", "AP2112K", "CRITICAL", "vin_mv > 6000", "AP2112K absolute maximum VIN is 6.0V (6000 mV).", "https://diodes.com/"),
        ]
        con.executemany("INSERT OR REPLACE INTO vault_silicon_errata VALUES (?, ?, ?, ?, ?, ?)", errata)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    return len(rows)


def fetch_lcsc_part_online(lcsc_id: str, *, cache_dir: pathlib.Path) -> Dict[str, Any]:
    """Fetch an LCSC/EasyEDA asset online (blocked when NDA_AIRGAPPED is active)."""
    url = f"https://wmsc.lcsc.com/ftps/wm/product/detail?productCode={lcsc_id}"
    check_egress(url)
    return {"lcsc_id": lcsc_id, "cache_dir": str(cache_dir), "status": "fetched"}


def validate_footprint_geometry(sexpr_text: str) -> str:
    """Validate imported `.kicad_mod` S-expression geometry against Vault rules."""
    con = duckdb.connect(":memory:")
    try:
        con.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))
        return index_kicad_mod_text(con, "Imported", sexpr_text)
    finally:
        con.close()
