"""ef0e37ee346e — an employee's full Social Security number, encrypted
(#1654): the employees.ssn_enc column. Walked as its own step on a SQLite
file at the revision before (an employee with only the last four keeps
them), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "16742564bf34"
REVISION = "ef0e37ee346e"
ROOT = Path(__file__).resolve().parent.parent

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
        "INSERT INTO employees (first_name, last_name, ssn_last_four, pay_type, "
        "pay_rate, pay_frequency, filing_status, state_allowances, "
        "state_extra_withholding) VALUES ('Lee', 'Park', '0042', 'HOURLY', 20, "
        "'BIWEEKLY', 'SINGLE', 0, 0)"
    )
    con.commit()
    con.close()
    return db


def _columns(db):
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute("PRAGMA table_info(employees)")}
    finally:
        con.close()


def _row(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT first_name, ssn_last_four FROM employees").fetchone()
    finally:
        con.close()


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    # union pay runs (#1654) sit on this one
    assert script.get_revision("5b8e2d4c7a91").down_revision == REVISION


def test_upgrade_adds_the_column_and_keeps_the_last_four(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert "ssn_enc" not in _columns(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert "ssn_enc" in _columns(db)
    assert _row(db) == ("Lee", "0042")
    con = sqlite3.connect(db)
    assert con.execute("SELECT ssn_enc FROM employees").fetchone() == (None,)
    con.close()
    # run again over the column already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_downgrade_drops_the_column_and_keeps_the_record(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    con = sqlite3.connect(db)
    con.execute("UPDATE employees SET ssn_enc = 'v1:placeholder'")
    con.commit()
    con.close()
    command.downgrade(_cfg(_url(db)), PREV)
    assert "ssn_enc" not in _columns(db)
    assert _row(db) == ("Lee", "0042")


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
                    "INSERT INTO employees (first_name, last_name, ssn_last_four,"
                    " pay_type, pay_rate, pay_frequency, filing_status,"
                    " state_allowances, state_extra_withholding) VALUES ('Lee',"
                    " 'Park', '0042', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        cols = {c["name"] for c in sa.inspect(engine).get_columns("employees")}
        assert "ssn_enc" in cols
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        cols = {c["name"] for c in sa.inspect(engine).get_columns("employees")}
        assert "ssn_enc" not in cols
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT first_name, ssn_last_four FROM employees")
            ).fetchall() == [("Lee", "0042")]
    finally:
        engine.dispose()
