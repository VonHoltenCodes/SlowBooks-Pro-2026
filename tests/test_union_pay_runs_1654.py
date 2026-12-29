"""Union payroll, piece 2 (#1654): pay runs from the rate sheets.

With Union Payroll on, an hourly employee with a home local is paid each
time entry at its classification's wage on the sheet in force on the
entry's date; the funds go to the home local, from its sheet that day,
through each fund's managed benefit code (so the GL, year-to-date, the
stub snapshot, job burden and the remittance bill work as for any code).
The stub keeps what a fund report needs. A pay run that is not a union one
is figured exactly as before: tests/test_union_pay_unchanged_1654.py.

The book used here, every name and number made up:

  Test Local 10 (home, association member unless a test says not)
    Journeyman, Foreman ($5 over), Apprentice (50%)
    sheet 1, 2026-07-01 to 2026-07-08: Journeyman $40 (shift $44)
    sheet 2, from 2026-07-09:          Journeyman $42 (shift $46)
    funds, the same rates on both sheets:
      Health     employer  hours_worked        $10/hr, job burden
      Pension    employer  hours_paid          $2/hr
      Annuity    employer  percent_gross       5%, foreman premium left out
      Training   employer  percent_straight    1%, association members only
      Dues       member    percent_gross       2% + $0.25/hr, vacation left out
      Vacation   taxed then deducted, hours    $3/hr
      Assessment member    flat_monthly        $25 a month
  Test Local 20 (another local's area): Wireman $50

  Time, period 2026-07-01 to 2026-07-14, paid 2026-07-17:
    07-06  Journeyman (the default)  8 reg          sheet 1, job Test Barn
    07-07  Foreman                   8 reg + 2 OT   sheet 1
    07-08  Wireman of Local 20       8 reg          wage from Local 20
    07-09  Journeyman, shift wage    6 reg + 1 DT   sheet 2
"""

from datetime import date
from decimal import Decimal

import pytest

from app.models.benefits import BenefitCode, BenefitYTD, PayStubBenefit
from app.models.payroll import PayStub
from app.models.time_entries import TimeEntry
from app.models.transactions import TransactionLine
from app.models.union_payroll import PayStubUnionFund, PayStubUnionWage, UnionFund
from app.services import union_pay
from app.services.payroll_service import calculate_withholdings

D = Decimal


def _ok(r, status=(200, 201)):
    assert r.status_code in ((status,) if isinstance(status, int) else status), r.text
    return r.json()


def _post(client, url, body=None):
    return _ok(client.post(url, json=body or {}))


def _account(client, number, name, kind):
    return _post(
        client,
        "/api/accounts",
        {"account_number": number, "name": name, "account_type": kind},
    )


def _grid(client, sheet_id, wages, cells):
    return _ok(
        client.put(
            f"/api/union/sheets/{sheet_id}/grid", json={"wages": wages, "cells": cells}
        )
    )


