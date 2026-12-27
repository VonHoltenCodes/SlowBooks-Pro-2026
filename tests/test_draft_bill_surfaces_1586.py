"""A draft bill posts nothing (#1586): no screen that adds up what is owed,
billed or spent counts it, nothing pays or credits it, and saving it (the
one way a draft becomes an open bill) makes each of those figures move.

No route, import or tool of SlowBooks Pro makes a draft bill; one exists
only as a row written outside them (an older file, data carried over). The
row is written directly here for that reason."""

from datetime import date
from decimal import Decimal

import pytest

from app.models.bills import Bill, BillLine, BillStatus
from app.models.contacts import Customer, Vendor
from app.models.items import Item, ItemType
from app.models.jobs import Job
from app.models.purchase_orders import POStatus, PurchaseOrder, PurchaseOrderLine

ON = date(2026, 6, 15)
AS_OF = date(2026, 6, 30)
NUMBER = "DR-100"


@pytest.fixture
def books(db_session, seed_accounts):
    """A Sub with a commitment on a job, and a 400.00 draft bill against it."""
    exp = seed_accounts["6000"]
    cust = Customer(name="Sample Owner Co")
    vendor = Vendor(
        name="Sample Framing Sub",
        vendor_type="sub",
        default_expense_account_id=exp.id,
    )
    item = Item(
        name="Sample Lumber",
        item_type=ItemType.SERVICE,
        is_active=True,
        expense_account_id=exp.id,
    )
    db_session.add_all([cust, vendor, item])
    db_session.flush()
    job = Job(customer_id=cust.id, name="Sample Job", is_active=True)
    db_session.add(job)
    db_session.flush()
    po = PurchaseOrder(
        po_number="PO-100",
        vendor_id=vendor.id,
        job_id=job.id,
        date=date(2026, 6, 1),
        status=POStatus.SENT,
        subtotal=Decimal("1000.00"),
        total=Decimal("1000.00"),
    )
    db_session.add(po)
    db_session.flush()
    po_line = PurchaseOrderLine(
        purchase_order_id=po.id,
        description="Framing",
        quantity=Decimal("1"),
        rate=Decimal("1000.00"),
        amount=Decimal("1000.00"),
        job_id=job.id,
        line_order=0,
    )
    db_session.add(po_line)
    db_session.flush()
    draft = Bill(
        bill_number=NUMBER,
        vendor_id=vendor.id,
        job_id=job.id,
        po_id=po.id,
        date=ON,
        due_date=date(2026, 7, 15),
        status=BillStatus.DRAFT,
        exchange_rate=Decimal("1"),
        subtotal=Decimal("400.00"),
        total=Decimal("400.00"),
        balance_due=Decimal("400.00"),
        lien_waiver_status="pending",
    )
    db_session.add(draft)
    db_session.flush()
    db_session.add(
        BillLine(
            bill_id=draft.id,
            item_id=item.id,
            description="Framing, first draw",
            quantity=Decimal("1"),
            rate=Decimal("400.00"),
            amount=Decimal("400.00"),
            account_id=exp.id,
            job_id=job.id,
            is_billable=True,
            purchase_order_line_id=po_line.id,
            line_order=0,
        )
    )
    db_session.commit()
    return {
        "vendor": vendor.id,
        "job": job.id,
        "po": po.id,
        "po_line": po_line.id,
        "item": item.id,
        "bill": draft.id,
        "exp": exp.id,
        "bank": seed_accounts["1000"].id,
    }


