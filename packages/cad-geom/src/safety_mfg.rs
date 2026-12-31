//! Safety isolation (IEC 60664-1 / 62368-1 Clause 5.4), rigid-flex bend radius (IPC-2223),
//! Pre-EMC split-plane & stitch-via audit, IPC-7351B courtyard sizing, and IPC-D-356A
//! Gerber-to-CAD netlist parity checks (`S2.03.c`).

use crate::drc_extended::{segments_intersect_i128, Nm};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum PollutionDegree {
    Pd1,
    Pd2,
    Pd3,
    Pd4,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum CtiGroup {
    I,
    II,
    IIIa,
    IIIb,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum InsulationClass {
    Functional,
    Basic,
    Supplementary,
    Reinforced,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct IsolationRequest {
    pub working_vrms: u32,
    pub base_clearance_nm: Nm,
    pub pollution_degree: PollutionDegree,
    pub cti_group: CtiGroup,
    pub insulation: InsulationClass,
    pub altitude_m: u32,
    pub measured_clearance_nm: Nm,
    pub measured_direct_creepage_nm: Nm,
    /// Effective slot detour creepage (only credited if `slot_width_nm` meets PD minimum).
    pub slot_width_nm: Nm,
    pub slot_detour_creepage_nm: Nm,
    pub via_wall_to_wall_nm: Option<Nm>,
    pub min_caf_pitch_nm: Option<Nm>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct IsolationReport {
    pub clause: String,
    pub altitude_multiplier_x100: u32,
    pub required_clearance_nm: Nm,
    pub required_creepage_nm: Nm,
    pub effective_creepage_nm: Nm,
    pub slot_credited: bool,
    pub caf_risk: bool,
    pub passed: bool,
    pub reasons: Vec<String>,
}

/// Piecewise IEC 60664-1 Table A.2 altitude multiplier scaled by 100 (e.g. `148` = `1.48x` at 5000 m).
#[must_use]
pub fn altitude_multiplier_x100(altitude_m: u32) -> u32 {
    if altitude_m <= 2000 {
        100
    } else if altitude_m <= 3000 {
        100 + ((altitude_m - 2000) * 14) / 1000
    } else if altitude_m <= 4000 {
        114 + ((altitude_m - 3000) * 15) / 1000
    } else if altitude_m <= 5000 {
        129 + ((altitude_m - 4000) * 19) / 1000
    } else {
        148 + ((altitude_m - 5000) * 20) / 1000
    }
}

/// Minimum milled slot width per IEC 60664-1 for surface creepage credit.
#[must_use]
pub fn min_effective_slot_width_nm(pd: PollutionDegree) -> Nm {
    match pd {
        PollutionDegree::Pd1 => 250_000,   // 0.25 mm
        PollutionDegree::Pd2 => 1_000_000, // 1.00 mm
        PollutionDegree::Pd3 => 1_500_000, // 1.50 mm
        PollutionDegree::Pd4 => 2_500_000, // 2.50 mm
    }
}

/// Evaluate air clearance, CTI/PD surface creepage with slot-width credit, and CAF risk.
#[must_use]
pub fn evaluate_isolation(req: &IsolationRequest) -> IsolationReport {
    let mult_x100 = altitude_multiplier_x100(req.altitude_m);
    let ins_mult: i128 = match req.insulation {
        InsulationClass::Reinforced => 2,
        InsulationClass::Functional | InsulationClass::Basic | InsulationClass::Supplementary => 1,
    };

    let req_clearance_nm =
        (((req.base_clearance_nm as i128) * (mult_x100 as i128) + 99) / 100) as Nm;

    // Conservative base creepage floor scaled by CTI group and Pollution Degree.
    let base_creep_nm: i128 = match (req.pollution_degree, req.cti_group) {
        (PollutionDegree::Pd1, _) => (req.working_vrms as i128) * 3_000,
        (PollutionDegree::Pd2, CtiGroup::I) => (req.working_vrms as i128) * 5_000,
        (PollutionDegree::Pd2, CtiGroup::II) => (req.working_vrms as i128) * 7_100,
        (PollutionDegree::Pd2, CtiGroup::IIIa | CtiGroup::IIIb) => {
            (req.working_vrms as i128) * 10_000
        }
        (PollutionDegree::Pd3, CtiGroup::I) => (req.working_vrms as i128) * 12_800,
        (PollutionDegree::Pd3, CtiGroup::II) => (req.working_vrms as i128) * 14_400,
        (PollutionDegree::Pd3, CtiGroup::IIIa | CtiGroup::IIIb) => {
            (req.working_vrms as i128) * 16_000
        }
        (PollutionDegree::Pd4, _) => (req.working_vrms as i128) * 20_000,
    };
    let req_creepage_nm = (base_creep_nm.max(req_clearance_nm as i128) * ins_mult) as Nm;

    let slot_min = min_effective_slot_width_nm(req.pollution_degree);
    let slot_credited = req.slot_width_nm >= slot_min && req.slot_detour_creepage_nm > 0;
    let effective_creepage_nm = if slot_credited {
        req.measured_direct_creepage_nm.max(req.slot_detour_creepage_nm)
    } else {
        req.measured_direct_creepage_nm
    };

    let caf_risk = match (req.via_wall_to_wall_nm, req.min_caf_pitch_nm) {
        (Some(actual), Some(min_req)) => actual < min_req,
        _ => false,
    };

    let mut reasons = Vec::new();
    if req.measured_clearance_nm < req_clearance_nm {
        reasons.push(format!(
            "CLEARANCE_FAIL: {} nm < required {} nm (altitude {} m, {}x)",
            req.measured_clearance_nm,
            req_clearance_nm,
            req.altitude_m,
            (mult_x100 as f64) / 100.0
        ));
    }
    if effective_creepage_nm < req_creepage_nm {
        reasons.push(format!(
            "CREEPAGE_FAIL: {} nm < required {} nm (slot_credited={})",
            effective_creepage_nm, req_creepage_nm, slot_credited
        ));
    }
    if caf_risk {
        reasons.push("CAF_RISK: via wall-to-wall spacing below minimum".to_string());
    }

    IsolationReport {
        clause: "IEC 60664-1 Table A.2 / IEC 62368-1 Clause 5.4".to_string(),
        altitude_multiplier_x100: mult_x100,
        required_clearance_nm: req_clearance_nm,
        required_creepage_nm: req_creepage_nm,
        effective_creepage_nm,
        slot_credited,
        caf_risk,
        passed: reasons.is_empty(),
        reasons,
    }
}

/// Rigid-flex bend radius check per IPC-2223.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FlexMode {
    StaticSingleLayer,
    StaticMultiLayer,
    Dynamic,
}

pub fn audit_flex_bend_radius(
    flex_thickness_nm: Nm,
    bend_radius_nm: Nm,
    mode: FlexMode,
) -> Result<(), String> {
    let mult: i128 = match mode {
        FlexMode::StaticSingleLayer => 10,
        FlexMode::StaticMultiLayer => 12,
        FlexMode::Dynamic => 20,
    };
    let min_radius = (flex_thickness_nm as i128) * mult;
    if (bend_radius_nm as i128) < min_radius {
        Err(format!(
            "FLEX_BEND_VIOLATION: radius {} nm < IPC-2223 minimum {} nm ({}x)",
            bend_radius_nm, min_radius, mult
        ))
    } else {
        Ok(())
    }
}

/// Pre-EMC check: flag high-speed traces crossing a reference-plane split gap,
/// and flag stitching-via spacing exceeding `max_stitch_pitch_nm`.
#[must_use]
pub fn audit_pre_emc_return_path(
    hs_trace: ((Nm, Nm), (Nm, Nm)),
    plane_split: ((Nm, Nm), (Nm, Nm)),
    stitch_vias_nm: &[(Nm, Nm)],
    max_stitch_pitch_nm: Nm,
) -> Vec<String> {
    let mut violations = Vec::new();
    if segments_intersect_i128(hs_trace.0, hs_trace.1, plane_split.0, plane_split.1) {
        violations.push("SPLIT_PLANE_CROSSING: high-speed trace crosses plane gap".to_string());
    }
    if stitch_vias_nm.len() >= 2 {
        let mut min_dist_sq = i128::MAX;
        for (i, a) in stitch_vias_nm.iter().enumerate() {
            for b in stitch_vias_nm.iter().skip(i + 1) {
                let dx = (a.0 as i128) - (b.0 as i128);
                let dy = (a.1 as i128) - (b.1 as i128);
                min_dist_sq = min_dist_sq.min(dx * dx + dy * dy);
            }
        }
        let max_sq = (max_stitch_pitch_nm as i128) * (max_stitch_pitch_nm as i128);
        if min_dist_sq > max_sq {
            violations.push("STITCH_VIA_GAP_TOO_WIDE: return-path vias exceed max pitch".to_string());
        }
    }
    violations
}

/// IPC-7351B courtyard density level.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DensityLevel {
    Least,
    Nominal,
    Most,
}

/// Compute IPC-7351B courtyard width/height rounded up to the 0.05 mm (`50_000 nm`) grid.
#[must_use]
pub fn ipc7351_courtyard_nm(body_w_nm: Nm, body_h_nm: Nm, level: DensityLevel) -> (Nm, Nm) {
    let excess = match level {
        DensityLevel::Least => 100_000,   // 0.10 mm per side
        DensityLevel::Nominal => 250_000, // 0.25 mm per side
        DensityLevel::Most => 500_000,    // 0.50 mm per side
    };
    let round_up_50um = |v: Nm| -> Nm {
        let grid = 50_000_i64;
        ((v + grid - 1) / grid) * grid
    };
    (
        round_up_50um(body_w_nm + 2 * excess),
        round_up_50um(body_h_nm + 2 * excess),
    )
}

/// IPC-D-356A parity report comparing CAD `(refdes, pin) -> net` against Gerber netlist.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IpcD356ParityReport {
    pub gerber_shorts: Vec<(String, String)>,
    pub gerber_opens: Vec<String>,
    pub missing_pins: Vec<(String, String)>,
    pub passed: bool,
}

/// Detect Gerber-only shorts (distinct CAD nets merged in Gerber) and opens (single CAD net split).
#[must_use]
pub fn compare_ipc_d356_netlist(
    cad_pads: &BTreeMap<(String, String), String>,
    gerber_pads: &BTreeMap<(String, String), String>,
) -> IpcD356ParityReport {
    let mut gerber_to_cad: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut cad_to_gerber: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut missing_pins = Vec::new();

    for (pin, cad_net) in cad_pads {
        match gerber_pads.get(pin) {
            Some(gbr_net) => {
                gerber_to_cad
                    .entry(gbr_net.clone())
                    .or_default()
                    .insert(cad_net.clone());
                cad_to_gerber
                    .entry(cad_net.clone())
                    .or_default()
                    .insert(gbr_net.clone());
            }
            None => missing_pins.push(pin.clone()),
        }
    }

    let mut gerber_shorts = Vec::new();
    for cad_nets in gerber_to_cad.values() {
        if cad_nets.len() > 1 {
            let list: Vec<String> = cad_nets.iter().cloned().collect();
            for i in 0..list.len() {
                for j in (i + 1)..list.len() {
                    gerber_shorts.push((list[i].clone(), list[j].clone()));
                }
            }
        }
    }
    gerber_shorts.sort();
    gerber_shorts.dedup();

    let mut gerber_opens = Vec::new();
    for (cad_net, gbr_nets) in cad_to_gerber {
        if gbr_nets.len() > 1 {
            gerber_opens.push(cad_net);
        }
    }
    gerber_opens.sort();

    let passed = gerber_shorts.is_empty() && gerber_opens.is_empty() && missing_pins.is_empty();
    IpcD356ParityReport {
        gerber_shorts,
        gerber_opens,
        missing_pins,
        passed,
    }
}
