//! Leaf integer-nanometer types, canonical 23-code `ErrorCode`, UUIDv7 IDs,
//! and 100 nm quantized Canonical Semantic Hashing for Vajra-Dhīr EDA.

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fmt;
use uuid::Uuid;

/// 1 millimeter expressed in signed integer nanometers.
pub const NM_PER_MM: i64 = 1_000_000;
/// Quantization grid for Canonical Semantic Hashing (100 nm).
pub const CANONICAL_QUANT_NM: i64 = 100;
/// Full circle in millidegrees.
pub const MDEG_FULL_CIRCLE: i32 = 360_000;

/// Signed integer nanometer coordinate (`1 mm = 1_000_000 nm`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[repr(transparent)]
pub struct Nm(pub i64);

impl Nm {
    #[must_use]
    pub const fn from_mm(mm: i64) -> Option<Self> {
        match mm.checked_mul(NM_PER_MM) {
            Some(v) => Some(Self(v)),
            None => None,
        }
    }

    /// Quantize to the nearest 100 nm grid symmetrically around zero.
    #[must_use]
    pub const fn quantize_100nm(self) -> Self {
        let v = self.0 as i128;
        let q = if v >= 0 {
            (v + 50) / 100
        } else {
            (v - 50) / 100
        };
        Self((q * 100) as i64)
    }

    #[must_use]
    pub const fn checked_add(self, rhs: Self) -> Option<Self> {
        match self.0.checked_add(rhs.0) {
            Some(v) => Some(Self(v)),
            None => None,
        }
    }

    #[must_use]
    pub const fn checked_sub(self, rhs: Self) -> Option<Self> {
        match self.0.checked_sub(rhs.0) {
            Some(v) => Some(Self(v)),
            None => None,
        }
    }
}

/// Exact 2D planar point in signed integer nanometers.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct PointNm {
    pub x: Nm,
    pub y: Nm,
}

impl PointNm {
    #[must_use]
    pub const fn new(x_nm: i64, y_nm: i64) -> Self {
        Self {
            x: Nm(x_nm),
            y: Nm(y_nm),
        }
    }

    /// Exact squared Euclidean distance using `i128` to prevent overflow.
    #[must_use]
    pub const fn dist_sq_i128(self, other: Self) -> i128 {
        let dx = (self.x.0 as i128) - (other.x.0 as i128);
        let dy = (self.y.0 as i128) - (other.y.0 as i128);
        dx * dx + dy * dy
    }

    /// Signed 2D cross product `(a -> b) x (a -> c)` using `i128`.
    #[must_use]
    pub const fn cross_i128(a: Self, b: Self, c: Self) -> i128 {
        let abx = (b.x.0 as i128) - (a.x.0 as i128);
        let aby = (b.y.0 as i128) - (a.y.0 as i128);
        let acx = (c.x.0 as i128) - (a.x.0 as i128);
        let acy = (c.y.0 as i128) - (a.y.0 as i128);
        abx * acy - aby * acx
    }

    #[must_use]
    pub const fn quantize_100nm(self) -> Self {
        Self {
            x: self.x.quantize_100nm(),
            y: self.y.quantize_100nm(),
        }
    }
}

/// Angle stored in signed integer millidegrees normalized to `0..360_000`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[repr(transparent)]
pub struct Mdeg(i32);

impl Mdeg {
    #[must_use]
    pub const fn from_mdeg(raw: i32) -> Self {
        Self(raw.rem_euclid(MDEG_FULL_CIRCLE))
    }

    #[must_use]
    pub const fn from_deg(deg: i32) -> Self {
        Self((deg.wrapping_mul(1000)).rem_euclid(MDEG_FULL_CIRCLE))
    }

    #[must_use]
    pub const fn get(self) -> i32 {
        self.0
    }
}

/// Immutable UUIDv7 hardware entity identifier.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[repr(transparent)]
pub struct EntityId(pub Uuid);

impl EntityId {
    #[must_use]
    pub fn new_v7() -> Self {
        Self(Uuid::now_v7())
    }

    #[must_use]
    pub const fn as_uuid(self) -> Uuid {
        self.0
    }
}

impl fmt::Display for EntityId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

