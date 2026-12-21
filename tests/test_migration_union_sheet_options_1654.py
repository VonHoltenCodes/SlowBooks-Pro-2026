"""e4b7c2a9d130 — the union sheet's options at work (#1654): a time entry's
hand-split mark, no-contribution box and chosen extras; an employee's hours
toward the next step; a fund the member chooses; what a wage line pays; the
member's fund choices and the apprentice steps a run moved. Walked as its
own step on a SQLite file at the revision before (an entry, an employee and
a fund that exist keep their values and read as not marked, no hours, not
the member's choice), and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL
names a server."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "a8fb9295db45"
REVISION = "e4b7c2a9d130"
ROOT = Path(__file__).resolve().parent.parent
TABLES = ("employee_union_fund_choices", "pay_stub_union_steps")
COLUMNS = {
    "time_entries": (
        "union_split_by_hand",
        "union_no_contribution",
        "union_extras_json",
    ),
    "employees": ("union_step_hours",),
    "union_funds": ("member_chooses",),
    "pay_stub_union_wages": ("line_kind", "extra_name", "taxable", "days"),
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
        "INSERT INTO employees (id, first_name, last_name, pay_type, pay_rate, "
        "pay_frequency, filing_status, state_allowances, state_extra_withholding)"
        " VALUES (1, 'Lee', 'Park', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0)"
    )
    con.execute(
        "INSERT INTO time_entries (id, employee_id, date, hours_regular,"
        " union_second_wage) VALUES (1, 1, '2026-07-06', 8, 0)"
    )
    con.execute(
        "INSERT INTO union_locals (id, name, association_member, is_active)"
        " VALUES (1, 'Test Local 30', 0, 1)"
    )
    con.execute(
        "INSERT INTO union_funds (id, local_id, name, paid_by, basis,"
        " percent_includes_foreman_premium, percent_includes_vacation,"
        " burden_routing, association_only, sort_order, is_active)"
        " VALUES (1, 1, 'Dues', 'member', 'hours_worked', 1, 1, 'fringe_pool',"
        " 0, 10, 1)"
    )
    con.commit()
    con.close()
    return db


def _columns(db, table):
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


def test_the_migration_sits_in_the_chain():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    # certified payroll (#1654) follows it
    assert script.get_revision("8f3880caf321").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_them_and_keeps_what_is_there(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    for t in TABLES:
        assert t in _tables(db)
    for table, columns in COLUMNS.items():
        for column in columns:
            assert column in _columns(db, table), (table, column)
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT hours_regular, union_split_by_hand, union_no_contribution,"
        " union_extras_json FROM time_entries"
    ).fetchall() == [(8, 0, 0, None)]
    assert con.execute("SELECT union_step_hours FROM employees").fetchall() == [(None,)]
    assert con.execute("SELECT name, member_chooses FROM union_funds").fetchall() == [
        ("Dues", 0)
    ]
    con.close()
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)


def test_downgrade_drops_them_and_keeps_what_was_there(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    for t in TABLES:
        assert t not in _tables(db)
    for table, columns in COLUMNS.items():
        for column in columns:
            assert column not in _columns(db, table), (table, column)
    con = sqlite3.connect(db)
    assert con.execute("SELECT hours_regular FROM time_entries").fetchall() == [(8,)]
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
                    "INSERT INTO employees (id, first_name, last_name, pay_type,"
                    " pay_rate, pay_frequency, filing_status, state_allowances,"
                    " state_extra_withholding) VALUES (1, 'Lee', 'Park', 'HOURLY',"
                    " 20, 'BIWEEKLY', 'SINGLE', 0, 0)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO time_entries (id, employee_id, date, hours_regular,"
                    " union_second_wage) VALUES (1, 1, '2026-07-06', 8, false)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        for t in TABLES:
            assert t in set(insp.get_table_names())
        for table, columns in COLUMNS.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for column in columns:
                assert column in have, (table, column)
        with engine.begin() as conn:
            assert conn.execute(
                sa.text(
                    "SELECT union_split_by_hand, union_no_contribution FROM"
                    " time_entries"
                )
            ).fetchall() == [(False, False)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        insp = sa.inspect(engine)
        for t in TABLES:
            assert t not in set(insp.get_table_names())
    finally:
        engine.dispose()
