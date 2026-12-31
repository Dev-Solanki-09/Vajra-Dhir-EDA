# System Overview — Vajra-Dhīr EDA

> Canonical master plan: [MASTER_PLAN.md](MASTER_PLAN.md) (`2.1-RECONCILED`)  
> Forensic baseline: [REALITY_AUDIT.md](../audit/REALITY_AUDIT.md) (`legacy-d244248`)

## Core Architecture
- **Single-Authority Rust Core (`ADR-0001`):** Planar geometry in signed `i64` nm, angles in `i32` mdeg, UUIDv7 entity IDs, SQLite WAL persistence, DRC, canonical 100 nm semantic hashing, Specctra `.ses` import, and headless Gerber X2 tessellation (`lyon`, zero `egui`).
- **Thin Python Host (`services/vd-host/`):** Loopback `127.0.0.1` + WebSocket + stateless MCP `2026-07-28`, calling Rust in-process via PyO3 (`vd_core`) with zero JSON CLI bounce.
- **Unmodified Agent Wrapper (`ADR-0002`):** `NARAD Agent` wraps unmodified `NousResearch/hermes-agent v1.1.2` (`d8778557d325`, MIT) isolated with `HERMES_HOME=~/.vajra/narad/`.
- **Flat Engine Transport (`ADR-0003`):** Every external EDA/CAD/physics/firmware engine runs via `InProcess`, `PythonVenv`, `LocalSubprocess`, `LocalContainer`, or `RemoteSSH` configured in `engines/registry.toml`.
- **Unified Desktop Shell (`apps/desktop/`):** Tauri v2 + React 19 + Dockview with `ULTRA_LIGHT` (`< 350 MB` RAM) support for constrained laptops (`3.96 GB` RAM host baseline).
- **Licensing (`ADR-0004`):** Currently `AGPL-3.0-only`; transition to `GPL-3.0-or-later` awaits explicit owner sign-off (`Q4`).

## Architecture Decision Records
- [0001 — Single-Authority Rust Core](adr/0001-rust-single-authority.md)
- [0002 — Unmodified `hermes-agent` Wrapper (`NARAD`)](adr/0002-hermes-narad-wrapper.md)
- [0003 — Flat `EngineTransport` Execution Model](adr/0003-flat-engine-transport.md)
- [0004 — Unified Licensing (`GPL-3.0-or-later` Proposed)](adr/0004-gpl3-unified-licensing.md)
