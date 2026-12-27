"""Line 1 of Form 941 (#1752): the employees on the payroll for the pay
period that includes the 12th of the quarter's last month.

It printed `num_employees`, everyone paid at any time in the quarter, which
is too many when someone leaves before that period or starts after it. That
figure stays as it was, for whoever reads it; line 1 has its own.
"""

import pytest

from app.models.document_audit import DocumentAudit
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import employer_block
from app.services.tax_forms import form_941
from app.services.tax_forms.form_941 import (
    compute_941,
    without_line_1,
    without_months,
)


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _employee(client, first):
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


def _q(client, quarter, year=2026):
    r = client.get(f"/api/tax-forms/941?year={year}&quarter={quarter}")
    assert r.status_code == 200, r.text
    return r.json()


def _html(monkeypatch):
    monkeypatch.setattr(form_941, "render_pdf", lambda html, **kw: html.encode())


def _opening(client, emp_id, as_of, quarter):
    r = client.put(
        f"/api/employees/{emp_id}/opening-ytd",
        json={
            "year": 2026,
            "as_of": as_of,
            "quarters": [
                {
                    "quarter": quarter,
                    "gross": 3000,
                    "ss_wages": 3000,
                    "medicare_wages": 3000,
                    "futa_wages": 3000,
                    "net": 2500,
                }
            ],
        },
    )
    assert r.status_code == 200, r.text


# --- who is counted --------------------------------------------------------
def test_someone_who_left_before_the_12th_is_not_on_line_1(client):
    stays, left = _employee(client, "Jordan"), _employee(client, "Casey")
    _run(client, "2026-01-01", "2026-01-31", "2026-01-31", stays, left)
    _run(client, "2026-02-01", "2026-02-28", "2026-02-28", stays)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", stays)
    q1 = _q(client, 1)
    assert q1["line_1_employees"] == 1
    assert q1["num_employees"] == 2  # everyone paid, as before


@pytest.mark.parametrize(
    "start, end, counted",
    [
        ("2026-03-12", "2026-03-25", 1),  # starts on the 12th
        ("2026-02-27", "2026-03-12", 1),  # ends on the 12th
        ("2026-03-13", "2026-03-26", 0),
        ("2026-02-26", "2026-03-11", 0),
    ],
)
def test_the_period_includes_its_first_and_last_day(client, start, end, counted):
    _run(client, start, end, "2026-03-27", _employee(client, "Jordan"))
    q1 = _q(client, 1)
    assert (q1["line_1_employees"], q1["num_employees"]) == (counted, 1)


@pytest.mark.parametrize("quarter, month", [(1, 3), (2, 6), (3, 9), (4, 12)])
def test_each_quarter_looks_at_its_last_month(client, quarter, month):
    day = f"2026-{month:02d}"
    _run(client, f"{day}-06", f"{day}-19", f"{day}-25", _employee(client, "Jordan"))
    assert [_q(client, q)["line_1_employees"] for q in (1, 2, 3, 4)] == [
        int(q == quarter) for q in (1, 2, 3, 4)
    ]


def test_a_period_with_the_12th_paid_next_quarter_counts_in_its_own(client):
    _run(client, "2026-03-01", "2026-03-31", "2026-04-02", _employee(client, "Jordan"))
    q1, q2 = _q(client, 1), _q(client, 2)
    assert (q1["line_1_employees"], q1["num_employees"]) == (1, 0)
    assert float(q1["total_wages"]) == 0  # the wages stay with the pay date
    assert (q2["line_1_employees"], q2["num_employees"]) == (0, 1)


def test_december_paid_in_january_counts_in_the_fourth_quarter(client):
    _run(client, "2025-12-01", "2025-12-31", "2026-01-02", _employee(client, "Jordan"))
    assert _q(client, 4, 2025)["line_1_employees"] == 1
    assert _q(client, 1)["line_1_employees"] == 0


def test_two_runs_over_the_12th_count_an_employee_once(client):
    emp = _employee(client, "Jordan")
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", emp)
    _run(client, "2026-03-09", "2026-03-15", "2026-03-20", emp, gross=500)
    assert _q(client, 1)["line_1_employees"] == 1


def test_drafts_voided_runs_and_zero_stubs_do_not_count(client, db_session):
    paid, drafted = _employee(client, "Jordan"), _employee(client, "Casey")
    run = _run(client, "2026-03-01", "2026-03-31", "2026-03-31", paid)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", drafted, process=False)
    zero = Employee(first_name="Hana", last_name="Example")
    db_session.add(zero)
    db_session.flush()
    db_session.add(PayStub(pay_run_id=run, employee_id=zero.id, gross_pay=0, net_pay=0))
    db_session.commit()
    assert _q(client, 1)["line_1_employees"] == 1

    db_session.get(PayRun, run).status = PayRunStatus.VOID
    db_session.commit()
    assert _q(client, 1)["line_1_employees"] == 0


