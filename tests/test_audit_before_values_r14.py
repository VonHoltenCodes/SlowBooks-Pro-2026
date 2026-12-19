"""An UPDATE audit row says what each field was before, even when the object
was set while not loaded (2.33.0 round 13, NEW-310).

A portal visit commits twice before a save (the "last used" stamp, when it is
due, and the visit's own row), and a commit expires every loaded object. A
W-4 save then set its fields on an expired employee, and the audit hook had
no "before" for any of them: the row listed all eleven W-4 and address
fields with a null before value, and a save that changed nothing still wrote
a row.

Two fixes, both tested here:
- the portal reads the employee again after its last commit, so every
  portal save works on a loaded employee;
- the audit hook itself, for any route that commits and then edits an
  object it loaded before: a field set while unloaded takes its before
  value from the row as stored, and a field set to what it already held is
  not a change.
"""

import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import inspect

from app.models.audit import AuditLog
from app.models.bank_accounts import EmployeeBankAccount
from app.models.payroll import Employee, FilingStatus
from app.routes.employees import _mint_portal_token
from app.services import audit as audit_service
from app.services.audit_redaction import REDACTED

ACTOR = "employee: Avery Sample (portal)"

W4_AND_ADDRESS = {
    "filing_status": "single",
    "dependents_amount": "0",
    "other_income_annual": "0",
    "deductions_annual": "0",
    "extra_withholding": "15",
    "address1": "1 Example Lane",
    "address2": "",
    "city": "Sampletown",
    "state": "IL",
    "zip": "60000",
}


def _employee(db_session, *, stale: bool) -> Employee:
    emp = Employee(
        first_name="Avery",
        last_name="Sample",
        is_active=True,
        filing_status=FilingStatus.SINGLE,
        multiple_jobs=False,
        dependents_amount=Decimal("0"),
        other_income_annual=Decimal("0"),
        deductions_annual=Decimal("0"),
        extra_withholding=Decimal("15.00"),
        address1="1 Example Lane",
        city="Sampletown",
        state="IL",
        zip="60000",
    )
    _mint_portal_token(emp)
    # stale: this visit's first request stamps "last used" and commits it;
    # fresh: it was stamped a moment ago, so _get_employee commits nothing
    # and only the visit's own row is committed
    emp.portal_token_last_used = datetime.now(timezone.utc) - (
        timedelta(hours=1) if stale else timedelta(seconds=5)
    )
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)
    return emp


def _last_id(db_session) -> int:
    db_session.expire_all()
    row = db_session.query(AuditLog).order_by(AuditLog.id.desc()).first()
    return row.id if row else 0


def _rows_since(db_session, after: int, table: str | None = None):
    db_session.expire_all()
    q = db_session.query(AuditLog).filter(AuditLog.id > after)
    if table:
        q = q.filter(AuditLog.table_name == table)
    return q.order_by(AuditLog.id).all()


def _w4_rows(db_session, after: int):
    """The employee's own UPDATE rows, not the "last used" stamp's."""
    return [
        row
        for row in _rows_since(db_session, after, "employees")
        if row.action == "UPDATE" and row.changed_fields != ["portal_token_last_used"]
    ]


def _save(c, token: str, how: str, form: dict):
    if how == "cookie":
        c.cookies.set("slowbooks_portal", token)
        return c.post("/portal/profile", data=form, follow_redirects=False)
    return c.post(f"/portal/{token}/profile", data=form, follow_redirects=False)


@pytest.mark.parametrize("stale", [True, False], ids=["stamp-due", "stamp-fresh"])
@pytest.mark.parametrize("how", ["cookie", "token"])
def test_a_portal_w4_save_logs_only_what_changed_with_its_before(
    how, stale, unauthed_client, db_session
):
    emp = _employee(db_session, stale=stale)
    token = emp.portal_token
    before = _last_id(db_session)

    r = _save(
        unauthed_client, token, how, {**W4_AND_ADDRESS, "extra_withholding": "16"}
    )
    assert r.status_code == 303

    rows = _w4_rows(db_session, before)
    assert len(rows) == 1, [(r.changed_fields, r.old_values) for r in rows]
    row = rows[0]
    assert row.username == ACTOR
    assert row.record_id == emp.id
    assert row.changed_fields == ["extra_withholding"]
    assert row.old_values == {"extra_withholding": "15.00"}
    assert Decimal(str(row.new_values["extra_withholding"])) == Decimal("16")


