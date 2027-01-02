"""Behavioral tests for the persisted status history (synthetic DB fixtures)."""
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from app.database import CREATE_TABLE_SQL, get_connection, init_db


def history(client, application_id):
    result = client.get(f"/applications/{application_id}/history")
    assert result.status_code == 200, result.text
    return result.json()


def transitions(events):
    return [(event["previous_status"], event["status"]) for event in events]


def test_create_update_and_reopen_record_only_real_status_changes(client, add_application):
    application = add_application()
    app_id = application["id"]
    other_id = add_application(company="Other", status="assessment")["id"]
    for changes in (
        {"status": "assessment"},
        {"notes": "Called recruiter"},
        {"status": "assessment"},
        {"status": "interview"},
        {"status": "rejected"},
        {"status": "interview"},
    ):
        response = client.patch(f"/applications/{app_id}", json=changes)
        assert response.status_code == 200, response.text

    events = history(client, app_id)
    assert transitions(events) == [
        (None, "applied"),
        ("applied", "assessment"),
        ("assessment", "interview"),
        ("interview", "rejected"),
        ("rejected", "interview"),
    ]
    assert all(event["application_id"] == app_id for event in events)
    assert [event["id"] for event in events] == sorted(event["id"] for event in events)
    assert all(event["changed_at"] for event in events)
    assert transitions(history(client, other_id)) == [(None, "assessment")]
    assert client.get("/applications/stats").json()["by_status"]["interview"] == 1


def test_invalid_update_does_not_record_history(client, add_application):
    app_id = add_application()["id"]
    assert client.patch(f"/applications/{app_id}", json={"status": "invalid"}).status_code == 422
    assert client.patch(f"/applications/{app_id}", json={"status": None}).status_code == 422
    assert transitions(history(client, app_id)) == [(None, "applied")]

    # Fixture-only corruption: PATCH writes a status and trigger event, then
    # the existing strict validation detects a corrupt date and rolls both back.
    with get_connection() as conn:
        conn.execute("UPDATE applications SET deadline = 'invalid' WHERE id = ?", (app_id,))
    response = client.patch(f"/applications/{app_id}", json={"status": "interview"})
    assert response.status_code == 500
    assert transitions(history(client, app_id)) == [(None, "applied")]
    with get_connection() as conn:
        assert conn.execute("SELECT status FROM applications WHERE id = ?", (app_id,)).fetchone()[0] == "applied"


def test_history_removed_with_application_and_missing_returns_404(client, add_application):
    app_id = add_application()["id"]
    second_id = add_application(company="Other")["id"]
    assert client.delete(f"/applications/{app_id}").status_code == 204
    assert client.get(f"/applications/{app_id}/history").status_code == 404
    assert transitions(history(client, second_id)) == [(None, "applied")]
    with get_connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM application_status_history WHERE application_id = ?", (app_id,)
        ).fetchone()[0] == 0
    assert client.get("/applications/99999999999999999999999/history").status_code == 422


def test_upgrade_keeps_legacy_history_empty_and_starts_recording(db_path):
    from app.main import app

    # Reproduce a pre-history database without touching the real tracker.
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(CREATE_TABLE_SQL)
        conn.execute(
            "INSERT INTO applications (company, role, status) VALUES ('Legacy', 'Intern', 'assessment')"
        )

    init_db()
    init_db()
    with TestClient(app) as client:
        assert client.get("/applications/1").json()["status"] == "assessment"
        assert history(client, 1) == []
        assert client.patch("/applications/1", json={"status": "interview"}).status_code == 200
        assert transitions(history(client, 1)) == [("assessment", "interview")]

    with TestClient(app) as client:
        assert transitions(history(client, 1)) == [("assessment", "interview")]


def test_history_returns_controlled_500_on_blank_or_null_changed_at(client, add_application):
    app_id = add_application()["id"]
    for bad_ts in ("", "   "):
        with get_connection() as conn:
            conn.execute("DELETE FROM application_status_history WHERE application_id = ?", (app_id,))
            conn.execute(
                "INSERT INTO application_status_history (application_id, previous_status, status, changed_at) "
                "VALUES (?, NULL, 'applied', ?)",
                (app_id, bad_ts),
            )
        resp = client.get(f"/applications/{app_id}/history")
        assert resp.status_code == 500
        assert f"Invalid stored status history for application {app_id}" in resp.json()["detail"]
