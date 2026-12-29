"""An empty tax rate reads as no tax (#1366).

Every kind of document keeps its rate in a Numeric(7, 6) column with a
default of 0. The column was nullable, and the app's own forms, importers
and API always write a number, but a row written straight into the database
could leave it NULL, and the response schemas needed a number: one such bill
made the whole Bills list a 500. An empty rate now reads as 0 everywhere the
app reads one, so one such row cannot break a list, a document window, a
print, a report, an export, an edit or a posting. The document's subtotal,
tax, total and balance columns are nullable the same way, and an empty one
reads as 0 on the list and in the document window.

2.33.0 makes the column NOT NULL (7e2a47052486, tested in
test_tax_rate_not_null_1366.py). The reading side stays: these tests put the
column back the way a database whose migrations have not run has it, then
leave the rate empty.
"""

from decimal import Decimal

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Numeric, text

from app.models.contacts import Vendor
from app.services import pdf_service

DAY = "2026-09-10"
PERIOD = "start_date=2026-09-01&end_date=2026-09-30"
LINE = {"description": "Catering, 40 guests", "quantity": 1, "rate": 1000}
NYC = 8.875 / 100


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _money(value):
    return Decimal(str(value))


def _nullable_as_before_the_migration(db_session, table):
    """The table's tax_rate as a database whose migrations have not run
    has it: nullable, no server default. Rolled back with the test."""
    conn = db_session.connection()
    info = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    if not next(c for c in info if c[1] == "tax_rate")[3]:
        return
    # the views that read the table are set aside while it is rebuilt, as a
    # migration walk sets them aside (#1843, migrations/env.py)
    from app import db_definitions

    db_definitions.drop(conn)
    ops = Operations(MigrationContext.configure(conn))
    with ops.batch_alter_table(table) as batch:
        batch.alter_column(
            "tax_rate",
            existing_type=Numeric(7, 6),
            nullable=True,
            server_default=None,
        )
    db_definitions.install_if_whole(conn)


def _empty_rate(db_session, table, doc_id):
    """Clear the document's rate the way a hand-written SQL insert leaves
    it: NULL, below the ORM."""
    _nullable_as_before_the_migration(db_session, table)
    db_session.execute(
        text(f"UPDATE {table} SET tax_rate = NULL WHERE id = :id"), {"id": doc_id}
    )
    db_session.commit()
    db_session.expire_all()
    left = db_session.execute(
        text(f"SELECT tax_rate FROM {table} WHERE id = :id"), {"id": doc_id}
    ).scalar()
    assert left is None


def _vendor(db_session, seed_accounts):
    v = Vendor(
        name="Cascade Flour Mill",
        is_active=True,
        default_expense_account_id=seed_accounts["5000"].id,
    )
    db_session.add(v)
    db_session.commit()
    return v.id


def _printed(client, monkeypatch, path):
    """The document's PDF (as the HTML it is made from) and its print
    preview."""
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())
    pdf = client.get(f"{path}/pdf")
    preview = client.get(f"{path}/print-preview")
    assert pdf.status_code == 200, pdf.text
    assert preview.status_code == 200, preview.text
    return pdf.text + preview.text


def _listed_and_opened(client, base, doc_id):
    listed = _ok(client.get(base))
    rows = listed if isinstance(listed, list) else listed["items"]
    row = next(r for r in rows if r["id"] == doc_id)
    opened = _ok(client.get(f"{base}/{doc_id}"))
    return row, opened


def _reads_as_zero(value):
    assert value is not None
    assert Decimal(str(value)) == 0


def _stored_as_zero(db_session, table, doc_id):
    """A document made from one with an empty rate is stored at 0: the
    empty rate does not spread to the copy."""
    db_session.expire_all()
    stored = db_session.execute(
        text(f"SELECT tax_rate FROM {table} WHERE id = :id"), {"id": doc_id}
    ).scalar()
    assert stored is not None and Decimal(str(stored)) == 0


