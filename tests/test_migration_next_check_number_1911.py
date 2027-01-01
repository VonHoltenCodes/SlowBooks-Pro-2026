"""e3b71c4d9a26 — accounts.next_check_number (#1911): the next check number
kept on a bank account. Walked as its own step on a SQLite file at the
revision before (an account and a numbered entry there are kept as they
were, and the new column starts empty: nothing is worked out by the
migration), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a
server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "59cd1aaabaad"
REVISION = "e3b71c4d9a26"
ROOT = Path(__file__).resolve().parent.parent
COLUMN = "next_check_number"

_TEMPLATE = {}

_INSERTS = [
    "INSERT INTO accounts (id, name, account_number, account_type, bank_kind, "
    "detail_type, is_active, is_system, balance) VALUES (1, 'Checking', '1000', "
    "'ASSET', 'bank', 'bank', {true}, {true}, 250)",
    "INSERT INTO accounts (id, name, account_number, account_type, "
    "detail_type, is_active, is_system, balance) VALUES (2, 'Supplies', '6000', "
    "'EXPENSE', 'expense', {true}, {false}, 0)",
    "INSERT INTO transactions (id, date, reference, description, source_type) "
    "VALUES (1, '2026-07-01', '1040', 'Paint', 'bank_entry')",
    "INSERT INTO transaction_lines (id, transaction_id, account_id, debit, "
    "credit) VALUES (1, 1, 2, 40, 0)",
    "INSERT INTO transaction_lines (id, transaction_id, account_id, debit, "
    "credit) VALUES (2, 1, 1, 0, 40)",
]
_ACCOUNTS = (
    "SELECT id, name, account_number, bank_kind, balance FROM accounts ORDER BY id"
)
_KEPT = [(1, "Checking", "1000", "bank", 250), (2, "Supplies", "6000", None, 0)]
_ENTRY = "SELECT reference, source_type FROM transactions"


def _inserts(true="1", false="0"):
    return [s.format(true=true, false=false) for s in _INSERTS]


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
    _run(db, *_inserts())
    return db


def _columns(db):
    return {r[1] for r in _run(db, "PRAGMA table_info(accounts)")}


def test_the_migration_is_the_one_head_after_the_one_before():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    assert script.get_heads() == [REVISION]


def test_upgrade_adds_an_empty_column_and_keeps_the_books(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert COLUMN not in _columns(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert COLUMN in _columns(db)
    assert _run(db, _ACCOUNTS) == _KEPT
    assert _run(db, _ENTRY) == [("1040", "bank_entry")]
    # nothing is worked out from the entries here: the app does that, once,
    # the first time an account's number is needed
    assert _run(db, f"SELECT {COLUMN} FROM accounts ORDER BY id") == [(None,), (None,)]
    _run(db, f"UPDATE accounts SET {COLUMN} = 2500 WHERE id = 1")
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _run(db, f"SELECT {COLUMN} FROM accounts ORDER BY id") == [(2500,), (None,)]


def test_the_column_matches_the_model(tmp_path):
    import sqlalchemy as sa
    from alembic import command

    from app.models.accounts import Account

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    engine = sa.create_engine(_url(db))
    try:
        table = Account.__table__
        made = {c["name"]: c for c in sa.inspect(engine).get_columns("accounts")}
        assert set(made) == {c.name for c in table.columns}
        column = table.columns[COLUMN]
        assert made[COLUMN]["nullable"] is True and column.nullable is True
        assert str(made[COLUMN]["type"]) == str(column.type.compile(engine.dialect))
    finally:
        engine.dispose()


def test_downgrade_drops_it_and_keeps_the_books(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    _run(db, f"UPDATE accounts SET {COLUMN} = 2500 WHERE id = 1")
    command.downgrade(_cfg(_url(db)), PREV)
    assert COLUMN not in _columns(db)
    assert _run(db, _ACCOUNTS) == _KEPT
    assert _run(db, _ENTRY) == [("1040", "bank_entry")]
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again
    assert _run(db, f"SELECT {COLUMN} FROM accounts ORDER BY id") == [(None,), (None,)]


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)

    def columns():
        return {c["name"] for c in sa.inspect(engine).get_columns("accounts")}

    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            for statement in _inserts("true", "false"):
                conn.execute(sa.text(statement))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        assert COLUMN in columns()
        with engine.begin() as conn:
            assert conn.execute(
                sa.text(f"SELECT {COLUMN} FROM accounts ORDER BY id")
            ).fetchall() == [(None,), (None,)]
            conn.execute(sa.text(f"UPDATE accounts SET {COLUMN} = 999999999"))
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        assert COLUMN not in columns()
        with engine.begin() as conn:
            assert conn.execute(sa.text(_ENTRY)).fetchall() == [("1040", "bank_entry")]
    finally:
        engine.dispose()
