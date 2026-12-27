"""Sending an invoice through Stripe Invoicing, and reading back what Stripe
says of it (#1692). Stripe is tests/stripe_double.py; nothing here leaves the
process."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.credit_memos import CreditMemo
from app.models.invoices import Invoice
from app.models.payments import Payment
from app.models.stripe_invoices import StripeInvoice
from app.models.transactions import Transaction, TransactionLine
from app.services import stripe_invoicing_schedule, stripe_invoicing_sync
from app.services.settings_service import set_setting
from tests.stripe_double import make_key, stripe_fixture  # noqa: F401

pytestmark = pytest.mark.usefixtures("figures_agree")

ADDRESS = {
    "bill_address1": "12 Harbor St",
    "bill_city": "Springfield",
    "bill_state": "IL",
    "bill_zip": "62701",
}


@pytest.fixture
def customer(client, seed_accounts):
    r = client.post(
        "/api/customers",
        json={"name": "Dockside Cafe", "email": "ap@dockside.example", **ADDRESS},
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def goods(client, seed_accounts):
    r = client.post(
        "/api/items", json={"name": "Shelf", "item_type": "material", "rate": "100"}
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def labor(client, seed_accounts):
    r = client.post(
        "/api/items", json={"name": "Fitting", "item_type": "service", "rate": "50"}
    )
    assert r.status_code == 201, r.text
    return r.json()


def make(client, customer, lines, **fields):
    body = {
        "customer_id": customer["id"],
        "date": date.today().isoformat(),
        "due_date": (date.today() + timedelta(days=30)).isoformat(),
        "tax_rate": "0.08",
        "lines": lines,
        **fields,
    }
    r = client.post("/api/invoices", json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def invoice(client, customer, goods, labor):
    """$200.00 of goods and $75.00 of labor, taxed at 8% here."""
    return make(
        client,
        customer,
        [
            {"item_id": goods["id"], "quantity": "2", "rate": "100"},
            {"item_id": labor["id"], "quantity": "1.5", "rate": "50"},
        ],
        notes="Thank you",
    )


def send(client, invoice, step="send"):
    r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/{step}")
    assert r.status_code == 200, r.text
    return r.json()


def look(client, invoice):
    return client.get(f"/api/invoices/{invoice['id']}").json()


def balance(db, number):
    """An account's balance, debits less credits, from its lines."""
    lines = (
        db.query(TransactionLine)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(Account.account_number == number)
    )
    return sum((ln.debit - ln.credit for ln in lines), Decimal("0"))


# ── sending ──────────────────────────────────────────────────────────────────


def test_a_sent_invoice_takes_stripes_tax_and_total(
    client, db_session, stripe, invoice
):
    assert Decimal(invoice["tax_amount"]) == Decimal("22.00")
    out = send(client, invoice)
    assert out["state"] == "sent" and out["problem"] is None
    assert out["stripe_status"] == "open" and out["livemode"] is False
    # 6.25% of the goods; the labor is not taxed
    assert out["stripe_tax"] == "12.50" and out["stripe_total"] == "287.50"
    assert out["tax_parts"] == [
        {
            "name": "Illinois Sales Tax",
            "state": "IL",
            "percent": "6.25",
            "amount": "12.50",
        }
    ]
    at_stripe = stripe.only_invoice()
    assert stripe.emailed == [at_stripe["id"]]

    now = look(client, invoice)
    assert Decimal(now["total"]) == Decimal("287.50")
    assert Decimal(now["tax_amount"]) == Decimal("12.50")
    assert Decimal(now["tax_rate"]) == 0
    assert now["status"] == "sent"
    assert now["stripe_invoice_number"] == at_stripe["number"]
    assert now["payment_token"] is None
    assert balance(db_session, "1100") == Decimal("287.50")
    assert balance(db_session, "2200") == Decimal("-12.50")


def test_the_requests_say_what_the_invoice_says(client, stripe, invoice):
    send(client, invoice)
    order = [(m, p.split("/v1/")[1].split("/")[0]) for m, p, _, _ in stripe.requests]
    assert order[:4] == [
        ("POST", "customers"),
        ("POST", "invoices"),
        ("POST", "invoiceitems"),
        ("POST", "invoiceitems"),
    ]
    ((_, _, who, _),) = stripe.posts("/customers")
    assert who["email"] == "ap@dockside.example"
    assert who["address"]["line1"] == "12 Harbor St"
    assert who["address"]["postal_code"] == "62701"
    assert who["address"]["country"] == "US"
    assert who["tax_exempt"] == "none"
    assert who["tax"] == {"validate_location": "immediately"}
    ((_, _, head, _),) = stripe.posts("/invoices")
    assert head["days_until_due"] == "30"
    assert head["description"] == "Thank you"
    assert head["discounts"] == ""
    assert head["pending_invoice_items_behavior"] == "exclude"
    assert head["metadata"]["slowbooks_invoice"] == invoice["invoice_number"]
    assert "effective_at" not in head
    # the last line goes first, since Stripe shows the newest on top
    fitting, shelf = [r[2] for r in stripe.posts("/invoiceitems")]
    assert (shelf["quantity"], shelf["unit_amount_decimal"]) == ("2", "10000")
    assert shelf["tax_code"] == "txcd_99999999"
    # a fraction of a unit goes as one, at the line's own amount
    assert (fitting["quantity"], fitting["unit_amount_decimal"]) == ("1", "7500")
    assert fitting["description"].endswith("(1.5 at $50)")
    assert fitting["tax_code"] == "txcd_20030000"


