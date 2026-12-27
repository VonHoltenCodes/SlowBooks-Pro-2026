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
