//! # Vajra-Dhīr EDA — Component Placement & Simulated Annealing Engine
//!
//! Provides multi-threaded, deterministic simulated annealing placement optimizing
//! Half-Perimeter Wire Length (HPWL), overlap minimization, keepout avoidance,
//! and thermal distribution while strictly respecting human locks.

pub mod placer;

pub use placer::{
    KeepoutZone, Mdeg, Nm, PlacementMetrics, PlacementViolation, PlacerComponent, PlacerConfig,
    PlacerNet, PlacerPin, SimulatedAnnealingPlacer, ViolationKind, component_world_polygon,
    polygon_aabb, polygons_overlap_mtv, verify_placement_legality,
};
