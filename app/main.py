"""Internship application tracker API (day 1)."""
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Response, status

from .database import get_connection, init_db
from .schemas import ApplicationCreate, ApplicationOut, ApplicationUpdate, Status


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Internship Application Tracker",
    description="Track internship applications: company, role, link, date applied, status, notes.",
    version="0.1.0",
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


@app.get("/", tags=["health"])
def root():
    return {"message": "Internship Application Tracker API", "docs": "/docs"}


@app.post(
    "/applications",
    response_model=ApplicationOut,
    status_code=status.HTTP_201_CREATED,
    tags=["applications"],
)
def create_application(payload: ApplicationCreate):
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO applications (company, role, link, date_applied, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload.company,
                payload.role,
                str(payload.link) if payload.link else None,
                payload.date_applied.isoformat() if payload.date_applied else None,
                payload.status.value,
                payload.notes,
            ),
        )
        return row_to_dict(fetch_or_404(conn, cur.lastrowid))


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


@app.get("/applications/{application_id}", response_model=ApplicationOut, tags=["applications"])
def get_application(application_id: int):
    with get_connection() as conn:
        return row_to_dict(fetch_or_404(conn, application_id))


@app.patch("/applications/{application_id}", response_model=ApplicationOut, tags=["applications"])
def update_application(application_id: int, payload: ApplicationUpdate):
    changes = payload.model_dump(exclude_unset=True)
    if "link" in changes and changes["link"] is not None:
        changes["link"] = str(changes["link"])
    if "date_applied" in changes and changes["date_applied"] is not None:
        changes["date_applied"] = changes["date_applied"].isoformat()
    if "status" in changes and changes["status"] is not None:
        changes["status"] = Status(changes["status"]).value
    # company, role and status cannot be cleared to null
    for field in ("company", "role", "status"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")

    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        if changes:
            assignments = ", ".join(f"{col} = ?" for col in changes)
            conn.execute(
                f"UPDATE applications SET {assignments}, updated_at = datetime('now') WHERE id = ?",
                (*changes.values(), application_id),
            )
        return row_to_dict(fetch_or_404(conn, application_id))


@app.delete("/applications/{application_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["applications"])
def delete_application(application_id: int):
    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        conn.execute("DELETE FROM applications WHERE id = ?", (application_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
