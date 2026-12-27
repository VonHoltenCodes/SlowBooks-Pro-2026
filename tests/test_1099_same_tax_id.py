"""The 1099 threshold is for each person paid, not each vendor record.

The form's instructions: "File Form 1099-NEC ... for each person in the
course of your business during the year to whom you have paid at least
$2,000". Two vendor records with one tax ID, the same form and the same box
are counted together; each still gets its own form with its own amount.
Every name and tax ID here is made up."""

import shutil
import subprocess
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.services import form_1099
from tests.test_1099_threshold_by_year import _pay

ROOT = Path(__file__).resolve().parents[1]


def _vendor(client, name, tax_id="12-3456789", type_="NEC", **kw):
    body = {
        "name": name,
        "tax_id": tax_id,
        "is_1099_vendor": True,
        "vendor_1099_type": type_,
        **kw,
    }
    r = client.post("/api/vendors?force=true", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _nec(client, year=2026):
    return client.get(f"/api/tax-forms/1099?year={year}").json()


def _misc(client, year=2026):
    return client.get(f"/api/tax-forms/1099-misc?year={year}").json()


def _summary(client, year=2026):
    return client.get(f"/api/reports/1099-summary?year={year}").json()


def _reported(data):
    return {v["name"]: v["reportable"] for v in data["vendors"]}


@pytest.fixture
def books(client, seed_accounts):
    """client and pay(vendor id, amount, year)."""

    def pay(vendor, amount, year=2026, month=5):
        _pay(client, seed_accounts, vendor, amount, f"{year}-{month:02d}-10")

    return client, pay


@pytest.fixture
def html(monkeypatch):
    monkeypatch.setattr(form_1099, "render_pdf", lambda text, **kw: text.encode())


def test_two_records_of_one_payee_are_both_reportable(books, html):
    client, pay = books
    a, b = _vendor(client, "Heron Signs"), _vendor(client, "Heron Paint", "123456789")
    alone = _vendor(client, "Dock Welding", "98-7654321")
    pay(a, 1200)
    pay(b, 1100)
    pay(alone, 1900)

    nec = _nec(client)
    assert _reported(nec) == {
        "Heron Signs": True,
        "Heron Paint": True,
        "Dock Welding": False,
    }
    # each record keeps its own form and its own amount
    paid = {v["name"]: D(str(v["total_paid"])) for v in nec["vendors"]}
    assert paid["Heron Signs"] == 1200 and paid["Heron Paint"] == 1100
    assert nec["transmittal"]["form_count"] == 2
    assert D(str(nec["transmittal"]["total_amount"])) == 2300

    [said] = nec["counted_together"]
    assert said == (
        "Heron Paint ($1,100.00) and Heron Signs ($1,200.00) have the same tax "
        "ID, so they are counted together for the 1099-NEC: $2,300.00 against "
        "the $2,000.00 threshold, which is for each person paid, not each vendor "
        "record. Each gets its own form with its own amount."
    )
    summary = _summary(client)
    assert summary["counted_together"] == [said]
    assert summary["vendors_above_threshold"] == summary["vendors_missing_w9"] == 2
    assert {i["vendor_name"] for i in summary["items"] if i["above_threshold"]} == {
        "Heron Signs",
        "Heron Paint",
    }

    form = client.get(f"/api/tax-forms/1099/{a}/pdf?year=2026").text
    assert "$1,200.00" in form and "REPORTABLE" in form
    assert "same tax ID" in form and "Heron Paint" not in form
    f1096 = client.get("/api/tax-forms/1096/pdf?year=2026").text
    assert said in f1096 and "Dock Welding" not in f1096


def test_together_under_the_threshold_neither_is_reportable(books):
    client, pay = books
    pay(_vendor(client, "Heron Signs"), 1000)
    pay(_vendor(client, "Heron Paint"), 900)
    nec = _nec(client)
    assert set(_reported(nec).values()) == {False}
    assert nec["transmittal"]["form_count"] == 0
    assert "so no form is due" in nec["counted_together"][0]


def test_a_small_record_beside_one_over_the_threshold_is_reportable(books):
    client, pay = books
    pay(_vendor(client, "Heron Signs"), 2500)
    pay(_vendor(client, "Heron Paint"), 75)
    _vendor(client, "Heron Unpaid")  # paid nothing: no form, and not named
    nec = _nec(client)
    assert _reported(nec) == {"Heron Signs": True, "Heron Paint": True}
    assert "Unpaid" not in nec["counted_together"][0]
    assert D(str(nec["transmittal"]["total_amount"])) == 2575


def test_an_inactive_record_counts(books):
    client, pay = books
    a = _vendor(client, "Heron Signs")
    pay(a, 1200)
    pay(_vendor(client, "Heron Paint"), 1100)
    r = client.put(f"/api/vendors/{a}", json={"is_active": False})
    assert r.status_code == 200, r.text
    assert set(_reported(_nec(client)).values()) == {True}


@pytest.mark.parametrize(
    "first, second",
    [
        (None, None),
        ("", " "),
        ("applied for", "applied for"),
        ("00-0000000", "00-0000000"),
        ("XXX-XX-6789", "XXX-XX-6789"),  # the last four of a masked one
        ("12-3456789", "12-3456780"),
    ],
)
def test_a_blank_or_partial_tax_id_matches_nothing(books, first, second):
    client, pay = books
    pay(_vendor(client, "Heron Signs", first), 1200)
    pay(_vendor(client, "Heron Paint", second), 1100)
    nec = _nec(client)
    assert set(_reported(nec).values()) == {False}
    assert "counted_together" not in nec
    assert "counted_together" not in _summary(client)


def test_the_years_own_threshold(books):
    client, pay = books
    a, b = _vendor(client, "Heron Signs"), _vendor(client, "Heron Paint")
    pay(a, 350, year=2025)
    pay(b, 300, year=2025)
    assert set(_reported(_nec(client, 2025)).values()) == {True}  # $600


def test_1099_misc_counts_each_box_apart(books, html):
    client, pay = books
    rent = {"type_": "MISC", "vendor_1099_misc_box": "1"}
    royalty = {"type_": "MISC", "vendor_1099_misc_box": "2"}
    a = _vendor(client, "Pier Rent A", **rent)
    pay(a, 1500)
    pay(_vendor(client, "Pier Rent B", **rent), 700)
    pay(_vendor(client, "Pier Royalty A", **royalty), 6)
    pay(_vendor(client, "Pier Royalty B", **royalty), 5)
    # the same tax ID on another form or in another box is not added in
    pay(_vendor(client, "Pier Labor"), 1900)
    pay(_vendor(client, "Pier Other", type_="MISC", vendor_1099_misc_box="3"), 1900)

    misc = _misc(client)
    assert _reported(misc) == {
        "Pier Rent A": True,
        "Pier Rent B": True,
        "Pier Royalty A": True,
        "Pier Royalty B": True,
        "Pier Other": False,
    }
    assert misc["transmittal"] == {
        "year": 2026,
        "form_count": 4,
        "total_amount": 2211.0,
    }
    rents, royalties = misc["counted_together"]
    assert "for 1099-MISC Box 1, Rents: $2,200.00 against the $2,000.00" in rents
    assert "for 1099-MISC Box 2, Royalties: $11.00 against the $10.00" in royalties
    assert _reported(_nec(client)) == {"Pier Labor": False}
    summary = _summary(client)
    assert summary["counted_together"] == [rents, royalties]
    assert summary["vendors_above_threshold"] == 4
    form = client.get(f"/api/tax-forms/1099-misc/{a}/pdf?year=2026").text
    assert "REPORTABLE" in form and "same tax ID" in form
    assert rents in client.get("/api/tax-forms/1096-misc/pdf?year=2026").text


def test_a_vendor_alone_comes_out_as_before(books, html):
    client, pay = books
    a = _vendor(client, "Heron Signs")
    pay(a, 2000)
    nec, summary = _nec(client), _summary(client)
    assert "counted_together" not in nec and "counted_together" not in summary
    assert set(nec["vendors"][0]) == {
        "vendor_id",
        "name",
        "company",
        "address",
        "tax_id",
        "total_paid",
        "reportable",
        "w9_on_file",
        "year",
    }
    form = client.get(f"/api/tax-forms/1099/{a}/pdf?year=2026").text
    assert "REPORTABLE (meets the $2,000.00 threshold for 2026)" in form


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_summary_page_prints_the_sentence():
    out = subprocess.run(
        [
            "node",
            "--test",
            str(ROOT / "tests" / "js" / "summary_1099_same_tax_id.test.cjs"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stdout + out.stderr
