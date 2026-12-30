"""A signed payment event records a payment only on the invoice whose
checkout this company file opened under the event's id, only when the
provider says it is paid, and only in US dollars, the currency every checkout
is opened in. A signed event that is not one of ours is answered as ignored
(a 2xx), so the provider does not send it again. The Stripe key goes with
each call and is never set on the SDK's module. The webhook body is capped.

Everything here is built offline: the Stripe events are signed with a secret
made up for the run, and PayPal's and Square's answers are doubles.
"""

import ast
import hashlib
import hmac
import json
import secrets
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.contacts import Customer
from app.models.invoices import Invoice, InvoiceStatus
from app.models.payments import Payment
from app.routes.provider_payments import WEBHOOK_BODY_LIMIT
from app.services.payments import paypal as pp
from app.services.payments import square as sq
from app.services.payments import stripe as st
from app.services.settings_service import set_setting
from tests.made_up import signing_secret, stripe_key

APP = Path(__file__).resolve().parent.parent / "app"


def _invoice(db, number, provider=None, external_id=None, legacy_session=None):
    customer = Customer(name=f"Customer {number}", is_active=True)
    db.add(customer)
    db.flush()
    inv = Invoice(
        invoice_number=number,
        customer_id=customer.id,
        date=date(2026, 7, 1),
        status=InvoiceStatus.SENT,
        subtotal=Decimal("200.00"),
        tax_rate=Decimal("0"),
        tax_amount=Decimal("0"),
        total=Decimal("200.00"),
        amount_paid=Decimal("0"),
        balance_due=Decimal("200.00"),
        payment_token=secrets.token_urlsafe(16),
        checkout_provider=provider,
        checkout_external_id=external_id,
        stripe_checkout_session_id=legacy_session,
    )
    db.add(inv)
    db.commit()
    return inv


def _nothing_recorded(db, inv):
    db.expire_all()
    assert db.query(Payment).count() == 0
    assert db.get(Invoice, inv.id).balance_due == Decimal("200.00")


# ── Stripe ───────────────────────────────────────────────────────────────


@pytest.fixture
def stripe_secret(db_session, seed_accounts):
    secret = signing_secret()
    for key, value in {
        "stripe_enabled": "true",
        "stripe_secret_key": stripe_key(),
        "stripe_webhook_secret": secret,
    }.items():
        set_setting(db_session, key, value)
    db_session.commit()
    return secret


def _session(session_id, invoice_id=None, **changes):
    session = {
        "id": session_id,
        "object": "checkout.session",
        "amount_total": 20000,
        "currency": "usd",
        "payment_status": "paid",
        "status": "complete",
        "metadata": {} if invoice_id is None else {"invoice_id": str(invoice_id)},
    }
    session.update(changes)
    return session


def _post_stripe(client, secret, session, path="/api/payments/stripe/webhook"):
    """A checkout.session.completed event, signed the way Stripe signs."""
    body = json.dumps(
        {
            "id": "evt_" + secrets.token_hex(8),
            "object": "event",
            "type": "checkout.session.completed",
            "data": {"object": session},
        }
    ).encode()
    stamp = str(int(time.time()))
    mac = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256)
    return client.post(
        path,
        content=body,
        headers={"stripe-signature": f"t={stamp},v1={mac.hexdigest()}"},
    )


def test_stripe_event_of_the_stored_checkout_is_recorded(
    client, db_session, stripe_secret
):
    inv = _invoice(db_session, "CK-1", "stripe", "cs_ours_1")

    resp = _post_stripe(client, stripe_secret, _session("cs_ours_1", inv.id))

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "payment_recorded"
    payment = db_session.query(Payment).filter_by(reference="cs_ours_1").one()
    assert payment.amount == Decimal("200.00")
    # the same event again changes nothing
    again = _post_stripe(client, stripe_secret, _session("cs_ours_1", inv.id))
    assert again.json()["status"] == "already_processed"
    assert db_session.query(Payment).count() == 1


