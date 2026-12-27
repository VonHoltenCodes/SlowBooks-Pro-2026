"""Equipment Earnings and Cost (#1568): what each piece of equipment earned
from jobs against what it cost, with an optional equipment field on bill
lines to feed it.

Earned and hours are the posted Job Cost Entry lines that name the unit;
costs are the journal lines coded to it (from its bill lines) on a cost
account; depreciation is its fixed asset's. Every figure ties to the ledger
lines its drill-down lists."""

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func

from app.models.accounts import Account, AccountType
from app.models.bills import BillLine
from app.models.transactions import Transaction, TransactionLine
from tests.test_job_costing import _job, _setup
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
RANGE = "start_date=2026-07-01&end_date=2026-07-31"


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


def _construction(client):
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    _setup(client)


def _unit(client, name="Skid steer", rate=65, **extra):
    body = {"name": name, "code": name[:3].upper(), "hourly_rate": rate, **extra}
    return _ok(client.post("/api/equipment", json=body))


def _vendor(client, name="Valley Diesel Repair"):
    return _ok(client.post("/api/vendors", json={"name": name}))


def _bill(client, vendor_id, lines, date="2026-07-10", **extra):
    body = {"vendor_id": vendor_id, "date": date, "lines": lines, **extra}
    return _ok(client.post("/api/bills", json=body))


def _hours(client, job_id, unit_id, hours, date="2026-07-12"):
    body = {
        "date": date,
        "job_id": job_id,
        "lines": [{"equipment_id": unit_id, "quantity": hours, "description": "Run"}],
    }
    return _ok(client.post("/api/job-costs", json=body))


@pytest.fixture
def depreciation(client, db_session, seed_accounts):
    """A Heavy equipment asset type and its accounts."""
    asset = Account(name="Heavy Equipment", account_type=AccountType.ASSET)
    accum = Account(name="Accum. Depr. Heavy Equipment", account_type=AccountType.ASSET)
    expense = Account(name="Depreciation Expense", account_type=AccountType.EXPENSE)
    db_session.add_all([asset, accum, expense])
    db_session.commit()
    kind = _ok(
        client.post(
            "/api/fixed-assets/types",
            json={
                "name": "Heavy equipment",
                "depreciation_method": "straight_line",
                "effective_life_years": 5,
                "asset_account_id": asset.id,
                "accumulated_depreciation_account_id": accum.id,
                "depreciation_expense_account_id": expense.id,
            },
        )
    )
    return kind, expense


def _asset(client, kind, name="Skid steer"):
    # (60,000 - 12,000) / 60 months = 800.00 a month
    return _ok(
        client.post(
            "/api/fixed-assets",
            json={
                "name": name,
                "asset_type_id": kind["id"],
                "purchase_date": "2026-06-01",
                "purchase_price": 60000,
                "salvage_value": 12000,
            },
        )
    )


@pytest.fixture
def books(client, db_session, seed_accounts, seed_customer, depreciation):
    """One skid steer on the books as a fixed asset, run 20 hours on a job
    in July at 65.00 (1,300.00 earned), with a 400.00 repair and a 100.00
    fuel bill coded to it in July, a 50.00 June bill outside the range, a
    bill line for another unit, and July's 800.00 depreciation."""
    _construction(client)
    kind, expense = depreciation
    asset = _asset(client, kind)
    steer = _unit(client, fixed_asset_id=asset["id"])
    lift = _unit(client, "Scissor lift", 30)
    job = _job(client, seed_customer.id, name="Warehouse pad")
    vendor = _vendor(client)
    repairs = seed_accounts["6000"].id
    _bill(
        client,
        vendor["id"],
        [
            {
                "description": "Hydraulic hose",
                "account_id": repairs,
                "amount": 400,
                "equipment_id": steer["id"],
            },
            {"description": "Shop supplies", "account_id": repairs, "amount": 25},
        ],
    )
    _bill(
        client,
        vendor["id"],
        [
            {
                "description": "Diesel",
                "account_id": repairs,
                "amount": 100,
                "equipment_id": steer["id"],
            }
        ],
        date="2026-07-20",
    )
    _bill(
        client,
        vendor["id"],
        [
            {
                "description": "Grease",
                "account_id": repairs,
                "amount": 50,
                "equipment_id": steer["id"],
            }
        ],
        date="2026-06-20",
    )
    _bill(
        client,
        vendor["id"],
        [
            {
                "description": "Battery",
                "account_id": repairs,
                "amount": 75,
                "equipment_id": lift["id"],
            }
        ],
    )
    _hours(client, job["id"], steer["id"], 12)
    _hours(client, job["id"], steer["id"], 8, date="2026-07-25")
    _ok(
        client.post(
            "/api/fixed-assets/run-depreciation", json={"run_date": "2026-07-01"}
        )
    )
    return {
        "steer": steer,
        "lift": lift,
        "job": job,
        "vendor": vendor,
        "asset": asset,
        "expense": expense,
        "repairs": repairs,
    }


