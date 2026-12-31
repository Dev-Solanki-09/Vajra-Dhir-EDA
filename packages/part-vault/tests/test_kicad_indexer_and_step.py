import pathlib
import pytest


_SYM_LIB = """(kicad_symbol_lib (version 20241209)
  (symbol "BaseReg"
    (property "Footprint" "Package_TO_SOT_SMD:SOT-23-5")
    (symbol "BaseReg_0_1"
      (pin input line (at -5.08 2.54 0) (length 2.54) (name "VIN" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
      (pin power_in line (at 0 -5.08 90) (length 2.54) (name "GND" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
    )
    (symbol "BaseReg_1_1"
      (pin output line (at 5.08 2.54 180) (length 2.54) (name "VOUT" (effects (font (size 1.27 1.27)))) (number "5" (effects (font (size 1.27 1.27)))))
    )
  )
  (symbol "DerivedReg" (extends "BaseReg")
    (symbol "DerivedReg_0_1"
      (pin input line (at -5.08 0 0) (length 2.54) (name "EN" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))
    )
  )
)"""

_GOOD_CIRCLE_FP = """(footprint "LED_Circle_Test"
  (layer "F.Cu")
  (fp_text reference "D1" (at 0 -3) (layer "F.SilkS"))
  (fp_circle (center 1.0 2.0) (end 4.0 6.0) (layer "F.CrtYd"))
  (fp_circle (center -1.5 -1.5) (end -1.3 -1.5) (layer "F.SilkS"))
  (pad "1" thru_hole rect (at -1.27 0) (size 1.7 1.7) (drill 1.0) (layers "*.Cu" "*.Mask"))
  (pad "2" thru_hole oval (at 1.27 0) (size 1.7 2.2) (drill oval 0.8 1.2) (layers "*.Cu" "*.Mask"))
)"""

_NO_COURTYARD_FP = """(footprint "Bad_No_Crtyd"
  (layer "F.Cu")
  (pad "1" smd roundrect (at -0.8 0) (size 0.9 0.95) (layers "F.Cu" "F.Paste" "F.Mask"))
  (pad "2" smd roundrect (at 0.8 0) (size 0.9 0.95) (layers "F.Cu" "F.Paste" "F.Mask"))
)"""

_THT_NO_DRILL_FP = """(footprint "PinHeader_1x04_P2.54mm"
  (layer "F.Cu")
  (fp_rect (start -2 -2) (end 10 2) (layer "F.CrtYd"))
  (pad "1" thru_hole rect (at 0 0) (size 1.7 1.7) (layers "*.Cu"))
)"""

_BROKEN_0603_FP = """(footprint "R_0603_1608Metric"
  (layer "F.Cu")
  (fp_rect (start -1.6 -0.8) (end 1.6 0.8) (layer "F.CrtYd"))
  (pad "1" smd roundrect (at -1.22 0) (size 0.9 0.95) (layers "F.Cu" "F.Paste" "F.Mask"))
  (pad "2" smd roundrect (at 1.22 0) (size 0.9 0.95) (layers "F.Cu" "F.Paste" "F.Mask"))
)"""


def test_kicad_sym_extends_and_reindex_purges_stale_rows(tmp_path: pathlib.Path):
    from vd_part_vault.kicad_indexer import index_kicad_sym_text
    from vd_part_vault.store import PartVault, PartVaultBuilder

    db_path = tmp_path / "vault.duckdb"
    with PartVaultBuilder(db_path) as builder:
        index_kicad_sym_text(builder.con, "Regulator_Linear", _SYM_LIB)

    with PartVault(db_path, read_only=True) as vault:
        pins = vault.con.execute(
            "SELECT pin_number, pin_name FROM vault_symbol_pins WHERE symbol_lib_id = ? ORDER BY pin_number",
            ["Regulator_Linear:DerivedReg"],
        ).fetchall()
        assert ("1", "VIN") in pins
        assert ("2", "GND") in pins
        assert ("3", "EN") in pins
        assert ("5", "VOUT") in pins

    # Re-index with fewer pins and verify stale pin 3 is purged
    shrunk_lib = _SYM_LIB.replace('(pin input line (at -5.08 0 0) (length 2.54) (name "EN" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))', "")
    with PartVaultBuilder(db_path) as builder:
        index_kicad_sym_text(builder.con, "Regulator_Linear", shrunk_lib)

    with PartVault(db_path, read_only=True) as vault:
        pins2 = vault.con.execute(
            "SELECT pin_number FROM vault_symbol_pins WHERE symbol_lib_id = ?",
            ["Regulator_Linear:DerivedReg"],
        ).fetchall()
        assert ("3",) not in pins2


