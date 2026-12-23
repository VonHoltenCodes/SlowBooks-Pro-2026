"""Union payroll, piece 3 (#1654): the monthly fund report to each fund
office, and the gap in piece 2 it needed closed first.

The book is tests/test_union_pay_runs_1654.py's: Test Local 10, every name
and number made up. Here Health and Pension can be moved to a second fund
office, Test Pension Office, so one local gives two reports. No Social
Security number here belongs to anyone: each is built by
tests/test_employee_full_ssn_1654.py's `_number()` from parts in the
issued ranges, and the passwords are made per run.
"""

import csv
import io
import json
import logging
import secrets
from decimal import Decimal

from sqlalchemy import func

from app.models.audit import AuditLog
from app.models.benefits import BenefitYTD, PayStubBenefit
from app.models.transactions import TransactionLine
from app.models.union_payroll import PayStubUnionFund, UnionFund
from app.models.users import ROLE_BOOKKEEPER
from app.routes._print import NO_BROWSER_HEADER
from app.services import employee_ssn, union_pay
from tests.test_api_token_payroll_grant_755 import _bearer, _mint
from tests.test_employee_full_ssn_1654 import _never_holds, _number, _signed_in
from tests.test_union_pay_runs_1654 import (
    FUNDS,
    WAGE_TOTAL,
    _ok,
    _post,
    book,
    entry,
    run,
    week,
    worker,
)

D = Decimal
OFFICE_A = {"Annuity", "Training", "Dues", "Vacation", "Assessment"}
OFFICE_B = {"Health", "Pension"}


def _second_office(client, b):
    """Health and Pension paid to a second fund office."""
    other = _post(client, "/api/vendors", {"name": "Test Pension Office"})
    for name in OFFICE_B:
        _ok(
            client.put(
                f"/api/union/funds/{b['funds'][name]}", json={"vendor_id": other["id"]}
            )
        )
    return other["id"]


def _report(client, b, vendor_id, month="2026-07", basis="period_end", **kw):
    params = {"local_id": b["local"], "month": month, "basis": basis, **kw}
    if vendor_id is not None:
        params["vendor_id"] = vendor_id
    return client.get("/api/union/fund-reports", params=params)


def _processed_week(client, b, **emp):
    e = worker(client, b, **emp)
    week(client, b, e["id"])
    pay = _ok(run(client, e["id"]))
    _post(client, f"/api/payroll/{pay['id']}/process")
    return e, pay


def _cols(rep):
    return {c["name"]: D(str(c["total"])) for c in rep["columns"]}


def _lines(rep):
    return [r for r in rep["rows"] if r["kind"] == "line"]


# ── who the report goes to ──────────────────────────────────────────────


def test_two_fund_offices_on_one_local_give_two_reports(client, seed_accounts):
    b = book(client)
    other = _second_office(client, b)
    _processed_week(client, b)

    offices = _ok(client.get(f"/api/union/locals/{b['local']}/fund-offices"))
    names = {
        o["vendor_name"]: {f["name"] for f in o["funds"]} for o in offices["offices"]
    }
    assert names == {"Test Fund Office": OFFICE_A, "Test Pension Office": OFFICE_B}

    a = _ok(_report(client, b, b["office"]))
    p = _ok(_report(client, b, other))
    assert [c["name"] for c in a["columns"]] == [
        "Annuity",
        "Training",
        "Dues",
        "Vacation",
        "Assessment",
    ]
    assert _cols(a) == {k: ee + er for k, (ee, er) in FUNDS.items() if k in OFFICE_A}
    assert _cols(p) == {k: ee + er for k, (ee, er) in FUNDS.items() if k in OFFICE_B}
    assert D(str(a["total_due"])) + D(str(p["total_due"])) == sum(
        ee + er for ee, er in FUNDS.values()
    )
    assert a["vendor_name"] == "Test Fund Office" and a["local_name"] == "Test Local 10"
    # who pays and the rate, under each column
    by = {c["name"]: c for c in a["columns"]}
    assert by["Annuity"]["paid_by_words"] == "Employer"
    assert by["Dues"]["paid_by_words"] == "Member"
    assert by["Vacation"]["paid_by_words"] == "Taxed, then deducted"
    assert by["Annuity"]["rate_words"] == "5%"
    assert by["Dues"]["rate_words"] == "2% + $0.25/hr"
    assert by["Vacation"]["rate_words"] == "$3.00/hr"
    assert by["Assessment"]["rate_words"] == "$25.00 a month"
    # no fund of the local is without an office: no such report
    r = _report(client, b, None)
    assert r.status_code == 422 and "no fund paid to no fund office" in r.text


