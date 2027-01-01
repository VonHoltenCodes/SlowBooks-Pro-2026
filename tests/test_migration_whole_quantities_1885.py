"""e5a8c1d7b3f2: items.allows_fractional_quantity (#1885). Walked up, down
and up again over a company that already has items, one of them with a
count that is not whole, on a SQLite file and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import sqlalchemy as sa
from alembic import command

from app import db_definitions
from app.models.items import Item
from tests.test_migration_w2_box12_1728 import _cfg
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "d1b4f7e2a9c6"
REVISION = "e5a8c1d7b3f2"
COLUMN = "allows_fractional_quantity"
BOOKS = (
    "INSERT INTO items (id, name, item_type, allows_negative_price,"
    " track_inventory, quantity_on_hand, reorder_point, avg_cost)"
    " VALUES (1, 'Cedar picket', 'PRODUCT', {f}, {f}, 2.5, 0, 0)",
    "INSERT INTO items (id, name, item_type, allows_negative_price,"
    " track_inventory, quantity_on_hand, reorder_point, avg_cost)"
    " VALUES (2, 'Site visit', 'SERVICE', {f}, {f}, 0, 0, 0)",
)


def _columns(engine):
    return {c["name"]: c for c in sa.inspect(engine).get_columns("items")}


def _walk(url):
    cfg = _cfg(url)
    command.upgrade(cfg, PREV)
    engine = sa.create_engine(url)
    try:
        lit = {"f": sa.false().compile(engine).string}
        with engine.begin() as conn:
            for statement in BOOKS:
                conn.execute(sa.text(statement.format(**lit)))
        assert COLUMN not in _columns(engine)
        command.upgrade(cfg, REVISION)
        assert _columns(engine)[COLUMN]["nullable"] is False
        with engine.begin() as conn:
            # every item there was allows fractions, as it always did, and
            # no count was touched
            rows = conn.execute(
                sa.text(f"SELECT id, {COLUMN}, quantity_on_hand FROM items ORDER BY id")
            ).all()
            assert [(r[0], bool(r[1]), float(r[2])) for r in rows] == [
                (1, True, 2.5),
                (2, True, 0.0),
            ]
            # a row written without the column takes the default
            conn.execute(
                sa.text(
                    "INSERT INTO items (id, name, item_type, allows_negative_price,"
                    " track_inventory, quantity_on_hand, reorder_point, avg_cost)"
                    " VALUES (3, 'Gate latch', 'PRODUCT', {f}, {f}, 0, 0, 0)".format(
                        **lit
                    )
                )
            )
            conn.execute(
                sa.text(f"UPDATE items SET {COLUMN} = {lit['f']} WHERE id = 2")
            )
        command.downgrade(cfg, PREV)
        assert COLUMN not in _columns(engine)
        command.upgrade(cfg, "head")
        # at the head the table is the model's, columns later steps added
        # (an item's custom fields, #2015) included
        assert set(_columns(engine)) == set(Item.__table__.columns.keys())
        with engine.begin() as conn:
            rows = conn.execute(
                sa.text(
                    f"SELECT name, {COLUMN}, quantity_on_hand FROM items ORDER BY id"
                )
            ).all()
            # going back and up again starts every item allowing fractions
            assert [(r[0], bool(r[1]), float(r[2])) for r in rows] == [
                ("Cedar picket", True, 2.5),
                ("Site visit", True, 0.0),
                ("Gate latch", True, 0.0),
            ]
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
