"""Union payroll, piece 2 (#1654): a pay run that is not a union one is
figured exactly as it was before union pay existed.

One scenario of ordinary pay runs (hourly time entries with overtime,
double time and a job, a salaried employee, typed hours with a garnishment,
pre-tax, post-tax, employer, loan and job-burden benefit codes, ad-hoc
deductions, a reimbursement, process, void) is run three ways:

  plain            no union local anywhere, Union Payroll off;
  on_no_local      Union Payroll on, a local with a sheet on file, and no
                   employee with a home local;
  off_with_local   Union Payroll off, and the hourly employees DO have a
                   home local and classification on a sheet with funds
                   (their time entries carry a classification too).

Each is compared, figure for figure, with GOLDEN: the same scenario as the
pay run code before union pay (commit 134ebe67) figured it, recorded from
that code and frozen in tests/fixtures/union_pay_unchanged_1654.json. What
is compared: every stub column, the stub's detail (every tax, deduction and
note), each benefit snapshot with its frozen rule, the run totals, every
payroll journal line (account number, debit, credit, words), the burden
job cost lines, the void's reversal, the benefit year-to-date accumulators,
the loan balance and which time entries a run holds.

Every name and number here is made up.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "fixtures" / "union_pay_unchanged_1654.json"


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _emp(client, first, **kw):
    body = {
        "first_name": first,
        "last_name": "Example",
        "pay_type": "hourly",
        "pay_rate": 40,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "WA",
    }
    body.update(kw)
    return _ok(client.post("/api/employees", json=body))


def _code(client, code, **kw):
    body = {
        "code": code,
        "name": kw.pop("name", code.title()),
        "kind": "deduction",
        "category": "pretax",
        "calc_method": "fixed_amount",
        "reduces_federal": True,
        "reduces_state": True,
        "reduces_fica": False,
        "sequence": 100,
    }
    body.update(kw)
    return _ok(client.post("/api/benefits/codes", json=body))


def _enroll(client, emp_id, code_id, **kw):
    return _ok(
        client.post(
            "/api/benefits/enrollments",
            json={"employee_id": emp_id, "benefit_code_id": code_id, **kw},
        )
    )


def _union_local(client):
    """A made-up local with a sheet in force all year, and funds of every
    kind, so a pay run has every reason to read it if it wrongly would."""
    loc = _ok(client.post("/api/union/locals", json={"name": "Test Local 1"}))
    lid = loc["id"]
    jm = _ok(
        client.post(
            f"/api/union/locals/{lid}/classifications",
            json={"name": "Journeyman", "sort_order": 10},
        )
    )
    fm = _ok(
        client.post(
            f"/api/union/locals/{lid}/classifications",
            json={"name": "Foreman", "kind": "foreman", "sort_order": 20},
        )
    )
    funds = [
        _ok(client.post(f"/api/union/locals/{lid}/funds", json=body))
        for body in (
            {"name": "Test Health", "basis": "hours_worked"},
            {"name": "Test Dues", "paid_by": "member", "basis": "percent_gross"},
            {
                "name": "Test Vacation",
                "paid_by": "taxed_then_deducted",
                "basis": "hours_worked",
            },
        )
    ]
    sheet = _ok(
        client.post(
            f"/api/union/locals/{lid}/sheets",
            json={"label": "Test sheet", "effective_from": "2026-01-01"},
        )
    )
    _ok(
        client.put(
            f"/api/union/sheets/{sheet['id']}/grid",
            json={
                "wages": [
                    {
                        "classification_id": jm["id"],
                        "method": "amount",
                        "value": "45.00",
                        "second_wage": "50.00",
                    },
                    {
                        "classification_id": fm["id"],
                        "method": "dollars_over",
                        "value": "5.00",
                        "base_classification_id": jm["id"],
                    },
                ],
                "cells": [
                    {"fund_id": funds[0]["id"], "rate": "10.0000"},
                    {"fund_id": funds[1]["id"], "rate": "2.0000"},
                    {"fund_id": funds[2]["id"], "rate": "3.0000"},
                ],
            },
        )
    )
    return lid, jm, fm


def _entry(client, emp_id, day, union_fields=None, approve=True, **hours):
    body = {"employee_id": emp_id, "date": day, **hours}
    if union_fields:
        body.update(union_fields)
    te = _ok(client.post("/api/time-entries", json=body))
    if approve:
        _ok(client.post(f"/api/time-entries/{te['id']}/submit"))
        _ok(client.post(f"/api/time-entries/{te['id']}/approve", json={}))
    return te


def _d(v):
    return str(Decimal(str(v or 0)).quantize(Decimal("0.01")))


def _snapshot_run(client, db, run_id, names):
    from app.models.accounts import Account
    from app.models.benefits import PayStubBenefit
    from app.models.job_costing import JobCost
    from app.models.payroll import PayRun, PayStub
    from app.models.transactions import Transaction, TransactionLine

    db.expire_all()
    run = db.get(PayRun, run_id)
    numbers = {a.id: a.account_number for a in db.query(Account).all()}
    stubs = {}
    for s in db.query(PayStub).filter(PayStub.pay_run_id == run_id):
        name = names[s.employee_id]
        cols = {
            c: _d(getattr(s, c))
            for c in (
                "hours",
                "regular_hours",
                "overtime_hours",
                "doubletime_hours",
                "gross_pay",
                "federal_tax",
                "state_tax",
                "state_other_employee",
                "ss_tax",
                "medicare_tax",
                "pretax_deductions",
                "posttax_deductions",
                "garnishments",
                "reimbursements",
                "net_pay",
                "employer_ss_tax",
                "employer_medicare_tax",
                "futa_tax",
                "suta_tax",
                "state_other_employer",
                "employer_benefits",
            )
        }
        cols["work_state"] = s.work_state
        # a garnishment's key carries its order's id: kept by its kind
        detail = {
            (k.rsplit(":", 1)[0] if k.startswith("garnishment:") else k): v
            for k, v in json.loads(s.detail_json or "{}").items()
        }
        bens = []
        for b in (
            db.query(PayStubBenefit)
            .filter(PayStubBenefit.pay_stub_id == s.id)
            .order_by(PayStubBenefit.sequence, PayStubBenefit.code)
        ):
            rule = json.loads(b.rule_json or "{}")
            rule["assignment_id"] = rule.get("assignment_id") is not None
            bens.append(
                {
                    "code": b.code,
                    "name": b.name,
                    "kind": b.kind,
                    "category": b.category,
                    "calc_method": b.calc_method,
                    "employee_rate": str(Decimal(str(b.employee_rate))),
                    "employer_rate": str(Decimal(str(b.employer_rate))),
                    "employee_amount": _d(b.employee_amount),
                    "employer_amount": _d(b.employer_amount),
                    "reduces": [b.reduces_federal, b.reduces_state, b.reduces_fica],
                    "expense": numbers.get(b.expense_account_id),
                    "liability": numbers.get(b.liability_account_id),
                    "burden_routing": b.burden_routing,
                    "rule": rule,
                }
            )
        stubs[name] = {"columns": cols, "detail": detail, "benefits": bens}

    def lines(txn_id):
        return sorted(
            [
                numbers.get(ln.account_id),
                _d(ln.debit),
                _d(ln.credit),
                ln.description,
            ]
            for ln in db.query(TransactionLine).filter(
                TransactionLine.transaction_id == txn_id
            )
        )

    out = {
        "status": run.status.value,
        "totals": {
            k: _d(getattr(run, k))
            for k in (
                "total_gross",
                "total_net",
                "total_taxes",
                "total_employer_taxes",
                "total_employer_benefits",
            )
        },
        "stubs": stubs,
        "journal": lines(run.transaction_id) if run.transaction_id else None,
    }
    void = (
        db.query(Transaction)
        .filter(
            Transaction.source_type == "payroll_void", Transaction.source_id == run_id
        )
        .first()
    )
    out["void_journal"] = lines(void.id) if void else None
    if run.burden_job_cost_id:
        jc = db.get(JobCost, run.burden_job_cost_id)
        out["burden"] = sorted(
            [ln.description, _d(ln.amount), numbers.get(ln.credit_account_id)]
            for ln in jc.lines
        )
        out["burden_status"] = jc.status
    else:
        out["burden"] = None
    return out


def scenario(client, db, seed_accounts, seed_customer, variant):
    """Run the scenario for `variant` and return everything it figured."""
    from app.models.benefits import BenefitYTD, EmployeeBenefit
    from app.models.time_entries import TimeEntry

    assert variant in ("plain", "on_no_local", "off_with_local")
    if variant == "on_no_local":
        _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    home = None
    if variant in ("on_no_local", "off_with_local"):
        lid, jm, fm = _union_local(client)
        home = {"union_local_id": lid, "union_classification_id": jm["id"]}

    types = {t["code"]: t for t in _ok(client.post("/api/cost-types/setup-offsets"))}
    _ok(
        client.put(
            f"/api/cost-types/{types['labor']['id']}",
            json={"burden_pct": 20, "burden_method": "payroll"},
        )
    )
    job = _ok(
        client.post(
            "/api/jobs", json={"customer_id": seed_customer.id, "name": "Test Barn"}
        )
    )

    extra = home if variant == "off_with_local" else {}
    hourly = _emp(client, "Hana", pay_rate=40, **extra)
    salaried = _emp(
        client, "Sam", pay_type="salary", pay_rate=78000, pay_frequency="biweekly"
    )
    typed = _emp(client, "Gale", pay_rate=30, work_state="OR", **extra)
    names = {
        hourly["id"]: "Hana",
        salaried["id"]: "Sam",
        typed["id"]: "Gale",
    }

    med = _code(
        client,
        "TMED",
        reduces_fica=True,
        sequence=10,
        rate={"employee_rate": 50},
        liability_account_id=seed_accounts["2380"].id,
    )
    ret = _code(
        client,
        "TRET",
        kind="both",
        calc_method="percent_of_gross",
        employer_calc_method="match_percent",
        sequence=20,
        rate={"employee_rate": 5, "employer_rate": 50, "employer_match_limit_pct": 4},
        expense_account_id=seed_accounts["6150"].id,
        liability_account_id=seed_accounts["2380"].id,
    )
    dues = _code(
        client,
        "TDUES",
        category="posttax",
        reduces_federal=False,
        reduces_state=False,
        sequence=60,
        rate={"employee_rate": 20},
    )
    loan = _code(
        client,
        "TLOAN",
        category="posttax",
        reduces_federal=False,
        reduces_state=False,
        tracks_balance=True,
        sequence=70,
        rate={"employee_rate": 100},
    )
    health = _code(
        client,
        "THLTH",
        kind="benefit",
        burden_routing="job_burden",
        sequence=80,
        rate={"employer_rate": 200},
        expense_account_id=seed_accounts["6150"].id,
        liability_account_id=seed_accounts["2380"].id,
    )
    for code in (med, ret, dues, health):
        _enroll(client, hourly["id"], code["id"])
    loan_enr = _enroll(client, hourly["id"], loan["id"], balance_remaining=150)
    for code in (med, ret):
        _enroll(client, salaried["id"], code["id"])
    _enroll(client, typed["id"], dues["id"])
    _ok(
        client.post(
            "/api/deductions/garnishments",
            json={
                "employee_id": typed["id"],
                "garnishment_type": "creditor",
                "calc_method": "percent_disposable",
                "amount": 25,
                "priority": 1,
            },
        )
    )

    tag = {}
    if variant == "off_with_local":
        # the entries carry a classification and the second-wage flag where
        # the API takes them (after union pay); before it they are not sent
        from app.schemas.time_entries import TimeEntryCreate

        if "union_classification_id" in TimeEntryCreate.model_fields:
            tag = {"union_classification_id": fm["id"], "union_second_wage": True}
    _entry(client, hourly["id"], "2026-07-06", tag, hours_regular=8, job_id=job["id"])
    _entry(client, hourly["id"], "2026-07-07", tag, hours_regular=8, hours_overtime=2)
    _entry(client, hourly["id"], "2026-07-08", tag, hours_regular=6, hours_doubletime=1)
    _entry(client, hourly["id"], "2026-07-09", tag, approve=False, hours_regular=4)

    run1 = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": "2026-07-01",
                "period_end": "2026-07-14",
                "pay_date": "2026-07-17",
                "stubs": [
                    {"employee_id": hourly["id"], "use_time_entries": True},
                    {"employee_id": salaried["id"]},
                    {"employee_id": typed["id"], "hours": 70, "overtime_hours": 4},
                ],
            },
        )
    )
    warnings1 = run1.get("warnings") or []
    _ok(client.post(f"/api/payroll/{run1['id']}/process"))

    run2 = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": "2026-07-15",
                "period_end": "2026-07-28",
                "pay_date": "2026-07-31",
                "stubs": [
                    {
                        "employee_id": hourly["id"],
                        "hours": 80,
                        "pretax_deductions": 5,
                        "posttax_deductions": 10,
                        "reimbursements": 12,
                    },
                    {"employee_id": typed["id"], "gross_override": 1500},
                ],
            },
        )
    )
    _ok(client.post(f"/api/payroll/{run2['id']}/process"))
    _ok(client.post(f"/api/payroll/{run2['id']}/void", params={"confirm": True}))

    db.expire_all()
    ytd = sorted(
        [
            names[r.employee_id],
            r.benefit_code.code,
            _d(r.employee_amount),
            _d(r.employer_amount),
        ]
        for r in db.query(BenefitYTD).all()
        if r.employee_id in names
    )
    entries = sorted(
        [str(t.date), t.pay_run_id == run1["id"], t.pay_run_id is None]
        for t in db.query(TimeEntry).filter(TimeEntry.employee_id == hourly["id"])
    )
    return {
        "run1": _snapshot_run(client, db, run1["id"], names),
        "run1_warnings": warnings1,
        "run2": _snapshot_run(client, db, run2["id"], names),
        "benefit_ytd": ytd,
        "loan_balance": _d(db.get(EmployeeBenefit, loan_enr["id"]).balance_remaining),
        "time_entries": entries,
    }


@pytest.mark.parametrize("variant", ["plain", "on_no_local", "off_with_local"])
def test_a_pay_run_that_is_not_union_is_figured_as_before(
    variant, client, db_session, seed_accounts, seed_customer
):
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    got = scenario(client, db_session, seed_accounts, seed_customer, variant)
    got = json.loads(json.dumps(got))  # the same shapes as the file
    for key in golden:
        assert got[key] == golden[key], key
    assert set(got) == set(golden)
