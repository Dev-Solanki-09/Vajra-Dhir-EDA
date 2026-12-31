/**
 * Capability-gated frontend Plugin Registry for Vajra-Dhīr Workstation.
 * Computes granted = requested ∩ policyGranted, tracks CommandBus commands and
 * Dockview panels (`renderer: 'always'`), and emits `notifications/tools/list_changed`.
 */

export type PluginRuntime = 'wasm' | 'python-worker' | 'ui-app';

export interface PluginCommandContribution {
  id: string;
  label: string;
  endpoint?: string;
  method?: 'GET' | 'POST';
}

export interface PluginToolContribution {
  name: string;
  description: string;
  inputSchema?: Record<string, unknown>;
}

export interface PluginPanelContribution {
  id: string;
  title: string;
  uri?: string;
  renderer?: 'always' | 'onlyWhenVisible';
}

export interface PluginManifestInput {
  id: string;
  version: string;
  runtime: PluginRuntime;
  capabilities?: string[];
  contributions?: {
    commands?: PluginCommandContribution[];
    tools?: PluginToolContribution[];
    panels?: PluginPanelContribution[];
  };
}

export interface RegisteredPluginRecord {
  id: string;
  version: string;
  runtime: PluginRuntime;
  requestedCapabilities: string[];
  grantedCapabilities: string[];
  deniedCapabilities: string[];
  commands: PluginCommandContribution[];
  tools: PluginToolContribution[];
  panels: Array<PluginPanelContribution & { uri: string; renderer: 'always' }>;
}

export interface PluginRegistryEvent {
  type: 'registered' | 'unloaded';
  pluginId: string;
  notification: 'notifications/tools/list_changed';
}

const DEFAULT_POLICY_CAPS = [
  'hw.inspect',
  'hw.verify',
  'ui.panel',
  'command.register',
  'calc.pure',
];

export class PluginRegistry {
  private readonly policyAllowed: Set<string>;
  private readonly plugins = new Map<string, RegisteredPluginRecord>();
  private readonly listeners = new Set<(event: PluginRegistryEvent) => void>();

  constructor(policyAllowed: string[] = DEFAULT_POLICY_CAPS) {
    this.policyAllowed = new Set(policyAllowed);
  }

  public onChange(listener: (event: PluginRegistryEvent) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(event: PluginRegistryEvent): void {
    for (const cb of this.listeners) {
      cb(event);
    }
  }

  public register(manifest: PluginManifestInput): RegisteredPluginRecord {
    const requested = [...(manifest.capabilities ?? [])];
    const granted = requested.filter((c) => this.policyAllowed.has(c));
    const denied = requested.filter((c) => !this.policyAllowed.has(c));
    const panels = (manifest.contributions?.panels ?? []).map((p) => ({
      ...p,
      uri: p.uri ?? `ui://${manifest.id}/${p.id}`,
      renderer: 'always' as const,
    }));

    const rec: RegisteredPluginRecord = {
      id: manifest.id,
      version: manifest.version,
      runtime: manifest.runtime,
      requestedCapabilities: requested,
      grantedCapabilities: granted,
      deniedCapabilities: denied,
      commands: [...(manifest.contributions?.commands ?? [])],
      tools: [...(manifest.contributions?.tools ?? [])],
      panels,
    };
    this.plugins.set(rec.id, rec);
    this.emit({
      type: 'registered',
      pluginId: rec.id,
      notification: 'notifications/tools/list_changed',
    });
    return rec;
  }

  public unload(pluginId: string): boolean {
    const removed = this.plugins.delete(pluginId);
    if (removed) {
      this.emit({
        type: 'unloaded',
        pluginId,
        notification: 'notifications/tools/list_changed',
      });
    }
    return removed;
  }

  public list(): RegisteredPluginRecord[] {
    return [...this.plugins.values()];
  }

  public getCommands(): PluginCommandContribution[] {
    const out: PluginCommandContribution[] = [];
    for (const p of this.plugins.values()) {
      out.push(...p.commands);
    }
    return out;
  }

  public getPanels(): Array<PluginPanelContribution & { uri: string; renderer: 'always' }> {
    const out: Array<PluginPanelContribution & { uri: string; renderer: 'always' }> = [];
    for (const p of this.plugins.values()) {
      out.push(...p.panels);
    }
    return out;
  }
}

export const globalPluginRegistry = new PluginRegistry();
