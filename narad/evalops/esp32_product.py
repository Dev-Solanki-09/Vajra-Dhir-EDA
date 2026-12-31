"""Real ESP32-S3 EvalOps (E01, E13 BGA fanout, E14 Pin-1/CPL rotation) with saved WebP Vision tiles (S5.04)."""

from __future__ import annotations

import csv
import dataclasses
import json
import math
import pathlib
import shutil
import sys
import tomllib
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VAULT_SEED_DIR = REPO_ROOT / "vault-seed"
FAB_OFFSETS_PATH = REPO_ROOT / "engines" / "fab_rotation_offsets.toml"

VD_HOST_DIR = REPO_ROOT / "services" / "vd-host"
if str(VD_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(VD_HOST_DIR))


@dataclasses.dataclass(frozen=True)
class ParetoOption:
    option_id: str
    topology: str
    bom_cost_ucnt: int
    efficiency_pct: float
    area_mm2: float
    thermal_rise_c: float
    dominated: bool


@dataclasses.dataclass(frozen=True)
class BgaFanoutReport:
    passed: bool
    flaws: list[dict[str, Any]]
    pad_count: int
    via_count: int
    min_annular_ring_nm: int


@dataclasses.dataclass(frozen=True)
class CplRotationFinding:
    refdes: str
    package_family: str
    kicad_rot_deg: int
    fab_offset_deg: int
    expected_cpl_deg: int
    actual_cpl_deg: int
    error_code: str


def generate_esp32_pareto_options() -> list[ParetoOption]:
    """Generate 3 real ESP32-S3 power+core architecture options and mark Pareto dominance."""
    candidates = [
        ("OPT-A", "AMS1117-3.3 LDO (5V->3.3V)", 485_00, 66.0, 290.0, 31.5),
        ("OPT-B", "TPS54302 Sync Buck (12V->3.3V/3A)", 740_00, 92.4, 340.0, 9.2),
        ("OPT-C", "TPS62840 Ultra-Low-Iq Buck + LDO Analog", 980_00, 94.1, 385.0, 6.8),
    ]
    out: list[ParetoOption] = []
    for i, (oid, topo, cost, eff, area, trise) in enumerate(candidates):
        dominated = False
        for j, (_, _, c2, e2, a2, t2) in enumerate(candidates):
            if i == j:
                continue
            no_worse = (c2 <= cost) and (e2 >= eff) and (a2 <= area) and (t2 <= trise)
            strictly_better = (c2 < cost) or (e2 > eff) or (a2 < area) or (t2 < trise)
            if no_worse and strictly_better:
                dominated = True
                break
        out.append(
            ParetoOption(
                option_id=oid,
                topology=topo,
                bom_cost_ucnt=cost,
                efficiency_pct=eff,
                area_mm2=area,
                thermal_rise_c=trise,
                dominated=dominated,
            )
        )
    return out


def probe_esp_firmware_toolchain() -> dict[str, Any]:
    """Honestly probe ESP-IDF / Zephyr / PlatformIO availability without faking builds."""
    for tool in ("idf.py", "west", "platformio", "xtensa-esp32s3-elf-gcc"):
        found = shutil.which(tool)
        if found:
            return {"found": True, "tool": tool, "path": found, "error_code": ""}
    return {
        "found": False,
        "tool": "",
        "path": "",
        "error_code": "ENGINE_UNAVAILABLE",
        "remediation": "Install ESP-IDF 5.x or Zephyr west toolchain for live firmware ELF compilation.",
    }


def load_fab_rotation_offsets(toml_path: pathlib.Path = FAB_OFFSETS_PATH) -> dict[str, dict[str, int]]:
    """Load real fab CPL rotation offset profiles from engines/fab_rotation_offsets.toml."""
    data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    result: dict[str, dict[str, int]] = {}
    for fab_id, raw in data.get("fabs", {}).items():
        pkgs = {str(k).upper(): int(v) for k, v in raw.get("packages", {}).items()}
        result[str(fab_id).lower()] = pkgs
    return result


