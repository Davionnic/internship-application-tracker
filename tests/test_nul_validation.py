"""Regression tests: text containing a NUL character (\\x00) is rejected.

NUL characters used to be accepted and stored. SQLite's LIKE stops at the first
NUL, so the text after it could never be found by search, and the NUL also
ended up in the CSV export.
"""
import pytest

NUL_NOTE = "before\x00after"


def test_create_rejects_nul_in_notes(client):
    r = client.post("/applications", json={"company": "Acme", "role": "Intern", "notes": NUL_NOTE})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["loc"] == ["body", "notes"]
    assert client.get("/applications").json() == []


@pytest.mark.parametrize("field", ["company", "role"])
def test_create_rejects_nul_in_company_or_role(client, field):
    data = {"company": "Acme", "role": "Intern", field: "Ac\x00me"}
    assert client.post("/applications", json=data).status_code == 422


def test_update_rejects_nul_and_keeps_existing_notes(client, add_application):
    app_id = add_application(notes="clean note")["id"]
    assert client.patch(f"/applications/{app_id}", json={"notes": NUL_NOTE}).status_code == 422
    assert client.patch(f"/applications/{app_id}", json={"company": "A\x00"}).status_code == 422
    assert client.get(f"/applications/{app_id}").json()["notes"] == "clean note"


@pytest.mark.parametrize(
    "field,value",
    [("name", "Jane\x00"), ("email", "jane\x00@example.com"), ("phone", "09\x0017"), ("notes", NUL_NOTE)],
)
def test_contact_create_and_update_reject_nul(client, add_application, field, value):
    app_id = add_application()["id"]
    assert client.post(f"/applications/{app_id}/contacts", json={"name": "Jane", field: value}).status_code == 422
    contact = client.post(f"/applications/{app_id}/contacts", json={"name": "Jane"}).json()
    assert client.patch(f"/contacts/{contact['id']}", json={field: value}).status_code == 422


def test_search_query_with_nul_is_rejected(client):
    assert client.get("/applications", params={"q": NUL_NOTE}).status_code == 422
    assert client.get("/applications/export.csv", params={"q": NUL_NOTE}).status_code == 422


def test_newlines_and_tabs_in_notes_are_still_allowed(client, add_application):
    created = add_application(notes="line 1\nline 2\tindented")
    assert created["notes"] == "line 1\nline 2\tindented"


def test_notes_after_nul_would_have_been_unsearchable(client, add_application):
    """Without a NUL, text anywhere in the notes is found by search."""
    add_application(notes="before after")
    assert len(client.get("/applications", params={"q": "after"}).json()) == 1


def test_application_link_and_contact_linkedin_reject_nul(client, add_application):
    bad_url = "https://example.com/job\x00x"
    assert client.post(
        "/applications", json={"company": "Acme", "role": "Intern", "link": bad_url}
    ).status_code == 422
    app_row = add_application(link="https://example.com/ok")
    assert client.patch(f"/applications/{app_row['id']}", json={"link": bad_url}).status_code == 422
    assert client.get(f"/applications/{app_row['id']}").json()["link"] == "https://example.com/ok"

    assert client.post(
        f"/applications/{app_row['id']}/contacts", json={"name": "Jane", "linkedin": bad_url}
    ).status_code == 422
    contact = client.post(
        f"/applications/{app_row['id']}/contacts", json={"name": "Jane", "linkedin": "https://linkedin.com/in/jane"}
    ).json()
    assert client.patch(f"/contacts/{contact['id']}", json={"linkedin": bad_url}).status_code == 422
    assert client.get(f"/contacts/{contact['id']}").json()["linkedin"] == "https://linkedin.com/in/jane"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://example.com/a\nb",
        "https://example.com/a\rb",
        "https://example.com/a\tb",
        "https://example.com/a b",
    ],
)
def test_urls_reject_whitespace_and_control_characters(client, add_application, bad_url):
    assert client.post(
        "/applications", json={"company": "Acme", "role": "Intern", "link": bad_url}
    ).status_code == 422
    app_row = add_application(link="https://example.com/ok")
    assert client.patch(f"/applications/{app_row['id']}", json={"link": bad_url}).status_code == 422
    assert client.post(
        f"/applications/{app_row['id']}/contacts", json={"name": "Jane", "linkedin": bad_url}
    ).status_code == 422


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://127.0.0.1:0/",
        "https://example.com:0/job",
        "https://example.com/\x80path",
        "http://12345/",
        "http://127.1/",
        "http://1.2.3/",
        "http://0x7f000001/",
        "http://127.0.0.1./",
    ],
)
def test_urls_reject_port_zero_and_c1_control_characters(client, add_application, bad_url):
    assert client.post(
        "/applications", json={"company": "Acme", "role": "Intern", "link": bad_url}
    ).status_code == 422
    app_row = add_application()
    assert client.post(
        f"/applications/{app_row['id']}/contacts", json={"name": "Jane", "linkedin": bad_url}
    ).status_code == 422


@pytest.mark.parametrize(
    "raw_url",
    [
        b"https://example.com/a\x00b",
        bytearray(b"https://example.com:0/job"),
        b"https://example.com/\xc2\x80path",
        b"https://example.com/a b",
    ],
)
def test_safe_http_url_rejects_invalid_bytes_inputs(raw_url):
    from pydantic import TypeAdapter, ValidationError

    from app.schemas import SafeHttpUrl

    adapter = TypeAdapter(SafeHttpUrl)
    with pytest.raises(ValidationError):
        adapter.validate_python(raw_url)


def test_safe_http_url_validates_pydantic_core_url_objects():
    from pydantic import TypeAdapter, ValidationError
    from pydantic_core import Url

    from app.schemas import ApplicationCreate, SafeHttpUrl

    adapter = TypeAdapter(SafeHttpUrl)
    with pytest.raises(ValidationError):
        adapter.validate_python(Url("https://example.com:0/"))
    with pytest.raises(ValidationError):
        ApplicationCreate(company="Acme", role="Intern", link=Url("https://example.com:0/"))
