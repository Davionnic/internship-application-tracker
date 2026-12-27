"""Regression tests: date fields reject numeric Unix timestamps.

Pydantic reads a number, or a string of digits, as a Unix timestamp in seconds,
so {"deadline": 1734566400} used to be stored as 2024-12-19. Date fields now
only accept ISO date strings such as "2026-12-19" (or null).
"""
from decimal import Decimal

import pytest

DATE_FIELDS = ["date_applied", "deadline", "follow_up_date"]
TIMESTAMPS = [
    1734566400,
    "1734566400",
    "+1734566400",
    "1.7345664e9",
    0,
    1734566400.0,
]


@pytest.mark.parametrize("field", DATE_FIELDS)
@pytest.mark.parametrize("value", TIMESTAMPS)
def test_create_rejects_unix_timestamps(client, field, value):
    r = client.post("/applications", json={"company": "Acme", "role": "Intern", field: value})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["loc"] == ["body", field]
    assert client.get("/applications").json() == []


@pytest.mark.parametrize("field", DATE_FIELDS)
def test_update_rejects_unix_timestamps_and_keeps_date(client, add_application, field):
    app_id = add_application(**{field: "2026-12-20"})["id"]
    assert client.patch(f"/applications/{app_id}", json={field: 1734566400}).status_code == 422
    assert client.patch(f"/applications/{app_id}", json={field: "1734566400"}).status_code == 422
    assert client.get(f"/applications/{app_id}").json()[field] == "2026-12-20"


@pytest.mark.parametrize("field", DATE_FIELDS)
def test_iso_dates_midnight_datetimes_and_null_are_still_accepted(client, add_application, field):
    created = add_application(**{field: "2026-12-20"})
    assert created[field] == "2026-12-20"
    r = client.patch(f"/applications/{created['id']}", json={field: "2026-12-21T00:00:00"})
    assert r.status_code == 200, r.text
    assert r.json()[field] == "2026-12-21"
    r = client.patch(f"/applications/{created['id']}", json={field: None})
    assert r.status_code == 200
    assert r.json()[field] is None


@pytest.mark.parametrize("raw_bytes", [b"1734566400", bytearray(b"1734566400"), b"0"])
def test_iso_date_rejects_bytes_unix_timestamps(raw_bytes):
    from pydantic import TypeAdapter, ValidationError

    from app.schemas import IsoDate

    adapter = TypeAdapter(IsoDate)
    with pytest.raises(ValidationError):
        adapter.validate_python(raw_bytes)


@pytest.mark.parametrize("raw_decimal", [Decimal("1734566400"), Decimal("0"), Decimal("1.7345664e9")])
def test_iso_date_rejects_decimal_unix_timestamps(raw_decimal):
    from pydantic import TypeAdapter, ValidationError

    from app.schemas import IsoDate

    adapter = TypeAdapter(IsoDate)
    with pytest.raises(ValidationError):
        adapter.validate_python(raw_decimal)
