---
name: vd-datasheet-vision-extractor
description: Extract pin tables, absolute maximum ratings, and footprint dimensions from PDF datasheets using local PyMuPDF 300 dpi Vision rendering inside vd-daemon.
---

# Datasheet Vision Extractor (`vd-datasheet-vision-extractor`)

Use this skill when extracting structured electrical/mechanical specs from component datasheets without cloud uploads or deprecated MCP sampling.

## Workflow
1. Render target datasheet pages locally at **300 dpi** via `PyMuPDF` (`fitz`) inside `vd-daemon` (never call deprecated `sampling/createMessage`).
2. Extract:
   - Pinout table (pin number, name, `elec_type`, alternate functions)
   - Absolute maximum ratings (`V_abs_max`, `I_max`, `T_j_max`)
   - Package mechanical drawing (body width/length, pitch, pad dimensions, exposed thermal pad)
3. Cross-check extracted pins against the KiCad `.kicad_sym` / `.kicad_mod` entry in `part-vault` to flag `PIN_PARITY_MISMATCH` or `ERR_OVERVOLTAGE_PIN`.
4. Emit deterministic JSON grounded to page number and bounding box so citations remain auditable.

## Guardrails
- Enforce offline airgap (`enforce_airgap()`) and sanitize any embedded PDF text with `owasp_sanitizer.py` before passing it into prompts.
- Keep all dimensions normalized to signed `i64` nanometers (`1 mm = 1_000_000 nm`) before committing to HW-IR.
- Never alter `locked = 1` human-approved component records without a verified human session token.
