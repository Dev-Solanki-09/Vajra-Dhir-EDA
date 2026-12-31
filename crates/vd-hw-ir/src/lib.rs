//! Single-authority SQLite WAL Hardware IR store (`v1_baseline.sql`).

use rusqlite::{params, Connection, OpenFlags, Transaction};
use std::path::Path;
use vd_types::{EntityId, ErrorCode};

pub const V1_BASELINE_SQL: &str = include_str!("../schema/v1_baseline.sql");
pub const SCHEMA_USER_VERSION: i32 = 1;

/// Valid transaction actor stored in `_tx_actor_ctx`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TxActor {
    Human,
    Agent,
    Compiler,
    Crdt,
    System,
}

impl TxActor {
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Human => "human",
            Self::Agent => "agent",
            Self::Compiler => "compiler",
            Self::Crdt => "crdt",
            Self::System => "system",
        }
    }
}

#[derive(Debug, thiserror::Error)]
pub enum StoreError {
    #[error("SQLite error: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("{0}")]
    Coded(ErrorCode),
    #[error("Schema user_version mismatch: expected {expected}, found {found}")]
    SchemaVersionMismatch { expected: i32, found: i32 },
    #[error("Operation failed: {0}")]
    Custom(String),
}

impl StoreError {
    #[must_use]
    pub fn is_kernel_lock_violation(&self) -> bool {
        match self {
            Self::Coded(ErrorCode::KernelLockViolation) => true,
            Self::Sqlite(err) => err.to_string().contains("KERNEL_LOCK_VIOLATION"),
            _ => false,
        }
    }
}

/// Primary read-write WAL Hardware IR database handle.
pub struct BoardDb {
    conn: Connection,
}

impl BoardDb {
    /// Open or initialize a `BoardDb` at `path` with WAL, foreign keys, and `v1_baseline.sql`.
    pub fn open(path: &Path) -> Result<Self, StoreError> {
        let conn = Connection::open(path)?;
        conn.pragma_update(None, "journal_mode", "WAL")?;
        conn.pragma_update(None, "foreign_keys", "ON")?;
        conn.busy_timeout(std::time::Duration::from_millis(5000))?;
        Self::init_conn(conn)
    }

    /// Create an isolated in-memory `BoardDb` (useful for unit tests).
    pub fn open_in_memory() -> Result<Self, StoreError> {
        let conn = Connection::open_in_memory()?;
        conn.pragma_update(None, "foreign_keys", "ON")?;
        Self::init_conn(conn)
    }

    /// Open a read-only SQLite connection suitable for concurrent WAL readers.
    pub fn open_read_only(path: &Path) -> Result<Connection, StoreError> {
        let flags = OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX;
        let conn = Connection::open_with_flags(path, flags)?;
        conn.busy_timeout(std::time::Duration::from_millis(5000))?;
        Ok(conn)
    }

    fn init_conn(conn: Connection) -> Result<Self, StoreError> {
        let user_ver: i32 = conn.query_row("PRAGMA user_version;", [], |row| row.get(0))?;
        if user_ver == 0 {
            conn.execute_batch(V1_BASELINE_SQL)?;
        } else if user_ver != SCHEMA_USER_VERSION {
            return Err(StoreError::SchemaVersionMismatch {
                expected: SCHEMA_USER_VERSION,
                found: user_ver,
            });
        }
        Ok(Self { conn })
    }

    #[must_use]
    pub fn connection(&self) -> &Connection {
        &self.conn
    }

    /// Create an atomic online snapshot backup (e.g., `board.vd.db.bak`).
    pub fn backup_to(&self, backup_path: &Path) -> Result<(), StoreError> {
        if backup_path.exists() {
            std::fs::remove_file(backup_path)
                .map_err(|e| StoreError::Custom(format!("failed to replace backup: {e}")))?;
        }
        let target = backup_path
            .to_str()
            .ok_or_else(|| StoreError::Custom("non-UTF8 backup path".to_string()))?;
        let escaped = target.replace('\'', "''");
        self.conn.execute_batch(&format!("VACUUM INTO '{escaped}';"))?;
        Ok(())
    }

    /// Mark any incomplete `tx_intent` rows left by a crash as `ABORTED`.
    pub fn recover_incomplete_intents(&mut self, now_iso: &str) -> Result<usize, StoreError> {
        let updated = self.conn.execute(
            "UPDATE tx_intent SET state = 'ABORTED', updated_at = ?1 WHERE state IN ('PREPARED', 'COMMITTING')",
            params![now_iso],
        )?;
        Ok(updated)
    }

    /// Execute a closure inside a SQLite transaction tagged with `_tx_actor_ctx`.
    /// Any error (not only `IntegrityError`) rolls back 100% of writes atomically.
    pub fn with_actor_tx<T, F>(
        &mut self,
        actor: TxActor,
        now_iso: &str,
        f: F,
    ) -> Result<(String, T), StoreError>
    where
        F: FnOnce(&Transaction<'_>) -> Result<T, StoreError>,
    {
        let tx_id = EntityId::new_v7().to_string();
        let tx = self.conn.transaction()?;
        tx.execute(
            "INSERT OR REPLACE INTO _tx_actor_ctx (singleton_id, actor, tx_id, updated_at) VALUES (1, ?1, ?2, ?3)",
            params![actor.as_str(), tx_id, now_iso],
        )?;
        match f(&tx) {
            Ok(val) => {
                tx.commit()?;
                Ok((tx_id, val))
            }
            Err(err) => {
                let _ = tx.rollback();
                if err.is_kernel_lock_violation() {
                    Err(StoreError::Coded(ErrorCode::KernelLockViolation))
                } else {
                    Err(err)
                }
            }
        }
    }

    /// Return current `PRAGMA user_version`.
    pub fn user_version(&self) -> Result<i32, StoreError> {
        let v: i32 = self.conn.query_row("PRAGMA user_version;", [], |r| r.get(0))?;
        Ok(v)
    }
}
