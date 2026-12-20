---
name: vd-part-selector-vault
description: Select, derate, and verify components from the offline DuckDB PartVault with multi-currency INR/USD/EUR pricing, lifecycle status, and IPC-7351B checks.
---

# Part Selector Vault (`vd-part-selector-vault`)

Use this skill when selecting or swapping BOM components using `packages/part-vault/` (`256 MB` read-only DuckDB vault) and `BomTradeoffPickerApp`.

## Workflow
1. Query `part-vault` by electrical constraints (voltage rating, current, tolerance, package, temperature range) and preferred EMS feeder tier (Basic vs Extended).
2. Apply derating checks:
   - MLCC DC-bias effective capacitance (X5R/X7R vs C0G)
   - Resistor pulse and steady-state power margin
   - TVS clamping voltage vs protected IC `V_abs_max`
3. Verify KiCad footprint parity (IPC-7351B pad gaps, THT drill clearances, pin-count match) and check lifecycle/errata flags.
4. Present multi-currency (`INR`/`USD`/`EUR`) alternate MPNs via `ui://vajra/bom-tradeoff-picker` or `ui://vajra/tradeoff-matrix`.

## Guardrails
- Treat `part-vault` DuckDB as strictly read-only at runtime; rebuilds must use atomic `.tmp` swap via `PartVaultBuilder`.
- Preserve `locked = 1` human-pinned MPNs; emit `KERNEL_LOCK_VIOLATION` (`423`) proposals as Violet Ghost diffs instead of mutating directly.
- Never fetch live vendor APIs under `enforce_airgap()`.
