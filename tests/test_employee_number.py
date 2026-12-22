"""An employee number (2.33.1): the company's own number for an employee.

Typed by the company, never made up: optional, trimmed, letters, digits and
dashes up to 20 characters, one employee's whatever its case, and never a
Social Security number (one shaped like it is refused, in words, without
repeating it). It shows on the employee, in the top search and the Employees
list's search, in the employees CSV, in the opening-balance import's
matching, on the certified payroll report's worker lines and in the
employee portal's audit label. Every name and number here is made up.
"""

import csv
import io
import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.payroll import Employee
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER
from app.routes.employees import _mint_portal_token
from app.routes.portal import portal_actor
from app.services import employee_number
from tests.test_api_token_payroll_grant_755 import _bearer, _mint
from tests.test_payroll import _create_employee
from tests.test_rbac_users import _mk_user


def _signed_in(db_session, role):
    password = secrets.token_urlsafe(18)
    name = f"u-{role}-{secrets.token_hex(3)}"
    _mk_user(db_session, name, password, role)
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


# ---------------------------------------------------------------------------
# The field
# ---------------------------------------------------------------------------


def test_saved_trimmed_and_read_back(client):
    emp = _create_employee(client, employee_number="  1042 ")
    assert emp["employee_number"] == "1042"
    assert client.get(f"/api/employees/{emp['id']}").json()["employee_number"] == (
        "1042"
    )
    listed = {e["id"]: e for e in client.get("/api/employees").json()}
    assert listed[emp["id"]]["employee_number"] == "1042"
    r = client.put(f"/api/employees/{emp['id']}", json={"employee_number": "SHOP-07"})
    assert r.status_code == 200 and r.json()["employee_number"] == "SHOP-07"


def test_blank_is_none_and_many_may_have_none(client):
    a = _create_employee(client, first_name="Avery", employee_number="   ")
    b = _create_employee(client, first_name="Blair")
    c = _create_employee(client, first_name="Casey", employee_number=None)
    assert a["employee_number"] is None
    assert b["employee_number"] is None and c["employee_number"] is None
    # clearing one that has a number
    d = _create_employee(client, first_name="Drew", employee_number="77")
    r = client.put(f"/api/employees/{d['id']}", json={"employee_number": ""})
    assert r.status_code == 200 and r.json()["employee_number"] is None


def test_nothing_is_made_up(client):
    """A new employee gets no number of its own; none follows the last."""
    _create_employee(client, first_name="Avery", employee_number="100")
    nxt = _create_employee(client, first_name="Blair")
    assert nxt["employee_number"] is None


def test_unique_among_employees_whatever_the_case(client):
    first = _create_employee(client, first_name="Avery", employee_number="A-7")
    r = client.post(
        "/api/employees",
        json={"first_name": "Blair", "last_name": "Sample", "employee_number": "a-7"},
    )
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "Employee number a-7 is already used by Avery Worker. Each employee "
        "number belongs to one employee; enter another."
    )
    other = _create_employee(client, first_name="Blair", employee_number="B-8")
    r = client.put(f"/api/employees/{other['id']}", json={"employee_number": "A-7"})
    assert r.status_code == 409
    # the employee's own number, in another case, is its own
    r = client.put(f"/api/employees/{first['id']}", json={"employee_number": "a-7"})
    assert r.status_code == 200 and r.json()["employee_number"] == "a-7"


def test_the_database_holds_it_too(client, monkeypatch):
    """Two saves at the same moment both pass the read; the unique index on
    lower(employee_number) refuses the second, with the same sentence."""
    _create_employee(client, first_name="Avery", employee_number="X-1")
    monkeypatch.setattr(employee_number, "taken_by", lambda *a, **k: None)
    r = client.post(
        "/api/employees",
        json={"first_name": "Blair", "last_name": "Sample", "employee_number": "x-1"},
    )
    assert r.status_code == 409
    assert "already used by Avery Worker" in r.json()["detail"]
    blair = _create_employee(client, first_name="Blair", employee_number="Y-2")
    r = client.put(f"/api/employees/{blair['id']}", json={"employee_number": "X-1"})
    assert r.status_code == 409


