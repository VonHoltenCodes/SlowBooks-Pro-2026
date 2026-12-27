"""Form 941 line 2 is what goes in box 1 of the W-2s.

The form's instructions: "Enter amounts on line 2 that would also be included
in box 1 of your employees' Forms W-2." Pre-tax 401(k), 403(b) and SIMPLE
deferrals, Section 125 premiums and HSA amounts are therefore not on it; a
Roth contribution, a shareholder's health premium and taxable employer
benefits are. Every name and number here is made up."""

from decimal import Decimal as D

import pytest

from app.models.document_audit import DocumentAudit
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import employer_block
from app.services.tax_forms.form_941 import (
    compute_941,
    without_line_1,
    without_months,
)
from app.services.tax_forms.w2_w3 import compute_w3
from tests.test_non_cash_earnings_1729 import life, premium, salaried
from tests.test_earnings_types_1690 import kind, line, make, process
from tests.test_payroll_opening_quarters import _may_switch, _put
from tests.test_w2_box12_1728 import _code, _enroll

MONTHS = ("02", "05", "08", "11")  # a pay date in each quarter
INCOME_ONLY = {"category": "pretax", "reduces_federal": True, "reduces_state": True}
CAFETERIA = {**INCOME_ONLY, "reduces_fica": True}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _year(client, emp, **stub):
    for month in MONTHS:
        process(client, make(client, [{"employee_id": emp, **stub}], month=month))


def _quarters(db):
    db.expire_all()
    return [compute_941(db, 2026, q) for q in (1, 2, 3, 4)]


def _line_2(db):
    return [q["total_wages"] for q in _quarters(db)]


def _w3(db):
    return compute_w3(db, 2026)


def test_a_401k_deferral_is_left_out_of_line_2_and_stays_in_5a_and_5c(
    client, db_session
):
    emp = salaried(client)  # $2,000.00 a paycheck
    _enroll(client, emp, _code(client, "K401", 200, **INCOME_ONLY))
    _year(client, emp)
    for q in _quarters(db_session):
        assert q["total_wages"] == D("1800.00")
        assert q["social_security_wages"] == q["medicare_wages"] == D("2000.00")
    assert _w3(db_session)["box1_federal_wages"] == D("7200.00")


@pytest.mark.parametrize(
    "treatment, line_2",
    [
        (INCOME_ONLY, "1900.00"),  # 401(k), 403(b), SIMPLE
        (CAFETERIA, "1900.00"),  # Section 125 premium, HSA
        ({"category": "posttax"}, "2000.00"),  # Roth
    ],
)
def test_each_kind_of_deduction(client, db_session, treatment, line_2):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "PLAN", 100, **treatment))
    _year(client, emp)
    assert _line_2(db_session) == [D(line_2)] * 4
    assert _w3(db_session)["box1_federal_wages"] == 4 * D(line_2)


def test_the_four_quarters_equal_the_w3s_box_1(client, db_session):
    """Everything at once: each kind of pre-tax amount, one typed on the
    run, Roth, a shareholder's premium, a taxable employer benefit, an
    earnings type income tax does not apply to, and an opening balance."""
    lena, omar = salaried(client), salaried(client, "Omar", scorp_shareholder=False)
    for code, kw in (
        ("K401", INCOME_ONLY),
        ("S125", CAFETERIA),
        ("HSA2", CAFETERIA),
        ("ROTH2", {"category": "posttax"}),
    ):
        _enroll(client, lena, _code(client, code, 100.25, **kw))
    _enroll(client, lena, life(client))  # $100.00 taxable to the employee
    exempt = kind(client, "Per Diem", "typed", subject_federal=False)
    _year(
        client,
        lena,
        pretax_deductions=30,
        earnings=[
            line(premium(client), amount=400),
            line(exempt, amount=55),
        ],
    )
    assert _put(client, omar, _may_switch()).status_code == 200
    process(client, make(client, [{"employee_id": omar}], month="08"))

    line_2 = _line_2(db_session)
    # 2,000 - 3 x 100.25 - 30 + 100 + 400, and Omar's opening net of pre-tax
    lenas = D("2169.25")
    assert line_2 == [lenas + 17100, lenas + 8550, lenas + 2000, lenas]
    assert sum(line_2) == _w3(db_session)["box1_federal_wages"]


# --- Form history's Check --------------------------------------------------
@pytest.mark.parametrize("strip", ["as is", "no months", "no line 1"])
def test_a_941_generated_with_line_2_before_deductions_still_matches(
    client, db_session, strip
):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "K401", 200, **INCOME_ONLY))
    _year(client, emp)
    figures = compute_941(db_session, 2026, 1, pretax_on_line_2=True)
    assert figures["total_wages"] == D("2000.00")
    if strip != "as is":
        figures = without_months(figures)
    if strip == "no line 1":
        figures = without_line_1(figures)
    row = DocumentAudit(
        doc_type="941",
        doc_key="yr2026-q1",
        content_hash=form_content_hash(employer_block(db_session), figures),
    )
    db_session.add(row)
    db_session.commit()
    body = client.get(f"/api/document-audits/{row.id}/check").json()
    assert body["matches"] is True
    assert "which is $1,800.00" in body["message"]
    assert "which is $2,000.00" in body["message"]
    assert ("tax by month" in body["message"]) is (strip != "as is")


def test_a_941_from_before_2_29_still_matches(client, db_session):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "K401", 200, **INCOME_ONLY))
    _year(client, emp)
    legacy = compute_941(db_session, 2026, 1, legacy=True)
    assert legacy["total_wages"] == D("2000.00")
