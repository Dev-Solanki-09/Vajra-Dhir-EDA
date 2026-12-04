# packages/cubo-engine/src/atopile_bridge.py
"""
Atopile Compiler Bridge.
Parses .ato circuit descriptions (module, signal, component declarations, electrical properties,
and `~` net connections) and emits deterministic HW-IR patch operations with signed i64 nm placement
and RFC-9562 UUIDv7 IDs.
"""

from __future__ import annotations

import re
import secrets
import shutil
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple


class AtopileParseError(ValueError):
    """Raised when .ato connectivity or component declarations fail fail-closed validation."""


_COMPONENT_LIBRARY_MAP: Dict[str, Tuple[str, str, str]] = {
    "Resistor":  ("SMD_0603", "Resistor_SMD:R_0603_1608Metric", "Device:R"),
    "Capacitor": ("SMD_0603", "Capacitor_SMD:C_0603_1608Metric", "Device:C"),
    "Inductor":  ("SMD_0603", "Inductor_SMD:L_0603_1608Metric", "Device:L"),
    "Diode":     ("SOD-123",  "Diode_SMD:D_SOD-123", "Device:D"),
    "LED":       ("SMD_0603", "LED_SMD:LED_0603_1608Metric", "Device:LED"),
    "NFET":      ("SOT-23",   "Package_TO_SOT_SMD:SOT-23", "Device:Q_NMOS_GSD"),
    "PFET":      ("SOT-23",   "Package_TO_SOT_SMD:SOT-23", "Device:Q_PMOS_GSD"),
    "Crystal":   ("SMD_3225", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "Device:Crystal"),
}

_PACKAGE_FOOTPRINT_OVERRIDES: Dict[str, str] = {
    "0402": "0402_1005Metric",
    "0603": "0603_1608Metric",
    "0805": "0805_2012Metric",
    "1206": "1206_3216Metric",
}


def _new_uuid7() -> str:
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    val = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0x2 << 62) | rand_b
    h = f"{val:032x}"
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


class AtopileBlock:
    def __init__(
        self,
        name: str,
        signals: List[str],
        components: List[Dict[str, str]],
        connections: Optional[List[Dict[str, str]]] = None,
    ):
        self.name = name
        self.signals = signals
        self.components = components
        self.connections: List[Dict[str, str]] = list(connections or [])


def _resolve_footprint(kind: str, package_hint: Optional[str] = None) -> Tuple[str, str, str]:
    base_pkg, base_fp, base_sym = _COMPONENT_LIBRARY_MAP.get(
        kind, ("UNRESOLVED", f"Vajra_Unresolved:{kind}", f"Device:{kind}")
    )
    if package_hint:
        norm = package_hint.strip().strip("\"'")
        metric = _PACKAGE_FOOTPRINT_OVERRIDES.get(norm)
        if metric and kind in ("Resistor", "Capacitor", "Inductor"):
            prefix = {"Resistor": "Resistor_SMD:R_", "Capacitor": "Capacitor_SMD:C_", "Inductor": "Inductor_SMD:L_"}[kind]
            return (f"SMD_{norm}", f"{prefix}{metric}", base_sym)
        return (norm, norm if ":" in norm else base_fp, base_sym)
    return (base_pkg, base_fp, base_sym)


