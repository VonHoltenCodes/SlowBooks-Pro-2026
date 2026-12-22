"""f17c4b9e2a60 — local tax jurisdictions (#1691): three tables and four
employee columns. Walked as its own step on a SQLite file at the revision
before (an employee that exists keeps the flat local rate and gets no
jurisdiction), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a
server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "a657e16ad0d5"
REVISION = "f17c4b9e2a60"
ROOT = Path(__file__).resolve().parent.parent
TABLES = {"local_tax_jurisdictions", "local_tax_rates", "pay_stub_local_taxes"}
COLUMNS = {
    "resident_tax_jurisdiction_id",
    "work_tax_jurisdiction_id",
    "lst_exempt",
    "lst_exempt_reason",
}
EMPLOYEE = (
    "INSERT INTO employees (id, first_name, last_name, employee_number, pay_type,"
    " pay_rate, pay_frequency, filing_status, state_allowances,"
    " state_extra_withholding, local_tax_rate)"
    " VALUES ({id}, 'Avery', 'Sample', '{number}', 'HOURLY', 20, 'BIWEEKLY',"
    " 'SINGLE', 0, 0, 1.5)"
)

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
    con.execute(EMPLOYEE.format(id=1, number="A-7"))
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


def _a_number_belongs_to_one_employee(db):
    con = sqlite3.connect(db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(EMPLOYEE.format(id=2, number="a-7"))
    finally:
        con.close()


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_them_and_keeps_the_flat_rate(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert not TABLES & _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLES <= _tables(db)
    assert COLUMNS <= _columns(db, "employees")
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT first_name, local_tax_rate, resident_tax_jurisdiction_id,"
        " work_tax_jurisdiction_id, lst_exempt, lst_exempt_reason FROM employees"
    ).fetchall() == [("Avery", 1.5, None, None, 0, None)]
    con.close()
    # the rebuilt table keeps its index on lower(employee_number)
    _a_number_belongs_to_one_employee(db)
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_the_models_match_the_migrated_tables(tmp_path):
    from alembic import command

    import app.models  # noqa: F401
    from app.database import Base

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    for table in TABLES:
        assert _columns(db, table) == set(Base.metadata.tables[table].columns.keys())
    assert COLUMNS <= set(Base.metadata.tables["employees"].columns.keys())


def test_downgrade_drops_them_and_keeps_the_employee(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert not TABLES & _tables(db)
    assert not COLUMNS & _columns(db, "employees")
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT first_name, employee_number, local_tax_rate FROM employees"
    ).fetchall() == [("Avery", "A-7", 1.5)]
    con.close()
    _a_number_belongs_to_one_employee(db)
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            conn.execute(sa.text(EMPLOYEE.format(id=1, number="A-7")))
        command.upgrade(cfg, REVISION)
        with engine.connect() as conn:
            assert conn.execute(
                sa.text(
                    "SELECT lst_exempt, work_tax_jurisdiction_id FROM employees"
                    " WHERE id = 1"
                )
            ).fetchall() == [(False, None)]
        assert TABLES <= set(sa.inspect(engine).get_table_names())
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        assert not TABLES & set(insp.get_table_names())
        assert not COLUMNS & {c["name"] for c in insp.get_columns("employees")}
        command.upgrade(cfg, REVISION)
    finally:
        engine.dispose()
