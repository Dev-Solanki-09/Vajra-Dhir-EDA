# Security Policy

## Scope
Security reports cover `packages/wasm-sandbox`, `packages/hw-dlp`, `packages/hw-ir`, `crates/vd-hw-ir`, `packages/mcp-gateway`, `packages/vd-daemon`, `services/vd-host`, `narad/`, CSP boundaries in `apps/workstation` and `apps/desktop`, and release automation under `.github/workflows/`.

## Reporting a Vulnerability
Please report vulnerabilities privately using **GitHub Private Vulnerability Reporting** under the Security tab of `Dev-Solanki-09/Vajra-Dhir-EDA`.
Do not open public issues for sensitive security defects.

- **Initial Response:** Within 48 hours.
- **Triage:** Within 7 days.
- **Coordinated Disclosure SLA:** 90 days.

## NDA Airgap & Local Isolation Guarantees
- Local daemons (`vd-daemon`, stateless MCP `2026-07-28` HTTP bridge, workstation preview) bind strictly to `127.0.0.1` / UDS / Named Pipe with explicit port-pinned Origin/Host checks.
- In `NDA_AIRGAPPED` mode, `packages/hw-dlp` and `services/vd-host/privacy_router.py` hard-block outbound redirects to external LLM or cloud providers (`EGRESS_BLOCKED_NDA`) before recording spend.
- Role-based capability headers (`X-VD-Agent-Role`) are enforced fail-closed on HTTP `/mcp` `tools/call` (`AGENT_CAPABILITY_DENIED` / HTTP `403`).
- Ring 2 external workers execute under `network_mode: "none"` (`WorkerContract` v1) with SHA-256 pinned image digests.
- All GitHub Actions are pinned to 40-character commit SHAs verified by `scripts/check-actions-lock.mjs`.

## Security Floor Requirements
- `wasmtime >= 51.0.0` (`CVE-2026-115889` mitigated)
- `react >= 19.3.1` (`CVE-2026-126187` mitigated)
- `inventree >= 1.8.0` (`CVE-2026-161174` mitigated)
- `node >= 24.0.0` (CI runs `26.13.1` LTS)
- `typescript == 7.0.2`
- `rust == 1.100.0` with a 72-hour publish cooldown (`.cargo/config.toml`)
- `python >= 3.14, < 3.15` (`uv.lock`)
