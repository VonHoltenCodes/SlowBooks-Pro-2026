"""Books an older build wrote, for a test (their stored figures can be off),
and a document with something paid on it."""

from contextlib import contextmanager

from app import db_definitions, db_triggers


@contextmanager
def triggers_off(session):
    """Inside the block the database keeps no stored figure (#1843): what the
    test writes to `amount_paid`, `balance_due` and the rest stands. The
    triggers are back after it, and act on the rows touched from then on."""
    session.flush()
    connection = session.connection()
    for kind, name in db_triggers.statements("sqlite"):
        connection.exec_driver_sql(f"DROP {kind} {name}")
    yield
    session.flush()
    db_definitions.install(session.connection())


def paid(session, document, amount):
    """An invoice or a bill with this much paid on it: a payment row and its
    allocation, and no entry. What it says it is paid follows from them."""
    from app.models.bills import Bill, BillPayment, BillPaymentAllocation
    from app.models.payments import Payment, PaymentAllocation
    from app.services.stored_figures import settled

    session.add(document)
    session.flush()
    bill = isinstance(document, Bill)
    header, part = (
        (BillPayment, BillPaymentAllocation) if bill else (Payment, PaymentAllocation)
    )
    who = (
        {"vendor_id": document.vendor_id}
        if bill
        else {"customer_id": document.customer_id}
    )
    payment = header(date=document.date, amount=amount, **who)
    session.add(payment)
    session.flush()
    key = {"bill_payment_id" if bill else "payment_id": payment.id}
    key["bill_id" if bill else "invoice_id"] = document.id
    session.add(part(amount=amount, **key))
    settled(session, document)
    return document
