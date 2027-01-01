# Internship Application Tracker

A small API for keeping track of internship applications: which company and role
I applied to, the job link, when I applied, where the application stands, and notes.

**Stack:** Python, FastAPI, SQLite, pytest, Docker

## Day 1: project setup and CRUD

- Set up the project (FastAPI app, SQLite database, requirements, `.gitignore`).
- Created the `applications` table with `company`, `role`, `link`, `date_applied`,
  `status` and `notes` (plus `id`, `created_at` and `updated_at`).
- Added endpoints to add, list, view, update and delete applications.
- Added filtering by status.

### Endpoints

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/` | Health check |
| POST | `/applications` | Add an application (status defaults to `applied`) |
| GET | `/applications` | List all applications |
| GET | `/applications?status=interview` | List applications with that status |
| GET | `/applications/{id}` | Get one application (404 if missing) |
| PATCH | `/applications/{id}` | Update any fields of an application |
| DELETE | `/applications/{id}` | Delete an application (204, 404 if missing) |

Allowed statuses: `applied`, `assessment`, `interview`, `offer`, `rejected`, `withdrawn`.

## Day 2: deadlines, follow-ups, recruiter contacts and dashboard

- Added `deadline` and `follow_up_date` (ISO dates, `YYYY-MM-DD`) to applications.
  They can be set when adding an application, changed with `PATCH`, and are
  returned by the list and view endpoints. Sending `null` clears a date.
- Databases created on Day 1 are migrated automatically on startup: missing
  columns are added with `ALTER TABLE`, and the new `contacts` table is created,
  so an existing `tracker.db` keeps its rows.
- Added `GET /applications/due?days=7`, which lists deadlines and follow-ups that
  are overdue or due within the next `days` days (default 7, today included).
  Applications that are `offer`, `rejected` or `withdrawn` are left out.
- Added recruiter contacts linked to an application (`name`, `email`, `phone`,
  `linkedin`, `notes`) with add, list, view, update and delete endpoints.
  Deleting an application also deletes its contacts.
- Added a dashboard page at `/dashboard` that shows the number of applications
  per status, overdue and due-soon items, and a table of all applications with
  their dates and contact names.

### Endpoints added on Day 2

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/applications/due` | Overdue and due-soon deadlines and follow-ups (next 7 days by default) |
| GET | `/applications/due?days=14` | Same, with a custom look-ahead window (0–365 days) |
| POST | `/applications/{id}/contacts` | Add a recruiter contact to an application (404 if the application is missing) |
| GET | `/applications/{id}/contacts` | List an application's contacts |
| GET | `/contacts/{contact_id}` | Get one contact (404 if missing) |
| PATCH | `/contacts/{contact_id}` | Update any fields of a contact |
| DELETE | `/contacts/{contact_id}` | Delete a contact (204, 404 if missing) |
| GET | `/dashboard` | Dashboard page (HTML) |

`DELETE /applications/{id}` now also removes the contacts linked to that application.

Due list response:

```json
{
  "today": "2026-12-14",
  "days": 7,
  "overdue": [
    {"application_id": 2, "company": "Globex", "role": "Python Intern", "status": "applied",
     "kind": "follow_up", "date": "2026-12-12", "days_left": -2}
  ],
  "due_soon": [
    {"application_id": 1, "company": "Acme", "role": "Backend Intern", "status": "interview",
     "kind": "deadline", "date": "2026-12-17", "days_left": 3}
  ]
}
```

### Example

```bash
curl -X POST http://127.0.0.1:8000/applications \
  -H "Content-Type: application/json" \
  -d '{"company": "Acme", "role": "Backend Intern", "deadline": "2026-12-20", "follow_up_date": "2026-12-18"}'

curl "http://127.0.0.1:8000/applications/due?days=7"

curl -X POST http://127.0.0.1:8000/applications/1/contacts \
  -H "Content-Type: application/json" \
  -d '{"name": "Jane Recruiter", "email": "jane@example.com"}'
```

Then open http://127.0.0.1:8000/dashboard.

## Day 3: pytest coverage, Docker Compose, README diagram and screenshots

- Added shared fixtures in `tests/conftest.py`. Every test runs
  against its own temporary SQLite file (via `TRACKER_DB_PATH`), so the real
  `tracker.db` is never touched.
- Added `tests/test_day3.py` with coverage for cases the earlier tests missed:
  validation errors (empty or too-long fields, bad status, bad dates, due window
  out of range), 404s on every application and contact route, partial `PATCH`,
  clearing optional fields with `null`, contact cascade delete at the database
  level, due-window boundaries (yesterday, today, the last day of the window,
  the day after, `days=0`), closed applications that are reopened, the dashboard
  HTML and OpenAPI schema, and migrating a Day 1 database without losing rows.
