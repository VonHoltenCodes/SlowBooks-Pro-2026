"""#1860: CSV Import/Export accepts Excel (.xlsx), tab-delimited (.tsv), and
semicolon-delimited files (with BOM and ``sep=`` support), refuses ambiguous
header delimiters instead of guessing, reads only the first sheet's values
(never raw formulas), preserves upload limits, and serves ``.xlsx`` templates
built with ``openpyxl`` while leaving the page name unchanged.
"""

import io
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pytest

import app.routes.csv as csv_routes

ROOT = Path(__file__).resolve().parents[1]


def _xlsx_bytes(sheets: list[tuple[str, list[list]]]) -> bytes:
    wb = openpyxl.Workbook()
    first = True
    for title, rows in sheets:
        if first:
            ws = wb.active
            ws.title = title
            first = False
        else:
            ws = wb.create_sheet(title=title)
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                ws.cell(row=r_idx, column=c_idx, value=val)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


@pytest.mark.parametrize(
    "entity,expected_filename",
    [
        ("customers", "customers-template.xlsx"),
        ("vendors", "vendors-template.xlsx"),
        ("items", "items-template.xlsx"),
        ("accounts", "chart-of-accounts-template.xlsx"),
        ("invoices", "invoices-template.xlsx"),
    ],
)
def test_xlsx_templates_download_and_round_trip_import(
    client, seed_accounts, entity, expected_filename
):
    r = client.get(f"/api/csv/templates/{entity}.xlsx")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert expected_filename in r.headers["content-disposition"]
    assert r.headers["content-disposition"].startswith("attachment;")

    desktop_r = client.get(
        f"/api/csv/templates/{entity}.xlsx",
        headers={"X-Slowbooks-Desktop": "1"},
    )
    assert desktop_r.status_code == 200
    assert desktop_r.headers["content-disposition"].startswith("inline;")

    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)
    assert len(wb.worksheets) == 1
    assert wb.worksheets[0].freeze_panes == "A2"
    wb.close()

    if entity == "invoices":
        for name in ("Ines Halvorsen", "Orchard Lane Apartments"):
            client.post("/api/customers", json={"name": name})
        for name, code in (("Design Hour", "DES-HR"), ("Installation Labor", None)):
            body = {"name": name, "item_type": "service", "rate": 50}
            client.post("/api/items", json={**body, **({"code": code} if code else {})})

    query = "?dry_run=true" if entity in ("accounts", "invoices") else ""
    up = client.post(
        f"/api/csv/import/{entity}{query}",
        files={
            "file": (
                expected_filename,
                io.BytesIO(r.content),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up.status_code == 200, up.text
    body = up.json()
    assert body["errors"] == [], body


def test_unknown_xlsx_template_returns_404(client):
    r = client.get("/api/csv/templates/not-an-entity.xlsx")
    assert r.status_code == 404


def test_xlsx_reads_first_sheet_values_only_no_formulas_and_trims_trailing_blanks(
    client, seed_accounts
):
    payload = _xlsx_bytes(
        [
            (
                "Items",
                [
                    ["Name", "Code", "Type", "Description", "Rate", "Cost"],
                    ["Brass Hinge", "BH-1", "product", "Solid brass, pair", 14.5, 6.25],
                    # Formula cell with no cached value: must read as blank, never "=10+5"
                    [
                        "Formula Rate Item",
                        "FR-1",
                        "service",
                        "Formula cell",
                        "=10+5",
                        0,
                    ],
                    [None, None, None, None, None, None],
                    [None, None, None, None, None, None],
                ],
            ),
            (
                "Ignored Second Sheet",
                [
                    ["Name", "Code", "Type", "Rate"],
                    ["Should Not Import", "NOPE", "service", 999],
                ],
            ),
        ]
    )
    r = client.post(
        "/api/csv/import/items",
        files={"file": ("items.xlsx", io.BytesIO(payload))},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out == {"created": 2, "skipped": 0, "errors": []}
    by_name = {i["name"]: i for i in client.get("/api/items").json()}
    assert "Should Not Import" not in by_name
    assert by_name["Brass Hinge"]["rate"] == "14.50"
    assert by_name["Brass Hinge"]["cost"] == "6.25"
    # Formula expression "=10+5" was NOT passed through (would fail as not a number);
    # data_only=True read None -> blank -> default 0.00.
    assert by_name["Formula Rate Item"]["rate"] == "0.00"


def test_xlsx_dates_booleans_and_invoices_import_cleanly(client, seed_accounts):
    client.post("/api/customers", json={"name": "Harbor Bakery"})
    payload = _xlsx_bytes(
        [
            (
                "Invoices",
                [
                    [
                        "invoice_number",
                        "date",
                        "due_date",
                        "customer",
                        "description",
                        "quantity",
                        "rate",
                        "taxable",
                    ],
                    [
                        "X-901",
                        date(2026, 11, 4),
                        datetime(2026, 11, 19, 0, 0),
                        "Harbor Bakery",
                        "Custom shelving, oak",
                        2.0,
                        125.5,
                        False,
                    ],
                ],
            )
        ]
    )
    r = client.post(
        "/api/csv/import/invoices?dry_run=false",
        files={"file": ("invoices.xlsx", io.BytesIO(payload))},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["errors"] == [], body
    assert body["posted"] is True and body["invoices"] == 1


def test_corrupt_xlsx_and_legacy_xls_are_refused_with_400(client):
    bad_xlsx = client.post(
        "/api/csv/import/customers",
        files={"file": ("customers.xlsx", io.BytesIO(b"not a zip archive"))},
    )
    assert bad_xlsx.status_code == 400
    assert ".xlsx" in bad_xlsx.json()["detail"]

    legacy_xls = client.post(
        "/api/csv/import/customers",
        files={
            "file": (
                "customers.xls",
                io.BytesIO(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1legacy"),
            )
        },
    )
    assert legacy_xls.status_code == 400
    assert ".xls" in legacy_xls.json()["detail"]


def test_tsv_semicolon_bom_and_sep_directive_import_cleanly(client, seed_accounts):
    # Tab-delimited (.tsv) with commas inside unquoted fields
    tsv = "Name\tAddress\tCity\tState\tZIP\nLakeview Hardware\t100 Oak St, Suite 4\tChicago\tIL\t02138\n"
    r_tsv = client.post(
        "/api/csv/import/customers",
        files={"file": ("customers.tsv", io.BytesIO(tsv.encode("utf-8")))},
    )
    assert r_tsv.status_code == 200 and r_tsv.json() == {
        "created": 1,
        "skipped": 0,
        "errors": [],
    }
    cust = client.get("/api/customers").json()[0]
    assert cust["bill_address1"] == "100 Oak St, Suite 4"
    assert cust["bill_zip"] == "02138"

    # Semicolon-delimited with UTF-8 BOM and quoted heading containing a comma
    semi_bom = '\ufeffName;"Sales Description, Notes";Rate;Cost\nCopper Pipe;"1/2 inch, 10ft";24.75;11.00\n'
    r_semi = client.post(
        "/api/csv/import/items",
        files={"file": ("items.csv", io.BytesIO(semi_bom.encode("utf-8")))},
    )
    assert r_semi.status_code == 200 and r_semi.json() == {
        "created": 1,
        "skipped": 0,
        "errors": [],
    }

    # Excel sep=; preamble on vendors
    sep_semi = (
        "sep=;\r\nName;Email;Phone\r\nNorth Star Freight;ap@example.com;555-0199\r\n"
    )
    r_sep = client.post(
        "/api/csv/import/vendors",
        files={"file": ("vendors.csv", io.BytesIO(sep_semi.encode("utf-8")))},
    )
    assert r_sep.status_code == 200 and r_sep.json() == {
        "created": 1,
        "skipped": 0,
        "errors": [],
    }

    # Excel sep=\t preamble on chart of accounts
    sep_tab = "sep=\t\nNumber\tName\tType\n6450\tPackaging Supplies\texpense\n"
    r_acct = client.post(
        "/api/csv/import/accounts?dry_run=true",
        files={"file": ("accounts.txt", io.BytesIO(sep_tab.encode("utf-8")))},
    )
    assert r_acct.status_code == 200 and r_acct.json()["errors"] == []


def test_hledger_accounts_with_semicolon_type_tags_still_parse_as_hledger(
    client, seed_accounts
):
    hledger_text = (
        "; exported from hledger\n"
        "assets:bank:petty cash    ; type: C\n"
        "expenses:postage          ; type: X\n"
    )
    r = client.post(
        "/api/csv/import/accounts?dry_run=true",
        files={"file": ("accounts.txt", io.BytesIO(hledger_text.encode("utf-8")))},
    )
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["format"] == "hledger"
    assert plan["errors"] == []


@pytest.mark.parametrize(
    "bad_text",
    [
        "Name,Email;Phone\nAlice,a@example.com;555-0100\n",
        "Name\tRate,Cost\nWidget\t10,5\n",
        "Name|Email|Phone\nAlice|a@example.com|555-0100\n",
        "Name   Email   Phone\nAlice   a@example.com   555-0100\n",
        "Customer List\nName;Email\nAlice;a@example.com\n",
        "sep=|\nName|Email\nAlice|a@example.com\n",
    ],
)
def test_ambiguous_or_unknown_header_delimiter_is_refused_instead_of_guessed(
    client, bad_text
):
    r = client.post(
        "/api/csv/import/customers",
        files={"file": ("customers.csv", io.BytesIO(bad_text.encode("utf-8")))},
    )
    assert r.status_code == 400, r.text
    assert "delimiter" in r.json()["detail"].lower()


def test_xlsx_expansion_honors_upload_size_limit(client, monkeypatch):
    monkeypatch.setattr(csv_routes, "MAX_IMPORT_BYTES", 200)
    rows = [["Name", "Description"]] + [[f"Customer {i}", "A" * 60] for i in range(10)]
    payload = _xlsx_bytes([("Customers", rows)])
    r = client.post(
        "/api/csv/import/customers",
        files={"file": ("customers.xlsx", io.BytesIO(payload))},
    )
    assert r.status_code == 413


def test_page_keeps_its_name_and_wires_xlsx_accept_and_templates():
    js = (ROOT / "app" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "<h2>CSV Import / Export</h2>" in js
    assert 'accept=".csv,.tsv,.txt,.xlsx"' in js
    assert 'href="/api/csv/templates/${entity}.xlsx" download' in js
