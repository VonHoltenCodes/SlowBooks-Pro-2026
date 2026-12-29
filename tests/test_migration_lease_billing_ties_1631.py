"""d4b91c7e1631 — a recurring invoice names the lease it bills, and its lines
say which they are (#1631). Walked as its own step on a SQLite file at the
revision before, with a lease already billed and a schedule that is no
lease's, and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil

import pytest
import sqlalchemy as sa

from tests.test_migration_brokerage_1696 import _cfg, _url
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "b7e2a4c61d90"
REVISION = "d4b91c7e1631"

BOOKS = (
    "INSERT INTO customers (id, name, is_active) VALUES (1, 'Acme Fence', {t})",
    "INSERT INTO customers (id, name, is_active) VALUES (2, 'Corner Auto', {t})",
    "INSERT INTO items (id, name, item_type) VALUES (1, 'Rent', 'SERVICE')",
    "INSERT INTO items (id, name, item_type) VALUES (2, 'Recoveries', 'SERVICE')",
    "INSERT INTO recurring_invoices (id, customer_id, frequency, start_date,"
    " next_due, is_active, tax_rate, invoices_created, end_date) VALUES"
    " (1, 1, 'monthly', '2026-01-15', '2026-02-15', {t}, 0, 1, '2026-12-31')",
    "INSERT INTO recurring_invoices (id, customer_id, frequency, start_date,"
    " next_due, is_active, tax_rate) VALUES"
    " (2, 2, 'monthly', '2026-01-01', '2026-02-01', {t}, 0)",
    "INSERT INTO recurring_invoice_lines (id, recurring_invoice_id, item_id,"
    " quantity, rate, is_taxable) VALUES (1, 1, 1, 1, 1000, {f})",
    "INSERT INTO recurring_invoice_lines (id, recurring_invoice_id, item_id,"
    " quantity, rate, is_taxable) VALUES (2, 1, 2, 1, 100, {f})",
    "INSERT INTO recurring_invoice_lines (id, recurring_invoice_id, item_id,"
    " quantity, rate, is_taxable) VALUES (3, 2, 1, 1, 50, {f})",
    "INSERT INTO leases (id, customer_id, start_date, monthly_rent,"
    " rent_item_id, recoveries_item_id, recurring_invoice_id)"
    " VALUES (7, 1, '2026-01-01', 1000, 1, 2, 1)",
    # a tie that came to name another customer's schedule is not kept
    "INSERT INTO leases (id, customer_id, start_date, monthly_rent,"
    " rent_item_id, recurring_invoice_id) VALUES (8, 1, '2026-01-01', 900, 1, 2)",
)


@pytest.fixture(scope="module")
def before(tmp_path_factory):
    from alembic import command

    path = tmp_path_factory.mktemp("before") / "before.db"
    command.upgrade(_cfg(_url(path)), PREV)
    return path


def _columns(engine, table):
    return {c["name"] for c in sa.inspect(engine).get_columns(table)}


def _rows(engine, sql):
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(sa.text(sql))]


def _walk(url):
    from alembic import command

    engine = sa.create_engine(url)
    yes, no = ("1", "0") if engine.dialect.name == "sqlite" else ("true", "false")
    try:
        with engine.begin() as conn:
            for sql in BOOKS:
                conn.execute(sa.text(sql.format(t=yes, f=no)))
        command.upgrade(_cfg(url), REVISION)
        assert "recurring_invoice_id" not in _columns(engine, "leases")
        ties = _rows(engine, "SELECT id, lease_id FROM recurring_invoices ORDER BY id")
        assert ties == [(1, 7), (2, None)]
        starts = _rows(
            engine, "SELECT id, start_date FROM recurring_invoices ORDER BY id"
        )
        assert [str(d) for _, d in starts] == ["2026-01-01", "2026-01-01"]
        # the end of the term no longer ends it
        ends = _rows(engine, "SELECT end_date FROM recurring_invoices WHERE id = 1")
        assert ends == [(None,)]
        roles = _rows(
            engine, "SELECT id, lease_role FROM recurring_invoice_lines ORDER BY id"
        )
        assert roles == [(1, "rent"), (2, "recoveries"), (3, None)]
        kept = _rows(
            engine, "SELECT id, prorate, billed_through FROM leases ORDER BY id"
        )
        assert [(i, bool(p), str(b)) for i, p, b in kept] == [
            (7, True, "2026-02-14"),  # billed to its next bill
            (8, True, "None"),
        ]
        # one schedule a lease
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    sa.text("UPDATE recurring_invoices SET lease_id = 7 WHERE id = 2")
                )
        # again over what is there: nothing to do
        command.stamp(_cfg(url), PREV)
        command.upgrade(_cfg(url), REVISION)
        command.downgrade(_cfg(url), PREV)
        assert "lease_id" not in _columns(engine, "recurring_invoices")
        assert "lease_role" not in _columns(engine, "recurring_invoice_lines")
        assert not {"prorate", "billed_through"} & _columns(engine, "leases")
        back = _rows(engine, "SELECT id, recurring_invoice_id FROM leases ORDER BY id")
        assert back == [(7, 1), (8, None)]
        assert len(_rows(engine, "SELECT id FROM recurring_invoice_lines")) == 3
        # and up once more from what the downgrade left
        command.upgrade(_cfg(url), REVISION)
        assert (
            _rows(engine, "SELECT id, lease_id FROM recurring_invoices ORDER BY id")
            == ties
        )
    finally:
        engine.dispose()


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_the_walk_on_a_sqlite_file(before, tmp_path):
    db = tmp_path / "old.db"
    shutil.copyfile(before, db)
    _walk(_url(db))


def test_the_walk_on_postgresql(postgres_url):  # noqa: F811
    from alembic import command

    command.upgrade(_cfg(postgres_url), PREV)
    _walk(postgres_url)
