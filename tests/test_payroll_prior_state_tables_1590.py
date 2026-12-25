"""Payroll is never blocked because a state has not published (#1590).

A pay run dated in a year SlowBooks Pro has no tables of for a work or
withholding state is still refused by default, and the sentence says how to
go on: a person ticks to figure the state with the newest tables kept for
it. With the tick the run is made, its state figures (withholding, the
unemployment wage base, the other state items) are the newest year's, its
federal figures stay the pay date's year, the run records the choice, and
the audit log names who made it. A state that has the year's tables needs
no tick and records nothing. The federal refusal (a year with no federal
schedules) is never overridden, and a request made with an API token (an AI
assistant's) cannot make the choice.
"""

import secrets
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.payroll import PayRun
from app.services.payroll_service import (
    PayrollYearError,
    calculate_withholdings,
    tables_refusal,
    tables_year_refusal,
)
from app.services.state_tax import (
    parse_prior_state_tables,
    prior_state_tables_notes,
    prior_state_tables_text,
    prior_state_years,
    state_has_tables,
    state_tables_refusal,
)

D = Decimal
CHOICE = (
    "North Dakota figured with its 2026 tables, using its published 2027 figures in "
    "place of the matching 2026 ones (chosen when the run was made): "
    "unemployment wage base $47,800."
)
REVISION = "f3c8a2d6b190"
BELOW = "e7b3c1d9a5f2"


# --- the service ------------------------------------------------------------
def test_idaho_has_no_2027_tables_and_kentucky_does():
    # the tests below lean on these two
    assert not state_has_tables("ND", 2027)
    assert state_has_tables("KY", 2027)


def test_the_refusal_names_the_state_and_the_choice():
    assert state_tables_refusal(2027, ["ND"]) == (
        "SlowBooks Pro does not yet have 2027 payroll tables for North Dakota. To "
        "run payroll now, choose to figure North Dakota with its 2026 tables, using "
        "its published 2027 figures in place of the matching 2026 ones; the "
        "choice is recorded on the run."
    )
    assert state_tables_refusal(2027, ["nd", "GA", "KY", "", None]) == (
        "SlowBooks Pro does not yet have 2027 payroll tables for Georgia and "
        "North Dakota. To run payroll now, choose to figure Georgia and North Dakota with their "
        "2026 tables, using their published 2027 figures in place of the matching "
        "2026 ones; the choice is recorded on the run."
    )


def test_a_token_is_told_a_person_must_choose():
    msg = state_tables_refusal(2027, ["ND"], by_person=False)
    assert msg == (
        "SlowBooks Pro does not yet have 2027 payroll tables for North Dakota. To "
        "run payroll now, a person signed in to SlowBooks Pro must choose on "
        "the pay run form to figure North Dakota with its 2026 tables, using its "
        "published 2027 figures in place of the matching 2026 ones; an AI "
        "assistant cannot make that choice."
    )
    assert "MCP" not in msg


def test_the_choice_is_recorded_and_read_back():
    used = prior_state_years(2027, ["ND", "GA", "KY", "nd"])
    assert used == {"GA": 2026, "ND": 2026}
    text = prior_state_tables_text(used)
    assert text == "GA:2026,ND:2026"
    assert parse_prior_state_tables(text) == used
    assert prior_state_tables_notes(text) == [
        "Georgia and North Dakota figured with 2026 tables (chosen when the run was made)."
    ]
    # with the published figures the run recorded, each state names its own
    assert prior_state_tables_notes(
        text, 2027, {"ND": ["unemployment wage base $47,800"]}
    ) == ["Georgia figured with 2026 tables (chosen when the run was made).", CHOICE]
    assert prior_state_tables_text({}) is None
    assert prior_state_tables_notes(None) == []
    assert prior_state_years(2027, ["KY", "WA", ""]) == {}


