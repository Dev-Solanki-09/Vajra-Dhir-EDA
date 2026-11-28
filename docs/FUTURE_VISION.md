# Future Vision — Vajra-Dhīr EDA Roadmap

This document tracks long-horizon research and post-Milestone-1 goals that are **not** claimed as production-ready in `v0.0.5`. For the honest, verifiable breakdown of what works today, see [capabilities.json](../capabilities.json) and the README support table.

## Planned Evolution

1. **Physically Fabricated Hardware Validation (`3/3` Bench Signoff):**
   - Fabricate, assemble, and bench-test the three reference boards (USB-C PD Buck + MCU, ESP32-S3 Sensor/RF Node, and RP2040 CAN Controller) with oscilloscope captures compared directly against ngspice predictions (`Sim-to-Real` closed-loop calibration).
2. **Native Desktop Bundles (`apps/tauri-shell`):**
   - Publish signed Windows MSI/NSIS, macOS DMG, and Linux AppImage/DEB installers once CI releases bundle native webviews cleanly with bundled offline Python/ngspice runtimes.
3. **Zero-Egress EM & Thermal Field Solvers:**
   - Wire headless isolated workers for full-wave RF SI/PI extraction (`openEMS`, `Palace`), finite-element PCB thermal maps (`Gmsh` + `ElmerFEM`), and mechanical enclosure collision checks (`CadQuery`).
4. **Full Silicon Co-Design Packs:**
   - End-to-end mixed-signal IC + package substrate + PCB co-design using open PDKs and LibreLane / OpenROAD external workflows.
5. **Hardware-in-the-Loop (HIL) Bench Automation:**
   - Automated PyVISA / Saleae / logic-analyzer bring-up test plans generated directly from verified project constraints and executed after assembly.
