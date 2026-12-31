pub mod forward_eco;
pub mod geo_reannotate;

pub use forward_eco::{BoardBoundingBox, ForwardEcoEngine, StagingTrayConfig};
pub use geo_reannotate::{GeoReannotationPlan, GeographicalReannotator, RefDesRenameRecord};

/// Check whether two refdes lists share a 1:1 bijective rename mapping.
pub fn is_bijective_rename_plan(plan: &GeoReannotationPlan) -> bool {
    let mut old_set = std::collections::HashSet::new();
    let mut new_set = std::collections::HashSet::new();
    for rec in &plan.renames {
        if !old_set.insert(rec.old_refdes.as_str()) || !new_set.insert(rec.new_refdes.as_str()) {
            return false;
        }
    }
    true
}
