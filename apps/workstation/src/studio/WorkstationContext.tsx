import React from 'react';
import type { WorkspaceId } from '../commandBus';

export type ToolMode = 'select' | 'route' | 'place' | 'inspect';

export const PROJECT_TEMPLATES = [
  { id: 'blank_2l', name: 'Blank 2-Layer', layers: 2, summary: 'Minimal 1.6 mm FR-4 2-layer starter board' },
  { id: 'buck_pd', name: 'Buck PD Reference', layers: 4, summary: 'TPS54302 + CH224K 4-layer USB-PD converter' },
  { id: 'mcu_dev', name: 'MCU Devboard', layers: 4, summary: 'STM32G4 / ESP32-S3 CAN-FD & SWD devboard' },
] as const;

export interface BoardComponentMeta {
  refdes: string;
  detail: string;
  locked: boolean;
  hidden?: boolean;
  net: string;
}

export const DEFAULT_COMPONENTS: BoardComponentMeta[] = [
  { refdes: 'J1', detail: 'USB-C PD', locked: true, hidden: false, net: 'VBUS_12V' },
  { refdes: 'U2', detail: 'TPS54302', locked: true, hidden: false, net: 'SW_NODE' },
  { refdes: 'U1', detail: 'CH224K', locked: false, hidden: false, net: 'VBUS_12V' },
  { refdes: 'L1', detail: '4.7uH', locked: false, hidden: false, net: 'SW_NODE' },
  { refdes: 'C1', detail: '22uF X7R', locked: false, hidden: false, net: '+3V3_OUT' },
];

export interface PanelContextState {
  activeWorkspace: WorkspaceId;
  toolMode: ToolMode;
  layersVisible: boolean;
  ratsnestVisible: boolean;
  lockRingsVisible: boolean;
  pin1Visible: boolean;
  piHeatmapVisible: boolean;
  thermalHeatmapVisible: boolean;
  shadingMode: 'wireframe' | 'matte' | 'pbr' | 'xray';
  enclosureOpacity: number;
  projectName: string;
  lockedCount: number;
  selectedRefdes: string;
  boardComponents: BoardComponentMeta[];
  showHotkeyHints: boolean;
  onToggleLock: (refdes: string) => void;
  onToggleHidden: (refdes: string) => void;
  onSwitchWorkspace: (ws: WorkspaceId) => void;
  onOpenContextMenu: (e: React.MouseEvent, refdes: string) => void;
}

export const ShellContext = React.createContext<PanelContextState>({
  activeWorkspace: 'pcb_layout',
  toolMode: 'select',
  layersVisible: true,
  ratsnestVisible: true,
  lockRingsVisible: true,
  pin1Visible: true,
  piHeatmapVisible: false,
  thermalHeatmapVisible: false,
  shadingMode: 'matte',
  enclosureOpacity: 65,
  projectName: 'board-1-buck-pd',
  lockedCount: 2,
  selectedRefdes: 'U2',
  boardComponents: DEFAULT_COMPONENTS,
  showHotkeyHints: true,
  onToggleLock: () => {},
  onToggleHidden: () => {},
  onSwitchWorkspace: () => {},
  onOpenContextMenu: () => {},
});
