"""a657e16ad0d5 — which save wrote an audit row (2.33.1): the
audit_log.save_id column. Walked as its own step on a SQLite file at the
revision before (every row there keeps its values and starts with no id:
nothing is made up), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "7bbaa294d86e"
REVISION = "a657e16ad0d5"
ROOT = Path(__file__).resolve().parent.parent

_TEMPLATE = {}

_INSERT = (
    "INSERT INTO audit_log (table_name, record_id, action, source, username) "
    "VALUES ('customers', {0}, 'INSERT', 'api', 'sample-user')"
)
_ROWS = "SELECT table_name, record_id, action, source, username FROM audit_log"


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
    con.execute(_INSERT.format(1))
    con.execute(_INSERT.format(2))
    con.commit()
    con.close()
    return db


def _columns(db):
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute("PRAGMA table_info(audit_log)")}
    finally:
        con.close()


def _rows(db, sql=_ROWS + " ORDER BY id"):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


_KEPT = [
    ("customers", 1, "INSERT", "api", "sample-user"),
    ("customers", 2, "INSERT", "api", "sample-user"),
]


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_the_column_empty_and_keeps_every_row(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert "save_id" not in _columns(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert "save_id" in _columns(db)
    assert _rows(db) == _KEPT
    # nothing made up: every row there has no save, and is read by the clock
    assert _rows(db, "SELECT save_id FROM audit_log") == [(None,), (None,)]
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert "save_id" in _columns(db)


def test_downgrade_drops_the_column_and_keeps_every_row(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    con = sqlite3.connect(db)
    con.execute("UPDATE audit_log SET save_id = 'a1b2' WHERE record_id = 1")
    con.commit()
    con.close()
    command.downgrade(_cfg(_url(db)), PREV)
    assert "save_id" not in _columns(db)
    assert _rows(db) == _KEPT
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again
    assert "save_id" in _columns(db)


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            conn.execute(sa.text(_INSERT.format(1)))
            conn.execute(sa.text(_INSERT.format(2)))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert "save_id" in {c["name"] for c in insp.get_columns("audit_log")}
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT save_id FROM audit_log ORDER BY id")
            ).fetchall() == [(None,), (None,)]
            conn.execute(sa.text("UPDATE audit_log SET save_id = 'a1b2'"))
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        assert "save_id" not in {c["name"] for c in insp.get_columns("audit_log")}
        with engine.begin() as conn:
            assert [
                tuple(r)
                for r in conn.execute(sa.text(_ROWS + " ORDER BY id")).fetchall()
            ] == _KEPT
    finally:
        engine.dispose()
