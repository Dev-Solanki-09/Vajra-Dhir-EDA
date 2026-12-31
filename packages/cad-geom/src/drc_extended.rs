//! Extended integer-nm DRC checks (`S2.03.b`):
//! exact diagonal segment-to-segment intersection/distance (`i128`),
//! intentional `is_net_tie` bridge exemption, copper balance auditing,
//! and MLCC flex-crack edge-clearance auditing.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub type Nm = i64;

/// A planar copper trace segment in signed integer nanometers.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TraceSegNm {
    pub id: String,
    pub net_id: String,
    pub layer: String,
    pub x1_nm: Nm,
    pub y1_nm: Nm,
    pub x2_nm: Nm,
    pub y2_nm: Nm,
    pub width_nm: Nm,
}

/// Intentional net-tie component explicitly bridging two distinct nets.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct NetTieBridge {
    pub refdes: String,
    pub net_a: String,
    pub net_b: String,
    pub is_net_tie: bool,
}

/// Per-layer copper fill coverage entry (in square nanometers).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LayerCopperArea {
    pub layer: String,
    pub copper_area_nm2: u128,
    pub board_area_nm2: u128,
}

/// MLCC ceramic capacitor placement descriptor for flex-crack checking.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct MlccPlacement {
    pub refdes: String,
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub body_len_nm: Nm,
    pub body_wid_nm: Nm,
    /// Rotation in millidegrees (`0..360_000`; `0`/`180_000` = long axis along X).
    pub rot_mdeg: i32,
}

/// Axis-aligned board/V-score edge bounds in nanometers.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct BoardEdgeNm {
    pub min_x_nm: Nm,
    pub min_y_nm: Nm,
    pub max_x_nm: Nm,
    pub max_y_nm: Nm,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ExtendedDrcFinding {
    pub code: String,
    pub severity: String,
    pub entity_ids: Vec<String>,
    pub message: String,
}

fn orient_i128(ax: Nm, ay: Nm, bx: Nm, by: Nm, cx: Nm, cy: Nm) -> i128 {
    let abx = (bx as i128) - (ax as i128);
    let aby = (by as i128) - (ay as i128);
    let acx = (cx as i128) - (ax as i128);
    let acy = (cy as i128) - (ay as i128);
    abx * acy - aby * acx
}

fn on_segment(ax: Nm, ay: Nm, bx: Nm, by: Nm, px: Nm, py: Nm) -> bool {
    px >= ax.min(bx) && px <= ax.max(bx) && py >= ay.min(by) && py <= ay.max(by)
}

/// Exact integer `i128` closed-segment intersection test (catches diagonal X-crossings
/// even when midpoints are far apart).
#[must_use]
pub fn segments_intersect_i128(
    a1: (Nm, Nm),
    a2: (Nm, Nm),
    b1: (Nm, Nm),
    b2: (Nm, Nm),
) -> bool {
    let o1 = orient_i128(a1.0, a1.1, a2.0, a2.1, b1.0, b1.1);
    let o2 = orient_i128(a1.0, a1.1, a2.0, a2.1, b2.0, b2.1);
    let o3 = orient_i128(b1.0, b1.1, b2.0, b2.1, a1.0, a1.1);
    let o4 = orient_i128(b1.0, b1.1, b2.0, b2.1, a2.0, a2.1);

    if ((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) && ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0)) {
        return true;
    }
    if o1 == 0 && on_segment(a1.0, a1.1, a2.0, a2.1, b1.0, b1.1) {
        return true;
    }
    if o2 == 0 && on_segment(a1.0, a1.1, a2.0, a2.1, b2.0, b2.1) {
        return true;
    }
    if o3 == 0 && on_segment(b1.0, b1.1, b2.0, b2.1, a1.0, a1.1) {
        return true;
    }
    if o4 == 0 && on_segment(b1.0, b1.1, b2.0, b2.1, a2.0, a2.1) {
        return true;
    }
    false
}

fn point_to_seg_dist_nm(p: (Nm, Nm), s1: (Nm, Nm), s2: (Nm, Nm)) -> f64 {
    let dx = (s2.0 - s1.0) as f64;
    let dy = (s2.1 - s1.1) as f64;
    let len_sq = dx * dx + dy * dy;
    if len_sq == 0.0 {
        return ((p.0 - s1.0) as f64).hypot((p.1 - s1.1) as f64);
    }
    let t = (((p.0 - s1.0) as f64 * dx + (p.1 - s1.1) as f64 * dy) / len_sq).clamp(0.0, 1.0);
    let proj_x = s1.0 as f64 + t * dx;
    let proj_y = s1.1 as f64 + t * dy;
    (p.0 as f64 - proj_x).hypot(p.1 as f64 - proj_y)
}

/// Centerline distance in nanometers between two segments (`0.0` when intersecting).
#[must_use]
pub fn seg_to_seg_distance_nm(a1: (Nm, Nm), a2: (Nm, Nm), b1: (Nm, Nm), b2: (Nm, Nm)) -> f64 {
    if segments_intersect_i128(a1, a2, b1, b2) {
        return 0.0;
    }
    point_to_seg_dist_nm(a1, b1, b2)
        .min(point_to_seg_dist_nm(a2, b1, b2))
        .min(point_to_seg_dist_nm(b1, a1, a2))
        .min(point_to_seg_dist_nm(b2, a1, a2))
}

