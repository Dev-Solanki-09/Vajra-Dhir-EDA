"""Strict, zero-mock S9.02.c test: verifies 100+ blocks and 20+ SBC/SoM templates in vault-seed/."""

from __future__ import annotations

import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VAULT_SEED = REPO_ROOT / "vault-seed"


def test_100_blocks_and_20_sbc_templates_honestly_tagged() -> None:
    blk_data = json.loads((VAULT_SEED / "catalog_blocks.json").read_text(encoding="utf-8"))
    blocks = blk_data["blocks"]
    assert len(blocks) >= 100
    assert len({b["id"] for b in blocks}) == len(blocks)
    for b in blocks:
        assert b["license"] == "CC0-1.0"
        assert b["verification"] == "SPEC_VERIFIED_SOFTWARE"
        assert b["physical_status"] == "NOT_FABRICATED_0_OF_3"

    sbc_data = json.loads((VAULT_SEED / "catalog_sbc_modules.json").read_text(encoding="utf-8"))
    mods = sbc_data["modules"]
    assert len(mods) >= 20
    assert len({m["id"] for m in mods}) == len(mods)
    for m in mods:
        assert m["license"] == "CC0-1.0"
        assert m["physical_status"] == "NOT_FABRICATED_0_OF_3"
