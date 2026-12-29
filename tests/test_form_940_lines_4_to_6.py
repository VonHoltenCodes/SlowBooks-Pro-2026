"""Form 940 lines 4, 5 and 6 are figured apart, with the boxes 4a to 4e that
apply.

Line 4 is what FUTA exempts by kind, line 5 each employee's pay over $7,000
after that, and line 6 the two together, which is what SlowBooks Pro printed
as one figure on line 4. Nothing else on the form moves. The kinds are the
ones the 2026 Instructions for Form 940 name for line 4. Every name and
number is made up."""

import re
from decimal import Decimal as D

import pytest

from app.models.benefits import BenefitCode
from app.models.document_audit import DocumentAudit
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import employer_block
from app.services.tax_forms import form_940
from app.services.tax_forms.form_940 import (
    compute_940,
    with_line_8_accrued,
    without_lines_4_to_6,
)
from tests.test_earnings_types_1690 import kind, line, make, process
from tests.test_form_940_employer_paid import MATCH
from tests.test_non_cash_earnings_1729 import life, premium, salaried
from tests.test_payroll_opening_ytd import _opening, _put
from tests.test_w2_box12_1728 import _code, _enroll

SECTION_125 = {
    "category": "pretax",
    "reduces_federal": True,
    "reduces_state": True,
    "reduces_fica": True,
}
NEW_KEYS = {
    "line_4_exempt_payments",
    "line_4_boxes",
    "line_5_over_wage_base",
    "line_6_subtotal",
    "opening_payments_undivided",
}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _paid(client, *emps, month="07", **stub):
    run = make(client, [{"employee_id": e, **stub} for e in emps], month=month)
    process(client, run)


def _f940(db):
    """The year's figures, with what is true of every 940 checked."""
    db.expire_all()
    f = compute_940(db, 2026)
    line_4, line_5 = f["line_4_exempt_payments"], f["line_5_over_wage_base"]
    assert line_4 + line_5 == f["line_6_subtotal"] == f["exempt_payments"]
    assert f["total_payments"] - f["line_6_subtotal"] == f["futa_taxable_wages"]
    assert sum(b["amount"] for b in f["line_4_boxes"]) == line_4
    for b in f["line_4_boxes"]:
        assert sum(p["amount"] for p in b["payments"]) == b["amount"] > 0
    return f


def _boxes(f):
    return {
        b["box"]: {p["name"]: p["amount"] for p in b["payments"]}
        for b in f["line_4_boxes"]
    }


def _open(client, emp, *rows, **kw):
    """An opening balance with benefit rows of (code, employee, employer)."""
    benefits = [
        {"benefit_code_id": c["id"], "employee_amount": e, "employer_amount": r}
        for c, e, r in rows
    ]
    body = _opening(benefits=benefits, **kw)
    r = _put(client, emp, body)
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------
# Lines 4 and 5
# ---------------------------------------------------------------------------
def test_with_nothing_exempt_no_box_is_checked(client, db_session):
    emp = salaried(client)
    _paid(client, emp)
    f = _f940(db_session)
    assert f["line_4_exempt_payments"] == f["line_5_over_wage_base"] == 0
    assert f["line_4_boxes"] == []


def test_line_5_is_each_employees_pay_over_the_base(client, db_session):
    """Two paid $8,000.00 and one paid $2,000.00: $1,000.00 over, twice."""
    lena, omar, ida = (salaried(client, n) for n in ("Lena", "Omar", "Ida"))
    for month in ("02", "05", "08", "11"):
        _paid(client, lena, omar, month=month)
    _paid(client, ida)
    f = _f940(db_session)
    assert f["futa_taxable_wages"] == D("16000.00")
    assert f["line_5_over_wage_base"] == D("2000.00")
    assert f["line_4_exempt_payments"] == 0 and f["line_4_boxes"] == []


