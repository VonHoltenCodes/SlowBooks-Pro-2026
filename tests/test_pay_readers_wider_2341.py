"""Pay kept from a reader without payroll access, outside job costing
(2.34.1).

A time-off bank's dollars are its hours at the employee's pay rate, and its
journal entries name the employee beside those dollars. An account's
register shows a labor line's own text. A pay run's burden line for a
benefit names the employee. The audit log kept rows of payroll tables whose
own routes are an administrator's. Each is read here as an administrator
and as a bookkeeper."""

from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.audit import AuditLog
from app.models.payroll import Employee
from app.models.transactions import Transaction
from app.services import labor_text
from app.services.audit_redaction import HR_TABLES
from app.services.entry_text import header_text
from tests.test_labor_rate_readers_2341 import _reader


@pytest.fixture()
def tokens(client, db_session):
    """A client of its own on an API token of each role without payroll."""
    return {
        role: _reader(client, db_session, role, "token")
        for role in ("bookkeeper", "accountant", "readonly")
    }


@pytest.fixture()
def bank(client, db_session):
    """One employee at 40.00 an hour with 10 hours of vacation, valued."""
    emp = Employee(
        first_name="Ann", last_name="Crew", pay_type="hourly", pay_rate=Decimal("40")
    )
    db_session.add(emp)
    db_session.commit()
    policy = client.post(
        "/api/pto/policies",
        json={"name": "Vacation", "pto_type": "vacation", "accrual_rate": 10},
    )
    assert policy.status_code == 201, policy.text
    made = client.post(
        "/api/pto/accruals",
        json={"employee_id": emp.id, "policy_id": policy.json()["id"], "balance": 10},
    )
    assert made.status_code == 201, made.text
    valued = client.post(f"/api/pto/accruals/{made.json()['id']}/revalue", json={})
    assert valued.status_code == 200, valued.text
    return valued.json()


def test_an_administrator_reads_a_banks_dollars(client, bank):
    assert bank["balance"] == 10
    assert bank["dollar_balance"] == 400
    assert client.get("/api/pto/accruals").json()[0]["dollar_balance"] == 400


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_a_reader_without_payroll_reads_the_hours_and_not_the_dollars(
    client, bank, tokens, role
):
    rows = tokens[role].get("/api/pto/accruals")
    assert rows.status_code == 200, rows.text
    row = rows.json()[0]
    assert row["balance"] == 10
    assert row["dollar_balance"] is None


def test_a_bookkeeper_runs_an_accrual_and_does_not_revalue(client, bank, tokens):
    ran = tokens["bookkeeper"].post(f"/api/pto/accruals/{bank['id']}/accrue", json={})
    assert ran.status_code == 200, ran.text
    assert ran.json()["dollar_balance"] is None
    assert ran.json()["balance"] > 10
    refused = tokens["bookkeeper"].post(
        f"/api/pto/accruals/{bank['id']}/revalue", json={}
    )
    assert refused.status_code == 403
    assert "administrator" in refused.json()["detail"]


@pytest.mark.parametrize(
    "text, said",
    [
        ("PTO accrual — Ann Crew — Vacation", "PTO accrual — Vacation"),
        ("PTO taken — Ann Crew — Sick leave", "PTO taken — Sick leave"),
        (
            "PTO request cancelled — Ann Crew — Vacation",
            "PTO request cancelled — Vacation",
        ),
        ("PTO revaluation — Ann Crew — Vacation", "PTO revaluation — Vacation"),
        (
            "PTO carryover forfeiture — Ann Crew — Vacation",
            "PTO carryover forfeiture — Vacation",
        ),
        ("Labor burden: Health (HLTH) — Ann Crew", "Labor burden: Health (HLTH)"),
        ("Labor burden 20% — Ann Crew", "Labor burden 20%"),
        ("Employer payroll taxes — Ann Crew", "Employer payroll taxes"),
        ("PTO fundraiser — spring", "PTO fundraiser — spring"),
        ("Deposit — Ann Crew — refund", "Deposit — Ann Crew — refund"),
    ],
)
def test_the_words_a_reader_without_payroll_is_given(text, said):
    assert labor_text.without_pay(text) == said


def test_a_benefits_burden_line_is_marked_as_burden():
    text = labor_text.burden_text("Health (HLTH)", "Ann Crew")
    assert text == "Labor burden: Health (HLTH) — Ann Crew"
    assert any(mark in text for mark in labor_text.LABOR_MARKS)