def test_stripe_event_of_the_mirrored_session_column_is_recorded(
    client, db_session, stripe_secret
):
    """An invoice whose checkout predates the provider columns holds its
    session id in the Stripe column only."""
    inv = _invoice(db_session, "CK-2", legacy_session="cs_ours_2")

    resp = _post_stripe(client, stripe_secret, _session("cs_ours_2", inv.id))

    assert resp.json()["status"] == "payment_recorded"


def test_stripe_event_of_a_checkout_not_opened_here_is_ignored(
    client, db_session, stripe_secret
):
    """The event names an invoice id that exists here, and its session is
    not the checkout stored on that invoice (or on any)."""
    inv = _invoice(db_session, "CK-3", "stripe", "cs_ours_3")
    bare = _invoice(db_session, "CK-3B")

    for named in (inv, bare):
        resp = _post_stripe(client, stripe_secret, _session("cs_other", named.id))
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)


def test_stripe_event_of_an_earlier_checkout_of_the_same_invoice_is_recorded(
    client, db_session, stripe_secret
):
    """Pay pressed twice opens two checkouts, and the invoice keeps the
    second one's id. The payer who pays in the first tab has paid this
    invoice: the session carries the invoice's id and its own token."""
    inv = _invoice(db_session, "CK-3C", "stripe", "cs_second")
    earlier = _session("cs_first", inv.id)
    earlier["metadata"]["payment_token"] = inv.payment_token

    resp = _post_stripe(client, stripe_secret, earlier)

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "payment_recorded"
    payment = db_session.query(Payment).filter_by(reference="cs_first").one()
    assert payment.amount == Decimal("200.00")


def test_stripe_event_with_another_invoices_token_is_ignored(
    client, db_session, stripe_secret
):
    """The id of one invoice with the token of another, or with a token no
    invoice here has (another company file's invoice of the same number),
    is no checkout of this file's."""
    inv = _invoice(db_session, "CK-3D", "stripe", "cs_ours_3d")
    other = _invoice(db_session, "CK-3E")

    for token in (other.payment_token, secrets.token_urlsafe(16), ""):
        session = _session("cs_elsewhere", inv.id)
        session["metadata"]["payment_token"] = token
        resp = _post_stripe(client, stripe_secret, session)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)


def test_stripe_event_naming_another_invoice_than_its_checkout_is_ignored(
    client, db_session, stripe_secret
):
    inv = _invoice(db_session, "CK-4", "stripe", "cs_ours_4")
    other = _invoice(db_session, "CK-4B")

    resp = _post_stripe(client, stripe_secret, _session("cs_ours_4", other.id))

    assert resp.status_code == 200
    assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)
    _nothing_recorded(db_session, other)


@pytest.mark.parametrize(
    "changes",
    [
        {"payment_status": "unpaid"},
        {"payment_status": "no_payment_required"},
        {"payment_status": None},
        {"currency": "eur"},
        {"currency": None},
    ],
)
def test_stripe_event_not_paid_or_not_in_usd_is_ignored(
    client, db_session, stripe_secret, changes
):
    inv = _invoice(db_session, "CK-5", "stripe", "cs_ours_5")

    resp = _post_stripe(client, stripe_secret, _session("cs_ours_5", inv.id, **changes))

    assert resp.status_code == 200
    assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)


@pytest.mark.parametrize(
    "metadata", [None, {}, {"order": "A-17"}, {"invoice_id": "seventeen"}]
)
def test_stripe_event_without_our_metadata_is_ignored_not_an_error(
    client, db_session, stripe_secret, metadata
):
    """A checkout completed in the same Stripe account outside this app (a
    Payment Link, another tool) arrives signed and without the invoice id
    this app sets. It is answered 200, so Stripe does not retry it."""
    inv = _invoice(db_session, "CK-6", "stripe", "cs_ours_6")

    resp = _post_stripe(client, stripe_secret, _session("cs_ours_6", metadata=metadata))

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)


def test_stripe_event_with_a_wrong_signature_is_still_refused(
    client, db_session, stripe_secret
):
    inv = _invoice(db_session, "CK-7", "stripe", "cs_ours_7")

    resp = _post_stripe(client, signing_secret(), _session("cs_ours_7", inv.id))

    assert resp.status_code == 400
    _nothing_recorded(db_session, inv)


