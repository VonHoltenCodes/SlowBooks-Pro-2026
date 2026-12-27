"""Form 1099-MISC / 1096-MISC for 1099-MISC vendors.

A vendor marked 1099 with type MISC files on the 1099-MISC in the box chosen
on the vendor form (blank defaults to Box 1, Rents), never on the 1099-NEC.
The box sets the reporting threshold for the year, and the same three payment
sources feed it as the NEC: bill payments, register entries and Enter
Expense — card-paid and voided payments out.
"""

import json
import re
import shutil
import subprocess
from decimal import Decimal
from itertools import count
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.form_1099 import MISC_BOXES, compute_1099_misc_data, misc_threshold

ROOT = Path(__file__).resolve().parents[1]
BANK, SAVINGS, CARD = "1000", "1010", "2100"
FAKE_TIN = "12-3456789"
_bill_seq = count(1)


def _vendor(
    client, name, *, is_1099=True, vtype="MISC", box=None, tax_id=FAKE_TIN, w9=False
):
    body = {
        "name": name,
        "is_1099_vendor": is_1099,
        "vendor_1099_type": vtype,
        "tax_id": tax_id,
        "w9_on_file": w9,
    }
    if box is not None:
        body["vendor_1099_misc_box"] = box
    r = client.post("/api/vendors", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _update(client, vendor_id, **changes):
    r = client.put(f"/api/vendors/{vendor_id}", json=changes)
    assert r.status_code == 200, r.text
    return r.json()


def _pay_bill(
    client,
    seed_accounts,
    vendor_id,
    amount,
    year=2026,
    account=None,
    method=None,
    day=1,
):
    bill = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor_id,
            "bill_number": f"MISC-{next(_bill_seq)}",
            "date": f"{year}-05-{day:02d}",
            "lines": [
                {
                    "account_id": seed_accounts["6000"].id,
                    "description": "Rent / services",
                    "quantity": 1,
                    "rate": amount,
                }
            ],
        },
    )
    assert bill.status_code == 201, bill.text
    body = {
        "vendor_id": vendor_id,
        "date": f"{year}-05-{day:02d}",
        "amount": amount,
        "allocations": [{"bill_id": bill.json()["id"], "amount": amount}],
    }
    if account:
        body["pay_from_account_id"] = seed_accounts[account].id
    if method:
        body["method"] = method
    r = client.post("/api/bill-payments", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _spend(
    client, seed_accounts, vendor_id, amount, year=2026, account=BANK, day=1, **more
):
    body = {
        "date": f"{year}-06-{day:02d}",
        "vendor_id": vendor_id,
        "paid_from_account_id": seed_accounts[account].id,
        "amount": amount,
        **more,
    }
    if "lines" not in body:
        body["expense_account_id"] = seed_accounts["6000"].id
    r = client.post("/api/expenses", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _register(client, seed_accounts, vendor_id, amount, year=2026, account=BANK, day=1):
    """A register entry naming the vendor; amount is negative for money out."""
    r = client.post(
        "/api/banking/transactions",
        json={
            "account_id": seed_accounts[account].id,
            "date": f"{year}-09-{day:02d}",
            "amount": amount,
            "category_account_id": seed_accounts["6000"].id,
            "vendor_id": vendor_id,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _misc(client, vendor_id, year=2026):
    data = client.get(f"/api/tax-forms/1099-misc?year={year}").json()
    return next((v for v in data["vendors"] if v["vendor_id"] == vendor_id), None)


def _misc_all(client, year=2026):
    return client.get(f"/api/tax-forms/1099-misc?year={year}").json()


def _summary_row(client, vendor_id, year=2026):
    data = client.get(f"/api/reports/1099-summary?year={year}").json()
    return next((i for i in data["items"] if i["vendor_id"] == vendor_id), None)


def _stub_pdf(monkeypatch):
    from app.services import form_1099

    monkeypatch.setattr(
        form_1099, "render_pdf", lambda html, **kw: b"%PDF-1.7\n" + html.encode()
    )


# ---------------------------------------------------------------------------
# Thresholds: every box, both years, just below and at
# ---------------------------------------------------------------------------

_THRESHOLDS = [
    ("1", "600.00", "2000.00"),
    ("2", "10.00", "10.00"),
    ("3", "600.00", "2000.00"),
    ("5", "600.00", "0.00"),
    ("6", "600.00", "2000.00"),
    ("8", "10.00", "10.00"),
    ("9", "600.00", "2000.00"),
    ("10", "600.00", "600.00"),
    ("11", "600.00", "600.00"),
    ("12", "600.00", "2000.00"),
    ("15", "600.00", "2000.00"),
]


def test_misc_boxes_table_matches_the_irs_years():
    assert sorted(MISC_BOXES) == [
        "1",
        "10",
        "11",
        "12",
        "15",
        "2",
        "3",
        "5",
        "6",
        "8",
        "9",
    ]
    for box, t2025, t2026 in _THRESHOLDS:
        assert MISC_BOXES[box]["threshold_2025"] == Decimal(t2025), box
        assert MISC_BOXES[box]["threshold_2026"] == Decimal(t2026), box
        assert misc_threshold(box, 2025) == Decimal(t2025), box
        assert misc_threshold(box, 2024) == Decimal(t2025), box
        assert misc_threshold(box, 2026) == Decimal(t2026), box
        assert misc_threshold(box, 2027) == Decimal(t2026), box


@pytest.mark.parametrize(
    "box, year, amount, reportable",
    [
        # $600 through 2025, $2,000 from 2026
        ("1", 2025, "599.99", False),
        ("1", 2025, "600.00", True),
        ("1", 2026, "1999.99", False),
        ("1", 2026, "2000.00", True),
        ("3", 2025, "599.99", False),
        ("3", 2025, "600.00", True),
        ("3", 2026, "1999.99", False),
        ("3", 2026, "2000.00", True),
        ("6", 2025, "599.99", False),
        ("6", 2025, "600.00", True),
        ("6", 2026, "1999.99", False),
        ("6", 2026, "2000.00", True),
        ("9", 2025, "599.99", False),
        ("9", 2025, "600.00", True),
        ("9", 2026, "1999.99", False),
        ("9", 2026, "2000.00", True),
        ("12", 2025, "599.99", False),
        ("12", 2025, "600.00", True),
        ("12", 2026, "1999.99", False),
        ("12", 2026, "2000.00", True),
        ("15", 2025, "599.99", False),
        ("15", 2025, "600.00", True),
        ("15", 2026, "1999.99", False),
        ("15", 2026, "2000.00", True),
        # $10 in both years
        ("2", 2025, "9.99", False),
        ("2", 2025, "10.00", True),
        ("2", 2026, "9.99", False),
        ("2", 2026, "10.00", True),
        ("8", 2025, "9.99", False),
        ("8", 2025, "10.00", True),
        ("8", 2026, "9.99", False),
        ("8", 2026, "10.00", True),
        # $600 in both years
        ("10", 2025, "599.99", False),
        ("10", 2025, "600.00", True),
        ("10", 2026, "599.99", False),
        ("10", 2026, "600.00", True),
        ("11", 2025, "599.99", False),
        ("11", 2025, "600.00", True),
        ("11", 2026, "599.99", False),
        ("11", 2026, "600.00", True),
    ],
)
def test_each_box_threshold_below_and_at(
    client, seed_accounts, box, year, amount, reportable
):
    v = _vendor(client, f"Misc Box {box} {year} {amount}", box=box)
    _pay_bill(client, seed_accounts, v["id"], amount, year=year)
    row = _misc(client, v["id"], year)
    assert row is not None
    assert row["misc_box"] == box
    assert row["box_title"] == MISC_BOXES[box]["title"]
    assert Decimal(str(row["total_paid"])) == Decimal(amount)
    assert row["reportable"] is reportable


def test_box_5_any_amount_over_zero_counts_in_2026(client, seed_accounts):
    v = _vendor(client, "Harbor Fish Co", box="5")
    _pay_bill(client, seed_accounts, v["id"], "1.00", year=2026)
    row = _misc(client, v["id"], 2026)
    assert row["threshold"] == 0.0 and row["reportable"] is True


def test_box_5_under_600_does_not_count_in_2025(client, seed_accounts):
    v = _vendor(client, "Harbor Fish Co 2025", box="5")
    _pay_bill(client, seed_accounts, v["id"], "1.00", year=2025)
    assert _misc(client, v["id"], 2025)["reportable"] is False


def test_box_5_paid_nothing_is_not_reportable_in_2026(client, db_session):
    v = _vendor(client, "Harbor Fish Co Unpaid", box="5")
    [row] = compute_1099_misc_data(db_session, 2026)
    assert row["vendor_id"] == v["id"] and row["total_paid"] == 0.0
    assert row["reportable"] is False  # a $0 threshold must not report $0


def test_list_reports_year_threshold_and_unpaid_count(client, seed_accounts):
    paid = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, paid["id"], "2500.00", year=2026)
    _vendor(client, "Oak Legal LLP", box="10")  # paid nothing
    data = _misc_all(client, 2026)
    assert data["year"] == 2026 and data["unpaid"] == 1
    assert data["transmittal"] == {
        "year": 2026,
        "form_count": 1,
        "total_amount": 2500.0,
    }
    row = data["vendors"][0]
    assert row["vendor_id"] == paid["id"] and row["threshold"] == 2000.0
    assert row["tax_id"] == FAKE_TIN


# ---------------------------------------------------------------------------
# Default box and vendor validation
# ---------------------------------------------------------------------------


def test_blank_box_defaults_to_box_1_rents(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC")  # box omitted
    assert v["vendor_1099_misc_box"] is None
    _pay_bill(client, seed_accounts, v["id"], "2500.00", year=2026)
    row = _misc(client, v["id"], 2026)
    assert row["misc_box"] == "1" and row["box_title"] == "Rents"
    assert row["threshold"] == 2000.0


def test_blank_string_box_defaults_to_box_1(client, seed_accounts):
    v = _vendor(client, "Harbor Rent Blank", box=" ")
    assert v["vendor_1099_misc_box"] is None
    _pay_bill(client, seed_accounts, v["id"], "2500.00", year=2026)
    assert _misc(client, v["id"], 2026)["misc_box"] == "1"


@pytest.mark.parametrize("bad", ["4", "7", "0", "99", "X", "1.0"])
def test_create_with_an_invalid_box_is_422(client, bad):
    r = client.post(
        "/api/vendors",
        json={
            "name": f"Bad Box {bad}",
            "is_1099_vendor": True,
            "vendor_1099_type": "MISC",
            "vendor_1099_misc_box": bad,
        },
    )
    assert r.status_code == 422, r.text


def test_update_with_an_invalid_box_is_422_and_keeps_the_old_box(client):
    v = _vendor(client, "River Royalties Co", box="2")
    r = client.put(f"/api/vendors/{v['id']}", json={"vendor_1099_misc_box": "7"})
    assert r.status_code == 422, r.text
    assert client.get(f"/api/vendors/{v['id']}").json()["vendor_1099_misc_box"] == "2"


def test_switching_to_ne_clears_the_box(client):
    v = _vendor(client, "River Royalties Co", box="2")
    out = _update(client, v["id"], vendor_1099_type="NEC")
    assert out["vendor_1099_type"] == "NEC" and out["vendor_1099_misc_box"] is None


def test_turning_1099_off_clears_the_box_and_the_type(client):
    v = _vendor(client, "River Royalties Co", box="2")
    out = _update(client, v["id"], is_1099_vendor=False)
    assert out["vendor_1099_misc_box"] is None and out["vendor_1099_type"] in (None, "")


def test_a_box_on_a_ne_c_or_plain_vendor_is_cleared_on_create(client):
    nec = _vendor(client, "Jo Designer", vtype="NEC", box="2")
    assert nec["vendor_1099_misc_box"] is None
    plain = _vendor(client, "Paper Co", is_1099=False, vtype="MISC", box="2")
    assert plain["vendor_1099_misc_box"] is None


def test_switching_ne_c_to_misc_with_a_box_keeps_the_box(client):
    v = _vendor(client, "Jo Designer", vtype="NEC")
    out = _update(client, v["id"], vendor_1099_type="MISC", vendor_1099_misc_box="2")
    assert out["vendor_1099_misc_box"] == "2"


def test_setting_only_a_box_on_a_ne_c_vendor_clears_it(client):
    v = _vendor(client, "Jo Designer", vtype="NEC")
    out = _update(client, v["id"], vendor_1099_misc_box="2")
    assert out["vendor_1099_misc_box"] is None


def test_setting_only_a_box_on_a_misc_vendor_keeps_it(client):
    v = _vendor(client, "River Royalties Co", box="1")
    out = _update(client, v["id"], vendor_1099_misc_box="10")
    assert out["vendor_1099_misc_box"] == "10"


# ---------------------------------------------------------------------------
# Strict NEC / MISC separation
# ---------------------------------------------------------------------------


def test_ne_c_and_misc_vendors_are_on_different_forms(client, seed_accounts):
    nec = _vendor(client, "Blue Heron Installs", vtype="NEC")
    misc = _vendor(client, "Dock Rent LLC", box="1")
    plain = _vendor(client, "Big Box Supply", is_1099=False, vtype=None)
    _pay_bill(client, seed_accounts, nec["id"], "3000.00", year=2026, day=1)
    _pay_bill(client, seed_accounts, misc["id"], "2500.00", year=2026, day=2)
    _pay_bill(client, seed_accounts, plain["id"], "3000.00", year=2026, day=3)

    nec_data = client.get("/api/tax-forms/1099?year=2026").json()
    assert [v["name"] for v in nec_data["vendors"]] == ["Blue Heron Installs"]
    assert nec_data["transmittal"]["form_count"] == 1

    misc_data = _misc_all(client, 2026)
    assert [v["name"] for v in misc_data["vendors"]] == ["Dock Rent LLC"]
    assert misc_data["transmittal"]["form_count"] == 1


def test_misc_pdf_for_a_ne_c_vendor_and_ne_c_pdf_for_a_misc_vendor_are_404(
    client, seed_accounts, monkeypatch
):
    _stub_pdf(monkeypatch)
    nec = _vendor(client, "Blue Heron Installs", vtype="NEC")
    misc = _vendor(client, "Dock Rent LLC", box="1")
    assert (
        client.get(f"/api/tax-forms/1099-misc/{nec['id']}/pdf?year=2026").status_code
        == 404
    )
    assert (
        client.get(f"/api/tax-forms/1099/{misc['id']}/pdf?year=2026").status_code == 404
    )
    assert client.get("/api/tax-forms/1099-misc/99999/pdf?year=2026").status_code == 404


# ---------------------------------------------------------------------------
# Payment sources
# ---------------------------------------------------------------------------


def test_bill_payment_from_the_bank_counts(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "2500.00", account=BANK)
    assert _misc(client, v["id"])["total_paid"] == 2500.0


def test_bill_payment_from_a_card_does_not_count(client, seed_accounts):
    assert seed_accounts[CARD].bank_kind == "credit_card"
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "2500.00", account=CARD, method="check")
    assert _misc(client, v["id"]) is None  # card only: off the list, unpaid
    assert _misc_all(client)["unpaid"] == 1


def test_bill_payment_with_no_pay_from_account_counts(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "2500.00", method="credit_card")
    assert _misc(client, v["id"])["total_paid"] == 2500.0  # blank is Checking


def test_a_voided_bill_payment_does_not_count(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    payment_id = _pay_bill(client, seed_accounts, v["id"], "2500.00")
    assert client.post(f"/api/bill-payments/{payment_id}/void").status_code == 200
    assert _misc(client, v["id"]) is None


def test_register_entry_counts_and_a_refund_nets_off(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _register(client, seed_accounts, v["id"], "-2500.00")
    _register(client, seed_accounts, v["id"], "100.00", day=2)
    assert _misc(client, v["id"])["total_paid"] == 2400.0


def test_register_entry_on_a_card_does_not_count(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _register(client, seed_accounts, v["id"], "-2500.00", account=CARD)
    assert _misc(client, v["id"]) is None


def test_a_voided_register_entry_does_not_count(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    entry_id = _register(client, seed_accounts, v["id"], "-2500.00")
    assert client.post(f"/api/banking/entries/{entry_id}/void").status_code in (
        200,
        201,
    )
    assert _misc(client, v["id"]) is None


def test_an_expense_paid_from_the_bank_counts(client, seed_accounts):
    v = _vendor(client, "River Royalties Co", box="2")
    _spend(client, seed_accounts, v["id"], "25.00")
    row = _misc(client, v["id"])
    assert row["total_paid"] == 25.0 and row["reportable"] is True


def test_an_expense_on_a_card_does_not_count(client, seed_accounts):
    v = _vendor(client, "River Royalties Co", box="2")
    _spend(client, seed_accounts, v["id"], "25.00", account=CARD)
    assert _misc(client, v["id"]) is None


def test_a_voided_expense_does_not_count(client, seed_accounts):
    v = _vendor(client, "River Royalties Co", box="2")
    expense_id = _spend(client, seed_accounts, v["id"], "25.00")
    assert client.post(f"/api/expenses/{expense_id}/void").status_code == 200
    assert _misc(client, v["id"]) is None


def test_only_the_expense_lines_of_an_expense_count(client, seed_accounts):
    from app.models.accounts import AccountType

    v = _vendor(client, "River Royalties Co", box="2")
    tax = next(
        a
        for a in seed_accounts.values()
        if a.account_type == AccountType.LIABILITY and a.name.startswith("Sales Tax")
    )
    _spend(
        client,
        seed_accounts,
        v["id"],
        "2500.00",
        lines=[
            {"account_id": seed_accounts["6000"].id, "amount": 2100},
            {"account_id": tax.id, "amount": 400},
        ],
    )
    assert _misc(client, v["id"])["total_paid"] == 2100.0


def test_all_three_sources_add_together(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "1000.00", day=1)
    _register(client, seed_accounts, v["id"], "-500.00")
    _spend(client, seed_accounts, v["id"], "600.00")
    row = _misc(client, v["id"])
    assert row["total_paid"] == 2100.0 and row["reportable"] is True


def test_payments_count_in_the_year_they_were_made(client, seed_accounts):
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "600.00", year=2025)
    _pay_bill(client, seed_accounts, v["id"], "700.00", year=2026, day=2)
    assert _misc(client, v["id"], 2025)["total_paid"] == 600.0
    assert _misc(client, v["id"], 2026)["total_paid"] == 700.0
    assert _misc(client, v["id"], 2025)["reportable"] is True
    assert _misc(client, v["id"], 2026)["reportable"] is False


# ---------------------------------------------------------------------------
# PDFs
# ---------------------------------------------------------------------------


def test_1099_misc_pdf_names_payer_recipient_box_and_amount(
    client, seed_accounts, monkeypatch
):
    _stub_pdf(monkeypatch)
    client.put("/api/settings", json={"company_name": "Explore Signs & Co"})
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "2500.00")
    r = client.get(f"/api/tax-forms/1099-misc/{v['id']}/pdf?year=2026")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.content.startswith(b"%PDF")
    assert "Harbor Rent LLC" in r.text
    assert "Explore Signs &amp; Co" in r.text
    assert "Box 1 &mdash; Rents" in r.text and "2,500.00" in r.text
    assert "REPORTABLE" in r.text


def test_1099_misc_pdf_shows_the_chosen_box(client, seed_accounts, monkeypatch):
    _stub_pdf(monkeypatch)
    v = _vendor(client, "River Royalties Co", box="2")
    _pay_bill(client, seed_accounts, v["id"], "25.00")
    r = client.get(f"/api/tax-forms/1099-misc/{v['id']}/pdf?year=2026")
    assert r.status_code == 200
    assert "Box 2 &mdash; Royalties" in r.text and "25.00" in r.text


def test_1099_misc_pdf_says_any_amount_when_the_threshold_is_zero(
    client, seed_accounts, monkeypatch
):
    _stub_pdf(monkeypatch)
    paid = _vendor(client, "Sample Boat Crew", box="5")
    unpaid = _vendor(client, "Sample Deck Crew", box="5")
    _pay_bill(client, seed_accounts, paid["id"], "5.00")

    def footer(vendor, year):
        r = client.get(f"/api/tax-forms/1099-misc/{vendor['id']}/pdf?year={year}")
        assert r.status_code == 200, r.text
        return " ".join(r.text.split("Reporting status:")[1].split())

    assert footer(paid, 2026).startswith(
        "REPORTABLE (any amount in Box 5 is reportable for 2026)"
    )
    assert footer(unpaid, 2026).startswith("nothing to report for 2026")
    # through 2025 Box 5 has a threshold like the others
    assert footer(unpaid, 2025).startswith("below the $600.00 threshold for 2025")


def test_1096_misc_pdf_counts_and_totals_only_reportable_forms(
    client, seed_accounts, monkeypatch
):
    _stub_pdf(monkeypatch)
    big = _vendor(client, "Harbor Rent LLC", box="1")
    small = _vendor(client, "River Royalties Co", box="2")
    # another payee: records with one tax ID are counted together
    below = _vendor(client, "Dock Rent LLC", box="1", tax_id="98-7654321")
    _pay_bill(client, seed_accounts, big["id"], "2500.00", day=1)
    _pay_bill(client, seed_accounts, small["id"], "25.00", day=2)
    _pay_bill(client, seed_accounts, below["id"], "1500.00", day=3)

    data = _misc_all(client, 2026)
    assert data["transmittal"] == {
        "year": 2026,
        "form_count": 2,
        "total_amount": 2525.0,
    }

    r = client.get("/api/tax-forms/1096-misc/pdf?year=2026")
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF")
    assert "Box 3 &mdash; Number of Forms (1099-MISC)" in r.text
    assert "2" in r.text and "2,525.00" in r.text
    assert "Harbor Rent LLC" in r.text and "River Royalties Co" in r.text
    assert "Dock Rent LLC" not in r.text
    assert "boxes 12 and 15" not in r.text  # none here, so no note


def test_1096_box_5_leaves_out_boxes_12_and_15(client, seed_accounts, monkeypatch):
    """Form 1096's Box 5 adds up 1099-MISC boxes 1, 2, 3, 5, 6, 8, 9, 10 and
    11. A form in box 12 or 15 is still one of the forms counted in Box 3."""
    _stub_pdf(monkeypatch)
    names = {"1": "Harbor Rent LLC", "12": "Blue Heron Plan", "15": "Oak Deferred"}
    for day, (box, name) in enumerate(names.items(), 1):
        v = _vendor(client, name, box=box)
        _pay_bill(client, seed_accounts, v["id"], "3000.00", day=day)

    assert _misc_all(client, 2026)["transmittal"] == {
        "year": 2026,
        "form_count": 3,
        "total_amount": 3000.0,
    }
    html = client.get("/api/tax-forms/1096-misc/pdf?year=2026").text
    count, total = re.findall(r'<div class="box-value">([\d.,$]+)</div>', html)[-2:]
    assert (count, total) == ("3", "$3,000.00")
    # all three are listed, and the note says why they add up to more
    assert all(name in html for name in names.values())
    note = " ".join(html.split())
    assert "does not add 1099-MISC boxes 12 and 15 into its Box 5" in note
    assert "$6,000.00 listed in them is left out" in note


def test_1096_box_5_adds_up_every_other_box(client, seed_accounts):
    boxes = [b for b in MISC_BOXES if b not in ("12", "15")]
    assert boxes == ["1", "2", "3", "5", "6", "8", "9", "10", "11"]
    for day, box in enumerate(boxes, 1):
        # a name of its own each: vendors named alike are asked about
        v = _vendor(client, MISC_BOXES[box]["title"], box=box)
        _pay_bill(client, seed_accounts, v["id"], "3000.00", day=day)
    transmittal = _misc_all(client, 2026)["transmittal"]
    assert transmittal["form_count"] == 9
    assert transmittal["total_amount"] == 27000.0


# ---------------------------------------------------------------------------
# 1099 Summary
# ---------------------------------------------------------------------------


def test_summary_uses_each_misc_box_threshold_and_marks_boxes(client, seed_accounts):
    royalties = _vendor(client, "River Royalties Co", box="2")  # $25, $10
    attorney = _vendor(client, "Oak Legal LLP", box="10")  # $750, $600
    # $1,500, $2,000; another payee than rent_at, so counted apart from it
    rent_below = _vendor(client, "Harbor Rent LLC", box="1", tax_id="98-7654321")
    rent_at = _vendor(client, "Dock Rent LLC", box="1", w9=True)  # $2,000
    nec = _vendor(client, "Blue Heron Installs", vtype="NEC")  # $2,500
    _pay_bill(client, seed_accounts, royalties["id"], "25.00", day=1)
    _pay_bill(client, seed_accounts, attorney["id"], "750.00", day=2)
    _pay_bill(client, seed_accounts, rent_below["id"], "1500.00", day=3)
    _pay_bill(client, seed_accounts, rent_at["id"], "2000.00", day=4)
    _pay_bill(client, seed_accounts, nec["id"], "2500.00", day=5)

    data = client.get("/api/reports/1099-summary?year=2026").json()
    assert data["total"] == 6775.0
    assert data["vendors_above_threshold"] == 4
    assert data["vendors_missing_w9"] == 3  # royalties, attorney, NEC (rent_at has one)
    assert data["items"][0]["vendor_name"] == "Blue Heron Installs"

    row = _summary_row(client, royalties["id"])
    assert row["vendor_1099_misc_box"] == "2"
    assert row["vendor_1099_misc_box_title"] == "Royalties"
    assert row["threshold"] == 10.0 and row["above_threshold"] is True
    row = _summary_row(client, attorney["id"])
    assert row["vendor_1099_misc_box"] == "10" and row["above_threshold"] is True
    assert row["threshold"] == 600.0
    row = _summary_row(client, rent_below["id"])
    assert row["threshold"] == 2000.0 and row["above_threshold"] is False
    row = _summary_row(client, rent_at["id"])
    assert row["above_threshold"] is True
    row = _summary_row(client, nec["id"])
    assert row["vendor_1099_misc_box"] is None
    assert row["vendor_1099_misc_box_title"] is None
    assert row["threshold"] == 2000.0 and row["above_threshold"] is True


def test_summary_2025_uses_the_2025_thresholds(client, seed_accounts):
    royalties = _vendor(client, "River Royalties Co", box="2")
    rent = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, royalties["id"], "9.99", year=2025)
    _pay_bill(client, seed_accounts, rent["id"], "600.00", year=2025)
    assert _summary_row(client, royalties["id"], 2025)["above_threshold"] is False
    row = _summary_row(client, rent["id"], 2025)
    assert row["threshold"] == 600.0 and row["above_threshold"] is True


# ---------------------------------------------------------------------------
# API tokens
# ---------------------------------------------------------------------------


def _mint(client, label, role="readonly", **extra):
    r = client.post("/api/tokens", json={"label": label, "role": role, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(secret):
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {secret}"
    return c


def test_token_with_tax_forms_reads_the_misc_forms(client, seed_accounts, monkeypatch):
    _stub_pdf(monkeypatch)
    v = _vendor(client, "Harbor Rent LLC", box="1")
    _pay_bill(client, seed_accounts, v["id"], "2500.00")
    allowed = _bearer(_mint(client, "misc-forms", allow_tax_forms=True)["token"])
    plain = _bearer(_mint(client, "misc-plain")["token"])
    urls = (
        "/api/tax-forms/1099-misc?year=2026",
        f"/api/tax-forms/1099-misc/{v['id']}/pdf?year=2026",
        "/api/tax-forms/1096-misc/pdf?year=2026",
    )
    for url in urls:
        assert allowed.get(url).status_code == 200, url
        assert plain.get(url).status_code == 403, url
    assert allowed.get(urls[0]).json() == client.get(urls[0]).json()
    assert allowed.get(urls[1]).content == client.get(urls[1]).content
    assert allowed.get(urls[1]).content.startswith(b"%PDF")


# ---------------------------------------------------------------------------
# JS probes
# ---------------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_vendor_probe_misc_box_follows_the_type():
    out = subprocess.run(
        ["node", str(ROOT / "tests" / "js" / "vendor_1099_probe.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    data = json.loads(out.stdout)
    assert (
        "disabled" in data["newMisc"]["tag"]
        and "display:none" in data["newMisc"]["group"]
    )
    assert (
        "disabled" in data["not1099Misc"]["tag"]
        and "display:none" in data["not1099Misc"]["group"]
    )
    assert (
        "disabled" in data["is1099Misc"]["tag"]
        and "display:none" in data["is1099Misc"]["group"]
    )
    assert "disabled" not in data["misc1099"]["tag"] and data["misc1099"]["group"] == ""
    assert (
        '<option value="2" selected>2 — Royalties</option>' in data["misc1099"]["html"]
    )
    assert data["miscToggle"] == [
        {"is1099": "true", "type": "NEC", "disabled": True, "display": "none"},
        {"is1099": "true", "type": "MISC", "disabled": False, "display": ""},
        {"is1099": "true", "type": "misc", "disabled": False, "display": ""},
        {"is1099": "false", "type": "MISC", "disabled": True, "display": "none"},
    ]
    # each box once, under the IRS's name for it (the PDF's), whether the
    # vendor has a blank or "1" stored, and in every company type
    assert [(o["value"], o["text"]) for o in data["boxesBlank"]] == [
        (box, f"{box} — {entry['title']}") for box, entry in MISC_BOXES.items()
    ]
    assert [o["value"] for o in data["boxesBlank"] if o["selected"]] == ["1"]
    assert data["boxesOne"] == data["boxesBlank"] == data["boxesOwnWords"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_summary_footer_names_a_threshold_only_when_there_is_one():
    out = subprocess.run(
        ["node", "--test", str(ROOT / "tests" / "js" / "summary_1099_1833.test.cjs")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stdout + out.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_tax_forms_probe_misc_forms_reach_the_pdf_viewer():
    out = subprocess.run(
        ["node", str(ROOT / "tests" / "js" / "tax_forms_shim_probe.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    assert (
        "1099-MISC: GET /api/tax-forms/1099-misc/5/pdf?year=2026 -> native PDF viewer"
        in out.stdout
    )
    assert (
        "1096-MISC: GET /api/tax-forms/1096-misc/pdf?year=2026 -> native PDF viewer"
        in out.stdout
    )
