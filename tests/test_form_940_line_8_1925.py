"""Form 940 line 8 is line 7 times 0.006, rounded once (#1925).

The form defines line 8 as line 7 times 0.006. SlowBooks Pro added up each
paycheck's FUTA tax instead, each already rounded to the cent, so line 8
could be a few cents from the form's own arithmetic. What the paychecks
accrued is still told (`futa_tax_accrued`): the books' FUTA payable account
has that sum. Every name and number is made up."""

import re
from decimal import Decimal as D

import pytest

from app.models.document_audit import DocumentAudit
from app.models.payroll import PayStub
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import employer_block
from app.services.payroll_service import FUTA_EFFECTIVE_RATE
from app.services.settings_service import set_setting
from app.services.tax_forms import form_940
from app.services.tax_forms.form_940 import (
    compute_940,
    with_line_8_accrued,
    without_lines_4_to_6,
)
from tests.test_form_940_credit_reduction import _employee, _run
from tests.test_form_940_employer_paid import MATCH
from tests.test_form_940_lines_4_to_6 import NEW_KEYS, SECTION_125
from tests.test_w2_box12_1728 import _code, _enroll


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _two_paychecks(client, state="WA"):
    """Two paychecks of $1,000.75: each accrues 6.0045, which is $6.00, so
    $12.00 together; line 7 is $2,001.50, and times 0.006 is 12.009."""
    emp = _employee(client, state)["id"]
    _run(client, emp, "2026-01-09", "1000.75")
    _run(client, emp, "2026-01-23", "1000.75")
    return emp


def _f940(db, **kw):
    db.expire_all()
    return compute_940(db, 2026, **kw)


def _printed(db, monkeypatch):
    """The worksheet's text."""
    monkeypatch.setattr(form_940, "render_pdf", lambda html, **kw: html.encode())
    html = form_940.generate_940_pdf(db, 2026, {"name": "Example Co"}).decode()
    body = re.sub(r"<[^>]+>", " ", html.split("<body>")[1])
    return " ".join(body.replace("&#39;", "'").split())


def _generated(db, figures):
    row = DocumentAudit(
        doc_type="940",
        doc_key="yr2026",
        content_hash=form_content_hash(employer_block(db), figures),
    )
    db.add(row)
    db.commit()
    return f"/api/document-audits/{row.id}/check"


# ---------------------------------------------------------------------------
# The figures
# ---------------------------------------------------------------------------
def test_the_rate_is_the_forms():
    assert FUTA_EFFECTIVE_RATE == D("0.006")


def test_line_8_is_line_7_times_the_rate_and_not_the_paychecks_sum(client, db_session):
    _two_paychecks(client)
    stubs = [s.futa_tax for s in db_session.query(PayStub)]
    assert stubs == [D("6.00"), D("6.00")]
    f = _f940(db_session)
    assert f["futa_taxable_wages"] == D("2001.50")
    assert f["total_futa_tax"] == D("12.01")
    assert f["futa_tax_accrued"] == D("12.00")
    assert "total_futa_tax_after_adjustments" not in f


def test_the_paychecks_can_accrue_more_than_line_8(client, db_session):
    # 1,001.00 accrues 6.006, which is $6.01; three are $18.03, and line 7
    # times 0.006 is 18.018
    emp = _employee(client, "WA")["id"]
    for pay in ("2026-01-09", "2026-01-23", "2026-02-06"):
        _run(client, emp, pay, 1001)
    f = _f940(db_session)
    assert f["futa_taxable_wages"] == D("3003.00")
    assert f["total_futa_tax"] == D("18.02")
    assert f["futa_tax_accrued"] == D("18.03")


def test_line_12_follows_line_8_in_a_credit_reduction_state(client, db_session):
    set_setting(db_session, "company_state", "CA")
    db_session.commit()
    _two_paychecks(client, "CA")
    f = _f940(db_session)
    assert f["total_futa_tax"] == D("12.01")
    assert f["futa_tax_accrued"] == D("12.00")
    # line 11: 2,001.50 x 0.015 = 30.0225
    assert f["credit_reduction"] == D("30.02")
    assert f["total_futa_tax_after_adjustments"] == D("42.03")


