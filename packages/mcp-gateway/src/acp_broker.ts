/**
 * packages/mcp-gateway/src/acp_broker.ts
 *
 * Narrowed v2 Agent Client Protocol (ACP) Session & Permission Broker.
 * Enforces NDA_AIRGAPPED model isolation, fail-closed human locks, and Gate 8 human gating.
 * Protocol execution lives strictly in Python `mcp_protocol_2026.py` (`mcp>=2.3.0`).
 */

export type PermissionMode =
  | 'PLAN_ONLY'
  | 'ASK_BEFORE_MUTATE'
  | 'AUTO_VERIFY_SAFE'
  | 'AUTONOMOUS_SANDBOX';

export type DlpClass = 'PUBLIC_OPEN' | 'PRIVATE_CLOUD_OK' | 'NDA_AIRGAPPED';

export interface AcpSessionConfig {
  sessionId: string;
  projectId: string;
  agentModel: string;
  dlpClass: DlpClass;
  permissionMode: PermissionMode;
  localOllamaUrl?: string;
  costCapUsd: number;
}

export interface AcpPromptRequest {
  sessionId: string;
  prompt: string;
  userContext?: Record<string, unknown>;
}

export interface AcpPermissionRequest {
  sessionId: string;
  toolName: string;
  arguments: Record<string, unknown>;
  isHardwareMutation: boolean;
  touchesLockedEntity: boolean;
}

export interface AcpPermissionResponse {
  approved: boolean;
  reason?: string;
  forcedActorCtx: 'human' | 'agent' | 'compiler';
}

const TOTAL_CANONICAL_TOOLS = 16; // 12 hw_* + 4 ui_*
const HUMAN_GATED_TOOLS = new Set(['hw_signoff', 'hw_export', 'eda_export_fab']);

export class AcpBroker {
  private sessions: Map<string, AcpSessionConfig> = new Map();
  private sessionCosts: Map<string, number> = new Map();

  public initialize(_clientName: string, _protocolVersion: string): Record<string, unknown> {
    return {
      protocolVersion: '2026-07-28',
      serverInfo: {
        name: 'vajra-dhir-acp-broker',
        version: '2.0.0',
        supportedAgents: ['vd-agent', 'claude-code', 'codex-cli', 'gemini-cli', 'ollama'],
      },
      capabilities: {
        tools: {
          count: TOTAL_CANONICAL_TOOLS,
          deferLoadingSupported: true,
        },
        permissions: {
          failClosedLocks: true,
          humanSignoffGate8: true,
        },
      },
    };
  }

  public createSession(config: AcpSessionConfig): { sessionId: string; status: string; injectedToolsCount: number } {
    if (config.dlpClass === 'NDA_AIRGAPPED') {
      const m = config.agentModel.toLowerCase();
      const isLocal = m.includes('ollama') || m.includes('vllm') || m.includes('local');
      if (!isLocal) {
        throw new Error(
          `DLP_VIOLATION: Workspace is NDA_AIRGAPPED. Cloud model '${config.agentModel}' rejected. Only local Ollama/vLLM endpoints permitted.`,
        );
      }
    }

    this.sessions.set(config.sessionId, config);
    this.sessionCosts.set(config.sessionId, 0.0);

    return {
      sessionId: config.sessionId,
      status: 'active',
      injectedToolsCount: TOTAL_CANONICAL_TOOLS,
    };
  }

  public getSession(sessionId: string): AcpSessionConfig | undefined {
    return this.sessions.get(sessionId);
  }

  public evaluatePermission(req: AcpPermissionRequest): AcpPermissionResponse {
    const session = this.sessions.get(req.sessionId);
    if (!session) {
      return { approved: false, reason: 'Session not found', forcedActorCtx: 'agent' };
    }

    if (req.touchesLockedEntity) {
      return {
        approved: false,
        reason: 'KERNEL_LOCK_VIOLATION: Non-human actor cannot mutate human-locked entity',
        forcedActorCtx: 'agent',
      };
    }

    if (HUMAN_GATED_TOOLS.has(req.toolName)) {
      const hasSignToken = Boolean(req.arguments && req.arguments.human_signoff_token);
      if (!hasSignToken) {
        return {
          approved: false,
          reason: `VD-GATE-SIGN_REQUIRED: Tool '${req.toolName}' requires explicit human_signoff_token`,
          forcedActorCtx: 'agent',
        };
      }
    }

    switch (session.permissionMode) {
      case 'PLAN_ONLY':
        if (req.isHardwareMutation) {
          return { approved: false, reason: 'Mode is PLAN_ONLY: mutations prohibited', forcedActorCtx: 'agent' };
        }
        return { approved: true, forcedActorCtx: 'agent' };
      case 'ASK_BEFORE_MUTATE':
      case 'AUTO_VERIFY_SAFE':
      case 'AUTONOMOUS_SANDBOX':
        return { approved: true, forcedActorCtx: 'agent' };
      default:
        return { approved: false, reason: 'Unknown permission mode', forcedActorCtx: 'agent' };
    }
  }

  public recordCost(sessionId: string, costUsd: number): { currentCostUsd: number; capExceeded: boolean } {
    const session = this.sessions.get(sessionId);
    if (!session) throw new Error('Session not found');

    const current = (this.sessionCosts.get(sessionId) ?? 0.0) + costUsd;
    this.sessionCosts.set(sessionId, current);

    return {
      currentCostUsd: Number(current.toFixed(4)),
      capExceeded: current > session.costCapUsd,
    };
  }
}
