"""7bbaa294d86e — an employee number (2.33.1): the employees.employee_number
column and its unique index on lower(employee_number). Walked as its own
step on a SQLite file at the revision before (an employee that exists keeps
its record and starts with no number: nothing is made up), and on
PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "e1568d2f7a3c"
REVISION = "7bbaa294d86e"
INDEX = "uq_employees_employee_number_lower"
ROOT = Path(__file__).resolve().parent.parent

_TEMPLATE = {}

_INSERT = (
    "INSERT INTO employees (first_name, last_name, ssn_last_four, pay_type, "
    "pay_rate, pay_frequency, filing_status, state_allowances, "
    "state_extra_withholding) VALUES ('{0}', 'Sample', '0042', 'HOURLY', 20, "
    "'BIWEEKLY', 'SINGLE', 0, 0)"
)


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
    con.execute(_INSERT.format("Lee"))
    con.execute(_INSERT.format("Robin"))
    con.commit()
    con.close()
    return db


def _columns(db):
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute("PRAGMA table_info(employees)")}
    finally:
        con.close()


def _indexes(db):
    con = sqlite3.connect(db)
    try:
        return {
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' "
                "AND tbl_name = 'employees'"
            )
        }
    finally:
        con.close()


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_the_column_empty_and_one_number_per_employee(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert "employee_number" not in _columns(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert "employee_number" in _columns(db)
    assert INDEX in _indexes(db)
    con = sqlite3.connect(db)
    # nothing made up: every employee there starts with none
    assert con.execute(
        "SELECT first_name, ssn_last_four, employee_number FROM employees "
        "ORDER BY id"
    ).fetchall() == [("Lee", "0042", None), ("Robin", "0042", None)]
    con.execute("UPDATE employees SET employee_number = 'A-7' WHERE first_name='Lee'")
    con.commit()
    # the same number in another case is the same number
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "UPDATE employees SET employee_number = 'a-7' WHERE first_name='Robin'"
        )
    con.rollback()
    # and many employees may have none
    con.execute(_INSERT.format("Casey"))
    con.commit()
    con.close()
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert INDEX in _indexes(db)


def test_downgrade_drops_the_column_and_keeps_the_record(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    con = sqlite3.connect(db)
    con.execute("UPDATE employees SET employee_number = '1042' WHERE id = 1")
    con.commit()
    con.close()
    command.downgrade(_cfg(_url(db)), PREV)
    assert "employee_number" not in _columns(db)
    assert INDEX not in _indexes(db)
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT first_name, ssn_last_four FROM employees ORDER BY id"
    ).fetchall() == [("Lee", "0042"), ("Robin", "0042")]
    con.close()
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again
    assert INDEX in _indexes(db)


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            conn.execute(sa.text(_INSERT.format("Lee")))
            conn.execute(sa.text(_INSERT.format("Robin")))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert "employee_number" in {c["name"] for c in insp.get_columns("employees")}
        assert INDEX in {i["name"] for i in insp.get_indexes("employees")}
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT employee_number FROM employees")
            ).fetchall() == [(None,), (None,)]
            conn.execute(
                sa.text(
                    "UPDATE employees SET employee_number = 'A-7' "
                    "WHERE first_name = 'Lee'"
                )
            )
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "UPDATE employees SET employee_number = 'a-7' "
                        "WHERE first_name = 'Robin'"
                    )
                )
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        assert "employee_number" not in {
            c["name"] for c in insp.get_columns("employees")
        }
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT first_name FROM employees ORDER BY id")
            ).fetchall() == [("Lee",), ("Robin",)]
    finally:
        engine.dispose()
