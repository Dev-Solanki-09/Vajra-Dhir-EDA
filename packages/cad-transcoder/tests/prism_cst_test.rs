use vd_cad_transcoder::prism_cst::PrismBoardCst;
use vd_cad_transcoder::sexpr_cst::CstDocument;

#[test]
fn test_lossless_cst_preserves_comments_and_whitespace() {
    let src = "; Header comment preserved\n(kicad_pcb (version 20260101)\n  # Inline hash comment\n  (general (thickness 1.60))\n  (footprint \"Resistor_SMD:R_0603_1608Metric\"\n    (at 10.500 20.250 90)\n    (property \"Reference\" \"R1\")\n  )\n)\n";
    let doc = CstDocument::parse(src).expect("parse cst");
    assert_eq!(doc.to_string_lossless(), src);
}

#[test]
fn test_prism_cst_mutates_footprint_at_preserving_comments() {
    let src = "; Keep this comment\n(kicad_pcb (version 20260101)\n  (footprint \"Package_SO:SOIC-8\"\n    ; Keep footprint comment\n    (at 12.0 15.0 0)\n    (property \"Reference\" \"U1\")\n    (pad \"1\" smd roundrect (at -1.5 0.5) (size 0.6 1.2) (layers \"F.Cu\" \"F.Mask\"))\n  )\n)\n";
    let mut prism = PrismBoardCst::parse(src).expect("parse prism");
    let comps = prism.footprints();
    assert_eq!(comps.len(), 1);
    assert_eq!(comps[0].refdes, "U1");
    assert_eq!(comps[0].pads.len(), 1);

    assert!(prism.set_footprint_at_nm("U1", 25_000_000, 30_000_000, 90_000));
    let out = prism.to_string_lossless();
    assert!(out.contains("; Keep this comment"));
    assert!(out.contains("; Keep footprint comment"));
    assert!(out.contains("(at 25 30 90)"));
}
