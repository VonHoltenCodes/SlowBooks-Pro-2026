"""A visit to the employee portal writes no audit row under another name.

A portal visit stamps the employee's portal_token_last_used (at most once
in five minutes, however many pages are opened). That stamp was committed before the employee was named as the actor, so its audit row
fell through to "system", or to a staff user signed in to the app in the
same browser. The employee is now named before the stamp, on every way into
the portal: the emailed link, the cookie, each page, each POST. Every audit
row a visit writes names the employee; the employee's own changes still do.

`client` is signed in to the app as a staff user (the same browser case);
`unauthed_client` carries no staff session.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.models.audit import AuditLog
from app.models.bank_accounts import EmployeeBankAccount
from app.models.payroll import Employee
from app.routes.employees import _mint_portal_token

ACTOR = "employee: Morgan Fixture (portal)"

PAGES = (
    "/portal/",
    "/portal/paystubs",
    "/portal/profile",
    "/portal/bank",
    "/portal/pto",
)
LINK_PAGES = ("", "/paystubs", "/profile", "/bank", "/pto")

BANK_FORM = {
    "nickname": "Everyday",
    "account_kind": "checking",
    "routing_number": "021000021",
    "account_number": "12345678",
    "deposit_type": "full",
}

PROFILE_FORM = {
    "filing_status": "single",
    "extra_withholding": "12",
    "address1": "1 Example Lane",
    "city": "Sampletown",
    "state": "IL",
    "zip": "60000",
}


def _employee(db_session) -> Employee:
    emp = Employee(first_name="Morgan", last_name="Fixture", is_active=True)
    _mint_portal_token(emp)
    # the link was made an hour ago, so this visit's first request stamps it
    emp.portal_token_last_used = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)
    return emp


def _last_id(db_session) -> int:
    db_session.expire_all()
    row = db_session.query(AuditLog).order_by(AuditLog.id.desc()).first()
    return row.id if row else 0


def _rows_since(db_session, after: int):
    db_session.expire_all()
    return (
        db_session.query(AuditLog)
        .filter(AuditLog.id > after)
        .order_by(AuditLog.id)
        .all()
    )


def _visit(c, token: str) -> None:
    """The emailed link, every page by cookie, a bank account added, edited
    and removed, and the W-4 saved: by cookie and by the link's own POSTs."""
    r = c.get(f"/portal/{token}", follow_redirects=False)
    assert r.status_code == 303
    c.cookies.set("slowbooks_portal", token)
    for suffix in LINK_PAGES[1:]:
        r = c.get(f"/portal/{token}{suffix}", follow_redirects=False)
        assert r.status_code == 303, suffix
    for page in PAGES:
        r = c.get(page)
        assert r.status_code == 200, page
    r = c.post("/portal/bank", data=BANK_FORM, follow_redirects=False)
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    r = c.post("/portal/profile", data=PROFILE_FORM, follow_redirects=False)
    assert r.status_code == 303
    r = c.post(f"/portal/{token}/profile", data=PROFILE_FORM, follow_redirects=False)
    assert r.status_code == 303


@pytest.mark.parametrize("which", ["unauthed_client", "client"])
def test_every_row_a_portal_visit_writes_names_the_employee(which, request, db_session):
    c = request.getfixturevalue(which)
    emp = _employee(db_session)
    token = emp.portal_token
    before = _last_id(db_session)

    _visit(c, token)

    # the bank account just added: edit it, then remove it
    db_session.expire_all()
    acct = (
        db_session.query(EmployeeBankAccount)
        .filter(EmployeeBankAccount.employee_id == emp.id)
        .one()
    )
    r = c.post(
        f"/portal/bank/{acct.id}/update",
        data={"nickname": "Renamed", "deposit_type": "full", "is_active": "true"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and "updated=1" in r.headers["location"]
    r = c.post(f"/portal/bank/{acct.id}/delete", follow_redirects=False)
    assert r.status_code == 303 and "removed=1" in r.headers["location"]

    rows = _rows_since(db_session, before)
    # no row under "system" or the staff sign-in: each names the employee
    assert rows
    assert {row.username for row in rows} == {ACTOR}, [
        (row.table_name, row.action, row.changed_fields, row.username)
        for row in rows
        if row.username != ACTOR
    ]

    # the visit's last-used stamp is among them, named for the employee, and
    # there is one of it: a visit is many requests, the log says it once
    stamps = [
        row
        for row in rows
        if row.table_name == "employees"
        and "portal_token_last_used" in (row.changed_fields or [])
    ]
    assert len(stamps) == 1 and stamps[0].username == ACTOR

    # and the employee's own changes are still the employee's
    bank = [row for row in rows if row.table_name == "employee_bank_accounts"]
    assert {row.action for row in bank} == {"INSERT", "UPDATE", "DELETE"}
    w4 = [
        row
        for row in rows
        if row.table_name == "employees"
        and "extra_withholding" in (row.changed_fields or [])
    ]
    assert w4 and {row.username for row in w4} == {ACTOR}


def test_a_refused_link_writes_no_audit_row(client, db_session):
    """A link that resolves to no employee stamps nothing, so no audit row
    under the staff sign-in or anyone else."""
    _employee(db_session)
    before = _last_id(db_session)
    r = client.get("/portal/not-a-real-link-at-all-xxxxxxxx", follow_redirects=False)
    assert r.status_code == 404
    client.cookies.set("slowbooks_portal", "not-a-real-link")
    assert client.get("/portal/bank").status_code in (401, 404)
    assert _rows_since(db_session, before) == []


def test_a_link_used_moments_ago_is_not_stamped_again(unauthed_client, db_session):
    """Last used is read in days; a request soon after another writes nothing."""
    emp = _employee(db_session)
    token = emp.portal_token
    assert unauthed_client.get(f"/portal/{token}").status_code == 200
    db_session.expire_all()
    first = db_session.get(Employee, emp.id).portal_token_last_used

    before = _last_id(db_session)
    for path in LINK_PAGES:
        assert unauthed_client.get(f"/portal/{token}{path}").status_code == 200
    assert _rows_since(db_session, before) == []
    db_session.expire_all()
    assert db_session.get(Employee, emp.id).portal_token_last_used == first
