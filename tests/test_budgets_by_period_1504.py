"""Budgets by fiscal period (#1504, part 4).

On a period fiscal calendar a budget holds one amount per fiscal period of
a fiscal year (13 on 13 four-week periods, 12 on 4-4-5 and its kin), and
Budget vs Actual compares each period's budget with the actuals dated in
that period, by period or by fiscal quarter, with the year's total. Monthly
budgets entered before the company chose a period calendar are kept as
entered and read as monthly budgets, never spread into periods. A company
on months sees exactly what it saw before.

Dates worked out by hand, year end the last Saturday of December:
FY2026 runs Sunday, December 28, 2025 through Saturday, December 26, 2026
(52 weeks); FY2022 runs December 26, 2021 through December 31, 2022 (53
weeks, the 53rd in the last period).
"""

import re
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.services import budget_periods
from app.services import fiscal_calendar as fc
from tests.test_backups_per_company import _backup, books  # noqa: F401
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
REVISION = "b1504a7c3e91"
BELOW = "c1501d7a4e2b"

RULE = {
    "fiscal_year_end_weekday": "saturday",
    "fiscal_year_end_month": "12",
    "fiscal_year_end_rule": "last",
    "fiscal_extra_week_period": "last",
}
P13_RULE = {"fiscal_calendar": "periods_13", **RULE}
Q445_RULE = {"fiscal_calendar": "445", **RULE}
P13 = fc.FiscalCalendar(scheme="periods_13", end_weekday=5, end_month=12)
Q445 = fc.FiscalCalendar(scheme="445", end_weekday=5, end_month=12)


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


def _use(client, rule):
    _ok(client.put("/api/settings", json=rule))


def _post_actual(client, accounts, when, income=None, expense=None):
    lines = []
    if income:
        lines += [
            {"account_id": accounts["1000"].id, "debit": str(income), "credit": "0"},
            {"account_id": accounts["4000"].id, "debit": "0", "credit": str(income)},
        ]
    if expense:
        lines += [
            {"account_id": accounts["6000"].id, "debit": str(expense), "credit": "0"},
            {"account_id": accounts["1000"].id, "debit": "0", "credit": str(expense)},
        ]
    _ok(
        client.post(
            "/api/journal",
            json={
                "date": when.isoformat(),
                "description": "1504 actual",
                "lines": lines,
            },
        )
    )


def _save(client, items):
    return client.post("/api/budgets/bulk", json=items)


def _by_period(accounts, number, year, amounts):
    return [
        {"account_id": accounts[number].id, "year": year, "period": n, "amount": a}
        for n, a in enumerate(amounts, start=1)
    ]


# ── the calendar's year by its name ──────────────────────────────────────


def test_a_fiscal_year_by_its_name():
    assert budget_periods.year_bounds(P13, 2026) == (
        date(2025, 12, 28),
        date(2026, 12, 26),
    )
    assert budget_periods.year_bounds(Q445, 2022) == (
        date(2021, 12, 26),
        date(2022, 12, 31),
    )
    # the name of the year a day is in, by the calendar's own label
    assert budget_periods.year_of(P13, date(2025, 12, 28)) == 2026
    assert budget_periods.year_of(P13, date(2025, 12, 27)) == 2025
    assert budget_periods.year_of(P13, date(2026, 12, 27)) == 2027
    assert len(budget_periods.year_periods(P13, 2026)) == 13
    weeks = [p.weeks for p in budget_periods.year_periods(Q445, 2022)]
    assert weeks == [4, 4, 5, 4, 4, 5, 4, 4, 5, 4, 4, 6]


# ── 13 four-week periods ─────────────────────────────────────────────────