def book(client, association=True, journeymen=1, vacation=True):
    """The book above; returns its ids by name."""
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    payable = _account(client, "2395", "Union Funds Payable", "liability")
    fringe = _account(client, "6155", "Union Fringe Expense", "expense")
    office = _post(client, "/api/vendors", {"name": "Test Fund Office"})
    home = _post(
        client,
        "/api/union/locals",
        {"name": "Test Local 10", "association_member": association},
    )
    lid = home["id"]
    jm = _post(
        client,
        f"/api/union/locals/{lid}/classifications",
        {"name": "Journeyman", "sort_order": 10},
    )
    fm = _post(
        client,
        f"/api/union/locals/{lid}/classifications",
        {"name": "Foreman", "kind": "foreman", "sort_order": 20},
    )
    ap = _post(
        client,
        f"/api/union/locals/{lid}/classifications",
        {"name": "Apprentice", "kind": "apprentice", "sort_order": 30},
    )
    if journeymen > 1:
        _post(
            client,
            f"/api/union/locals/{lid}/classifications",
            {"name": "Journeyman B", "sort_order": 15},
        )
    accts = {
        "vendor_id": office["id"],
        "expense_account_id": fringe["id"],
        "liability_account_id": payable["id"],
    }
    specs = [
        ("Health", "employer", "hours_worked", {"burden_routing": "job_burden"}),
        ("Pension", "employer", "hours_paid", {}),
        (
            "Annuity",
            "employer",
            "percent_gross",
            {"percent_includes_foreman_premium": False},
        ),
        ("Training", "employer", "percent_straight_rate", {"association_only": True}),
        ("Dues", "member", "percent_gross", {"percent_includes_vacation": False}),
        ("Vacation", "taxed_then_deducted", "hours_worked", {}),
        ("Assessment", "member", "flat_monthly", {}),
    ]
    funds = {}
    for i, (name, paid_by, basis, extra) in enumerate(specs):
        funds[name] = _post(
            client,
            f"/api/union/locals/{lid}/funds",
            {
                "name": name,
                "paid_by": paid_by,
                "basis": basis,
                "sort_order": (i + 1) * 10,
                **accts,
                **extra,
            },
        )
    if not vacation:
        _ok(
            client.put(
                f"/api/union/funds/{funds['Vacation']['id']}", json={"is_active": False}
            )
        )
    cells = [
        {"fund_id": funds["Health"]["id"], "rate": "10"},
        {"fund_id": funds["Pension"]["id"], "rate": "2"},
        {"fund_id": funds["Annuity"]["id"], "rate": "5"},
        {"fund_id": funds["Training"]["id"], "rate": "1"},
        {"fund_id": funds["Dues"]["id"], "rate": "2", "flat_amount": "0.25"},
        {"fund_id": funds["Vacation"]["id"], "rate": "3"},
        {"fund_id": funds["Assessment"]["id"], "rate": "25"},
    ]

    def wages(jm_wage, jm_shift):
        return [
            {
                "classification_id": jm["id"],
                "method": "amount",
                "value": jm_wage,
                "second_wage": jm_shift,
            },
            {
                "classification_id": fm["id"],
                "method": "dollars_over",
                "value": "5",
                "base_classification_id": jm["id"],
            },
            {
                "classification_id": ap["id"],
                "method": "percent_of",
                "value": "50",
                "base_classification_id": jm["id"],
            },
        ]

    s1 = _post(
        client,
        f"/api/union/locals/{lid}/sheets",
        {"label": "Sheet 1", "effective_from": "2026-07-01"},
    )
    _grid(client, s1["id"], wages("40", "44"), cells)
    s2 = _post(
        client,
        f"/api/union/sheets/{s1['id']}/copy-forward",
        {"effective_from": "2026-07-09", "label": "Sheet 2"},
    )
    _grid(client, s2["id"], wages("42", "46"), cells)

    away = _post(client, "/api/union/locals", {"name": "Test Local 20"})
    wire = _post(
        client,
        f"/api/union/locals/{away['id']}/classifications",
        {"name": "Wireman", "sort_order": 10},
    )
    away_fund = _post(
        client, f"/api/union/locals/{away['id']}/funds", {"name": "Away Health"}
    )
    a1 = _post(
        client,
        f"/api/union/locals/{away['id']}/sheets",
        {"label": "Away sheet", "effective_from": "2026-01-01"},
    )
    _grid(
        client,
        a1["id"],
        [{"classification_id": wire["id"], "method": "amount", "value": "50"}],
        [{"fund_id": away_fund["id"], "rate": "9"}],
    )
    return {
        "local": lid,
        "away": away["id"],
        "jm": jm["id"],
        "fm": fm["id"],
        "ap": ap["id"],
        "wire": wire["id"],
        "s1": s1["id"],
        "s2": s2["id"],
        "funds": {k: v["id"] for k, v in funds.items()},
        "office": office["id"],
        "payable": payable["id"],
        "fringe": fringe["id"],
    }


def worker(client, b, **kw):
    body = {
        "first_name": kw.pop("first_name", "Uma"),
        "last_name": "Example",
        "pay_type": "hourly",
        "pay_rate": 99,  # never used for classified hours
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "WA",
        "union_local_id": b["local"],
        "union_classification_id": b["jm"],
    }
    body.update(kw)
    return _post(client, "/api/employees", body)


def entry(client, emp_id, day, approve=True, **body):
    te = _post(
        client, "/api/time-entries", {"employee_id": emp_id, "date": day, **body}
    )
    if approve:
        _post(client, f"/api/time-entries/{te['id']}/submit")
        _post(client, f"/api/time-entries/{te['id']}/approve")
    return te


def week(client, b, emp_id, job_id=None):
    """The four entries of the book's period."""
    first = {"hours_regular": 8}
    if job_id:
        first["job_id"] = job_id
    return [
        entry(client, emp_id, "2026-07-06", **first),
        entry(
            client,
            emp_id,
            "2026-07-07",
            union_classification_id=b["fm"],
            hours_regular=8,
            hours_overtime=2,
        ),
        entry(
            client,
            emp_id,
            "2026-07-08",
            union_classification_id=b["wire"],
            hours_regular=8,
        ),
        entry(
            client,
            emp_id,
            "2026-07-09",
            union_second_wage=True,
            hours_regular=6,
            hours_doubletime=1,
        ),
    ]


