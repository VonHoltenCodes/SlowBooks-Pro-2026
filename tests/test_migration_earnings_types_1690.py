"""c41d7e9a1690 — earnings types (#1690): the list of them and a pay stub's
lines. Walked as its own step on a SQLite file at the revision before (a pay
stub there keeps every figure and has no lines), and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "a657e16ad0d5"
REVISION = "c41d7e9a1690"
ROOT = Path(__file__).resolve().parent.parent
TABLES = {"earnings_types", "pay_stub_earnings"}

_TEMPLATE = {}

_INSERTS = [
    "INSERT INTO employees (id, first_name, last_name, pay_type, pay_rate, "
    "pay_frequency, filing_status, state_allowances, state_extra_withholding)"
    " VALUES (1, 'Hal', 'Example', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0)",
    "INSERT INTO pay_runs (id, period_start, period_end, pay_date, status, "
    "run_type) VALUES (1, '2026-07-01', '2026-07-14', '2026-07-20', "
    "'PROCESSED', 'REGULAR')",
    "INSERT INTO pay_stubs (id, pay_run_id, employee_id, hours, gross_pay, "
    "net_pay) VALUES (1, 1, 1, 80, 1600, 1300)",
]
_STUB = "SELECT hours, gross_pay, net_pay FROM pay_stubs"
_TYPE = "INSERT INTO earnings_types (name, calc_method) VALUES ('{0}', 'hours_rate')"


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
    _run(db, *_INSERTS)
    return db


def _tables(db):
    return {r[0] for r in _run(db, "SELECT name FROM sqlite_master")}


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_empty_tables_and_keeps_the_stub(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert not TABLES & _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLES <= _tables(db)
    assert _run(db, _STUB) == [(80, 1600, 1300)]
    for table in TABLES:
        assert _run(db, f"SELECT count(*) FROM {table}") == [(0,)]
    # a type is subject to every tax unless switched off
    _run(db, _TYPE.format("Holiday"))
    assert _run(
        db,
        "SELECT subject_federal, subject_state, subject_local, subject_ss, "
        "subject_medicare, subject_futa, subject_suta, counts_overtime, "
        "is_active FROM earnings_types",
    ) == [(1, 1, 1, 1, 1, 1, 1, 0, 1)]
    with pytest.raises(sqlite3.IntegrityError):
        _run(db, _TYPE.format("HOLIDAY"))
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


# added by b83e5d2c1729 (#1729), which has its own test
_LATER = {"non_cash", "shareholders_only"}


def test_the_tables_match_the_models(tmp_path):
    import sqlalchemy as sa
    from alembic import command

    from app.models.earnings_types import EarningsType, PayStubEarning

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    engine = sa.create_engine(_url(db))
    try:
        insp = sa.inspect(engine)
        for model in (EarningsType, PayStubEarning):
            table = model.__table__
            made = {c["name"]: c for c in insp.get_columns(table.name)}
            columns = [c for c in table.columns if c.name not in _LATER]
            assert set(made) == {c.name for c in columns}
            for column in columns:
                assert made[column.name]["nullable"] == column.nullable, column
                assert str(made[column.name]["type"]) == str(
                    column.type.compile(engine.dialect)
                ), column
            assert {i["name"] for i in insp.get_indexes(table.name)} >= {
                i.name for i in table.indexes
            } - {"uq_earnings_types_name_lower"}
    finally:
        engine.dispose()


def test_downgrade_drops_them_and_keeps_the_stub(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert not TABLES & _tables(db)
    assert _run(db, _STUB) == [(80, 1600, 1300)]
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            for statement in _INSERTS:
                conn.execute(sa.text(statement))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        assert TABLES <= set(sa.inspect(engine).get_table_names())
        with engine.begin() as conn:
            conn.execute(sa.text(_TYPE.format("Holiday")))
            assert conn.execute(
                sa.text("SELECT subject_ss, counts_overtime FROM earnings_types")
            ).fetchall() == [(True, False)]
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(sa.text(_TYPE.format("HOLIDAY")))
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        assert not TABLES & set(sa.inspect(engine).get_table_names())
        with engine.begin() as conn:
            assert conn.execute(sa.text(_STUB)).fetchall() == [(80, 1600, 1300)]
    finally:
        engine.dispose()