@pytest.mark.parametrize("typed", ["123456789", "123-45-6789", " 123-45-6789 "])
def test_a_social_security_number_is_refused(client, typed):
    r = client.post(
        "/api/employees",
        json={"first_name": "Avery", "last_name": "Sample", "employee_number": typed},
    )
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail.startswith(
        "A Social Security number does not go in the employee number field."
    )
    assert typed.strip() not in r.text
    emp = _create_employee(client, first_name="Blair")
    r = client.put(f"/api/employees/{emp['id']}", json={"employee_number": typed})
    assert r.status_code == 400 and typed.strip() not in r.text
    assert client.get(f"/api/employees/{emp['id']}").json()["employee_number"] is None


@pytest.mark.parametrize(
    "typed", ["12345678", "1234567890", "12-345-6789", "E-123-45-6789"]
)
def test_other_numbers_with_digits_are_kept(client, typed):
    """Only the two Social Security shapes are refused."""
    emp = _create_employee(client, employee_number=typed)
    assert emp["employee_number"] == typed


@pytest.mark.parametrize("typed", ["A" * 21, "no 7", "7/8", "#7", "número"])
def test_letters_digits_and_dashes_up_to_twenty(client, typed):
    r = client.post(
        "/api/employees",
        json={"first_name": "Avery", "last_name": "Sample", "employee_number": typed},
    )
    assert r.status_code == 400
    assert r.json()["detail"] == employee_number.SHAPE_REFUSAL
    assert _create_employee(client, employee_number="A" * 20)["employee_number"] == (
        "A" * 20
    )


def test_never_taken_from_the_social_security_number(client):
    emp = _create_employee(client, ssn_last_four="4321")
    assert emp["employee_number"] is None


def test_a_payroll_token_reads_and_sets_it(client):
    """The AI assistant and an API token treat it as any plain field."""
    token = _bearer(_mint(client, "books-agent", allow_payroll=True)["token"])
    r = token.post(
        "/api/employees",
        json={"first_name": "Avery", "last_name": "Sample", "employee_number": "T-1"},
    )
    assert r.status_code == 201 and r.json()["employee_number"] == "T-1"
    r = token.put(f"/api/employees/{r.json()['id']}", json={"employee_number": "T-2"})
    assert r.status_code == 200 and r.json()["employee_number"] == "T-2"
    r = token.post(
        "/api/employees",
        json={
            "first_name": "Blair",
            "last_name": "Sample",
            "employee_number": "123-45-6789",
        },
    )
    assert r.status_code == 400


def test_the_api_schema_describes_it_honestly(client):
    spec = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ("EmployeeCreate", "EmployeeUpdate"):
        words = spec[name]["properties"]["employee_number"]["description"]
        assert "Never a Social Security number" in words
    assert "employee_number" in spec["EmployeeResponse"]["properties"]


def test_a_bookkeeper_sees_the_number(client, db_session):
    """It is the directory's, not HR's: a non-admin reads it."""
    emp = _create_employee(client, employee_number="1042")
    keeper = _signed_in(db_session, ROLE_BOOKKEEPER)
    assert keeper.get(f"/api/employees/{emp['id']}").json()["employee_number"] == (
        "1042"
    )


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def test_the_top_search_finds_an_employee_by_number_or_name(client):
    avery = _create_employee(client, first_name="Avery", employee_number="E-1042")
    _create_employee(client, first_name="Blair", employee_number="E-2000")
    found = client.get("/api/search", params={"q": "1042"}).json()
    assert found["employees"] == [
        {"id": avery["id"], "name": "Avery Worker", "employee_number": "E-1042"}
    ]
    # the number typed in full comes first
    found = client.get("/api/search", params={"q": "e-2000"}).json()
    assert [e["name"] for e in found["employees"]] == ["Blair Worker"]
    found = client.get("/api/search", params={"q": "Avery Wor"}).json()
    assert [e["id"] for e in found["employees"]] == [avery["id"]]
    # an inactive employee is left out, as an inactive customer is
    client.put(f"/api/employees/{avery['id']}", json={"is_active": False})
    assert "employees" not in client.get("/api/search", params={"q": "1042"}).json()


def test_the_search_never_finds_by_social_security_number(client):
    _create_employee(client, first_name="Avery", ssn_last_four="5555")
    assert "employees" not in client.get("/api/search", params={"q": "5555"}).json()


