"""Parse real API calendar responses and assert decoded event data."""
from datetime import date, timedelta
from html.parser import HTMLParser
from uuid import UUID

from icalendar import Calendar

from app.database import get_connection


def events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/calendar; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="internship-reminders.ics"'
    assert response.headers["cache-control"] == "no-store"
    calendar = Calendar.from_ical(response.content)
    assert str(calendar["version"]) == "2.0"
    return calendar.walk("VEVENT")


def test_calendar_uses_due_window_filters_and_all_day_dates(client, add_application):
    today = date.today()
    add_application(company="Today", deadline=today.isoformat(), follow_up_date=(today + timedelta(days=7)).isoformat())
    add_application(company="Overdue", deadline=(today - timedelta(days=1)).isoformat())
    add_application(company="Too far", deadline=(today + timedelta(days=8)).isoformat())
    for closed in ("offer", "rejected", "withdrawn"):
        add_application(company=closed, status=closed, deadline=today.isoformat())
    add_application(company="No date")

    output = events(client.get("/applications/due.ics"))
    assert [str(e["summary"]) for e in output] == [
        "Deadline: Today - Backend Intern", "Follow-up: Today - Backend Intern",
    ]
    assert [e.decoded("dtstart") for e in output] == [today, today + timedelta(days=7)]
    for e in output:
        assert e["dtstart"].params["VALUE"] == "DATE"
        assert str(e["transp"]) == "TRANSPARENT"
        assert str(e["class"]) == "PRIVATE"
        assert str(e["description"]) == "Application status: applied"
        assert e.decoded("dtstamp").utcoffset() == timedelta(0)
        assert UUID(str(e["uid"])).version == 4
        assert not e.walk("VALARM")
    assert len({str(e["uid"]) for e in output}) == 2

    filtered = events(client.get("/applications/due.ics?kind=deadline&days=0&include_overdue=true"))
    assert [str(e["summary"]) for e in filtered] == [
        "Deadline: Overdue - Backend Intern", "Deadline: Today - Backend Intern",
    ]
    assert [e.decoded("dtstart") for e in filtered] == [today - timedelta(days=1), today]
    followups = events(client.get("/applications/due.ics?kind=follow_up"))
    assert len(followups) == 1 and followups[0].decoded("dtstart") == today + timedelta(days=7)


def test_calendar_text_roundtrips_unicode_and_delimiters_without_injection(client, add_application):
    company = "Example, Inc; \\ " + "\u3042" * 40
    role = "Intern; C++\nEND:VEVENT\nBEGIN:VEVENT"
    app = add_application(company=company, deadline=date.today().isoformat(),
                          link="https://example.com/private", notes="private notes")
    # Current API rejects newlines in role; simulate a legacy stored record.
    with get_connection() as conn:
        conn.execute("UPDATE applications SET role = ? WHERE id = ?", (role, app["id"]))
    response = client.get("/applications/due.ics")
    output = events(response)
    assert len(output) == 1
    assert str(output[0]["summary"]) == f"Deadline: {company} - {role}"
    assert b"private notes" not in response.content
    assert b"example.com/private" not in response.content
    assert b"\r\nBEGIN:VEVENT\r\n" in response.content
    assert response.content.count(b"\r\nBEGIN:VEVENT\r\n") == 1
    assert all(len(line) <= 75 for line in response.content.split(b"\r\n"))


def test_empty_calendar_and_parameter_errors(client):
    assert events(client.get("/applications/due.ics")) == []
    for query in ("days=-1", "days=366", "kind=urgent", "include_overdue=maybe"):
        assert client.get(f"/applications/due.ics?{query}").status_code == 422


def test_calendar_snapshot_changes_as_reminders_change(client, add_application):
    app = add_application(company="Fresh", deadline=date.today().isoformat())
    assert len(events(client.get("/applications/due.ics"))) == 1
    assert client.patch(f"/applications/{app['id']}", json={"status": "rejected"}).status_code == 200
    assert events(client.get("/applications/due.ics")) == []
    assert client.get(f"/applications/{app['id']}/history").json()[-1]["status"] == "rejected"
    assert client.get("/applications/stats").json()["by_status"]["rejected"] == 1


def test_dashboard_download_links_return_working_calendar_snapshots(client, add_application):
    class DownloadLinks(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "a" and "download" in attrs:
                self.links.append(attrs["href"])

    add_application(deadline=(date.today() + timedelta(days=15)).isoformat())
    parser = DownloadLinks()
    parser.feed(client.get("/dashboard").text)
    assert parser.links == ["/applications/due.ics?days=7", "/applications/due.ics?days=30"]
    assert events(client.get(parser.links[0])) == []
    assert len(events(client.get(parser.links[1]))) == 1
