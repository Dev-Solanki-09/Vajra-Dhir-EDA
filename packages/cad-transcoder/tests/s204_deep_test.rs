use std::path::PathBuf;
use vd_transcoder::sexpr_cst::CstDocument;
use vd_transcoder::{parse_specctra_ses, GerberParser, SesError};

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
}

#[test]
fn real_golden_buck_mcu_kicad_pcb_and_sch_lossless_roundtrip() -> Result<(), Box<dyn std::error::Error>> {
    let pcb_path = repo_root().join("tests/frozen-oracle/golden-buck-mcu/golden-buck-mcu.kicad_pcb");
    let sch_path = repo_root().join("tests/frozen-oracle/golden-buck-mcu/golden-buck-mcu.kicad_sch");

    let pcb_raw = std::fs::read_to_string(&pcb_path)?;
    let sch_raw = std::fs::read_to_string(&sch_path)?;
    assert!(pcb_raw.len() > 10_000, "expected real multi-KB golden .kicad_pcb");
    assert!(sch_raw.len() > 10_000, "expected real multi-KB golden .kicad_sch");

    let pcb_doc = CstDocument::parse(&pcb_raw)?;
    assert_eq!(pcb_doc.to_string_lossless(), pcb_raw, "byte-exact .kicad_pcb round-trip failed");

    let sch_doc = CstDocument::parse(&sch_raw)?;
    assert_eq!(sch_doc.to_string_lossless(), sch_raw, "byte-exact .kicad_sch round-trip failed");

    // Corrupted inputs MUST fail closed.
    assert!(CstDocument::parse("(kicad_pcb (broken").is_err());
    assert!(CstDocument::parse("(kicad_pcb))").is_err());
    assert!(CstDocument::parse("(kicad_pcb \"unterminated)").is_err());
    Ok(())
}

#[test]
fn specctra_ses_imports_exact_nm_tracks_and_vias_and_rejects_bad_input() -> Result<(), SesError> {
    let ses = r#"
(session golden_buck
  (routes
    (resolution um 10)
    (network_out
      (net "SW_NODE"
        (wire (path F.Cu 2500 10000 20000 15000 20000 15000 30000))
        (via "Via[0-3]_600:300_um" 15000 30000)
      )
      (net GND
        (wire (path B.Cu 5000 -10000 -5000 0 -5000))
      )
    )
  )
)
"#;
    let out = parse_specctra_ses(ses)?;
    assert_eq!(out.session_name, "golden_buck");
    assert_eq!(out.tracks.len(), 3);
    assert_eq!(out.vias.len(), 1);

    // 2500 * (1000 nm / 10) = 250_000 nm (0.25 mm)
    assert_eq!(out.tracks[0].net, "SW_NODE");
    assert_eq!(out.tracks[0].layer, "F.Cu");
    assert_eq!(out.tracks[0].width_nm, 250_000);
    assert_eq!((out.tracks[0].x1_nm, out.tracks[0].y1_nm), (1_000_000, 2_000_000));
    assert_eq!((out.tracks[0].x2_nm, out.tracks[0].y2_nm), (1_500_000, 2_000_000));
    assert_eq!((out.tracks[1].x2_nm, out.tracks[1].y2_nm), (1_500_000, 3_000_000));
    // Negative coordinates preserve sign accurately.
    assert_eq!((out.tracks[2].x1_nm, out.tracks[2].y1_nm), (-1_000_000, -500_000));
    // Via position
    assert_eq!(out.vias[0].padstack, "Via[0-3]_600:300_um");
    assert_eq!((out.vias[0].x_nm, out.vias[0].y_nm), (1_500_000, 3_000_000));

    // mil resolution: 1000 * (25_400 nm / 100) = 254_000 nm (10 mil)
    let ses_mil = "(session m (routes (resolution mil 100) (network_out (net N1 (wire (path F.Cu 1000 0 0 1000 0))))))";
    let mil_out = parse_specctra_ses(ses_mil)?;
    assert_eq!(mil_out.tracks[0].width_nm, 254_000);
    assert_eq!(mil_out.tracks[0].x2_nm, 254_000);

    // Adversarial failure cases MUST reject cleanly.
    assert!(matches!(parse_specctra_ses("(not_a_session x)"), Err(SesError::MissingSession)));
    assert!(matches!(
        parse_specctra_ses("(session b (routes (resolution um 0)))"),
        Err(SesError::InvalidResolutionFactor(_))
    ));
    assert!(matches!(
        parse_specctra_ses("(session b (routes (resolution furlong 10)))"),
        Err(SesError::InvalidUnit(_))
    ));
    assert!(matches!(
        parse_specctra_ses("(session b (routes (resolution um 1) (network_out (net N (wire (path F.Cu 250 0 0 100))))))"),
        Err(SesError::OddPathCoords(3))
    ));
    assert!(matches!(
        parse_specctra_ses("(session b (routes (resolution um 1) (network_out (net N (wire (path F.Cu 250 abc 0 100 0))))))"),
        Err(SesError::InvalidCoord(_))
    ));
    Ok(())
}

#[test]
fn real_rs274x_x2_gerber_fixture_parses_exact_apertures_and_ops() -> Result<(), Box<dyn std::error::Error>> {
    use vd_transcoder::{GerberApertureKind, GerberOpKind, GerberUnit};

    let gbr_path = repo_root().join("tests/fixtures/rs274x/sample_pad_flash.gbr");
    let raw = std::fs::read_to_string(&gbr_path)?;
    let doc = GerberParser::parse(&raw)?;
    assert_eq!(doc.unit, GerberUnit::Millimeters);
    assert_eq!(doc.file_function.as_deref(), Some("Copper,L1,Top"));
    assert_eq!(doc.apertures.len(), 2);
    assert_eq!(doc.apertures[0].d_code, 10);
    assert_eq!(
        doc.apertures[0].kind,
        GerberApertureKind::Circle { diameter_nm: 250_000 }
    );
    assert_eq!(doc.apertures[1].d_code, 11);
    assert_eq!(
        doc.apertures[1].kind,
        GerberApertureKind::Rectangle {
            width_nm: 1_200_000,
            height_nm: 800_000
        }
    );
    assert_eq!(doc.operations.len(), 4);
    assert_eq!(doc.operations[0].op, GerberOpKind::Move);
    assert_eq!(doc.operations[1].op, GerberOpKind::Draw);
    assert_eq!((doc.operations[1].x_nm, doc.operations[1].y_nm), (15_000_000, 1_000_000));
    assert_eq!(doc.operations[2].op, GerberOpKind::Flash);
    assert_eq!((doc.operations[2].x_nm, doc.operations[2].y_nm), (1_000_000, 3_000_000));
    assert_eq!(doc.operations[3].op, GerberOpKind::Flash);
    assert_eq!((doc.operations[3].x_nm, doc.operations[3].y_nm), (15_000_000, 3_000_000));

    // Malformed format spec or invalid coordinate MUST fail closed.
    assert!(GerberParser::parse("%FSLAX9Z*%").is_err());
    assert!(GerberParser::parse("%FSLAX46Y46*%\n%MOMM*%\nXABCVY100D01*").is_err());
    Ok(())
}
