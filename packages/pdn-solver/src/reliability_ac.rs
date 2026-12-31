//! AC PDN decoupling impedance with MLCC DC-bias derating, Arrhenius thermal life
//! (`45/55 °C` ambient rule), and Steinberg BGA vibration natural-frequency screening (`S2.05.c`).

use serde::{Deserialize, Serialize};
use std::f64::consts::PI;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum ReliabilityError {
    #[error("Invalid dielectric parameter or zero/negative rating: {0}")]
    InvalidInput(&'static str),
    #[error("MLCC DC bias {bias_v} V exceeds rated {rated_v} V")]
    OverVoltage { bias_v: f64, rated_v: f64 },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum MlccDielectric {
    C0g,
    X7r,
    X5r,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct DecouplingCap {
    pub nominal_cap_f: f64,
    pub esr_ohm: f64,
    pub esl_h: f64,
    pub rated_v: f64,
    pub dc_bias_v: f64,
    pub dielectric: MlccDielectric,
}

/// Compute effective MLCC capacitance under DC bias (conservative linear roll-off model).
/// C0G/NP0 exhibits zero DC-bias drop; X7R collapses up to ~60% at rated voltage; X5R up to ~80%.
pub fn effective_mlcc_cap_f(cap: &DecouplingCap) -> Result<f64, ReliabilityError> {
    if cap.nominal_cap_f <= 0.0 || cap.rated_v <= 0.0 || cap.dc_bias_v < 0.0 {
        return Err(ReliabilityError::InvalidInput("cap/voltage"));
    }
    if cap.dc_bias_v > cap.rated_v {
        return Err(ReliabilityError::OverVoltage {
            bias_v: cap.dc_bias_v,
            rated_v: cap.rated_v,
        });
    }
    let max_drop = match cap.dielectric {
        MlccDielectric::C0g => 0.0,
        MlccDielectric::X7r => 0.60,
        MlccDielectric::X5r => 0.80,
    };
    let ratio = cap.dc_bias_v / cap.rated_v;
    let factor = (1.0 - max_drop * ratio).max(0.10);
    Ok(cap.nominal_cap_f * factor)
}

/// Compute exact magnitude `|Z_PDN(f)|` in ohms of a parallel bank of decoupling capacitors
/// (optionally applying MLCC DC-bias derating).
pub fn pdn_ac_impedance_ohm(
    caps: &[DecouplingCap],
    freq_hz: f64,
    apply_dc_bias: bool,
) -> Result<f64, ReliabilityError> {
    if caps.is_empty() || freq_hz <= 0.0 || !freq_hz.is_finite() {
        return Err(ReliabilityError::InvalidInput("caps/freq_hz"));
    }
    let omega = 2.0 * PI * freq_hz;
    let mut g_sum = 0.0_f64;
    let mut b_sum = 0.0_f64;
    for cap in caps {
        if cap.esr_ohm < 0.0 || cap.esl_h < 0.0 {
            return Err(ReliabilityError::InvalidInput("esr/esl"));
        }
        let c_eff = if apply_dc_bias {
            effective_mlcc_cap_f(cap)?
        } else if cap.nominal_cap_f <= 0.0 {
            return Err(ReliabilityError::InvalidInput("nominal_cap_f"));
        } else {
            cap.nominal_cap_f
        };
        let r = cap.esr_ohm;
        let x = omega * cap.esl_h - 1.0 / (omega * c_eff);
        let denom = r * r + x * x;
        if denom == 0.0 {
            return Ok(0.0);
        }
        g_sum += r / denom;
        b_sum += -x / denom;
    }
    let y_mag = g_sum.hypot(b_sum);
    if y_mag == 0.0 {
        return Ok(f64::INFINITY);
    }
    Ok(1.0 / y_mag)
}

/// Arrhenius 10 °C halving-rule lifetime estimate in hours.
pub fn arrhenius_life_hours(
    base_life_hours: f64,
    rated_temp_c: f64,
    operating_temp_c: f64,
) -> Result<f64, ReliabilityError> {
    if base_life_hours <= 0.0 || !base_life_hours.is_finite() {
        return Err(ReliabilityError::InvalidInput("base_life_hours"));
    }
    let exp = (rated_temp_c - operating_temp_c) / 10.0;
    Ok(base_life_hours * 2.0_f64.powf(exp))
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SteinbergReport {
    pub fn_hz: f64,
    pub min_fn_hz: f64,
    pub max_allowable_deflection_mm: f64,
    pub passed: bool,
}

/// Steinberg BGA solder-joint vibration screening (`fn_hz >= min_fn_hz`, default `290 Hz`).
/// Uses Steinberg max single-amplitude displacement formula converted to millimeters.
pub fn audit_steinberg_bga_hz(
    fn_hz: f64,
    min_fn_hz: f64,
    pcb_len_mm: f64,
    pcb_thick_mm: f64,
    comp_len_mm: f64,
    comp_type_c: f64,
) -> Result<SteinbergReport, ReliabilityError> {
    if fn_hz <= 0.0
        || min_fn_hz <= 0.0
        || pcb_len_mm <= 0.0
        || pcb_thick_mm <= 0.0
        || comp_len_mm <= 0.0
        || comp_type_c <= 0.0
    {
        return Err(ReliabilityError::InvalidInput("steinberg_dims"));
    }
    // Convert mm -> inches for classic Steinberg constant (0.00022 in).
    let b_in = pcb_len_mm / 25.4;
    let h_in = pcb_thick_mm / 25.4;
    let l_in = comp_len_mm / 25.4;
    let r_pos = 1.0_f64; // worst-case board center
    let z_max_in = (0.00022 * b_in) / (comp_type_c * h_in * r_pos * l_in.sqrt());
    Ok(SteinbergReport {
        fn_hz,
        min_fn_hz,
        max_allowable_deflection_mm: z_max_in * 25.4,
        passed: fn_hz >= min_fn_hz,
    })
}
