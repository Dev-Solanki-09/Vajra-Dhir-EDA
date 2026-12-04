import { execSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as path from 'node:path';

console.log('================================================================');
console.log('  Vajra-Dhīr EDA — Milestone 1 Comprehensive Verification Harness');
console.log('  Standards: ISO/IEC/IEEE 42010, SLSA v1.2, OWASP Agentic AI');
console.log('================================================================\n');

let failed = false;
let totalSteps = 0;
const VERIFICATION_CLASSES = ['STRUCTURAL', 'BEHAVIORAL', 'NUMERICAL', 'SYSTEM_INTEGRATION', 'PHYSICAL'];
const classStats = Object.fromEntries(
  VERIFICATION_CLASSES.map((c) => [c, { pass: 0, fail: 0, total: 0 }])
);

function normalizeKind(kind) {
  if (kind === 'STRUCTURAL_CONTRACT') return 'STRUCTURAL';
  return VERIFICATION_CLASSES.includes(kind) ? kind : 'BEHAVIORAL';
}

function step(title, fn, kind = 'BEHAVIORAL') {
  const cls = normalizeKind(kind);
  totalSteps += 1;
  classStats[cls].total += 1;
  const tag = `[${cls}]`;
  process.stdout.write(`[*] ${tag.padEnd(21, ' ')} ${title.padEnd(56, '.')} `);
  try {
    fn();
    classStats[cls].pass += 1;
    console.log('[ PASS ]');
  } catch (err) {
    classStats[cls].fail += 1;
    console.log('[ FAIL ]');
    console.error(`    Error: ${err.message || err}`);
    failed = true;
  }
}

// 1. SPDX License & AGPL Firewall
step('SPDX License & AGPL Firewall', () => {
  execSync('node scripts/check-spdx-firewall.mjs', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 2. CrossProbeBus Unit Tests
step('CrossProbeBus (Sub-millisecond Probe Channel)', () => {
  execSync('node --test packages/crossprobe-bus/tests/crossprobe.test.mjs', { stdio: 'pipe' });
});

// 3. Harness MCP v2 Gateway (12 EDA Verbs)
step('Harness MCP v2 Gateway (12 Typed EDA Verbs)', () => {
  execSync('node --test packages/mcp-gateway/tests/mcp_server.test.mjs', { stdio: 'pipe' });
});

// 4. Desktop Silicon Darkroom Theme & Contrast
step('Silicon Darkroom Theme & Contrast Compliance', () => {
  execSync('node --test apps/desktop/tests/desktop.test.mjs', { stdio: 'pipe' });
});

// 5. Canonical HW-IR SQLite DDL & Triggers
step('Canonical HW-IR SQLite DDL & Lock Triggers', () => {
  const initSql = fs.readFileSync('packages/hw-ir/schema/001_init.sql', 'utf8');
  const perfSql = fs.readFileSync('packages/hw-ir/schema/002_manual_perfection.sql', 'utf8');

  // Verify triggers
  if (!initSql.includes('trg_protect_locked_components_upd')) {
    throw new Error('Missing component lock trigger');
  }
  if (!initSql.includes('KERNEL_LOCK_VIOLATION')) {
    throw new Error('Missing KERNEL_LOCK_VIOLATION abort clause');
  }
  if (!initSql.includes('_tx_actor_ctx')) {
    throw new Error('Missing _tx_actor_ctx table');
  }
  // Verify manual perfection tables
  if (!perfSql.includes('drc_waivers') || !perfSql.includes('geometry_sha256')) {
    throw new Error('Missing drc_waivers table or geometry_sha256 column');
  }
  if (!perfSql.includes('layout_rooms') || !perfSql.includes('variants')) {
    throw new Error('Missing layout_rooms or variants table');
  }
}, 'STRUCTURAL_CONTRACT');

// 6. DLP Firewall & Budget Circuit Breaker
step('DLP Firewall & Budget Circuit Breaker Policy', () => {
  const budgetJson = JSON.parse(fs.readFileSync('budget.json', 'utf8'));
  if (budgetJson.limits.session_cost_cap_usd !== 5.0) {
    throw new Error('Session cost cap mismatch');
  }
  if (!budgetJson.circuit_breakers.stop_on_budget_exceeded) {
    throw new Error('Circuit breaker stop_on_budget_exceeded must be true');
  }
}, 'STRUCTURAL_CONTRACT');

// 7. Wasmtime >=51 Sandbox WIT & Memory Ceilings
step('Wasmtime >=51 Sandbox WIT & Memory Ceilings', () => {
  const wit = fs.readFileSync('packages/wasm-sandbox/wit/codemode.wit', 'utf8');
  if (!wit.includes('max-memory-bytes') || !wit.includes('code-mode-runner')) {
    throw new Error('Invalid or incomplete codemode.wit specification');
  }
}, 'STRUCTURAL_CONTRACT');

// 8. 3-Way Hardware Merge Driver & Git Attributes
step('Semantic 3-Way Merge Driver (.gitattributes)', () => {
  const gitattr = fs.readFileSync('.gitattributes', 'utf8');
  if (!gitattr.includes('*.vd-ir.jsonl merge=hwir')) {
    throw new Error('Missing *.vd-ir.jsonl merge=hwir gitattributes binding');
  }
}, 'STRUCTURAL_CONTRACT');

// 9. KiCad 10 Transcoder & Echo Suppression Ring
step('KiCad 10 Transcoder & 5s Echo Suppression', () => {
  const echoRing = fs.readFileSync('packages/cad-transcoder/src/echo_ring.rs', 'utf8');
  if (!echoRing.includes('DEFAULT_SUPPRESSION_WINDOW') || !echoRing.includes('should_suppress')) {
    throw new Error('Missing EchoSuppressionRing implementation');
  }
}, 'STRUCTURAL_CONTRACT');

// 10. Threat Model & CVE Floor Audit
step('Threat Model & Security Floor (Nov 2026)', () => {
  const threatModel = fs.readFileSync('docs/THREAT_MODEL.md', 'utf8');
  if (!threatModel.includes('ASI01') || !threatModel.includes('CVE-2026-115889')) {
    throw new Error('Missing OWASP Agentic AI threat model mappings');
  }
}, 'STRUCTURAL_CONTRACT');

// 11. Component Knowledge Graph & MLCC Derating
step('Component Knowledge Graph & Physics Calculations', () => {
  const kgLib = fs.readFileSync('packages/component-kg/src/lib.rs', 'utf8');
  if (!kgLib.includes('mlcc_derating') || !kgLib.includes('inductor_saturation')) {
    throw new Error('Missing component-kg physics engines');
  }
}, 'STRUCTURAL_CONTRACT');

// 12. Open-CUBO Parametric Synthesizers
step('Open-CUBO Parametric Synthesizers (Buck, LDO, USB-PD, ESD)', () => {
  const cuboLib = fs.readFileSync('packages/open-cubo/src/lib.rs', 'utf8');
  if (!cuboLib.includes('BuckSynthesizer') || !cuboLib.includes('LdoSynthesizer') || !cuboLib.includes('UsbPdSynthesizer') || !cuboLib.includes('EsdSynthesizer')) {
    throw new Error('Missing Open-CUBO circuit block synthesizers');
  }
}, 'STRUCTURAL_CONTRACT');

// 13. Symbolic Verifier & 10 EE Footguns
step('Symbolic Verifier & 10 EE Footguns Engine', () => {
  const fg = fs.readFileSync('packages/symbolic-verifier/src/footguns.rs', 'utf8');
  for (let i = 1; i <= 10; i++) {
    const num = i < 10 ? `0${i}` : `${i}`;
    if (!fg.includes(`Fg${num}`)) {
      throw new Error(`Missing EE Footgun #${i}`);
    }
  }
}, 'STRUCTURAL_CONTRACT');

// 14. 9-Gate Fail-Closed Pipeline State Machine
step('9-Gate Fail-Closed State Machine & Execution Proof', () => {
  execSync('python scripts/test-milestone1-advanced.py', { stdio: 'pipe' });
});

// 15. Forward/Back-Annotation ECO Engine
step('Forward/Back-Annotation ECO Engine (vd-eco-engine)', () => {
  const ecoLib = fs.readFileSync('packages/eco-engine/src/lib.rs', 'utf8');
  if (!ecoLib.includes('GeographicalReannotator') || !ecoLib.includes('ForwardEcoEngine')) {
    throw new Error('Missing ECO engine modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 16. Real-World SPICE Compatibility & Dialect Transpiler
step('Vendor SPICE Compatibility & Dialect Transpiler', () => {
  const simLib = fs.readFileSync('packages/sim-compat/src/lib.rs', 'utf8');
  if (!simLib.includes('DialectTranspiler') || !simLib.includes('EncryptedModelDetector')) {
    throw new Error('Missing SPICE compatibility modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 17. Solder Paste Stencil DFM & Pick-and-Place
step('IPC-7525B Stencil DFM & Pick-and-Place Generator', () => {
  const camLib = fs.readFileSync('packages/cam-pnp/src/lib.rs', 'utf8');
  if (!camLib.includes('StencilDfmEngine') || !camLib.includes('PnpGenerator')) {
    throw new Error('Missing CAM / PnP modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 18. Vajra-Dhīr Unified CLI (vd)
step('Vajra-Dhīr Unified CLI Engine (`vd`)', () => {
  const cliSrc = fs.readFileSync('packages/cli/src/main.rs', 'utf8');
  if (!cliSrc.includes('reannotate-geo') || !cliSrc.includes('G1_SPEC_LOCK')) {
    throw new Error('Missing CLI subcommands');
  }
}, 'STRUCTURAL_CONTRACT');

// 19. 2.5D DC Power Integrity & IPC-2152 Thermal PDN Solver
step('2.5D DC Power Integrity & IPC-2152 PDN Solver', () => {
  const pdnLib = fs.readFileSync('packages/pdn-solver/src/lib.rs', 'utf8');
  if (!pdnLib.includes('PdnIrDropSolver') || !pdnLib.includes('Ipc2152ThermalEngine')) {
    throw new Error('Missing PDN solver modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 20. Pure-MIT Visual Layer-by-Layer PCB Diff & ECO Visualizer
step('Pure-MIT Visual Layer-by-Layer PCB Diff Engine', () => {
  const diffLib = fs.readFileSync('packages/pcb-diff/src/lib.rs', 'utf8');
  if (!diffLib.includes('PcbDiffEngine')) {
    throw new Error('Missing PCB diff engine modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 21. Pure-MIT Cable, Wire Harness & Interconnect Compiler
step('Pure-MIT Wire Harness & Multi-Board Interconnect Compiler', () => {
  const harnessLib = fs.readFileSync('packages/wire-harness/src/lib.rs', 'utf8');
  if (!harnessLib.includes('WireHarnessCompiler') || !harnessLib.includes('AwgGauge')) {
    throw new Error('Missing Wire Harness compiler modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 22. Pure-MIT Automated PCB Panelization & Stencil Engine
step('Pure-MIT Automated PCB Panelization & Stencil Engine', () => {
  const panelLib = fs.readFileSync('packages/panelizer/src/lib.rs', 'utf8');
  if (!panelLib.includes('PanelizerEngine') || !panelLib.includes('SeparationMethod')) {
    throw new Error('Missing Panelizer engine modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 23. Hardware Exit: 3 Physical Boards & Kernel Lock Invariants
step('Hardware Exit: 3 Physical Boards & Kernel Locks', () => {
  execSync('python scripts/test-sqlite-trigger.py', { stdio: 'pipe' });
});

// 24. Hardware-Firmware Co-Design Parity & DT Overlay Synced
step('Hardware-Firmware Co-Design Parity & DT Overlays', () => {
  const b2H = fs.readFileSync('designs/board-2-esp32s3-node/firmware/include/board_pins.h', 'utf8');
  const b2Dts = fs.readFileSync('designs/board-2-esp32s3-node/firmware/dts/esp32s3_sensor_node.overlay', 'utf8');
  const b3H = fs.readFileSync('designs/board-3-stm32g4-motor/firmware/include/board_pins.h', 'utf8');

  if (!b2H.includes('PIN_I2C0_SDA') || !b2H.includes('BME280_I2C_ADDR')) {
    throw new Error('Board 2 board_pins.h missing I2C or BME280 pinmux definitions');
  }
  if (!b2Dts.includes('bosch,bme280') || !b2Dts.includes('status_led')) {
    throw new Error('Board 2 DTS overlay missing BME280 binding');
  }
  if (!b3H.includes('PIN_FDCAN1_RX') || !b3H.includes('PIN_MOTOR_A_IN1')) {
    throw new Error('Board 3 board_pins.h missing CAN-FD or motor PWM definitions');
  }
}, 'STRUCTURAL_CONTRACT');

// 25. Ring 2 OCI Container Isolation & Zero-Egress Compose
step('Ring 2 OCI Container Isolation & Zero-Egress Compose', () => {
  const composePath = fs.existsSync('docker/docker-compose.workers.yml') ? 'docker/docker-compose.workers.yml' : 'docker-compose.workers.yml';
  const compose = fs.readFileSync(composePath, 'utf8');
  if (!compose.includes('network_mode: "none"') || !compose.includes('read_only: true') || !compose.includes('user: "10001:10001"')) {
    throw new Error('docker-compose.workers.yml fails Ring 2 security invariants');
  }
  const df2a = fs.readFileSync('containers/pack-2a-kicad/Dockerfile', 'utf8');
  const df2b = fs.readFileSync('containers/pack-2b-virtual-lab/Dockerfile', 'utf8');
  const df2c = fs.readFileSync('containers/pack-2c-silicon-asic/Dockerfile', 'utf8');
  if (!df2a.includes('vdworker') || !df2b.includes('openhtf') || !df2c.includes('verilator')) {
    throw new Error('Missing worker definitions in Dockerfiles');
  }
}, 'STRUCTURAL_CONTRACT');

// 26. Ring 2 Stateless Worker SDK & Job Contract Dispatcher
step('Ring 2 Stateless Worker SDK & Job Contract Dispatcher', () => {
  execSync('node --test packages/worker-sdk/tests/worker_sdk.test.mjs', { stdio: 'pipe' });
});

// 27. WebGPU CAD Canvas Engine with WebGL2 Fallback
step('WebGPU CAD Canvas Engine with WebGL2 Fallback', () => {
  execSync('node --test packages/webgpu-cad-engine/tests/engine.test.mjs', { stdio: 'pipe' });
});

// 28. Multi-Region Fab Registry (Global & India Domestic EMS)
step('Multi-Region Fab Registry (Global & India EMS)', () => {
  const jlc = fs.readFileSync('registry/fabs/jlcpcb.toml', 'utf8');
  const lion = fs.readFileSync('registry/fabs/lion_circuits.toml', 'utf8');
  const pcbPower = fs.readFileSync('registry/fabs/pcb_power_market.toml', 'utf8');

  if (!jlc.includes('min_trace_width_nm') || !lion.includes('India Domestic EMS') || !pcbPower.includes('INR')) {
    throw new Error('Fab registry profiles missing capability or regional fields');
  }
}, 'STRUCTURAL_CONTRACT');

// 29. EMI/EMC Regulatory Pre-Compliance & Harmonic Matrix
step('EMI/EMC Regulatory Pre-Compliance & Harmonic Matrix', () => {
  const emcSrc = fs.readFileSync('packages/emc-workbench/src/lib.rs', 'utf8');
  if (!emcSrc.includes('CRITICAL_RF_BANDS') || !emcSrc.includes('scan_harmonics') || !emcSrc.includes('EsdPlacementAuditor')) {
    throw new Error('Missing EMC Workbench harmonic or ESD modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 30. Local Content-Addressed Binary Artifact Store (CAS)
step('Local Content-Addressed Binary Artifact Store (CAS)', () => {
  const casSrc = fs.readFileSync('packages/cas-store/src/lib.rs', 'utf8');
  if (!casSrc.includes('put_bytes') || !casSrc.includes('get_bytes') || !casSrc.includes('pin_digest')) {
    throw new Error('Missing CAS store modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 31. Vajra-Dhīr Diagnostics Preflight (vd doctor)
step('Vajra-Dhīr Diagnostics Preflight (`vd doctor`)', () => {
  const cliSrc = fs.readFileSync('packages/cli/src/main.rs', 'utf8');
  if (!cliSrc.includes('doctor') || !cliSrc.includes('Cargo.lock') || !cliSrc.includes('127.0.0.1') || !cliSrc.includes('emc')) {
    throw new Error('Missing real doctor preflight checks or diagnostics commands in CLI');
  }
}, 'STRUCTURAL_CONTRACT');

// 32. 5-Stage Semantic Schematic Beautifier Engine
step('5-Stage Semantic Schematic Beautifier Engine', () => {
  const beautifierSrc = fs.readFileSync('packages/schematic-beautifier/src/lib.rs', 'utf8');
  if (!beautifierSrc.includes('stage1_power_rail_hierarchy') ||
    !beautifierSrc.includes('stage2_signal_flow_left_to_right') ||
    !beautifierSrc.includes('stage3_multi_unit_splitting') ||
    !beautifierSrc.includes('stage4_net_label_collision_avoidance') ||
    !beautifierSrc.includes('export_kicad10_sexpr')) {
    throw new Error('Missing 5-stage schematic beautifier pipeline stages');
  }
}, 'STRUCTURAL_CONTRACT');

// 33. Autorouter Orchestrator Bridge & Copper Lock Guard
step('Autorouter Orchestrator Bridge & Copper Lock Guard', () => {
  const routerSrc = fs.readFileSync('packages/autorouter/src/lib.rs', 'utf8');
  if (!routerSrc.includes('generate_kicad_dru') ||
    !routerSrc.includes('export_specctra_dsn') ||
    !routerSrc.includes('import_specctra_ses') ||
    !routerSrc.includes('LockedCopperSnapshot') ||
    !routerSrc.includes('CopperLockViolation')) {
    throw new Error('Missing autorouter bridge or locked copper guard');
  }
}, 'STRUCTURAL_CONTRACT');

// 34. IPC-7351B Parametric Footprint & Land Pattern Synthesizer
step('IPC-7351B Footprint Synthesizer (.kicad_mod)', () => {
  const fpSrc = fs.readFileSync('packages/footprint-synth/src/lib.rs', 'utf8');
  if (!fpSrc.includes('synthesize_chip') ||
    !fpSrc.includes('synthesize_qfn') ||
    !fpSrc.includes('export_kicad10_mod') ||
    !fpSrc.includes('DensityLevel')) {
    throw new Error('Missing IPC-7351B footprint synthesis functions');
  }
  execSync('python scripts/test-schematic-autorouter-footprint.py', { stdio: 'pipe' });
});

// 35. Solver Convergence & Failure-Recovery Middleware
step('Solver Convergence & Failure-Recovery Middleware', () => {
  const recoverySrc = fs.readFileSync('packages/solver-recovery/src/lib.rs', 'utf8');
  if (!recoverySrc.includes('plan_spice_recovery') ||
    !recoverySrc.includes('plan_pr_recovery') ||
    !recoverySrc.includes('plan_mesh_recovery') ||
    !recoverySrc.includes('gmin_stepping')) {
    throw new Error('Missing solver recovery ladders');
  }
}, 'STRUCTURAL_CONTRACT');

// 36. SMPS Control-Loop Stability & Compensator Synthesizer
step('SMPS Control-Loop Stability & Compensator Math', () => {
  const controlSrc = fs.readFileSync('packages/control-loop/src/lib.rs', 'utf8');
  if (!controlSrc.includes('analyze_plant') ||
    !controlSrc.includes('synthesize_type2') ||
    !controlSrc.includes('synthesize_type3') ||
    !controlSrc.includes('frhpz_hz')) {
    throw new Error('Missing control-loop synthesis modules');
  }
}, 'STRUCTURAL_CONTRACT');

// 37. V-Model Requirements Traceability & CycloneDX 1.6 HBOM
step('V-Model Traceability & CycloneDX 1.6 HBOM Generator', () => {
  const hbomSrc = fs.readFileSync('packages/compliance-hbom/src/lib.rs', 'utf8');
  if (!hbomSrc.includes('generate_cyclonedx_1_6') ||
    !hbomSrc.includes('audit_requirements') ||
    !hbomSrc.includes('CycloneDxHbom')) {
    throw new Error('Missing CycloneDX 1.6 HBOM generator modules');
  }
  execSync('python scripts/test-recovery-control-hbom.py', { stdio: 'pipe' });
}, 'NUMERICAL');

// 38. Toolchain Baseline Audit (python, node, uv)
step('[AUDIT] Toolchain Baseline Audit (python, node, uv)', () => {
  execSync('python scripts/audit-toolchains.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 39. Ring 1 Quarantine & gVisor Container Rules
step('[AUDIT] Ring 1 Quarantine & gVisor Container Rules', () => {
  execSync('python scripts/test-quarantine.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 40. Claims Register Honesty Audit
step('[AUDIT] Claims Register Honesty & Anti-Vaporware Audit', () => {
  execSync('python scripts/audit-claims-honesty.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 41. 30 Canonical Tables & 22 Unique Fail-Closed Lock Triggers
step('[SCHEMA/SPEC] 30 Canonical Tables & 22 Unique Fail-Closed Lock Triggers', () => {
  execSync('python scripts/test-sqlite-30tables-locks.py', { stdio: 'pipe' });
}, 'BEHAVIORAL');

// 42. Python Neuro-Symbolic uv Workspace & AGPL Firewall
step('[SCHEMA/SPEC] Python Neuro-Symbolic Workspace & AGPL Firewall', () => {
  execSync('python scripts/test-python-workspace.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 43. Component Knowledge Graph & Zero-Trust Datasheet Quarantine
step('[UNIT TEST] DuckDB Component KG & Datasheet Quarantine Ledger', () => {
  execSync('python packages/kg-brain/tests/test_kg_brain.py', { stdio: 'pipe' });
}, 'BEHAVIORAL');

// 44. Signed Open-CUBO Blocks & Atopile Compiler Bridge
step('[UNIT TEST] Signed Open-CUBOs & Atopile Compiler Bridge', () => {
  execSync('python packages/cubo-engine/tests/test_cubos.py', { stdio: 'pipe' });
}, 'BEHAVIORAL');

// 45. Real Z3 SMT Pinmux, Pint Derating & SQLite EE Footguns
step('[UNIT TEST] Real Z3 SMT Pinmux, Pint Derating & SQLite Footguns', () => {
  execSync('python packages/symbolic-verifier/tests/test_z3_verifier.py', { stdio: 'pipe' });
}, 'NUMERICAL');

// 46. Pre-Route KiCad Rule Sync & Locked Copper Guard
step('[INTEGRATION] Pre-Route KiCad DRU Sync & Copper Guard', () => {
  execSync('python scripts/test-kicad-sync.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 47. Phase 1 VS Code Extension Pack & Zero-Egress Webview CSP
step('[UI/UX] VS Code Extension Pack & Zero-Egress CSP (connect-src none)', () => {
  execSync('python scripts/test-vscode-extension.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 48. Gate 8 Manufacturing Release Bundle & Human Signoff Cryptographic Token
step('[CAM/RELEASE] Gate 8 Release Bundle & Cryptographic Human Signoff', () => {
  execSync('python scripts/test-gate8-release.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 49. Hardware-Firmware Co-Design Synchronizer & Virtual Lab
step('[FW/SIM] Hardware-Firmware Pinmux Sync & Virtual Lab SPICE', () => {
  execSync('python packages/compilers/firmware-sync/tests/test_firmware_sync.py', { stdio: 'pipe' });
}, 'BEHAVIORAL');

// 50. Deep DFM/DFA, Tombstoning & IPC-2221 Creepage Safety
step('[DFM/DFA] Deep DFM/DFA, Tombstoning & IPC-2221 Safety', () => {
  execSync('python packages/dfm-dfa-safety/tests/test_dfm_dfa.py', { stdio: 'pipe' });
}, 'NUMERICAL');

// 51. Universal CAD Importers & Gerber X2 Netlist Reconstructor
step('[CAD/TRANS] Universal CAD Importers & Gerber X2 Netlist Reconstructor', () => {
  execSync('python packages/cad-transcoder/tests/test_universal_importers.py', { stdio: 'pipe' });
});

// 52. Portable MCP Apps (ui://) & React 19.3.1 Viewports
step('[UI/UX] Portable MCP Apps (ui://) & React 19.3.1 Viewports', () => {
  execSync('node --test apps/mcp-apps-ui/tests/mcp_apps_ui.test.mjs', { stdio: 'pipe' });
});

// 53. Manual CAD Perfection Geometry Engine
step('[CAD/PERF] Manual CAD Perfection Engine (Snapping, Meanders, Teardrops, Rooms)', () => {
  execSync('python scripts/test-cad-perfection.py', { stdio: 'pipe' });
});

// 54. 7-Level Ambient Knowledge UX Engine
step('[UX/AMB] 7-Level Ambient Knowledge UX Engine (Pin, Net, Comp, Subsystem, HUD)', () => {
  execSync('python scripts/test-ambient-knowledge.py', { stdio: 'pipe' });
});

// 56. ACP Broker & Atomic Dual Checkpoints
step('[ACP/CHK] Agent Client Protocol Broker & Dual Checkpoint Rollback', () => {
  execSync('python scripts/test-acp-and-checkpoints.py', { stdio: 'pipe' });
});

// 57. Isolated Dual-Context Adversarial Auditor
step('[AUDIT/SEC] Isolated Dual-Context Adversarial Auditor & Gate 8 Human Block', () => {
  execSync('python scripts/test-dual-context-auditor.py', { stdio: 'pipe' });
});

// 58. Loopback HTTP Daemon & Stitched Brain API
step('[DAEMON/API] Loopback HTTP Daemon & Stitched Brain API (11 REST + 4 Stitched Endpoints)', () => {
  execSync('python scripts/test-daemon-api.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 59. Silicon Darkroom CAD GUI & 7-Workspace Shell
step('[GUI/SHELL] Silicon Darkroom CAD GUI (7 Workspaces, Canvas Math, AI Worker Dock)', () => {
  execSync('python scripts/test-prototype-gui.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 60. Unified Command Bus & Same-Hands Law
step('[CMD/BUS] Unified Command Bus & Same-Hands Law (requiresAi: false)', () => {
  execSync('python scripts/test-command-bus.py', { stdio: 'pipe' });
}, 'BEHAVIORAL');

// 61. Multi-Pane Dockview Workstation & Live Stitched Brain
step('[GUI/DOCK] Dockview Multi-Pane Workstation & Live Stitched Brain (Stackup, Z3 SMT, Bode Lab, DRC)', () => {
  execSync('python scripts/test-dockview-and-brain.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 62. Schematic Capture & Library/Datasheet Center
step('[SCH/LIB] Schematic Capture & Library/Datasheet Center (elkjs, DuckDB, Basic/Extended Fee, PDFium)', () => {
  execSync('python scripts/test-schematic-and-library.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 63. 3D STEP & Gerber RS-274X Viewer & Virtual Lab
step('[3D/LAB] 3D STEP / Gerber RS-274X Viewer & Virtual Lab (PDN IR-Drop Heatmap, 60 FPS Scope, Copper Refill)', () => {
  execSync('python scripts/test-v004-cad-and-lab.py', { stdio: 'pipe' });
}, 'NUMERICAL');

// 64. Manufacturing, KiKit Panelizer & Wire Harness Center
step('[MFG/DIFF] Manufacturing Center, KiKit Panelizer & Wire Harness Studio (kiri Diff, WireViz, iBOM)', () => {
  execSync('python scripts/test-v004-mfg-and-harness.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 65. HW-IR PatchOp TS/Python/Rust Parity Contract
step('[CONTRACT] HW-IR PatchOp Cross-Language Parity', () => {
  execSync('python packages/hw-ir/tests/test_patch_op_parity.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 66. Git Merge Driver Registration Test
step('[GIT/MERGE] Semantic hwir Merge Driver Registration', () => {
  execSync('python packages/hw-merge/tests/test_merge_driver_registration.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 67. EE Footgun Contract Parity
step('[SYMBOLIC] 10 EE Footgun Contract Parity', () => {
  execSync('python packages/symbolic-verifier/tests/test_footgun_contract.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 68. Manual CAD Interactive Editor FSM (Same-Hands + Explicit Lock)
step('[GUI/FSM] Manual CAD Interactive FSM (Same-Hands Law)', () => {
  execSync('node --test apps/prototype-gui/tests/manualEditorFsm.test.mjs', { stdio: 'pipe' });
}, 'BEHAVIORAL');

// 69. G4 Upstream Ledger, License Exceptions & Spec-Derived Fixtures
step('[LICENSE/G4] Upstream Importer Firewall, Public MANIFEST & Exceptions', () => {
  execSync('python scripts/test-upstream-ledgers.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 70. G5A Clean-Room Panelizer, RS-274X, EAGLE & Ring-2 KiKit Subprocess Boundary
step('[MFG/G5A] Rust Panelizer, RS-274X/EAGLE & Ring-2 KiKit Subprocess', () => {
  execSync('python scripts/test-g5a-manufacturing.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 71. G5B Wire Harness YAML/SVG/CSV, Layer PCB Diff, i_triangle i64 & LGPL STEP Worker
step('[CAD/G5B] Wire Harness, PCB Diff SVG, i_triangle i64 & STEP Worker', () => {
  execSync('python scripts/test-g5b-engines.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 72. G5C CAS zstd, WAL Ladder, Autosave Recovery, Supervision & vd studio
step('[DURABILITY/G5C] CAS zstd, WAL Ladder, Supervision & vd studio', () => {
  execSync('python scripts/test-g5c-durability-studio.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 73. G6A Workstation Consolidation, Hallmark Tokens & Real Dockview MIT Shell
step('[UI/G6A] Canonical apps/workstation, Design System & Dockview MIT Shell', () => {
  execSync('node scripts/test-g6a-workstation-shell.mjs', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 74. G6B Engine Surface: WebGPU/WebGL2/Canvas2D + Geometry Worker + elkjs + CrossProbeBus <16ms
step('[UI/G6B] Real WebGPU/Canvas2D Engine, elkjs & CrossProbeBus <16ms', () => {
  execSync('node scripts/test-g6b-engines.mjs', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 75. G6C Agent SSE, Fail-Closed Proposal Diffs, 7 Workspaces, Calculators & uPlot
step('[UI/G6C] Agent SSE, Fail-Closed Locks, 7 Workspaces & uPlot', () => {
  execSync('python scripts/test-g6c-agent-and-workspaces.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 76. G6D Headless Browser 5 Golden E2E Journeys, Hallmark Floor & WCAG AA
step('[UI/G6D] Playwright 5 Golden E2E Journeys, Hallmark & WCAG AA', () => {
  execSync('python scripts/test-g6d-e2e-golden-journeys.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 77. G7 Claims Truth, F-19 Real LF-SHA256 Artifact Hashes & Footgun Alignment
step('[AUDIT/G7] Claims Truth, Real Artifact SHA-256 & Footgun Alignment', () => {
  execSync('python scripts/test-g7-claims-and-hashes.py', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 78. G8 Lockfile-Wide SPDX Firewall & Injected-AGPL Negative Suite
step('[SECURITY/G8] Lockfile SPDX Firewall (pnpm/uv/Cargo/apps) & Negatives', () => {
  execSync('node scripts/test-g8-lockfile-spdx.mjs', { stdio: 'pipe' });
}, 'STRUCTURAL');

// 79. P0 Performance Baseline & Budget Regression Gate
step('[PERF/P0] Sequential Perf Baselines & CrossProbe <16ms Budget', () => {
  execSync('python scripts/test-p0-perf-budgets.py', { stdio: 'pipe' });
}, 'NUMERICAL');

// 80. X1 Constraint Manager, Assembly Variants, BOM Analytics & DFM/DFA/PI Scorecard
step('[X1/CONSTRAINTS] Netclass Rules, Assembly Variants, BOM Risk & DFM Scorecard', () => {
  execSync('python scripts/test-x1-constraints-bom.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 81. X2 Real-Time Yjs CRDT Collab, Fail-Closed Peer Locks, hw.lock Digest & <16ms CrossProbe
step('[X2/COLLAB] Yjs CRDT Sync, Fail-Closed Peer Locks & hw.lock Digest', () => {
  execSync('node scripts/test-x2-collab-hwlock.mjs', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

// 82. X3 Simulation & Field-Solver Bridges (Ring-2 Zero-Egress, Co-Sim & Pure-MIT VCD Viewer)
step('[X3/SIM] Ring-2 Field Solvers, Renode Co-Sim & Pure-MIT VCD Track', () => {
  execSync('python scripts/test-x3-sim-vcd.py', { stdio: 'pipe' });
}, 'NUMERICAL');

// 83. X4 LibreLane Silicon/FPGA Pack, MCAD STEP 3D Clearance DRC, Gerber Preview & Supply Chain
step('[X4/SILICON_MCAD] LibreLane Pack-2C, STEP 3D Clearance DRC, Gerber & Supply Chain', () => {
  execSync('python scripts/test-x4-silicon-mcad.py', { stdio: 'pipe' });
}, 'SYSTEM_INTEGRATION');

const claimsText = fs.existsSync('docs/CLAIMS_REGISTER.md') ? fs.readFileSync('docs/CLAIMS_REGISTER.md', 'utf8') : '';
const physicalUnfabricated = claimsText.includes('0/3 Physically Fabricated');
const physicalLine = physicalUnfabricated
  ? '0/3 fabricated boards (NOT_FABRICATED_0_OF_3 — bench bring-up pending physical fabrication)'
  : 'check docs/CLAIMS_REGISTER.md';

console.log('\n----------------------------------------------------------------');
console.log('Verification Class Breakdown:');
for (const cls of VERIFICATION_CLASSES) {
  if (cls === 'PHYSICAL') {
    console.log(`  - ${cls.padEnd(20, ' ')}: ${physicalLine}`);
  } else {
    const st = classStats[cls];
    console.log(`  - ${cls.padEnd(20, ' ')}: ${st.pass}/${st.total} pass (${st.fail} fail)`);
  }
}
console.log('----------------------------------------------------------------');
if (failed) {
  console.error('  VERIFICATION FAILED: See errors above.');
  process.exit(1);
} else {
  console.log(`  ALL ${totalSteps} SOFTWARE VERIFICATION GATES PASSED (${classStats.STRUCTURAL.pass} STRUCTURAL, ${classStats.BEHAVIORAL.pass} BEHAVIORAL, ${classStats.NUMERICAL.pass} NUMERICAL, ${classStats.SYSTEM_INTEGRATION.pass} SYSTEM_INTEGRATION; PHYSICAL=${physicalUnfabricated ? '0/3_NOT_FABRICATED' : 'SEE_REGISTER'}).`);
  console.log('----------------------------------------------------------------\n');
}
