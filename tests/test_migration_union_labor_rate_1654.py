"""a8fb9295db45 — union labor rate sheet setups (#1654, piece 4): the table
of the burden setups the labor rate sheet is figured with. Walked as its
own step on a SQLite file at the revision before (nothing that exists
changes), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a
server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "d72f2630e918"
REVISION = "a8fb9295db45"
ROOT = Path(__file__).resolve().parent.parent
TABLE = "union_labor_rate_setups"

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
        " VALUES (1, 'Test Local 30', 0, 1)"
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


def test_the_migration_follows_fund_reports():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_it_and_keeps_what_is_there(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert TABLE not in _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLE in _tables(db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT name FROM union_locals").fetchall() == [
        ("Test Local 30",)
    ]
    # a row with only its name takes the defaults
    con.execute(f"INSERT INTO {TABLE} (name) VALUES ('Test Setup')")
    assert con.execute(
        f"SELECT is_default, ss_percent, gl_base, profit_base FROM {TABLE}"
    ).fetchall() == [(0, 0, "wages", "subtotal")]
    con.commit()
    con.close()
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_downgrade_drops_it(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert TABLE not in _tables(db)
    assert "union_locals" in _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        command.upgrade(cfg, REVISION)  # its own step (#770)
        assert TABLE in set(sa.inspect(engine).get_table_names())
        with engine.begin() as conn:
            conn.execute(sa.text(f"INSERT INTO {TABLE} (name) VALUES ('Test Setup')"))
            assert conn.execute(
                sa.text(f"SELECT is_default, gl_base FROM {TABLE}")
            ).fetchall() == [(False, "wages")]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        assert TABLE not in set(sa.inspect(engine).get_table_names())
    finally:
        engine.dispose()
