# EXECUTION_DRIVER_v0.0.9.md — Canonical Autonomous Execution Driver

> Copy-paste this loop into any fresh session to execute `v0.0.9` with zero drift.

```text
================================================================================
VAJRA-DHĪR EDA — v0.0.9 CANONICAL EXECUTION DRIVER (ZERO-DRIFT STATE MACHINE)
================================================================================
AUTHORITY:
Read `ARCHITECTURE_LOCK.md` and `docs/superpowers/plans/2026-12-20-master-plan-v0.0.9.md` ONLY.
Ignore all files in `.archive/plans-v1-to-v5/`. NEVER touch `projects/` or untracked personal files.

LOOP (STRICTLY ONE ATOMIC TASK PER SESSION):
1. BOOT & RESUME:
   - Read `ARCHITECTURE_LOCK.md`, `PROGRESS.md`, `.vd-cache/v5_execution_ledger.json`.
   - Run `git status --short` and `git log -n 5 --oneline`.
   - Select the FIRST Task in `docs/superpowers/plans/2026-12-20-master-plan-v0.0.9.md` whose ledger status != "DONE".
   - If any `PROVISIONAL_DEFAULT` in `ARCHITECTURE_LOCK.md` affects the current Task
     and is still marked PROVISIONAL, confirm or pause before breaking a locked boundary.

2. EXECUTE ONE ATOMIC TASK (STRICT TDD):
   - Read every target file on disk before editing (zero assumptions).
   - Write failing positive + negative/poison tests FIRST (confirm RED).
   - NEVER modify files inside `tests/frozen-oracle/` while fixing implementation bugs.
   - Implement the Task completely (zero stubs, zero mocked `passed=True`, zero
     duplicate pure-Python geometry mirrors, zero deprecated MCP Sampling/Roots/Logging).
   - Enforce dual parity (Human GUI + `cli-anything-*` + MCP + `SKILL.md`) for Phase >= 4.
   - Enforce **Windows + Linux + macOS** portability (zero hardcoded `C:\`/`D:\` or `.exe`-only assumptions; cross-OS POSIX/Win32 paths, `pwsh`-compatible scripts, Metal/Vulkan/ROCm/CUDA local LLM hints).
   - Run Task Exit Gate + `pwsh/powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1`.
   - Verify clean `git status --short` (0 leaks from `.vd-cache/`, `third_party/`, `projects/`).
   - Update `PROGRESS.md` and `.vd-cache/v5_execution_ledger.json` ("DONE" + commit SHA).
   - Commit atomically: `git commit -s -m "<type>(<scope>): <task id & summary>"`.
   - NEVER run `git push` without explicit human approval.

3. CLEAN HANDOFF (AFTER EVERY COMMITTED TASK):
   Print verbatim:
   (a) Task ID completed + Commit SHA
   (b) Exact verification commands, test counts, and exit codes
   (c) Exact next PENDING Task ID and any missing local binary blockers
   Then STOP so the next fresh session starts with clean context.
```
