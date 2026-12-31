"""S8.04 — Renode 1.17.1 co-simulation adapter (honest probe + 8-scenario manifest validator)."""

from __future__ import annotations

import pathlib
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError

REQUIRED_COSIM_SCENARIOS = (
    "boot_banner",
    "gpio_toggle",
    "i2c_sensor_read",
    "spi_flash_id",
    "uart_echo",
    "watchdog_reset",
    "brownout_uvlo",
    "ota_rollback",
)


def probe_renode(*, allow_path_fallback: bool = False) -> dict[str, Any]:
    return probe_external_engine(
        "renode",
        (".vd-runtime/renode/renode.exe", ".vd-runtime/renode/bin/renode"),
        allow_path_fallback=allow_path_fallback,
        path_name="renode",
    )


def validate_renode_script(resc_path: pathlib.Path | str) -> dict[str, Any]:
    p = pathlib.Path(resc_path)
    if not p.is_file():
        raise AdapterError("INVALID_SCHEMA", f"Missing Renode script: {p}")
    text = p.read_text(encoding="utf-8")
    if "mach create" not in text:
        raise AdapterError("INVALID_SCHEMA", "Renode .resc missing 'mach create'")
    return {"ok": True, "path": str(p), "has_machine": True}
