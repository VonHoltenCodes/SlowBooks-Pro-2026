"""a6d3f08b1696 — brokerage (#1696): eleven new tables and no change to any
other. Walked as its own step on a SQLite file at the revision before (a
vendor that exists is untouched and is no agent), and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "f17c4b9e2a60"
REVISION = "a6d3f08b1696"
ROOT = Path(__file__).resolve().parent.parent
TABLES = {
    "commission_plans",
    "commission_plan_tiers",
    "commission_plan_fees",
    "brokerage_teams",
    "brokerage_agents",
    "agent_charges",
    "brokerage_deals",
    "brokerage_deal_agents",
    "brokerage_deal_referrals",
    "brokerage_deal_bills",
    "agent_charges_taken",
}

# added to these tables by the next steps (b8e41c7d1696, then c2f95a3e1696)
LATER = {
    "brokerage_agents": {"office"},
    "brokerage_deals": {
        "office",
        "commission_from_trust",
        "seller_names",
        "buyer_names",
        "notice_date",
        "direction_kind",
        "direction_date",
        "direction_note",
        "disputed_date",
        "dispute_note",
        "dispute_outcome",
        "dispute_outcome_date",
    },
}

_TEMPLATE = {}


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


def _query(db, sql):
    con = sqlite3.connect(db)
    try:
        rows = con.execute(sql).fetchall()
        con.commit()
        return rows
    finally:
        con.close()


def _old_books(tmp_path):
    db = tmp_path / "old.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    _query(db, "INSERT INTO vendors (id, name) VALUES (1, 'Sample Vendor')")
    return db


def _tables(db):
    return {
        r[0] for r in _query(db, "SELECT name FROM sqlite_master WHERE type='table'")
    }


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_the_tables_and_touches_nothing_else(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    before = _tables(db)
    assert not TABLES & before
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _tables(db) - before == TABLES
    for table in TABLES:
        assert _query(db, f"SELECT count(*) FROM {table}") == [(0,)], table
    assert _query(db, "SELECT id, name FROM vendors") == [(1, "Sample Vendor")]
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_the_models_match_the_migrated_tables(tmp_path):
    from alembic import command

    import app.models.brokerage as brokerage

    assert {t.__tablename__ for t in brokerage.TABLES} == TABLES
    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    for model in brokerage.TABLES:
        have = {r[1] for r in _query(db, f"PRAGMA table_info({model.__tablename__})")}
        later = LATER.get(model.__tablename__, set())
        assert have == set(model.__table__.columns.keys()) - later, model


def test_downgrade_drops_them_and_keeps_the_vendor(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert not TABLES & _tables(db)
    assert _query(db, "SELECT name FROM vendors") == [("Sample Vendor",)]
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        command.upgrade(cfg, REVISION)
        assert TABLES <= set(sa.inspect(engine).get_table_names())
        command.downgrade(cfg, PREV)
        assert not TABLES & set(sa.inspect(engine).get_table_names())
        command.upgrade(cfg, REVISION)
    finally:
        engine.dispose()
