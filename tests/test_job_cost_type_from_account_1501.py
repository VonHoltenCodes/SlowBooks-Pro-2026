"""A job cost line with no cost type of its own reads under the cost type
whose default account it posted to (#1501). A bank entry categorized to
Materials Cost (Material's default account) and put on a job shows under
Material on the job's Cost Detail, not under Other > No cost code. Nothing
stored changes: the line keeps no cost type and no cost code. When two
cost types share the account, or none names it, the line stays under Other
as before; a line with its own cost type keeps it."""

import csv
import io
from datetime import date
from decimal import Decimal

import pytest

from app.models.banking import BankTransaction
from app.models.job_costing import CostType
from app.models.transactions import Transaction, TransactionLine
from app.services.job_costing import job_cost_tree
from app.services.ofx_import import import_transactions


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


@pytest.fixture
def feed(client, seed_accounts):
    return _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
        )
    )


@pytest.fixture
def job(client, seed_customer):
    return _ok(
        client.post(
            "/api/jobs", json={"customer_id": seed_customer.id, "name": "Garage"}
        )
    )


def _set_default(db, code, account):
    ctype = db.query(CostType).filter(CostType.code == code).one()
    ctype.default_account_id = account.id if account is not None else None
    db.commit()


@pytest.fixture
def material_on_5100(client, db_session, seed_accounts):
    # Settings > Cost Types: Material's default account is Materials Cost
    _ok(client.get("/api/cost-types"))
    from app.services.job_costing import ensure_default_cost_types

    ensure_default_cost_types(db_session)
    db_session.commit()
    _set_default(db_session, "material", seed_accounts["5100"])


def _bank_entry(client, db, feed, job, account, amount="-125.00", payee="LUMBER"):
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"T1501-{payee}",
                "date": date(2026, 9, 3),
                "amount": Decimal(amount),
                "payee": payee,
                "memo": "",
            }
        ],
    )
    bt = db.query(BankTransaction).filter(BankTransaction.payee == payee).one()
    _ok(
        client.post(
            f"/api/banking/transactions/{bt.id}/add",
            json={"category_account_id": account.id, "job_id": job["id"]},
        )
    )
    db.expire_all()
    bt = db.get(BankTransaction, bt.id)
    feed_line = db.get(TransactionLine, bt.transaction_line_id)
    txn = db.get(Transaction, feed_line.transaction_id)
    return next(ln for ln in txn.lines if ln.id != feed_line.id)


def _type(tree, code):
    return next((t for t in tree["types"] if t["cost_type"] == code), None)


def test_a_bank_entry_on_materials_cost_reads_under_material(
    client, db_session, seed_accounts, feed, job, material_on_5100
):
    line = _bank_entry(client, db_session, feed, job, seed_accounts["5100"])
    # the stored line is unchanged: no cost type, no cost code
    assert line.job_id == job["id"]
    assert line.cost_type is None and line.cost_code_id is None

    tree = _ok(client.get(f"/api/jobs/{job['id']}/cost-tree"))
    material = _type(tree, "material")
    assert material is not None
    assert material["figures"]["actual"] == 125.0
    # under Material's "No cost code" row, as a typed line with no code is
    un = material["uncoded"]
    assert un["figures"]["actual"] == 125.0
    assert [ln["amount"] for ln in un["lines"]] == [125.0]
    assert un["lines"][0]["account_name"] == "Materials Cost"
    # and no longer under Other
    other = _type(tree, "other")
    assert other is None or other["figures"]["actual"] == 0
    assert tree["totals"]["actual"] == 125.0


def test_the_cost_detail_csv_and_pdf_read_the_same(
    client, db_session, seed_accounts, feed, job, material_on_5100
):
    _bank_entry(client, db_session, feed, job, seed_accounts["5100"])
    r = client.get(f"/api/jobs/{job['id']}/cost-tree/csv")
    assert r.status_code == 200, r.text
    rows = list(csv.reader(io.StringIO(r.text)))
    flat = [" | ".join(c) for c in rows]
    assert any(c and c[0] == "Material" for c in rows), flat
    assert not any(c and c[0] == "Other" for c in rows), flat
    pdf = client.get(f"/api/jobs/{job['id']}/cost-tree/pdf")
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


