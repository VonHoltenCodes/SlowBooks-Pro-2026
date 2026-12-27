"""The invoices called drafts before a draft was kept out of the books are
all posted, so d2340a6c51f7 calls them Open: that word and nothing else
changes, in an open period or a closed one, on SQLite and on PostgreSQL
(where SLOWBOOKS_TEST_POSTGRES_URL names a server). A backup from before it
comes through the same migration when it is restored."""

import shutil

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.orm import sessionmaker

from app.models.invoices import Invoice, InvoiceStatus
from app.services import stored_figures
from tests.test_migration_brokerage_1696 import _cfg, _url
from tests.test_restore_triggers_1843 import STAMP, _restore, books  # noqa: F401
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

BELOW = "c1206c8d4e21"
REVISION = "d2340a6c51f7"
STATUSES = ("DRAFT", "SENT", "PARTIAL", "PAID", "VOID", "DRAFT")

BOOKS = (
    "INSERT INTO settings (key, value) VALUES ('closing_date', '2026-01-31')",
    "INSERT INTO customers (id, name, is_active) VALUES (1, 'Acme Fence', {t})",
    "INSERT INTO accounts (id, account_number, name, account_type, is_active,"
    " balance) VALUES (1, '1100', 'Accounts Receivable', 'ASSET', {t}, 600),"
    " (2, '4000', 'Sales', 'INCOME', {t}, 600)",
    "INSERT INTO payments (id, customer_id, date, amount, is_voided)"
    " VALUES (1, 1, '2026-03-05', 140, {f})",
)


def _fill(engine):
    """One invoice in each status, each with its entry; the first is a draft
    in the closed period and the last one in the open period."""
    yes, no = ("1", "0") if engine.dialect.name == "sqlite" else ("true", "false")
    with engine.begin() as conn:
        for sql in BOOKS:
            conn.execute(sa.text(sql.format(t=yes, f=no)))
        for i, status in enumerate(STATUSES, start=1):
            paid = {"PARTIAL": 40, "PAID": 100}.get(status, 0)
            due = 0 if status == "VOID" else 100 - paid
            for sql in (
                "INSERT INTO transactions (id, date, description, source_type,"
                " source_id) VALUES (:i, :d, 'Invoice', 'invoice', :i)",
                "INSERT INTO transaction_lines (transaction_id, account_id, debit,"
                " credit) VALUES (:i, 1, 100, 0), (:i, 2, 0, 100)",
                "INSERT INTO invoices (id, invoice_number, customer_id, date,"
                " status, subtotal, tax_amount, total, tax_rate, amount_paid,"
                " balance_due, transaction_id, updated_at) VALUES (:i, :n, 1, :d,"
                f" '{status}', 100, 0, 100, 0, :paid, :due, :i,"
                " '2026-03-09 10:00:00')",
            ):
                asked = {"i": i, "n": str(1000 + i), "d": f"2026-0{i}-15"}
                asked.update(paid=paid, due=due)
                wanted = {k: v for k, v in asked.items() if f":{k}" in sql}
                conn.execute(sa.text(sql), wanted)
            if paid:
                conn.execute(
                    sa.text(
                        "INSERT INTO payment_allocations (payment_id, invoice_id,"
                        f" amount, from_remainder) VALUES (1, :i, :paid, {no})"
                    ),
                    {"i": i, "paid": paid},
                )


def _all(engine) -> dict:
    """Every row of every table, as stored."""
    insp = sa.inspect(engine)
    with engine.connect() as conn:
        return {
            table: [
                dict(row)
                for row in conn.execute(
                    sa.text(f'SELECT * FROM "{table}" ORDER BY 1')
                ).mappings()
            ]
            for table in insp.get_table_names()
            if table != "alembic_version"
        }


def _of_then(now: dict, then: dict) -> dict:
    """What is there now, of the tables and columns there were then: a
    later migration may add a table or a column, and may not change what
    was already stored."""
    out = {}
    for table, rows in then.items():
        columns = set(rows[0]) if rows else None
        out[table] = [
            {k: v for k, v in row.items() if columns is None or k in columns}
            for row in now[table]
        ]
        if columns is None:
            assert not now[table], table
    return out


def _opened(before: dict) -> dict:
    rows = [
        {**row, "status": "OPEN" if row["status"] == "DRAFT" else row["status"]}
        for row in before["invoices"]
    ]
    return {**before, "invoices": rows}


def _walk(url):
    engine = sa.create_engine(url)
    try:
        command.upgrade(_cfg(url), BELOW)
        _fill(engine)
        before = _all(engine)
        command.upgrade(_cfg(url), REVISION)
        assert _all(engine) == _opened(before)
        command.upgrade(_cfg(url), "head")
        with sessionmaker(bind=engine)() as db:
            # owed as they were, by the row and by the definition
            assert stored_figures.every(db) == {}
            first = db.get(Invoice, 1)
            assert (first.status, first.balance_due) == (InvoiceStatus.OPEN, 100)
            # a draft from here on is one that is not in the books
            db.add(
                Invoice(
                    id=50,
                    invoice_number="1050",
                    customer_id=1,
                    date=first.date,
                    status=InvoiceStatus.DRAFT,
                    total=30,
                )
            )
            db.commit()
            owed = db.execute(
                sa.text(
                    "SELECT invoice_id, balance_due FROM sbp_invoice_settlement"
                    " WHERE invoice_id IN (1, 6, 50) ORDER BY invoice_id"
                )
            ).all()
            assert [tuple(r) for r in owed] == [(1, 100), (6, 100), (50, 0)]
        # the older version would read that one as posted
        with pytest.raises(RuntimeError, match="not in the books"):
            command.downgrade(_cfg(url), BELOW)
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM invoices WHERE id = 50"))
        command.downgrade(_cfg(url), BELOW)
        assert _all(engine) == before
        command.upgrade(_cfg(url), "head")
        assert _of_then(_all(engine), before) == _opened(before)
    finally:
        engine.dispose()


def test_drafts_become_open_and_nothing_else_changes(tmp_path):
    _walk(_url(tmp_path / "books.db"))


def test_the_same_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


def test_an_older_backups_drafts_come_in_as_posted(
    client, books, tmp_path  # noqa: F811
):
    made = tmp_path / "older.db"
    engine = sa.create_engine(_url(made))
    command.upgrade(_cfg(_url(made)), BELOW)
    _fill(engine)
    before = _all(engine)
    engine.dispose()
    shutil.copy(made, books.backups / STAMP)
    # the backup has to be this company's for the folder to list it
    engine = sa.create_engine(_url(books.backups / STAMP))
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO settings (key, value)"
                " VALUES ('company_name', 'Harbor Light Bakery')"
            )
        )
    engine.dispose()
    r = _restore(client, STAMP)
    assert r.status_code == 200, r.text
    engine = sa.create_engine(_url(books.live))
    after = _all(engine)
    engine.dispose()
    want = _opened(before)
    after = _of_then(after, before)
    for table in ("invoices", "transactions", "transaction_lines", "accounts"):
        assert after[table] == want[table], table