def test_both_are_the_same_when_no_paycheck_rounded(client, db_session):
    emp = _employee(client, "WA")["id"]
    _run(client, emp, "2026-01-09", 4000)
    _run(client, emp, "2026-01-23", 4000)
    f = _f940(db_session)
    assert f["futa_taxable_wages"] == D("7000.00")
    assert f["total_futa_tax"] == f["futa_tax_accrued"] == D("42.00")


# ---------------------------------------------------------------------------
# The JSON and the worksheet
# ---------------------------------------------------------------------------
def test_both_routes_carry_line_8_and_what_was_accrued(client, db_session):
    set_setting(db_session, "company_state", "CA")
    db_session.commit()
    _two_paychecks(client, "CA")
    got = client.get("/api/tax-forms/940?year=2026").json()
    assert D(str(got["total_futa_tax"])) == D("12.01")
    assert D(str(got["futa_tax_accrued"])) == D("12.00")
    assert D(str(got["total_futa_tax_after_adjustments"])) == D("42.03")
    form = client.post("/api/payroll/forms/940/2026").json()
    assert form["box_1"] == "2001.50"
    assert form["box_2"] == "12.01"
    assert form["futa_tax_accrued"] == "12.00"
    assert form["total_futa_tax_after_adjustments"] == "42.03"


def test_the_older_route_has_line_8_for_line_12_with_no_reduction(client, db_session):
    _two_paychecks(client)
    form = client.post("/api/payroll/forms/940/2026").json()
    assert form["total_futa_tax_after_adjustments"] == form["box_2"] == "12.01"
    assert form["futa_tax_accrued"] == "12.00"


def test_the_worksheet_says_what_the_paychecks_accrued(client, db_session, monkeypatch):
    _two_paychecks(client)
    text = _printed(db_session, monkeypatch)
    assert "8 FUTA tax for the year $12.01" in text
    assert (
        "The year's paychecks accrued $12.00 of FUTA tax, $0.01 less than line "
        "8. Each paycheck's tax is rounded to the cent; line 8 is line 7 times "
        "0.006, rounded once."
    ) in text


def test_the_worksheet_says_more_when_they_accrued_more(
    client, db_session, monkeypatch
):
    emp = _employee(client, "WA")["id"]
    for pay in ("2026-01-09", "2026-01-23", "2026-02-06"):
        _run(client, emp, pay, 1001)
    text = _printed(db_session, monkeypatch)
    assert "accrued $18.03 of FUTA tax, $0.01 more than line 8." in text


def test_the_worksheet_says_nothing_when_they_agree(client, db_session, monkeypatch):
    emp = _employee(client, "WA")["id"]
    _run(client, emp, "2026-01-09", 4000)
    text = _printed(db_session, monkeypatch)
    assert "8 FUTA tax for the year $24.00" in text
    assert "accrued" not in text and "rounded" not in text


# ---------------------------------------------------------------------------
# Form history's Check
# ---------------------------------------------------------------------------
LINE_8 = (
    "SlowBooks Pro figures line 8 differently now: line 7 times 0.006, rounded "
    "once, which is $12.01. It was generated with the FUTA tax of each "
    "paycheck, each rounded to the cent, added up, which is $12.00."
)


def test_the_earlier_figures_are_what_a_release_before_had(client, db_session):
    """Built here by hand from the pay stubs, not by the function Check
    uses: line 8 their sum, and no figure beside it."""
    _two_paychecks(client)
    now = _f940(db_session)
    by_hand = {k: v for k, v in now.items() if k != "futa_tax_accrued"}
    by_hand["total_futa_tax"] = sum(
        (s.futa_tax for s in db_session.query(PayStub)), D("0")
    )
    assert by_hand["total_futa_tax"] == D("12.00")
    assert with_line_8_accrued(now) == by_hand
    for before in (
        without_lines_4_to_6(with_line_8_accrued(now)),
        with_line_8_accrued(_f940(db_session, employer_paid=False)),
        with_line_8_accrued(_f940(db_session, legacy=True)),
    ):
        assert before.keys() == now.keys() - NEW_KEYS - {"futa_tax_accrued"}
        assert before["total_futa_tax"] == D("12.00")


def test_a_940_generated_before_still_matches_and_says_line_8(client, db_session):
    emp = _two_paychecks(client)
    path = _generated(db_session, with_line_8_accrued(_f940(db_session)))
    body = client.get(path).json()
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert body["message"].endswith("as they were when it was generated. " + LINE_8)
    assert "Line 12" not in body["message"]
    # a pay run added since is still a change to the books
    _run(client, emp, "2026-02-06", "1000.75")
    body = client.get(path).json()
    assert body["matches"] is False and "line 8" not in body["message"]


