# Architecture Decision Record 0002 — Unmodified `hermes-agent` Wrapper (`NARAD`)

- **Status:** Accepted
- **Date:** 2026-12-31
- **Context:** Maintaining a forked AI agent framework creates severe merge debt and breaks upstream security/model updates.
- **Decision:** Wrap unmodified `NousResearch/hermes-agent v1.1.2` (`d8778557d325`, MIT) inside an isolated environment (`.vajra/engines/narad-venv/`) with `HERMES_HOME=~/.vajra/narad/`, exposing `NARAD Agent` via `narad/` CLI, ACP, stateless MCP `2026-07-28`, and darkroom Tauri UI skins (`webapp.enabled: false`).
- **Consequences:** Zero fork maintenance debt; upstream bumps are reviewed pin updates while user `~/.hermes/` remains untouched.
