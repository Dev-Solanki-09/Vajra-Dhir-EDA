-- Phase 2: Physical-Electronic Constraint IR (PEC-IR) Separation
-- Keeps physics constraints, electrical ratings, and thermal/SI budgets distinct
-- from physical PCB geometry and human lock state in HW-IR.

CREATE TABLE IF NOT EXISTS pec_net_constraints (
    id                 TEXT PRIMARY KEY,
    project_id         TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    net_id             TEXT NOT NULL REFERENCES nets(id) ON DELETE CASCADE,
    voltage_nom_mv     INTEGER,
    voltage_min_mv     INTEGER,
    voltage_max_mv     INTEGER,
    max_current_ma     INTEGER,
    target_z0_mohm     INTEGER,
    diff_pair_z_mohm   INTEGER,
    max_skew_fs        INTEGER,
    isolation_group    TEXT NOT NULL DEFAULT '',
    notes              TEXT NOT NULL DEFAULT '',
    UNIQUE(project_id, net_id)
);

CREATE TABLE IF NOT EXISTS pec_component_specs (
    id                 TEXT PRIMARY KEY,
    project_id         TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    component_id       TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    v_rating_mv        INTEGER,
    i_max_ma           INTEGER,
    i_sat_ma           INTEGER,
    p_rated_mw         INTEGER,
    dielectric         TEXT NOT NULL DEFAULT '',
    temp_min_mc        INTEGER,
    temp_max_mc        INTEGER,
    source_kind        TEXT NOT NULL DEFAULT 'UNKNOWN',
    evidence_sha256    TEXT NOT NULL DEFAULT '',
    UNIQUE(project_id, component_id)
);

CREATE TABLE IF NOT EXISTS pec_thermal_targets (
    id                 TEXT PRIMARY KEY,
    project_id         TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    ambient_max_mc     INTEGER NOT NULL DEFAULT 35000,
    board_tg_mc        INTEGER NOT NULL DEFAULT 150000,
    copper_oz_tenths   INTEGER NOT NULL DEFAULT 10,
    airflow_m_per_s    INTEGER NOT NULL DEFAULT 0
);
