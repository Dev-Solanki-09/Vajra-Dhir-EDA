# CLAUDE.md — Vajra-Dhīr EDA Agent Guide

This file mirrors [AGENTS.md](AGENTS.md) and [AGENT_MANIFEST.toml](AGENT_MANIFEST.toml). Keep them in sync with `python scripts/sync-agent-configs.py --check`.

## Authoritative Reading Order
1. [docs/architecture/MASTER_PLAN.md](docs/architecture/MASTER_PLAN.md) — canonical `2.1-RECONCILED` master plan (`S0.01` → `S10.02`) and ADRs (`docs/architecture/adr/`)
2. [INVARIANTS.md](INVARIANTS.md) — non-negotiable geometry, lock, license, and honesty invariants
3. [AGENT_MANIFEST.toml](AGENT_MANIFEST.toml) — pinned `TIER_0` skill SHA-256 hashes, MCP verbs, CLI harnesses
4. [AGENTS.md](AGENTS.md) — directory map, build/lint/test commands, lazy tool routing
5. [docs/audit/REALITY_AUDIT.md](docs/audit/REALITY_AUDIT.md) & [docs/audit/DISPOSAL_LOG.md](docs/audit/DISPOSAL_LOG.md) — verified live snapshot (`legacy-d244248`) and cleanup log
6. [CHANGELOG.md](CHANGELOG.md) — release history (`v0.0.9-pre Alpha`)

## Non-Negotiable Rules
- License: `GPL-3.0-or-later` ([LICENSE](LICENSE)); zero `.pdf` outside `docs/public-examples/`.
- Planar geometry: signed `i64` nanometers (`1 mm = 1_000_000 nm`), angles `i32` millidegrees, entity IDs UUIDv7; never float geometry in SQLite/JSONL.
- Human locks: declare `_tx_actor_ctx`; never mutate `locked = 1` (`KERNEL_LOCK_VIOLATION` / HTTP `423`). Unauthenticated `--actor human` flags are banned.
- Single-writer spine: `broker.py` + `propagator.py` + multiplexed `/ws/session` + stateless MCP `2026-07-28` (`mcp_protocol_2026.py`). Zero deprecated `SEP-2577` (`sampling/createMessage`, `roots/list`, `logging/setLevel`).
- Domain skills: `24` skills under `.agents/skills/` (`18 ee-*`, `6 vd-*`); validate via `python scripts/validate-skills.py`. Unsigned digests never elevate to `TIER_0`.
- Physical status: keep `NOT_FABRICATED_0_OF_3` in [docs/CLAIMS_REGISTER.md](docs/CLAIMS_REGISTER.md) without bench reports.
- Cross-OS Tier-1 target: **Windows (`x64`), Linux (`x86_64`/`arm64`), and macOS (`arm64`/`x86_64`)** — zero hardcoded drive letters, `.exe`-only assumptions, or CUDA-only local LLM assumptions (Metal on macOS, Vulkan/ROCm on Win/Linux AMD).
- Deterministic gate: run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1` (Linux/macOS: `pwsh -NoProfile -File scripts/verify.ps1`) before claiming done; sign commits with `git commit -s`.