def _post(client, b):
    """Save the draft from the Bills form: the way it becomes an open bill."""
    r = client.put(
        f"/api/bills/{b['bill']}",
        json={
            "lines": [
                {
                    "item_id": b["item"],
                    "description": "Framing, first draw",
                    "quantity": 1,
                    "rate": 400.00,
                    "account_id": b["exp"],
                    "job_id": b["job"],
                    "is_billable": True,
                    "purchase_order_line_id": b["po_line"],
                    "line_order": 0,
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "unpaid"


# ── each surface, read as one figure ───────────────────────────────────────


def _vendor_balance(db, client, b):
    from app.services.contact_balances import vendor_balances

    return vendor_balances(db, [b["vendor"]]).get(b["vendor"], Decimal("0"))


def _enter_bill_owed(db, client, b):
    return Decimal(client.get(f"/api/vendors/{b['vendor']}/summary").json()["balance"])


def _ap_aging(db, client, b):
    r = client.get(f"/api/reports/ap-aging?as_of_date={AS_OF}")
    return r.json()["totals"]["total"]


def _job_cost_by_vendor(db, client, b):
    from app.services.job_reports import job_cost_by_vendor

    rep = job_cost_by_vendor(db, end_date=AS_OF, job_id=b["job"])
    return repr(rep["totals"])


def _commitment_status(db, client, b):
    from app.services.job_reports import commitment_status

    return repr(commitment_status(db, as_of=AS_OF, job_id=b["job"])["totals"])


def _commitment_lines(db, client, b):
    from app.services.job_costing import commitment_lines

    return [(r["billed"], r["remaining"]) for r in commitment_lines(db, [b["job"]])]


def _po_line_billed(db, client, b):
    db.expire_all()
    return db.get(PurchaseOrderLine, b["po_line"]).billed_amount


def _buyout(db, client, b):
    from app.services.buyout import job_buyout

    db.expire_all()
    return repr(job_buyout(db, db.get(Job, b["job"]), as_of=AS_OF)["rows"])


def _purchases_by_item(db, client, b):
    from app.routes.reports.items import _purchases_by_item

    return repr(_purchases_by_item(db, date(2026, 6, 1), AS_OF))


def _lien_waiver_warnings(db, client, b):
    from app.routes.pay_applications import _sub_waivers

    return _sub_waivers(db, b["job"], AS_OF)["missing"]


def _iif_export(db, client, b):
    from app.services.iif_export import export_bills

    return NUMBER in export_bills(db)


def _costs_to_bill(db, client, b):
    from app.services.job_cost_billing import cost_rows

    return len(cost_rows(db, job_ids=[b["job"]]))


def _assistant_unpaid_bills(db, client, b):
    from app.services.ai_actions import _run_unpaid_bills

    return _run_unpaid_bills(db, None, None)["count"]


def _assistant_tax_summary(db, client, b):
    from app.services.ai_tools import get_tax_summary

    return repr(get_tax_summary(db)["expenses_by_account"])


SURFACES = [
    _vendor_balance,
    _enter_bill_owed,
    _ap_aging,
    _job_cost_by_vendor,
    _commitment_status,
    _commitment_lines,
    _po_line_billed,
    _buyout,
    _purchases_by_item,
    _lien_waiver_warnings,
    _iif_export,
    _costs_to_bill,
    _assistant_unpaid_bills,
    _assistant_tax_summary,
]


def _without_the_draft(db, b, read, client):
    """The figure with the draft row set aside (as a void bill, which every
    one of these leaves out) for the moment."""
    bill = db.get(Bill, b["bill"])
    bill.status = BillStatus.VOID
    db.commit()
    try:
        return read(db, client, b)
    finally:
        bill = db.get(Bill, b["bill"])
        bill.status = BillStatus.DRAFT
        db.commit()


@pytest.mark.parametrize("read", SURFACES, ids=lambda f: f.__name__.lstrip("_"))
def test_a_draft_moves_nothing_and_posting_it_moves_each_figure(
    client, db_session, books, read
):
    with_draft = read(db_session, client, books)
    # the same figure with no such bill at all: the draft adds nothing
    assert with_draft == _without_the_draft(db_session, books, read, client)
    _post(client, books)
    db_session.expire_all()
    assert read(db_session, client, books) != with_draft


def test_cash_basis_counts_the_bill_once_it_is_posted_and_paid(
    client, db_session, books
):
    def expenses():
        r = client.get(
            "/api/reports/profit-loss?start_date=2026-06-01"
            f"&end_date={AS_OF}&basis=cash"
        )
        assert r.status_code == 200, r.text
        return r.json()["total_expenses"]

    before = expenses()
    _post(client, books)
    assert expenses() == before  # posted, not paid: nothing on a cash basis yet
    r = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": books["vendor"],
            "date": "2026-06-20",
            "amount": 400.00,
            "pay_from_account_id": books["bank"],
            "allocations": [{"bill_id": books["bill"], "amount": 400.00}],
            "coi_override": True,
        },
    )
    assert r.status_code == 201, r.text
    assert expenses() != before


# ── nothing pays or credits a draft, and nothing offers one ────────────────

REFUSAL = (
    f"Bill {NUMBER} is a draft: it is not posted, so it cannot be paid or "
    "credited yet."
)


def test_paying_or_crediting_a_draft_is_refused_in_one_sentence(
    client, db_session, books
):
    pay = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": books["vendor"],
            "date": "2026-06-20",
            "amount": 400.00,
            "pay_from_account_id": books["bank"],
            "allocations": [{"bill_id": books["bill"], "amount": 400.00}],
            "coi_override": True,
        },
    )
    assert pay.status_code == 409, pay.text
    assert pay.json()["detail"] == REFUSAL

    vc = client.post(
        "/api/vendor-credits",
        json={
            "vendor_id": books["vendor"],
            "date": "2026-06-20",
            "lines": [
                {
                    "description": "Returned studs",
                    "quantity": 1,
                    "rate": 100.00,
                    "account_id": books["exp"],
                }
            ],
        },
    )
    assert vc.status_code == 201, vc.text
    apply = client.post(
        f"/api/vendor-credits/{vc.json()['id']}/apply",
        json={"bill_id": books["bill"], "amount": 100.00},
    )
    assert apply.status_code == 409, apply.text
    assert apply.json()["detail"] == REFUSAL

    # nothing moved
    db_session.expire_all()
    bill = db_session.get(Bill, books["bill"])
    assert bill.status == BillStatus.DRAFT
    assert bill.balance_due == Decimal("400.00")