def test_a_member_in_two_classifications_hours_worked_and_reported(
    client, seed_accounts
):
    b = book(client)
    other = _second_office(client, b)
    _processed_week(client, b)
    p = _ok(_report(client, b, other))
    # Health counts hours worked, Pension hours paid (overtime 1.5, double 2):
    # they disagree, so each has its own Hours reported column
    # lettered, and a key names each letter's funds (#1654: never a
    # heading of fund names)
    assert [h["title"] for h in p["hours_columns"]] == [
        "Hours reported A",
        "Hours reported B",
    ]
    assert [h["key"] for h in p["hours_columns"]] == [
        "Hours reported A: Health",
        "Hours reported B: Pension (overtime hours counted at the overtime multiplier)",
    ]
    rows = {r["classification"]: r for r in p["rows"]}
    jm, fm, sub = rows["Journeyman"], rows["Foreman"], rows["Member total"]
    # the member's rows in the sheet's order, then the member's total
    assert [(r["kind"], r["classification"]) for r in p["rows"]] == [
        ("line", "Journeyman"),
        ("line", "Foreman"),
        ("subtotal", "Member total"),
    ]
    # Journeyman: 8 at $40 + 8 away at $50 (funds at the home Journeyman)
    # on sheet 1, 6 + 1 DT on sheet 2; Foreman 8 + 2 OT
    assert (jm["hours_worked"], jm["hours_reported"]) == (23, [23, 24])
    assert (fm["hours_worked"], fm["hours_reported"]) == (10, [10, 11])
    assert (sub["hours_worked"], sub["hours_reported"]) == (33, [33, 35])
    assert D(str(jm["wages"])) == D("1088.00")  # 320 + 400 away + 368 shift
    assert D(str(fm["wages"])) == D("495.00")
    assert D(str(sub["wages"])) == WAGE_TOTAL
    assert D(str(sub["total"])) == D("400.00")  # Health 330 + Pension 70
    assert p["hours_reported_totals"] == [33, 35]
    # the other office's funds all count hours worked: one column
    a = _ok(_report(client, b, b["office"]))
    assert [h["title"] for h in a["hours_columns"]] == ["Hours reported"]
    # the flat monthly charge sits in its fund's column on the member's
    # own classification
    arows = {r["classification"]: r for r in a["rows"]}
    i = [c["name"] for c in a["columns"]].index("Assessment")
    assert arows["Journeyman"]["amounts"][i] == 25.0
    assert arows["Foreman"]["amounts"][i] == 0.0


def test_funds_with_no_office_are_reported_together_with_a_sentence(
    client, seed_accounts
):
    b = book(client)
    for name in OFFICE_B:
        _ok(
            client.put(f"/api/union/funds/{b['funds'][name]}", json={"vendor_id": None})
        )
    _processed_week(client, b)
    rep = _ok(_report(client, b, None))
    assert rep["vendor_name"] == "No fund office set"
    assert "Choose one for each fund" in rep["no_office_note"]
    assert {c["name"] for c in rep["columns"]} == OFFICE_B
    r = client.post(
        "/api/union/fund-reports/bill",
        json={"local_id": b["local"], "vendor_id": 0, "month": "2026-07"},
    )
    assert r.status_code in (404, 422)


# ── which pay goes in a month ───────────────────────────────────────────


def test_the_month_by_period_end_or_by_pay_date_and_a_void_drops_out(
    client, seed_accounts
):
    b = book(client)
    emp, first = _processed_week(client, b)
    entry(client, emp["id"], "2026-07-20", hours_regular=8)
    second = _ok(
        run(client, emp["id"], start="2026-07-15", end="2026-07-31", pay="2026-08-04")
    )
    _post(client, f"/api/payroll/{second['id']}/process")
    # a draft run is in no report
    entry(client, emp["id"], "2026-07-25", hours_regular=4)

    july_end = _ok(_report(client, b, b["office"], "2026-07", "period_end"))
    july_pay = _ok(_report(client, b, b["office"], "2026-07", "pay_date"))
    aug_pay = _ok(_report(client, b, b["office"], "2026-08", "pay_date"))
    aug_end = _ok(_report(client, b, b["office"], "2026-08", "period_end"))
    assert [r["id"] for r in july_end["runs"]] == [first["id"], second["id"]]
    assert july_end["runs"][1] == {
        "id": second["id"],
        "period_start": "2026-07-15",
        "period_end": "2026-07-31",
        "pay_date": "2026-08-04",
    }
    assert [r["id"] for r in july_pay["runs"]] == [first["id"]]
    assert [r["id"] for r in aug_pay["runs"]] == [second["id"]]
    assert aug_end["runs"] == [] and aug_end["rows"] == []
    assert july_end["basis_words"] == "pay periods ending in the month"
    assert D(str(july_end["total_due"])) == D(str(july_pay["total_due"])) + D(
        str(aug_pay["total_due"])
    )

    _ok(client.post(f"/api/payroll/{second['id']}/void", params={"confirm": True}))
    again = _ok(_report(client, b, b["office"], "2026-07", "period_end"))
    assert [r["id"] for r in again["runs"]] == [first["id"]]
    assert again["total_due"] == july_pay["total_due"]


def test_a_bad_month_or_basis_is_refused_in_a_sentence(client, seed_accounts):
    b = book(client)
    r = _report(client, b, b["office"], month="July")
    assert r.status_code == 422 and "YYYY-MM" in r.text
    r = _report(client, b, b["office"], basis="week")
    assert r.status_code == 422 and "period_end" in r.text
    r = client.get(
        "/api/union/fund-reports", params={"local_id": 999999, "month": "2026-07"}
    )
    assert r.status_code == 404


# ── the money ties: liability, the bill, Benefits remittance ────────────


def _liability_balance(db_session, account_id):
    bal = (
        db_session.query(
            func.coalesce(func.sum(TransactionLine.credit), 0)
            - func.coalesce(func.sum(TransactionLine.debit), 0)
        )
        .filter(TransactionLine.account_id == account_id)
        .scalar()
    )
    return D(str(bal)).quantize(D("0.01"))