def test_an_accountant_search_lists_no_employees(client, db_session):
    _create_employee(client, first_name="Avery", employee_number="1042")
    acct = _signed_in(db_session, ROLE_ACCOUNTANT)
    r = acct.get("/api/search", params={"q": "1042"})
    assert r.status_code == 200 and "employees" not in r.json()


# ---------------------------------------------------------------------------
# The employees CSV
# ---------------------------------------------------------------------------


def test_the_csv_carries_the_number(client):
    _create_employee(client, first_name="Avery", employee_number="1042")
    _create_employee(client, first_name="Blair", ssn_last_four="9876")
    r = client.get("/api/csv/export/employees")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert rows[0][:4] == ["ID", "Employee number", "First name", "Last name"]
    by_first = {row[2]: row for row in rows[1:]}
    assert by_first["Avery"][1] == "1042"
    assert by_first["Blair"][1] == ""
    assert by_first["Avery"][-1] == "Active"
    # the directory only: no part of a Social Security number, no pay rate
    assert "9876" not in r.text and "25.00" not in r.text


def test_the_csv_is_hrs(client, db_session):
    keeper = _signed_in(db_session, ROLE_BOOKKEEPER)
    assert keeper.get("/api/csv/export/employees").status_code == 403
    acct = _signed_in(db_session, ROLE_ACCOUNTANT)
    assert acct.get("/api/csv/export/employees").status_code == 403


# ---------------------------------------------------------------------------
# The portal's audit label
# ---------------------------------------------------------------------------


def test_the_portal_label_names_the_number_when_there_is_one():
    plain = Employee(id=7, first_name="Jordan", last_name="Testcase")
    assert portal_actor(plain) == "employee: Jordan Testcase (portal)"
    numbered = Employee(
        id=7, first_name="Jordan", last_name="Testcase", employee_number="1042"
    )
    assert portal_actor(numbered) == "employee: Jordan Testcase, no. 1042 (portal)"
    nameless = Employee(id=9, first_name="", last_name="", employee_number="1042")
    assert portal_actor(nameless) == "employee: no. 1042 (portal)"
    long = Employee(
        id=8, first_name="A" * 100, last_name="B" * 100, employee_number="Z" * 20
    )
    said = portal_actor(long)
    assert len(said) <= 100 and said.endswith(f", no. {'Z' * 20} (portal)")


