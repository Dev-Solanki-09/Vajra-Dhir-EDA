/**
 * Pure TypeScript Dockview Shell Model for Vajra-Dhir EDA (S6.01).
 * Covers: 14 Menus, 8 Personas (Alt+1..8), 34 px Context Bar, Non-Destructive
 * Reconciler (moveTo + alwaysRender keep-alive), 6 Pie Menus (Q/Z/`/./Shift+S/Shift+A),
 * KiCad/Altium Keymaps, 30 FPS emit_to Popout Throttler, and Okabe-Ito HiDPI Themes.
 * Zero unsafe DOM sinks, dynamic code execution, or non-crypto PRNG.
 */

export type KeymapProfile = 'kicad' | 'altium';
export type ThemeMode = 'darkroom' | 'daylight';

export interface MenuItemSpec {
  id: string;
  label: string;
  commandId: string;
  shortcut?: string;
}

export interface MenuSpec {
  id: string;
  label: string;
  items: MenuItemSpec[];
}

export interface PersonaSpec {
  index: number;
  id: string;
  label: string;
  shortcut: string;
  panels: string[];
  activePanel: string;
  contextBarHeightPx: 34;
  activityBarVisible: boolean;
  bottomDrawerOpen: boolean;
}

export interface PieSliceSpec {
  id: string;
  label: string;
  commandId: string;
}

export interface PieMenuSpec {
  id: string;
  trigger: string;
  title: string;
  slices: PieSliceSpec[];
}

export interface OkabeItoTheme {
  id: ThemeMode;
  surface: string;
  surfaceElevated: string;
  border: string;
  inkPrimary: string;
  inkMuted: string;
  accentBlue: string;
  accentOrange: string;
  accentVermilion: string;
  accentBluishGreen: string;
  accentYellow: string;
  accentSky: string;
  accentPurple: string;
}

export const CONTEXT_BAR_HEIGHT_PX = 34;

export const MENUS_14: MenuSpec[] = [
  { id: 'file', label: 'File', items: [{ id: 'f_open', label: 'Open Project', commandId: 'file.open', shortcut: 'Ctrl+O' }, { id: 'f_save', label: 'Save Snapshot', commandId: 'file.save', shortcut: 'Ctrl+S' }] },
  { id: 'edit', label: 'Edit', items: [{ id: 'e_undo', label: 'Undo', commandId: 'edit.undo', shortcut: 'Ctrl+Z' }, { id: 'e_redo', label: 'Redo', commandId: 'edit.redo', shortcut: 'Ctrl+Y' }] },
  { id: 'view', label: 'View', items: [{ id: 'v_zen', label: 'Toggle Zen Mode', commandId: 'view.zen', shortcut: 'Ctrl+K Z' }, { id: 'v_tab', label: 'Toggle Side Panels', commandId: 'view.toggleSide', shortcut: 'Tab' }] },
  { id: 'place', label: 'Place', items: [{ id: 'p_sym', label: 'Add Symbol', commandId: 'place.symbol', shortcut: 'A' }, { id: 'p_fp', label: 'Add Footprint', commandId: 'place.footprint', shortcut: 'F' }] },
  { id: 'route', label: 'Route', items: [{ id: 'r_track', label: 'Interactive Track', commandId: 'route.track', shortcut: 'X' }, { id: 'r_fr', label: 'FreeRouting 2.6.0', commandId: 'route.freerouting' }] },
  { id: 'inspect', label: 'Inspect', items: [{ id: 'i_meas', label: 'Measure Distance', commandId: 'inspect.measure', shortcut: 'Ctrl+Shift+M' }, { id: 'i_net', label: 'Highlight Net', commandId: 'inspect.highlightNet' }] },
  { id: 'simulate', label: 'Simulate', items: [{ id: 's_op', label: 'ngspice .OP/.TRAN/.AC', commandId: 'sim.ngspice' }, { id: 's_pdn', label: 'PDN |Z(f)| Sweep', commandId: 'sim.pdn' }] },
  { id: 'verify', label: 'Verify', items: [{ id: 'vf_erc', label: 'Run KiCad ERC', commandId: 'verify.erc' }, { id: 'vf_drc', label: 'Run KiCad DRC', commandId: 'verify.drc' }] },
  { id: 'manufacture', label: 'Manufacture', items: [{ id: 'm_gbr', label: 'Export Gerber X2', commandId: 'mfg.gerbers' }, { id: 'm_ipc', label: 'IPC-D-356A Proof', commandId: 'mfg.ipc356' }] },
  { id: 'firmware', label: 'Firmware', items: [{ id: 'fw_pins', label: 'Sync board_pins.h', commandId: 'fw.syncPins' }, { id: 'fw_hil', label: 'Renode / HIL', commandId: 'fw.hil' }] },
  { id: 'narad', label: 'NARAD', items: [{ id: 'n_chat', label: 'Mission Control', commandId: 'narad.mission', shortcut: 'Alt+8' }, { id: 'n_doc', label: 'Run NARAD Doctor', commandId: 'narad.doctor' }] },
  { id: 'tools', label: 'Tools', items: [{ id: 't_pal', label: 'Command Palette', commandId: 'tools.palette', shortcut: 'Ctrl+Shift+P' }, { id: 't_quick', label: 'Quick Open', commandId: 'tools.quickOpen', shortcut: 'Ctrl+P' }] },
  { id: 'window', label: 'Window', items: [{ id: 'w_pop', label: 'Popout Active Panel', commandId: 'window.popout' }, { id: 'w_reset', label: 'Reset Persona Layout', commandId: 'window.resetLayout' }] },
  { id: 'help', label: 'Help', items: [{ id: 'h_about', label: 'About Vajra-Dhir EDA', commandId: 'help.about' }, { id: 'h_keys', label: 'Keyboard Shortcuts', commandId: 'help.shortcuts' }] },
];

