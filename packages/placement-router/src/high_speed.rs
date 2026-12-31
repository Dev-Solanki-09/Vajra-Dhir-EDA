//! High-speed routing physics & scoring checks (`S2.05.b`):
//! `pad_to_die` + `10.94 ps` via barrel delay skew matching, backdrill stub resonance
//! (`<= 0.30 mm` -> ~121.9 GHz in FR-4), `10°` glass-weave skew mitigation, and `lambda/20`
//! RF stitching-via fence pitch.

use serde::{Deserialize, Serialize};
use thiserror::Error;

/// Speed of light in vacuum (m/s).
pub const SPEED_OF_LIGHT_MPS: f64 = 299_792_458.0;
/// Standard high-speed via barrel flight delay in picoseconds.
pub const DEFAULT_VIA_DELAY_PS: f64 = 10.94;
/// Default maximum allowed backdrill stub length in nanometers (`0.30 mm`).
pub const MAX_BACKDRILL_STUB_NM: i64 = 300_000;
/// Minimum recommended glass-weave skew rotation angle in millidegrees (`10°`).
pub const MIN_WEAVE_ANGLE_MDEG: i32 = 10_000;

#[derive(Debug, Error)]
pub enum HighSpeedError {
    #[error("Invalid dielectric constant er={0} (must be >= 1.0)")]
    InvalidEr(f64),
    #[error("Invalid frequency hz={0} (must be > 0.0)")]
    InvalidFrequency(f64),
    #[error("Negative length or count is invalid: {0}")]
    NegativeInput(&'static str),
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SignalPathTiming {
    pub trace_len_nm: i64,
    pub pad_to_die_um: i64,
    pub via_count: u32,
    pub ps_per_mm: f64,
    pub via_delay_ps: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SkewCheckResult {
    pub delay_a_ps: f64,
    pub delay_b_ps: f64,
    pub skew_ps: f64,
    pub passed: bool,
}

/// Compute total electrical flight time in picoseconds including package `pad_to_die` and vias.
pub fn total_path_delay_ps(path: &SignalPathTiming) -> Result<f64, HighSpeedError> {
    if path.trace_len_nm < 0 || path.pad_to_die_um < 0 {
        return Err(HighSpeedError::NegativeInput("trace_len_nm / pad_to_die_um"));
    }
    if path.ps_per_mm <= 0.0 || !path.ps_per_mm.is_finite() {
        return Err(HighSpeedError::InvalidEr(path.ps_per_mm));
    }
    if path.via_delay_ps < 0.0 || !path.via_delay_ps.is_finite() {
        return Err(HighSpeedError::NegativeInput("via_delay_ps"));
    }
    let trace_mm = (path.trace_len_nm as f64) / 1_000_000.0;
    let die_mm = (path.pad_to_die_um as f64) / 1_000.0;
    Ok((trace_mm + die_mm) * path.ps_per_mm + (path.via_count as f64) * path.via_delay_ps)
}

/// Verify differential/bus pair skew against `max_skew_ps` (e.g., `2.0 ps`).
pub fn check_skew_matching_ps(
    a: &SignalPathTiming,
    b: &SignalPathTiming,
    max_skew_ps: f64,
) -> Result<SkewCheckResult, HighSpeedError> {
    if max_skew_ps < 0.0 || !max_skew_ps.is_finite() {
        return Err(HighSpeedError::NegativeInput("max_skew_ps"));
    }
    let delay_a_ps = total_path_delay_ps(a)?;
    let delay_b_ps = total_path_delay_ps(b)?;
    let skew_ps = (delay_a_ps - delay_b_ps).abs();
    Ok(SkewCheckResult {
        delay_a_ps,
        delay_b_ps,
        skew_ps,
        passed: skew_ps <= max_skew_ps,
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct BackdrillReport {
    pub stub_nm: i64,
    pub max_stub_nm: i64,
    pub quarter_wave_res_ghz: f64,
    pub passed: bool,
}

/// Audit remaining via stub length and compute first quarter-wave resonance frequency.
pub fn audit_backdrill_stub_nm(
    stub_nm: i64,
    max_stub_nm: i64,
    er: f64,
) -> Result<BackdrillReport, HighSpeedError> {
    if stub_nm < 0 || max_stub_nm < 0 {
        return Err(HighSpeedError::NegativeInput("stub_nm"));
    }
    if er < 1.0 || !er.is_finite() {
        return Err(HighSpeedError::InvalidEr(er));
    }
    let res_ghz = if stub_nm == 0 {
        f64::INFINITY
    } else {
        let stub_m = (stub_nm as f64) * 1e-9;
        (SPEED_OF_LIGHT_MPS / (4.0 * stub_m * er.sqrt())) * 1e-9
    };
    Ok(BackdrillReport {
        stub_nm,
        max_stub_nm,
        quarter_wave_res_ghz: res_ghz,
        passed: stub_nm <= max_stub_nm,
    })
}

/// Returns `true` when trace angle stays at least `min_angle_mdeg` (default `10°`) away from
/// orthogonal `0°`/`90°` FR-4 glass-weave fiber axes.
#[must_use]
pub fn glass_weave_angle_safe(trace_angle_mdeg: i32, min_angle_mdeg: i32) -> bool {
    let mod90 = trace_angle_mdeg.rem_euclid(90_000);
    let dist_to_axis = mod90.min(90_000 - mod90);
    dist_to_axis >= min_angle_mdeg
}

/// Compute maximum allowed RF stitching-via fence pitch (`lambda_g / 20`) in nanometers.
pub fn max_rf_fence_pitch_nm(freq_hz: f64, er_eff: f64) -> Result<i64, HighSpeedError> {
    if freq_hz <= 0.0 || !freq_hz.is_finite() {
        return Err(HighSpeedError::InvalidFrequency(freq_hz));
    }
    if er_eff < 1.0 || !er_eff.is_finite() {
        return Err(HighSpeedError::InvalidEr(er_eff));
    }
    let lambda_g_m = SPEED_OF_LIGHT_MPS / (freq_hz * er_eff.sqrt());
    Ok(((lambda_g_m / 20.0) * 1e9).floor() as i64)
}

/// Verify actual RF fence via pitch does not exceed `lambda_g / 20`.
pub fn audit_rf_fence_pitch_nm(
    actual_pitch_nm: i64,
    freq_hz: f64,
    er_eff: f64,
) -> Result<(bool, i64), HighSpeedError> {
    if actual_pitch_nm < 0 {
        return Err(HighSpeedError::NegativeInput("actual_pitch_nm"));
    }
    let max_pitch = max_rf_fence_pitch_nm(freq_hz, er_eff)?;
    Ok((actual_pitch_nm <= max_pitch, max_pitch))
}

/// 2D copper surface roughness report (`S7.04`): Hammerstad-Bekkadal skin-depth
/// roughness correction factor and effective characteristic impedance shift.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct RoughnessZ0Report {
    pub skin_depth_um: f64,
    pub hammerstad_factor: f64,
    pub z0_smooth_ohm: f64,
    pub z0_rough_ohm: f64,
    pub delta_z0_pct: f64,
}

/// Compute 2D conductor surface roughness factor `K_r` (Hammerstad-Jensen/Bekkadal)
/// and roughness-adjusted characteristic impedance `Z_0,rough`.
///
/// Copper conductivity `sigma = 5.8e7 S/m`, permeability `mu_0 = 4*pi*1e-7 H/m`.
/// Rougher foil increases internal inductance slightly, lowering phase velocity and
/// raising effective `Z_0` modestly (`~1-4%` at multi-GHz frequencies on standard RTF foil).
pub fn roughness_corrected_z0_ohm(
    z0_smooth_ohm: f64,
    rms_roughness_um: f64,
    freq_hz: f64,
) -> Result<RoughnessZ0Report, HighSpeedError> {
    if z0_smooth_ohm <= 0.0 || !z0_smooth_ohm.is_finite() {
        return Err(HighSpeedError::NegativeInput("z0_smooth_ohm"));
    }
    if rms_roughness_um < 0.0 || !rms_roughness_um.is_finite() {
        return Err(HighSpeedError::NegativeInput("rms_roughness_um"));
    }
    if freq_hz <= 0.0 || !freq_hz.is_finite() {
        return Err(HighSpeedError::InvalidFrequency(freq_hz));
    }

    let mu0 = 4.0 * std::f64::consts::PI * 1e-7;
    let sigma_cu = 5.8e7_f64;
    let skin_depth_m = 1.0 / (std::f64::consts::PI * freq_hz * mu0 * sigma_cu).sqrt();
    let skin_depth_um = skin_depth_m * 1e6;

    // Hammerstad-Bekkadal roughness multiplier: K_r in [1.0, 2.0]
    let ratio = rms_roughness_um / skin_depth_um;
    let hammerstad_factor = 1.0 + (2.0 / std::f64::consts::PI) * (1.4 * ratio * ratio).atan();

    // Conservative effective inductive/phase-delay shift for 2D strip (calibrated ~2% @ Rq=2um, 10GHz)
    let delta_frac = (hammerstad_factor - 1.0) * 0.025;
    let z0_rough_ohm = z0_smooth_ohm * (1.0 + delta_frac);

    Ok(RoughnessZ0Report {
        skin_depth_um,
        hammerstad_factor,
        z0_smooth_ohm,
        z0_rough_ohm,
        delta_z0_pct: delta_frac * 100.0,
    })
}
