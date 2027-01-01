"""SQLite connection and schema setup, including migrations for older databases."""
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "tracker.db"

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    link TEXT,
    date_applied TEXT,
    status TEXT NOT NULL DEFAULT 'applied',
    notes TEXT,
    deadline TEXT,
    follow_up_date TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

CREATE_CONTACTS_SQL = """
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    linkedin TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

# Status changes are captured in the same SQLite transaction as the application,
# including updates from concurrent clients. No historical rows are invented.
CREATE_STATUS_HISTORY_SQL = """
CREATE TABLE IF NOT EXISTS application_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    previous_status TEXT,
    status TEXT NOT NULL,
    changed_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

CREATE_STATUS_INSERT_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS applications_status_history_insert
AFTER INSERT ON applications
BEGIN
    INSERT INTO application_status_history (application_id, previous_status, status)
    VALUES (NEW.id, NULL, NEW.status);
END
"""

CREATE_STATUS_UPDATE_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS applications_status_history_update
AFTER UPDATE OF status ON applications
WHEN OLD.status IS NOT NEW.status
BEGIN
    INSERT INTO application_status_history (application_id, previous_status, status)
    VALUES (NEW.id, OLD.status, NEW.status);
END
"""

# Columns added after Day 1. Databases created by Day 1 don't have them yet.
ADDED_APPLICATION_COLUMNS = {
    "deadline": "TEXT",
    "follow_up_date": "TEXT",
}


def get_db_path() -> str:
    return os.environ.get("TRACKER_DB_PATH", "").strip() or str(DEFAULT_DB_PATH)


def _validate_db_path(db_path: str) -> str:
    lowered = db_path.lower()
    if lowered.startswith((":memory:", "file:")):
        raise ValueError(
            "In-memory ':memory:' and SQLite 'file:' URI database paths are not supported because "
            "each request opens a new connection without uri=True. Set TRACKER_DB_PATH to a file path instead."
        )
    if db_path.endswith(("/", "\\")) or Path(db_path).is_dir():
        raise ValueError(
            f"TRACKER_DB_PATH points to a directory ({db_path!r}). Set it to a SQLite file path instead."
        )
    return db_path


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Open a connection, commit or roll back the transaction, then close it.

    Using a sqlite3 connection as a context manager ("with sqlite3.connect(...)")
    only ends the transaction; it does not close the connection. Every request
    opens a connection, so the old code left connections open until Python's
    garbage collector happened to free them.
    """
    conn = sqlite3.connect(_validate_db_path(get_db_path()))
    conn.row_factory = sqlite3.Row
    try:
        # SQLite leaves foreign keys off by default; needed for ON DELETE CASCADE.
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn
    finally:
        conn.close()


def _existing_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def migrate(conn: sqlite3.Connection) -> None:
    """Bring an existing database up to the current schema without losing rows."""
    columns = _existing_columns(conn, "applications")
    for name, col_type in ADDED_APPLICATION_COLUMNS.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE applications ADD COLUMN {name} {col_type}")
    conn.execute(CREATE_CONTACTS_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_contacts_application_id ON contacts(application_id)"
    )
    conn.execute(CREATE_STATUS_HISTORY_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_status_history_application_id "
        "ON application_status_history(application_id, id)"
    )
    conn.execute(CREATE_STATUS_INSERT_TRIGGER_SQL)
    conn.execute(CREATE_STATUS_UPDATE_TRIGGER_SQL)


def init_db() -> None:
    db_path = _validate_db_path(get_db_path())
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.execute(CREATE_TABLE_SQL)
        migrate(conn)