def test_an_items_own_code_product_and_a_shipping_line(client, stripe, customer):
    part = client.post(
        "/api/items",
        json={
            "name": "Valve",
            "item_type": "material",
            "rate": "10",
            "stripe_tax_code": "txcd_00000000",
            "stripe_product_id": "prod_valve1",
        },
    ).json()
    seal = client.post(
        "/api/items",
        json={
            "name": "Seal",
            "item_type": "material",
            "rate": "5",
            "stripe_product_id": "prod_seal1",
        },
    ).json()
    freight = client.post(
        "/api/items",
        json={
            "name": "Freight",
            "item_type": "service",
            "rate": "8",
            "stripe_tax_code": "txcd_92010001",
        },
    ).json()
    assert part["stripe_product_id"] == "prod_valve1"
    inv = make(
        client,
        customer,
        [
            {"item_id": part["id"], "quantity": "3", "rate": "10"},
            {"item_id": seal["id"], "quantity": "1", "rate": "5"},
            {"item_id": freight["id"], "quantity": "1", "rate": "8"},
        ],
    )
    out = send(client, inv)
    assert out["state"] == "sent"
    seal_line, part_line = [r[2] for r in stripe.posts("/invoiceitems")]
    # Stripe takes a product or a tax code on a line, never both
    assert seal_line["price_data"]["product"] == "prod_seal1"
    assert "tax_code" not in seal_line
    assert part_line["tax_code"] == "txcd_00000000" and "price_data" not in part_line
    assert part_line["metadata"]["stripe_product"] == "prod_valve1"
    rate = stripe.only_invoice()["shipping_cost"]["shipping_rate_data"]
    assert rate["fixed_amount"] == {"amount": "800", "currency": "usd"}
    assert rate["tax_code"] == "txcd_92010001"
    assert out["stripe_pretax"] == "43.00" and out["stripe_tax"] == "0.50"


def test_long_words_fit_what_stripe_takes(client, stripe, customer, goods, labor):
    inv = make(
        client,
        customer,
        [
            {"item_id": goods["id"], "quantity": "1", "rate": "100"},
            {
                "item_id": labor["id"],
                "quantity": "2.25",
                "rate": "33.33",
                "description": "w" * 900,
            },
        ],
        notes="n" * 1200,
    )
    seen = client.get(f"/api/stripe-invoicing/invoices/{inv['id']}").json()
    assert any("500 characters" in r for r in seen["remarks"])
    assert not any("notes" in r for r in seen["remarks"])
    out = send(client, inv)
    assert out["state"] == "sent", out
    words = stripe.posts("/invoiceitems")[0][2]["description"]
    # the quantity is what the amount is understood by, so it is never cut
    assert len(words) == 500 and words.endswith("w (2.25 at $33.33)")
    # notes too long for the description go whole into the footer
    head = stripe.only_invoice()
    assert "description" not in head
    assert head["footer"].startswith(f"Our invoice number: {inv['invoice_number']}")
    assert head["footer"].endswith("n" * 1200)


def test_a_key_that_may_not_read_tax_rates_still_sends(client, stripe, invoice):
    stripe.no_tax_rates = True
    out = send(client, invoice)
    assert out["state"] == "sent" and out["stripe_tax"] == "12.50"


@pytest.mark.parametrize(
    "field,value",
    [("stripe_tax_code", "services"), ("stripe_product_id", "price_123")],
)
def test_an_id_of_another_kind_is_refused_on_the_item(client, goods, field, value):
    r = client.put(f"/api/items/{goods['id']}", json={field: value})
    assert r.status_code == 422
    r = client.put(f"/api/items/{goods['id']}", json={field: " "})
    assert r.status_code == 200 and r.json()[field] is None


def test_class_and_job_go_as_metadata(client, stripe, customer, goods):
    klass = client.post("/api/classes", json={"name": "North"}).json()
    job = client.post(
        "/api/jobs", json={"customer_id": customer["id"], "name": "Kitchen"}
    ).json()
    inv = make(
        client,
        customer,
        [{"item_id": goods["id"], "quantity": "1", "rate": "100"}],
        class_id=klass["id"],
        job_id=job["id"],
        po_number="PO-7",
    )
    send(client, inv)
    said = stripe.only_invoice()["metadata"]
    assert (said["class"], said["job"], said["po_number"]) == (
        "North",
        "Kitchen",
        "PO-7",
    )


def test_an_exempt_sale_is_exempt_at_stripe(client, stripe, customer, goods):
    inv = make(
        client,
        customer,
        [{"item_id": goods["id"], "quantity": "1", "rate": "100"}],
        tax_exempt=True,
    )
    out = send(client, inv)
    assert stripe.posts("/customers")[0][2]["tax_exempt"] == "exempt"
    assert out["stripe_tax"] == "0.00" and out["state"] == "sent"


def test_the_second_invoice_uses_the_same_stripe_customer(
    client, stripe, customer, goods
):
    lines = [{"item_id": goods["id"], "quantity": "1", "rate": "100"}]
    send(client, make(client, customer, lines))
    send(client, make(client, customer, lines))
    assert len(stripe.customers) == 1 and len(stripe.invoices) == 2
    (cus,) = stripe.customers
    kept = client.get(f"/api/customers/{customer['id']}").json()
    assert kept["stripe_customer_id"] == cus


# ── once, whatever happens ───────────────────────────────────────────────────


def test_a_second_send_makes_no_second_invoice(client, stripe, invoice):
    send(client, invoice)
    before = len(stripe.requests)
    r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/send")
    assert r.status_code == 409 and "already has" in r.json()["detail"]
    assert len(stripe.requests) == before
    assert len(stripe.invoices) == 1 and len(stripe.emailed) == 1


def test_a_send_going_on_refuses_another(client, db_session, stripe, invoice):
    now = datetime.now()
    db_session.add(
        StripeInvoice(
            invoice_id=invoice["id"],
            send_key="k" * 32,
            state="sending",
            livemode=False,
            started_at=now,
            claimed_at=now,
        )
    )
    db_session.commit()
    r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/send")
    assert r.status_code == 409 and "being sent" in r.json()["detail"]
    assert stripe.requests == []