/// Canonical 23-code error enum aligned with `schemas/error.schema.json`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, thiserror::Error)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum ErrorCode {
    #[error("INVALID_JSON")]
    InvalidJson,
    #[error("INVALID_SCHEMA")]
    InvalidSchema,
    #[error("AUTH_REQUIRED")]
    AuthRequired,
    #[error("FORBIDDEN_PRINCIPAL")]
    ForbiddenPrincipal,
    #[error("ORIGIN_REJECTED")]
    OriginRejected,
    #[error("SYMLINK_ESCAPE")]
    SymlinkEscape,
    #[error("KERNEL_LOCK_VIOLATION")]
    KernelLockViolation,
    #[error("STALE_BASE_REV")]
    StaleBaseRev,
    #[error("PIN_PARITY_MISMATCH")]
    PinParityMismatch,
    #[error("UNKNOWN_NOT_SAFE")]
    UnknownNotSafe,
    #[error("DRC_VIOLATION")]
    DrcViolation,
    #[error("ERC_VIOLATION")]
    ErcViolation,
    #[error("IPC356_MISMATCH")]
    Ipc356Mismatch,
    #[error("UNCONVERGED_EM")]
    UnconvergedEm,
    #[error("RSS_CLASH")]
    RssClash,
    #[error("SPEND_CAP_EXCEEDED")]
    SpendCapExceeded,
    #[error("EGRESS_BLOCKED_NDA")]
    EgressBlockedNda,
    #[error("ENGINE_UNAVAILABLE")]
    EngineUnavailable,
    #[error("ENGINE_TIMEOUT")]
    EngineTimeout,
    #[error("ENGINE_CRASHED")]
    EngineCrashed,
    #[error("TOOL_VERSION_MISMATCH")]
    ToolVersionMismatch,
    #[error("MERGE_CONFLICT")]
    MergeConflict,
    #[error("GATE8_HUMAN_ONLY")]
    Gate8HumanOnly,
}

impl ErrorCode {
    pub const ALL: [Self; 23] = [
        Self::InvalidJson,
        Self::InvalidSchema,
        Self::AuthRequired,
        Self::ForbiddenPrincipal,
        Self::OriginRejected,
        Self::SymlinkEscape,
        Self::KernelLockViolation,
        Self::StaleBaseRev,
        Self::PinParityMismatch,
        Self::UnknownNotSafe,
        Self::DrcViolation,
        Self::ErcViolation,
        Self::Ipc356Mismatch,
        Self::UnconvergedEm,
        Self::RssClash,
        Self::SpendCapExceeded,
        Self::EgressBlockedNda,
        Self::EngineUnavailable,
        Self::EngineTimeout,
        Self::EngineCrashed,
        Self::ToolVersionMismatch,
        Self::MergeConflict,
        Self::Gate8HumanOnly,
    ];

    #[must_use]
    pub const fn http_status(self) -> u16 {
        match self {
            Self::InvalidJson | Self::InvalidSchema => 400,
            Self::AuthRequired => 401,
            Self::ForbiddenPrincipal
            | Self::OriginRejected
            | Self::SymlinkEscape
            | Self::EgressBlockedNda
            | Self::Gate8HumanOnly => 403,
            Self::StaleBaseRev | Self::MergeConflict => 409,
            Self::KernelLockViolation => 423,
            Self::SpendCapExceeded => 429,
            Self::PinParityMismatch
            | Self::UnknownNotSafe
            | Self::DrcViolation
            | Self::ErcViolation
            | Self::Ipc356Mismatch
            | Self::UnconvergedEm
            | Self::RssClash
            | Self::ToolVersionMismatch => 422,
            Self::EngineUnavailable => 503,
            Self::EngineTimeout => 504,
            Self::EngineCrashed => 500,
        }
    }
}

/// A canonical hardware record fed into the 100 nm semantic hash.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CanonicalEntity {
    pub table: String,
    pub uuid: String,
    pub deleted: bool,
    pub coords_nm: BTreeMap<String, i64>,
    pub attrs: BTreeMap<String, String>,
}

const TRANSIENT_ATTR_KEYS: &[&str] = &[
    "ui_selected",
    "ui_hovered",
    "viewport_zoom",
    "updated_at",
    "last_rendered_ms",
];

/// Compute lowercase hex SHA-256 over canonical, 100 nm-quantized entities.
///
/// Drops deleted records and transient UI fields, sorts records by `(table, uuid)`,
/// quantizes every coordinate in `coords_nm` to 100 nm, and serializes without floats.
pub fn canonical_semantic_hash(entities: &[CanonicalEntity]) -> Result<String, serde_json::Error> {
    let mut normalized: Vec<CanonicalEntity> = entities
        .iter()
        .filter(|e| !e.deleted)
        .map(|e| {
            let coords_nm = e
                .coords_nm
                .iter()
                .map(|(k, v)| (k.clone(), Nm(*v).quantize_100nm().0))
                .collect::<BTreeMap<_, _>>();
            let attrs = e
                .attrs
                .iter()
                .filter(|(k, _)| !TRANSIENT_ATTR_KEYS.contains(&k.as_str()))
                .map(|(k, v)| (k.clone(), v.clone()))
                .collect::<BTreeMap<_, _>>();
            CanonicalEntity {
                table: e.table.clone(),
                uuid: e.uuid.clone(),
                deleted: false,
                coords_nm,
                attrs,
            }
        })
        .collect();

    normalized.sort_by(|a, b| a.table.cmp(&b.table).then_with(|| a.uuid.cmp(&b.uuid)));
    let payload = serde_json::to_vec(&normalized)?;
    let digest = Sha256::digest(payload);
    Ok(format!("{digest:x}"))
}
