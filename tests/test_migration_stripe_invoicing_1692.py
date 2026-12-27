"""d1692a5c3e70: what Stripe Invoicing keeps (#1692). Walked up, down and up
again over an invoice already in the books, on a SQLite file and on
PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import sqlalchemy as sa
from alembic import command

from app import db_definitions
from app.models.stripe_invoices import StripeInvoice, StripeInvoiceCredit
from tests.test_migration_w2_box12_1728 import _cfg
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "d2340a6c51f7"
REVISION = "d1692a5c3e70"
ADDED = {
    "customers": {"stripe_customer_id", "stripe_customer_livemode"},
    "items": {"stripe_tax_code", "stripe_product_id"},
    "invoices": {"stripe_invoice_number"},
}
TABLES = {"stripe_invoices", "stripe_invoice_credits"}
BOOKS = (
    "INSERT INTO customers (id, name, is_active) VALUES (1, 'Acme Fence', {t})",
    "INSERT INTO invoices (id, invoice_number, customer_id, date, status, total,"
    " tax_rate) VALUES (1, '1001', 1, '2026-03-01', 'SENT', 100, 0)",
)


def _there(engine, whole):
    insp = sa.inspect(engine)
    for table, columns in ADDED.items():
        have = columns & {c["name"] for c in insp.get_columns(table)}
        assert have == (columns if whole else set())
    assert TABLES & set(insp.get_table_names()) == (TABLES if whole else set())


def _walk(url):
    cfg = _cfg(url)
    command.upgrade(cfg, PREV)
    engine = sa.create_engine(url)
    try:
        lit = {"t": sa.true().compile(engine).string}
        with engine.begin() as conn:
            for statement in BOOKS:
                conn.execute(sa.text(statement.format(**lit)))
        _there(engine, False)
        command.upgrade(cfg, REVISION)
        _there(engine, True)
        for model in (StripeInvoice, StripeInvoiceCredit):
            table = model.__table__
            assert {
                c["name"] for c in sa.inspect(engine).get_columns(table.name)
            } == set(table.columns.keys())
        command.downgrade(cfg, PREV)
        _there(engine, False)
        command.upgrade(cfg, "head")
        _there(engine, True)
        with engine.begin() as conn:
            row = conn.execute(
                sa.text("SELECT total, stripe_invoice_number FROM invoices")
            ).one()
            assert (int(row[0]), row[1]) == (100, None)
            # the views and triggers came back with it
            assert set(db_definitions._installed(conn)) == set(
                db_definitions._statements(engine.dialect.name)
            )
    finally:
        engine.dispose()


def test_up_down_and_up_again(tmp_path):
    _walk("sqlite:///" + (tmp_path / "books.db").as_posix())


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