STEPS = [
    ("POST", "/customers"),
    ("POST", "/invoices"),
    ("POST", "/invoiceitems"),
    ("POST", "/finalize"),
    ("GET", "/lines"),
]


@pytest.mark.parametrize("method,ending", STEPS)
def test_an_answer_lost_at_any_step_ends_in_one_invoice(
    client, db_session, stripe, invoice, method, ending
):
    stripe.lose_answer(method, ending)
    out = send(client, invoice)
    assert out["state"] == "unknown" and "does not make a" in out["problem"]
    # in doubt, nothing about it may change and nothing was posted for it
    r = client.put(f"/api/invoices/{invoice['id']}", json={"notes": "x"})
    assert r.status_code == 409
    assert balance(db_session, "1100") == Decimal("297.00")

    out = send(client, invoice)
    assert out["state"] == "sent", out
    assert len(stripe.invoices) == 1 and len(stripe.emailed) == 1
    assert len(stripe.customers) == 1
    assert balance(db_session, "1100") == Decimal("287.50")


@pytest.mark.parametrize("method,ending", STEPS)
def test_an_error_of_stripes_own_is_carried_on_from(
    client, stripe, invoice, method, ending
):
    stripe.fail(method, ending, 500)
    assert send(client, invoice)["state"] == "unknown"
    assert send(client, invoice)["state"] == "sent"
    assert len([i for i in stripe.invoices.values() if i["status"] == "open"]) == 1
    assert len(stripe.emailed) == 1


def test_the_final_answer_lost_is_found_by_the_check(
    client, db_session, stripe, invoice
):
    stripe.lose_answer("POST", "/finalize")
    send(client, invoice)
    out = send(client, invoice, "check")
    # in the books, and not emailed by a check nobody meant as a send
    assert out["state"] == "recorded" and stripe.emailed == []
    assert balance(db_session, "1100") == Decimal("287.50")
    assert send(client, invoice)["state"] == "sent"
    assert len(stripe.emailed) == 1


def test_the_email_failing_leaves_the_invoice_recorded(
    client, db_session, stripe, invoice
):
    stripe.unreachable("POST", "/send")
    out = send(client, invoice)
    assert out["state"] == "recorded" and "did not confirm" in out["problem"]
    assert balance(db_session, "2200") == Decimal("-12.50")
    out = send(client, invoice)
    assert out["state"] == "sent" and len(stripe.posts("/finalize")) == 1
    assert balance(db_session, "2200") == Decimal("-12.50")


def test_the_email_answer_lost_does_not_send_twice(client, stripe, invoice):
    stripe.lose_answer("POST", "/send")
    assert send(client, invoice)["state"] == "recorded"
    assert send(client, invoice)["state"] == "sent"
    assert len(stripe.emailed) == 1


def test_every_change_at_stripe_carries_its_own_key(client, stripe, invoice):
    send(client, invoice)
    keys = [r[3] for r in stripe.posts()]
    assert all(keys) and len(set(keys)) == len(keys)


# ── refused by Stripe ────────────────────────────────────────────────────────


def _as_it_was(client, db_session, invoice):
    now = look(client, invoice)
    assert now["status"] == "open" and now["stripe_invoice_number"] is None
    assert Decimal(now["total"]) == Decimal("297.00")
    assert now["no_online_payment"] is False and now["payment_token"]
    assert balance(db_session, "1100") == Decimal("297.00")
    r = client.put(f"/api/invoices/{invoice['id']}", json={"notes": "changed"})
    assert r.status_code == 200, r.text


def test_stripe_unreachable_changes_nothing(client, db_session, stripe, invoice):
    stripe.unreachable()
    out = send(client, invoice)
    assert out["state"] == "not_sent" and "could not be reached" in out["problem"]
    _as_it_was(client, db_session, invoice)
    assert send(client, invoice)["state"] == "sent"


def test_a_revoked_key_is_said_without_the_key(
    client, db_session, stripe, invoice, caplog
):
    stripe.key, old = make_key(), stripe.key
    out = send(client, invoice)
    assert out["state"] == "not_sent" and "did not accept" in out["problem"]
    assert old not in str(out) and old not in caplog.text
    assert old[-6:] not in out["problem"]
    _as_it_was(client, db_session, invoice)


def test_an_address_stripe_cannot_place(client, db_session, stripe, invoice):
    stripe.fail("POST", "/customers", 400, "customer_tax_location_invalid")
    out = send(client, invoice)
    assert out["state"] == "not_sent" and "address" in out["problem"]
    _as_it_was(client, db_session, invoice)


def test_a_refusal_on_the_way_deletes_the_draft(client, db_session, stripe, invoice):
    stripe.fail("POST", "/finalize", 400, "taxes_calculation_failed", "No tax today")
    out = send(client, invoice)
    assert out["state"] == "not_sent" and "No tax today" in out["problem"]
    assert stripe.invoices == {}
    _as_it_was(client, db_session, invoice)
    assert send(client, invoice)["state"] == "sent"


def test_a_customer_balance_at_stripe_is_refused(client, db_session, stripe, invoice):
    send_first = stripe.post_customers

    def owing(rest, params):
        customer = send_first(rest, params)
        customer["balance"] = -500
        return customer

    stripe.post_customers = owing
    out = send(client, invoice)
    assert out["state"] == "not_sent" and "customer balance" in out["problem"]
    _as_it_was(client, db_session, invoice)


def test_a_draft_that_adds_up_differently_is_never_final(
    client, db_session, stripe, invoice
):
    def tamper(at_stripe):
        at_stripe["total_excluding_tax"] += 100
        at_stripe["total"] += 100

    stripe.tamper = tamper
    out = send(client, invoice)
    assert out["state"] == "not_sent"
    assert "$276.00" in out["problem"] and "difference of $1.00" in out["problem"]
    assert stripe.posts("/finalize") == [] and stripe.invoices == {}
    _as_it_was(client, db_session, invoice)


