//! # Vajra-Dhīr EDA — KiCad 10 Transcoder & 3-Channel Bridge
//!
//! Provides deterministic S-Expression parsing/generation for KiCad 10 schemas,
//! IPC bridge abstractions, and the 5-second SHA-256 echo suppression ring.

pub mod eagle_xml;
pub mod echo_ring;
pub mod kicad_sch;
pub mod prism_cst;
pub mod rs274x;
pub mod sexpr;
pub mod sexpr_cst;
pub mod skidl_netlist;
pub mod specctra_ses;

pub use eagle_xml::{EagleBoard, EagleBoardParser, EagleElement, EagleParseError, EagleWire};
pub use echo_ring::{EchoSuppressionRing, DEFAULT_SUPPRESSION_WINDOW};
pub use kicad_sch::{KiCadSchComponent, KiCadSchTranscoder};
pub use rs274x::{
    GerberAperture, GerberApertureKind, GerberDocument, GerberError, GerberOpKind, GerberOperation,
    GerberParser, GerberPlotter, GerberUnit,
};
pub use sexpr::{SExpr, SExprError};
pub use skidl_netlist::{
    SkidlComponent, SkidlImportedNetlist, SkidlNet, parse_skidl_sexpr_netlist,
};
pub use specctra_ses::{parse_specctra_ses, SesError, SesImportResult, SesTrackNm, SesViaNm};
