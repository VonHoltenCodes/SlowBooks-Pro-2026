"""An account's drill-down shows each line's own memo, as QuickBooks does
("Fund quarterly tax" rather than "Expense: Harbor Supply"), on the screen,
in Save PDF and in Save CSV (#1274). A memo that only repeats the payee or
the description is not shown twice, and a register entry reads as before."""

import csv
import io
from pathlib import Path

import pytest

from app.services.bank_register import _own_memo

ROOT = Path(__file__).resolve().parents[1]
PERIOD = {"start_date": "2026-10-01", "end_date": "2026-10-31"}


@pytest.fixture(name="pdf_sections")
def pdf_sections_fixture(monkeypatch):
    """The sections the PDF route hands the renderer, read without a PDF
    engine (as tests/test_cash_basis_reports.py does)."""
    seen = []

    def fake(sections, settings, landscape=False):
        seen.extend(sections)
        return b"%PDF-1.4 test"

    monkeypatch.setattr("app.services.pdf_service.generate_report_pdf", fake)
    return seen


def _vendor(client, name="Harbor Supply"):
    r = client.post("/api/vendors", json={"name": name})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _expense(client, seed_accounts, vendor, memo, amount=900.0):
    r = client.post(
        "/api/expenses",
        json={
            "date": "2026-10-30",
            "vendor_id": vendor,
            "paid_from_account_id": seed_accounts["1000"].id,
            "amount": amount,
            "lines": [
                {
                    "account_id": seed_accounts["6400"].id,
                    "amount": amount,
                    "description": memo,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text


def _drill(client, account, suffix=""):
    r = client.get(
        f"/api/reports/account-transactions{suffix}",
        params={"account_id": account.id, **PERIOD},
    )
    assert r.status_code == 200, r.text
    return r


def _shown(e):
    """What the drill-down's Memo column shows (reports.js)."""
    return e["memo"] or e["description"]


def test_the_line_memo_is_sent_and_shown(client, seed_accounts):
    _expense(client, seed_accounts, _vendor(client), "Fund quarterly tax")
    (e,) = _drill(client, seed_accounts["6400"]).json()["entries"]
    assert e["memo"] == "Fund quarterly tax"
    assert e["description"] != "Fund quarterly tax"  # the transaction's
    # the bank line has no memo of its own: the description stands in
    (bank,) = _drill(client, seed_accounts["1000"]).json()["entries"]
    assert bank["memo"] == ""
    assert _shown(bank) == bank["description"]
    js = (ROOT / "app/static/js/reports.js").read_text(encoding="utf-8")
    assert "escapeHtml(e.memo || e.description || '')" in js
    assert '<th scope="col">Ref</th><th scope="col">Memo</th>' in js


def test_save_csv_heads_the_column_memo_and_shows_it(client, seed_accounts):
    _expense(client, seed_accounts, _vendor(client), "Fund quarterly tax")
    rows = list(
        csv.reader(io.StringIO(_drill(client, seed_accounts["6400"], "/csv").text))
    )
    header = next(r for r in rows if r and r[0] == "Date")
    assert header[:5] == ["Date", "Payee", "Reference", "Memo", "Source"]
    assert "Description" not in header
    (line,) = [r for r in rows if r and r[0] == "2026-10-30"]
    assert line[header.index("Memo")] == "Fund quarterly tax"


def test_save_pdf_shows_the_memo(client, seed_accounts, pdf_sections):
    _expense(client, seed_accounts, _vendor(client), "Fund quarterly tax")
    r = _drill(client, seed_accounts["6400"], "/pdf")
    assert r.headers["content-type"] == "application/pdf"
    (section,) = pdf_sections
    assert section["columns"][2] == "Memo"
    (row,) = [x for x in section["rows"] if x["cells"][0] == "2026-10-30"]
    assert row["cells"][1] == "Harbor Supply"
    assert row["cells"][2] == "Fund quarterly tax"


@pytest.mark.parametrize(
    "memo",
    [
        "Harbor Supply",  # the payee
        "  harbor SUPPLY ",  # the payee, other case and spaces
        "   ",  # blank
    ],
)
def test_a_memo_that_says_nothing_new_is_not_shown_twice(client, seed_accounts, memo):
    _expense(client, seed_accounts, _vendor(client), memo)
    (e,) = _drill(client, seed_accounts["6400"]).json()["entries"]
    assert e["memo"] == ""
    assert _shown(e) == e["description"] and e["description"].strip()


@pytest.mark.parametrize(
    "memo, payee, description, expected",
    [
        ("   ", "Harbor Supply", "Expense: Harbor Supply", ""),  # blank
        (None, "Harbor Supply", "Expense: Harbor Supply", ""),  # none
        ("  harbor SUPPLY ", "Harbor Supply", "x", ""),  # the payee, padded
        (" expense: HARBOR supply", "", " Expense: Harbor Supply ", ""),
        (" Fund quarterly tax ", "Harbor Supply", None, "Fund quarterly tax"),
        (" Fund ", "", None, "Fund"),  # no payee, no description
    ],
)
def test_the_memo_rule_trims_and_ignores_case(memo, payee, description, expected):
    """The rule itself, on text that was not trimmed when it was saved (an
    import or an older row): the API trims a line's description first, so
    the cases above it cannot reach the trimming."""
    assert _own_memo(memo, payee, description) == expected


def test_a_memo_that_repeats_the_description_is_not_shown_twice(client, seed_accounts):
    v = _vendor(client)
    _expense(client, seed_accounts, v, "Fund quarterly tax")
    (first,) = _drill(client, seed_accounts["6400"]).json()["entries"]
    description = first["description"]  # the transaction's, same vendor
    _expense(client, seed_accounts, v, f" {description.upper()} ", 20.0)
    got = _drill(client, seed_accounts["6400"]).json()["entries"]
    assert [x["description"] for x in got] == [description, description]
    assert [x["memo"] for x in got] == ["Fund quarterly tax", ""]


@pytest.mark.parametrize(
    "description",
    ["Shop rent", "harbor supply", None],
)
def test_a_register_entry_reads_as_before(client, seed_accounts, description):
    body = {
        "account_id": seed_accounts["1000"].id,
        "date": "2026-10-12",
        "amount": "-120.00",
        "category_account_id": seed_accounts["6400"].id,
        "payee": "Harbor Supply",
    }
    if description is not None:
        body["description"] = description
    r = client.post("/api/banking/transactions", json=body)
    assert r.status_code == 201, r.text
    for account in (seed_accounts["1000"], seed_accounts["6400"]):
        (e,) = _drill(client, account).json()["entries"]
        assert e["source_type"] == "bank_entry"
        # the column shows what it showed before the Memo column
        assert _shown(e) == e["description"]