def test_an_entrys_header_is_read_as_its_reader_is_given_it(db_session):
    txn = Transaction(
        date=date(2026, 7, 1), description="PTO accrual — Ann Crew — Vacation"
    )
    db_session.add(txn)
    db_session.commit()
    assert header_text(txn) == "PTO accrual — Ann Crew — Vacation"
    db_session.info[labor_text.INFO_KEY] = True
    try:
        assert header_text(txn) == "PTO accrual — Vacation"
    finally:
        db_session.info.pop(labor_text.INFO_KEY, None)


def _labor_entry(client, db_session):
    """A journal entry whose lines read as a posted labor line does."""
    accounts = db_session.query(Account).order_by(Account.id).limit(2).all()
    made = client.post(
        "/api/journal",
        json={
            "date": "2026-07-01",
            "description": "Job cost JC-0001 - Deck",
            "lines": [
                {
                    "account_id": accounts[0].id,
                    "debit": 440,
                    "credit": 0,
                    "description": "Ann Crew: 11.00 cost hrs @ 40.0000",
                },
                {
                    "account_id": accounts[1].id,
                    "debit": 0,
                    "credit": 440,
                    "description": "Offset: Ann Crew: 11.00 cost hrs @ 40.0000",
                },
            ],
        },
    )
    assert made.status_code in (200, 201), made.text
    return accounts[0].id


def test_an_accounts_register_gives_labor_without_the_name_or_rate(
    client, db_session, seed_accounts, tokens
):
    account_id = _labor_entry(client, db_session)
    # the entry is dated in 2026: the year is named, as the report read
    # with no dates is this year to date
    address = (
        f"/api/reports/account-transactions?account_id={account_id}"
        "&start_date=2026-01-01&end_date=2026-12-31"
    )
    whole = client.get(address)
    assert whole.status_code == 200, whole.text
    assert "Ann Crew" in whole.text and "40.0000" in whole.text
    for role in ("bookkeeper", "accountant", "readonly"):
        read = tokens[role].get(address)
        assert read.status_code == 200, read.text
        assert "Ann Crew" not in read.text, role
        assert "40.0000" not in read.text, role
        assert "Labor: 11.00 cost hrs" in read.text, role


def test_the_audit_log_keeps_payroll_tables_for_an_administrator(
    client, db_session, bank, tokens
):
    for table in (
        "pto_accruals",
        "pto_requests",
        "pay_stub_certified_entries",
        "pay_stub_union_wages",
        "pay_stub_union_funds",
        "prevailing_plan_credits",
        "certified_payroll_classes",
        "certified_payroll_reports",
    ):
        assert table in HR_TABLES
    assert db_session.query(AuditLog).filter_by(table_name="pto_accruals").count()
    seen = client.get("/api/audit?table_name=pto_accruals").json()
    rows = seen["items"] if isinstance(seen, dict) else seen
    assert rows
    for role in ("bookkeeper", "accountant"):
        read = tokens[role].get("/api/audit?limit=500")
        assert read.status_code == 200, read.text
        body = read.json()
        rows = body["items"] if isinstance(body, dict) else body
        assert all(r["table_name"] != "pto_accruals" for r in rows), role


def test_a_time_off_entry_names_no_one_as_its_payee_or_in_find(
    client, db_session, seed_accounts, bank, tokens
):
    """The 2.34.1 gate: an entry with no counterparty is named by its own
    heading, so a time-off entry's Payee and Name columns, and Find by its
    amount, gave the employee."""
    accounts = db_session.query(Account).order_by(Account.id).limit(2).all()
    made = client.post(
        "/api/journal",
        json={
            "date": "2026-07-01",
            "description": "PTO revaluation — Ann Crew — Vacation",
            "lines": [
                {"account_id": accounts[0].id, "debit": 371.3, "credit": 0},
                {"account_id": accounts[1].id, "debit": 0, "credit": 371.3},
            ],
        },
    )
    assert made.status_code in (200, 201), made.text
    reads = [
        f"/api/reports/account-transactions?account_id={accounts[0].id}"
        "&start_date=2026-01-01&end_date=2026-12-31",
        "/api/search?q=371.30",
        "/api/reports/profit-loss-detail?start_date=2026-01-01&end_date=2026-12-31",
    ]
    assert "Ann Crew" in client.get(reads[0]).text
    assert "Ann Crew" in client.get(reads[1]).text
    for role in ("bookkeeper", "accountant", "readonly"):
        for address in reads:
            read = tokens[role].get(address)
            assert read.status_code == 200, (role, address, read.text)
            assert "Ann Crew" not in read.text, (role, address)
    found = tokens["bookkeeper"].get(reads[1]).text
    assert "PTO revaluation — Vacation" in found
