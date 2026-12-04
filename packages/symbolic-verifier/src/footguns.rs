use serde::{Deserialize, Serialize};
use vd_component_kg::{MlccDeratingEngine, MlccSpec, ProvenanceStatus};
use vd_ir::model::*;

pub type TraceFootgunInput<'a> = (&'a str, &'a str, Vec<(i64, i64)>, bool);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum FindingSeverity {
    Fatal,
    Error,
    Warning,
    Advisory,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum FootgunKind {
    Fg01MlccDcBiasCollapse,
    Fg02InductorSaturation,
    Fg03FloatingCmosInputs,
    Fg04MissingDecouplingCaps,
    Fg05SplitGroundCrossing,
    Fg06I2cPullupRiseTime,
    Fg07ReversePolarityThermal,
    Fg08McuBootStrapping,
    Fg09CrystalLoadCapMismatch,
    Fg10ThermalJunctionExceedance,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FootgunFinding {
    pub kind: FootgunKind,
    pub severity: FindingSeverity,
    pub title: String,
    pub affected_entities: Vec<String>,
    pub explanation: String,
    pub remedy: String,
    pub mathematical_proof: String,
}

pub struct FootgunChecker;

impl FootgunChecker {
    /// 1. MLCC DC-bias collapse (> 50% loss at operating voltage)
    pub fn check_mlcc_dc_bias(
        refdes: &str,
        entity_id: &str,
        spec: &MlccSpec,
        operating_voltage_v: f64,
    ) -> Option<FootgunFinding> {
        let derating = MlccDeratingEngine::calculate_effective_capacitance(spec, operating_voltage_v);
        if derating.derating_percentage > 50.0 || derating.provenance_status == ProvenanceStatus::Unknown {
            Some(FootgunFinding {
                kind: FootgunKind::Fg01MlccDcBiasCollapse,
                severity: FindingSeverity::Error,
                title: format!("MLCC DC-Bias Capacitance Collapse on {}", refdes),
                affected_entities: vec![entity_id.to_string()],
                explanation: format!(
                    "Nominal capacitance {:.2}uF derated to {:.2}uF ({:.1}% loss) at operating voltage {:.2}V.",
                    spec.nominal_capacitance_uf,
                    derating.effective_capacitance_uf,
                    derating.derating_percentage,
                    operating_voltage_v
                ),
                remedy: "Upsize component case footprint (e.g. 0603 -> 0805), select higher voltage rating, or switch to X7R/C0G dielectric.".into(),
                mathematical_proof: format!(
                    "{} (< 0.5 * C_nom = {:.3} uF)",
                    derating.formula_note,
                    spec.nominal_capacitance_uf * 0.5
                ),
            })
        } else {
            None
        }
    }

    /// 2. Inductor saturation (I_peak > I_sat)
    pub fn check_inductor_saturation(
        refdes: &str,
        entity_id: &str,
        i_load_a: f64,
        ripple_ratio: f64,
        i_sat_rated_a: f64,
    ) -> Option<FootgunFinding> {
        let delta_i = i_load_a * ripple_ratio;
        let i_peak = i_load_a + (delta_i / 2.0);

        if i_peak > i_sat_rated_a {
            Some(FootgunFinding {
                kind: FootgunKind::Fg02InductorSaturation,
                severity: FindingSeverity::Fatal,
                title: format!("Inductor Core Saturation Hazard on {}", refdes),
                affected_entities: vec![entity_id.to_string()],
                explanation: format!(
                    "Calculated peak inductor current {:.2}A exceeds rated saturation current I_sat = {:.2}A.",
                    i_peak, i_sat_rated_a
                ),
                remedy: "Select an inductor with higher saturation rating (at least 20-30% margin above I_peak).".into(),
                mathematical_proof: format!(
                    "I_peak = I_load + (delta_I / 2) = {:.2}A + ({:.2}A / 2) = {:.2}A > I_sat ({:.2}A)",
                    i_load_a, delta_i, i_peak, i_sat_rated_a
                ),
            })
        } else {
            None
        }
    }

    /// 3. Floating CMOS inputs
    pub fn check_floating_input(
        refdes: &str,
        pin_name: &str,
        entity_id: &str,
        is_input: bool,
        is_connected: bool,
        has_internal_pull: bool,
    ) -> Option<FootgunFinding> {
        if is_input && !is_connected && !has_internal_pull {
            Some(FootgunFinding {
                kind: FootgunKind::Fg03FloatingCmosInputs,
                severity: FindingSeverity::Error,
                title: format!("Floating CMOS Input on {}.{}", refdes, pin_name),
                affected_entities: vec![entity_id.to_string()],
                explanation: format!(
                    "Pin {}.{} is a high-impedance CMOS digital input with no net connection and no internal pull resistor.",
                    refdes, pin_name
                ),
                remedy: "Tie pin to VDD/GND or add a 10k pull-up/pull-down resistor to prevent high shoot-through current.".into(),
                mathematical_proof: "Z_in -> inf, V_gate undefined in 0.3*Vdd..0.7*Vdd forbidden band.".into(),
            })
        } else {
            None
        }
    }

    /// 4. Missing local ceramic decoupling within 2.0 mm (2_000_000 nm)
    #[allow(clippy::too_many_arguments)]
    pub fn check_decoupling_distance(
        ic_refdes: &str,
        ic_id: &str,
        power_pin_x_nm: Nm,
        power_pin_y_nm: Nm,
        cap_refdes: Option<&str>,
        cap_id: Option<&str>,
        cap_x_nm: Option<Nm>,
        cap_y_nm: Option<Nm>,
    ) -> Option<FootgunFinding> {
        let max_allowed_distance_nm: Nm = 2_000_000; // 2.0 mm

        match (cap_refdes, cap_id, cap_x_nm, cap_y_nm) {
            (Some(c_ref), Some(c_id), Some(cx), Some(cy)) => {
                let dx = (power_pin_x_nm - cx) as f64;
                let dy = (power_pin_y_nm - cy) as f64;
                let dist_nm = (dx * dx + dy * dy).sqrt() as Nm;

                if dist_nm > max_allowed_distance_nm {
                    let dist_mm = dist_nm as f64 / 1_000_000.0;
                    Some(FootgunFinding {
                        kind: FootgunKind::Fg04MissingDecouplingCaps,
                        severity: FindingSeverity::Warning,
                        title: format!("Decoupling Capacitor {} Too Far from {}", c_ref, ic_refdes),
                        affected_entities: vec![ic_id.to_string(), c_id.to_string()],
                        explanation: format!(
                            "Capacitor {} is located {:.2} mm away from power pin (max recommended is 2.00 mm).",
                            c_ref, dist_mm
                        ),
                        remedy: "Relocate decoupling capacitor closer to IC power pin to minimize trace loop inductance.".into(),
                        mathematical_proof: format!(
                            "d = sqrt((x1-x2)^2 + (y1-y2)^2) = {:.2} mm > 2.00 mm threshold (L_loop ~= 1nH/mm)",
                            dist_mm
                        ),
                    })
                } else {
                    None
                }
            }
            _ => Some(FootgunFinding {
                kind: FootgunKind::Fg04MissingDecouplingCaps,
                severity: FindingSeverity::Error,
                title: format!("Missing Decoupling Capacitor on {}", ic_refdes),
                affected_entities: vec![ic_id.to_string()],
                explanation: format!("Power pin on {} has no associated local ceramic decoupling capacitor.", ic_refdes),
                remedy: "Place a 100nF ceramic capacitor within 2 mm of the power pin directly to ground plane.".into(),
                mathematical_proof: "Loop inductance L_loop -> inf without local decoupling.".into(),
            }),
        }
    }

    /// 5. Split ground plane crossing
    pub fn check_split_plane_crossing(
        net_name: &str,
        track_id: &str,
        crosses_void_plane: bool,
    ) -> Option<FootgunFinding> {
        if crosses_void_plane {
            Some(FootgunFinding {
                kind: FootgunKind::Fg05SplitGroundCrossing,
                severity: FindingSeverity::Fatal,
                title: format!("High-Speed Signal {} Crosses Split Reference Plane", net_name),
                affected_entities: vec![track_id.to_string()],
                explanation: format!(
                    "High-speed trace on net '{}' passes over an aperture, split, or void in its adjacent reference plane.",
                    net_name
                ),
                remedy: "Reroute trace over contiguous copper reference plane or stitch ground planes with stitching vias/capacitors.".into(),
                mathematical_proof: "Return current loop area A >> 0 causes severe radiated emissions (EMI) and Z0 surge.".into(),
            })
        } else {
            None
        }
    }

    /// 6. I²C bus pull-up rise time violation: tr = 0.8473 * Rp * Cb
    pub fn check_i2c_rise_time(
        bus_name: &str,
        bus_id: &str,
        r_pullup_ohm: f64,
        c_bus_pf: f64,
        is_fast_mode: bool,
    ) -> Option<FootgunFinding> {
        let c_bus_f = c_bus_pf * 1e-12;
        let t_rise_ns = 0.8473 * r_pullup_ohm * c_bus_f * 1e9;
        let max_t_rise_ns = if is_fast_mode { 300.0 } else { 1000.0 };

        if t_rise_ns > max_t_rise_ns {
            let mode_str = if is_fast_mode { "Fast Mode (400kHz)" } else { "Standard Mode (100kHz)" };
            Some(FootgunFinding {
                kind: FootgunKind::Fg06I2cPullupRiseTime,
                severity: FindingSeverity::Error,
                title: format!("I2C Bus {} Rise Time Violation ({})", bus_name, mode_str),
                affected_entities: vec![bus_id.to_string()],
                explanation: format!(
                    "Calculated rise time tr = {:.1} ns exceeds maximum permitted {:.0} ns for {}.",
                    t_rise_ns, max_t_rise_ns, mode_str
                ),
                remedy: format!(
                    "Decrease pull-up resistor from {:.1}k to maximum {:.1}k to satisfy rise time limit.",
                    r_pullup_ohm / 1000.0,
                    (max_t_rise_ns * 1e-9 / (0.8473 * c_bus_f)) / 1000.0
                ),
                mathematical_proof: format!(
                    "tr = 0.8473 * Rp * Cb = 0.8473 * {:.0} * {:.1}pF = {:.1} ns > {:.0} ns",
                    r_pullup_ohm, c_bus_pf, t_rise_ns, max_t_rise_ns
                ),
            })
        } else {
            None
        }
    }

    /// 7. Reverse polarity protection diode thermal dissipation
    pub fn check_reverse_polarity_diode(
        refdes: &str,
        entity_id: &str,
        v_forward_v: f64,
        i_load_a: f64,
        r_theta_ja: f64,
        ambient_temp_c: f64,
        max_junction_c: f64,
    ) -> Option<FootgunFinding> {
        let p_diss_w = v_forward_v * i_load_a;
        let t_junction_c = ambient_temp_c + (p_diss_w * r_theta_ja);

        if t_junction_c > max_junction_c {
            Some(FootgunFinding {
                kind: FootgunKind::Fg07ReversePolarityThermal,
                severity: FindingSeverity::Fatal,
                title: format!("Thermal Overload on Reverse Polarity Diode {}", refdes),
                affected_entities: vec![entity_id.to_string()],
                explanation: format!(
                    "Power dissipation Pd = {:.2}W causes estimated junction temp Tj = {:.1}°C, exceeding max rating {:.0}°C.",
                    p_diss_w, t_junction_c, max_junction_c
                ),
                remedy: "Replace series diode with P-channel MOSFET or dedicated ideal diode controller to reduce conduction loss.".into(),
                mathematical_proof: format!(
                    "Pd = Vf * I = {:.2}V * {:.2}A = {:.2}W; Tj = Ta + Pd*Rth = {:.1}C + ({:.2}W * {:.0}) = {:.1}C > {:.0}C",
                    v_forward_v, i_load_a, p_diss_w, ambient_temp_c, p_diss_w, r_theta_ja, t_junction_c, max_junction_c
                ),
            })
        } else {
            None
        }
    }

    /// 8. MCU GPIO boot strapping pin conflict
    pub fn check_mcu_boot_strap(
        mcu_refdes: &str,
        mcu_id: &str,
        pin_name: &str,
        is_pulled_high: bool,
        required_boot_state: bool,
    ) -> Option<FootgunFinding> {
        if is_pulled_high != required_boot_state {
            let state_str = if is_pulled_high { "HIGH" } else { "LOW" };
            let req_str = if required_boot_state { "HIGH" } else { "LOW" };
            Some(FootgunFinding {
                kind: FootgunKind::Fg08McuBootStrapping,
                severity: FindingSeverity::Fatal,
                title: format!("MCU Boot Strapping Failure on {}.{}", mcu_refdes, pin_name),
                affected_entities: vec![mcu_id.to_string()],
                explanation: format!(
                    "Boot pin {}.{} is pulled {} at reset, but normal execution requires {}.",
                    mcu_refdes, pin_name, state_str, req_str
                ),
                remedy: format!("Change external pull resistor on {} to pull it {} for normal boot.", pin_name, req_str),
                mathematical_proof: format!("Boot pin state {} != required reset vector {}.", state_str, req_str),
            })
        } else {
            None
        }
    }

    /// 9. Crystal oscillator load capacitance mismatch: CL = (C1*C2)/(C1+C2) + Cstray
    pub fn check_crystal_load_caps(
        crystal_refdes: &str,
        crystal_id: &str,
        c1_pf: f64,
        c2_pf: f64,
        c_stray_pf: f64,
        spec_cl_pf: f64,
    ) -> Option<FootgunFinding> {
        let c_load_calc = ((c1_pf * c2_pf) / (c1_pf + c2_pf)) + c_stray_pf;
        let delta_cl = (c_load_calc - spec_cl_pf).abs();

        if delta_cl > 2.0 {
            Some(FootgunFinding {
                kind: FootgunKind::Fg09CrystalLoadCapMismatch,
                severity: FindingSeverity::Warning,
                title: format!("Crystal Load Capacitance Mismatch on {}", crystal_refdes),
                affected_entities: vec![crystal_id.to_string()],
                explanation: format!(
                    "Effective load capacitance CL = {:.2} pF differs from crystal rated CL = {:.2} pF by {:.2} pF (threshold: 2.0 pF).",
                    c_load_calc, spec_cl_pf, delta_cl
                ),
                remedy: format!(
                    "Adjust load capacitors C1 and C2 so that (C1*C2)/(C1+C2) + {:.1}pF ~= {:.1}pF.",
                    c_stray_pf, spec_cl_pf
                ),
                mathematical_proof: format!(
                    "CL = (C1*C2)/(C1+C2) + Cstray = ({:.1}*{:.1})/({:.1}+{:.1}) + {:.1} = {:.2} pF != {:.1} pF",
                    c1_pf, c2_pf, c1_pf, c2_pf, c_stray_pf, c_load_calc, spec_cl_pf
                ),
            })
        } else {
            None
        }
    }

    /// 10. Maximum junction temperature exceedance: Tj = Ta + Pd * Rth_ja
    pub fn check_junction_temp(
        refdes: &str,
        entity_id: &str,
        power_diss_w: f64,
        r_theta_ja: f64,
        ambient_temp_c: f64,
        max_junction_c: f64,
    ) -> Option<FootgunFinding> {
        let tj = ambient_temp_c + (power_diss_w * r_theta_ja);

        if tj > max_junction_c {
            Some(FootgunFinding {
                kind: FootgunKind::Fg10ThermalJunctionExceedance,
                severity: FindingSeverity::Fatal,
                title: format!("Junction Temperature Overload on {}", refdes),
                affected_entities: vec![entity_id.to_string()],
                explanation: format!(
                    "Component {} reaches estimated junction temperature {:.1}°C, exceeding max absolute rating {:.0}°C.",
                    refdes, tj, max_junction_c
                ),
                remedy: "Add thermal copper pour with vias, reduce operating power, or attach a heatsink.".into(),
                mathematical_proof: format!(
                    "Tj = Ta + Pd*Rth_ja = {:.1}C + ({:.3}W * {:.1}C/W) = {:.1}C > {:.0}C",
                    ambient_temp_c, power_diss_w, r_theta_ja, tj, max_junction_c
                ),
            })
        } else {
            None
        }
    }

    /// Geometry-derived Fg05 evaluator: detects high-speed trace polylines intersecting void/split ground polygons.
    /// `traces`: `(net_name, track_id, points_nm, is_high_speed)`.
    pub fn audit_traces_over_void_zones(
        traces: &[TraceFootgunInput<'_>],
        void_polygons: &[Vec<(i64, i64)>],
    ) -> Vec<FootgunFinding> {
        let mut out = Vec::new();
        for (net_name, track_id, pts, is_high_speed) in traces {
            if !*is_high_speed || pts.len() < 2 {
                continue;
            }
            let crosses = void_polygons
                .iter()
                .any(|poly| poly.len() >= 3 && polyline_intersects_polygon_nm(pts, poly));
            if let Some(finding) = Self::check_split_plane_crossing(net_name, track_id, crosses) {
                out.push(finding);
            }
        }
        out
    }

    /// Connectivity-derived Fg03 evaluator from `(refdes, pin_name, entity_id, is_input, is_connected, has_internal_pull)`.
    pub fn audit_floating_cmos_pins(
        pins: &[(&str, &str, &str, bool, bool, bool)],
    ) -> Vec<FootgunFinding> {
        pins.iter()
            .filter_map(|&(refdes, pin_name, eid, is_in, conn, pull)| {
                Self::check_floating_input(refdes, pin_name, eid, is_in, conn, pull)
            })
            .collect()
    }

    /// Connectivity-derived Fg08 evaluator from `(mcu_refdes, mcu_id, pin_name, pull_state_opt, required_state)`.
    /// Missing pull (`None`) or wrong pull state triggers a boot strapping finding.
    pub fn audit_mcu_boot_straps(
        strapping_pins: &[(&str, &str, &str, Option<bool>, bool)],
    ) -> Vec<FootgunFinding> {
        let mut out = Vec::new();
        for &(refdes, eid, pin_name, pull_state, required_state) in strapping_pins {
            match pull_state {
                None => out.push(FootgunFinding {
                    kind: FootgunKind::Fg08McuBootStrapping,
                    severity: FindingSeverity::Fatal,
                    title: format!("Unstrapped MCU Boot Pin {}.{}", refdes, pin_name),
                    affected_entities: vec![eid.to_string()],
                    explanation: format!(
                        "Boot strapping pin {}.{} lacks an external pull resistor.",
                        refdes, pin_name
                    ),
                    remedy: format!(
                        "Add a 10k pull resistor on {} pulling to {} state.",
                        pin_name,
                        if required_state { "HIGH" } else { "LOW" }
                    ),
                    mathematical_proof: "Boot pin net has 0 pull resistor bindings (floating at reset).".into(),
                }),
                Some(actual) => {
                    if let Some(f) = Self::check_mcu_boot_strap(refdes, eid, pin_name, actual, required_state) {
                        out.push(f);
                    }
                }
            }
        }
        out
    }
}

fn point_in_polygon_nm(pt: (i64, i64), poly: &[(i64, i64)]) -> bool {
    let mut inside = false;
    let n = poly.len();
    let mut j = n - 1;
    let (px, py) = (pt.0 as f64, pt.1 as f64);
    for i in 0..n {
        let (xi, yi) = (poly[i].0 as f64, poly[i].1 as f64);
        let (xj, yj) = (poly[j].0 as f64, poly[j].1 as f64);
        if ((yi > py) != (yj > py)) && (px < (xj - xi) * (py - yi) / (yj - yi) + xi) {
            inside = !inside;
        }
        j = i;
    }
    inside
}

fn orient_nm(a: (i64, i64), b: (i64, i64), c: (i64, i64)) -> i128 {
    let abx = (b.0 - a.0) as i128;
    let aby = (b.1 - a.1) as i128;
    let acx = (c.0 - a.0) as i128;
    let acy = (c.1 - a.1) as i128;
    abx * acy - aby * acx
}

fn on_segment_nm(a: (i64, i64), b: (i64, i64), p: (i64, i64)) -> bool {
    p.0 >= a.0.min(b.0)
        && p.0 <= a.0.max(b.0)
        && p.1 >= a.1.min(b.1)
        && p.1 <= a.1.max(b.1)
}

fn segments_intersect_nm(a: (i64, i64), b: (i64, i64), c: (i64, i64), d: (i64, i64)) -> bool {
    let min_ab_x = a.0.min(b.0);
    let max_ab_x = a.0.max(b.0);
    let min_cd_x = c.0.min(d.0);
    let max_cd_x = c.0.max(d.0);
    let min_ab_y = a.1.min(b.1);
    let max_ab_y = a.1.max(b.1);
    let min_cd_y = c.1.min(d.1);
    let max_cd_y = c.1.max(d.1);
    if max_ab_x < min_cd_x || max_cd_x < min_ab_x || max_ab_y < min_cd_y || max_cd_y < min_ab_y {
        return false;
    }
    let o1 = orient_nm(a, b, c);
    let o2 = orient_nm(a, b, d);
    let o3 = orient_nm(c, d, a);
    let o4 = orient_nm(c, d, b);
    if ((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) && ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0)) {
        return true;
    }
    (o1 == 0 && on_segment_nm(a, b, c))
        || (o2 == 0 && on_segment_nm(a, b, d))
        || (o3 == 0 && on_segment_nm(c, d, a))
        || (o4 == 0 && on_segment_nm(c, d, b))
}

fn polyline_intersects_polygon_nm(pts: &[(i64, i64)], poly: &[(i64, i64)]) -> bool {
    for &p in pts {
        if point_in_polygon_nm(p, poly) {
            return true;
        }
    }
    for win in pts.windows(2) {
        let a = win[0];
        let b = win[1];
        let mid = ((a.0 + b.0) / 2, (a.1 + b.1) / 2);
        if point_in_polygon_nm(mid, poly) {
            return true;
        }
        for i in 0..poly.len() {
            let c = poly[i];
            let d = poly[(i + 1) % poly.len()];
            if segments_intersect_nm(a, b, c, d) {
                return true;
            }
        }
    }
    false
}
