import * as THREE from 'three';

export interface Component3DMeta {
  uuid: string;
  hwir_uuid: string;
  refdes: string;
  value: string;
  footprint: string;
  x_nm: number;
  y_nm: number;
  rot_mdeg: number;
  x_mm: number;
  y_mm: number;
  rot_deg: number;
  side: 'top' | 'bottom';
  locked: boolean;
  bbox_mm: [number, number, number, number];
  body_size_mm: [number, number, number];
  step_model_name?: string | null;
  step_sha256?: string | null;
  step_url?: string | null;
  step_offset_mm?: [number, number, number];
  step_rotate_deg?: [number, number, number];
  step_scale?: [number, number, number];
}

export interface Board3DMeshPayload {
  board: {
    origin_x_mm: number;
    origin_y_mm: number;
    width_mm: number;
    height_mm: number;
    thickness_mm: number;
  };
  copper_segments: Array<{
    x1_mm: number;
    y1_mm: number;
    x2_mm: number;
    y2_mm: number;
    width_mm: number;
    layer: string;
    net: string;
  }>;
  pads: Array<{
    refdes: string;
    number: string;
    type: string;
    shape: string;
    layer: string;
    x_mm: number;
    y_mm: number;
    sx_mm: number;
    sy_mm: number;
    rot_deg: number;
    drill_mm: number;
    net: string;
  }>;
  vias: Array<{
    x_mm: number;
    y_mm: number;
    size_mm: number;
    drill_mm: number;
    net: string;
  }>;
  components: Component3DMeta[];
  step_models_resolved: number;
}

export type Tool3DMode = 'select' | 'translate' | 'rotate';

export const MM_TO_NM = 1_000_000;

export function disposeObjectTree(root: THREE.Object3D) {
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (mesh.geometry) mesh.geometry.dispose();
    if (mesh.material) {
      if (Array.isArray(mesh.material)) {
        mesh.material.forEach((m) => m.dispose());
      } else {
        mesh.material.dispose();
      }
    }
  });
}

export function aabbOverlap2D(a: [number, number, number, number], b: [number, number, number, number]): boolean {
  return a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];
}

