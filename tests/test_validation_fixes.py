"""Regression tests for validation gaps found after the Day 3 build.

1. An id outside SQLite's signed 64-bit INTEGER range crashed with a 500
   (OverflowError). It is now rejected with 422.
2. company, role and contact name accepted values made only of whitespace,
   which were stored as blank names. They are now trimmed and blanks rejected.
"""
import pytest

TOO_BIG = str(2**63)          # one past SQLite's largest INTEGER
TOO_SMALL = str(-(2**63) - 1)  # one past SQLite's smallest INTEGER
MAX_ID = str(2**63 - 1)


@pytest.mark.parametrize(
    "method,template",
    [
        ("GET", "/applications/{id}"),
        ("PATCH", "/applications/{id}"),
        ("DELETE", "/applications/{id}"),
        ("GET", "/applications/{id}/contacts"),
        ("POST", "/applications/{id}/contacts"),
        ("GET", "/contacts/{id}"),
        ("PATCH", "/contacts/{id}"),
        ("DELETE", "/contacts/{id}"),
    ],
)
@pytest.mark.parametrize("bad_id", [TOO_BIG, TOO_SMALL, "99999999999999999999999"])
def test_id_outside_sqlite_range_returns_422(client, method, template, bad_id):
    body = {"name": "Someone"} if method in ("PATCH", "POST") else None
    r = client.request(method, template.format(id=bad_id), json=body)
    assert r.status_code == 422, r.text


def test_largest_sqlite_id_is_still_a_normal_404(client):
    assert client.get(f"/applications/{MAX_ID}").status_code == 404
    assert client.get(f"/contacts/{MAX_ID}").status_code == 404


def test_zero_and_small_negative_ids_still_return_404(client):
    assert client.get("/applications/0").status_code == 404
    assert client.get("/applications/-5").status_code == 404


@pytest.mark.parametrize("blank", ["   ", "\t", "\n", " \t\n "])
def test_create_rejects_blank_company_or_role(client, blank):
    assert client.post("/applications", json={"company": blank, "role": "Intern"}).status_code == 422
    assert client.post("/applications", json={"company": "Acme", "role": blank}).status_code == 422


def test_create_trims_company_and_role(client):
    r = client.post("/applications", json={"company": "  Acme  ", "role": " Backend Intern\n"})
    assert r.status_code == 201, r.text
    assert r.json()["company"] == "Acme"
    assert r.json()["role"] == "Backend Intern"


def test_update_trims_and_rejects_blank_company_or_role(client, add_application):
    app_id = add_application()["id"]
    r = client.patch(f"/applications/{app_id}", json={"company": "  Globex "})
    assert r.status_code == 200
    assert r.json()["company"] == "Globex"
    assert client.patch(f"/applications/{app_id}", json={"company": "   "}).status_code == 422
    assert client.patch(f"/applications/{app_id}", json={"role": "\t"}).status_code == 422
    assert client.get(f"/applications/{app_id}").json()["company"] == "Globex"


def test_contact_name_is_trimmed_and_blank_rejected(client, add_application):
    app_id = add_application()["id"]
    url = f"/applications/{app_id}/contacts"
    assert client.post(url, json={"name": "   "}).status_code == 422
    r = client.post(url, json={"name": "  Jane Recruiter "})
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "Jane Recruiter"
    contact_url = f"/contacts/{r.json()['id']}"
    assert client.patch(contact_url, json={"name": "  "}).status_code == 422
    r = client.patch(contact_url, json={"name": " Jane R. "})
    assert r.status_code == 200
    assert r.json()["name"] == "Jane R."


@pytest.mark.parametrize("bad_email", ["a\x07@example.com", "a@exa\x1fmple.com", "a@example.com\x7f"])
def test_contact_email_rejects_control_characters(client, add_application, bad_email):
    app_id = add_application()["id"]
    url = f"/applications/{app_id}/contacts"
    r = client.post(url, json={"name": "Jane", "email": bad_email})
    assert r.status_code == 422, r.text


@pytest.mark.parametrize(
    "bad_email",
    [
        "a@b.com;evil",
        "a@b.com/path",
        "a@bad_domain.com",
        "a@b.123",
        "a@" + "x" * 64 + ".com",
        "a@b.com\x80",
        "a<b@example.com",
        "a;b@example.com",
        "a,b@example.com",
        "a" * 64 + "@" + ".".join(["b" * 63] * 3) + ".com",
    ],
)
def test_contact_email_rejects_invalid_domains_and_c1_controls(client, add_application, bad_email):
    app_id = add_application()["id"]
    url = f"/applications/{app_id}/contacts"
    r = client.post(url, json={"name": "Jane", "email": bad_email})
    assert r.status_code == 422, r.text


@pytest.mark.parametrize("bad_text", ["Acme\x07", "Acme\r\nEvil", "Acme\x7f"])
def test_required_text_and_phone_reject_control_characters(client, add_application, bad_text):
    assert client.post("/applications", json={"company": bad_text, "role": "Intern"}).status_code == 422
    assert client.post("/applications", json={"company": "Acme", "role": bad_text}).status_code == 422
    app_id = add_application()["id"]
    url = f"/applications/{app_id}/contacts"
    assert client.post(url, json={"name": bad_text}).status_code == 422
    assert client.post(url, json={"name": "Jane", "phone": bad_text}).status_code == 422


def test_required_text_and_phone_reject_c1_controls_and_blank_phone(client, add_application):
    assert client.post("/applications", json={"company": "Acme\x80", "role": "Intern"}).status_code == 422
    app_id = add_application()["id"]
    url = f"/applications/{app_id}/contacts"
    assert client.post(url, json={"name": "Jane", "phone": "   "}).status_code == 422
    assert client.post(url, json={"name": "Jane", "phone": "123\x80"}).status_code == 422
    ok = client.post(url, json={"name": "Jane", "phone": "  555-0100  "})
    assert ok.status_code == 201, ok.text
    assert ok.json()["phone"] == "555-0100"
