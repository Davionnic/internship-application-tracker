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

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API docs.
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
  database.py   # SQLite connection and table creation
  schemas.py    # Pydantic request/response models and statuses
  main.py       # FastAPI routes
tests/
  test_api.py
```