def test_exempt_pay_comes_off_before_the_7000(client, db_session):
    """Four paychecks of $2,000.00, $100.00 of each Section 125, $50.00 of
    each a 401(k) deferral, which FUTA taxes, and $300.00 the company paid."""
    emp = salaried(client)
    _enroll(client, emp, _code(client, "PREMIUM", 100, 300, **SECTION_125))
    deferral = {**MATCH, "calc_method": "fixed_amount", "employer_calc_method": None}
    _enroll(client, emp, _code(client, "K401", 50, 0, **deferral))
    for month in ("02", "05", "08", "11"):
        _paid(client, emp, month=month)
    f = _f940(db_session)
    assert f["total_payments"] == D("9200.00")
    assert _boxes(f) == {"4a": {"Premium": D("1600.00")}}
    assert f["line_5_over_wage_base"] == D("600.00")  # 7,600 - 7,000
    assert f["futa_taxable_wages"] == D("7000.00")


# ---------------------------------------------------------------------------
# The boxes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "code, body, box",
    [
        ("K401", {"w2_box12_employee": "D"}, "4c"),
        ("K403", {"w2_box12_employee": "E"}, "4c"),
        ("SIRA", {"w2_box12_employee": "S"}, "4c"),
        ("ROTH", {"w2_box12_employee": "AA"}, "4c"),
        ("SAVER", {"w2_box12_employee": "W", "w2_box12_employer": "W"}, "4a"),
        ("COVER", {"w2_box12_employer": "DD"}, "4a"),
        ("LIFE", {"w2_box12_employer": "C"}, "4b"),
        ("ADOPT", {"w2_box12_employer": "T"}, "4e"),
        ("CAFE", SECTION_125, "4a"),
        ("HEALTH_ER", {}, "4a"),
        ("GTL", {}, "4b"),
        ("401K", {}, "4c"),
        ("SIMPLE", {}, "4c"),
        # its name is not a kind: the worksheet prints it beside Other
        ("PENSION", {}, "4e"),
    ],
)
def test_what_the_employer_pays_is_in_the_box_of_its_kind(
    client, db_session, code, body, box
):
    emp = salaried(client)
    _enroll(client, emp, _code(client, code, 0, 80, **body))
    _paid(client, emp)
    f = _f940(db_session)
    assert _boxes(f) == {box: {code.title(): D("80.00")}}
    assert f["line_4_boxes"][0]["name"] == form_940.BOX_NAMES[box]


def test_group_life_taxed_and_not_paid_in_cash(client, db_session):
    """Exempt from FUTA, box 4b; subject to it, no exempt payment at all."""
    lena, omar = salaried(client), salaried(client, "Omar")
    _enroll(client, lena, life(client, w2_box12_employer="C"))
    subject = life(client, "GTLY", w2_box12_employer="C", employer_subject_futa=True)
    _enroll(client, omar, subject)
    _paid(client, lena, omar)
    f = _f940(db_session)
    assert f["total_payments"] == D("4200.00")
    assert _boxes(f) == {"4b": {"Group Life": D("100.00")}}


def test_earnings_futa_does_not_apply_to(client, db_session):
    emp = salaried(client)
    health = premium(client, "Owner's premium")
    award = kind(client, "Award", "typed", non_cash=True, subject_futa=False)
    duty = kind(client, "Jury duty", "typed", subject_futa=False)
    taxed = kind(client, "Bonus", "typed")
    earnings = [
        line(health, amount=500),
        line(award, amount=40),
        line(duty, amount=60),
        line(taxed, amount=70),
    ]
    _paid(client, emp, earnings=earnings)
    f = _f940(db_session)
    assert _boxes(f) == {
        "4a": {"Owner's premium": D("500.00")},
        "4e": {"Award": D("40.00"), "Jury duty": D("60.00")},
    }
    assert f["futa_taxable_wages"] == D("2070.00")