export const PERSONAS_8: PersonaSpec[] = [
  { index: 1, id: 'architect', label: 'Architect', shortcut: 'Alt+1', panels: ['system_graph', 'requirements', 'bom_cost', 'console'], activePanel: 'system_graph', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: false },
  { index: 2, id: 'schematic', label: 'Schematic', shortcut: 'Alt+2', panels: ['schematic', 'part_vault', 'properties', 'console'], activePanel: 'schematic', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: false },
  { index: 3, id: 'layout', label: 'Layout', shortcut: 'Alt+3', panels: ['pcb', 'layers', 'properties', 'drc_panel'], activePanel: 'pcb', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: true },
  { index: 4, id: 'simulate', label: 'Simulate', shortcut: 'Alt+4', panels: ['schematic', 'waveform_uplot', 'netlist', 'console'], activePanel: 'waveform_uplot', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: true },
  { index: 5, id: 'mcad_3d', label: '3D/MCAD', shortcut: 'Alt+5', panels: ['viewport_3d', 'gerber_viewer', 'properties', 'console'], activePanel: 'viewport_3d', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: false },
  { index: 6, id: 'firmware', label: 'Firmware/HIL', shortcut: 'Alt+6', panels: ['code_monaco', 'pinmux', 'terminal_xterm', 'console'], activePanel: 'code_monaco', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: true },
  { index: 7, id: 'manufacture', label: 'Manufacture', shortcut: 'Alt+7', panels: ['gerber_viewer', 'bom_cost', 'fab_release', 'drc_panel'], activePanel: 'gerber_viewer', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: true },
  { index: 8, id: 'narad_mission', label: 'NARAD Mission', shortcut: 'Alt+8', panels: ['narad_mission', 'blackboard', 'vision_tiles', 'console'], activePanel: 'narad_mission', contextBarHeightPx: 34, activityBarVisible: true, bottomDrawerOpen: true },
];

