"""Build iCalendar snapshots from the same active reminders shown in the dashboard."""
from datetime import datetime, timezone
from uuid import uuid4

from icalendar import Calendar, Event


def reminder_calendar(items: list[dict]) -> bytes:
    calendar = Calendar()
    calendar.add("prodid", "-//Internship Application Tracker//Reminder Export//EN")
    calendar.add("version", "2.0")
    stamp = datetime.now(timezone.utc)
    for item in items:
        event = Event()
        label = "Follow-up" if item["kind"] == "follow_up" else "Deadline"
        event.add("uid", str(uuid4()))
        event.add("dtstamp", stamp)
        event.add("dtstart", item["date"])
        event.add("summary", f"{label}: {item['company']} - {item['role']}")
        event.add("description", f"Application status: {item['status'].value}")
        event.add("transp", "TRANSPARENT")
        event.add("class", "PRIVATE")
        calendar.add_component(event)
    return calendar.to_ical()