def test_totals_tie_to_the_liability_and_the_bill_clears_it(
    client, seed_accounts, db_session
):
    b = book(client)
    _processed_week(client, b)
    rep = _ok(_report(client, b, b["office"]))
    due = D(str(rep["total_due"]))
    assert due == sum(ee + er for ee, er in FUNDS.values())
    # every fund of the book credits one payable account
    assert _liability_balance(db_session, b["payable"]) == due
    assert rep["billing"] == {
        "billed": 0.0,
        "unbilled": float(due),
        "bills": [],
        "problem": "",
    }

    bill = client.post(
        "/api/union/fund-reports/bill",
        json={"local_id": b["local"], "vendor_id": b["office"], "month": "2026-07"},
    )
    assert bill.status_code == 201, bill.text
    assert D(str(bill.json()["total"])) == due
    assert bill.json()["bill_number"].startswith("FUNDS-202607-L")
    detail = _ok(client.get(f"/api/bills/{bill.json()['bill_id']}"))
    assert {ln["account_id"] for ln in detail["lines"]} == {b["payable"]}
    assert detail["vendor_id"] == b["office"]
    assert _liability_balance(db_session, b["payable"]) == 0

    rep = _ok(_report(client, b, b["office"]))
    assert rep["billing"]["billed"] == float(due) and rep["billing"]["unbilled"] == 0
    assert rep["billing"]["bills"][0]["bill_id"] == bill.json()["bill_id"]


