"""Form 940 lines 3 and 4 have what the employer pays into employees'
benefits.

Line 3 is every payment for employees' services "even if the payments
aren't taxable for FUTA", and its instructions name employer contributions
to a 401(k) plan and health benefits; line 4 takes the exempt ones off
again. So both rise by the same amount and the taxable wages, the tax and
the credit reduction do not move. Every name and number is made up."""

from decimal import Decimal as D

import pytest

from app.models.document_audit import DocumentAudit
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import employer_block
from app.services.tax_forms.form_940 import (
    compute_940,
    with_line_8_accrued,
    without_lines_4_to_6,
)
from tests.test_earnings_types_1690 import make, process
from tests.test_non_cash_earnings_1729 import life, salaried
from tests.test_payroll_opening_ytd import _opening, _put
from tests.test_w2_box12_1728 import _code, _enroll

TAX_LINES = (
    "num_employees",
    "futa_taxable_wages",
    "total_futa_tax",
    "credit_reduction",
    "total_futa_tax_after_adjustments",
)
MATCH = {
    "category": "pretax",
    "calc_method": "percent_of_gross",
    "employer_calc_method": "match_percent",
    "reduces_federal": True,
    "reduces_state": True,
}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _paid(client, *emps, month="07"):
    run = make(client, [{"employee_id": e} for e in emps], month=month)
    process(client, run)


def _f940(db, **kw):
    db.expire_all()
    return compute_940(db, 2026, **kw)


def _tax(figures):
    return {k: figures.get(k) for k in TAX_LINES}


def test_a_401k_match_is_on_line_3_and_comes_off_on_line_4(client, db_session):
    """$2,000.00 a paycheck, 5% deferred, matched dollar for dollar to 3%."""
    client.put("/api/settings", json={"company_state": "CA"})  # line 11 as well
    emp = salaried(client)
    plan = _code(client, "K401", 5, 100, **MATCH)
    rate = {"effective_from": "2026-01-01", "employee_rate": 5, "employer_rate": 100}
    r = client.post(
        f"/api/benefits/codes/{plan['id']}/rates",
        json={**rate, "employer_match_limit_pct": 3},
    )
    assert r.status_code == 201, r.text
    _enroll(client, emp, plan)
    _paid(client, emp)
    f = _f940(db_session)
    assert f["total_payments"] == D("2060.00")
    assert f["exempt_payments"] == D("60.00")
    assert f["futa_taxable_wages"] == D("2000.00")
    assert f["credit_reduction"] == D("30.00")
    assert _tax(f) == _tax(_f940(db_session, employer_paid=False))

    # the page, the pack's route and the JSON form answer the same
    got = client.get("/api/tax-forms/940?year=2026").json()
    form = client.post("/api/payroll/forms/940/2026").json()
    assert D(str(got["total_payments"])) == D(form["total_payments"]) == 2060
    assert D(str(got["exempt_payments"])) == D(form["exempt_payments"]) == 60


def test_every_employer_paid_benefit_counts_over_the_base_too(client, db_session):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "HEALTH", 0, 300))
    for month in ("02", "05", "08", "11"):
        _paid(client, emp, month=month)
    f = _f940(db_session)
    assert f["total_payments"] == D("9200.00")  # 4 x 2,300
    assert f["futa_taxable_wages"] == D("7000.00")
    assert f["exempt_payments"] == D("2200.00")


def test_a_taxable_employer_benefit_is_counted_once(client, db_session):
    """Already on line 3 as wages not paid in cash (#1729)."""
    emp = salaried(client)
    _enroll(client, emp, life(client))
    _paid(client, emp)
    f = _f940(db_session)
    assert f["total_payments"] == D("2100.00")
    assert f["exempt_payments"] == D("100.00")


def test_an_opening_balances_employer_amounts_count(client, db_session):
    emp = salaried(client)
    plan = _code(client, "PLAN", 50, 40)
    taxable = life(client)  # in the opening's gross, as any taxable pay is
    benefits = [
        {"benefit_code_id": plan["id"], "employee_amount": 500, "employer_amount": 400},
        {"benefit_code_id": taxable["id"], "employer_amount": 70},
    ]
    r = _put(client, emp, _opening(benefits=benefits))
    assert r.status_code == 200, r.text
    f = _f940(db_session)
    assert f["total_payments"] == D("30400.00")
    assert f["exempt_payments"] == D("23400.00")
    assert _tax(f) == _tax(_f940(db_session, employer_paid=False))


def test_with_no_employer_paid_benefit_nothing_changes(client, db_session):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "PLAN", 100, 0, category="pretax"))
    _paid(client, emp)
    now = without_lines_4_to_6(_f940(db_session))
    assert now == _f940(db_session, employer_paid=False)


def test_a_940_generated_without_them_still_matches(client, db_session):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "HEALTH", 0, 300))
    _paid(client, emp)
    # as the release had it: line 8 was what the paychecks accrued (#1925)
    figures = with_line_8_accrued(_f940(db_session, employer_paid=False))
    row = DocumentAudit(
        doc_type="940",
        doc_key="yr2026",
        content_hash=form_content_hash(employer_block(db_session), figures),
    )
    db_session.add(row)
    db_session.commit()
    path = f"/api/document-audits/{row.id}/check"
    body = client.get(path).json()
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert "$300.00" in body["message"]
    # a pay run added since is still a change to the books, and says no more
    _paid(client, emp, month="08")
    body = client.get(path).json()
    assert body["matches"] is False and "box 12" not in body["message"]