- Added a `Dockerfile` (Python 3.12 slim, dependencies installed before the code
  is copied for layer caching, runs as a non-root user, health check on `/`), a
  `.dockerignore`, and a `docker-compose.yml` that serves the app on port 8000
  and keeps `tracker.db` in the named volume `tracker_data`.
- Documented the architecture with a diagram and added screenshots of the
  dashboard and the Swagger UI.

### Architecture

```mermaid
flowchart LR
    B["Browser<br/>/dashboard, /docs"] --> API
    C["curl / HTTP client"] --> API
    subgraph D["Docker container (port 8000)"]
        API["FastAPI routes<br/>applications, due list,<br/>contacts, dashboard"] --> DB[("SQLite<br/>/data/tracker.db")]
    end
    DB --- V[("Named volume<br/>tracker_data")]
```

The dashboard page is plain HTML and JavaScript. It loads its data from the
same JSON endpoints (`/applications`, `/applications/due`,
`/applications/{id}/contacts`) that API clients use.

### Screenshots

Dashboard (`/dashboard`) with sample applications and recruiter contacts:

![Dashboard showing applications by status, overdue and due-soon items, and the applications table](docs/screenshots/dashboard.png)

Swagger UI (`/docs`):

![Swagger UI listing the health, applications and contacts endpoints](docs/screenshots/docs.png)

## Run with Docker Compose

```bash
docker compose up --build
```

Then open http://127.0.0.1:8000/dashboard or http://127.0.0.1:8000/docs.
The database is stored in the `tracker_data` volume, so it survives
`docker compose restart` and `docker compose down`. To delete the data too, run
`docker compose down -v`.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API docs and
http://127.0.0.1:8000/dashboard for the dashboard.
The SQLite file `tracker.db` is created automatically on first start. Set
`TRACKER_DB_PATH` to use a different file.

### Example

```bash
curl -X POST http://127.0.0.1:8000/applications \
  -H "Content-Type: application/json" \
  -d '{"company": "Acme", "role": "Backend Intern", "link": "https://example.com/jobs/1", "date_applied": "2026-12-14"}'

curl "http://127.0.0.1:8000/applications?status=applied"
curl -X PATCH http://127.0.0.1:8000/applications/1 -H "Content-Type: application/json" -d '{"status": "interview"}'
curl -X DELETE http://127.0.0.1:8000/applications/1
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Or run a single day's tests, for example `pytest tests/test_day3.py -v`.
Each test uses a temporary database, so running the tests does not change
`tracker.db`.

## Project layout

```
app/
  __init__.py
  database.py   # SQLite connection, table creation and migrations
  schemas.py    # Pydantic request/response models and statuses
  main.py       # FastAPI routes
  static/
    dashboard.html  # dashboard page served at /dashboard
tests/
  conftest.py   # shared fixtures: temporary database and test client
  test_api.py   # Day 1
  test_day2.py  # Day 2
  test_day3.py  # Day 3
  test_validation_fixes.py       # id range and blank name fixes
  test_nul_validation.py         # NUL character rejection
  test_csv_formula_safety.py     # formula-safe CSV export
  test_date_validation.py        # date fields reject Unix timestamps
  test_database_connections.py   # connections are closed after each request
  test_search_sort_export.py     # search, sorting and CSV export
  test_due_kind_filter.py        # deadline/follow_up filtering on /applications/due
  test_pagination.py             # limit/offset pagination on /applications
  test_stats.py                  # summary metrics on /applications/stats
docs/
  screenshots/  # dashboard and Swagger UI screenshots