def test_billing_a_drafts_cost_to_the_customer_is_refused(client, db_session, books):
    from fastapi import HTTPException

    from app.services.job_cost_billing import _locked_cost

    line = db_session.query(BillLine).filter(BillLine.bill_id == books["bill"]).one()

    class Link:
        bill_line_id = line.id

    with pytest.raises(HTTPException) as refused:
        _locked_cost(db_session, Link())
    assert refused.value.status_code == 409
    assert "draft bill" in refused.value.detail


def test_pay_bills_and_apply_credit_never_offer_a_draft(client, books):
    # Pay Bills, Apply Credit and the bank feed's match list read open bills
    offered = client.get(f"/api/bills?vendor_id={books['vendor']}&open_only=true")
    assert offered.status_code == 200
    assert books["bill"] not in {b["id"] for b in offered.json()}
    _post(client, books)
    offered = client.get(f"/api/bills?vendor_id={books['vendor']}&open_only=true")
    assert books["bill"] in {b["id"] for b in offered.json()}


def test_the_bills_list_and_enter_bills_recent_bills_still_show_a_draft(client, books):
    listed = client.get("/api/bills").json()
    assert [b["status"] for b in listed if b["id"] == books["bill"]] == ["draft"]
    drafts = client.get("/api/bills?status=draft").json()
    assert [b["id"] for b in drafts] == [books["bill"]]

    summary = client.get(f"/api/vendors/{books['vendor']}/summary").json()
    assert [(b["bill_number"], b["status"]) for b in summary["bills"]] == [
        (NUMBER, "draft")
    ]
    assert Decimal(summary["balance"]) == 0