def run(client, emp_id, start="2026-07-01", end="2026-07-14", pay="2026-07-17", **stub):
    body = {
        "period_start": start,
        "period_end": end,
        "pay_date": pay,
        "stubs": [{"employee_id": emp_id, "use_time_entries": True, **stub}],
    }
    return client.post("/api/payroll", json=body)


def _funds(stub):
    out = {}
    for f in stub["union_funds"]:
        t = out.setdefault(f["fund_name"], [D("0"), D("0")])
        t[0] += D(str(f["employee_amount"]))
        t[1] += D(str(f["employer_amount"]))
    return {k: (v[0], v[1]) for k, v in out.items()}


# The hand-figured answers for the book's week (see the module docstring)
WAGES = {
    # classification, local, shift: (reg, ot, dt, wage, amount)
    ("Journeyman", "Test Local 10", False): (8, 0, 0, 40, "320.00"),
    ("Foreman", "Test Local 10", False): (8, 2, 0, 45, "495.00"),  # 45 x 11
    ("Wireman", "Test Local 20", False): (8, 0, 0, 50, "400.00"),
    ("Journeyman", "Test Local 10", True): (6, 0, 1, 46, "368.00"),  # 46 x 8
}
WAGE_TOTAL = D("1583.00")
# Fund groups (home sheet, cell classification):
#   G1 sheet 1 Journeyman: 07-06 (8h at $40) and 07-08 away (8h at $50; the
#      cell is the employee's own Journeyman), 16 worked, 16 weighted
#   G2 sheet 1 Foreman: 10 worked, 11 weighted, at $45 (journeyman $40)
#   G3 sheet 2 Journeyman: 7 worked, 8 weighted, at the shift wage $46
FUNDS = {
    # name: (employee, employer)
    "Vacation": (D("99.00"), D("0")),  # 3 x (16 + 10 + 7)
    "Health": (D("0"), D("330.00")),  # 10 x 33
    "Pension": (D("0"), D("70.00")),  # 2 x (16 + 11 + 8)
    # 5% of gross on the journeyman wage, vacation in:
    #   G1 (320 + 400 + 48) = 768 -> 38.40; G2 (40 x 11 + 30) = 470 -> 23.50;
    #   G3 (368 + 21) = 389 -> 19.45
    "Annuity": (D("0"), D("81.35")),
    # 1% of the straight rate x hours worked, foreman premium in, vacation in:
    #   G1 768 -> 7.68; G2 (45 x 10 + 30) = 480 -> 4.80; G3 (46 x 7 + 21) -> 3.43
    "Training": (D("0"), D("15.91")),
    # 2% of gross with vacation left out, plus $0.25 an hour worked:
    #   G1 14.40 + 4.00; G2 9.90 + 2.50; G3 7.36 + 1.75
    "Dues": (D("39.91"), D("0")),
    "Assessment": (D("25.00"), D("0")),  # once for July
}


@pytest.fixture
def week_run(client, seed_accounts, seed_customer):
    b = book(client)
    job = _post(
        client, "/api/jobs", {"customer_id": seed_customer.id, "name": "Test Barn"}
    )
    emp = worker(client, b)
    entries = week(client, b, emp["id"], job_id=job["id"])
    r = run(client, emp["id"])
    return b, emp, entries, job, r


# ── wages and every basis ───────────────────────────────────────────────


def test_each_entry_is_paid_from_its_sheet_and_every_basis_is_figured(week_run):
    b, emp, entries, job, r = week_run
    pay = _ok(r)
    stub = pay["stubs"][0]
    got = {
        (w["classification_name"], w["local_name"], w["second_wage"]): (
            w["hours_regular"],
            w["hours_overtime"],
            w["hours_doubletime"],
            w["wage"],
            f"{w['amount']:.2f}",
        )
        for w in stub["union_wages"]
    }
    assert got == WAGES
    sheets = {
        w["classification_name"] + str(w["second_wage"]): w["sheet_label"]
        for w in stub["union_wages"]
    }
    assert sheets["JourneymanFalse"] == "Sheet 1"
    assert sheets["JourneymanTrue"] == "Sheet 2"  # the sheet changed mid-period
    assert sheets["WiremanFalse"] == "Away sheet"
    # gross = the wage lines plus the vacation taxed as wages; pay_rate unused
    assert D(str(stub["gross_pay"])) == WAGE_TOTAL + D("99.00")
    assert (
        stub["regular_hours"],
        stub["overtime_hours"],
        stub["doubletime_hours"],
    ) == (30, 2, 1)
    assert _funds(stub) == FUNDS
    # the away local's own funds are never charged: funds go home
    assert {f["local_name"] for f in stub["union_funds"]} == {"Test Local 10"}
    pension = [f for f in stub["union_funds"] if f["fund_name"] == "Pension"]
    assert sorted(f["hours_reported"] for f in pension) == [8, 11, 16]
    assert sorted(f["hours_worked"] for f in pension) == [7, 10, 16]
    annuity = {
        f["classification_name"] + f["sheet_label"]: f
        for f in stub["union_funds"]
        if f["fund_name"] == "Annuity"
    }
    assert annuity["ForemanSheet 1"]["base"] == 470.0  # 40 x 11 + 30 vacation
    assert annuity["ForemanSheet 1"]["rate"] == 5.0
    monthly = [f for f in stub["union_funds"] if f["fund_name"] == "Assessment"]
    assert [m["charge_month"] for m in monthly] == ["2026-07"]
    assert monthly[0]["sheet_label"] == "Sheet 2"  # the last day worked