def _row(client, unit_id, qs=RANGE):
    data = _ok(client.get(f"/api/reports/equipment-earnings?{qs}"))
    return {r["equipment_id"]: r for r in data["rows"]}[unit_id], data


def _dec(v):
    return Decimal(str(v))


# ── The bill line carries the unit to the ledger ─────────────────────────


def test_a_bill_line_coded_to_a_unit_puts_it_on_its_journal_line(
    client, db_session, books
):
    steer = books["steer"]
    lines = (
        db_session.query(BillLine).filter(BillLine.equipment_id == steer["id"]).all()
    )
    assert sorted(float(ln.amount) for ln in lines) == [50.0, 100.0, 400.0]
    posted = (
        db_session.query(TransactionLine)
        .filter(TransactionLine.equipment_id == steer["id"])
        .all()
    )
    assert sorted(float(ln.debit) for ln in posted) == [50.0, 100.0, 400.0]
    # the line with no unit has none, and Accounts Payable never carries one
    assert all(ln.account_id == books["repairs"] for ln in posted)
    bill = _ok(client.get(f"/api/bills/{lines[0].bill_id}"))
    assert {ln["equipment_id"] for ln in bill["lines"]} <= {steer["id"], None}


def test_a_unit_that_is_not_on_the_list_is_refused(client, books):
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": books["vendor"]["id"],
            "date": "2026-07-10",
            "lines": [
                {"account_id": books["repairs"], "amount": 10, "equipment_id": 9999}
            ],
        },
    )
    assert r.status_code == 422 and "equipment #9999" in r.text


def test_an_edit_keeps_the_unit_unless_it_sends_one(client, db_session, books):
    steer, lift = books["steer"], books["lift"]
    bill = _bill(
        client,
        books["vendor"]["id"],
        [
            {
                "description": "Track pads",
                "account_id": books["repairs"],
                "amount": 300,
                "equipment_id": steer["id"],
            }
        ],
        date="2026-07-15",
    )
    line = bill["lines"][0]

    def unit_on_the_ledger():
        db_session.expire_all()
        txn = (
            db_session.query(Transaction)
            .filter(
                Transaction.source_type == "bill", Transaction.source_id == bill["id"]
            )
            .one()
        )
        return {ln.equipment_id for ln in txn.lines if ln.debit > 0}

    # a line sent with its id and no equipment_id keeps its unit
    sent = {
        "id": line["id"],
        "description": "Track pads",
        "account_id": books["repairs"],
        "amount": 320,
    }
    _ok(client.put(f"/api/bills/{bill['id']}", json={"lines": [sent]}))
    assert unit_on_the_ledger() == {steer["id"]}
    # a header-only edit re-posts the stored lines with theirs
    _ok(client.put(f"/api/bills/{bill['id']}", json={"ref_number": "VDR-9"}))
    assert unit_on_the_ledger() == {steer["id"]}
    # sending one moves it; sending null takes it off
    _ok(
        client.put(
            f"/api/bills/{bill['id']}",
            json={"lines": [{**sent, "equipment_id": lift["id"]}]},
        )
    )
    assert unit_on_the_ledger() == {lift["id"]}
    _ok(
        client.put(
            f"/api/bills/{bill['id']}", json={"lines": [{**sent, "equipment_id": None}]}
        )
    )
    assert unit_on_the_ledger() == {None}


def test_a_unit_with_coded_bill_lines_is_not_deleted(client, books):
    r = client.delete(f"/api/equipment/{books['lift']['id']}")
    assert r.status_code == 400 and "inactive" in r.text
    spare = _unit(client, "Compactor", 20)
    assert client.delete(f"/api/equipment/{spare['id']}").status_code == 200


def test_a_fixed_asset_stands_for_one_unit(client, books):
    lift = books["lift"]
    r = client.put(f"/api/equipment/{lift['id']}", json={"fixed_asset_id": 9999})
    assert r.status_code == 404
    r = client.put(
        f"/api/equipment/{lift['id']}", json={"fixed_asset_id": books["asset"]["id"]}
    )
    assert r.status_code == 409 and "Skid steer" in r.text
    listed = {e["id"]: e for e in _ok(client.get("/api/equipment"))}
    assert listed[books["steer"]["id"]]["fixed_asset_label"].endswith("Skid steer")


