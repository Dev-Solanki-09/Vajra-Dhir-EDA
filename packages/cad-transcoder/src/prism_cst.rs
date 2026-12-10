//! KiCAD-Prism / KiParse CST adapter for lossless PCB & Footprint inspection and editing.

use crate::sexpr_cst::{CstDocument, CstError, CstKind, CstNode};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PrismPad {
    pub number: String,
    pub pad_type: String,
    pub shape: String,
    pub x_nm: i64,
    pub y_nm: i64,
    pub size_x_nm: i64,
    pub size_y_nm: i64,
    pub drill_nm: i64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PrismFootprint {
    pub refdes: String,
    pub footprint_ref: String,
    pub x_nm: i64,
    pub y_nm: i64,
    pub rot_mdeg: i32,
    pub pads: Vec<PrismPad>,
}

#[derive(Debug, Clone)]
pub struct PrismBoardCst {
    doc: CstDocument,
}

impl PrismBoardCst {
    pub fn parse(input: &str) -> Result<Self, CstError> {
        Ok(Self {
            doc: CstDocument::parse(input)?,
        })
    }

    pub fn to_string_lossless(&self) -> String {
        self.doc.to_string_lossless()
    }

    pub fn footprints(&self) -> Vec<PrismFootprint> {
        let mut out = Vec::new();
        let Some(root) = self.doc.nodes.first() else {
            return out;
        };
        for fp in root.find_children("footprint") {
            let fp_ref = fp
                .children()
                .get(1)
                .and_then(CstNode::atom_or_str)
                .unwrap_or_default()
                .to_string();
            let mut refdes = String::new();
            for prop in fp.find_children("property") {
                if prop.children().get(1).and_then(CstNode::atom_or_str) == Some("Reference") {
                    if let Some(val) = prop.children().get(2).and_then(CstNode::atom_or_str) {
                        refdes = val.to_string();
                        break;
                    }
                }
            }
            let (x_nm, y_nm, rot_mdeg) = parse_at_nm(fp.find_child("at"));
            let mut pads = Vec::new();
            for pad in fp.find_children("pad") {
                let ch = pad.children();
                let number = ch.get(1).and_then(CstNode::atom_or_str).unwrap_or("1").to_string();
                let pad_type = ch.get(2).and_then(CstNode::atom_or_str).unwrap_or("smd").to_string();
                let shape = ch.get(3).and_then(CstNode::atom_or_str).unwrap_or("rect").to_string();
                let (px_nm, py_nm, _) = parse_at_nm(pad.find_child("at"));
                let (sx_nm, sy_nm) = parse_size_nm(pad.find_child("size"));
                let drill_nm = pad
                    .find_child("drill")
                    .and_then(|d| d.children().get(1))
                    .and_then(CstNode::atom_or_str)
                    .map(mm_str_to_nm)
                    .unwrap_or(0);
                pads.push(PrismPad {
                    number,
                    pad_type,
                    shape,
                    x_nm: px_nm,
                    y_nm: py_nm,
                    size_x_nm: sx_nm,
                    size_y_nm: sy_nm,
                    drill_nm,
                });
            }
            out.push(PrismFootprint {
                refdes,
                footprint_ref: fp_ref,
                x_nm,
                y_nm,
                rot_mdeg,
                pads,
            });
        }
        out
    }

    /// Update a footprint's `(at x y rot)` node in-place while preserving surrounding trivia & comments.
    pub fn set_footprint_at_nm(
        &mut self,
        target_refdes: &str,
        x_nm: i64,
        y_nm: i64,
        rot_mdeg: i32,
    ) -> bool {
        let Some(root) = self.doc.nodes.first_mut() else {
            return false;
        };
        let Some(root_children) = root.children_mut() else {
            return false;
        };
        for fp in root_children.iter_mut() {
            if fp.head_tag() != Some("footprint") {
                continue;
            }
            let is_match = fp.find_children("property").iter().any(|prop| {
                prop.children().get(1).and_then(CstNode::atom_or_str) == Some("Reference")
                    && prop.children().get(2).and_then(CstNode::atom_or_str) == Some(target_refdes)
            });
            if !is_match {
                continue;
            }
            let Some(at_node) = fp.find_child_mut("at") else {
                return false;
            };
            let Some(at_children) = at_node.children_mut() else {
                return false;
            };
            let x_str = nm_to_mm_str(x_nm);
            let y_str = nm_to_mm_str(y_nm);
            let r_str = mdeg_to_deg_str(rot_mdeg);
            *at_children = vec![
                CstNode {
                    leading_trivia: String::new(),
                    kind: CstKind::Atom("at".into()),
                },
                CstNode {
                    leading_trivia: " ".into(),
                    kind: CstKind::Atom(x_str),
                },
                CstNode {
                    leading_trivia: " ".into(),
                    kind: CstKind::Atom(y_str),
                },
                CstNode {
                    leading_trivia: " ".into(),
                    kind: CstKind::Atom(r_str),
                },
            ];
            return true;
        }
        false
    }
}

fn mm_str_to_nm(s: &str) -> i64 {
    s.trim()
        .parse::<f64>()
        .map(|v| (v * 1_000_000.0).round() as i64)
        .unwrap_or(0)
}

fn nm_to_mm_str(nm: i64) -> String {
    if nm == 0 {
        return "0".into();
    }
    let neg = nm < 0;
    let abs = nm.unsigned_abs();
    let whole = abs / 1_000_000;
    let frac = abs % 1_000_000;
    let body = if frac == 0 {
        format!("{}", whole)
    } else {
        let f = format!("{:06}", frac);
        format!("{}.{}", whole, f.trim_end_matches('0'))
    };
    if neg {
        format!("-{}", body)
    } else {
        body
    }
}

fn mdeg_to_deg_str(mdeg: i32) -> String {
    let val = mdeg.rem_euclid(360_000);
    if val == 0 {
        return "0".into();
    }
    let whole = val / 1000;
    let frac = val % 1000;
    if frac == 0 {
        format!("{}", whole)
    } else {
        let f = format!("{:03}", frac);
        format!("{}.{}", whole, f.trim_end_matches('0'))
    }
}

fn parse_at_nm(at_opt: Option<&CstNode>) -> (i64, i64, i32) {
    let Some(at_node) = at_opt else {
        return (0, 0, 0);
    };
    let ch = at_node.children();
    let x = ch.get(1).and_then(CstNode::atom_or_str).map(mm_str_to_nm).unwrap_or(0);
    let y = ch.get(2).and_then(CstNode::atom_or_str).map(mm_str_to_nm).unwrap_or(0);
    let r = ch
        .get(3)
        .and_then(CstNode::atom_or_str)
        .and_then(|s| s.parse::<f64>().ok())
        .map(|d| (d * 1000.0).round() as i32)
        .unwrap_or(0);
    (x, y, r)
}

fn parse_size_nm(sz_opt: Option<&CstNode>) -> (i64, i64) {
    let Some(sz_node) = sz_opt else {
        return (0, 0);
    };
    let ch = sz_node.children();
    let sx = ch.get(1).and_then(CstNode::atom_or_str).map(mm_str_to_nm).unwrap_or(0);
    let sy = ch.get(2).and_then(CstNode::atom_or_str).map(mm_str_to_nm).unwrap_or(0);
    (sx, sy)
}
