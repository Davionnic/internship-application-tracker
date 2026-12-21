"""Tests for limit and offset pagination on GET /applications."""
import pytest


def test_limit_and_offset_slice_sorted_results(client, add_application):
    for name in ("Alpha", "Beta", "Gamma", "Delta", "Epsilon"):
        add_application(company=name, role="Intern")

    page1 = client.get("/applications?sort=company&limit=2&offset=0").json()
    page2 = client.get("/applications?sort=company&limit=2&offset=2").json()
    page3 = client.get("/applications?sort=company&limit=2&offset=4").json()

    assert [r["company"] for r in page1] == ["Alpha", "Beta"]
    assert [r["company"] for r in page2] == ["Delta", "Epsilon"]
    assert [r["company"] for r in page3] == ["Gamma"]


def test_offset_without_limit_skips_leading_rows(client, add_application):
    for name in ("First", "Second", "Third"):
        add_application(company=name, role="Intern")

    rows = client.get("/applications?offset=1").json()
    assert [r["company"] for r in rows] == ["Second", "Third"]


@pytest.mark.parametrize("query", ["limit=0", "limit=-1", "limit=501", "offset=-1", f"offset={2**63}"])
def test_invalid_pagination_returns_422(client, query):
    assert client.get(f"/applications?{query}").status_code == 422