def test_final_figures_that_differ_are_shown_and_not_posted(
    client, db_session, stripe, invoice
):
    def tamper(at_stripe):
        if at_stripe["status"] == "open":
            at_stripe["total_excluding_tax"] += 100
            at_stripe["total"] += 100

    stripe.tamper = tamper
    out = send(client, invoice)
    assert out["state"] == "mismatch" and "difference of $1.00" in out["problem"]
    assert out["books_pretax"] == "275.00" and out["stripe_pretax"] == "276.00"
    assert stripe.emailed == []
    assert balance(db_session, "1100") == Decimal("297.00")
    r = client.post(f"/api/invoices/{invoice['id']}/void")
    assert r.status_code == 409

    out = send(client, invoice, "cancel")
    assert out["state"] == "not_sent"
    assert stripe.only_invoice()["status"] == "void"
    _as_it_was(client, db_session, invoice)


def test_tax_not_worked_out_is_not_posted(client, db_session, stripe, invoice):
    def tamper(at_stripe):
        at_stripe["automatic_tax"] = {"enabled": True, "status": "failed"}

    stripe.tamper = tamper
    out = send(client, invoice)
    assert out["state"] == "mismatch" and "without working out" in out["problem"]
    assert balance(db_session, "2200") == Decimal("-22.00")


# ── refused here, before Stripe is asked ─────────────────────────────────────


def blocked(client, stripe, invoice):
    r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/send")
    assert r.status_code == 422, r.text
    assert stripe.requests == []
    said = r.json()["detail"]
    shown = client.get(f"/api/stripe-invoicing/invoices/{invoice['id']}").json()
    assert shown["blockers"] == said["reasons"]
    return said["message"]


def test_a_customer_with_nothing_filled_in_is_told_all_of_it(
    client, stripe, seed_accounts, goods
):
    bare = client.post("/api/customers", json={"name": "Bare"}).json()
    inv = make(client, bare, [{"item_id": goods["id"], "quantity": "1", "rate": "100"}])
    said = blocked(client, stripe, inv)
    assert "no email address" in said
    assert "no street, city, state and ZIP code" in said


def test_a_ship_to_without_its_zip(client, stripe, customer, goods):
    inv = make(
        client,
        customer,
        [{"item_id": goods["id"], "quantity": "1", "rate": "100"}],
        ship_address1="9 Pier Rd",
        ship_city="Springfield",
        ship_state="IL",
    )
    assert "Ship To address on this invoice has no ZIP code" in blocked(
        client, stripe, inv
    )


def test_a_negative_line(client, stripe, customer, goods):
    off = client.post(
        "/api/items",
        json={
            "name": "Trade discount",
            "item_type": "service",
            "rate": "-10",
            "allows_negative_price": True,
        },
    ).json()
    inv = make(
        client,
        customer,
        [
            {"item_id": goods["id"], "quantity": "1", "rate": "100"},
            {"item_id": off["id"], "quantity": "1", "rate": "-10"},
        ],
    )
    assert "line below zero" in blocked(client, stripe, inv)


def test_a_payment_already_applied(client, db_session, stripe, customer, invoice):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": customer["id"],
            "date": date.today().isoformat(),
            "amount": "10",
            "allocations": [{"invoice_id": invoice["id"], "amount": "10"}],
        },
    )
    assert r.status_code == 201, r.text
    assert "already applied" in blocked(client, stripe, invoice)


def test_an_invoice_already_sent(client, stripe, invoice):
    client.post(f"/api/invoices/{invoice['id']}/send")
    assert "already sent" in blocked(client, stripe, invoice)


def test_a_draft_is_posted_first(client, stripe, customer, goods):
    """A draft is not in the books, so there is nothing for what Stripe
    charges to post to: it is refused, and posted it goes."""
    draft = make(
        client,
        customer,
        [{"item_id": goods["id"], "quantity": "1", "rate": "100"}],
        status="draft",
    )
    assert look(client, draft)["status"] == "draft"
    assert "is a draft" in blocked(client, stripe, draft)
    r = client.post(f"/api/invoices/{draft['id']}/post")
    assert r.status_code == 200, r.text
    send(client, draft)
    assert look(client, draft)["stripe_invoice_number"]


def test_a_foreign_currency(client, stripe, customer, goods):
    inv = make(
        client,
        customer,
        [{"item_id": goods["id"], "quantity": "1", "rate": "100"}],
        currency="EUR",
        exchange_rate="1.1",
    )
    assert "US dollars" in blocked(client, stripe, inv)


def test_a_closed_period_and_a_future_date(
    client, db_session, stripe, customer, goods, invoice
):
    later = make(
        client,
        customer,
        [{"item_id": goods["id"], "quantity": "1", "rate": "100"}],
        date=(date.today() + timedelta(days=3)).isoformat(),
    )
    assert "dated in the future" in blocked(client, stripe, later)
    set_setting(db_session, "closing_date", date.today().isoformat())
    db_session.commit()
    assert "closed period" in blocked(client, stripe, invoice)


def test_turned_off_or_with_no_key(client, db_session, stripe, invoice):
    set_setting(db_session, "stripe_invoicing_key", "")
    db_session.commit()
    assert "No Stripe restricted key" in blocked(client, stripe, invoice)
    set_setting(db_session, "stripe_invoicing_enabled", "false")
    db_session.commit()
    r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/send")
    assert r.status_code == 422 and "turned off" in r.json()["detail"]["message"]


# ── locked once sent ─────────────────────────────────────────────────────────


