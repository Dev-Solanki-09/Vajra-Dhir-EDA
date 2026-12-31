use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use vd_ir::model::*;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ComponentChange {
    pub refdes: String,
    pub kind: ComponentChangeKind,
    pub details: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum ComponentChangeKind {
    Added,
    Removed,
    Moved { dx_nm: Nm, dy_nm: Nm, drot_mdeg: i32 },
    FootprintChanged { old_fp: String, new_fp: String },
    ValueChanged { old_val: String, new_val: String },
    SideChanged { old_side: String, new_side: String },
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LayerDiffSummary {
    pub layer_name: String,
    pub added_features_count: usize,
    pub removed_features_count: usize,
    pub unchanged_features_count: usize,
    pub net_area_change_nm2: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PcbDiffReport {
    pub rev_a_label: String,
    pub rev_b_label: String,
    pub component_changes: Vec<ComponentChange>,
    pub layer_summaries: Vec<LayerDiffSummary>,
    pub svg_diff_markup: String,
}

pub struct PcbDiffEngine;

impl PcbDiffEngine {
    fn xml_escape(s: &str) -> String {
        s.replace('&', "&amp;")
            .replace('<', "&lt;")
            .replace('>', "&gt;")
            .replace('"', "&quot;")
            .replace('\'', "&apos;")
    }

    fn side_to_layer(side: &str) -> String {
        if side.eq_ignore_ascii_case("bottom") {
            "B.Cu".to_string()
        } else {
            "F.Cu".to_string()
        }
    }

    fn trace_area_nm2(x1: Nm, y1: Nm, x2: Nm, y2: Nm, width: Nm) -> i128 {
        let dx = (x2 as i128 - x1 as i128) as f64;
        let dy = (y2 as i128 - y1 as i128) as f64;
        let len_nm = dx.hypot(dy).round() as i128;
        len_nm.saturating_mul(width.max(0) as i128)
    }

    /// Computes full structural and visual difference between two revisions of a hardware design.
    pub fn compute_diff(
        rev_a_label: &str,
        rev_a_entities: &[HardwareEntity],
        rev_b_label: &str,
        rev_b_entities: &[HardwareEntity],
    ) -> PcbDiffReport {
        let mut comp_a_map: BTreeMap<String, &HardwareEntity> = BTreeMap::new();
        let mut comp_b_map: BTreeMap<String, &HardwareEntity> = BTreeMap::new();

        for e in rev_a_entities {
            if let HardwareEntity::Component { meta, refdes, .. } = e
                && !meta.deleted
            {
                comp_a_map.insert(refdes.clone(), e);
            }
        }

        for e in rev_b_entities {
            if let HardwareEntity::Component { meta, refdes, .. } = e
                && !meta.deleted
            {
                comp_b_map.insert(refdes.clone(), e);
            }
        }

        let mut comp_changes = Vec::new();
        let mut layers: BTreeSet<String> = BTreeSet::new();
        let mut layer_added: BTreeMap<String, usize> = BTreeMap::new();
        let mut layer_removed: BTreeMap<String, usize> = BTreeMap::new();
        let mut layer_unchanged: BTreeMap<String, usize> = BTreeMap::new();
        let mut layer_area_delta: BTreeMap<String, i128> = BTreeMap::new();

        // 1. Check for removed or modified components
        for (refdes, e_a) in &comp_a_map {
            let HardwareEntity::Component {
                x_nm: xa,
                y_nm: ya,
                rot_mdeg: rota,
                side: side_a,
                footprint_ref: fpa,
                value_str: vala,
                courtyard_w_nm: wa,
                courtyard_h_nm: ha,
                ..
            } = e_a
            else {
                continue;
            };
            let la = Self::side_to_layer(side_a);
            let area_a = (*wa as i128).max(0).saturating_mul((*ha as i128).max(0));
            layers.insert(la.clone());

            match comp_b_map.get(refdes) {
                Some(e_b) => {
                    if let HardwareEntity::Component {
                        x_nm: xb,
                        y_nm: yb,
                        rot_mdeg: rotb,
                        side: side_b,
                        footprint_ref: fpb,
                        value_str: valb,
                        courtyard_w_nm: wb,
                        courtyard_h_nm: hb,
                        ..
                    } = e_b
                    {
                        let lb = Self::side_to_layer(side_b);
                        let area_b = (*wb as i128).max(0).saturating_mul((*hb as i128).max(0));
                        layers.insert(lb.clone());
                        let mut changed = false;

                        if xa != xb || ya != yb || rota != rotb {
                            changed = true;
                            comp_changes.push(ComponentChange {
                                refdes: refdes.clone(),
                                kind: ComponentChangeKind::Moved {
                                    dx_nm: *xb - *xa,
                                    dy_nm: *yb - *ya,
                                    drot_mdeg: *rotb - *rota,
                                },
                                details: format!(
                                    "Moved by ({:.2} mm, {:.2} mm)",
                                    (*xb as i128 - *xa as i128) as f64 * 1e-6,
                                    (*yb as i128 - *ya as i128) as f64 * 1e-6
                                ),
                            });
                        }
                        if side_a != side_b {
                            changed = true;
                            comp_changes.push(ComponentChange {
                                refdes: refdes.clone(),
                                kind: ComponentChangeKind::SideChanged {
                                    old_side: side_a.clone(),
                                    new_side: side_b.clone(),
                                },
                                details: format!("Side changed from {} to {}", side_a, side_b),
                            });
                        }
                        if fpa != fpb {
                            changed = true;
                            comp_changes.push(ComponentChange {
                                refdes: refdes.clone(),
                                kind: ComponentChangeKind::FootprintChanged {
                                    old_fp: fpa.clone(),
                                    new_fp: fpb.clone(),
                                },
                                details: format!("Footprint changed from {} to {}", fpa, fpb),
                            });
                        }
                        if vala != valb {
                            changed = true;
                            comp_changes.push(ComponentChange {
                                refdes: refdes.clone(),
                                kind: ComponentChangeKind::ValueChanged {
                                    old_val: vala.clone(),
                                    new_val: valb.clone(),
                                },
                                details: format!("Value changed from {} to {}", vala, valb),
                            });
                        }

                        if la != lb {
                            *layer_removed.entry(la.clone()).or_insert(0) += 1;
                            *layer_area_delta.entry(la).or_insert(0) -= area_a;
                            *layer_added.entry(lb.clone()).or_insert(0) += 1;
                            *layer_area_delta.entry(lb).or_insert(0) += area_b;
                        } else {
                            *layer_area_delta.entry(lb.clone()).or_insert(0) += area_b - area_a;
                            if !changed {
                                *layer_unchanged.entry(lb).or_insert(0) += 1;
                            }
                        }
                    }
                }
                None => {
                    *layer_removed.entry(la.clone()).or_insert(0) += 1;
                    *layer_area_delta.entry(la).or_insert(0) -= area_a;
                    comp_changes.push(ComponentChange {
                        refdes: refdes.clone(),
                        kind: ComponentChangeKind::Removed,
                        details: format!("Component {} was removed", refdes),
                    });
                }
            }
        }

        // 2. Check for added components
        for (refdes, e_b) in &comp_b_map {
            if !comp_a_map.contains_key(refdes)
                && let HardwareEntity::Component {
                    side: side_b,
                    courtyard_w_nm: wb,
                    courtyard_h_nm: hb,
                    ..
                } = e_b
            {
                let lb = Self::side_to_layer(side_b);
                let area_b = (*wb as i128).max(0).saturating_mul((*hb as i128).max(0));
                layers.insert(lb.clone());
                *layer_added.entry(lb.clone()).or_insert(0) += 1;
                *layer_area_delta.entry(lb).or_insert(0) += area_b;
                comp_changes.push(ComponentChange {
                    refdes: refdes.clone(),
                    kind: ComponentChangeKind::Added,
                    details: format!("Component {} was added", refdes),
                });
            }
        }

        // 3. Real per-layer courtyard area delta summary
        let layer_summaries = layers
            .into_iter()
            .map(|layer_name| {
                let added = *layer_added.get(&layer_name).unwrap_or(&0);
                let removed = *layer_removed.get(&layer_name).unwrap_or(&0);
                let unchanged = *layer_unchanged.get(&layer_name).unwrap_or(&0);
                let area_delta = layer_area_delta
                    .get(&layer_name)
                    .copied()
                    .unwrap_or(0)
                    .clamp(i64::MIN as i128, i64::MAX as i128) as i64;
                LayerDiffSummary {
                    layer_name,
                    added_features_count: added,
                    removed_features_count: removed,
                    unchanged_features_count: unchanged,
                    net_area_change_nm2: area_delta,
                }
            })
            .collect();

        // 4. Generate escaped SVG Visual Diff
        let svg = Self::generate_svg_diff(rev_a_label, rev_b_label, &comp_changes);

        PcbDiffReport {
            rev_a_label: rev_a_label.to_string(),
            rev_b_label: rev_b_label.to_string(),
            component_changes: comp_changes,
            layer_summaries,
            svg_diff_markup: svg,
        }
    }

    fn generate_svg_diff(rev_a: &str, rev_b: &str, changes: &[ComponentChange]) -> String {
        let mut svg = String::from(r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="100%" height="100%" style="background:#0b0e14; font-family:sans-serif;">"#);
        svg.push_str(&format!(
            r##"<text x="20" y="30" fill="#94a3b8" font-size="14">Vajra-Dhīr Visual Diff: {} → {}</text>"##,
            Self::xml_escape(rev_a),
            Self::xml_escape(rev_b)
        ));
        svg.push_str(r#"<g transform="translate(20, 60)">"#);
        svg.push_str(r##"<rect x="0" y="0" width="760" height="500" fill="#12161f" stroke="#222733" rx="8"/>"##);
        svg.push_str(r##"<text x="20" y="40" fill="#10B981" font-size="12">● Green: Added</text>"##);
        svg.push_str(r##"<text x="140" y="40" fill="#EF4444" font-size="12">● Red: Removed</text>"##);
        svg.push_str(r##"<text x="260" y="40" fill="#3B82F6" font-size="12">● Blue: Modified</text>"##);

        let mut y = 80;
        for c in changes.iter().take(10) {
            let color = match c.kind {
                ComponentChangeKind::Added => "#10B981",
                ComponentChangeKind::Removed => "#EF4444",
                _ => "#3B82F6",
            };
            svg.push_str(&format!(
                r#"<text x="20" y="{}" fill="{}" font-size="11">{}: {}</text>"#,
                y,
                color,
                Self::xml_escape(&c.refdes),
                Self::xml_escape(&c.details)
            ));
            y += 24;
        }
        if changes.len() > 10 {
            svg.push_str(&format!(
                r##"<text x="20" y="{}" fill="#94a3b8" font-size="11">... and {} more changes</text>"##,
                y,
                changes.len() - 10
            ));
        }

        svg.push_str("</g></svg>");
        svg
    }

    /// Clean-room trace + layer delta diff across two i64 nanometer PCB revisions.
    #[allow(clippy::type_complexity)]
    pub fn compute_trace_and_layer_diff(
        rev_a_label: &str,
        traces_a: &[(String, String, Nm, Nm, Nm, Nm, Nm)], // (id, layer, x1, y1, x2, y2, width)
        rev_b_label: &str,
        traces_b: &[(String, String, Nm, Nm, Nm, Nm, Nm)],
    ) -> PcbDiffReport {
        let mut by_id_a = BTreeMap::new();
        let mut by_id_b = BTreeMap::new();
        let mut layers: BTreeSet<String> = BTreeSet::new();

        for t in traces_a {
            by_id_a.insert(t.0.as_str(), t);
            layers.insert(t.1.clone());
        }
        for t in traces_b {
            by_id_b.insert(t.0.as_str(), t);
            layers.insert(t.1.clone());
        }

        let mut changes = Vec::new();
        let mut layer_added: BTreeMap<String, usize> = BTreeMap::new();
        let mut layer_removed: BTreeMap<String, usize> = BTreeMap::new();
        let mut layer_unchanged: BTreeMap<String, usize> = BTreeMap::new();
        let mut layer_area_delta: BTreeMap<String, i128> = BTreeMap::new();

        for (id, ta) in &by_id_a {
            let area_a = Self::trace_area_nm2(ta.2, ta.3, ta.4, ta.5, ta.6);
            match by_id_b.get(id) {
                Some(tb) => {
                    let area_b = Self::trace_area_nm2(tb.2, tb.3, tb.4, tb.5, tb.6);
                    let layer_changed = ta.1 != tb.1;
                    let geom_changed =
                        ta.2 != tb.2 || ta.3 != tb.3 || ta.4 != tb.4 || ta.5 != tb.5 || ta.6 != tb.6;

                    if layer_changed {
                        *layer_removed.entry(ta.1.clone()).or_insert(0) += 1;
                        *layer_area_delta.entry(ta.1.clone()).or_insert(0) -= area_a;
                        *layer_added.entry(tb.1.clone()).or_insert(0) += 1;
                        *layer_area_delta.entry(tb.1.clone()).or_insert(0) += area_b;
                        changes.push(ComponentChange {
                            refdes: (*id).to_string(),
                            kind: ComponentChangeKind::SideChanged {
                                old_side: ta.1.clone(),
                                new_side: tb.1.clone(),
                            },
                            details: format!("Trace moved from layer {} to {}", ta.1, tb.1),
                        });
                    }
                    if geom_changed {
                        if !layer_changed {
                            *layer_added.entry(tb.1.clone()).or_insert(0) += 1;
                            *layer_area_delta.entry(tb.1.clone()).or_insert(0) += area_b - area_a;
                        }
                        let dx_nm = if tb.2 != ta.2 { tb.2 - ta.2 } else { tb.4 - ta.4 };
                        let dy_nm = if tb.3 != ta.3 { tb.3 - ta.3 } else { tb.5 - ta.5 };
                        changes.push(ComponentChange {
                            refdes: (*id).to_string(),
                            kind: ComponentChangeKind::Moved {
                                dx_nm,
                                dy_nm,
                                drot_mdeg: 0,
                            },
                            details: format!("Trace modified on {}", tb.1),
                        });
                    }
                    if !layer_changed && !geom_changed {
                        *layer_unchanged.entry(ta.1.clone()).or_insert(0) += 1;
                    }
                }
                None => {
                    *layer_removed.entry(ta.1.clone()).or_insert(0) += 1;
                    *layer_area_delta.entry(ta.1.clone()).or_insert(0) -= area_a;
                    changes.push(ComponentChange {
                        refdes: (*id).to_string(),
                        kind: ComponentChangeKind::Removed,
                        details: format!("Trace removed from {}", ta.1),
                    });
                }
            }
        }
        for (id, tb) in &by_id_b {
            if !by_id_a.contains_key(id) {
                let area_b = Self::trace_area_nm2(tb.2, tb.3, tb.4, tb.5, tb.6);
                *layer_added.entry(tb.1.clone()).or_insert(0) += 1;
                *layer_area_delta.entry(tb.1.clone()).or_insert(0) += area_b;
                changes.push(ComponentChange {
                    refdes: (*id).to_string(),
                    kind: ComponentChangeKind::Added,
                    details: format!("Trace added on {}", tb.1),
                });
            }
        }

        let layer_summaries = layers
            .into_iter()
            .map(|layer_name| {
                let added = *layer_added.get(&layer_name).unwrap_or(&0);
                let removed = *layer_removed.get(&layer_name).unwrap_or(&0);
                let unchanged = *layer_unchanged.get(&layer_name).unwrap_or(&0);
                let area_delta = layer_area_delta
                    .get(&layer_name)
                    .copied()
                    .unwrap_or(0)
                    .clamp(i64::MIN as i128, i64::MAX as i128) as i64;
                LayerDiffSummary {
                    layer_name,
                    added_features_count: added,
                    removed_features_count: removed,
                    unchanged_features_count: unchanged,
                    net_area_change_nm2: area_delta,
                }
            })
            .collect();

        let svg = Self::generate_svg_diff(rev_a_label, rev_b_label, &changes);
        PcbDiffReport {
            rev_a_label: rev_a_label.to_string(),
            rev_b_label: rev_b_label.to_string(),
            component_changes: changes,
            layer_summaries,
            svg_diff_markup: svg,
        }
    }
}
