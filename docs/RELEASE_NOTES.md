# Release Notes: Vajra-Dhīr EDA `v0.0.9-pre Alpha`

- **Release Title:** `v0.0.9-pre Alpha`
- **Tag / Version:** `v0.0.9` (`VERSION = 0.0.9`, all 36 workspace manifests synced via `scripts/check-release-sync.mjs`)
- **License:** `GPL-3.0-or-later` (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.txt`, `docs/LICENSE_EXCEPTIONS.md`)
- **Channel:** Pre-Release (Latest Pre-Alpha)
- **human_signoff:** `PENDING`
- **release_authorized:** `false`
- **physical_fabrication_status:** `NOT_FABRICATED_0_OF_3`

## Highlights in `v0.0.9-pre Alpha`

- **Unified Studio Shell, Editors & 3D Assembly (`S6.01 → S6.04`):** Pure zero-DOM-sink `apps/desktop/src/` modules (`shellModel.ts` 14 menus / 8 `Alt+1..8` keep-alive personas / 6 pie menus / Okabe-Ito WCAG themes, `hudGhosts.ts` 6 live exact-`bigint`-nm HUD ghosts & 1-drag=1-undo, `editorsAndWizards.ts` IPC-7351B/C & IPC-7525 QFN stencil & 9-tab PCB calc, `codeAndConstraintEngine.ts` Monaco LRU-8 & `<16 ms` 5k-net Constraint Manager in `1.20 ms`, `viewport3dAndAssembly.ts` single-renderer cap, `occt-import-js` 60 s idle kill, 4-domain PR diff & `SystemAssembly` DAG), plus live regenerated `cli/vd_cli/` hitting **`321/322` (`99.7%`)** release parity (`renode` honestly `UI_ONLY_PENDING_CLI` / `S8.04`).
- **Atopile, Pint/Z3/`pypdfium2` EE Rules & Hybrid Routing (`S7.01 → S7.04`):** Honest `ATO_TELEMETRY=0` `services/vd-host/adapters/atopile.py` with unidirectional `pinmap.json` reconciler, `services/vd-host/ee_rules/` (`18/18` poisoned boards caught, `0` FP on `5` clean boards), proposer-only `krt.py` scorer + live `FreeRouting 2.6.0` / `KiCad 10.0.8 --refill-zones`, and Hammerstad-Bekkadal 2D copper surface roughness Z₀ correction (`vd-placer` + `vd-cad-geom`).
- **Multi-Physics, IDX, Z3 Pinmux & HIL Adapters (`S8.01 → S8.05`):** Honest fail-closed probes (`ENGINE_UNAVAILABLE` for unstaged external engines) paired with real local NumPy/Z3 implementations: Touchstone SVD passivity/reciprocity, complex RLC AC PDN & DC IR-drop nodal solver, FDTD CFL stability, S2P IL/RL/group-delay/eye opening, RSS clash (`>= 0.292 mm`) & ProSTEP IDX XML diff, Steinberg `fn >= 290 Hz` screen, remote OpenFOAM `v2612` key-only guard, Renode/Verilator manifests, pogo Test-Jig pitch validator, and Z3 bijective pinmux → synchronized `board_pins.h` / `board_pins.rs`.
- **Manufacturing, Compliance, `100+20` Catalogs & `14/14` EvalOps (`S9.01 → S9.03.c`):** 6 fab presets (`registry/fabs/`), IPC-2581 XML + `vd-ci` SHA-256 manifest, DOE A–D + SHA-256 hash-chained `EcoLedger` + exact `Cp`/`Cpk` + FA photo pinning, InvenTree `>= 1.8.0` CVE-2026-161174 guard + CycloneDX 1.5 SBOM + live Typst `0.15.1` BIS/WPC/TEC/CPCB/FCC/CE/UL checklist PDF, `100` blocks + `20` SBC/SoM templates (`CC0-1.0`, `NOT_FABRICATED_0_OF_3`), `14/14` EvalOps (`E01–E14`), `5,000`-pad SQLite WAL stress + backup/wipe/restore SHA-256 drill + `.vd-replay.zip`, and real headless Chrome 21-state darkroom matrix.
- **Security & CI Hardening:** Closed `X-VD-Agent-Role` HTTP `/mcp` capability bypass (`de0bd7c`, `a2e67a5`); unified `GPL-3.0-or-later` across manifests, docs, and SVGs; SHA-pinned all GitHub Actions workflows; added `audit_no_fakes.py --base` and `tests/integration/test_github_repo_integrity.py`; removed tracked `*.egg-info/` junk and non-ASCII duplicate banner.

## Known Honest Limitations

- Hardware blueprints remain **software-verified only (`NOT_FABRICATED_0_OF_3`)**. `S10.01` and `S10.02` require real fabricated PCBs and bench bring-up reports.
- Staged `.vd-runtime/py314/Scripts/ato.exe` exits `-1073741795` (`0xC000001D` illegal instruction on host CPU) — reported honestly as `ENGINE_CRASHED`.
- Optional external Stage 8 binaries (`xyce`, `vacask`, `qucs-s`, `palace`, `openEMS`, `elmer`, `ccx`, `renode`, `verilator`, `yosys`, `sby`, `probe-rs`, `sigrok-cli`, `openocd`, `freecad`, `foamRun`) and `krt`/`kikit`/`ibom`/`2581check`/`wireviz` are not bundled locally and fail closed with `ENGINE_UNAVAILABLE`.
