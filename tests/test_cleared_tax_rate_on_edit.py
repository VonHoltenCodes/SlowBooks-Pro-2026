"""An edit that clears a document's tax rate takes the tax off the total.

Since #1366 an edit that sends ``tax_rate: null`` stores the rate as 0
(``empty_tax_rate_is_zero``). The invoice and purchase order edits still
worked the totals out from the sent field, which was null, so they fell back
to the rate stored before the edit: the document read 0% with the old tax
and total, and a posted invoice's journal kept the old tax. A null now goes
through exactly what an explicit 0 does on the same route: the same totals,
the same re-posting, the same refusals.

A bill's edit keeps its rate on a null, as it always has; that is pinned
here as consistent (the rate, tax and total agree), not changed.
"""

from decimal import Decimal

import pytest
from sqlalchemy import text

from app.models.contacts import Vendor

DAY = "2026-09-10"
LINE = {"description": "Catering, 40 guests", "quantity": 1, "rate": 1000}
FIGURES = ("tax_rate", "subtotal", "tax_amount", "total", "balance_due")


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _money(value):
    return Decimal(str(value))


def _vendor(db_session, seed_accounts):
    v = Vendor(
        name="Cascade Flour Mill",
        is_active=True,
        default_expense_account_id=seed_accounts["5000"].id,
    )
    db_session.add(v)
    db_session.commit()
    return v.id


DOCS = {
    "invoice": ("/api/invoices", "invoices"),
    "estimate": ("/api/estimates", "estimates"),
    "purchase_order": ("/api/purchase-orders", "purchase_orders"),
}


def _new(client, db_session, seed_accounts, seed_customer, kind, rate=0.05):
    base, _ = DOCS[kind]
    body = {"date": DAY, "tax_rate": rate, "lines": [LINE]}
    if kind == "purchase_order":
        body["vendor_id"] = _vendor(db_session, seed_accounts)
    else:
        body["customer_id"] = seed_customer.id
    doc = _ok(client.post(base, json=body))
    assert _money(doc["tax_amount"]) == Decimal("50.00")
    assert _money(doc["total"]) == Decimal("1050.00")
    return doc


def _figures(doc):
    return {k: _money(doc[k]) for k in FIGURES if doc.get(k) is not None}


def _stored(db_session, table, doc_id):
    db_session.expire_all()
    row = (
        db_session.execute(
            text(f"SELECT tax_rate, tax_amount, total FROM {table} WHERE id = :id"),
            {"id": doc_id},
        )
        .mappings()
        .one()
    )
    return {k: _money(v) for k, v in row.items()}


def _postings(db_session, seed_accounts, invoice_id):
    """Net debit on A/R and net credit on Sales Tax Payable from every
    journal the invoice owns, and whether each journal balances."""
    from app.models.invoices import Invoice
    from app.models.transactions import Transaction, TransactionLine
    from sqlalchemy import and_, or_

    db_session.expire_all()
    inv = db_session.get(Invoice, invoice_id)
    txns = (
        db_session.query(Transaction)
        .filter(
            or_(
                Transaction.id == inv.transaction_id,
                and_(
                    Transaction.source_type.in_(("invoice", "invoice_edit")),
                    Transaction.source_id == invoice_id,
                ),
            )
        )
        .all()
    )
    ar = seed_accounts["1100"].id
    tax = seed_accounts["2200"].id
    ar_net = tax_net = Decimal("0")
    for t in txns:
        lines = db_session.query(TransactionLine).filter_by(transaction_id=t.id).all()
        assert sum(ln.debit for ln in lines) == sum(ln.credit for ln in lines)
        for ln in lines:
            if ln.account_id == ar:
                ar_net += ln.debit - ln.credit
            if ln.account_id == tax:
                tax_net += ln.credit - ln.debit
    return ar_net, tax_net


