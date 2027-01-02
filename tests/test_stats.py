"""Tests for GET /applications/stats summary endpoint."""
from datetime import date, timedelta

import pytest


def test_stats_on_empty_database(client):
    r = client.get("/applications/stats")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 0
    assert data["open"] == 0
    assert data["closed"] == 0
    assert data["response_rate"] is None
    assert data["offer_rate"] is None
    assert data["first_date_applied"] is None
    assert data["last_date_applied"] is None
    assert data["overdue_reminders"] == 0
    assert data["reminders_due_next_7_days"] == 0
    assert set(data["by_status"]) == {
        "applied",
        "assessment",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
    }
    assert all(count == 0 for count in data["by_status"].values())


def test_stats_counts_rates_dates_and_reminders(client, add_application):
    today = date.today()
    add_application(
        company="Acme",
        status="applied",
        date_applied="2026-12-01",
        deadline=(today - timedelta(days=1)).isoformat(),
    )
    add_application(
        company="Globex",
        status="interview",
        date_applied="2026-12-05",
        follow_up_date=(today + timedelta(days=3)).isoformat(),
    )
    add_application(
        company="Initech",
        status="offer",
        date_applied="2026-12-10",
        deadline=(today + timedelta(days=1)).isoformat(),  # closed, excluded from reminders
    )
    add_application(
        company="Umbrella",
        status="rejected",
        date_applied="2026-12-03",
    )
    add_application(
        company="Hooli",
        status="withdrawn",
        date_applied="2026-12-02",
    )

    data = client.get("/applications/stats").json()
    assert data["total"] == 5
    assert data["open"] == 2
    assert data["closed"] == 3
    # Non-withdrawn = 4; answered = interview + offer + rejected = 3 -> 0.75; offers = 1 -> 0.25
    assert data["response_rate"] == 0.75
    assert data["offer_rate"] == 0.25
    assert data["first_date_applied"] == "2026-12-01"
    assert data["last_date_applied"] == "2026-12-10"
    assert data["overdue_reminders"] == 1
    assert data["reminders_due_next_7_days"] == 1
    assert data["by_status"] == {
        "applied": 1,
        "assessment": 0,
        "interview": 1,
        "offer": 1,
        "rejected": 1,
        "withdrawn": 1,
    }


def test_stats_and_due_return_controlled_500_for_corrupt_legacy_rows(client):
    from app.database import get_connection

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, date_applied, deadline) "
            "VALUES ('Legacy', 'Intern', 'unknown_status', 'not-a-date', 'bad-deadline')"
        )
    due_resp = client.get("/applications/due")
    assert due_resp.status_code == 500
    assert "Invalid stored deadline value" in due_resp.json()["detail"]

    with get_connection() as conn:
        conn.execute("UPDATE applications SET deadline = NULL WHERE company = 'Legacy'")
    stats_resp = client.get("/applications/stats")
    assert stats_resp.status_code == 500
    assert "Invalid stored status value" in stats_resp.json()["detail"]

    with get_connection() as conn:
        conn.execute("UPDATE applications SET status = 'applied' WHERE company = 'Legacy'")
    stats_date_resp = client.get("/applications/stats")
    assert stats_date_resp.status_code == 500
    assert "Invalid stored date_applied value" in stats_date_resp.json()["detail"]


def test_due_returns_controlled_500_for_invalid_status_with_valid_deadline(client):
    from app.database import get_connection

    today = date.today().isoformat()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, deadline) "
            "VALUES ('LegacyStatus', 'Intern', 'not_a_status', ?)",
            (today,),
        )
    resp = client.get("/applications/due")
    assert resp.status_code == 500
    assert "Invalid stored status value" in resp.json()["detail"]


def test_list_get_and_due_future_return_controlled_500_on_corrupt_rows(client):
    from app.database import get_connection

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, deadline) "
            "VALUES ('CorruptFuture', 'Intern', 'legacy_bad', '2099-01-01')"
        )
        row_id = conn.execute("SELECT id FROM applications WHERE company = 'CorruptFuture'").fetchone()["id"]

    for path in ("/applications", f"/applications/{row_id}", "/applications/due"):
        resp = client.get(path)
        assert resp.status_code == 500
        assert "Invalid stored status value" in resp.json()["detail"]


def test_patch_returns_controlled_500_on_corrupt_stored_row(client):
    from app.database import get_connection

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, deadline) "
            "VALUES ('CorruptPatch', 'Intern', 'legacy_bad', '2026-12-31')"
        )
        conn.execute(
            "INSERT INTO applications (company, role, status, deadline) "
            "VALUES ('CorruptPatchDate', 'Intern', 'applied', 'not-a-date')"
        )
        bad_status_id = conn.execute(
            "SELECT id FROM applications WHERE company = 'CorruptPatch'"
        ).fetchone()["id"]
        bad_date_id = conn.execute(
            "SELECT id FROM applications WHERE company = 'CorruptPatchDate'"
        ).fetchone()["id"]

    resp = client.patch(f"/applications/{bad_status_id}", json={"notes": "called recruiter"})
    assert resp.status_code == 500
    assert "Invalid stored status value" in resp.json()["detail"]

    resp = client.patch(f"/applications/{bad_date_id}", json={"notes": "called recruiter"})
    assert resp.status_code == 500
    assert "Invalid stored deadline value" in resp.json()["detail"]


def test_empty_string_stored_dates_return_controlled_500(client):
    from app.database import get_connection

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, date_applied, deadline) "
            "VALUES ('EmptyDate', 'Intern', 'applied', '', '')"
        )
        row_id = conn.execute(
            "SELECT id FROM applications WHERE company = 'EmptyDate'"
        ).fetchone()["id"]

    for path in ("/applications", f"/applications/{row_id}", "/applications/due", "/applications/stats"):
        resp = client.get(path)
        assert resp.status_code == 500, path
        assert "Invalid stored" in resp.json()["detail"]
    patch_resp = client.patch(f"/applications/{row_id}", json={"notes": "ok"})
    assert patch_resp.status_code == 500
    assert "Invalid stored" in patch_resp.json()["detail"]


@pytest.mark.parametrize("bad_date", ["20261220", "2026-W51-7"])
def test_non_canonical_iso_stored_dates_return_controlled_500(client, bad_date):
    from app.database import get_connection

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, date_applied) "
            "VALUES ('CompactDate', 'Intern', 'applied', ?)",
            (bad_date,),
        )
        row_id = conn.execute(
            "SELECT id FROM applications WHERE company = 'CompactDate'"
        ).fetchone()["id"]

    for path in ("/applications", f"/applications/{row_id}", "/applications/stats"):
        resp = client.get(path)
        assert resp.status_code == 500, path
        assert "Invalid stored date_applied value" in resp.json()["detail"]
    patch_resp = client.patch(f"/applications/{row_id}", json={"notes": "ok"})
    assert patch_resp.status_code == 500
    assert "Invalid stored date_applied value" in patch_resp.json()["detail"]


def test_export_csv_returns_controlled_500_on_corrupt_row(client):
    from app.database import get_connection

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO applications (company, role, status, date_applied) "
            "VALUES ('CorruptCsv', 'Intern', 'unknown_status', 'not-a-date')"
        )
    resp = client.get("/applications/export.csv")
    assert resp.status_code == 500
    assert "Invalid stored" in resp.json()["detail"]