def test_two_types_on_one_account_do_not_guess(
    client, db_session, seed_accounts, feed, job, material_on_5100
):
    # Equipment shares Materials Cost: no single type owns it, so Other
    _set_default(db_session, "equipment", seed_accounts["5100"])
    _bank_entry(client, db_session, feed, job, seed_accounts["5100"])
    tree = job_cost_tree(db_session, job["id"])
    assert _type(tree, "material") is None
    assert _type(tree, "equipment") is None
    other = _type(tree, "other")
    assert other["uncoded"]["figures"]["actual"] == 125.0


def test_an_account_no_type_names_stays_under_other(
    client, db_session, seed_accounts, feed, job, material_on_5100
):
    _bank_entry(client, db_session, feed, job, seed_accounts["6000"])
    tree = job_cost_tree(db_session, job["id"])
    assert _type(tree, "material") is None
    other = _type(tree, "other")
    assert other["uncoded"]["figures"]["actual"] == 125.0
    assert tree["totals"]["actual"] == 125.0


def test_a_line_with_its_own_type_keeps_it(
    client, db_session, seed_accounts, job, material_on_5100
):
    # a journal line on Materials Cost that names Subcontract
    from app.services.accounting import create_journal_entry

    create_journal_entry(
        db_session,
        date(2026, 9, 4),
        "Typed line",
        [
            {
                "account_id": seed_accounts["5100"].id,
                "debit": Decimal("40.00"),
                "credit": Decimal("0"),
                "job_id": job["id"],
                "cost_type": "subcontract",
            },
            {
                "account_id": seed_accounts["1000"].id,
                "debit": Decimal("0"),
                "credit": Decimal("40.00"),
            },
        ],
        source_type="journal",
    )
    db_session.commit()
    tree = job_cost_tree(db_session, job["id"])
    assert _type(tree, "material") is None
    assert _type(tree, "subcontract")["uncoded"]["figures"]["actual"] == 40.0


def test_a_coded_line_keeps_its_codes_type(
    client, db_session, seed_accounts, job, material_on_5100
):
    from app.services.accounting import create_journal_entry

    code = _ok(
        client.post(
            "/api/cost-codes",
            json={"code": "15-100", "name": "Framing", "cost_type": "labor"},
        )
    )
    create_journal_entry(
        db_session,
        date(2026, 9, 5),
        "Coded line",
        [
            {
                "account_id": seed_accounts["5100"].id,
                "debit": Decimal("60.00"),
                "credit": Decimal("0"),
                "job_id": job["id"],
                "cost_code_id": code["id"],
            },
            {
                "account_id": seed_accounts["1000"].id,
                "debit": Decimal("0"),
                "credit": Decimal("60.00"),
            },
        ],
        source_type="journal",
    )
    db_session.commit()
    tree = job_cost_tree(db_session, job["id"])
    assert _type(tree, "material") is None
    labor = _type(tree, "labor")
    assert labor["figures"]["actual"] == 60.0
    assert [c["id"] for c in labor["codes"]] == [code["id"]]


def test_every_report_agrees_on_the_job_total(
    client, db_session, seed_accounts, feed, job, material_on_5100
):
    _bank_entry(client, db_session, feed, job, seed_accounts["5100"])
    _bank_entry(
        client,
        db_session,
        feed,
        job,
        seed_accounts["6000"],
        amount="-30.00",
        payee="FUEL",
    )
    tree = job_cost_tree(db_session, job["id"])
    by_type = sum(t["figures"]["actual"] for t in tree["types"])
    assert by_type == tree["totals"]["actual"] == 155.0
    rows = {r["job_id"]: r for r in _ok(client.get("/api/jobs/budget-vs-actual"))}
    assert rows[job["id"]]["actual"] == 155.0
