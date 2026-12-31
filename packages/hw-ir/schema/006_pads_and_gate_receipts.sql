-- 006_pads_and_gate_receipts.sql: Physical pads, cryptographic gate receipts, tx_journal, ADRs & anti-cheat triggers

CREATE TABLE IF NOT EXISTS component_pads (
    id              TEXT PRIMARY KEY,              -- UUIDv7
    component_id    TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    pad_number      TEXT NOT NULL,
    net_id          TEXT REFERENCES nets(id) ON DELETE SET NULL,
    x_nm            INTEGER NOT NULL,
    y_nm            INTEGER NOT NULL,
    size_x_nm       INTEGER NOT NULL,
    size_y_nm       INTEGER NOT NULL,
    rot_mdeg        INTEGER NOT NULL DEFAULT 0 CHECK(rot_mdeg >= 0 AND rot_mdeg < 360000),
    drill_nm        INTEGER NOT NULL DEFAULT 0,
    pad_type        TEXT NOT NULL,
    pad_shape       TEXT NOT NULL,
    layers_json     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_component_pads_component_id ON component_pads(component_id);
CREATE INDEX IF NOT EXISTS idx_component_pads_net_id ON component_pads(net_id);

ALTER TABLE projects ADD COLUMN current_artifact_sha256 TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS gate_receipts (
    receipt_id      TEXT PRIMARY KEY,              -- UUIDv7
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    gate_id         TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    solver_tool     TEXT NOT NULL,
    passed          INTEGER NOT NULL CHECK(passed IN (0,1)),
    error_count     INTEGER NOT NULL,
    report_json     TEXT NOT NULL,
    signed_at_utc   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gate_receipts_lookup
    ON gate_receipts(project_id, gate_id, artifact_sha256, passed, error_count);

CREATE TABLE IF NOT EXISTS tx_journal (
    rev_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id       TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    actor_kind       TEXT NOT NULL,
    origin_pane_id   TEXT NOT NULL,
    forward_ops_json TEXT NOT NULL,
    inverse_ops_json TEXT NOT NULL,
    created_at_utc   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tx_journal_project ON tx_journal(project_id, rev_id);

CREATE TABLE IF NOT EXISTS design_decisions (
    decision_id      TEXT PRIMARY KEY,             -- UUIDv7
    project_id       TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title            TEXT NOT NULL,
    rationale        TEXT NOT NULL,
    constraints_json TEXT NOT NULL DEFAULT '{}',
    superseded_by    TEXT,
    created_at_utc   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_design_decisions_project ON design_decisions(project_id);

-- Fail-closed anti-cheat triggers on projects.current_gate
CREATE TRIGGER IF NOT EXISTS trg_block_fake_insert_gate
BEFORE INSERT ON projects
FOR EACH ROW
WHEN NEW.current_gate NOT IN ('G0_INIT', 'G1_SPEC_LOCK')
BEGIN
    SELECT RAISE(ABORT, 'GATE_PROOF_REQUIRED: cannot insert project with gate >= G2 without verified receipts');
END;

CREATE TRIGGER IF NOT EXISTS trg_enforce_gate_proof
BEFORE UPDATE OF current_gate ON projects
FOR EACH ROW
WHEN NEW.current_gate >= 'G2'
 AND (
     NOT EXISTS (
         SELECT 1
         FROM gate_receipts
         WHERE project_id = NEW.id
           AND gate_id = NEW.current_gate
           AND artifact_sha256 = NEW.current_artifact_sha256
           AND passed = 1
           AND error_count = 0
     )
     OR (
         OLD.current_gate GLOB 'G[0-9]*'
         AND NEW.current_gate GLOB 'G[0-9]*'
         AND CAST(substr(NEW.current_gate, 2, 1) AS INTEGER)
           > CAST(substr(OLD.current_gate, 2, 1) AS INTEGER) + 1
     )
 )
BEGIN
    SELECT RAISE(ABORT, 'GATE_PROOF_REQUIRED: valid sequential gate_receipt matching current_artifact_sha256 required');
END;

CREATE TRIGGER IF NOT EXISTS trg_invalidate_stale_gates
AFTER UPDATE OF current_artifact_sha256 ON projects
FOR EACH ROW
WHEN NEW.current_artifact_sha256 != OLD.current_artifact_sha256
 AND NEW.current_gate >= 'G2'
BEGIN
    UPDATE projects
    SET current_gate = 'G1_SPEC_LOCK'
    WHERE id = NEW.id;
END;
