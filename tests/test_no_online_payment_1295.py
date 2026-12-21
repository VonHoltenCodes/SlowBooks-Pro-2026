"""No online payment (#1295): an invoice paid some other way can be kept off
online payment. It holds no pay token, so no pay link is read or made for
it, the public /pay/ page and the checkout cannot reach it, and its emails
carry no Pay Online link. A payment entered in the app or through the API
applies to it by its invoice id as on any invoice. Off by default, and an
invoice there was before keeps the link it has."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.models.invoices import Invoice

LINE = {"description": "Consulting", "quantity": 1, "rate": 250}


def _invoice(client, customer_id, **extra):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": customer_id,
            "date": "2026-11-02",
            "tax_rate": 0,
            "lines": [LINE],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(client, role, label):
    """A client signed in by an API token of the role (the neighbouring
    tests' pattern: the token is the one /api/tokens hands back)."""
    from app.main import app

    r = client.post("/api/tokens", json={"label": label, "role": role})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def _token(db_session, invoice_id):
    db_session.expire_all()
    return db_session.get(Invoice, invoice_id).payment_token


def test_off_by_default_and_an_ordinary_invoice_keeps_its_link(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id)
    assert inv["no_online_payment"] is False
    assert inv["payment_token"]
    r = client.get(f"/api/payments/payment-link/{inv['id']}")
    assert r.status_code == 200
    assert f"/pay/{inv['payment_token']}" in r.json()["url"]


def test_a_new_invoice_kept_off_online_payment_has_no_token(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, no_online_payment=True)
    assert inv["no_online_payment"] is True
    assert inv["payment_token"] is None
    assert _token(db_session, inv["id"]) is None
    # the read answers it too
    got = client.get(f"/api/invoices/{inv['id']}").json()
    assert got["no_online_payment"] is True and got["payment_token"] is None


def test_the_payment_link_is_refused_as_a_missing_invoice_is(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, no_online_payment=True)
    missing = client.get("/api/payments/payment-link/999999")
    assert missing.status_code == 404
    for call in (client.get, client.post):
        r = call(f"/api/payments/payment-link/{inv['id']}")
        # the same answer as an id not in the books: nothing says it exists
        assert r.status_code == missing.status_code
        assert r.json() == missing.json()
    # and the POST made nothing
    assert _token(db_session, inv["id"]) is None


def test_turning_it_on_ends_a_link_already_given_out(
    client, unauthed_client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id)
    token = inv["payment_token"]
    assert unauthed_client.get(f"/pay/{token}").status_code == 200

    r = client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": True})
    assert r.status_code == 200, r.text
    assert r.json()["no_online_payment"] is True
    assert r.json()["payment_token"] is None
    assert _token(db_session, inv["id"]) is None
    # the page and the checkout answer as for a token never made
    never = unauthed_client.get("/pay/no-such-token")
    gone = unauthed_client.get(f"/pay/{token}")
    assert gone.status_code == never.status_code == 404
    assert gone.text == never.text
    checkout = unauthed_client.post(
        "/api/payments/stripe/create-checkout-session",
        json={"payment_token": token},
    )
    assert checkout.status_code in (400, 404)

    # an edit that leaves it on keeps it without a token
    r = client.put(f"/api/invoices/{inv['id']}", json={"notes": "Paid by check"})
    assert r.status_code == 200, r.text
    assert _token(db_session, inv["id"]) is None


def test_turning_it_off_gives_a_new_link_not_the_old_one(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id)
    old = inv["payment_token"]
    client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": True})
    r = client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": False})
    assert r.status_code == 200, r.text
    new = r.json()["payment_token"]
    assert new and new != old
    link = client.get(f"/api/payments/payment-link/{inv['id']}")
    assert link.status_code == 200 and f"/pay/{new}" in link.json()["url"]


def test_an_explicit_null_is_refused(client, db_session, seed_accounts, seed_customer):
    inv = _invoice(client, seed_customer.id, no_online_payment=True)
    r = client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": None})
    assert r.status_code == 422
    assert _token(db_session, inv["id"]) is None


def test_a_payment_applies_to_it_by_invoice_id(
    client, db_session, seed_accounts, seed_customer
):
    """In the app and through a bookkeeper's API token alike."""
    keeper = _bearer(client, "bookkeeper", "outside system")
    made = keeper.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-11-02",
            "tax_rate": 0,
            "lines": [LINE],
            "no_online_payment": True,
        },
    )
    assert made.status_code == 201, made.text
    inv = made.json()
    assert inv["no_online_payment"] is True and inv["payment_token"] is None

    for who, amount in ((keeper, "100.00"), (client, "150.00")):
        r = who.post(
            "/api/payments",
            json={
                "customer_id": seed_customer.id,
                "date": "2026-11-10",
                "amount": amount,
                "method": "Check",
                "allocations": [{"invoice_id": inv["id"], "amount": amount}],
            },
        )
        assert r.status_code == 201, r.text
    after = client.get(f"/api/invoices/{inv['id']}").json()
    assert after["status"] == "paid"
    assert float(after["balance_due"]) == 0
    # settled, it still has no token
    assert after["payment_token"] is None
    assert _token(db_session, inv["id"]) is None


