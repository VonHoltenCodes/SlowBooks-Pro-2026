"""The cash reading is worked out in steps SQLite can take (#1988).

Deleting an account asks whether anything is posted to it on either basis,
and the cash basis is read from `sbp_cash_ledger`. That view, with the views
it reads opened out, is one statement over some three thousand tables, and
the views under it use common table expressions. SQLite 3.54.0 and 3.54.1
refuse a statement that comes to a common table expression after its
thousandth table, with "VIEWs and/or subqueries nested too deep", so on
those two versions every read of the cash basis failed: the delete of an
unused account answered 500, and so did each cash-basis report.

The error itself needs one of those two versions of SQLite. What is held
here, on any version, is what makes it: no statement the reading runs has
both a common table expression and anywhere near a thousand tables. And that
the steps give the rows the view does."""

import re
import sqlite3
from decimal import Decimal as D
from pathlib import Path

import pytest

from app import cash_reading
from app import db_definitions as defs
from app.models.accounts import Account
from app.models.transactions import LEDGER_BASIS_OPTION, READ_CASH, TransactionLine
from tests.test_cash_basis import (
    _bill,
    _bill_payment,
    _invoice,
    _item,
    _payment,
    _vendor,
)

SAMPLE_IIF = Path(__file__).parent / "fixtures" / "sample_qbmac_opening_balances.iif"

# SQLite 3.54's own figure: SQLITE_LIMIT_EXPR_DEPTH as every build ships it
SQLITE_3_54_STOPS_AT = 1000


def _import_sample(db):
    from app.services.iif_import import import_all

    result = import_all(db, SAMPLE_IIF.read_text(encoding="utf-8"))
    db.commit()
    assert not result.get("errors"), result["errors"]


def _raw(db):
    return db.connection().connection.dbapi_connection


def _read_on_cash(db) -> int:
    """Any read of the cash basis: it makes this transaction's copy."""
    return (
        db.query(TransactionLine)
        .execution_options(**{LEDGER_BASIS_OPTION: READ_CASH})
        .count()
    )


def _tables_read(raw, select: str) -> int:
    """How many tables a statement opens, from the program SQLite compiles
    it to: the highest cursor it opens, and one. SQLite 3.54 counts the
    cursors it has handed out when it comes to a common table expression,
    which this cannot see from outside; the whole statement's count stands
    in for it, so a step is held well under the figure and not at it."""
    opened = [
        row[2]
        for row in raw.execute("EXPLAIN " + select)
        if row[1].startswith("Open") or row[1] == "SorterOpen"
    ]
    return max(opened, default=-1) + 1


def _has_common_table_expression(select: str) -> bool:
    """Whether the statement, or any view it reads however far down, has a
    WITH."""
    views = {
        name: sql
        for (kind, name), sql in defs._statements("sqlite").items()
        if kind == "view"
    }
    seen, waiting = set(), [select]
    while waiting:
        sql = waiting.pop()
        if re.search(r"\bWITH\b", sql):
            return True
        for name in views:
            if name not in seen and re.search(rf"\b{name}\b", sql):
                seen.add(name)
                waiting.append(views[name])
    return False


def _statements_of_one_reading(db) -> list[tuple[str, str]]:
    """[(table, SELECT)] of every table the reading makes to answer one
    question, in the order it makes them."""
    conn = db.connection()
    conn.info.pop(cash_reading._KEPT, None)
    raw, made = _raw(db), []
    raw.set_trace_callback(made.append)
    try:
        _read_on_cash(db)
    finally:
        raw.set_trace_callback(None)
    creates = [
        re.match(r"CREATE TEMPORARY TABLE (\w+) AS (.*)", sql, re.DOTALL)
        for sql in made
    ]
    return [(m.group(1), m.group(2)) for m in creates if m]


def test_an_unused_account_of_an_imported_chart_is_deleted(
    client, db_session, seed_accounts
):
    """The report: a company brought in from an IIF file, and a starter
    account nothing was ever posted to. Under SQLite 3.54 this answered 500."""
    _import_sample(db_session)
    unused = db_session.query(Account).filter_by(name="Auto & Truck Expense").one()
    number = unused.account_number

    r = client.delete(f"/api/accounts/{unused.id}")

    assert r.status_code == 200, r.text
    assert db_session.query(Account).filter_by(account_number=number).first() is None


def test_an_imported_account_with_a_balance_is_still_refused(
    client, db_session, seed_accounts
):
    _import_sample(db_session)
    used = db_session.query(Account).filter_by(name="Insurance", parent_id=None).one()

    r = client.delete(f"/api/accounts/{used.id}")

    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        "'Insurance' has 1 posted transaction line(s) and cannot be deleted. "
        "Deactivate it instead (set is_active=false) to hide it from new "
        "entries while preserving history."
    )
    assert db_session.get(Account, used.id) is not None


