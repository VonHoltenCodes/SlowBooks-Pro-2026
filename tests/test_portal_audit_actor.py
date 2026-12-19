"""A change an employee makes in the self-service portal names the employee
in the audit log, not "system".

The portal has no SlowBooks Pro sign-in, so its writes fell through to the
audit hook's machine principal. The actor now comes from the employee the
portal session resolved to, in a form no staff username can take (staff
usernames are lowercase letters, digits, dots, dashes and underscores), and
it replaces a staff sign-in the same browser may also carry: the `client`
fixture is signed in as the administrator, so every test here also proves
the staff name does not leak onto the employee's change.
"""

from datetime import date
from decimal import Decimal

from app.models.audit import AuditLog
from app.models.bank_accounts import DepositType, EmployeeBankAccount
from app.models.payroll import Employee
from app.models.pto import PTORequest, PTORequestStatus, PTOType
from app.routes.employees import _mint_portal_token
from app.routes.portal import portal_actor

ACTOR = "employee: Jordan Testcase (portal)"

BANK_FORM = {
    "nickname": "Everyday",
    "account_kind": "checking",
    "routing_number": "021000021",
    "account_number": "12345678",
    "deposit_type": "full",
}

PROFILE_FORM = {
    "filing_status": "single",
    "address1": "1 Example Lane",
    "city": "Sampletown",
    "state": "IL",
    "zip": "60000",
}

PTO_FORM = {
    "start_date": "2027-03-01",
    "end_date": "2027-03-02",
    "hours": "16",
    "pto_type": "vacation",
    "notes": "Trip",
}


def _employee(db_session, first="Jordan", last="Testcase") -> Employee:
    emp = Employee(first_name=first, last_name=last, is_active=True)
    _mint_portal_token(emp)
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)
    return emp


def _with_cookie(client, db_session) -> Employee:
    emp = _employee(db_session)
    client.cookies.set("slowbooks_portal", emp.portal_token)
    return emp


def _rows(db_session, table, action=None):
    db_session.expire_all()
    q = db_session.query(AuditLog).filter(AuditLog.table_name == table)
    if action:
        q = q.filter(AuditLog.action == action)
    return q.order_by(AuditLog.id).all()


def _account(db_session, emp) -> EmployeeBankAccount:
    acct = EmployeeBankAccount(
        employee_id=emp.id,
        nickname="Everyday",
        account_last_four="5678",
        deposit_type=DepositType.FULL,
        deposit_value=Decimal("0"),
        priority=0,
        is_active=True,
    )
    db_session.add(acct)
    db_session.commit()
    db_session.refresh(acct)
    return acct


def test_the_actor_cannot_be_a_staff_username():
    emp = Employee(id=7, first_name="  Jordan ", last_name="Testcase")
    assert portal_actor(emp) == ACTOR
    long = Employee(id=8, first_name="A" * 100, last_name="B" * 100)
    said = portal_actor(long)
    assert len(said) <= 100  # audit_log.username is String(100)
    assert said.startswith("employee: ") and said.endswith(" (portal)")
    assert portal_actor(Employee(id=9, first_name="", last_name="")) == (
        "employee: #9 (portal)"
    )


def test_adding_a_bank_account_names_the_employee(client, db_session):
    _with_cookie(client, db_session)
    r = client.post("/portal/bank", data=BANK_FORM, follow_redirects=False)
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    rows = _rows(db_session, "employee_bank_accounts", "INSERT")
    assert [row.username for row in rows] == [ACTOR]


