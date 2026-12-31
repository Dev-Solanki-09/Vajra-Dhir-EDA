//! # Vajra-Dhīr EDA — Manual CAD Perfection Geometry Engine
//!
//! Provides R-Tree spatial acceleration for clearance/collision detection,
//! integer 2D polygon boolean operations, coupled differential pair trajectory generation,
//! interactive magnetic snapping, Figma-style smart guides, length-tuning meanders,
//! teardrop fillets, QFN paste windowpaning, multi-channel room replication,
//! and geometry-hash-bound DRC waivers.

pub mod bool2d;
pub mod diff_pair;
pub mod drc_extended;
pub mod drc_waiver_guard;
pub mod full_copper_drc;
pub mod interactive_router;
pub mod length_tuning;
pub mod mcad_clearance;
pub mod offset;
pub mod room_replication;
pub mod safety_mfg;
pub mod spatial;
pub mod sugiyama;
pub mod teardrops;
pub mod triangulate;
pub mod windowpaning;

pub use bool2d::{BoolGeomError, IntPoint2D, PolygonBooleanEngine};
pub use diff_pair::{CoupledDiffPairTrajectory, DifferentialPairEngine};
pub use drc_extended::{
    audit_copper_balance, audit_mlcc_flex, check_trace_clearance_with_net_ties,
    seg_to_seg_distance_nm, segments_intersect_i128, BoardEdgeNm, ExtendedDrcFinding,
    LayerCopperArea, MlccPlacement, NetTieBridge, TraceSegNm,
};
pub use drc_waiver_guard::{DrcWaiverGuard, DrcWaiverRecord, GeometrySnapshotItem};
pub use full_copper_drc::{
    BoardOutlineNm, CopperBoardInput, CopperPadNm, CopperTraceNm, CopperViaNm, CopperZoneNm,
    ComponentBoxNm, DrcViolationNm, FullCopperDrcEngine, FullCopperDrcReport,
};
pub use interactive_router::{
    GeomKind, InteractiveSpatialKernel, LiveDrcHit, SnapResult, SpatialItem,
};
pub use sugiyama::{
    LaidOutEdge, LaidOutGraph, LaidOutNode, SugiyamaEdge, SugiyamaGraph, SugiyamaNode,
    SugiyamaTier, layout_sugiyama,
};
pub use length_tuning::{LengthTuningEngine, MeanderParams, MeanderStyle, TunedTraceResult};
pub use mcad_clearance::{Box3dNm, Mcad3dClearanceEngine, Mcad3dClearanceReport, Mcad3dViolation};
pub use offset::{ArcVertexNm, OffsetContourEngine, OffsetError};
pub use room_replication::{
    ReplicatedComponent, ReplicatedRoomResult, ReplicatedTrace, RoomReplicationEngine,
};
pub use safety_mfg::{
    altitude_multiplier_x100, audit_flex_bend_radius, audit_pre_emc_return_path,
    compare_ipc_d356_netlist, evaluate_isolation, ipc7351_courtyard_nm,
    min_effective_slot_width_nm, CtiGroup, DensityLevel, FlexMode, InsulationClass,
    IpcD356ParityReport, IsolationReport, IsolationRequest, PollutionDegree,
};
pub use spatial::{CadSpatialIndex, GeomPoint, SpatialElement, SpatialKind};
pub use teardrops::{TeardropEngine, TeardropFillet, TeardropParams};
pub use triangulate::{CopperMeshNm, CopperTriangulator};
pub use windowpaning::{WindowpaneAperture, WindowpaneGrid, WindowpaningEngine};
