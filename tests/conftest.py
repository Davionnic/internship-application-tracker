"""Shared fixtures for the test suite (Day 3).

Every test gets its own temporary SQLite file through TRACKER_DB_PATH, so the
real tracker.db is never read or written by the tests.
"""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setenv("TRACKER_DB_PATH", str(path))
    return path


@pytest.fixture()
def client(db_path):
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def add_application(client):
    """Return a helper that creates an application and returns its JSON."""

    def _add(**overrides):
        data = {"company": "Acme", "role": "Backend Intern"}
        data.update(overrides)
        r = client.post("/applications", json=data)
        assert r.status_code == 201, r.text
        return r.json()

    return _add