def test_the_choice_figures_the_state_with_its_newest_tables():
    with pytest.raises(PayrollYearError):
        calculate_withholdings(D("2000"), year=2027, work_state="ND")
    chose = calculate_withholdings(
        D("2000"), year=2027, work_state="ND", prior_state_tables=True
    )
    state_2026 = calculate_withholdings(D("2000"), year=2026, work_state="ND")
    federal_2027 = calculate_withholdings(D("2000"), year=2027, work_state="KY")
    for key in ("state_income", "state_other_employee", "suta", "state_other_employer"):
        assert chose[key] == state_2026[key], key
    assert chose["federal"] == federal_2027["federal"]
    assert chose["federal"] != state_2026["federal"]


def test_the_federal_refusal_is_never_overridden():
    assert tables_refusal(2028, ["ND"], True) == tables_year_refusal(2028)
    with pytest.raises(PayrollYearError) as e:
        calculate_withholdings(
            D("2000"), year=2028, work_state="ND", prior_state_tables=True
        )
    assert str(e.value) == tables_year_refusal(2028)


# --- through the pay run ----------------------------------------------------
def _employee(api, **kw):
    body = {
        "first_name": "Test",
        "last_name": "Worker",
        "pay_type": "hourly",
        "pay_rate": 25,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "ND",
    }
    body.update(kw)
    r = api.post("/api/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _post_run(api, emp_id, pay_date="2027-01-08", **extra):
    year = pay_date[:4]
    return api.post(
        "/api/payroll",
        json={
            "period_start": f"{year}-01-01",
            "period_end": pay_date,
            "pay_date": pay_date,
            "stubs": [{"employee_id": emp_id, "hours": 80}],
            **extra,
        },
    )


def _overrides(db):
    return (
        db.query(AuditLog)
        .filter(AuditLog.table_name == "pay_runs", AuditLog.action == "OVERRIDE")
        .all()
    )


def test_refused_without_the_tick_and_nothing_is_written(client, db_session):
    emp = _employee(client)
    r = _post_run(client, emp["id"])
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["detail"] == state_tables_refusal(2027, ["ND"])
    # what the pay run form needs to offer the tick
    assert body["pay_date_year"] == 2027
    assert body["prior_state_tables"] == [
        {
            "state": "ND",
            "name": "North Dakota",
            "year": 2026,
            "published": True,
            "not_figured": None,
        }
    ]
    assert client.get("/api/payroll").json() == []
    assert _overrides(db_session) == []


def test_with_the_tick_state_figures_are_2026s_and_federal_2027s(client, db_session):
    from app.models.users import ROLE_ADMIN, User
    from app.services import auth as auth_service

    password = secrets.token_urlsafe(12)
    db_session.add(
        User(
            username="payroll-person",
            password_hash=auth_service.hash_password(password),
            role=ROLE_ADMIN,
        )
    )
    db_session.commit()
    person = TestClient(app)
    r = person.post(
        "/api/auth/login", json={"username": "payroll-person", "password": password}
    )
    assert r.status_code == 200, r.text

    chose = _employee(person, first_name="Chose")
    before = _employee(person, first_name="Before")
    ky = _employee(person, first_name="Kentucky", work_state="KY")

    r = _post_run(person, chose["id"], use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["prior_state_tables"] == "ND:2026"
    assert CHOICE in run["notes"]
    # read back, the run still says so
    got = person.get(f"/api/payroll/{run['id']}").json()
    assert got["prior_state_tables"] == "ND:2026"
    assert got["notes"][0] == CHOICE

    r = _post_run(person, before["id"], pay_date="2026-01-09")
    assert r.status_code == 201, r.text
    run_2026 = r.json()
    assert run_2026["prior_state_tables"] is None
    r = _post_run(person, ky["id"])
    assert r.status_code == 201, r.text
    run_ky = r.json()

    s27, s26, sky = run["stubs"][0], run_2026["stubs"][0], run_ky["stubs"][0]
    assert s27["gross_pay"] == s26["gross_pay"] == sky["gross_pay"] == 2000
    for key in ("state_tax", "state_other_employee"):
        assert s27[key] == s26[key], key
    # federal is the pay date's year: Kentucky's 2027 run, not the 2026 one
    assert s27["federal_tax"] == sky["federal_tax"]
    assert s27["federal_tax"] != s26["federal_tax"]
    stub_27 = db_session.get(PayRun, run["id"]).stubs[0]
    stub_26 = db_session.get(PayRun, run_2026["id"]).stubs[0]
    assert stub_27.suta_tax == stub_26.suta_tax
    assert stub_27.state_other_employer == stub_26.state_other_employer

    # the audit log names the person, the run, the state and the year
    rows = _overrides(db_session)
    assert len(rows) == 1
    row = rows[0]
    assert row.record_id == run["id"]
    assert row.username == "payroll-person"
    assert row.new_values["prior_state_tables"] == "ND:2026"
    assert row.new_values["states"] == {"North Dakota": 2026}
    assert row.new_values["pay_date"] == "2027-01-08"
    assert row.new_values["note"] == CHOICE


def test_a_state_with_2027_tables_records_nothing_even_with_the_tick(
    client, db_session
):
    emp = _employee(client, work_state="KY")
    r = _post_run(client, emp["id"], use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    assert r.json()["prior_state_tables"] is None
    assert db_session.get(PayRun, r.json()["id"]).prior_state_tables is None
    assert _overrides(db_session) == []


def test_the_tick_does_not_override_a_year_with_no_federal_schedules(client):
    emp = _employee(client)
    r = _post_run(client, emp["id"], pay_date="2028-01-07", use_prior_state_tables=True)
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == tables_year_refusal(2028)
    assert "prior_state_tables" not in r.json()
    assert client.get("/api/payroll").json() == []


def test_an_api_token_cannot_make_the_choice(client, db_session, seed_accounts):
    r = client.post(
        "/api/tokens",
        json={"label": "books-agent", "role": "bookkeeper", "allow_payroll": True},
    )
    assert r.status_code == 201, r.text
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {r.json()['token']}"
    emp = _employee(client)
    r = _post_run(api, emp["id"], use_prior_state_tables=True)
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == state_tables_refusal(2027, ["ND"], by_person=False)
    assert client.get("/api/payroll").json() == []
    assert _overrides(db_session) == []


def test_the_tick_is_not_in_the_published_schema(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert "use_prior_state_tables" not in schemas["PayRunCreate"]["properties"]
    assert "prior_state_tables" in schemas["PayRunResponse"]["properties"]


# --- the migration ----------------------------------------------------------
def _cfg(db):
    from pathlib import Path

    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + Path(db).as_posix()
    return cfg


def test_the_migration_is_the_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("unused.db"))
    assert script.get_heads() == [
        "a7c3e9f1b5d2"
    ]  # foreign-key indexes on the large tables
    assert script.get_revision("a7d4e2c9b315").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_adds_the_column_and_walks_back(tmp_path):
    import sqlite3

    from alembic import command

    db = tmp_path / "payruns.db"
    cfg = _cfg(db)

    def columns():
        with sqlite3.connect(db) as conn:
            return {r[1] for r in conn.execute("PRAGMA table_info(pay_runs)")}

    command.upgrade(cfg, BELOW)
    assert "prior_state_tables" not in columns()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO pay_runs (id, period_start, period_end, pay_date)"
            " VALUES (1, '2026-12-01', '2026-12-14', '2026-12-18')"
        )
    command.upgrade(cfg, REVISION)  # its own step
    assert "prior_state_tables" in columns()
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "SELECT id, prior_state_tables FROM pay_runs"
        ).fetchall() == [(1, None)]
    command.upgrade(cfg, REVISION)  # already there: nothing to do
    command.downgrade(cfg, BELOW)
    assert "prior_state_tables" not in columns()
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT id FROM pay_runs").fetchall() == [(1,)]
    command.upgrade(cfg, REVISION)  # and up again
    # books that already have the column (stamped back, as create_all books
    # are): a no-op, not an error
    command.stamp(cfg, BELOW)
    command.upgrade(cfg, REVISION)
    assert "prior_state_tables" in columns()
