"""c1099e5a7b301 — a vendor's 1099-MISC box (#1833): vendors.vendor_1099_misc_box.

Walked as its own step on a SQLite file at the revision before (a vendor
that exists has no box and is otherwise as it was), and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server. Going back drops the column and
keeps the vendors."""

from pathlib import Path

import sqlalchemy as sa

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

REVISION = "c1099e5a7b301"
COLUMN = "vendor_1099_misc_box"
ROOT = Path(__file__).resolve().parent.parent


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    from alembic import command
    from alembic.script import ScriptDirectory

    cfg = _cfg(url)
    # read from the chain, so the step can be placed after another one
    prev = ScriptDirectory.from_config(cfg).get_revision(REVISION).down_revision
    engine = sa.create_engine(url)

    def columns():
        return {c["name"]: c for c in sa.inspect(engine).get_columns("vendors")}

    def vendors(*names):
        with engine.connect() as conn:
            return [
                tuple(row)
                for row in conn.execute(
                    sa.text(f"SELECT {', '.join(names)} FROM vendors ORDER BY id")
                )
            ]

    try:
        command.upgrade(cfg, prev)
        # the first migration makes the tables from the models as they are
        # now, so the column may be there already
        if COLUMN in columns():
            command.stamp(cfg, REVISION)
            command.downgrade(cfg, prev)
        assert COLUMN not in columns()
        with engine.begin() as conn:
            table = sa.Table("vendors", sa.MetaData(), autoload_with=conn)
            conn.execute(
                table.insert().values(
                    name="Sample Rent Co", is_1099_vendor=True, vendor_1099_type="MISC"
                )
            )
        kept = [("Sample Rent Co", "MISC")]

        command.upgrade(cfg, REVISION)
        assert columns()[COLUMN]["nullable"] is True
        assert vendors("name", "vendor_1099_type", COLUMN) == [(*kept[0], None)]
        with engine.begin() as conn:
            conn.execute(sa.text(f"UPDATE vendors SET {COLUMN} = '10'"))

        # over what is already there: nothing to do
        command.stamp(cfg, prev)
        command.upgrade(cfg, REVISION)
        assert vendors("name", "vendor_1099_type", COLUMN) == [(*kept[0], "10")]

        command.downgrade(cfg, prev)
        assert COLUMN not in columns()
        assert vendors("name", "vendor_1099_type") == kept

        command.upgrade(cfg, REVISION)  # and up again
        assert vendors("name", "vendor_1099_type", COLUMN) == [(*kept[0], None)]
    finally:
        engine.dispose()


def test_the_step_on_sqlite(tmp_path):
    _walk("sqlite:///" + (tmp_path / "vendors.db").as_posix())


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
