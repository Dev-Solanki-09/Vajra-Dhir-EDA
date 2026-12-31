/**
 * Unified Ctrl+K Command Palette & 38-Module Backend Route Registry (M-ACT-16).
 * Every vd-daemon backend module is reachable via Ctrl+K or explicit UI panel.
 */

export interface BackendModuleCommand {
  id: string;
  module: string;
  label: string;
  endpoint: string;
  method: 'GET' | 'POST';
}

export const BACKEND_38_MODULE_COMMANDS: BackendModuleCommand[] = [
  { id: 'mod.acp_broker', module: 'acp_broker', label: 'ACP: Broker JSON-RPC', endpoint: '/api/v1/acp/rpc', method: 'POST' },
  { id: 'mod.acp_orchestrator', module: 'acp_orchestrator', label: 'ACP: Policy & Capabilities', endpoint: '/api/v1/agent/policy', method: 'GET' },
  { id: 'mod.agent_routes', module: 'agent_routes', label: 'Agent: Autonomous EE Run', endpoint: '/api/v1/agent/autonomous', method: 'POST' },
  { id: 'mod.approval_ledger', module: 'approval_ledger', label: 'Approvals: Revision Ledger', endpoint: '/api/v1/tx/log', method: 'GET' },
  { id: 'mod.artifact_graph', module: 'artifact_graph', label: 'DAG: Artifact Freshness', endpoint: '/api/v1/snapshot', method: 'GET' },
  { id: 'mod.atopile_engine', module: 'atopile_engine', label: 'Atopile: Compile .ato', endpoint: '/api/v1/ato/compile', method: 'POST' },
  { id: 'mod.auth_middleware', module: 'auth_middleware', label: 'Auth: Session Exchange', endpoint: '/api/v1/auth/exchange', method: 'POST' },
  { id: 'mod.autonomous_loop', module: 'autonomous_loop', label: 'Agent: 7-Layer Loop', endpoint: '/api/v1/agent/autonomous', method: 'POST' },
  { id: 'mod.board_3d', module: 'board_3d', label: '3D: Board Mesh Payload', endpoint: '/api/v1/3d/board-mesh', method: 'GET' },
  { id: 'mod.board_store', module: 'board_store', label: 'HW-IR: Load Snapshot', endpoint: '/api/v1/snapshot', method: 'GET' },
  { id: 'mod.bootstrap_routes', module: 'bootstrap_routes', label: 'System: Doctor & Packs', endpoint: '/api/doctor', method: 'GET' },
  { id: 'mod.calc_routes', module: 'calc_routes', label: 'Calc: Stackup Impedance', endpoint: '/api/v1/calc/impedance', method: 'POST' },
  { id: 'mod.cam_parity', module: 'cam_parity', label: 'CAM: Gerber Parity Check', endpoint: '/api/v1/fab/bundle', method: 'POST' },
  { id: 'mod.clash_3d', module: 'clash_3d', label: 'MCAD: 3D Clearance Check', endpoint: '/api/v1/mcad/clash', method: 'POST' },
  { id: 'mod.core_routes', module: 'core_routes', label: 'Verify: Full DRC Check', endpoint: '/api/v1/drc/full', method: 'GET' },
  { id: 'mod.cosim_engine', module: 'cosim_engine', label: 'Co-Sim: Generate Firmware HAL', endpoint: '/api/v1/cosim/generate', method: 'POST' },
  { id: 'mod.cosim_routes', module: 'cosim_routes', label: 'Co-Sim: Run 4-Fault Suite', endpoint: '/api/v1/cosim/run', method: 'POST' },
  { id: 'mod.drc_geometry', module: 'drc_geometry', label: 'DRC: Exact Geometry Audit', endpoint: '/api/v1/drc/full', method: 'GET' },
  { id: 'mod.dse_pareto', module: 'dse_pareto', label: 'DSE: Pareto Sweep', endpoint: '/api/v1/agent/pareto', method: 'POST' },
  { id: 'mod.eco_diff', module: 'eco_diff', label: 'Diff: Compare Revisions', endpoint: '/api/v1/diff/compare', method: 'POST' },
  { id: 'mod.ee_audit_routes', module: 'ee_audit_routes', label: 'EE Audit: Run Checks', endpoint: '/api/v1/ee/audit', method: 'POST' },
  { id: 'mod.evidence', module: 'evidence', label: 'Evidence: Provenance Ledger', endpoint: '/api/v1/diagnostics', method: 'GET' },
  { id: 'mod.fab_pack_engine', module: 'fab_pack_engine', label: 'Fab: Build Release Bundle', endpoint: '/api/v1/fab/bundle', method: 'POST' },
  { id: 'mod.fab_routes', module: 'fab_routes', label: 'Fab: Gate-8 Signoff', endpoint: '/api/v1/fab/signoff', method: 'POST' },
  { id: 'mod.failure_debugger', module: 'failure_debugger', label: 'Debug: Differential Root Cause', endpoint: '/api/v1/ee/debug', method: 'POST' },
  { id: 'mod.firmware_cosync', module: 'firmware_cosync', label: 'Firmware: Sync board_pins.h', endpoint: '/api/v1/export/firmware-pins', method: 'GET' },
  { id: 'mod.independent_auditor', module: 'independent_auditor', label: 'Auditor: Isolated Gate Audit', endpoint: '/api/v1/ee/audit', method: 'POST' },
  { id: 'mod.intelligence_core', module: 'intelligence_core', label: 'System: Decompose Spec', endpoint: '/api/v1/agent/decompose', method: 'POST' },
  { id: 'mod.job_runner', module: 'job_runner', label: 'Jobs: Background Queue', endpoint: '/api/v1/jobs', method: 'GET' },
  { id: 'mod.kicad_bridge', module: 'kicad_bridge', label: 'KiCad: Export .kicad_pcb', endpoint: '/api/v1/kicad/export', method: 'GET' },
  { id: 'mod.kicad_routes', module: 'kicad_routes', label: 'KiCad: Run ERC', endpoint: '/api/v1/kicad/erc', method: 'POST' },
  { id: 'mod.kicad_sch_compiler', module: 'kicad_sch_compiler', label: 'Schematic: Compile .kicad_sch', endpoint: '/api/v1/kicad/sch/compile', method: 'POST' },
  { id: 'mod.m1_fab_readiness', module: 'm1_fab_readiness', label: 'Fab: M1 Readiness Gate', endpoint: '/api/v1/fab/readiness', method: 'GET' },
  { id: 'mod.mcad_thermal_worker', module: 'mcad_thermal_worker', label: 'Thermal: 3D FEM Solve', endpoint: '/api/v1/thermal/solve', method: 'POST' },
  { id: 'mod.narad_routes', module: 'narad_routes', label: 'Narad: Artifacts & Worktrees', endpoint: '/api/v1/narad/artifacts', method: 'GET' },
  { id: 'mod.pi_worker', module: 'pi_worker', label: 'PDN: 2.5D IR-Drop Solve', endpoint: '/api/v1/pdn/solve', method: 'POST' },
  { id: 'mod.report_engine', module: 'report_engine', label: 'Report: Engineering Dossier', endpoint: '/api/v1/report/dossier', method: 'POST' },
  { id: 'mod.spice_synth', module: 'spice_synth', label: 'SPICE: Transient Simulation', endpoint: '/api/v1/sim/tran', method: 'POST' },
];

import { globalPluginRegistry } from '../plugins/PluginRegistry.ts';

export const FOREIGN_IMPORT_PALETTE_COMMAND: BackendModuleCommand = {
  id: 'ext.universal_import',
  module: 'universal_import',
  label: 'Import Foreign EDA (KiCad / Altium / Eagle / EasyEDA / Horizon / IPC-2581)',
  endpoint: '/api/v1/import/foreign',
  method: 'POST',
};

export function getDynamicPluginPaletteCommands(): BackendModuleCommand[] {
  return globalPluginRegistry.getCommands().map((cmd) => ({
    id: cmd.id,
    module: 'plugin',
    label: cmd.label,
    endpoint: cmd.endpoint ?? '/api/v1/plugins',
    method: cmd.method ?? 'POST',
  }));
}