def test_the_engine_carries_the_funds_as_codes(week_run, db_session):
    b, emp, entries, job, r = week_run
    stub = _ok(r)["stubs"][0]
    by_code = {x["name"]: x for x in stub["benefits"]}
    for name, (ee, er) in FUNDS.items():
        line = by_code[name]
        assert D(str(line["employee_amount"])) == ee, name
        assert D(str(line["employer_amount"])) == er, name
    assert D(str(stub["employer_benefits"])) == sum(er for _, er in FUNDS.values())
    assert D(str(stub["posttax_deductions"])) == D("163.91")  # 99 + 39.91 + 25
    assert D(str(stub["pretax_deductions"])) == 0
    fund = db_session.get(UnionFund, b["funds"]["Health"])
    code = db_session.get(BenefitCode, fund.benefit_code_id)
    assert (code.kind, code.remittance_vendor_id, code.burden_routing) == (
        "benefit",
        b["office"],
        "job_burden",
    )
    snap = db_session.query(PayStubBenefit).filter_by(benefit_code_id=code.id).one()
    assert '"union"' in snap.rule_json and snap.burden_routing == "job_burden"
    ytd = db_session.query(BenefitYTD).filter_by(benefit_code_id=code.id).one()
    assert ytd.employer_amount == D("330.00")


def test_a_fund_code_is_the_funds_and_kept_in_step(client, seed_accounts):
    b = book(client)
    codes = _ok(client.get("/api/benefits/codes?include_inactive=true"))
    assert not [c for c in codes if c["code"].startswith("UNION-F")]
    fid = b["funds"]["Dues"]
    _ok(client.put(f"/api/union/funds/{fid}", json={"name": "Member Dues"}))
    detail = _ok(client.get(f"/api/union/locals/{b['local']}"))
    assert any(f["name"] == "Member Dues" for f in detail["funds"])


def test_a_fund_code_refuses_changes_on_the_benefits_page(
    client, db_session, seed_accounts
):
    b = book(client)
    fund = db_session.get(UnionFund, b["funds"]["Dues"])
    code_id = fund.benefit_code_id
    assert db_session.get(BenefitCode, code_id).name == "Dues"
    for r in (
        client.put(f"/api/benefits/codes/{code_id}", json={"name": "X"}),
        client.delete(f"/api/benefits/codes/{code_id}"),
        client.post(
            f"/api/benefits/codes/{code_id}/rates",
            json={"effective_from": "2026-01-01", "employee_rate": 1},
        ),
    ):
        assert r.status_code == 409, r.text
        assert "union fund Dues of Test Local 10" in r.json()["detail"]
    emp = worker(client, b)
    r = client.post(
        "/api/benefits/enrollments",
        json={"employee_id": emp["id"], "benefit_code_id": code_id},
    )
    assert r.status_code == 409
    _ok(client.put(f"/api/union/funds/{b['funds']['Dues']}", json={"name": "Dues 2"}))
    db_session.expire_all()
    assert db_session.get(BenefitCode, code_id).name == "Dues 2"


# ── who pays ────────────────────────────────────────────────────────────


