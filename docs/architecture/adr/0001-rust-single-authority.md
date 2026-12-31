# Architecture Decision Record 0001 — Single-Authority Rust Core

- **Status:** Accepted
- **Date:** 2026-12-31
- **Context:** Legacy Vajra-Dhīr maintained parallel Python and Rust geometry/DRC/storage paths, risking schema drift, precision bugs, and duplicate maintenance.
- **Decision:** Rust crates (`vd-types`, `vd-hw-ir`, `vd-hgit`, `vd-cad-geom`, `vd-kicad-cst`, `vd-gerber`, `vd-router`, `vd-pdn`, `vd-mfg`, exposed via PyO3 `vd_core`) are the single authority for `i64` nm planar geometry, `i32` mdeg angles, SQLite WAL persistence, DRC, canonical 100 nm hashing, Specctra `.ses` import, and headless Gerber X2 tessellation.
- **Consequences:** Python (`services/vd-host/`) becomes a thin loopback orchestration host calling `vd_core` in 1 hop with zero JSON CLI bounce.
