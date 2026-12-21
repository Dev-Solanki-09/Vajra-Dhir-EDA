import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[3]


def test_ipc2152_bilinear_parity_in_board_store():
    from board_store import run_deterministic_verify
    from physics_derating import calculate_ipc2152_trace_temp_rise

    rep = run_deterministic_verify({
        "components": [],
        "traces": [],
        "vias": [],
        "nets": [],
        "board": {"width_nm": 60_000_000, "height_nm": 40_000_000},
    })
    w_nm = int(rep["ipc2152_min_trace_mm"] * 1_000_000)
    dt = calculate_ipc2152_trace_temp_rise(
        current_amps=3.0,
        width_nm=w_nm,
        thickness_nm=35_000,
        is_external=True,
    )
    assert 8.5 <= dt <= 11.5, f"Expected ~10C rise at {rep['ipc2152_min_trace_mm']}mm, got {dt}C"


def test_zero_legacy_drift_and_sys_path_hacks():
    agents_txt = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "desktop/" not in agents_txt
    assert "prototype-gui/" not in agents_txt

    main_rs = (ROOT / "packages" / "vd-daemon" / "src" / "main.rs").read_text(encoding="utf-8")
    assert 'version: "0.0.6"' not in main_rs
    assert "0.048" not in main_rs and "1.378" not in main_rs

    board_store_py = (ROOT / "packages" / "vd-daemon" / "src" / "board_store.py").read_text(encoding="utf-8")
    assert "0.048 * (10.0 ** 0.44)" not in board_store_py

    cli_rs = (ROOT / "packages" / "cli" / "src" / "main.rs").read_text(encoding="utf-8")
    assert "vd 0.0.1" not in cli_rs
    assert "[DEFERRED] Pack-2C" not in cli_rs

    cad_trans_toml = (ROOT / "packages" / "cad-transcoder" / "Cargo.toml").read_text(encoding="utf-8")
    assert 'version = "0.0.8"' in cad_trans_toml

    board_packs_toml = (ROOT / "packages" / "vd-board-packs" / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.14,<3.15"' in board_packs_toml

    verbs_ts = (ROOT / "packages" / "mcp-gateway" / "src" / "verbs.ts").read_text(encoding="utf-8")
    assert "Wasmtime 50" not in verbs_ts

    for rel in (
        "packages/vd-daemon/src/cosim_engine.py",
        "packages/narad-core/narad_core/ee_subagents.py",
        "packages/vd-daemon/src/daemon.py",
    ):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        assert "sys.path.insert" not in txt, f"sys.path.insert still present in {rel}"


def test_dual_python_and_native_bridge_apis():
    from runtime_envs import ensure_py312_cad_venv, resolve_cad_python
    from _native_bridge import run_kernel_op

    assert callable(ensure_py312_cad_venv)
    assert callable(resolve_cad_python)
    res = run_kernel_op("drc", {"components": [], "traces": [], "vias": [], "nets": []})
    # Per ARCHITECTURE_LOCK L-05: compiled Rust kernel or fail-closed TOOL_MISSING_UNVERIFIED (no python-mirror)
    assert res.get("engine") != "python-mirror"
    if res["ok"]:
        assert res["parity_verified"] is True
    else:
        assert res["error_code"] == "TOOL_MISSING_UNVERIFIED"
    assert (ROOT / ".cargo" / "config.toml").is_file()
