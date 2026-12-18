"""Tests for search, sorting and CSV export on GET /applications.

- q: case-insensitive search in company, role and notes, combined with status.
- sort / order: sort by a known column, rows with no value last.
- GET /applications/export.csv: download the same filtered list as CSV.
"""
import csv
import io

import pytest


def companies(response):
    assert response.status_code == 200, response.text
    return [a["company"] for a in response.json()]


@pytest.fixture()
def sample(add_application):
    add_application(company="Acme", role="Backend Intern", notes="Referred by a friend",
                    status="interview", deadline="2026-12-20", date_applied="2026-12-01")
    add_application(company="Globex", role="Data Engineering Intern", notes="50% remote",
                    status="applied", deadline="2026-12-10", date_applied="2026-12-03")
    add_application(company="Initech", role="Python Backend Intern", notes=None,
                    status="applied", date_applied="2026-12-02")
    add_application(company="Umbrella", role="QA Intern", notes="Uses snake_case in tests",
                    status="rejected")


def test_default_list_is_unchanged(client, sample):
    assert companies(client.get("/applications")) == ["Acme", "Globex", "Initech", "Umbrella"]


def test_search_matches_company_case_insensitively(client, sample):
    assert companies(client.get("/applications", params={"q": "GLOBEX"})) == ["Globex"]


def test_search_matches_role_and_notes(client, sample):
    assert companies(client.get("/applications", params={"q": "backend"})) == ["Acme", "Initech"]
    assert companies(client.get("/applications", params={"q": "friend"})) == ["Acme"]


def test_search_with_null_notes_does_not_error(client, sample):
    assert companies(client.get("/applications", params={"q": "initech"})) == ["Initech"]


def test_search_combines_with_status(client, sample):
    r = client.get("/applications", params={"q": "backend", "status": "applied"})
    assert companies(r) == ["Initech"]


def test_search_treats_wildcards_literally(client, sample):
    assert companies(client.get("/applications", params={"q": "50%"})) == ["Globex"]
    assert companies(client.get("/applications", params={"q": "e_c"})) == ["Umbrella"]
    # A bare % must not match every row.
    assert companies(client.get("/applications", params={"q": "%"})) == ["Globex"]
    assert companies(client.get("/applications", params={"q": "_"})) == ["Umbrella"]


def test_search_with_backslash_is_literal(client, add_application):
    add_application(company=r"Back\slash Labs")
    add_application(company="Other")
    assert companies(client.get("/applications", params={"q": "\\"})) == [r"Back\slash Labs"]


def test_blank_search_returns_everything(client, sample):
    assert len(companies(client.get("/applications", params={"q": "   "}))) == 4


def test_search_with_no_match_returns_empty_list(client, sample):
    assert companies(client.get("/applications", params={"q": "nobody"})) == []


def test_too_long_search_is_rejected(client):
    assert client.get("/applications", params={"q": "x" * 201}).status_code == 422


def test_sort_by_company_ascending_and_descending(client, sample):
    assert companies(client.get("/applications", params={"sort": "company"})) == [
        "Acme", "Globex", "Initech", "Umbrella"]
    assert companies(client.get("/applications", params={"sort": "company", "order": "desc"})) == [
        "Umbrella", "Initech", "Globex", "Acme"]


def test_sort_by_deadline_puts_missing_deadlines_last(client, sample):
    assert companies(client.get("/applications", params={"sort": "deadline"})) == [
        "Globex", "Acme", "Initech", "Umbrella"]
    assert companies(client.get("/applications", params={"sort": "deadline", "order": "desc"})) == [
        "Acme", "Globex", "Initech", "Umbrella"]


def test_sort_by_date_applied_puts_missing_dates_last(client, sample):
    assert companies(client.get("/applications", params={"sort": "date_applied"})) == [
        "Acme", "Initech", "Globex", "Umbrella"]


def test_sort_by_id_descending(client, sample):
    assert companies(client.get("/applications", params={"order": "desc"})) == [
        "Umbrella", "Initech", "Globex", "Acme"]


def test_sort_works_with_status_filter(client, sample):
    r = client.get("/applications", params={"status": "applied", "sort": "company", "order": "desc"})
    assert companies(r) == ["Initech", "Globex"]


@pytest.mark.parametrize("params", [{"sort": "notes"}, {"sort": "id; DROP TABLE applications"},
                                    {"order": "sideways"}, {"sort": ""}])
def test_unknown_sort_or_order_is_rejected(client, params):
    assert client.get("/applications", params=params).status_code == 422
    assert client.get("/applications/export.csv", params=params).status_code == 422


def read_csv(response):
    assert response.status_code == 200, response.text
    text = response.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline="")))


def test_csv_export_headers_and_download(client, sample):
    r = client.get("/applications/export.csv")
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="applications.csv"'
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows = read_csv(r)
    assert rows[0] == ["id", "company", "role", "status", "date_applied", "deadline",
                       "follow_up_date", "link", "notes", "created_at", "updated_at"]
    assert [row[1] for row in rows[1:]] == ["Acme", "Globex", "Initech", "Umbrella"]


def test_csv_export_uses_same_filters_and_sorting(client, sample):
    rows = read_csv(client.get("/applications/export.csv",
                               params={"status": "applied", "sort": "company", "order": "desc"}))
    assert [row[1] for row in rows[1:]] == ["Initech", "Globex"]
    rows = read_csv(client.get("/applications/export.csv", params={"q": "friend"}))
    assert [row[1] for row in rows[1:]] == ["Acme"]


def test_csv_export_escapes_commas_quotes_and_newlines(client, add_application):
    add_application(company="Comma, Inc", role='The "Best" Intern',
                    notes="line one\nline two")
    rows = read_csv(client.get("/applications/export.csv"))
    assert rows[1][1] == "Comma, Inc"
    assert rows[1][2] == 'The "Best" Intern'
    assert rows[1][8] == "line one\nline two"


def test_csv_export_writes_empty_cells_for_nulls(client, add_application):
    add_application(company="Null Co")
    rows = read_csv(client.get("/applications/export.csv"))
    header, row = rows[0], rows[1]
    assert row[header.index("deadline")] == ""
    assert row[header.index("notes")] == ""


def test_csv_export_with_no_applications_has_only_the_header(client):
    rows = read_csv(client.get("/applications/export.csv"))
    assert len(rows) == 1


def test_export_route_does_not_shadow_get_by_id(client, add_application):
    created = add_application(company="Acme")
    assert client.get(f"/applications/{created['id']}").status_code == 200