@pytest.mark.parametrize("stale", [True, False], ids=["stamp-due", "stamp-fresh"])
@pytest.mark.parametrize("how", ["cookie", "token"])
def test_a_portal_w4_save_that_changes_nothing_writes_no_row(
    how, stale, unauthed_client, db_session
):
    emp = _employee(db_session, stale=stale)
    before = _last_id(db_session)

    r = _save(unauthed_client, emp.portal_token, how, dict(W4_AND_ADDRESS))
    assert r.status_code == 303

    assert _w4_rows(db_session, before) == []
    # and every row the visit did write is the employee's
    assert {row.username for row in _rows_since(db_session, before)} <= {ACTOR}


def test_a_portal_w4_save_with_cents_that_changes_nothing_writes_no_row(
    unauthed_client, db_session
):
    """The form's amounts arrive as floats, and 12.35 as a float is not the
    stored 12.35: the save keeps cents exactly, so an amount left as it was
    is not logged as "12.35 -> 12.35", and a changed one reads in cents."""
    emp = _employee(db_session, stale=True)
    emp.extra_withholding = Decimal("12.35")
    emp.dependents_amount = Decimal("2000.10")
    db_session.commit()
    token = emp.portal_token
    form = {
        **W4_AND_ADDRESS,
        "extra_withholding": "12.35",
        "dependents_amount": "2000.10",
    }
    before = _last_id(db_session)
    assert _save(unauthed_client, token, "cookie", form).status_code == 303
    assert _w4_rows(db_session, before) == []

    form["extra_withholding"] = "12.4"
    assert _save(unauthed_client, token, "cookie", form).status_code == 303
    rows = _w4_rows(db_session, before)
    assert len(rows) == 1
    assert rows[0].old_values == {"extra_withholding": "12.35"}
    assert rows[0].new_values == {"extra_withholding": "12.40"}
    db_session.expire_all()
    assert db_session.get(Employee, emp.id).extra_withholding == Decimal("12.40")


