"""Pay Sales Tax takes a collection allowance (#1830).

Many states let a seller keep a small part of the sales tax collected for
the work of collecting it. The form paid the state and nothing else, so the
part kept stayed in Sales Tax Payable for good unless a separate journal
entry moved it. The payment now takes the allowance and the income account it
goes to: Sales Tax Payable comes down by both, the bank by what was sent.
"""

from decimal import Decimal

from app.models.transactions import Transaction


def _lines(db_session, txn_id):
    txn = db_session.query(Transaction).filter(Transaction.id == txn_id).one()
    return {
        ln.account.account_number: (Decimal(ln.debit), Decimal(ln.credit))
        for ln in txn.lines
    }


def _pay(client, **over):
    body = {"date": "2026-07-20", "amount": 980, **over}
    return client.post("/api/reports/sales-tax/pay", json=body)


def test_the_allowance_clears_from_the_payable_into_income(
    client, db_session, seed_accounts
):
    r = _pay(
        client,
        pay_from_account_id=seed_accounts["1000"].id,
        collection_allowance=20,
        allowance_account_id=seed_accounts["4000"].id,
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 980.0
    assert r.json()["collection_allowance"] == 20.0
    assert _lines(db_session, r.json()["transaction_id"]) == {
        "2200": (Decimal("1000.00"), Decimal("0")),
        "1000": (Decimal("0"), Decimal("980.00")),
        "4000": (Decimal("0"), Decimal("20.00")),
    }


def test_a_payment_with_no_allowance_posts_as_it_always_did(
    client, db_session, seed_accounts
):
    for extra in ({}, {"collection_allowance": 0}, {"collection_allowance": None}):
        r = _pay(client, pay_from_account_id=seed_accounts["1000"].id, **extra)
        assert r.status_code == 200, r.text
        assert _lines(db_session, r.json()["transaction_id"]) == {
            "2200": (Decimal("980.00"), Decimal("0")),
            "1000": (Decimal("0"), Decimal("980.00")),
        }


def test_an_allowance_needs_an_income_account(client, db_session, seed_accounts):
    before = db_session.query(Transaction).count()
    bank = seed_accounts["1000"].id

    r = _pay(client, pay_from_account_id=bank, collection_allowance=20)
    assert r.status_code == 400
    assert "income account" in r.json()["detail"]

    # an expense account, the bank itself, the payable: none is income
    for number in ("6000", "1000", "2200"):
        r = _pay(
            client,
            pay_from_account_id=bank,
            collection_allowance=20,
            allowance_account_id=seed_accounts[number].id,
        )
        assert r.status_code == 400, number
        assert "is not an income account" in r.json()["detail"]

    r = _pay(
        client,
        pay_from_account_id=bank,
        collection_allowance=20,
        allowance_account_id=999999,
    )
    assert r.status_code == 404

    r = _pay(
        client,
        pay_from_account_id=bank,
        collection_allowance=-5,
        allowance_account_id=seed_accounts["4000"].id,
    )
    assert r.status_code == 400
    assert db_session.query(Transaction).count() == before


def test_an_allowance_finer_than_a_cent_is_refused(client, seed_accounts):
    r = _pay(
        client,
        pay_from_account_id=seed_accounts["1000"].id,
        collection_allowance=20.005,
        allowance_account_id=seed_accounts["4000"].id,
    )
    assert r.status_code == 422


def test_the_report_tells_what_was_sent_from_what_was_kept(client, seed_accounts):
    r = _pay(
        client,
        pay_from_account_id=seed_accounts["1000"].id,
        collection_allowance=20,
        allowance_account_id=seed_accounts["4000"].id,
    )
    assert r.status_code == 200, r.text
    period = "start_date=2026-07-01&end_date=2026-07-31"
    ledger = client.get(f"/api/reports/sales-tax?{period}").json()["ledger"]
    assert ledger["payments"] == 980.0
    assert ledger["collection_allowance"] == 20.0
    # both left the payable: nothing was collected here, so it reads 1,000 paid ahead
    assert ledger["balance"] == -1000.0

    csv = client.get(f"/api/reports/sales-tax/csv?{period}").text
    assert ",,,Paid this period,,,,980.00\r\n" in csv
    assert ",,,Collection allowance kept,,,,20.00\r\n" in csv


def test_a_period_with_no_allowance_has_no_allowance_row(client, seed_accounts):
    r = _pay(client, pay_from_account_id=seed_accounts["1000"].id)
    assert r.status_code == 200, r.text
    period = "start_date=2026-07-01&end_date=2026-07-31"
    ledger = client.get(f"/api/reports/sales-tax?{period}").json()["ledger"]
    assert ledger["payments"] == 980.0
    assert ledger["collection_allowance"] == 0.0
    assert (
        "Collection allowance"
        not in client.get(f"/api/reports/sales-tax/csv?{period}").text
    )


def _taxed_invoice(client, db_session, seed_accounts):
    from app.models.contacts import Customer

    customer = Customer(name="Allowance Test Customer")
    db_session.add(customer)
    db_session.commit()
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": customer.id,
            "date": "2026-07-10",
            "tax_rate": 0.07,
            "lines": [{"description": "Counter sale", "quantity": 1, "rate": 3500}],
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def _sales_tax_row(client, as_of="2026-07-31"):
    rows = client.get(f"/api/reports/books-check?as_of={as_of}").json()["rows"]
    return next(r for r in rows if r["key"] == "sales_tax")


def test_books_check_counts_the_allowance_as_tax_no_longer_owed(
    client, db_session, seed_accounts
):
    """Charged 245.00, sent 200.00 and kept 10.00: Sales Tax Payable is 35.00
    and so is the tax charged less what was sent and what was kept. The row
    took off only what was sent, and read 10.00 apart for good."""
    invoice = _taxed_invoice(client, db_session, seed_accounts)
    assert Decimal(str(invoice["tax_amount"])) == Decimal("245.00")
    r = _pay(
        client,
        amount=200,
        pay_from_account_id=seed_accounts["1000"].id,
        collection_allowance=10,
        allowance_account_id=seed_accounts["4000"].id,
    )
    assert r.status_code == 200, r.text

    row = _sales_tax_row(client)
    assert row["status"] == "pass", row
    assert Decimal(str(row["subledger"])) == Decimal("35.00")
    assert Decimal(str(row["control"])) == Decimal("35.00")
    assert "the tax paid and the collection allowance kept" in row["sentence"]
    # the day before the payment it tied out too, on the whole 245.00
    before = _sales_tax_row(client, "2026-07-19")
    assert before["status"] == "pass", before
    assert Decimal(str(before["subledger"])) == Decimal("245.00")


def test_books_check_reads_as_it_did_where_no_allowance_was_kept(
    client, db_session, seed_accounts
):
    _taxed_invoice(client, db_session, seed_accounts)
    r = _pay(client, amount=200, pay_from_account_id=seed_accounts["1000"].id)
    assert r.status_code == 200, r.text
    row = _sales_tax_row(client)
    assert row["status"] == "pass", row
    assert Decimal(str(row["subledger"])) == Decimal("45.00")
    assert "less the tax paid equals" in row["sentence"]
    assert "allowance" not in row["sentence"]