# ── The report ───────────────────────────────────────────────────────────


def test_each_figure_is_what_it_says(client, books):
    row, data = _row(client, books["steer"]["id"])
    assert _dec(row["hours"]) == 20
    assert _dec(row["earned"]) == Decimal("1300.00")  # 20 h x 65.00
    assert _dec(row["costs"]) == Decimal("500.00")  # 400 + 100, not June's 50
    assert _dec(row["depreciation"]) == Decimal("800.00")
    assert _dec(row["total_cost"]) == Decimal("1300.00")
    assert _dec(row["cost_per_hour"]) == Decimal("65.00")
    assert _dec(row["net"]) == Decimal("0.00")
    lift = {r["equipment_id"]: r for r in data["rows"]}[books["lift"]["id"]]
    assert _dec(lift["costs"]) == Decimal("75.00") and lift["cost_per_hour"] is None
    assert _dec(data["totals"]["total_cost"]) == Decimal("1375.00")
    assert _dec(data["totals"]["net"]) == Decimal("-75.00")
    # June alone: the 50.00 grease, nothing earned
    june, _ = _row(
        client, books["steer"]["id"], "start_date=2026-06-01&end_date=2026-06-30"
    )
    assert _dec(june["costs"]) == Decimal("50.00") and _dec(june["earned"]) == 0


def test_the_totals_tie_to_the_ledger_lines_they_drill_into(client, db_session, books):
    steer = books["steer"]
    row, _ = _row(client, steer["id"])
    detail = _ok(
        client.get(
            f"/api/reports/equipment-earnings/detail?equipment_id={steer['id']}&{RANGE}"
        )
    )
    lines = detail["lines"]
    assert sum(_dec(ln["cost"]) for ln in lines if ln["cost"] is not None) == _dec(
        row["total_cost"]
    )
    assert sum(_dec(ln["earned"]) for ln in lines if ln["earned"] is not None) == _dec(
        row["earned"]
    )
    assert sum(_dec(ln["hours"]) for ln in lines if ln["hours"] is not None) == _dec(
        row["hours"]
    )

    # costs: the unit's own journal lines on cost accounts, in the range
    in_july = (Transaction.date >= "2026-07-01", Transaction.date <= "2026-07-31")
    ledger_costs = (
        db_session.query(func.sum(TransactionLine.debit - TransactionLine.credit))
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(
            TransactionLine.equipment_id == steer["id"],
            *in_july,
            Account.account_type.in_((AccountType.EXPENSE, AccountType.COGS)),
        )
        .scalar()
    )
    assert _dec(ledger_costs) == _dec(row["costs"])
    # depreciation: the expense line of its asset's depreciation entry
    dep = (
        db_session.query(func.sum(TransactionLine.debit))
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type == "depreciation",
            Transaction.source_id == books["asset"]["id"],
            *in_july,
            TransactionLine.account_id == books["expense"].id,
        )
        .scalar()
    )
    assert _dec(dep) == _dec(row["depreciation"])
    # earned: what the job cost entries credited to the recovery account
    jc_txns = [ln["link"].rsplit("/", 1)[1] for ln in lines if ln["source"] == "earned"]
    from app.models.job_costing import JobCost

    txn_ids = [db_session.get(JobCost, int(i)).transaction_id for i in jc_txns]
    credited = (
        db_session.query(func.sum(TransactionLine.credit))
        .filter(TransactionLine.transaction_id.in_(txn_ids), TransactionLine.credit > 0)
        .scalar()
    )
    assert _dec(credited) == _dec(row["earned"])
    # each cost line links to its document
    assert {ln["link"].split("/")[1] for ln in lines if ln["source"] == "cost"} == {
        "bills"
    }
    assert all(
        ln["link"].startswith("#/journal/")
        for ln in lines
        if ln["source"] == "depreciation"
    )


def test_a_void_takes_the_cost_back_off(client, books):
    bill = _bill(
        client,
        books["vendor"]["id"],
        [
            {
                "description": "Bucket teeth",
                "account_id": books["repairs"],
                "amount": 240,
                "equipment_id": books["steer"]["id"],
            }
        ],
        date="2026-07-28",
    )
    before, _ = _row(client, books["steer"]["id"])
    assert _dec(before["costs"]) == Decimal("740.00")
    _ok(client.post(f"/api/bills/{bill['id']}/void"))
    after, _ = _row(client, books["steer"]["id"])
    assert _dec(after["costs"]) == Decimal("500.00")