def test_taxed_then_deducted_is_taxed_as_wages_and_the_check_moves_by_the_tax(
    client, seed_accounts
):
    b = book(client)
    emp = worker(client, b)
    week(client, b, emp["id"])
    with_vac = _ok(run(client, emp["id"]))["stubs"][0]

    # the same week with the vacation fund turned off, for a second employee
    _ok(
        client.put(
            f"/api/union/funds/{b['funds']['Vacation']}", json={"is_active": False}
        )
    )
    other = worker(client, b, first_name="Vic")
    week(client, b, other["id"])
    without = _ok(run(client, other["id"], pay="2026-07-18"))["stubs"][0]

    gw, gwo = D(str(with_vac["gross_pay"])), D(str(without["gross_pay"]))
    assert gw - gwo == D("99.00")
    tax = lambda s: sum(  # noqa: E731
        D(str(s[k]))
        for k in (
            "federal_tax",
            "state_tax",
            "state_other_employee",
            "ss_tax",
            "medicare_tax",
        )
    )
    # every tax was figured on the gross with the vacation in it
    expect = calculate_withholdings(
        gw, pay_frequency="biweekly", work_state="WA", year=2026, hours=D("33")
    )
    assert D(str(with_vac["ss_tax"])) == expect["ss"]
    assert D(str(with_vac["medicare_tax"])) == expect["medicare"]
    assert D(str(with_vac["federal_tax"])) == expect["federal"]
    # the vacation is deducted in full; the check differs only by the tax on it
    # (the Annuity fund counts vacation, but that is the employer's)
    assert D(str(with_vac["net_pay"])) - D(str(without["net_pay"])) == -(
        tax(with_vac) - tax(without)
    )
    assert _funds(with_vac)["Vacation"] == (D("99.00"), D("0"))
    assert "Vacation" not in _funds(without)


def test_the_gl_entry_balances_and_hits_the_funds_accounts(
    week_run, client, db_session, seed_accounts
):
    b, emp, entries, job, r = week_run
    pay = _ok(r)
    proc = _post(client, f"/api/payroll/{pay['id']}/process")
    lines = (
        db_session.query(TransactionLine)
        .filter_by(transaction_id=proc["transaction_id"])
        .all()
    )
    dr = sum(D(str(ln.debit or 0)) for ln in lines)
    cr = sum(D(str(ln.credit or 0)) for ln in lines)
    assert dr == cr
    by = {}
    for ln in lines:
        t = by.setdefault(ln.account_id, [D("0"), D("0")])
        t[0] += D(str(ln.debit or 0))
        t[1] += D(str(ln.credit or 0))
    employer = sum(er for _, er in FUNDS.values())
    employee = sum(ee for ee, _ in FUNDS.values())
    # employer funds: DR the fund's expense; every fund: CR its liability
    assert by[b["fringe"]] == [employer, D("0")]
    assert by[b["payable"]] == [D("0"), employer + employee]
    # the vacation is in the wages debited (taxed as wages)
    assert by[seed_accounts["6110"].id][0] == WAGE_TOTAL + D("99.00")


def test_employer_funds_routed_to_jobs_go_out_as_burden(
    client, seed_accounts, seed_customer, db_session
):
    types = {t["code"]: t for t in _post(client, "/api/cost-types/setup-offsets")}
    _ok(
        client.put(
            f"/api/cost-types/{types['labor']['id']}",
            json={"burden_pct": 20, "burden_method": "payroll"},
        )
    )
    b = book(client)
    job = _post(
        client, "/api/jobs", {"customer_id": seed_customer.id, "name": "Test Barn"}
    )
    emp = worker(client, b)
    week(client, b, emp["id"], job_id=job["id"])
    pay = _ok(run(client, emp["id"]))
    proc = _post(client, f"/api/payroll/{pay['id']}/process")
    assert proc["burden_job_cost_id"]
    jc = _ok(client.get(f"/api/job-costs/{proc['burden_job_cost_id']}"))
    health = [
        ln for ln in jc["lines"] if ln["description"].startswith("Labor burden: Health")
    ]
    # 8 of the 35 cost hours (OT 1.5x, DT 2x) were on the job
    assert len(health) == 1 and health[0]["job_id"] == job["id"]
    assert abs(D(str(health[0]["amount"])) - D("330") * 8 / 35) < D("0.01")
    # the pool funds stay in the pool
    assert not [
        ln
        for ln in jc["lines"]
        if ln["description"].startswith("Labor burden: Pension")
    ]


