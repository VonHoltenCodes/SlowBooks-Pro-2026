"""Direct-deposit split amount input, validation, and editing in portal & admin API."""

from decimal import Decimal

from app.models.bank_accounts import DepositType, EmployeeBankAccount
from app.models.payroll import Employee
from app.routes.employees import _mint_portal_token
from app.services.nacha_export import _split_net_pay


def test_portal_split_deposit_flow(client, db_session):
    emp = Employee(first_name="Alex", last_name="Rivera", is_active=True)
    _mint_portal_token(emp)
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)

    client.cookies.set("slowbooks_portal", emp.portal_token)

    # Fixed deposit without an amount must be rejected loudly rather than saving $0.00
    bad = client.post(
        "/portal/bank",
        data={
            "nickname": "College Savings",
            "account_kind": "savings",
            "routing_number": "021000021",
            "account_number": "11112222",
            "deposit_type": "fixed",
            "deposit_value": "",
        },
        follow_redirects=False,
    )
    assert bad.status_code == 303
    assert "error=" in bad.headers["location"]

    # Adding a fixed split with an explicit dollar amount persists and orders cleanly
    ok1 = client.post(
        "/portal/bank",
        data={
            "nickname": "College Savings",
            "account_kind": "savings",
            "routing_number": "021000021",
            "account_number": "11112222",
            "deposit_type": "fixed",
            "deposit_value": "150.00",
        },
        follow_redirects=False,
    )
    assert ok1.status_code == 303
    assert ok1.headers["location"] == "/portal/bank?saved=1"

    ok2 = client.post(
        "/portal/bank",
        data={
            "nickname": "Primary Checking",
            "account_kind": "checking",
            "routing_number": "021000021",
            "account_number": "33334444",
            "deposit_type": "remainder",
        },
        follow_redirects=False,
    )
    assert ok2.status_code == 303
    assert ok2.headers["location"] == "/portal/bank?saved=1"

    accts = (
        db_session.query(EmployeeBankAccount)
        .filter(EmployeeBankAccount.employee_id == emp.id)
        .order_by(EmployeeBankAccount.id)
        .all()
    )
    assert len(accts) == 2
    assert accts[0].deposit_type == DepositType.FIXED
    assert accts[0].deposit_value == Decimal("150.00")

    # Employee can update the split amount inline without re-entering routing/account numbers
    upd = client.post(
        f"/portal/bank/{accts[0].id}/update",
        data={
            "nickname": "College Savings",
            "deposit_type": "fixed",
            "deposit_value": "225.00",
            "priority": "1",
            "is_active": "true",
        },
        follow_redirects=False,
    )
    assert upd.status_code == 303
    assert upd.headers["location"] == "/portal/bank?updated=1"
    db_session.refresh(accts[0])
    assert accts[0].deposit_value == Decimal("225.00")

    # Only one active Balance Remaining account allowed
    dup_rem = client.post(
        "/portal/bank",
        data={
            "nickname": "Backup Checking",
            "account_kind": "checking",
            "routing_number": "021000021",
            "account_number": "55556666",
            "deposit_type": "remainder",
        },
        follow_redirects=False,
    )
    assert dup_rem.status_code == 303
    assert "error=" in dup_rem.headers["location"]

    # Allocation splits exact fixed amount + remainder
    allocs = _split_net_pay(Decimal("1000.00"), accts)
    assert [(a.nickname, amt) for a, amt in allocs] == [
        ("College Savings", Decimal("225.00")),
        ("Primary Checking", Decimal("775.00")),
    ]

    # Portal delete removes the account cleanly
    removed = client.post(
        f"/portal/bank/{accts[0].id}/delete",
        follow_redirects=False,
    )
    assert removed.status_code == 303
    assert removed.headers["location"] == "/portal/bank?removed=1"