def test_a_sent_invoice_is_locked(client, stripe, customer, invoice):
    send(client, invoice)
    n = invoice["id"]
    today = date.today().isoformat()
    paid = {
        "customer_id": customer["id"],
        "date": today,
        "amount": "10",
        "allocations": [{"invoice_id": n, "amount": "10"}],
    }
    batch = {
        "date": today,
        "allocations": [{"customer_id": customer["id"], "invoice_id": n, "amount": 5}],
    }
    for method, path, body in (
        ("PUT", f"/api/invoices/{n}", {"notes": "x"}),
        ("POST", f"/api/invoices/{n}/email", {"recipient": "a@b.example"}),
        ("POST", f"/api/invoices/{n}/write-off", {"date": today, "amount": "5"}),
        ("POST", "/api/payments", paid),
        ("POST", "/api/batch-payments", batch),
    ):
        r = client.request(method, path, json=body)
        assert r.status_code == 409, (path, r.status_code, r.text)
        assert "Stripe" in str(r.json()["detail"])
    r = client.post(
        "/api/invoices/write-offs",
        json={"date": today, "under": "1000", "invoice_ids": [n]},
    )
    assert "Stripe" in r.json()["skipped"][0]["reason"]


def test_a_credit_is_not_applied_to_it(client, stripe, customer, invoice, goods):
    send(client, invoice)
    memo = client.post(
        "/api/credit-memos",
        json={
            "customer_id": customer["id"],
            "date": date.today().isoformat(),
            "lines": [{"item_id": goods["id"], "quantity": "1", "rate": "5"}],
        },
    ).json()
    r = client.post(
        f"/api/credit-memos/{memo['id']}/apply",
        json={"invoice_id": invoice["id"], "amount": "5"},
    )
    assert r.status_code == 409 and "Stripe" in r.json()["detail"]


def test_no_late_fee_is_added(client, db_session, stripe, invoice):
    send(client, invoice)
    row = db_session.get(Invoice, invoice["id"])
    row.due_date = date.today() - timedelta(days=60)
    set_setting(db_session, "late_fee_enabled", "true")
    db_session.commit()
    assert client.post("/api/invoices/apply-late-fees").json()["applied"] == 0


def test_a_duplicate_has_its_pay_link_again(client, stripe, invoice):
    send(client, invoice)
    r = client.post(f"/api/invoices/{invoice['id']}/duplicate")
    assert r.status_code == 201, r.text
    copy = r.json()
    assert copy["no_online_payment"] is False and copy["payment_token"]
    assert copy["stripe_invoice_number"] is None


# ── void and write-off, both ways ────────────────────────────────────────────


def test_a_void_here_voids_it_there(client, db_session, stripe, invoice):
    send(client, invoice)
    r = client.post(f"/api/invoices/{invoice['id']}/void")
    assert r.status_code == 200 and r.json()["status"] == "void"
    assert stripe.only_invoice()["status"] == "void"
    assert balance(db_session, "1100") == 0 and balance(db_session, "2200") == 0


def test_a_void_stripe_did_not_make_is_not_made_here(client, stripe, invoice):
    send(client, invoice)
    stripe.unreachable("POST", "/void")
    r = client.post(f"/api/invoices/{invoice['id']}/void")
    assert r.status_code == 409 and "nothing was changed here" in r.json()["detail"]
    assert look(client, invoice)["status"] == "sent"
    # its answer lost, the void is found done
    stripe.lose_answer("POST", "/void")
    r = client.post(f"/api/invoices/{invoice['id']}/void")
    assert r.status_code == 200, r.text


def test_a_void_there_voids_it_here(client, db_session, stripe, invoice):
    send(client, invoice)
    stripe.only_invoice()["status"] = "void"
    out = send(client, invoice, "check")
    assert out["state"] == "void" and out["notices"] == []
    assert look(client, invoice)["status"] == "void"
    assert balance(db_session, "1100") == 0


def test_a_void_there_with_a_credit_note_names_the_credit_memo(
    client, db_session, stripe, invoice
):
    """Found with a restricted key against the sandbox: the notice sent the
    person looking for a payment when a credit note's memo was applied."""
    send(client, invoice)
    stripe.credit(stripe.only_invoice(), 5000, 0, pre=5000, taxed=[])
    assert send(client, invoice, "check")["notices"] == []
    memo = db_session.query(CreditMemo).one()
    stripe.only_invoice()["status"] = "void"
    out = send(client, invoice, "check")
    assert out["state"] == "void"
    assert out["notices"] == [
        "The invoice is void at Stripe and is still open here, because credit "
        f"memo {memo.memo_number} from a Stripe credit note is applied to it. "
        "Void it, then void the invoice."
    ]
    assert look(client, invoice)["status"] == "partial"
    # done as it says, and the next look has nothing to add
    assert client.post(f"/api/credit-memos/{memo.id}/void").status_code == 200
    assert client.post(f"/api/invoices/{invoice['id']}/void").status_code == 200
    assert send(client, invoice, "check")["notices"] == []
    assert balance(db_session, "1100") == 0 and balance(db_session, "2200") == 0


def test_a_write_off_here_marks_it_there(client, db_session, stripe, invoice):
    send(client, invoice)
    r = client.post(
        f"/api/invoices/{invoice['id']}/write-off",
        json={"date": date.today().isoformat()},
    )
    assert r.status_code == 201, r.text
    assert stripe.only_invoice()["status"] == "uncollectible"
    out = send(client, invoice, "check")
    assert db_session.query(CreditMemo).count() == 1
    assert "still in Sales Tax Payable" in out["remarks"][0]


