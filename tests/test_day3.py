"""Tests added on Day 3: edge cases that Day 1 and Day 2 did not cover well.

Covers validation errors, 404s, partial updates and clearing fields, contact
cascade deletes at the database level, due-window boundaries, the dashboard
HTML, database isolation between tests, and migrating a Day 1 database.
"""
import sqlite3
from datetime import date, timedelta

import pytest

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
INSERT INTO applications (company, role, status, notes) VALUES
    ('Old Co', 'Intern', 'interview', 'kept from Day 1'),
    ('Older Co', 'Data Intern', 'rejected', NULL);
"""


def iso(days_from_today: int) -> str:
    return (date.today() + timedelta(days=days_from_today)).isoformat()


# --- Test isolation ---------------------------------------------------------


def test_each_test_uses_its_own_temporary_database(client, db_path):
    from app.database import DEFAULT_DB_PATH, get_db_path

    assert get_db_path() == str(db_path)
    assert db_path.exists()
    assert db_path != DEFAULT_DB_PATH
    assert client.get("/applications").json() == []


def test_database_is_empty_again_in_a_new_test(client):
    # The previous test's database lives in a different tmp_path.
    assert client.get("/applications").json() == []


# --- Validation errors ------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"company": "", "role": "Intern"},
        {"company": "A", "role": ""},
        {"company": "A" * 201, "role": "Intern"},
        {"company": "A", "role": "Intern", "status": "Interview"},  # statuses are lowercase
        {"company": "A", "role": "Intern", "date_applied": "14/12/2026"},
        {"company": "A", "role": "Intern", "date_applied": "2026-02-30"},
        {"company": "A", "role": "Intern", "deadline": True},
        {"company": "A", "role": "Intern", "notes": "x" * 2001},
    ],
)
def test_create_rejects_invalid_fields(client, payload):
    r = client.post("/applications", json=payload)
    assert r.status_code == 422, r.text


def test_update_rejects_bad_status_and_bad_dates(client, add_application):
    app_row = add_application(status="interview", deadline="2026-12-20")
    url = f"/applications/{app_row['id']}"
    assert client.patch(url, json={"status": "hired"}).status_code == 422
    assert client.patch(url, json={"deadline": "tomorrow"}).status_code == 422
    assert client.patch(url, json={"follow_up_date": "2026-00-10"}).status_code == 422
    assert client.patch(url, json={"link": "not a url"}).status_code == 422
    assert client.patch(url, json={"role": None}).status_code == 422
    assert client.patch(url, json={"status": None}).status_code == 422

    # Rejected updates must not change the stored row.
    stored = client.get(url).json()
    assert stored["status"] == "interview"
    assert stored["deadline"] == "2026-12-20"
    assert stored["role"] == "Backend Intern"


def test_due_window_must_be_within_range(client):
    assert client.get("/applications/due", params={"days": 366}).status_code == 422
    assert client.get("/applications/due", params={"days": "week"}).status_code == 422
    assert client.get("/applications/due", params={"days": 0}).status_code == 200
    assert client.get("/applications/due", params={"days": 365}).status_code == 200


def test_contact_update_rejects_invalid_fields(client, add_application):
    app_row = add_application()
    contact = client.post(f"/applications/{app_row['id']}/contacts", json={"name": "Jane"}).json()
    url = f"/contacts/{contact['id']}"
    assert client.patch(url, json={"email": "jane at example"}).status_code == 422
    for bad_email in (
        "jane@-example.com",
        "jane@example-.com",
        ".jane@example.com",
        "jane.@example.com",
        "jane..doe@example.com",
    ):
        assert client.patch(url, json={"email": bad_email}).status_code == 422, bad_email
    assert client.patch(url, json={"linkedin": "linkedin"}).status_code == 422
    assert client.patch(url, json={"name": ""}).status_code == 422
    assert client.get(url).json()["name"] == "Jane"


# --- 404s -------------------------------------------------------------------


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/applications/999"),
        ("PATCH", "/applications/999"),
        ("DELETE", "/applications/999"),
        ("GET", "/contacts/999"),
        ("PATCH", "/contacts/999"),
        ("DELETE", "/contacts/999"),
        ("GET", "/applications/999/contacts"),
        ("POST", "/applications/999/contacts"),
    ],
)
def test_missing_rows_return_404(client, method, path):
    body = {"name": "Someone"} if method in ("PATCH", "POST") else None
    r = client.request(method, path, json=body)
    assert r.status_code == 404, r.text
    assert r.json()["detail"] in ("Application not found", "Contact not found")


def test_non_numeric_id_is_rejected(client):
    assert client.get("/applications/abc").status_code == 422
    assert client.get("/contacts/abc").status_code == 422


# --- Partial updates and clearing fields ------------------------------------


def test_partial_patch_only_changes_given_fields(client, add_application):
    app_row = add_application(
        link="https://example.com/jobs/1",
        date_applied="2026-12-10",
        notes="Applied via careers page",
        deadline="2026-12-20",
        follow_up_date="2026-12-18",
    )
    r = client.patch(f"/applications/{app_row['id']}", json={"notes": "HR replied"})
    assert r.status_code == 200
    updated = r.json()
    assert updated["notes"] == "HR replied"
    for field in ("company", "role", "link", "date_applied", "status", "deadline", "follow_up_date", "created_at"):
        assert updated[field] == app_row[field], field


def test_empty_patch_changes_nothing(client, add_application):
    app_row = add_application(deadline="2026-12-20")
    r = client.patch(f"/applications/{app_row['id']}", json={})
    assert r.status_code == 200
    assert r.json() == app_row


def test_null_clears_optional_fields(client, add_application):
    app_row = add_application(
        link="https://example.com/jobs/1",
        date_applied="2026-12-10",
        notes="note",
        deadline="2026-12-20",
        follow_up_date="2026-12-18",
    )
    r = client.patch(
        f"/applications/{app_row['id']}",
        json={"link": None, "date_applied": None, "notes": None, "deadline": None, "follow_up_date": None},
    )
    assert r.status_code == 200
    cleared = r.json()
    for field in ("link", "date_applied", "notes", "deadline", "follow_up_date"):
        assert cleared[field] is None, field
    assert cleared["company"] == "Acme" and cleared["status"] == "applied"

    # A cleared date no longer shows up in the due list.
    due = client.get("/applications/due", params={"days": 365}).json()
    assert due["overdue"] == [] and due["due_soon"] == []


def test_contact_partial_patch_and_clearing(client, add_application):
    app_row = add_application()
    contact = client.post(
        f"/applications/{app_row['id']}/contacts",
        json={"name": "Jane", "email": "jane@example.com", "phone": "123", "notes": "Met at career fair"},
    ).json()
    r = client.patch(f"/contacts/{contact['id']}", json={"email": None})
    assert r.status_code == 200
    body = r.json()
    assert body["email"] is None
    assert body["name"] == "Jane" and body["phone"] == "123" and body["notes"] == "Met at career fair"
    assert body["application_id"] == app_row["id"]


# --- Contact cascade delete -------------------------------------------------


def test_contacts_are_removed_by_foreign_key_cascade(client, db_path, add_application):
    """The API deletes contacts explicitly; the schema's ON DELETE CASCADE
    should remove them as well when an application row is deleted directly."""
    app_row = add_application()
    keep = add_application(company="Keep")
    for name in ("A", "B"):
        client.post(f"/applications/{app_row['id']}/contacts", json={"name": name})
    kept = client.post(f"/applications/{keep['id']}/contacts", json={"name": "C"}).json()

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("DELETE FROM applications WHERE id = ?", (app_row["id"],))
    conn.commit()
    remaining = conn.execute("SELECT id, application_id FROM contacts").fetchall()
    conn.close()

    assert remaining == [(kept["id"], keep["id"])]


def test_deleting_application_twice_and_contacts_of_deleted_application(client, add_application):
    app_row = add_application()
    client.post(f"/applications/{app_row['id']}/contacts", json={"name": "A"})
    assert client.delete(f"/applications/{app_row['id']}").status_code == 204
    assert client.get(f"/applications/{app_row['id']}/contacts").status_code == 404
    assert client.post(f"/applications/{app_row['id']}/contacts", json={"name": "B"}).status_code == 404


# --- Due-window boundaries --------------------------------------------------


def test_due_window_boundaries(client, add_application):
    add_application(company="Yesterday", deadline=iso(-1))
    add_application(company="Today", follow_up_date=iso(0))
    add_application(company="Last day", deadline=iso(7))
    add_application(company="Day after", deadline=iso(8))

    body = client.get("/applications/due", params={"days": 7}).json()
    assert [(i["company"], i["days_left"]) for i in body["overdue"]] == [("Yesterday", -1)]
    # Today counts as due soon (days_left 0), and the last day of the window is included.
    assert [(i["company"], i["days_left"]) for i in body["due_soon"]] == [("Today", 0), ("Last day", 7)]


def test_due_window_of_zero_days_shows_only_today_and_overdue(client, add_application):
    add_application(company="Overdue", follow_up_date=iso(-3))
    add_application(company="Today", deadline=iso(0))
    add_application(company="Tomorrow", deadline=iso(1))

    body = client.get("/applications/due", params={"days": 0}).json()
    assert body["days"] == 0
    assert [i["company"] for i in body["overdue"]] == ["Overdue"]
    assert [i["company"] for i in body["due_soon"]] == ["Today"]


def test_due_list_has_one_item_per_date_and_is_sorted(client, add_application):
    both = add_application(company="Both", deadline=iso(2), follow_up_date=iso(-1))
    add_application(company="Early", follow_up_date=iso(1))
    add_application(company="Closed", status="rejected", deadline=iso(0), follow_up_date=iso(-5))

    body = client.get("/applications/due").json()
    assert [(i["company"], i["kind"]) for i in body["overdue"]] == [("Both", "follow_up")]
    assert body["overdue"][0]["application_id"] == both["id"]
    assert [(i["company"], i["kind"], i["date"]) for i in body["due_soon"]] == [
        ("Early", "follow_up", iso(1)),
        ("Both", "deadline", iso(2)),
    ]


def test_reopening_closed_application_brings_it_back_to_due_list(client, add_application):
    app_row = add_application(status="rejected", deadline=iso(1))
    assert client.get("/applications/due").json()["due_soon"] == []
    client.patch(f"/applications/{app_row['id']}", json={"status": "interview"})
    assert [i["company"] for i in client.get("/applications/due").json()["due_soon"]] == ["Acme"]


# --- Dashboard --------------------------------------------------------------


def test_dashboard_html_has_all_sections(client):
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "<title>Internship Application Tracker</title>" in html
    for marker in (
        'id="status-cards"',
        'id="overdue"',
        'id="due-soon"',
        'id="applications"',
        'fetch(url)',
        '"/applications"',
        "/applications/due?days=",
        "/contacts",
        "Promise.allSettled",
        "failedContacts",
        'parsed.protocol === "http:"',
    ):
        assert marker in html, marker


def test_openapi_lists_all_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in (
        "/",
        "/applications",
        "/applications/due",
        "/applications/{application_id}",
        "/applications/{application_id}/contacts",
        "/contacts/{contact_id}",
    ):
        assert path in paths, path
    assert client.get("/docs").status_code == 200


# --- Migration of a Day 1 database ------------------------------------------


def test_day1_database_migration_keeps_all_rows_and_adds_schema(tmp_path, monkeypatch):
    db_path = tmp_path / "day1.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(DAY1_SCHEMA)
    conn.commit()
    conn.close()
    monkeypatch.setenv("TRACKER_DB_PATH", str(db_path))

    from fastapi.testclient import TestClient

    from app.database import init_db
    from app.main import app

    init_db()

    conn = sqlite3.connect(db_path)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(applications)")}
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    contact_fks = conn.execute("PRAGMA foreign_key_list(contacts)").fetchall()
    conn.close()

    assert {"deadline", "follow_up_date"} <= columns
    assert "contacts" in tables
    assert "idx_contacts_application_id" in indexes
    # foreign key from contacts.application_id to applications with ON DELETE CASCADE
    assert any(fk[2] == "applications" and fk[3] == "application_id" and fk[6] == "CASCADE" for fk in contact_fks)

    with TestClient(app) as c:
        rows = c.get("/applications").json()
        assert [(r["company"], r["status"], r["notes"]) for r in rows] == [
            ("Old Co", "interview", "kept from Day 1"),
            ("Older Co", "rejected", None),
        ]
        assert all(r["deadline"] is None and r["follow_up_date"] is None for r in rows)

        new = c.post("/applications", json={"company": "New Co", "role": "Intern", "follow_up_date": iso(2)})
        assert new.status_code == 201
        due = c.get("/applications/due").json()
        # Older Co is rejected (closed); Old Co has no dates.
        assert [i["company"] for i in due["due_soon"]] == ["New Co"]
