"""The company's optional areas (#1320): Settings → Company → Features.

One switch per area a company may not use, a company setting that is
"true" by default (an upgraded company, which has no row for it, reads
"true" and looks as it did) or "false". Off hides the area from the window
only: nothing is deleted, nothing posted changes and the REST API answers
as before. An area that holds records says what stays when it is turned
off; Foreign currencies cannot be turned off while a document is in
another currency, nor Email Reminders while the app sends reminders itself
(#1648); a construction company keeps its contractor areas. Online
Payments off takes the pay link out of invoice emails, and a provider's
webhook still records a payment. Only
an administrator changes it, and the change is audited as every setting is.

What the window hides is tests/js/features_1320.test.cjs and
tests/test_browser_features_1320.py.
"""

import secrets
from datetime import date

from app.models.audit import AuditLog
from app.models.settings import DEFAULT_SETTINGS, Settings
from app.models.users import ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import features
from tests.test_rbac_users import _login_as, _mk_user

SETTINGS = sorted(features.DEFAULTS)


def _status(client):
    r = client.get("/api/settings/features")
    assert r.status_code == 200, r.text
    return {f["key"]: f for f in r.json()["features"]}


def _customer(client):
    r = client.post("/api/customers", json={"name": "Corner Bakery"})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


# Union Payroll (#1654) is the one switch off until a company turns it on
OFF_BY_DEFAULT = ["feature_union_payroll"]


def test_every_switch_is_a_setting_that_defaults_on():
    assert SETTINGS == [
        "feature_budgets",
        "feature_email_reminders",
        "feature_estimates",
        "feature_fixed_assets",
        "feature_foreign_currency",
        "feature_online_payments",
        "feature_payroll",
        "feature_purchase_orders",
        "feature_reseller_permits",
        "feature_union_payroll",
    ]
    for key in SETTINGS:
        want = "false" if key in OFF_BY_DEFAULT else "true"
        assert DEFAULT_SETTINGS[key] == want, key
        assert features.DEFAULTS[key] == want, key


def test_an_upgraded_company_has_every_area_on(client, db_session):
    # a company from before 2.33.0 has no row for any switch
    db_session.query(Settings).filter(Settings.key.in_(SETTINGS)).delete(
        synchronize_session=False
    )
    db_session.commit()
    body = client.get("/api/settings").json()
    for key in SETTINGS:
        assert body[key] == ("false" if key in OFF_BY_DEFAULT else "true"), key
    status = _status(client)
    assert set(status) == {f.key for f in features.FEATURES}
    for st in status.values():
        assert st["on"] is (st["setting"] not in OFF_BY_DEFAULT), st
        assert st["why_not"] is None, st
        # an empty company holds nothing, so nothing to say
        assert st["note"] is None, st


def test_a_switch_takes_true_or_false_and_is_audited(client, db_session):
    r = client.put("/api/settings", json={"feature_budgets": "false"})
    assert r.status_code == 200, r.text
    assert r.json()["feature_budgets"] == "false"
    assert _status(client)["budgets"]["on"] is False
    r = client.put("/api/settings", json={"feature_budgets": "maybe"})
    assert r.status_code == 422
    assert "feature_budgets" in r.json()["detail"]
    assert client.get("/api/settings").json()["feature_budgets"] == "false"
    r = client.put("/api/settings", json={"feature_budgets": "true"})
    assert r.status_code == 200, r.text
    assert _status(client)["budgets"]["on"] is True
    # audited as every setting is: the row made, then the change back
    row = db_session.query(Settings).filter(Settings.key == "feature_budgets").one()
    trail = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "settings", AuditLog.record_id == row.id)
        .order_by(AuditLog.id)
        .all()
    )
    assert [(a.action, (a.new_values or {}).get("value")) for a in trail] == [
        ("INSERT", "false"),
        ("UPDATE", "true"),
    ]
    assert trail[1].old_values["value"] == "false"