/// Check trace-to-trace shorts & clearances, honoring explicit `is_net_tie` bridges.
#[must_use]
pub fn check_trace_clearance_with_net_ties(
    traces: &[TraceSegNm],
    net_ties: &[NetTieBridge],
    min_clearance_nm: Nm,
) -> Vec<ExtendedDrcFinding> {
    let mut allowed_pairs: BTreeSet<(String, String)> = BTreeSet::new();
    for tie in net_ties {
        if tie.is_net_tie {
            let (a, b) = if tie.net_a <= tie.net_b {
                (tie.net_a.clone(), tie.net_b.clone())
            } else {
                (tie.net_b.clone(), tie.net_a.clone())
            };
            allowed_pairs.insert((a, b));
        }
    }

    let mut findings = Vec::new();
    for i in 0..traces.len() {
        for j in (i + 1)..traces.len() {
            let a = &traces[i];
            let b = &traces[j];
            if a.layer != b.layer || a.net_id == b.net_id {
                continue;
            }
            let pair = if a.net_id <= b.net_id {
                (a.net_id.clone(), b.net_id.clone())
            } else {
                (b.net_id.clone(), a.net_id.clone())
            };
            if allowed_pairs.contains(&pair) {
                continue;
            }
            let dist = seg_to_seg_distance_nm(
                (a.x1_nm, a.y1_nm),
                (a.x2_nm, a.y2_nm),
                (b.x1_nm, b.y1_nm),
                (b.x2_nm, b.y2_nm),
            );
            let edge_gap = dist - (a.width_nm as f64 + b.width_nm as f64) * 0.5;
            if edge_gap < min_clearance_nm as f64 {
                let code = if dist == 0.0 || edge_gap <= 0.0 {
                    "TRACE_SHORT"
                } else {
                    "TRACE_CLEARANCE_VIOLATION"
                };
                findings.push(ExtendedDrcFinding {
                    code: code.to_string(),
                    severity: "error".to_string(),
                    entity_ids: vec![a.id.clone(), b.id.clone()],
                    message: format!(
                        "{} between {} ({}) and {} ({}) on {}: edge gap {:.0} nm < {} nm",
                        code, a.id, a.net_id, b.id, b.net_id, a.layer, edge_gap, min_clearance_nm
                    ),
                });
            }
        }
    }
    findings
}

/// Audit opposing symmetric copper layer balance (e.g., Top vs Bottom, In1 vs In2).
/// Flags an imbalance whenever percentage-point coverage delta exceeds `max_delta_pct`.
#[must_use]
pub fn audit_copper_balance(
    top: &LayerCopperArea,
    bottom: &LayerCopperArea,
    max_delta_pct: f64,
) -> Option<ExtendedDrcFinding> {
    if top.board_area_nm2 == 0 || bottom.board_area_nm2 == 0 {
        return None;
    }
    let top_pct = (top.copper_area_nm2 as f64 / top.board_area_nm2 as f64) * 100.0;
    let bot_pct = (bottom.copper_area_nm2 as f64 / bottom.board_area_nm2 as f64) * 100.0;
    let delta = (top_pct - bot_pct).abs();
    if delta > max_delta_pct {
        Some(ExtendedDrcFinding {
            code: "COPPER_IMBALANCE".to_string(),
            severity: "warning".to_string(),
            entity_ids: vec![top.layer.clone(), bottom.layer.clone()],
            message: format!(
                "Copper imbalance between {} ({top_pct:.1}%) and {} ({bot_pct:.1}%): delta {delta:.1}% > {max_delta_pct:.1}%",
                top.layer, bottom.layer
            ),
        })
    } else {
        None
    }
}

/// Audit MLCC ceramic capacitor proximity to board/V-score edges to prevent flex cracking.
/// Flags capacitors within `min_edge_clearance_nm`, escalating severity when the long axis
/// is perpendicular to the nearest edge (parallel to flex bend line risk).
#[must_use]
pub fn audit_mlcc_flex(
    caps: &[MlccPlacement],
    edge: BoardEdgeNm,
    min_edge_clearance_nm: Nm,
) -> Vec<ExtendedDrcFinding> {
    let mut findings = Vec::new();
    for cap in caps {
        let half_len = cap.body_len_nm / 2;
        let half_wid = cap.body_wid_nm / 2;
        let norm = cap.rot_mdeg.rem_euclid(180_000);
        let horiz = !(45_000..=135_000).contains(&norm);
        let (hx, hy) = if horiz {
            (half_len, half_wid)
        } else {
            (half_wid, half_len)
        };
        let d_left = (cap.x_nm - hx) - edge.min_x_nm;
        let d_right = edge.max_x_nm - (cap.x_nm + hx);
        let d_bottom = (cap.y_nm - hy) - edge.min_y_nm;
        let d_top = edge.max_y_nm - (cap.y_nm + hy);

        let nearest_x = d_left.min(d_right);
        let nearest_y = d_bottom.min(d_top);
        let nearest = nearest_x.min(nearest_y);

        if nearest < min_edge_clearance_nm {
            // Long axis perpendicular to nearest edge carries highest bend-stress crack risk.
            let perp_to_edge = (nearest_x <= nearest_y && horiz) || (nearest_y < nearest_x && !horiz);
            let severity = if perp_to_edge { "error" } else { "warning" };
            findings.push(ExtendedDrcFinding {
                code: "MLCC_FLEX_RISK".to_string(),
                severity: severity.to_string(),
                entity_ids: vec![cap.refdes.clone()],
                message: format!(
                    "MLCC {} edge clearance {} nm < {} nm (long_axis_perp={})",
                    cap.refdes, nearest, min_edge_clearance_nm, perp_to_edge
                ),
            });
        }
    }
    findings
}