# ---------------------------------------------------------------------------
# Opening balances: a gross, and FUTA wages capped at the base
# ---------------------------------------------------------------------------
def test_an_opening_under_the_base_had_nothing_over_it(client, db_session):
    """$5,000.00 gross and $4,500.00 of FUTA wages; $300.00 of the difference
    is a Section 125 row and nothing says what the rest was. The $4,000.00
    paid here fills the base and goes $1,500.00 over it."""
    emp = salaried(client)
    cafe = _code(client, "CAFE", 0, 0, **SECTION_125)
    _open(client, emp, (cafe, 300, 25), gross=5000, futa_wages=4500, net=4000)
    _paid(client, emp, month="07")
    _paid(client, emp, month="08")
    f = _f940(db_session)
    assert _boxes(f) == {
        "4a": {"Cafe": D("325.00")},
        "4e": {form_940._KIND_NOT_ENTERED: D("200.00")},
    }
    assert f["line_5_over_wage_base"] == D("1500.00")
    assert f["opening_payments_undivided"] == 0


def test_an_opening_at_the_base_says_what_cannot_be_divided(client, db_session):
    """$30,000.00 gross, $7,000.00 of FUTA wages, and rows for $1,000.00 of
    Section 125 and $70.00 of taxable group life: the other $21,930.00 may
    have exempt pay in it that was not entered. The 401(k) deferral's row is
    not exempt, and its match is."""
    emp = salaried(client)
    cafe = _code(client, "CAFE", 0, 0, **SECTION_125)
    plan = _code(client, "K401", 0, 0, w2_box12_employee="D", **MATCH)
    gtl = life(client, w2_box12_employer="C")
    _open(client, emp, (cafe, 1000, 0), (plan, 500, 400), (gtl, 0, 70))
    _paid(client, emp)
    f = _f940(db_session)
    assert f["total_payments"] == D("32400.00")
    assert _boxes(f) == {
        "4a": {"Cafe": D("1000.00")},
        "4b": {"Group Life": D("70.00")},
        "4c": {"K401": D("400.00")},
    }
    assert f["opening_payments_undivided"] == D("21930.00")
    assert f["line_5_over_wage_base"] == D("23930.00")
    assert f["futa_taxable_wages"] == D("7000.00")


def test_an_opening_that_comes_out_exactly_has_nothing_undivided(client, db_session):
    cafe = _code(client, "CAFE", 0, 0, **SECTION_125)
    for name, gross, row in (("Lena", 7000, 0), ("Omar", 7200, 200)):
        rows = [(cafe, row, 0)] if row else []
        _open(client, salaried(client, name), *rows, gross=gross, net=5000)
    f = _f940(db_session)
    assert f["line_4_exempt_payments"] == D("200.00")
    assert f["line_5_over_wage_base"] == f["opening_payments_undivided"] == 0


def test_an_opening_with_more_futa_wages_than_gross_is_said(
    client, db_session, monkeypatch
):
    _open(client, salaried(client), gross=5000, net=4000)
    f = _f940(db_session)
    assert f["opening_payments_undivided"] == D("-2000.00")
    assert f["line_4_boxes"] == []
    assert "more FUTA wages than gross pay, which takes $2,000.00 off line 5" in (
        _printed(db_session, monkeypatch)
    )


# ---------------------------------------------------------------------------
# The JSON and the worksheet
# ---------------------------------------------------------------------------
def _printed(db, monkeypatch):
    """The worksheet's text."""
    monkeypatch.setattr(form_940, "render_pdf", lambda html, **kw: html.encode())
    html = form_940.generate_940_pdf(db, 2026, {"name": "Example Co"}).decode()
    body = re.sub(r"<[^>]+>", " ", html.split("<body>")[1])
    return " ".join(body.replace("&#39;", "'").split())


def test_both_routes_carry_the_lines(client, db_session):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "K401", 0, 80, w2_box12_employee="D"))
    _paid(client, emp)
    got = client.get("/api/tax-forms/940?year=2026").json()
    form = client.post("/api/payroll/forms/940/2026").json()
    for key in NEW_KEYS - {"line_4_boxes"}:
        assert D(str(got[key])) == D(form[key]), key
    assert form["line_4_exempt_payments"] == form["line_6_subtotal"] == "80.00"
    assert form["line_4_boxes"] == [
        {
            "box": "4c",
            "name": "Retirement/Pension",
            "amount": "80.00",
            "payments": [{"name": "K401", "amount": "80.00"}],
        }
    ]
    assert [b["box"] for b in got["line_4_boxes"]] == ["4c"]