def test_a_portal_change_is_logged_with_the_number(client, db_session):
    emp = Employee(
        first_name="Jordan",
        last_name="Testcase",
        employee_number="1042",
        is_active=True,
    )
    _mint_portal_token(emp)
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)
    # a row written before the number is kept as it was
    db_session.add(
        AuditLog(
            table_name="employees",
            record_id=emp.id,
            action="UPDATE",
            username="employee: Jordan Testcase (portal)",
        )
    )
    db_session.commit()
    client.cookies.set("slowbooks_portal", emp.portal_token)
    r = client.post(
        "/portal/profile",
        data={
            "filing_status": "single",
            "address1": "1 Example Lane",
            "city": "Sampletown",
            "state": "IL",
            "zip": "60000",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    db_session.expire_all()
    names = [
        row.username
        for row in db_session.query(AuditLog)
        .filter(AuditLog.table_name == "employees", AuditLog.record_id == emp.id)
        .order_by(AuditLog.id)
        if row.action == "UPDATE"
    ]
    assert names[0] == "employee: Jordan Testcase (portal)"
    assert names[1:] and set(names[1:]) == {
        "employee: Jordan Testcase, no. 1042 (portal)"
    }


# ---------------------------------------------------------------------------
# The opening-balance import matches by the number when the file has one
# ---------------------------------------------------------------------------


def _opening_csv(*rows):
    from app.services.payroll_opening_import import TEMPLATE_COLUMNS

    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(TEMPLATE_COLUMNS)
    for cells in rows:
        base = {"Year": "2026", "As of": "2026-06-30", "Gross": "1000", "Net": "800"}
        base.update(cells)
        w.writerow([base.get(c, "") for c in TEMPLATE_COLUMNS])
    return out.getvalue()


def _opening_import(client, text):
    return client.post(
        "/api/payroll/opening-ytd/import?dry_run=1",
        files={"file": ("opening.csv", text.encode(), "text/csv")},
    ).json()


def test_the_opening_import_matches_by_number(client):
    from tests.test_payroll_opening_ytd import _employee

    one = _employee(client, first="Sam", last="Ortiz", employee_number="E-1")
    two = _employee(client, first="Sam", last="Ortiz", employee_number="E-2")
    plan = _opening_import(
        client,
        _opening_csv(
            {"Employee": "Ortiz, Sam", "Employee number": "e-2"},
            {"Employee": "", "Employee number": "E-1"},
            {
                "Employee": "Lee, Hana",
                "Employee number": "E-2",
                "Year": "2025",
                "As of": "2025-06-30",
            },
            {"Employee": "Ortiz, Sam", "Employee number": "E-9"},
            # no number: the name, as before (two of that name)
            {"Employee": "Ortiz, Sam"},
        ),
    )
    rows = plan["rows"]
    assert [(r["employee_id"], r["action"]) for r in rows[:2]] == [
        (two["id"], "create"),
        (one["id"], "create"),
    ]
    assert rows[1]["employee"] == "Sam Ortiz"
    assert rows[2]["action"] == "error"
    assert "Employee number 'E-2' is 'Sam Ortiz', not 'Lee, Hana'" in rows[2]["note"]
    assert rows[3]["action"] == "error"
    assert "No employee has employee number 'E-9'" in rows[3]["note"]
    assert rows[4]["action"] == "error" and "2 employees are named" in rows[4]["note"]


# ---------------------------------------------------------------------------
# The certified payroll report's worker lines
# ---------------------------------------------------------------------------

NUMBER_LINE = '<div class="ot">No. 1042</div>'


def test_certified_payroll_prints_the_number_under_the_name(client, seed_accounts):
    """No number: the document prints as it did, byte for byte (the line
    under the name is the only difference a number makes). The screen's
    report carries it; the week's fingerprint does not change."""
    from tests.test_certified_payroll_1654 import WEEK, _ned, _report
    from tests.test_prevailing_wage_1654 import book

    b = book(client)
    ned, _pay = _ned(client, b, ssn_last_four="1234")
    params = {"job_id": b["school"], "week_ending": WEEK}
    before = client.get("/api/union/certified/report/print", params=params).text
    assert "No. " not in before
    plain = _report(client, b["school"]).json()
    assert plain["lines"][0]["employee_number"] is None

    r = client.put(f"/api/employees/{ned['id']}", json={"employee_number": "1042"})
    assert r.status_code == 200
    after = client.get("/api/union/certified/report/print", params=params).text
    assert after.count(NUMBER_LINE) == 1
    assert after.replace(NUMBER_LINE, "", 1) == before
    numbered = _report(client, b["school"]).json()
    assert numbered["lines"][0]["employee_number"] == "1042"
    assert numbered["changed_since_printed"] == plain["changed_since_printed"]

    r = client.put(f"/api/employees/{ned['id']}", json={"employee_number": ""})
    assert r.status_code == 200
    again = client.get("/api/union/certified/report/print", params=params).text
    assert again == before


def test_the_certified_payroll_fingerprint_ignores_the_number(client, seed_accounts):
    from app.database import get_db
    from app.services import certified_payroll as cp
    from tests.test_certified_payroll_1654 import WEEK, _ned
    from tests.test_prevailing_wage_1654 import book

    b = book(client)
    ned, _pay = _ned(client, b)
    db = next(app.dependency_overrides[get_db]())
    try:
        first = cp.digest(cp.build(db, b["school"], WEEK))
        emp = db.get(Employee, ned["id"])
        emp.employee_number = "1042"
        db.commit()
        assert cp.digest(cp.build(db, b["school"], WEEK)) == first
    finally:
        db.close()


# ---------------------------------------------------------------------------
# The documents left alone print as they did
# ---------------------------------------------------------------------------


def test_the_pay_stub_and_fund_report_templates_carry_no_number():
    """The pay stub (the owner: stubs print fine as they are; a line in
    the employee block would move the address and every table under it)
    and the union fund report (the fund office reads its own identifiers,
    the Social Security and member numbers) are left as they were: an
    employee with a number prints them byte for byte as one without."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app" / "templates"
    for name in ("paystub_pdf.html", "union_fund_report.html"):
        assert "employee_number" not in (root / name).read_text(), name