Dockerfile          # Python 3.12 slim image, runs as a non-root user
.dockerignore
docker-compose.yml  # app on port 8000, tracker.db in the tracker_data volume
```

## Fixes after the Day 3 build

- Ids outside SQLite's signed 64-bit range (for example
  `/applications/99999999999999999999999`) used to crash with a 500 error.
  They now return 422 on every application and contact route. Missing ids
  inside the range still return 404.
- `company`, `role` and contact `name` now have surrounding whitespace removed,
  and a value made only of whitespace is rejected with 422 instead of being
  stored as a blank name.
- Regression tests for both fixes are in `tests/test_validation_fixes.py`.
- Text containing a NUL character (`\x00`) used to be accepted and stored in
  application and contact fields, and it appeared in the CSV export. Because
  SQLite's `LIKE` stops at the first NUL, the text after it could never be found
  by search. NUL characters are now rejected with 422 in `company`, `role`,
  `notes`, contact `name`, `email`, `phone` and `notes`, and in the search
  query `q`. Newlines and tabs in notes are still allowed. Regression tests are
  in `tests/test_nul_validation.py`.
- Date fields (`date_applied`, `deadline`, `follow_up_date`) used to accept a
  number or a string of digits as a Unix timestamp, so `"deadline": 1734566400`
  was silently stored as `2024-12-19`. Numbers are now rejected with 422; ISO
  date strings such as `"2026-12-19"` and `null` still work. Regression tests
  are in `tests/test_date_validation.py`.

## Search, sorting and CSV export

`GET /applications` accepts optional search and sorting parameters, and the
filtered list can be downloaded as a CSV file for a spreadsheet.

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/applications?q=backend` | Search company, role and notes (case-insensitive for ASCII letters) |
| GET | `/applications?q=backend&status=applied` | Combine search with the status filter |
| GET | `/applications?sort=deadline` | Sort by `id` (default), `company`, `role`, `status`, `date_applied`, `deadline`, `follow_up_date` or `updated_at` |
| GET | `/applications?sort=company&order=desc` | Sort descending (`order` is `asc` by default) |
| GET | `/applications?limit=20&offset=0` | Paginate results (`limit` 1–500, `offset` >= 0) |
| GET | `/applications/due?days=7&kind=deadline` | Filter due reminders to `deadline` or `follow_up` |
| GET | `/applications/stats` | Summarize totals per status, response/offer rates, date range and due reminders |
| GET | `/applications/export.csv` | Download applications as `applications.csv` |

- In a search, `%` and `_` are matched literally, so `q=50%` only finds text
  that contains `50%`.
- Search ignores case for ASCII letters only (SQLite's default `LIKE`), so
  `q=globex` finds `Globex`, but `q=ñoño` does not find `Ñoño`.
- When sorting by a date column, applications without that date are listed
  last in both directions. Ties are broken by id.
- An unknown `sort` or `order` value returns 422.
- The CSV export takes the same `status`, `q`, `sort` and `order` parameters
  as the list. It starts with a UTF-8 byte order mark so Excel shows accented
  names correctly, and values with commas, quotes or line breaks are quoted.
- Text cells that start with `=`, `+`, `-`, `@`, a tab, a carriage return, a
  newline, or leading spaces followed by `=`, `+`, `-` or `@` are prefixed with
  an apostrophe (`'`) in the CSV, so spreadsheet apps show them as text instead
  of running them as formulas. Tests for this are in
  `tests/test_csv_formula_safety.py`.

Example:

```bash
curl -OJ "http://localhost:8000/applications/export.csv?status=interview&sort=deadline"
```

Tests for these features are in `tests/test_search_sort_export.py`.

## Application status history

Open **Status history** under an application's badge in the dashboard to review
when it was created and when its status changed. The same timeline is available
to API clients:

```bash
curl http://127.0.0.1:8000/applications/1/history
```

Each event includes `id`, `application_id`, `previous_status`, `status`, and
`changed_at` (UTC). Events are ordered chronologically by insertion ID, so
rapid changes in the same second stay in order. A new application starts with
a creation event (previous status is null); changing notes or submitting the
same status does not add an event. Missing applications return 404, and deleting
an application removes its history.

Existing databases gain the history table and recording triggers on startup
without changing application rows or guessing old transitions. For applications
created before the upgrade, the history is initially empty and starts with the
next genuine status change. The current status remains visible above the
timeline. No existing application or summary response fields change.

The history and application update are written in the same SQLite transaction
so a rejected update cannot leave a misleading history entry. Tests cover
creation, repeated status updates, migration, rollback and deletion.

To test opening, retrying, and closing the history UI without external packages,
run `node --test tests/test_dashboard_history.js` (requires Node.js 18+).

## Calendar reminder export

The dashboard links **Download next 7 days (.ics)** and **Download next 30
days (.ics)** export active deadlines and follow-up dates as all-day reminders
for calendar apps that import iCalendar files. Closed applications (offer,
rejected, withdrawn) are excluded, just as in the dashboard. By default, only
today and future reminders within the selected inclusive horizon are exported.

Use `days` (0–365), `kind` (`deadline` or `follow_up`), and `include_overdue`
(default false) to choose the reminder snapshot. For example:

```bash
curl -OJ "http://localhost:8000/applications/due.ics?days=30&kind=deadline"
curl -OJ "http://localhost:8000/applications/due.ics?days=7&include_overdue=true"
```

Each event includes the company, role, reminder type, date and current status.
Events are all-day and marked free, with no invitations or automatic alerts.
Job URLs, notes and recruiter contacts are not exported. This is a local file
download, not a calendar subscription or a live sync; importing a new snapshot
can create duplicates, so use a separate calendar if you need to replace it.
