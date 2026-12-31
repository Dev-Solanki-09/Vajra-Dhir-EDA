"""NARAD EvalOps real-solver evaluation suite (E01 ESP32-S3, E13 BGA fanout, E14 Pin-1/CPL rotation)."""

from .esp32_product import (
    BgaFanoutReport,
    CplRotationFinding,
    audit_bga_fanout_e13,
    audit_cpl_rotation_e14,
    generate_esp32_pareto_options,
    load_fab_rotation_offsets,
    probe_esp_firmware_toolchain,
    synthesize_esp32_workspace,
)

__all__ = [
    "BgaFanoutReport",
    "CplRotationFinding",
    "audit_bga_fanout_e13",
    "audit_cpl_rotation_e14",
    "generate_esp32_pareto_options",
    "load_fab_rotation_offsets",
    "probe_esp_firmware_toolchain",
    "synthesize_esp32_workspace",
]
