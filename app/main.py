"""Internship application tracker API (Day 2)."""
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Response, status
from fastapi import Path as PathParam
from fastapi.responses import HTMLResponse

from .database import get_connection, init_db
from .schemas import (
    CLOSED_STATUSES,
    ApplicationCreate,
    ApplicationOut,
    ApplicationUpdate,
    ContactCreate,
    ContactOut,
    ContactUpdate,
    DueOut,
    Status,
)

DASHBOARD_FILE = Path(__file__).resolve().parent / "static" / "dashboard.html"

DATE_FIELDS = ("date_applied", "deadline", "follow_up_date")
URL_FIELDS = ("link", "linkedin")

# SQLite INTEGER is a signed 64-bit value. An id outside this range used to make
# sqlite3 raise OverflowError, which surfaced as a 500; reject it with 422 instead.
SQLITE_INT_MIN = -(2**63)
SQLITE_INT_MAX = 2**63 - 1
ApplicationId = Annotated[int, PathParam(ge=SQLITE_INT_MIN, le=SQLITE_INT_MAX)]
ContactId = Annotated[int, PathParam(ge=SQLITE_INT_MIN, le=SQLITE_INT_MAX)]


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Internship Application Tracker",
    description=(
        "Track internship applications: company, role, link, date applied, status, notes, "
        "deadlines, follow-up dates and recruiter contacts."
    ),
    version="0.2.0",
    lifespan=lifespan,
)


def row_to_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def fetch_or_404(conn: sqlite3.Connection, application_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM applications WHERE id = ?", (application_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return row


def fetch_contact_or_404(conn: sqlite3.Connection, contact_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    return row


def to_db_values(changes: dict) -> dict:
    """Convert dates, URLs and enums to values SQLite can store."""
    for field in DATE_FIELDS:
        if isinstance(changes.get(field), date):
            changes[field] = changes[field].isoformat()
    for field in URL_FIELDS:
        if changes.get(field) is not None:
            changes[field] = str(changes[field])
    if isinstance(changes.get("status"), Status):
        changes["status"] = changes["status"].value
    return changes


def insert_row(conn: sqlite3.Connection, table: str, values: dict) -> int:
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    cur = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values())
    )
    return cur.lastrowid


def update_row(conn: sqlite3.Connection, table: str, row_id: int, changes: dict) -> None:
    if not changes:
        return
    assignments = ", ".join(f"{col} = ?" for col in changes)
    conn.execute(
        f"UPDATE {table} SET {assignments}, updated_at = datetime('now') WHERE id = ?",
        (*changes.values(), row_id),
    )


@app.get("/", tags=["health"])
def root():
    return {"message": "Internship Application Tracker API", "docs": "/docs", "dashboard": "/dashboard"}


@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard():
    return HTMLResponse(DASHBOARD_FILE.read_text(encoding="utf-8"))


# --- Applications -----------------------------------------------------------


@app.post(
    "/applications",
    response_model=ApplicationOut,
    status_code=status.HTTP_201_CREATED,
    tags=["applications"],
)
def create_application(payload: ApplicationCreate):
    values = to_db_values(payload.model_dump())
    with get_connection() as conn:
        new_id = insert_row(conn, "applications", values)
        return row_to_dict(fetch_or_404(conn, new_id))


@app.get("/applications", response_model=list[ApplicationOut], tags=["applications"])
def list_applications(status_filter: Status | None = Query(default=None, alias="status")):
    query = "SELECT * FROM applications"
    params: tuple = ()
    if status_filter is not None:
        query += " WHERE status = ?"
        params = (status_filter.value,)
    query += " ORDER BY id"
    with get_connection() as conn:
        return [row_to_dict(r) for r in conn.execute(query, params).fetchall()]