@pytest.mark.parametrize(
    "path", ["/api/payments/stripe/webhook", "/api/stripe/webhook"]
)
def test_webhook_body_over_the_limit_is_413(client, stripe_secret, path):
    resp = client.post(
        path,
        content=b" " * (WEBHOOK_BODY_LIMIT + 1),
        headers={"stripe-signature": "t=1,v1=00"},
    )
    assert resp.status_code == 413


def test_webhook_body_at_the_limit_reaches_the_signature_check(client, stripe_secret):
    resp = client.post(
        "/api/payments/stripe/webhook",
        content=b" " * WEBHOOK_BODY_LIMIT,
        headers={"stripe-signature": "t=1,v1=00"},
    )
    assert resp.status_code == 400


def _paid_session_poll(monkeypatch, session):
    monkeypatch.setattr(
        st.stripe.checkout.Session, "retrieve", lambda ext, api_key=None: session
    )


def test_check_status_records_on_the_invoice_asked_about(
    client, db_session, stripe_secret, monkeypatch
):
    inv = _invoice(db_session, "CK-8", "stripe", "cs_ours_8")
    _paid_session_poll(monkeypatch, _session("cs_ours_8", inv.id))

    resp = client.post(f"/api/payments/stripe/check-status/{inv.id}")

    assert resp.json()["status"] == "payment_recorded"
    assert db_session.query(Payment).filter_by(reference="cs_ours_8").count() == 1


def test_check_status_refuses_a_checkout_that_names_another_invoice(
    client, db_session, stripe_secret, monkeypatch
):
    inv = _invoice(db_session, "CK-9", "stripe", "cs_ours_9")
    other = _invoice(db_session, "CK-9B")
    _paid_session_poll(monkeypatch, _session("cs_ours_9", other.id))

    resp = client.post(f"/api/payments/stripe/check-status/{inv.id}")

    assert resp.status_code == 200
    assert resp.json()["status"] == "ignored"
    _nothing_recorded(db_session, inv)
    _nothing_recorded(db_session, other)


def test_return_to_the_pay_page_refuses_a_checkout_naming_another_invoice(
    unauthed_client, db_session, stripe_secret, monkeypatch
):
    inv = _invoice(db_session, "CK-10", "stripe", "cs_ours_10")
    other = _invoice(db_session, "CK-10B")
    _paid_session_poll(monkeypatch, _session("cs_ours_10", other.id))

    resp = unauthed_client.get(
        f"/pay/{inv.payment_token}?status=success&provider=stripe"
    )

    assert resp.status_code == 200
    assert "Payment received" not in resp.text
    _nothing_recorded(db_session, inv)
    _nothing_recorded(db_session, other)


def test_check_status_does_not_record_a_session_paid_in_another_currency(
    client, db_session, stripe_secret, monkeypatch
):
    inv = _invoice(db_session, "CK-11", "stripe", "cs_ours_11")
    _paid_session_poll(monkeypatch, _session("cs_ours_11", inv.id, currency="eur"))

    resp = client.post(f"/api/payments/stripe/check-status/{inv.id}")

    assert resp.json() == {"status": "not_paid", "provider_status": "unknown"}
    _nothing_recorded(db_session, inv)


# ── The Stripe key goes with each call ───────────────────────────────────


def test_stripe_key_is_passed_per_call_and_never_set_on_the_module(monkeypatch):
    """Two company files on one server each have a key; a key set on the
    SDK's module would be shared by every request in the process."""
    keys = [stripe_key(), stripe_key()]
    seen = []

    class _Made:
        id = "cs_made"
        url = "https://checkout.example/cs_made"

    def create(api_key=None, **kw):
        seen.append(("create", api_key))
        return _Made()

    def retrieve_session(ext, api_key=None):
        seen.append(("session", api_key))
        return _session(ext, 42, payment_intent="pi_1")

    def retrieve_intent(pi, api_key=None, expand=None):
        seen.append(("intent", api_key))
        return {"latest_charge": {"balance_transaction": {"fee": 610}}}

    monkeypatch.setattr(st.stripe.checkout.Session, "create", create)
    monkeypatch.setattr(st.stripe.checkout.Session, "retrieve", retrieve_session)
    monkeypatch.setattr(st.stripe.PaymentIntent, "retrieve", retrieve_intent)
    assert st.stripe.api_key is None

    class _Inv:
        id = 42
        invoice_number = "1042"
        balance_due = Decimal("200.00")
        payment_token = secrets.token_urlsafe(16)
        customer = None
        is_pledge = False

    provider = st.StripeProvider()
    for key in keys:
        settings = {"stripe_secret_key": key, "stripe_clearing_enabled": "true"}
        provider.create_checkout(_Inv(), settings, "https://books.example")
        result = provider.poll_status("cs_made", settings)
        assert result.status == "paid" and result.fee == Decimal("6.10")
        assert st.stripe.api_key is None

    assert seen == [
        (call, key) for key in keys for call in ("create", "session", "intent")
    ]


