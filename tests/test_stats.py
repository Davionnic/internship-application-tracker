"""Tests for GET /applications/stats summary endpoint."""
from datetime import date, timedelta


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
