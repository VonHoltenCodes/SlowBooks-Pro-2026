"""c2f95a3e1696 — a state's trust account rule and the brokerage's own funds
(#1696): two new tables, and nullable columns on the deals, the trust ledger
and the trust accounts. Walked as its own step on a SQLite file at the revision
before (a deal and a trust account already there keep every value), and on
PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil

import pytest

from tests.test_migration_brokerage_1696 import _cfg, _query, _tables, _url
from tests.test_migration_brokerage_trust_1696 import _a_deal_in, _columns
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "b8e41c7d1696"
REVISION = "c2f95a3e1696"
TABLES = {"trust_own_entries", "trust_statements"}
COLUMNS = {
    "brokerage_deals": {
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
    "trust_entries": {
        "deposited_date",
        "deposit_clock",
        "paid_by",
        "on_behalf_of",
        "receipt_given_date",
    },
    "trust_accounts": {
        "bank_address",
        "own_minimum",
        "own_minimum_proof",
        "deal_id",
    },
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


def _old_books(tmp_path):
    """A company file at the revision before, with one deal in it."""
    db = tmp_path / "old.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    _a_deal_in(db)
    return db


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
    kept = "SELECT property_address, price, seller_names, disputed_date"
    assert _query(db, f"{kept} FROM brokerage_deals") == [
        ("1 Test Lane", 400000, None, None)
    ]
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_the_brokerage_models_match_the_migrated_tables(tmp_path):
    from alembic import command

    import app.models.brokerage as brokerage

    assert {t.__tablename__ for t in brokerage.RULE_TABLES} == TABLES
    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    for model in (
        *brokerage.TRUST_TABLES,
        *brokerage.RULE_TABLES,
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
