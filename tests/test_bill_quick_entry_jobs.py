"""Bill Quick Entry Job and Cost Code support."""

from pathlib import Path

from app.models.bills import Bill
from app.models.contacts import Customer
from app.models.cost_codes import CostCode
from app.models.jobs import Job
from app.models.transactions import TransactionLine

ROOT = Path(__file__).resolve().parents[1]
BQE = (ROOT / "app/static/js/bill_quick_entry.js").read_text(encoding="utf-8")


def test_bill_quick_entry_exposes_job_and_cost_code_selectors():
    assert "API.get('/jobs')" in BQE
    assert "CostCodes.headHtml()" in BQE
    assert "CostCodes.cellHtml('line-cost-code', null)" in BQE
    assert "CostCodes.fromRow(row, 'line-cost-code')" in BQE
    assert "T('Job')" in BQE
    assert 'select class="line-job"' in BQE


def test_quick_entry_bill_carries_job_and_cost_code_to_ledger(
    client, db_session, seed_accounts
):
    vendor = client.post("/api/vendors", json={"name": "Gravel Hauler"}).json()
    cust = Customer(name="Oakridge Development")
    db_session.add(cust)
    db_session.flush()
    job = Job(customer_id=cust.id, name="Oakridge Site", is_active=True)
    cc = CostCode(code="02-3100", name="Earthwork", cost_type="material")
    db_session.add_all([job, cc])
    db_session.commit()

    r = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor["id"],
            "bill_number": "BQE-JOB-1",
            "date": "2026-10-05",
            "terms": "Net 30",
            "job_id": job.id,
            "lines": [
                {
                    "item_id": None,
                    "account_id": seed_accounts["6000"].id,
                    "job_id": job.id,
                    "cost_code_id": cc.id,
                    "description": "Stone base",
                    "class_id": None,
                    "amount": 650.0,
                    "line_order": 0,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["lines"][0]["job_id"] == job.id
    assert body["lines"][0]["cost_code_id"] == cc.id
    bill = db_session.get(Bill, body["id"])
    assert bill is not None and bill.transaction_id is not None

    tx_lines = (
        db_session.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == bill.transaction_id,
            TransactionLine.account_id == seed_accounts["6000"].id,
            TransactionLine.job_id == job.id,
        )
        .all()
    )
    assert len(tx_lines) == 1
    assert tx_lines[0].cost_code_id == cc.id