def test_a_budget_by_period_on_13_periods(client, seed_accounts):
    _use(client, P13_RULE)
    cal = _ok(client.get("/api/budgets/calendar?year=2026"))
    assert cal["basis"] == "period"
    assert cal["label"] == "FY2026"
    assert (cal["start_date"], cal["end_date"]) == ("2025-12-28", "2026-12-26")
    assert cal["has_quarters"] is False
    assert cal["monthly_in_year"] is False
    assert len(cal["periods"]) == 13
    first, last = cal["periods"][0], cal["periods"][-1]
    assert (first["name"], first["start_date"], first["end_date"]) == (
        "Period 1",
        "2025-12-28",
        "2026-01-24",
    )
    assert first["dates"] == "Dec 28, 2025–Jan 24, 2026"
    assert (last["name"], last["start_date"], last["end_date"], last["weeks"]) == (
        "Period 13",
        "2026-11-29",
        "2026-12-26",
        4,
    )

    amounts = [100 + n for n in range(1, 14)]
    assert _ok(_save(client, _by_period(seed_accounts, "6000", 2026, amounts))) == {
        "saved": 13
    }
    rows = _ok(client.get("/api/budgets?year=2026&basis=period"))
    assert [(r["period"], float(r["amount"])) for r in rows] == list(
        zip(range(1, 14), amounts)
    )
    # a row by period has no month
    assert all("month" not in r for r in rows)

    # editing a period's amount changes that row, it adds none
    _ok(
        client.post(
            "/api/budgets",
            json={
                "account_id": seed_accounts["6000"].id,
                "year": 2026,
                "period": 13,
                "amount": 999,
            },
        )
    )
    rows = _ok(client.get("/api/budgets?year=2026&basis=period"))
    assert len(rows) == 13
    assert float(rows[-1]["amount"]) == 999

    # there is no period 14, and a month is not taken on a period calendar
    r = _save(
        client,
        [
            {
                "account_id": seed_accounts["6000"].id,
                "year": 2026,
                "period": 14,
                "amount": 1,
            }
        ],
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "FY2026 has 13 periods: give a period, 1 to 13."
    r = client.post(
        "/api/budgets",
        json={
            "account_id": seed_accounts["6000"].id,
            "year": 2026,
            "month": 3,
            "amount": 1,
        },
    )
    assert r.status_code == 422
    assert "so a budget is entered by fiscal period: give a period, 1 to 13" in (
        r.json()["detail"]
    )
    # one bad entry refuses the batch, and says which
    r = _save(
        client,
        [
            {
                "account_id": seed_accounts["6000"].id,
                "year": 2026,
                "period": 1,
                "amount": 5,
            },
            {
                "account_id": seed_accounts["6000"].id,
                "year": 2026,
                "period": 0,
                "amount": 5,
            },
        ],
    )
    assert r.status_code == 422
    assert r.json()["detail"].startswith("Entry 2: FY2026 has 13 periods")
    rows = _ok(client.get("/api/budgets?year=2026&basis=period"))
    assert float(rows[0]["amount"]) == 101  # untouched


def test_budget_vs_actual_by_period_on_13_periods(client, seed_accounts):
    _use(client, P13_RULE)
    _ok(_save(client, _by_period(seed_accounts, "6000", 2026, [50] * 13)))
    _ok(_save(client, _by_period(seed_accounts, "4000", 2026, [200] * 13)))
    _post_actual(
        client, seed_accounts, date(2025, 12, 27), income=999, expense=99
    )  # FY2025
    _post_actual(
        client, seed_accounts, date(2025, 12, 28), income=120, expense=40
    )  # P1
    _post_actual(client, seed_accounts, date(2026, 1, 24), expense=15)  # P1's last day
    _post_actual(client, seed_accounts, date(2026, 1, 25), income=300)  # P2's first day
    _post_actual(client, seed_accounts, date(2026, 12, 26), expense=7)  # P13's last day
    _post_actual(client, seed_accounts, date(2026, 12, 27), income=888)  # FY2027

    data = _ok(client.get("/api/budgets/variance?year=2026"))
    assert data["basis"] == "period" and data["columns_by"] == "period"
    assert data["label"] == "FY2026"
    assert [c["name"] for c in data["columns"]] == [f"Period {n}" for n in range(1, 14)]
    accts = {a["account_id"]: a for a in data["accounts"]}

    expense = accts[seed_accounts["6000"].id]
    actual = [c["actual"] for c in expense["cells"]]
    assert actual == [55.0] + [0.0] * 11 + [7.0]
    assert [c["budget"] for c in expense["cells"]] == [50.0] * 13
    assert expense["cells"][0]["variance"] == -5.0
    assert expense["total_budget"] == 650.0
    assert expense["total_actual"] == 62.0
    assert expense["total_variance"] == 588.0

    income = accts[seed_accounts["4000"].id]
    # income reads earned as positive, as the monthly report does
    assert [c["actual"] for c in income["cells"]][:3] == [120.0, 300.0, 0.0]
    assert income["total_actual"] == 420.0
    assert income["total_budget"] == 2600.0

    # 13 four-week periods have no quarters: refused in a sentence
    r = client.get("/api/budgets/variance?year=2026&columns=quarter")
    assert r.status_code == 422
    assert "13 four-week periods, which has no quarters" in r.json()["detail"]
    r = client.get("/api/budgets/variance?year=2026&columns=month")
    assert r.status_code == 422


# ── 4-4-5, a 53-week year ────────────────────────────────────────────────


def test_a_53_week_445_year_by_period_and_quarter(client, seed_accounts):
    _use(client, Q445_RULE)
    cal = _ok(client.get("/api/budgets/calendar?year=2022"))
    assert cal["label"] == "FY2022" and cal["weeks"] == 53
    assert cal["has_quarters"] is True
    assert len(cal["periods"]) == 12
    p12 = cal["periods"][-1]
    assert (p12["start_date"], p12["end_date"], p12["weeks"], p12["quarter"]) == (
        "2022-11-20",
        "2022-12-31",
        6,
        4,
    )
    amounts = [10 * n for n in range(1, 13)]
    _ok(_save(client, _by_period(seed_accounts, "6000", 2022, amounts)))
    # the 53rd week is in period 12: an actual on the year's last day is its
    _post_actual(client, seed_accounts, date(2022, 12, 31), expense=33)
    _post_actual(client, seed_accounts, date(2021, 12, 26), expense=11)  # P1, Q1

    by_period = _ok(client.get("/api/budgets/variance?year=2022"))
    acct = by_period["accounts"][0]
    assert [c["budget"] for c in acct["cells"]] == [float(a) for a in amounts]
    assert acct["cells"][11]["actual"] == 33.0
    assert acct["cells"][0]["actual"] == 11.0

    by_quarter = _ok(client.get("/api/budgets/variance?year=2022&columns=quarter"))
    assert by_quarter["columns_by"] == "quarter"
    assert [
        (c["name"], c["start_date"], c["end_date"]) for c in by_quarter["columns"]
    ] == [
        ("Q1", "2021-12-26", "2022-03-26"),
        ("Q2", "2022-03-27", "2022-06-25"),
        ("Q3", "2022-06-26", "2022-09-24"),
        ("Q4", "2022-09-25", "2022-12-31"),
    ]
    q = by_quarter["accounts"][0]
    # a quarter sums its three periods' budgets
    assert [c["budget"] for c in q["cells"]] == [60.0, 150.0, 240.0, 330.0]
    assert [c["actual"] for c in q["cells"]] == [11.0, 0.0, 0.0, 33.0]
    # and the year's totals tie, by period and by quarter
    for key in ("total_budget", "total_actual", "total_variance"):
        assert q[key] == acct[key], key
    assert acct["total_budget"] == float(sum(amounts)) == 780.0


# ── budgets made before the company chose a period calendar ─────────────


def test_monthly_budgets_from_before_are_kept_and_read_as_monthly(
    client, seed_accounts
):
    monthly = [
        {
            "account_id": seed_accounts["6000"].id,
            "year": 2026,
            "month": m,
            "amount": 30 * m,
        }
        for m in range(1, 13)
    ]
    _ok(_save(client, monthly))
    _post_actual(client, seed_accounts, date(2026, 3, 10), expense=25)
    before = _ok(client.get("/api/budgets/variance?year=2026"))
    _use(client, P13_RULE)

    # kept exactly as entered, by calendar month
    rows = _ok(client.get("/api/budgets?year=2026&basis=month"))
    assert [(r["month"], float(r["amount"])) for r in rows] == [
        (m, 30.0 * m) for m in range(1, 13)
    ]
    assert all("period" not in r for r in rows)
    cal = _ok(client.get("/api/budgets/calendar?year=2026"))
    assert cal["monthly_years"] == [2026] and cal["monthly_in_year"] is True

    # their own Budget vs Actual is by calendar month, as before, and says what it is
    kept = _ok(client.get("/api/budgets/variance?year=2026&basis=month"))
    assert kept["accounts"] == before["accounts"]
    assert kept["basis"] == "month"
    assert kept["note"] == (
        "Monthly budgets for January to December 2026, entered before this "
        "company's fiscal calendar changed to 13 four-week periods. They are "
        "kept as entered, by calendar month, and are not converted into periods."
    )
    # nothing was spread into periods: FY2026 by period has no budget yet
    assert _ok(client.get("/api/budgets/variance?year=2026"))["accounts"] == []
    assert _ok(client.get("/api/budgets?year=2026&basis=period")) == []
    # and they cannot be changed
    r = _save(client, [{**monthly[0], "amount": 1}])
    assert r.status_code == 422
    assert "Monthly budgets entered before the calendar changed are kept" in (
        r.json()["detail"]
    )
    assert (
        float(_ok(client.get("/api/budgets?year=2026&basis=month"))[0]["amount"]) == 30
    )


# ── a company on months sees no change ───────────────────────────────────


def test_a_months_company_sees_budgets_as_before(client, seed_accounts):
    items = [
        {"account_id": seed_accounts["6000"].id, "year": 2026, "month": m, "amount": m}
        for m in range(1, 13)
    ]
    assert _ok(_save(client, items)) == {"saved": 12}
    _post_actual(client, seed_accounts, date(2026, 2, 3), expense="4.50")
    rows = _ok(client.get("/api/budgets?year=2026"))
    assert len(rows) == 12
    for r, m in zip(rows, range(1, 13)):
        # the answer's fields are the ones it always had
        assert set(r) == {
            "id",
            "account_id",
            "year",
            "month",
            "amount",
            "created_at",
            "updated_at",
        }
        assert (r["month"], float(r["amount"])) == (m, float(m))

    data = _ok(client.get("/api/budgets/variance?year=2026"))
    assert set(data) == {"year", "accounts"}
    (acct,) = data["accounts"]
    assert set(acct) == {
        "account_id",
        "account_name",
        "account_path",
        "account_number",
        "account_type",
        "months",
        "total_budget",
        "total_actual",
        "total_variance",
    }
    assert acct["months"][:3] == [
        {"month": 1, "budget": 1.0, "actual": 0, "variance": 1.0},
        {"month": 2, "budget": 2.0, "actual": 4.5, "variance": -2.5},
        {"month": 3, "budget": 3.0, "actual": 0, "variance": 3.0},
    ]
    assert len(acct["months"]) == 12
    assert (acct["total_budget"], acct["total_actual"], acct["total_variance"]) == (
        78.0,
        4.5,
        73.5,
    )

    cal = _ok(client.get("/api/budgets/calendar?year=2026"))
    assert cal["basis"] == "month" and cal["periods"] is None

    # a period is not taken, nor Period or Quarter columns
    r = _save(
        client,
        [
            {
                "account_id": seed_accounts["6000"].id,
                "year": 2026,
                "period": 1,
                "amount": 1,
            }
        ],
    )
    assert r.status_code == 422
    assert r.json()["detail"].startswith(
        "Budgets by fiscal period need a period fiscal calendar"
    )
    for q in ("columns=period", "columns=quarter", "basis=period"):
        assert client.get(f"/api/budgets/variance?year=2026&{q}").status_code == 422, q

    # the print pages are the twelve months, as before
    page = client.get("/api/budgets/variance/print?year=2026").text
    head = page.split("<thead>", 1)[1].split("</thead>", 1)[0]
    assert re.findall(r"<th[^>]*>(.*?)</th>", head, re.S) == [
        "",
        *"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
        "Total",
    ]
    assert re.search(r'class="report-meta">\s*2026<br>', page)


# ── print pages ──────────────────────────────────────────────────────────


def _heads(page):
    head = page.split("<thead>", 1)[1].split("</thead>", 1)[0]
    return [
        re.sub(r"<[^>]+>", "", t).strip()
        for t in re.findall(r"<th[^>]*>(.*?)</th>", head, re.S)
    ]


def test_the_print_pages_go_by_period(client, seed_accounts):
    _use(client, P13_RULE)
    _ok(_save(client, _by_period(seed_accounts, "6000", 2026, [10] * 13)))
    sheet = client.get("/api/budgets/print?year=2026")
    assert sheet.status_code == 200
    assert _heads(sheet.text) == ["Account"] + [f"Period {n}" for n in range(1, 14)] + [
        "Total"
    ]
    assert "FY2026: Dec 28, 2025–Dec 26, 2026" in sheet.text
    assert "$130.00" in sheet.text  # the row's total
    variance = client.get("/api/budgets/variance/print?year=2026")
    assert _heads(variance.text) == [""] + [f"Period {n}" for n in range(1, 14)] + [
        "Total"
    ]
    assert (
        client.get("/api/budgets/variance/print?year=2026&columns=quarter").status_code
        == 422
    )


def test_the_variance_print_page_by_quarter_on_445(client, seed_accounts):
    _use(client, Q445_RULE)
    _ok(_save(client, _by_period(seed_accounts, "6000", 2026, [10] * 12)))
    page = client.get("/api/budgets/variance/print?year=2026&columns=quarter")
    assert page.status_code == 200
    assert _heads(page.text) == ["", "Q1", "Q2", "Q3", "Q4", "Total"]
    assert "$30.00" in page.text and "$120.00" in page.text


# ── the AI assistant reads and writes them through the API ───────────────


def test_the_api_document_describes_budgets_by_period(client):
    doc = _ok(client.get("/openapi.json"))
    assert "/api/budgets/calendar" in doc["paths"]
    create = doc["components"]["schemas"]["BudgetCreate"]["properties"]
    assert "period" in create and "month" in create
    variance = doc["paths"]["/api/budgets/variance"]["get"]
    assert {p["name"] for p in variance["parameters"]} >= {"year", "basis", "columns"}


# ── backup and restore keep the periods ──────────────────────────────────


def test_a_backup_and_restore_keep_budgets_by_period(books, client):  # noqa: F811
    from sqlalchemy import create_engine

    from app.models.budgets import Budget

    engine = create_engine("sqlite:///" + books.live.as_posix())
    Budget.__table__.create(engine)
    engine.dispose()
    with closing(sqlite3.connect(books.live)) as conn:
        conn.executemany(
            "INSERT INTO budgets (account_id, year, month, period, amount)"
            " VALUES (?, ?, ?, ?, ?)",
            [(7, 2026, None, n, 10 * n) for n in range(1, 14)]
            + [(7, 2025, 6, None, 5)],
        )
        conn.commit()
    name = _backup(client)
    with closing(sqlite3.connect(books.live)) as conn:
        conn.execute("DELETE FROM budgets")
        conn.commit()
    _ok(client.post("/api/backups/restore", json={"filename": name}))
    with closing(sqlite3.connect(books.live)) as conn:
        rows = conn.execute(
            "SELECT year, month, period, amount FROM budgets ORDER BY year, period"
        ).fetchall()
    assert rows == [(2025, 6, None, 5)] + [
        (2026, None, n, 10 * n) for n in range(1, 14)
    ]


# ── the migration ────────────────────────────────────────────────────────


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    """Up from the step below, a monthly row kept; a row by period taken
    and kept unique; down again, the row by period gone and the monthly
    row as it was. SQLite and PostgreSQL alike."""
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)  # the step below it
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO accounts (id, name, account_type, is_active)"
                    " VALUES (1, 'Supplies', 'EXPENSE', true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO budgets (id, account_id, year, month, amount)"
                    " VALUES (1, 1, 2026, 3, 125.50)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        cols = {c["name"]: c for c in sa.inspect(engine).get_columns("budgets")}
        assert "period" in cols
        assert cols["month"]["nullable"] is True
        with engine.begin() as conn:
            # the monthly row is exactly as it was
            assert conn.execute(
                sa.text("SELECT account_id, year, month, period, amount FROM budgets")
            ).fetchall() == [(1, 2026, 3, None, Decimal("125.50"))]
            conn.execute(
                sa.text(
                    "INSERT INTO budgets (id, account_id, year, period, amount)"
                    " VALUES (2, 1, 2026, 4, 9)"
                )
            )
        # one amount per account, year and period
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "INSERT INTO budgets (id, account_id, year, period, amount)"
                        " VALUES (3, 1, 2026, 4, 8)"
                    )
                )
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        cols = {c["name"]: c for c in insp.get_columns("budgets")}
        assert "period" not in cols
        assert cols["month"]["nullable"] is False
        keys = {u["name"] for u in insp.get_unique_constraints("budgets")}
        assert "uq_budget_account_year_month" in keys
        assert "uq_budget_account_year_period" not in keys
        with engine.begin() as conn:
            # the row by period could not stay; the monthly one is untouched
            assert conn.execute(
                sa.text("SELECT account_id, year, month, amount FROM budgets")
            ).fetchall() == [(1, 2026, 3, Decimal("125.50"))]
        command.upgrade(cfg, REVISION)  # and up again
        command.downgrade(cfg, BELOW)
    finally:
        engine.dispose()


def test_the_migration_is_the_head_on_the_review_row_cost_fields():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW
    # payment holds on bills (#1555) sits on this one and is the head
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    assert script.get_revision("c2a7e4b9d1f3").down_revision == REVISION


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "budgets.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
