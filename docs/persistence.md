# Persistent state

SQLite uses WAL and foreign keys. Each successful command writes one runtime event inside the same transaction as its domain changes. The audit process appends a deterministic digest to its ordered event chain without storing request bodies.

The threaded service keeps one SQLite connection per worker thread and reuses it across requests, so search commands avoid repeated file open and PRAGMA setup and stay inside the millisecond budget. Tests close their thread-local pool on teardown before removing temporary databases. Writes still take `BEGIN IMMEDIATE`, which serializes conflicting transactions and makes a repeated handover batch settle through its idempotency record instead of transferring stock twice.

The storage process creates a consistent SQLite backup and checks its integrity before atomically replacing `latest.snapshot`. Copy it outside the active volume before removing the volume. Restore to a separate database while the service is stopped, open the copy and run `PRAGMA integrity_check` before switching the configured path.

Schema initialization applies the root domain schema once. Ordered migration files are named by their intended application order and are applied under a write lock.
