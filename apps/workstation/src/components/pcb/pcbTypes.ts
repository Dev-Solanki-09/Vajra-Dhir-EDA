export type PcbTool = 'select' | 'drag' | 'route' | 'via';

export interface FootprintScreenItem {
  refdes: string;
  uuid: string;
  value: string;
  locked: boolean;
  side: 'top' | 'bottom';
  nets: string[];
  worldXMm: number;
  worldYMm: number;
  rotDeg: number;
  screenX: number;
  screenY: number;
  screenW: number;
  screenH: number;
}

export interface AiGhostSuggestion {
  id: string;
  refdes: string;
  description: string;
  targetXNm: number;
  targetYNm: number;
  routePointsNm?: Array<[number, number]>;
}

export const MM_TO_NM = 1_000_000;

export const OFFLINE_FALLBACK_PCB = `(kicad_pcb (version 20260101) (generator "vajra-dhir-fallback")
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (net 0 "") (net 1 "GND") (net 2 "SW_NODE") (net 3 "+3.3V")
  (gr_rect (start 0 0) (end 60 40) (stroke (width 0.15) (type solid)) (fill none) (layer "Edge.Cuts"))
  (footprint "Resistor_SMD:R_0603" (layer "F.Cu") (at 28 20) (locked yes) (property "Reference" "U2") (property "Value" "TPS54302"))
  (footprint "Inductor_SMD:L_4x4" (layer "F.Cu") (at 38 20) (property "Reference" "L1") (property "Value" "4.7uH"))
)`;

