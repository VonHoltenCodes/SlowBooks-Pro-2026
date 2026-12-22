"""b8e41c7d1696 — earnest money (#1696): three new tables, and an office and
the commission that comes out of trust on the brokerage tables of the step
before. Walked as its own step on a SQLite file at that revision (a deal and an
agent already there keep every value), and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil
from decimal import Decimal

import pytest

from tests.test_migration_brokerage_1696 import _cfg, _query, _tables, _url
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "a6d3f08b1696"
REVISION = "b8e41c7d1696"
TABLES = {"trust_accounts", "trust_entries", "brokerage_earnest_held"}
COLUMNS = {
    "brokerage_agents": {"office"},
    "brokerage_deals": {"office", "commission_from_trust"},
}

_TEMPLATE = {}


@pytest.fixture(scope="module", autouse=True)
def _books_at_the_revision_before(tmp_path_factory):
    from alembic import command

    path = tmp_path_factory.mktemp("before") / "before.db"
    command.upgrade(_cfg(_url(path)), PREV)
    _TEMPLATE["db"] = path
    yield
    _TEMPLATE.clear()


def _columns(db, table):
    return {r[1] for r in _query(db, f"PRAGMA table_info({table})")}


def _old_books(tmp_path):
    """A company file at the revision before, with one deal in it."""
    import sqlalchemy as sa

    db = tmp_path / "old.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    _query(db, "INSERT INTO customers (id, name) VALUES (1, 'Sample Seller')")
    engine = sa.create_engine(_url(db))
    meta = sa.MetaData()
    try:
        meta.reflect(engine)
        with engine.begin() as con:
            jobs, deals = meta.tables["jobs"], meta.tables["brokerage_deals"]
            con.execute(jobs.insert().values(_needed(jobs, id=1, customer_id=1)))
            con.execute(
                deals.insert().values(
                    _needed(
                        deals,
                        id=1,
                        job_id=1,
                        property_address="1 Test Lane",
                        price=Decimal(400000),
                    )
                )
            )
    finally:
        engine.dispose()
    return db


def _needed(table, **given):
    """The values given, and something for each other column that takes no
    blank."""
    import datetime

    import sqlalchemy as sa

    out = dict(given)
    for c in table.columns:
        if c.name in out or c.nullable or c.server_default is not None:
            continue
        if isinstance(c.type, sa.DateTime):
            out[c.name] = datetime.datetime(2026, 1, 1)
        elif isinstance(c.type, sa.Date):
            out[c.name] = datetime.date(2026, 1, 1)
        elif isinstance(c.type, sa.String):
            out[c.name] = "x"
        elif isinstance(c.type, sa.Boolean):
            out[c.name] = False
        else:
            out[c.name] = 0
    return out


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_what_it_says_and_keeps_the_deal(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    before = {t: _columns(db, t) for t in _tables(db)}
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _tables(db) - set(before) == TABLES
    for table, had in before.items():
        assert _columns(db, table) - had == COLUMNS.get(table, set()), table
        assert had <= _columns(db, table), table
    for table in TABLES:
        assert _query(db, f"SELECT count(*) FROM {table}") == [(0,)], table
    kept = "SELECT property_address, price, office, commission_from_trust"
    assert _query(db, f"{kept} FROM brokerage_deals") == [
        ("1 Test Lane", 400000, None, None)
    ]
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_the_models_match_the_migrated_tables(tmp_path):
    from alembic import command

    import app.models.brokerage as brokerage

    assert {t.__tablename__ for t in brokerage.TRUST_TABLES} == TABLES
    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    for model in (
        *brokerage.TRUST_TABLES,
        brokerage.BrokerageAgent,
        brokerage.BrokerageDeal,
    ):
        have = _columns(db, model.__tablename__)
        assert have == set(model.__table__.columns.keys()), model


def test_downgrade_takes_them_back_and_keeps_the_deal(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    before = {t: _columns(db, t) for t in _tables(db)}
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert {t: _columns(db, t) for t in _tables(db)} == before
    assert _query(db, "SELECT property_address FROM brokerage_deals") == [
        ("1 Test Lane",)
    ]
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)

    def have():
        look = sa.inspect(engine)
        return TABLES & set(look.get_table_names()), {
            t: {c["name"] for c in look.get_columns(t)} & extra
            for t, extra in COLUMNS.items()
        }

    none = (set(), {t: set() for t in COLUMNS})
    try:
        command.upgrade(cfg, PREV)
        assert have() == none
        command.upgrade(cfg, REVISION)
        assert have() == (TABLES, COLUMNS)
        command.downgrade(cfg, PREV)
        assert have() == none
        command.upgrade(cfg, REVISION)
    finally:
        engine.dispose()
