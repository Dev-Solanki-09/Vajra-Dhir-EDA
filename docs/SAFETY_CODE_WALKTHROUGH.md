# Safety Code Walkthrough & Audit Map

Every security-critical and signoff-critical module in Vajra-Dhir EDA is intentionally small (<300 LOC), macro-free, typed, and inspectable without hidden fallbacks or swallowed exceptions.

## Core Safety Modules

| Module | LOC Limit | Purpose | Key Invariants |
| :--- | :--- | :--- | :--- |
| [packages/hw-ir/src/store.rs](../packages/hw-ir/src/store.rs) | Core IR | SQLite store & `_tx_actor_ctx` lock enforcement | `connection_mut` is crate-private; `open*` initializes `('readonly_untrusted', 0)`; RAII `reset_actor_context()` restores `('readonly_untrusted', 0)` after every transaction. |
| [packages/hw-ir/schema/001_init.sql](../packages/hw-ir/schema/001_init.sql) & [002_manual_perfection.sql](../packages/hw-ir/schema/002_manual_perfection.sql) | Schema | Fail-closed SQLite triggers | Components, traces, vias, nets, `drc_waivers`, and `layout_rooms` triggers reject non-override mutations to `locked = 1` with `KERNEL_LOCK_VIOLATION`. |
| [packages/vd-daemon/src/db_queries.py](../packages/vd-daemon/src/db_queries.py) | <300 LOC | Schema-locked SQL query repository | Verifies required tables/columns (`assert_core_schema`); raises `InternalSchemaError("VD_INTERNAL_SCHEMA_ERROR")` rather than catching errors and emitting false greens; auto-invalidates `drc_waivers` when board geometry hash changes. |
| [packages/vd-daemon/src/evidence.py](../packages/vd-daemon/src/evidence.py) | <300 LOC | Epistemic truth engine | Enforces `UNKNOWN != PASS` (`EPISTEMIC_INVARIANT_VIOLATION` if `UNKNOWN` attempts `PASS`); distinguishes `MATHEMATICALLY_PROVEN`, `NUMERICALLY_SIMULATED`, `EMPIRICALLY_MEASURED`, `MANUFACTURER_SPECIFIED`, `INFERRED`, `UNKNOWN`, and `FAILED`. |
| [packages/vd-daemon/src/independent_auditor.py](../packages/vd-daemon/src/independent_auditor.py) | <300 LOC | Separate-process verifier | Snapshots SQLite (`sqlite3.Connection.backup`), spawns a clean child Python process opening `?mode=ro`, checks locks, `_tx_actor_ctx`, unknown ratings, stale waivers, and returns independent `veto` + `pid`. |
| [packages/vd-daemon/src/approval_ledger.py](../packages/vd-daemon/src/approval_ledger.py) | <300 LOC | Revision-bound approval ledger | Persists approvals in SQLite `revision_approvals` and appends hash-chained events to `audit_ledger.jsonl`; rejects expired tokens and `TOCTOU_REVISION_DRIFT` when `rev_id` advances. |
| [packages/vd-daemon/src/artifact_graph.py](../packages/vd-daemon/src/artifact_graph.py) | <300 LOC | Artifact freshness DAG | Tracks `artifact_dependencies` and invalidates downstream `spice`, `drc`, `gerber`, `approval` records (`STALE_INVALIDATED`) whenever upstream schematic, PCB, or KG digests change. |
| [packages/vd-daemon/src/process_sandbox.py](../packages/vd-daemon/src/process_sandbox.py) | <150 LOC | Subprocess isolation wrapper | Strips secret/token environment variables and isolates working directories for child tool invocations. |
| [packages/vd-daemon/src/agent/vault.py](../packages/vd-daemon/src/agent/vault.py) | <200 LOC | BYOK encrypted secret vault | Uses OS Keychain first or `AES-256-GCM` (`cryptography`) with per-secret random salt + `scrypt(N=16384, r=8, p=1)` from explicit passphrase; raises `VAULT_PASSPHRASE_REQUIRED` if neither is available. |

## Route & Worker Enforcement

1. **EE Audit & Waivers ([ee_audit_routes.py](../packages/vd-daemon/src/ee_audit_routes.py)):** Missing component ratings or unmodeled SMPS/trace inputs produce explicit `UNKNOWN` `EvidenceRecord` entries instead of fabricated passing defaults. Schema errors return HTTP `500 FAILED_INTERNAL`.
2. **Router Lock & Candidate Gating ([router_worker.py](../packages/vd-daemon/src/router_worker.py)):** Deletes silent geometric fallbacks (`ROUTER_UNAVAILABLE` if native router fails), snapshots SHA-256 digests of locked traces and vias before routing, checks DRC before promoting candidate PCBs, and aborts on `COPPER_LOCK_VIOLATION`.
3. **Daemon HTTP/WebSocket & PTY/FS ([daemon.py](../packages/vd-daemon/src/daemon.py), [fs_pty_routes.py](../packages/vd-daemon/src/fs_pty_routes.py)):** Query `?token=` is restricted strictly to initial `/` browser load (`302` redirect sets `HttpOnly; SameSite=Strict` `vd_session` cookie and strips token from URL); API calls require cookie, `Authorization: Bearer`, or `X-VD-Token`; `/api/v1/pty/session` and `/ws/pty` return `403 PTY_DISABLED_BY_DEFAULT` unless `VD_ENABLE_PTY=1`; `@file:` and `/api/v1/fs/*` enforce canonical symlink-safe containment.