def test_a_write_off_holds_no_lock_while_stripe_is_asked(
    client, stripe, invoice, monkeypatch
):
    """On SQLite the row's lock is the whole file's: held through a request
    to a slow Stripe, every other save would wait for it."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    import app.database as database

    send(client, invoice)
    locked = set()
    took = database.begin_write

    def begin_write(session):
        locked.add(id(session))
        took(session)

    def let_go(session):
        locked.discard(id(session))

    monkeypatch.setattr(database, "begin_write", begin_write)
    event.listen(Session, "after_commit", let_go)
    event.listen(Session, "after_rollback", let_go)
    answer, during = stripe.handle_request, []

    def handle_request(request):
        during.append(len(locked))
        return answer(request)

    monkeypatch.setattr(stripe, "handle_request", handle_request)
    try:
        r = client.post(
            f"/api/invoices/{invoice['id']}/write-off",
            json={"date": date.today().isoformat()},
        )
    finally:
        event.remove(Session, "after_commit", let_go)
        event.remove(Session, "after_rollback", let_go)
    assert r.status_code == 201, r.text
    assert during == [0]


def test_uncollectible_there_is_written_off_here_once(
    client, db_session, stripe, invoice
):
    send(client, invoice)
    stripe.only_invoice()["status"] = "uncollectible"
    send(client, invoice, "check")
    send(client, invoice, "check")
    (memo,) = db_session.query(CreditMemo).all()
    assert memo.is_write_off and memo.total == Decimal("287.50")
    assert balance(db_session, "1100") == 0


# ── money back ───────────────────────────────────────────────────────────────


def clearing(db):
    return balance(db, "1210")


def test_a_payment_lands_in_clearing_with_its_fee(client, db_session, stripe, invoice):
    send(client, invoice)
    paid = stripe.pay(stripe.only_invoice(), 28750, 864)
    out = send(client, invoice, "check")
    assert out["stripe_status"] == "paid" and out["notices"] == []
    assert look(client, invoice)["status"] == "paid"
    (payment,) = db_session.query(Payment).all()
    assert payment.reference == paid["id"] and payment.amount == Decimal("287.50")
    assert clearing(db_session) == Decimal("278.86")
    assert balance(db_session, "6210") == Decimal("8.64")
    send(client, invoice, "check")
    assert db_session.query(Payment).count() == 1


def test_payments_in_parts(client, db_session, stripe, invoice):
    send(client, invoice)
    yesterday = int((datetime.now() - timedelta(days=1)).timestamp())
    stripe.pay(stripe.only_invoice(), 10000, 320, when=yesterday)
    send(client, invoice, "check")
    assert look(client, invoice)["status"] == "partial"
    assert db_session.query(Payment).one().date == date.today() - timedelta(days=1)
    stripe.pay(stripe.only_invoice(), 18750, 574)
    send(client, invoice, "check")
    assert look(client, invoice)["status"] == "paid"
    assert clearing(db_session) == Decimal("287.50") - Decimal("8.94")


def test_a_payment_after_a_write_off_is_told_not_guessed(
    client, db_session, stripe, invoice
):
    send(client, invoice)
    stripe.only_invoice()["status"] = "uncollectible"
    send(client, invoice, "check")
    stripe.pay(stripe.only_invoice(), 28750, 864)
    out = send(client, invoice, "check")
    assert "was not recorded" in out["notices"][0]
    assert db_session.query(Payment).count() == 0
    memo = db_session.query(CreditMemo).one()
    assert client.post(f"/api/credit-memos/{memo.id}/void").status_code == 200
    out = send(client, invoice, "check")
    assert out["notices"] == [] and clearing(db_session) == Decimal("278.86")


def test_a_fee_not_known_yet_waits(client, db_session, stripe, invoice):
    send(client, invoice)
    paid = stripe.pay(stripe.only_invoice(), 28750, 864)
    charge = stripe.intents[paid["payment"]["payment_intent"]]["latest_charge"]
    entry, charge["balance_transaction"] = charge["balance_transaction"], None
    assert "not said its fee" in send(client, invoice, "check")["notices"][0]
    charge["balance_transaction"] = entry
    assert send(client, invoice, "check")["notices"] == []
    assert clearing(db_session) == Decimal("278.86")


def test_a_failed_payment_is_told(client, stripe, invoice):
    send(client, invoice)
    at_stripe = stripe.only_invoice()
    stripe.intents["pi_x"] = {
        "id": "pi_x",
        "last_payment_error": {"message": "Your card was declined."},
    }
    stripe.payments["inpay_x"] = {
        "id": "inpay_x",
        "invoice": at_stripe["id"],
        "status": "open",
        "payment": {"type": "payment_intent", "payment_intent": "pi_x"},
    }
    out = send(client, invoice, "check")
    assert out["notices"] == [
        "The customer's last try to pay failed. Your card was declined."
    ]


def test_paid_outside_stripe_is_entered_by_a_person(
    client, db_session, stripe, customer, invoice
):
    send(client, invoice)
    at_stripe = stripe.only_invoice()
    at_stripe.update(status="paid", amount_paid_off_stripe=28750)
    out = send(client, invoice, "check")
    assert "Receive Payment" in out["notices"][0]
    r = client.post(
        "/api/payments",
        json={
            "customer_id": customer["id"],
            "date": date.today().isoformat(),
            "amount": "287.50",
            "allocations": [{"invoice_id": invoice["id"], "amount": "287.50"}],
        },
    )
    assert r.status_code == 201, r.text
    assert send(client, invoice, "check")["notices"] == []


def test_a_refund_without_a_credit_note_gives_its_share_of_the_tax_back(
    client, db_session, stripe, invoice
):
    """As Stripe Tax does it: $12.50 of $287.50 is tax, so $2.17 of $50.00."""
    send(client, invoice)
    paid = stripe.pay(stripe.only_invoice(), 28750, 864)
    send(client, invoice, "check")
    first = stripe.refund(paid, 5000, fee=25)
    assert send(client, invoice, "check")["notices"] == []
    send(client, invoice, "check")
    (memo,) = db_session.query(CreditMemo).all()
    assert (memo.total, memo.balance_remaining) == (50, 0)
    assert memo.tax_amount == Decimal("2.17")
    # the first fee stays spent, and the refund's own is added to it
    assert balance(db_session, "6210") == Decimal("8.89")
    assert clearing(db_session) == Decimal("278.86") - Decimal("50.25")
    assert balance(db_session, "2200") == Decimal("-10.33")
    assert balance(db_session, "1100") == 0
    (row,) = [r for r in _report(client, "accrual")["items"] if r["tax_amount"] < 0]
    assert row["taxable"] == -34.78 and row["tax_worked_out_by"] == "Stripe Tax"

    # a credit note made for that refund afterwards is the same event
    note = stripe.credit(stripe.only_invoice(), 4783, 217, refunds=[first])
    assert send(client, invoice, "check")["notices"] == []
    note["total_excluding_tax"] = 5000
    lines, note["lines"] = note["lines"], []
    assert send(client, invoice, "check")["notices"] == []
    note["lines"] = lines
    assert "Enter the difference" in send(client, invoice, "check")["notices"][0]
    stripe.credit_notes.clear()

    # the rest of the money takes the rest of the tax, to the cent
    stripe.refund(paid, 23750)
    send(client, invoice, "check")
    assert db_session.query(CreditMemo).count() == 2
    assert balance(db_session, "2200") == 0


def test_a_dispute_that_comes_later_is_told_and_stays_told(client, stripe, invoice):
    send(client, invoice)
    paid = stripe.pay(stripe.only_invoice(), 28750, 864)
    assert send(client, invoice, "check")["notices"] == []
    stripe.intents[paid["payment"]["payment_intent"]]["latest_charge"][
        "disputed"
    ] = True
    for _ in range(2):
        assert "disputed" in send(client, invoice, "check")["notices"][0]


def test_a_credit_note_with_a_refund_gives_its_tax_back(
    client, db_session, stripe, invoice
):
    send(client, invoice)
    at_stripe = stripe.only_invoice()
    paid = stripe.pay(at_stripe, 28750, 864)
    refund = stripe.refund(paid, 10625)
    stripe.credit(at_stripe, 10000, 625, refunds=[refund])
    out = send(client, invoice, "check")
    assert out["notices"] == []
    send(client, invoice, "check")
    (memo,) = db_session.query(CreditMemo).all()
    assert (memo.subtotal, memo.tax_amount) == (Decimal("100.00"), Decimal("6.25"))
    assert sum(ln.amount for ln in memo.lines) == Decimal("100.00")
    assert balance(db_session, "2200") == Decimal("-6.25")
    assert balance(db_session, "1100") == 0
    assert clearing(db_session) == Decimal("172.61")


def test_a_credit_note_before_payment_lowers_what_is_owed(
    client, db_session, stripe, invoice
):
    send(client, invoice)
    stripe.credit(stripe.only_invoice(), 10000, 625, pre=10625)
    send(client, invoice, "check")
    assert Decimal(look(client, invoice)["balance_due"]) == Decimal("181.25")
    assert balance(db_session, "1100") == Decimal("181.25")


def test_a_credit_note_for_an_amount_gives_its_share_of_the_tax_back(
    client, db_session, stripe, invoice
):
    """Stripe's answer shows no tax on one, and Stripe Tax divides it."""
    send(client, invoice)
    stripe.credit(stripe.only_invoice(), 5000, 0, pre=5000, taxed=[])
    assert send(client, invoice, "check")["notices"] == []
    (memo,) = db_session.query(CreditMemo).all()
    assert (memo.total, memo.tax_amount) == (50, Decimal("2.17"))
    assert balance(db_session, "2200") == Decimal("-10.33")
    assert balance(db_session, "1100") == Decimal("237.50")


