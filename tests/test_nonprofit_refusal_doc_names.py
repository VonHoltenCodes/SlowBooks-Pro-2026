"""A refusal about one invoice names it by its own document on a nonprofit.

Every error body crosses a vocabulary swap that turns "Invoice" into the
nonprofit's word, "Pledge". A nonprofit also has program-fee invoices
(is_pledge false), which print as Invoice; a refusal about one must say
"Invoice", and one about a flagged pledge "Pledge". The words around the
name ("customer" -> "donor") are still the company's. A business reads
exactly as it always has. Reclassify Transactions names the rows the same
way as the General Ledger, and Activity reads an estimate's invoice row
only where the word depends on it."""

from datetime import date
from decimal import Decimal

from app.models.contacts import Customer
from app.models.invoices import Invoice, InvoiceStatus


def _nonprofit(client):
    r = client.put("/api/settings", json={"company_type": "nonprofit"})
    assert r.status_code == 200, r.text
    client.post("/api/nonprofit/setup-accounts")


def _invoice(client, customer_id, pledge=None, rate="100"):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-02",
        "terms": "Net 30",
        "tax_rate": "0",
        "lines": [{"description": "Program fee", "quantity": 1, "rate": rate}],
    }
    if pledge is not None:
        body["is_pledge"] = pledge
    r = client.post("/api/invoices", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _other(db_session):
    other = Customer(name="Second Party", is_active=True)
    db_session.add(other)
    db_session.commit()
    return other


def _payment(client, customer_id, amount="50"):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": customer_id,
            "date": "2026-03-05",
            "amount": amount,
            "method": "Check",
            "allocations": [],
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def _credit_memo(client, customer_id, amount="50"):
    r = client.post(
        "/api/credit-memos",
        json={
            "customer_id": customer_id,
            "date": "2026-03-05",
            "tax_rate": "0",
            "lines": [{"description": "Credit", "quantity": 1, "rate": amount}],
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def _apply_refusals(client, owner_id, inv):
    """The "belongs to a different" refusals for applying another party's
    payment and credit memo to `inv`."""
    pay = _payment(client, owner_id)
    r = client.post(
        f"/api/payments/{pay['id']}/apply",
        json={"allocations": [{"invoice_id": inv["id"], "amount": "10"}]},
    )
    assert r.status_code == 400, r.text
    paid = r.json()["detail"]
    cm = _credit_memo(client, owner_id)
    r = client.post(
        f"/api/credit-memos/{cm['id']}/apply",
        json={"invoice_id": inv["id"], "amount": "10"},
    )
    assert r.status_code == 400, r.text
    return paid, r.json()["detail"]


def test_apply_to_another_donors_document_names_it(
    client, db_session, seed_accounts, seed_customer
):
    _nonprofit(client)
    other = _other(db_session)
    for pledge, word in ((False, "Invoice"), (True, "Pledge")):
        inv = _invoice(client, seed_customer.id, pledge=pledge)
        n = inv["invoice_number"]
        paid, credited = _apply_refusals(client, other.id, inv)
        assert paid == f"{word} {n} belongs to a different donor than this payment."
        assert credited == (
            f"{word} {n} belongs to a different donor than this credit memo."
        )


def test_apply_to_another_customers_invoice_reads_as_before(
    client, db_session, seed_accounts, seed_customer
):
    other = _other(db_session)
    inv = _invoice(client, seed_customer.id)
    n = inv["invoice_number"]
    paid, credited = _apply_refusals(client, other.id, inv)
    assert paid == f"Invoice {n} belongs to a different customer than this payment."
    assert credited == (
        f"Invoice {n} belongs to a different customer than this credit memo."
    )


def _batch(client, customer_id, invoice_id, amount):
    return client.post(
        "/api/batch-payments",
        json={
            "date": "2026-03-05",
            "allocations": [
                {"customer_id": customer_id, "invoice_id": invoice_id, "amount": amount}
            ],
        },
    )


def test_batch_payment_refusals_name_the_document(
    client, db_session, seed_accounts, seed_customer
):
    _nonprofit(client)
    other = _other(db_session)
    for pledge, word in ((False, "Invoice"), (True, "Pledge")):
        inv = _invoice(client, seed_customer.id, pledge=pledge)
        n = inv["invoice_number"]
        r = _batch(client, other.id, inv["id"], 10)
        assert r.status_code == 400, r.text
        # the donor's name is data, the word around it the company's
        assert r.json()["detail"] == (
            f"{word} {n} does not belong to donor Second Party."
        )
        r = _batch(client, seed_customer.id, inv["id"], 500)
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == (
            f"Allocation exceeds balance on {word.lower()} {n}"
        )


def test_batch_payment_refusals_read_as_before_on_a_business(
    client, db_session, seed_accounts, seed_customer
):
    other = _other(db_session)
    inv = _invoice(client, seed_customer.id)
    n = inv["invoice_number"]
    r = _batch(client, other.id, inv["id"], 10)
    assert (
        r.json()["detail"] == f"Invoice {n} does not belong to customer Second Party."
    )
    r = _batch(client, seed_customer.id, inv["id"], 500)
    assert r.json()["detail"] == f"Allocation exceeds balance on invoice {n}"


def _po(client):
    r = client.post("/api/vendors?force=true", json={"name": "Supply Vendor"})
    assert r.status_code in (200, 201), r.text
    r = client.post(
        "/api/purchase-orders",
        json={
            "vendor_id": r.json()["id"],
            "date": "2026-03-02",
            "lines": [{"description": "goods", "quantity": 1, "rate": 20}],
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def _po_link_refusal(client, inv):
    assert client.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    r = client.post(f"/api/invoices/{inv['id']}/purchase-orders/{_po(client)['id']}")
    assert r.status_code == 409, r.text
    return r.json()["detail"]["message"]


def test_a_po_link_to_a_void_document_names_it(client, seed_accounts, seed_customer):
    _nonprofit(client)
    for pledge, word in ((False, "invoice"), (True, "pledge")):
        inv = _invoice(client, seed_customer.id, pledge=pledge)
        assert _po_link_refusal(client, inv) == (
            f"This {word}, {inv['invoice_number']}, is void, so no purchase "
            "order can be linked to it."
        )


def test_a_po_link_to_a_void_invoice_reads_as_before(
    client, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id)
    assert _po_link_refusal(client, inv) == (
        f"This invoice, {inv['invoice_number']}, is void, so no purchase order "
        "can be linked to it."
    )


def _void_with_token(db_session, customer_id, number, pledge):
    inv = Invoice(
        invoice_number=number,
        customer_id=customer_id,
        date=date(2026, 3, 2),
        status=InvoiceStatus.VOID,
        subtotal=Decimal("100.00"),
        tax_rate=Decimal("0"),
        tax_amount=Decimal("0"),
        total=Decimal("100.00"),
        amount_paid=Decimal("0"),
        balance_due=Decimal("0"),
        is_pledge=pledge,
        payment_token=f"token-{number}",
    )
    db_session.add(inv)
    db_session.commit()
    return inv


def _checkout(client, monkeypatch, token):
    import app.routes.provider_payments as pp

    # stands in for an enabled, configured provider: the refusal comes first
    monkeypatch.setattr(pp, "_require_provider", lambda db, name: (object(), {}))
    r = client.post(
        "/api/payments/stripe/create-checkout-session",
        json={"payment_token": token},
    )
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def test_public_checkout_names_the_document(
    client, db_session, monkeypatch, seed_accounts, seed_customer
):
    _nonprofit(client)
    fee = _void_with_token(db_session, seed_customer.id, "NP-1", False)
    pledge = _void_with_token(db_session, seed_customer.id, "NP-2", True)
    assert (
        _checkout(client, monkeypatch, fee.payment_token)
        == "Invoice is already paid or void"
    )
    assert (
        _checkout(client, monkeypatch, pledge.payment_token)
        == "Pledge is already paid or void"
    )


def test_public_checkout_reads_as_before_on_a_business(
    client, db_session, monkeypatch, seed_accounts, seed_customer
):
    inv = _void_with_token(db_session, seed_customer.id, "BZ-1", False)
    assert (
        _checkout(client, monkeypatch, inv.payment_token)
        == "Invoice is already paid or void"
    )


def _remind(client, inv):
    assert client.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    r = client.post(f"/api/collections/invoices/{inv['id']}/remind")
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def test_a_reminder_for_a_closed_document_names_it(
    client, seed_accounts, seed_customer
):
    _nonprofit(client)
    for pledge, word in ((False, "invoice"), (True, "pledge")):
        inv = _invoice(client, seed_customer.id, pledge=pledge)
        assert _remind(client, inv) == (
            f"This {word} isn't open, so there is nothing to remind."
        )


def test_a_reminder_for_a_closed_invoice_reads_as_before(
    client, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id)
    assert _remind(client, inv) == (
        "This invoice isn't open, so there is nothing to remind."
    )


# ---- Reclassify Transactions ----


def _reclassify_labels(client, account_id):
    r = client.get(
        f"/api/reclassify/lines?account_id={account_id}"
        "&start_date=2026-01-01&end_date=2026-12-31"
    )
    assert r.status_code == 200, r.text
    return [
        (ln["source_label"], ln["reason"])
        for ln in r.json()["lines"]
        if (ln["source_type"] or "").startswith("invoice")
    ]


def test_reclassify_names_a_nonprofits_documents(client, seed_accounts, seed_customer):
    _nonprofit(client)
    _invoice(client, seed_customer.id, pledge=True)
    _invoice(client, seed_customer.id, pledge=False)
    rows = _reclassify_labels(client, seed_accounts["1100"].id)
    assert sorted(label for label, _ in rows) == ["Invoice", "Pledge"]
    # on the income side each row says why it stays, by its own name
    rows = _reclassify_labels(client, seed_accounts["4000"].id)
    assert sorted(rows) == [
        ("Invoice", "an invoice's account comes from the document; edit the document"),
        ("Pledge", "a pledge's account comes from the document; edit the document"),
    ]


def test_reclassify_reads_invoice_on_a_business(client, seed_accounts, seed_customer):
    _invoice(client, seed_customer.id)
    rows = _reclassify_labels(client, seed_accounts["4000"].id)
    assert rows == [
        (
            "Invoice",
            "an invoice's account comes from the document; edit the document",
        )
    ]


# ---- Activity ----


def test_activity_reads_the_invoice_row_only_on_a_nonprofit(monkeypatch):
    import app.services.activity as activity

    calls = []
    monkeypatch.setattr(activity, "_row", lambda db, t, i: calls.append(i) or {})

    class _T:
        is_nonprofit = False

    class _W:
        terms = _T()
        db = None

        def t(self, s):
            return s

        def data(self, s):
            return s

    words = _W()
    assert activity._invoice_word_for(words, 7) == "invoice"
    assert calls == []
    words.terms.is_nonprofit = True
    activity._invoice_word_for(words, 7)
    assert calls == [7]


def test_paying_more_than_is_due_names_the_document(
    client, seed_accounts, seed_customer
):
    _nonprofit(client)
    for pledge, word in ((False, "invoice"), (True, "pledge")):
        inv = _invoice(client, seed_customer.id, pledge=pledge)
        pay = _payment(client, seed_customer.id, amount="150")
        r = client.post(
            f"/api/payments/{pay['id']}/apply",
            json={"allocations": [{"invoice_id": inv["id"], "amount": "150"}]},
        )
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == (
            f"$150.00 is more than the $100.00 still due on {word} "
            f"{inv['invoice_number']}."
        )


# ---- Receive Payments (POST /api/payments), W-264 ----


def _construction(client):
    r = client.put("/api/settings", json={"company_type": "construction"})
    assert r.status_code == 200, r.text


def _receive(client, customer_id, inv, amount, currency=None):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-05",
        "amount": amount,
        "method": "Check",
        "allocations": [{"invoice_id": inv["id"], "amount": amount}],
    }
    if currency:
        body["currency"] = currency
    r = client.post("/api/payments", json=body)
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def _eur_invoice(client, customer_id, pledge=None):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-02",
        "currency": "EUR",
        "exchange_rate": "1.10",
        "tax_rate": "0",
        "lines": [{"description": "Program fee", "quantity": 1, "rate": "100"}],
    }
    if pledge is not None:
        body["is_pledge"] = pledge
    r = client.post("/api/invoices", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _apply_eur(client, customer_id, inv):
    pay = _payment(client, customer_id, amount="20")
    r = client.post(
        f"/api/payments/{pay['id']}/apply",
        json={"allocations": [{"invoice_id": inv["id"], "amount": "10"}]},
    )
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def test_receiving_more_than_is_due_names_the_document(
    client, seed_accounts, seed_customer
):
    _nonprofit(client)
    for pledge, word in ((False, "invoice"), (True, "pledge")):
        inv = _invoice(client, seed_customer.id, pledge=pledge)
        n = inv["invoice_number"]
        assert _receive(client, seed_customer.id, inv, "999") == (
            f"$999.00 is more than the $100.00 still due on {word} {n}."
        )


def test_a_payment_in_another_currency_names_the_document(
    client, seed_accounts, seed_customer
):
    _nonprofit(client)
    for pledge, word in ((False, "invoice"), (True, "pledge")):
        inv = _eur_invoice(client, seed_customer.id, pledge=pledge)
        n = inv["invoice_number"]
        assert _receive(client, seed_customer.id, inv, "10", "USD") == (
            f"Payment currency USD does not match {word} {n} currency EUR;"
            " pay each currency with a separate payment"
        )
        # the kind's word with its own article: "a pledge", never "an pledge"
        assert _apply_eur(client, seed_customer.id, inv) == (
            f"Payment currency USD does not match {word} {n} currency EUR; apply it"
            " to a pledge in the same currency"
        )


def test_receive_payments_refusals_read_as_before(client, seed_accounts, seed_customer):
    for setup in (lambda c: None, _construction):
        setup(client)
        inv = _invoice(client, seed_customer.id)
        n = inv["invoice_number"]
        assert _receive(client, seed_customer.id, inv, "999") == (
            f"$999.00 is more than the $100.00 still due on invoice {n}."
        )
        eur = _eur_invoice(client, seed_customer.id)
        m = eur["invoice_number"]
        assert _receive(client, seed_customer.id, eur, "10", "USD") == (
            f"Payment currency USD does not match invoice {m} currency EUR;"
            " pay each currency with a separate payment"
        )
        assert _apply_eur(client, seed_customer.id, eur) == (
            f"Payment currency USD does not match invoice {m} currency EUR;"
            " apply it to an invoice in the same currency"
        )