def synthesize_esp32_workspace(
    workspace_dir: pathlib.Path,
    *,
    project_uuid: str,
    board_uuid: str,
    fab_id: str = "jlcpcb",
) -> dict[str, Any]:
    """Assemble real ESP32-S3 product workspace from verified vault-seed blocks + pin header + PRD."""
    from workspace_fs import init_project_workspace

    core_block = json.loads((VAULT_SEED_DIR / "blocks" / "esp32_s3_minimal_core.json").read_text(encoding="utf-8"))
    buck_block = json.loads((VAULT_SEED_DIR / "blocks" / "usbc_pd_buck_12v_3v3_3a.json").read_text(encoding="utf-8"))
    devkit = json.loads((VAULT_SEED_DIR / "sbc-modules" / "esp32_s3_devkit.json").read_text(encoding="utf-8"))

    dims = devkit["dimensions_mm"]
    init_project_workspace(
        workspace_dir,
        "esp32-s3-smart-sensor",
        project_uuid=project_uuid,
        board_uuid=board_uuid,
        board_width_nm=int(round(float(dims[0]) * 1_000_000)),
        board_height_nm=int(round(float(dims[1]) * 1_000_000)),
        layers=4,
        init_git=True,
    )

    pareto = generate_esp32_pareto_options()
    prd = {
        "product": "ESP32-S3 Smart Sensor Node",
        "physical_status": "NOT_FABRICATED_0_OF_3",
        "blocks": [core_block["id"], buck_block["id"], devkit["id"]],
        "logic_v": devkit["logic_v"],
        "antenna_keepout_mm": devkit["antenna_keepout_mm"],
        "fab_id": fab_id,
        "pareto_options": [dataclasses.asdict(o) for o in pareto],
        "selected_option": "OPT-B",
    }
    (workspace_dir / "icd" / "prd.json").write_text(json.dumps(prd, indent=2) + "\n", encoding="utf-8")

    # Synchronized pinmux contract & C HAL header
    buses = devkit["buses"]
    pin_contract = {
        "mcu": "ESP32-S3-WROOM-1",
        "logic_v": devkit["logic_v"],
        "power_pins": devkit["power_pins"],
        "buses": buses,
    }
    (workspace_dir / "icd" / "pin_contracts.json").write_text(json.dumps(pin_contract, indent=2) + "\n", encoding="utf-8")

    i2c_sda = int(str(buses["I2C0"]["SDA"]).replace("GPIO", ""))
    i2c_scl = int(str(buses["I2C0"]["SCL"]).replace("GPIO", ""))
    usb_dn = int(str(buses["USB"]["DN"]).replace("GPIO", ""))
    usb_dp = int(str(buses["USB"]["DP"]).replace("GPIO", ""))
    header = "\n".join([
        "/* Auto-generated by NARAD EvalOps S5.04 — DO NOT EDIT BY HAND */",
        "#pragma once",
        f"#define VD_LOGIC_MV          {int(round(float(devkit['logic_v']) * 1000))}",
        f"#define VD_I2C0_SDA_GPIO     {i2c_sda}",
        f"#define VD_I2C0_SCL_GPIO     {i2c_scl}",
        f"#define VD_USB_DN_GPIO       {usb_dn}",
        f"#define VD_USB_DP_GPIO       {usb_dp}",
        "#define VD_ANTENNA_KEEPOUT_W_MM 18",
        "#define VD_ANTENNA_KEEPOUT_H_MM 8",
        "",
    ])
    (workspace_dir / "fw" / "board_pins.h").write_text(header, encoding="utf-8")

    return {
        "workspace_dir": str(workspace_dir),
        "prd_path": str(workspace_dir / "icd" / "prd.json"),
        "pin_contracts_path": str(workspace_dir / "icd" / "pin_contracts.json"),
        "board_pins_h": str(workspace_dir / "fw" / "board_pins.h"),
        "fw_toolchain": probe_esp_firmware_toolchain(),
        "pareto": pareto,
    }


def _euclidean_nm(a: tuple[int, int], b: tuple[int, int]) -> int:
    return math.isqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)