@pytest.mark.parametrize("with_note", [True, False])
def test_a_refund_that_fails_later_is_told(client, stripe, invoice, with_note):
    send(client, invoice)
    at_stripe = stripe.only_invoice()
    paid = stripe.pay(at_stripe, 28750, 864)
    refund = stripe.refund(paid, 10625)
    if with_note:
        stripe.credit(at_stripe, 10000, 625, refunds=[refund])
    assert send(client, invoice, "check")["notices"] == []
    refund["status"] = "failed"
    (told,) = send(client, invoice, "check")["notices"]
    assert ("credit note stands" in told) is with_note


def test_a_credit_note_over_two_rates_counts_what_each_line_was_taxed_on(
    client, stripe, invoice
):
    send(client, invoice)
    at_stripe = stripe.only_invoice()
    stripe.credit(at_stripe, 13000, 655, pre=13655, taxed=[(625, 10000), (30, 3000)])
    send(client, invoice, "check")
    (row,) = [r for r in _report(client, "accrual")["items"] if r["tax_amount"] < 0]
    assert row["taxable"] == -130.0


def test_a_pending_refund_waits_and_a_failed_one_is_told(
    client, db_session, stripe, invoice
):
    send(client, invoice)
    paid = stripe.pay(stripe.only_invoice(), 28750, 864)
    refund = stripe.refund(paid, 5000, status="pending")
    send(client, invoice, "check")
    assert db_session.query(CreditMemo).count() == 0
    refund["status"] = "succeeded"
    send(client, invoice, "check")
    refund["status"] = "failed"
    assert "failed later" in send(client, invoice, "check")["notices"][0]


def test_a_check_that_fails_halfway_says_so(client, stripe, invoice):
    send(client, invoice)
    stripe.pay(stripe.only_invoice(), 28750, 864)
    stripe.unreachable("GET", "/credit_notes")
    out = send(client, invoice, "check")
    assert "could not be asked about everything" in out["notices"][0]
    assert look(client, invoice)["status"] == "paid"
    assert send(client, invoice, "check")["notices"] == []


