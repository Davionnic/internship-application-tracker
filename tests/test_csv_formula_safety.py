"""Tests: the CSV export does not hand formulas to spreadsheet apps.

A cell that starts with =, +, -, @, a tab or a carriage return is treated as a
formula by Excel, LibreOffice and Google Sheets. Such text cells are now
prefixed with an apostrophe so they are shown as plain text.
"""
import csv
import io

import pytest


def export_rows(client):
    text = client.get("/applications/export.csv").text.lstrip("\ufeff")
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize(
    "notes",
    ['=HYPERLINK("http://example.com","click")', "+1+1", "-2+3", "@SUM(A1:A2)"],
)
def test_formula_like_notes_are_prefixed(client, add_application, notes):
    add_application(notes=notes)
    assert export_rows(client)[0]["notes"] == "'" + notes


def test_formula_like_company_starting_after_spaces_is_prefixed(client, add_application):
    # company is trimmed, so "  =1+1" is stored as "=1+1".
    add_application(company="  =1+1")
    assert export_rows(client)[0]["company"] == "'=1+1"


def test_notes_starting_with_tab_or_carriage_return_are_prefixed(client, add_application):
    add_application(company="Tab", notes="\t=1+1")
    add_application(company="CR", notes="\r=1+1")
    add_application(company="LF", notes="\n=1+1")
    add_application(company="VT", notes="\x0b=1+1")
    add_application(company="FF", notes="\x0c=1+1")
    add_application(company="SpacedFormula", notes="  =HYPERLINK(\"http://example.com\")")
    rows = {row["company"]: row["notes"] for row in export_rows(client)}
    assert rows["Tab"] == "'\t=1+1"
    assert rows["CR"] == "'\r=1+1"
    assert rows["LF"] == "'\n=1+1"
    assert rows["VT"] == "'\x0b=1+1"
    assert rows["FF"] == "'\x0c=1+1"
    assert rows["SpacedFormula"] == "'  =HYPERLINK(\"http://example.com\")"


def test_ordinary_text_and_dates_are_unchanged(client, add_application):
    add_application(company="Acme", role="Backend Intern", notes="Referred by a friend",
                    date_applied="2026-12-01", deadline="2026-12-20")
    row = export_rows(client)[0]
    assert row["company"] == "Acme"
    assert row["notes"] == "Referred by a friend"
    assert row["date_applied"] == "2026-12-01"
    assert row["deadline"] == "2026-12-20"
    assert row["id"] == "1"


def test_formula_character_inside_text_is_not_changed(client, add_application):
    add_application(notes="score = 5, a-b")
    assert export_rows(client)[0]["notes"] == "score = 5, a-b"


@pytest.mark.parametrize("notes", ["\x01=1+1", "\ufeff=CMD()", "\u200b+SUM(A1:A2)"])
def test_formula_after_invisible_or_control_prefix_is_prefixed(client, add_application, notes):
    add_application(notes=notes)
    assert export_rows(client)[0]["notes"] == "'" + notes