def test_the_remittance_names_each_fund_for_the_fund_office(week_run, client):
    b, emp, entries, job, r = week_run
    pay = _ok(r)
    _post(client, f"/api/payroll/{pay['id']}/process")
    rows = _ok(
        client.get("/api/benefits/remittance?start_date=2026-07-01&end_date=2026-07-31")
    )["rows"]
    office = {x["name"]: x for x in rows if x["vendor_id"] == b["office"]}
    assert set(office) == set(FUNDS)
    assert D(str(office["Dues"]["total"])) == D("39.91")
    bill = client.post(
        "/api/benefits/remittance/bill",
        json={
            "vendor_id": b["office"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-31",
        },
    )
    assert bill.status_code == 201, bill.text


# ── the cases the brief names ───────────────────────────────────────────


def test_a_day_with_no_sheet_in_force_is_refused_in_a_sentence(
    client, seed_accounts, db_session
):
    b = book(client)
    emp = worker(client, b)
    entry(client, emp["id"], "2026-06-30", hours_regular=8)
    entry(client, emp["id"], "2026-07-06", hours_regular=8)
    r = run(client, emp["id"], start="2026-06-28")
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "Uma Example's time on 2026-06-30 can't be paid: Test Local 10 has no "
        "rate sheet in force that day. Enter or extend its sheet under Union "
        "Payroll, or change the entry's classification."
    )
    # nothing was written
    assert db_session.query(PayStub).count() == 0
    assert (
        db_session.query(TimeEntry).filter(TimeEntry.pay_run_id.isnot(None)).count()
        == 0
    )


def test_a_shift_mark_with_no_second_wage_is_refused(client, seed_accounts):
    b = book(client)
    emp = worker(client, b)
    entry(
        client,
        emp["id"],
        "2026-07-06",
        union_classification_id=b["fm"],
        union_second_wage=False,
        hours_regular=8,
    )
    entry(
        client,
        emp["id"],
        "2026-07-07",
        union_classification_id=b["wire"],
        union_second_wage=True,
        hours_regular=8,
    )
    r = run(client, emp["id"])
    assert r.status_code == 422
    assert (
        "Uma Example's time on 2026-07-07 is marked shift or off-hours work, but Wireman has no second wage"
        in r.json()["detail"]
    )


def test_the_foreman_premium_left_out_needs_one_journeyman(client, seed_accounts):
    b = book(client, journeymen=2)
    emp = worker(client, b)
    entry(
        client,
        emp["id"],
        "2026-07-07",
        union_classification_id=b["fm"],
        hours_regular=8,
    )
    r = run(client, emp["id"])
    assert r.status_code == 422
    assert r.json()["detail"].startswith(
        "Uma Example's time on 2026-07-07 can't be figured: the Annuity fund of "
        "Test Local 10 is a percent taken on the journeyman wage (foreman premium "
        "left out), and Test Local 10 has 2 classifications of the kind journeyman."
    )
    # a journeyman's own week needs no journeyman lookup
    other = worker(client, b, first_name="Ned")
    entry(client, other["id"], "2026-07-06", hours_regular=8)
    _ok(run(client, other["id"]))


def test_a_foreman_with_the_premium_counted_takes_his_own_wage(client, seed_accounts):
    b = book(client)
    _ok(
        client.put(
            f"/api/union/funds/{b['funds']['Annuity']}",
            json={"percent_includes_foreman_premium": True},
        )
    )
    emp = worker(client, b)
    entry(
        client,
        emp["id"],
        "2026-07-07",
        union_classification_id=b["fm"],
        hours_regular=8,
        hours_overtime=2,
    )
    stub = _ok(run(client, emp["id"]))["stubs"][0]
    # 5% of (45 x 11 + 30 vacation) = 26.25 (was 23.50 on the journeyman wage)
    assert _funds(stub)["Annuity"] == (D("0"), D("26.25"))


def test_association_only_funds_follow_the_locals_flag(client, seed_accounts):
    b = book(client, association=False)
    emp = worker(client, b)
    entry(client, emp["id"], "2026-07-06", hours_regular=8)
    stub = _ok(run(client, emp["id"]))["stubs"][0]
    assert "Training" not in _funds(stub)
    _ok(
        client.put(f"/api/union/locals/{b['local']}", json={"association_member": True})
    )
    other = worker(client, b, first_name="Ann")
    entry(client, other["id"], "2026-07-06", hours_regular=8)
    stub = _ok(run(client, other["id"]))["stubs"][0]
    # 1% of (40 x 8 + 24 vacation)
    assert _funds(stub)["Training"] == (D("0"), D("3.44"))


