use vd_hid::{apply_deadzone, HidPose6Dof};

#[test]
fn deadzone_zeroes_micro_jitter_and_preserves_exact_nm() {
    let micro = HidPose6Dof {
        tx_nm: 45_000,
        ty_nm: -49_999,
        tz_nm: 10_000,
        rx_mdeg: 120,
        ry_mdeg: -150,
        rz_mdeg: 0,
    };
    let filtered = apply_deadzone(micro, 50_000, 200);
    assert_eq!(filtered.tx_nm, 0);
    assert_eq!(filtered.ty_nm, 0);
    assert_eq!(filtered.tz_nm, 0);
    assert_eq!(filtered.rx_mdeg, 0);
    assert_eq!(filtered.ry_mdeg, 0);

    let active = HidPose6Dof {
        tx_nm: 1_250_000,
        ty_nm: -900_000,
        tz_nm: 25_000,
        rx_mdeg: 1_500,
        ry_mdeg: -250,
        rz_mdeg: 50,
    };
    let active_out = apply_deadzone(active, 50_000, 200);
    assert_eq!(active_out.tx_nm, 1_250_000);
    assert_eq!(active_out.ty_nm, -900_000);
    assert_eq!(active_out.tz_nm, 0);
    assert_eq!(active_out.rx_mdeg, 1_500);
    assert_eq!(active_out.ry_mdeg, -250);
    assert_eq!(active_out.rz_mdeg, 0);
}
