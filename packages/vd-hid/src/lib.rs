//! Cross-platform 6-DOF HID pose filtering with optional `hidapi` hardware support.

/// 6-DOF pose delta using deterministic integer nanometers and millidegrees.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct HidPose6Dof {
    pub tx_nm: i64,
    pub ty_nm: i64,
    pub tz_nm: i64,
    pub rx_mdeg: i32,
    pub ry_mdeg: i32,
    pub rz_mdeg: i32,
}

/// Apply symmetric deadzone thresholds to translation (nm) and rotation (mdeg).
pub fn apply_deadzone(raw: HidPose6Dof, threshold_nm: i64, threshold_mdeg: i32) -> HidPose6Dof {
    let t_nm = threshold_nm.max(0);
    let r_mdeg = threshold_mdeg.max(0);
    HidPose6Dof {
        tx_nm: if raw.tx_nm.abs() <= t_nm { 0 } else { raw.tx_nm },
        ty_nm: if raw.ty_nm.abs() <= t_nm { 0 } else { raw.ty_nm },
        tz_nm: if raw.tz_nm.abs() <= t_nm { 0 } else { raw.tz_nm },
        rx_mdeg: if raw.rx_mdeg.abs() <= r_mdeg { 0 } else { raw.rx_mdeg },
        ry_mdeg: if raw.ry_mdeg.abs() <= r_mdeg { 0 } else { raw.ry_mdeg },
        rz_mdeg: if raw.rz_mdeg.abs() <= r_mdeg { 0 } else { raw.rz_mdeg },
    }
}

/// Report whether hardware HID probing (`hid` feature) is compiled in.
pub const fn hid_hardware_enabled() -> bool {
    cfg!(feature = "hid")
}

/// Probe connected 3Dconnexion / 6-DOF HID devices when the `hid` feature is enabled.
pub fn probe_hid_device_count() -> usize {
    #[cfg(feature = "hid")]
    {
        if let Ok(api) = hidapi::HidApi::new() {
            return api.device_list().count();
        }
    }
    0
}
