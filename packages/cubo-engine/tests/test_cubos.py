# packages/cubo-engine/tests/test_cubos.py
import os
import sys
import tomllib

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from verifier import (
    OFFICIAL_CUBO_TRUST_ROOTS,
    generate_keypair,
    sign_manifest,
    verify_manifest_signature,
    verify_manifest_signature_detailed,
)
from cubo_manifest import CuboManifest
from atopile_bridge import AtopileParseError, parse_ato_source, compile_ato_to_hw_ir_patches

def test_ed25519_signing_and_verification():
    assert len(OFFICIAL_CUBO_TRUST_ROOTS) >= 1
    priv, pub = generate_keypair()
    manifest_bytes = b'{"cubo": {"id": "test_block", "tier": 1}}'
    sig = sign_manifest(manifest_bytes, priv)

    # Random self-signed public key MUST be rejected unless trusted_keys or opt-in is passed
    assert verify_manifest_signature(manifest_bytes, sig, pub) is False
    detail = verify_manifest_signature_detailed(manifest_bytes, sig, pub)
    assert detail["error_code"] == "UNTRUSTED_SIGNER_KEY"

    # Explicit trusted root key succeeds on authentic payload and fails on tampered payload
    assert verify_manifest_signature(manifest_bytes, sig, pub, trusted_keys={pub}) is True
    tampered_bytes = b'{"cubo": {"id": "test_block", "tier": 2}}'
    assert verify_manifest_signature(tampered_bytes, sig, pub, trusted_keys={pub}) is False
    print("[PASS] Ed25519 signing and trust-root verification verified.")

def test_all_5_reference_cubos_manifests():
    cubo_dir = os.path.join(os.path.dirname(__file__), "..", "cubos")
    cubo_ids = [
        "usb_pd_buck_3v3_3a",
        "esp32s3_core",
        "stm32g4_core",
        "can_fd_transceiver",
        "i2c_sensor_bme280"
    ]
    for cid in cubo_ids:
        c_path = os.path.join(cubo_dir, cid, "cubo.toml")
        ato_path = os.path.join(cubo_dir, cid, "circuit.ato")
        assert os.path.exists(c_path), f"Missing cubo.toml for {cid}"
        assert os.path.exists(ato_path), f"Missing circuit.ato for {cid}"
        
        with open(c_path, "rb") as f:
            data = tomllib.load(f)
            
        manifest = CuboManifest(**data)
        assert manifest.cubo.id == cid
        assert manifest.cubo.tier == 1
        
        with open(ato_path, "r", encoding="utf-8") as f:
            ato_text = f.read()
            
        block = parse_ato_source(ato_text)
        assert len(block.signals) > 0
        assert len(block.components) > 0
        
        patches = compile_ato_to_hw_ir_patches(block, "018e0000-0000-7000-8000-000000000001")
        assert len(patches) == len(block.signals) + len(block.components) + len(block.connections)

    # Verify non-Capacitor footprints, attribute parsing, UUIDv7 IDs, and pin-net connectivity
    ato_rich = """
module BuckFilter:
    signal vin
    signal vout
    r1 = new Resistor
    r1.resistance = 10k +/- 1%
    l1 = new Inductor
    l1.inductance = 4.7uH
    r1.p1 ~ vin
    l1.p1 ~ vout
"""
    rich_block = parse_ato_source(ato_rich, strict=True)
    rich_patches = compile_ato_to_hw_ir_patches(rich_block, "018e0000-0000-7000-8000-000000000001")
    comp_patches = {p["data"]["refdes"]: p["data"] for p in rich_patches if p["op"] == "insert_component"}
    assert comp_patches["r1"]["footprint_ref"] == "Resistor_SMD:R_0603_1608Metric"
    assert comp_patches["r1"]["value_str"] == "10k"
    assert comp_patches["l1"]["footprint_ref"] == "Inductor_SMD:L_0603_1608Metric"
    assert comp_patches["l1"]["value_str"] == "4.7uH"
    assert any(p["op"] == "insert_pin_net_binding" and p["data"]["pin_name"] == "p1" for p in rich_patches)
    for p in rich_patches:
        assert p["data"]["id"].split("-")[2].startswith("7"), f"Expected UUIDv7, got {p['data']['id']}"

    try:
        parse_ato_source("module Bad:\n    signal vin\n    u99.vin ~ missing_net\n", strict=True)
        raise AssertionError("Expected AtopileParseError on undeclared component/signal")
    except AtopileParseError:
        pass

    print(f"[PASS] All {len(cubo_ids)} Open-CUBO manifests and Atopile compilations verified.")

if __name__ == "__main__":
    test_ed25519_signing_and_verification()
    test_all_5_reference_cubos_manifests()
    print("ALL CUBO-ENGINE TESTS PASSED CLEANLY.")