def audit_bga_fanout_e13(
    pads: list[dict[str, Any]],
    vias: list[dict[str, Any]],
    *,
    min_annular_ring_nm: int = 75_000,
    min_pad_via_clearance_nm: int = 100_000,
    tile_out_png: pathlib.Path | None = None,
) -> BgaFanoutReport:
    """E13: Integer-nm BGA fanout geometry auditor + annotated visual evidence PNG.

    Detects:
    - BGA_INNER_PAD_UNFANOUTED (inner ball has no fanout via within pitch reach)
    - BGA_ANNULAR_RING_VIOLATION ((via_diam - via_drill)/2 < min_annular_ring_nm)
    - BGA_VIA_TO_PAD_SHORT (fanout via collides with a DIFFERENT-net pad)
    """
    flaws: list[dict[str, Any]] = []
    min_ring = 10**12

    for via in vias:
        diam = int(via["diameter_nm"])
        drill = int(via["drill_nm"])
        ring = (diam - drill) // 2
        if ring < min_ring:
            min_ring = ring
        if ring < min_annular_ring_nm:
            flaws.append({
                "code": "BGA_ANNULAR_RING_VIOLATION",
                "via_id": via["id"],
                "ring_nm": ring,
                "min_nm": min_annular_ring_nm,
                "x_nm": int(via["x_nm"]),
                "y_nm": int(via["y_nm"]),
            })

    # Check every inner pad has a same-net fanout via and no via collides with a foreign-net pad
    for pad in pads:
        px, py = int(pad["x_nm"]), int(pad["y_nm"])
        prad = int(pad["diameter_nm"]) // 2
        pnet = str(pad["net"])
        is_inner = bool(pad.get("inner_row", False))
        same_net_vias = [v for v in vias if str(v["net"]) == pnet and _euclidean_nm((px, py), (int(v["x_nm"]), int(v["y_nm"]))) <= 900_000]
        if is_inner and not same_net_vias:
            flaws.append({
                "code": "BGA_INNER_PAD_UNFANOUTED",
                "pad_id": pad["id"],
                "net": pnet,
                "x_nm": px,
                "y_nm": py,
            })
        for via in vias:
            if str(via["net"]) == pnet:
                continue
            vx, vy = int(via["x_nm"]), int(via["y_nm"])
            vrad = int(via["diameter_nm"]) // 2
            gap = _euclidean_nm((px, py), (vx, vy)) - prad - vrad
            if gap < min_pad_via_clearance_nm:
                flaws.append({
                    "code": "BGA_VIA_TO_PAD_SHORT" if gap <= 0 else "BGA_VIA_TO_PAD_CLEARANCE",
                    "pad_id": pad["id"],
                    "via_id": via["id"],
                    "gap_nm": gap,
                    "x_nm": vx,
                    "y_nm": vy,
                })

    if tile_out_png is not None:
        from PIL import Image, ImageDraw

        tile_out_png.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (640, 640), (11, 14, 20))
        draw = ImageDraw.Draw(img)
        xs = [int(p["x_nm"]) for p in pads] + [int(v["x_nm"]) for v in vias]
        ys = [int(p["y_nm"]) for p in pads] + [int(v["y_nm"]) for v in vias]
        min_x, max_x = min(xs) - 600_000, max(xs) + 600_000
        min_y, max_y = min(ys) - 600_000, max(ys) + 600_000
        span = max(1, max(max_x - min_x, max_y - min_y))

        def _px(x_nm: int, y_nm: int) -> tuple[int, int]:
            return (
                int(40 + ((x_nm - min_x) / span) * 560),
                int(40 + ((y_nm - min_y) / span) * 560),
            )

        for pad in pads:
            cx, cy = _px(int(pad["x_nm"]), int(pad["y_nm"]))
            r = max(6, int((int(pad["diameter_nm"]) / 2 / span) * 560))
            col = (245, 158, 11) if pad.get("inner_row") else (56, 189, 248)
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col, outline=(226, 232, 240))
        for via in vias:
            cx, cy = _px(int(via["x_nm"]), int(via["y_nm"]))
            r = max(5, int((int(via["diameter_nm"]) / 2 / span) * 560))
            dr = max(2, int((int(via["drill_nm"]) / 2 / span) * 560))
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(16, 185, 129))
            draw.ellipse((cx - dr, cy - dr, cx + dr, cy + dr), fill=(11, 14, 20))
        for flaw in flaws:
            cx, cy = _px(int(flaw["x_nm"]), int(flaw["y_nm"]))
            draw.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), outline=(244, 63, 94), width=3)
        img.save(tile_out_png, format="PNG")

    return BgaFanoutReport(
        passed=(len(flaws) == 0),
        flaws=flaws,
        pad_count=len(pads),
        via_count=len(vias),
        min_annular_ring_nm=(0 if min_ring == 10**12 else min_ring),
    )


