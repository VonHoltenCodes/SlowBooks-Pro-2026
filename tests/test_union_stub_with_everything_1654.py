"""Union payroll (#1654): ONE union pay stub with everything on it.

A union member with the company's 401(k) (pre-tax, with the employer
match) AND a company health plan deduction, the union's funds of all
three kinds (employer, member, taxed then deducted), a premium per hour
and a non-taxable allowance, working on a job marked for certified
payroll. The stub's deductions, taxable wages, journal entry, year to
date, void, the fund report, the certified payroll week and the stub's
printed lines must all agree with one another.

Every name and number is made up. The union book is Test Local 30 of
tests/test_union_options_1654.py (Journeyman $40; Health $10/hr worked,
Pension $2/hr paid, Annuity 10% of gross, all employer; Dues $1/hr
member) plus Vacation $3/hr worked, taxed then deducted. Extras: Height
$2/hr premium, Parking $10/day not taxable, Board $50/day taxable.
"""

from decimal import Decimal

from app.models.payroll import PayStub
from app.models.transactions import TransactionLine
from app.services import paystub_pdf
from tests.test_union_certified_seam_1654 import certified_job, report
from tests.test_union_options_1654 import _extras, _ok, _post, log, member, mini

D = Decimal


def _code(client, code, **kw):
    body = {
        "code": code,
        "name": kw.pop("name"),
        "kind": "deduction",
        "category": "pretax",
        "calc_method": "fixed_amount",
        "reduces_federal": True,
        "reduces_state": True,
        "reduces_fica": True,
        "sequence": 100,
    }
    body.update(kw)
    return _post(client, "/api/benefits/codes", body)


def _enroll(client, emp_id, code_id, **kw):
    return _post(
        client,
        "/api/benefits/enrollments",
        {"employee_id": emp_id, "benefit_code_id": code_id, **kw},
    )


def _benefits(stub):
    return {b["code"]: b for b in stub["benefits"]}


