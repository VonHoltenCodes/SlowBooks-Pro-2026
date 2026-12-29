"""A customer's account in date order (#1391): every invoice, sales receipt,
payment, credit memo, refund and returned check, with the balance after
each, so the row where an account went wrong can be found and opened.

The rows are the customer statement's own (statement_activity), so the page
and the statement cannot disagree: a parent's carries the documents of the
sub-customers billed with it, voided documents are left out, a journal line on
Accounts Receivable that names the customer is a row (#897), and amounts are
in home currency. One thing differs from the statement: a document dated
ahead is here too. The balance the customer page shows counts them, and the
last row's balance is that balance (#1843).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.contacts import Customer
from app.services.accounting import _q


def account_history(db: Session, customer: Customer) -> dict:
    # the report's module imports the services, not the other way round
    from app.routes.reports.receivables import statement_activity

    rows = []
    running = Decimal(0)
    for line in statement_activity(db, customer, date.max)["lines"]:
        running = _q(running + line["amount"])
        rows.append(
            {
                "kind": line["kind"],
                "document_id": line["document_id"],
                "date": line["date"].isoformat(),
                "type": line["type"],
                "number": line["number"],
                # a journal entry in its own words: this page is the
                # bookkeeper's, the statement is the customer's
                "description": line.get("memo", line["description"]),
                "amount": float(_q(line["amount"])),
                "balance": float(running),
            }
        )
    return {
        "customer_id": customer.id,
        "customer_name": customer.name,
        "rows": rows,
        "ending_balance": float(running),
        # the same figure under the name the first release gave it; Books
        # Check holds it to the customer's balance
        "open_balance": float(running),
    }