def test_an_invoice_with_an_empty_rate(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    inv = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "tax_rate": 0,
                "lines": [LINE],
            },
        )
    )
    _empty_rate(db_session, "invoices", inv["id"])

    row, opened = _listed_and_opened(client, "/api/invoices", inv["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])
    _printed(client, monkeypatch, f"/api/invoices/{inv['id']}")

    # Saved again with its lines, it is worked out at no tax.
    again = _ok(client.put(f"/api/invoices/{inv['id']}", json={"lines": [LINE]}))
    _reads_as_zero(again["tax_rate"])
    assert _money(again["tax_amount"]) == 0
    assert _money(again["total"]) == Decimal("1000.00")

    # A duplicate and a void read it too.
    _empty_rate(db_session, "invoices", inv["id"])
    dup = _ok(client.post(f"/api/invoices/{inv['id']}/duplicate"))
    _reads_as_zero(dup["tax_rate"])
    _stored_as_zero(db_session, "invoices", dup["id"])
    assert _money(dup["total"]) == Decimal("1000.00")
    _ok(client.post(f"/api/invoices/{inv['id']}/void"))


def test_an_estimate_with_an_empty_rate(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    est = _ok(
        client.post(
            "/api/estimates",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "tax_rate": 0,
                "lines": [LINE],
            },
        )
    )
    path = f"/api/estimates/{est['id']}"
    _empty_rate(db_session, "estimates", est["id"])

    row, opened = _listed_and_opened(client, "/api/estimates", est["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])
    _printed(client, monkeypatch, path)

    again = _ok(client.put(path, json={"lines": [LINE]}))
    _reads_as_zero(again["tax_rate"])
    assert _money(again["total"]) == Decimal("1000.00")

    # A memo-only edit re-totals the stored lines at the stored rate.
    _empty_rate(db_session, "estimates", est["id"])
    _ok(client.put(path, json={"notes": "Delivered by noon"}))

    _empty_rate(db_session, "estimates", est["id"])
    inv = _ok(client.post(f"{path}/convert"))
    _reads_as_zero(inv["tax_rate"])
    _stored_as_zero(db_session, "invoices", inv["id"])
    assert _money(inv["total"]) == Decimal("1000.00")


def test_a_purchase_order_with_an_empty_rate(
    client, db_session, seed_accounts, monkeypatch
):
    vid = _vendor(db_session, seed_accounts)
    po = _ok(
        client.post(
            "/api/purchase-orders",
            json={"vendor_id": vid, "date": DAY, "tax_rate": 0, "lines": [LINE]},
        )
    )
    path = f"/api/purchase-orders/{po['id']}"
    _empty_rate(db_session, "purchase_orders", po["id"])

    row, opened = _listed_and_opened(client, "/api/purchase-orders", po["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])
    _printed(client, monkeypatch, path)

    again = _ok(client.put(path, json={"lines": [LINE]}))
    _reads_as_zero(again["tax_rate"])
    assert _money(again["total"]) == Decimal("1000.00")

    _empty_rate(db_session, "purchase_orders", po["id"])
    made = _ok(client.post(f"{path}/convert-to-bill"))
    bill = _ok(client.get(f"/api/bills/{made.get('bill_id') or made['id']}"))
    _reads_as_zero(bill["tax_rate"])
    _stored_as_zero(db_session, "bills", bill["id"])
    assert _money(bill["total"]) == Decimal("1000.00")


def test_a_recurring_template_with_an_empty_rate(
    client, db_session, seed_accounts, seed_customer
):
    rec = _ok(
        client.post(
            "/api/recurring",
            json={
                "customer_id": seed_customer.id,
                "frequency": "monthly",
                "start_date": DAY,
                "tax_rate": 0,
                "lines": [LINE],
            },
        )
    )
    _empty_rate(db_session, "recurring_invoices", rec["id"])

    row, opened = _listed_and_opened(client, "/api/recurring", rec["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])

    again = _ok(client.put(f"/api/recurring/{rec['id']}", json={"lines": [LINE]}))
    _reads_as_zero(again["tax_rate"])

    _empty_rate(db_session, "recurring_invoices", rec["id"])
    run = _ok(client.post("/api/recurring/generate?as_of=2026-09-26"))
    made = _ok(client.get(f"/api/invoices/{run['invoice_ids'][0]}"))
    _reads_as_zero(made["tax_rate"])
    _stored_as_zero(db_session, "invoices", made["id"])
    assert _money(made["total"]) == Decimal("1000.00")


def test_a_bill_with_an_empty_rate(client, db_session, seed_accounts, monkeypatch):
    vid = _vendor(db_session, seed_accounts)
    bill = _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": vid,
                "bill_number": "CF-1001",
                "date": DAY,
                "tax_rate": 0,
                "lines": [LINE],
            },
        )
    )
    path = f"/api/bills/{bill['id']}"
    _empty_rate(db_session, "bills", bill["id"])

    # The Bills list was a 500 for every bill on it.
    row, opened = _listed_and_opened(client, "/api/bills", bill["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])
    _printed(client, monkeypatch, path)

    again = _ok(client.put(path, json={"lines": [LINE]}))
    _reads_as_zero(again["tax_rate"])
    assert _money(again["total"]) == Decimal("1000.00")

    _empty_rate(db_session, "bills", bill["id"])
    _ok(
        client.post(
            "/api/bill-payments",
            json={
                "vendor_id": vid,
                "date": DAY,
                "amount": 400,
                "allocations": [{"bill_id": bill["id"], "amount": 400}],
            },
        )
    )
    paid = _ok(client.get(path))
    _reads_as_zero(paid["tax_rate"])
    assert _money(paid["balance_due"]) == Decimal("600.00")


def test_a_credit_memo_with_an_empty_rate(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    body = {
        "customer_id": seed_customer.id,
        "date": DAY,
        "tax_rate": 0,
        "lines": [LINE],
    }
    cm = _ok(client.post("/api/credit-memos", json=body))
    path = f"/api/credit-memos/{cm['id']}"
    _empty_rate(db_session, "credit_memos", cm["id"])

    row, opened = _listed_and_opened(client, "/api/credit-memos", cm["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])
    _printed(client, monkeypatch, path)

    # A credit memo made from an invoice whose rate is empty takes the
    # company's Default Tax Rate, as it did before an empty rate read as
    # 0: the invoice charged tax, so the credit gives tax back.
    _ok(client.put("/api/settings", json={"default_tax_rate": "7.5"}))
    inv = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "tax_rate": 0.075,
                "lines": [LINE],
            },
        )
    )
    assert _money(inv["tax_amount"]) == Decimal("75.00")
    _empty_rate(db_session, "invoices", inv["id"])
    from_inv = _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "original_invoice_id": inv["id"],
                "lines": [LINE],
            },
        )
    )
    assert _money(from_inv["tax_rate"]) == Decimal("0.075")
    assert _money(from_inv["tax_amount"]) == Decimal("75.00")
    assert _money(from_inv["total"]) == Decimal("1075.00")

    # A stated 0 rate on the invoice is still no tax on the credit.
    db_session.execute(
        text("UPDATE invoices SET tax_rate = 0 WHERE id = :id"), {"id": inv["id"]}
    )
    db_session.commit()
    db_session.expire_all()
    from_zero = _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "original_invoice_id": inv["id"],
                "lines": [LINE],
            },
        )
    )
    _reads_as_zero(from_zero["tax_rate"])
    assert _money(from_zero["total"]) == Decimal("1000.00")

    replaced = _ok(client.post(f"{path}/replace", json=body))
    _reads_as_zero(replaced["tax_rate"])
    _empty_rate(db_session, "credit_memos", replaced["id"])
    _ok(client.post(f"/api/credit-memos/{replaced['id']}/void"))


def test_a_vendor_credit_with_an_empty_rate(client, db_session, seed_accounts):
    vid = _vendor(db_session, seed_accounts)
    body = {"vendor_id": vid, "date": DAY, "tax_rate": 0, "lines": [LINE]}
    vc = _ok(client.post("/api/vendor-credits", json=body))
    _empty_rate(db_session, "vendor_credits", vc["id"])

    row, opened = _listed_and_opened(client, "/api/vendor-credits", vc["id"])
    _reads_as_zero(row["tax_rate"])
    _reads_as_zero(opened["tax_rate"])

    replaced = _ok(client.post(f"/api/vendor-credits/{vc['id']}/replace", json=body))
    _reads_as_zero(replaced["tax_rate"])
    _empty_rate(db_session, "vendor_credits", replaced["id"])
    _ok(client.post(f"/api/vendor-credits/{replaced['id']}/void"))


@pytest.mark.parametrize(
    "path",
    [
        f"/api/reports/sales-tax?{PERIOD}",
        f"/api/reports/sales-tax/csv?{PERIOD}",
        f"/api/reports/sales-tax/pdf?{PERIOD}",
    ],
)
def test_the_sales_tax_report_reads_an_empty_rate_as_no_tax(
    client, db_session, seed_accounts, seed_customer, monkeypatch, path
):
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())
    inv = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "tax_rate": 0,
                "lines": [LINE],
            },
        )
    )
    _empty_rate(db_session, "invoices", inv["id"])
    assert client.get(path).status_code == 200


