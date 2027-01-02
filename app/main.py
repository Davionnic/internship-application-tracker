"""Internship application tracker API (Day 2)."""
import csv
import io
import re
import unicodedata
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Response, status
from fastapi import Path as PathParam
from fastapi.responses import HTMLResponse, StreamingResponse

from .calendar_export import reminder_calendar
from .database import get_connection, init_db
from .schemas import (
    NoNul,
    CLOSED_STATUSES,
    ApplicationCreate,
    ApplicationOut,
    ApplicationUpdate,
    ContactCreate,
    ContactOut,
    ContactUpdate,
    DueKind,
    DueOut,
    SortField,
    SortOrder,
    StatsOut,
    Status,
    StatusHistoryEvent,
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


_STRICT_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _parse_stored_date(raw_date: object, column: str, app_id: object) -> date:
    if not isinstance(raw_date, str) or not _STRICT_DATE_RE.fullmatch(raw_date):
        raise HTTPException(
            status_code=500,
            detail=f"Invalid stored {column} value for application {app_id}",
        )
    try:
        return date.fromisoformat(raw_date)
    except ValueError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Invalid stored {column} value for application {app_id}",
        ) from exc


def _validate_application_row(row: sqlite3.Row) -> dict:
    data = row_to_dict(row)
    try:
        Status(data["status"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Invalid stored status value for application {data.get('id')}",
        ) from exc
    for column in DATE_FIELDS:
        raw_date = data.get(column)
        if raw_date is None:
            continue
        _parse_stored_date(raw_date, column, data.get("id"))
    return data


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


# Columns that GET /applications and the CSV export can sort by. The values are
# fixed strings from the SortField enum, never raw user input, so they are safe
# to put into the ORDER BY clause.
SORT_COLUMNS = {field.value for field in SortField}


def escape_like(text: str) -> str:
    """Escape LIKE wildcards so a search for "50%" or "a_b" matches literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def query_applications(
    conn: sqlite3.Connection,
    status_filter: Status | None,
    search: str | None,
    sort: SortField,
    order: SortOrder,
    limit: int | None = None,
    offset: int = 0,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list = []
    if status_filter is not None:
        clauses.append("status = ?")
        params.append(status_filter.value)
    if search:
        # Case-insensitive for ASCII letters (SQLite's default LIKE behaviour).
        pattern = f"%{escape_like(search)}%"
        clauses.append(
            "(company LIKE ? ESCAPE '\\' OR role LIKE ? ESCAPE '\\' "
            "OR COALESCE(notes, '') LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern, pattern, pattern])

    query = "SELECT * FROM applications"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    column = sort.value if sort.value in SORT_COLUMNS else "id"
    direction = "DESC" if order == SortOrder.desc else "ASC"
    if column == "id":
        query += f" ORDER BY id {direction}"
    else:
        # Rows without a value for the sort column go last in both directions,
        # and ties are broken by id so the order is stable.
        query += f" ORDER BY {column} IS NULL, {column} {direction}, id"
    if limit is not None:
        query += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])
    elif offset > 0:
        query += " LIMIT -1 OFFSET ?"
        params.append(offset)
    return conn.execute(query, params).fetchall()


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


SearchQuery = Annotated[
    str | None,
    NoNul,
    Query(
        alias="q",
        max_length=200,
        description="Case-insensitive text to find in the company, role or notes",
    ),
]


@app.get("/applications", response_model=list[ApplicationOut], tags=["applications"])
def list_applications(
    status_filter: Status | None = Query(default=None, alias="status"),
    q: SearchQuery = None,
    sort: SortField = Query(default=SortField.id, description="Column to sort by"),
    order: SortOrder = Query(default=SortOrder.asc, description="Sort direction"),
    limit: int | None = Query(
        default=None, ge=1, le=500, description="Maximum number of applications to return"
    ),
    offset: int = Query(
        default=0, ge=0, le=SQLITE_INT_MAX, description="Number of applications to skip"
    ),
):
    search = q.strip() if q else None
    with get_connection() as conn:
        rows = query_applications(conn, status_filter, search, sort, order, limit=limit, offset=offset)
        return [_validate_application_row(r) for r in rows]


# Spreadsheet apps treat a cell that starts with one of these characters as a
# formula. Company names, roles and notes come from user input (or pasted job
# posts), so a value such as =HYPERLINK(...) could run when the export is opened.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "\x0b", "\x0c")


def _strip_leading_invisible(value: str) -> str:
    idx = 0
    while idx < len(value):
        ch = value[idx]
        if ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F or unicodedata.category(ch) in {"Cc", "Cf"}:
            idx += 1
        else:
            break
    return value[idx:]


def csv_safe(value):
    """Prefix formula-like text with an apostrophe so spreadsheets show it as text."""
    if isinstance(value, str) and (
        value.startswith(FORMULA_PREFIXES)
        or _strip_leading_invisible(value).startswith(("=", "+", "-", "@"))
    ):
        return "'" + value
    return value


CSV_COLUMNS = (
    "id",
    "company",
    "role",
    "status",
    "date_applied",
    "deadline",
    "follow_up_date",
    "link",
    "notes",
    "created_at",
    "updated_at",
)


# Declared before /applications/{application_id} so "export.csv" is not parsed as an id.
@app.get(
    "/applications/export.csv",
    response_class=StreamingResponse,
    tags=["applications"],
    responses={200: {"content": {"text/csv": {}}, "description": "Applications as a CSV file"}},
)
def export_applications_csv(
    status_filter: Status | None = Query(default=None, alias="status"),
    q: SearchQuery = None,
    sort: SortField = Query(default=SortField.id, description="Column to sort by"),
    order: SortOrder = Query(default=SortOrder.asc, description="Sort direction"),
):
    """Download applications as CSV, with the same filters and sorting as GET /applications."""
    search = q.strip() if q else None
    with get_connection() as conn:
        rows = query_applications(conn, status_filter, search, sort, order)

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        data = _validate_application_row(row)
        writer.writerow(["" if data[col] is None else csv_safe(data[col]) for col in CSV_COLUMNS])

    # UTF-8 BOM so spreadsheet apps such as Excel show accented names correctly.
    body = "\ufeff" + buffer.getvalue()
    return StreamingResponse(
        iter([body]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="applications.csv"'},
    )


def _compute_due(
    conn: sqlite3.Connection,
    days: int,
    kind: DueKind | None = None,
) -> dict:
    today = date.today()
    horizon = today + timedelta(days=days)
    closed = tuple(s.value for s in CLOSED_STATUSES)
    placeholders = ", ".join("?" for _ in closed)

    overdue: list[dict] = []
    due_soon: list[dict] = []
    rows = conn.execute(
        f"SELECT * FROM applications WHERE status NOT IN ({placeholders})", closed
    ).fetchall()

    for row in rows:
        for item_kind, column in (("deadline", "deadline"), ("follow_up", "follow_up_date")):
            if kind is not None and item_kind != kind.value:
                continue
            if row[column] is None:
                continue
            when = _parse_stored_date(row[column], column, row["id"])
            try:
                row_status = Status(row["status"])
            except ValueError as exc:
                raise HTTPException(
                    status_code=500,
                    detail=f"Invalid stored status value for application {row['id']}",
                ) from exc
            if when > horizon:
                continue
            item = {
                "application_id": row["id"],
                "company": row["company"],
                "role": row["role"],
                "status": row_status,
                "kind": item_kind,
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


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


# Declared before /applications/{application_id} so "stats" is not parsed as an id.
@app.get("/applications/stats", response_model=StatsOut, tags=["applications"])
def application_stats():
    """Summarize applications by status, response/offer rates, date range, and upcoming reminders."""
    with get_connection() as conn:
        rows = conn.execute("SELECT id, status, date_applied FROM applications").fetchall()
        due = _compute_due(conn, days=7)

    by_status = {s: 0 for s in Status}
    dates: list[date] = []
    for row in rows:
        try:
            status_val = Status(row["status"])
        except ValueError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Invalid stored status value for application {row['id']}",
            ) from exc
        by_status[status_val] += 1
        if row["date_applied"] is not None:
            dates.append(_parse_stored_date(row["date_applied"], "date_applied", row["id"]))

    total = len(rows)
    withdrawn = by_status[Status.withdrawn]
    answered = total - by_status[Status.applied] - withdrawn
    offers = by_status[Status.offer]
    closed = sum(by_status[s] for s in CLOSED_STATUSES)
    dates.sort()

    return {
        "total": total,
        "by_status": by_status,
        "open": total - closed,
        "closed": closed,
        "response_rate": _rate(answered, total - withdrawn),
        "offer_rate": _rate(offers, total - withdrawn),
        "first_date_applied": dates[0] if dates else None,
        "last_date_applied": dates[-1] if dates else None,
        "overdue_reminders": len(due["overdue"]),
        "reminders_due_next_7_days": len(due["due_soon"]),
    }


# Declared before /applications/{application_id} so "due" is not parsed as an id.
@app.get("/applications/due", response_model=DueOut, tags=["applications"])
def list_due(
    days: int = Query(default=7, ge=0, le=365, description="Look-ahead window in days"),
    kind: DueKind | None = Query(
        default=None, description="Only return deadlines or follow-ups"
    ),
):
    with get_connection() as conn:
        return _compute_due(conn, days=days, kind=kind)


@app.get(
    "/applications/due.ics",
    response_class=Response,
    tags=["applications"],
    responses={200: {"content": {"text/calendar": {}}, "description": "Reminder calendar"}},
)
def export_reminders_calendar(
    days: int = Query(default=7, ge=0, le=365, description="Look-ahead window in days"),
    kind: DueKind | None = Query(default=None, description="Only deadlines or follow-ups"),
    include_overdue: bool = Query(default=False, description="Also include past reminders"),
):
    """Download an all-day calendar snapshot of active application reminders."""
    with get_connection() as conn:
        due = _compute_due(conn, days=days, kind=kind)
    items = due["overdue"] + due["due_soon"] if include_overdue else due["due_soon"]
    body = reminder_calendar(items)
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="internship-reminders.ics"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/applications/{application_id}", response_model=ApplicationOut, tags=["applications"])
def get_application(application_id: ApplicationId):
    with get_connection() as conn:
        return _validate_application_row(fetch_or_404(conn, application_id))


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
        return _validate_application_row(fetch_or_404(conn, application_id))


@app.delete("/applications/{application_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["applications"])
def delete_application(application_id: ApplicationId):
    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        # Delete contacts explicitly as well as relying on ON DELETE CASCADE.
        conn.execute("DELETE FROM contacts WHERE application_id = ?", (application_id,))
        conn.execute("DELETE FROM applications WHERE id = ?", (application_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get(
    "/applications/{application_id}/history",
    response_model=list[StatusHistoryEvent],
    tags=["applications"],
)
def get_application_history(application_id: ApplicationId):
    """Return recorded status changes in order, oldest to newest."""
    with get_connection() as conn:
        fetch_or_404(conn, application_id)
        rows = conn.execute(
            "SELECT id, application_id, previous_status, status, changed_at "
            "FROM application_status_history WHERE application_id = ? ORDER BY id",
            (application_id,),
        ).fetchall()

    events = []
    for row in rows:
        try:
            if row["previous_status"] is not None:
                Status(row["previous_status"])
            Status(row["status"])
        except ValueError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Invalid stored status history for application {application_id}",
            ) from exc
        if not isinstance(row["changed_at"], str) or not row["changed_at"].strip():
            raise HTTPException(
                status_code=500,
                detail=f"Invalid stored status history for application {application_id}",
            )
        events.append(row_to_dict(row))
    return events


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