def test_the_worksheet_prints_the_lines_in_the_forms_order(
    client, db_session, monkeypatch
):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "K401", 0, 80, w2_box12_employee="D"))
    _enroll(client, emp, _code(client, "PENSION", 0, 20))
    for month in ("02", "05", "08", "11"):
        _paid(client, emp, month=month)
    text = _printed(db_session, monkeypatch)
    assert (
        "3 Total payments to all employees $8,400.00 "
        "4 Payments exempt from FUTA tax; check 4c Retirement/Pension (K401), "
        "4e Other (Pension) $400.00 "
        "5 Payments to each employee in excess of $7,000 $1,000.00 "
        "6 Subtotal (line 4 + line 5) $1,400.00 "
        "7 Total taxable FUTA wages $7,000.00"
    ) in text
    assert "opening balances" not in text


def test_the_worksheet_says_what_an_opening_could_not_divide(
    client, db_session, monkeypatch
):
    _open(client, salaried(client))
    text = _printed(db_session, monkeypatch)
    assert "Line 5 includes $23,000.00 from opening balances" in text
    assert "move it from line 5 to line 4" in text


# ---------------------------------------------------------------------------
# Form history's Check
# ---------------------------------------------------------------------------
def _earlier(figures):
    """Figures as a release before line 8 was line 7 times 0.006 had them
    (#1925): no 940 with lines 4 and 5 as one figure was generated since."""
    return with_line_8_accrued(figures)


def _generated(db, figures):
    row = DocumentAudit(
        doc_type="940",
        doc_key="yr2026",
        content_hash=form_content_hash(employer_block(db), figures),
    )
    db.add(row)
    db.commit()
    return f"/api/document-audits/{row.id}/check"


def test_the_earlier_figures_have_none_of_the_new_keys(client, db_session):
    emp = salaried(client)
    _paid(client, emp)
    now = _f940(db_session)
    assert NEW_KEYS <= now.keys()
    for before in (
        without_lines_4_to_6(now),
        compute_940(db_session, 2026, employer_paid=False),
        compute_940(db_session, 2026, legacy=True),
    ):
        assert before.keys() == now.keys() - NEW_KEYS


def test_a_940_generated_with_one_figure_still_matches(client, db_session):
    emp = salaried(client)
    _enroll(client, emp, _code(client, "K401", 0, 80, w2_box12_employee="D"))
    for month in ("02", "05", "08", "11"):
        _paid(client, emp, month=month)
    path = _generated(db_session, _earlier(without_lines_4_to_6(_f940(db_session))))
    body = client.get(path).json()
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert "line 4 is $320.00 and line 5 is $1,000.00" in body["message"]
    assert "Lines 3 and 4 now also have" not in body["message"]

    # one from before the employer's payments were on it: both are said
    path = _generated(
        db_session, _earlier(compute_940(db_session, 2026, employer_paid=False))
    )
    body = client.get(path).json()
    assert body["matches"] is True
    assert "$320.00 on each" in body["message"]
    assert "line 5 is $1,000.00" in body["message"]

    _paid(client, emp, month="12")
    assert client.get(path).json()["matches"] is False


def test_a_940_with_nothing_exempt_checks_plainly(client, db_session):
    _paid(client, salaried(client))
    path = _generated(db_session, _earlier(without_lines_4_to_6(_f940(db_session))))
    body = client.get(path).json()
    assert body["matches"] is True
    assert body["message"].endswith("the same as when it was generated.")


def test_a_940_generated_now_differs_when_a_code_changes_kind(client, db_session):
    emp = salaried(client)
    code = _code(client, "PLAN", 0, 80)
    _enroll(client, emp, code)
    _paid(client, emp)
    path = _generated(db_session, _f940(db_session))
    body = client.get(path).json()
    assert body["matches"] is True and "line 4 is" not in body["message"]
    db_session.get(BenefitCode, code["id"]).w2_box12_employee = "D"
    db_session.commit()
    assert [b["box"] for b in _f940(db_session)["line_4_boxes"]] == ["4c"]
    body = client.get(path).json()
    assert body["matches"] is False
    assert "or a benefit code's name or settings" in body["message"]
