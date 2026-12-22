"""The AI assistant's tax summary reads the dates it is asked for on both
of its figures: the sales tax collected and the expenses by account. The
dates used to reach the invoices only, so the expenses were every bill
ever entered; and a void invoice's tax counted as collected."""

from datetime import date
from decimal import Decimal

from app.models.bills import Bill, BillLine, BillStatus
from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice, InvoiceStatus
from app.services.ai_tools import get_tax_summary


def _bill(db, vendor, account, number, on, amount):
    bill = Bill(
        bill_number=number,
        vendor_id=vendor.id,
        date=on,
        status=BillStatus.UNPAID,
        subtotal=amount,
        total=amount,
        balance_due=amount,
    )
    db.add(bill)
    db.flush()
    db.add(
        BillLine(
            bill_id=bill.id,
            account_id=account.id,
            description="Supplies",
            quantity=Decimal("1"),
            rate=amount,
            amount=amount,
        )
    )


def _invoice(db, customer, number, on, tax, status):
    db.add(
        Invoice(
            invoice_number=number,
            customer_id=customer.id,
            date=on,
            status=status,
            subtotal=Decimal("100.00"),
            tax_amount=tax,
            total=Decimal("100.00") + tax,
            balance_due=Decimal("100.00") + tax,
        )
    )


def test_the_dates_reach_the_expenses_and_a_void_invoice_collects_no_tax(
    db_session, seed_accounts
):
    db = db_session
    vendor = Vendor(name="Sample Supply Co")
    customer = Customer(name="Sample Customer Co")
    db.add_all([vendor, customer])
    db.flush()
    account = seed_accounts["6000"]
    _bill(db, vendor, account, "B-1", date(2026, 3, 10), Decimal("200.00"))
    _bill(db, vendor, account, "B-2", date(2026, 6, 10), Decimal("300.00"))
    _invoice(db, customer, "I-1", date(2026, 3, 5), Decimal("8.00"), InvoiceStatus.SENT)
    _invoice(db, customer, "I-2", date(2026, 3, 6), Decimal("5.00"), InvoiceStatus.VOID)
    _invoice(db, customer, "I-3", date(2026, 6, 5), Decimal("4.00"), InvoiceStatus.PAID)
    db.flush()

    march = get_tax_summary(db, "2026-03-01", "2026-03-31")
    assert march["total_tax_collected"] == 8.0
    assert list(march["expenses_by_account"].values()) == [200.0]

    from_june = get_tax_summary(db, start_date="2026-06-01")
    assert from_june["total_tax_collected"] == 4.0
    assert list(from_june["expenses_by_account"].values()) == [300.0]

    # no dates: everything, as before, less the void invoice's tax
    everything = get_tax_summary(db)
    assert everything["total_tax_collected"] == 12.0
    assert list(everything["expenses_by_account"].values()) == [500.0]