def test_kicad_mod_circle_bbox_and_validation_rejections(tmp_path: pathlib.Path):
    from vd_part_vault.kicad_indexer import VaultValidationError, index_kicad_mod_text
    from vd_part_vault.store import PartVault, PartVaultBuilder

    db_path = tmp_path / "fp.duckdb"
    with PartVaultBuilder(db_path) as builder:
        index_kicad_mod_text(builder.con, "TestLib", _GOOD_CIRCLE_FP)

    with PartVault(db_path, read_only=True) as vault:
        row = vault.con.execute(
            "SELECT crtyd_min_x_nm, crtyd_min_y_nm, crtyd_max_x_nm, crtyd_max_y_nm, has_pin1_mark FROM vault_footprints WHERE footprint_id = ?",
            ["TestLib:LED_Circle_Test"],
        ).fetchone()
        # center (1, 2) end (4, 6) => r = 5.0 mm => [-4, -3] to [6, 7] mm
        assert row == (-4_000_000, -3_000_000, 6_000_000, 7_000_000, True)

        pads = vault.con.execute(
            "SELECT pad_number, drill_nm FROM vault_footprint_pads WHERE footprint_id = ? ORDER BY pad_index",
            ["TestLib:LED_Circle_Test"],
        ).fetchall()
        assert pads == [("1", 1_000_000), ("2", 800_000)]

    with PartVaultBuilder(db_path) as builder:
        with pytest.raises(VaultValidationError, match="MISSING_COURTYARD"):
            index_kicad_mod_text(builder.con, "TestLib", _NO_COURTYARD_FP)
        with pytest.raises(VaultValidationError, match="THT_DRILL_MISSING"):
            index_kicad_mod_text(builder.con, "TestLib", _THT_NO_DRILL_FP)
        with pytest.raises(VaultValidationError, match="IPC7351_PAD_GAP_VIOLATION"):
            index_kicad_mod_text(builder.con, "TestLib", _BROKEN_0603_FP)


def test_step_cache_resolves_only_active_bom_models(tmp_path: pathlib.Path):
    from vd_part_vault.step_cache import StepCache

    upstream_3d = tmp_path / "kicad-packages3D"
    (upstream_3d / "Resistor_SMD.3dshapes").mkdir(parents=True)
    (upstream_3d / "Capacitor_SMD.3dshapes").mkdir(parents=True)
    (upstream_3d / "Resistor_SMD.3dshapes" / "R_0603.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    (upstream_3d / "Capacitor_SMD.3dshapes" / "C_0603.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    (upstream_3d / "Capacitor_SMD.3dshapes" / "Unused_Huge.step").write_text("ISO-10303-21;\n" + ("X" * 10000), encoding="utf-8")

    cache = StepCache(cache_dir=tmp_path / "step-cache", source_roots=[upstream_3d])
    resolved = cache.resolve_project_steps(["Resistor_SMD.3dshapes/R_0603.step"])
    assert len(resolved) == 1
    assert (tmp_path / "step-cache" / "Resistor_SMD.3dshapes" / "R_0603.step").is_file()
    assert not (tmp_path / "step-cache" / "Capacitor_SMD.3dshapes" / "Unused_Huge.step").exists()
