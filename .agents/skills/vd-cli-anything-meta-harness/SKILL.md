---
name: vd-cli-anything-meta-harness
description: Convert integrated third-party EDA tools into agent-native PEP-420 CLI-Anything harnesses while keeping human workflows synchronized through vd-daemon.
---

# CLI-Anything Meta-Harness (`vd-cli-anything-meta-harness`)

Use this skill when converting or invoking `packages/vd-cli-anything/` harnesses via `vd harness list|run|skill|convert|materialize`.

## 7-Phase Converter Contract
1. **ANALYZE** target tool entry in `third_party/MANIFEST.lock.json` (exclude `CLI-Anything` itself).
2. **DESIGN** deterministic Click + `prompt_toolkit` command tree with `--json`, `--dry-run`, `--base-rev`, and `--preview-png`.
3. **IMPLEMENT** PEP-420 namespace package under `cli_anything.<tool>` (NO `cli_anything/__init__.py`, NO `argparse`, NO `sys.meta_path` hooks).
4. **PLAN TESTS** covering offline/non-TTY JSON output, lock safety, and backend integration.
5. **WRITE TESTS** asserting real backend behavior (never mock-only passes).
6. **VERIFY** with `CLI_ANYTHING_FORCE_INSTALLED=1 pytest packages/vd-cli-anything/ -v`.
7. **INSTALL** generated `SKILL.md` and honest metadata tags (`harness_tier: "bespoke"` / `backend_integrated: true` vs `"scaffold"` / `false`).

## Guardrails
- Never bypass `423 KERNEL_LOCK_VIOLATION` via unauthenticated `--actor human` flags or env vars.
- When `127.0.0.1:41900` daemon is live, route commits exclusively through the daemon single-writer API to prevent split-brain propagation.
- Validate loopback URLs strictly (`http://` scheme, loopback hostname, zero userinfo credentials).