# --- opening balances ------------------------------------------------------
def test_an_opening_balances_employees_are_noted_beside_line_1(client, monkeypatch):
    _html(monkeypatch)
    moved, gone = _employee(client, "Jordan"), _employee(client, "Casey")
    _opening(client, moved, "2026-02-28", 1)
    _opening(client, gone, "2026-02-28", 1)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", moved)
    q1 = _q(client, 1)
    # Jordan is on line 1 from the March run; Casey can't be placed
    assert (q1["line_1_employees"], q1["line_1_opening_employees"]) == (1, 1)
    assert q1["num_employees"] == 2
    page = client.get("/api/tax-forms/941/pdf?year=2026&quarter=1").text
    assert "Not counted: 1 employee with wages this quarter in an opening" in page


def test_a_quarter_with_no_opening_has_no_note(client, monkeypatch):
    _html(monkeypatch)
    emp = _employee(client, "Jordan")
    _opening(client, emp, "2026-02-28", 1)
    _run(client, "2026-06-01", "2026-06-30", "2026-06-30", emp)
    assert _q(client, 2)["line_1_opening_employees"] == 0
    page = client.get("/api/tax-forms/941/pdf?year=2026&quarter=2").text
    assert "Not counted" not in page


# --- the form --------------------------------------------------------------
def test_the_pdf_and_the_forms_json_carry_line_1(client, monkeypatch):
    _html(monkeypatch)
    stays, left = _employee(client, "Jordan"), _employee(client, "Casey")
    _run(client, "2026-01-01", "2026-01-31", "2026-01-31", stays, left)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", stays)
    page = client.get("/api/payroll/forms/941/2026/1/pdf").text
    line = page.split('<td class="box">1</td>')[1].split("</tr>")[0]
    assert "pay period that includes March 12" in line
    assert '<td class="r">1</td>' in line
    body = client.post("/api/payroll/forms/941/2026/1").json()
    assert (body["line_1"], body["number_of_employees"]) == ("1", "2")


# --- Form history's Check --------------------------------------------------
def _generated_before(db, quarter=1):
    """The row a 941 generated before #1752 left behind."""
    figures = without_line_1(without_months(compute_941(db, 2026, quarter)))
    assert "line_1_employees" not in figures and "num_employees" in figures
    row = DocumentAudit(
        doc_type="941",
        doc_key=f"yr2026-q{quarter}",
        content_hash=form_content_hash(employer_block(db), figures),
    )
    db.add(row)
    db.commit()
    return row.id


def _check(client, row_id):
    r = client.get(f"/api/document-audits/{row_id}/check")
    assert r.status_code == 200, r.text
    return r.json()


def test_an_earlier_941_matches_and_says_both_counts(client, db_session):
    stays, left = _employee(client, "Jordan"), _employee(client, "Casey")
    _run(client, "2026-01-01", "2026-01-31", "2026-01-31", stays, left)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", stays)
    row = _generated_before(db_session)
    body = _check(client, row)
    assert body["matches"] is True and body["figured_before_2_29"] is False
    assert "the 12th of the quarter's last month, which is 1." in body["message"]
    assert "everyone paid in the quarter, which is 2." in body["message"]
    assert "box 12" not in body["message"]

    # a pay run added since is still a change to the books
    _run(client, "2026-02-01", "2026-02-28", "2026-02-28", stays)
    body = _check(client, row)
    assert body["matches"] is False
    assert "No longer matches" in body["message"]
    assert "box 12" not in body["message"]


def test_an_earlier_941_with_the_same_count_says_nothing_of_line_1(client, db_session):
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", _employee(client, "Jordan"))
    body = _check(client, _generated_before(db_session))
    assert body["matches"] is True
    assert "counts line 1" not in body["message"]


def test_an_earlier_941_from_before_a_rename_says_so(client, db_session):
    stays, left = _employee(client, "Jordan"), _employee(client, "Casey")
    client.put("/api/settings", json={"company_name": "Old Name LLC"})
    _run(client, "2026-01-01", "2026-01-31", "2026-01-31", stays, left)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", stays)
    row = _generated_before(db_session)
    client.put("/api/settings", json={"company_name": "New Name LLC"})
    body = _check(client, row)
    assert body["matches"] is False and body["employer_changed"] is True
    assert "the figures are as they were" in body["message"]
    assert "counts line 1 differently now" in body["message"]


def test_a_941_generated_now_checks_plainly(client, monkeypatch):
    _html(monkeypatch)
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", _employee(client, "Jordan"))
    assert client.get("/api/payroll/forms/941/2026/1/pdf").status_code == 200
    [row] = client.get("/api/document-audits").json()
    body = _check(client, row["id"])
    assert body["matches"] is True
    assert body["current_hash"] == body["generated_hash"]


def test_the_figures_before_2_29_have_no_line_1(client, db_session):
    _run(client, "2026-03-01", "2026-03-31", "2026-03-31", _employee(client, "Jordan"))
    assert without_line_1(compute_941(db_session, 2026, 1, legacy=True)) is None
