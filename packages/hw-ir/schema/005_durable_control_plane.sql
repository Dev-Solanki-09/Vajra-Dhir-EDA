-- 005_durable_control_plane.sql: Missing FK indexes + durable control-plane tables

CREATE INDEX IF NOT EXISTS idx_boards_project_id ON boards(project_id);
CREATE INDEX IF NOT EXISTS idx_nets_net_class_id ON nets(net_class_id);

CREATE TABLE IF NOT EXISTS fab_bundles (
    bundle_id       TEXT PRIMARY KEY,
    project_id      TEXT,
    rev_lamport     INTEGER NOT NULL DEFAULT 1,
    pcb_sha256      TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    manifest_json   TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'ready',
    created_at_utc  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_proposals (
    proposal_id     TEXT PRIMARY KEY,
    project_id      TEXT,
    rev_lamport     INTEGER NOT NULL DEFAULT 1,
    payload_json    TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at_utc  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    route_path      TEXT NOT NULL,
    idem_key        TEXT NOT NULL,
    body_sha256     TEXT NOT NULL,
    status_code     INTEGER NOT NULL,
    response_json   TEXT NOT NULL,
    created_at_utc  TEXT NOT NULL,
    PRIMARY KEY(route_path, idem_key)
);

CREATE TABLE IF NOT EXISTS project_runtime_state (
    project_id          TEXT PRIMARY KEY,
    dlp_tier            TEXT NOT NULL DEFAULT 'NDA_AIRGAPPED',
    agent_mode          TEXT NOT NULL DEFAULT 'COPILOT',
    current_gate        TEXT NOT NULL DEFAULT 'G1_SPEC_LOCK',
    gate_verdicts_json  TEXT NOT NULL DEFAULT '{}',
    updated_at_utc      TEXT NOT NULL
);
