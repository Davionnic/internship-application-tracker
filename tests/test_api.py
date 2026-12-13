import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_DB_PATH", str(tmp_path / "test.db"))
    from app.main import app

    with TestClient(app) as c:
        yield c


def add(client, **overrides):
    data = {
        "company": "Acme",
        "role": "Backend Intern",
        "link": "https://example.com/jobs/1",
        "date_applied": "2026-12-14",
        "notes": "Applied via careers page",
    }
    data.update(overrides)
    r = client.post("/applications", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def test_root(client):
    assert client.get("/").status_code == 200


def test_create_and_get(client):
    created = add(client)
    assert created["id"] == 1
    assert created["status"] == "applied"
    assert created["link"] == "https://example.com/jobs/1"
    r = client.get(f"/applications/{created['id']}")
    assert r.status_code == 200
    assert r.json()["company"] == "Acme"


def test_create_validation(client):
    assert client.post("/applications", json={"role": "Intern"}).status_code == 422
    assert client.post("/applications", json={"company": "A", "role": "B", "status": "nope"}).status_code == 422
    assert client.post("/applications", json={"company": "A", "role": "B", "link": "not-a-url"}).status_code == 422


def test_list_and_filter_by_status(client):
    add(client, company="Acme")
    add(client, company="Globex", status="interview")
    add(client, company="Initech", status="interview")
    assert len(client.get("/applications").json()) == 3
    interviews = client.get("/applications", params={"status": "interview"}).json()
    assert sorted(a["company"] for a in interviews) == ["Globex", "Initech"]
    assert client.get("/applications", params={"status": "offer"}).json() == []
    assert client.get("/applications", params={"status": "bogus"}).status_code == 422


def test_update(client):
    created = add(client)
    r = client.patch(f"/applications/{created['id']}", json={"status": "interview", "notes": "HR call Monday"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "interview"
    assert body["notes"] == "HR call Monday"
    assert body["company"] == "Acme"  # untouched fields stay
    assert client.patch(f"/applications/{created['id']}", json={"company": None}).status_code == 422
    assert client.patch("/applications/999", json={"status": "offer"}).status_code == 404


def test_delete(client):
    created = add(client)
    assert client.delete(f"/applications/{created['id']}").status_code == 204
    assert client.get(f"/applications/{created['id']}").status_code == 404
    assert client.delete(f"/applications/{created['id']}").status_code == 404
