//! Native Rust Specctra `.ses` (FreeRouting output) -> IPC track/via importer (`S2.04`).
//! Uses `sexpr_cst::CstDocument` directly with exact integer-nanometer scaling (`i128` intermediate).

use crate::sexpr_cst::{CstDocument, CstError, CstKind, CstNode};
use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum SesError {
    #[error("S-expression syntax error: {0}")]
    Syntax(#[from] CstError),
    #[error("Missing root (session ...) form")]
    MissingSession,
    #[error("Invalid or unsupported resolution unit '{0}'")]
    InvalidUnit(String),
    #[error("Invalid resolution factor '{0}' (must be positive integer)")]
    InvalidResolutionFactor(String),
    #[error("Invalid integer coordinate '{0}'")]
    InvalidCoord(String),
    #[error("Path coordinate list must contain an even number of integers, got {0}")]
    OddPathCoords(usize),
    #[error("Incomplete form: {0}")]
    IncompleteForm(String),
    #[error("Coordinate overflow converting to i64 nanometers")]
    CoordOverflow,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SesTrackNm {
    pub net: String,
    pub layer: String,
    pub width_nm: i64,
    pub x1_nm: i64,
    pub y1_nm: i64,
    pub x2_nm: i64,
    pub y2_nm: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SesViaNm {
    pub net: String,
    pub padstack: String,
    pub x_nm: i64,
    pub y_nm: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SesImportResult {
    pub session_name: String,
    pub tracks: Vec<SesTrackNm>,
    pub vias: Vec<SesViaNm>,
}

fn as_text(node: &CstNode) -> Option<&str> {
    match &node.kind {
        CstKind::Atom(s) | CstKind::StringLit(s) => Some(s.as_str()),
        CstKind::List { .. } => None,
    }
}

fn as_list(node: &CstNode) -> Option<&[CstNode]> {
    match &node.kind {
        CstKind::List { children, .. } => Some(children.as_slice()),
        _ => None,
    }
}

fn head_is(node: &CstNode, name: &str) -> bool {
    as_list(node)
        .and_then(|c| c.first())
        .and_then(as_text)
        .is_some_and(|h| h.eq_ignore_ascii_case(name))
}

fn unit_to_nm_numerator(unit: &str) -> Result<i128, SesError> {
    match unit.to_ascii_lowercase().as_str() {
        "nm" => Ok(1),
        "um" => Ok(1_000),
        "mm" => Ok(1_000_000),
        "cm" => Ok(10_000_000),
        "mil" => Ok(25_400),
        "inch" | "in" => Ok(25_400_000),
        other => Err(SesError::InvalidUnit(other.to_string())),
    }
}

fn scale_to_nm(raw: &str, unit_nm: i128, factor: i128) -> Result<i64, SesError> {
    let val: i128 = raw
        .parse::<i128>()
        .map_err(|_| SesError::InvalidCoord(raw.to_string()))?;
    let scaled = val
        .checked_mul(unit_nm)
        .ok_or(SesError::CoordOverflow)?;
    // Symmetric rounding to nearest nanometer.
    let rounded = if scaled >= 0 {
        (scaled + factor / 2) / factor
    } else {
        (scaled - factor / 2) / factor
    };
    i64::try_from(rounded).map_err(|_| SesError::CoordOverflow)
}

fn parse_resolution(items: &[CstNode]) -> Result<(i128, i128), SesError> {
    if items.len() < 3 {
        return Err(SesError::IncompleteForm("resolution".to_string()));
    }
    let unit = as_text(&items[1]).ok_or_else(|| SesError::InvalidUnit("<list>".to_string()))?;
    let factor_s =
        as_text(&items[2]).ok_or_else(|| SesError::InvalidResolutionFactor("<list>".to_string()))?;
    let factor: i128 = factor_s
        .parse::<i128>()
        .map_err(|_| SesError::InvalidResolutionFactor(factor_s.to_string()))?;
    if factor <= 0 {
        return Err(SesError::InvalidResolutionFactor(factor_s.to_string()));
    }
    Ok((unit_to_nm_numerator(unit)?, factor))
}

fn parse_wire(
    items: &[CstNode],
    net: &str,
    unit_nm: i128,
    factor: i128,
    out_tracks: &mut Vec<SesTrackNm>,
) -> Result<(), SesError> {
    for child in items.iter().skip(1) {
        if head_is(child, "path")
            && let Some(p_items) = as_list(child)
        {
            if p_items.len() < 3 {
                return Err(SesError::IncompleteForm("wire path".to_string()));
            }
            let layer = as_text(&p_items[1])
                .ok_or_else(|| SesError::IncompleteForm("path layer".to_string()))?
                .to_string();
            let width_s = as_text(&p_items[2])
                .ok_or_else(|| SesError::IncompleteForm("path width".to_string()))?;
            let width_nm = scale_to_nm(width_s, unit_nm, factor)?;
            let coord_nodes = &p_items[3..];
            if !coord_nodes.len().is_multiple_of(2) {
                return Err(SesError::OddPathCoords(coord_nodes.len()));
            }
            if coord_nodes.len() < 4 {
                return Err(SesError::IncompleteForm("wire path".to_string()));
            }
            let mut pts = Vec::with_capacity(coord_nodes.len() / 2);
            for pair in coord_nodes.as_chunks::<2>().0 {
                let xs = as_text(&pair[0])
                    .ok_or_else(|| SesError::InvalidCoord("<list>".to_string()))?;
                let ys = as_text(&pair[1])
                    .ok_or_else(|| SesError::InvalidCoord("<list>".to_string()))?;
                pts.push((scale_to_nm(xs, unit_nm, factor)?, scale_to_nm(ys, unit_nm, factor)?));
            }
            for seg in pts.windows(2) {
                out_tracks.push(SesTrackNm {
                    net: net.to_string(),
                    layer: layer.clone(),
                    width_nm,
                    x1_nm: seg[0].0,
                    y1_nm: seg[0].1,
                    x2_nm: seg[1].0,
                    y2_nm: seg[1].1,
                });
            }
        }
    }
    Ok(())
}

fn parse_via(
    items: &[CstNode],
    net: &str,
    unit_nm: i128,
    factor: i128,
    out_vias: &mut Vec<SesViaNm>,
) -> Result<(), SesError> {
    if items.len() < 4 {
        return Err(SesError::IncompleteForm("via".to_string()));
    }
    let padstack = as_text(&items[1])
        .ok_or_else(|| SesError::IncompleteForm("via padstack".to_string()))?
        .to_string();
    let xs = as_text(&items[2]).ok_or_else(|| SesError::InvalidCoord("<list>".to_string()))?;
    let ys = as_text(&items[3]).ok_or_else(|| SesError::InvalidCoord("<list>".to_string()))?;
    out_vias.push(SesViaNm {
        net: net.to_string(),
        padstack,
        x_nm: scale_to_nm(xs, unit_nm, factor)?,
        y_nm: scale_to_nm(ys, unit_nm, factor)?,
    });
    Ok(())
}

/// Parse a Specctra `.ses` document into integer-nanometer tracks and vias.
pub fn parse_specctra_ses(input: &str) -> Result<SesImportResult, SesError> {
    let doc = CstDocument::parse(input)?;
    let session_node = doc
        .nodes
        .iter()
        .find(|n| head_is(n, "session"))
        .ok_or(SesError::MissingSession)?;
    let s_items = as_list(session_node).ok_or(SesError::MissingSession)?;
    let session_name = s_items
        .get(1)
        .and_then(as_text)
        .unwrap_or("unnamed")
        .to_string();

    // Default Specctra resolution: 1 um / 1 (1_000 nm per unit).
    let mut unit_nm: i128 = 1_000;
    let mut factor: i128 = 1;
    let mut tracks = Vec::new();
    let mut vias = Vec::new();

    for top in s_items.iter().skip(1) {
        if head_is(top, "routes")
            && let Some(r_items) = as_list(top)
        {
            for r_child in r_items.iter().skip(1) {
                if head_is(r_child, "resolution")
                    && let Some(res_items) = as_list(r_child)
                {
                    let (u, f) = parse_resolution(res_items)?;
                    unit_nm = u;
                    factor = f;
                } else if head_is(r_child, "network_out")
                    && let Some(no_items) = as_list(r_child)
                {
                    for net_node in no_items.iter().skip(1) {
                        if head_is(net_node, "net")
                            && let Some(n_items) = as_list(net_node)
                        {
                            let net_name = n_items
                                .get(1)
                                .and_then(as_text)
                                .ok_or_else(|| SesError::IncompleteForm("net name".to_string()))?;
                            for entry in n_items.iter().skip(2) {
                                if head_is(entry, "wire")
                                    && let Some(w_items) = as_list(entry)
                                {
                                    parse_wire(w_items, net_name, unit_nm, factor, &mut tracks)?;
                                } else if head_is(entry, "via")
                                    && let Some(v_items) = as_list(entry)
                                {
                                    parse_via(v_items, net_name, unit_nm, factor, &mut vias)?;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Ok(SesImportResult {
        session_name,
        tracks,
        vias,
    })
}
