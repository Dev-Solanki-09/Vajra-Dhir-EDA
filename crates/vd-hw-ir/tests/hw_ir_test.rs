use rusqlite::params;
use std::collections::BTreeSet;
use std::path::PathBuf;
use vd_hw_ir::{BoardDb, StoreError, TxActor, SCHEMA_USER_VERSION};
use vd_types::{EntityId, ErrorCode};

fn temp_db_path(label: &str) -> PathBuf {
    std::env::temp_dir().join(format!("vd_hw_ir_{label}_{}.db", EntityId::new_v7()))
}

fn seed_locked_component(db: &mut BoardDb) -> Result<(String, String, String), StoreError> {
    let proj = EntityId::new_v7().to_string();
    let board = EntityId::new_v7().to_string();
    let comp = EntityId::new_v7().to_string();
    db.with_actor_tx(TxActor::Human, "2026-12-31T00:00:00Z", |tx| {
        tx.execute(
            "INSERT INTO projects (uuid, name, rev, nda_airgap, created_at) VALUES (?1, 'golden', 0, 1, '2026-12-31T00:00:00Z')",
            params![proj],
        )?;
        tx.execute(
            "INSERT INTO boards (uuid, project_id, name, width_nm, height_nm, layers, locked) VALUES (?1, ?2, 'main', 50000000, 40000000, 4, 0)",
            params![board, proj],
        )?;
        tx.execute(
            "INSERT INTO components (uuid, board_id, refdes, x_nm, y_nm, rotation_md, locked) VALUES (?1, ?2, 'U1', 1000000, 2000000, 0, 1)",
            params![comp, board],
        )?;
        Ok(())
    })?;
    Ok((proj, board, comp))
}

#[test]
fn baseline_creates_all_expected_tables_and_user_version() -> Result<(), StoreError> {
    let db = BoardDb::open_in_memory()?;
    assert_eq!(db.user_version()?, SCHEMA_USER_VERSION);

    let mut stmt = db
        .connection()
        .prepare("SELECT name FROM sqlite_master WHERE type='table'")?;
    let tables: BTreeSet<String> = stmt
        .query_map([], |r| r.get(0))?
        .collect::<Result<_, _>>()?;

    for expected in [
        "_tx_actor_ctx",
        "meta",
        "projects",
        "boards",
        "sheet_instances",
        "components",
        "pins",
        "net_classes",
        "nets",
        "traces",
        "vias",
        "zones",
        "keepouts",
        "variants",
        "constraints",
        "pinmux",
        "power_seq",
        "undo_journal",
        "tx_intent",
        "gate_receipts",
        "waivers",
        "approvals",
        "jobs",
        "spend_ledger",
        "spatial_reviews",
        "eco_build_matrix",
    ] {
        assert!(tables.contains(expected), "missing table: {expected}");
    }
    Ok(())
}

#[test]
fn agent_edit_on_locked_component_fails_with_kernel_lock_violation() -> Result<(), StoreError> {
    let mut db = BoardDb::open_in_memory()?;
    let (_proj, _board, comp) = seed_locked_component(&mut db)?;

    let err = db
        .with_actor_tx(TxActor::Agent, "2026-12-31T00:01:00Z", |tx| {
            tx.execute(
                "UPDATE components SET x_nm = 9999999 WHERE uuid = ?1",
                params![comp],
            )?;
            Ok(())
        })
        .err();

    match err {
        Some(StoreError::Coded(ErrorCode::KernelLockViolation)) => {}
        other => panic!("expected KernelLockViolation, got {other:?}"),
    }

    // Human actor CAN mutate the locked component.
    db.with_actor_tx(TxActor::Human, "2026-12-31T00:02:00Z", |tx| {
        tx.execute(
            "UPDATE components SET x_nm = 5000000 WHERE uuid = ?1",
            params![comp],
        )?;
        Ok(())
    })?;
    let x_nm: i64 = db.connection().query_row(
        "SELECT x_nm FROM components WHERE uuid = ?1",
        params![comp],
        |r| r.get(0),
    )?;
    assert_eq!(x_nm, 5_000_000);
    Ok(())
}

#[test]
fn arbitrary_error_rolls_back_100_percent_and_intent_recovers() -> Result<(), StoreError> {
    let path = temp_db_path("recovery");
    let bak = path.with_extension("vd.db.bak");
    {
        let mut db = BoardDb::open(&path)?;
        let (proj, _board, _comp) = seed_locked_component(&mut db)?;

        let res: Result<(String, ()), StoreError> =
            db.with_actor_tx(TxActor::Human, "2026-12-31T00:03:00Z", |tx| {
                tx.execute("INSERT INTO meta (key, value) VALUES ('partial', 'bad')", [])?;
                Err(StoreError::Custom("simulated mid-tx failure".to_string()))
            });
        assert!(res.is_err());

        let count: i64 = db.connection().query_row(
            "SELECT COUNT(*) FROM meta WHERE key = 'partial'",
            [],
            |r| r.get(0),
        )?;
        assert_eq!(count, 0);

        // Simulate crash leaving dangling COMMITTING intent.
        db.with_actor_tx(TxActor::System, "2026-12-31T00:04:00Z", |tx| {
            tx.execute(
                "INSERT INTO tx_intent (tx_id, project_id, state, updated_at) VALUES ('tx-crash', ?1, 'COMMITTING', '2026-12-31T00:04:00Z')",
                params![proj],
            )?;
            Ok(())
        })?;
        db.backup_to(&bak)?;
    }

    let mut reopened = BoardDb::open(&path)?;
    let recovered = reopened.recover_incomplete_intents("2026-12-31T00:05:00Z")?;
    assert_eq!(recovered, 1);
    let state: String = reopened.connection().query_row(
        "SELECT state FROM tx_intent WHERE tx_id = 'tx-crash'",
        [],
        |r| r.get(0),
    )?;
    assert_eq!(state, "ABORTED");

    // Read-only WAL handle can inspect backup.
    let ro = BoardDb::open_read_only(&bak)?;
    let ro_ver: i32 = ro.query_row("PRAGMA user_version;", [], |r| r.get(0))?;
    assert_eq!(ro_ver, SCHEMA_USER_VERSION);
    drop(ro);

    let _ = std::fs::remove_file(&path);
    let _ = std::fs::remove_file(path.with_extension("db-wal"));
    let _ = std::fs::remove_file(path.with_extension("db-shm"));
    let _ = std::fs::remove_file(&bak);
    Ok(())
}
