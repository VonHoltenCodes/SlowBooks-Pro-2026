"""An employee's or a pay run's snapshot in the audit log is an
administrator's to read, as the record itself is: a bookkeeper or an
accountant reading the log, its table list or the Accountant's Package's
audit file gets the books' rows and none of HR's or payroll's."""

import io
import secrets
import zipfile

import pytest

from app.models.audit import AuditLog
from app.models.users import ROLE_ACCOUNTANT, ROLE_ADMIN, ROLE_BOOKKEEPER
from app.services.audit_redaction import HR_TABLES
from tests.test_rbac_users import _login_as, _mk_user

EMPLOYEE = {
    "first_name": "Pat",
    "last_name": "Doe",
    "ssn_last_four": "4321",
    "pay_type": "salary",
    "pay_rate": "98765.00",
    "address1": "1 Home St",
}


def _books(client, db_session):
    """An employee and a customer, each with its audit row; a row for every
    other HR table, as a company with payroll has."""
    assert client.post("/api/employees", json=EMPLOYEE).status_code in (200, 201)
    assert client.post("/api/customers", json={"name": "Acme"}).status_code in (
        200,
        201,
    )
    for table in sorted(HR_TABLES - {"employees"}):
        db_session.add(
            AuditLog(
                table_name=table,
                record_id=1,
                action="INSERT",
                new_values={"id": 1, "amount": "98765.00"},
            )
        )
    db_session.commit()


def _sign_in(client, db_session, role):
    word = secrets.token_urlsafe(16)
    _mk_user(db_session, f"u-{role}", word, role)
    _login_as(client, f"u-{role}", word)


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_ACCOUNTANT])
def test_another_role_reads_no_hr_row(client, db_session, role):
    _books(client, db_session)
    _sign_in(client, db_session, role)
    for table in sorted(HR_TABLES):
        assert client.get("/api/audit", params={"table_name": table}).json() == []
    rows = client.get("/api/audit", params={"limit": 500}).json()
    assert rows and not [r for r in rows if r["table_name"] in HR_TABLES]
    assert "customers" in {r["table_name"] for r in rows}
    # by its record number alone, the employee's row is not given either
    by_id = client.get("/api/audit", params={"record_id": 1, "limit": 500}).json()
    assert not [r for r in by_id if r["table_name"] in HR_TABLES]
    assert "98765" not in client.get("/api/audit", params={"limit": 500}).text
    tables = client.get("/api/audit/tables").json()
    assert "customers" in tables and not set(tables) & HR_TABLES


def test_an_administrator_reads_them_as_before(client, db_session):
    _books(client, db_session)
    rows = client.get("/api/audit", params={"table_name": "employees"}).json()
    assert rows and rows[0]["new_values"]["first_name"] == "Pat"
    assert HR_TABLES <= set(client.get("/api/audit/tables").json())
    _sign_in(client, db_session, ROLE_ADMIN)
    assert client.get("/api/audit", params={"table_name": "pay_stubs"}).json()


def _package_audit(client):
    r = client.get(
        "/api/reports/accountants-package",
        params={"start_date": "2000-01-01", "end_date": "2099-12-31"},
    )
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    name = next(n for n in z.namelist() if n.startswith("audit-log_"))
    return z.read(name).decode("utf-8")


def test_the_package_audit_file_follows_the_reader(client, db_session):
    _books(client, db_session)
    whole = _package_audit(client)
    assert "98765" in whole and "Acme" in whole
    _sign_in(client, db_session, ROLE_ACCOUNTANT)
    theirs = _package_audit(client)
    assert "Acme" in theirs
    assert "98765" not in theirs and "Home St" not in theirs and "4321" not in theirs


def test_closing_date_exceptions_list_no_hr_row_for_another_role(client, db_session):
    """A pay stub changed into a closed period with the password is listed
    on an administrator's Closing Date Exceptions report and not another
    role's; a ledger row changed the same way is listed on both."""
    from app.services.closing_date_exceptions import OVERRIDE_SOURCE

    db_session.add(
        AuditLog(
            table_name="closing_date",
            record_id=0,
            action="OVERRIDE",
            username="pat",
            new_values={"closing_date": "2026-01-31", "transaction_date": "2026-01-15"},
        )
    )
    db_session.flush()
    for table, values in (
        ("pay_stubs", {"id": 1, "memo": "stub-marker-98765"}),
        ("invoices", {"id": 1, "invoice_number": "1001", "total": "12.00"}),
    ):
        db_session.add(
            AuditLog(
                table_name=table,
                record_id=1,
                action="INSERT",
                source=OVERRIDE_SOURCE,
                username="pat",
                new_values=values,
            )
        )
    db_session.commit()
    qs = {"start_date": "2000-01-01", "end_date": "2099-12-31"}
    path = "/api/reports/closing-date-exceptions"
    whole = client.get(path, params=qs)
    assert whole.status_code == 200 and "98765" in whole.text and "1001" in whole.text
    _sign_in(client, db_session, ROLE_ACCOUNTANT)
    theirs = client.get(path, params=qs)
    assert theirs.status_code == 200 and "1001" in theirs.text
    assert "98765" not in theirs.text
    assert "98765" not in client.get(path + "/csv", params=qs).text
