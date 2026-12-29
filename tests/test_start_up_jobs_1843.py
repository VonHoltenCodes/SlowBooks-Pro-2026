"""What is brought up to date when a company is opened (#1843): each job on
its own, a failure in the log under its name, and the same list for every
company a Server Edition server opens. And two readers beside it: the AI
assistant's profit and loss and balance sheet are the reports' own figures,
and a restored company has the definitions its figures are read from."""

import logging
import secrets
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker

from app import db_definitions
from app.services import ai_actions, ai_tools, company_startup
from tests.test_cash_basis import _invoice
from tests.test_customer_refunds_1840 import _pay, _report
from tests.test_served_companies import served  # noqa: F401


def test_a_job_that_fails_is_named_and_the_rest_run(monkeypatch, caplog, db_engine):
    private = secrets.token_urlsafe(16)
    ran = []

    def broken(db):
        ran.append("broken")
        raise ValueError(f"row holding {private}")

    monkeypatch.setattr(
        company_startup,
        "PASSES",
        (
            ("first", lambda db: ran.append("first")),
            ("the broken one", broken),
            ("last", lambda db: ran.append("last")),
        ),
    )
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        failed = company_startup.run(sessionmaker(bind=db_engine))
    assert ran == ["first", "broken", "last"]
    assert failed == ["the broken one"]
    (record,) = [r for r in caplog.records if "Start-up job failed" in r.message]
    assert "the broken one" in record.message and "ValueError" in record.message
    # a database error quotes the row it was writing: its text stays out
    assert private not in caplog.text


def test_a_failure_does_not_stop_the_app(monkeypatch, caplog, lifespan_client):
    import app.services.accounting as accounting
    import app.services.cash_filing as cash_filing

    ran = []

    def broken(db):
        raise RuntimeError("no")

    monkeypatch.setattr(accounting, "rebuild_stored_balances", broken)
    real = cash_filing.bring_up_to_date
    monkeypatch.setattr(
        cash_filing, "bring_up_to_date", lambda db: ran.append(1) or real(db)
    )
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        with lifespan_client as c:
            assert c.get("/api/accounts").status_code == 200
    assert ran == [1], "the job after the one that failed did not run"
    assert "account balances" in caplog.text


def test_another_served_company_gets_the_same_jobs(served, monkeypatch):  # noqa: F811
    import app.database as db_module

    names = []
    monkeypatch.setattr(
        company_startup,
        "PASSES",
        tuple(
            (name, lambda db, name=name, job=job: names.append(name) or job(db))
            for name, job in company_startup.PASSES
        ),
    )
    path = served / "companies" / "bravo.db"
    engine = db_module.create_engine("sqlite:///" + path.as_posix())
    with engine.begin() as conn:
        db_definitions.drop(conn)
        conn.execute(
            text(
                "INSERT INTO accounts (name, account_number, account_type,"
                " is_active, balance) VALUES ('Checking', '1000', 'ASSET', 1, 55)"
            )
        )
    engine.dispose()

    opened = db_module.company_engine("bravo.db")
    with opened.connect() as conn:
        # no entry is on the account, so its balance is put right
        assert conn.execute(text("SELECT balance FROM accounts")).scalar() == 0
        assert "sbp_customer_balance" in inspect(conn).get_view_names()
    assert names == [name for name, _ in company_startup.PASSES]
    db_module.company_engine("bravo.db")
    assert len(names) == len(company_startup.PASSES), "once per opening"


# ── the AI assistant's reports ───────────────────────────────────────────


def test_the_assistants_statements_are_the_reports(
    client, db_session, seed_accounts, seed_customer
):
    """They added up the stored balances of every account for all time, so a
    question about one month got the whole of the books."""
    cid = seed_customer.id
    last_year = date.today().year - 1
    inv = _invoice(client, cid, f"{last_year}-03-01", [{"rate": 100}])
    _pay(client, cid, 100, [(inv["id"], 100)], day=f"{last_year}-03-10")
    _invoice(client, cid, f"{last_year}-08-01", [{"rate": 40}])
    period = {"start_date": f"{last_year}-08-01", "end_date": f"{last_year}-08-31"}

    said = ai_tools.call_tool("get_pl_summary", db_session, **period)
    query = "&".join(f"{k}={v}" for k, v in period.items())
    report = _report(client, f"profit-loss?{query}")
    assert said["total_income"] == report["total_income"] == 40
    assert said["net_income"] == report["net_income"]
    assert (said["start_date"], said["end_date"]) == tuple(period.values())
    # this year so far, when no dates are asked for: nothing yet
    assert ai_tools.call_tool("get_pl_summary", db_session)["total_income"] == 0

    day = f"{last_year}-05-31"
    said = ai_tools.call_tool("get_balance_sheet", db_session, as_of_date=day)
    report = _report(client, f"balance-sheet?as_of_date={day}")
    for key in ("total_assets", "total_liabilities", "total_equity"):
        assert said[key] == report[key], key
    assert said["total_assets"] == 100 and said["accounting_equation_balanced"]

    # the P&L action carries the page's period to it
    action = ai_actions.ACTIONS["pl_analysis"]
    assert action.uses_period
    august = (date(last_year, 8, 1), date(last_year, 8, 31))
    assert D(str(action.runner(db_session, *august)["total_income"])) == 40
    assert "error" in ai_tools.call_tool(
        "get_balance_sheet", db_session, as_of_date="last May"
    )


# ── a restore ────────────────────────────────────────────────────────────


def test_a_server_restore_sets_the_views_aside_and_puts_them_back(
    tmp_path, monkeypatch
):
    """PostgreSQL will not drop a table a view reads, and a dump from before
    the views does not drop them first."""
    import app.database as db_module
    from app.services import backup_service

    engine = db_module.create_engine("sqlite:///" + (tmp_path / "c.db").as_posix())
    db_module.Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(backup_service, "_is_sqlite", lambda: False)
    monkeypatch.setattr(backup_service, "BACKUP_DIR", tmp_path)
    monkeypatch.setattr(
        backup_service, "DATABASE_URL", "postgresql://books@localhost:5432/books"
    )
    name = "slowbooks_20260301_120000.sql"
    (tmp_path / name).write_bytes(b"PGDMP")

    def views():
        return [v for v in inspect(engine).get_view_names() if v.startswith("sbp_")]

    seen = []

    def pg_restore(args, **kwargs):
        seen.append(views())
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(backup_service.subprocess, "run", pg_restore)
    before = views()
    answer = backup_service.restore_backup(None, name)
    assert answer["success"], answer
    assert seen == [[]] and before and views() == before
    engine.dispose()