def test_a_940_generated_before_checks_plainly_when_line_8_did_not_move(
    client, db_session
):
    emp = _employee(client, "WA")["id"]
    _run(client, emp, "2026-01-09", 4000)
    now = _f940(db_session)
    assert now["total_futa_tax"] == now["futa_tax_accrued"]
    path = _generated(db_session, with_line_8_accrued(now))
    body = client.get(path).json()
    assert body["matches"] is True
    assert body["message"].endswith("the same as when it was generated.")
    assert "line 8" not in body["message"]


def test_a_940_generated_today_matches_plainly(client, db_session):
    _two_paychecks(client)
    path = _generated(db_session, _f940(db_session))
    body = client.get(path).json()
    assert body["matches"] is True
    assert body["message"].endswith("the same as when it was generated.")


def test_line_12_is_said_with_line_8_in_a_credit_reduction_state(client, db_session):
    set_setting(db_session, "company_state", "CA")
    db_session.commit()
    _two_paychecks(client, "CA")
    before = with_line_8_accrued(_f940(db_session))
    assert before["total_futa_tax_after_adjustments"] == D("42.02")
    body = client.get(_generated(db_session, before)).json()
    assert body["matches"] is True
    assert LINE_8 + " Line 12 follows line 8: it is $42.03, and was $42.02." in (
        body["message"]
    )


def test_each_earlier_940_still_matches_with_line_8_moved(client, db_session):
    """One with lines 4 and 5 as one figure and one without the employer's
    benefit payments: each says line 8 with what else it was generated
    without, and neither says the tax is unchanged."""
    emp = _two_paychecks(client)
    _enroll(client, emp, _code(client, "K401", 5, 100, **MATCH))
    _run(client, emp, "2026-02-06", "1000.75")
    now = _f940(db_session)
    assert now["total_futa_tax"] == D("18.01")
    assert now["futa_tax_accrued"] == D("18.00")
    assert now["line_4_exempt_payments"] > 0
    line_8 = LINE_8.replace("12.01", "18.01").replace("12.00", "18.00")

    one_figure = without_lines_4_to_6(with_line_8_accrued(now))
    body = client.get(_generated(db_session, one_figure)).json()
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert line_8 + " The form now has lines 4, 5 and 6 apart" in body["message"]
    assert "Lines 3 and 4 now also have" not in body["message"]
    assert "No tax on the form changes" not in body["message"]

    no_employer = with_line_8_accrued(_f940(db_session, employer_paid=False))
    assert no_employer != one_figure
    body = client.get(_generated(db_session, no_employer)).json()
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert line_8 + " Lines 3 and 4 now also have" in body["message"]
    assert "The taxable wages are the same. The form now has" in body["message"]
    assert "and the tax are the same" not in body["message"]
    assert "No tax on the form changes" not in body["message"]


def test_a_940_from_before_2_29_still_matches(client, db_session):
    """Figured with each paycheck's gross toward the wage base, and line 8
    what the paychecks accrued."""
    emp = _two_paychecks(client)
    _enroll(client, emp, _code(client, "PLAN", 10, 0, **SECTION_125))
    _run(client, emp, "2026-02-06", "1000.75")
    legacy = with_line_8_accrued(_f940(db_session, legacy=True))
    now = _f940(db_session)
    assert legacy["futa_taxable_wages"] > now["futa_taxable_wages"]
    assert legacy["total_futa_tax"] == now["futa_tax_accrued"]
    assert "futa_tax_accrued" not in legacy
    body = client.get(_generated(db_session, legacy)).json()
    assert body["matches"] is True and body["figured_before_2_29"] is True
    assert "figures this form differently now" in body["message"]


def test_an_earlier_940_matches_under_an_earlier_company_name(client, db_session):
    _two_paychecks(client)
    before = with_line_8_accrued(_f940(db_session))
    r = client.put("/api/settings", json={"company_name": "Example Co"})
    assert r.status_code == 200, r.text
    path = _generated(db_session, before)
    r = client.put("/api/settings", json={"company_name": "Example Company"})
    assert r.status_code == 200, r.text
    body = client.get(path).json()
    assert body["matches"] is False and body["employer_changed"] is True
    assert "the figures are as they were. " + LINE_8 in body["message"]