# Declared before /applications/{application_id} so "due" is not parsed as an id.
@app.get("/applications/due", response_model=DueOut, tags=["applications"])
def list_due(days: int = Query(default=7, ge=0, le=365, description="Look-ahead window in days")):
    today = date.today()
    horizon = today + timedelta(days=days)
    closed = tuple(s.value for s in CLOSED_STATUSES)
    placeholders = ", ".join("?" for _ in closed)

    overdue: list[dict] = []
    due_soon: list[dict] = []
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM applications WHERE status NOT IN ({placeholders})", closed
        ).fetchall()

    for row in rows:
        for kind, column in (("deadline", "deadline"), ("follow_up", "follow_up_date")):
            if not row[column]:
                continue
            when = date.fromisoformat(row[column])
            if when > horizon:
                continue
            item = {
                "application_id": row["id"],
                "company": row["company"],
                "role": row["role"],
                "status": row["status"],
                "kind": kind,
                "date": when,
                "days_left": (when - today).days,
            }
            (overdue if when < today else due_soon).append(item)

    key = lambda item: (item["date"], item["application_id"], item["kind"])
    return {
        "today": today,
        "days": days,
        "overdue": sorted(overdue, key=key),
        "due_soon": sorted(due_soon, key=key),
    }


@app.get("/applications/{application_id}", response_model=ApplicationOut, tags=["applications"])
def get_application(application_id: ApplicationId):
    with get_connection() as conn:
        return row_to_dict(fetch_or_404(conn, application_id))


@app.patch("/applications/{application_id}", response_model=ApplicationOut, tags=["applications"])
def update_application(application_id: ApplicationId, payload: ApplicationUpdate):
    changes = to_db_values(payload.model_dump(exclude_unset=True))
    # company, role and status cannot be cleared to null
    for field in ("company", "role", "status"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")

    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        update_row(conn, "applications", application_id, changes)
        return row_to_dict(fetch_or_404(conn, application_id))


@app.delete("/applications/{application_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["applications"])
def delete_application(application_id: ApplicationId):
    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        # Delete contacts explicitly as well as relying on ON DELETE CASCADE.
        conn.execute("DELETE FROM contacts WHERE application_id = ?", (application_id,))
        conn.execute("DELETE FROM applications WHERE id = ?", (application_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Recruiter contacts -----------------------------------------------------


@app.post(
    "/applications/{application_id}/contacts",
    response_model=ContactOut,
    status_code=status.HTTP_201_CREATED,
    tags=["contacts"],
)
def create_contact(application_id: ApplicationId, payload: ContactCreate):
    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        values = to_db_values(payload.model_dump())
        values["application_id"] = application_id
        new_id = insert_row(conn, "contacts", values)
        return row_to_dict(fetch_contact_or_404(conn, new_id))


@app.get(
    "/applications/{application_id}/contacts",
    response_model=list[ContactOut],
    tags=["contacts"],
)
def list_contacts(application_id: ApplicationId):
    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        rows = conn.execute(
            "SELECT * FROM contacts WHERE application_id = ? ORDER BY id", (application_id,)
        ).fetchall()
        return [row_to_dict(r) for r in rows]


@app.get("/contacts/{contact_id}", response_model=ContactOut, tags=["contacts"])
def get_contact(contact_id: ContactId):
    with get_connection() as conn:
        return row_to_dict(fetch_contact_or_404(conn, contact_id))


@app.patch("/contacts/{contact_id}", response_model=ContactOut, tags=["contacts"])
def update_contact(contact_id: ContactId, payload: ContactUpdate):
    changes = to_db_values(payload.model_dump(exclude_unset=True))
    if "name" in changes and changes["name"] is None:
        raise HTTPException(status_code=422, detail="name cannot be null")
    with get_connection() as conn:
        fetch_contact_or_404(conn, contact_id)
        update_row(conn, "contacts", contact_id, changes)
        return row_to_dict(fetch_contact_or_404(conn, contact_id))


@app.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["contacts"])
def delete_contact(contact_id: ContactId):
    with get_connection() as conn:
        fetch_contact_or_404(conn, contact_id)
        conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
