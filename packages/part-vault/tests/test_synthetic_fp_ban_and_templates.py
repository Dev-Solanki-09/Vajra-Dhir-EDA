import pathlib
import re


ROOT = pathlib.Path(__file__).resolve().parents[3]


def test_host_mechanics_templates_exist_and_are_locked():
    tpl_dir = ROOT / "templates" / "host-mechanics"
    for name in (
        "rpi5_hat_65x56.kicad_pcb",
        "arduino_uno_r3.kicad_pcb",
        "feather.kicad_pcb",
        "pcie_half_height.kicad_pcb",
        "eurocard_100x160.kicad_pcb",
    ):
        fp = tpl_dir / name
        assert fp.is_file(), f"Missing host mechanics template: {fp}"
        txt = fp.read_text(encoding="utf-8")
        assert "(kicad_pcb" in txt
        assert "Edge.Cuts" in txt
        assert "locked" in txt


def test_all_20_board_packs_have_locked_mechanicals():
    from vd_board_packs.catalog import BOARD_PACK_CATALOG
    from vd_board_packs.validator import validate_board_pack

    assert len(BOARD_PACK_CATALOG) >= 20
    for pack in BOARD_PACK_CATALOG:
        rep = validate_board_pack(pack)
        assert rep["valid"] is True
        mech = pack.get("locked_mechanicals")
        assert isinstance(mech, dict), f"{pack['board_id']} missing locked_mechanicals"
        assert mech.get("locked") is True
        assert len(mech.get("keepouts") or []) >= 1
        assert len(mech.get("host_headers") or []) >= 1


def test_zero_synthetic_footprint_generators_in_packages():
    pat = re.compile(r"\bdef\s+(make_soic8|make_essop10|make_sot23_5|make_2pin_smd|make_sip_tht)\b")
    for py_file in (ROOT / "packages").rglob("*.py"):
        if ".venv" in py_file.parts or "tests" in py_file.parts:
            continue
        txt = py_file.read_text(encoding="utf-8", errors="ignore")
        assert not pat.search(txt), f"Synthetic footprint generator found in {py_file}"


def test_component_library_panel_has_currency_lifecycle_and_vision_ui():
    src = (ROOT / "apps" / "workstation" / "src" / "components" / "ComponentLibraryPanel.tsx").read_text(encoding="utf-8")
    assert "INR" in src and "USD" in src
    assert "ACTIVE" in src and "NRND" in src and "EOL" in src
    assert "300 dpi" in src or "visionCrop" in src or "Vision" in src
