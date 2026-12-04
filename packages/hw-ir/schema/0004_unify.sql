PRAGMA foreign_keys = ON;
PRAGMA user_version = 4;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version         INTEGER PRIMARY KEY,
    applied_at_utc  TEXT NOT NULL
);

INSERT OR IGNORE INTO schema_migrations (version, applied_at_utc) VALUES
    (1, strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    (2, strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    (3, strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    (4, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'));
