# Internship Application Tracker

A small API for keeping track of internship applications: which company and role
I applied to, the job link, when I applied, where the application stands, and notes.

**Stack:** Python, FastAPI, SQLite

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
  test_api.py   # Day 1
  test_day2.py  # Day 2
```
