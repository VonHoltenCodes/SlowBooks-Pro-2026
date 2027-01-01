"""59cd1aaabaad — emailed pay stubs (#1950): employees.stub_password_mode
and stub_password_enc, and the tables pay_stub_emails and
pay_stub_email_schedules. Walked as its own step on a SQLite file at the
revision before (an employee that exists keeps its record and starts on the
usual password rule), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server."""

import secrets
import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "b2010a5e7c31"
REVISION = "59cd1aaabaad"
ROOT = Path(__file__).resolve().parent.parent
TABLES = {"pay_stub_emails", "pay_stub_email_schedules"}
COLUMNS = {"stub_password_mode", "stub_password_enc"}
# four digits that are nobody's, made per run
FOUR = str(3000 + secrets.randbelow(7000))
INSERT = (
    "INSERT INTO employees (first_name, last_name, ssn_last_four, pay_type, "
    "pay_rate, pay_frequency, filing_status, state_allowances, "
    "state_extra_withholding, lst_exempt, scorp_shareholder) VALUES ('Lee', "
    f"'Park', '{FOUR}', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0, {{f}}, {{f}})"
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
    con.execute(INSERT.format(f=0))
    con.commit()
    con.close()
    return db


def _columns(db, table="employees"):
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


def _row(db, columns="first_name, ssn_last_four"):
    con = sqlite3.connect(db)
    try:
        return con.execute(f"SELECT {columns} FROM employees").fetchone()
    finally:
        con.close()


def test_the_migration_follows_the_one_before_and_there_is_one_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    # later migrations follow this one (#2015's is the next)
    assert len(script.get_heads()) == 1


def test_upgrade_adds_the_columns_and_tables_and_keeps_the_employee(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert not COLUMNS & _columns(db) and not TABLES & _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert COLUMNS <= _columns(db) and TABLES <= _tables(db)
    assert _row(db) == ("Lee", FOUR)
    # every employee that exists starts on the usual rule, with no password
    assert _row(db, "stub_password_mode, stub_password_enc") == ("default", None)
    assert {"pay_stub_id", "status", "recipient", "password_rule", "error"} <= _columns(
        db, "pay_stub_emails"
    )
    assert {"pay_run_id", "send_on", "status", "note"} <= _columns(
        db, "pay_stub_email_schedules"
    )
    # no column of either table could hold a password or a digit of a number
    for table in TABLES:
        assert not [
            c for c in _columns(db, table) if "password" in c and c != "password_rule"
        ]
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_a_stub_is_in_the_table_once(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    con = sqlite3.connect(db)
    try:
        con.execute(
            "INSERT INTO pay_runs (period_start, period_end, pay_date) "
            "VALUES ('2026-09-13', '2026-09-26', '2026-10-02')"
        )
        con.execute("INSERT INTO pay_stubs (pay_run_id, employee_id) VALUES (1, 1)")
        row = (
            "INSERT INTO pay_stub_emails (pay_run_id, pay_stub_id, employee_id, "
            "status, \"trigger\") VALUES (1, 1, 1, 'sending', 'now')"
        )
        con.execute(row)
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(row)
        sched = (
            "INSERT INTO pay_stub_email_schedules (pay_run_id, send_on, status) "
            "VALUES (1, '2026-10-01', 'scheduled')"
        )
        con.execute(sched)
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(sched)
    finally:
        con.close()


def test_downgrade_drops_them_and_keeps_the_record(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    con = sqlite3.connect(db)
    con.execute(
        "UPDATE employees SET stub_password_mode = 'own', "
        "stub_password_enc = 'v1:placeholder'"
    )
    con.commit()
    con.close()
    command.downgrade(_cfg(_url(db)), PREV)
    assert not COLUMNS & _columns(db) and not TABLES & _tables(db)
    assert _row(db) == ("Lee", FOUR)


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            conn.execute(sa.text(INSERT.format(f="false")))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert COLUMNS <= {c["name"] for c in insp.get_columns("employees")}
        assert TABLES <= set(insp.get_table_names())
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT stub_password_mode, stub_password_enc FROM employees")
            ).fetchall() == [("default", None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        assert not COLUMNS & {c["name"] for c in insp.get_columns("employees")}
        assert not TABLES & set(insp.get_table_names())
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT first_name, ssn_last_four FROM employees")
            ).fetchall() == [("Lee", FOUR)]
    finally:
        engine.dispose()
