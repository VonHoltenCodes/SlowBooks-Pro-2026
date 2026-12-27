"""e1792a7c3b50 — a token limited to an API pack (#1792): api_tokens.pack.

Walked as its own step on a SQLite file at the revision before (a token that
exists has no pack and is otherwise as it was), and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server. Going back revokes a token that
is limited to a pack: the version before would not know its limit."""

from pathlib import Path

import sqlalchemy as sa

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "d94b7c2e1755"
REVISION = "e1792a7c3b50"
ROOT = Path(__file__).resolve().parent.parent


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _add(conn, label):
    conn.execute(
        sa.text(
            "INSERT INTO api_tokens (label, token_hash, token_hint, role, "
            "is_active, created_by, created_at) VALUES (:l, :l, 'sbp_', "
            "'accountant', :on, 'pat', '2026-01-01')"
        ),
        {"l": label, "on": True},
    )


def _walk(url):
    from alembic import command

    engine = sa.create_engine(url)

    def columns():
        return {c["name"] for c in sa.inspect(engine).get_columns("api_tokens")}

    try:
        command.upgrade(_cfg(url), PREV)
        # the first migration makes the tables from the models as they are
        # now, so the column may be there already
        if "pack" in columns():
            command.stamp(_cfg(url), REVISION)
            command.downgrade(_cfg(url), PREV)
        assert "pack" not in columns()
        with engine.begin() as conn:
            _add(conn, "old")
        command.upgrade(_cfg(url), REVISION)
        assert "pack" in columns()
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT label, role, pack FROM api_tokens")
            ).fetchall() == [("old", "accountant", None)]
            _add(conn, "limited")
            conn.execute(
                sa.text(
                    "UPDATE api_tokens SET pack = 'tax-preparation' "
                    "WHERE label = 'limited'"
                )
            )
        # over what is already there: nothing to do
        command.stamp(_cfg(url), PREV)
        command.upgrade(_cfg(url), REVISION)
        command.downgrade(_cfg(url), PREV)
        assert "pack" not in columns()
        with engine.connect() as conn:
            left = conn.execute(
                sa.text("SELECT label, is_active FROM api_tokens ORDER BY id")
            ).fetchall()
        assert [(label, bool(on)) for label, on in left] == [
            ("old", True),
            ("limited", False),
        ]
    finally:
        engine.dispose()


def test_the_step_on_sqlite(tmp_path):
    _walk("sqlite:///" + (tmp_path / "tokens.db").as_posix())


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    assert script.get_heads() == [
        "a7c3e9f1b5d2"
    ]  # foreign-key indexes on the large tables