def test_portal_bank_add_update_and_pto_request_still_log_under_the_employee(
    unauthed_client, db_session
):
    emp = _employee(db_session, stale=True)
    token = emp.portal_token
    c = unauthed_client
    c.cookies.set("slowbooks_portal", token)
    before = _last_id(db_session)

    r = c.post(
        "/portal/bank",
        data={
            "nickname": "Everyday",
            "account_kind": "checking",
            "routing_number": "021000021",
            "account_number": "12345678",
            "deposit_type": "full",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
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
    r = c.post(
        f"/portal/{token}/pto",
        data={
            "start_date": "2026-12-21",
            "end_date": "2026-12-22",
            "hours": "16",
            "pto_type": "vacation",
            "notes": "",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303

    bank = _rows_since(db_session, before, "employee_bank_accounts")
    assert [row.action for row in bank] == ["INSERT", "UPDATE"]
    assert bank[1].changed_fields == ["nickname"]
    assert bank[1].old_values == {"nickname": "Everyday"}
    assert bank[1].new_values == {"nickname": "Renamed"}
    pto = _rows_since(db_session, before, "pto_requests")
    assert [row.action for row in pto] == ["INSERT"]
    assert {row.username for row in bank + pto} == {ACTOR}


# ---------------------------------------------------------------------------
# The hook itself, away from the portal
# ---------------------------------------------------------------------------


def _committed_employee(db_session) -> Employee:
    emp = Employee(
        first_name="Jordan",
        last_name="Example",
        is_active=True,
        extra_withholding=Decimal("12.00"),
        city="Sampletown",
        address2=None,
    )
    db_session.add(emp)
    db_session.commit()
    return emp  # expired by the commit


def test_sqlalchemy_history_tells_unloaded_from_a_loaded_null(db_session):
    """What the hook depends on, pinned for this SQLAlchemy: an attribute set
    while unloaded has no deleted history; a loaded NULL's deleted is [None]."""
    emp = _committed_employee(db_session)
    emp.city = "Elsewhere"  # expired: never loaded
    hist = inspect(emp).attrs.city.history
    assert list(hist.added) == ["Elsewhere"] and not hist.deleted
    assert not hist.unchanged
    db_session.rollback()

    db_session.refresh(emp)
    assert emp.address2 is None  # loaded, and NULL
    emp.address2 = "Suite 2"
    hist = inspect(emp).attrs.address2.history
    assert list(hist.added) == ["Suite 2"] and list(hist.deleted) == [None]
    assert audit_service._unloaded_changes(inspect(emp)) == []
    db_session.rollback()


def test_an_edit_after_a_commit_logs_its_true_before_and_only_real_changes(
    db_session,
):
    emp = _committed_employee(db_session)
    before = _last_id(db_session)
    db_session.commit()  # expire again after _last_id's read

    emp.extra_withholding = Decimal("20.00")  # a real change
    emp.city = "Sampletown"  # the value it already holds
    db_session.flush()
    db_session.commit()

    rows = _rows_since(db_session, before, "employees")
    assert len(rows) == 1
    assert rows[0].action == "UPDATE"
    assert rows[0].changed_fields == ["extra_withholding"]
    assert rows[0].old_values == {"extra_withholding": "12.00"}
    assert rows[0].new_values == {"extra_withholding": "20.00"}


def test_a_loaded_null_set_to_a_value_still_logs_a_null_before(db_session):
    emp = _committed_employee(db_session)
    before = _last_id(db_session)
    db_session.refresh(emp)
    emp.address2 = "Suite 2"
    db_session.commit()

    rows = _rows_since(db_session, before, "employees")
    assert len(rows) == 1
    assert rows[0].old_values == {"address2": None}
    assert rows[0].new_values == {"address2": "Suite 2"}


def test_a_secret_columns_before_value_read_from_the_row_is_redacted(db_session):
    emp = _committed_employee(db_session)
    first = secrets.token_urlsafe(16)
    second = secrets.token_urlsafe(16)
    emp.portal_token_enc = first
    db_session.commit()  # expired again
    before = _last_id(db_session)
    db_session.commit()

    emp.portal_token_enc = second
    db_session.commit()

    rows = _rows_since(db_session, before, "employees")
    assert len(rows) == 1
    assert rows[0].changed_fields == ["portal_token_enc"]
    assert rows[0].old_values == {"portal_token_enc": REDACTED}
    assert rows[0].new_values == {"portal_token_enc": REDACTED}
    blob = repr((rows[0].old_values, rows[0].new_values))
    assert first not in blob and second not in blob


def test_an_unloaded_set_of_every_field_to_its_own_value_writes_no_row(db_session):
    emp = _committed_employee(db_session)
    before = _last_id(db_session)
    db_session.commit()

    emp.extra_withholding = 12  # 12 == Decimal("12.00"), as for a loaded value
    emp.city = "Sampletown"
    emp.address2 = None
    db_session.commit()

    assert _rows_since(db_session, before, "employees") == []
    db_session.expire_all()
    assert db_session.get(Employee, emp.id).extra_withholding == Decimal("12.00")


def test_a_failed_extra_read_falls_back_and_the_save_goes_on(db_session, monkeypatch):
    emp = _committed_employee(db_session)
    before = _last_id(db_session)
    db_session.commit()

    def boom(*_a, **_k):
        raise RuntimeError("read failed")

    monkeypatch.setattr(audit_service, "_read_stored", boom)
    emp.extra_withholding = Decimal("30.00")
    emp.city = "Sampletown"
    db_session.commit()

    # today's behavior: each field set is logged, with no before value
    rows = _rows_since(db_session, before, "employees")
    assert len(rows) == 1
    assert rows[0].old_values == {"extra_withholding": None, "city": None}
    assert rows[0].new_values == {"extra_withholding": "30.00", "city": "Sampletown"}
    db_session.expire_all()
    assert db_session.get(Employee, emp.id).extra_withholding == Decimal("30.00")


def test_a_loaded_edit_is_logged_exactly_as_before(db_session, monkeypatch):
    """A normal edit on a loaded object never takes the extra read."""
    emp = _committed_employee(db_session)
    before = _last_id(db_session)
    db_session.refresh(emp)

    calls = []
    real = audit_service._read_stored
    monkeypatch.setattr(
        audit_service,
        "_read_stored",
        lambda *a, **k: calls.append(a) or real(*a, **k),
    )
    emp.extra_withholding = Decimal("14.00")
    emp.city = "Sampletown"  # same, loaded: no history
    db_session.commit()

    assert calls == []
    rows = _rows_since(db_session, before, "employees")
    assert len(rows) == 1
    assert rows[0].changed_fields == ["extra_withholding"]
    assert rows[0].old_values == {"extra_withholding": "12.00"}
