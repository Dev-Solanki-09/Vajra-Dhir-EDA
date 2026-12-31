/**
 * Vajra-Dhīr EDA — Harness MCP v2 (2026-07-28) Verb Schemas (Zod v4).
 *
 * Thin schema contract shared with `schemas/mcp-v2-12verbs.json`.
 * Protocol execution lives strictly in Python `mcp_protocol_2026.py` (`mcp>=2.3.0`).
 */

import { z } from 'zod';

export type McpPolicyTier = 'read_only' | 'edit' | 'verify' | 'release_human_gated';

export interface EdaVerbDefinition {
  name: string;
  description: string;
  policyTier: McpPolicyTier;
  parameters: {
    type: 'object';
    properties: Record<string, unknown>;
    required: string[];
  };
}

export const CANONICAL_12_MCP_VERBS = [
  'hw_discover',
  'hw_inspect',
  'hw_patch',
  'hw_lock',
  'hw_compile',
  'hw_verify',
  'hw_simulate',
  'hw_layout',
  'hw_signoff',
  'hw_firmware',
  'hw_export',
  'hw_diff',
] as const;

export const CANONICAL_4_UI_VERBS = [
  'ui_get_state',
  'ui_navigate',
  'ui_capture_viewport',
  'ui_execute_command',
] as const;

export type CanonicalHwVerb = (typeof CANONICAL_12_MCP_VERBS)[number];
export type CanonicalUiVerb = (typeof CANONICAL_4_UI_VERBS)[number];
export type CanonicalVerb = CanonicalHwVerb | CanonicalUiVerb;

export const ALL_VERB_ZOD_SCHEMAS: Record<CanonicalVerb, z.ZodObject<Record<string, z.ZodTypeAny>>> = {
  hw_discover: z.object({ query: z.string().optional(), check_datasheet: z.boolean().optional(), agent_role: z.string().optional() }),
  hw_inspect: z.object({ refdes: z.string().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_patch: z.object({ ops: z.array(z.record(z.string(), z.unknown())), summary: z.string().optional(), actor_kind: z.string().optional(), agent_role: z.string().optional() }),
  hw_lock: z.object({ refdes: z.string(), locked: z.boolean(), reason: z.string().optional(), agent_role: z.string().optional() }),
  hw_compile: z.object({ target: z.string().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_verify: z.object({ suite: z.string().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_simulate: z.object({ mode: z.string().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_layout: z.object({ mode: z.string().optional(), board_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_signoff: z.object({ actor: z.string().optional(), actor_role: z.string().optional(), human_confirmed: z.boolean().optional(), agent_role: z.string().optional() }),
  hw_firmware: z.object({ action: z.string().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_export: z.object({ format: z.string().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  hw_diff: z.object({ since_rev: z.number().int().optional(), project_id: z.string().optional(), agent_role: z.string().optional() }),
  ui_get_state: z.object({ agent_role: z.string().optional() }),
  ui_navigate: z.object({ panelId: z.string().optional(), workspace: z.string().optional(), agent_role: z.string().optional() }),
  ui_capture_viewport: z.object({ maxWidthPx: z.number().int().min(64).max(1280).optional(), agent_role: z.string().optional() }),
  ui_execute_command: z.object({ commandId: z.string(), args: z.record(z.string(), z.unknown()).optional(), agent_role: z.string().optional() }),
};

export const EDA_VERB_DEFINITIONS: EdaVerbDefinition[] = [
  { name: 'hw_discover', description: 'Discover parts, tools, and verified datasheet evidence.', policyTier: 'read_only', parameters: { type: 'object', properties: { query: { type: 'string' } }, required: [] } },
  { name: 'hw_inspect', description: 'Read canonical live HW-IR state, rev_id, and metrics.', policyTier: 'read_only', parameters: { type: 'object', properties: { refdes: { type: 'string' } }, required: [] } },
  { name: 'hw_patch', description: 'Commit atomic HardwarePatch ops via broker with lock protection.', policyTier: 'edit', parameters: { type: 'object', properties: { ops: { type: 'array' }, summary: { type: 'string' } }, required: ['ops'] } },
  { name: 'hw_lock', description: 'Set human lock state on an entity (human required to unlock).', policyTier: 'edit', parameters: { type: 'object', properties: { refdes: { type: 'string' }, locked: { type: 'boolean' } }, required: ['refdes', 'locked'] } },
  { name: 'hw_compile', description: 'Compile active design schematics / atopile / enclosures.', policyTier: 'edit', parameters: { type: 'object', properties: { target: { type: 'string' } }, required: [] } },
  { name: 'hw_verify', description: 'Run ERC/DRC/EE Audit/2581check deterministic verification.', policyTier: 'verify', parameters: { type: 'object', properties: { suite: { type: 'string' } }, required: [] } },
  { name: 'hw_simulate', description: 'Run SPICE behavioral or PI/thermal simulation.', policyTier: 'verify', parameters: { type: 'object', properties: { mode: { type: 'string' } }, required: [] } },
  { name: 'hw_layout', description: 'Invoke routing / Gerber inspection.', policyTier: 'edit', parameters: { type: 'object', properties: { mode: { type: 'string' } }, required: [] } },
  { name: 'hw_signoff', description: 'Gate 8 Human Cryptographic Signoff (human-gated).', policyTier: 'release_human_gated', parameters: { type: 'object', properties: { actor: { type: 'string' }, human_confirmed: { type: 'boolean' } }, required: [] } },
  { name: 'hw_firmware', description: 'Inspect/verify MCU co-sim firmware status.', policyTier: 'edit', parameters: { type: 'object', properties: { action: { type: 'string' } }, required: [] } },
  { name: 'hw_export', description: 'Build manufacturing bundle (human-gated release).', policyTier: 'release_human_gated', parameters: { type: 'object', properties: { format: { type: 'string' } }, required: [] } },
  { name: 'hw_diff', description: 'Compute revision delta since rev_id.', policyTier: 'read_only', parameters: { type: 'object', properties: { since_rev: { type: 'integer' } }, required: [] } },
];

export const UI_VERB_DEFINITIONS: EdaVerbDefinition[] = [
  { name: 'ui_get_state', description: 'Read live GUI state over multiplexed /ws/session.', policyTier: 'read_only', parameters: { type: 'object', properties: {}, required: [] } },
  { name: 'ui_navigate', description: 'Navigate workstation GUI to a workspace preset or Dockview panel.', policyTier: 'edit', parameters: { type: 'object', properties: { panelId: { type: 'string' }, workspace: { type: 'string' } }, required: [] } },
  { name: 'ui_capture_viewport', description: 'Capture current viewport metadata & PNG (<=1280px).', policyTier: 'read_only', parameters: { type: 'object', properties: { maxWidthPx: { type: 'integer' } }, required: [] } },
  { name: 'ui_execute_command', description: 'Execute a CommandBus action inside running GUI workstation.', policyTier: 'edit', parameters: { type: 'object', properties: { commandId: { type: 'string' }, args: { type: 'object' } }, required: ['commandId'] } },
];

export const VERB_POLICY_TIERS: Record<string, McpPolicyTier> = Object.fromEntries(
  [...EDA_VERB_DEFINITIONS, ...UI_VERB_DEFINITIONS].map((v) => [v.name, v.policyTier]),
);