def test_no_code_assigns_the_stripe_module_key():
    assigned = []
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            targets = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                targets = [node.target]
            for target in targets:
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr == "api_key"
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "stripe"
                ):
                    assigned.append(f"{path.relative_to(APP)}:{node.lineno}")
    assert assigned == []


# ── PayPal ───────────────────────────────────────────────────────────────


class _Answer:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = ""

    def json(self):
        return self._payload


def _paypal_settings():
    return {
        "paypal_enabled": "true",
        "paypal_environment": "sandbox",
        "paypal_client_id": secrets.token_hex(8),
        "paypal_client_secret": secrets.token_urlsafe(16),
        "paypal_webhook_id": "WH-" + secrets.token_hex(4),
    }


@pytest.fixture
def paypal_on(db_session, seed_accounts, monkeypatch):
    settings = _paypal_settings()
    for key, value in settings.items():
        set_setting(db_session, key, value)
    db_session.commit()
    pp._token_cache.clear()

    def send(req, **kw):
        if req["url"].endswith("/v1/oauth2/token"):
            return _Answer(200, {"access_token": "t", "expires_in": 3600})
        return _Answer(200, {"verification_status": "SUCCESS"})

    monkeypatch.setattr(pp._http, "send", send)
    yield settings
    pp._token_cache.clear()


def _capture_event(order_id, named, **changes):
    resource = {
        "id": "CAP-" + secrets.token_hex(4),
        "status": "COMPLETED",
        "amount": {"value": "200.00", "currency_code": "USD"},
        "custom_id": named,
        "supplementary_data": {"related_ids": {"order_id": order_id}},
    }
    resource.update(changes)
    return json.dumps(
        {"event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": resource}
    ).encode()


def test_paypal_event_of_the_stored_order_is_recorded(client, db_session, paypal_on):
    inv = _invoice(db_session, "PP-1", "paypal", "ORDER-OURS-1")

    resp = client.post(
        "/api/payments/paypal/webhook",
        content=_capture_event("ORDER-OURS-1", str(inv.id)),
    )

    assert resp.json()["status"] == "payment_recorded"
    assert db_session.query(Payment).filter_by(reference="ORDER-OURS-1").count() == 1


def test_paypal_event_of_an_order_not_opened_here_is_ignored(
    client, db_session, paypal_on
):
    inv = _invoice(db_session, "PP-2", "paypal", "ORDER-OURS-2")
    other = _invoice(db_session, "PP-2B")

    for order_id, named in (("ORDER-OTHER", inv), ("ORDER-OURS-2", other)):
        resp = client.post(
            "/api/payments/paypal/webhook",
            content=_capture_event(order_id, str(named.id)),
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)
    _nothing_recorded(db_session, other)


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": {"value": "200.00", "currency_code": "EUR"}},
        {"amount": {"value": "200.00"}},
        {"amount": {"value": "NaN", "currency_code": "USD"}},
        {"amount": {"value": "two hundred", "currency_code": "USD"}},
        {"amount": None},
        {"status": "PENDING"},
        {"custom_id": "order A-17"},
    ],
)
def test_paypal_event_not_completed_not_in_usd_or_not_ours_is_ignored(
    client, db_session, paypal_on, changes
):
    inv = _invoice(db_session, "PP-3", "paypal", "ORDER-OURS-3")

    resp = client.post(
        "/api/payments/paypal/webhook",
        content=_capture_event("ORDER-OURS-3", str(inv.id), **changes),
    )

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)