def test_changing_a_bank_account_names_the_employee(client, db_session):
    emp = _with_cookie(client, db_session)
    acct = _account(db_session, emp)
    r = client.post(
        f"/portal/bank/{acct.id}/update",
        data={"nickname": "Renamed", "deposit_type": "full", "is_active": "true"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and "updated=1" in r.headers["location"]
    rows = _rows(db_session, "employee_bank_accounts", "UPDATE")
    assert [row.username for row in rows] == [ACTOR]


def test_removing_a_bank_account_names_the_employee(client, db_session):
    emp = _with_cookie(client, db_session)
    acct = _account(db_session, emp)
    r = client.post(f"/portal/bank/{acct.id}/delete", follow_redirects=False)
    assert r.status_code == 303 and "removed=1" in r.headers["location"]
    rows = _rows(db_session, "employee_bank_accounts", "DELETE")
    assert [row.username for row in rows] == [ACTOR]


def test_saving_the_profile_names_the_employee(client, db_session):
    emp = _with_cookie(client, db_session)
    r = client.post("/portal/profile", data=PROFILE_FORM, follow_redirects=False)
    assert r.status_code == 303
    rows = [
        row
        for row in _rows(db_session, "employees", "UPDATE")
        if row.record_id == emp.id and "address1" in (row.changed_fields or [])
    ]
    assert [row.username for row in rows] == [ACTOR]


def test_asking_for_time_off_names_the_employee(client, db_session):
    _with_cookie(client, db_session)
    r = client.post("/portal/pto", data=PTO_FORM, follow_redirects=False)
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    rows = _rows(db_session, "pto_requests", "INSERT")
    assert [row.username for row in rows] == [ACTOR]


def test_withdrawing_time_off_names_the_employee(client, db_session):
    emp = _with_cookie(client, db_session)
    req = PTORequest(
        employee_id=emp.id,
        start_date=date(2027, 3, 1),
        end_date=date(2027, 3, 2),
        hours=16,
        pto_type=PTOType.VACATION,
    )
    db_session.add(req)
    db_session.commit()
    r = client.post(f"/portal/pto/{req.id}/withdraw", follow_redirects=False)
    assert r.status_code == 303 and "withdrawn=1" in r.headers["location"]
    db_session.refresh(req)
    assert req.status != PTORequestStatus.PENDING
    rows = _rows(db_session, "pto_requests", "UPDATE")
    assert rows and {row.username for row in rows} == {ACTOR}


def test_the_emailed_link_posts_name_the_employee(client, db_session):
    """The /portal/<link>/... POSTs write too, and name the employee the
    same way; no portal cookie is sent with them."""
    emp = _employee(db_session)
    token = emp.portal_token
    for path, form in (
        ("profile", PROFILE_FORM),
        ("bank", BANK_FORM),
        ("pto", PTO_FORM),
    ):
        r = client.post(f"/portal/{token}/{path}", data=form, follow_redirects=False)
        assert r.status_code == 303, (path, r.text)
    assert [r.username for r in _rows(db_session, "employee_bank_accounts")] == [ACTOR]
    assert [r.username for r in _rows(db_session, "pto_requests")] == [ACTOR]
    profile = [
        row
        for row in _rows(db_session, "employees", "UPDATE")
        if "address1" in (row.changed_fields or [])
    ]
    assert [row.username for row in profile] == [ACTOR]


def test_the_actor_is_the_session_employee_not_anything_sent(
    unauthed_client, db_session
):
    """Nothing the request carries names the actor: a username in the form or
    a header is ignored, and with no staff sign-in at all the row still names
    the employee the portal session belongs to."""
    emp = _employee(db_session, first="Riley", last="Sample")
    unauthed_client.cookies.set("slowbooks_portal", emp.portal_token)
    r = unauthed_client.post(
        "/portal/bank",
        data={**BANK_FORM, "username": "admin", "acting_username": "admin"},
        headers={"X-Username": "admin"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    rows = _rows(db_session, "employee_bank_accounts", "INSERT")
    assert [row.username for row in rows] == ["employee: Riley Sample (portal)"]


def test_a_refused_portal_session_writes_nothing_as_the_employee(
    unauthed_client, db_session
):
    _employee(db_session)
    unauthed_client.cookies.set("slowbooks_portal", "not-a-real-link")
    r = unauthed_client.post("/portal/bank", data=BANK_FORM, follow_redirects=False)
    assert r.status_code in (401, 404)
    assert _rows(db_session, "employee_bank_accounts") == []
