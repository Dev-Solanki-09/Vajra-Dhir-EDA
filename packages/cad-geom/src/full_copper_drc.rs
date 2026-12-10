//! Sub-5ms R-Tree Accelerated Full-Copper & GND Island DRC Engine.
//! Evaluates all 9 physical copper, drill, VIPPO, OBB courtyard, Edge.Cuts, and split-net checks.

use rstar::{RTree, RTreeObject, AABB};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

pub type Nm = i64;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BoardOutlineNm {
    pub min_x_nm: Nm,
    pub min_y_nm: Nm,
    pub max_x_nm: Nm,
    pub max_y_nm: Nm,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ComponentBoxNm {
    pub id: String,
    pub side: String,
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub w_nm: Nm,
    pub h_nm: Nm,
    pub rot_mdeg: i32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CopperPadNm {
    pub id: String,
    pub component_id: String,
    pub net_id: String,
    pub layer: String,
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub size_x_nm: Nm,
    pub size_y_nm: Nm,
    pub drill_nm: Nm,
    pub is_smd: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CopperTraceNm {
    pub id: String,
    pub net_id: String,
    pub layer: String,
    pub x1_nm: Nm,
    pub y1_nm: Nm,
    pub x2_nm: Nm,
    pub y2_nm: Nm,
    pub width_nm: Nm,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CopperViaNm {
    pub id: String,
    pub net_id: String,
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub diameter_nm: Nm,
    pub drill_nm: Nm,
    pub start_layer: String,
    pub end_layer: String,
    pub plugged: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CopperZoneNm {
    pub id: String,
    pub net_id: String,
    pub layer: String,
    pub min_x_nm: Nm,
    pub min_y_nm: Nm,
    pub max_x_nm: Nm,
    pub max_y_nm: Nm,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CopperBoardInput {
    pub outline: Option<BoardOutlineNm>,
    pub min_clearance_nm: Nm,
    pub components: Vec<ComponentBoxNm>,
    pub pads: Vec<CopperPadNm>,
    pub traces: Vec<CopperTraceNm>,
    pub vias: Vec<CopperViaNm>,
    pub zones: Vec<CopperZoneNm>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DrcViolationNm {
    pub code: String,
    pub severity: String,
    pub entity_ids: Vec<String>,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FullCopperDrcReport {
    pub passed: bool,
    pub violations: Vec<DrcViolationNm>,
    pub split_nets: BTreeMap<String, usize>,
}

#[derive(Debug, Clone)]
struct RTreeEntry {
    kind: u8, // 0=pad, 1=trace
    idx: usize,
    min_x: Nm,
    min_y: Nm,
    max_x: Nm,
    max_y: Nm,
}

impl RTreeObject for RTreeEntry {
    type Envelope = AABB<[Nm; 2]>;
    fn envelope(&self) -> Self::Envelope {
        AABB::from_corners([self.min_x, self.min_y], [self.max_x, self.max_y])
    }
}

pub struct FullCopperDrcEngine;

impl FullCopperDrcEngine {
    pub fn evaluate(board: &CopperBoardInput) -> FullCopperDrcReport {
        let mut violations = Vec::new();
        let clr = board.min_clearance_nm.max(100_000);

        let mut entries = Vec::with_capacity(board.pads.len() + board.traces.len());
        for (i, p) in board.pads.iter().enumerate() {
            let hx = p.size_x_nm / 2;
            let hy = p.size_y_nm / 2;
            entries.push(RTreeEntry {
                kind: 0,
                idx: i,
                min_x: p.x_nm - hx,
                min_y: p.y_nm - hy,
                max_x: p.x_nm + hx,
                max_y: p.y_nm + hy,
            });
        }
        for (i, t) in board.traces.iter().enumerate() {
            let hw = t.width_nm / 2;
            entries.push(RTreeEntry {
                kind: 1,
                idx: i,
                min_x: t.x1_nm.min(t.x2_nm) - hw,
                min_y: t.y1_nm.min(t.y2_nm) - hw,
                max_x: t.x1_nm.max(t.x2_nm) + hw,
                max_y: t.y1_nm.max(t.y2_nm) + hw,
            });
        }
        let tree = RTree::bulk_load(entries);

        // 1. Trace-Trace Clearance / Short
        for (i, t1) in board.traces.iter().enumerate() {
            let hw1 = t1.width_nm / 2;
            let q = AABB::from_corners(
                [t1.x1_nm.min(t1.x2_nm) - hw1 - clr, t1.y1_nm.min(t1.y2_nm) - hw1 - clr],
                [t1.x1_nm.max(t1.x2_nm) + hw1 + clr, t1.y1_nm.max(t1.y2_nm) + hw1 + clr],
            );
            for hit in tree.locate_in_envelope_intersecting(&q) {
                if hit.kind == 1 && hit.idx > i {
                    let t2 = &board.traces[hit.idx];
                    if t1.layer != t2.layer || t1.net_id == t2.net_id {
                        continue;
                    }
                    let d = seg_to_seg_dist(
                        (t1.x1_nm, t1.y1_nm),
                        (t1.x2_nm, t1.y2_nm),
                        (t2.x1_nm, t2.y1_nm),
                        (t2.x2_nm, t2.y2_nm),
                    );
                    let gap = d - (t1.width_nm + t2.width_nm) as f64 / 2.0;
                    if gap < clr as f64 {
                        violations.push(DrcViolationNm {
                            code: "TRACE_TRACE_SHORT".into(),
                            severity: "error".into(),
                            entity_ids: vec![t1.id.clone(), t2.id.clone()],
                            message: format!("Trace clearance {:.3} mm < {:.3} mm", gap.max(0.0) / 1e6, clr as f64 / 1e6),
                        });
                    }
                }
            }
        }

        // 2. Trace-Pad Short
        for t in &board.traces {
            let hw = t.width_nm / 2;
            let q = AABB::from_corners(
                [t.x1_nm.min(t.x2_nm) - hw - clr, t.y1_nm.min(t.y2_nm) - hw - clr],
                [t.x1_nm.max(t.x2_nm) + hw + clr, t.y1_nm.max(t.y2_nm) + hw + clr],
            );
            for hit in tree.locate_in_envelope_intersecting(&q) {
                if hit.kind == 0 {
                    let p = &board.pads[hit.idx];
                    if p.net_id == t.net_id || !layers_overlap(&p.layer, &t.layer) {
                        continue;
                    }
                    let d = seg_to_box_dist(
                        (t.x1_nm, t.y1_nm),
                        (t.x2_nm, t.y2_nm),
                        p.x_nm - p.size_x_nm / 2,
                        p.y_nm - p.size_y_nm / 2,
                        p.x_nm + p.size_x_nm / 2,
                        p.y_nm + p.size_y_nm / 2,
                    );
                    if d - (t.width_nm as f64 / 2.0) < clr as f64 {
                        violations.push(DrcViolationNm {
                            code: "TRACE_PAD_SHORT".into(),
                            severity: "error".into(),
                            entity_ids: vec![t.id.clone(), p.id.clone()],
                            message: format!("Trace {} shorts/violates clearance to pad {}", t.id, p.id),
                        });
                    }
                }
            }
        }

        // 3 & 4. Pad-Pad Short & Drill-Pad Collision
        for (i, p1) in board.pads.iter().enumerate() {
            let hx1 = p1.size_x_nm / 2;
            let hy1 = p1.size_y_nm / 2;
            let q = AABB::from_corners(
                [p1.x_nm - hx1 - clr, p1.y_nm - hy1 - clr],
                [p1.x_nm + hx1 + clr, p1.y_nm + hy1 + clr],
            );
            for hit in tree.locate_in_envelope_intersecting(&q) {
                if hit.kind == 0 && hit.idx > i {
                    let p2 = &board.pads[hit.idx];
                    if p1.drill_nm > 0 {
                        let r = (p1.drill_nm as f64) / 2.0;
                        let d_drill = point_to_box_dist(
                            p1.x_nm,
                            p1.y_nm,
                            p2.x_nm - p2.size_x_nm / 2,
                            p2.y_nm - p2.size_y_nm / 2,
                            p2.x_nm + p2.size_x_nm / 2,
                            p2.y_nm + p2.size_y_nm / 2,
                        );
                        if d_drill < r + (clr as f64) && p1.net_id != p2.net_id {
                            violations.push(DrcViolationNm {
                                code: "DRILL_PAD_COLLISION".into(),
                                severity: "error".into(),
                                entity_ids: vec![p1.id.clone(), p2.id.clone()],
                                message: format!("Drill on {} collides with pad {}", p1.id, p2.id),
                            });
                        }
                    }
                    if p2.drill_nm > 0 {
                        let r = (p2.drill_nm as f64) / 2.0;
                        let d_drill = point_to_box_dist(
                            p2.x_nm,
                            p2.y_nm,
                            p1.x_nm - p1.size_x_nm / 2,
                            p1.y_nm - p1.size_y_nm / 2,
                            p1.x_nm + p1.size_x_nm / 2,
                            p1.y_nm + p1.size_y_nm / 2,
                        );
                        if d_drill < r + (clr as f64) && p1.net_id != p2.net_id {
                            violations.push(DrcViolationNm {
                                code: "DRILL_PAD_COLLISION".into(),
                                severity: "error".into(),
                                entity_ids: vec![p2.id.clone(), p1.id.clone()],
                                message: format!("Drill on {} collides with pad {}", p2.id, p1.id),
                            });
                        }
                    }
                    if p1.net_id != p2.net_id && layers_overlap(&p1.layer, &p2.layer) {
                        let gap = box_to_box_dist(
                            p1.x_nm - hx1,
                            p1.y_nm - hy1,
                            p1.x_nm + hx1,
                            p1.y_nm + hy1,
                            p2.x_nm - p2.size_x_nm / 2,
                            p2.y_nm - p2.size_y_nm / 2,
                            p2.x_nm + p2.size_x_nm / 2,
                            p2.y_nm + p2.size_y_nm / 2,
                        );
                        if gap < clr as f64 {
                            violations.push(DrcViolationNm {
                                code: "PAD_PAD_SHORT".into(),
                                severity: "error".into(),
                                entity_ids: vec![p1.id.clone(), p2.id.clone()],
                                message: format!("Pad {} shorts/violates clearance to pad {}", p1.id, p2.id),
                            });
                        }
                    }
                }
            }
        }

        // 5. Unplugged via-in-pad
        for via in &board.vias {
            if via.plugged {
                continue;
            }
            for pad in &board.pads {
                if !pad.is_smd {
                    continue;
                }
                if (via.x_nm - pad.x_nm).abs() <= pad.size_x_nm / 2
                    && (via.y_nm - pad.y_nm).abs() <= pad.size_y_nm / 2
                {
                    violations.push(DrcViolationNm {
                        code: "FG15_UNPLUGGED_VIA_IN_PAD".into(),
                        severity: "error".into(),
                        entity_ids: vec![via.id.clone(), pad.id.clone()],
                        message: format!("Unplugged via {} inside SMD pad {}", via.id, pad.id),
                    });
                }
            }
        }

        // 6 & 7. Courtyard OBB overlap & Edge.Cuts overhang
        let obbs: Vec<(&ComponentBoxNm, [(f64, f64); 4])> = board
            .components
            .iter()
            .map(|c| (c, obb_corners(c.x_nm, c.y_nm, c.w_nm, c.h_nm, c.rot_mdeg)))
            .collect();
        for (i, (c1, b1)) in obbs.iter().enumerate() {
            if let Some(ol) = &board.outline {
                if b1.iter().any(|&(px, py)| {
                    px < ol.min_x_nm as f64
                        || px > ol.max_x_nm as f64
                        || py < ol.min_y_nm as f64
                        || py > ol.max_y_nm as f64
                }) {
                    violations.push(DrcViolationNm {
                        code: "EDGE_CUTS_OVERHANG".into(),
                        severity: "error".into(),
                        entity_ids: vec![c1.id.clone()],
                        message: format!("Component {} courtyard overhangs Edge.Cuts", c1.id),
                    });
                }
            }
            for (c2, b2) in obbs.iter().skip(i + 1) {
                if c1.side == c2.side && obb_intersect(b1, b2) {
                    violations.push(DrcViolationNm {
                        code: "VD-DRC-COURTYARD_OVERLAP".into(),
                        severity: "error".into(),
                        entity_ids: vec![c1.id.clone(), c2.id.clone()],
                        message: format!("Courtyard overlap between {} and {}", c1.id, c2.id),
                    });
                }
            }
        }

        // 8. Sharp 90-deg / acute trace bends (acid traps)
        for i in 0..board.traces.len() {
            for j in (i + 1)..board.traces.len() {
                let a = &board.traces[i];
                let b = &board.traces[j];
                if a.layer != b.layer || a.net_id != b.net_id {
                    continue;
                }
                if let Some((va, vb)) = shared_vertex_vectors(a, b) {
                    let dot = va.0 * vb.0 + va.1 * vb.1;
                    let mag = (va.0.hypot(va.1)) * (vb.0.hypot(vb.1));
                    if mag > 0.0 {
                        let cos_ang = (dot / mag).clamp(-1.0, 1.0);
                        // Angle between outgoing vectors <= 95 deg -> sharp 90-deg or acute acid trap
                        if cos_ang >= -0.09 && cos_ang < 0.99 {
                            violations.push(DrcViolationNm {
                                code: "ACID_TRAP_90_DEG".into(),
                                severity: "warning".into(),
                                entity_ids: vec![a.id.clone(), b.id.clone()],
                                message: format!("90-deg or acute bend between {} and {}", a.id, b.id),
                            });
                        }
                    }
                }
            }
        }

        // 9. Split nets & floating GND islands across F.Cu/B.Cu/zones
        let split_nets = compute_split_nets(board);
        for (net_id, islands) in &split_nets {
            violations.push(DrcViolationNm {
                code: "VD-DRC-UNROUTED_NET".into(),
                severity: "error".into(),
                entity_ids: vec![net_id.clone()],
                message: format!("Net {} split into {} disconnected islands", net_id, islands),
            });
        }

        let has_errors = violations.iter().any(|v| v.severity == "error");
        FullCopperDrcReport {
            passed: !has_errors && violations.is_empty(),
            violations,
            split_nets,
        }
    }
}

fn compute_split_nets(board: &CopperBoardInput) -> BTreeMap<String, usize> {
    let mut nets: HashSet<&str> = HashSet::new();
    for p in &board.pads {
        if !p.net_id.is_empty() {
            nets.insert(p.net_id.as_str());
        }
    }
    let mut split = BTreeMap::new();
    for net in nets {
        let pads: Vec<&CopperPadNm> = board.pads.iter().filter(|p| p.net_id == net).collect();
        if pads.len() < 2 {
            continue;
        }
        let traces: Vec<&CopperTraceNm> = board.traces.iter().filter(|t| t.net_id == net).collect();
        let vias: Vec<&CopperViaNm> = board.vias.iter().filter(|v| v.net_id == net).collect();
        let zones: Vec<&CopperZoneNm> = board.zones.iter().filter(|z| z.net_id == net).collect();

        enum Node<'a> {
            Pad(&'a CopperPadNm),
            Trace(&'a CopperTraceNm),
            Via(&'a CopperViaNm),
            Zone(&'a CopperZoneNm),
        }
        let mut nodes: Vec<Node<'_>> = Vec::new();
        for p in &pads {
            nodes.push(Node::Pad(p));
        }
        for t in &traces {
            nodes.push(Node::Trace(t));
        }
        for v in &vias {
            nodes.push(Node::Via(v));
        }
        for z in &zones {
            nodes.push(Node::Zone(z));
        }
        let mut parent: Vec<usize> = (0..nodes.len()).collect();
        for i in 0..nodes.len() {
            for j in (i + 1)..nodes.len() {
                let connected = match (&nodes[i], &nodes[j]) {
                    (Node::Pad(p), Node::Trace(t)) | (Node::Trace(t), Node::Pad(p)) => {
                        layers_overlap(&p.layer, &t.layer)
                            && point_to_seg_dist((p.x_nm, p.y_nm), (t.x1_nm, t.y1_nm), (t.x2_nm, t.y2_nm))
                                <= 50_000.0 + (t.width_nm as f64 / 2.0) + (p.size_x_nm.max(p.size_y_nm) as f64 / 2.0)
                    }
                    (Node::Pad(p), Node::Zone(z)) | (Node::Zone(z), Node::Pad(p)) => {
                        layers_overlap(&p.layer, &z.layer)
                            && p.x_nm >= z.min_x_nm
                            && p.x_nm <= z.max_x_nm
                            && p.y_nm >= z.min_y_nm
                            && p.y_nm <= z.max_y_nm
                    }
                    (Node::Pad(p), Node::Via(v)) | (Node::Via(v), Node::Pad(p)) => {
                        !p.is_smd
                            && (p.x_nm - v.x_nm).hypot_i64(p.y_nm - v.y_nm) <= 50_000.0 + (v.diameter_nm as f64 / 2.0)
                    }
                    (Node::Trace(a), Node::Trace(b)) => {
                        a.layer == b.layer
                            && seg_to_seg_dist((a.x1_nm, a.y1_nm), (a.x2_nm, a.y2_nm), (b.x1_nm, b.y1_nm), (b.x2_nm, b.y2_nm))
                                <= 50_000.0
                    }
                    (Node::Trace(t), Node::Via(v)) | (Node::Via(v), Node::Trace(t)) => {
                        point_to_seg_dist((v.x_nm, v.y_nm), (t.x1_nm, t.y1_nm), (t.x2_nm, t.y2_nm))
                            <= 50_000.0 + (t.width_nm as f64 / 2.0)
                    }
                    (Node::Via(v), Node::Zone(z)) | (Node::Zone(z), Node::Via(v)) => {
                        (v.start_layer == z.layer || v.end_layer == z.layer || v.start_layer == "*.Cu")
                            && v.x_nm >= z.min_x_nm
                            && v.x_nm <= z.max_x_nm
                            && v.y_nm >= z.min_y_nm
                            && v.y_nm <= z.max_y_nm
                    }
                    _ => false,
                };
                if connected {
                    uf_union(&mut parent, i, j);
                }
            }
        }
        let pad_roots: HashSet<usize> = (0..pads.len()).map(|i| uf_find(&mut parent, i)).collect();
        if pad_roots.len() > 1 {
            split.insert(net.to_string(), pad_roots.len());
        }
    }
    split
}

trait HypotI64 {
    fn hypot_i64(self, other: Self) -> f64;
}
impl HypotI64 for i64 {
    fn hypot_i64(self, other: Self) -> f64 {
        (self as f64).hypot(other as f64)
    }
}

fn uf_find(parent: &mut [usize], mut x: usize) -> usize {
    while parent[x] != x {
        parent[x] = parent[parent[x]];
        x = parent[x];
    }
    x
}

fn uf_union(parent: &mut [usize], a: usize, b: usize) {
    let ra = uf_find(parent, a);
    let rb = uf_find(parent, b);
    if ra != rb {
        parent[rb] = ra;
    }
}

fn layers_overlap(a: &str, b: &str) -> bool {
    a == b || a.contains('*') || b.contains('*')
}

fn shared_vertex_vectors(a: &CopperTraceNm, b: &CopperTraceNm) -> Option<((f64, f64), (f64, f64))> {
    let tol = 25_000i64;
    let pts_a = [(a.x1_nm, a.y1_nm, a.x2_nm, a.y2_nm), (a.x2_nm, a.y2_nm, a.x1_nm, a.y1_nm)];
    let pts_b = [(b.x1_nm, b.y1_nm, b.x2_nm, b.y2_nm), (b.x2_nm, b.y2_nm, b.x1_nm, b.y1_nm)];
    for &(ax, ay, ax2, ay2) in &pts_a {
        for &(bx, by, bx2, by2) in &pts_b {
            if (ax - bx).abs() <= tol && (ay - by).abs() <= tol {
                return Some((
                    ((ax2 - ax) as f64, (ay2 - ay) as f64),
                    ((bx2 - bx) as f64, (by2 - by) as f64),
                ));
            }
        }
    }
    None
}

fn point_to_seg_dist(p: (Nm, Nm), a: (Nm, Nm), b: (Nm, Nm)) -> f64 {
    let dx = (b.0 - a.0) as f64;
    let dy = (b.1 - a.1) as f64;
    let l2 = dx * dx + dy * dy;
    if l2 <= 1e-9 {
        return ((p.0 - a.0) as f64).hypot((p.1 - a.1) as f64);
    }
    let t = (((p.0 - a.0) as f64 * dx + (p.1 - a.1) as f64 * dy) / l2).clamp(0.0, 1.0);
    let proj_x = a.0 as f64 + t * dx;
    let proj_y = a.1 as f64 + t * dy;
    (p.0 as f64 - proj_x).hypot(p.1 as f64 - proj_y)
}

fn seg_to_seg_dist(a1: (Nm, Nm), a2: (Nm, Nm), b1: (Nm, Nm), b2: (Nm, Nm)) -> f64 {
    if segs_intersect(a1, a2, b1, b2) {
        return 0.0;
    }
    point_to_seg_dist(a1, b1, b2)
        .min(point_to_seg_dist(a2, b1, b2))
        .min(point_to_seg_dist(b1, a1, a2))
        .min(point_to_seg_dist(b2, a1, a2))
}

fn segs_intersect(a1: (Nm, Nm), a2: (Nm, Nm), b1: (Nm, Nm), b2: (Nm, Nm)) -> bool {
    let ccw = |p1: (Nm, Nm), p2: (Nm, Nm), p3: (Nm, Nm)| -> i128 {
        (p2.0 - p1.0) as i128 * (p3.1 - p1.1) as i128 - (p2.1 - p1.1) as i128 * (p3.0 - p1.0) as i128
    };
    let d1 = ccw(b1, b2, a1);
    let d2 = ccw(b1, b2, a2);
    let d3 = ccw(a1, a2, b1);
    let d4 = ccw(a1, a2, b2);
    ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))
}

fn point_to_box_dist(px: Nm, py: Nm, x1: Nm, y1: Nm, x2: Nm, y2: Nm) -> f64 {
    let dx = if px < x1 { (x1 - px) as f64 } else if px > x2 { (px - x2) as f64 } else { 0.0 };
    let dy = if py < y1 { (y1 - py) as f64 } else if py > y2 { (py - y2) as f64 } else { 0.0 };
    dx.hypot(dy)
}

fn box_to_box_dist(ax1: Nm, ay1: Nm, ax2: Nm, ay2: Nm, bx1: Nm, by1: Nm, bx2: Nm, by2: Nm) -> f64 {
    let dx = if ax2 < bx1 { (bx1 - ax2) as f64 } else if bx2 < ax1 { (ax1 - bx2) as f64 } else { 0.0 };
    let dy = if ay2 < by1 { (by1 - ay2) as f64 } else if by2 < ay1 { (ay1 - by2) as f64 } else { 0.0 };
    dx.hypot(dy)
}

fn seg_to_box_dist(a: (Nm, Nm), b: (Nm, Nm), x1: Nm, y1: Nm, x2: Nm, y2: Nm) -> f64 {
    let edges = [((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))];
    let mut best = point_to_box_dist(a.0, a.1, x1, y1, x2, y2)
        .min(point_to_box_dist(b.0, b.1, x1, y1, x2, y2));
    for &(e1, e2) in &edges {
        best = best.min(seg_to_seg_dist(a, b, e1, e2));
    }
    best
}

fn obb_corners(cx: Nm, cy: Nm, w: Nm, h: Nm, rot_mdeg: i32) -> [(f64, f64); 4] {
    let rad = (rot_mdeg as f64 / 1000.0).to_radians();
    let (s, c) = rad.sin_cos();
    let hw = w as f64 / 2.0;
    let hh = h as f64 / 2.0;
    let pts = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)];
    [
        (cx as f64 + pts[0].0 * c - pts[0].1 * s, cy as f64 + pts[0].0 * s + pts[0].1 * c),
        (cx as f64 + pts[1].0 * c - pts[1].1 * s, cy as f64 + pts[1].0 * s + pts[1].1 * c),
        (cx as f64 + pts[2].0 * c - pts[2].1 * s, cy as f64 + pts[2].0 * s + pts[2].1 * c),
        (cx as f64 + pts[3].0 * c - pts[3].1 * s, cy as f64 + pts[3].0 * s + pts[3].1 * c),
    ]
}

fn obb_intersect(a: &[(f64, f64); 4], b: &[(f64, f64); 4]) -> bool {
    let mut axes = [(0.0f64, 0.0f64); 4];
    for (idx, poly) in [(0usize, a), (2usize, b)] {
        for k in 0..2 {
            let p1 = poly[k];
            let p2 = poly[(k + 1) % 4];
            let ex = p2.0 - p1.0;
            let ey = p2.1 - p1.1;
            let n = ex.hypot(ey).max(1.0);
            axes[idx + k] = (-ey / n, ex / n);
        }
    }
    for &(ax, ay) in &axes {
        let (mut min_a, mut max_a) = (f64::INFINITY, f64::NEG_INFINITY);
        let (mut min_b, mut max_b) = (f64::INFINITY, f64::NEG_INFINITY);
        for &(x, y) in a {
            let p = x * ax + y * ay;
            min_a = min_a.min(p);
            max_a = max_a.max(p);
        }
        for &(x, y) in b {
            let p = x * ax + y * ay;
            min_b = min_b.min(p);
            max_b = max_b.max(p);
        }
        if max_a <= min_b || max_b <= min_a {
            return false;
        }
    }
    true
}
