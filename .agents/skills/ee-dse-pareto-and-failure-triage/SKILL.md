---
name: ee-dse-pareto-and-failure-triage
description: Execute Pareto multi-objective design space exploration (cost, efficiency, thermal rise, BOM risk), DFMEA/MTBF estimation, differential root-cause hardware failure debugging with falsification tests, and Sim-to-Real scope calibration.
license: Apache-2.0
---

# Design Space Exploration, DFMEA, Failure Debugging & Sim-to-Real Calibration

Use this skill for architectural tradeoff analysis, pre-signoff reliability scoring, and bench failure root-cause triage.

## Deterministic Workflow

1. **Structured Decomposition Before Part Picking:**
   - Run `/api/v1/agent/decompose` to extract explicit power rails, subsystems, serial interfaces, and missing `open_unknowns`. Never silently invent current budgets or ambient limits.
2. **Non-Dominated Pareto Tradeoffs:**
   - Call `/api/v1/agent/dse-pareto` to compare topology/BOM candidates objectively across BOM cost (`USD`), efficiency (`%`), steady-state thermal rise (`degC`), and sourcing risk. Never collapse Pareto frontiers into one hidden score without showing tradeoffs.
3. **DFMEA & Empirical MTBF (Epistemic Transparency):**
   - Run `/api/v1/agent/dfmea-mtbf` for RPN tables and MIL-HDBK-217F parts-count MTBF estimates; label MTBF strictly `INFERRED` (empirical estimate, not field measurement).
4. **Root-Cause Hypothesis Ranking & Sim-to-Real Calibration:**
   - On bench malfunctions, invoke `/api/v1/agent/debug-failure` to generate ranked failure hypotheses with concrete bench falsification tests (`expected_if_true` vs `expected_if_false`).
   - Once oscilloscope/DMM CSV samples exist, call `/api/v1/agent/sim-to-real` to quantify `dc_error_pct`, `ripple_delta_mv_pp`, and unmodeled capacitor ESR (`EMPIRICALLY_MEASURED`).