def test_the_monthly_fund_charges_once_a_month_and_a_void_gives_it_back(
    client, seed_accounts, db_session
):
    b = book(client)
    emp = worker(client, b)
    entry(client, emp["id"], "2026-07-06", hours_regular=8)
    first = _ok(run(client, emp["id"]))
    assert _funds(first["stubs"][0])["Assessment"] == (D("25.00"), D("0"))
    _post(client, f"/api/payroll/{first['id']}/process")

    entry(client, emp["id"], "2026-07-20", hours_regular=8)
    second = _ok(
        run(client, emp["id"], start="2026-07-15", end="2026-07-28", pay="2026-07-31")
    )
    assert "Assessment" not in _funds(second["stubs"][0])  # July is charged
    assert union_pay.monthly_charged(
        db_session, emp["id"], b["funds"]["Assessment"], "2026-07"
    )

    # August is another month
    entry(client, emp["id"], "2026-08-03", hours_regular=8)
    third = _ok(
        run(client, emp["id"], start="2026-07-29", end="2026-08-11", pay="2026-08-14")
    )
    assert _funds(third["stubs"][0])["Assessment"] == (D("25.00"), D("0"))

    # voiding July's charging run gives July back: the next July run charges
    assert client.delete(f"/api/payroll/{second['id']}").status_code == 200
    _ok(client.post(f"/api/payroll/{first['id']}/void", params={"confirm": True}))
    assert not union_pay.monthly_charged(
        db_session, emp["id"], b["funds"]["Assessment"], "2026-07"
    )
    again = _ok(
        run(client, emp["id"], start="2026-07-01", end="2026-07-28", pay="2026-07-31")
    )
    stub = again["stubs"][0]
    assert _funds(stub)["Assessment"] == (D("25.00"), D("0"))
    assert stub["hours"] == 16  # both July entries, freed by the void and the discard


def test_process_then_void_restores_everything(week_run, client, db_session):
    b, emp, entries, job, r = week_run
    pay = _ok(r)
    _post(client, f"/api/payroll/{pay['id']}/process")
    held = db_session.query(TimeEntry).filter(TimeEntry.pay_run_id == pay["id"]).count()
    assert held == 4
    codes = [
        db_session.get(UnionFund, fid).benefit_code_id for fid in b["funds"].values()
    ]
    assert (
        db_session.query(BenefitYTD)
        .filter(BenefitYTD.benefit_code_id.in_(codes))
        .count()
        == 7
    )

    _ok(client.post(f"/api/payroll/{pay['id']}/void", params={"confirm": True}))
    db_session.expire_all()
    assert (
        db_session.query(TimeEntry).filter(TimeEntry.pay_run_id.isnot(None)).count()
        == 0
    )
    assert (
        db_session.query(BenefitYTD)
        .filter(BenefitYTD.benefit_code_id.in_(codes))
        .count()
        == 0
    )
    assert not union_pay.monthly_charged(
        db_session, emp["id"], b["funds"]["Assessment"], "2026-07"
    )
    # the snapshots stay with the void run, as a benefit's do
    stub_id = pay["stubs"][0]["id"]
    assert db_session.query(PayStubUnionFund).filter_by(pay_stub_id=stub_id).count() > 0
    assert (
        db_session.query(PayStubUnionWage).filter_by(pay_stub_id=stub_id).count() == 4
    )
    # and the week is paid again in a new run, the same
    again = _ok(run(client, emp["id"]))["stubs"][0]
    assert _funds(again) == FUNDS


def test_a_discarded_draft_takes_its_lines_with_it(week_run, client, db_session):
    b, emp, entries, job, r = week_run
    pay = _ok(r)
    stub_id = pay["stubs"][0]["id"]
    assert client.delete(f"/api/payroll/{pay['id']}").status_code == 200
    assert (
        db_session.query(PayStubUnionFund).filter_by(pay_stub_id=stub_id).count() == 0
    )
    assert (
        db_session.query(PayStubUnionWage).filter_by(pay_stub_id=stub_id).count() == 0
    )
    assert not union_pay.monthly_charged(
        db_session, emp["id"], b["funds"]["Assessment"], "2026-07"
    )


def test_typed_hours_are_the_employees_classification_on_the_last_day(
    client, seed_accounts
):
    b = book(client)
    emp = worker(client, b)
    pay = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-07-01",
            "period_end": "2026-07-14",
            "pay_date": "2026-07-17",
            "stubs": [{"employee_id": emp["id"], "hours": 10, "overtime_hours": 2}],
        },
    )
    stub = _ok(pay)["stubs"][0]
    [w] = stub["union_wages"]
    # the period's last day is on sheet 2: $42, 8 reg + 2 OT
    assert (w["sheet_label"], w["wage"], w["amount"]) == ("Sheet 2", 42.0, 462.0)


