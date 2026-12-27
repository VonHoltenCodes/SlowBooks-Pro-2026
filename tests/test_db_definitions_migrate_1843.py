"""The views holding each figure's one definition, and the triggers that
keep the figures stored on the rows to them, stay out of a migration's
way (#1843): alembic takes them out before it changes a schema and puts them
back once the schema is this build's. Walked over 7e2a47052486, which on
SQLite rebuilds invoices, bills, credit memos and vendor credits by copying,
dropping and renaming them, and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import CommandLine

from app import db_definitions
from tests.test_migration_brokerage_1696 import _cfg, _url
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

REBUILDS_INVOICES = "7e2a47052486"
BEFORE_IT = "b1351d4e7a2c"
INDEXES = "b1843d0c5a71"
BEFORE_INDEXES = "d4b91c7e1631"

LOOKUPS = {
    ("payment_allocations", "payment_id"),
    ("payment_allocations", "invoice_id"),
    ("credit_applications", "credit_memo_id"),
    ("credit_applications", "invoice_id"),
    ("bill_payment_allocations", "bill_payment_id"),
    ("bill_payment_allocations", "bill_id"),
    ("credit_memos", "customer_id"),
}

BOOKS = (
    "INSERT INTO customers (id, name, is_active) VALUES (1, 'Acme Fence', {t})",
    "INSERT INTO invoices (id, invoice_number, customer_id, date, status, total,"
    " tax_rate) VALUES (1, '1001', 1, '2026-03-01', 'PARTIAL', 100, 0)",
    "INSERT INTO payments (id, customer_id, date, amount, is_voided)"
    " VALUES (1, 1, '2026-03-05', 60, {f})",
    "INSERT INTO payment_allocations (id, payment_id, invoice_id, amount,"
    " from_remainder) VALUES (1, 1, 1, 40, {f})",
)


def _views(engine, whole=None) -> set[str]:
    """The sbp_ views there are; with them always comes every trigger."""
    with engine.connect() as conn:
        found = set(db_definitions._installed(conn))
    every = set(whole or db_definitions._statements(engine.dialect.name))
    assert found in (set(), every)
    return {name for kind, name in found if kind == "view"}


def _paid(engine, amount) -> tuple:
    """What the invoice's row says after another payment is applied to it by
    plain SQL, which only a trigger puts there."""
    with engine.begin() as conn:
        conn.execute(
            sa.text("UPDATE payment_allocations SET amount = :a WHERE invoice_id = 1"),
            {"a": amount},
        )
        return tuple(
            conn.execute(sa.text("SELECT amount_paid, balance_due FROM invoices")).one()
        )


def _indexed(engine) -> set[tuple]:
    insp = sa.inspect(engine)
    return {
        (table, ix["column_names"][0])
        for table in {t for t, _ in LOOKUPS}
        for ix in insp.get_indexes(table)
    } & LOOKUPS


def _acme(engine) -> tuple:
    b = db_definitions.customer_balance
    with engine.connect() as conn:
        return tuple(
            conn.execute(
                sa.select(b.c.open_invoices, b.c.unapplied_payments, b.c.balance)
            ).one()
        )


def _first_ones(engine) -> dict:
    """The views and triggers that need nothing a later migration added: the
    cash basis came with a column of its own, and what a payment settled of a
    journal line (#1288) with two tables, which PostgreSQL wants there before
    a view that reads them, or reads a view that does."""
    early, later = {}, {"payment_ledger_applications"}
    for (kind, name), sql in db_definitions._statements(engine.dialect.name).items():
        if name.startswith("sbp_cash_") or any(word in sql for word in later):
            later.add(name)
        else:
            early[(kind, name)] = sql
    # the ones that read a rebuilt table are still among them
    assert {("view", "sbp_invoice_settlement"), ("view", "sbp_bill_settlement")} <= set(
        early
    )
    return early


def _walk(url):
    engine = sa.create_engine(url)
    yes, no = ("1", "0") if engine.dialect.name == "sqlite" else ("true", "false")
    every = set(db_definitions.definitions(engine.dialect.name))
    try:
        command.upgrade(_cfg(url), BEFORE_IT)
        assert _views(engine) == set(), "an older schema has no use for them"
        with engine.begin() as conn:
            for sql in BOOKS:
                conn.execute(sa.text(sql.format(t=yes, f=no)))
            # as a build that knows them would have left the file
            early = _first_ones(engine)
            for sql in early.values():
                conn.execute(sa.text(sql))
        assert _views(engine, early) == {n for kind, n in early if kind == "view"}
        command.upgrade(_cfg(url), REBUILDS_INVOICES)
        assert _views(engine) == set()
        command.upgrade(_cfg(url), "head")
        assert _views(engine) == every
        assert _acme(engine) == (60, 20, 40)
        assert _paid(engine, 41) == (41, 59)
        assert _paid(engine, 40) == (40, 60)
        assert _indexed(engine) == LOOKUPS
        # nothing to do is nothing changed
        command.upgrade(_cfg(url), "head")
        assert _views(engine) == every
        command.downgrade(_cfg(url), BEFORE_INDEXES)
        assert _views(engine) == set()
        assert _indexed(engine) == set()
        command.upgrade(_cfg(url), "head")
        assert _views(engine) == every
        assert _acme(engine) == (60, 20, 40)
    finally:
        engine.dispose()


def test_a_migration_that_rebuilds_invoices_runs_over_the_views(tmp_path):
    _walk(_url(tmp_path / "books.db"))


def test_the_same_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


def test_left_in_place_they_would_stop_it(tmp_path, monkeypatch):
    """What the setting aside is for: without it that migration fails."""
    url = _url(tmp_path / "books.db")
    engine = sa.create_engine(url)
    try:
        command.upgrade(_cfg(url), BEFORE_IT)
        with engine.begin() as conn:
            db_definitions.install(conn)
        monkeypatch.setattr(db_definitions, "drop", lambda connection: None)
        with pytest.raises(sa.exc.OperationalError, match="sbp_"):
            command.upgrade(_cfg(url), REBUILDS_INVOICES)
    finally:
        engine.dispose()


def test_asking_what_revision_it_is_leaves_them(tmp_path, monkeypatch):
    url = _url(tmp_path / "books.db")
    command.upgrade(_cfg(url), "head")
    monkeypatch.setattr(
        db_definitions, "drop", lambda connection: pytest.fail("the views were dropped")
    )
    cfg = _cfg(url)
    cfg.cmd_opts = CommandLine().parser.parse_args(["current"])
    command.current(cfg)
