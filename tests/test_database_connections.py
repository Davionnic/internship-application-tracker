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
