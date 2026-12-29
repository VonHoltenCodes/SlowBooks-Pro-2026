"""Line 16 of Form 941 (#1753): the quarter's liability by month, for a
monthly schedule depositor. The month is the pay date's, and the three add up
to line 12, less an opening balance's tax, which has no month."""

import re
from decimal import Decimal

import pytest

from app.models.document_audit import DocumentAudit
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import employer_block
from app.services.tax_forms import form_941
from app.services.tax_forms.form_941 import compute_941, without_months


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _employee(client, first="Jordan"):
    r = client.post(
        "/api/employees",
        json={
            "first_name": first,
            "last_name": "Example",
            "pay_type": "salary",
            "pay_rate": 48000,
            "work_state": "TX",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _run(client, start, end, pay, *emp_ids, gross=4000, process=True):
    r = client.post(
        "/api/payroll",
        json={
            "period_start": start,
            "period_end": end,
            "pay_date": pay,
            "stubs": [{"employee_id": e, "gross_override": gross} for e in emp_ids],
        },
    )
    assert r.status_code == 201, r.text
    if process:
        p = client.post(f"/api/payroll/{r.json()['id']}/process")
        assert p.status_code == 200, p.text
    return r.json()["id"]


def _opening(client, emp_id):
    """Q1 from the old system: $400.00 of federal and FICA tax in all."""
    r = client.put(
        f"/api/employees/{emp_id}/opening-ytd",
        json={
            "year": 2026,
            "as_of": "2026-01-31",
            "quarters": [
                {
                    "quarter": 1,
                    "gross": 1000,
                    "federal_tax": 247,
                    "ss_wages": 1000,
                    "ss_tax": 62,
                    "employer_ss_tax": 62,
                    "medicare_wages": 1000,
                    "medicare_tax": 14.5,
                    "employer_medicare_tax": 14.5,
                    "futa_wages": 1000,
                    "net": 676.5,
                }
            ],
        },
    )
    assert r.status_code == 200, r.text


def _q(client, quarter=1, year=2026):
    r = client.get(f"/api/tax-forms/941?year={year}&quarter={quarter}")
    assert r.status_code == 200, r.text
    body = r.json()
    months = [Decimal(str(m)) for m in body["month_liability"]]
    opening = Decimal(str(body["opening_liability"]))
    # what every quarter must hold to
    assert sum(months) + opening == Decimal(str(body["total_tax_liability"]))
    return months, opening


def _taxes(client, run_id):
    """The run's tax liability, from its own stubs."""
    return sum(
        Decimal(str(stub[field]))
        for stub in client.get(f"/api/payroll/{run_id}").json()["stubs"]
        for field in (
            "federal_tax",
            "ss_tax",
            "employer_ss_tax",
            "medicare_tax",
            "employer_medicare_tax",
        )
    )


def _text(monkeypatch, client, quarter=1):
    monkeypatch.setattr(form_941, "render_pdf", lambda html, **kw: html.encode())
    r = client.get(f"/api/tax-forms/941/pdf?year=2026&quarter={quarter}")
    assert r.status_code == 200, r.text
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))


# --- the figures -----------------------------------------------------------
def test_each_month_is_what_its_pay_runs_owe(client):
    stays, left = _employee(client), _employee(client, "Casey")
    jan = _run(client, "2026-01-01", "2026-01-31", "2026-01-31", stays, left)
    feb = _run(client, "2026-02-01", "2026-02-28", "2026-02-28", stays, gross=5000)
    mar1 = _run(client, "2026-03-01", "2026-03-15", "2026-03-15", stays, gross=1777.77)
    mar2 = _run(client, "2026-03-16", "2026-03-31", "2026-03-31", stays, gross=2333.33)
    months, opening = _q(client)
    assert months == [
        _taxes(client, jan),
        _taxes(client, feb),
        _taxes(client, mar1) + _taxes(client, mar2),
    ]
    assert all(m > 0 for m in months) and opening == 0


@pytest.mark.parametrize("quarter", [1, 2, 3, 4])
def test_the_months_are_the_quarters_own(client, quarter):
    """Paid on the quarter's first and last day: its first and third month."""
    first = 3 * quarter - 2
    last_day = {1: 31, 2: 30, 3: 30, 4: 31}[quarter]
    emp = _employee(client)
    pay_1 = f"2026-{first:02d}-01"
    pay_2 = f"2026-{first + 2:02d}-{last_day}"
    _run(client, pay_1, pay_1, pay_1, emp)
    _run(client, pay_2, pay_2, pay_2, emp)
    months, _ = _q(client, quarter)
    assert months[0] > 0 and months[1] == 0 and months[2] > 0


