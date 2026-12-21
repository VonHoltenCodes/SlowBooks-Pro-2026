"""8f3880caf321 — union payroll, piece 5 (#1654): certified payroll and
prevailing wage. A local's kind (every local that exists reads "union"),
the certified payroll jobs, weeks and classifications, the plan credits and
each time entry as a stub paid it. Walked as its own step on a SQLite file
at the revision before, and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "d72f2630e918"
REVISION = "8f3880caf321"
ROOT = Path(__file__).resolve().parent.parent
TABLES = {
    "certified_payroll_jobs",
    "certified_payroll_reports",
    "certified_payroll_classes",
    "prevailing_plan_credits",
    "pay_stub_certified_entries",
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


def _old_books(tmp_path):
    db = tmp_path / "old.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO union_locals (id, name, association_member, is_active)"
        " VALUES (1, 'Test Local 1', 0, 1)"
    )
    con.commit()
    con.close()
    return db


def _tables(db):
    con = sqlite3.connect(db)
    try:
        return {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        con.close()


def _columns(db, table):
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_the_migration_follows_the_fund_reports():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_them_and_every_local_is_a_union_local(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLES <= _tables(db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT name, kind FROM union_locals").fetchall() == [
        ("Test Local 1", "union")
    ]
    con.close()
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_downgrade_drops_them_and_keeps_the_locals(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert not (TABLES & _tables(db))
    assert "kind" not in _columns(db, "union_locals")
    con = sqlite3.connect(db)
    assert con.execute("SELECT name FROM union_locals").fetchall() == [
        ("Test Local 1",)
    ]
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
                    "INSERT INTO union_locals (id, name, association_member,"
                    " is_active) VALUES (1, 'Test Local 1', false, true)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert TABLES <= set(insp.get_table_names())
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT kind FROM union_locals")
            ).fetchall() == [("union",)]
        command.upgrade(cfg, REVISION)
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        assert not (TABLES & set(insp.get_table_names()))
        assert "kind" not in {c["name"] for c in insp.get_columns("union_locals")}
    finally:
        engine.dispose()
