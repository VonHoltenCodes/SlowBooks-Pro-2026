"""c2015a7e4b90 — items.custom1 to items.custom5 (#2015): the five plain-text
fields of the company's own on an item. Walked as its own step on a SQLite
file at the revision before (an item there keeps every figure and gets five
empty fields), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a
server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "e3b71c4d9a26"
REVISION = "c2015a7e4b90"
ROOT = Path(__file__).resolve().parent.parent
COLUMNS = ("custom1", "custom2", "custom3", "custom4", "custom5")

_TEMPLATE = {}

_INSERT = (
    "INSERT INTO items (id, name, code, item_type, rate, cost, "
    "allows_negative_price, allows_fractional_quantity, track_inventory, "
    "quantity_on_hand, reorder_point, avg_cost) VALUES "
    "(1, 'Widget', 'WID-100', 'PRODUCT', 12.5, 7.25, {0}, {1}, {1}, 40, 5, 7.25)"
)
_ITEM = "SELECT name, code, rate, cost, quantity_on_hand, avg_cost FROM items"
_KEPT = [("Widget", "WID-100", 12.5, 7.25, 40, 7.25)]


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _url(db):
    return "sqlite:///" + db.as_posix()


@pytest.fixture(scope="module", autouse=True)
def _books_at_the_revision_before(tmp_path_factory):
    from alembic import command

    path = tmp_path_factory.mktemp("before") / "before.db"
    command.upgrade(_cfg(_url(path)), PREV)
    _TEMPLATE["db"] = path
    yield
    _TEMPLATE.clear()


def _run(db, *statements):
    con = sqlite3.connect(db)
    try:
        for s in statements:
            rows = con.execute(s).fetchall()
        con.commit()
        return rows
    finally:
        con.close()


def _old_books(tmp_path):
    db = tmp_path / "old.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    _run(db, _INSERT.format(0, 1))
    return db


def _item_columns(db):
    return [r[1] for r in _run(db, "PRAGMA table_info(items)")]


def test_the_migration_is_the_one_head_after_the_one_before():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    assert len(script.get_heads()) == 1


def test_upgrade_adds_five_empty_fields_and_keeps_the_item(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert not set(COLUMNS) & set(_item_columns(db))
    command.upgrade(_cfg(_url(db)), REVISION)
    assert set(COLUMNS) <= set(_item_columns(db))
    assert _run(db, _ITEM) == _KEPT
    assert _run(
        db, "SELECT custom1, custom2, custom3, custom4, custom5 FROM items"
    ) == [(None, None, None, None, None)]
    _run(db, "UPDATE items SET custom1 = 'A-14-3', custom5 = 'Top shelf'")
    # run again over what is already there: nothing to do, nothing lost
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _run(db, "SELECT custom1, custom5 FROM items") == [("A-14-3", "Top shelf")]


def test_the_columns_match_the_model(tmp_path):
    import sqlalchemy as sa
    from alembic import command

    from app.models.items import Item

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    engine = sa.create_engine(_url(db))
    try:
        table = Item.__table__
        made = {c["name"]: c for c in sa.inspect(engine).get_columns("items")}
        assert set(made) == {c.name for c in table.columns}
        for name in COLUMNS:
            column = table.columns[name]
            assert made[name]["nullable"] is True and column.nullable
            assert str(made[name]["type"]) == str(column.type.compile(engine.dialect))
    finally:
        engine.dispose()


def test_downgrade_drops_them_and_keeps_the_item(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    _run(db, "UPDATE items SET custom2 = 'Aisle 4'")
    command.downgrade(_cfg(_url(db)), PREV)
    assert not set(COLUMNS) & set(_item_columns(db))
    assert _run(db, _ITEM) == _KEPT
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again
    assert _run(db, "SELECT custom2 FROM items") == [(None,)]


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)

    def columns():
        return {c["name"] for c in sa.inspect(engine).get_columns("items")}

    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            conn.execute(sa.text(_INSERT.format("false", "true")))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        assert set(COLUMNS) <= columns()
        with engine.begin() as conn:
            conn.execute(sa.text("UPDATE items SET custom1 = 'A-14-3'"))
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT custom1 FROM items")).fetchall() == [
                ("A-14-3",)
            ]
        command.downgrade(cfg, PREV)
        assert not set(COLUMNS) & columns()
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT name, code FROM items")).fetchall() == [
                ("Widget", "WID-100")
            ]
    finally:
        engine.dispose()
