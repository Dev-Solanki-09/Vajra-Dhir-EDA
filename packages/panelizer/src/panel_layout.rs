use serde::{Deserialize, Serialize};
use thiserror::Error;
use vd_ir::model::*;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum PanelError {
    #[error("Panel grid rows and cols must be >= 1")]
    EmptyGrid,
    #[error("Board dimensions must be strictly positive (got {w_nm} x {h_nm} nm)")]
    InvalidBoardDimensions { w_nm: Nm, h_nm: Nm },
    #[error("Rail width and spacing must be non-negative")]
    NegativeMargin,
    #[error("Rail width {rail_width_nm} nm is narrower than 3.2 mm tooling hole diameter")]
    RailTooNarrowForTooling { rail_width_nm: Nm },
    #[error("Panel width {total_width_nm} nm is too narrow for non-overlapping corner fiducials")]
    PanelTooNarrowForFiducials { total_width_nm: Nm },
    #[error("Board width {board_width_nm} nm is narrower than 5-hole mouse-bite tab span (3.7 mm)")]
    BoardTooNarrowForMouseBites { board_width_nm: Nm },
    #[error("Panel dimensions overflow signed i64 nanometers")]
    DimensionOverflow,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum SeparationMethod {
    MouseBites,
    VScore,
    MilledSlots,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PanelConfiguration {
    pub rows: usize,
    pub cols: usize,
    pub board_width_nm: Nm,
    pub board_height_nm: Nm,
    pub rail_width_nm: Nm,   // standard 5.0 mm = 5_000_000 nm
    pub spacing_x_nm: Nm,    // e.g. 2.0 mm milled slot
    pub spacing_y_nm: Nm,    // e.g. 2.0 mm milled slot
    pub separation: SeparationMethod,
}

impl Default for PanelConfiguration {
    fn default() -> Self {
        Self {
            rows: 2,
            cols: 3,
            board_width_nm: 50_000_000,  // 50 mm
            board_height_nm: 40_000_000, // 40 mm
            rail_width_nm: 5_000_000,    // 5 mm rails
            spacing_x_nm: 2_000_000,     // 2 mm gap
            spacing_y_nm: 2_000_000,
            separation: SeparationMethod::MouseBites,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PerforationHole {
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub diameter_nm: Nm, // e.g. 500_000 nm (0.5 mm)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FiducialMarker {
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub copper_diameter_nm: Nm, // 1_000_000 nm (1.0 mm)
    pub mask_clearance_nm: Nm,  // 2_000_000 nm (2.0 mm)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ToolingHole {
    pub x_nm: Nm,
    pub y_nm: Nm,
    pub diameter_nm: Nm, // 3_200_000 nm (3.2 mm NPTH for conveyor pins)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PanelLayoutReport {
    pub total_width_nm: Nm,
    pub total_height_nm: Nm,
    pub total_boards_count: usize,
    pub board_area_utilization_pct: f64,
    pub perforation_holes: Vec<PerforationHole>,
    pub fiducials: Vec<FiducialMarker>,
    pub tooling_holes: Vec<ToolingHole>,
    pub v_score_lines_count: usize,
}

pub struct PanelizerEngine;

impl PanelizerEngine {
    const TOOLING_HOLE_DIAM_NM: Nm = 3_200_000;
    const FIDUCIAL_EDGE_INSET_NM: Nm = 7_000_000;
    const MOUSE_BITE_HOLE_DIAM_NM: Nm = 500_000;
    const MOUSE_BITE_HOLE_PITCH_NM: Nm = 800_000;

    /// Validated panel generator that fails closed on degenerate geometry, overflow,
    /// rail breakout, overlapping fiducials, or overhanging mouse-bite tabs.
    pub fn try_generate_panel(config: &PanelConfiguration) -> Result<PanelLayoutReport, PanelError> {
        if config.rows == 0 || config.cols == 0 {
            return Err(PanelError::EmptyGrid);
        }
        if config.board_width_nm <= 0 || config.board_height_nm <= 0 {
            return Err(PanelError::InvalidBoardDimensions {
                w_nm: config.board_width_nm,
                h_nm: config.board_height_nm,
            });
        }
        if config.rail_width_nm < 0 || config.spacing_x_nm < 0 || config.spacing_y_nm < 0 {
            return Err(PanelError::NegativeMargin);
        }
        if config.rail_width_nm < Self::TOOLING_HOLE_DIAM_NM {
            return Err(PanelError::RailTooNarrowForTooling {
                rail_width_nm: config.rail_width_nm,
            });
        }

        let active_w_128 = (config.cols as i128) * (config.board_width_nm as i128)
            + (config.cols.saturating_sub(1) as i128) * (config.spacing_x_nm as i128);
        let active_h_128 = (config.rows as i128) * (config.board_height_nm as i128)
            + (config.rows.saturating_sub(1) as i128) * (config.spacing_y_nm as i128);
        let total_w_128 = active_w_128 + 2_i128 * (config.rail_width_nm as i128);
        let total_h_128 = active_h_128 + 2_i128 * (config.rail_width_nm as i128);
        if total_w_128 > i64::MAX as i128 || total_h_128 > i64::MAX as i128 {
            return Err(PanelError::DimensionOverflow);
        }
        let total_width_nm = total_w_128 as Nm;
        let fid_offset_nm = config.rail_width_nm / 2;
        if total_width_nm <= 2 * (fid_offset_nm + Self::FIDUCIAL_EDGE_INSET_NM) {
            return Err(PanelError::PanelTooNarrowForFiducials { total_width_nm });
        }
        let tab_span_nm = 4 * Self::MOUSE_BITE_HOLE_PITCH_NM + Self::MOUSE_BITE_HOLE_DIAM_NM;
        if config.separation == SeparationMethod::MouseBites && config.board_width_nm < tab_span_nm {
            return Err(PanelError::BoardTooNarrowForMouseBites {
                board_width_nm: config.board_width_nm,
            });
        }

        Ok(Self::generate_panel(config))
    }

    /// Generates a complete production panel with rails, tooling holes, fiducials, and breakout tabs.
    pub fn generate_panel(config: &PanelConfiguration) -> PanelLayoutReport {
        let active_w = (config.cols as i128 * config.board_width_nm as i128)
            + ((config.cols.saturating_sub(1)) as i128 * config.spacing_x_nm as i128);
        let active_h = (config.rows as i128 * config.board_height_nm as i128)
            + ((config.rows.saturating_sub(1)) as i128 * config.spacing_y_nm as i128);

        let total_width_nm = (active_w + 2_i128 * config.rail_width_nm as i128)
            .clamp(0, i64::MAX as i128) as Nm;
        let total_height_nm = (active_h + 2_i128 * config.rail_width_nm as i128)
            .clamp(0, i64::MAX as i128) as Nm;

        let total_boards_count = config.rows.saturating_mul(config.cols);
        let total_board_area_nm2 = total_boards_count as f64
            * (config.board_width_nm.max(0) as f64 * config.board_height_nm.max(0) as f64);
        let total_panel_area_nm2 = total_width_nm as f64 * total_height_nm as f64;
        let board_area_utilization_pct = if total_panel_area_nm2 > 0.0 {
            (total_board_area_nm2 / total_panel_area_nm2) * 100.0
        } else {
            0.0
        };

        // 1. Tooling holes: 4 corners of the panel rails (centered in rail margin, e.g. 2.5mm from edges)
        let margin_nm = config.rail_width_nm / 2;
        let tooling_holes = vec![
            ToolingHole { x_nm: margin_nm, y_nm: margin_nm, diameter_nm: Self::TOOLING_HOLE_DIAM_NM },
            ToolingHole { x_nm: total_width_nm - margin_nm, y_nm: margin_nm, diameter_nm: Self::TOOLING_HOLE_DIAM_NM },
            ToolingHole { x_nm: margin_nm, y_nm: total_height_nm - margin_nm, diameter_nm: Self::TOOLING_HOLE_DIAM_NM },
            ToolingHole { x_nm: total_width_nm - margin_nm, y_nm: total_height_nm - margin_nm, diameter_nm: Self::TOOLING_HOLE_DIAM_NM },
        ];

        // 2. Optical Fiducials: 3 corners for non-symmetric machine vision orientation
        let fid_offset_nm = config.rail_width_nm / 2;
        let fiducials = vec![
            FiducialMarker { x_nm: fid_offset_nm + Self::FIDUCIAL_EDGE_INSET_NM, y_nm: fid_offset_nm, copper_diameter_nm: 1_000_000, mask_clearance_nm: 2_000_000 },
            FiducialMarker { x_nm: total_width_nm - fid_offset_nm - Self::FIDUCIAL_EDGE_INSET_NM, y_nm: fid_offset_nm, copper_diameter_nm: 1_000_000, mask_clearance_nm: 2_000_000 },
            FiducialMarker { x_nm: fid_offset_nm + Self::FIDUCIAL_EDGE_INSET_NM, y_nm: total_height_nm - fid_offset_nm, copper_diameter_nm: 1_000_000, mask_clearance_nm: 2_000_000 },
        ];

        // 3. Separation features
        let mut perforation_holes = Vec::new();
        let mut v_score_lines_count = 0;

        match config.separation {
            SeparationMethod::MouseBites => {
                // Generate 5-hole perforation tabs across each board bridge
                let hole_diam = Self::MOUSE_BITE_HOLE_DIAM_NM; // 0.5 mm
                let hole_pitch = Self::MOUSE_BITE_HOLE_PITCH_NM; // 0.8 mm pitch

                for r in 0..config.rows {
                    for c in 0..config.cols {
                        let bx = config.rail_width_nm + (c as Nm * (config.board_width_nm + config.spacing_x_nm));
                        let by = config.rail_width_nm + (r as Nm * (config.board_height_nm + config.spacing_y_nm));

                        // Top tab center
                        let tab_center_x = bx + (config.board_width_nm / 2);
                        let tab_y = by + config.board_height_nm;

                        for k in -2..=2 {
                            perforation_holes.push(PerforationHole {
                                x_nm: tab_center_x + (k * hole_pitch),
                                y_nm: tab_y,
                                diameter_nm: hole_diam,
                            });
                        }
                    }
                }
            }
            SeparationMethod::VScore => {
                v_score_lines_count = (config.rows.saturating_sub(1)) + (config.cols.saturating_sub(1));
            }
            SeparationMethod::MilledSlots => {}
        }

        PanelLayoutReport {
            total_width_nm,
            total_height_nm,
            total_boards_count,
            board_area_utilization_pct,
            perforation_holes,
            fiducials,
            tooling_holes,
            v_score_lines_count,
        }
    }

    /// Exports a pure-MIT KiCad 10 S-expression (.kicad_pcb) panel layout from i64 nanometer geometry.
    pub fn export_kicad10_panel_pcb(config: &PanelConfiguration, report: &PanelLayoutReport) -> String {
        let nm_to_mm = |nm: Nm| -> f64 { nm as f64 / 1_000_000.0 };
        let mut out = String::new();
        out.push_str("(kicad_pcb (version 20240108) (generator \"vd-panelizer\")\n");
        out.push_str(&format!(
            "  (gr_rect (start 0.000000 0.000000) (end {:.6} {:.6}) (stroke (width 0.15) (type solid)) (fill none) (layer \"Edge.Cuts\"))\n",
            nm_to_mm(report.total_width_nm),
            nm_to_mm(report.total_height_nm)
        ));

        for r in 0..config.rows {
            for c in 0..config.cols {
                let bx = config.rail_width_nm + (c as Nm * (config.board_width_nm + config.spacing_x_nm));
                let by = config.rail_width_nm + (r as Nm * (config.board_height_nm + config.spacing_y_nm));
                out.push_str(&format!(
                    "  (gr_rect (start {:.6} {:.6}) (end {:.6} {:.6}) (stroke (width 0.15) (type solid)) (fill none) (layer \"Edge.Cuts\"))\n",
                    nm_to_mm(bx),
                    nm_to_mm(by),
                    nm_to_mm(bx + config.board_width_nm),
                    nm_to_mm(by + config.board_height_nm)
                ));
            }
        }

        for th in &report.tooling_holes {
            out.push_str(&format!(
                "  (footprint \"MountingHole:MountingHole_3.2mm\" (layer \"F.Cu\") (at {:.6} {:.6}) (pad \"1\" np_thru_hole circle (at 0 0) (size {:.6} {:.6}) (drill {:.6}) (layers \"*.Cu\" \"*.Mask\")))\n",
                nm_to_mm(th.x_nm),
                nm_to_mm(th.y_nm),
                nm_to_mm(th.diameter_nm),
                nm_to_mm(th.diameter_nm),
                nm_to_mm(th.diameter_nm)
            ));
        }

        for fid in &report.fiducials {
            out.push_str(&format!(
                "  (footprint \"Fiducial:Fiducial_1mm_Mask2mm\" (layer \"F.Cu\") (at {:.6} {:.6}) (pad \"1\" smd circle (at 0 0) (size {:.6} {:.6}) (layers \"F.Cu\" \"F.Mask\") (solder_mask_margin {:.6})))\n",
                nm_to_mm(fid.x_nm),
                nm_to_mm(fid.y_nm),
                nm_to_mm(fid.copper_diameter_nm),
                nm_to_mm(fid.copper_diameter_nm),
                nm_to_mm((fid.mask_clearance_nm - fid.copper_diameter_nm).max(0) / 2)
            ));
        }

        for ph in &report.perforation_holes {
            out.push_str(&format!(
                "  (footprint \"Panelizer:MouseBite_0.5mm\" (layer \"F.Cu\") (at {:.6} {:.6}) (pad \"\" np_thru_hole circle (at 0 0) (size {:.6} {:.6}) (drill {:.6}) (layers \"*.Cu\" \"*.Mask\")))\n",
                nm_to_mm(ph.x_nm),
                nm_to_mm(ph.y_nm),
                nm_to_mm(ph.diameter_nm),
                nm_to_mm(ph.diameter_nm),
                nm_to_mm(ph.diameter_nm)
            ));
        }

        out.push_str(")\n");
        out
    }
}