def test_no_statement_of_the_reading_is_one_sqlite_3_54_refuses(
    client, db_session, seed_accounts
):
    """Every statement the reading runs either has no common table
    expression, here or in a view under it, or reads far fewer tables than
    SQLite 3.54 stops at."""
    raw = _raw(db_session)
    made = _statements_of_one_reading(db_session)
    assert made, "the reading made no table: this test reads nothing"
    assert made[-1][0] == db_session.connection().info[cash_reading._KEPT]

    too_large, again = [], []
    try:
        for table, select in made:
            tables = _tables_read(raw, select)
            if (
                _has_common_table_expression(select)
                and tables >= SQLITE_3_54_STOPS_AT * 3 // 4
            ):
                too_large.append(f"{table}: {tables} tables")
            # a step the reading has dropped, for the next one to be read
            if not raw.execute(
                "SELECT 1 FROM sqlite_temp_master WHERE name = ?", (table,)
            ).fetchone():
                raw.execute(f"CREATE TEMPORARY TABLE {table} AS {select}")
                again.append(table)
    finally:
        for table in again:
            raw.execute(f"DROP TABLE IF EXISTS temp.{table}")
    assert not too_large, (
        "SQLite 3.54 refuses a statement with a common table expression "
        f"past {SQLITE_3_54_STOPS_AT} tables ('VIEWs and/or subqueries nested "
        f"too deep'): {'; '.join(too_large)}"
    )


def test_the_steps_are_dropped_once_the_copy_is_made(client, db_session, seed_accounts):
    conn = db_session.connection()
    conn.info.pop(cash_reading._KEPT, None)
    _read_on_cash(db_session)

    left = [
        name
        for (name,) in _raw(db_session).execute(
            "SELECT name FROM sqlite_temp_master WHERE name LIKE 'sbp_cash_now_%'"
        )
    ]
    assert left == [conn.info[cash_reading._KEPT]]


def test_the_steps_give_the_rows_and_columns_of_the_view(
    client, db_session, seed_accounts, seed_customer
):
    """Invoices and a bill part paid, a payment with money left over and one
    voided: the copy made in steps is the view, row for row, value for value
    and type for type."""
    cust, vendor = seed_customer.id, _vendor(client)["id"]
    items = [_item(client, f"Kind {n}", n)["id"] for n in ("4000", "4100", "4200")]
    invoices = [
        _invoice(
            client,
            cust,
            f"2026-02-{day:02d}",
            [{"rate": rate, "item_id": i} for i in items],
            tax,
        )
        for day, rate, tax in ((1, 3.33, 0), (2, 7.77, 0.0725), (3, 1.01, 0))
    ]
    bill = _bill(
        client,
        vendor,
        "2026-02-04",
        [{"rate": 4.44, "account_id": seed_accounts[n].id} for n in ("6000", "6100")],
    )
    _payment(client, cust, "2026-03-09", D("5.00"), [(invoices[0]["id"], D("5.00"))])
    _payment(client, cust, "2026-03-02", D("9.07"), [(invoices[1]["id"], D("9.00"))])
    undone = _payment(
        client, cust, "2026-03-05", D("2.00"), [(invoices[2]["id"], D("2.00"))]
    )
    assert client.post(f"/api/payments/{undone['id']}/void").status_code == 200
    _bill_payment(client, vendor, "2026-03-03", D("3.10"), [(bill["id"], D("3.10"))])

    db_session.flush()
    raw = _raw(db_session)
    columns = [c.name for c in defs.cash_ledger.columns]
    asked = ", ".join(f"{c}, typeof({c})" for c in columns)
    try:
        # as the reading made its copy before it took steps
        raw.execute("CREATE TEMPORARY TABLE whole AS SELECT * FROM sbp_cash_ledger")
    except sqlite3.OperationalError as refused:
        if "nested too deep" not in str(refused):
            raise
        pytest.skip("this SQLite cannot read the view whole to compare with")
    db_session.connection().info.pop(cash_reading._KEPT, None)
    copy = cash_reading.ledger(db_session)
    try:
        assert copy != cash_reading.LEDGER
        described = [
            raw.execute(f"PRAGMA temp.table_info({table})").fetchall()
            for table in (copy, "whole")
        ]
        assert [row[1] for row in described[0]] == columns
        assert described[0] == described[1]
        rows = [
            raw.execute(f"SELECT {asked} FROM {table} ORDER BY id").fetchall()
            for table in (copy, "whole")
        ]
        assert rows[0] == rows[1]
        worked_out = [row for row in rows[1] if row[0] > defs.LINE_ID_BASE]
        assert len(worked_out) >= 12, "the scenario recognized too little to compare"
    finally:
        raw.execute("DROP TABLE temp.whole")