@pytest.mark.parametrize("kind", list(DOCS))
@pytest.mark.parametrize("resend_lines", [False, True], ids=["no-lines", "lines"])
def test_a_cleared_rate_takes_the_tax_off_as_an_explicit_0_does(
    client, db_session, seed_accounts, seed_customer, kind, resend_lines
):
    base, table = DOCS[kind]
    by_zero = _new(client, db_session, seed_accounts, seed_customer, kind)
    by_null = _new(client, db_session, seed_accounts, seed_customer, kind)
    extra = {"lines": [LINE]} if resend_lines else {}

    zero = _ok(client.put(f"{base}/{by_zero['id']}", json={"tax_rate": 0, **extra}))
    null = _ok(client.put(f"{base}/{by_null['id']}", json={"tax_rate": None, **extra}))

    assert _figures(null) == _figures(zero)
    assert _money(null["tax_rate"]) == 0
    assert _money(null["subtotal"]) == Decimal("1000.00")
    assert _money(null["tax_amount"]) == 0
    assert _money(null["total"]) == Decimal("1000.00")
    if "balance_due" in null:
        assert _money(null["balance_due"]) == Decimal("1000.00")
    stored = _stored(db_session, table, by_null["id"])
    assert stored == _stored(db_session, table, by_zero["id"])
    assert stored == {
        "tax_rate": 0,
        "tax_amount": Decimal("0"),
        "total": Decimal("1000.00"),
    }
    # read back, it still agrees with itself
    opened = _ok(client.get(f"{base}/{by_null['id']}"))
    assert _figures(opened) == _figures(zero)


@pytest.mark.parametrize("resend_lines", [False, True], ids=["no-lines", "lines"])
def test_a_posted_invoice_is_reposted_as_an_explicit_0_reposts_it(
    client, db_session, seed_accounts, seed_customer, resend_lines
):
    by_zero = _new(client, db_session, seed_accounts, seed_customer, "invoice")
    by_null = _new(client, db_session, seed_accounts, seed_customer, "invoice")
    assert _postings(db_session, seed_accounts, by_null["id"]) == (
        Decimal("1050.00"),
        Decimal("50.00"),
    )
    extra = {"lines": [LINE]} if resend_lines else {}

    _ok(client.put(f"/api/invoices/{by_zero['id']}", json={"tax_rate": 0, **extra}))
    _ok(client.put(f"/api/invoices/{by_null['id']}", json={"tax_rate": None, **extra}))

    reposted = _postings(db_session, seed_accounts, by_null["id"])
    assert reposted == _postings(db_session, seed_accounts, by_zero["id"])
    assert reposted == (Decimal("1000.00"), Decimal("0"))
    # the books' own balances agree with the documents
    from app.models.accounts import Account

    db_session.expire_all()
    assert db_session.get(Account, seed_accounts["1100"].id).balance == Decimal(
        "2000.00"
    )
    assert db_session.get(Account, seed_accounts["2200"].id).balance == 0


def test_a_partly_paid_invoice_owes_the_lower_total(
    client, db_session, seed_accounts, seed_customer
):
    inv = _new(client, db_session, seed_accounts, seed_customer, "invoice")
    _ok(
        client.post(
            "/api/payments",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "amount": "400.00",
                "allocations": [{"invoice_id": inv["id"], "amount": "400.00"}],
            },
        )
    )
    edited = _ok(client.put(f"/api/invoices/{inv['id']}", json={"tax_rate": None}))
    assert _money(edited["total"]) == Decimal("1000.00")
    assert _money(edited["amount_paid"]) == Decimal("400.00")
    assert _money(edited["balance_due"]) == Decimal("600.00")
    assert _postings(db_session, seed_accounts, inv["id"]) == (
        Decimal("1000.00"),
        Decimal("0"),
    )


def test_a_paid_invoice_is_refused_as_an_explicit_0_is(
    client, db_session, seed_accounts, seed_customer
):
    """Paid in full, taking the tax off would leave the total under what was
    paid: an explicit 0 is refused for that, and so is a null, with nothing
    written."""
    inv = _new(client, db_session, seed_accounts, seed_customer, "invoice")
    _ok(
        client.post(
            "/api/payments",
            json={
                "customer_id": seed_customer.id,
                "date": DAY,
                "amount": "1050.00",
                "allocations": [{"invoice_id": inv["id"], "amount": "1050.00"}],
            },
        )
    )
    path = f"/api/invoices/{inv['id']}"
    zero = client.put(path, json={"tax_rate": 0})
    null = client.put(path, json={"tax_rate": None})
    assert zero.status_code == 400, zero.text
    assert (null.status_code, null.json()) == (zero.status_code, zero.json())
    assert "paid" in null.json()["detail"].lower()
    assert _stored(db_session, "invoices", inv["id"]) == {
        "tax_rate": Decimal("0.05"),
        "tax_amount": Decimal("50.00"),
        "total": Decimal("1050.00"),
    }
    assert _postings(db_session, seed_accounts, inv["id"]) == (
        Decimal("1050.00"),
        Decimal("50.00"),
    )