# ── on the sales tax report ──────────────────────────────────────────────────


def _report(client, basis):
    day = date.today()
    r = client.get(
        f"/api/reports/sales-tax?start_date={day}&end_date={day}&basis={basis}"
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_the_sales_tax_report_marks_stripes_tax(
    client, db_session, stripe, customer, goods, invoice
):
    make(client, customer, [{"item_id": goods["id"], "quantity": "1", "rate": "100"}])
    send(client, invoice)
    data = _report(client, "accrual")
    theirs, ours = data["items"]
    assert theirs["tax_worked_out_by"] == "Stripe Tax"
    assert theirs["tax_rate"] is None
    # what Stripe taxed: the goods, not the labor ticked Taxable here
    assert (theirs["taxable"], theirs["tax_amount"]) == (200.0, 12.5)
    assert ours["tax_worked_out_by"] is None and ours["tax_rate"] == 0.08
    assert data["total_tax"] == 20.5
    assert balance(db_session, "2200") == Decimal("-20.50")

    stripe.pay(stripe.only_invoice(), 28750, 864)
    send(client, invoice, "check")
    (row,) = _report(client, "cash")["items"]
    assert (row["taxable"], row["tax_amount"]) == (200.0, 12.5)
    assert row["tax_worked_out_by"] == "Stripe Tax"
    day = date.today()
    csv = client.get(f"/api/reports/sales-tax/csv?start_date={day}&end_date={day}")
    assert "Stripe Tax" in csv.text
    pdf = client.get(f"/api/invoices/{invoice['id']}/print-preview").text
    assert "Tax</td>" in pdf and stripe.only_invoice()["number"] in pdf


# ── on the hour, and by webhook ──────────────────────────────────────────────


def test_check_all_reads_every_open_invoice(client, db_session, stripe, invoice):
    send(client, invoice)
    stripe.pay(stripe.only_invoice(), 28750, 864)
    out = client.post("/api/stripe-invoicing/check-all").json()
    assert out == {"checked": 1, "problems": []}
    assert look(client, invoice)["status"] == "paid"


@pytest.mark.parametrize("trouble", ["unreachable", "refused"])
def test_a_round_ends_when_stripe_does_not_answer(
    client, stripe, customer, goods, trouble
):
    lines = [{"item_id": goods["id"], "quantity": "1", "rate": "100"}]
    for _ in range(3):
        send(client, make(client, customer, lines))
    if trouble == "unreachable":
        stripe.unreachable("GET", "")
    else:
        stripe.key = make_key()
    asked = len(stripe.requests)
    out = client.post("/api/stripe-invoicing/check-all").json()
    assert out["checked"] == 1 and len(out["problems"]) == 1
    assert len(stripe.requests) == asked + 1


def test_the_hourly_round(client, stripe, invoice, TestSession, monkeypatch):
    import app.database as database
    from app.services import scheduler

    monkeypatch.setattr(database, "SessionLocal", TestSession)
    send(client, invoice)
    asked = len(stripe.requests)
    # it waits for a sign-in when the company has a password
    monkeypatch.setattr(scheduler, "_signed_in_as", None)
    stripe_invoicing_schedule.run_once()
    assert len(stripe.requests) == asked
    monkeypatch.setattr(scheduler, "_signed_in_as", "operator")
    stripe_invoicing_schedule.run_once()
    assert len(stripe.requests) > asked


def test_a_key_of_the_other_kind_asks_nothing(client, db_session, stripe, invoice):
    send(client, invoice)
    set_setting(db_session, "stripe_invoicing_key", make_key("live"))
    db_session.commit()
    asked = len(stripe.requests)
    out = client.post("/api/stripe-invoicing/check-all").json()
    assert out["checked"] == 0 and "test key" in out["problems"][0]["problem"]
    assert len(stripe.requests) == asked


def _webhook(client, db_session, monkeypatch, kind, thing):
    import stripe as sdk

    set_setting(db_session, "stripe_webhook_secret", make_key())
    db_session.commit()
    event = {"type": kind, "data": {"object": thing}}
    monkeypatch.setattr(sdk.Webhook, "construct_event", lambda *a, **k: event)
    r = client.post("/api/payments/stripe/webhook", content=b"{}")
    assert r.status_code == 200, r.text
    return r.json()["status"]


def test_a_webhook_only_says_which_invoice_to_ask_about(
    client, db_session, stripe, invoice, monkeypatch
):
    send(client, invoice)
    at_stripe = stripe.only_invoice()
    said = {"id": at_stripe["id"], "status": "paid", "amount_paid": 28750}
    assert _webhook(client, db_session, monkeypatch, "invoice.paid", said) == "checked"
    # Stripe, asked, says it is open: the event's own words changed nothing
    assert look(client, invoice)["status"] == "sent"
    stripe.pay(at_stripe, 28750, 864)
    _webhook(client, db_session, monkeypatch, "invoice.paid", said)
    assert look(client, invoice)["status"] == "paid"
    other = {"id": "in_other"}
    assert _webhook(client, db_session, monkeypatch, "invoice.paid", other) == "ignored"


def test_a_company_with_nothing_at_stripe_asks_nothing(client, stripe, invoice):
    assert stripe_invoicing_sync is not None
    assert client.post("/api/stripe-invoicing/check-all").json()["checked"] == 0
    stripe_invoicing_schedule.run_once()
    assert stripe.requests == []


def test_no_entry_is_left_out_of_balance(client, db_session, stripe, invoice):
    send(client, invoice)
    paid = stripe.pay(stripe.only_invoice(), 28750, 864)
    stripe.refund(paid, 28750)
    send(client, invoice, "check")
    for entry in db_session.query(Transaction):
        assert sum(ln.debit - ln.credit for ln in entry.lines) == 0
