use cavalier_contours::polyline::{PlineSource, PlineSourceMut, Polyline};
use thiserror::Error;

pub type Nm = i64;
/// +/- 10 meters safety bound well within float64 exact integer range (2^53) and i64.
pub const MAX_BOARD_COORD_NM: Nm = 10_000_000_000;

#[derive(Debug, Clone, PartialEq)]
pub struct ArcVertexNm {
    pub x_nm: Nm,
    pub y_nm: Nm,
    /// Sagitta bulge = tan(sweep_angle / 4.0); 0.0 denotes a straight segment.
    pub bulge: f64,
}

#[derive(Debug, Error)]
pub enum OffsetError {
    #[error("Offset requires at least 2 vertices for open or 3 for closed contour")]
    InsufficientVertices,
    #[error("Non-finite coordinate or bulge encountered at nm/mm solver boundary")]
    NonFiniteInput,
    #[error("Coordinate exceeds kernel precision/safety bound (+/-{MAX_BOARD_COORD_NM} nm)")]
    CoordinateOverflow,
}

pub struct OffsetContourEngine;

impl OffsetContourEngine {
    /// Computes arc-preserving parallel contour offsets via `cavalier_contours`.
    /// Converts signed `i64` nm coordinates to mm at the solver boundary and quantizes back to `i64` nm
    /// with explicit finite and precision-bounds guards.
    pub fn parallel_offset_nm(
        vertices: &[ArcVertexNm],
        is_closed: bool,
        offset_nm: Nm,
    ) -> Result<Vec<Vec<ArcVertexNm>>, OffsetError> {
        let min_len = if is_closed { 3 } else { 2 };
        if vertices.len() < min_len {
            return Err(OffsetError::InsufficientVertices);
        }
        if offset_nm.saturating_abs() > MAX_BOARD_COORD_NM {
            return Err(OffsetError::CoordinateOverflow);
        }

        let mut pline = if is_closed {
            Polyline::new_closed()
        } else {
            Polyline::new()
        };

        for v in vertices {
            if v.x_nm.saturating_abs() > MAX_BOARD_COORD_NM || v.y_nm.saturating_abs() > MAX_BOARD_COORD_NM {
                return Err(OffsetError::CoordinateOverflow);
            }
            if !v.bulge.is_finite() {
                return Err(OffsetError::NonFiniteInput);
            }
            pline.add(v.x_nm as f64 / 1_000_000.0, v.y_nm as f64 / 1_000_000.0, v.bulge);
        }

        let offset_mm = offset_nm as f64 / 1_000_000.0;
        let out_plines = pline.parallel_offset(offset_mm);

        let mut result = Vec::with_capacity(out_plines.len());
        for p in out_plines {
            let mut contour = Vec::with_capacity(p.vertex_count());
            for v in p.iter_vertexes() {
                if !v.x.is_finite() || !v.y.is_finite() || !v.bulge.is_finite() {
                    return Err(OffsetError::NonFiniteInput);
                }
                let rx = (v.x * 1_000_000.0).round();
                let ry = (v.y * 1_000_000.0).round();
                if rx.abs() > MAX_BOARD_COORD_NM as f64 || ry.abs() > MAX_BOARD_COORD_NM as f64 {
                    return Err(OffsetError::CoordinateOverflow);
                }
                contour.push(ArcVertexNm {
                    x_nm: rx as Nm,
                    y_nm: ry as Nm,
                    bulge: v.bulge,
                });
            }
            result.push(contour);
        }

        Ok(result)
    }
}
