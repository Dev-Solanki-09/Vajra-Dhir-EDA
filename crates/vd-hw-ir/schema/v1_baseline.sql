-- Vajra-Dhīr EDA v1_baseline.sql
-- Single-authority SQLite WAL Hardware IR baseline (i64 nm, i32 mdeg, UUIDv7, UTC ISO-8601).

PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE IF NOT EXISTS _tx_actor_ctx (
    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
    actor        TEXT    NOT NULL CHECK (actor IN ('human', 'agent', 'compiler', 'crdt', 'system')),
    tx_id        TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    uuid         TEXT    PRIMARY KEY,
    name         TEXT    NOT NULL,
    rev          INTEGER NOT NULL DEFAULT 0 CHECK (rev >= 0),
    nda_airgap   INTEGER NOT NULL DEFAULT 1 CHECK (nda_airgap IN (0, 1)),
    created_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS boards (
    uuid       TEXT    PRIMARY KEY,
    project_id TEXT    NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    name       TEXT    NOT NULL,
    width_nm   INTEGER NOT NULL CHECK (width_nm > 0),
    height_nm  INTEGER NOT NULL CHECK (height_nm > 0),
    layers     INTEGER NOT NULL DEFAULT 4 CHECK (layers >= 1),
    locked     INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_boards_project ON boards(project_id);

CREATE TABLE IF NOT EXISTS sheet_instances (
    uuid       TEXT PRIMARY KEY,
    board_id   TEXT NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    sheet_path TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sheets_board ON sheet_instances(board_id);

CREATE TABLE IF NOT EXISTS net_classes (
    uuid           TEXT    PRIMARY KEY,
    board_id       TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    name           TEXT    NOT NULL,
    clearance_nm   INTEGER NOT NULL CHECK (clearance_nm >= 0),
    track_width_nm INTEGER NOT NULL CHECK (track_width_nm > 0),
    UNIQUE (board_id, name)
);
CREATE INDEX IF NOT EXISTS idx_net_classes_board ON net_classes(board_id);

CREATE TABLE IF NOT EXISTS nets (
    uuid         TEXT PRIMARY KEY,
    board_id     TEXT NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    net_class_id TEXT REFERENCES net_classes(uuid) ON DELETE SET NULL,
    name         TEXT NOT NULL,
    UNIQUE (board_id, name)
);
CREATE INDEX IF NOT EXISTS idx_nets_board ON nets(board_id);
CREATE INDEX IF NOT EXISTS idx_nets_class ON nets(net_class_id);

CREATE TABLE IF NOT EXISTS components (
    uuid         TEXT    PRIMARY KEY,
    board_id     TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    sheet_id     TEXT    REFERENCES sheet_instances(uuid) ON DELETE SET NULL,
    refdes       TEXT    NOT NULL,
    mpn          TEXT    NOT NULL DEFAULT '',
    footprint    TEXT    NOT NULL DEFAULT '',
    x_nm         INTEGER NOT NULL DEFAULT 0,
    y_nm         INTEGER NOT NULL DEFAULT 0,
    rotation_md  INTEGER NOT NULL DEFAULT 0 CHECK (rotation_md >= 0 AND rotation_md < 360000),
    layer        TEXT    NOT NULL DEFAULT 'F.Cu',
    locked       INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1)),
    UNIQUE (board_id, refdes)
);
CREATE INDEX IF NOT EXISTS idx_components_board ON components(board_id);
CREATE INDEX IF NOT EXISTS idx_components_sheet ON components(sheet_id);

CREATE TABLE IF NOT EXISTS pins (
    uuid          TEXT    PRIMARY KEY,
    component_id  TEXT    NOT NULL REFERENCES components(uuid) ON DELETE CASCADE,
    net_id        TEXT    REFERENCES nets(uuid) ON DELETE SET NULL,
    pin_number    TEXT    NOT NULL,
    pin_name      TEXT    NOT NULL DEFAULT '',
    pad_to_die_um INTEGER NOT NULL DEFAULT 0 CHECK (pad_to_die_um >= 0),
    UNIQUE (component_id, pin_number)
);
CREATE INDEX IF NOT EXISTS idx_pins_component ON pins(component_id);
CREATE INDEX IF NOT EXISTS idx_pins_net ON pins(net_id);

CREATE TABLE IF NOT EXISTS traces (
    uuid     TEXT    PRIMARY KEY,
    board_id TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    net_id   TEXT    NOT NULL REFERENCES nets(uuid) ON DELETE CASCADE,
    layer    TEXT    NOT NULL,
    x1_nm    INTEGER NOT NULL,
    y1_nm    INTEGER NOT NULL,
    x2_nm    INTEGER NOT NULL,
    y2_nm    INTEGER NOT NULL,
    width_nm INTEGER NOT NULL CHECK (width_nm > 0),
    locked   INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_traces_board ON traces(board_id);
CREATE INDEX IF NOT EXISTS idx_traces_net ON traces(net_id);

CREATE TABLE IF NOT EXISTS vias (
    uuid              TEXT    PRIMARY KEY,
    board_id          TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    net_id            TEXT    NOT NULL REFERENCES nets(uuid) ON DELETE CASCADE,
    x_nm              INTEGER NOT NULL,
    y_nm              INTEGER NOT NULL,
    drill_nm          INTEGER NOT NULL CHECK (drill_nm > 0),
    diameter_nm       INTEGER NOT NULL CHECK (diameter_nm > drill_nm),
    backdrill_stub_nm INTEGER NOT NULL DEFAULT 0 CHECK (backdrill_stub_nm >= 0),
    locked            INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_vias_board ON vias(board_id);
CREATE INDEX IF NOT EXISTS idx_vias_net ON vias(net_id);

CREATE TABLE IF NOT EXISTS zones (
    uuid     TEXT    PRIMARY KEY,
    board_id TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    net_id   TEXT    REFERENCES nets(uuid) ON DELETE SET NULL,
    layer    TEXT    NOT NULL,
    poly_json TEXT   NOT NULL,
    locked   INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_zones_board ON zones(board_id);
CREATE INDEX IF NOT EXISTS idx_zones_net ON zones(net_id);

CREATE TABLE IF NOT EXISTS keepouts (
    uuid      TEXT    PRIMARY KEY,
    board_id  TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    layer     TEXT    NOT NULL,
    rule_kind TEXT    NOT NULL,
    poly_json TEXT    NOT NULL,
    locked    INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_keepouts_board ON keepouts(board_id);

CREATE TABLE IF NOT EXISTS variants (
    uuid       TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    dnp_json   TEXT NOT NULL DEFAULT '[]',
    UNIQUE (project_id, name)
);
CREATE INDEX IF NOT EXISTS idx_variants_project ON variants(project_id);

CREATE TABLE IF NOT EXISTS constraints (
    uuid       TEXT PRIMARY KEY,
    board_id   TEXT NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    scope      TEXT NOT NULL,
    expr_json  TEXT NOT NULL,
    severity   TEXT NOT NULL CHECK (severity IN ('error', 'warning', 'info'))
);
CREATE INDEX IF NOT EXISTS idx_constraints_board ON constraints(board_id);

CREATE TABLE IF NOT EXISTS pinmux (
    uuid         TEXT PRIMARY KEY,
    component_id TEXT NOT NULL REFERENCES components(uuid) ON DELETE CASCADE,
    pin_number   TEXT NOT NULL,
    signal_name  TEXT NOT NULL,
    alt_fn       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pinmux_component ON pinmux(component_id);

CREATE TABLE IF NOT EXISTS power_seq (
    uuid       TEXT    PRIMARY KEY,
    board_id   TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    rail_name  TEXT    NOT NULL,
    step_order INTEGER NOT NULL CHECK (step_order >= 0),
    delay_us   INTEGER NOT NULL DEFAULT 0 CHECK (delay_us >= 0)
);
CREATE INDEX IF NOT EXISTS idx_power_seq_board ON power_seq(board_id);

CREATE TABLE IF NOT EXISTS undo_journal (
    tx_id      TEXT    PRIMARY KEY,
    project_id TEXT    NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    rev        INTEGER NOT NULL,
    actor      TEXT    NOT NULL,
    patch_json TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_undo_project ON undo_journal(project_id);

CREATE TABLE IF NOT EXISTS tx_intent (
    tx_id      TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    state      TEXT NOT NULL CHECK (state IN ('PREPARED', 'COMMITTING', 'COMMITTED', 'ABORTED')),
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_intent_project ON tx_intent(project_id);

CREATE TABLE IF NOT EXISTS gate_receipts (
    uuid       TEXT    PRIMARY KEY,
    project_id TEXT    NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    gate_name  TEXT    NOT NULL,
    rev        INTEGER NOT NULL,
    sha256     TEXT    NOT NULL,
    status     TEXT    NOT NULL CHECK (status IN ('PASS', 'FAIL')),
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gate_receipts_project ON gate_receipts(project_id);

CREATE TABLE IF NOT EXISTS waivers (
    uuid       TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    rule_id    TEXT NOT NULL,
    reason     TEXT NOT NULL,
    actor      TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_waivers_project ON waivers(project_id);

CREATE TABLE IF NOT EXISTS approvals (
    uuid       TEXT    PRIMARY KEY,
    project_id TEXT    NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    rev_id     INTEGER NOT NULL,
    status     TEXT    NOT NULL CHECK (status IN ('pending', 'accepted', 'rejected', 'expired', 'invalidated_rev_drift')),
    reviewer   TEXT    NOT NULL,
    updated_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_project ON approvals(project_id);

CREATE TABLE IF NOT EXISTS jobs (
    uuid       TEXT    PRIMARY KEY,
    project_id TEXT    NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    engine_id  TEXT    NOT NULL,
    base_rev   INTEGER NOT NULL,
    state      TEXT    NOT NULL CHECK (state IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')),
    updated_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id);

CREATE TABLE IF NOT EXISTS spend_ledger (
    uuid        TEXT    PRIMARY KEY,
    project_id  TEXT    NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    provider    TEXT    NOT NULL,
    amount_ucnt INTEGER NOT NULL CHECK (amount_ucnt >= 0),
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spend_project ON spend_ledger(project_id);

CREATE TABLE IF NOT EXISTS spatial_reviews (
    uuid       TEXT    PRIMARY KEY,
    board_id   TEXT    NOT NULL REFERENCES boards(uuid) ON DELETE CASCADE,
    x_nm       INTEGER NOT NULL,
    y_nm       INTEGER NOT NULL,
    note       TEXT    NOT NULL,
    author     TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spatial_reviews_board ON spatial_reviews(board_id);

CREATE TABLE IF NOT EXISTS eco_build_matrix (
    uuid          TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL REFERENCES projects(uuid) ON DELETE CASCADE,
    config_label  TEXT NOT NULL CHECK (config_label IN ('A', 'B', 'C', 'D')),
    serial_range  TEXT NOT NULL,
    gerber_sha256 TEXT NOT NULL,
    fw_sha256     TEXT NOT NULL,
    eco_ref       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_eco_matrix_project ON eco_build_matrix(project_id);

-- Fail-closed human-lock triggers: only actor='human' may mutate locked=1 components/traces/vias.
CREATE TRIGGER IF NOT EXISTS trg_lock_components_update
BEFORE UPDATE ON components
WHEN OLD.locked = 1
 AND COALESCE((SELECT actor FROM _tx_actor_ctx WHERE singleton_id = 1), '') != 'human'
BEGIN
    SELECT RAISE(ABORT, 'KERNEL_LOCK_VIOLATION');
END;

CREATE TRIGGER IF NOT EXISTS trg_lock_components_delete
BEFORE DELETE ON components
WHEN OLD.locked = 1
 AND COALESCE((SELECT actor FROM _tx_actor_ctx WHERE singleton_id = 1), '') != 'human'
BEGIN
    SELECT RAISE(ABORT, 'KERNEL_LOCK_VIOLATION');
END;

CREATE TRIGGER IF NOT EXISTS trg_lock_traces_update
BEFORE UPDATE ON traces
WHEN OLD.locked = 1
 AND COALESCE((SELECT actor FROM _tx_actor_ctx WHERE singleton_id = 1), '') != 'human'
BEGIN
    SELECT RAISE(ABORT, 'KERNEL_LOCK_VIOLATION');
END;

CREATE TRIGGER IF NOT EXISTS trg_lock_traces_delete
BEFORE DELETE ON traces
WHEN OLD.locked = 1
 AND COALESCE((SELECT actor FROM _tx_actor_ctx WHERE singleton_id = 1), '') != 'human'
BEGIN
    SELECT RAISE(ABORT, 'KERNEL_LOCK_VIOLATION');
END;

CREATE TRIGGER IF NOT EXISTS trg_lock_vias_update
BEFORE UPDATE ON vias
WHEN OLD.locked = 1
 AND COALESCE((SELECT actor FROM _tx_actor_ctx WHERE singleton_id = 1), '') != 'human'
BEGIN
    SELECT RAISE(ABORT, 'KERNEL_LOCK_VIOLATION');
END;

CREATE TRIGGER IF NOT EXISTS trg_lock_vias_delete
BEFORE DELETE ON vias
WHEN OLD.locked = 1
 AND COALESCE((SELECT actor FROM _tx_actor_ctx WHERE singleton_id = 1), '') != 'human'
BEGIN
    SELECT RAISE(ABORT, 'KERNEL_LOCK_VIOLATION');
END;
