"""Tests for filtering GET /applications/due by reminder kind."""
from datetime import date, timedelta


def test_due_kind_filter_separates_deadlines_and_follow_ups(client, add_application):
    today = date.today()
    add_application(
        company="Acme",
        role="Backend Intern",
        deadline=(today - timedelta(days=1)).isoformat(),
        follow_up_date=(today + timedelta(days=2)).isoformat(),
    )
    add_application(
        company="Globex",
        role="ML Intern",
        deadline=(today + timedelta(days=3)).isoformat(),
        follow_up_date=(today - timedelta(days=2)).isoformat(),
    )

    all_due = client.get("/applications/due?days=7").json()
    assert len(all_due["overdue"]) == 2
    assert len(all_due["due_soon"]) == 2

    deadlines = client.get("/applications/due?days=7&kind=deadline").json()
    assert [item["company"] for item in deadlines["overdue"]] == ["Acme"]
    assert [item["company"] for item in deadlines["due_soon"]] == ["Globex"]
    assert all(item["kind"] == "deadline" for item in deadlines["overdue"] + deadlines["due_soon"])

    follow_ups = client.get("/applications/due?days=7&kind=follow_up").json()
    assert [item["company"] for item in follow_ups["overdue"]] == ["Globex"]
    assert [item["company"] for item in follow_ups["due_soon"]] == ["Acme"]
    assert all(item["kind"] == "follow_up" for item in follow_ups["overdue"] + follow_ups["due_soon"])


def test_due_invalid_kind_returns_422(client):
    assert client.get("/applications/due?kind=interview").status_code == 422