export const PIE_MENUS_6: PieMenuSpec[] = [
  { id: 'pie_grid', trigger: 'Q', title: 'Quick Place & Grid', slices: [{ id: 'g1', label: '0.5mm', commandId: 'grid.0_5' }, { id: 'g2', label: '0.25mm', commandId: 'grid.0_25' }, { id: 'g3', label: '0.1mm', commandId: 'grid.0_1' }, { id: 'g4', label: 'Snap Pin', commandId: 'grid.snapPin' }] },
  { id: 'pie_view', trigger: 'Z', title: 'Zoom & Focus', slices: [{ id: 'z1', label: 'Fit Board', commandId: 'zoom.fit' }, { id: 'z2', label: 'Selection', commandId: 'zoom.selection' }, { id: 'z3', label: '1:1', commandId: 'zoom.actual' }, { id: 'z4', label: 'Ratnest', commandId: 'view.ratnest' }] },
  { id: 'pie_layer', trigger: '~', title: 'Copper Layers', slices: [{ id: 'l1', label: 'F.Cu', commandId: 'layer.f_cu' }, { id: 'l2', label: 'In1.Cu', commandId: 'layer.in1_cu' }, { id: 'l3', label: 'In2.Cu', commandId: 'layer.in2_cu' }, { id: 'l4', label: 'B.Cu', commandId: 'layer.b_cu' }] },
  { id: 'pie_select', trigger: '.', title: 'Selection Filter', slices: [{ id: 's1', label: 'All', commandId: 'sel.all' }, { id: 's2', label: 'Parts', commandId: 'sel.parts' }, { id: 's3', label: 'Tracks', commandId: 'sel.tracks' }, { id: 's4', label: 'Vias', commandId: 'sel.vias' }] },
  { id: 'pie_route', trigger: 'Shift+S', title: 'Routing Mode', slices: [{ id: 'r1', label: 'Shove', commandId: 'route.shove' }, { id: 'r2', label: 'Walkaround', commandId: 'route.walkaround' }, { id: 'r3', label: 'Highlight', commandId: 'route.highlight' }, { id: 'r4', label: 'Diff Pair', commandId: 'route.diffPair' }] },
  { id: 'pie_align', trigger: 'Shift+A', title: 'Align & Lock', slices: [{ id: 'a1', label: 'Align X', commandId: 'align.x' }, { id: 'a2', label: 'Align Y', commandId: 'align.y' }, { id: 'a3', label: 'Distribute', commandId: 'align.distribute' }, { id: 'a4', label: 'Human Lock', commandId: 'lock.toggle' }] },
];

export const KEYMAPS: Record<KeymapProfile, Record<string, string>> = {
  kicad: {
    route_track: 'X',
    move_part: 'M',
    rotate_part: 'R',
    add_symbol: 'A',
    via_place: 'V',
    zoom_fit: 'Home',
    command_palette: 'Ctrl+Shift+P',
    quick_open: 'Ctrl+P',
    zen_mode: 'Ctrl+K Z',
    toggle_side: 'Tab',
  },
  altium: {
    route_track: 'Ctrl+W',
    move_part: 'M',
    rotate_part: 'Space',
    add_symbol: 'P',
    via_place: 'Shift+V',
    zoom_fit: 'V F',
    command_palette: 'Ctrl+Shift+P',
    quick_open: 'Ctrl+P',
    zen_mode: 'Ctrl+K Z',
    toggle_side: 'Tab',
  },
};

/** Okabe-Ito colorblind-safe HiDPI themes (Darkroom + Daylight). */
export const THEMES: Record<ThemeMode, OkabeItoTheme> = {
  darkroom: {
    id: 'darkroom',
    surface: '#0B0E14',
    surfaceElevated: '#131A26',
    border: '#334155',
    inkPrimary: '#F1F5F9',
    inkMuted: '#CBD5E1',
    accentBlue: '#0072B2',
    accentOrange: '#E69F00',
    accentVermilion: '#D55E00',
    accentBluishGreen: '#009E73',
    accentYellow: '#F0E442',
    accentSky: '#56B4E9',
    accentPurple: '#CC79A7',
  },
  daylight: {
    id: 'daylight',
    surface: '#F8FAFC',
    surfaceElevated: '#FFFFFF',
    border: '#CBD5E1',
    inkPrimary: '#0F172A',
    inkMuted: '#334155',
    accentBlue: '#005A8D',
    accentOrange: '#996600',
    accentVermilion: '#A64600',
    accentBluishGreen: '#006B4E',
    accentYellow: '#6B6200',
    accentSky: '#0B5E8C',
    accentPurple: '#8B3E6B',
  },
};

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace(/^#/, '');
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) {
    throw new Error(`INVALID_SCHEMA: invalid hex color '${hex}'`);
  }
  return [
    Number.parseInt(clean.slice(0, 2), 16),
    Number.parseInt(clean.slice(2, 4), 16),
    Number.parseInt(clean.slice(4, 6), 16),
  ];
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function wcagContrastRatio(fgHex: string, bgHex: string): number {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  const hi = Math.max(l1, l2);
  const lo = Math.min(l1, l2);
  return (hi + 0.05) / (lo + 0.05);
}

export interface MountedPanelState {
  panelId: string;
  instanceSeq: number;
  visible: boolean;
  group: 'main' | 'side' | 'drawer';
  alwaysRender: true;
}

