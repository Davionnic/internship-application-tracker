"""Tests for Day 2: deadlines, follow-up dates, due list, contacts, dashboard and migration."""
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

# Schema as created by Day 1, before deadline/follow_up_date and contacts existed.
DAY1_SCHEMA = """
CREATE TABLE applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    link TEXT,
    date_applied TEXT,
    status TEXT NOT NULL DEFAULT 'applied',
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
INSERT INTO applications (company, role, status) VALUES ('Old Co', 'Intern', 'interview');
"""


def iso(days_from_today: int) -> str:
    return (date.today() + timedelta(days=days_from_today)).isoformat()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_DB_PATH", str(tmp_path / "test.db"))
    from app.main import app

    with TestClient(app) as c:
        yield c


def add(client, **overrides):
    data = {"company": "Acme", "role": "Backend Intern"}
    data.update(overrides)
    r = client.post("/applications", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_update_deadline_and_follow_up(client):
    created = add(client, deadline="2026-12-20", follow_up_date="2026-12-18")
    assert created["deadline"] == "2026-12-20"
    assert created["follow_up_date"] == "2026-12-18"

    plain = add(client, company="No dates")
    assert plain["deadline"] is None and plain["follow_up_date"] is None

    r = client.patch(f"/applications/{created['id']}", json={"follow_up_date": "2026-12-22"})
    assert r.status_code == 200
    assert r.json()["follow_up_date"] == "2026-12-22"
    assert r.json()["deadline"] == "2026-12-20"  # untouched

    # null clears a date
    r = client.patch(f"/applications/{created['id']}", json={"deadline": None})
    assert r.json()["deadline"] is None

    listed = client.get("/applications").json()
    assert {a["company"] for a in listed} == {"Acme", "No dates"}
    assert "deadline" in listed[0] and "follow_up_date" in listed[0]


def test_invalid_dates_rejected(client):
    assert client.post("/applications", json={"company": "A", "role": "B", "deadline": "next friday"}).status_code == 422
    assert client.post("/applications", json={"company": "A", "role": "B", "follow_up_date": "2026-13-40"}).status_code == 422
    created = add(client)
    assert client.patch(f"/applications/{created['id']}", json={"deadline": "20/12/2026x"}).status_code == 422


def test_due_list_splits_overdue_and_due_soon(client):
    late = add(client, company="Late", follow_up_date=iso(-2))
    soon = add(client, company="Soon", deadline=iso(3))
    today = add(client, company="Today", deadline=iso(0))
    add(client, company="Far", deadline=iso(30))
    add(client, company="No dates")

    r = client.get("/applications/due")  # default window is 7 days
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["days"] == 7
    assert body["today"] == date.today().isoformat()
    assert [(i["company"], i["kind"], i["days_left"]) for i in body["overdue"]] == [("Late", "follow_up", -2)]
    assert body["overdue"][0]["application_id"] == late["id"]
    assert [i["company"] for i in body["due_soon"]] == ["Today", "Soon"]
    assert body["due_soon"][1]["application_id"] == soon["id"]
    assert today["id"] == body["due_soon"][0]["application_id"]

    wide = client.get("/applications/due", params={"days": 60}).json()
    assert [i["company"] for i in wide["due_soon"]] == ["Today", "Soon", "Far"]
    assert client.get("/applications/due", params={"days": -1}).status_code == 422


def test_due_list_ignores_closed_applications(client):
    for status in ("offer", "rejected", "withdrawn"):
        add(client, company=status, status=status, deadline=iso(-1), follow_up_date=iso(1))
    add(client, company="Still open", status="assessment", deadline=iso(2))

    body = client.get("/applications/due").json()
    assert body["overdue"] == []
    assert [i["company"] for i in body["due_soon"]] == ["Still open"]


def test_due_route_does_not_shadow_get_by_id(client):
    created = add(client)
    assert client.get(f"/applications/{created['id']}").status_code == 200
    assert client.get("/applications/due").status_code == 200


def test_contacts_crud(client):
    app_row = add(client)
    other = add(client, company="Other")
    r = client.post(
        f"/applications/{app_row['id']}/contacts",
        json={"name": "Jane Recruiter", "email": "jane@example.com", "phone": "+63 900 000 0000",
              "linkedin": "https://www.linkedin.com/in/jane"},
    )
    assert r.status_code == 201, r.text
    contact = r.json()
    assert contact["application_id"] == app_row["id"]
    assert contact["email"] == "jane@example.com"

    assert [c["id"] for c in client.get(f"/applications/{app_row['id']}/contacts").json()] == [contact["id"]]
    assert client.get(f"/applications/{other['id']}/contacts").json() == []
    assert client.get(f"/contacts/{contact['id']}").json()["name"] == "Jane Recruiter"

    r = client.patch(f"/contacts/{contact['id']}", json={"notes": "Prefers email", "phone": None})
    assert r.status_code == 200
    assert r.json()["notes"] == "Prefers email"
    assert r.json()["phone"] is None
    assert r.json()["name"] == "Jane Recruiter"

    assert client.delete(f"/contacts/{contact['id']}").status_code == 204
    assert client.get(f"/contacts/{contact['id']}").status_code == 404
    assert client.delete(f"/contacts/{contact['id']}").status_code == 404


def test_contacts_validation_and_missing_parents(client):
    app_row = add(client)
    assert client.post("/applications/999/contacts", json={"name": "X"}).status_code == 404
    assert client.get("/applications/999/contacts").status_code == 404
    assert client.post(f"/applications/{app_row['id']}/contacts", json={}).status_code == 422
    assert client.post(f"/applications/{app_row['id']}/contacts", json={"name": "X", "email": "not-an-email"}).status_code == 422
    assert client.post(f"/applications/{app_row['id']}/contacts", json={"name": "X", "linkedin": "not a url"}).status_code == 422
    c = client.post(f"/applications/{app_row['id']}/contacts", json={"name": "X"}).json()
    assert client.patch(f"/contacts/{c['id']}", json={"name": None}).status_code == 422
    assert client.patch("/contacts/999", json={"name": "Y"}).status_code == 404


def test_deleting_application_deletes_its_contacts(client):
    app_row = add(client)
    keep = add(client, company="Keep")
    c1 = client.post(f"/applications/{app_row['id']}/contacts", json={"name": "A"}).json()
    c2 = client.post(f"/applications/{keep['id']}/contacts", json={"name": "B"}).json()

    assert client.delete(f"/applications/{app_row['id']}").status_code == 204
    assert client.get(f"/contacts/{c1['id']}").status_code == 404
    assert client.get(f"/contacts/{c2['id']}").status_code == 200


def test_dashboard_served(client):
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "/applications/due" in r.text
    assert client.get("/").json()["dashboard"] == "/dashboard"


def test_day1_database_is_migrated(tmp_path, monkeypatch):
    db_path = tmp_path / "tracker.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(DAY1_SCHEMA)
    conn.commit()
    conn.close()
    monkeypatch.setenv("TRACKER_DB_PATH", str(db_path))

    from app.database import init_db
    from app.main import app

    init_db()
    init_db()  # running twice must be harmless

    with TestClient(app) as c:
        rows = c.get("/applications").json()
        assert len(rows) == 1
        assert rows[0]["company"] == "Old Co"
        assert rows[0]["status"] == "interview"
        assert rows[0]["deadline"] is None and rows[0]["follow_up_date"] is None

        r = c.patch(f"/applications/{rows[0]['id']}", json={"deadline": iso(1)})
        assert r.status_code == 200 and r.json()["deadline"] == iso(1)
        assert c.post(f"/applications/{rows[0]['id']}/contacts", json={"name": "Recruiter"}).status_code == 201
        assert [i["company"] for i in c.get("/applications/due").json()["due_soon"]] == ["Old Co"]