def parse_ato_source(source_text: str, *, strict: bool = False) -> AtopileBlock:
    """
    Parses .ato module, signals, components, property overrides (resistance/capacitance/inductance/
    value/package/footprint), and pin-net connections (`comp.pin ~ net` or `net ~ comp.pin`).
    """
    module_match = re.search(r"^\s*module\s+(\w+)\s*:", source_text, re.MULTILINE)
    mod_name = module_match.group(1) if module_match else "AnonymousModule"

    signals: List[str] = []
    comp_map: Dict[str, Dict[str, str]] = {}
    components: List[Dict[str, str]] = []
    connections: List[Dict[str, str]] = []

    for lineno, raw_line in enumerate(source_text.splitlines(), start=1):
        line = re.sub(r"#.*$", "", raw_line).strip()
        if not line or line.startswith(("import ", "from ", "module ")):
            continue

        sig_m = re.match(r"^signal\s+(\w+)\b", line)
        if sig_m:
            sig = sig_m.group(1)
            if sig not in signals:
                signals.append(sig)
            continue

        new_m = re.match(r"^(\w+)\s*=\s*new\s+(\w+)\b", line)
        if new_m:
            refdes, kind = new_m.group(1), new_m.group(2)
            pkg, fp, sym = _resolve_footprint(kind)
            comp_rec = {
                "refdes": refdes,
                "kind": kind,
                "value": kind,
                "package_name": pkg,
                "footprint_ref": fp,
                "symbol_ref": sym,
            }
            comp_map[refdes] = comp_rec
            components.append(comp_rec)
            continue

        prop_m = re.match(
            r"^(\w+)\.(capacitance|resistance|inductance|value|package|footprint|mpn)\s*=\s*(.+)$",
            line,
        )
        if prop_m and prop_m.group(1) in comp_map:
            refdes, prop_name, prop_val = prop_m.group(1), prop_m.group(2), prop_m.group(3).strip()
            comp_rec = comp_map[refdes]
            val_clean = re.split(r"\s*\+/-", prop_val, maxsplit=1)[0].strip().strip("\"'")
            if prop_name in ("capacitance", "resistance", "inductance", "value"):
                comp_rec["value"] = val_clean
            elif prop_name == "package":
                pkg, fp, _sym = _resolve_footprint(comp_rec["kind"], val_clean)
                comp_rec["package_name"] = pkg
                comp_rec["footprint_ref"] = fp
            elif prop_name == "footprint":
                comp_rec["footprint_ref"] = val_clean
            elif prop_name == "mpn":
                comp_rec["mpn"] = val_clean
            continue

        if "~" in line:
            parts = [p.strip() for p in line.split("~")]
            if len(parts) != 2 or not parts[0] or not parts[1]:
                raise AtopileParseError(f"Malformed atopile connection at line {lineno}: {line!r}")
            left, right = parts
            if "." in left and "." not in right:
                comp_ref, pin_name = left.split(".", 1)
                net_name = right
            elif "." in right and "." not in left:
                comp_ref, pin_name = right.split(".", 1)
                net_name = left
            elif strict:
                raise AtopileParseError(f"Unsupported peer connection without signal at line {lineno}: {line!r}")
            else:
                continue

            if strict and comp_ref not in comp_map:
                raise AtopileParseError(f"Connection references undeclared component '{comp_ref}' at line {lineno}")
            if strict and net_name not in signals:
                raise AtopileParseError(f"Connection references undeclared signal '{net_name}' at line {lineno}")
            if net_name not in signals:
                signals.append(net_name)
            connections.append({"refdes": comp_ref, "pin": pin_name, "signal": net_name})

    return AtopileBlock(name=mod_name, signals=signals, components=components, connections=connections)


def compile_ato_to_hw_ir_patches(block: AtopileBlock, board_id: str) -> List[Dict[str, Any]]:
    """
    Translates an Atopile block into deterministic HW-IR patch operations with UUIDv7 IDs,
    kind-accurate footprints, and explicit pin-net bindings.
    """
    patches: List[Dict[str, Any]] = []
    net_ids: Dict[str, str] = {}
    comp_ids: Dict[str, str] = {}

    for sig in block.signals:
        net_id = _new_uuid7()
        net_ids[sig] = net_id
        patches.append({
            "op": "insert_net",
            "table": "nets",
            "data": {
                "id": net_id,
                "board_id": board_id,
                "name": f"{block.name}_{sig}",
                "net_class": "DEFAULT",
                "provenance": "cubo",
            },
        })

    for comp in block.components:
        comp_id = _new_uuid7()
        comp_ids[comp["refdes"]] = comp_id
        kind = comp["kind"]
        pkg = comp.get("package_name") or _resolve_footprint(kind)[0]
        fp = comp.get("footprint_ref") or _resolve_footprint(kind)[1]
        sym = comp.get("symbol_ref") or _resolve_footprint(kind)[2]
        patches.append({
            "op": "insert_component",
            "table": "components",
            "data": {
                "id": comp_id,
                "board_id": board_id,
                "refdes": comp["refdes"],
                "value_str": comp.get("value") or kind,
                "package_name": pkg,
                "footprint_ref": fp,
                "symbol_ref": sym,
                "mpn": comp.get("mpn"),
                "x_nm": 0,
                "y_nm": 0,
                "rot_mdeg": 0,
                "provenance": "cubo",
                "locked": 0,
            },
        })

    for conn in block.connections:
        cid = comp_ids.get(conn["refdes"])
        nid = net_ids.get(conn["signal"])
        if not cid or not nid:
            raise AtopileParseError(f"Dangling atopile connection: {conn}")
        patches.append({
            "op": "insert_pin_net_binding",
            "table": "pin_net_bindings",
            "data": {
                "id": _new_uuid7(),
                "component_id": cid,
                "refdes": conn["refdes"],
                "pin_name": conn["pin"],
                "net_id": nid,
                "net_name": f"{block.name}_{conn['signal']}",
                "provenance": "cubo",
            },
        })

    return patches


def invoke_atopile_cli_build(project_dir: str, timeout_s: float = 30.0) -> Dict[str, Any]:
    """Invokes the real `ato` CLI when installed; fails closed cleanly otherwise."""
    exe = shutil.which("ato")
    if not exe:
        return {"ok": False, "error_code": "ATOPILE_CLI_NOT_INSTALLED", "installed": False}
    proc = subprocess.run(
        [exe, "build"],
        cwd=project_dir,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    return {
        "ok": proc.returncode == 0,
        "installed": True,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