def test_admin_bank_account_split_update(client, db_session):
    emp = Employee(first_name="Sam", last_name="Lee", is_active=True)
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)

    created = client.post(
        f"/api/employees/{emp.id}/bank-accounts",
        json={
            "nickname": "Emergency Fund",
            "account_kind": "savings",
            "routing_number": "021000021",
            "account_number": "99990000",
            "deposit_type": "percent",
            "deposit_value": 15,
        },
    )
    assert created.status_code == 201, created.text
    ba = created.json()
    assert ba["account_last_four"] == "0000"
    assert ba["deposit_value"] == 15.0

    updated = client.put(
        f"/api/employees/{emp.id}/bank-accounts/{ba['id']}",
        json={"deposit_type": "fixed", "deposit_value": 120.5},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["deposit_type"] == "fixed"
    assert updated.json()["deposit_value"] == 120.5


# --- carried with #1573: the protections and the edge cases -----------------


def _employee_with_cookie(client, db_session, first="Pat", last="Doe"):
    emp = Employee(first_name=first, last_name=last, is_active=True)
    _mint_portal_token(emp)
    db_session.add(emp)
    db_session.commit()
    db_session.refresh(emp)
    client.cookies.set("slowbooks_portal", emp.portal_token)
    return emp


def _account(db_session, emp, dtype, value="0", priority=0, last4="1111"):
    acct = EmployeeBankAccount(
        employee_id=emp.id,
        nickname=f"{dtype.value} {last4}",
        account_last_four=last4,
        deposit_type=dtype,
        deposit_value=Decimal(value),
        priority=priority,
        is_active=True,
    )
    db_session.add(acct)
    db_session.commit()
    db_session.refresh(acct)
    return acct


def test_portal_edit_and_remove_reach_only_the_employees_own_accounts(
    client, db_session
):
    other = Employee(first_name="Other", last_name="Person", is_active=True)
    db_session.add(other)
    db_session.commit()
    theirs = _account(db_session, other, DepositType.FULL, last4="9999")
    _employee_with_cookie(client, db_session)

    upd = client.post(
        f"/portal/bank/{theirs.id}/update",
        data={"deposit_type": "fixed", "deposit_value": "1.00"},
        follow_redirects=False,
    )
    gone = client.post(f"/portal/bank/{theirs.id}/delete", follow_redirects=False)
    assert upd.status_code == 404 and gone.status_code == 404
    db_session.refresh(theirs)
    assert theirs.deposit_type == DepositType.FULL

    # and nothing without the portal's sign-in cookie
    client.cookies.clear()
    upd = client.post(
        f"/portal/bank/{theirs.id}/update",
        data={"deposit_type": "fixed", "deposit_value": "1.00"},
        follow_redirects=False,
    )
    gone = client.post(f"/portal/bank/{theirs.id}/delete", follow_redirects=False)
    assert upd.status_code == 401 and gone.status_code == 401


def test_bank_account_changes_are_in_the_audit_log(client, db_session):
    from app.models.audit import AuditLog

    emp = _employee_with_cookie(client, db_session)
    fixed = _account(db_session, emp, DepositType.FIXED, "100.00", 1, "1111")
    rest = _account(db_session, emp, DepositType.REMAINDER, last4="2222")
    fixed_id, rest_id = fixed.id, rest.id

    r = client.post(
        f"/portal/bank/{fixed_id}/update",
        data={"deposit_type": "fixed", "deposit_value": "250.00", "is_active": "true"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/portal/bank?updated=1"
    r = client.post(f"/portal/bank/{fixed_id}/delete", follow_redirects=False)
    assert r.headers["location"] == "/portal/bank?removed=1"
    r = client.put(
        f"/api/employees/{emp.id}/bank-accounts/{rest_id}",
        json={"nickname": "Main"},
    )
    assert r.status_code == 200, r.text

    db_session.expire_all()
    rows = db_session.query(AuditLog).filter_by(table_name="employee_bank_accounts")
    acts = {(a.record_id, a.action) for a in rows}
    assert (fixed_id, "UPDATE") in acts
    assert (fixed_id, "DELETE") in acts
    assert (rest_id, "UPDATE") in acts
    change = next(
        a
        for a in rows
        if a.record_id == fixed_id
        and a.action == "UPDATE"
        and "deposit_value" in (a.changed_fields or [])
    )
    assert float(change.new_values["deposit_value"]) == 250.0


def test_only_an_administrator_edits_a_bank_account(client, db_session):
    from fastapi.testclient import TestClient

    from app.main import app

    emp = Employee(first_name="Sam", last_name="Ortiz", is_active=True)
    db_session.add(emp)
    db_session.commit()
    acct = _account(db_session, emp, DepositType.FULL)
    for role, extra in (("readonly", {}), ("bookkeeper", {"allow_payroll": True})):
        made = client.post(
            "/api/tokens", json={"label": f"t-{role}", "role": role, **extra}
        )
        assert made.status_code == 201, made.text
        other = TestClient(app)
        other.headers["Authorization"] = f"Bearer {made.json()['token']}"
        r = other.put(
            f"/api/employees/{emp.id}/bank-accounts/{acct.id}",
            json={"deposit_type": "remainder"},
        )
        assert r.status_code == 403, (role, r.text)
    db_session.refresh(acct)
    assert acct.deposit_type == DepositType.FULL


def test_the_new_bank_controls_are_hidden_from_a_locked_sign_in():
    from pathlib import Path

    js = Path(__file__).resolve().parents[1] / "app" / "static" / "js"
    app_js = (js / "app.js").read_text(encoding="utf-8")
    block = app_js[
        app_js.index("WRITE_ACTIONS:") : app_js.index("hideWriteControls(root)")
    ]
    for name in (
        "EmployeesPage._showEditBankForm",
        "EmployeesPage._updateBankAccount",
        "EmployeesPage._saveBankAccount",
        "EmployeesPage._deleteBankAccount",
    ):
        assert f"'{name}'" in block


def test_a_split_that_cannot_be_paid_is_refused(client, db_session):
    emp = _employee_with_cookie(client, db_session)
    _account(db_session, emp, DepositType.PERCENT, "60.00", 1, "1111")
    _account(db_session, emp, DepositType.REMAINDER, last4="2222")

    def add(**data):
        base = {
            "account_kind": "checking",
            "routing_number": "021000021",
            "account_number": "33334444",
        }
        return client.post(
            "/portal/bank", data={**base, **data}, follow_redirects=False
        )

    # percentages over 100% together
    r = add(deposit_type="percent", deposit_value="50")
    assert "error=" in r.headers["location"] and "100" in r.headers["location"]
    # not a number the column can hold
    for bad in ("NaN", "Infinity", "1e400"):
        r = add(deposit_type="fixed", deposit_value=bad)
        assert "error=" in r.headers["location"], bad
    # the admin API says the same in a 400, not an error page
    r = client.post(
        f"/api/employees/{emp.id}/bank-accounts",
        json={
            "account_kind": "checking",
            "routing_number": "021000021",
            "account_number": "33334444",
            "deposit_type": "percent",
            "deposit_value": 41,
        },
    )
    assert r.status_code == 400 and "100%" in r.json()["detail"]
    assert (
        db_session.query(EmployeeBankAccount)
        .filter(EmployeeBankAccount.employee_id == emp.id)
        .count()
        == 2
    )


class _Acct:
    def __init__(self, name, dtype, value="0", priority=0):
        self.nickname = name
        self.deposit_type = dtype
        self.deposit_value = Decimal(value)
        self.priority = priority


def test_the_split_engine_never_overpays_or_goes_negative():
    import pytest

    net = Decimal("1000.00")

    # percentages over 100% (saved before the check above): the later one
    # gets what is left, the remainder nothing
    allocs = _split_net_pay(
        net,
        [
            _Acct("a", DepositType.PERCENT, "70", 1),
            _Acct("b", DepositType.PERCENT, "50", 2),
            _Acct("rest", DepositType.REMAINDER),
        ],
    )
    assert [(a.nickname, amt) for a, amt in allocs] == [
        ("a", Decimal("700.00")),
        ("b", Decimal("300.00")),
    ]

    # a fixed amount larger than the check pays the check
    allocs = _split_net_pay(
        net,
        [
            _Acct("big", DepositType.FIXED, "1500", 1),
            _Acct("rest", DepositType.REMAINDER),
        ],
    )
    assert [(a.nickname, amt) for a, amt in allocs] == [("big", Decimal("1000.00"))]

    # every case sums to net pay and nothing is negative
    for accts in (
        [_Acct("f", DepositType.FIXED, "0.01", 1), _Acct("r", DepositType.REMAINDER)],
        [
            _Acct("p", DepositType.PERCENT, "33.33", 1),
            _Acct("r", DepositType.REMAINDER),
        ],
        [_Acct("p", DepositType.PERCENT, "100", 1)],
    ):
        allocs = _split_net_pay(net, accts)
        assert sum(amt for _, amt in allocs) == net
        assert all(amt > 0 for _, amt in allocs)

    # splits that leave pay over with no Balance Remaining account stop the
    # file rather than underpay
    with pytest.raises(ValueError, match="Balance Remaining"):
        _split_net_pay(net, [_Acct("f", DepositType.FIXED, "100", 1)])


def test_the_portal_keeps_the_balance_remaining_account_while_splits_need_it(
    client, db_session
):
    """Removing, switching off or retyping the Balance Remaining account
    while a fixed or percent account is active would stop the direct deposit
    file for the whole pay run, so the portal refuses each with a sentence."""
    emp = _employee_with_cookie(client, db_session)
    rest = _account(db_session, emp, DepositType.REMAINDER, last4="1111")
    fixed = _account(db_session, emp, DepositType.FIXED, last4="2222", value="50.00")

    gone = client.post(f"/portal/bank/{rest.id}/delete", follow_redirects=False)
    off = client.post(
        f"/portal/bank/{rest.id}/update",
        data={"deposit_type": "remainder"},  # the Active box left unticked
        follow_redirects=False,
    )
    retyped = client.post(
        f"/portal/bank/{rest.id}/update",
        data={"deposit_type": "percent", "deposit_value": "50", "is_active": "true"},
        follow_redirects=False,
    )
    for r in (gone, off, retyped):
        assert r.status_code == 303
        assert "error=" in r.headers["location"]
        assert "Balance+Remaining" in r.headers["location"]
    db_session.refresh(rest)
    assert rest.is_active and rest.deposit_type == DepositType.REMAINDER

    # a plain save of the same account still goes through
    same = client.post(
        f"/portal/bank/{rest.id}/update",
        data={"deposit_type": "remainder", "is_active": "true", "nickname": "Main"},
        follow_redirects=False,
    )
    assert "updated=1" in same.headers["location"]

    # once the split is gone, the balance account can go too
    assert (
        "removed=1"
        in client.post(
            f"/portal/bank/{fixed.id}/delete", follow_redirects=False
        ).headers["location"]
    )
    assert (
        "removed=1"
        in client.post(
            f"/portal/bank/{rest.id}/delete", follow_redirects=False
        ).headers["location"]
    )
