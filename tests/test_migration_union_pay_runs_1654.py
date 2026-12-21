"""5b8e2d4c7a91 — union pay runs (#1654): a time entry's classification and
second-wage mark, a fund's benefit code, and the two tables of what a pay
stub was paid and charged from a sheet. Walked as its own step on a SQLite
file at the revision before (a time entry that exists keeps its hours and
is not shift work), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "ef0e37ee346e"
REVISION = "5b8e2d4c7a91"
ROOT = Path(__file__).resolve().parent.parent
TABLES = {"pay_stub_union_wages", "pay_stub_union_funds"}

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


def _old_books(tmp_path):
    db = tmp_path / "old.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO employees (id, first_name, last_name, pay_type, pay_rate, "
        "pay_frequency, filing_status, state_allowances, state_extra_withholding)"
        " VALUES (1, 'Lee', 'Park', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0)"
    )
    con.execute(
        "INSERT INTO time_entries (employee_id, date, hours_regular, status)"
        " VALUES (1, '2026-07-06', 8, 'APPROVED')"
    )
    con.commit()
    con.close()
    return db


def _columns(db, table):
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def _tables(db):
    con = sqlite3.connect(db)
    try:
        return {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        con.close()


def test_the_migration_is_the_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    # the union fund reports (#1654, piece 3) follow it
    assert script.get_revision("d72f2630e918").down_revision == REVISION


def test_upgrade_adds_the_columns_and_tables_and_keeps_the_time(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert not TABLES & _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLES <= _tables(db)
    assert {"union_classification_id", "union_second_wage"} <= _columns(
        db, "time_entries"
    )
    assert "benefit_code_id" in _columns(db, "union_funds")
    con = sqlite3.connect(db)
    row = con.execute(
        "SELECT hours_regular, union_classification_id, union_second_wage"
        " FROM time_entries"
    ).fetchone()
    con.close()
    assert row == (8, None, 0)
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_downgrade_drops_them_and_keeps_the_time(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert not TABLES & _tables(db)
    assert not {"union_classification_id", "union_second_wage"} & _columns(
        db, "time_entries"
    )
    assert "benefit_code_id" not in _columns(db, "union_funds")
    con = sqlite3.connect(db)
    assert con.execute("SELECT hours_regular FROM time_entries").fetchone() == (8,)
    con.close()
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO employees (id, first_name, last_name, pay_type,"
                    " pay_rate, pay_frequency, filing_status, state_allowances,"
                    " state_extra_withholding) VALUES (1, 'Lee', 'Park', 'HOURLY',"
                    " 20, 'BIWEEKLY', 'SINGLE', 0, 0)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO time_entries (employee_id, date, hours_regular,"
                    " status) VALUES (1, '2026-07-06', 8, 'APPROVED')"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert TABLES <= set(insp.get_table_names())
        cols = {c["name"] for c in insp.get_columns("time_entries")}
        assert {"union_classification_id", "union_second_wage"} <= cols
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT union_second_wage FROM time_entries")
            ).fetchall() == [(False,)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        assert not TABLES & set(insp.get_table_names())
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT hours_regular FROM time_entries")
            ).fetchall() == [(8,)]
    finally:
        engine.dispose()