def test_off_hides_nothing_from_the_api(client, seed_accounts):
    cust = _customer(client)
    for key in SETTINGS:
        if key == "feature_foreign_currency":
            continue
        assert client.put("/api/settings", json={key: "false"}).status_code == 200
    # the records an agent or an integration reaches are all still there
    r = client.post(
        "/api/estimates",
        json={
            "customer_id": cust,
            "date": date.today().isoformat(),
            "lines": [{"description": "Cake", "quantity": 1, "rate": 40}],
        },
    )
    assert r.status_code == 201, r.text
    for path in (
        "/api/estimates",
        "/api/purchase-orders",
        "/api/employees",
        "/api/budgets",
        "/api/fixed-assets",
        "/api/reseller-permits",
    ):
        assert client.get(path).status_code == 200, path


def test_turning_off_an_area_with_records_says_what_stays(client, seed_accounts):
    cust = _customer(client)
    for n in range(2):
        r = client.post(
            "/api/estimates",
            json={
                "customer_id": cust,
                "date": date.today().isoformat(),
                "lines": [{"description": f"Cake {n}", "quantity": 1, "rate": 40}],
            },
        )
        assert r.status_code == 201, r.text
    note = _status(client)["estimates"]["note"]
    assert note.startswith("2 estimates stay as entered"), note
    assert "never post" in note
    r = client.put("/api/settings", json={"feature_estimates": "false"})
    assert r.status_code == 200, r.text
    assert r.json()["feature_notes"] == [note]
    assert client.get("/api/estimates").json()  # nothing deleted
    # sent off again (Save Settings sends every box) it says nothing new
    r = client.put("/api/settings", json={"feature_estimates": "false"})
    assert r.status_code == 200 and "feature_notes" not in r.json()
    # and back on, everything as it was
    r = client.put("/api/settings", json={"feature_estimates": "true"})
    assert r.status_code == 200 and "feature_notes" not in r.json()
    assert len(client.get("/api/estimates").json()) == 2


def test_foreign_currencies_stay_on_while_a_document_uses_one(client, seed_accounts):
    cust = _customer(client)
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust,
            "date": date.today().isoformat(),
            "currency": "EUR",
            "exchange_rate": "1.10",
            "lines": [{"description": "Cake", "quantity": 1, "rate": 40}],
        },
    )
    assert r.status_code == 201, r.text
    st = _status(client)["foreign_currency"]
    assert st["on"] is True
    assert st["why_not"].startswith("Foreign currencies stays on while 1 document")
    assert "USD" in st["why_not"]
    r = client.put(
        "/api/settings",
        json={"feature_foreign_currency": "false", "company_phone": "555-0100"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == st["why_not"] + " Nothing was saved."
    body = client.get("/api/settings").json()
    assert body["feature_foreign_currency"] == "true"
    assert body["company_phone"] != "555-0100"  # nothing half-saved


def test_foreign_currencies_turn_off_with_home_currency_books(client, seed_accounts):
    cust = _customer(client)
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust,
            "date": date.today().isoformat(),
            "lines": [{"description": "Cake", "quantity": 1, "rate": 40}],
        },
    )
    assert r.status_code == 201, r.text
    assert _status(client)["foreign_currency"]["why_not"] is None
    r = client.put("/api/settings", json={"feature_foreign_currency": "false"})
    assert r.status_code == 200, r.text
    # a foreign document made afterwards through the API (the switch never
    # refuses the API) does not stop the next save of the Settings form
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust,
            "date": date.today().isoformat(),
            "currency": "CAD",
            "exchange_rate": "0.75",
            "lines": [{"description": "Cake", "quantity": 1, "rate": 40}],
        },
    )
    assert r.status_code == 201, r.text
    r = client.put(
        "/api/settings",
        json={"feature_foreign_currency": "false", "company_phone": "555-0101"},
    )
    assert r.status_code == 200, r.text


