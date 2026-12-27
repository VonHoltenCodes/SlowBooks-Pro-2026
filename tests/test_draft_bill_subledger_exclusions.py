"""Draft AP bills stay out of subledgers, buyout, item reports, and settlement."""

from datetime import date
from decimal import Decimal

from app.models.bills import Bill, BillLine, BillStatus
from app.models.contacts import Customer, Vendor
from app.models.jobs import Job
from app.models.purchase_orders import POStatus, PurchaseOrder, PurchaseOrderLine
from app.routes.pay_applications import _sub_waivers
from app.routes.purchase_orders import commitment_pay_app
from app.services.buyout import _billed_as_of
from app.services.contact_balances import vendor_balances


def test_draft_bills_excluded_from_subledgers_and_blocked_from_settlement(
    client, db_session, seed_accounts
):
    exp_acct = seed_accounts["6000"]
    bank_acct = seed_accounts["1000"]

    cust = Customer(name="Northbound Owners")
    vendor = Vendor(name="Valley Aggregate", default_expense_account_id=exp_acct.id)
    db_session.add_all([cust, vendor])
    db_session.flush()

    job = Job(customer_id=cust.id, name="Access Road", is_active=True)
    db_session.add(job)
    db_session.flush()

    po = PurchaseOrder(
        po_number="PO-DRAFT-1",
        vendor_id=vendor.id,
        job_id=job.id,
        date=date(2026, 6, 1),
        status=POStatus.SENT,
        subtotal=Decimal("2000.00"),
        total=Decimal("2000.00"),
    )
    db_session.add(po)
    db_session.flush()
    po_line = PurchaseOrderLine(
        purchase_order_id=po.id,
        description="Aggregate base",
        quantity=Decimal("1"),
        rate=Decimal("2000.00"),
        amount=Decimal("2000.00"),
        line_order=0,
    )
    db_session.add(po_line)
    db_session.flush()

    draft_bill = Bill(
        bill_number="DRAFT-BILL-1",
        vendor_id=vendor.id,
        job_id=job.id,
        po_id=po.id,
        date=date(2026, 6, 15),
        due_date=date(2026, 7, 15),
        status=BillStatus.DRAFT,
        subtotal=Decimal("500.00"),
        total=Decimal("500.00"),
        balance_due=Decimal("500.00"),
        retainage_held=Decimal("50.00"),
        lien_waiver_status="pending",
    )
    db_session.add(draft_bill)
    db_session.flush()
    db_session.add(
        BillLine(
            bill_id=draft_bill.id,
            description="Draft charge",
            quantity=Decimal("1"),
            rate=Decimal("500.00"),
            amount=Decimal("500.00"),
            account_id=exp_acct.id,
            job_id=job.id,
            purchase_order_line_id=po_line.id,
            line_order=0,
        )
    )
    db_session.commit()

    # Subledger balances, commitment buyout, pay app & lien warnings exclude DRAFT
    assert vendor_balances(db_session, [vendor.id]).get(vendor.id, Decimal("0")) == 0
    assert _billed_as_of(db_session, po, date(2026, 6, 30)) == Decimal("0.00")
    po_app = commitment_pay_app(po.id, db_session)
    assert po_app["retainage_held_to_date"] == 0.0
    assert po_app["bills"] == []
    assert _sub_waivers(db_session, job.id, date(2026, 6, 30)) == {
        "bills": [],
        "missing": 0,
    }

    # Paying or crediting a DRAFT bill is refused
    r_pay = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor.id,
            "date": "2026-06-20",
            "amount": 500.00,
            "pay_from_account_id": bank_acct.id,
            "allocations": [{"bill_id": draft_bill.id, "amount": 500.00}],
        },
    )
    assert r_pay.status_code == 409, r_pay.text

    vc = client.post(
        "/api/vendor-credits",
        json={
            "vendor_id": vendor.id,
            "date": "2026-06-20",
            "lines": [
                {
                    "description": "Returned gravel",
                    "quantity": 1,
                    "rate": 100.00,
                    "account_id": exp_acct.id,
                    "line_order": 0,
                }
            ],
        },
    )
    assert vc.status_code == 201, vc.text
    r_apply = client.post(
        f"/api/vendor-credits/{vc.json()['id']}/apply",
        json={"bill_id": draft_bill.id, "amount": 100.00},
    )
    assert r_apply.status_code == 409, r_apply.text
