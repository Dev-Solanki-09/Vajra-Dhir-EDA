use serde::{Deserialize, Serialize};

#[allow(non_camel_case_types)]
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum DielectricType {
    C0G_NP0, // Class 1: Ultra-stable, 0% DC-bias drop, 0% temp coefficient
    X7R,     // Class 2: +-15% temp variation, moderate DC bias drop
    X5R,     // Class 2: +-15% temp variation, steeper DC bias drop in high-K ceramics
    X8R,     // Class 2: Automotive high temp 150C, slightly stiffer than X7R below knee
    Y5V,     // Class 3: Catastrophic -82% temp variation, severe DC bias collapse
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum CaseSize {
    Metric0402, // 01005 imperial
    Metric0603, // 0201 imperial
    Metric1005, // 0402 imperial
    Metric1608, // 0603 imperial
    Metric2012, // 0805 imperial
    Metric3216, // 1206 imperial
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ProvenanceStatus {
    ManufacturerCurve,
    EmpiricalModel,
    Unknown,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MlccSpec {
    pub nominal_capacitance_uf: f64,
    pub rated_voltage_v: f64,
    pub dielectric: DielectricType,
    pub case_size: CaseSize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MlccDeratingResult {
    pub nominal_capacitance_uf: f64,
    pub operating_voltage_v: f64,
    pub effective_capacitance_uf: f64,
    pub derating_percentage: f64,
    pub is_critical_drop: bool,
    pub provenance_status: ProvenanceStatus,
    pub formula_note: String,
    pub warning: Option<String>,
}

pub struct MlccDeratingEngine;

/// Known manufacturer DC-bias retention curves: `(mpn_prefix, [(v_dc, retention_fraction)])`.
const MPN_DC_BIAS_CURVES: &[(&str, &[(f64, f64)])] = &[
    ("GRM188R61C106MA73", &[(0.0, 1.00), (2.0, 0.84), (4.0, 0.56), (6.3, 0.37), (10.0, 0.22), (16.0, 0.14)]),
    ("GRM155R61A106ME44", &[(0.0, 1.00), (1.0, 0.90), (2.5, 0.52), (5.0, 0.24), (10.0, 0.11)]),
    ("CL10A106KP8NNNC",   &[(0.0, 1.00), (2.0, 0.82), (3.3, 0.62), (5.0, 0.42), (10.0, 0.18)]),
    ("C0603C104K5RAC",    &[(0.0, 1.00), (5.0, 0.96), (12.0, 0.88), (25.0, 0.72), (50.0, 0.50)]),
];

fn interpolate_curve_fraction(pts: &[(f64, f64)], v: f64) -> f64 {
    if v <= pts[0].0 {
        return pts[0].1;
    }
    for win in pts.windows(2) {
        let (v0, f0) = win[0];
        let (v1, f1) = win[1];
        if v <= v1 {
            let t = (v - v0) / (v1 - v0);
            return f0 + t * (f1 - f0);
        }
    }
    pts.last().map(|p| p.1).unwrap_or(0.0)
}

impl MlccDeratingEngine {
    /// Looks up a piecewise manufacturer DC-bias curve by MPN prefix.
    pub fn lookup_mpn_dc_bias_curve(mpn: &str) -> Option<&'static [(f64, f64)]> {
        let upper = mpn.trim().to_ascii_uppercase();
        if upper.is_empty() {
            return None;
        }
        for (prefix, pts) in MPN_DC_BIAS_CURVES {
            if upper.starts_with(prefix) {
                return Some(pts);
            }
        }
        None
    }

    /// Evaluates MLCC DC-bias capacitance with explicit MPN curve provenance checks.
    /// When `require_manufacturer_curve` is true and no MPN curve exists, fails closed with `ProvenanceStatus::Unknown`.
    pub fn calculate_for_mpn(
        mpn: Option<&str>,
        spec: &MlccSpec,
        operating_voltage_v: f64,
        require_manufacturer_curve: bool,
    ) -> MlccDeratingResult {
        if spec.dielectric == DielectricType::C0G_NP0 {
            return Self::calculate_effective_capacitance(spec, operating_voltage_v);
        }
        if let Some(code) = mpn {
            if let Some(pts) = Self::lookup_mpn_dc_bias_curve(code) {
                let frac = interpolate_curve_fraction(pts, operating_voltage_v.max(0.0));
                let eff_c = spec.nominal_capacitance_uf * frac;
                let derating_pct = (1.0 - frac) * 100.0;
                let is_critical_drop = derating_pct >= 50.0;
                let warning = if is_critical_drop {
                    Some(format!(
                        "CRITICAL_EE_FOOTGUN: {} collapsed by {:.1}% at {:.1}V (manufacturer DC-bias curve). Effective: {:.2}uF.",
                        code, derating_pct, operating_voltage_v, eff_c
                    ))
                } else {
                    None
                };
                return MlccDeratingResult {
                    nominal_capacitance_uf: spec.nominal_capacitance_uf,
                    operating_voltage_v,
                    effective_capacitance_uf: eff_c,
                    derating_percentage: derating_pct,
                    is_critical_drop,
                    provenance_status: ProvenanceStatus::ManufacturerCurve,
                    formula_note: format!(
                        "MPN({}) piecewise DC-bias curve retention={:.3}: C_eff = {:.3} uF",
                        code.trim(),
                        frac,
                        eff_c
                    ),
                    warning,
                };
            }
        }

        if require_manufacturer_curve {
            return MlccDeratingResult {
                nominal_capacitance_uf: spec.nominal_capacitance_uf,
                operating_voltage_v,
                effective_capacitance_uf: 0.0,
                derating_percentage: 100.0,
                is_critical_drop: true,
                provenance_status: ProvenanceStatus::Unknown,
                formula_note: "UNKNOWN_MPN_CURVE: manufacturer DC-bias characterization missing (UNKNOWN != SAFE)".into(),
                warning: Some(format!(
                    "UNKNOWN_DATA: No verified manufacturer DC-bias curve for MPN '{}'; strict signoff refuses assumption.",
                    mpn.unwrap_or("<unspecified>")
                )),
            };
        }

        Self::calculate_effective_capacitance(spec, operating_voltage_v)
    }

    /// Calculate effective capacitance under applied DC bias voltage using package AND dielectric coefficients:
    /// C(V) = C0 / (1 + (V / Vknee)^alpha)^beta
    pub fn calculate_effective_capacitance(
        spec: &MlccSpec,
        operating_voltage_v: f64,
    ) -> MlccDeratingResult {
        if spec.dielectric == DielectricType::C0G_NP0 {
            return MlccDeratingResult {
                nominal_capacitance_uf: spec.nominal_capacitance_uf,
                operating_voltage_v,
                effective_capacitance_uf: spec.nominal_capacitance_uf,
                derating_percentage: 0.0,
                is_critical_drop: false,
                provenance_status: ProvenanceStatus::EmpiricalModel,
                formula_note: format!(
                    "Class-1 C0G/NP0 voltage coefficient ~= 0: C_eff = C0 = {:.3} uF",
                    spec.nominal_capacitance_uf
                ),
                warning: None,
            };
        }

        let v_op = operating_voltage_v.max(0.0);
        let (base_vknee, base_alpha, base_beta) = match spec.case_size {
            CaseSize::Metric1005 => (0.35, 1.8, 1.2), // 0402
            CaseSize::Metric1608 => (0.50, 1.6, 1.1), // 0603
            CaseSize::Metric2012 => (0.65, 1.5, 0.9), // 0805
            CaseSize::Metric3216 => (0.80, 1.4, 0.8), // 1206
            _ => (0.32, 1.85, 1.25),                  // 0201 / 01005
        };

        // Dielectric modulation multiplier (X8R > X7R > X5R > Y5V retention stability)
        let (diel_vknee_scale, diel_beta_scale, diel_label) = match spec.dielectric {
            DielectricType::X8R => (1.10, 0.85, "X8R"),
            DielectricType::X7R => (1.00, 1.00, "X7R"),
            DielectricType::X5R => (0.85, 1.12, "X5R"),
            DielectricType::Y5V => (0.45, 1.65, "Y5V"),
            DielectricType::C0G_NP0 => (1.00, 0.0, "C0G_NP0"),
        };

        let vknee_factor = base_vknee * diel_vknee_scale;
        let alpha = base_alpha;
        let beta = base_beta * diel_beta_scale;

        let knee = (spec.rated_voltage_v * vknee_factor).max(1e-6);
        let denominator = (1.0 + (v_op / knee).powf(alpha)).powf(beta);
        let eff_c = spec.nominal_capacitance_uf / denominator;

        let derating_pct = if spec.nominal_capacitance_uf > 0.0 {
            ((spec.nominal_capacitance_uf - eff_c) / spec.nominal_capacitance_uf) * 100.0
        } else {
            0.0
        };
        let is_critical_drop = derating_pct >= 50.0;

        let warning = if is_critical_drop {
            Some(format!(
                "CRITICAL_EE_FOOTGUN: {} MLCC capacitance collapsed by {:.1}% at {:.1}V (rated {:.1}V)! Effective: {:.2}uF (nominal {:.2}uF).",
                diel_label, derating_pct, v_op, spec.rated_voltage_v, eff_c, spec.nominal_capacitance_uf
            ))
        } else {
            None
        };

        MlccDeratingResult {
            nominal_capacitance_uf: spec.nominal_capacitance_uf,
            operating_voltage_v,
            effective_capacitance_uf: eff_c,
            derating_percentage: derating_pct,
            is_critical_drop,
            provenance_status: ProvenanceStatus::EmpiricalModel,
            formula_note: format!(
                "{} empirical C_eff = C0 / (1 + (V/Vknee)^a)^b [Vknee={:.2}V, a={:.2}, b={:.2}] = {:.3} uF",
                diel_label, knee, alpha, beta, eff_c
            ),
            warning,
        }
    }
}
