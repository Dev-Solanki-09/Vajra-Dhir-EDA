//! # Vajra-Dhīr EDA — Component Placement & Simulated Annealing Engine
//!
//! Provides multi-threaded, deterministic simulated annealing placement optimizing
//! Half-Perimeter Wire Length (HPWL), overlap minimization, keepout avoidance,
//! and thermal distribution while strictly respecting human locks.

pub mod high_speed;
pub mod placer;

pub use high_speed::{
    audit_backdrill_stub_nm, audit_rf_fence_pitch_nm, check_skew_matching_ps,
    glass_weave_angle_safe, max_rf_fence_pitch_nm, total_path_delay_ps, BackdrillReport,
    HighSpeedError, SignalPathTiming, SkewCheckResult, DEFAULT_VIA_DELAY_PS,
    MAX_BACKDRILL_STUB_NM, MIN_WEAVE_ANGLE_MDEG, SPEED_OF_LIGHT_MPS,
};

pub use placer::{
    KeepoutZone, Mdeg, Nm, PlacementMetrics, PlacementViolation, PlacerComponent, PlacerConfig,
    PlacerNet, PlacerPin, SimulatedAnnealingPlacer, ViolationKind, component_world_polygon,
    polygon_aabb, polygons_overlap_mtv, verify_placement_legality,
};