def test_a_voided_job_cost_entry_earns_nothing(client, books):
    jc = _hours(client, books["job"]["id"], books["lift"]["id"], 10)
    row, _ = _row(client, books["lift"]["id"])
    assert _dec(row["earned"]) == Decimal("300.00")
    _ok(client.post(f"/api/job-costs/{jc['id']}/void"))
    row, _ = _row(client, books["lift"]["id"])
    assert _dec(row["earned"]) == 0 and _dec(row["hours"]) == 0


def test_one_unit_and_the_inactive_ones(client, books):
    spare = _unit(client, "Compactor", 20)
    _ok(client.put(f"/api/equipment/{spare['id']}", json={"is_active": False}))
    data = _ok(client.get(f"/api/reports/equipment-earnings?{RANGE}"))
    assert spare["id"] not in {r["equipment_id"] for r in data["rows"]}
    data = _ok(
        client.get(f"/api/reports/equipment-earnings?{RANGE}&include_inactive=true")
    )
    assert spare["id"] in {r["equipment_id"] for r in data["rows"]}
    one = _ok(
        client.get(
            f"/api/reports/equipment-earnings?{RANGE}&equipment_id={books['lift']['id']}"
        )
    )
    assert [r["equipment_id"] for r in one["rows"]] == [books["lift"]["id"]]
    assert (
        client.get(
            f"/api/reports/equipment-earnings?{RANGE}&equipment_id=9999"
        ).status_code
        == 404
    )


def test_the_range_runs_forward(client, books):
    r = client.get(
        "/api/reports/equipment-earnings?start_date=2026-08-01&end_date=2026-07-01"
    )
    assert r.status_code == 422


def test_print_pdf_and_csv(client, books):
    pdf = client.get(f"/api/reports/equipment-earnings/pdf?{RANGE}")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    printed = client.get(f"/api/reports/equipment-earnings/print?{RANGE}")
    assert printed.status_code == 200 and "Equipment Earnings and Cost" in printed.text
    csv = client.get(f"/api/reports/equipment-earnings/csv?{RANGE}")
    assert csv.status_code == 200
    text = csv.text
    assert "Skid steer" in text and "1300.00" in text and "Hydraulic hose" in text
    assert "Grease" not in text  # June's bill is outside the range


def test_the_report_is_construction_modes(client, seed_accounts):
    r = client.get(f"/api/reports/equipment-earnings?{RANGE}")
    assert r.status_code == 409


def test_the_report_refuses_a_misspelled_filter(client, books):
    r = client.get(f"/api/reports/equipment-earnings?{RANGE}&equipmnet_id=1")
    assert r.status_code == 422


# ── The screens (source) ─────────────────────────────────────────────────


def test_the_screens_name_their_fields():
    js = (ROOT / "app/static/js").joinpath
    bills = js("bills.js").read_text(encoding="utf-8")
    assert 'class="line-equipment"' in bills and 'aria-label="Equipment"' in bills
    assert "equipment_id: BillsPage.equipmentFromRow(row)" in bills
    reports = js("reports.js").read_text(encoding="utf-8")
    assert "'equipment-earnings'" in reports
    assert "/reports/equipment-earnings/detail?" in reports
    settings = js("settings.js").read_text(encoding="utf-8")
    assert "SettingsPage.linkEquipmentAsset" in settings


# ── The migration ────────────────────────────────────────────────────────

REVISION = "e1568d2f7a3c"
BELOW = "c1570e4a8b2d"
NEW = {
    "bill_lines": "equipment_id",
    "transaction_lines": "equipment_id",
    "equipment": "fixed_asset_id",
}


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO equipment (id, name, hourly_rate, is_active)"
                    " VALUES (1, 'Skid steer', 65, true)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        for table, column in NEW.items():
            assert column in {c["name"] for c in insp.get_columns(table)}, table
        assert "ix_transaction_lines_equipment_id" in {
            i["name"] for i in insp.get_indexes("transaction_lines")
        }
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT name, fixed_asset_id FROM equipment")
            ).fetchall() == [("Skid steer", None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        for table, column in NEW.items():
            assert column not in {c["name"] for c in insp.get_columns(table)}, table
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT name FROM equipment")).fetchall() == [
                ("Skid steer",)
            ]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_follows_the_pending_change_order_one():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "equipment.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