export interface ReconciledLayoutState {
  activePersonaId: string;
  activePanel: string;
  mountedPanels: Map<string, MountedPanelState>;
  mountCount: number;
  remountCount: number;
  moveToCalls: number;
  lastTransitionOps: string[];
}

/**
 * Non-destructive Dockview panel reconciler: moves panels via `moveTo` and keeps
 * every mounted panel alive (`alwaysRender: true`) across all 8 Personas.
 */
export class NonDestructiveReconciler {
  private readonly state: ReconciledLayoutState = {
    activePersonaId: '',
    activePanel: '',
    mountedPanels: new Map(),
    mountCount: 0,
    remountCount: 0,
    moveToCalls: 0,
    lastTransitionOps: [],
  };

  applyPersona(persona: PersonaSpec): ReconciledLayoutState {
    const ops: string[] = [];
    const targetSet = new Set(persona.panels);

    for (const existing of this.state.mountedPanels.values()) {
      const shouldShow = targetSet.has(existing.panelId);
      if (existing.visible !== shouldShow) {
        existing.visible = shouldShow;
        ops.push(`visibility:${existing.panelId}=${shouldShow ? 'show' : 'hide'}`);
      }
    }

    persona.panels.forEach((panelId, idx) => {
      const targetGroup: 'main' | 'side' | 'drawer' =
        idx === 0 ? 'main' : idx === persona.panels.length - 1 && persona.bottomDrawerOpen ? 'drawer' : 'side';
      const existing = this.state.mountedPanels.get(panelId);
      if (!existing) {
        this.state.mountCount += 1;
        this.state.mountedPanels.set(panelId, {
          panelId,
          instanceSeq: this.state.mountCount,
          visible: true,
          group: targetGroup,
          alwaysRender: true,
        });
        ops.push(`mount:${panelId}->${targetGroup}`);
      } else if (existing.group !== targetGroup) {
        existing.group = targetGroup;
        this.state.moveToCalls += 1;
        ops.push(`moveTo:${panelId}->${targetGroup}`);
      }
    });

    this.state.activePersonaId = persona.id;
    this.state.activePanel = persona.activePanel;
    this.state.lastTransitionOps = ops;
    return this.state;
  }

  getState(): ReconciledLayoutState {
    return this.state;
  }
}

export function resolvePieSlice(
  pie: PieMenuSpec,
  dxPx: number,
  dyPx: number,
  deadzonePx = 18,
): PieSliceSpec | null {
  const dist = Math.hypot(dxPx, dyPx);
  if (dist < deadzonePx || pie.slices.length === 0) {
    return null;
  }
  const deg = ((Math.atan2(dyPx, dxPx) * 180) / Math.PI + 360) % 360;
  const sector = Math.floor((deg / 360) * pie.slices.length) % pie.slices.length;
  return pie.slices[sector];
}

/** 30 FPS (33.333 ms) emit_to coalescing throttler matching src-tauri/src/emit_throttle.rs. */
export class PopoutEmitThrottler {
  private readonly intervalUs: number;
  private readonly lastEmitUs = new Map<string, number>();
  private readonly pending = new Map<string, unknown>();

  constructor(fps = 30) {
    if (!Number.isFinite(fps) || fps <= 0) {
      throw new Error('INVALID_SCHEMA: fps must be > 0');
    }
    this.intervalUs = Math.floor(1_000_000 / fps);
  }

  offer(channel: string, payload: unknown, nowUs: number): { emit: boolean; payload: unknown } {
    const prev = this.lastEmitUs.get(channel);
    if (prev === undefined || nowUs - prev >= this.intervalUs) {
      this.lastEmitUs.set(channel, nowUs);
      this.pending.delete(channel);
      return { emit: true, payload };
    }
    this.pending.set(channel, payload);
    return { emit: false, payload: null };
  }

  flushDue(channel: string, nowUs: number): { emit: boolean; payload: unknown } {
    if (!this.pending.has(channel)) {
      return { emit: false, payload: null };
    }
    const prev = this.lastEmitUs.get(channel) ?? 0;
    if (nowUs - prev >= this.intervalUs) {
      const payload = this.pending.get(channel);
      this.pending.delete(channel);
      this.lastEmitUs.set(channel, nowUs);
      return { emit: true, payload };
    }
    return { emit: false, payload: null };
  }
}