# The other numbers on a document the list and the document window carry:
# nullable with a default of 0 like the rate, and the same 500 when one was
# left NULL by hand.
_SIBLINGS = {
    "invoices": ["subtotal", "tax_amount", "total", "amount_paid", "balance_due"],
    "estimates": ["subtotal", "tax_amount", "total"],
    "purchase_orders": ["subtotal", "tax_amount", "total"],
    "recurring_invoices": ["invoices_created"],
    "bills": ["subtotal", "tax_amount", "total", "amount_paid", "balance_due"],
    "credit_memos": [
        "subtotal",
        "tax_amount",
        "total",
        "amount_applied",
        "balance_remaining",
    ],
    "vendor_credits": [
        "subtotal",
        "tax_amount",
        "total",
        "amount_applied",
        "balance_remaining",
    ],
}
_BASE = {
    "invoices": "/api/invoices",
    "estimates": "/api/estimates",
    "purchase_orders": "/api/purchase-orders",
    "recurring_invoices": "/api/recurring",
    "bills": "/api/bills",
    "credit_memos": "/api/credit-memos",
    "vendor_credits": "/api/vendor-credits",
}


@pytest.mark.parametrize(
    "table,column", [(t, c) for t, cols in _SIBLINGS.items() for c in cols]
)
def test_an_empty_total_or_balance_reads_as_zero(
    client, db_session, seed_accounts, seed_customer, table, column
):
    vid = _vendor(db_session, seed_accounts)
    sale = {"customer_id": seed_customer.id, "date": DAY, "lines": [LINE]}
    purchase = {"vendor_id": vid, "date": DAY, "lines": [LINE]}
    body = {
        "invoices": sale,
        "estimates": sale,
        "credit_memos": sale,
        "purchase_orders": purchase,
        "bills": dict(purchase, bill_number="CF-1002"),
        "vendor_credits": purchase,
        "recurring_invoices": {
            "customer_id": seed_customer.id,
            "frequency": "monthly",
            "start_date": DAY,
            "lines": [LINE],
        },
    }[table]
    doc = _ok(client.post(_BASE[table], json=dict(body, tax_rate=0)))
    # as an older version's books have it: with the triggers in place the
    # database would put a stored balance straight back (#1843)
    from tests.older_books import triggers_off

    with triggers_off(db_session):
        db_session.execute(
            text(f"UPDATE {table} SET {column} = NULL WHERE id = :id"),
            {"id": doc["id"]},
        )
    db_session.commit()

    row, opened = _listed_and_opened(client, _BASE[table], doc["id"])
    _reads_as_zero(row[column])
    _reads_as_zero(opened[column])