def test_a_construction_company_keeps_its_contractor_areas(client):
    assert (
        client.put("/api/settings", json={"feature_estimates": "false"}).status_code
        == 200
    )
    assert (
        client.put("/api/settings", json={"company_type": "construction"}).status_code
        == 200
    )
    status = _status(client)
    for key in ("estimates", "purchase_orders", "payroll"):
        assert status[key]["on"] is True, key
        assert status[key]["why_not"].endswith(".")
        assert "construction company" in status[key]["why_not"]
    for key in ("budgets", "fixed_assets", "reseller_permits"):
        assert status[key]["why_not"] is None, key
    r = client.put("/api/settings", json={"feature_purchase_orders": "false"})
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "Purchase Orders stays on for a construction company: subcontracts and "
        "the commitment reports are purchase orders. Nothing was saved."
    )
    assert (
        client.put("/api/settings", json={"feature_budgets": "false"}).status_code
        == 200
    )
    # the stored choice is kept: back to a business, Estimates is off again
    assert (
        client.put("/api/settings", json={"company_type": "business"}).status_code
        == 200
    )
    assert _status(client)["estimates"]["on"] is False


def test_only_an_administrator_changes_a_switch(client, db_session):
    for role in (ROLE_READONLY, ROLE_BOOKKEEPER):
        word = secrets.token_urlsafe(16)
        _mk_user(db_session, f"u-{role}", word, role)
        _login_as(client, f"u-{role}", word)
        # every sign-in reads them (the window hides by them)
        assert client.get("/api/settings/features").status_code == 200
        assert client.get("/api/settings").json()["feature_payroll"] == "true"
        r = client.put("/api/settings", json={"feature_payroll": "false"})
        assert r.status_code == 403, (role, r.text)
    assert (
        db_session.query(Settings).filter(Settings.key == "feature_payroll").first()
        is None
    )


def test_payroll_says_its_employees_stay_and_tax_forms_keep_the_year_end(client):
    r = client.post(
        "/api/employees",
        json={"first_name": "Pat", "last_name": "Doe", "pay_type": "hourly"},
    )
    assert r.status_code in (200, 201), r.text
    note = _status(client)["payroll"]["note"]
    assert note.startswith("1 employee stays as entered."), note
    assert "Tax Forms keeps the year-end forms" in note
    r = client.put("/api/settings", json={"feature_payroll": "false"})
    assert r.status_code == 200, r.text
    assert r.json()["feature_notes"] == [note]


# ---- Online Payments and Email Reminders (#1648) ---------------------------


class _Connected:
    """A payment provider the company has turned on and set up (no network:
    nothing here reaches a provider)."""

    name = "stripe"
    display_name = "Stripe"


def _sent_invoice(client, cust, **extra):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust,
            "date": date.today().isoformat(),
            "lines": [{"description": "Cake", "quantity": 1, "rate": 40}],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    inv = r.json()
    r = client.post(f"/api/invoices/{inv['id']}/send")
    assert r.status_code == 200, r.text
    return inv


def _preview(client, invoice_id):
    r = client.post(f"/api/invoices/{invoice_id}/email-preview", json={})
    assert r.status_code == 200, r.text
    return r.json()["html_body"]


def test_online_payments_off_takes_the_pay_link_out_of_emails_only(
    client, seed_accounts, monkeypatch
):
    import app.services.payments as payments

    monkeypatch.setattr(payments, "enabled_providers", lambda db: [_Connected()])
    cust = _customer(client)
    inv = _sent_invoice(client, cust)
    link = f"/pay/{inv['payment_token']}"
    assert link in _preview(client, inv["id"])

    note = _status(client)["online_payments"]["note"]
    assert note == (
        "Stripe is connected. 1 open invoice has a pay link; one already "
        "sent still works, and a payment made through it is recorded as "
        "before. While Online Payments is off, invoices and their emails "
        "offer no Pay Online link and the window has no Copy Payment Link; "
        "the connection stays as set up."
    )
    r = client.put("/api/settings", json={"feature_online_payments": "false"})
    assert r.status_code == 200, r.text
    assert r.json()["feature_notes"] == [note]

    # the email offers no link the window does not show ...
    body = _preview(client, inv["id"])
    assert link not in body and "Pay Online" not in body
    # ... and the API answers as before: the invoice keeps its token, and
    # the payment link is still read for an integration or an agent
    assert client.get(f"/api/invoices/{inv['id']}").json()["payment_token"] == (
        inv["payment_token"]
    )
    r = client.get(f"/api/payments/payment-link/{inv['id']}")
    assert r.status_code == 200 and r.json()["url"].endswith(link)

    # back on, the email carries it again
    assert (
        client.put("/api/settings", json={"feature_online_payments": "true"})
    ).status_code == 200
    assert link in _preview(client, inv["id"])