def test_paypal_poll_does_not_report_an_order_captured_in_another_currency(
    monkeypatch,
):
    settings = _paypal_settings()
    pp._token_cache.clear()
    order = {
        "id": "ORDER-P",
        "status": "COMPLETED",
        "purchase_units": [
            {
                "custom_id": "42",
                "payments": {
                    "captures": [
                        {
                            "status": "COMPLETED",
                            "amount": {"value": "200.00", "currency_code": "EUR"},
                        }
                    ]
                },
            }
        ],
    }

    def send(req, **kw):
        if req["url"].endswith("/v1/oauth2/token"):
            return _Answer(200, {"access_token": "t", "expires_in": 3600})
        return _Answer(200, order)

    monkeypatch.setattr(pp._http, "send", send)
    try:
        result = pp.PayPalProvider().poll_status("ORDER-P", settings)
    finally:
        pp._token_cache.clear()

    assert result.status == "unknown" and result.amount is None


# ── Square ───────────────────────────────────────────────────────────────


def _square_settings():
    return {
        "square_enabled": "true",
        "square_environment": "sandbox",
        "square_access_token": secrets.token_urlsafe(16),
        "square_location_id": "L" + secrets.token_hex(4),
        "square_webhook_signature_key": secrets.token_urlsafe(16),
        "square_notification_url": "https://books.example/api/payments/square/webhook",
    }


def _square_event(order_id, currency="USD"):
    return json.dumps(
        {
            "type": "payment.updated",
            "data": {
                "object": {
                    "payment": {
                        "id": "PAY-" + secrets.token_hex(4),
                        "status": "COMPLETED",
                        "order_id": order_id,
                        "amount_money": {"amount": 20000, "currency": currency},
                    }
                }
            },
        }
    ).encode()


def _post_square(client, settings, body):
    signature = sq.webhook_signature(
        settings["square_webhook_signature_key"],
        settings["square_notification_url"],
        body,
    )
    return client.post(
        "/api/payments/square/webhook",
        content=body,
        headers={"x-square-hmacsha256-signature": signature},
    )


@pytest.fixture
def square_on(db_session, seed_accounts):
    settings = _square_settings()
    for key, value in settings.items():
        set_setting(db_session, key, value)
    db_session.commit()
    return settings


def test_square_event_is_recorded_only_for_an_order_this_provider_opened(
    client, db_session, square_on
):
    ours = _invoice(db_session, "SQ-1", "square", "ORDER-SQ-1")
    # the same id stored for another provider's checkout is not Square's
    elsewhere = _invoice(db_session, "SQ-1B", "paypal", "ORDER-SQ-1B")

    resp = _post_square(client, square_on, _square_event("ORDER-SQ-1B"))
    assert resp.status_code == 200
    assert resp.json() == {"status": "ignored"}
    resp = _post_square(client, square_on, _square_event("ORDER-UNKNOWN"))
    assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, elsewhere)

    resp = _post_square(client, square_on, _square_event("ORDER-SQ-1"))
    assert resp.json()["status"] == "payment_recorded"
    db_session.expire_all()
    assert db_session.get(Invoice, ours.id).balance_due == Decimal("0.00")


def test_square_event_in_another_currency_is_ignored(client, db_session, square_on):
    inv = _invoice(db_session, "SQ-2", "square", "ORDER-SQ-2")

    resp = _post_square(client, square_on, _square_event("ORDER-SQ-2", "CAD"))

    assert resp.status_code == 200
    assert resp.json() == {"status": "ignored"}
    _nothing_recorded(db_session, inv)


def test_square_poll_does_not_report_an_order_paid_in_another_currency(monkeypatch):
    order = {
        "id": "ORDER-SQ-3",
        "state": "COMPLETED",
        "total_money": {"amount": 20000, "currency": "CAD"},
    }
    monkeypatch.setattr(
        sq._http, "send", lambda req, **kw: _Answer(200, {"order": order})
    )

    result = sq.SquareProvider().poll_status("ORDER-SQ-3", _square_settings())

    assert result.status == "unknown" and result.amount is None