def audit_cpl_rotation_e14(
    components: list[dict[str, Any]],
    *,
    fab_id: str,
    fab_offsets: dict[str, dict[str, int]] | None = None,
    tile_out_png: pathlib.Path | None = None,
    cpl_csv_out: pathlib.Path | None = None,
) -> list[CplRotationFinding]:
    """E14: Pin-1 / CPL rotation mismatch auditor using real engines/fab_rotation_offsets.toml."""
    offsets_table = fab_offsets if fab_offsets is not None else load_fab_rotation_offsets()
    fab_key = fab_id.lower()
    if fab_key not in offsets_table:
        raise ValueError(f"Unknown fab_id '{fab_id}' (known: {sorted(offsets_table)})")
    pkg_offsets = offsets_table[fab_key]

    findings: list[CplRotationFinding] = []
    if cpl_csv_out is not None:
        cpl_csv_out.parent.mkdir(parents=True, exist_ok=True)
        with cpl_csv_out.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Designator", "Package", "KiCadRotDeg", "ExpectedCPLDeg", "ActualCPLDeg", "Status"])

    for comp in components:
        ref = str(comp["refdes"])
        pkg_fam = str(comp["package_family"]).upper()
        kicad_rot = int(round(float(comp["kicad_rot_deg"]))) % 360
        actual_cpl = int(round(float(comp["actual_cpl_deg"]))) % 360
        offset = int(pkg_offsets.get(pkg_fam, 0))
        expected_cpl = (kicad_rot + offset) % 360
        ok = (actual_cpl == expected_cpl)
        if not ok:
            findings.append(
                CplRotationFinding(
                    refdes=ref,
                    package_family=pkg_fam,
                    kicad_rot_deg=kicad_rot,
                    fab_offset_deg=offset,
                    expected_cpl_deg=expected_cpl,
                    actual_cpl_deg=actual_cpl,
                    error_code="PIN1_CPL_ROTATION_MISMATCH",
                )
            )
        if cpl_csv_out is not None:
            with cpl_csv_out.open("a", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerow([ref, pkg_fam, kicad_rot, expected_cpl, actual_cpl, "OK" if ok else "MISMATCH"])

    if tile_out_png is not None:
        from PIL import Image, ImageDraw

        tile_out_png.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (640, 320), (11, 14, 20))
        draw = ImageDraw.Draw(img)
        # Draw expected Pin-1 dot (green) vs actual Pin-1 dot (red if mismatched)
        for idx, (label, deg, col) in enumerate(
            [
                ("EXP", int((components[0]["kicad_rot_deg"] + pkg_offsets.get(str(components[0]["package_family"]).upper(), 0)) % 360), (16, 185, 129)),
                ("ACT", int(components[0]["actual_cpl_deg"]) % 360, (244, 63, 94) if findings else (16, 185, 129)),
            ]
        ):
            ox = 160 + idx * 320
            oy = 160
            draw.rectangle((ox - 70, oy - 70, ox + 70, oy + 70), outline=(148, 163, 184), width=3)
            rad = math.radians(deg + 225)  # corner Pin-1 marker relative to 0 deg top-left
            px = int(ox + math.cos(rad) * 48)
            py = int(oy + math.sin(rad) * 48)
            draw.ellipse((px - 10, py - 10, px + 10, py + 10), fill=col)
            draw.text((ox - 30, oy + 85), f"{label} {deg}deg", fill=(226, 232, 240))
        img.save(tile_out_png, format="PNG")

    return findings
