"""A customer's account in date order (#1391): every invoice, sales receipt,
payment, credit memo, refund and returned check, with the balance after
each, so the row where an account went wrong can be found and opened.

The rows are the customer statement's own (statement_activity), so the page
and the statement cannot disagree: a parent's carries the documents of the
sub-customers billed with it, voided documents are left out, and amounts are
in home currency. Two things differ from the statement. A document dated
ahead is here too, and so is a journal line on Accounts Receivable that names
the customer (#897): the balance the customer page shows counts both.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.contacts import Customer
from app.services.accounting import _q
from app.services.control_journal_lines import receivable_lines
from app.services.sub_customers import billed_balance, billed_subs


def account_history(db: Session, customer: Customer) -> dict:
    # the report's module imports the services, not the other way round
    from app.routes.reports.receivables import statement_activity

    rows = [
        {
            key: line[key]
            for key in (
                "kind",
                "document_id",
                "date",
                "type",
                "number",
                "description",
                "amount",
            )
        }
        for line in statement_activity(db, customer, date.max)["lines"]
    ]
    subs = {s.id: s.name for s in billed_subs(db, customer.id)}
    for line in receivable_lines(db, named_only=True):
        if line.party_id != customer.id and line.party_id not in subs:
            continue
        txn = line.transaction
        said = [subs.get(line.party_id), txn.description]
        rows.append(
            {
                "kind": "journal",
                "document_id": txn.id,
                "date": txn.date,
                "type": "Journal Entry",
                "number": txn.reference or "",
                "description": " · ".join(part for part in said if part),
                "amount": line.amount,
            }
        )
    # the sort is stable: the statement's order within a day is kept
    rows.sort(key=lambda r: r["date"])
    running = Decimal(0)
    for row in rows:
        running = _q(running + row["amount"])
        row["date"] = row["date"].isoformat()
        row["amount"] = float(_q(row["amount"]))
        row["balance"] = float(running)
    return {
        "customer_id": customer.id,
        "customer_name": customer.name,
        "rows": rows,
        "ending_balance": float(running),
        "open_balance": float(_q(billed_balance(db, customer.id))),
    }
