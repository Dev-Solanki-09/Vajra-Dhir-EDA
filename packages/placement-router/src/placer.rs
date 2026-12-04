use rand::Rng;
use rand_chacha::rand_core::SeedableRng;
use rand_chacha::ChaCha8Rng;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::f64::consts::PI;

pub type Nm = i64;
pub type Mdeg = i32;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlacerComponent {
    pub id: String,
    pub refdes: String,
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub width_nm: Nm,
    pub height_nm: Nm,
    pub rot_mdeg: Mdeg,
    pub power_diss_mw: f64,
    pub locked: bool,
    /// Optional local courtyard polygon vertices `[dx_nm, dy_nm]` in CCW/CW order.
    /// When empty, defaults to rectangle centered at origin with `(width_nm, height_nm)`.
    #[serde(default)]
    pub courtyard_polygon_nm: Vec<[Nm; 2]>,
    /// Optional discrete allowed rotations in millidegrees. Empty = unrestricted.
    #[serde(default)]
    pub allowed_rotations_mdeg: Vec<Mdeg>,
}

impl PlacerComponent {
    pub fn rect(
        id: impl Into<String>,
        refdes: impl Into<String>,
        x_nm: Nm,
        y_nm: Nm,
        width_nm: Nm,
        height_nm: Nm,
        rot_mdeg: Mdeg,
        power_diss_mw: f64,
        locked: bool,
    ) -> Self {
        Self {
            id: id.into(),
            refdes: refdes.into(),
            x_nm,
            y_nm,
            width_nm,
            height_nm,
            rot_mdeg,
            power_diss_mw,
            locked,
            courtyard_polygon_nm: Vec::new(),
            allowed_rotations_mdeg: Vec::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlacerPin {
    pub comp_id: String,
    pub offset_x_nm: Nm,
    pub offset_y_nm: Nm,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlacerNet {
    pub id: String,
    pub pins: Vec<PlacerPin>,
    pub weight: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct KeepoutZone {
    pub min_x_nm: Nm,
    pub min_y_nm: Nm,
    pub max_x_nm: Nm,
    pub max_y_nm: Nm,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlacerConfig {
    pub board_width_nm: Nm,
    pub board_height_nm: Nm,
    pub rng_seed: u64,
    pub initial_temp: f64,
    pub final_temp: f64,
    pub cooling_rate: f64,
    pub steps_per_temp: usize,
    pub alpha_hpwl: f64,
    pub beta_overlap: f64,
    pub gamma_thermal: f64,
    pub delta_keepout: f64,
    #[serde(default = "default_w_cong")]
    pub w_cong: f64,
}

fn default_w_cong() -> f64 {
    10.0
}

impl Default for PlacerConfig {
    fn default() -> Self {
        Self {
            board_width_nm: 100_000_000, // 100 mm
            board_height_nm: 80_000_000, // 80 mm
            rng_seed: 42,
            initial_temp: 1000.0,
            final_temp: 0.1,
            cooling_rate: 0.95,
            steps_per_temp: 50,
            alpha_hpwl: 1.0,
            beta_overlap: 50.0,
            gamma_thermal: 0.05,
            delta_keepout: 100.0,
            w_cong: default_w_cong(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum ViolationKind {
    OutOfBoardBounds,
    ComponentOverlap,
    KeepoutIntersection,
    LockedEntityMoved,
    DisallowedOrientation,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlacementViolation {
    pub kind: ViolationKind,
    pub component_id: String,
    pub other_id: Option<String>,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlacementMetrics {
    pub initial_cost: f64,
    pub final_cost: f64,
    pub final_hpwl_nm: u64,
    pub overlap_count: usize,
    pub iterations_completed: usize,
    pub is_legal: bool,
    pub violations: Vec<PlacementViolation>,
}

fn transform_point_nm(x_nm: Nm, y_nm: Nm, lx_nm: Nm, ly_nm: Nm, rot_mdeg: Mdeg) -> [Nm; 2] {
    let norm = rot_mdeg.rem_euclid(360_000);
    let (rx, ry) = match norm {
        0 => (lx_nm, ly_nm),
        90_000 => (-ly_nm, lx_nm),
        180_000 => (-lx_nm, -ly_nm),
        270_000 => (ly_nm, -lx_nm),
        _ => {
            let rad = (norm as f64) * (PI / 180_000.0);
            let (s, c) = rad.sin_cos();
            let fx = (lx_nm as f64) * c - (ly_nm as f64) * s;
            let fy = (lx_nm as f64) * s + (ly_nm as f64) * c;
            (fx.round() as Nm, fy.round() as Nm)
        }
    };
    [x_nm + rx, y_nm + ry]
}

pub fn component_world_polygon(c: &PlacerComponent) -> Vec<[Nm; 2]> {
    if c.courtyard_polygon_nm.len() >= 3 {
        c.courtyard_polygon_nm
            .iter()
            .map(|pt| transform_point_nm(c.x_nm, c.y_nm, pt[0], pt[1], c.rot_mdeg))
            .collect()
    } else {
        let hw = c.width_nm / 2;
        let hh = c.height_nm / 2;
        [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]]
            .iter()
            .map(|pt| transform_point_nm(c.x_nm, c.y_nm, pt[0], pt[1], c.rot_mdeg))
            .collect()
    }
}

pub fn polygon_aabb(poly: &[[Nm; 2]]) -> (Nm, Nm, Nm, Nm) {
    let mut min_x = i64::MAX;
    let mut min_y = i64::MAX;
    let mut max_x = i64::MIN;
    let mut max_y = i64::MIN;
    for pt in poly {
        min_x = min_x.min(pt[0]);
        min_y = min_y.min(pt[1]);
        max_x = max_x.max(pt[0]);
        max_y = max_y.max(pt[1]);
    }
    (min_x, min_y, max_x, max_y)
}

fn keepout_polygon(k: &KeepoutZone) -> [[Nm; 2]; 4] {
    [
        [k.min_x_nm, k.min_y_nm],
        [k.max_x_nm, k.min_y_nm],
        [k.max_x_nm, k.max_y_nm],
        [k.min_x_nm, k.max_y_nm],
    ]
}

fn polygon_centroid(poly: &[[Nm; 2]]) -> (f64, f64) {
    let n = poly.len().max(1) as f64;
    let (sx, sy) = poly
        .iter()
        .fold((0.0_f64, 0.0_f64), |(ax, ay), p| (ax + p[0] as f64, ay + p[1] as f64));
    (sx / n, sy / n)
}

fn project_poly(poly: &[[Nm; 2]], ax: f64, ay: f64) -> (f64, f64) {
    let mut mn = f64::INFINITY;
    let mut mx = f64::NEG_INFINITY;
    for pt in poly {
        let p = (pt[0] as f64) * ax + (pt[1] as f64) * ay;
        mn = mn.min(p);
        mx = mx.max(p);
    }
    (mn, mx)
}

/// Separating Axis Theorem (SAT) overlap test returning Minimum Translation Vector `(dx, dy)`
/// that shifts polygon `a` out of polygon `b` (`None` if separated).
pub fn polygons_overlap_mtv(a: &[[Nm; 2]], b: &[[Nm; 2]]) -> Option<(f64, f64)> {
    if a.len() < 3 || b.len() < 3 {
        return None;
    }
    let (ax0, ay0, ax1, ay1) = polygon_aabb(a);
    let (bx0, by0, bx1, by1) = polygon_aabb(b);
    if ax1 <= bx0 || bx1 <= ax0 || ay1 <= by0 || by1 <= ay0 {
        return None;
    }

    let mut min_overlap = f64::INFINITY;
    let mut best_axis = (1.0_f64, 0.0_f64);

    for poly in [a, b] {
        let m = poly.len();
        for i in 0..m {
            let p1 = poly[i];
            let p2 = poly[(i + 1) % m];
            let ex = (p2[0] - p1[0]) as f64;
            let ey = (p2[1] - p1[1]) as f64;
            let len = ex.hypot(ey);
            if len <= 1e-6 {
                continue;
            }
            let nx = -ey / len;
            let ny = ex / len;
            let (a_min, a_max) = project_poly(a, nx, ny);
            let (b_min, b_max) = project_poly(b, nx, ny);
            let overlap = a_max.min(b_max) - a_min.max(b_min);
            if overlap <= 1.0 {
                return None;
            }
            if overlap < min_overlap {
                min_overlap = overlap;
                best_axis = (nx, ny);
            }
        }
    }

    let (ca_x, ca_y) = polygon_centroid(a);
    let (cb_x, cb_y) = polygon_centroid(b);
    let d_cx = ca_x - cb_x;
    let d_cy = ca_y - cb_y;
    let dot = d_cx * best_axis.0 + d_cy * best_axis.1;
    let sign = if dot >= 0.0 { 1.0 } else { -1.0 };
    Some((best_axis.0 * min_overlap * sign, best_axis.1 * min_overlap * sign))
}

/// Hard-constraint placement legality verifier checking bounds, courtyard overlaps, keepouts,
/// orientation rules, and immutable locked component coordinates.
pub fn verify_placement_legality(
    components: &[PlacerComponent],
    keepouts: &[KeepoutZone],
    config: &PlacerConfig,
    initial_snapshot: Option<&[PlacerComponent]>,
) -> Result<(), Vec<PlacementViolation>> {
    let mut violations: Vec<PlacementViolation> = Vec::new();
    let polys: Vec<Vec<[Nm; 2]>> = components.iter().map(component_world_polygon).collect();
    let aabbs: Vec<(Nm, Nm, Nm, Nm)> = polys.iter().map(|p| polygon_aabb(p)).collect();

    if let Some(orig) = initial_snapshot {
        let orig_map: HashMap<&str, &PlacerComponent> =
            orig.iter().map(|c| (c.id.as_str(), c)).collect();
        for c in components {
            if c.locked {
                if let Some(prev) = orig_map.get(c.id.as_str()) {
                    if c.x_nm != prev.x_nm || c.y_nm != prev.y_nm || c.rot_mdeg != prev.rot_mdeg {
                        violations.push(PlacementViolation {
                            kind: ViolationKind::LockedEntityMoved,
                            component_id: c.id.clone(),
                            other_id: None,
                            detail: format!("Locked component {} was mutated", c.refdes),
                        });
                    }
                }
            }
        }
    }

    for (idx, c) in components.iter().enumerate() {
        let (x0, y0, x1, y1) = aabbs[idx];
        if x0 < 0 || y0 < 0 || x1 > config.board_width_nm || y1 > config.board_height_nm {
            violations.push(PlacementViolation {
                kind: ViolationKind::OutOfBoardBounds,
                component_id: c.id.clone(),
                other_id: None,
                detail: format!(
                    "{} AABB [{x0},{y0}..{x1},{y1}] exceeds board [0,0..{},{}]",
                    c.refdes, config.board_width_nm, config.board_height_nm
                ),
            });
        }
        if !c.allowed_rotations_mdeg.is_empty()
            && !c
                .allowed_rotations_mdeg
                .iter()
                .any(|&r| r.rem_euclid(360_000) == c.rot_mdeg.rem_euclid(360_000))
        {
            violations.push(PlacementViolation {
                kind: ViolationKind::DisallowedOrientation,
                component_id: c.id.clone(),
                other_id: None,
                detail: format!("{} rotation {} mdeg not in allowed set", c.refdes, c.rot_mdeg),
            });
        }
        for (k_idx, kz) in keepouts.iter().enumerate() {
            let kpoly = keepout_polygon(kz);
            if polygons_overlap_mtv(&polys[idx], &kpoly).is_some() {
                violations.push(PlacementViolation {
                    kind: ViolationKind::KeepoutIntersection,
                    component_id: c.id.clone(),
                    other_id: Some(format!("keepout-{k_idx}")),
                    detail: format!("{} intersects keepout-{k_idx}", c.refdes),
                });
            }
        }
    }

    // Spatial sweep: sort component indices by AABB min_x so non-overlapping pairs break early
    let mut order: Vec<usize> = (0..components.len()).collect();
    order.sort_by_key(|&i| aabbs[i].0);
    for a_pos in 0..order.len() {
        let i = order[a_pos];
        let a_max_x = aabbs[i].2;
        for &j in &order[(a_pos + 1)..] {
            if aabbs[j].0 >= a_max_x {
                break;
            }
            if polygons_overlap_mtv(&polys[i], &polys[j]).is_some() {
                let (lo, hi) = if i < j { (i, j) } else { (j, i) };
                violations.push(PlacementViolation {
                    kind: ViolationKind::ComponentOverlap,
                    component_id: components[lo].id.clone(),
                    other_id: Some(components[hi].id.clone()),
                    detail: format!(
                        "Courtyard overlap between {} and {}",
                        components[lo].refdes, components[hi].refdes
                    ),
                });
            }
        }
    }

    if violations.is_empty() {
        Ok(())
    } else {
        Err(violations)
    }
}

pub struct SimulatedAnnealingPlacer {
    config: PlacerConfig,
}

impl SimulatedAnnealingPlacer {
    pub fn new(config: PlacerConfig) -> Self {
        Self { config }
    }

    fn build_index_map(components: &[PlacerComponent]) -> HashMap<&str, usize> {
        components
            .iter()
            .enumerate()
            .map(|(i, c)| (c.id.as_str(), i))
            .collect()
    }

    fn clamp_inside_board(&self, c: &mut PlacerComponent) {
        let poly = component_world_polygon(c);
        let (x0, y0, x1, y1) = polygon_aabb(&poly);
        let dx = if x0 < 0 {
            -x0
        } else if x1 > self.config.board_width_nm {
            self.config.board_width_nm - x1
        } else {
            0
        };
        let dy = if y0 < 0 {
            -y0
        } else if y1 > self.config.board_height_nm {
            self.config.board_height_nm - y1
        } else {
            0
        };
        c.x_nm += dx;
        c.y_nm += dy;
    }

    /// Run the simulated annealing placer on unlocked components.
    /// Invariant: Components with locked = true are NEVER perturbed or moved.
    pub fn place(
        &self,
        components: &mut [PlacerComponent],
        nets: &[PlacerNet],
        keepouts: &[KeepoutZone],
    ) -> PlacementMetrics {
        let mut rng = ChaCha8Rng::seed_from_u64(self.config.rng_seed);
        let initial_snapshot = components.to_vec();

        let initial_cost = self.evaluate_cost(components, nets, keepouts);
        let mut current_cost = initial_cost;
        let mut best_cost = current_cost;
        let mut best_state = components.to_vec();

        let mut temp = self.config.initial_temp;
        let mut iterations = 0;

        let movable_indices: Vec<usize> = components
            .iter()
            .enumerate()
            .filter(|(_, c)| !c.locked)
            .map(|(idx, _)| idx)
            .collect();

        if movable_indices.is_empty() {
            let violations = verify_placement_legality(
                components,
                keepouts,
                &self.config,
                Some(&initial_snapshot),
            )
            .err()
            .unwrap_or_default();
            return PlacementMetrics {
                initial_cost,
                final_cost: initial_cost,
                final_hpwl_nm: self.calculate_hpwl(components, nets),
                overlap_count: self.count_overlaps(components),
                iterations_completed: 0,
                is_legal: violations.is_empty(),
                violations,
            };
        }

        while temp > self.config.final_temp {
            for _ in 0..self.config.steps_per_temp {
                iterations += 1;

                let pick = rng.gen_range(0..movable_indices.len());
                let comp_idx = movable_indices[pick];

                let old_x = components[comp_idx].x_nm;
                let old_y = components[comp_idx].y_nm;
                let old_rot = components[comp_idx].rot_mdeg;

                let max_delta = ((temp / self.config.initial_temp) * 20_000_000.0).max(500_000.0) as i64;
                let dx = rng.gen_range(-max_delta..=max_delta);
                let dy = rng.gen_range(-max_delta..=max_delta);

                components[comp_idx].x_nm = old_x + dx;
                components[comp_idx].y_nm = old_y + dy;

                if rng.gen_bool(0.1) {
                    if components[comp_idx].allowed_rotations_mdeg.is_empty() {
                        components[comp_idx].rot_mdeg = (old_rot + 90_000) % 360_000;
                    } else {
                        let r_pick = rng.gen_range(0..components[comp_idx].allowed_rotations_mdeg.len());
                        components[comp_idx].rot_mdeg = components[comp_idx].allowed_rotations_mdeg[r_pick];
                    }
                }
                self.clamp_inside_board(&mut components[comp_idx]);

                let candidate_cost = self.evaluate_cost(components, nets, keepouts);
                let delta_cost = candidate_cost - current_cost;

                let accept = if delta_cost < 0.0 {
                    true
                } else {
                    let prob = (-delta_cost / temp).exp();
                    rng.gen_bool(prob.clamp(0.0, 1.0))
                };

                if accept {
                    current_cost = candidate_cost;
                    if current_cost < best_cost {
                        best_cost = current_cost;
                        best_state = components.to_vec();
                    }
                } else {
                    components[comp_idx].x_nm = old_x;
                    components[comp_idx].y_nm = old_y;
                    components[comp_idx].rot_mdeg = old_rot;
                }
            }

            temp *= self.config.cooling_rate;
        }

        components.clone_from_slice(&best_state);
        self.legalize_unlocked_components(components, keepouts);

        let violations = verify_placement_legality(
            components,
            keepouts,
            &self.config,
            Some(&initial_snapshot),
        )
        .err()
        .unwrap_or_default();

        PlacementMetrics {
            initial_cost,
            final_cost: self.evaluate_cost(components, nets, keepouts),
            final_hpwl_nm: self.calculate_hpwl(components, nets),
            overlap_count: self.count_overlaps(components),
            iterations_completed: iterations,
            is_legal: violations.is_empty(),
            violations,
        }
    }

    pub fn evaluate_cost(
        &self,
        components: &[PlacerComponent],
        nets: &[PlacerNet],
        keepouts: &[KeepoutZone],
    ) -> f64 {
        let comp_map = Self::build_index_map(components);
        let polys: Vec<Vec<[Nm; 2]>> = components.iter().map(component_world_polygon).collect();
        let aabbs: Vec<(Nm, Nm, Nm, Nm)> = polys.iter().map(|p| polygon_aabb(p)).collect();

        let hpwl = self.calculate_hpwl_with_map(components, nets, &comp_map) as f64 / 1_000_000.0;
        let overlap_penalty = self.calculate_overlap_penalty_geom(&polys, &aabbs);
        let thermal_penalty = self.calculate_thermal_penalty(components);
        let keepout_penalty = self.calculate_keepout_penalty_geom(&polys, keepouts);
        let congestion_penalty = self.calculate_congestion_penalty_with_map(components, nets, &comp_map);
        let decap_penalty = self.calculate_decoupling_proximity_penalty_with_map(components, nets, &comp_map);

        self.config.alpha_hpwl * hpwl
            + self.config.beta_overlap * overlap_penalty
            + self.config.gamma_thermal * thermal_penalty
            + self.config.delta_keepout * keepout_penalty
            + self.config.w_cong * congestion_penalty
            + 2.5 * decap_penalty
    }

    /// Multi-axis (X/Y SAT MTV) iterative projection legalizer separating unlocked overlaps
    /// and keepout intersections while clamping inside rotated board bounds and preserving locks.
    pub fn legalize_unlocked_components(
        &self,
        components: &mut [PlacerComponent],
        keepouts: &[KeepoutZone],
    ) {
        let n = components.len();
        let pad = 250_000_f64;
        for _pass in 0..24 {
            let mut moved = false;
            for c in components.iter_mut() {
                if !c.locked {
                    let before = (c.x_nm, c.y_nm);
                    self.clamp_inside_board(c);
                    if (c.x_nm, c.y_nm) != before {
                        moved = true;
                    }
                }
            }

            // Eject unlocked components out of keepout zones along SAT MTV
            for c in components.iter_mut() {
                if c.locked {
                    continue;
                }
                for kz in keepouts {
                    let poly = component_world_polygon(c);
                    let kpoly = keepout_polygon(kz);
                    if let Some((mx, my)) = polygons_overlap_mtv(&poly, &kpoly) {
                        let norm = mx.hypot(my).max(1.0);
                        c.x_nm += (mx + (mx / norm) * pad).round() as Nm;
                        c.y_nm += (my + (my / norm) * pad).round() as Nm;
                        self.clamp_inside_board(c);
                        moved = true;
                    }
                }
            }

            // Separate overlapping component pairs along multi-axis SAT MTV
            for i in 0..n {
                for j in (i + 1)..n {
                    let pi = component_world_polygon(&components[i]);
                    let pj = component_world_polygon(&components[j]);
                    if let Some((mx, my)) = polygons_overlap_mtv(&pi, &pj) {
                        let norm = mx.hypot(my).max(1.0);
                        let push_x = (mx + (mx / norm) * pad).round() as Nm;
                        let push_y = (my + (my / norm) * pad).round() as Nm;
                        match (components[i].locked, components[j].locked) {
                            (true, true) => {}
                            (false, true) => {
                                components[i].x_nm += push_x;
                                components[i].y_nm += push_y;
                                self.clamp_inside_board(&mut components[i]);
                                moved = true;
                            }
                            (true, false) => {
                                components[j].x_nm -= push_x;
                                components[j].y_nm -= push_y;
                                self.clamp_inside_board(&mut components[j]);
                                moved = true;
                            }
                            (false, false) => {
                                components[i].x_nm += push_x / 2;
                                components[i].y_nm += push_y / 2;
                                components[j].x_nm -= push_x - push_x / 2;
                                components[j].y_nm -= push_y - push_y / 2;
                                self.clamp_inside_board(&mut components[i]);
                                self.clamp_inside_board(&mut components[j]);
                                moved = true;
                            }
                        }
                    }
                }
            }

            if !moved {
                break;
            }
        }
    }

    /// Deterministically nudges unlocked overlapping components apart without moving locked parts.
    pub fn legalize_unlocked_overlaps(&self, components: &mut [PlacerComponent]) {
        self.legalize_unlocked_components(components, &[]);
    }

    pub fn calculate_decoupling_proximity_penalty(
        &self,
        components: &[PlacerComponent],
        nets: &[PlacerNet],
    ) -> f64 {
        let comp_map = Self::build_index_map(components);
        self.calculate_decoupling_proximity_penalty_with_map(components, nets, &comp_map)
    }

    fn calculate_decoupling_proximity_penalty_with_map(
        &self,
        components: &[PlacerComponent],
        nets: &[PlacerNet],
        comp_map: &HashMap<&str, usize>,
    ) -> f64 {
        let mut penalty = 0.0;
        for net in nets {
            let ic_pins: Vec<&PlacerComponent> = net
                .pins
                .iter()
                .filter_map(|p| comp_map.get(p.comp_id.as_str()).map(|&i| &components[i]))
                .filter(|c| c.refdes.starts_with('U'))
                .collect();
            if ic_pins.is_empty() {
                continue;
            }
            for p in &net.pins {
                if let Some(&idx) = comp_map.get(p.comp_id.as_str()) {
                    let cap = &components[idx];
                    if !cap.refdes.starts_with('C') {
                        continue;
                    }
                    let min_dist_mm = ic_pins
                        .iter()
                        .map(|ic| {
                            let dx = (cap.x_nm - ic.x_nm) as f64 / 1_000_000.0;
                            let dy = (cap.y_nm - ic.y_nm) as f64 / 1_000_000.0;
                            dx.hypot(dy)
                        })
                        .fold(f64::INFINITY, f64::min);
                    if min_dist_mm > 5.0 {
                        penalty += min_dist_mm - 5.0;
                    }
                }
            }
        }
        penalty
    }

    fn calculate_hpwl(&self, components: &[PlacerComponent], nets: &[PlacerNet]) -> u64 {
        let comp_map = Self::build_index_map(components);
        self.calculate_hpwl_with_map(components, nets, &comp_map)
    }

    fn calculate_hpwl_with_map(
        &self,
        components: &[PlacerComponent],
        nets: &[PlacerNet],
        comp_map: &HashMap<&str, usize>,
    ) -> u64 {
        let mut total_hpwl: u64 = 0;

        for net in nets {
            if net.pins.len() < 2 {
                continue;
            }
            let mut min_x = i64::MAX;
            let mut max_x = i64::MIN;
            let mut min_y = i64::MAX;
            let mut max_y = i64::MIN;

            for pin in &net.pins {
                if let Some(&idx) = comp_map.get(pin.comp_id.as_str()) {
                    let comp = &components[idx];
                    let [pin_x, pin_y] = transform_point_nm(
                        comp.x_nm,
                        comp.y_nm,
                        pin.offset_x_nm,
                        pin.offset_y_nm,
                        comp.rot_mdeg,
                    );
                    min_x = min_x.min(pin_x);
                    max_x = max_x.max(pin_x);
                    min_y = min_y.min(pin_y);
                    max_y = max_y.max(pin_y);
                }
            }

            if min_x <= max_x && min_y <= max_y {
                let net_hpwl = (max_x - min_x) + (max_y - min_y);
                total_hpwl += (net_hpwl as f64 * net.weight) as u64;
            }
        }

        total_hpwl
    }

    fn calculate_overlap_penalty_geom(
        &self,
        polys: &[Vec<[Nm; 2]>],
        aabbs: &[(Nm, Nm, Nm, Nm)],
    ) -> f64 {
        let mut order: Vec<usize> = (0..polys.len()).collect();
        order.sort_by_key(|&i| aabbs[i].0);

        let mut penalty = 0.0;
        for a_pos in 0..order.len() {
            let i = order[a_pos];
            let a_max_x = aabbs[i].2;
            for &j in &order[(a_pos + 1)..] {
                if aabbs[j].0 >= a_max_x {
                    break;
                }
                if let Some((mx, my)) = polygons_overlap_mtv(&polys[i], &polys[j]) {
                    let depth_mm = mx.hypot(my) / 1_000_000.0;
                    penalty += depth_mm * depth_mm;
                }
            }
        }
        penalty
    }

    fn count_overlaps(&self, components: &[PlacerComponent]) -> usize {
        let polys: Vec<Vec<[Nm; 2]>> = components.iter().map(component_world_polygon).collect();
        let aabbs: Vec<(Nm, Nm, Nm, Nm)> = polys.iter().map(|p| polygon_aabb(p)).collect();
        let mut order: Vec<usize> = (0..polys.len()).collect();
        order.sort_by_key(|&i| aabbs[i].0);

        let mut count = 0;
        for a_pos in 0..order.len() {
            let i = order[a_pos];
            let a_max_x = aabbs[i].2;
            for &j in &order[(a_pos + 1)..] {
                if aabbs[j].0 >= a_max_x {
                    break;
                }
                if polygons_overlap_mtv(&polys[i], &polys[j]).is_some() {
                    count += 1;
                }
            }
        }
        count
    }

    fn calculate_thermal_penalty(&self, components: &[PlacerComponent]) -> f64 {
        let mut penalty = 0.0;
        let hot_comps: Vec<&PlacerComponent> =
            components.iter().filter(|c| c.power_diss_mw > 500.0).collect();

        for i in 0..hot_comps.len() {
            for j in (i + 1)..hot_comps.len() {
                let c1 = hot_comps[i];
                let c2 = hot_comps[j];
                let dx = (c1.x_nm - c2.x_nm) as f64;
                let dy = (c1.y_nm - c2.y_nm) as f64;
                let dist_mm = dx.hypot(dy) / 1_000_000.0;
                if dist_mm < 20.0 {
                    penalty += (20.0 - dist_mm) * (c1.power_diss_mw + c2.power_diss_mw) / 1000.0;
                }
            }
        }
        penalty
    }

    fn calculate_keepout_penalty_geom(
        &self,
        polys: &[Vec<[Nm; 2]>],
        keepouts: &[KeepoutZone],
    ) -> f64 {
        let mut penalty = 0.0;
        for poly in polys {
            for k in keepouts {
                let kpoly = keepout_polygon(k);
                if let Some((mx, my)) = polygons_overlap_mtv(poly, &kpoly) {
                    let depth_mm = mx.hypot(my) / 1_000_000.0;
                    penalty += depth_mm * 100.0;
                }
            }
        }
        penalty
    }

    pub fn calculate_congestion_penalty(
        &self,
        components: &[PlacerComponent],
        nets: &[PlacerNet],
    ) -> f64 {
        let comp_map = Self::build_index_map(components);
        self.calculate_congestion_penalty_with_map(components, nets, &comp_map)
    }

    fn calculate_congestion_penalty_with_map(
        &self,
        components: &[PlacerComponent],
        nets: &[PlacerNet],
        comp_map: &HashMap<&str, usize>,
    ) -> f64 {
        const GRID_N: usize = 8;
        let mut grid = [0.0_f64; GRID_N * GRID_N];
        let bw = self.config.board_width_nm.max(1) as f64;
        let bh = self.config.board_height_nm.max(1) as f64;

        for net in nets {
            if net.pins.len() < 2 {
                continue;
            }
            let mut min_x = i64::MAX;
            let mut max_x = i64::MIN;
            let mut min_y = i64::MAX;
            let mut max_y = i64::MIN;
            for pin in &net.pins {
                if let Some(&idx) = comp_map.get(pin.comp_id.as_str()) {
                    let comp = &components[idx];
                    let [px, py] = transform_point_nm(
                        comp.x_nm,
                        comp.y_nm,
                        pin.offset_x_nm,
                        pin.offset_y_nm,
                        comp.rot_mdeg,
                    );
                    min_x = min_x.min(px);
                    max_x = max_x.max(px);
                    min_y = min_y.min(py);
                    max_y = max_y.max(py);
                }
            }
            if min_x <= max_x && min_y <= max_y {
                let gx0 = (((min_x as f64 / bw) * GRID_N as f64).floor() as isize)
                    .clamp(0, GRID_N as isize - 1) as usize;
                let gx1 = (((max_x as f64 / bw) * GRID_N as f64).floor() as isize)
                    .clamp(0, GRID_N as isize - 1) as usize;
                let gy0 = (((min_y as f64 / bh) * GRID_N as f64).floor() as isize)
                    .clamp(0, GRID_N as isize - 1) as usize;
                let gy1 = (((max_y as f64 / bh) * GRID_N as f64).floor() as isize)
                    .clamp(0, GRID_N as isize - 1) as usize;
                let cells = ((gx1 - gx0 + 1) * (gy1 - gy0 + 1)) as f64;
                let demand = net.weight / cells.sqrt();
                for gx in gx0..=gx1 {
                    for gy in gy0..=gy1 {
                        grid[gy * GRID_N + gx] += demand;
                    }
                }
            }
        }

        grid.iter()
            .filter(|&&d| d > 1.0)
            .map(|&d| (d - 1.0) * (d - 1.0))
            .sum()
    }
}
