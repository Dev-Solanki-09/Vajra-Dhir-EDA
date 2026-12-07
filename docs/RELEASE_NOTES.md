# Release Notes: Vajra-Dhir EDA v0.0.8

- **Version:** `0.0.8` (`narad-core`: `0.0.1`)
- **License:** `AGPL-3.0-only` (`LICENSE`, `package.json`, `Cargo.toml`, `pyproject.toml`; see `NOTICE` and [LICENSE_EXCEPTIONS.md](LICENSE_EXCEPTIONS.md))
- **human_signoff:** `PENDING`
- **release_authorized:** `false`
- **physical_fabrication_status:** `NOT_FABRICATED_0_OF_3`

## What Changed in `v0.0.8`

- **Narad Agent `v0.0.1` (`packages/narad-core`, `narad_routes.py`):** Added `NaradLoop`, 3-layer FTS5 `MemoryManager` with `MEMORY.md` approval gating, ICM 5-form orchestration, 6 specialized EE subagents (`ee_subagents.py`), isolated `.vd-worktrees/<thread_id>/` SQLite snapshots, `hw_merge` Violet Ghost lock preservation, and `ArtifactStore` inline review comments.
- **Dual-Mode Workstation & 38-Module Command Bus (`apps/workstation`):** Unified `StudioWorkspace` (`vd.layout.v7`), shared `AppShell`, Mode B `NaradMissionControl`, Okabe-Ito color tokens, `SpecialistModals.tsx`, and 38 backend modules in `Ctrl+K` (`paletteRegistry.ts`, `commandBus.ts`), while deleting `apps/prototype-gui/`, `apps/desktop/`, and `shims/zustand.ts`.
- **7-Layer `.vd-board/` Twins, Marketplace & `.vdz` Bundles (`packages/vd-board-packs`, `vdz_bundle.py`, `oshpark.toml`):** Enforced `F.CrtYd`/`F.SilkS`/`F.Fab` + 1:1 pin-pad bijection, shipped 20 SBC/MCU board packs (`Arduino UNO R3/Nano/Mega/Due`, `RPi 1..5 & HAT+`, `RPi Pico/W/2`, `ESP32/S3`, `STM32`, `Teensy 4.1`, `BeagleBone Black`, `Jetson Orin Nano`), added OSH Park fab costing, and implemented lossless `.vdz` archive round-trips.
- **25 EE Footguns (`FG-01..25`), Co-Sim & Adversarial CI (`footgun_engine.py`, `cosim_engine.py`, `test_poison_boards_ci.py`, `verify-truth.py`):** Expanded deterministic footgun audits to `FG-25`, wired firmware-to-SPICE co-sim and `hardware_tests.yaml`, added 38 adversarial poison-board + `.vdz` tests, and enforced a 16-gate Playwright + daemon signoff (`scripts/test-dual-mode-narad-complete.py`) and 7-suite `scripts/verify-truth.py`.
- **`vd kernel` Bridge, Tauri v2 `HttpOnly` Bootstrap & Portable Docker (`packages/cli`, `apps/tauri-shell`, `vd_kernel_bridge.py`, `docker/Dockerfile.portable`):** Added `vd kernel <op>` JSON stdin/stdout bridge with Python fallback, replaced `get_daemon_endpoint` with `get_daemon_bootstrap` (`POST /api/v1/auth/exchange`), and hardened portable container builds.

## How to Run It

```bash
# Windows (double-click launch.bat or run in terminal)
launch.bat

# macOS / Linux
./launch.sh

# Headless verification & 7-suite truth gate
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1
python scripts/verify-truth.py
```

## Verification & Known Limits

- Hardware reference blueprints in `designs/` are software-verified only (`0/3` physically fabricated; Gate-8 human signoff required before fab).
- Full Rust compilation and `cargo test --workspace` require Linux/macOS CI or local MSVC `link.exe` build tools on Windows; `cargo metadata --locked --format-version 1` passes offline and `.github/workflows/release-artifacts.yml` compiles 3-OS release artifacts.

## Locked Artifact Digests (`v0.0.8` LF-Normalized SHA-256)

- `pnpm-lock.yaml`: `72d2345c366f1088868c461f71fa07bd2ed67aec708d779991b283deee167030`
- `uv.lock`: `4c8257400846a384b9d5aee4e823f43720828f2efa6b6566d9a3ffc010629506`
- `Cargo.lock`: `e53a087a8b1d0a5b3b3e5bec8060f81a500370768fc6cd12b100f698a72482fb`
- `apps/workstation/dist/index.html`: `c3d46fb6dfc5ae71698d206002fa04d2e485f3001d170c5c9653fada4df48d73`
