"""b17e28d4c905 — the W-2 box 12 code of a benefit code's two sides (#1728):
two columns, filled in for the standard codes a company already has. Walked
as its own step on a SQLite file at the revision before, and on PostgreSQL
where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import shutil
from pathlib import Path

import pytest
import sqlalchemy as sa

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "f17c4b9e2a60"
REVISION = "b17e28d4c905"
ROOT = Path(__file__).resolve().parent.parent
COLUMNS = {"w2_box12_employee", "w2_box12_employer"}
OLD_CODES = ("401K", "ROTH401K", "GTL", "HSA", "401K-2", "401k", "SIMPLE", "SEC125")
FILLED = {
    "401K": ("D", None),
    "ROTH401K": ("AA", None),
    "GTL": (None, "C"),
    "HSA": ("W", "W"),
    # not exactly a standard code: left alone
    "401K-2": (None, None),
    "401k": (None, None),
    "SIMPLE": (None, None),
    "SEC125": (None, None),
}


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


@pytest.fixture(scope="module")
def before(tmp_path_factory):
    from alembic import command

    path = tmp_path_factory.mktemp("before") / "before.db"
    command.upgrade(_cfg("sqlite:///" + path.as_posix()), PREV)
    return path


@pytest.fixture
def old_books(before, tmp_path):
    db = tmp_path / "old.db"
    shutil.copyfile(before, db)
    return "sqlite:///" + db.as_posix()


def _columns(engine):
    return {c["name"] for c in sa.inspect(engine).get_columns("benefit_codes")}


def _boxes(engine):
    with engine.connect() as conn:
        rows = conn.execute(
            sa.text(
                "SELECT code, w2_box12_employee, w2_box12_employer FROM benefit_codes"
            )
        ).fetchall()
    return {r[0]: (r[1], r[2]) for r in rows}


def _walk(url):
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            # the switches and method have database defaults only in part:
            # name them all
            table = sa.Table("benefit_codes", sa.MetaData(), autoload_with=conn)
            for code in OLD_CODES:
                conn.execute(
                    table.insert().values(
                        code=code,
                        name=f"Plan {code}",
                        kind="both",
                        category="posttax" if code == "ROTH401K" else "pretax",
                        calc_method="fixed_amount",
                        reduces_federal=True,
                        reduces_state=True,
                        reduces_fica=False,
                        employer_taxable=False,
                        sequence=40,
                        burden_routing="fringe_pool",
                        tracks_balance=False,
                        is_active=True,
                    )
                )
        command.upgrade(cfg, REVISION)
        assert COLUMNS <= _columns(engine)
        assert _boxes(engine) == FILLED
        # run again: a code that has one keeps what it has
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE benefit_codes SET w2_box12_employee = 'S'"
                    " WHERE code = '401K'"
                )
            )
            conn.execute(
                sa.text(
                    "UPDATE benefit_codes SET w2_box12_employee = NULL"
                    " WHERE code = 'HSA'"
                )
            )
        command.stamp(cfg, PREV)
        command.upgrade(cfg, REVISION)
        kept = {**FILLED, "401K": ("S", None), "HSA": (None, "W")}
        assert _boxes(engine) == kept
        # a code of a preset's name with another tax category is someone's
        # own: an after-tax "HSA" is not box 12 code W
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE benefit_codes SET category = 'posttax',"
                    " w2_box12_employee = NULL, w2_box12_employer = NULL"
                    " WHERE code = 'HSA'"
                )
            )
        command.stamp(cfg, PREV)
        command.upgrade(cfg, REVISION)
        assert _boxes(engine) == {**kept, "HSA": (None, None)}
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE benefit_codes SET category = 'pretax' WHERE code = 'HSA'"
                )
            )
        command.downgrade(cfg, PREV)
        assert not COLUMNS & _columns(engine)
        with engine.connect() as conn:
            assert dict(
                conn.execute(sa.text("SELECT code, name FROM benefit_codes")).fetchall()
            ) == {c: f"Plan {c}" for c in OLD_CODES}
        command.upgrade(cfg, REVISION)  # and up again
        assert _boxes(engine) == FILLED
    finally:
        engine.dispose()


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV


def test_up_fills_the_standard_codes_and_down_drops_the_columns(old_books):
    _walk(old_books)


def test_the_model_matches_the_migrated_table(old_books):
    from alembic import command

    from app.models.benefits import BenefitCode

    # at the head: a later migration (#1729) adds columns to the table too
    command.upgrade(_cfg(old_books), "head")
    engine = sa.create_engine(old_books)
    assert _columns(engine) == set(BenefitCode.__table__.columns.keys())
    engine.dispose()


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    from alembic import command

    command.upgrade(_cfg(postgres_url), PREV)
    _walk(postgres_url)