def test_online_payments_says_nothing_with_no_provider(client, seed_accounts):
    _sent_invoice(client, _customer(client))
    st = _status(client)["online_payments"]
    assert st["note"] is None and st["why_not"] is None


def test_a_webhook_still_records_a_payment_with_online_payments_off(
    client, unauthed_client, db_session, seed_accounts, monkeypatch
):
    from decimal import Decimal

    from app.models.invoices import Invoice
    from app.services.payments import PaymentResult, get_provider

    inv = _sent_invoice(client, _customer(client))
    r = client.put("/api/settings", json={"feature_online_payments": "false"})
    assert r.status_code == 200, r.text
    # the provider's signed word that the customer paid, checked by the fake
    paid = PaymentResult(
        status="paid",
        external_id="cs_feature_off_1",
        amount=Decimal("40.00"),
        invoice_id=inv["id"],
    )
    monkeypatch.setattr(
        get_provider("stripe"), "verify_webhook", lambda payload, headers, s: paid
    )
    r = unauthed_client.post("/api/payments/stripe/webhook", content=b"{}")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "payment_recorded", r.json()
    db_session.expire_all()
    assert db_session.get(Invoice, inv["id"]).status.value == "paid"


def _rules(db_session):
    from app.services.collections import seed_default_rules

    return seed_default_rules(db_session)


def test_email_reminders_stay_on_while_the_app_sends_them(
    client, db_session, seed_accounts
):
    rules = _rules(db_session)
    assert rules == 4
    r = client.put("/api/settings", json={"invoice_reminders_auto": "true"})
    assert r.status_code == 200, r.text
    st = _status(client)["email_reminders"]
    assert st["why_not"] == (
        "Email Reminders stays on while SlowBooks Pro sends reminders itself "
        "(4 rules are on): hidden, they would go on emailing customers with "
        "nothing in the window to say so. Set Send reminders automatically to "
        "Off under Settings → Collections first."
    )
    r = client.put(
        "/api/settings",
        json={"feature_email_reminders": "false", "company_phone": "555-0102"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == st["why_not"] + " Nothing was saved."
    body = client.get("/api/settings").json()
    assert body["feature_email_reminders"] == "true"
    assert body["company_phone"] != "555-0102"

    # one save that turns the automatic sending off may turn the area off
    r = client.put(
        "/api/settings",
        json={"invoice_reminders_auto": "false", "feature_email_reminders": "false"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["feature_notes"] == [
        "4 reminder rules stay as entered, and each customer keeps its "
        "reminder choice. No reminder is sent while Email Reminders is off: "
        "Send reminders automatically is Off."
    ]
    # nothing deleted, and the API answers as before
    assert len(client.get("/api/collections/rules").json()) == 4
    assert client.get("/api/collections/invoices").status_code == 200
    # the automatic run the window asks for has nothing to send
    assert client.post("/api/collections/reminders/run-if-due").json() == {
        "ran": False,
        "reason": "off",
    }


def test_email_reminders_turn_off_with_every_rule_off(client, db_session):
    from app.models.collections import InvoiceReminderRule

    _rules(db_session)
    db_session.query(InvoiceReminderRule).update({"enabled": False})
    db_session.commit()
    r = client.put("/api/settings", json={"invoice_reminders_auto": "true"})
    assert r.status_code == 200, r.text
    st = _status(client)["email_reminders"]
    assert st["why_not"] is None
    assert st["note"].endswith("off: no reminder rule is on.")
    r = client.put("/api/settings", json={"feature_email_reminders": "false"})
    assert r.status_code == 200, r.text