def test_with_the_switch_off_a_union_employee_is_paid_as_before(client, seed_accounts):
    b = book(client)
    _ok(client.put("/api/settings", json={"feature_union_payroll": "false"}))
    emp = worker(client, b)
    te = entry(client, emp["id"], "2026-07-06", hours_regular=8)
    assert te["union_classification_id"] is None  # no default with it off
    stub = _ok(run(client, emp["id"]))["stubs"][0]
    assert stub["gross_pay"] == 792.0  # 8 x the employee's own $99
    assert stub["union_wages"] == [] and stub["union_funds"] == []


# ── time entries ────────────────────────────────────────────────────────


def test_a_time_entry_takes_the_employees_classification_and_checks_its_own(
    client, seed_accounts
):
    b = book(client)
    emp = worker(client, b)
    te = _post(
        client,
        "/api/time-entries",
        {"employee_id": emp["id"], "date": "2026-07-06", "hours_regular": 8},
    )
    assert te["union_classification_id"] == b["jm"]
    assert te["union_classification_name"] == "Journeyman (Test Local 10)"
    assert te["union_second_wage"] is False
    te = _post(
        client,
        "/api/time-entries",
        {
            "employee_id": emp["id"],
            "date": "2026-07-06",
            "hours_regular": 8,
            "union_classification_id": b["wire"],
            "union_second_wage": True,
        },
    )
    assert te["union_classification_name"] == "Wireman (Test Local 20)"
    upd = _ok(
        client.put(
            f"/api/time-entries/{te['id']}", json={"union_classification_id": b["fm"]}
        )
    )
    assert (
        upd["union_classification_id"] == b["fm"] and upd["union_second_wage"] is True
    )
    r = client.put(
        f"/api/time-entries/{te['id']}", json={"union_classification_id": 999999}
    )
    assert r.status_code == 422 and "is not on file" in r.json()["detail"]
    plain = _post(
        client,
        "/api/employees",
        {
            "first_name": "Pat",
            "last_name": "Plain",
            "pay_type": "hourly",
            "pay_rate": 20,
        },
    )
    r = client.post(
        "/api/time-entries",
        json={
            "employee_id": plain["id"],
            "date": "2026-07-06",
            "hours_regular": 8,
            "union_classification_id": b["jm"],
        },
    )
    assert r.status_code == 422
    assert r.json()["detail"].startswith("Pat Plain has no home local")
    # a plain employee's entry gets no classification
    te = _post(
        client,
        "/api/time-entries",
        {"employee_id": plain["id"], "date": "2026-07-06", "hours_regular": 8},
    )
    assert te["union_classification_id"] is None


def test_what_a_stub_was_paid_from_cannot_be_deleted(week_run, client):
    b, emp, entries, job, r = week_run
    _ok(r)
    assert client.delete(f"/api/union/sheets/{b['s1']}").status_code == 409
    assert (
        "pay stubs were paid or charged from it"
        in client.delete(f"/api/union/sheets/{b['s2']}").json()["detail"]
    )
    r2 = client.delete(f"/api/union/classifications/{b['wire']}")
    assert r2.status_code == 409


# ── the pay stub PDF ────────────────────────────────────────────────────


def test_the_pay_stub_lists_wages_by_classification_and_deductions_by_fund(
    week_run, client, db_session
):
    from app.services.paystub_pdf import _deduction_lines, union_earning_lines

    b, emp, entries, job, r = week_run
    pay = _ok(r)
    _post(client, f"/api/payroll/{pay['id']}/process")
    stub = db_session.get(PayStub, pay["stubs"][0]["id"])
    earn = union_earning_lines(stub)
    labels = [e["label"] for e in earn]
    assert "Foreman (Test Local 10): 8.00 reg, 2.00 OT hrs at $45.00" in labels
    assert (
        "Journeyman (Test Local 10, shift wage): 6.00 reg, 1.00 DT hrs at $46.00"
        in labels
    )
    assert "Wireman (Test Local 20): 8.00 reg hrs at $50.00" in labels
    assert "Vacation (taxed, then deducted)" in labels
    assert sum(e["amount"] for e in earn) == D(str(stub.gross_pay))
    ded = {d["label"]: d["amount"] for d in _deduction_lines(stub)}
    assert ded["Dues"] == D("39.91") and ded["Vacation"] == D("99.00")
    assert ded["Assessment"] == D("25.00")
    # employer contributions are not the employee's deductions
    assert "Health" not in ded and "Pension" not in ded
    pdf = client.get(f"/api/payroll/{pay['id']}/paystub/{stub.id}")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_the_money_rounds_per_line_to_the_cent():
    w = union_pay.Work(date(2026, 7, 6), None, False, D("7.25"), D("0.5"), D("0"))
    assert w.worked == D("7.75") and w.weighted == D("8.00")