def test_one_union_stub_with_401k_health_union_funds_premium_allowance_and_certified_payroll(  # noqa: E501
    client, seed_accounts, db_session
):
    m = mini(
        client,
        extra_funds=[("Vacation", "taxed_then_deducted", "hours_worked", "3", {})],
    )
    x = _extras(client, m)
    job = certified_job(client)
    codes = {
        c["code"]: c for c in _ok(client.post("/api/benefits/codes/seed-standard"))
    }
    k401 = codes["401K"]
    health = _code(
        client,
        "HLTHPLAN",
        name="Company Health Plan",
        rate={"employee_rate": 75},
    )
    emp = member(client, m, first_name="Kit")
    _enroll(client, emp["id"], k401["id"], employee_rate=5)
    _enroll(client, emp["id"], health["id"])
    # Monday 8 hours at height with parking; Tuesday 8 and 2 overtime
    log(
        client,
        emp["id"],
        "2026-07-06",
        job_id=job,
        hours_regular=8,
        union_extra_ids=[x["Height"], x["Parking"]],
    )
    log(client, emp["id"], "2026-07-07", job_id=job, hours_regular=8, hours_overtime=2)
    draft = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": "2026-07-05",
                "period_end": "2026-07-11",
                "pay_date": "2026-07-17",
                "stubs": [{"employee_id": emp["id"], "use_time_entries": True}],
            },
        )
    )
    stub = draft["stubs"][0]

    # the gross: wages 16 x 40 + 2 x 60 = 760, Height 8 x 2 = 16, Vacation
    # 18 hours worked x 3 = 54 (taxed, then deducted); Parking is not wages
    assert D(str(stub["gross_pay"])) == D("830.00")
    assert D(str(stub["reimbursements"])) == D("10.00")

    # every deduction is listed: the company's codes and the union's funds
    ben = _benefits(stub)
    assert D(str(ben["401K"]["employee_amount"])) == D("41.50")  # 5% of 830
    # the match: all of the first 3% (24.90), half of the next 2% (8.30)
    assert D(str(ben["401K"]["employer_amount"])) == D("33.20")
    assert D(str(ben["HLTHPLAN"]["employee_amount"])) == D("75.00")
    fund_codes = {
        b["name"]: b for b in stub["benefits"] if b["code"].startswith("UNION-F")
    }
    assert D(str(fund_codes["Dues"]["employee_amount"])) == D("18.00")
    assert D(str(fund_codes["Vacation"]["employee_amount"])) == D("54.00")
    assert D(str(fund_codes["Health"]["employer_amount"])) == D("180.00")
    assert D(str(fund_codes["Pension"]["employer_amount"])) == D("38.00")  # 19 paid
    # Annuity: 10% of the wages, the premium and the vacation (760 + 16 + 54)
    assert D(str(fund_codes["Annuity"]["employer_amount"])) == D("83.00")
    assert D(str(stub["pretax_deductions"])) == D("116.50")
    assert D(str(stub["posttax_deductions"])) == D("72.00")

    # the pre-tax codes reduce taxable wages exactly as for an employee who
    # is not union: the same gross, the same codes, the same taxes (the
    # Washington premiums figured on hours worked are left out: this stub
    # has no hours)
    plain = _post(
        client,
        "/api/employees",
        {
            "first_name": "Pat",
            "last_name": "Example",
            "pay_type": "hourly",
            "pay_rate": 40,
            "pay_frequency": "biweekly",
            "filing_status": "single",
            "work_state": "WA",
        },
    )
    _enroll(client, plain["id"], k401["id"], employee_rate=5)
    _enroll(client, plain["id"], health["id"])
    other = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": "2026-07-05",
                "period_end": "2026-07-11",
                "pay_date": "2026-07-17",
                "stubs": [{"employee_id": plain["id"], "gross_override": 830}],
            },
        )
    )["stubs"][0]
    for k in (
        "federal_tax",
        "state_tax",
        "ss_tax",
        "medicare_tax",
        "pretax_deductions",
    ):
        assert stub[k] == other[k], k
    assert _benefits(other)["401K"]["employer_amount"] == ben["401K"]["employer_amount"]

    # processing: the journal entry balances
    done = _ok(client.post(f"/api/payroll/{draft['id']}/process"))
    lines = (
        db_session.query(TransactionLine)
        .filter(TransactionLine.transaction_id == done["transaction_id"])
        .all()
    )
    dr = sum((D(str(ln.debit or 0)) for ln in lines), D("0"))
    cr = sum((D(str(ln.credit or 0)) for ln in lines), D("0"))
    assert dr == cr and dr > 0

    # year to date: the codes and the funds
    ytd = {
        y["code"]: y
        for y in _ok(client.get(f"/api/benefits/ytd?employee_id={emp['id']}&year=2026"))
    }
    assert D(str(ytd["401K"]["employee_amount"])) == D("41.50")
    assert D(str(ytd["401K"]["employer_amount"])) == D("33.20")
    assert D(str(ytd["HLTHPLAN"]["employee_amount"])) == D("75.00")
    emp_ytd = _ok(client.get(f"/api/employees/{emp['id']}/ytd?year=2026"))
    assert D(str(emp_ytd["gross"])) == D("830.00")

    # the fund report: the union funds only, wages without the allowance
    # or the vacation, the stub's amounts
    rep = _ok(
        client.get(
            f"/api/union/fund-reports?local_id={m['local']}&month=2026-07"
            f"&vendor_id={m['office']}"
        )
    )
    (row,) = [r for r in rep["rows"] if r["kind"] != "subtotal"]
    assert D(str(row["wages"])) == D("776.00")
    cols = {c["name"]: D(str(c["total"])) for c in rep["columns"]}
    assert cols == {
        "Health": D("180.00"),
        "Pension": D("38.00"),
        "Annuity": D("83.00"),
        "Dues": D("18.00"),
        "Vacation": D("54.00"),
    }
    assert "401" not in " ".join(cols) and "Company Health" not in " ".join(cols)

    # the certified payroll week: the gross on the project is the wages and
    # the premium; gross for all work, the deductions and net are the stub's
    week = report(client, job)
    # a row per rate paid: Tuesday at the wage, Monday with Height
    plain_row, height_row = week["lines"]
    assert (plain_row["rate_st"], plain_row["premium"]) == (40, None)
    assert (height_row["rate_st"], height_row["rate_base"]) == (42, 40)
    assert (height_row["premium"], height_row["premium_names"]) == (2, "Height")
    assert (plain_row["gross_project"], height_row["gross_project"]) == (440, 336)
    assert sum(D(str(ln["gross_project"])) for ln in week["lines"]) == D("776.00")
    money = week["lines"][0]["money"]
    assert D(str(money["gross_all_work"])) == D("830.00")
    assert D(str(money["net"])) == D(str(stub["net_pay"]))
    other_names = {o["name"] for o in money["other"]}
    assert {"401(k) Traditional", "Company Health Plan", "Dues", "Vacation"} <= (
        other_names
    )
    allowances = sum(
        D(str(ln["allowance_other"])) + D(str(ln["allowance_taxable"]))
        for ln in week["lines"]
    )
    assert allowances == D("10.00")

    # the stub's printed lines
    row = db_session.get(PayStub, stub["id"])
    earn = {e["label"]: e["amount"] for e in paystub_pdf.union_earning_lines(row)}
    assert sum(earn.values(), D("0")) == D("830.00")
    assert any(lb.startswith("Height, Journeyman") for lb in earn)
    deductions = {d["label"]: d["amount"] for d in paystub_pdf._deduction_lines(row)}
    labels = " | ".join(deductions)
    # the company's codes print by their code, as on every stub; the union
    # funds by the fund's name
    for name in ("401K", "HLTHPLAN", "Dues", "Vacation"):
        assert name in deductions, (name, labels)
    assert deductions["401K"] == D("41.50") and deductions["HLTHPLAN"] == D("75.00")
    assert deductions["Dues"] == D("18.00") and deductions["Vacation"] == D("54.00")
    assert paystub_pdf._addition_lines(row) == [
        {"label": "Parking (1 day, non-taxable)", "amount": D("10.00")}
    ]
    # the employer funds section: the union's funds, never the 401(k) match
    assert paystub_pdf.union_employer_fund_lines(row) == [
        {"label": "Health", "amount": D("180.00")},
        {"label": "Pension", "amount": D("38.00")},
        {"label": "Annuity", "amount": D("83.00")},
    ]

    # the void: year to date goes back, the fund report and the week empty
    _ok(client.post(f"/api/payroll/{draft['id']}/void"))
    ytd = {
        y["code"]: y
        for y in _ok(client.get(f"/api/benefits/ytd?employee_id={emp['id']}&year=2026"))
    }
    for code in ("401K", "HLTHPLAN"):
        got = ytd.get(code) or {"employee_amount": 0, "employer_amount": 0}
        assert got["employee_amount"] == 0 and got["employer_amount"] == 0
    assert _ok(client.get(f"/api/employees/{emp['id']}/ytd?year=2026"))["gross"] == 0
    rep = _ok(
        client.get(
            f"/api/union/fund-reports?local_id={m['local']}&month=2026-07"
            f"&vendor_id={m['office']}"
        )
    )
    assert rep["rows"] == []
    week = report(client, job)
    assert week["lines"] == [] and len(week["unpaid"]) == 2
