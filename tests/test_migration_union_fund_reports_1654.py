"""d72f2630e918 — union fund reports (#1654, piece 3): a fund line's figured
member amount, a wage line's fund classification, the member's union
number, a benefit line's remittance bill, and the account number with each
fund office. Walked as its own step on a SQLite file at the revision before
(a benefit line and an employee that exist keep their values and read as
not billed and with no member number), and on PostgreSQL where
SLOWBOOKS_TEST_POSTGRES_URL names a server.

A file that already has pay is stamped, once, with where billing began to be
tracked (settings benefit_billing_tracked_from): its remittance bills from
before marked nothing, so that pay never reads as "not yet billed". A file
with no pay is not stamped."""

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "5b8e2d4c7a91"
REVISION = "d72f2630e918"
ROOT = Path(__file__).resolve().parent.parent
TABLE = "union_fund_office_accounts"
TRACKED = "benefit_billing_tracked_from"
COLUMNS = {
    "pay_stub_union_funds": "employee_amount_figured",
    "pay_stub_union_wages": "fund_classification_id",
    "employees": "union_member_number",
    "pay_stub_benefits": "remittance_bill_id",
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
        "INSERT INTO pay_runs (id, period_start, period_end, pay_date, status)"
        " VALUES (1, '2026-07-01', '2026-07-14', '2026-07-17', 'PROCESSED')"
    )
    con.execute(
        "INSERT INTO pay_stubs (id, pay_run_id, employee_id, gross_pay, net_pay)"
        " VALUES (1, 1, 1, 100, 90)"
    )
    con.execute(
        "INSERT INTO pay_stub_benefits (pay_stub_id, code, name, kind, category,"
        " sequence, calc_method, employee_rate, employer_rate, reduces_federal,"
        " reduces_state, reduces_fica, burden_routing, employee_amount,"
        " employer_amount) VALUES (1, 'DUES', 'Dues', 'deduction', 'posttax', 100,"
        " 'fixed_amount', 10, 0, 0, 0, 0, 'fringe_pool', 10, 0)"
    )
    # a draft run with a line of its own: processed after the upgrade, so
    # its billing is tracked
    con.execute(
        "INSERT INTO pay_runs (id, period_start, period_end, pay_date, status)"
        " VALUES (2, '2026-07-15', '2026-07-28', '2026-07-31', 'DRAFT')"
    )
    con.execute(
        "INSERT INTO pay_stubs (id, pay_run_id, employee_id, gross_pay, net_pay)"
        " VALUES (2, 2, 1, 100, 90)"
    )
    con.execute(
        "INSERT INTO pay_stub_benefits (pay_stub_id, code, name, kind, category,"
        " sequence, calc_method, employee_rate, employer_rate, reduces_federal,"
        " reduces_state, reduces_fica, burden_routing, employee_amount,"
        " employer_amount) VALUES (2, 'DUES', 'Dues', 'deduction', 'posttax', 100,"
        " 'fixed_amount', 10, 0, 0, 0, 0, 'fringe_pool', 10, 0)"
    )
    con.commit()
    con.close()
    return db


def _tracked(db):
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            "SELECT value FROM settings WHERE key = ?", (TRACKED,)
        ).fetchall()
    finally:
        con.close()
    return [json.loads(r[0]) for r in rows]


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
    # the labor rate sheet's setups (#1654) follow it
    assert script.get_revision("a8fb9295db45").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == PREV


def test_upgrade_adds_them_and_keeps_what_is_there(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert TABLE not in _tables(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert TABLE in _tables(db)
    for table, column in COLUMNS.items():
        assert column in _columns(db, table), (table, column)
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT employee_amount, remittance_bill_id FROM pay_stub_benefits"
    ).fetchall() == [(10, None), (10, None)]
    assert con.execute(
        "SELECT first_name, union_member_number FROM employees"
    ).fetchall() == [("Lee", None)]
    con.close()
    # where billing began to be tracked: the lines there are, less the
    # draft run's (billed after today)
    from datetime import date

    (mark,) = _tracked(db)
    assert mark == {
        "since": date.today().isoformat(),
        "through_line": 2,
        "draft_runs": [2],
    }
    # run again over what is already there: nothing to do, stamped once
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _tracked(db) == [mark]


def test_a_file_with_no_pay_is_not_stamped(tmp_path):
    from alembic import command

    db = tmp_path / "new.db"
    shutil.copyfile(_TEMPLATE["db"], db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _tracked(db) == []


def test_downgrade_drops_them_and_keeps_what_was_there(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert TABLE not in _tables(db)
    for table, column in COLUMNS.items():
        assert column not in _columns(db, table), (table, column)
    con = sqlite3.connect(db)
    assert con.execute("SELECT employee_amount FROM pay_stub_benefits").fetchall() == [
        (10,),
        (10,),
    ]
    con.close()
    assert _tracked(db) == []
    command.upgrade(_cfg(_url(db)), REVISION)  # and up again
    assert len(_tracked(db)) == 1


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
            for rid, status in ((1, "PROCESSED"), (2, "DRAFT")):
                conn.execute(
                    sa.text(
                        "INSERT INTO pay_runs (id, period_start, period_end,"
                        " pay_date, status) VALUES (:r, '2026-07-01', '2026-07-14',"
                        " '2026-07-17', :s)"
                    ),
                    {"r": rid, "s": status},
                )
                conn.execute(
                    sa.text(
                        "INSERT INTO pay_stubs (id, pay_run_id, employee_id,"
                        " gross_pay, net_pay) VALUES (:r, :r, 1, 100, 90)"
                    ),
                    {"r": rid},
                )
                conn.execute(
                    sa.text(
                        "INSERT INTO pay_stub_benefits (pay_stub_id, code, name,"
                        " kind, category, sequence, calc_method, employee_rate,"
                        " employer_rate, reduces_federal, reduces_state,"
                        " reduces_fica, burden_routing, employee_amount,"
                        " employer_amount) VALUES (:r, 'DUES', 'Dues', 'deduction',"
                        " 'posttax', 100, 'fixed_amount', 10, 0, false, false,"
                        " false, 'fringe_pool', 10, 0)"
                    ),
                    {"r": rid},
                )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert TABLE in set(insp.get_table_names())
        for table, column in COLUMNS.items():
            assert column in {c["name"] for c in insp.get_columns(table)}
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT union_member_number FROM employees")
            ).fetchall() == [(None,)]
            (raw,) = conn.execute(
                sa.text("SELECT value FROM settings WHERE key = :k"), {"k": TRACKED}
            ).one()
            mark = json.loads(raw)
            assert mark["through_line"] >= 2 and mark["draft_runs"] == [2]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        with engine.begin() as conn:
            assert not conn.execute(
                sa.text("SELECT 1 FROM settings WHERE key = :k"), {"k": TRACKED}
            ).first()
        insp = sa.inspect(engine)
        assert TABLE not in set(insp.get_table_names())
        for table, column in COLUMNS.items():
            assert column not in {c["name"] for c in insp.get_columns(table)}
    finally:
        engine.dispose()