def test_the_pay_date_decides_not_the_period(client):
    emp = _employee(client)
    _run(client, "2026-01-01", "2026-01-31", "2026-02-02", emp)
    _run(client, "2026-03-01", "2026-03-31", "2026-04-02", emp)
    q1, _ = _q(client, 1)
    q2, _ = _q(client, 2)
    assert q1[0] == 0 and q1[1] > 0 and q1[2] == 0
    assert q2[0] > 0 and q2[1:] == [0, 0]


def test_drafts_and_voided_runs_are_in_no_month(client):
    emp = _employee(client)
    _run(client, "2026-01-01", "2026-01-31", "2026-01-31", emp, process=False)
    voided = _run(client, "2026-02-01", "2026-02-28", "2026-02-28", emp)
    assert client.post(f"/api/payroll/{voided}/void").status_code == 200
    assert _q(client)[0] == [0, 0, 0]


def test_wages_over_200000_put_additional_medicare_in_their_month(client):
    emp = _employee(client)
    _run(client, "2026-01-01", "2026-01-31", "2026-01-31", emp, gross=190000)
    feb = _run(client, "2026-02-01", "2026-02-28", "2026-02-28", emp, gross=30000)
    assert _q(client)[0][1] == _taxes(client, feb)


def test_an_opening_balance_is_in_no_month(client):
    emp = _employee(client)
    _opening(client, emp)
    feb = _run(client, "2026-02-01", "2026-02-28", "2026-02-28", emp)
    months, opening = _q(client)
    assert opening == Decimal("400.00")
    assert months == [0, _taxes(client, feb), 0]
    # only the quarter it belongs to
    assert _q(client, 2) == ([0, 0, 0], 0)


# --- the PDF ---------------------------------------------------------------
def test_the_pdf_lists_the_months_under_line_12(client, monkeypatch):
    emp = _employee(client)
    _run(client, "2026-04-01", "2026-04-30", "2026-04-30", emp)
    [april, _may, _june], _ = _q(client, 2)
    text = _text(monkeypatch, client, 2)
    assert text.index("Total taxes after adjustments") < text.index("April")
    assert "For monthly schedule depositors" in text
    assert re.search(
        rf"liability for April .*?\${april:,} 16 Tax liability for May", text
    )
    assert "Tax liability for May $0.00" in text
    assert "Tax liability for June $0.00" in text
    assert "The three months add up to line 12." in text
    assert "opening balances" not in text


def test_the_pdf_shows_an_openings_tax_apart(client, monkeypatch):
    _opening(client, _employee(client))
    text = _text(monkeypatch, client)
    assert "Not in a month above: from opening balances" in text
    assert "$400.00" in text
    assert "This and the three months add up to line 12." in text
    assert "The three months add up to line 12." not in text


# --- Form history's Check --------------------------------------------------
def _check_generated_before(client, db, company=None):
    """Check on the row a 941 generated before #1753 left behind."""
    figures = without_months(compute_941(db, 2026, 1))
    assert "line_1_employees" in figures and "month_liability" not in figures
    row = DocumentAudit(
        doc_type="941",
        doc_key="yr2026-q1",
        content_hash=form_content_hash(company or employer_block(db), figures),
    )
    db.add(row)
    db.commit()
    return lambda: client.get(f"/api/document-audits/{row.id}/check").json()


def test_an_earlier_941_matches_and_says_the_months_are_new(client, db_session):
    emp = _employee(client)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", emp)
    check = _check_generated_before(client, db_session)
    body = check()
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert "now also lists the tax by month (line 16)" in body["message"]
    assert "counts line 1" not in body["message"]

    # a pay run added since is still a change to the books
    _run(client, "2026-02-01", "2026-02-28", "2026-02-28", emp)
    body = check()
    assert body["matches"] is False and "No longer matches" in body["message"]


def test_an_earlier_941_from_before_a_rename_says_so(client, db_session):
    client.put("/api/settings", json={"company_name": "Old Name LLC"})
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", _employee(client))
    check = _check_generated_before(client, db_session)
    client.put("/api/settings", json={"company_name": "New Name LLC"})
    body = check()
    assert body["matches"] is False and body["employer_changed"] is True
    assert "the figures are as they were" in body["message"]
    assert "tax by month" in body["message"]


def test_the_figures_before_2_29_have_no_months(client, db_session):
    legacy = compute_941(db_session, 2026, 1, legacy=True)
    assert without_months(legacy) == legacy