def test_a_closed_period_refuses_a_null_as_it_refuses_an_explicit_0(
    client, db_session, seed_accounts, seed_customer
):
    inv = _new(client, db_session, seed_accounts, seed_customer, "invoice")
    _ok(client.put("/api/settings", json={"closing_date": "2026-09-30"}))
    path = f"/api/invoices/{inv['id']}"
    zero = client.put(path, json={"tax_rate": 0})
    null = client.put(path, json={"tax_rate": None})
    assert zero.status_code == 403, zero.text
    assert (null.status_code, null.json()) == (zero.status_code, zero.json())
    assert _stored(db_session, "invoices", inv["id"])["total"] == Decimal("1050.00")


@pytest.mark.parametrize("resend_lines", [False, True], ids=["no-lines", "lines"])
def test_a_schedule_cleared_of_its_rate_bills_no_tax(
    client, db_session, seed_accounts, seed_customer, resend_lines
):
    def schedule():
        return _ok(
            client.post(
                "/api/recurring",
                json={
                    "customer_id": seed_customer.id,
                    "frequency": "monthly",
                    "start_date": DAY,
                    "tax_rate": 0.05,
                    "lines": [LINE],
                },
            )
        )

    extra = {"lines": [LINE]} if resend_lines else {}
    billed = []
    for cleared in (0, None):
        rec = schedule()
        edited = _ok(
            client.put(
                f"/api/recurring/{rec['id']}", json={"tax_rate": cleared, **extra}
            )
        )
        assert _money(edited["tax_rate"]) == 0
        _ok(client.post(f"/api/recurring/{rec['id']}/generate"))
        from app.models.invoices import Invoice

        db_session.expire_all()
        inv = (
            db_session.query(Invoice)
            .filter(Invoice.recurring_invoice_id == rec["id"])
            .one()
        )
        billed.append((inv.tax_rate, inv.tax_amount, inv.total))
    assert billed[1] == billed[0]
    assert billed[1] == (0, Decimal("0"), Decimal("1000.00"))


@pytest.mark.parametrize("resend_lines", [False, True], ids=["no-lines", "lines"])
def test_a_bill_keeps_its_rate_and_its_figures_agree(
    client, db_session, seed_accounts, resend_lines
):
    """A bill's edit keeps the rate on a null, as it always has; the tax,
    total, balance and the journal stay with that rate."""
    vid = _vendor(db_session, seed_accounts)
    bill = _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": vid,
                "bill_number": "CF-1001",
                "date": DAY,
                "tax_rate": 0.05,
                "lines": [LINE],
            },
        )
    )
    extra = {"lines": [LINE]} if resend_lines else {}
    edited = _ok(
        client.put(f"/api/bills/{bill['id']}", json={"tax_rate": None, **extra})
    )
    assert _money(edited["tax_rate"]) == Decimal("0.05")
    assert _money(edited["tax_amount"]) == Decimal("50.00")
    assert _money(edited["total"]) == Decimal("1050.00")
    assert _money(edited["balance_due"]) == Decimal("1050.00")
    assert _stored(db_session, "bills", bill["id"]) == {
        "tax_rate": Decimal("0.05"),
        "tax_amount": Decimal("50.00"),
        "total": Decimal("1050.00"),
    }
    from app.models.accounts import Account

    db_session.expire_all()
    assert db_session.get(Account, seed_accounts["2000"].id).balance == Decimal(
        "1050.00"
    )


@pytest.mark.parametrize(
    "base", ["/api/invoices", "/api/estimates", "/api/purchase-orders", "/api/bills"]
)
def test_an_empty_string_rate_is_refused_and_changes_nothing(
    client, db_session, seed_accounts, seed_customer, base
):
    """An empty string is not a number: the edit is refused, as it was."""
    body = {"date": DAY, "tax_rate": 0.05, "lines": [LINE]}
    if base in ("/api/purchase-orders", "/api/bills"):
        body["vendor_id"] = _vendor(db_session, seed_accounts)
        if base == "/api/bills":
            body["bill_number"] = "CF-1002"
    else:
        body["customer_id"] = seed_customer.id
    doc = _ok(client.post(base, json=body))
    r = client.put(f"{base}/{doc['id']}", json={"tax_rate": ""})
    assert r.status_code == 422, r.text
    after = _ok(client.get(f"{base}/{doc['id']}"))
    assert _figures(after) == _figures(doc)
