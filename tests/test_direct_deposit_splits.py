"""Direct-deposit split amount input, validation, and editing in portal & admin API."""

from decimal import Decimal

from app.models.bank_accounts import BankAccountKind, DepositType, EmployeeBankAccount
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
