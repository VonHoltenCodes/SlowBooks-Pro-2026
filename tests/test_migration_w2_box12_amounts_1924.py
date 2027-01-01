"""c9246e1f7a30 — w2_box12_amounts (#1924): a W-2 box 12 amount entered for
an employee and a year (code TT, qualified overtime). Walked as its own step
on a SQLite file at the revision before (an employee and a pay stub there
keep every figure), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "a7d3f1c9e2b4"
REVISION = "c9246e1f7a30"
ROOT = Path(__file__).resolve().parent.parent
TABLE = "w2_box12_amounts"

_TEMPLATE = {}

_INSERTS = [
    "INSERT INTO employees (id, first_name, last_name, pay_type, pay_rate, "
    "pay_frequency, filing_status, state_allowances, state_extra_withholding)"
    " VALUES (1, 'Hal', 'Example', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0)",
    "INSERT INTO pay_runs (id, period_start, period_end, pay_date, status, "
    "run_type) VALUES (1, '2026-07-01', '2026-07-14', '2026-07-20', "
    "'PROCESSED', 'REGULAR')",
    "INSERT INTO pay_stubs (id, pay_run_id, employee_id, hours, overtime_hours, "
    "gross_pay, net_pay) VALUES (1, 1, 1, 86, 6, 1780, 1400)",
]
_STUB = "SELECT hours, overtime_hours, gross_pay, net_pay FROM pay_stubs"
_AMOUNT = (
    "INSERT INTO w2_box12_amounts (employee_id, year, code{0}) "
    "VALUES (1, {1}, 'TT'{2})"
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
    _run(db, *_INSERTS)
    return db


def _tables(db):
    return {r[0] for r in _run(db, "SELECT name FROM sqlite_master")}


def test_the_migration_is_the_one_head_after_the_one_before():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == PREV
    assert len(script.get_heads()) == 1


def test_upgrade_adds_an_empty_table_and_keeps_the_stub(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert TABLE not in _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLE in _tables(db)
    assert _run(db, _STUB) == [(86, 6, 1780, 1400)]
    assert _run(db, f"SELECT count(*) FROM {TABLE}") == [(0,)]
    # an amount left out is zero; one row for an employee, a year and a code
    _run(db, _AMOUNT.format("", 2026, ""))
    assert _run(db, f"SELECT employee_id, year, code, amount FROM {TABLE}") == [
        (1, 2026, "TT", 0)
    ]
    with pytest.raises(sqlite3.IntegrityError):
        _run(db, _AMOUNT.format(", amount", 2026, ", 139.13"))
    _run(db, _AMOUNT.format(", amount", 2027, ", 139.13"))
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _run(db, f"SELECT count(*) FROM {TABLE}") == [(2,)]


def test_the_table_matches_the_model(tmp_path):
    import sqlalchemy as sa
    from alembic import command

    from app.models.w2_box12 import W2Box12Amount

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    engine = sa.create_engine(_url(db))
    try:
        insp = sa.inspect(engine)
        table = W2Box12Amount.__table__
        made = {c["name"]: c for c in insp.get_columns(table.name)}
        assert set(made) == {c.name for c in table.columns}
        for column in table.columns:
            assert made[column.name]["nullable"] == column.nullable, column
            assert str(made[column.name]["type"]) == str(
                column.type.compile(engine.dialect)
            ), column
        assert {i["name"] for i in insp.get_indexes(table.name)} >= {
            i.name for i in table.indexes
        }
        assert {u["name"] for u in insp.get_unique_constraints(table.name)} == {
            "uq_w2_box12_amount_emp_year_code"
        }
        [fk] = insp.get_foreign_keys(table.name)
        assert (fk["referred_table"], fk["constrained_columns"]) == (
            "employees",
            ["employee_id"],
        )
    finally:
        engine.dispose()


def test_downgrade_drops_it_and_keeps_the_stub(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    _run(db, _AMOUNT.format(", amount", 2026, ", 139.13"))
    command.downgrade(_cfg(_url(db)), PREV)
    assert TABLE not in _tables(db)
    assert _run(db, _STUB) == [(86, 6, 1780, 1400)]
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again
    assert _run(db, f"SELECT count(*) FROM {TABLE}") == [(0,)]


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)
    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            for statement in _INSERTS:
                conn.execute(sa.text(statement))
        command.upgrade(cfg, REVISION)  # its own step (#770)
        assert TABLE in sa.inspect(engine).get_table_names()
        with engine.begin() as conn:
            conn.execute(sa.text(_AMOUNT.format(", amount", 2026, ", 139.13")))
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            conn.execute(sa.text(_AMOUNT.format("", 2026, "")))
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        assert TABLE not in sa.inspect(engine).get_table_names()
        with engine.begin() as conn:
            assert conn.execute(sa.text(_STUB)).fetchall() == [(86, 6, 1780, 1400)]
    finally:
        engine.dispose()