def test_its_email_carries_no_pay_link(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    import app.services.payments as payments

    # a provider is on, so an ordinary invoice's email has Pay Online
    monkeypatch.setattr(payments, "enabled_providers", lambda db: [object()])
    plain = _invoice(client, seed_customer.id)
    kept = _invoice(client, seed_customer.id, no_online_payment=True)

    r = client.post(f"/api/invoices/{plain['id']}/email-preview", json={})
    assert r.status_code == 200, r.text
    assert f"/pay/{plain['payment_token']}" in r.json()["html_body"]

    r = client.post(f"/api/invoices/{kept['id']}/email-preview", json={})
    assert r.status_code == 200, r.text
    assert "/pay/" not in r.json()["html_body"]
    assert "Pay Online" not in r.json()["html_body"]


def test_the_email_context_drops_a_pay_link_handed_to_it(
    db_session, seed_accounts, seed_customer
):
    from app.services.email_service import render_invoice_email_parts

    inv = Invoice(
        invoice_number="NOP-1",
        customer_id=seed_customer.id,
        date=date(2026, 11, 2),
        total=100,
        balance_due=100,
        no_online_payment=True,
    )
    db_session.add(inv)
    db_session.flush()
    assert inv.payment_token is None
    _, body = render_invoice_email_parts(
        inv, {}, pay_url="https://example.test/pay/anything"
    )
    assert "/pay/" not in body


def test_a_duplicate_is_kept_off_too(client, db_session, seed_accounts, seed_customer):
    kept = _invoice(client, seed_customer.id, no_online_payment=True)
    r = client.post(f"/api/invoices/{kept['id']}/duplicate")
    assert r.status_code in (200, 201), r.text
    copy = r.json()
    assert copy["no_online_payment"] is True
    assert copy["payment_token"] is None

    plain = _invoice(client, seed_customer.id)
    copy = client.post(f"/api/invoices/{plain['id']}/duplicate").json()
    assert copy["no_online_payment"] is False
    assert copy["payment_token"] and copy["payment_token"] != plain["payment_token"]


@pytest.mark.parametrize("kept_off", [True, False])
def test_a_recurring_schedule_makes_its_invoices_so(
    client, db_session, seed_accounts, seed_customer, kept_off
):
    r = client.post(
        "/api/recurring",
        json={
            "customer_id": seed_customer.id,
            "frequency": "monthly",
            "start_date": "2026-11-01",
            "lines": [LINE],
            "no_online_payment": kept_off,
        },
    )
    assert r.status_code == 201, r.text
    rec = r.json()
    assert rec["no_online_payment"] is kept_off
    made = client.post("/api/recurring/generate?as_of=2026-11-01").json()
    assert made["invoice_ids"], made
    for inv_id in made["invoice_ids"]:
        inv = client.get(f"/api/invoices/{inv_id}").json()
        assert inv["no_online_payment"] is kept_off
        assert (inv["payment_token"] is None) is kept_off

    # the switch is the schedule's own to change
    r = client.put(
        f"/api/recurring/{rec['id']}", json={"no_online_payment": not kept_off}
    )
    assert r.status_code == 200, r.text
    assert r.json()["no_online_payment"] is (not kept_off)


def test_the_api_schema_shows_it(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ("InvoiceCreate", "InvoiceUpdate", "InvoiceResponse"):
        field = schemas[name]["properties"]["no_online_payment"]
        assert "No online payment" in field["description"]
    for name in ("RecurringCreate", "RecurringUpdate", "RecurringResponse"):
        assert "no_online_payment" in schemas[name]["properties"]


def test_the_migration_adds_the_column_false_everywhere(tmp_path):
    import sqlite3
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parents[1]
    db = tmp_path / "nop.db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    assert script.get_revision("c1295b4d6e8a").down_revision == "c1128e5a7d0f"
    command.upgrade(cfg, "c1128e5a7d0f")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO customers (id, name, is_active) VALUES (1, 'Harbor', 1)"
        )
        conn.execute(
            "INSERT INTO invoices (id, invoice_number, customer_id, date, status,"
            " payment_token) VALUES (1, 'H-1', 1, '2026-11-01', 'SENT', 'tok-1')"
        )
    command.upgrade(cfg, "c1295b4d6e8a")  # its own step (#770)
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT no_online_payment, payment_token FROM invoices WHERE id = 1"
        ).fetchone()
        assert row == (0, "tok-1")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(recurring_invoices)")}
        assert "no_online_payment" in cols
    command.downgrade(cfg, "c1128e5a7d0f")
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(invoices)")}
        assert "no_online_payment" not in cols


