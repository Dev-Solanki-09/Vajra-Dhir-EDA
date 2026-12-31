use vd_panelizer::*;

#[test]
fn test_geometry_containment_and_exact_utilization() {
    let cfg = PanelConfiguration {
        rows: 2,
        cols: 3,
        board_width_nm: 50_000_000,
        board_height_nm: 40_000_000,
        rail_width_nm: 5_000_000,
        spacing_x_nm: 2_000_000,
        spacing_y_nm: 2_000_000,
        separation: SeparationMethod::MouseBites,
    };
    let report = PanelizerEngine::try_generate_panel(&cfg).expect("valid 2x3 panel");
    // W = 3*50 + 2*2 + 2*5 = 164 mm; H = 2*40 + 1*2 + 2*5 = 92 mm
    assert_eq!(report.total_width_nm, 164_000_000);
    assert_eq!(report.total_height_nm, 92_000_000);
    assert_eq!(report.total_boards_count, 6);
    let expected_util = (6.0 * 50.0 * 40.0) / (164.0 * 92.0) * 100.0;
    assert!((report.board_area_utilization_pct - expected_util).abs() < 1e-9);

    // Every 3.2 mm tooling hole strictly inside outer bounds
    for th in &report.tooling_holes {
        let r = th.diameter_nm / 2;
        assert!(th.x_nm - r >= 0 && th.x_nm + r <= report.total_width_nm);
        assert!(th.y_nm - r >= 0 && th.y_nm + r <= report.total_height_nm);
    }

    // 3 non-collinear fiducials inside panel
    assert_eq!(report.fiducials.len(), 3);
    let (f0, f1, f2) = (&report.fiducials[0], &report.fiducials[1], &report.fiducials[2]);
    let cross = (f1.x_nm - f0.x_nm) as i128 * (f2.y_nm - f0.y_nm) as i128
        - (f1.y_nm - f0.y_nm) as i128 * (f2.x_nm - f0.x_nm) as i128;
    assert_ne!(cross, 0, "fiducials must be non-collinear");

    // 6 boards * 5 mouse-bite holes = 30 holes at exact 0.8 mm pitch inside each board X span
    assert_eq!(report.perforation_holes.len(), 30);
    for (idx, chunk) in report.perforation_holes.chunks(5).enumerate() {
        let c = idx % cfg.cols;
        let bx = cfg.rail_width_nm + (c as i64) * (cfg.board_width_nm + cfg.spacing_x_nm);
        for w in chunk.windows(2) {
            assert_eq!(w[1].x_nm - w[0].x_nm, 800_000);
            assert_eq!(w[1].y_nm, w[0].y_nm);
        }
        assert!(chunk[0].x_nm - chunk[0].diameter_nm / 2 >= bx);
        assert!(chunk[4].x_nm + chunk[4].diameter_nm / 2 <= bx + cfg.board_width_nm);
    }
}

#[test]
fn test_fail_closed_panel_config_rejections() {
    let base = PanelConfiguration::default();

    let mut zero_rows = base.clone();
    zero_rows.rows = 0;
    assert_eq!(PanelizerEngine::try_generate_panel(&zero_rows).unwrap_err(), PanelError::EmptyGrid);

    let mut bad_dim = base.clone();
    bad_dim.board_width_nm = 0;
    assert!(matches!(
        PanelizerEngine::try_generate_panel(&bad_dim),
        Err(PanelError::InvalidBoardDimensions { .. })
    ));

    let mut neg_space = base.clone();
    neg_space.spacing_x_nm = -1;
    assert_eq!(PanelizerEngine::try_generate_panel(&neg_space).unwrap_err(), PanelError::NegativeMargin);

    let mut narrow_rail = base.clone();
    narrow_rail.rail_width_nm = 2_000_000;
    assert!(matches!(
        PanelizerEngine::try_generate_panel(&narrow_rail),
        Err(PanelError::RailTooNarrowForTooling { .. })
    ));

    let mut narrow_panel = PanelConfiguration {
        rows: 1,
        cols: 1,
        board_width_nm: 8_000_000,
        board_height_nm: 20_000_000,
        rail_width_nm: 5_000_000,
        spacing_x_nm: 0,
        spacing_y_nm: 0,
        separation: SeparationMethod::MilledSlots,
    };
    assert!(matches!(
        PanelizerEngine::try_generate_panel(&narrow_panel),
        Err(PanelError::PanelTooNarrowForFiducials { .. })
    ));

    narrow_panel.board_width_nm = 3_000_000;
    narrow_panel.cols = 10; // wide enough for fiducials, too narrow per board for mouse-bites
    narrow_panel.separation = SeparationMethod::MouseBites;
    assert!(matches!(
        PanelizerEngine::try_generate_panel(&narrow_panel),
        Err(PanelError::BoardTooNarrowForMouseBites { .. })
    ));

    let mut ovf = base;
    ovf.board_width_nm = i64::MAX / 2;
    ovf.cols = 4;
    assert_eq!(PanelizerEngine::try_generate_panel(&ovf).unwrap_err(), PanelError::DimensionOverflow);
}

#[test]
fn test_kicad10_sexpr_counts_and_zero_area_nan_guard() {
    let cfg = PanelConfiguration {
        rows: 2,
        cols: 2,
        board_width_nm: 40_000_000,
        board_height_nm: 30_000_000,
        rail_width_nm: 5_000_000,
        spacing_x_nm: 2_000_000,
        spacing_y_nm: 2_000_000,
        separation: SeparationMethod::MouseBites,
    };
    let report = PanelizerEngine::try_generate_panel(&cfg).expect("valid");
    let pcb = PanelizerEngine::export_kicad10_panel_pcb(&cfg, &report);
    let ast = vd_transcoder::SExpr::parse(&pcb).expect("valid sexpr");
    assert_eq!(ast.len(), 1);
    assert_eq!(pcb.matches("gr_rect").count(), 5); // 1 outer + 4 boards
    assert_eq!(pcb.matches("MountingHole_3.2mm").count(), 4);
    assert_eq!(pcb.matches("Fiducial_1mm_Mask2mm").count(), 3);
    assert_eq!(pcb.matches("MouseBite_0.5mm").count(), 20);
    assert!(!pcb.contains("solder_mask_margin -"));

    // Legacy generate_panel must never return NaN utilization on zero-sized input
    let deg = PanelizerEngine::generate_panel(&PanelConfiguration {
        rows: 0,
        cols: 0,
        board_width_nm: 0,
        board_height_nm: 0,
        rail_width_nm: 0,
        spacing_x_nm: 0,
        spacing_y_nm: 0,
        separation: SeparationMethod::MilledSlots,
    });
    assert!(deg.board_area_utilization_pct.is_finite());
    assert_eq!(deg.board_area_utilization_pct, 0.0);
}
