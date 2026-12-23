"""b83e5d2c1729 — wages not paid in cash (#1729): the new switches start as
things were (every type paid in cash, no shareholder marked, no old stub's
benefit taxed), and a downgrade takes them away and leaves the rest. Walked
as its own step on a SQLite file at the revision before, and on PostgreSQL
where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import importlib.util
import shutil

import pytest

from tests.test_migration_earnings_types_1690 import _cfg, _run, _url
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "f17c4b9e2a60"
REVISION = "b83e5d2c1729"

_TEMPLATE = {}

_INSERTS = [
    "INSERT INTO employees (id, first_name, last_name, employee_number, "
    "pay_type, pay_rate, pay_frequency, filing_status, state_allowances, "
    "state_extra_withholding) VALUES (1, 'Hal', 'Example', 'a-7', 'HOURLY', 20,"
    " 'BIWEEKLY', 'SINGLE', 0, 0)",
    "INSERT INTO pay_runs (id, period_start, period_end, pay_date, status, "
    "run_type) VALUES (1, '2026-07-01', '2026-07-14', '2026-07-20', "
    "'PROCESSED', 'REGULAR')",
    "INSERT INTO pay_stubs (id, pay_run_id, employee_id, hours, gross_pay, "
    "net_pay) VALUES (1, 1, 1, 80, 1600, 1300)",
    "INSERT INTO earnings_types (id, name, calc_method) "
    "VALUES (1, 'Award', 'typed')",
    "INSERT INTO pay_stub_earnings (id, pay_stub_id, earnings_type_id, name, "
    "calc_method, amount, sort_order) VALUES (1, 1, 1, 'Award', 'typed', 50, 0)",
    # a code whose checkbox was ticked, and a stub that paid it
    "INSERT INTO benefit_codes (id, code, name, kind, category, calc_method, "
    "employer_taxable, sequence, burden_routing) VALUES (1, 'GTL', 'Group Life',"
    " 'benefit', 'pretax', 'fixed_amount', {true}, 90, 'fringe_pool')",
    "INSERT INTO pay_stub_benefits (id, pay_stub_id, benefit_code_id, code, "
    "name, kind, category, sequence, calc_method, employee_rate, employer_rate,"
    " burden_routing, employee_amount, employer_amount) VALUES (1, 1, 1, 'GTL', "
    "'Group Life', 'benefit', 'pretax', 90, 'fixed_amount', 0, 25, "
    "'fringe_pool', 0, 25)",
]
_KEPT = {
    "SELECT hours, gross_pay, net_pay FROM pay_stubs": [(80, 1600, 1300)],
    "SELECT name, amount FROM pay_stub_earnings": [("Award", 50)],
    "SELECT employer_amount FROM pay_stub_benefits": [(25,)],
    "SELECT employee_number FROM employees": [("a-7",)],
    "SELECT code, employer_taxable FROM benefit_codes": [("GTL", 1)],
}
_SIDE = ", ".join(
    f"employer_subject_{t}"
    for t in ("federal", "state", "local", "ss", "medicare", "futa", "suta")
)
_ADDED = {
    "SELECT non_cash, shareholders_only FROM earnings_types": [(0, 0)],
    "SELECT non_cash FROM pay_stub_earnings": [(0,)],
    "SELECT scorp_shareholder FROM employees": [(0,)],
    f"SELECT {_SIDE}, employer_box14_label FROM benefit_codes": [
        (1, 1, 1, 1, 1, 0, 0, None)
    ],
    # untaxed on the stub, though the code says taxable
    "SELECT employer_taxable FROM pay_stub_benefits": [(0,)],
}
# a second row under each index on lower(...), in another case
_TWINS = [
    "INSERT INTO earnings_types (name, calc_method) VALUES ('AWARD', 'typed')",
    "INSERT INTO employees (first_name, last_name, employee_number, "
    "state_allowances, state_extra_withholding) VALUES ('Ida', 'Example', "
    "'A-7', 0, 0)",
]


def _columns():
    path = next(
        (p for p in (_cfg_root() / "migrations/versions").glob(f"{REVISION}_*.py"))
    )
    spec = importlib.util.spec_from_file_location("m1729", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.COLUMNS


def _cfg_root():
    from tests.test_migration_earnings_types_1690 import ROOT

    return ROOT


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
    _run(db, *(s.replace("{true}", "1") for s in _INSERTS))
    return db


def _has(db):
    return {
        (table, column)
        for table, columns in _columns().items()
        for column in columns
        if column in {r[1] for r in _run(db, f"PRAGMA table_info({table})")}
    }


def _twins_refused(db):
    import sqlite3

    for statement in _TWINS:
        with pytest.raises(sqlite3.IntegrityError):
            _run(db, statement)


def test_up_down_and_up_again(tmp_path):
    from alembic import command

    db = _old_books(tmp_path)
    assert not _has(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _has(db) == {(t, c) for t, cols in _columns().items() for c in cols}
    for query, rows in {**_KEPT, **_ADDED}.items():
        assert _run(db, query) == rows, query
    _twins_refused(db)
    # run again over what is already there: nothing to do
    command.stamp(_cfg(_url(db)), PREV)
    command.upgrade(_cfg(_url(db)), REVISION)
    command.downgrade(_cfg(_url(db)), PREV)
    assert not _has(db)
    for query, rows in _KEPT.items():
        assert _run(db, query) == rows, query
    _twins_refused(db)
    command.upgrade(_cfg(_url(db)), REVISION)
    assert _has(db)


def test_the_columns_match_the_models(tmp_path):
    import sqlalchemy as sa
    from alembic import command

    from app.database import Base

    db = _old_books(tmp_path)
    command.upgrade(_cfg(_url(db)), REVISION)
    engine = sa.create_engine(_url(db))
    try:
        for table, columns in _columns().items():
            made = {c["name"]: c for c in sa.inspect(engine).get_columns(table)}
            for name in columns:
                column = Base.metadata.tables[table].columns[name]
                assert made[name]["nullable"] == column.nullable, (table, name)
                assert str(made[name]["type"]) == str(
                    column.type.compile(engine.dialect)
                ), (table, name)
    finally:
        engine.dispose()


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(postgres_url)
    engine = sa.create_engine(postgres_url)

    def check(queries):
        with engine.begin() as conn:
            for query, rows in queries.items():
                assert [tuple(r) for r in conn.execute(sa.text(query))] == rows, query

    def twins_refused():
        for statement in _TWINS:
            with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
                conn.execute(sa.text(statement))

    try:
        command.upgrade(cfg, PREV)
        with engine.begin() as conn:
            for statement in _INSERTS:
                conn.execute(sa.text(statement.replace("{true}", "true")))
            # rows came with ids of their own
            for table in ("employees", "earnings_types"):
                conn.execute(
                    sa.text(
                        f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), 9)"
                    )
                )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        check({**_KEPT, **_ADDED})
        twins_refused()
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, PREV)
        have = sa.inspect(engine)
        for table, columns in _columns().items():
            assert not {c["name"] for c in have.get_columns(table)} & set(columns)
        check(_KEPT)
        twins_refused()
    finally:
        engine.dispose()