def test_a_pay_applications_invoice_can_be_switched(
    client, unauthed_client, db_session, seed_accounts, seed_customer
):
    """A pay application's invoice edits only its notes (#576), and No online
    payment, which posts nothing; its amounts are still refused."""
    from tests.test_pay_applications import _approved_30k

    _job, _sov, app = _approved_30k(client, seed_customer.id)
    inv_id = app["invoice_id"]
    token = _token(db_session, inv_id)
    assert token
    r = client.put(f"/api/invoices/{inv_id}", json={"no_online_payment": True})
    assert r.status_code == 200, r.text
    assert r.json()["no_online_payment"] is True
    assert _token(db_session, inv_id) is None
    assert unauthed_client.get(f"/pay/{token}").status_code == 404
    # the form's save on such an invoice sends the notes with the switch
    r = client.put(
        f"/api/invoices/{inv_id}",
        json={"notes": "Paid by check", "no_online_payment": True},
    )
    assert r.status_code == 200, r.text
    r = client.put(
        f"/api/invoices/{inv_id}", json={"no_online_payment": True, "tax_rate": 0.07}
    )
    assert r.status_code == 409, r.text
    assert float(client.get(f"/api/invoices/{inv_id}").json()["total"]) == 30000.0


def test_the_pay_app_form_leaves_the_switch_open():
    """The form of a pay application's invoice leaves the box open and its
    notes-only save sends it."""
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "app/static/js/invoices.js").read_text()
    assert "el.name !== 'no_online_payment'" in js
    assert "no_online_payment: form.no_online_payment" in js


def _open_checkout(db_session, invoice_id, monkeypatch, status):
    """The invoice's last checkout is at Stripe, and Stripe says ``status``
    of it (a Stripe set up here, asked through poll_status)."""
    from app.services.payments.base import PaymentResult
    from app.services.payments.stripe import StripeProvider

    inv = db_session.get(Invoice, invoice_id)
    inv.checkout_provider = "stripe"
    inv.checkout_external_id = "cs_1295_open"
    inv.stripe_checkout_session_id = "cs_1295_open"
    db_session.commit()
    asked = []

    def poll(self, external_id, settings):
        asked.append(external_id)
        if status == "unreachable":
            raise ConnectionError("down")
        return PaymentResult(status=status, external_id=external_id)

    monkeypatch.setattr(StripeProvider, "is_configured", lambda self, s: True)
    monkeypatch.setattr(StripeProvider, "poll_status", poll)
    return asked


@pytest.mark.parametrize("status", ["pending", "paid", "unreachable"])
def test_an_open_checkout_holds_the_switch_back(
    client,
    unauthed_client,
    db_session,
    seed_accounts,
    seed_customer,
    monkeypatch,
    status,
):
    inv = _invoice(client, seed_customer.id)
    token = inv["payment_token"]
    asked = _open_checkout(db_session, inv["id"], monkeypatch, status)
    r = client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": True})
    assert r.status_code == 409, r.text
    assert "Stripe" in r.json()["detail"]
    assert asked == ["cs_1295_open"]
    # nothing changed: the link, and the return the checkout comes back to
    assert _token(db_session, inv["id"]) == token
    got = client.get(f"/api/invoices/{inv['id']}").json()
    assert got["no_online_payment"] is False


@pytest.mark.parametrize("status", ["cancelled", "unknown"])
def test_an_expired_checkout_lets_it_go_on(
    client, db_session, seed_accounts, seed_customer, monkeypatch, status
):
    inv = _invoice(client, seed_customer.id)
    _open_checkout(db_session, inv["id"], monkeypatch, status)
    r = client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": True})
    assert r.status_code == 200, r.text
    assert _token(db_session, inv["id"]) is None


def test_a_checkout_already_recorded_is_not_asked_again(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    """A payment recorded under the checkout's id (the webhook's or a poll's)
    settles it: the provider is not asked and the switch goes on."""
    inv = _invoice(client, seed_customer.id)
    asked = _open_checkout(db_session, inv["id"], monkeypatch, "pending")
    r = client.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-11-10",
            "amount": "100.00",
            "method": "Stripe",
            "reference": "cs_1295_open",
            "allocations": [{"invoice_id": inv["id"], "amount": "100.00"}],
        },
    )
    assert r.status_code == 201, r.text
    r = client.put(f"/api/invoices/{inv['id']}", json={"no_online_payment": True})
    assert r.status_code == 200, r.text
    assert asked == []


def test_an_ordinary_edit_never_asks_the_provider(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    inv = _invoice(client, seed_customer.id)
    asked = _open_checkout(db_session, inv["id"], monkeypatch, "pending")
    r = client.put(f"/api/invoices/{inv['id']}", json={"notes": "Called"})
    assert r.status_code == 200, r.text
    assert asked == []
