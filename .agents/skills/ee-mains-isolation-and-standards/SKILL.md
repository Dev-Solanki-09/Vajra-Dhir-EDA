---
name: ee-mains-isolation-and-standards
description: Evaluate AC mains clearance, CTI surface creepage around milled slots, tropical BIS/IS 264Vrms margins, and IEC 62368-1 / IEC 60664-1 / IPC-2221B compliance with explicit clause citations.
license: Apache-2.0
---

# EE Mains Isolation, Creepage & Standards Verification

Use this skill whenever a design carries high DC bus (`> 48 V`), AC mains (`110–264 VAC`), POE isolation, or galvanic barriers.

## Deterministic Workflow

1. **Determine Insulation Class & Environment:**
   - Identify functional vs basic vs supplementary vs reinforced insulation barrier (`IEC 62368-1 Clause 5.4`).
   - Identify Pollution Degree (`PD1` sealed, `PD2` clean office/home, `PD3` industrial/dust), PCB CTI Material Group (`I >= 600V`, `II`, `IIIa`, `IIIb < 175V`), and max operating altitude (`<= 2000m` default or `> 2000m` derating multiplier per Table 16).
   - For India / tropical mains (`BIS_IS_13252`), verify at `264 VAC` continuous (`+10%` of `240 VAC`) and `PD >= 2`.
2. **Compute Air Clearance & 2D Slot-Routed Surface Creepage:**
   - Call `/api/v1/ee/standards/isolation` or `standards_engine.evaluate_isolation_compliance(...)`.
   - Confirm milled board slots actually exceed minimum effective slot width (`>= 1.0 mm` for `PD2`, `>= 1.5 mm` for `PD3`); narrower slots are ignored by IEC 60664-1 and do NOT increase surface creepage.
3. **Never Claim Pass Without Clause Citation:**
   - Attach exact standard clause, required `mm`, measured `mm`, and `MATHEMATICALLY_PROVEN` or `FAILED` epistemic class to the signoff artifact.
