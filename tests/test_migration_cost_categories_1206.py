"""c1206c8d4e21 — cost categories (#1206): the list, and the columns that name
one. Walked as its own step on a SQLite file at the revision before (an
invoice line, an item and an account that exist are in no category and are
otherwise as they were), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server. Going back takes the list and the columns away and keeps the
rest."""

from pathlib import Path

import pytest
import sqlalchemy as sa

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

REVISION = "c1206c8d4e21"
ROOT = Path(__file__).resolve().parent.parent
ADDED = {
    "items": {"cost_category_id"},
    "accounts": {"cost_category_id"},
    "invoice_lines": {
        "cost_category_id",
        "cost_category_name",
        "cost_category_order",
        "is_category_markup",
        "post_account_id",
        "markup_account_id",
    },
}


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    from alembic import command
    from alembic.script import ScriptDirectory

    cfg = _cfg(url)
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1
    # read from the chain, so the step can be placed after another one
    prev = script.get_revision(REVISION).down_revision
    engine = sa.create_engine(url)

    def has():
        insp = sa.inspect(engine)
        return {
            table: columns & {c["name"] for c in insp.get_columns(table)}
            for table, columns in ADDED.items()
        }

    def rows(query):
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(sa.text(query))]

    def foreign_keys(table):
        return {
            (f["constrained_columns"][0], f["referred_table"])
            for f in sa.inspect(engine).get_foreign_keys(table)
        }

    none = {table: set() for table in ADDED}
    kept = "SELECT description, amount, is_taxable FROM invoice_lines"
    try:
        command.upgrade(cfg, prev)
        # the first migration makes the tables from the models as they are
        # now, so all of it may be there already
        if has() != none:
            command.stamp(cfg, REVISION)
            command.downgrade(cfg, prev)
        assert has() == none
        assert not sa.inspect(engine).has_table("cost_categories")
        with engine.begin() as conn:
            meta = sa.MetaData()

            def add(into, **values):
                table = sa.Table(into, meta, autoload_with=conn)
                return conn.execute(
                    table.insert().values(**values)
                ).inserted_primary_key[0]

            account = add(
                "accounts", name="Sample Income", account_type="INCOME", is_active=True
            )
            item = add(
                "items",
                name="Sample item",
                item_type="SERVICE",
                income_account_id=account,
            )
            customer = add("customers", name="Sample Customer")
            invoice = add(
                "invoices",
                invoice_number="S-1",
                customer_id=customer,
                status="SENT",
                date=sa.func.current_date(),
                total=5,
            )
            add(
                "invoice_lines",
                invoice_id=invoice,
                item_id=item,
                description="Sample line",
                amount=5,
                is_taxable=True,
            )
        before = rows(kept)
        assert len(before) == 1

        command.upgrade(cfg, REVISION)
        assert has() == ADDED
        assert ("cost_category_id", "cost_categories") in foreign_keys("items")
        assert ("cost_category_id", "cost_categories") in foreign_keys("accounts")
        assert {
            ("cost_category_id", "cost_categories"),
            ("post_account_id", "accounts"),
            ("markup_account_id", "accounts"),
        } <= foreign_keys("invoice_lines")
        assert rows(kept) == before
        assert rows(
            "SELECT cost_category_id, cost_category_name, post_account_id, "
            "markup_account_id FROM invoice_lines"
        ) == [(None,) * 4]
        assert not rows("SELECT is_category_markup FROM invoice_lines")[0][0]
        # the two it comes with, neither in use
        assert [
            (name, order, bool(active), pct, bool(own), posting)
            for name, order, active, pct, own, posting in rows(
                "SELECT name, sort_order, is_active, markup_pct, "
                "markup_own_line, posting FROM cost_categories ORDER BY sort_order"
            )
        ] == [
            ("Consultant services", 1, False, 0, True, "item"),
            ("Reimbursable expenses", 2, False, 0, True, "item"),
        ]
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(sa.text("UPDATE cost_categories SET posting = 'elsewhere'"))
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE invoice_lines SET cost_category_id = "
                    "(SELECT MIN(id) FROM cost_categories)"
                )
            )
            conn.execute(sa.text("UPDATE cost_categories SET name = name || ' x'"))

        # over what is already there: nothing to do, and no second pair
        command.stamp(cfg, prev)
        command.upgrade(cfg, REVISION)
        assert [n for (n,) in rows("SELECT name FROM cost_categories ORDER BY id")] == [
            "Consultant services x",
            "Reimbursable expenses x",
        ]

        command.downgrade(cfg, prev)
        assert has() == none
        assert not sa.inspect(engine).has_table("cost_categories")
        assert rows(kept) == before
        assert ("income_account_id", "accounts") in foreign_keys("items")

        command.upgrade(cfg, REVISION)  # and up again
        assert has() == ADDED
        assert rows(kept) == before
    finally:
        engine.dispose()


def test_the_step_on_sqlite(tmp_path):
    _walk("sqlite:///" + (tmp_path / "books.db").as_posix())


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