def test_make_bill_twice_does_not_double_bill_and_agrees_with_benefits(
    client, seed_accounts, db_session
):
    b = book(client)
    _processed_week(client, b)
    body = {"local_id": b["local"], "vendor_id": b["office"], "month": "2026-07"}
    first = _post(client, "/api/union/fund-reports/bill", body)
    again = client.post("/api/union/fund-reports/bill", json=body)
    assert again.status_code == 409
    assert first["bill_number"] in again.json()["detail"]
    assert "Already billed" in again.json()["detail"]
    # the Benefits remittance screen says the same and bills nothing more
    rem = _ok(
        client.get("/api/benefits/remittance?start_date=2026-07-01&end_date=2026-07-31")
    )
    mine = [x for x in rem["rows"] if x["vendor_id"] == b["office"]]
    assert {x["name"] for x in mine} == set(FUNDS)
    for x in mine:
        assert x["billed_total"] == x["total"] and x["unbilled_total"] == 0
        assert [y["bill_id"] for y in x["bills"]] == [first["bill_id"]]
    assert rem["total_unbilled"] == 0
    r = client.post(
        "/api/benefits/remittance/bill",
        json={
            "vendor_id": b["office"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-31",
        },
    )
    assert r.status_code == 409 and first["bill_number"] in r.json()["detail"]
    # every line billed once, to the one bill
    marked = {
        x.remittance_bill_id
        for x in db_session.query(PayStubBenefit).all()
        if x.employee_amount or x.employer_amount
    }
    assert marked == {first["bill_id"]}

    # a void bill gives the amounts back: billed again, once
    _ok(client.post(f"/api/bills/{first['bill_id']}/void"))
    rep = _ok(_report(client, b, b["office"]))
    assert rep["billing"]["billed"] == 0 and rep["billing"]["bills"] == []
    second = _post(client, "/api/union/fund-reports/bill", body)
    assert second["bill_id"] != first["bill_id"]
    assert second["total"] == first["total"]


def test_a_month_billed_from_benefits_shows_as_billed_on_the_report(
    client, seed_accounts
):
    b = book(client)
    emp, _ = _processed_week(client, b)
    rem_bill = _post(
        client,
        "/api/benefits/remittance/bill",
        {
            "vendor_id": b["office"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-31",
        },
    )
    rep = _ok(_report(client, b, b["office"]))
    assert rep["billing"]["unbilled"] == 0
    assert rep["billing"]["bills"] == [
        {
            "bill_id": rem_bill["bill_id"],
            "bill_number": rem_bill["bill_number"],
            "amount": rep["total_due"],
        }
    ]
    r = client.post(
        "/api/union/fund-reports/bill",
        json={"local_id": b["local"], "vendor_id": b["office"], "month": "2026-07"},
    )
    assert r.status_code == 409
    # a later run in the month is billed on its own, and only it
    entry(client, emp["id"], "2026-07-20", hours_regular=8)
    late = _ok(
        run(client, emp["id"], start="2026-07-15", end="2026-07-28", pay="2026-07-31")
    )
    _post(client, f"/api/payroll/{late['id']}/process")
    rep = _ok(_report(client, b, b["office"]))
    left = D(str(rep["billing"]["unbilled"]))
    assert left > 0
    assert D(str(rep["billing"]["billed"])) + left == D(str(rep["total_due"]))
    bill = _post(
        client,
        "/api/union/fund-reports/bill",
        {"local_id": b["local"], "vendor_id": b["office"], "month": "2026-07"},
    )
    assert D(str(bill["total"])) == left


# ── step 0: the fund lines tie to what was withheld ─────────────────────


def _available(stub):
    return D(str(stub["net_pay"])) + D(str(stub["posttax_deductions"]))


def test_a_short_check_brings_the_fund_lines_to_what_was_withheld(
    client, seed_accounts, db_session
):
    b = book(client)
    emp = worker(client, b)
    week(client, b, emp["id"])
    probe = _ok(run(client, emp["id"]))
    room = _available(probe["stubs"][0])
    assert client.delete(f"/api/payroll/{probe['id']}").status_code == 200
    # an advance paid back after tax, ahead of the union funds, leaves $20
    # after the vacation: Dues (39.91 figured) is short, Assessment gets none
    adv = _post(
        client,
        "/api/benefits/codes",
        {
            "code": "ADV",
            "name": "Advance",
            "kind": "deduction",
            "category": "posttax",
            "calc_method": "fixed_amount",
            "sequence": 1,
            "rate": {"employee_rate": str(room - D("99.00") - D("20.00"))},
        },
    )
    _post(
        client,
        "/api/benefits/enrollments",
        {"employee_id": emp["id"], "benefit_code_id": adv["id"]},
    )
    pay = _ok(run(client, emp["id"]))
    stub = pay["stubs"][0]
    lines = {}
    for f in stub["union_funds"]:
        lines.setdefault(f["fund_name"], []).append(f)
    dues = lines["Dues"]
    assert len(dues) == 3  # one per (sheet, classification) group
    assert sum(D(str(f["employee_amount"])) for f in dues) == D("20.00")
    assert sum(D(str(f["employee_amount_figured"])) for f in dues) == D("39.91")
    # in proportion, cents exact, each at most what it figured
    for f in dues:
        assert D(str(f["employee_amount"])) <= D(str(f["employee_amount_figured"]))
    assert [f["employee_amount"] for f in lines["Assessment"]] == [0.0]
    assert [f["employee_amount_figured"] for f in lines["Assessment"]] == [25.0]
    # funds taken in full keep no figured amount
    assert all(f["employee_amount_figured"] is None for f in lines["Vacation"])
    assert all(f["employee_amount_figured"] is None for f in lines["Health"])
    # the lines tie to the stub's benefit snapshot, fund by fund
    snap = {x["name"]: D(str(x["employee_amount"])) for x in stub["benefits"]}
    for name in ("Vacation", "Dues"):
        assert sum(D(str(f["employee_amount"])) for f in lines[name]) == snap[name]
    assert "Assessment" not in snap  # nothing withheld, no line
    # ... and to the liability the run posts
    _post(client, f"/api/payroll/{pay['id']}/process")
    union_total = sum(
        D(str(f["employee_amount"])) + D(str(f["employer_amount"]))
        for f in stub["union_funds"]
    )
    assert _liability_balance(db_session, b["payable"]) == union_total

    # the report lists the shortfall under the table and marks the row
    rep = _ok(_report(client, b, b["office"]))
    shorts = {(s["fund_name"], s["classification_name"]) for s in rep["shortfalls"]}
    assert ("Assessment", "Journeyman") in shorts
    assert any(f == "Dues" for f, _ in shorts)
    total_short = sum(D(str(s["short"])) for s in rep["shortfalls"])
    assert total_short == D("19.91") + D("25.00")
    assert all(r["short"] for r in rep["rows"])
    assert D(str(rep["total_due"])) == union_total
    assert rep["billing"]["problem"] == ""
    html = client.get(
        "/api/union/fund-reports/print",
        params={"local_id": b["local"], "vendor_id": b["office"], "month": "2026-07"},
    ).text
    assert "Withheld short" in html and "not enough net pay" in html

    # void still restores everything
    _ok(client.post(f"/api/payroll/{pay['id']}/void", params={"confirm": True}))
    db_session.expire_all()
    codes = [
        db_session.get(UnionFund, fid).benefit_code_id for fid in b["funds"].values()
    ]
    assert (
        db_session.query(BenefitYTD)
        .filter(BenefitYTD.benefit_code_id.in_(codes))
        .count()
        == 0
    )
    assert _liability_balance(db_session, b["payable"]) == 0
    assert not union_pay.monthly_charged(
        db_session, emp["id"], b["funds"]["Assessment"], "2026-07"
    )


def test_a_run_with_room_is_unchanged(client, seed_accounts, db_session):
    b = book(client)
    _processed_week(client, b)
    assert (
        db_session.query(PayStubUnionFund)
        .filter(PayStubUnionFund.employee_amount_figured.isnot(None))
        .count()
        == 0
    )


def test_the_spread_is_cent_exact():
    from app.services.union_pay import _spread

    assert _spread(D("20.00"), [D("18.40"), D("12.40"), D("9.11")]) == [
        D("9.22"),
        D("6.21"),
        D("4.57"),
    ]
    assert sum(_spread(D("0.05"), [D("0.03"), D("0.03"), D("0.03")])) == D("0.05")
    assert _spread(D("0"), [D("5"), D("5")]) == [D("0"), D("0")]
    for total in ("0.01", "1.99", "7.77", "39.90"):
        parts = [D("13.33"), D("13.33"), D("13.25")]
        got = _spread(D(total), parts)
        assert sum(got) == D(total)
        assert all(g <= p for g, p in zip(got, parts))


# ── the employee's member number and the account number ─────────────────


def test_the_member_number_and_the_account_number_print(
    client, seed_accounts, db_session
):
    b = book(client)
    emp, _ = _processed_week(client, b)
    _ok(
        client.put(
            f"/api/employees/{emp['id']}", json={"union_member_number": " M-100 "}
        )
    )
    got = _ok(client.get(f"/api/employees/{emp['id']}"))
    assert got["union_member_number"] == "M-100"
    # the vendor's own account number until the local's is set
    _ok(client.put(f"/api/vendors/{b['office']}", json={"account_number": "V-55"}))
    assert _ok(_report(client, b, b["office"]))["account_number"] == "V-55"
    r = _ok(
        client.put(
            f"/api/union/locals/{b['local']}/fund-offices/{b['office']}",
            json={"account_number": "ER-12345"},
        )
    )
    assert r["account_number"] == "ER-12345"
    rep = _ok(_report(client, b, b["office"]))
    assert rep["account_number"] == "ER-12345"
    assert _lines(rep)[0]["member_number"] == "M-100"
    text = client.get(
        "/api/union/fund-reports/csv",
        params={"local_id": b["local"], "vendor_id": b["office"], "month": "2026-07"},
    ).text
    assert "M-100" in text
    # a vendor none of the local's funds is paid to is refused
    stray = _post(client, "/api/vendors", {"name": "Test Stray Vendor"})
    r = client.put(
        f"/api/union/locals/{b['local']}/fund-offices/{stray['id']}",
        json={"account_number": "X"},
    )
    assert r.status_code == 422
    # a bookkeeper's directory entry has no member number
    other = _signed_in(db_session, ROLE_BOOKKEEPER)
    seen = other.get(f"/api/employees/{emp['id']}")
    if seen.status_code == 200:
        assert seen.json()["union_member_number"] is None


# ── the CSV and the printed document ────────────────────────────────────


def _params(b, vendor_id, **kw):
    return {"local_id": b["local"], "vendor_id": vendor_id, "month": "2026-07", **kw}


def test_the_csv_has_a_row_per_member_line_and_a_column_per_fund(client, seed_accounts):
    b = book(client)
    other = _second_office(client, b)
    _processed_week(client, b)
    r = client.get("/api/union/fund-reports/csv", params=_params(b, other))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert rows[0] == [
        "last_name",
        "first_name",
        "ssn",
        "member_number",
        "classification",
        "hours_worked",
        "hours_reported: Health",
        "hours_reported: Pension",
        "gross_wages",
        "Health",
        "Pension",
        "total",
        "shortfall",
    ]
    body = {row[4]: row for row in rows[1:]}
    assert set(body) == {"Journeyman", "Foreman"}  # no subtotal row
    jm = body["Journeyman"]
    assert jm[:2] == ["Example", "Uma"]
    assert jm[5:] == [
        "23.00",
        "23.00",
        "24.00",
        "1088.00",
        "230.00",
        "48.00",
        "278.00",
        "",
    ]
    assert body["Foreman"][5:] == [
        "10.00",
        "10.00",
        "11.00",
        "495.00",
        "100.00",
        "22.00",
        "122.00",
        "",
    ]
    # one Hours reported column when the funds agree
    r = client.get("/api/union/fund-reports/csv", params=_params(b, b["office"]))
    head = next(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert "hours_reported" in head and head[-7:] == [
        "Annuity",
        "Training",
        "Dues",
        "Vacation",
        "Assessment",
        "total",
        "shortfall",
    ]


def test_the_document_renders_with_the_footer_once(client, seed_accounts):
    from pypdf import PdfReader

    b = book(client)
    _processed_week(client, b)
    pdf = client.get("/api/union/fund-reports/pdf", params=_params(b, b["office"]))
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    reader = PdfReader(io.BytesIO(pdf.content))
    assert 1 <= len(reader.pages) <= 2
    text = "\n".join(p.extract_text() for p in reader.pages)
    assert text.count("Prepared with") == 1
    assert "UNION FUND REPORT" in text and "July 2026" in text
    # landscape: five fund columns and the hours
    box = reader.pages[0].mediabox
    assert float(box.width) > float(box.height)
    html = client.get(
        "/api/union/fund-reports/print", params=_params(b, b["office"])
    ).text
    assert html.count('class="footer"') == 1
    # nothing of the document is in a page margin box: the only ones on the
    # page are the four empty corners that keep the web view's own header
    # and footer off the sheet (#1706), which print nothing
    own = html.replace(NO_BROWSER_HEADER, "")
    assert "position: fixed" not in own and "@bottom" not in own
    assert "@top" not in own
    assert "Pay runs included:" in html and "Total due to Test Fund Office" in html
    assert "Example, Uma" in html


# ── Social Security numbers ─────────────────────────────────────────────


def _with_ssn(client, b, first_name="Uma"):
    digits, formatted = _number()
    emp, pay = _processed_week(client, b, first_name=first_name, ssn=formatted)
    return emp, digits, formatted


def _reveals(db_session):
    db_session.expire_all()
    return (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .order_by(AuditLog.id)
        .all()
    )


def test_masked_by_default_everywhere(client, seed_accounts, db_session):
    b = book(client)
    emp, digits, formatted = _with_ssn(client, b)
    rep = client.get("/api/union/fund-reports", params=_params(b, b["office"]))
    _never_holds(rep.text, digits, formatted)
    assert _lines(rep.json())[0]["ssn_masked"] == f"•••-••-{digits[-4:]}"
    for kind in ("csv", "print"):
        r = client.get(
            f"/api/union/fund-reports/{kind}", params=_params(b, b["office"])
        )
        assert r.status_code == 200
        _never_holds(r.text, digits, formatted)
        assert f"XXX-XX-{digits[-4:]}" in r.text
    assert _reveals(db_session) == []


def test_full_numbers_for_an_administrator_signed_in_audited_once_per_member(
    client, seed_accounts, db_session
):
    b = book(client)
    other = _second_office(client, b)
    emp, digits, formatted = _with_ssn(client, b)
    # a second member with only the last four on file
    plain, _ = _processed_week(client, b, first_name="Vic", ssn_last_four="0042")
    # Uma has two classification rows on this office's report: one read
    r = client.get(
        "/api/union/fund-reports/print", params=_params(b, other, full_ssn="true")
    )
    assert r.status_code == 200
    assert formatted in r.text and "XXX-XX-0042" in r.text
    assert "1 member has only the last four" in r.text
    rows = _reveals(db_session)
    assert [(x.record_id, x.new_values["purpose"]) for x in rows] == [
        (emp["id"], "print")
    ]
    assert rows[0].username and rows[0].table_name == "employees"
    r = client.get(
        "/api/union/fund-reports/csv", params=_params(b, other, full_ssn=True)
    )
    assert formatted in r.text
    rows = _reveals(db_session)
    assert [x.new_values["purpose"] for x in rows] == ["print", "export"]
    pdf = client.get(
        "/api/union/fund-reports/pdf", params=_params(b, other, full_ssn=True)
    )
    assert pdf.status_code == 200
    assert [x.new_values["purpose"] for x in _reveals(db_session)] == [
        "print",
        "export",
        "print",
    ]
    # the audit trail and its page never hold the number
    text = json.dumps(
        [
            [x.old_values, x.new_values, x.changed_fields]
            for x in db_session.query(AuditLog)
        ],
        default=str,
    )
    _never_holds(text, digits, formatted)
    page = client.get("/api/audit?table_name=employees")
    _never_holds(page.text, digits, formatted)
    activity = client.get("/api/activity")
    if activity.status_code == 200:
        _never_holds(activity.text, digits, formatted)


def test_tokens_and_other_roles_never_get_full_numbers(
    client, seed_accounts, db_session
):
    b = book(client)
    emp, digits, formatted = _with_ssn(client, b)
    payroll = _bearer(_mint(client, "agent-payroll", allow_payroll=True)["token"])
    plain = _bearer(_mint(client, "agent-books")["token"])
    for kind in ("csv", "pdf", "print"):
        r = payroll.get(
            f"/api/union/fund-reports/{kind}",
            params=_params(b, b["office"], full_ssn=True),
        )
        assert r.status_code == 403, (kind, r.text)
        assert "API token" in r.json()["detail"]
        _never_holds(r.text, digits, formatted)
        r = plain.get(
            f"/api/union/fund-reports/{kind}",
            params=_params(b, b["office"], full_ssn=True),
        )
        assert r.status_code == 403
        _never_holds(r.text, digits, formatted)
    # the payroll grant reads the report with the last four
    r = payroll.get("/api/union/fund-reports/csv", params=_params(b, b["office"]))
    assert r.status_code == 200 and f"XXX-XX-{digits[-4:]}" in r.text
    _never_holds(r.text, digits, formatted)
    r = payroll.get("/api/union/fund-reports", params=_params(b, b["office"]))
    assert r.status_code == 200
    _never_holds(r.text, digits, formatted)
    # a bookkeeper is refused the whole report, as every union route
    keeper = _signed_in(db_session, ROLE_BOOKKEEPER)
    r = keeper.get(
        "/api/union/fund-reports/csv", params=_params(b, b["office"], full_ssn=True)
    )
    assert r.status_code == 403
    _never_holds(r.text, digits, formatted)
    assert _reveals(db_session) == []


def test_no_log_or_error_echo_holds_the_number(
    client, seed_accounts, db_session, caplog, monkeypatch
):
    from app.services import encryption

    b = book(client)
    emp, digits, formatted = _with_ssn(client, b)
    with caplog.at_level(logging.DEBUG):
        client.get(
            "/api/union/fund-reports/csv", params=_params(b, b["office"], full_ssn=True)
        )
        client.get(
            "/api/union/fund-reports/print",
            params=_params(b, b["office"], full_ssn=True),
        )
        bad = client.get(
            "/api/union/fund-reports/csv",
            params=_params(b, b["office"], full_ssn=True, month="2026-13"),
        )
        assert bad.status_code == 422
        _never_holds(bad.text, digits, formatted)
        # a number under a key this install no longer has: refused by name
        monkeypatch.setattr(
            encryption,
            "_fernets",
            [encryption._derive_fernet(secrets.token_urlsafe(24))],
        )
        r = client.get(
            "/api/union/fund-reports/print",
            params=_params(b, b["office"], full_ssn=True),
        )
        assert r.status_code == 409 and "Uma Example" in r.json()["detail"]
        _never_holds(r.text, digits, formatted)
    logged = "\n".join(x.getMessage() for x in caplog.records) + caplog.text
    _never_holds(logged, digits, formatted)


def test_the_docs_say_it():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog[changelog.index("### Unreleased") :]
    # union payroll is one entry; its fund reports are a part of it
    assert "\n\n**Union Payroll (#1654).**" in unreleased
    assert "\n\n*Fund reports and paying the fund office.* " in unreleased
    feats = (root / "docs/features.md").read_text(encoding="utf-8")
    assert "\n  - **Fund reports and paying the fund office** — " in feats
    for route in (
        "/api/union/fund-reports",
        "/api/union/fund-reports/csv",
        "/api/union/fund-reports/bill",
        "/api/union/locals/{id}/fund-offices",
    ):
        assert f"| `{route}" in feats, route


# ── the printed layout: fund columns in bands, never squeezed ───────────


def _made_up_report(n_funds, members=12, two_ways=True):
    """A report as build() returns it, with made-up funds and members, for
    the printed layout alone."""
    from datetime import date
    from types import SimpleNamespace as NS

    from app.services import union_fund_report as ufr

    words = ["Health and Welfare", "Pension", "Annuity", "Apprenticeship Training"]
    bases = ["hours_worked", "hours_paid", "percent_gross", "hours_worked"]
    cols = [
        {
            "fund_id": i + 1,
            "name": f"{words[i % 4]} {i + 1}",
            "paid_by": "employer",
            "paid_by_words": "Taxed, then deducted",
            "basis": bases[i % 4] if two_ways else "hours_worked",
            "rate_words": "$10.25/hr",
            "total": D("123456.78"),
        }
        for i in range(n_funds)
    ]
    rows = []
    for m in range(members):
        emp = NS(
            id=m + 1,
            first_name="Uma",
            last_name=f"Example{m}",
            ssn_last_four="1234",
            union_member_number=f"M-{m}",
            ssn_enc=None,
        )
        for cid, cname, hours in ((1, "Journeyman", D("160")), (2, "Foreman", D("8"))):
            r = ufr._Row(emp, cid, cname)
            r.hours_worked, r.wages = hours, D("12345.67")
            for c in cols:
                r.amounts[c["fund_id"]] = D("12345.67")
                extra = D("4") if c["basis"] == "hours_paid" else D("0")
                r.reported[c["fund_id"]] = hours + extra
            rows.append(r)
    return {
        "local": NS(union_name="", local_number="10", trade=""),
        "local_name": "Test Local 10",
        "vendor_id": 1,
        "vendor_name": "Test Fund Office",
        "vendor_address": [],
        "no_office_note": "",
        "account_number": "",
        "month": "2026-07",
        "month_words": "July 2026",
        "basis_words": "pay periods ending in the month",
        "prepared": date(2026, 7, 31),
        "runs": [],
        "columns": cols,
        "hours_groups": ufr._hours_groups(cols, rows),
        "rows": rows,
        "shortfalls": [],
        "members": members,
        "missing_full_ssn": 0,
        "total_hours_worked": D("2016"),
        "total_wages": D("296296.08"),
        "total_due": D("1234567.89"),
    }


# Helvetica's advance widths (per 1000 em) for what a figure is made of; the
# bold face has the same figures
_HELV = {**{d: 556 for d in "0123456789"}, "$": 556, ",": 278, ".": 278, "/": 278}
_HELV.update({"h": 556, "r": 333, "-": 333, "X": 667})


def _text_in(text, pt):
    """How wide `text` is in Helvetica at `pt`, in inches."""
    return sum(_HELV[ch] for ch in text) / 1000 * pt / 72


def test_a_figure_and_a_rate_fit_their_columns_at_the_body_size():
    from app.services.union_fund_report import PRINT_WIDTHS

    pad = 6 / 96  # 3px a side
    room = {k: v / 100 - pad for k, v in PRINT_WIDTHS.items()}
    assert _text_in("$123,456.78", 8) <= room["fund"]  # a fund's total, bold
    assert _text_in("$10.25/hr", 7.5) <= room["fund"]  # its rate, on one line
    assert _text_in("$1,234,567.89", 8) <= room["total"]  # the total due
    assert _text_in("$1,234,567.89", 8) <= room["wages"]
    assert _text_in("XXX-XX-1234", 8) <= room["ssn"]
    assert _text_in("1234.50", 8) <= room["hours"]


def test_how_many_bands_for_how_many_funds():
    from app.services.union_fund_report import (
        PAGE_ROOM,
        band_widths,
        first_band_fixed,
        later_band_fixed,
        print_bands,
        PRINT_WIDTHS,
    )

    # 1 Hours reported column, then 2 (the funds count hours two ways)
    expect = {
        1: {1: (False, 1), 2: (True, 1), 5: (True, 1), 6: (True, 2), 7: (True, 2)},
        2: {2: (True, 1), 4: (True, 1), 5: (True, 2), 7: (True, 2)},
    }
    for n_hours, cases in expect.items():
        for n, (landscape, count) in cases.items():
            got = print_bands(n, n_hours)
            assert (got["landscape"], len(got["bands"])) == (landscape, count), n
    for n_hours in (1, 2, 3):
        for n in range(0, 41):
            got = print_bands(n, n_hours)
            bands = got["bands"]
            room = PAGE_ROOM["landscape" if got["landscape"] else "portrait"]
            # every fund in exactly one band, in order
            assert [i for b in bands for i in range(b["start"], b["end"])] == list(
                range(n)
            )
            # the member columns, hours and wages once (first), the row
            # total once (last)
            assert [b["first"] for b in bands] == [True] + [False] * (len(bands) - 1)
            assert [b["last"] for b in bands] == [False] * (len(bands) - 1) + [True]
            # no band wider than the page: no column below its width
            assert all(band_widths(b, n_hours) <= room for b in bands), (n, bands)
            # every band but a lone first one carries a fund
            assert all(b["end"] > b["start"] for b in bands[1:])
            # the fewest bands: one fewer could not hold them
            if len(bands) > 1:
                fund, total = PRINT_WIDTHS["fund"], PRINT_WIDTHS["total"]
                land = PAGE_ROOM["landscape"]
                fewer = (
                    (land - first_band_fixed(n_hours)) // fund
                    + (len(bands) - 3) * ((land - later_band_fixed()) // fund)
                    + (land - later_band_fixed() - total) // fund
                )
                if len(bands) == 2:
                    fewer = (land - first_band_fixed(n_hours) - total) // fund
                assert fewer < n, (n, bands)
                # spread evenly: no later band more than one fund from the
                # next, unless its room ran out
                sizes = [b["end"] - b["start"] for b in bands[1:]]
                assert max(sizes) - min(sizes) <= 1, sizes
    # 16 and 20 funds as the brief drew them
    assert [(b["start"], b["end"]) for b in print_bands(16, 2)["bands"]] == [
        (0, 5),
        (5, 11),
        (11, 16),
    ]
    assert len(print_bands(20, 1)["bands"]) == 3


class _Tables:
    """Each printed table's col widths, header cells and the cells of each
    row (a colspan counted as its columns)."""

    def __init__(self, html):
        from html.parser import HTMLParser

        tables = self.tables = []
        heads = self.heads = []

        class P(HTMLParser):
            def __init__(self):
                super().__init__()
                self.cell = None
                self.band = None

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                if tag == "table":
                    tables.append(
                        {"cols": [], "rows": [], "th": [], "style": a.get("style", "")}
                    )
                elif tag == "col":
                    tables[-1]["cols"].append(a.get("class"))
                elif tag == "tr":
                    tables[-1]["rows"].append(0)
                elif tag in ("td", "th"):
                    tables[-1]["rows"][-1] += int(a.get("colspan", 1))
                    self.cell = tag
                    if tag == "th":
                        tables[-1]["th"].append("")
                elif tag == "div" and a.get("class") == "band-head":
                    self.band = ""

            def handle_endtag(self, tag):
                if tag in ("td", "th"):
                    self.cell = None
                if tag == "div" and self.band is not None:
                    heads.append(self.band.strip())
                    self.band = None

            def handle_data(self, data):
                if self.cell == "th":
                    tables[-1]["th"][-1] += data
                if self.band is not None:
                    self.band += data

        P().feed(html)


def test_the_printed_bands_hold_their_columns(db_session):
    """For 1, 7, 12, 16 and 20 funds and 12 members: one table a band,
    every row as many cells as the band has columns, every column its own
    width from PRINT_WIDTHS, the band as wide as its columns and no wider
    than the page, each band headed with the funds it carries, the row
    total, the Total due and the footer once."""
    from app.services import union_fund_report as ufr

    for n in (1, 7, 12, 16, 20):
        rep = _made_up_report(n)
        n_hours = len(rep["hours_groups"])
        layout = ufr.print_bands(n, n_hours)
        html = ufr.render_html(db_session, rep)
        t = _Tables(html)
        bands = layout["bands"]
        assert len(t.tables) == len(bands), n
        room = ufr.PAGE_ROOM["landscape" if layout["landscape"] else "portrait"]
        assert ('data-print-orientation="landscape"' in html) == layout["landscape"]
        seen = []
        for band, table in zip(bands, t.tables):
            cols = table["cols"]
            assert all(c and c.startswith("c-") for c in cols)
            assert set(table["rows"]) == {len(cols)}, (n, band)
            width = sum(ufr.PRINT_WIDTHS[c[2:]] for c in cols)
            assert width == ufr.band_widths(band, n_hours) <= room
            assert f"width: {width / 100}in" in table["style"]
            assert cols.count("c-fund") == band["end"] - band["start"]
            assert cols.count("c-total") == (1 if band["last"] else 0)
            assert cols.count("c-ssn") == cols.count("c-wages") == int(band["first"])
            names = {c["name"] for c in rep["columns"]}
            seen += [h for h in table["th"] if h in names]
            # Hours reported headings are short: never a fund's name
            for h in table["th"]:
                if h.startswith("Hours reported"):
                    assert h in ("Hours reported",) + tuple(
                        f"Hours reported {x}" for x in "ABC"
                    )
        assert seen == [c["name"] for c in rep["columns"]]  # each fund once
        if len(bands) > 1:
            assert t.heads == [
                f"Funds {b['start'] + 1} to {b['end']} of {n}"
                + (", with each member's total" if b["last"] else "")
                for b in bands
            ]
            assert "Hours reported A: all other funds" in html
        else:
            assert t.heads == []
        assert html.count(">Total<") == 1
        assert html.count("Total due to") == 1
        assert html.count('class="footer"') == 1
        assert html.index("Total due to") > html.rindex("<table")
