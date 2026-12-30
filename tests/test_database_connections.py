"""Regression tests: database connections are closed after each use.

A sqlite3 connection used as a context manager commits or rolls back, but does
not close itself. get_connection() used to return a plain connection, so every
request left a connection open until garbage collection freed it.
"""
import gc
import sqlite3

import pytest

from app.database import get_connection


def open_connections():
    return [obj for obj in gc.get_objects() if isinstance(obj, sqlite3.Connection)]


def test_connection_is_closed_when_the_block_ends(client):
    with get_connection() as conn:
        conn.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_connection_is_closed_when_the_block_fails(client):
    with pytest.raises(RuntimeError):
        with get_connection() as conn:
            raise RuntimeError("boom")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_failed_block_rolls_back(client):
    with pytest.raises(RuntimeError):
        with get_connection() as conn:
            conn.execute("INSERT INTO applications (company, role) VALUES ('Rolled', 'Back')")
            raise RuntimeError("boom")
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM applications WHERE company = 'Rolled'").fetchone()[0]
    assert count == 0


def test_requests_do_not_leave_connections_open(client, add_application):
    gc.collect()
    gc.disable()
    try:
        before = len(open_connections())
        app_id = add_application()["id"]
        for _ in range(10):
            client.get("/applications")
            client.get(f"/applications/{app_id}")
            client.get("/applications/due")
            client.get("/applications/export.csv")
            client.get(f"/applications/{app_id}/contacts")
        after = len(open_connections())
    finally:
        gc.enable()
    assert after <= before


def test_init_db_creates_missing_parent_directory(tmp_path, monkeypatch):
    from app.database import init_db

    db_file = tmp_path / "nested" / "dir" / "tracker.db"
    monkeypatch.setenv("TRACKER_DB_PATH", str(db_file))
    init_db()
    assert db_file.exists()
    with get_connection() as conn:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert {"applications", "contacts"}.issubset(tables)


@pytest.mark.parametrize("blank_path", ["", "   "])
def test_get_db_path_falls_back_to_default_for_blank_env(monkeypatch, blank_path):
    from app.database import DEFAULT_DB_PATH, get_db_path

    monkeypatch.setenv("TRACKER_DB_PATH", blank_path)
    assert get_db_path() == str(DEFAULT_DB_PATH)


@pytest.mark.parametrize(
    "memory_path",
    [
        ":memory:",
        ":MEMORY:",
        ":memory:?cache=shared",
        "file::memory:?cache=shared",
        "file:mem?mode=memory",
        "file:tracker.db?cache=shared",
    ],
)
def test_init_db_rejects_memory_sqlite_path(monkeypatch, memory_path):
    from app.database import init_db

    monkeypatch.setenv("TRACKER_DB_PATH", memory_path)
    with pytest.raises(ValueError, match="not supported"):
        init_db()
    with pytest.raises(ValueError, match="not supported"):
        with get_connection():
            pass


def test_init_db_and_get_connection_reject_directory_path(tmp_path, monkeypatch):
    from app.database import init_db

    monkeypatch.setenv("TRACKER_DB_PATH", str(tmp_path))
    with pytest.raises(ValueError, match="directory"):
        init_db()
    with pytest.raises(ValueError, match="directory"):
        with get_connection():
            pass

    monkeypatch.setenv("TRACKER_DB_PATH", str(tmp_path / "newdir") + "/")
    with pytest.raises(ValueError, match="directory"):
        init_db()
    with pytest.raises(ValueError, match="directory"):
        with get_connection():
            pass
